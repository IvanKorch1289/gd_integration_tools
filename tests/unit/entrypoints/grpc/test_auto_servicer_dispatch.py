"""Мост RPC → action в gRPC auto-servicer (G5).

До правки имя RPC просто приводилось к нижнему регистру: ``CreateMany`` →
``<svc>.createmany`` (в реестре зарегистрирован ``create_many``) → UNIMPLEMENTED;
ветка ``servicer_fallback`` была мёртвой (обе ветки возвращали ``behavior``);
незарегистрированные action обнаруживались только на вызове.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.backend.entrypoints.grpc import auto_servicer
from src.backend.entrypoints.grpc.auto_servicer import (
    AutoServicerBundle,
    _make_dispatch_behavior,
    _rpc_to_action_suffix,
    register_auto_servicers,
)
from src.backend.entrypoints.grpc.protobuf.auto import users_pb2, users_pb2_grpc

_REG = "src.backend.core.api.extensions.action_handler_registry"
_DISPATCH = "src.backend.entrypoints.base.dispatch_action"


@pytest.mark.parametrize(
    ("rpc_name", "suffix"),
    [
        ("Create", "add"),
        ("CreateMany", "create_many"),
        ("Get", "get"),
        ("GetById", "get_by_id"),
        ("List", "list"),
        ("Update", "update"),
        ("Delete", "delete"),
    ],
)
def test_rpc_name_maps_to_snake_case_action_suffix(rpc_name: str, suffix: str) -> None:
    """CamelCase RPC → суффикс action; Create — алиас add (контракт CRUD)."""
    assert _rpc_to_action_suffix(rpc_name) == suffix


def _bundle() -> SimpleNamespace:
    return SimpleNamespace(pb2=users_pb2)


@pytest.mark.asyncio
async def test_create_many_dispatches_to_create_many_action() -> None:
    """RPC CreateMany диспетчеризуется в ``<svc>.create_many`` (не ``createmany``)."""
    context = MagicMock()
    context.abort = AsyncMock(side_effect=RuntimeError("aborted"))
    request = users_pb2.UserSchemaIn(username="u")

    with (
        patch(f"{_REG}.is_registered", return_value=True),
        patch(_DISPATCH, new_callable=AsyncMock, return_value={}) as dispatch,
    ):
        # dispatch_action связывается в behavior при его создании — создаём внутри патча.
        behavior = _make_dispatch_behavior(
            bundle=_bundle(),
            service="users",
            rpc_name="CreateMany",
            output_type_name="EmptyResponse",
        )
        await behavior(request, context)

    dispatch.assert_awaited_once()
    assert dispatch.await_args.kwargs["action"] == "users.create_many"
    assert dispatch.await_args.kwargs["source"] == "grpc"
    context.abort.assert_not_awaited()


@pytest.mark.asyncio
async def test_unregistered_action_aborts_unimplemented() -> None:
    """Незарегистрированный action → UNIMPLEMENTED (защита на случай вызова)."""
    behavior = _make_dispatch_behavior(
        bundle=_bundle(),
        service="users",
        rpc_name="Create",
        output_type_name="UserSchemaOut",
    )
    context = MagicMock()
    context.abort = AsyncMock(side_effect=RuntimeError("aborted"))

    with (
        patch(f"{_REG}.is_registered", return_value=False),
        patch(_DISPATCH, new_callable=AsyncMock) as dispatch,
    ):
        with pytest.raises(RuntimeError, match="aborted"):
            await behavior(users_pb2.UserSchemaIn(username="u"), context)

    dispatch.assert_not_awaited()
    assert "UNIMPLEMENTED" in str(context.abort.await_args.args[0])
    assert "users.add" in context.abort.await_args.args[1]


def test_registration_skips_lossy_and_unregistered_rpcs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """CreateMany (lossy-контракт) и action без обработчика не регистрируются; один warning на домен."""
    bundle = AutoServicerBundle(
        service="users",
        pb2=users_pb2,
        pb2_grpc=users_pb2_grpc,
        servicer_cls=users_pb2_grpc.UsersAutoServiceServicer,
        add_to_server=users_pb2_grpc.add_UsersAutoServiceServicer_to_server,
    )
    server = MagicMock()
    # users.update не зарегистрирован → RPC Update тоже пропускается.
    registered_actions = {"users.add", "users.get", "users.list"}

    with (
        patch.object(auto_servicer, "build_auto_servicers", return_value=(bundle,)),
        patch("src.backend.dsl.commands.setup.register_action_handlers"),
        patch(
            f"{_REG}.is_registered",
            side_effect=lambda action: action in registered_actions,
        ),
        caplog.at_level(logging.WARNING),
    ):
        count = register_auto_servicers(server)

    assert count == 1
    handlers = server.add_generic_rpc_handlers.call_args.args[0][0]._method_handlers
    assert sorted(name.rsplit("/", 1)[-1] for name in handlers) == [
        "Create",
        "Get",
        "List",
    ]
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(messages) == 1, messages
    assert "CreateMany" in messages[0] and "Update" in messages[0], messages[0]
    assert "Get" not in messages[0], messages[0]


def test_registration_registers_everything_when_all_actions_exist() -> None:
    """Когда все action зарегистрированы и контракт не lossy — регистрируются все RPC, без warning."""
    bundle = AutoServicerBundle(
        service="users",
        pb2=users_pb2,
        pb2_grpc=users_pb2_grpc,
        servicer_cls=users_pb2_grpc.UsersAutoServiceServicer,
        add_to_server=users_pb2_grpc.add_UsersAutoServiceServicer_to_server,
    )
    server = MagicMock()
    registered_actions: set[str] = {
        "users.add",
        "users.get",
        "users.list",
        "users.update",
        "users.delete",
    }

    with (
        patch.object(auto_servicer, "build_auto_servicers", return_value=(bundle,)),
        patch("src.backend.dsl.commands.setup.register_action_handlers"),
        patch(
            f"{_REG}.is_registered",
            side_effect=lambda action: action in registered_actions,
        ),
    ):
        count = register_auto_servicers(server)

    assert count == 1
    handlers: dict[str, Any] = server.add_generic_rpc_handlers.call_args.args[0][
        0
    ]._method_handlers
    assert sorted(name.rsplit("/", 1)[-1] for name in handlers) == [
        "Create",
        "Get",
        "List",
        "Update",
    ]


def test_every_registered_action_name_round_trips_to_its_rpc() -> None:
    """``_rpc_to_action_suffix`` — точная инверсия ``_verb_to_rpc_name`` для всех action.

    Имя с дефисом или заглавной внутри слова не инвертируется
    (``send-email`` → ``SendEmail`` → ``send_email``): такой RPC молча
    пропускался бы при регистрации как «action не зарегистрирован».
    Сегодня таких имён нет — тест это держит.
    """
    from src.backend.dsl.commands.action_registry import action_handler_registry
    from src.backend.dsl.commands.setup import register_action_handlers

    # ADR-0404: реестр — глобальное состояние, восстанавливаем, а не очищаем.
    saved = (
        dict(action_handler_registry._handlers),
        dict(action_handler_registry._metadata),
        list(action_handler_registry._middleware),
    )
    register_action_handlers()
    try:
        actions = [a for a in action_handler_registry._handlers if "." in a]
        assert actions
        lossy = {}
        for action in actions:
            verb = action.split(".", 1)[1]
            back = _rpc_to_action_suffix(auto_servicer._verb_to_rpc_name(action))
            if back != auto_servicer._ACTION_ALIASES.get(verb, verb):
                lossy[action] = back
        assert lossy == {}, f"имена action, не инвертируемые в RPC: {lossy}"
    finally:
        handlers, metadata, middleware = saved
        action_handler_registry.clear()
        action_handler_registry._handlers.update(handlers)
        action_handler_registry._metadata.update(metadata)
        action_handler_registry._middleware.extend(middleware)
