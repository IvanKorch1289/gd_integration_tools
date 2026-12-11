"""Converters / format / data-quality / transform-helpers миксин.

**Реализовано (6 методов):**
- :meth:`ConvertersMixin.hash` — SHA-256/MD5/SHA-1/etc.
- :meth:`ConvertersMixin.geoip` — GeoIP lookup.
- :meth:`ConvertersMixin.encrypt` / :meth:`ConvertersMixin.decrypt` — Fernet AES.
- :meth:`ConvertersMixin.compress` / :meth:`ConvertersMixin.decompress` —
  gzip/zlib/brotli.

Формат-конвертеры (json/csv/xml/yaml/excel/parquet/msgpack/toml/ini/
base64/url/html/markdown/avro/protobuf/jsonl и др.) живут отдельным
миксином :class:`FormatConvertersMixin` (``converters_mixin.py``).

**Planned (НЕ реализовано):**
- convert / convert_units / regex
- render_template / format_text / pdf_* / word_* / excel_* / ocr
- image_resize / archive / dq_check / export / web_search
- polars_* / dask_compute / duckdb_query
- transform helpers: as_ / pick / drop / merge / batch_window / deduplicate /
  debounce / batch_by_field / poll_and_aggregate / filter_dispatch /
  cache_response

Stateless — см. контракт в ``base.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.backend.dsl.builder import RouteBuilder


class ConvertersMixin:
    """Поведенческий миксин converters/transform-helpers для ``RouteBuilder``.

    Stage 2.1 PoC: первая партия методов перенесена из ``dsl/builder.py``
    (hash / encrypt / decrypt / compress / decompress). Остальные ~34 метода
    (convert / parse_ics / jsonpath / regex / archive / pdf_* / word_* / excel_* /
    polars_* / dask_compute / duckdb_query / transform helpers) — следующими
    порциями в Stage 2.1 продолжении.
    """

    __slots__ = ()

    def hash(self, *, algorithm: str = "sha256") -> RouteBuilder:
        """Hash данных (sha256/md5/sha512)."""
        return self._add_lazy(  # type: ignore[attr-defined]
            "src.backend.dsl.engine.processors.rpa",
            "HashProcessor",
            algorithm=algorithm,
        )

    def geoip(
        self,
        *,
        ip_field: str = "client_ip",
        ip_header: str | None = None,
        output_property: str = "geo",
    ) -> RouteBuilder:
        """GeoIP-обогащение (MaxMind GeoLite2): IP → country/city/ISP.

        БД ищется по ``GEOIP_DB_PATH``; при недоступности reader'а
        процессор пишет ``None`` в output (fail-open, см.
        :class:`GeoIpProcessor`).

        Args:
            ip_field: Поле body с IP (fallback, если ``ip_header`` пуст).
            ip_header: HTTP-заголовок с IP (``x-forwarded-for`` и т.п.).
            output_property: Куда записать результат.

        """
        return self._add_lazy(  # type: ignore[attr-defined]
            "src.backend.dsl.engine.processors.enrichment.geo_ip",
            "GeoIpProcessor",
            ip_field=ip_field,
            ip_header=ip_header,
            output_property=output_property,
        )

    def encrypt(self, key: str) -> RouteBuilder:
        """AES шифрование (Fernet)."""
        return self._add_lazy(  # type: ignore[attr-defined]
            "src.backend.dsl.engine.processors.rpa", "EncryptProcessor", key=key
        )

    def decrypt(self, key: str) -> RouteBuilder:
        """AES расшифровка (Fernet)."""
        return self._add_lazy(  # type: ignore[attr-defined]
            "src.backend.dsl.engine.processors.rpa", "DecryptProcessor", key=key
        )

    def compress(self, *, algorithm: str = "gzip", level: int = 6) -> RouteBuilder:
        """Сжатие body (gzip/brotli/zstd)."""
        return self._add_lazy(  # type: ignore[attr-defined]
            "src.backend.dsl.engine.processors.enrichment",
            "CompressProcessor",
            algorithm=algorithm,
            level=level,
        )

    def decompress(self, *, algorithm: str = "auto") -> RouteBuilder:
        """Распаковка body (auto-detect или явный algorithm)."""
        return self._add_lazy(  # type: ignore[attr-defined]
            "src.backend.dsl.engine.processors.enrichment",
            "DecompressProcessor",
            algorithm=algorithm,
        )
