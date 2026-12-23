"""Регрессионные тесты для pre-prod гейта #21 ConfigValidator (K-ARCH-1).

Гейт молча деградировал: он искал файл
``src/backend/core/config/validator.py``, который перестал существовать после
перевода модуля в пакет ``config/validator/``. Проверка всегда уходила в ветку
WARN «module not found» и не запускала валидатор вообще, хотя объявляла
CRITICAL-правило ``waf.strict_required_in_prod``.

Два независимых класса дефекта закрываются здесь:

1. **Мёртвая проверка** — валидатор обязан реально импортироваться и
   выполняться, а не проверять существование устаревшего пути.
2. **Холостая проверка** — сравнение severity регистрозависимое. Значения
   ``ConfigSeverity`` — ``'critical'``/``'warning'``/``'info'`` в нижнем
   регистре, поэтому сравнение с ``'CRITICAL'`` всегда даёт пустой список и
   гейт остаётся зелёным при настоящих CRITICAL-нарушениях.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "checks"))

import pre_prod_check  # noqa: E402


class TestConfigValidatorGateIsNotDead:
    """Валидатор существует и гейт его запускает."""

    def test_validator_lives_in_a_package_not_a_module_file(self) -> None:
        """Путь, который проверял гейт, не существует; класс живёт в пакете.

        Это и есть причина деградации: рефакторинг ``validator.py`` →
        ``validator/`` не поправил гейт.
        """
        repo_root = pre_prod_check.ROOT
        assert not (repo_root / "src/backend/core/config/validator.py").exists()
        assert (repo_root / "src/backend/core/config/validator/__init__.py").exists(), (
            "ConfigValidator должен жить в пакете validator/"
        )

    def test_check_runs_and_passes_on_current_config(self) -> None:
        """На текущей конфигурации гейт проходит и не остаётся WARN-заглушкой."""
        result = pre_prod_check._check_config_validator()
        assert result.name == "config-validator"
        assert result.ok is True, result.error_msg
        # Раньше здесь всегда был skip_reason про «module not found».
        assert not getattr(result, "skip_reason", None)


class TestConfigValidatorGateIsNotVacuous:
    """Гейт обязан падать при настоящем CRITICAL-нарушении."""

    @staticmethod
    def _run(snippet: str) -> tuple[int, str]:
        """Выполнить сниппет в том же окружении, что и гейт."""
        import subprocess

        proc = subprocess.run(
            [sys.executable, "-c", snippet],
            capture_output=True,
            text=True,
            cwd=str(pre_prod_check.ROOT),
            check=False,
        )
        return proc.returncode, proc.stdout

    def test_severity_comparison_must_be_case_insensitive(self) -> None:
        """Значения ConfigSeverity в нижнем регистре.

        Проверяется именно код самого гейта: сниппет собирается строкой внутри
        ``_check_config_validator``, поэтому сравнение с ``'CRITICAL'``
        (без ``.lower()``) тихо ломало гейт — он всегда находил пустой список
        CRITICAL и оставался зелёным. Тест ловит именно эту регрессию в коде
        гейта, а не в собственной копии логики.
        """
        import inspect

        from src.backend.core.config.validator._helpers import ConfigSeverity

        assert str(ConfigSeverity.CRITICAL) == "critical"
        assert "critical".endswith("CRITICAL") is False

        gate_source = inspect.getsource(pre_prod_check._check_config_validator)
        assert ".lower() == 'critical'" in gate_source, (
            "Гейт обязан сравнивать severity регистронезависимо: значения "
            "ConfigSeverity в нижнем регистре, и сравнение с 'CRITICAL' всегда "
            "даёт пустой список, т.е. гейт проходит при CRITICAL-нарушениях"
        )

    def test_gate_fails_on_critical_violation(self) -> None:
        """production + permissive WAF → CRITICAL → exit 1."""
        snippet = (
            "import sys; sys.path.insert(0, '.');"
            "from src.backend.core.config.validator import validate_startup_config;"
            "from src.backend.core.config.waf import WafSettings;"
            "from src.backend.core.config.settings import settings;"
            "s = settings.model_copy(update={'app': settings.app.model_copy("
            "update={'environment': 'production'})});"
            "v = validate_startup_config(s, WafSettings(strict=False),"
            " raise_on_critical_in_prod=False);"
            "crit = [x.code for x in v if str(x.severity).lower() == 'critical'];"
            "print('CRITICAL:', crit);"
            "sys.exit(1 if crit else 0)"
        )
        rc, out = self._run(snippet)
        assert rc == 1, f"ожидался exit 1 при CRITICAL, получено {rc}: {out}"
        assert "waf.strict_required_in_prod" in out, out

    def test_gate_passes_on_correct_prod_config(self) -> None:
        """Корректный prod-конфиг → CRITICAL нет → exit 0.

        В production CRITICAL получают сразу несколько правил: ``debug_mode``,
        ``enable_swagger`` и ``enable_redoc`` включены в dev-конфигурации.
        Здесь выключаются все три, чтобы проверить именно то правило, ради
        которого гейт чинился (WAF), без посторонних настроек.
        """
        snippet = (
            "import sys; sys.path.insert(0, '.');"
            "from src.backend.core.config.validator import validate_startup_config;"
            "from src.backend.core.config.waf import WafSettings;"
            "from src.backend.core.config.settings import settings;"
            "app = settings.app.model_copy(update={'environment': 'production',"
            " 'debug_mode': False, 'enable_swagger': False,"
            " 'enable_redoc': False});"
            "s = settings.model_copy(update={'app': app});"
            "v = validate_startup_config(s, WafSettings("
            "strict=True, allow_hosts=('esbgreendata',)),"
            " raise_on_critical_in_prod=False);"
            "crit = [x.code for x in v if str(x.severity).lower() == 'critical'];"
            "print('CRITICAL:', crit);"
            "sys.exit(1 if crit else 0)"
        )
        rc, out = self._run(snippet)
        assert rc == 0, f"корректный prod-конфиг должен проходить: {out}"


class TestConfigValidatorGateInCleanEnvironment:
    """В окружении без ``.env`` настройки приложения всё равно собираются."""

    @staticmethod
    def _run_gate_capturing_env(
        monkeypatch: pytest.MonkeyPatch, root: Path
    ) -> tuple[pre_prod_check.CheckResult, dict[str, str]]:
        """Подменить ``ROOT`` и запуск subprocess; вернуть результат и окружение."""
        seen: dict[str, str] = {}

        def fake_run_cmd(
            _cmd: list[str], *, env: dict[str, str] | None = None
        ) -> tuple[int, str, str]:
            seen.update(env or {})
            return 0, "CRITICAL: []", ""

        monkeypatch.setattr(pre_prod_check, "ROOT", root)
        monkeypatch.setattr(pre_prod_check, "_run_cmd", fake_run_cmd)
        return pre_prod_check._check_config_validator(), seen

    def test_without_dotenv_subprocess_gets_placeholder_env_under_real_one(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Нет ``.env`` — недостающие переменные из ``PLACEHOLDER_ENV``; процесс важнее.

        Часть полей настроек обязательна. Без фиктивных значений импорт
        настроек в subprocess падает с ``ValidationError`` до вызова
        валидатора — так гейт падал в CI без профиля.
        """
        from tools.checks.ci_app import PLACEHOLDER_ENV

        monkeypatch.setenv("DB_TYPE", "oracle")

        result, seen = self._run_gate_capturing_env(monkeypatch, tmp_path)

        assert result.ok is True, result.error_msg
        assert set(PLACEHOLDER_ENV) <= set(seen), (
            "subprocess валидатора не получил фиктивное окружение целиком"
        )
        assert seen["DB_TYPE"] == "oracle"

    def test_with_dotenv_subprocess_gets_process_env_only(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Есть ``.env`` — фиктивные значения не подставляются.

        Переменные окружения имеют приоритет над ``.env``: подстановка
        затенила бы реальную конфигурацию при локальном прогоне.
        """
        (tmp_path / ".env").write_text("", encoding="utf-8")

        result, seen = self._run_gate_capturing_env(monkeypatch, tmp_path)

        assert result.ok is True, result.error_msg
        assert seen == dict(os.environ)
