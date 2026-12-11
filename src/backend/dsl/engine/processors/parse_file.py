"""DSL processor ``parse_file`` — разбор файла в записи (ETL-шаг).

Форматы: csv / json / xml / parquet. Источник — выражение (``body`` из
file-watch: путь/bytes/str). Результат — ``list[dict]`` в ``body.<to>``.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import TYPE_CHECKING, Any

import defusedxml.ElementTree as SafeET

from src.backend.dsl.engine.processors._path_safety import (
    PathTraversalError,
    validate_path,
)
from src.backend.dsl.engine.processors.base import BaseProcessor

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange

__all__ = ("ParseFileProcessor",)

_SUPPORTED = ("csv", "json", "xml", "parquet")

_MAX_INPUT_BYTES: int = 256 * 1024 * 1024
"""Потолок входа (байт): без него гигантский файл = OOM при read_bytes.
Best-effort: файл, выросший между stat() и read_bytes(), прочитается
целиком — добьёт post-factum len-чек в process(). Апгрейд — стриминг
по чанкам (csv итеративен; json/xml/parquet парсятся целиком — для них
лимит единственная защита)."""


async def _read_capped(path: Path) -> bytes:
    """Прочитать файл, отказав ДО чтения, если размер сверх потолка."""

    def _checked_read() -> bytes:
        size = path.stat().st_size
        if size > _MAX_INPUT_BYTES:
            raise ValueError(
                f"вход {size} байт превышает max-bytes ({_MAX_INPUT_BYTES})"
            )
        return path.read_bytes()

    return await asyncio.to_thread(_checked_read)


class ParseFileProcessor(BaseProcessor):
    """Разобрать файл ``source_from`` по ``format`` в список записей."""

    def __init__(
        self,
        *,
        format: str,  # noqa: A002 — YAML-имя шага
        to: str = "body.records",
        source_from: str = "body",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"parse_file:{format}")
        self._format = str(format).lower()
        self._to = to
        self._source_from = source_from

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Разобрать источник (path/bytes/str) в записи."""
        from src.backend.dsl.engine.processors.entity._resolve_helper import _resolve

        if self._format not in _SUPPORTED:
            exchange.fail(
                f"parse_file: format={self._format!r} не поддерживается "
                f"({', '.join(_SUPPORTED)})"
            )
            return
        source = _resolve(exchange, self._source_from)
        try:
            data = await self._load_bytes(source)
        except PathTraversalError as exc:
            exchange.fail(f"parse_file blocked: {exc}")
            return
        except ValueError as exc:
            exchange.fail(f"parse_file: {exc}")
            return
        except OSError as exc:
            # файл исчез между exists()/stat() и read — TOCTOU-окно
            exchange.fail(f"parse_file: файл недоступен: {exc}")
            return
        if data is not None and len(data) > _MAX_INPUT_BYTES:
            exchange.fail(
                f"parse_file: вход {len(data)} байт превышает max-bytes "
                f"({_MAX_INPUT_BYTES}) — стриминга нет, парсинг целиком"
            )
            return
        if data is None:
            exchange.fail(
                f"parse_file: источник {self._source_from!r} не читается "
                f"({type(source).__name__})"
            )
            return
        try:
            records = await asyncio.to_thread(self._parse_sync, data)
        except Exception as exc:
            exchange.fail(f"parse_file: {type(exc).__name__}: {exc}")
            return
        self.set_result(exchange, self._to, records)

    @staticmethod
    async def _load_bytes(source: Any) -> bytes | None:
        """path/str/bytes → bytes (str-контент — json/xml/csv-текст).

        Пути (Path / path-подобный str: абсолютный или с ``os.sep``)
        проходят ``validate_path`` — allowlist-префиксы + запрет ``..``
        (тот же guard, что в file_watch и fs_directory_scan); иначе шаг
        читал бы произвольный файл ФС. Path-подобная строка, которой
        НЕТ на диске, трактуется как контент (однострочный csv с '/'
        в дате — не атака); fail-closed — только для существующих
        путей вне allowlist. Размер файла проверяется ДО read_bytes
        (иначе потолок ловил бы OOM уже случившийся).
        """
        if isinstance(source, bytes):
            return source
        if isinstance(source, Path):
            safe = validate_path(str(source))
            return await _read_capped(Path(safe))
        if isinstance(source, str):
            if "\n" in source or source.startswith(("{", "[", "<")):
                return source.encode()
            if not (os.path.isabs(source) or os.sep in source):
                # не path-подобная (нет '/' и не абсолютная) — контент
                return source.encode()
            path_like = Path(source)
            if not await asyncio.to_thread(path_like.exists):
                # path-подобная, но файла нет — контент (csv-дата с '/'):
                # нечего читать — нечего и блокировать
                return source.encode()
            safe = validate_path(source)
            return await _read_capped(Path(safe))
        return None

    def _parse_sync(self, data: bytes) -> list[dict[str, Any]]:
        """Синхронный парсинг (выполняется в to_thread)."""
        if self._format == "csv":
            with io.StringIO(data.decode()) as handle:
                return [dict(row) for row in csv.DictReader(handle)]
        if self._format == "json":
            parsed = json.loads(data)
            if isinstance(parsed, list):
                return [row for row in parsed if isinstance(row, dict)]
            if isinstance(parsed, dict):
                return [parsed]
            raise ValueError("json-корень не object/array")
        if self._format == "xml":
            return [self._xml_to_dict(SafeET.fromstring(data))]
        # parquet
        try:
            import pyarrow.parquet as pq  # lazy: extra-зависимость
        except ImportError as exc:
            raise ValueError(
                "parse_file: parquet требует pyarrow (extra db_drivers)"
            ) from exc
        table = pq.read_table(io.BytesIO(data))
        return table.to_pylist()

    @staticmethod
    def _xml_to_dict(node: ET.Element) -> dict[str, Any]:
        """Element → dict (дети с одинаковыми именами — список)."""

        def convert(element: ET.Element) -> Any:
            children = list(element)
            if not children:
                return element.text if element.text is not None else ""
            result: dict[str, Any] = {}
            for child in children:
                value = convert(child)
                if child.tag in result:
                    if not isinstance(result[child.tag], list):
                        result[child.tag] = [result[child.tag]]
                    result[child.tag].append(value)
                else:
                    result[child.tag] = value
            return result

        return {node.tag: convert(node)}

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {
            "parse_file": {
                "format": self._format,
                "to": self._to,
                "source_from": self._source_from,
            }
        }
