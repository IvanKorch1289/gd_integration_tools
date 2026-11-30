"""Общий bootstrap для всех unit-тестов.

Решает pre-existing блокеры тестовой инфраструктуры, которые иначе пришлось
бы дублировать в каждом подкаталоге:

1. ``BaseSettingsWithLoader`` ищет ``config_profiles/`` через
   ``consts.ROOT_DIR``, а по умолчанию ``ROOT_DIR`` указывает на ``src/``.
   Подменяем на ближайший каталог-предок с ``pyproject.toml``
   (worktree-safe).
2. ``LoggerManager`` (singleton при импорте ``logging_service``) пытается
   подключиться к Graylog. Через env ``LOG_HOST=""`` отключаем graylog
   handler — :meth:`GraylogHandler.enabled` возвращает False.
3. Дефолты для обязательных env-vars (REDIS_* / MAIL_* / QUEUE_* / FS_*) —
   на случай отсутствия ``.env`` в worktree-копии. ``setdefault`` уважает
   реальные значения и срабатывает только как fallback.
4. Cleanup-hook для importlib-stub pollution — некоторые тесты
   (composition/lifecycle/test_outbox_dispatcher_cutover.py,
   infrastructure/messaging/outbox/test_claim_pending.py и
   test_per_row_claim_and_sweeper.py) подменяют ``sys.modules`` пустыми
   stub'ами через ``types.ModuleType(...)``, чтобы обойти pre-existing баги
   lazy-accessor chain в project imports. После collection таких тестов
   реальные ``import`` нижестоящих тестов берут stub из ``sys.modules`` и
   падают с ``AttributeError`` или ``ImportError``. ``pytest_collectstart``
   hook, который перед collection каждого File удаляет polluted модули —
   следующий ``import`` подтянет настоящий пакет через ``__init__.py``.

Подкаталоговые ``conftest.py`` выполняются ПОСЛЕ этого файла и могут
дополнять его специфичными частями (например, security-стабы для
``cert_store`` или Python-2 syntax patcher для DSL).
"""

from __future__ import annotations

import dataclasses
import gc
import importlib.machinery
import importlib.util
import logging
import os
import sys
import threading
import tracemalloc
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

from src.backend.core.config.constants import consts
from tests.unit._xfail_environment import apply_xfail_environment_bank


def _find_repo_root_with_config() -> Path | None:
    """Найти ближайший каталог-предок, содержащий ``pyproject.toml``.

    Anchor — ``pyproject.toml``: единственный файл, гарантированно
    лежащий в корне репозитория. Каталог ``config_profiles/`` рядом с
    ним содержит загружаемые YAML-настройки.
    """
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    return None


# (1) ROOT_DIR -> корень репо.
_REPO_ROOT = _find_repo_root_with_config()
if _REPO_ROOT is not None:
    consts.ROOT_DIR = _REPO_ROOT

# (2) Отключаем graylog в LoggerManager до импорта logger-модулей.
os.environ.setdefault("LOG_HOST", "")
os.environ.setdefault("LOG_UDP_PORT", "1")

# (3) Безопасные fallback-дефолты для обязательных env-vars. ``setdefault``
# не перезатирает реальные значения из CI-конфига.
# Redis (см. src/core/config/services/cache.py:RedisSettings).
os.environ.setdefault("REDIS_HOST", "localhost")
os.environ.setdefault("REDIS_PORT", "6379")
os.environ.setdefault("REDIS_DB", "0")
os.environ.setdefault("REDIS_PASSWORD", "")
# Mail (см. src/core/config/services/mail.py:MailSettings) — host/port в YAML,
# username/password — секреты.
os.environ.setdefault("MAIL_USERNAME", "")
os.environ.setdefault("MAIL_PASSWORD", "")
# Queue (см. src/core/config/services/queue.py:QueueSettings).
os.environ.setdefault("QUEUE_USERNAME", "")
os.environ.setdefault("QUEUE_PASSWORD", "")
# File-storage (см. src/core/config/services/storage.py).
os.environ.setdefault("FS_ACCESS_KEY", "")
os.environ.setdefault("FS_SECRET_KEY", "")


