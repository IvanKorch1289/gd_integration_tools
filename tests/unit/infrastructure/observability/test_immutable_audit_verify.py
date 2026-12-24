"""Unit-тесты ``ImmutableAuditStore.verify``: проверка цепочки пачками.

Сессия подменяется: SQL различается по bind-параметрам (окно — ``lo``/``limit``,
якорь — ``s``), поэтому тесты не требуют PostgreSQL.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import pytest

from src.backend.infrastructure.observability import immutable_audit
from src.backend.infrastructure.observability.immutable_audit import (
    _GENESIS_HASH,
    ImmutableAuditStore,
)

pytestmark = pytest.mark.unit

_OCCURRED_AT = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)

_Row = tuple[Any, ...]


def _event(actor: str) -> dict[str, Any]:
    return {
        "actor": actor,
        "action": "transfer.create",
        "resource": "transfer",
        "outcome": "ok",
        "metadata": {},
        "tenant_id": "default",
        "correlation_id": None,
        "occurred_at": _OCCURRED_AT.isoformat(),
    }


def _row(store: ImmutableAuditStore, seq: int, prev_hash: str, actor: str) -> _Row:
    event_hash = store._hmac(store._canonical_json(_event(actor)), prev_hash)
    return (
        seq,
        actor,
        "transfer.create",
        "transfer",
        "ok",
        {},
        "default",
        None,
        prev_hash,
        event_hash,
        _OCCURRED_AT,
    )


def _chain(store: ImmutableAuditStore, size: int, *, start: int = 1) -> list[_Row]:
    rows: list[_Row] = []
    prev_hash = _GENESIS_HASH
    for seq in range(start, start + size):
        row = _row(store, seq, prev_hash, f"actor-{seq}")
        rows.append(row)
        prev_hash = row[9]
    return rows


class _FakeSession:
    """Отвечает на два запроса ``verify``: окно по seq и якорь диапазона."""

    def __init__(self, rows: list[_Row]) -> None:
        self._rows = rows
        self.window_queries = 0
        self.window_sizes: list[int] = []
        self.anchor_params: list[dict[str, Any]] = []
        self.mark: asyncio.Event | None = None
        self.mark_seen_before_second_window: bool | None = None

    async def execute(self, statement: Any, params: dict[str, Any]) -> _FakeResult:
        if "limit" in params:
            self.window_queries += 1
            if self.window_queries == 2:
                self.mark_seen_before_second_window = bool(
                    self.mark and self.mark.is_set()
                )
            upper = params.get("to_seq")
            window = [
                row
                for row in self._rows
                if row[0] >= params["lo"] and (upper is None or row[0] <= upper)
            ]
            window = window[: params["limit"]]
            self.window_sizes.append(len(window))
            return _FakeResult(window)
        self.anchor_params.append(dict(params))
        before = [row for row in self._rows if row[0] < params["s"]]
        return _FakeResult([(before[-1][9],)] if before else [])


class _FakeResult:
    def __init__(self, rows: list[_Row]) -> None:
        self._rows = rows

    def fetchall(self) -> list[_Row]:
        return self._rows

    def first(self) -> _Row | None:
        return self._rows[0] if self._rows else None


def _store(session: _FakeSession) -> ImmutableAuditStore:
    @asynccontextmanager
    async def factory() -> Iterator[_FakeSession]:
        yield session

    return ImmutableAuditStore(session_factory=factory, secret_key=b"test-secret")


@pytest.fixture
def batch_of_two(monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(immutable_audit, "_VERIFY_BATCH", 2)
    return 2


async def test_verify_reads_chain_in_batches_and_yields_between_them(
    batch_of_two: int,
) -> None:
    """Цепочка длиннее пачки проверяется целиком; между пачками loop свободен."""
    session = _FakeSession([])
    store = _store(session)
    session._rows = _chain(store, 5)
    session.mark = asyncio.Event()

    async def concurrently() -> None:
        session.mark.set()

    asyncio.create_task(concurrently())

    result = await store.verify()
    await asyncio.sleep(0)

    assert result.valid and result.total_checked == 5
    # Каждое окно читает пачку и одну строку сверх неё — признак продолжения.
    assert session.window_sizes == [3, 3, 1]
    assert session.mark_seen_before_second_window is True


async def test_verify_chain_of_exactly_one_batch_reads_single_window(
    batch_of_two: int,
) -> None:
    """Цепочка длиной ровно в пачку читается одним окном — без пустого продолжения."""
    session = _FakeSession([])
    store = _store(session)
    session._rows = _chain(store, batch_of_two)

    result = await store.verify()

    assert result.valid and result.total_checked == batch_of_two
    assert session.window_sizes == [batch_of_two]


async def test_verify_tampered_event_hash_in_later_batch_is_found(
    batch_of_two: int,
) -> None:
    """Отредактированная запись за пределами первой пачки обнаруживается."""
    session = _FakeSession([])
    store = _store(session)
    rows = _chain(store, 5)
    edited = list(rows[3])
    edited[4] = "failed"
    session._rows = [*rows[:3], tuple(edited), *rows[4:]]

    result = await store.verify()

    assert not result.valid
    assert result.first_broken_seq == 4
    assert result.total_checked == 3
    assert "event_hash mismatch" in result.details


async def test_verify_broken_link_is_found(batch_of_two: int) -> None:
    """Запись с чужим prev_hash (удаление или перестановка) обнаруживается."""
    session = _FakeSession([])
    store = _store(session)
    rows = _chain(store, 5)
    removed = list(rows[2])
    removed[8] = rows[0][9]
    session._rows = [*rows[:2], tuple(removed), *rows[3:]]

    result = await store.verify()

    assert not result.valid
    assert result.first_broken_seq == 3
    assert "prev_hash mismatch" in result.details


async def test_verify_range_is_anchored_to_last_row_before_it(
    batch_of_two: int,
) -> None:
    """Якорь диапазона — последняя запись перед ним, а не строго seq − 1."""
    session = _FakeSession([])
    store = _store(session)
    rows = _chain(store, 5)
    # В нумерации пропуск: за seq=2 следует seq=4.
    session._rows = [*rows[:2], _row(store, 4, rows[1][9], "actor-4")]

    result = await store.verify(from_seq=4)

    assert result.valid and result.total_checked == 1
    assert session.anchor_params == [{"s": 4}]


async def test_verify_range_end_is_respected(batch_of_two: int) -> None:
    """``to_seq`` ограничивает диапазон; правка за его пределом не важна."""
    session = _FakeSession([])
    store = _store(session)
    rows = _chain(store, 5)
    edited = list(rows[4])
    edited[4] = "failed"
    session._rows = [*rows[:4], tuple(edited)]

    inside = await store.verify(to_seq=4)
    whole = await store.verify()

    assert inside.valid and inside.total_checked == 4
    assert not whole.valid and whole.first_broken_seq == 5


async def test_verify_empty_range(batch_of_two: int) -> None:
    """Пустой диапазон — цепочка валидна, проверять нечего."""
    store = _store(_FakeSession([]))

    result = await store.verify(from_seq=10)

    assert result.valid and result.total_checked == 0
    assert "пуст" in result.details
