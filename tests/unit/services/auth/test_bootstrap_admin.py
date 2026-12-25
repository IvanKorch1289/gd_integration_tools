"""Focused tests for bootstrap_admin (P0: privileged credentials).

Контракт (P0 внешнего плана, 2026-09-14):
* известные дефолтные пароли запрещены во всех профилях;
* в prod-профиле длина < 12 отклоняется;
* результат: created | password_updated.
"""

from __future__ import annotations

import pytest

from src.backend.services.auth.bootstrap_admin import (
    KNOWN_DEFAULT_PASSWORDS,
    _validate_password_policy,
    read_password,
)


class TestPasswordPolicy:
    def test_known_default_rejected_all_profiles(self) -> None:
        """Известный дефолт отклоняется и в dev, и в prod."""
        for profile in ("dev_light", "prod"):
            with pytest.raises(ValueError, match="известных дефолтных"):
                _validate_password_policy(
                    "admin-default-password-change-me", profile=profile
                )

    def test_short_password_rejected_in_prod(self) -> None:
        """prod: короткий пароль отклоняется."""
        with pytest.raises(ValueError, match="prod-профиле"):
            _validate_password_policy("short", profile="prod")

    def test_strong_password_accepted_in_prod(self) -> None:
        """prod: сильный пароль проходит policy."""
        _validate_password_policy("S3cureBootstrap#2026", profile="prod")

    def test_short_password_ok_in_dev(self) -> None:
        """dev_light: короткий пароль разрешён (не prod)."""
        _validate_password_policy("short", profile="dev_light")


class TestReadPassword:
    def test_reads_stdin(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """--password-stdin: пароль из stdin (strip)."""
        import io
        import sys

        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"secret\n")))
        assert read_password(password_stdin=True, from_env=None) == "secret"

    def test_reads_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """--from-env: пароль из переменной окружения."""
        monkeypatch.setenv("BOOTSTRAP_PW", "from-env-secret")
        assert read_password(password_stdin=False, from_env="BOOTSTRAP_PW") == (
            "from-env-secret"
        )

    def test_empty_source_raises(self) -> None:
        """Ни stdin, ни env → ValueError."""
        with pytest.raises(ValueError, match="--password-stdin или --from-env"):
            read_password(password_stdin=False, from_env=None)

    def test_empty_password_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Пустое значение env → ValueError."""
        monkeypatch.setenv("EMPTY_PW", "")
        with pytest.raises(ValueError, match="Пароль пуст"):
            read_password(password_stdin=False, from_env="EMPTY_PW")


def test_known_defaults_registry() -> None:
    """Реестр известных дефолтов содержит задокументированные значения."""
    assert "admin-default-password-change-me" in KNOWN_DEFAULT_PASSWORDS


class TestUserModelFromRegistry:
    """ADR-0457: ORM-модель пользователя берётся из core-реестра расширений."""

    def test_user_model_available_from_registry(self) -> None:
        """Расширение отдаёт ту же модель, что использует bootstrap."""
        from extensions.core_entities.users.domain.models import User as ext_user
        from src.backend.core.extension_registry import get_extension_resource

        assert get_extension_resource("users", "model", "user") is ext_user

    def test_bootstrap_resolves_user_model_via_registry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Модель резолвится лениво, по ключу ``users/model/user``."""
        import src.backend.services.auth.bootstrap_admin as bootstrap_admin

        calls: list[tuple[str, str, str]] = []

        def _fake_get_resource(domain: str, kind: str, name: str) -> object:
            calls.append((domain, kind, name))
            raise RuntimeError("stop-after-resolution")

        monkeypatch.setattr(
            bootstrap_admin, "get_extension_resource", _fake_get_resource
        )
        with pytest.raises(RuntimeError, match="stop-after-resolution"):
            bootstrap_admin.bootstrap_admin_user(
                username="admin", password="Str0ngBootstrap#2026"
            )
        assert calls == [("users", "model", "user")]


class TestBootstrapUserFields:
    """Поля создаваемого администратора.

    created_at/updated_at заполняют ORM-дефолты ``BaseModel`` при INSERT;
    ручное присваивание aware-datetime в bootstrap asyncpg отвергает для
    timestamp-колонок без часового пояса — команда падала до удаления
    присваивания.
    """

    def test_created_user_gets_no_manual_timestamps(self) -> None:
        """Новый пользователь: время не выставлено руками, пароль хеширован."""
        import contextlib

        import src.backend.infrastructure.database.session_manager as sm
        import src.backend.services.auth.bootstrap_admin as bootstrap_admin

        class _FakeResult:
            @staticmethod
            def scalar_one_or_none() -> None:
                return None

        class _FakeSession:
            def __init__(self) -> None:
                self.added: list[object] = []

            async def execute(self, *args: object, **kwargs: object) -> _FakeResult:
                return _FakeResult()

            def add(self, obj: object) -> None:
                self.added.append(obj)

            async def commit(self) -> None:
                return None

        session = _FakeSession()

        class _FakeManager:
            def create_session(self) -> object:
                @contextlib.asynccontextmanager
                async def _cm() -> object:
                    yield session

                return _cm()

        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(sm, "main_session_manager", _FakeManager())
        try:
            outcome = bootstrap_admin.bootstrap_admin_user(
                username="admin", password="Str0ngBootstrap#2026"
            )
        finally:
            monkeypatch.undo()

        assert outcome == "created"
        assert len(session.added) == 1
        user = session.added[0]
        assert user.created_at is None
        assert user.updated_at is None
        assert user.is_superuser is True
        assert user.tenant_id == "default"
        assert user.password != "Str0ngBootstrap#2026"