# (4) Cleanup hook для importlib-stub pollution (см. module docstring).
# Module-level ``os.environ.setdefault`` задаёт базовые значения для unit-тестов
# (наследование между тестами сохраняется). Изменения, которые делает сам тест,
# восстанавливаются после него — ``_restore_os_environ`` ниже.
_POLLUTED_MODULE_KEYS = (
    "src.backend.plugins.composition",
    "src.backend.plugins.composition.lifecycle",
    "src.backend.plugins.composition.lifecycle.bootstrap",
    "src.backend.plugins.composition.lifecycle.protocols",
    "src.backend.plugins.composition.lifecycle.plugin_loader",
    "src.backend.plugins.composition.lifecycle.watchers",
    "src.backend.plugins.composition.lifecycle.startup",
    "src.backend.plugins.composition.lifecycle.lifespan",
    "src.backend.plugins.composition.lifecycle.shutdown",
    "src.backend.plugins.composition.lifecycle.signals",
    # S64 W1 review: outbox-тесты stub'ят session_manager чтобы обойти
    # lazy-accessor chain. Заглушка остаётся в sys.modules и ломает
    # последующие тесты, использующие main_session_manager.connection().
    "src.backend.infrastructure.database.session_manager",
    # S66 lifecycle: test_outbox_dispatcher_cutover.py stub'ит repositories.outbox
    # (line 174), чтобы обойти import-time DB connection. Заглушка остаётся
    # в sys.modules и ломает tests/unit/infrastructure/messaging/outbox/
    # тесты, которым нужен реальный ALLOWED_TRANSPORTS, claim_pending и т.п.
    "src.backend.infrastructure.repositories.outbox",
    # Фронтенд-тесты подменяют сторонние пакеты голыми
    # ``types.ModuleType`` на уровне модуля теста (например
    # tests/unit/frontend/streamlit_app/test_91_operational_costs_imports.py
    # делает ``sys.modules["polars"] = ModuleType("polars")``) и не восстанавливают
    # их. Два изолированных следствия, оба доказаны прогоном:
    #
    #   1. ``polars`` — опциональный extra «dataframes», в дефолтной
    #      установке его нет. Подмена делает ``pytest.importorskip("polars")``
    #      бесполезным: модуль найден в sys.modules, поэтому guard срабатывает
    #      «успешно» и тест идёт против MagicMock. Проверено:
    #      ``test_converters.py::TestConversionStrategies::test_dict_to_csv``
    #      сам по себе → SKIPPED, но сразу после test_91_operational_costs_imports
    #      → FAILED («'name,age' in <MagicMock … write_csv()>»).
    #   2. ``streamlit`` установлен реально (1.63.0), но 7 фронтенд-тестов
    #      подменяют его пустым модулем, из-за чего ``import streamlit.emojis``
    #      в других сьютах падает с «'streamlit' is not a package».
    "polars",
    "streamlit",
)


def _is_polluted_module(key: str) -> bool:
    """Модуль polluted, если это empty stub или fake с ``isolated`` именем.

    Detection strategies:
    1. ``__name__`` содержит ``isolated`` (importlib.util fake).
    2. ``__file__`` is None + ``__path__`` is None — оба None, так бывает
       только у stub'а из ``types.ModuleType("name")`` (real модуль всегда
       имеет хотя бы один из них).
    3. Stub-package: ``__file__`` is None + ``__path__`` not None (fake
       пакет без реального расположения на диске).
    """
    mod = sys.modules.get(key)
    if mod is None:
        return False
    fake_name = getattr(mod, "__name__", "") or ""
    if "isolated" in fake_name or fake_name.startswith("_isolated_"):
        return True
    file = getattr(mod, "__file__", None)
    path = getattr(mod, "__path__", None)
    if file is None and path is None:
        # Module stub (types.ModuleType с одним __name__).
        return True
    if file is None and path is not None:
        # Package stub: __path__ есть (fake path), но __file__ нет.
        return True
    return False


def _cleanup_polluted_modules() -> int:
    """Удаляет polluted модули из sys.modules. Возвращает кол-во удалённых."""
    removed = 0
    for k in _POLLUTED_MODULE_KEYS:
        if k in sys.modules and _is_polluted_module(k):
            # ADR-0404: у подменённого ``polars`` подмодули остаются в
            # sys.modules от ПРЕДЫДУЩЕГО реального импорта. Следующий
            # ``import polars`` переиспользует их как «частично
            # инициализированные» → ``polars/__init__.py::__getattr__``
            # рекурсивно импортирует ``polars.datatypes.group`` →
            # RecursionError (3 падения в dsl/engine/processors/*csv_to_dict*).
            # Поэтому сносим ВСЕ подмодули polars вместе со stub'ом.
            #
            # Но только если пакета НЕТ в окружении: если polars установлен,
            # его подмодули удалять нельзя — «частично инициализированные»
            # подмодули дают циклический импорт при ленивом
            # ``polars.lazyframe`` (волна 33: ImportError '_is_generator').
            # В этом случае возвращаем настоящий пакет и не трогаем его
            # подмодули.
            #
            # Уточнение (волна 34): «не трогать подмодули» означало «не
            # оставлять частично инициализированные». Подмодули от
            # подменённого stub'а остаются в sys.modules → следующий
            # ленивый импорт ``polars.lazyframe`` переиспользует их и
            # падает с ImportError '_is_generator' (CI-режим, xdist).
            # Поэтому подмодули вычищаются ВСЕГДА, а настоящий пакет
            # переимпортируется заново, если он установлен.
            polars_installed = k == "polars" and _module_installed("polars")
            del sys.modules[k]
            removed += 1
            if k == "polars":
                if polars_installed:
                    # Пакет установлен: его подмодули НЕ трогаем — они
                    # кэшированы с начала сессии (см. _preload_polars) и
                    # консистентны. Снос подмодулей оставлял «частично
                    # инициализированные» (волна 33/34: ImportError
                    # '_is_generator', RecursionError).
                    importlib.import_module("polars")
                else:
                    for sub in [m for m in sys.modules if m.startswith("polars.")]:
                        del sys.modules[sub]
                        removed += 1
    return removed


