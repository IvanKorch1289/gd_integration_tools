"""Определяет ошибку, запись поиска и конфигурацию сервера для AD/LDAP-клиента.

:class:`AdAuthError` — единое исключение (нет ``ldap3``, недопустимые символы
в login или DN, сбой bind или поиска). :class:`AdSearchEntry` — найденный
пользователь: DN, атрибуты и DN его групп. :class:`AdServerConfig` здесь
реэкспортирован из ``core.auth.ldap_contract``; использует их ``client.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.backend.core.auth.ldap_contract import AdServerConfig as _AdServerConfig

AdServerConfig = _AdServerConfig


class AdAuthError(Exception):
    """Ошибка bind/search/credentials в AD/LDAP.

    Используется как единая точка ошибок: invalid credentials,
    server unreachable, search filter rejected.
    """


@dataclass
class AdSearchEntry:
    """Результат AD search.

    Attributes:
        dn: Distinguished Name пользователя.
        attributes: Атрибуты пользователя (mail/displayName/department/...).
        groups: DN всех групп пользователя (resolve'нные через memberOf).

    """

    dn: str
    attributes: Mapping[str, Any]
    groups: tuple[str, ...] = ()
