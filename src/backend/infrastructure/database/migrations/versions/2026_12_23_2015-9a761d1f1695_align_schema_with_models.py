# flake8: noqa
"""align schema with models: DSL snapshots, scheduler run history, version tables

Revision ID: 9a761d1f1695
Revises: e2f3a4b5c6d7
Create Date: 2026-12-23 20:15:00.000000

Схема, собранная миграциями, отстала от моделей:

* ``dsl_snapshots.updated_at`` — колонка появилась в ``BaseModel`` после
  создания таблицы, ORM-вставка в таблицу на PostgreSQL невозможна;
* ``scheduler_run_history.lease_owner``, ``lease_until``, ``attempts`` —
  семантика lease добавлена в модель после создания таблицы;
* ``scheduler_run_history_version`` — таблица версий SQLAlchemy-Continuum
  для версионируемой модели не была создана;
* ``users_version``, ``orders_version``, ``files_version``,
  ``orderkinds_version`` — Continuum строит таблицу версий по текущим колонкам
  родителя, поэтому модель версии содержит ``tenant_id`` и ``tenant_id_mod``,
  появившиеся у родителя после его создания. Без этих колонок в схеме падает
  запись версии, а с ней — вставка и обновление пользователя, заказа, файла
  и справочника;
* ``orderfiles`` — объявленная моделью уникальность ``(order_id, file_id)``.

История версий tenant-сущностей получает ту же RLS-политику, что и их
родительские таблицы. Существующим строкам версий присваивается
``tenant_id = 'default'`` — так же, как он был присвоен родительским строкам
при появлении колонки.

В dev_light расхождение не видно: схема строится через ``create_all`` по
моделям.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any, Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "9a761d1f1695"
down_revision: Union[str, None] = "e2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RUN_HISTORY = "scheduler_run_history"
RUN_HISTORY_VERSION = "scheduler_run_history_version"

#: Таблицы версий, которым модель Continuum добавила ``tenant_id``.
VERSION_TABLES_WITH_TENANT: tuple[str, ...] = (
    "files_version",
    "orderkinds_version",
    "orders_version",
    "users_version",
)

#: Ключ родителя в составном первичном ключе таблицы версий.
VERSION_TABLE_KEYS: dict[str, tuple[str, ...]] = {
    "files_version": ("id",),
    "orderfiles_version": ("order_id", "file_id"),
    "orderkinds_version": ("id",),
    "orders_version": ("id",),
    "users_version": ("id",),
}

_RLS_MIGRATION_MODULE = (
    "src.backend.infrastructure.database.migrations.versions."
    "2026_10_29_1200-e2f3a4b5c6d7_rls_all_tenant_tables"
)

#: Уникальность ``orderfiles (order_id, file_id)``, объявленная моделью. Корневая
#: миграция объявляет её в ``CREATE TABLE`` вместе с первичным ключом на тех же
#: колонках. PostgreSQL при создании таблицы оставляет от двух объявлений одно
#: ограничение — первичный ключ ``pk_orderfiles``; отдельного ``uq_order_file``
#: в схеме, собранной миграциями, нет. Здесь ограничение добавляется отдельным
#: ``ALTER TABLE`` — он создаёт вторую запись ограничения и второй индекс.
#: Добавление условно: на базе, где оно уже есть, безусловный ``ADD CONSTRAINT``
#: упал бы.
_ORDERFILES_UNIQUE = """
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_order_file'
          AND conrelid = 'orderfiles'::regclass
    ) THEN
        ALTER TABLE orderfiles
            ADD CONSTRAINT uq_order_file UNIQUE (order_id, file_id);
    END IF;