def _preload_polars() -> None:
    """Кэширует полный граф модулей polars один раз на воркер.

    Зачем: фронтенд-тесты подменяют ``sys.modules["polars"]`` на stub. Если
    в этот момент импортируется ``polars.lazyframe`` / ``polars.dataframe``,
    их подмодули попадают в ``sys.modules`` «частично инициализированными»
    (импорт упал на stub'е корня). Позже, когда настоящий polars импортируется
    заново, кэшированный ``polars._utils.construction.dataframe`` требует
    ``polars._utils.various`` из модуля, который прямо сейчас инициализируется
    → ``ImportError: cannot import name '_is_generator'`` (волна 34,
    CI-режим xdist).

    Полный граф, кэшированный ДО подмен, делает состояние polars
    консистентным на весь прогон: во время подмены все подмодули уже
    загружены, новых частичных импортов не возникает.
    """
    if not _module_installed("polars"):
        return
    for name in ("polars", "polars.dataframe", "polars.lazyframe"):
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001 — битый optional-extra не должен ронять прогон
            logging.getLogger(__name__).debug(
                "preload_polars: не удалось импортировать %s", name
            )


def _module_installed(name: str) -> bool:
    """Установлен ли модуль в окружении (без импорта).

    Args:
        name: Имя модуля.

    Returns:
        ``True`` — модуль доступен для импорта.

    """
    try:
        return importlib.util.find_spec(name) is not None
    except ImportError, ValueError:
        # В ``sys.modules`` лежит stub без ``__spec__`` → ``find_spec`` бросает
        # ValueError ("<name>.__spec__ is None"). Так happens ровно в тот
        # момент, когда пакет подменён фронтенд-тестом: cleanup считал, что
        # polars «не установлен», и сносил его подмодули → следующий ленивый
        # импорт ``polars.lazyframe`` падал с ImportError '_is_generator'
        # (волна 34, CI-режим xdist). PathFinder ищет по sys.path напрямую
        # и sys.modules не смотрит — ответ честный.
        try:
            return importlib.machinery.PathFinder.find_spec(name) is not None
        except Exception:  # pragma: no cover — битый spec
            return False


def _ensure_structlog_backend() -> None:
    """Возвращает structlog-backend, если фабрика логирования с него свалилась.

    Фабрика (``infrastructure/logging/factory.py``) молча переключается на
    stdlib-backend, если structlog не удалось импортировать в момент первого
    ``get_logger()`` (циклический импорт) или если тест сбросил ``_backend``.
    stdlib-логгер не принимает structlog-kwargs → ``Logger._log() got an
    unexpected keyword argument 'resource_model'`` в других сьютах.
    """
    try:
        from src.backend.infrastructure.logging import factory

        backend = factory._backend
        if backend is None or type(backend).__name__ == "StdlibLoggingBackend":
            factory.configure_logging(backend="structlog")
    except Exception:  # pragma: no cover — изоляция не должна ронять тесты
        pass


@pytest.fixture(autouse=True)
def _wide_console() -> Iterator[None]:
    """Широкая «консоль» для CLI-help тестов (rich/typer).

    В CI нет TTY → rich рисует help в колонке 80 символов и обрезает
    длинные флаги, из-за чего проверки вроде «--allow-non-off in help»
    падали. COLUMNS читается rich'ом при отрисовке, поэтому достаточно
    переменной окружения на время теста.
    """
    previous = os.environ.get("COLUMNS")
    os.environ["COLUMNS"] = "400"
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("COLUMNS", None)
        else:
            os.environ["COLUMNS"] = previous


@pytest.fixture(autouse=True)
def _restore_structlog_backend() -> Iterator[None]:
    """Возвращает structlog-backend перед каждым тестом (ADR-0404).

    Фабрика логирования может быть сброшена/перезагружена другим тестом →
    следующий ``get_logger()`` молча уходит на stdlib-backend, который не
    принимает structlog-kwargs → ``Logger._log() got an unexpected keyword
    argument 'resource_model'`` в посторонних сьютах.

    Очистка ЗАГРЯЗНЁННЫХ Модулей намеренно НЕ выполняется здесь: stub'ы
    ставятся на уровне модуля теста (collection) и нужны самому тесту —
    их удаление перед его же запуском ломает 10 тестов.
    """
    _ensure_structlog_backend()
    yield


