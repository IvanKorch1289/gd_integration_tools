"""Выравнивание схемы с целевыми метаданными: комментарий workflow_state, уникальность orderfiles

Revision ID: c4f8a2d6b9e1
Revises: 9a761d1f1695
Create Date: 2026-12-24 17:30:00.000000

* ``orderfiles`` — снято ограничение ``uq_order_file``: уникальность
  ``(order_id, file_id)`` уже обеспечена первичным ключом на тех же колонках,
  отдельное ограничение держит второй уникальный индекс. Модель это
  объявление больше не содержит.
* ``workflow_state`` — комментарий таблицы описывает её назначение.

После миграции ``alembic check`` не находит расхождений между базой и
целевыми метаданными.
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "c4f8a2d6b9e1"
down_revision: Union[str, None] = "9a761d1f1695"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: Комментарий таблицы на момент до этой миграции (возвращается в downgrade).
_PREVIOUS_WORKFLOW_STATE_COMMENT = (
    "Sprint 21 W8 — saga state persistence (B-05 closure, ADR-NEW-14)"
)
_WORKFLOW_STATE_COMMENT = (
    "Состояние выполнения saga: текущий шаг, компенсации, результат"
)

#: Условное добавление уникальности: на базе, где ограничение уже есть,
#: безусловный ``ADD CONSTRAINT`` упал бы.
_ADD_ORDERFILES_UNIQUE = """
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


def _set_workflow_state_comment(comment: str) -> None:
    """``COMMENT ... IS`` не принимает bind-параметр: текст подставляется литералом."""
    op.execute(f"COMMENT ON TABLE workflow_state IS '{comment}'")  # noqa: S608 — текст из констант модуля


def upgrade() -> None:
    """Снять избыточную уникальность ``orderfiles`` и обновить комментарий."""
    # IF EXISTS: ограничение добавлялось условно, на части баз его нет.
    op.execute("ALTER TABLE orderfiles DROP CONSTRAINT IF EXISTS uq_order_file")
    _set_workflow_state_comment(_WORKFLOW_STATE_COMMENT)


def downgrade() -> None:
    """Вернуть уникальность ``orderfiles`` и прежний комментарий."""
    op.execute(_ADD_ORDERFILES_UNIQUE)
    _set_workflow_state_comment(_PREVIOUS_WORKFLOW_STATE_COMMENT)
