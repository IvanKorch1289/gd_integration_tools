"""Единый реестр feature-flag'ов проекта.

Назначение:
    Централизованное место для всех runtime feature-flag'ов, влияющих на
    поведение приложения. По правилу проекта любой новый код, влияющий
    на runtime, идёт под default-OFF feature-flag.

Принципы:
    - default-OFF для всех новых flag'ов;
    - переход на default-ON — отдельным PR после staging-smoke;
    - переменная окружения переопределяет default;
    - flag-deprecation — отдельный шаг с пометкой ``# DEPRECATED`` и
      ``removal_version`` в коде.

Использование:
    Через pydantic-settings (env_prefix=FEATURE_):

        from src.backend.core.config.features import feature_flags  # noqa: F401 — re-export

        if feature_flags.waf_outbound_via_facade:
            await OutboundHttpClient.request(...)
        else:
            await httpx_legacy.request(...)

Аудит:
    tools/checks/check_feature_flags.py --strict проверяет, что все
    feature-flag, упомянутые в коде через `feature_flags.<name>`, имеют
    запись в этом модуле и соответствующий audit-комментарий.

Структура пакета
-----------------
Каждый домен лежит отдельным модулем с классом-миксином ``*Flags``
(BaseSettings); :class:`FeatureFlags` собирает их множественным
наследованием. Импорт ``from ...features import X`` работает без изменений.
"""

from __future__ import annotations

from typing import ClassVar as ClassVar
from typing import Literal as Literal

from pydantic import Field as Field
from pydantic_settings import SettingsConfigDict as SettingsConfigDict

from src.backend.core.config.config_loader import (
    BaseSettingsWithLoader as BaseSettingsWithLoader,
)
from src.backend.core.config.features.ai import AIFlags as AIFlags
from src.backend.core.config.features.ai_rag import AIRAGFlags as AIRAGFlags
from src.backend.core.config.features.auth import AuthFlags as AuthFlags
from src.backend.core.config.features.billing import BillingFlags as BillingFlags
from src.backend.core.config.features.dsl import DSLFlags as DSLFlags
from src.backend.core.config.features.experimental import (
    ExperimentalFlags as ExperimentalFlags,
)
from src.backend.core.config.features.infrastructure import (
    InfrastructureFlags as InfrastructureFlags,
)
from src.backend.core.config.features.net import NetFlags as NetFlags
from src.backend.core.config.features.observability import (
    ObservabilityFlags as ObservabilityFlags,
)
from src.backend.core.config.features.plugins import PluginsFlags as PluginsFlags
from src.backend.core.config.features.resilience import (
    ResilienceFlags as ResilienceFlags,
)
from src.backend.core.config.features.security import SecurityFlags as SecurityFlags
from src.backend.core.config.features.sprint5 import Sprint5Flags as Sprint5Flags
from src.backend.core.config.features.sprint5_dsl import (
    Sprint5DSLFlags as Sprint5DSLFlags,
)
from src.backend.core.config.features.sprint5_k2 import Sprint5K2Flags as Sprint5K2Flags
from src.backend.core.config.features.sprint6 import Sprint6Flags as Sprint6Flags
from src.backend.core.config.features.sprint7 import Sprint7Flags as Sprint7Flags
from src.backend.core.config.features.sprint19_ai import (
    Sprint19AIFlags as Sprint19AIFlags,
)
from src.backend.core.config.features.sprint19_dx import (
    Sprint19DXFlags as Sprint19DXFlags,
)
from src.backend.core.config.features.sprints_15_17 import (
    Sprints1517Flags as Sprints1517Flags,
)
from src.backend.core.config.features.sprints_18_21 import (
    Sprints1821Flags as Sprints1821Flags,
)
from src.backend.core.config.features.sprints_24_27 import (
    Sprints2427Flags as Sprints2427Flags,
)
from src.backend.core.config.features.workflow import WorkflowFlags as WorkflowFlags

__all__ = ("FeatureFlags", "feature_flags")


