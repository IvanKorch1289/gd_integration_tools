"""Таблицы ядра, с которыми работают SQL-запросами, без ORM-модели.

Определения :class:`sqlalchemy.Table` описывают схему этих таблиц для
миграций: ``alembic check`` и автогенерация сравнивают их с базой наравне с
ORM-моделями. Запросы пишут владельцы таблиц (ссылки в docstring каждой);
эти объекты в запросах не участвуют.

Значения по умолчанию записаны в переносимом виде (без ``::jsonb`` и
``NOW()``), чтобы схема собиралась и через ``create_all`` в dev_light.
"""

from __future__ import annotations

from sqlalchemy import (
    CHAR,
    JSON,
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)

from src.backend.core.database.dialect_types import json_b, uuid_t

from .base import metadata

__all__ = ("audit_log_immutable", "dlq_inbox", "streaming_watermarks", "workflow_state")

#: Неизменяемый журнал аудита с HMAC-цепочкой; пишет и проверяет цепочку
#: :class:`src.backend.infrastructure.observability.immutable_audit.ImmutableAuditStore`.
audit_log_immutable = Table(
    "audit_log_immutable",
    metadata,
    Column("seq", BigInteger, primary_key=True, autoincrement=True),
    Column("actor", String(255), nullable=False),
    Column("action", String(255), nullable=False),
    Column("resource", String(500)),
    Column("outcome", String(32), nullable=False),
    Column("metadata", json_b(), nullable=False, server_default=text("'{}'")),
    Column("tenant_id", String(64)),
    Column("correlation_id", String(32)),
    Column("prev_hash", CHAR(64), nullable=False),
    # Два события с одинаковым HMAC — коллизия SHA-256 (невероятно) или
    # повтор записи.
    Column("event_hash", CHAR(64), nullable=False),
    Column(
        "occurred_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    CheckConstraint(
        "outcome IN ('success', 'failure', 'denied')",
        name="ck_audit_log_immutable_outcome",
    ),
    UniqueConstraint("event_hash", name="uq_audit_log_immutable_event_hash"),
    Index("ix_audit_log_immutable_action", "action"),
    Index("ix_audit_log_immutable_actor", "actor"),
    Index("ix_audit_log_immutable_correlation_id", "correlation_id"),
    Index("ix_audit_log_immutable_occurred_at", "occurred_at"),
    Index("ix_audit_log_immutable_tenant_id", "tenant_id"),
)

#: Сообщения, не доставленные после всех повторов; пишет
#: :mod:`src.backend.infrastructure.messaging.dlq.inbox_writer`.
dlq_inbox = Table(
    "dlq_inbox",
    metadata,
    Column("dlq_id", String(64), primary_key=True),
    Column("transport", String(64), nullable=False),
    Column("trace_id", String(128)),
    Column("tenant_id", String(128)),
    Column("route_id", String(256)),
    Column("original_payload", JSON),
    Column("error_class", String(256), nullable=False),
    Column("error_message", Text, nullable=False),
    Column("reason", String(64), nullable=False, server_default=text("'unexpected'")),
    Column("retry_count", Integer, nullable=False, server_default=text("0")),
    Column(
        "first_failed_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    Column(
        "last_failed_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    Column("metadata", JSON),
    Index("ix_dlq_inbox_route_id", "route_id"),
    Index("ix_dlq_inbox_tenant_id", "tenant_id"),
    Index("ix_dlq_inbox_transport_last_failed", "transport", "last_failed_at"),
)

#: Состояние выполнения saga (шаг, компенсации, результат); читает и пишет
#: :mod:`src.backend.infrastructure.workflow.saga_state`.
workflow_state = Table(
    "workflow_state",
    metadata,
    Column("id", uuid_t(), primary_key=True),
    Column("workflow_id", uuid_t(), nullable=False),
    Column("run_id", String(64), nullable=False),
    Column("step_index", BigInteger, nullable=False, server_default=text("0")),
    Column(
        "compensating_actions", json_b(), nullable=False, server_default=text("'[]'")
    ),
    Column("state", String(32), nullable=False, server_default=text("'running'")),
    Column("result_payload", json_b()),
    Column("error_message", String(2048)),
    Column("tenant_id", String(64), nullable=False, server_default=text("'default'")),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    UniqueConstraint("workflow_id", "run_id", name="uq_workflow_state_workflow_run"),
    Index("ix_workflow_state_workflow_id", "workflow_id"),
    Index("ix_workflow_state_run_id", "run_id"),
    Index("ix_workflow_state_tenant_id", "tenant_id"),
    Index("ix_workflow_state_state_tenant", "state", "tenant_id"),
    comment="Состояние выполнения saga: текущий шаг, компенсации, результат",
)

#: Водяные знаки потоковых маршрутов; читает и пишет
#: :mod:`src.backend.infrastructure.watermark.postgres_store`.
streaming_watermarks = Table(
    "streaming_watermarks",
    metadata,
    Column("route_id", Text, primary_key=True),
    Column("processor_name", Text, primary_key=True),
    Column("current_watermark", Float, nullable=False),
    Column("advanced_at", Float, nullable=False),
    Column("late_events_total", BigInteger, nullable=False, server_default=text("0")),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
)