#: Уровень корневого stdlib-логгера, зафиксированный ДО collection
#: (ADR-0410). Уровень корневого логгера — process-global состояние:
#: импорт тест-модуля (``from manage import app`` → ``init_application_logging()``)
#: поднимает его до DEBUG профиля, и после этого DEBUG-вызовы в
#: production-коде реально создают LogRecord. Значение, зафиксированное
#: здесь, — единственный легитимный уровень сессии: всё, что меняет его
#: (collection, отдельный тест), откатывается к нему.
_SESSION_ROOT_LOG_LEVEL: int | None = None


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Фиксирует logging-backend до импорта тестовых модулей (ADR-0404).

    ``factory._backend`` — process-global ленивый синглтон: он создаётся при
    ПЕРВОМ вызове ``get_logger()``. Если первый вызов приходится на момент
    циклического импорта, ``structlog_backend`` импортировать не удаётся, и
    фабрика МОЛЧА переключается на stdlib-backend. Тогда логгеры не
    принимают structlog-kwargs (``Logger._log() got an unexpected keyword
    argument 'resource_model'``), а caplog-проверки в других suite'ах видят
    не тот вывод. Здесь backend инициализируется заранее — вне циклов
    импорта.

    Здесь же фиксируется baseline уровня корневого логгера (ADR-0410) —
    до того, как тест-модули успеют его изменить.
    """
    import logging

    from src.backend.core.logging import get_logger

    global _SESSION_ROOT_LOG_LEVEL

    get_logger("testbootstrap")
    _SESSION_ROOT_LOG_LEVEL = logging.getLogger().level


def pytest_collection_finish(session: pytest.Session) -> None:
    """Откатывает уровень корневого логгера после collection (ADR-0410).

    Collection импортирует ВСЕ тест-модули, в т.ч. ``manage`` (CLI-приложение),
    чей импорт поднимает уровень корневого stdlib-логгера до DEBUG профиля.
    Импорт — не тест, поэтому ни одна фикстура не успевает откатить уровень,
    и он остаётся на весь прогон. Из-за этого одни и те же production-вызовы
    в одном suite падают, а в соседнем — нет (order-dependent).

    Здесь уровень возвращается к baseline, зафиксированному в
    ``pytest_configure``, — до запуска первого теста.
    """
    import logging

    if _SESSION_ROOT_LOG_LEVEL is not None:
        logging.getLogger().setLevel(_SESSION_ROOT_LOG_LEVEL)


def pytest_collectstart(collector: pytest.Collector) -> None:
    """Перед collection каждого узла — cleanup pollution от предыдущих.

    Вызываем для ВСЕХ collector-ов (включая Module, Class), потому что
    import в test_claim_pending.py выполняется на module-уровне и
    сохраняет stub в sys.modules ещё до того, как File-коллектор
    попытается собрать конкретные test-функции. После cleanup следующий
    ``import`` в test_base_repository подтянет настоящий пакет через
    ``__init__.py``.
    """
    _cleanup_polluted_modules()


# ── Банк xfail для environment-limited тестов (ADR-0404) ──────────────────────
# Тесты, ограниченные окружением (отсутствующая optional-зависимость, нужен
# живой Temporal-кластер, недетерминированный benchmark), помечаются
# ``xfail`` с причиной и owner-задачей — вместо skip, чтобы сигнал не
# терялся. Подробности и правило роста — в tests/unit/_xfail_environment.py.
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Применяет банк ``xfail`` к environment-limited тестам.

    Args:
        items: Собранные pytest-тесты.

    """
    apply_xfail_environment_bank(items)


# ── DI overrides: snapshot/restore после каждого теста (fix 2026-09-24) ──
# Cache/privacy-тесты пишут ``providers.cache._overrides["redis_client"] = mock``
# напрямую; без cleanup мок утекает в следующие suite'ы ("MagicMock can't be
# awaited" в grpc/mcp/eip при combined-прогоне). Snapshot/restore сохраняет
# и намеренные session-scope override'ы, и изоляцию.
#
# 2026-11-30: пакет ``workflow`` фикстура пропускала целиком. Его ``_overrides`` —
# агрегат-прокси (``MutableMapping``, не ``dict``) над dict'ами подмодулей
# (``_workflow_core``, ``_dlq``, ...), и проверка ``isinstance(ov, dict)`` его
# отсекала. Override, выставленный тестом, переживал тест — order-dependent
# падения (``get_workflow_main_session_provider()`` возвращал ``None``).
# Снимок делается по каждому доменному dict'у отдельно: восстановление через
# агрегатную точку записи разнесло бы ключи по чужим доменам.
import pytest as _pytest


