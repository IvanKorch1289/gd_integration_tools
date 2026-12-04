"""Флаги функциональности: секреты, десериализация, PII.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``SecurityFlags`` входит в :class:`FeatureFlags` через множественное наследование.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class SecurityFlags(BaseSettings):
    """Секреты, десериализация, PII — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    vault_rotation_enabled: bool = Field(
        default=True,
        title="Secrets: scheduled Vault secret rotation hook (без рестарта)",
        description=(
            "K1 Wave 1. Owner: K1 Auth/Secrets. ETA: S3-W1. "
            "Активирует VaultSecretRotator — фоновую задачу, периодически "
            "перечитывающую Vault paths и обновляющую in-memory cache. "
            "default-OFF до integration-test с реальным Vault в staging."
        ),
    )

    restricted_unpickler_enabled: bool = Field(
        default=False,
        title="RestrictedUnpickler для pickle-десериализации",
        description=(
            "(P2.1 close-out). Когда True — новые pickle-вызовы "
            "должны использовать ``safe_loads`` из core.security.restricted_unpickler. "
            "Legacy ``pickle.loads`` остаётся в trusted-only местах "
            "(MemoryBackend, EIP marshal c explicit provenance check). "
            "default-OFF: активация отложена до добавления network cache backend "
            "(roadmap). Fail-closed по дизайну: неизвестные модули "
            "→ ``pickle.UnpicklingError``."
        ),
    )

    pii_streaming_fail_closed: bool = Field(
        default=False,
        title="PII-redaction в SSE-потоках: fail-closed вместо best-effort",
        description=(
            "Локализация: в SSE-обработчике при сбое PII-редирекции "
            "чunks прокидывались БЕЗ редактирования (fail-open), а в логе "
            "указывалось «Set FEATURE_PII_STREAMING_FAIL_CLOSED=true» — такого "
            "флага в реестре не было, escape-hatch молча ничего не делал. "
            "True — сбой редирекции обрывает поток (fail-closed, данные не "
            "уходят без редактирования); False (по умолчанию) — прежнее "
            "best-effort поведение с warning-логом."
        ),
    )


__all__ = ("SecurityFlags",)
