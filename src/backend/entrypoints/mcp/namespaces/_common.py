"""Общая механика namespace-MCP: регистрация actions как tools.

Namespace-модули (credit/analytics/system/ai) различаются набором префиксов,
именем namespace и опциями (``label`` для description, ``null_is_error``) —
листинг действий, schema-инъекция, authz-gate, разбор payload и dispatch
здесь. Модули делегируют сюда, сохраняя собственные
``register_*_tools``/``_register_*_tool`` (на них завязаны тесты и gateway).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastmcp import FastMCP


def register_namespaced_tools(
    mcp: FastMCP,
    *,
    prefixes: tuple[str, ...],
    register_one: Callable[[FastMCP, str], None],
) -> None:
    """Зарегистрировать все actions с заданными префиксами как MCP tools.

    Args:
        mcp: Экземпляр FastMCP.
        prefixes: Префиксы действий (``("credit.",)`` и т.п.).
        register_one: Регистратор одного action — функция модуля namespace
            (передаётся колбэком, чтобы оставаться патчимой в тестах).

    """
    from src.backend.core.api.extensions import action_handler_registry

    for action_name in action_handler_registry.list_actions():
        if action_name.startswith(prefixes):
            register_one(mcp, action_name)


def register_one_namespaced_tool(
    mcp: FastMCP,
    action_name: str,
    *,
    namespace: str,
    label: str | None = None,
    null_is_error: bool = False,
) -> None:
    """Зарегистрировать один action как MCP tool namespace.

    Schema-инъекция в ``mcp.tool`` — best-effort (совместимость версий
    fastmcp); обработчик: authz-gate → разбор payload → dispatch → JSON.

    Args:
        mcp: Экземпляр FastMCP.
        action_name: Полное имя action (``credit.score``).
        namespace: Имя namespace для меты команды (``meta.namespace``).
        label: Подпись namespace в description tool (default —
            ``namespace.capitalize()``; ``"AI"`` не выводится из ``"ai"``).
        null_is_error: Возвращать ``{"error": "action_returned_null"}``
            вместо JSON ``null`` при None-результате dispatch.

    """
    import inspect

    from src.backend.entrypoints.mcp.mcp_server import _action_input_schema_json
    from src.backend.schemas.invocation import ActionCommandSchema

    schema = _action_input_schema_json(action_name)

    tool_name = action_name.replace(".", "_")
    description = f"{label or namespace.capitalize()} namespace: {action_name}"

    tool_kwargs: dict[str, object] = {"name": tool_name, "description": description}
    if schema is not None:
        try:
            tool_sig = inspect.signature(mcp.tool)
            if "input_schema" in tool_sig.parameters:
                tool_kwargs["input_schema"] = schema
            elif "inputSchema" in tool_sig.parameters:
                tool_kwargs["inputSchema"] = schema
        except TypeError, ValueError:  # noqa: violation-check
            # Best-effort kwargs-инъекция: не все версии fastmcp принимают schema.
            pass

    @mcp.tool(**tool_kwargs)
    async def tool_handler(payload: str = "{}", _action: str = action_name) -> str:
        """Исполнить action через ActionHandlerRegistry и вернуть JSON."""
        import orjson

        from src.backend.core.api.extensions import action_handler_registry
        from src.backend.entrypoints.mcp.mcp_server import _check_mcp_tool_authz

        deny_reason = _check_mcp_tool_authz(_action)
        if deny_reason is not None:
            return orjson.dumps(
                {"error": "mcp.tool.denied", "action": _action, "reason": deny_reason}
            ).decode()

        try:
            parsed_payload = orjson.loads(payload) if payload else {}
        except orjson.JSONDecodeError, TypeError:
            parsed_payload = {"raw": payload}

        command = ActionCommandSchema(
            action=_action,
            payload=parsed_payload,
            meta={"source": "mcp", "namespace": namespace},  # type: ignore[arg-type]
        )

        try:
            result = await action_handler_registry.dispatch(command)
            if result is None and null_is_error:
                return orjson.dumps(
                    {"error": "action_returned_null", "action": _action}
                ).decode()
            if hasattr(result, "model_dump"):
                return orjson.dumps(result.model_dump(mode="json")).decode()
            return orjson.dumps(result).decode()
        except Exception as exc:
            return orjson.dumps({"error": str(exc)}).decode()