@_pytest.fixture(autouse=True)
def _restore_di_overrides():
    from src.backend.core.di.providers import ai as _ai
    from src.backend.core.di.providers import cache as _cache
    from src.backend.core.di.providers import http as _http
    from src.backend.core.di.providers import storage as _storage
    from src.backend.core.di.providers.workflow import _overrides_store as _store

    dicts: list[dict] = []
    for m in (_cache, _ai, _http, _storage):
        ov = getattr(m, "_overrides", None)
        if isinstance(ov, dict) and all(ov is not seen for seen in dicts):
            dicts.append(ov)
    for domain in getattr(_store, "_domains", ()):
        if isinstance(domain, dict) and all(domain is not seen for seen in dicts):
            dicts.append(domain)

    snapshot = [(ov, dict(ov)) for ov in dicts]
    yield
    for ov, saved in snapshot:
        ov.clear()
        ov.update(saved)


@_pytest.fixture(autouse=True)
def _reset_app_state_singletons():
    """Сбрасывать кэши декораторов ``app_state_singleton`` после теста.

    Кэш — process-global: если тест подменил конструктор (например
    ``PipelineVersionManager``), созданный mock оставался в кэше навсегда →
    следующий тест в том же воркере получал mock вместо реального объекта
    (order-dependent падения, волна 33). Сброс делается после **каждого**
    теста — точечные фикстуры в отдельных файлах покрывали лишь часть
    поллитеров.

    Yields:
        None — внутри блока состояние не меняется.

    """
    yield
    from src.backend.core.di.app_state import reset_app_state

    reset_app_state()


@_pytest.fixture(autouse=True)
def _reset_circuit_breaker_registry():
    """Сбрасывать реестр автоматов защиты после каждого теста.

    Именованные breaker'ы (``http_client``, ``llm_call_processor``, …) живут в
    процесс-глобальном реестре, а порог считается на каждую попытку под
    ``guard()``. «Отказные» тесты одного модуля набирали порог, и следующий
    тест на успех падал с ``Circuit … is open`` — в зависимости от порядка
    (полный перемешанный прогон, seed 101/202/303: ``test_base_client``,
    ``test_llmcall_processor``). Точечный сброс в одном модуле покрывал лишь
    одного polluter'а — как и с DI-override'ами и синглтонами выше, сброс
    делается после **каждого** теста. ``BreakerRegistry.reset()`` предназначен
    именно для фикстур.

    Yields:
        None — внутри блока состояние не меняется.

    """
    yield
    from src.backend.core.resilience.breaker import get_breaker_registry

    get_breaker_registry().reset()


@_pytest.fixture(autouse=True)
def _reset_correlation_context():
    """Сбрасывать correlation/request/tenant ContextVar'ы после каждого теста.

    Как и tenant-контекст, correlation-id — process-global ContextVar: тест,
    выставивший его, оставлял значение следующим тестам. В outbox-запись
    попадал заголовок ``correlation_id`` от чужого теста → падение
    «headers == {}» (order-dependent, волна 33).

    Yields:
        None — внутри блока контекст не меняется.

    """
    from src.backend.core.observability.correlation import (
        correlation_id_var,
        request_id_var,
        tenant_id_var,
    )

    saved = (correlation_id_var.get(), request_id_var.get(), tenant_id_var.get())
    try:
        yield
    finally:
        correlation_id_var.set(saved[0])
        request_id_var.set(saved[1])
        tenant_id_var.set(saved[2])


# ── Tenant ContextVar: сброс после каждого теста (P1 test isolation) ──
# core.tenancy._current — общепроцессный ContextVar. Многие тесты вызывают
# set_tenant() напрямую и не отвязывают контекст, из-за чего tenant предыдущего
# теста протекает в следующий. Воспроизведено детектором:
#   tests/unit/core/security/test_reaudit_n1_n3_n4.py оставляет tenant='tenant-a',
#   и любой следующий тест в том же процессе видит чужой tenant.
# Особенно опасно для security-модулей: подмена tenant'а меняет исход проверки.
@_pytest.fixture(autouse=True)
def _reset_tenant_context():
    """Сбрасывает tenant-контекст до и после каждого теста.

    Yields:
        None: фикстура только управляет состоянием.

    """
    from src.backend.core import tenancy as _tenancy

    # ContextVar объявлен в пакете tenancy, а не в модуле sqlalchemy_filter.
    # Сбрасываем напрямую: set(None) + reset(token) эквивалентен очистке, но
    # сохраняет корректную семантику ContextVar (reset обязан идёт тем же var).
    _tenancy._current.set(None)
    yield
    _tenancy._current.set(None)
    assert _tenancy.get_tenant_id() == "", "фикстура сброса tenant не сработала"


