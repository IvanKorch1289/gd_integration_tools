"""Database package (decomp from database.py 489 LOC).

3 classes + 4 funcs → 4 files (per concern):
- ``bundle.py``: DatabaseBundle
- ``initializer.py``: DatabaseInitializer (13 methods)
- ``registry.py``: ExternalDatabaseRegistry (7 methods)
- ``accessors.py``: 4 top-level funcs (get_db_initializer, get_smart_session_manager, get_external_db_registry, __getattr__)

Backward-compat: ``from src.backend.infrastructure.database.database import DatabaseInitializer`` works.
"""

from __future__ import annotations

from src.backend.infrastructure.database.database.accessors import (
    __getattr__,
    get_db_initializer,
    get_db_manager,  # CRITICAL-07: DI-провайдер db_manager
    get_db_session,  # CRITICAL-10: session для failover-цепочек
    get_external_db_registry,
    get_smart_session_manager,
)
from src.backend.infrastructure.database.database.bundle import DatabaseBundle
from src.backend.infrastructure.database.database.initializer import DatabaseInitializer
from src.backend.infrastructure.database.database.registry import (
    ExternalDatabaseRegistry,
)

__all__ = (
    "DatabaseBundle",
    "DatabaseInitializer",
    "ExternalDatabaseRegistry",
    "__getattr__",
    "get_db_initializer",
    "get_db_manager",
    "get_db_session",
    "get_external_db_registry",
    "get_smart_session_manager",
)
