"""Модуль отвечает за модель записи TLS-сертификата в хранилище CertStore.

:class:`CertEntry` — dataclass с полями service_id, PEM, fingerprint,
expires_at, description и version; её возвращают бэкенды и фасад ``store.py``.
``make_cert_entry`` строит запись с fingerprint и сроком действия-заглушкой
для file- и env-бэкендов, у которых нет полных метаданных.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime


def _fingerprint(pem: str) -> str:
    """SHA-256 fingerprint от PEM (hex, lower)."""
    return hashlib.sha256(pem.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class CertEntry:
    """Запись сертификата в hot-cache / возвращаемый набор полей."""

    service_id: str
    pem: str
    fingerprint: str
    expires_at: datetime
    description: str | None = None
    version: int = 1


def make_cert_entry(service_id: str, pem: str) -> CertEntry:
    """Factory для CertEntry с дефолтным fingerprint + expires_at.

    Используется в backend'ах без полной metadata (file, env).
    Production backends (vault, postgres) сохраняют реальные fingerprint + expires_at.
    """
    from datetime import datetime

    from src.backend.infrastructure.security.cert_store.models import _fingerprint

    return CertEntry(
        service_id=service_id,
        pem=pem,
        fingerprint=_fingerprint(pem),
        expires_at=datetime.now(UTC).replace(year=2099),
    )
