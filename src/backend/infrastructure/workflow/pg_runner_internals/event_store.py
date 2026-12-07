"""Модуль отвечает за append-only event log workflow-инстансов в Postgres.

:class:`WorkflowEventStore` пишет события (``append`` с обновлением
``last_event_seq``), читает лог (``read_events``, ``latest_seq``) и атомарно
пишет snapshot состояния с событием ``snapshotted``. ``_find_last_snapshot``
ищет последний snapshot; ``_advisory_lock_key`` — ключ pg_advisory_lock.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.backend.core.domain.models.workflow_event import (
    WorkflowEvent,
    WorkflowEventType,
)
from src.backend.core.domain.models.workflow_instance import WorkflowInstance
from src.backend.infrastructure.database.session_manager import main_session_manager
from src.backend.infrastructure.workflow.pg_runner_internals.rows import (
    WorkflowEventRow,
)

# ─────────────────────────────── DTO ───────────────────────────────


# Убран @dataclass — custom __init__ + slots/frozen → super() TypeError
class WorkflowEventStore:
    """Append-only event store для durable workflows."""

    def __init__(self, session_manager: Any = None) -> None:
        self._sm = session_manager or main_session_manager

    async def append(
        self,
        workflow_id: UUID,
        event_type: WorkflowEventType,
        payload: dict[str, Any],
        step_name: str | None = None,
    ) -> int:
        """Добавить событие в log, вернуть его глобальный ``seq``."""
        async with self._sm.create_session() as session:
            async with self._sm.transaction(session):
                seq = await self._append_within_session(
                    session,
                    workflow_id=workflow_id,
                    event_type=event_type,
                    payload=payload,
                    step_name=step_name,
                )
        return seq

    async def append_within_session(
        self,
        session: AsyncSession,
        *,
        workflow_id: UUID,
        event_type: WorkflowEventType,
        payload: dict[str, Any],
        step_name: str | None = None,
    ) -> int:
        """Append в уже открытой сессии — для atomic-batch с header-updates."""
        return await self._append_within_session(
            session,
            workflow_id=workflow_id,
            event_type=event_type,
            payload=payload,
            step_name=step_name,
        )

    async def _append_within_session(
        self,
        session: AsyncSession,
        *,
        workflow_id: UUID,
        event_type: WorkflowEventType,
        payload: dict[str, Any],
        step_name: str | None,
    ) -> int:
        event = WorkflowEvent(
            workflow_id=workflow_id,
            event_type=event_type,
            payload=dict(payload),
            step_name=step_name,
        )
        session.add(event)
        await session.flush()

        seq = int(event.id)
        await session.execute(
            update(WorkflowInstance)
            .where(WorkflowInstance.id == workflow_id)
            .values(last_event_seq=seq, updated_at=datetime.now(UTC))
        )
        return seq

    async def read_events(
        self, workflow_id: UUID, after_seq: int = 0, limit: int = 1000
    ) -> list[WorkflowEventRow]:
        """Читает события ``seq > after_seq`` в порядке возрастания."""
        async with self._sm.create_session() as session:
            stmt = (
                select(WorkflowEvent)
                .where(WorkflowEvent.workflow_id == workflow_id)
                .where(WorkflowEvent.id > after_seq)
                .order_by(WorkflowEvent.id.asc())
                .limit(limit)
            )
            result = await session.execute(stmt)
            rows = result.scalars().all()
            return [WorkflowEventRow.from_orm(r) for r in rows]

    async def latest_seq(self, workflow_id: UUID) -> int:
        """Возвращает ``max(seq)`` для workflow. ``0`` если событий нет."""
        async with self._sm.create_session() as session:
            stmt = select(func.max(WorkflowEvent.id)).where(
                WorkflowEvent.workflow_id == workflow_id
            )
            result = await session.execute(stmt)
            value = result.scalar_one_or_none()
            return int(value) if value is not None else 0

    async def snapshot(
        self, workflow_id: UUID, state: dict[str, Any], at_seq: int
    ) -> None:
        """Фиксирует snapshot state + event ``snapshotted`` атомарно.

        Payload события ``snapshotted`` содержит сам дамп состояния —
        иначе replay из snapshot'а восстановил бы пустой state
        (ADR-0394).
        """
        async with self._sm.create_session() as session:
            async with self._sm.transaction(session):
                await session.execute(
                    update(WorkflowInstance)
                    .where(WorkflowInstance.id == workflow_id)
                    .values(snapshot_state=dict(state))
                )
                await self._append_within_session(
                    session,
                    workflow_id=workflow_id,
                    event_type=WorkflowEventType.snapshotted,
                    payload={"at_seq": at_seq, "state": dict(state)},
                    step_name=None,
                )


def _find_last_snapshot(events: list[WorkflowEventRow]) -> int | None:
    """Возвращает индекс последнего ``snapshotted`` события или ``None``."""
    for idx in range(len(events) - 1, -1, -1):
        if events[idx].event_type == WorkflowEventType.snapshotted:
            return idx
    return None


def _advisory_lock_key(workflow_id: UUID) -> int:
    """Детерминистический 64-bit int-ключ из UUID для pg_advisory_lock."""
    digest = hashlib.blake2b(workflow_id.bytes, digest_size=8).digest()
    return int.from_bytes(digest, "big", signed=False) & 0x7FFFFFFFFFFFFFFF
