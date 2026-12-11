"""DSL processor ``to`` — декларация ответа ветки внутри steps.

Форма ``- to: {response: {code, body, headers}}`` в blueprint'ах:
устанавливает out_message (строки ``${expr}`` в body рендерятся через
``_resolve``). Финальная топ-секция ``to:`` маршрута имеет приоритет
(ADR-0349 response-binding).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.backend.dsl.engine.processors.base import BaseProcessor

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange

__all__ = ("RespondProcessor",)


def _render(exchange: Exchange[Any], node: Any) -> Any:
    """Рекурсивный рендер шаблона; ссылки — только на ``body.*``.

    Ответ уходит клиенту: ``${properties.auth_token}`` / bare-``${...}``
    (properties) / ``${header.*}`` отражали бы sensitive-данные наружу
    в обход PII-маскирования — такие namespace'ы отклоняются. Что считать
    ссылкой — ровно reference-множество общего резолвера
    (``${...}``-форма и dotted-префиксы/имена ``body``/``properties``):
    bare-слова «header»/«result» — literal, как и везде в DSL. Топ-секция
    маршрута ``to:`` (ADR-0349) рендерится другим кодом и не затронута.
    """
    from src.backend.dsl.engine.processors.entity._resolve_helper import (
        resolve_template,
    )

    if isinstance(node, str):
        if node.startswith("${") and node.endswith("}"):
            expr: str | None = node[2:-1]
        elif node.startswith(
            ("body.", "properties.", "header.", "result.")
        ) or node in ("body", "properties"):
            # dotted-префиксы и голые body/properties — ссылки и без ${}
            # (как в resolve_path_or_literal); голые header/result — literal
            expr = node
        else:
            return node  # literal без ссылки на exchange
        if expr != "body" and not expr.startswith("body."):
            raise PermissionError(
                f"to.response: ссылка {node!r} вне namespace body.* — "
                "ответ клиенту не может читать properties/header/result"
            )
        return resolve_template(exchange, node)
    if isinstance(node, dict):
        return {key: _render(exchange, val) for key, val in node.items()}
    if isinstance(node, list):
        return [_render(exchange, item) for item in node]
    return node


class RespondProcessor(BaseProcessor):
    """Установить ответ (код/body/headers) из декларации ``to.response``."""

    def __init__(self, *, response: dict[str, Any], name: str | None = None) -> None:
        super().__init__(name=name or "respond")
        self._response = response

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Отрендерить и записать ответ в out_message/property."""
        # оба рендера — до мутации exchange: отказ в headers не оставлял
        # бы наполовину применённый ответ
        try:
            rendered_body = _render(exchange, self._response.get("body"))
            headers = self._response.get("headers")
            rendered_headers = _render(exchange, headers) if headers else None
        except PermissionError as exc:
            exchange.fail(f"respond: {exc}")
            return
        out = exchange.out_message or type(exchange.in_message)()
        out.body = rendered_body
        exchange.out_message = out
        code = self._response.get("code")
        if code is not None:
            exchange.set_property("response_code", code)
        if rendered_headers is not None:
            exchange.set_property("response_headers", rendered_headers)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {"to": {"response": dict(self._response)}}