class FeatureFlags(
    AuthFlags,
    SecurityFlags,
    ObservabilityFlags,
    NetFlags,
    PluginsFlags,
    WorkflowFlags,
    AIFlags,
    AIRAGFlags,
    DSLFlags,
    ExperimentalFlags,
    InfrastructureFlags,
    ResilienceFlags,
    BillingFlags,
    Sprint5Flags,
    Sprint5K2Flags,
    Sprint5DSLFlags,
    Sprint6Flags,
    Sprint7Flags,
    Sprint19AIFlags,
    Sprint19DXFlags,
    Sprints1517Flags,
    Sprints1821Flags,
    Sprints2427Flags,
    BaseSettingsWithLoader,
):
    """Реестр runtime feature-flag.

    Все flag — default-OFF. Имя поля → переменная окружения с префиксом FEATURE_,
    верхним регистром (waf_outbound_via_facade → FEATURE_WAF_OUTBOUND_VIA_FACADE).

    Переход в default-ON — отдельным PR после staging-smoke, с обновлением
    audit-комментария. Состав (миксины в порядке наследования):
    - ``AuthFlags`` — аутентификация (mTLS, mobile JWT) (``auth.py``, 3 поля)
    - ``SecurityFlags`` — секреты, десериализация, PII (``security.py``, 3 поля)
    - ``ObservabilityFlags`` — tracing и audit (``observability.py``, 3 поля)
    - ``NetFlags`` — сеть и WAF (``net.py``, 2 поля)
    - ``PluginsFlags`` — расширения (plugins) (``plugins.py``, 2 поля)
    - ``WorkflowFlags`` — workflow engine (``workflow.py``, 6 полей)
    - ``AIFlags`` — AI — gateway, LLM, memory, RAG-кэш (``ai.py``, 12 полей)
    - ``AIRAGFlags`` — AI/RAG и расширения workflow (``ai_rag.py``, 28 полей)
    - ``DSLFlags`` — DSL, LSP и developer experience (``dsl.py``, 16 полей)
    - ``ExperimentalFlags`` — экспериментальные (eventbus, activity, OpenFeature, semver плагинов, frontend) (``experimental.py``, 8 полей)
    - ``InfrastructureFlags`` — смешанный домен — AI/RAG-инфраструктура, ingest, sandbox, frontend, rule engine (``infrastructure.py``, 33 поля)
    - ``ResilienceFlags`` — устойчивость и масштабирование (``resilience.py``, 7 полей)
    - ``BillingFlags`` — billing и расширения (``billing.py``, 4 поля)
    - ``Sprint5Flags`` — security и DLQ (``sprint5.py``, 4 поля)
    - ``Sprint5K2Flags`` — resilience и производительность (``sprint5_k2.py``, 5 полей)
    - ``Sprint5DSLFlags`` — DSL-процессоры и workflow (``sprint5_dsl.py``, 30 полей)
    - ``Sprint6Flags`` — security, resilience, DSL, AI и frontend (``sprint6.py``, 20 полей)
    - ``Sprint7Flags`` — AI/RAG и DSL/workflow (``sprint7.py``, 5 полей)
    - ``Sprint19AIFlags`` — resilience, AI safety и frontend/DX (``sprint19_ai.py``, 11 полей)
    - ``Sprint19DXFlags`` — DSL/DX, маршруты, RAG, RPA и banking-AI (``sprint19_dx.py``, 13 полей)
    - ``Sprints1517Flags`` — DX tooling, innovation и закрытие GAP (``sprints_15_17.py``, 17 полей)
    - ``Sprints1821Flags`` — security, multi-tenancy, observability и sandbox (``sprints_18_21.py``, 18 полей)
    - ``Sprints2427Flags`` — AI safety, AI gateway/policy, prompts и agent DSL (``sprints_24_27.py``, 13 полей)
    - ``BaseSettingsWithLoader`` — базовый класс настроек (YAML-loader)

    Собственные поля ``FeatureFlags``: 2.
    """

    yaml_group: ClassVar[str] = "features"
    model_config = SettingsConfigDict(
        env_prefix="FEATURE_", extra="forbid", validate_default=True
    )

    # Выбор реализации (Literal), а не флаг — потому остаётся в базовом классе.

    scheduler_backend: Literal["apscheduler", "temporal"] = Field(
        default="apscheduler",
        title="Выбор SchedulerBackend (APScheduler default / Temporal stub)",
        description=(
            "Выбор реализации :class:`SchedulerBackend` "
            "из :mod:`core.interfaces.scheduler`. 'apscheduler' — стабильный "
            "production-путь поверх SchedulerManager. 'temporal' — stub "
            "(NotImplementedError) до реализации Temporal Schedule API."
        ),
    )


feature_flags = FeatureFlags()