# ── Workflow registry: cleanup после каждого теста (fix test pollution) ──
# test_emitter/test_registry мутируют singleton workflow_registry._classes,
# что утекает в последующие suite'ы (emitter → Temporal interceptor → privacy).
@_pytest.fixture(autouse=True)
def _restore_workflow_registry():
    from src.backend.core.workflow_registry import workflow_registry as _wr

    snapshot = dict(_wr._classes)
    yield
    _wr._classes.clear()
    _wr._classes.update(snapshot)


# ── sys.modules-подмены: cleanup до и после КАЖДОГО теста ──
# Хук ``pytest_collectstart`` выше ловит только загрязнение, возникшее на
# этапе collection. Но pytest собирает ВСЕ модули до запуска первого теста,
# а часть фронтенд-тестов ставит моки прямо во время выполнения
# (``_load_page_module()`` в test_91_operational_costs_imports.py). Такие
# моки переживают collection и достаются следующим сьютам уже на этапе run:
# без этого фикстуры polars-мок из фронтенд-теста ломал
# ``importorskip("polars")`` в dsl-тестах, и они падали вместо skip.
@_pytest.fixture(autouse=True)
def _purge_polluted_modules():
    _cleanup_polluted_modules()
    yield
    _cleanup_polluted_modules()


# ── Корневой логгер: восстановление уровня и handler'ов (ADR-0404) ───────────
# ``init_application_logging()`` (tests/unit/infrastructure/logging/
# test_settings_driven_init.py) выставляет корневому stdlib-логгеру уровень
# из активного профиля (в dev это DEBUG) и НЕ восстанавливает его. После
# этого любой ``logging.getLogger(...).debug(msg, extra={...})`` в
# production-коде реально создаёт LogRecord — и падает на зарезервированных
# атрибутах («Attempt to overwrite 'name' in LogRecord»), а structlog-style
# kwargs («resource_model=...») дают «Logger._log() got an unexpected
# keyword argument». В изоляции те же вызовы — no-op (уровень выше DEBUG),
# поэтому дефект проявлялся только в полном прогоне.
#
# ADR-0410: восстанавливать нужно не «значение на входе теста» (оно уже
# может быть загрязнено импортом соседнего модуля), а ЕДИНСТВЕННЫЙ
# baseline сессии, зафиксированный в ``pytest_configure`` до collection.
@_pytest.fixture(autouse=True)
def _restore_root_logger():
    """Восстанавливает уровень и handler'ы корневого stdlib-логгера."""
    import logging

    root = logging.getLogger()
    saved_handlers = list(root.handlers)
    baseline = (
        _SESSION_ROOT_LOG_LEVEL if _SESSION_ROOT_LOG_LEVEL is not None else root.level
    )
    yield
    root.setLevel(baseline)
    root.handlers[:] = saved_handlers


# ── Глобальный action-реестр: изоляция импорта приложения (ADR-0410) ────────
# ``import src.backend.main`` / ``import manage`` поднимают bootstrap
# приложения, который регистрирует ~190 legacy-action'ов через
# ``ActionHandlerRegistry.register()``. Такая регистрация создаёт МИНИМАЛЬНЫЕ
# метаданные (``transports=()``), и они остаются в глобальном реестре до конца
# сессии. Из-за этого контракт-тест метаданных
# (``tests/unit/dsl/test_action_metadata_contract.py``) видел в реестре чужие
# legacy-объявления и падал на «transports пуст» — при том, что
# декларативные метаданные API v1 (проверяемый контракт) валидны.
#
# Контекстный менеджер снимает ТОЛЬКО legacy-регистрации bootstrap'а.
# Декларативные метаданные (полные, с непустыми ``transports``) остаются:
# именно они являются проверяемым контрактом.
@contextmanager
def isolated_action_registry() -> Iterator[None]:
    """Изолировать legacy-регистрации bootstrap'а в глобальном action-реестре."""
    from src.backend.dsl.commands.action_registry import action_handler_registry

    before = set(action_handler_registry._metadata)
    try:
        yield
    finally:
        added = set(action_handler_registry._metadata) - before
        for name in added:
            meta = action_handler_registry._metadata.get(name)
            if meta is not None and not meta.transports:
                action_handler_registry._metadata.pop(name, None)
                action_handler_registry._handlers.pop(name, None)


