"""FormatConvertProcessor (FINAL — format conversions для body).

10 chainable методов (JSON/CSV/XML/YAML/Excel).
+10 chainable методов (Parquet/MessagePack/TOML/INI/Base64).
+10 chainable методов (URL/HTML/Markdown/UUID/JWT/Bencode).
+5 chainable методов (from_jwt/to_compact_json/to|from_protobuf_like/
                                    to_avro_like).
Итого 40/40 converters.

30 методов = 15 форматов × 2 направления (для большинства):
    JSON, CSV, XML, YAML, Excel.
    Parquet, MessagePack, TOML, INI, Base64.
    URL-encoding, HTML, Markdown, UUID*, JWT*, Bencode (* = to_ only).

Зависимости (lazy-import, dev-friendly):
    * stdlib: ``json``, ``csv``, ``base64``,
      ``configparser``, ``tomllib`` (3.11+), ``pickle``, ``html``,
      ``urllib.parse``, ``uuid``, ``re``;
    * optional: ``yaml``, ``openpyxl``, ``xmltodict``, ``joserfc``;
    * optional: ``pyarrow`` (Parquet), ``msgpack`` (fallback → ``pickle``),
      ``tomli_w`` (TOML write — fallback на ImportError с понятным message);
    * ``markdown-it-py`` — Markdown → HTML;
    * bencode: собственная ~40-строчная реализация (без внешних deps).
"""

from __future__ import annotations

import base64
import html
import json
import re
import urllib.parse
from typing import Any

# D-AUDIT-103 — удалены dead XML helpers (``_dict_to_xml_stdlib``,
# ``_populate_xml``, ``_xml_to_dict_stdlib``, ``_el_to_dict``) и зависимость
# от stdlib ``ET``: в этом модуле они не использовались.
# defusedxml drop-in: см. data_formats.py для актуальных XML-операций.
from src.backend.dsl.engine.processors.format_convert._helpers import (
    _to_text,  # shared helper
)

#: Разрешённые конфигурации ``markdown-it-py``; первая — по умолчанию.
#: ``default`` — таблицы и зачёркивания, ``commonmark`` — только ядро
#: спецификации.
_MARKDOWN_IT_PRESETS: tuple[str, ...] = ("default", "commonmark")

#: Переопределение опций пресета: разметка HTML во входном тексте
#: экранируется, автоссылки выключены.
_MARKDOWN_IT_OPTIONS: dict[str, bool] = {"html": False, "linkify": False}


