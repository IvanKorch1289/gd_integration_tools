"""Функция ``input_schema_json()`` — JSON-Schema Pydantic-модели или ``None``.
Схема строится через ``TypeAdapter``; нужна MCP auto-export workflow
(``entrypoints/mcp/workflow_tools.py``). Ошибка интроспекции — ``None``.
"""

from __future__ import annotations

from typing import Any

from pydantic import TypeAdapter

# Типы для type-hints импортируются через TYPE_CHECKING, чтобы
# не нарушать layer policy (entrypoints → infrastructure запрещено).
# Runtime-доступ к классам — через core.di.providers (lazy importlib).

# ``WorkflowStatus`` нужен Pydantic'у на этапе построения
# схемы ``ListWorkflowsQuery`` (форвард-референс резолвится через
# модульный namespace), поэтому единожды резолвится через DI provider
# при импорте этого модуля. Это сохраняет статический check_layers.py
# чистым (нет AST-импорта infrastructure), но на runtime даёт
# конкретный enum.


def input_schema_json(schema: Any) -> dict[str, Any] | None:
    """Возвращает JSON-Schema Pydantic-модели или ``None``.

    Используется в MCP auto-export (``workflow_tools.py``) для
    формирования ``inputSchema`` MCP tool'а.
    """
    if schema is None:
        return None
    try:
        return TypeAdapter(schema).json_schema()
    except Exception as _:
        return None
