"""Единственность InvocationMode (O14): теневой enum = канонический.

В ``services.execution.invoker.types`` был объявлен второй
``InvocationMode`` со значениями ``async_api``/``async_queue`` (подчёркивания),
тогда как ``Invoker.invoke`` ветвится по каноническому enum из
``core.interfaces.invoker`` (``async-api``/``async-queue``). Запрос, собранный
с теневым членом, не совпадал ни с одной веткой — invoke молча возвращал None.
"""

from __future__ import annotations

import pytest

from src.backend.core.interfaces.invoker import InvocationMode as CanonicalMode
from src.backend.services.execution.invoker.types import InvocationMode as AliasMode


@pytest.mark.unit
def test_alias_enum_is_canonical_class() -> None:
    """types.InvocationMode — реэкспорт канонического enum, не отдельный класс."""
    assert AliasMode is CanonicalMode


@pytest.mark.unit
@pytest.mark.parametrize(
    ("member", "value"),
    [
        (AliasMode.SYNC, "sync"),
        (AliasMode.ASYNC_API, "async-api"),
        (AliasMode.ASYNC_QUEUE, "async-queue"),
        (AliasMode.DEFERRED, "deferred"),
        (AliasMode.BACKGROUND, "background"),
        (AliasMode.STREAMING, "streaming"),
    ],
)
def test_alias_members_match_invoke_branches(member: AliasMode, value: str) -> None:
    """Каждый член совпадает (по значению) с каноническим — match в invoke()."""
    assert member.value == value
    assert CanonicalMode(member.value) is member
