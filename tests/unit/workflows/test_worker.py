"""Unit tests for src.backend.infrastructure.workflow.worker."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from typer.testing import CliRunner

from src.backend.infrastructure.workflow.worker import (
    NoOpStepExecutor,
    _bootstrap,
    _flush_logging,
    _init_logging,
    _readiness_check,
    _resolve_executor,
    _resolve_listener_dsn,
    _run_worker,
    _shutdown_connectors,
    app,
    build_spec_loader,
    main,
)

runner = CliRunner()


# ── build_spec_loader ──────────────────────────────────────────────────


def test_build_spec_loader_found() -> None:
    with patch("src.backend.infrastructure.workflow.registry.workflow_registry") as reg:
        reg.get_spec.return_value = {"steps": []}
        loader = build_spec_loader()
        assert loader("route_1") == {"steps": []}
        reg.get_spec.assert_called_once_with("route_1")


def test_build_spec_loader_not_found() -> None:
    with patch("src.backend.infrastructure.workflow.registry.workflow_registry") as reg:
        reg.get_spec.return_value = None
        loader = build_spec_loader()
        with pytest.raises(KeyError):
            loader("route_1")


# ── _resolve_executor ──────────────────────────────────────────────────


def test_resolve_executor_dsl_default() -> None:
    with (
        patch.dict(os.environ, {}, clear=True),
        patch(
            "src.backend.infrastructure.workflow.executor.DSLStepExecutor"
        ) as MockDSL,
    ):
        exc = _resolve_executor()
        MockDSL.assert_called_once()
        call_kwargs = MockDSL.call_args.kwargs
        assert "spec_loader" in call_kwargs
        assert callable(call_kwargs["spec_loader"])
        assert exc is MockDSL.return_value


def test_resolve_executor_noop() -> None:
    with patch.dict(os.environ, {"WORKFLOW_WORKER_EXECUTOR": "noop"}):
        exc = _resolve_executor()
        assert isinstance(exc, NoOpStepExecutor)


# ── NoOpStepExecutor ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_noop_executor_returns_done() -> None:
    with (
        patch("src.backend.infrastructure.workflow.runner.StepOutcome") as MockOutcome,
        patch("src.backend.infrastructure.workflow.runner.StepResult") as MockResult,
    ):
        MockOutcome.DONE = "DONE"
        exc = NoOpStepExecutor()
        instance = MagicMock(id="wf-1")
        result = await exc.execute_next(instance=instance, state=None)
        MockResult.assert_called_once_with(outcome="DONE", events=[], output_state=None)
        assert result is MockResult.return_value


# ── _bootstrap / _shutdown_connectors ──────────────────────────────────


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bootstrap_uses_injected_registration_callback() -> None:
    register_dependencies = MagicMock()
    with patch("src.backend.infrastructure.registry.ConnectorRegistry") as Reg:
        Reg.instance.return_value.start_all = AsyncMock()
        await _bootstrap(register_dependencies=register_dependencies)
        register_dependencies.assert_called_once_with()
        Reg.instance.assert_called_once()
        Reg.instance.return_value.start_all.assert_awaited_once()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bootstrap_default_uses_composition_adapter() -> None:
    """Production-путь использует DSL-aware composition-адаптер."""
    with (
        patch(
            "src.backend.plugins.composition.workflow_worker."
            "register_worker_dependencies"
        ) as register,
        patch("src.backend.infrastructure.registry.ConnectorRegistry") as Reg,
    ):
        Reg.instance.return_value.start_all = AsyncMock()
        await _bootstrap()
        register.assert_called_once_with()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_bootstrap_graceful_on_connector_failure() -> None:
    with patch("src.backend.infrastructure.registry.ConnectorRegistry") as Reg:
        Reg.instance.return_value.start_all = AsyncMock(
            side_effect=RuntimeError("boom")
        )
        await _bootstrap(register_dependencies=MagicMock())  # should not raise


@pytest.mark.asyncio
async def test_shutdown_connectors() -> None:
    with patch("src.backend.infrastructure.registry.ConnectorRegistry") as Reg:
        Reg.instance.return_value.stop_all = AsyncMock()
        await _shutdown_connectors()
        Reg.instance.return_value.stop_all.assert_awaited_once()


@pytest.mark.asyncio
async def test_shutdown_connectors_graceful_on_failure() -> None:
    with patch("src.backend.infrastructure.registry.ConnectorRegistry") as Reg:
        Reg.instance.return_value.stop_all = AsyncMock(side_effect=RuntimeError("boom"))
        await _shutdown_connectors()  # should not raise


# ── _readiness_check ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_readiness_check_success() -> None:
    with patch(
        "src.backend.infrastructure.database.session_manager.main_session_manager"
    ) as mgr:
        session = AsyncMock()
        mgr.create_session.return_value.__aenter__ = AsyncMock(return_value=session)
        mgr.create_session.return_value.__aexit__ = AsyncMock(return_value=False)
        assert await _readiness_check() is True
        session.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_readiness_check_failure() -> None:
    with patch(
        "src.backend.infrastructure.database.session_manager.main_session_manager"
    ) as mgr:
        mgr.create_session.side_effect = Exception("db down")
        assert await _readiness_check() is False


# ── _resolve_listener_dsn ──────────────────────────────────────────────


def test_resolve_listener_dsn_asyncpg() -> None:
    mock_settings = MagicMock()
    mock_settings.database.async_connection_url = (
        "postgresql+asyncpg://user:pass@localhost/db"
    )
    with patch("src.backend.core.config.settings.settings", mock_settings):
        dsn = _resolve_listener_dsn()
        assert dsn == "postgresql://user:pass@localhost/db"


def test_resolve_listener_dsn_psycopg() -> None:
    mock_settings = MagicMock()
    mock_settings.database.async_connection_url = (
        "postgresql+psycopg://user:pass@localhost/db"
    )
    with patch("src.backend.core.config.settings.settings", mock_settings):
        dsn = _resolve_listener_dsn()
        assert dsn == "postgresql://user:pass@localhost/db"


def test_resolve_listener_dsn_plain() -> None:
    mock_settings = MagicMock()
    mock_settings.database.async_connection_url = "postgresql://user:pass@localhost/db"
    with patch("src.backend.core.config.settings.settings", mock_settings):
        dsn = _resolve_listener_dsn()
        assert dsn == "postgresql://user:pass@localhost/db"


def test_resolve_listener_dsn_error() -> None:
    with patch("src.backend.core.config.settings.settings") as mock_settings:
        bad_url = MagicMock()
        bad_url.__str__ = MagicMock(side_effect=Exception("fail"))
        mock_settings.database.async_connection_url = bad_url
        assert _resolve_listener_dsn() is None


# ── _run_worker ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_run_worker_full_lifecycle() -> None:
    event_mock = MagicMock()
    event_mock.wait = AsyncMock()
    with (
        patch(
            "src.backend.infrastructure.workflow.worker.asyncio.Event",
            return_value=event_mock,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker._bootstrap",
            new_callable=AsyncMock,
        ) as boot,
        patch(
            "src.backend.infrastructure.workflow.runner.DurableWorkflowRunner"
        ) as Runner,
        patch(
            "src.backend.infrastructure.workflow.worker_probes.WorkerProbesServer"
        ) as Probes,
        patch(
            "src.backend.infrastructure.workflow.worker._shutdown_connectors",
            new_callable=AsyncMock,
        ) as shut,
        patch(
            "src.backend.infrastructure.workflow.worker._resolve_listener_dsn",
            return_value=None,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker.asyncio.get_running_loop"
        ) as mock_get_loop,
    ):
        mock_loop = MagicMock()
        mock_get_loop.return_value = mock_loop
        runner_inst = AsyncMock()
        probes_inst = AsyncMock()
        Runner.return_value = runner_inst
        Probes.return_value = probes_inst

        await _run_worker(
            worker_id="w-1", max_concurrent=4, listen=False, probes_port=9100
        )

        boot.assert_awaited_once()
        Runner.assert_called_once()
        Probes.assert_called_once()
        runner_inst.start.assert_awaited_once()
        probes_inst.start.assert_awaited_once()
        runner_inst.stop.assert_awaited_once()
        probes_inst.stop.assert_awaited_once()
        shut.assert_awaited_once()
        mock_loop.add_signal_handler.assert_called()


@pytest.mark.asyncio
async def test_run_worker_with_listen() -> None:
    event_mock = MagicMock()
    event_mock.wait = AsyncMock()
    with (
        patch(
            "src.backend.infrastructure.workflow.worker.asyncio.Event",
            return_value=event_mock,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker._bootstrap",
            new_callable=AsyncMock,
        ),
        patch(
            "src.backend.infrastructure.workflow.runner.DurableWorkflowRunner"
        ) as Runner,
        patch(
            "src.backend.infrastructure.workflow.worker_probes.WorkerProbesServer"
        ) as Probes,
        patch(
            "src.backend.infrastructure.workflow.worker._shutdown_connectors",
            new_callable=AsyncMock,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker._resolve_listener_dsn",
            return_value="postgresql://localhost/db",
        ),
        patch(
            "src.backend.infrastructure.workflow.worker.asyncio.get_running_loop"
        ) as mock_get_loop,
    ):
        mock_loop = MagicMock()
        mock_get_loop.return_value = mock_loop
        runner_inst = AsyncMock()
        probes_inst = AsyncMock()
        Runner.return_value = runner_inst
        Probes.return_value = probes_inst

        await _run_worker(
            worker_id="w-2", max_concurrent=2, listen=True, probes_port=9200
        )

        cfg = Runner.call_args.kwargs["config"]
        assert cfg.worker_id == "w-2"
        assert cfg.max_concurrent == 2


@pytest.mark.asyncio
async def test_run_worker_runner_stop_timeout() -> None:
    event_mock = MagicMock()
    event_mock.wait = AsyncMock()
    with (
        patch(
            "src.backend.infrastructure.workflow.worker.asyncio.Event",
            return_value=event_mock,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker._bootstrap",
            new_callable=AsyncMock,
        ),
        patch(
            "src.backend.infrastructure.workflow.runner.DurableWorkflowRunner"
        ) as Runner,
        patch(
            "src.backend.infrastructure.workflow.worker_probes.WorkerProbesServer"
        ) as Probes,
        patch(
            "src.backend.infrastructure.workflow.worker._shutdown_connectors",
            new_callable=AsyncMock,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker._resolve_listener_dsn",
            return_value=None,
        ),
        patch.dict(os.environ, {"SHUTDOWN_GRACE_SECONDS": "1"}),
        patch(
            "src.backend.infrastructure.workflow.worker.asyncio.get_running_loop"
        ) as mock_get_loop,
    ):
        mock_loop = MagicMock()
        mock_get_loop.return_value = mock_loop
        runner_inst = AsyncMock()
        runner_inst.stop = AsyncMock(side_effect=asyncio.TimeoutError)
        probes_inst = AsyncMock()
        Runner.return_value = runner_inst
        Probes.return_value = probes_inst

        await _run_worker(
            worker_id="w-1", max_concurrent=4, listen=False, probes_port=9100
        )
        runner_inst.stop.assert_awaited_once()
        probes_inst.stop.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_worker_runner_stop_error() -> None:
    event_mock = MagicMock()
    event_mock.wait = AsyncMock()
    with (
        patch(
            "src.backend.infrastructure.workflow.worker.asyncio.Event",
            return_value=event_mock,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker._bootstrap",
            new_callable=AsyncMock,
        ),
        patch(
            "src.backend.infrastructure.workflow.runner.DurableWorkflowRunner"
        ) as Runner,
        patch(
            "src.backend.infrastructure.workflow.worker_probes.WorkerProbesServer"
        ) as Probes,
        patch(
            "src.backend.infrastructure.workflow.worker._shutdown_connectors",
            new_callable=AsyncMock,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker._resolve_listener_dsn",
            return_value=None,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker.asyncio.get_running_loop"
        ) as mock_get_loop,
    ):
        mock_loop = MagicMock()
        mock_get_loop.return_value = mock_loop
        runner_inst = AsyncMock()
        runner_inst.stop = AsyncMock(side_effect=RuntimeError("boom"))
        probes_inst = AsyncMock()
        Runner.return_value = runner_inst
        Probes.return_value = probes_inst

        await _run_worker(
            worker_id="w-1", max_concurrent=4, listen=False, probes_port=9100
        )
        runner_inst.stop.assert_awaited_once()
        probes_inst.stop.assert_awaited_once()


@contextmanager
def _worker_lifecycle_patches() -> Iterator[dict[str, MagicMock]]:
    """Подменяет окружение ``_run_worker`` до выхода по shutdown event."""
    event_mock = MagicMock()
    event_mock.wait = AsyncMock()
    with (
        patch(
            "src.backend.infrastructure.workflow.worker.asyncio.Event",
            return_value=event_mock,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker._bootstrap",
            new_callable=AsyncMock,
        ),
        patch(
            "src.backend.infrastructure.workflow.runner.DurableWorkflowRunner"
        ) as runner_cls,
        patch(
            "src.backend.infrastructure.workflow.worker_probes.WorkerProbesServer"
        ) as probes_cls,
        patch(
            "src.backend.infrastructure.workflow.worker._shutdown_connectors",
            new_callable=AsyncMock,
        ),
        patch(
            "src.backend.infrastructure.workflow.worker._resolve_listener_dsn",
            return_value=None,
        ),
        patch("src.backend.infrastructure.workflow.worker.asyncio.get_running_loop"),
        patch(
            "src.backend.infrastructure.workflow.worker._flush_logging",
            new_callable=AsyncMock,
        ) as flush,
    ):
        runner_cls.return_value = AsyncMock()
        probes_cls.return_value = AsyncMock()
        yield {"probes": probes_cls, "flush": flush}


@pytest.mark.asyncio
async def test_run_worker_flushes_logging_on_shutdown() -> None:
    """Перед выходом воркер отдаёт sink-ам последние записи.

    Доставка каждой записи — отдельная задача; без слива при закрытии loop
    они отменялись, и «worker shutdown complete» не доходил до логов.
    """
    with _worker_lifecycle_patches() as mocks:
        await _run_worker(
            worker_id="w-1", max_concurrent=1, listen=False, probes_port=9100
        )
    mocks["flush"].assert_awaited_once()


@pytest.mark.asyncio
async def test_flush_logging_delivers_pending_records() -> None:
    """Слив ждёт задачи доставки, затем закрывает sink-и: запись доходит до sink-а."""
    from src.backend.core.interfaces.log_sink import LogSink
    from src.backend.core.utils.task_registry import get_task_registry
    from src.backend.infrastructure.logging.router import (
        configure_router,
        get_router,
        reset_router,
    )

    class _RecordingSink(LogSink):
        name = "recording"
        is_healthy = True

        def __init__(self) -> None:
            self.records: list[dict[str, object]] = []
            self.closed = False

        async def write(self, record: dict[str, object]) -> None:
            self.records.append(record)

        async def flush(self) -> None:
            return None

        async def close(self) -> None:
            self.closed = True

    sink = _RecordingSink()
    configure_router([sink])
    get_task_registry().create_task(
        get_router().dispatch({"event": "last"}), name="log-sink-dispatch"
    )
    try:
        await _flush_logging()
    finally:
        reset_router()
        get_task_registry().reset_for_tests()
    assert [record["event"] for record in sink.records] == ["last"]
    assert sink.closed


@pytest.mark.asyncio
async def test_flush_logging_drains_records_from_threads_without_loop() -> None:
    """Слив ждёт и записи из потоков без event loop: их доставляет writer-поток.

    После закрытия у router не остаётся sink-ов, поэтому закрыть их раньше,
    чем writer разберёт очередь, — потерять записи. Sink медленный, чтобы
    очередь не успевала опустеть до слива.
    """
    from concurrent.futures import ThreadPoolExecutor

    from src.backend.core.interfaces.log_sink import LogSink
    from src.backend.infrastructure.logging.router import (
        configure_router,
        reset_router,
        route_to_sinks,
    )

    class _SlowRecordingSink(LogSink):
        name = "slow-recording"
        is_healthy = True

        def __init__(self) -> None:
            self.records: list[dict[str, object]] = []

        async def write(self, record: dict[str, object]) -> None:
            await asyncio.sleep(0.05)
            self.records.append(record)

        async def flush(self) -> None:
            return None

        async def close(self) -> None:
            return None

    sink = _SlowRecordingSink()
    configure_router([sink])
    # Записи из потоков без event loop — как из to_thread-работников воркера.
    with ThreadPoolExecutor(max_workers=1) as pool:
        list(
            pool.map(
                lambda index: route_to_sinks(
                    None, "info", {"event": f"thread.{index}"}
                ),
                range(4),
            )
        )
    try:
        await asyncio.wait_for(_flush_logging(), timeout=10.0)
    finally:
        reset_router()
    assert sorted(record["event"] for record in sink.records) == [
        f"thread.{index}" for index in range(4)
    ]


@pytest.mark.asyncio
async def test_run_worker_binds_probes_to_requested_host() -> None:
    """Адрес сервера проб — тот, что передан в ``_run_worker``."""
    with _worker_lifecycle_patches() as mocks:
        await _run_worker(
            worker_id="w-1",
            max_concurrent=1,
            listen=False,
            probes_port=9100,
            probes_host="0.0.0.0",
        )
    assert mocks["probes"].call_args.kwargs["host"] == "0.0.0.0"
    assert mocks["probes"].call_args.kwargs["port"] == 9100


@pytest.mark.asyncio
async def test_run_worker_probes_default_to_loopback() -> None:
    """Без адреса сервер проб слушает loopback (безопасный default)."""
    with _worker_lifecycle_patches() as mocks:
        await _run_worker(
            worker_id="w-1", max_concurrent=1, listen=False, probes_port=9100
        )
    assert mocks["probes"].call_args.kwargs["host"] == "127.0.0.1"


# ── CLI commands ───────────────────────────────────────────────────────


def test_cli_run() -> None:
    with (
        patch("src.backend.infrastructure.workflow.worker.asyncio.run") as mock_run,
        patch(
            "src.backend.infrastructure.workflow.worker._init_logging"
        ) as init_logging,
    ):
        result = runner.invoke(
            app,
            [
                "run",
                "--max-concurrent",
                "2",
                "--no-listen",
                "--probes-port",
                "9000",
                "--worker-id",
                "test-worker",
            ],
        )
        assert result.exit_code == 0
        mock_run.assert_called_once()
    init_logging.assert_called_once_with(None)


def test_cli_run_passes_log_level() -> None:
    """``--log-level`` задаёт уровень; без него — уровень из настроек."""
    with (
        patch("src.backend.infrastructure.workflow.worker.asyncio.run"),
        patch("src.backend.infrastructure.workflow.worker._run_worker"),
        patch(
            "src.backend.infrastructure.workflow.worker._init_logging"
        ) as init_logging,
    ):
        result = runner.invoke(app, ["run", "--log-level", "DEBUG"])
    assert result.exit_code == 0
    init_logging.assert_called_once_with("DEBUG")


def test_init_logging_uses_profile_sinks() -> None:
    """Логи воркера идут в sink-и профиля (stdout, Graylog, файл), как у приложения."""
    with patch(
        "src.backend.infrastructure.logging.factory.init_application_logging"
    ) as init_application_logging:
        _init_logging("DEBUG")
    init_application_logging.assert_called_once_with(level="DEBUG")


def test_init_logging_survives_logging_stack_failure() -> None:
    """Если стек логирования не поднялся, воркер продолжает с basicConfig."""
    with patch(
        "src.backend.infrastructure.logging.factory.init_application_logging",
        side_effect=RuntimeError("boom"),
    ):
        _init_logging(None)


def test_cli_without_subcommand_does_not_start_worker() -> None:
    """Без подкоманды CLI выходит с кодом 2 — pod без ``run`` crash-loops."""
    with patch("src.backend.infrastructure.workflow.worker.asyncio.run") as mock_run:
        result = runner.invoke(app, [])
    assert result.exit_code == 2
    assert "Missing command" in result.output
    mock_run.assert_not_called()


def test_cli_run_passes_probes_host() -> None:
    """``--probes-host`` из CLI доходит до ``_run_worker``.

    Сервер проб по умолчанию слушает loopback — kubelet к нему не достучится;
    адрес задаётся явно (``0.0.0.0`` в Deployment).
    """
    with (
        patch("src.backend.infrastructure.workflow.worker.asyncio.run"),
        patch("src.backend.infrastructure.workflow.worker._run_worker") as run_worker,
        patch("src.backend.infrastructure.workflow.worker._init_logging"),
    ):
        result = runner.invoke(app, ["run", "--probes-host", "0.0.0.0"])
    assert result.exit_code == 0
    assert run_worker.call_args.kwargs["probes_host"] == "0.0.0.0"


def test_cli_status() -> None:
    with patch("src.backend.infrastructure.workflow.worker.asyncio.run") as mock_run:
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0
        mock_run.assert_called_once()


def test_cli_drain() -> None:
    result = runner.invoke(app, ["drain"])
    assert result.exit_code == 0
    assert "SIGTERM" in result.output


def test_main() -> None:
    with patch("src.backend.infrastructure.workflow.worker.app") as mock_app:
        main()
        mock_app.assert_called_once()
