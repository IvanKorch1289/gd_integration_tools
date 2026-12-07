"""Пакет отвечает за асинхронный клиент Active Directory/LDAP.

:class:`AdDirectoryClient` (``client.py``) проверяет учётные данные (bind),
ищет пользователя и его группы; ``state.py`` содержит :class:`AdAuthError`,
:class:`AdSearchEntry` и реэкспорт :class:`AdServerConfig` из
``core.auth.ldap_contract``.
"""

from __future__ import annotations

from src.backend.services.auth.ad_directory_client.client import AdDirectoryClient
from src.backend.services.auth.ad_directory_client.state import (
    AdAuthError,
    AdSearchEntry,
    AdServerConfig,
)

__all__ = ("AdAuthError", "AdDirectoryClient", "AdSearchEntry", "AdServerConfig")
