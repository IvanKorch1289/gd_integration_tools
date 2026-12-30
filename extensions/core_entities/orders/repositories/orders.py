"""Репозиторий Order (R-V15-16 →, R-V110-01).

Каноническое расположение в V11 plugin layout. Зависит от
``get_order_kind_repo()`` — прямой импорт из соседнего extension
``extensions.core_entities.orderkinds.repositories.orderkinds``.
(R-V110-01): удалён устаревший shim в infrastructure.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from extensions.core_entities.orderkinds.repositories.orderkinds import (
    get_order_kind_repo,
)
from extensions.core_entities.orders.domain.models import Order
from src.backend.core.api import (
    NotFoundError,
    SQLAlchemyRepository,
    main_session_manager,
)
from src.backend.core.errors import UnprocessableError

__all__ = ("OrderRepository", "get_order_repo")


class OrderRepository(SQLAlchemyRepository):
    """Репозиторий для таблицы заказов (Order)."""

    class HelperMethods(SQLAlchemyRepository.HelperMethods):
        """Вспомогательные методы валидации order_kind_id."""

        async def _validate_order_kind(self, data: dict[str, Any]) -> dict[str, Any]:
            """Проверяет ``order_kind_id`` по числовому ``id`` вида запроса.

            Поле объявлено ``int`` в схеме входа; поиск вида заказа шёл по
            строковой колонке ``skb_uuid`` и падал на сравнении varchar с
            integer, а при отсутствии поля — на ``KeyError``.

            Args:
                data: Данные заказа; ``order_kind_id`` — числовой ``id``
                    вида запроса.

            Returns:
                Обновлённые данные с подтверждённым ``order_kind_id``.

            Raises:
                UnprocessableError: ``order_kind_id`` отсутствует (422 — поле
                    обязательное, колонка NOT NULL).
                NotFoundError: вид заказа не найден.
            """
            kind_id = data.get("order_kind_id")
            if kind_id is None:
                raise UnprocessableError(message="order_kind_id is required")
            kind = await self.order_kind_repo.get(  # type: ignore[attr-defined]
                key="id", value=kind_id
            )
            if not kind:
                raise NotFoundError(message="Order kind not found")
            data["order_kind_id"] = kind.id
            return data

    def __init__(
        self,
        order_kind_repo: SQLAlchemyRepository,
        model: Any = Order,
        load_joined_models: bool = True,
    ) -> None:
        """Инициализация репозитория.

        Args:
            order_kind_repo: Репозиторий для OrderKind (DI).
            model: Модель заказов.
            load_joined_models: Загружать ли связанные модели.
        """
        super().__init__(model=model, load_joined_models=load_joined_models)
        self.order_kind_repo = order_kind_repo
        self.helper.order_kind_repo = order_kind_repo  # type: ignore[attr-defined]

    @main_session_manager.connection()
    async def add(self, session: AsyncSession, data: dict[str, Any]) -> Order | None:
        """Создание заказа с валидацией kind."""
        data = await self.helper._validate_order_kind(data)  # type: ignore[attr-defined]
        return await super().add(data=data)

    @main_session_manager.connection()
    async def update(
        self,
        session: AsyncSession,
        key: str,
        value: Any,
        data: dict[str, Any],
        load_into_memory: bool = True,
    ) -> Order | None:
        """Обновление заказа.

        При ``key='skb_uuid'`` дополнительно перевалидируется kind.
        """
        if key == "skb_uuid":
            data = await self.helper._validate_order_kind(data)  # type: ignore[attr-defined]
        updated = await super().update(
            key=key, value=value, data=data, load_into_memory=load_into_memory
        )
        if not updated:
            raise NotFoundError(message="Order not found")
        return updated


_order_repo_instance: OrderRepository | None = None


def get_order_repo() -> OrderRepository:
    """Возвращает singleton экземпляр :class:`OrderRepository`."""
    global _order_repo_instance
    if _order_repo_instance is None:
        _order_repo_instance = OrderRepository(
            model=Order, load_joined_models=True, order_kind_repo=get_order_kind_repo()
        )
    return _order_repo_instance
