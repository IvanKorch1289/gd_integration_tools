"""Метаданные целевой схемы для миграций: модели ядра и модели плагинов.

Единственный источник метаданных для автогенерации (``env.py``) и для
проверки того, что схема, собранная миграциями, совпадает с моделями.
"""

from __future__ import annotations

import importlib
from pathlib import Path

from sqlalchemy import MetaData
from sqlalchemy.orm import configure_mappers

from src.backend.core.domain.models.base import metadata
from src.backend.core.logging import get_logger

_logger = get_logger("alembic")

# Корень репозитория (в образе — корень ``/app``): каталог ``extensions`` лежит
# рядом с ``src/``. От этого файла вверх: ``migrations`` → ``database`` →
# ``infrastructure`` → ``backend`` → ``src`` → корень. По несуществующему пути
# обнаружение ничего не находит, и модели плагинов не попадают в metadata.
_REPO_ROOT = Path(__file__).resolve().parents[5]

#: Модули, объявляющие таблицы ядра на ``metadata`` вне пакета моделей ядра.
_CORE_MODEL_MODULES: tuple[str, ...] = (
    "src.backend.infrastructure.workflow.saga_state",
)


def _load_core_models() -> None:
    """Импортировать модели ядра, чтобы их таблицы попали в ``metadata``.

    Пакет :mod:`src.backend.core.domain.models` импортируется явно: без этого
    его таблицы оказываются в ``metadata`` только если их модули уже загрузил
    другой импорт, и набор зависит от порядка импортов. Модули из
    :data:`_CORE_MODEL_MODULES` лежат в слое infrastructure и в пакет моделей
    не входят.
    """
    import src.backend.core.domain.models  # noqa: F401

    for module_path in _CORE_MODEL_MODULES:
        importlib.import_module(module_path)


def load_target_metadata() -> MetaData:
    """Вернуть целевые метаданные миграций.

    ``metadata`` собирает модели ядра (включая таблицы без ORM из
    :mod:`src.backend.core.domain.models.raw_sql_tables`) и модели плагинов.
    Модели ядра загружает :func:`_load_core_models`. Модели плагинов
    импортируются по манифестам ``extensions/**/plugin.toml``
    (``models_module``); плагины без ORM-моделей пропускаются. Мапперы
    настраиваются здесь же: таблицы версий SQLAlchemy-Continuum появляются
    в ``metadata`` только при настройке.

    Возвращается один :class:`MetaData`, а не список: Alembic берёт из него
    ``naming_convention`` для имён ограничений в таблицах миграций, у списка
    такого атрибута нет.

    Миграции не должны падать из-за обнаружения плагинов, поэтому любой сбой
    на этом пути логируется предупреждением и возвращает неполные метаданные:
    автогенерация по ним не увидит дрейф таблиц плагинов. Чаще всего причина —
    импорт модели плагина с неполными настройками окружения (не ``ImportError``).

    """
    from src.backend.services.plugins.loader import load_plugin_manifests_for_migrations

    _load_core_models()
    try:
        manifests = load_plugin_manifests_for_migrations(_REPO_ROOT / "extensions")
    except Exception as exc:  # noqa: BLE001 — см. docstring
        _logger.warning(
            "Обнаружение моделей плагинов не выполнено, целевые метаданные "
            "неполные: %s: %s",
            type(exc).__name__,
            exc,
        )
        manifests = []
    for manifest in manifests:
        for module_path in manifest.manifest.models_module:
            try:
                importlib.import_module(module_path)
            except Exception as exc:  # noqa: BLE001 — см. docstring
                _logger.warning(
                    "models_module %s для плагина %s не загружен, его таблицы "
                    "не попадут в метаданные миграций: %s: %s",
                    module_path,
                    manifest.manifest.name,
                    type(exc).__name__,
                    exc,
                )
    configure_mappers()
    return metadata
