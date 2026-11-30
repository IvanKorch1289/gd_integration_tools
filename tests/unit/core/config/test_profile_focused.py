"""Focused tests for ``core.config.profile`` (Sprint 24 coverage ratchet).

Цель: покрытие 100% для маленького, но важного ``src/backend/core/config/profile.py``
(профиль запуска приложения).

Контракт API:
- ``APP_PROFILE_ENV = 'APP_PROFILE'`` — env-var name.
- ``AppProfileChoices(StrEnum)`` — 4 профиля: dev_light/dev/staging/prod.
- ``DEFAULT_PROFILE = AppProfileChoices.dev``.
- ``get_active_profile()`` — читает env; unset/пусто → default,
  НЕИЗВЕСТНОЕ значение → ``ValueError`` (fail-closed, ADR-0379).
"""

from __future__ import annotations

import pytest

from src.backend.core.config.profile import (
    APP_PROFILE_ENV,
    DEFAULT_PROFILE,
    AppProfileChoices,
    get_active_profile,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Сбрасывает APP_PROFILE перед каждым тестом."""
    monkeypatch.delenv(APP_PROFILE_ENV, raising=False)


class TestConstants:
    """Module-level constants."""

    def test_app_profile_env_constant(self) -> None:
        """``APP_PROFILE_ENV == 'APP_PROFILE'``."""
        assert APP_PROFILE_ENV == "APP_PROFILE"

    def test_default_profile_is_dev(self) -> None:
        """``DEFAULT_PROFILE`` — ``AppProfileChoices.dev``."""
        assert DEFAULT_PROFILE == AppProfileChoices.dev


class TestAppProfileChoices:
    """``AppProfileChoices`` — StrEnum."""

    def test_dev_light_value(self) -> None:
        """``dev_light`` — 'dev_light'."""
        assert AppProfileChoices.dev_light == "dev_light"
        assert AppProfileChoices.dev_light.value == "dev_light"

    def test_dev_value(self) -> None:
        """``dev`` — 'dev'."""
        assert AppProfileChoices.dev == "dev"
        assert AppProfileChoices.dev.value == "dev"

    def test_staging_value(self) -> None:
        """``staging`` — 'staging'."""
        assert AppProfileChoices.staging == "staging"
        assert AppProfileChoices.staging.value == "staging"

    def test_prod_value(self) -> None:
        """``prod`` — 'prod'."""
        assert AppProfileChoices.prod == "prod"
        assert AppProfileChoices.prod.value == "prod"

    def test_all_four_profiles(self) -> None:
        """Всего 4 профиля."""
        assert len(AppProfileChoices) == 4

    def test_inherits_str(self) -> None:
        """``AppProfileChoices`` — подкласс ``str`` (StrEnum)."""
        assert issubclass(AppProfileChoices, str)

    def test_str_enum_iteration(self) -> None:
        """Итерация по enum возвращает все choices."""
        profiles = list(AppProfileChoices)
        assert set(profiles) == {
            AppProfileChoices.dev_light,
            AppProfileChoices.dev,
            AppProfileChoices.staging,
            AppProfileChoices.prod,
        }


class TestGetActiveProfile:
    """``get_active_profile()`` — читает env, fallback to default."""

    def test_no_env_returns_default(self) -> None:
        """``APP_PROFILE`` unset → ``DEFAULT_PROFILE``."""
        assert get_active_profile() == DEFAULT_PROFILE

    def test_empty_env_returns_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``APP_PROFILE=''`` → ``DEFAULT_PROFILE``."""
        monkeypatch.setenv(APP_PROFILE_ENV, "")
        assert get_active_profile() == DEFAULT_PROFILE

    def test_whitespace_env_returns_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``APP_PROFILE='   '`` → ``DEFAULT_PROFILE``."""
        monkeypatch.setenv(APP_PROFILE_ENV, "   ")
        assert get_active_profile() == DEFAULT_PROFILE

    def test_dev_light(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``APP_PROFILE='dev_light'`` → ``dev_light``."""
        monkeypatch.setenv(APP_PROFILE_ENV, "dev_light")
        assert get_active_profile() == AppProfileChoices.dev_light

    def test_dev(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``APP_PROFILE='dev'`` → ``dev``."""
        monkeypatch.setenv(APP_PROFILE_ENV, "dev")
        assert get_active_profile() == AppProfileChoices.dev

    def test_staging(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``APP_PROFILE='staging'`` → ``staging``."""
        monkeypatch.setenv(APP_PROFILE_ENV, "staging")
        assert get_active_profile() == AppProfileChoices.staging

    def test_prod(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``APP_PROFILE='prod'`` → ``prod``."""
        monkeypatch.setenv(APP_PROFILE_ENV, "prod")
        assert get_active_profile() == AppProfileChoices.prod

    def test_uppercase_normalized(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``APP_PROFILE='PROD'`` (uppercase) → ``prod`` (lowercase)."""
        monkeypatch.setenv(APP_PROFILE_ENV, "PROD")
        assert get_active_profile() == AppProfileChoices.prod

    def test_mixed_case_normalized(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``APP_PROFILE='Dev_Light'`` → ``dev_light``."""
        monkeypatch.setenv(APP_PROFILE_ENV, "Dev_Light")
        assert get_active_profile() == AppProfileChoices.dev_light

    def test_with_whitespace_stripped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``APP_PROFILE='  dev  '`` → ``dev`` (stripped)."""
        monkeypatch.setenv(APP_PROFILE_ENV, "  dev  ")
        assert get_active_profile() == AppProfileChoices.dev

    def test_invalid_value_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``APP_PROFILE='unknown'`` → ошибка (fail-closed), а не тихий dev.

        ADR-0379: опечатка в профиле молча давала ``dev`` (с
        ``app.debug_mode=True``) — fail-open. Теперь значение отвергается.
        """
        monkeypatch.setenv(APP_PROFILE_ENV, "unknown_profile")
        with pytest.raises(ValueError, match="APP_PROFILE"):
            get_active_profile()

    def test_partial_invalid_value_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``APP_PROFILE='devx'`` (близко, но не совпадает) → ошибка."""
        monkeypatch.setenv(APP_PROFILE_ENV, "devx")
        with pytest.raises(ValueError, match="APP_PROFILE"):
            get_active_profile()

    def test_invalid_value_lists_allowed_profiles(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """В сообщении об ошибке перечислены допустимые профили."""
        monkeypatch.setenv(APP_PROFILE_ENV, "prodd")
        with pytest.raises(ValueError) as exc_info:
            get_active_profile()
        message = str(exc_info.value)
        for profile in AppProfileChoices:
            assert profile.value in message

    def test_valid_profiles_do_not_raise(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Валидные значения (в т.ч. ``dev`` и ``dev_light``) работают."""
        for profile in AppProfileChoices:
            monkeypatch.setenv(APP_PROFILE_ENV, profile.value)
            assert get_active_profile() == profile

    def test_empty_after_strip_returns_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``APP_PROFILE='   '`` (whitespace only) → ``DEFAULT_PROFILE``."""
        monkeypatch.setenv(APP_PROFILE_ENV, "   ")
        assert get_active_profile() == DEFAULT_PROFILE


class TestModuleExports:
    """``__all__`` exports."""

    def test_all_count(self) -> None:
        """``__all__`` содержит 4 symbols."""
        from src.backend.core.config import profile

        assert len(profile.__all__) == 4

    def test_all_present(self) -> None:
        """Все exports доступны."""
        from src.backend.core.config import profile

        for name in profile.__all__:
            obj = getattr(profile, name)
            assert obj is not None

    def test_all_names(self) -> None:
        """Конкретные имена."""
        from src.backend.core.config import profile

        assert "APP_PROFILE_ENV" in profile.__all__
        assert "DEFAULT_PROFILE" in profile.__all__
        assert "AppProfileChoices" in profile.__all__
        assert "get_active_profile" in profile.__all__
