"""Хеширование пароля на пути записи пользователя (создание и обновление).

Репозиторий разворачивает ``SecretStr`` в строку — без хеширования на уровне
службы пароль попадал в таблицу открытым текстом, и созданный через API
пользователь не мог войти (argon2-verify против сырой строки всегда False).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import SecretStr

from extensions.core_entities.users.domain.models import User, hash_password
from extensions.core_entities.users.schemas.route import (
    UserSchemaIn,
    UserSchemaOut,
    UserVersionSchemaOut,
)
from extensions.core_entities.users.services.users import UserService

#: Пароль, проходящий ограничения схемы входа.
_PLAIN = "Plain-Pass-42"


def _service() -> UserService:
    """Служба пользователей с заглушкой репозитория (пользователь не найден)."""
    repo = MagicMock()
    repo.get_by_username = AsyncMock(return_value=None)
    return UserService(  # type: ignore[arg-type]
        repo=repo,
        response_schema=UserSchemaOut,
        request_schema=UserSchemaIn,
        version_schema=UserVersionSchemaOut,
    )


@pytest.fixture
def capture() -> dict[str, Any]:
    """Словарь, в который заглушка ``_process_and_transfer`` складывает вызов."""
    return {}


def _install_transfer(service: UserService, capture: dict[str, Any]) -> None:
    """Подменяет передачу в репозиторий, фиксируя метод и kwargs."""

    async def fake_transfer(method: str, schema: Any, **kwargs: Any) -> None:
        capture["method"] = method
        capture.update(kwargs)
        return None

    service.helper._process_and_transfer = fake_transfer  # type: ignore[method-assign]


@pytest.mark.asyncio
class TestPasswordHashingOnWrite:
    """add/update хешируют ``password`` до передачи в репозиторий."""

    async def test_add_hashes_secretstr_password(self, capture: dict[str, Any]) -> None:
        service = _service()
        _install_transfer(service, capture)
        await service.add(data={"username": "u1", "password": SecretStr(_PLAIN)})
        assert capture["method"] == "add"
        assert capture["data"]["password"].startswith("$argon2")
        assert _PLAIN not in capture["data"]["password"]

    async def test_add_hashes_plain_str_password(self, capture: dict[str, Any]) -> None:
        service = _service()
        _install_transfer(service, capture)
        await service.add(data={"username": "u2", "password": _PLAIN})
        assert capture["data"]["password"].startswith("$argon2")

    async def test_add_without_password_leaves_data_unchanged(
        self, capture: dict[str, Any]
    ) -> None:
        service = _service()
        _install_transfer(service, capture)
        await service.add(data={"username": "u3"})
        assert capture["data"] == {"username": "u3"}

    async def test_update_hashes_password(self, capture: dict[str, Any]) -> None:
        service = _service()
        _install_transfer(service, capture)
        await service.update(key="id", value=7, data={"password": SecretStr(_PLAIN)})
        assert capture["method"] == "update"
        assert capture["key"] == "id"
        assert capture["value"] == 7
        assert capture["data"]["password"].startswith("$argon2")

    async def test_update_without_password_leaves_data_unchanged(
        self, capture: dict[str, Any]
    ) -> None:
        service = _service()
        _install_transfer(service, capture)
        await service.update(key="id", value=7, data={"email": "u@example.com"})
        assert capture["data"] == {"email": "u@example.com"}

    def test_empty_string_password_is_hashed_not_passed_through(self) -> None:
        """Пустая строка от внутреннего вызывающего (минуя схему) хешируется:
        в колонке не должен оказаться открытый текст ни при каких данных."""
        from extensions.core_entities.users.services.users import _with_hashed_password

        result = _with_hashed_password({"username": "u5", "password": ""})
        assert result["password"].startswith("$argon2")


class TestHashPasswordHelper:
    """hash_password: формат и совместимость с User.verify_password."""

    def test_accepts_str_and_secretstr(self) -> None:
        assert hash_password(_PLAIN).startswith("$argon2")
        assert hash_password(SecretStr(_PLAIN)).startswith("$argon2")

    def test_hash_interops_with_verify_password(self) -> None:
        user = User(username="u4")
        user.password = hash_password(SecretStr(_PLAIN))
        assert user.verify_password(SecretStr(_PLAIN)) is True
        assert user.verify_password("wrong") is False

    def test_hash_is_salted_unique_per_call(self) -> None:
        assert hash_password(_PLAIN) != hash_password(_PLAIN)
