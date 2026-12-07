"""Модуль отвечает за CRUD header-таблицы workflow_instances в Postgres.

:class:`WorkflowInstanceStore``: ``create`` (инстанс + событие ``created``
через ``WorkflowEventStore``), ``get``, ``count_by_status``, ``list_pending``
(готовые к обработке), ``update_status``, ``update_snapshot`` и lease-методы
``try_lock`` (advisory lock + UPDATE), ``renew_lock``, ``unlock``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.backend.core.domain.models.workflow_event import WorkflowEventType
from src.backend.core.domain.models.workflow_instance import (
    WorkflowInstance,
    WorkflowStatus,
)
from src.backend.infrastructure.database.session_manager import main_session_manager
from src.backend.infrastructure.workflow.pg_runner_internals.event_store import (
    WorkflowEventStore,
    _advisory_lock_key,
)
from src.backend.infrastructure.workflow.pg_runner_internals.rows import (
    WorkflowInstanceRow,
)

# ─────────────────────────────── DTO ───────────────────────────────


# Убран @dataclass — класс имеет custom __init__ + slots/frozen
# конфликтуют с custom __init__ (TypeError: super() obj not instance of type)
class WorkflowInstanceStore:
    """CRUD для header-таблицы ``workflow_instances``."""

    def __init__(
        self, session_manager: Any = None, event_store: WorkflowEventStore | None = None
    ) -> None:
        self._sm = session_manager or main_session_manager
        self._events = event_store or WorkflowEventStore(session_manager=self._sm)

    async def create(
        self,
        workflow_name: str,
        route_id: str,
        input_payload: dict[str, Any],
        tenant_id: str | None = None,
    ) -> UUID:
        """Создаёт инстанс + append ``created`` event атомарно."""
        instance_id = uuid4()
        resolved_tenant = tenant_id or "default"

        async with self._sm.create_session() as session:
            async with self._sm.transaction(session):
                instance = WorkflowInstance(
                    id=instance_id,
                    workflow_name=workflow_name,
                    route_id=route_id,
                    status=WorkflowStatus.pending,
                    current_version=1,
                    input_payload=dict(input_payload),
                    tenant_id=resolved_tenant,
                )
                session.add(instance)
                await session.flush()

                await self._events.append_within_session(
                    session,
                    workflow_id=instance_id,
                    event_type=WorkflowEventType.created,
                    payload={
                        "workflow_name": workflow_name,
                        "route_id": route_id,
                        "input": dict(input_payload),
                        "tenant_id": resolved_tenant,
                    },
                    step_name=None,
                )

        return instance_id

    async def get(self, workflow_id: UUID) -> WorkflowInstanceRow | None:
        """Возвращает header-запись инстанса или ``None``."""
        async with self._sm.create_session() as session:
            stmt = select(WorkflowInstance).where(WorkflowInstance.id == workflow_id)
            result = await session.execute(stmt)
            obj = result.scalar_one_or_none()
            return WorkflowInstanceRow.from_orm(obj) if obj is not None else None

    async def count_by_status(self) -> dict[str, int]:
        """Количество инстансов workflow'а по статусам (ADR-0439).

        Returns:
            Мапа ``{status: count}`` (пустой мап, если инстансов нет).

        """
        async with self._sm.create_session() as session:
            rows = await session.execute(
                select(WorkflowInstance.status, func.count()).group_by(
                    WorkflowInstance.status
                )
            )
            return {str(status): int(count) for status, count in rows.all()}

    async def list_pending(
        self, limit: int = 100, tenant_id: str | None = None
    ) -> list[WorkflowInstanceRow]:
        """Инстансы, готовые к обработке worker'ом."""
        now = datetime.now(UTC)
        eligible_statuses = (
            WorkflowStatus.pending,
            WorkflowStatus.running,
            WorkflowStatus.paused,
            WorkflowStatus.cancelling,
        )

        async with self._sm.create_session() as session:
            stmt = (
                select(WorkflowInstance)
                .where(WorkflowInstance.status.in_(eligible_statuses))
                .where(
                    or_(
                        WorkflowInstance.next_attempt_at.is_(None),
                        WorkflowInstance.next_attempt_at <= now,
                    )
                )
                .where(
                    or_(
                        WorkflowInstance.locked_until.is_(None),
                        WorkflowInstance.locked_until < now,
                    )
                )
                .order_by(WorkflowInstance.created_at.asc())
                .limit(limit)
            )
            if tenant_id is not None:
                stmt = stmt.where(WorkflowInstance.tenant_id == tenant_id)

            result = await session.execute(stmt)
            rows = result.scalars().all()
            return [WorkflowInstanceRow.from_orm(r) for r in rows]

    async def try_lock(self, workflow_id: UUID, worker_id: str, ttl_s: int) -> bool:
        """Кооперативная блокировка инстанса за worker'ом.

        Возвращает ``True`` только если lease действительно выдан: advisory
        lock — только защита от гонки, окончательное решение принимает
        UPDATE lease (ADR-0394). Если UPDATE не обновил ни одной строки
        (lease держит другой worker) — возвращается ``False``.
        """
        lock_key = _advisory_lock_key(workflow_id)
        locked_until = datetime.now(UTC) + timedelta(seconds=ttl_s)

        async with self._sm.create_session() as session:
            async with self._sm.transaction(session):
                lock_result = await session.execute(
                    text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": lock_key}
                )
                acquired = bool(lock_result.scalar())
                if not acquired:
                    return False

                update_result = await session.execute(
                    update(WorkflowInstance)
                    .where(WorkflowInstance.id == workflow_id)
                    .where(
                        or_(
                            WorkflowInstance.locked_until.is_(None),
                            WorkflowInstance.locked_until < datetime.now(UTC),
                        )
                    )
                    .values(locked_by=worker_id, locked_until=locked_until)
                )
                if update_result.rowcount == 0:
                    # Lease занят другим worker'ом — двойное исполнение
                    # шага недопустимо.
                    return False
        return True

    async def renew_lock(self, workflow_id: UUID, worker_id: str, ttl_s: int) -> bool:
        """Продлевает lease инстанса (heartbeat во время долгого шага).

        Args:
            workflow_id: UUID инстанса.
            worker_id: Владелец lease.
            ttl_s: Новый TTL lease в секундах.

        Returns:
            ``True`` если lease продлён, ``False`` если он уже чужой.

        """
        locked_until = datetime.now(UTC) + timedelta(seconds=ttl_s)
        async with self._sm.create_session() as session:
            async with self._sm.transaction(session):
                result = await session.execute(
                    update(WorkflowInstance)
                    .where(WorkflowInstance.id == workflow_id)
                    .where(WorkflowInstance.locked_by == worker_id)
                    .values(locked_until=locked_until)
                )
                return result.rowcount > 0

    async def unlock(self, workflow_id: UUID, worker_id: str) -> None:
        """Снимает lease-блокировку с инстанса."""
        async with self._sm.create_session() as session:
            async with self._sm.transaction(session):
                await session.execute(
                    update(WorkflowInstance)
                    .where(
                        and_(
                            WorkflowInstance.id == workflow_id,
                            WorkflowInstance.locked_by == worker_id,
                        )
                    )
                    .values(locked_by=None, locked_until=None)
                )

    async def update_snapshot(
        self, workflow_id: UUID, snapshot: dict[str, Any]
    ) -> bool:
        """Сохранить снимок состояния инстанса (ADR-0435 — checkpoint'ы).

        Используется activity'ю ``workflow.checkpoint.put``: явный checkpoint
        workflow сохраняется в колонке ``exchange_snapshot``, чтобы после
        рестарта/continue_as_new можно было продолжить с последнего
        известного состояния.

        Args:
            workflow_id: UUID инстанса workflow'а.
            snapshot: Снимок состояния (произвольный mapping).

        Returns:
            ``True`` если инстанс найден и обновлён, ``False`` — если нет.

        """
        async with self._sm.create_session() as session:
            async with self._sm.transaction(session):
                current = await session.execute(
                    select(WorkflowInstance.exchange_snapshot).where(
                        WorkflowInstance.id == workflow_id
                    )
                )
                row = current.first()
                if row is None:
                    return False
                stored = row[0] if isinstance(row[0], dict) else {}
                # Merge, а не replace: runner пишет в тот же снимок свои поля
                # (ошибка/счётчики) — слепой replace затирал бы их.
                merged = {**stored, **snapshot}
                await session.execute(
                    update(WorkflowInstance)
                    .where(WorkflowInstance.id == workflow_id)
                    .values(exchange_snapshot=merged)
                )
                return True

    async def update_status(
        self,
        workflow_id: UUID,
        status: WorkflowStatus,
        next_attempt_at: datetime | None = None,
        error: str | None = None,
    ) -> None:
        """Обновить статус инстанса (terminal — выставит ``finished_at``)."""
        terminal = {
            WorkflowStatus.succeeded,
            WorkflowStatus.failed,
            WorkflowStatus.cancelled,
        }

        values: dict[str, Any] = {"status": status}
        if next_attempt_at is not None:
            values["next_attempt_at"] = next_attempt_at
        if status in terminal:
            values["finished_at"] = datetime.now(UTC)

        async with self._sm.create_session() as session:
            async with self._sm.transaction(session):
                if error is not None:
                    await self._merge_error_into_snapshot(
                        session, workflow_id=workflow_id, error=error
                    )
                await session.execute(
                    update(WorkflowInstance)
                    .where(WorkflowInstance.id == workflow_id)
                    .values(**values)
                )

    @staticmethod
    async def _merge_error_into_snapshot(
        session: AsyncSession, *, workflow_id: UUID, error: str
    ) -> None:
        """Подмешать ``last_error`` в ``snapshot_state`` без затирания ключей."""
        stmt = select(WorkflowInstance.snapshot_state).where(
            WorkflowInstance.id == workflow_id
        )
        result = await session.execute(stmt)
        snapshot = result.scalar_one_or_none() or {}
        merged = dict(snapshot)
        merged["last_error"] = error[:2048]
        await session.execute(
            update(WorkflowInstance)
            .where(WorkflowInstance.id == workflow_id)
            .values(snapshot_state=merged)
        )