class EncodingsMixin:
    """Text encodings (Base64, URL, HTML, Markdown) для FormatConvertProcessor."""

    __slots__ = ()

    # --- text encodings (Base64, URL, HTML, Markdown) ---

    def _to_base64(self, data: Any) -> str:

        if isinstance(data, (bytes, bytearray)):
            raw = bytes(data)
        elif isinstance(data, str):
            raw = data.encode("utf-8")
        else:
            raw = str(data).encode("utf-8")
        return base64.b64encode(raw).decode("ascii")

    def _from_base64(self, data: Any) -> bytes:

        text = _to_text(data)
        if not text:
            return b""
        return base64.b64decode(text, validate=False)

    def _to_url_encoded(self, data: Any) -> str:
        if isinstance(data, str):
            return data
        if isinstance(data, (bytes, bytearray)):
            data = data.decode("utf-8", errors="replace")
        if data is None:
            return ""
        return urllib.parse.urlencode(data, doseq=True)

    def _from_url_encoded(self, data: Any) -> dict[str, Any]:
        text = _to_text(data)
        if not text:
            return {}
        parsed = urllib.parse.parse_qs(text, keep_blank_values=True)
        return {k: (v[0] if len(v) == 1 else v) for k, v in parsed.items()}

    def _to_html_escape(self, data: Any) -> str:
        if data is None:
            return ""
        return html.escape(_to_text(data), quote=True)

    def _from_html_unescape(self, data: Any) -> str:
        text = _to_text(data)
        if not text:
            return ""
        return html.unescape(text)

    def _to_markdown(self, data: Any) -> str:
        if isinstance(data, str):
            return data
        if data is None:
            return ""
        if not isinstance(data, dict):
            data = {"value": data}
        parts: list[str] = []
        for k, v in data.items():
            parts.append(f"# {k}")
            if isinstance(v, (dict, list)):
                parts.append(json.dumps(v, default=str, ensure_ascii=False))
            else:
                parts.append(str(v))
            parts.append("")
        return "\n".join(parts)

    def _from_markdown(self, data: Any) -> dict[str, str]:
        text = _to_text(data)
        if not text:
            return {}
        out: dict[str, str] = {}
        current_key: str | None = None
        current_lines: list[str] = []
        for line in text.splitlines():
            m = re.match(r"^#\s+(.+?)\s*$", line)
            if m:
                if current_key is not None:
                    out[current_key] = "\n".join(current_lines).strip()
                current_key = m.group(1)
                current_lines = []
            else:
                current_lines.append(line)
        if current_key is not None:
            out[current_key] = "\n".join(current_lines).strip()
        return out

    def _markdown_to_html(self, data: Any) -> str:
        """Markdown → HTML через ``markdown-it-py``; ``preset`` — его конфигурация.

        ``preset`` — ``default`` (по умолчанию: таблицы, зачёркивания) или
        ``commonmark`` (ядро спецификации, без таблиц). Имя проверяется по
        списку, а не передаётся библиотеке как есть: конфигурацию можно задать
        словарём, произвольное значение открыло бы больше, чем декларировано.
        Разметка HTML во входном тексте экранируется при любом ``preset``.
        """
        from markdown_it import MarkdownIt

        preset = getattr(self, "preset", None) or _MARKDOWN_IT_PRESETS[0]
        if preset not in _MARKDOWN_IT_PRESETS:
            raise ValueError(
                f"markdown_to_html: unknown preset {preset!r} — разрешены: "
                f"{', '.join(_MARKDOWN_IT_PRESETS)}"
            )
        return MarkdownIt(preset, options_update=_MARKDOWN_IT_OPTIONS).render(
            _to_text(data)
        )

    def _html_to_markdown(self, data: Any) -> str:
        """HTML → Markdown (BeautifulSoup; заголовки/списки/ссылки/жирный).

        Потолок: таблицы/скрипты/вложенные структуры сложнее списков не
        конвертируются (текст сохраняется); апгрейд — html2text.
        """
        from bs4 import BeautifulSoup

        html = _to_text(data)
        soup = BeautifulSoup(html, "lxml")
        for tag in soup(["script", "style"]):
            tag.decompose()

        lines: list[str] = []
        for element in soup.body.children if soup.body else soup.children:
            lines.append(self._html_node_to_md(element))
        return "\n\n".join(part for part in (line.strip() for line in lines) if part)

    def _html_node_to_md(self, node: Any) -> str:
        """Один HTML-узел → markdown-строка (теги → синтаксис md)."""
        from bs4 import Comment

        if isinstance(node, Comment):
            return ""
        if getattr(node, "name", None) is None:  # NavigableString
            return str(node).strip()

        name = node.name
        heading = {
            "h1": "#",
            "h2": "##",
            "h3": "###",
            "h4": "####",
            "h5": "#####",
            "h6": "######",
        }
        prefix = f"{heading[name]} " if name in heading else ""
        if name in {"h1", "h2", "h3", "h4", "h5", "h6", "p"}:
            return prefix + node.get_text(" ", strip=True)
        if name == "li":
            bullet = "- " if getattr(node.parent, "name", None) != "ol" else "1. "
            return bullet + node.get_text(" ", strip=True)
        if name == "a":
            return f"[{node.get_text(strip=True)}]({node.get('href', '')})"
        if name == "strong" or name == "b":
            return f"**{node.get_text(strip=True)}**"
        if name == "em" or name == "i":
            return f"*{node.get_text(strip=True)}*"
        if name == "pre":
            return f"```\n{node.get_text()}\n```"
        return node.get_text(" ", strip=True)
