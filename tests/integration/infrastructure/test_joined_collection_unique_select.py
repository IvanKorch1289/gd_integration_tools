"""Выборка одной сущности с joined-коллекцией на реальном PostgreSQL.

Паттерн базового ``SQLAlchemyRepository.update``: ``select`` модели с
``lazy="joined"``-коллекцией дублирует строки, и без ``unique()`` запрос
роняется ``InvalidRequestError`` — так ломались изменение и получение
заказов с файлами (F-23).
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from extensions.core_entities.files.domain.models import File
from extensions.core_entities.orderkinds.domain.models import OrderKind
from extensions.core_entities.orders.domain.models import Order

pytestmark = [pytest.mark.integration, pytest.mark.postgres, pytest.mark.timeout(180)]


class TestSelectOneWithJoinedCollection:
    """Паттерн update-выборки одной сущности с полной коллекцией."""

    async def test_unique_scalar_one_or_none_returns_entity_with_full_collection(
        self, pg_engine_with_alembic
    ) -> None:
        maker = async_sessionmaker(pg_engine_with_alembic, expire_on_commit=False)
        async with maker() as session:
            kind = OrderKind(name="kind-unique-probe", skb_uuid="probe-uuid-1")
            session.add(kind)
            await session.flush()

            order = Order(
                order_kind_id=kind.id,
                pledge_gd_id=1,
                pledge_cadastral_number="77:01:0001:123",
                email_for_answer="probe@example.com",
                tenant_id="default",
            )
            order.files = [
                File(name=f"probe-{i}.pdf", tenant_id="default") for i in range(3)
            ]
            session.add(order)
            await session.commit()

            result = await session.execute(select(Order).where(Order.id == order.id))
            fetched = result.unique().scalar_one_or_none()

        assert fetched is not None
        assert fetched.id == order.id
        assert len(fetched.files) == 3
