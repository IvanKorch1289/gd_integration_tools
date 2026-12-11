"""Entity upsert/bulk_create/assign_group — расширение entity-CRUD глаголов.

``upsert`` — сервис сущности должен поддерживать одноимённый метод
(BaseExtensions-контракт: add/create/update/upsert). ``key_field`` —
валидация наличия ключа в payload до dispatch (fail-fast).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.backend.dsl.engine.processors.base import BaseProcessor

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange

__all__ = ("AssignGroupProcessor", "EntityBulkCreateProcessor", "EntityUpsertProcessor")


class EntityUpsertProcessor(BaseProcessor):
    """Upsert сущности через action ``<entity>.upsert`` (по ``key_field``)."""

    def __init__(
        self,
        *,
        entity: str,
        key_field: str,
        payload_from: str = "body",
        result_property: str = "action_result",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"{entity}.upsert")
        self._entity = entity
        self._key_field = key_field
        self._payload_from = payload_from
        self._result_property = result_property

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Проверить ключ, диспетчеризовать upsert."""
        from src.backend.core.logging import get_logger
        from src.backend.dsl.engine.processors.entity._resolve_helper import (
            resolve_template,
        )

        # payload_from: dotted-путь ИЛИ dict-шаблон blueprint'а с ${...}-values
        payload = resolve_template(exchange, self._payload_from)
        if not isinstance(payload, dict):
            exchange.fail(
                f"EntityUpsertProcessor: payload {self._payload_from!r} не dict"
            )
            return
        if payload.get(self._key_field) is None:
            exchange.fail(
                f"EntityUpsertProcessor: ключ {self._key_field!r} отсутствует "
                f"в payload сущности {self._entity!r}"
            )
            return
        from src.backend.core.types.invocation_command import ActionCommandSchema

        command = ActionCommandSchema(action=f"{self._entity}.upsert", payload=payload)
        result = await context.action_registry.dispatch(command)
        if self._result_property.startswith("body."):
            # blueprint-форма ``to: body.<field>``
            self.set_result(exchange, self._result_property, result)
        else:
            exchange.set_property(self._result_property, result)
        if result is not None:
            exchange.out_message = exchange.out_message or type(exchange.in_message)()
            exchange.out_message.body = result
        get_logger("dsl.entity.upsert").debug(
            "entity upsert dispatched", extra={"entity": self._entity}
        )

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {
            "crud_upsert": {
                "entity": self._entity,
                "key_field": self._key_field,
                "payload_from": self._payload_from,
                "result_property": self._result_property,
            }
        }


class EntityBulkCreateProcessor(BaseProcessor):
    """Создать список записей через последовательный ``<entity>.create``.

    Использует только create-глагол (bulk-глагола в контракте сервисов
    нет). Частичный отказ останавливает пакет с ``exchange.fail``;
    созданные до отказа записи и строка-виновник публикуются в
    properties ``<result_property>_created`` / ``_failed_row`` — без них
    повтор вслепую дублировал бы уже созданное.
    """

    def __init__(
        self,
        *,
        entity: str,
        payload_from: str = "body",
        result_property: str = "action_result",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"{entity}.bulk_create")
        self._entity = entity
        self._payload_from = payload_from
        self._result_property = result_property

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Диспетчеризовать create для каждой записи из списка."""
        from src.backend.core.types.invocation_command import ActionCommandSchema
        from src.backend.dsl.engine.processors.entity._resolve_helper import _resolve

        rows = _resolve(exchange, self._payload_from)
        if not isinstance(rows, list):
            exchange.fail(
                f"EntityBulkCreateProcessor: payload {self._payload_from!r} не list"
            )
            return
        created: list[Any] = []

        def _publish_partial(failed_row: Any, reason: str) -> None:
            """Зафиксировать результат части пакета до fail."""
            exchange.set_property(f"{self._result_property}_created", created)
            exchange.set_property(f"{self._result_property}_failed_row", failed_row)
            exchange.fail(
                f"EntityBulkCreateProcessor: {reason} на записи "
                f"{len(created) + 1}/{len(rows)} (создано {len(created)}; см. "
                f"properties {self._result_property}_created/_failed_row)"
            )

        for row in rows:
            if not isinstance(row, dict):
                _publish_partial(row, f"запись не dict ({type(row).__name__})")
                return
            command = ActionCommandSchema(action=f"{self._entity}.create", payload=row)
            try:
                created.append(await context.action_registry.dispatch(command))
            except Exception as exc:  # noqa: BLE001 — partial-результат важнее типа
                _publish_partial(row, f"{type(exc).__name__}: {exc}")
                return
        exchange.set_property(self._result_property, created)
        exchange.out_message = exchange.out_message or type(exchange.in_message)()
        exchange.out_message.body = created

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {
            "crud_bulk_create": {
                "entity": self._entity,
                "payload_from": self._payload_from,
                "result_property": self._result_property,
            }
        }


class AssignGroupProcessor(BaseProcessor):
    """Назначить группу пользователю in-flight (SAML group-sync).

    Обновляет ``body.user.groups`` (+ audit-property ``groups_assigned``);
    персистенция — отдельным ``crud_upsert``-шагом (шаг намеренно без
    скрытой записи в БД).
    """

    def __init__(
        self,
        *,
        user_id_from: str = "body.user.id",
        group_from: str = "body.group",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "assign_group")
        self._user_id_from = user_id_from
        self._group_from = group_from

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Добавить группу в in-flight пользователя."""
        from src.backend.dsl.engine.processors.entity._resolve_helper import _resolve

        user_id = _resolve(exchange, self._user_id_from)
        group = _resolve(exchange, self._group_from)
        if user_id is None or group is None:
            exchange.fail(
                f"assign_group: user_id/group не разрешены ({user_id!r}, {group!r})"
            )
            return
        raw_body = exchange.in_message.body
        body: dict[str, Any] = dict(raw_body) if isinstance(raw_body, dict) else {}
        raw_user = body.get("user")
        user: dict[str, Any] = dict(raw_user) if isinstance(raw_user, dict) else {}
        groups = user.get("groups")
        if not isinstance(groups, list):
            groups = []
        if group not in groups:
            groups.append(group)
        user["groups"] = groups
        body["user"] = user
        exchange.in_message.body = body
        assigned = exchange.get_property("groups_assigned")
        assigned = list(assigned) if isinstance(assigned, list) else []
        assigned.append({"user_id": user_id, "group": group})
        exchange.set_property("groups_assigned", assigned)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {
            "assign_group": {
                "user_id_from": self._user_id_from,
                "group_from": self._group_from,
            }
        }
