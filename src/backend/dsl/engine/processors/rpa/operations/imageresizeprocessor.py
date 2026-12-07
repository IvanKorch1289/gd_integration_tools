"""Определяет процессор RPA ImageResizeProcessor для ресайза изображений.
ImageResizeProcessor (шаг RouteBuilder.image_resize) открывает изображение
из body (bytes) хелпером open_image и через Pillow приводит его к width и
height (задан один размер — второй считается пропорционально), сохраняя в
output_format (по умолчанию PNG). Работа идёт в asyncio.to_thread,
результат — bytes в body. Требует capability rpa.image.resize.
"""

from __future__ import annotations

import asyncio
from typing import Any, ClassVar

from src.backend.core.logging import get_logger
from src.backend.core.utils.image_safety import UnsafeImageError, open_image
from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange
from src.backend.dsl.engine.processors.base import BaseProcessor

_rpa_logger = get_logger("dsl.rpa")


class ImageResizeProcessor(BaseProcessor):
    """Ресайз и конвертация изображений через Pillow.

    Body: bytes. Результат: bytes (resized image).
    """

    required_capability: ClassVar[str | None] = "rpa.image.resize"
    # ADR-0456: действие capability-запроса (совпадает с auth_check в process()).
    capability_action: ClassVar[str] = "read"
    audit_event: str | None = "rpa.image.resize"

    def __init__(
        self,
        *,
        width: int | None = None,
        height: int | None = None,
        output_format: str = "PNG",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"image_resize({width}x{height})")
        self._width = width
        self._height = height
        self._format = output_format.upper()

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Обработать exchange согласно логике процессора. Читает body / properties, мутирует exchange, выбрасывает exceptions для error handling pipeline."""
        if not await self.auth_check(exchange, action="read"):
            return
        import io

        body = exchange.in_message.body
        if not isinstance(body, bytes):
            exchange.fail("image_resize expects bytes")
            return

        def _resize() -> bytes:
            # Единая безопасная точка загрузки изображения (ADR-0388):
            # лимит пикселей, allowlist растровых форматов и понятная
            # доменная ошибка вместо traceback'а Pillow.
            # ``open_image`` гарантирует .close() даже при исключении в
            # resize/save. PIL держит reference на underlying file пока
            # Image жив; при больших batch'ах это приводит к
            # file-descriptor leak.
            with open_image(body) as src:
                if self._width and self._height:
                    resized = src.resize((self._width, self._height))
                elif self._width:
                    ratio = self._width / src.width
                    resized = src.resize((self._width, int(src.height * ratio)))
                elif self._height:
                    ratio = self._height / src.height
                    resized = src.resize((int(src.width * ratio), self._height))
                else:
                    resized = src.copy()
                buf = io.BytesIO()
                # ADR-0406: Pillow 13 больше не обрезает значения mode "I"
                # (32-битный int) при сохранении в PNG — вместо этого
                # OSError. Конвертируем в "I;16" (16 бит на канал — как
                # делал Pillow 12) явно, чтобы 32-битный TIFF не падал.
                if self._format == "PNG" and getattr(resized, "mode", None) == "I":
                    resized = resized.convert("I;16")
                resized.save(buf, format=self._format)
            return buf.getvalue()

        try:
            result = await asyncio.to_thread(_resize)
        except UnsafeImageError as exc:
            # Отклонено политикой безопасной загрузки (ADR-0388):
            # понятная ошибка шага вместо «хиры»-трассировки.
            exchange.fail(str(exc))
            return
        except ImportError:
            exchange.fail("Pillow not installed: pip install Pillow")
            return
        exchange.set_out(body=result, headers=dict(exchange.in_message.headers))
        # Observability trace.
        exchange.set_property("image_resized", True)
        exchange.set_property("image_format", self._format)

    def to_spec(self) -> dict[str, Any] | None:
        """Сериализовать конфигурацию процессора в dict. Возвращает None для non-serializable runtime state."""
        spec: dict[str, Any] = {}
        if self._width is not None:
            spec["width"] = self._width
        if self._height is not None:
            spec["height"] = self._height
        if self._format != "PNG":
            spec["output_format"] = self._format
        return {"image_resize": spec}
