"""Валидация вида заказа при создании/изменении (F-23, причина создания).

Репозиторий ищет вид заказа по числовому ``id`` — раньше поиск шёл по строковой
колонке ``skb_uuid`` с integer-значением (asyncpg ProgrammingError), а при
отсутствии ``order_kind_id`` поднимался ``KeyError``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from extensions.core_entities.orders.domain.models import Order
from extensions.core_entities.orders.repositories.orders import OrderRepository
from src.backend.core.api import NotFoundError
from src.backend.core.errors import UnprocessableError


def _repo(kind: Any) -> OrderRepository:
    """Репозиторий заказов с заглушкой репозитория видов заказа."""
    order_kind_repo = SimpleNamespace()
    order_kind_repo.get = AsyncMock(return_value=kind)
    return OrderRepository(
        model=Order, load_joined_models=True, order_kind_repo=order_kind_repo
    )


@pytest.mark.asyncio
class TestValidateOrderKind:
    """_validate_order_kind ищет вид по ``id`` и явно отклоняет плохие данные."""

    async def test_looks_up_kind_by_numeric_id(self) -> None:
        repo = _repo(kind=SimpleNamespace(id=5))
        data = await repo.helper._validate_order_kind({"order_kind_id": 5})
        repo.helper.order_kind_repo.get.assert_awaited_once_with(  # type: ignore[attr-defined]
            key="id", value=5
        )
        assert data["order_kind_id"] == 5

    async def test_missing_order_kind_id_is_unprocessable(self) -> None:
        """Отсутствующее обязательное поле — 422, а не «ресурс не найден»."""
        repo = _repo(kind=None)
        with pytest.raises(UnprocessableError, match="order_kind_id is required"):
            await repo.helper._validate_order_kind({})
        repo.helper.order_kind_repo.get.assert_not_awaited()  # type: ignore[attr-defined]

    async def test_unknown_kind_raises_not_found(self) -> None:
        repo = _repo(kind=None)
        with pytest.raises(NotFoundError, match="Order kind not found"):
            await repo.helper._validate_order_kind({"order_kind_id": 999})
