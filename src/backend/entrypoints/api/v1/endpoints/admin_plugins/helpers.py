"""Определяет вспомогательные функции эндпоинтов admin-API плагинов.
_check_flag_enabled возвращает 503, если feature flag
admin_marketplace_endpoints выключен; _get_plugin_registry и
_get_version_service возвращают реестр плагинов и PluginVersionService либо
None; _mock_plugins и _mock_manifest — mock-ответы для случая без реестра.
Общий логгер — logger.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import HTTPException, status

from src.backend.core.logging import get_logger
from src.backend.entrypoints.api.v1.endpoints.admin_plugins.schemas import (
    PluginManifest,
    PluginSummary,
)

logger = get_logger(__name__)


# ─── Pydantic-схемы запроса/ответа ────────────────────────────────────────────


def _check_flag_enabled() -> None:
    """Проверяет feature-flag admin_marketplace_endpoints.

    Вызывает HTTP 503, если флаг выключен (default-OFF).
    """
    from src.backend.core.feature_flags import get_feature_flag_service  # lazy import

    if not get_feature_flag_service().is_enabled("admin_marketplace_endpoints"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin marketplace endpoints отключены (feature_flags.admin_marketplace_endpoints=False)",
        )


def _get_plugin_registry() -> Any:
    """Возвращает PluginRegistry/PluginLoader, если доступен.

    Реестр с методами ``list_all``/``get``/``activate``/``deactivate`` не подключён:
    ``PluginLoader`` не имеет ``get_instance``, поэтому всегда возвращается ``None``,
    и эндпоинты отдают демонстрационные данные (``_mock_plugins``).

    D-AUDIT-11401 fix: канонический путь
    src.backend.services.plugins.loader (НЕ src.backend.core.
    plugin_runtime.loader — этого модуля НЕ существует).
    """
    try:
        from src.backend.services.plugins.loader import PluginLoader

        get_instance = getattr(PluginLoader, "get_instance", None)
        if get_instance is None:  # ponytail: нет singleton-фабрики → mock fallback
            logger.warning(
                "Admin plugins API отдаёт демонстрационные данные: реестр плагинов "
                "с list_all/get/activate/deactivate не подключён"
            )
            return None
        return get_instance()
    except ImportError, AttributeError, RuntimeError:
        logger.warning("PluginLoader недоступен — используется mock")
        return None


def _mock_plugins() -> list[PluginSummary]:
    """Возвращает mock-список плагинов для случая недоступного реестра."""
    return [
        PluginSummary(
            name="core_entities",
            version="1.0.0",
            status="active",
            capabilities=["db.read", "db.write"],
            routes_count=4,
            actions_count=12,
        ),
        PluginSummary(
            name="credit_workflow",
            version="0.5.0",
            status="inactive",
            capabilities=["db.read", "http.external"],
            routes_count=2,
            actions_count=5,
        ),
    ]


def _mock_manifest(name: str) -> PluginManifest:
    """Возвращает mock-манифест плагина."""
    return PluginManifest(
        name=name,
        version="1.0.0",
        requires_core=">=1.0.0",
        capabilities=["db.read"],
        tenant_aware=False,
        provides=[f"{name}.service"],
        raw={
            "name": name,
            "version": "1.0.0",
            "requires_core": ">=1.0.0",
            "capabilities": ["db.read"],
        },
    )


def _get_version_service() -> Any | None:
    """Получить :class:`PluginVersionService` из app.state, если есть.

    Lazy-import чтобы не тянуть infrastructure при сборке schema.

    D-AUDIT-9401 fix (API-P1-002): bare 'except Exception' сужен
    до конкретных типов + WARN-лог при любой из них. Раньше: silent
    None-return на ЛЮБОМ exception → ops не видели, почему versioning
    API возвращает None (ImportError модуля, AttributeError signature
    mismatch, OSError на extensions_dir — все скрывались).
    """
    try:
        from src.backend.main import app as fastapi_app

        loader = getattr(fastapi_app.state, "plugin_loader_v1", None)
        if loader is None:
            return None
        from src.backend.services.plugins.versioning import PluginVersionService

        return PluginVersionService(loader=loader, extensions_dir=Path("extensions"))
    except (ImportError, AttributeError, OSError) as exc:
        logger.warning(
            "_get_version_service: PluginVersionService init failed "
            "(exc_type=%s exc_msg=%s) — versioning API вернёт None",
            type(exc).__name__,
            exc,
        )
        return None