# ── TaskRegistry: снятие «закрыт» после каждого теста (fix test pollution) ──
# ``TaskRegistry.shutdown_all()`` выставляет ``_closed = True`` НАВСЕГДА, а
# ``get_task_registry()`` возвращает тот же синглтон. В проде это корректно:
# shutdown зовётся только на выходе процесса
# (plugins/composition/lifecycle/shutdown.py:245), и новых задач после него
# быть не должно — fail-closed.
#
# В тестах тот же вызов (lifespan/app-shutdown) навсегда оставлял глобал
# закрытым для всего процесса, и каждый последующий ``create_task`` падал с
# «TaskRegistry уже закрыт» — каскадом 31 падения в whole-tree прогоне.
# Восстановление выполняет уже существующий публичный метод
# ``reset_for_tests()``; новый API в продукт не добавлялся.
@_pytest.fixture(autouse=True)
def _restore_task_registry():
    from src.backend.core.utils.task_registry import get_task_registry as _get_reg

    yield
    _get_reg().reset_for_tests()


# ── Окружение процесса: восстановление после теста + гейт утечек (2026-11-30) ──
# Диагностический прогон с плагином-пробником (полный перемешанный набор, seed
# 202) нашёл 12 ключей, остававшихся изменёнными в ``os.environ`` даже после всех
# teardown. Типовая схема: фикстура делает ``monkeypatch.delenv`` по
# ОТСУТСТВУЮЩЕМУ ключу (такая операция не запоминается), а тест пишет в
# ``os.environ`` напрямую — и первый пишущий тест класса оставляет своё
# значение на весь процесс. ``test_profile_focused`` оставлял ``APP_PROFILE=prod``:
# все последующие тесты воркера читали prod-профиль, а подпроцессы гейта
# pollution-пар падали при коллекции («JupyterHubSettings: api_token обязателен
# при enabled=true»); защита пометила 22 теста. Как и с DI-override'ами,
# синглтонами и автоматами защиты, изоляция делается после **каждого** теста; сам
# загрязнитель получает ошибку.

#: Ключи, изменение которых во время теста допустимо и утечкой не считается
#: (восстанавливаются наравне с прочими).
ENV_LEAK_ALLOWLIST: frozenset[str] = frozenset(
    {
        # Служебный ключ pytest (имя текущего теста).
        "PYTEST_CURRENT_TEST"
    }
)

#: Ключи, которыми владеют сами сторонние библиотеки: выставляются при импорте,
#: а не тестом. Утечкой не считаются и при восстановлении не трогаются —
#: библиотека выставила ключ для себя, и удалять его из-под неё нельзя. Список
#: снят с полного обычного прогона (2026-11-30): 32 ложных ошибки до введения
#: категории, все — эти ключи. Освобождение абсолютное: прямая запись тестом в
#: такой ключ не восстанавливается и не сообщается (таких тестов нет — grep);
#: сузить категорию до «ключ добавлен, а не изменён» — следующий шаг.
ENV_LIBRARY_OWNED_KEYS: frozenset[str] = frozenset(
    {
        # polars/__init__.py: конфигурация аллокатора.
        "_RJEM_MALLOC_CONF",
        # torch/_inductor/cpp_builder.py: дублирование libgomp.
        "KMP_DUPLICATE_LIB_OK",
        # sklearn/__init__.py и joblib/__init__.py: setdefault при импорте
        # (обход ошибки intel-openmp 2019.5).
        "KMP_INIT_AT_FORK",
        # torch/_inductor/cpp_builder.py: каталог кэша компилятора inductor.
        "TORCHINDUCTOR_CACHE_DIR",
        # streamlit/__init__.py: безусловно пишет "Agg" при импорте (matplotlib
        # ключ только читает).
        "MPLBACKEND",
    }
)


