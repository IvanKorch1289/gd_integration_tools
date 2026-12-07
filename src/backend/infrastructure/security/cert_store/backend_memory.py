"""Бэкенд сертификатов в памяти процесса ``MemoryCertBackend``.
Текущие версии хранит в dict, историю — в списке: ``save()`` наращивает
версию и добавляет запись в историю, ``set()`` сохраняет со сроком
годности один год, ``delete()`` удаляет текущую запись (история
остаётся), ``list_expiring()`` фильтрует по ``expires_at``.
Наследует ``CertBackend`` (``backend_base.py``); для тестов и стендов без БД.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.backend.infrastructure.security.cert_store.backend_base import CertBackend
from src.backend.infrastructure.security.cert_store.models import (
    CertEntry,
    _fingerprint,
)


@dataclass
class MemoryCertBackend(CertBackend):
    """In-process бэкенд (тесты, dev-стенд без БД)."""

    name = "memory"

    def __init__(self) -> None:
        self._data: dict[str, CertEntry] = {}
        self._history: list[CertEntry] = []

    async def get(self, service_id: str) -> CertEntry | None:
        """Получить cert по ``service_id`` (latest version)."""
        return self._data.get(service_id)

    async def save(
        self,
        service_id: str,
        pem: str,
        expires_at: datetime,
        *,
        description: str | None = None,
        uploaded_by: str | None = None,
    ) -> CertEntry:
        """Сохранить cert (PEM + metadata) + track history."""
        prev = self._data.get(service_id)
        version = (prev.version + 1) if prev else 1
        entry = CertEntry(
            service_id=service_id,
            pem=pem,
            fingerprint=_fingerprint(pem),
            expires_at=expires_at,
            description=description,
            version=version,
        )
        self._data[service_id] = entry
        self._history.append(entry)
        return entry

    async def history(self, service_id: str) -> list[CertEntry]:
        """История versions для ``service_id`` (audit trail)."""
        return [e for e in self._history if e.service_id == service_id]

    async def list_expiring(self, before: datetime) -> list[CertEntry]:
        """Список certs с expiration < ``before``."""
        return [e for e in self._data.values() if e.expires_at <= before]

    async def set(self, service_id: str, pem: str) -> None:
        """In-memory ``set`` — alias для ``save`` с default expiry (1 год)."""
        from datetime import UTC, timedelta

        await self.save(service_id, pem, datetime.now(tz=UTC) + timedelta(days=365))

    async def delete(self, service_id: str) -> bool:
        """In-memory delete — pop из dict. Возвращает ``True`` если запись была."""
        return self._data.pop(service_id, None) is not None
