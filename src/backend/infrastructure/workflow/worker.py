"""Standalone durable workflow worker (IL-WF1.4).

Отдельный docker-процесс, который крутит
:class:`src.backend.infrastructure.workflow.runner.DurableWorkflowRunner` и
выполняет pending workflow instances. Реплики worker-а координируются через
advisory-lock + DB-lease (см. ``state_store.try_lock``), поэтому можно
запускать сколько угодно pod-ов параллельно — каждый pending-инстанс будет
подхвачен ровно одним.

CLI (Typer), стиль совпадает с ``manage.py``::

    # из корня репозитория:
    python -m src.backend.infrastructure.workflow.worker run
    python -m src.backend.infrastructure.workflow.worker status
    python -m src.backend.infrastructure.workflow.worker drain

Команды:

* ``run`` — forever loop до SIGTERM/SIGINT. Поднимает runner + HTTP-сервер
  проб и метрик (``/healthz``, ``/readyz``, ``/metrics``) на
  ``--probes-host:--probes-port``; graceful shutdown ждёт завершения активных
  executions (или ``SHUTDOWN_GRACE_SECONDS``).
* ``status`` — одноразовый запрос БД: количество инстансов по статусам.
* ``drain`` — помечает локальный runtime-файл как draining. В текущей
  реализации печатает hint как drain-ить работающий pod через K8s (SIGTERM
  handler включает drain автоматически).

IL-WF1.3: runner выполняет шаги через :class:`DSLStepExecutor`,
который загружает :class:`WorkflowSpec` из :data:`workflow_registry` по
``instance.route_id``. Hot-reload spec работает «из коробки» —
``spec_loader`` пересматривает реестр на каждом шаге.

Legacy :class:`NoOpStepExecutor` оставлен как dev-only fallback и
активируется переменной ``WORKFLOW_WORKER_EXECUTOR=noop`` (для smoke-проверок
lifecycle без реальных spec'ов).
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import typer

from src.backend.core.logging import get_logger

__all__ = ("NoOpStepExecutor", "app", "build_spec_loader", "main")

_logger = get_logger("workflow.worker")

app = typer.Typer(
    name="workflow-worker",
    help="Durable workflow worker — выполняет pending instances.",
    add_completion=False,
)


# ── Executors: prod (DSL) + dev-only (NoOp) ──────────────────────────


def build_spec_loader() -> Callable[[str], Any]:
    """Фабрика ``SpecLoader`` для :class:`DSLStepExecutor`.

    Spec ищется в :data:`workflow_registry`. ``KeyError`` (unknown route_id)
    конвертируется executor'ом в ``StepOutcome.FAILED`` — runner увидит
    событие ``step_failed`` с причиной ``spec_not_found``.
    """
    from src.backend.infrastructure.workflow.registry import workflow_registry

    def _loader(route_id: str) -> Any:
        spec = workflow_registry.get_spec(route_id)
        if spec is None:
            raise KeyError(route_id)
        return spec

    return _loader


def _resolve_executor() -> Any:
    """Выбирает step-executor по переменной ``WORKFLOW_WORKER_EXECUTOR``.

    По умолчанию — DSL executor (prod path). Значение ``noop`` — fallback
    для smoke-lifecycle-проверок без spec'ов.
    """
    mode = os.environ.get("WORKFLOW_WORKER_EXECUTOR", "dsl").lower()
    if mode == "noop":
        _logger.warning(
            "WORKFLOW_WORKER_EXECUTOR=noop — NoOpStepExecutor active (dev/smoke)"
        )
        return NoOpStepExecutor()
    from src.backend.infrastructure.workflow.executor import DSLStepExecutor

    return DSLStepExecutor(spec_loader=build_spec_loader())


class NoOpStepExecutor:
    """Dev-only step executor (smoke-lifecycle без spec'ов).

    Логирует факт вызова и возвращает ``StepResult(outcome=DONE, events=[])``.
    Нужен только чтобы проверить lifecycle worker-а (lock → replay →
    execute → record → unlock) в окружениях без регистрированных workflow
    spec-ов. В prod-пути замещён :class:`DSLStepExecutor` — активация
    через ``WORKFLOW_WORKER_EXECUTOR=noop``.
    """

    async def execute_next(self, *, instance: Any, state: Any) -> Any:
        """No-op execute: возвращает ``StepResult(outcome=DONE, events=[])``.

        Используется для dev-окружений без registered workflow specs
        (activation через ``WORKFLOW_WORKER_EXECUTOR=noop``). Логирует
        warning с instance.id для observability.

        Args:
            instance: Workflow instance (используется только для logging).
            state: Текущее состояние (игнорируется в noop-режиме).

        Returns:
            ``StepResult(outcome=StepOutcome.DONE, events=[], output_state=None)``.

        """
        # Импорт отложен чтобы CLI --help не тянул БД/модели.
        from src.backend.infrastructure.workflow.runner import StepOutcome, StepResult

        _logger.warning(
            "NoOpStepExecutor.execute_next called for workflow %s — "
            "returning DONE (dev-only fallback)",
            getattr(instance, "id", "<unknown>"),
        )
        return StepResult(outcome=StepOutcome.DONE, events=[], output_state=None)


# ── Lifecycle helpers ─────────────────────────────────────────────────


@dataclass(slots=True)
class _WorkerContext:
    """Агрегат live-объектов, нужный для graceful-shutdown."""

    runner: Any
    probes: Any
    shutdown_event: asyncio.Event


async def _bootstrap(
    *, register_dependencies: Callable[[], None] | None = None
) -> None:
    """Минимальная инициализация: сервисы + БД + коннекторы.

    Аналогично ``manage.py._bootstrap``, но дополнительно стартует
    DSL-регистрации через инъецированный callback от composition-слоя.
    ``ConnectorRegistry`` — worker-у нужны живые БД-подключения.
    """
    if register_dependencies is None:
        from src.backend.plugins.composition.workflow_worker import (
            register_worker_dependencies,
        )

        register_dependencies = register_worker_dependencies
    register_dependencies()

    # Коннекторы (БД + внешние клиенты) — если registry доступен.
    try:
        from src.backend.infrastructure.registry import ConnectorRegistry

        await ConnectorRegistry.instance().start_all()
    except Exception as exc:
        _logger.warning("ConnectorRegistry.start_all failed (продолжаем): %s", exc)


async def _shutdown_connectors() -> None:
    """Останавливает коннекторы в обратном порядке. Ошибки не фатальны."""
    try:
        from src.backend.infrastructure.registry import ConnectorRegistry

        await ConnectorRegistry.instance().stop_all()
    except Exception as exc:
        _logger.warning("ConnectorRegistry.stop_all failed: %s", exc)


async def _readiness_check() -> bool:
    """Проверка готовности для /readyz.

    Выполняет лёгкий ``SELECT 1`` через main_session_manager, чтобы
    убедиться что БД отвечает. Возвращает ``False`` при любой ошибке.
    """
    try:
        from sqlalchemy import text

        from src.backend.infrastructure.database.session_manager import (
            main_session_manager,
        )

        async with main_session_manager.create_session() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        _logger.debug("readiness check failed: %s", exc)
        return False


def _resolve_listener_dsn() -> str | None:
    """Возвращает plain asyncpg-DSN (для LISTEN/NOTIFY) из Settings.

    ``async_connection_url`` у ``DatabaseConnectionSettings`` имеет префикс
    ``postgresql+asyncpg://`` (SQLAlchemy-style); для ``asyncpg.connect``
    нужен чистый ``postgresql://``. Переводим.

    LISTEN/NOTIFY — механизм **PostgreSQL**. На других СУБД (SQLite в
    ``dev_light``) push-path невозможен: asyncpg не понимает DSN вида
    ``sqlite+aiosqlite://`` и падает с ``invalid DSN``. Поэтому для
    не-PG DSN возвращаем ``None`` — worker работает в backup-polling
    режиме (polling pending-инстансов), а в лог уходит понятное
    сообщение вместо ошибки подключения.

    Returns:
        str | None: DSN для asyncpg либо ``None``, если push-path
        неприменим (не-PostgreSQL).

    """
    try:
        from src.backend.core.config.settings import settings

        url = str(settings.database.async_connection_url)
        if url.startswith("postgresql+asyncpg://"):
            return "postgresql://" + url[len("postgresql+asyncpg://") :]
        if url.startswith("postgresql+psycopg://"):
            return "postgresql://" + url[len("postgresql+psycopg://") :]
        if url.startswith(("postgresql://", "postgres://")):
            return url
        _logger.warning(
            "LISTEN/NOTIFY push-path отключён: схема DSN %r не поддерживается "
            "(требуется PostgreSQL) — worker работает в backup-polling режиме",
            url.split("://", 1)[0],
        )
        return None
    except Exception as exc:
        _logger.warning("cannot resolve listener DSN: %s", exc)
        return None


async def _run_worker(
    *,
    worker_id: str,
    max_concurrent: int,
    listen: bool,
    probes_port: int,
    probes_host: str = "127.0.0.1",
) -> None:
    """Внутренний async-entrypoint команды ``run``.

    Делает bootstrap, создаёт runner + probes, регистрирует signal-handler'ы
    и ждёт shutdown event. По shutdown — graceful drain: probes → 503,
    runner.stop() ждёт завершения активных executions, probes.stop().

    ``probes_host`` — адрес, на котором слушает сервер проб. По умолчанию
    loopback; ``0.0.0.0`` нужен, чтобы до сервера достучался kubelet.
    """
    from src.backend.infrastructure.workflow.runner import (
        DurableWorkflowRunner,
        RunnerConfig,
    )
    from src.backend.infrastructure.workflow.worker_probes import WorkerProbesServer

    await _bootstrap()

    config = RunnerConfig(worker_id=worker_id, max_concurrent=max_concurrent)
    listener_dsn = _resolve_listener_dsn() if listen else None

    runner = DurableWorkflowRunner(
        config=config, executor=_resolve_executor(), listener_dsn=listener_dsn
    )

    probes = WorkerProbesServer(
        runner=runner,
        worker_id=worker_id,
        host=probes_host,
        port=probes_port,
        readiness_check=_readiness_check,
    )

    shutdown_event = asyncio.Event()

    # SIGTERM/SIGINT handlers — событие для graceful drain.
    loop = asyncio.get_running_loop()

    def _on_signal(sig: signal.Signals) -> None:
        _logger.info("received %s — initiating graceful shutdown", sig.name)
        probes.mark_draining()
        shutdown_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, _on_signal, sig)
        except NotImplementedError:
            # Windows или не-main thread — signal handlers недоступны,
            # остаётся только KeyboardInterrupt.
            pass

    _logger.info(
        "starting worker (id=%s, max_concurrent=%d, listen=%s, probes=%s:%d)",
        worker_id,
        max_concurrent,
        listen,
        probes_host,
        probes_port,
    )

    grace_seconds = int(os.environ.get("SHUTDOWN_GRACE_SECONDS", "30"))

    try:
        await probes.start()
        await runner.start()
        await shutdown_event.wait()
    finally:
        _logger.info("stopping runner (grace=%ds)...", grace_seconds)
        try:
            await asyncio.wait_for(runner.stop(), timeout=grace_seconds)
        except TimeoutError:
            _logger.warning("runner.stop() timed out after %ds", grace_seconds)
        except Exception as exc:
            _logger.error("runner.stop() error: %s", exc)
        try:
            await probes.stop()
        except Exception as exc:
            _logger.error("probes.stop() error: %s", exc)
        await _shutdown_connectors()
        _logger.info("worker shutdown complete")
        try:
            await asyncio.wait_for(_flush_logging(), timeout=10.0)
        except Exception as exc:
            _logger.warning("flush logging failed: %s", exc)


async def _flush_logging() -> None:
    """Отдаёт sink-ам записи, ожидающие доставки, и закрывает sink-и.

    Доставка каждой записи — отдельная задача в реестре. Без слива при выходе
    из ``asyncio.run`` оставшиеся задачи отменяются, и последние записи —
    включая сообщение о завершении остановки — не доходят до логов. Общий
    предел вызова — 10 с (``wait_for`` в ``_run_worker``), поэтому ожидание
    задач и ожидание очереди writer-потока в сумме в него укладываются.
    """
    from src.backend.core.utils.task_registry import get_task_registry
    from src.backend.infrastructure.logging.factory import shutdown_log_sinks

    # Задачи доставки созданы последними записями, но ещё не стартовали.
    await asyncio.sleep(0)
    pending = [
        task
        for task in get_task_registry().list_tasks()
        if task.get_name() == "log-sink-dispatch"
    ]
    if pending:
        await asyncio.wait(pending, timeout=4.0)
    await shutdown_log_sinks()


async def _print_status() -> None:
    """Async-helper команды ``status``: печатает счётчики по статусам."""
    from sqlalchemy import func, select

    from src.backend.core.domain.models.workflow_instance import (
        WorkflowInstance,
        WorkflowStatus,
    )
    from src.backend.infrastructure.database.session_manager import main_session_manager

    await _bootstrap()
    async with main_session_manager.create_session() as session:
        stmt = select(
            WorkflowInstance.status, func.count(WorkflowInstance.id)
        ).group_by(WorkflowInstance.status)
        result = await session.execute(stmt)
        rows = result.all()

    if not rows:
        typer.echo("(no workflow instances)")
        return

    typer.echo(f"Workflow instances ({datetime.now(UTC).isoformat()}Z):")
    total = 0
    for status, count in rows:
        total += int(count)
        name = status.name if isinstance(status, WorkflowStatus) else str(status)
        typer.echo(f"  {name:<12} {count}")
    typer.echo(f"  {'total':<12} {total}")


def _init_logging(log_level: str | None) -> None:
    """Настраивает логирование воркера тем же стеком, что приложение.

    Sink-и берутся из профиля запуска: stdout (JSON), Graylog, файл. Без этого
    записи воркера шли только в stderr обычным текстом. Записи обычных
    ``logging``-логгеров (библиотеки) идут в те же sink-и. ``log_level``
    задаёт уровень, ``None`` — уровень из настроек. Если стек настроить не
    удалось, остаётся вывод в stderr через ``basicConfig``.
    """
    logging.basicConfig(
        level=(log_level or "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        from src.backend.infrastructure.logging.factory import init_application_logging

        init_application_logging(level=log_level)
    except Exception as exc:
        _logger.warning(
            "init_application_logging failed: %s — воркер продолжает с basicConfig", exc
        )


# ── Typer команды ─────────────────────────────────────────────────────


@app.command()
def run(  # type: ignore[no-untyped-def]
    worker_id: str = typer.Option(
        None,
        "--worker-id",
        help="Override worker_id (default: env WORKFLOW_WORKER_ID или worker-<rand>).",
    ),
    max_concurrent: int = typer.Option(
        8, "--max-concurrent", help="Max параллельно выполняемых инстансов."
    ),
    listen: bool = typer.Option(
        True,
        "--listen/--no-listen",
        help="Включить pg_notify LISTEN (push-path). Backup-polling работает всегда.",
    ),
    probes_host: str = typer.Option(
        "127.0.0.1",
        "--probes-host",
        help="Адрес HTTP-сервера проб и метрик. 0.0.0.0 — чтобы достучался kubelet.",
    ),
    probes_port: int = typer.Option(
        9100, "--probes-port", help="Порт HTTP-сервера K8s probes + /metrics."
    ),
    log_level: str | None = typer.Option(
        None,
        "--log-level",
        help="Уровень логирования (DEBUG, INFO, ...). По умолчанию — из настроек.",
    ),
):
    """Запускает worker forever до SIGTERM/SIGINT."""
    _init_logging(log_level)
    resolved_worker_id = (
        worker_id
        or os.environ.get("WORKFLOW_WORKER_ID")
        or f"worker-{uuid.uuid4().hex[:8]}"
    )
    try:
        asyncio.run(
            _run_worker(
                worker_id=resolved_worker_id,
                max_concurrent=max_concurrent,
                listen=listen,
                probes_host=probes_host,
                probes_port=probes_port,
            )
        )
    except KeyboardInterrupt:
        typer.echo("Interrupted.")


@app.command()
def status():
    """Печатает распределение инстансов по статусам (быстрый snapshot из БД)."""
    logging.basicConfig(level=logging.WARNING)
    try:
        asyncio.run(_print_status())
    except Exception as exc:
        typer.echo(f"status error: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command()
def drain():
    """Инициирует graceful drain запущенного worker-а.

    В текущей реализации worker реагирует на SIGTERM/SIGINT — эта команда
    лишь печатает подсказку как это сделать в K8s / docker-compose. Команда
    оставлена как entry-point для будущей интеграции с admin API.
    """
    typer.echo(
        "Чтобы graceful drain running worker — отправьте SIGTERM его процессу:\n"
        "  kubectl delete pod <worker-pod>            # K8s делает это автоматически\n"
        "  docker compose stop workflow-worker        # docker-compose\n"
        "  kill -TERM <pid>                           # bare metal\n"
        "\n"
        "Worker пометит /readyz как 503, дождётся завершения активных executions\n"
        "(до SHUTDOWN_GRACE_SECONDS, default 30s) и выйдет."
    )


def main() -> None:
    """Console-script entry-point: ``python -m src.backend.infrastructure.workflow.worker run``."""
    app()


if __name__ == "__main__":
    main()
    sys.exit(0)