def env_leaks(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """Ключи, добавленные, удалённые или изменённые за время теста.

    Args:
        before: Снимок окружения до теста.
        after: Снимок окружения после теста.

    Returns:
        Отсортированный список ключей вне ``ENV_LEAK_ALLOWLIST`` и
        ``ENV_LIBRARY_OWNED_KEYS``.
    """
    changed = {
        key for key in before.keys() | after.keys() if before.get(key) != after.get(key)
    }
    return sorted(changed - ENV_LEAK_ALLOWLIST - ENV_LIBRARY_OWNED_KEYS)


def restore_environ(before: dict[str, str]) -> None:
    """Вернуть ``os.environ`` к снимку ``before`` (кроме ключей библиотек).

    Ключи из ``ENV_LIBRARY_OWNED_KEYS`` сохраняются как есть.

    Args:
        before: Снимок окружения.
    """
    for key in [
        key
        for key in os.environ
        if key not in before and key not in ENV_LIBRARY_OWNED_KEYS
    ]:
        del os.environ[key]
    for key, value in before.items():
        if key not in ENV_LIBRARY_OWNED_KEYS and os.environ.get(key) != value:
            os.environ[key] = value


@_pytest.fixture(autouse=True)
def _restore_os_environ() -> Iterator[None]:
    """Окружение процесса восстанавливается после теста; утечка — ошибка теста.

    До фикстуры тест мог оставить в ``os.environ`` что угодно (профиль
    ``APP_PROFILE``, ключи внешних сервисов, пути сокетов): это наследовалось
    следующими тестами того же воркера И подпроцессами. Восстановление
    защищает жертвы; ``fail`` в teardown помечает самого загрязнителя.

    Yields:
        None — внутри блока окружение не меняется.
    """
    before = dict(os.environ)
    yield
    leaked = env_leaks(before, dict(os.environ))
    restore_environ(before)
    if leaked:
        _pytest.fail(
            "тест оставил изменённым окружение процесса: "
            + ", ".join(leaked)
            + " — используйте monkeypatch.setenv / delenv (прямая запись "
            "os.environ не восстанавливается)",
            pytrace=False,
        )


TraceHook = Callable[[FrameType, str, Any], Any]
"""Тип трассировочного хука (``sys.settrace`` / ``sys.setprofile`` / ``threading.settrace``)."""


@dataclasses.dataclass(frozen=True, slots=True)
class ProcessGlobals:
    """Снимок process-global состояния, влияющего на скорость и поведение всего процесса.

    Состав отобран по диагностике полного единого прогона ``tests/unit``
    (2026-11-30, ~25 000 тестов): менялись только ``tracemalloc`` (код
    репозитория — монитор ресурсов плагинов) и ``gc.callbacks``
    (одноразовая регистрация библиотекой, в защиту не входит). Остальные
    параметры не менялись ни разу — на текущем наборе ложных ошибок нет.

    Хуки ``sys.settrace``/``setprofile``/``threading.settrace`` привязаны к
    потоку: снимок видит только поток теста, утечки из потоков пула — вне
    поля зрения.
    """

    tracemalloc: bool
    gc_enabled: bool
    gc_threshold: tuple[int, int, int]
    trace: TraceHook | None
    profile: TraceHook | None
    thread_trace: TraceHook | None
    switch_interval: float

    @classmethod
    def capture(cls) -> ProcessGlobals:
        """Снять текущее состояние."""
        first, second, third = gc.get_threshold()
        return cls(
            tracemalloc=tracemalloc.is_tracing(),
            gc_enabled=gc.isenabled(),
            gc_threshold=(first, second, third),
            trace=sys.gettrace(),
            profile=sys.getprofile(),
            thread_trace=threading.gettrace(),
            switch_interval=sys.getswitchinterval(),
        )

    def leaks(self, other: ProcessGlobals) -> list[str]:
        """Имена параметров, изменившихся между снимками ``self`` (до) и ``other`` (после)."""
        return sorted(
            field.name
            for field in dataclasses.fields(self)
            if getattr(self, field.name) != getattr(other, field.name)
        )

    def restore(self) -> None:
        """Вернуть состояние к снимку (данные и глубина traceback tracemalloc не восстанавливаются — только режим)."""
        tracing = tracemalloc.is_tracing()
        if self.tracemalloc and not tracing:
            tracemalloc.start(1)
        elif not self.tracemalloc and tracing:
            tracemalloc.stop()
        gc.set_threshold(*self.gc_threshold)
        if self.gc_enabled:
            gc.enable()
        else:
            gc.disable()
        sys.settrace(self.trace)
        sys.setprofile(self.profile)
        threading.settrace(self.thread_trace)
        sys.setswitchinterval(self.switch_interval)


@_pytest.fixture(autouse=True)
def _restore_process_globals() -> Iterator[None]:
    """Process-global состояние восстанавливается после теста; утечка — ошибка теста.

    Диагностика полного единого прогона (2026-11-30): тест, запускающий и
    останавливающий ``PluginResourceMonitor``, оставлял включённым
    ``tracemalloc`` — состояние всего процесса. Каждый следующий тест, тяжёлый
    по аллокациям, шёл до 18x дольше: ``tools/check_layers`` не укладывался в
    таймаут 300 с, тогда как в обычном и перемешанных прогонах (xdist, файлы
    распределены по воркерам) не воспроизводился. То же семейство — пороги GC,
    трассировочные хуки, интервал переключения GIL. Восстановление защищает
    жертвы; ``fail`` в teardown помечает самого загрязнителя.

    Yields:
        None — внутри блока состояние не меняется.
    """
    before = ProcessGlobals.capture()
    yield
    leaked = before.leaks(ProcessGlobals.capture())
    before.restore()
    if leaked:
        _pytest.fail(
            "тест оставил изменённым process-global состояние: "
            + ", ".join(leaked)
            + " — восстановите в fixture (try/finally); tracemalloc/gc/хуки "
            "трассировки действуют на весь процесс",
            pytrace=False,
        )


# Кэш полного графа polars — один раз на воркер (см. _preload_polars).
_preload_polars()
