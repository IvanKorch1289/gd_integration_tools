"""Абстрактный контракт ``CertBackend`` постоянного хранилища сертификатов.
Объявляет ``get``, ``save`` (PEM + метаданные + история), ``set``
(без метаданных), ``delete``, ``history`` и ``list_expiring``.
Реализации — ``MemoryCertBackend``, ``PostgresCertBackend``,
``VaultCertBackend``, ``MongoCertBackend`` и другие ``backend_*``;
используется фасадом ``CertStore`` из ``store.py``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from src.backend.infrastructure.security.cert_store.models import CertEntry


@dataclass(slots=True)
class CertBackend(ABC):
    """Контракт persistent-бэкенда сертификатов."""

    name: str = "base"

    @abstractmethod
    async def get(self, service_id: str) -> CertEntry | None:
        """Получить cert по ``service_id`` (abstract)."""
        ...

    @abstractmethod
    async def save(
        self,
        service_id: str,
        pem: str,
        expires_at: datetime,
        *,
        description: str | None = None,
        uploaded_by: str | None = None,
    ) -> CertEntry:
        """Сохранить cert + history (abstract)."""
        ...

    @abstractmethod
    async def set(self, service_id: str, pem: str) -> None:
        """Простой setter без метаданных (``save``-эквивалент).

        Используется :class:`FallbackCertBackend` (primary delegation) и
        :class:`CertFileWatcher` (hot-reload). Контрактно отличается от
        ``save`` тем, что ``expires_at`` берётся из default-policy бэкенда.
        """

    @abstractmethod
    async def delete(self, service_id: str) -> bool:
        """Удалить сертификат. Возвращает ``True`` если запись существовала."""

    @abstractmethod
    async def history(self, service_id: str) -> list[CertEntry]:
        """История versions для ``service_id`` (abstract)."""
        ...

    @abstractmethod
    async def list_expiring(self, before: datetime) -> list[CertEntry]:
        """Список certs с expiration < ``before`` (abstract)."""
        ...
