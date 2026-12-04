"""Setup infrastructure package (decomp from setup_infra.py 534 LOC).

13 top-level funcs decomposed в 4 files (per concern):
- ``health.py`` (2): _get_watcher_manager, _register_health_checks
- ``pools.py`` (5): _register_pools_in_unified_manager, _warmup_connection_pools, _redis_enabled, _s3_enabled, _clickhouse_enabled
- ``workflow_audit.py`` (2): _init_workflow_audit_sink, _close_workflow_audit_sink
- ``lifecycle.py`` (4): _register_default_degradation_features, perform_infrastructure_operation, starting, ending

Backward-compat: ``from src.backend.plugins.composition.setup_infra import perform_infrastructure_operation`` works.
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
