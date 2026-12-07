"""Модуль содержит ``FileReadProcessor`` — чтение локального файла в exchange.
Путь берётся из аргумента ``path``, свойства ``path_property`` или поля
``path`` в теле exchange и проверяется на path-traversal
(``validate_path``). Размер файла проверяется до чтения и не может
превышать ``_MAX_FILE_READ_BYTES``; чтение идёт через ``aiofiles`` в
текстовом режиме с заданной encoding или в бинарном.
"""

from __future__ import annotations

from typing import Any

from src.backend.core.logging import get_logger
from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.base import BaseProcessor

_comp_logger = get_logger("dsl.components")

#: Максимальный размер читаемого файла (байт). Файл целиком грузится в
#: память exchange'а — без лимита это вектор OOM (ADR-0390).
_MAX_FILE_READ_BYTES = 64 * 1024 * 1024


class FileReadProcessor(BaseProcessor):
    """Camel File Component (read) — read local file into exchange body."""

    def __init__(
        self,
        path: str | None = None,
        *,
        path_property: str | None = None,
        encoding: str = "utf-8",
        binary: bool = False,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"read_file:{path or 'dynamic'}")
        self._path = path
        self._path_property = path_property
        self._encoding = encoding
        self._binary = binary

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Читает файл с диска (текстовый или бинарный) с проверкой path-traversal и записывает содержимое в exchange.

        Размер файла проверяется ДО чтения (``_MAX_FILE_READ_BYTES``) —
        файл целиком попадает в память exchange'а, поэтому неограниченный
        размер — вектор OOM (ADR-0390).
        """
        import asyncio
        import os

        import aiofiles

        from src.backend.dsl.engine.processors._path_safety import (
            PathTraversalError,
            validate_path,
        )

        path = self._path
        if self._path_property:
            path = exchange.properties.get(self._path_property, path)
        if not path:
            body = exchange.in_message.body
            path = body.get("path") if isinstance(body, dict) else str(body)

        if not path:
            exchange.fail("No file path provided")
            return

        try:
            path = validate_path(path)
        except PathTraversalError as exc:
            exchange.fail(f"File read blocked: {exc}")
            return

        try:
            size = await asyncio.to_thread(os.path.getsize, path)
        except OSError as exc:
            exchange.fail(f"File read failed: {exc}")
            return

        if size > _MAX_FILE_READ_BYTES:
            exchange.fail(
                f"File read blocked: file exceeds {_MAX_FILE_READ_BYTES} bytes "
                f"(size={size})"
            )
            return

        try:
            if self._binary:
                async with aiofiles.open(path, "rb") as f:
                    data = await f.read()
            else:
                async with aiofiles.open(path, encoding=self._encoding) as f:
                    data = await f.read()  # type: ignore[assignment]

            exchange.set_out(body=data, headers=dict(exchange.in_message.headers))
            exchange.in_message.set_header("CamelFileName", path)

        except (FileNotFoundError, PermissionError, OSError) as exc:
            exchange.fail(f"File read failed: {exc}")
