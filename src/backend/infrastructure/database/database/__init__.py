"""Пакет подключений к БД: инициализатор main-БД и реестр внешних профилей.
``bundle.py`` — ``DatabaseBundle`` (engine + sessionmaker одной БД);
``initializer.py`` — ``DatabaseInitializer`` (async/sync engine, реплика);
``registry.py`` — ``ExternalDatabaseRegistry`` (по ``profile_name``);
``accessors.py`` — ``get_db_initializer()``, ``get_smart_session_manager()``,
``get_external_db_registry()``, ``get_db_manager()``, ``get_db_session()``.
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
