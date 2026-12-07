"""Определяет процессор RPA FileMoveProcessor для операций с файлами.
FileMoveProcessor копирует, перемещает или переименовывает файл (mode: copy,
move, rename); пути src и dst берутся из конструктора или из body-словаря.
Оба пути проверяет allowlist-функция validate_path модуля _path_safety, I/O
идёт через asyncio.to_thread. Требует capability rpa.file.move (действие
write); DSL-обёртка — RouteBuilder.file_move.
"""

from __future__ import annotations

from typing import Any, ClassVar

from src.backend.core.logging import get_logger
from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.base import BaseProcessor

_rpa_logger = get_logger("dsl.rpa")


class FileMoveProcessor(BaseProcessor):
    """Copy, move, or rename файлов.

    Params: src, dst, mode="copy"|"move"|"rename".
    Значения можно передать через body (dict с ключами src, dst).
    Оба пути (src и dst) проверяются по path-allowlist (``validate_path``).
    """

    required_capability: ClassVar[str | None] = "rpa.file.move"
    # ADR-0456: действие capability-запроса (совпадает с auth_check в process()).
    capability_action: ClassVar[str] = "write"
    audit_event: str | None = "rpa.file.move"

    def __init__(
        self,
        src: str | None = None,
        dst: str | None = None,
        *,
        mode: str = "copy",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"file_{mode}")
        self._src = src
        self._dst = dst
        self._mode = mode

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange согласно логике процессора. Читает body / properties, мутирует exchange, выбрасывает exceptions для error handling pipeline."""
        if not await self.auth_check(exchange, action="write"):
            return
        import shutil

        body = exchange.in_message.body
        src = self._src or (body.get("src") if isinstance(body, dict) else None)
        dst = self._dst or (body.get("dst") if isinstance(body, dict) else None)
        if not src or not dst:
            exchange.fail("file_move requires src and dst")
            return

        # Второй независимый барьер безопасности: capability (``rpa.file.move``)
        # ограничивает факт вызова, allowlist — путь. Проверяем ОБА пути:
        # источник (чтение) и цель (запись за пределы каталога).
        from src.backend.dsl.engine.processors._path_safety import (
            PathTraversalError,
            validate_path,
        )

        try:
            safe_src = validate_path(src)
            safe_dst = validate_path(dst)
        except PathTraversalError as exc:
            exchange.fail(f"file_move blocked: {exc}")
            return

        try:
            # ponytail: wrap blocking I/O in asyncio.to_thread to avoid blocking event loop
            import asyncio

            if self._mode == "move":
                await asyncio.to_thread(shutil.move, safe_src, safe_dst)
            elif self._mode == "rename":
                import os

                await asyncio.to_thread(os.rename, safe_src, safe_dst)
            else:
                await asyncio.to_thread(shutil.copy2, safe_src, safe_dst)
            exchange.set_property(
                "file_operation", {"mode": self._mode, "src": safe_src, "dst": safe_dst}
            )
        except (FileNotFoundError, PermissionError, OSError) as exc:
            exchange.fail(f"File {self._mode} failed: {exc}")

    def to_spec(self) -> dict[str, Any] | None:
        """Сериализовать конфигурацию процессора в dict. Возвращает None для non-serializable runtime state."""
        spec: dict[str, Any] = {}
        if self._src is not None:
            spec["src"] = self._src
        if self._dst is not None:
            spec["dst"] = self._dst
        if self._mode != "copy":
            spec["mode"] = self._mode
        return {"file_move": spec}
