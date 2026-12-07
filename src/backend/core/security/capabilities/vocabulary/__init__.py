"""Пакет описывает словарь capabilities, известных платформе.
:class:`CapabilityVocabulary` (``vocabulary.py``) — реестр определений
(``register``, ``get``, ``all``, ``public_capabilities``, ``validate_ref``).
:class:`CapabilityDef` (``models.py``) хранит имя, ``ScopeMatcher``, флаги
``scope_required`` и ``public``, описание и алиасы; наполнение каталогом по
умолчанию — :func:`build_default_vocabulary` в ``defaults/``.
"""

from __future__ import annotations

from src.backend.core.security.capabilities.vocabulary.defaults import (
    build_default_vocabulary,
)
from src.backend.core.security.capabilities.vocabulary.models import CapabilityDef
from src.backend.core.security.capabilities.vocabulary.vocabulary import (
    CapabilityVocabulary,
)

__all__ = ("CapabilityDef", "CapabilityVocabulary", "build_default_vocabulary")
