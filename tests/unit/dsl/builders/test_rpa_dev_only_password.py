"""Plaintext-пароль в prod отклоняется независимо от имени переменной среды.

``_dev_only_password`` — guard для ``ftp_upload`` и ``email_read``: секрет в
prod читается только из Vault. Среда определяется по каноническому
``APP_ENVIRONMENT``; чтение только устаревшего ``APP_ENV`` выключало guard в
окружении с каноническим именем.
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from src.backend.dsl.builders.ai_rpa.rpa import _dev_only_password

pytestmark = pytest.mark.unit

_ENV_NAMES = ("APP_ENVIRONMENT", "APP_ENV", "ENVIRONMENT")


def _environment(monkeypatch: pytest.MonkeyPatch, values: Mapping[str, str]) -> None:
    for name in _ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    for name, value in values.items():
        monkeypatch.setenv(name, value)


@pytest.mark.parametrize(
    "values",
    [
        {"APP_ENVIRONMENT": "production"},
        {"APP_ENVIRONMENT": " Production "},
        {"APP_ENV": "production"},
        {"ENVIRONMENT": "prod"},
    ],
)
def test_plaintext_password_rejected_in_prod(
    monkeypatch: pytest.MonkeyPatch, values: Mapping[str, str]
) -> None:
    """В prod непустой plaintext-пароль отклоняется по любому из имён среды."""
    _environment(monkeypatch, values)
    with pytest.raises(ValueError, match="dev-only"):
        _dev_only_password("secret", field="ftp_upload")


@pytest.mark.parametrize(
    "values", [{}, {"APP_ENVIRONMENT": "staging"}, {"APP_ENVIRONMENT": "development"}]
)
def test_plaintext_password_allowed_outside_prod(
    monkeypatch: pytest.MonkeyPatch, values: Mapping[str, str]
) -> None:
    """Вне prod пароль передается как есть; пустой — пустая строка."""
    _environment(monkeypatch, values)
    assert _dev_only_password("secret", field="email_read") == "secret"
    assert _dev_only_password(None, field="email_read") == ""
    assert _dev_only_password("", field="email_read") == ""


def test_canonical_environment_wins_over_legacy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Каноническое имя приоритетнее: среда не «prod» из-за устаревшего имени."""
    _environment(
        monkeypatch, {"APP_ENVIRONMENT": "development", "APP_ENV": "production"}
    )
    assert _dev_only_password("secret", field="ftp_upload") == "secret"