END
$$
"""


def _align_version_tables() -> None:
    """Довести таблицы версий до моделей Continuum.

    Индексы ``ix_<table>_pk_transaction_id`` и ``ix_<table>_pk_validity``
    Continuum создаёт при построении таблицы версий; в схеме они отсутствовали,
    потому что таблицы собраны миграциями вручную.

    """
    for table, key in VERSION_TABLE_KEYS.items():
        op.create_index(
            f"ix_{table}_pk_transaction_id",
            table,
            [*key, sa.literal_column("transaction_id DESC")],
            unique=False,
        )
        op.create_index(
            f"ix_{table}_pk_validity",
            table,
            [*key, "transaction_id", "end_transaction_id"],
            unique=False,
        )

    for table in VERSION_TABLES_WITH_TENANT:
        op.add_column(
            table,
            sa.Column(
                "tenant_id", sa.String(length=64), autoincrement=False, nullable=True
            ),
        )
        op.add_column(
            table,
            sa.Column(
                "tenant_id_mod",
                sa.Boolean(),
                server_default=sa.text("false"),
                nullable=False,
            ),
        )
        op.create_index(
            op.f(f"ix_{table}_tenant_id"), table, ["tenant_id"], unique=False
        )
        # Строки версий созданы до появления tenant_id у родителей; родители
        # получили тогда 'default' — история следует за ними. Имя таблицы —
        # элемент фиксированного кортежа VERSION_TABLES_WITH_TENANT.
        op.execute(f"UPDATE {table} SET tenant_id = 'default' WHERE tenant_id IS NULL")

    op.execute(_ORDERFILES_UNIQUE)


def _unalign_version_tables() -> None:
    """Убрать добавленное таблицам версий (обратно :func:`_align_version_tables`)."""

    op.execute("ALTER TABLE orderfiles DROP CONSTRAINT IF EXISTS uq_order_file")
    for table in VERSION_TABLES_WITH_TENANT:
        op.drop_index(op.f(f"ix_{table}_tenant_id"), table_name=table)
        op.drop_column(table, "tenant_id_mod")
        op.drop_column(table, "tenant_id")
    for table in VERSION_TABLE_KEYS:
        op.drop_index(f"ix_{table}_pk_validity", table_name=table)
        op.drop_index(f"ix_{table}_pk_transaction_id", table_name=table)


def _rls() -> Any:
    """Модуль RLS-миграции: включение политики на отложенных таблицах.

    Имя файла миграции содержит дефисы — статический импорт невозможен.

    """

    return import_module(_RLS_MIGRATION_MODULE)


def upgrade() -> None:
    """Добавить недостающие колонки, индексы, таблицу версий и RLS истории версий."""
    # Значение по умолчанию нужно только существующим строкам: модель
    # заполняет колонку на стороне ORM и server_default не объявляет.
    op.add_column(
        "dsl_snapshots",
        sa.Column(
            "updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
    )
    op.alter_column("dsl_snapshots", "updated_at", server_default=None)

    op.add_column(
        RUN_HISTORY, sa.Column("lease_owner", sa.String(length=128), nullable=True)
    )
    op.add_column(
        RUN_HISTORY, sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        RUN_HISTORY,
        sa.Column(
            "attempts", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
    )
    op.alter_column(RUN_HISTORY, "attempts", server_default=None)
    op.create_index(
        op.f("ix_scheduler_run_history_lease_owner"), RUN_HISTORY, ["lease_owner"]
    )
    op.create_index(
        op.f("ix_scheduler_run_history_lease_until"), RUN_HISTORY, ["lease_until"]
    )

    op.create_table(
        RUN_HISTORY_VERSION,
        sa.Column("job_id", sa.String(length=255), autoincrement=False, nullable=True),
        sa.Column(
            "scheduled_for",
            sa.DateTime(timezone=True),
            autoincrement=False,
            nullable=True,
        ),
        sa.Column("status", sa.String(length=16), autoincrement=False, nullable=True),
        sa.Column(
            "tenant_id", sa.String(length=64), autoincrement=False, nullable=True
        ),
        sa.Column(
            "correlation_id", sa.String(length=64), autoincrement=False, nullable=True
        ),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), autoincrement=False, nullable=True
        ),
        sa.Column(
            "finished_at",
            sa.DateTime(timezone=True),
            autoincrement=False,
            nullable=True,
        ),
        sa.Column("error", sa.String(length=1024), autoincrement=False, nullable=True),
        sa.Column(
            "lease_owner", sa.String(length=128), autoincrement=False, nullable=True
        ),
        sa.Column(
            "lease_until",
            sa.DateTime(timezone=True),
            autoincrement=False,
            nullable=True,
        ),
        sa.Column("attempts", sa.Integer(), autoincrement=False, nullable=True),
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("created_at", sa.DateTime(), autoincrement=False, nullable=True),
        sa.Column("updated_at", sa.DateTime(), autoincrement=False, nullable=True),
        sa.Column(
            "transaction_id", sa.BigInteger(), autoincrement=False, nullable=False
        ),
        sa.Column("end_transaction_id", sa.BigInteger(), nullable=True),
        sa.Column("operation_type", sa.SmallInteger(), nullable=False),
        sa.Column(
            "job_id_mod", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "scheduled_for_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "status_mod", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "tenant_id_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "correlation_id_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "started_at_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "finished_at_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "error_mod", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "lease_owner_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "lease_until_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "attempts_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "created_at_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "updated_at_mod",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "id", "transaction_id", name=op.f("pk_scheduler_run_history_version")
        ),
    )
    for column in (
        "end_transaction_id",
        "job_id",
        "lease_owner",
        "lease_until",
        "operation_type",
        "status",
        "tenant_id",
        "transaction_id",
    ):
        op.create_index(
            op.f(f"ix_{RUN_HISTORY_VERSION}_{column}"), RUN_HISTORY_VERSION, [column]
        )
    op.create_index(
        "ix_scheduler_run_history_version_pk_transaction_id",
        RUN_HISTORY_VERSION,
        ["id", sa.literal_column("transaction_id DESC")],
    )
    op.create_index(
        "ix_scheduler_run_history_version_pk_validity",
        RUN_HISTORY_VERSION,
        ["id", "transaction_id", "end_transaction_id"],
    )

    _align_version_tables()

    op.create_table_comment(
        "workflow_events", "Append-only event log для durable workflows"
    )
    op.create_table_comment("workflow_instances", "Durable workflow instances")

    _rls().enable_deferred()


def downgrade() -> None:
    """Убрать добавленное: RLS истории версий, колонки, индексы, таблицу версий."""
    _rls().disable_deferred()

    op.drop_table_comment("workflow_instances")
    op.drop_table_comment("workflow_events")

    _unalign_version_tables()

    op.drop_table(RUN_HISTORY_VERSION)
    op.drop_index(op.f("ix_scheduler_run_history_lease_until"), table_name=RUN_HISTORY)
    op.drop_index(op.f("ix_scheduler_run_history_lease_owner"), table_name=RUN_HISTORY)
    op.drop_column(RUN_HISTORY, "attempts")
    op.drop_column(RUN_HISTORY, "lease_until")
    op.drop_column(RUN_HISTORY, "lease_owner")
    op.drop_column("dsl_snapshots", "updated_at")
