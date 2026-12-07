"""Пакет S3-клиента: абстрактный контракт и реализация на aiobotocore.
``base.py`` — ``BaseS3Client`` (абстрактные операции с объектами и
бакетом); ``client.py`` — ``S3Client`` (ленивое подключение, circuit
breaker, health check). ``get_s3_client()`` создаёт экземпляр из
``settings.storage``; модульный ``__getattr__`` отдаёт экземпляр по имени
``s3_client``.
"""

from __future__ import annotations

from typing import Any as Any

from src.backend.core.config.settings import settings
from src.backend.infrastructure.clients.storage.s3_pool.base import BaseS3Client
from src.backend.infrastructure.clients.storage.s3_pool.client import S3Client

__all__ = ("BaseS3Client", "S3Client", "get_s3_client")


def get_s3_client() -> S3Client:
    """Создаёт ``S3Client`` — лениво, не при импорте модуля.

    Каждый вызов возвращает новый экземпляр. aiobotocore — опциональная
    зависимость; ``S3Client.__init__`` лениво обходит её отсутствие, поэтому
    импорт модуля не падает в dev_light окружении.
    """
    return S3Client(settings=settings.storage)


def __getattr__(name: str) -> Any:
    """Module-level lazy accessor для backward compat ``s3_client``."""
    if name == "s3_client":
        return get_s3_client()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
