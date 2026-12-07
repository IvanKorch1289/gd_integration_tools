"""Пакет базовых классов репозиториев: контракт и SQLAlchemy-реализация.
Экспортирует ``AbstractRepository`` (``base.py``), ``SQLAlchemyRepository``
(``sqlalchemy.py``: ``CRUDMixin`` + ``VersioningMixin`` + ``RepositoryHelper``)
и ``get_repository_for_model()`` (``factory.py``). Все три имени
разрешаются лениво через модульный ``__getattr__`` (PEP 562), что разрывает
циклический импорт с ``infrastructure.database.session_manager``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING as TYPE_CHECKING
from typing import Any as Any

if TYPE_CHECKING:
    from src.backend.infrastructure.repositories.base.base import (
        AbstractRepository as AbstractRepository,
    )
    from src.backend.infrastructure.repositories.base.factory import (
        get_repository_for_model as get_repository_for_model,
    )
    from src.backend.infrastructure.repositories.base.sqlalchemy import (
        SQLAlchemyRepository as SQLAlchemyRepository,
    )

__all__ = ("AbstractRepository", "SQLAlchemyRepository", "get_repository_for_model")


def __getattr__(name: str) -> Any:
    if name == "AbstractRepository":
        from src.backend.infrastructure.repositories.base.base import AbstractRepository

        return AbstractRepository
    if name == "SQLAlchemyRepository":
        from src.backend.infrastructure.repositories.base.sqlalchemy import (
            SQLAlchemyRepository,
        )

        return SQLAlchemyRepository
    if name == "get_repository_for_model":
        from src.backend.infrastructure.repositories.base.factory import (
            get_repository_for_model,
        )

        return get_repository_for_model
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
