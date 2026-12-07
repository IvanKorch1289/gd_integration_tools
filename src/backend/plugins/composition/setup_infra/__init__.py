"""Пакет отвечает за старт и остановку инфраструктуры приложения.

``starting()``/``ending()`` (вызываются из lifespan) исполняют операции из
``lifecycle.py``; ``pools.py`` — пулы и прогрев соединений, ``health.py`` —
health-проверки, ``scheduler_leader.py`` — leader election APScheduler,
``workflow_audit.py`` — sink аудита workflow в ClickHouse.
"""

from __future__ import annotations

from src.backend.plugins.composition.setup_infra.health import (
    _get_watcher_manager,
    _register_health_checks,
)
from src.backend.plugins.composition.setup_infra.lifecycle import (
    _register_default_degradation_features,
    ending,
    perform_infrastructure_operation,
    starting,
)
from src.backend.plugins.composition.setup_infra.pools import (
    _clickhouse_enabled,
    _redis_enabled,
    _register_pools_in_unified_manager,
    _s3_enabled,
    _warmup_connection_pools,
)
from src.backend.plugins.composition.setup_infra.scheduler_leader import (
    _scheduler_heartbeat_loop,  # TD-S64-W2 closure, lock auto-extend
    _start_scheduler_with_leader_election,  # leader election
    _stop_scheduler_if_leader,  # symmetric shutdown
)
from src.backend.plugins.composition.setup_infra.workflow_audit import (
    _close_workflow_audit_sink,
    _init_workflow_audit_sink,
)

__all__ = (
    "_clickhouse_enabled",
    "_close_workflow_audit_sink",
    "_get_watcher_manager",
    "_init_workflow_audit_sink",
    "_redis_enabled",
    "_register_default_degradation_features",
    "_register_health_checks",
    "_register_pools_in_unified_manager",
    "_s3_enabled",
    "_scheduler_heartbeat_loop",
    "_start_scheduler_with_leader_election",
    "_stop_scheduler_if_leader",
    "_warmup_connection_pools",
    "ending",
    "perform_infrastructure_operation",
    "starting",
)
