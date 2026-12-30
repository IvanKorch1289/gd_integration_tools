"""Выборка одной сущности с joined-коллекцией на реальном PostgreSQL.

Паттерн базового ``SQLAlchemyRepository.update``: ``select`` модели с
``lazy="joined"``-коллекцией дублирует строки, и без ``unique()`` запрос
роняется ``InvalidRequestError`` — так ломались изменение и получение
заказов с файлами (F-23).

Каждый тест строит собственный движок поверх URL сессионной фикстуры:
пул соединений привязан к event loop'у теста, и общий пул фикстуры не
должен переходить между тестами с разными циклами.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from extensions.core_entities.files.domain.models import File
from extensions.core_entities.orderkinds.domain.models import OrderKind
from extensions.core_entities.orders.domain.models import Order
from extensions.core_entities.orders.schemas.route import OrderSchemaOut
from src.backend.core.utils.converters import transfer_model_to_schema
from src.backend.infrastructure.repositories.base.helpers import RepositoryHelper

pytestmark = [pytest.mark.integration, pytest.mark.postgres, pytest.mark.timeout(180)]


class TestSelectOneWithJoinedCollection:
    """Паттерн update-выборки одной сущности с полной коллекцией."""

    async def test_unique_scalar_one_or_none_returns_entity_with_full_collection(
        self, pg_engine_with_alembic
    ) -> None:
        engine = create_async_engine(pg_engine_with_alembic.url)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        try:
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

                result = await session.execute(
                    select(Order).where(Order.id == order.id)
                )
                fetched = result.unique().scalar_one_or_none()

            assert fetched is not None
            assert fetched.id == order.id
            assert len(fetched.files) == 3
        finally:
            await engine.dispose()


class TestAddTransferWithRelationships:
    """Создание через хелпер репозитория и перенос в схему после закрытия сессии.

    Схема ответа читает ``order_kind``/``files`` через ``from_attributes`` —
    непрогруженные связи у detached-объекта роняли перенос
    (DetachedInstanceError) и создание заказа отвечало 500 при записанной
    строке.
    """

    async def test_prepare_and_save_loads_relationships_for_schema_transfer(
        self, pg_engine_with_alembic
    ) -> None:
        engine = create_async_engine(pg_engine_with_alembic.url)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with maker() as session:
                kind = OrderKind(name="kind-transfer-probe", skb_uuid="probe-uuid-2")
                session.add(kind)
                await session.flush()

                helper: RepositoryHelper[Order] = RepositoryHelper(
                    model=Order, main_class=Order, load_joined_models=True
                )
                obj = await helper._prepare_and_save_object(
                    session,
                    data={
                        "order_kind_id": kind.id,
                        "pledge_gd_id": 7,
                        "pledge_cadastral_number": "77:01:0001:777",
                        "email_for_answer": "probe2@example.com",
                        "tenant_id": "default",
                    },
                )
                await session.commit()

            # Сессия закрыта — объект detached; перенос в схему не должен падать.
            schema = transfer_model_to_schema(obj, OrderSchemaOut, from_attributes=True)
            assert schema.order_kind is not None
            assert schema.order_kind.name == "kind-transfer-probe"
            assert schema.files == []
        finally:
            await engine.dispose()
