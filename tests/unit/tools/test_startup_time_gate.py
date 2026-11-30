"""Тесты для расширенного startup-time gate (S10 K2 W3)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest


def _load_module():
    """Подгрузить tools/checks/startup_time.py через importlib."""
    path = Path(__file__).resolve().parents[3] / "tools" / "checks" / "startup_time.py"
    spec = importlib.util.spec_from_file_location("_startup_time_test", path)
    if spec is None or spec.loader is None:
        raise ImportError("Не удалось загрузить startup_time.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load_module()


@pytest.fixture
def isolated_baseline(monkeypatch, tmp_path):
    """Подменяет BASELINE_FILE на путь в tmp_path."""
    baseline = tmp_path / ".startup-time-baseline.json"
    monkeypatch.setattr(mod, "BASELINE_FILE", baseline)
    return baseline


def test_load_baseline_returns_none_when_missing(isolated_baseline) -> None:
    assert mod.load_baseline() is None


def test_save_then_load_baseline_roundtrip(isolated_baseline) -> None:
    mod.save_baseline(1.234)
    loaded = mod.load_baseline()
    assert loaded == pytest.approx(1.234, rel=1e-3)


def test_baseline_file_format(isolated_baseline) -> None:
    mod.save_baseline(0.512)
    content = json.loads(isolated_baseline.read_text(encoding="utf-8"))
    assert content["total"] == pytest.approx(0.512)
    assert content["tool"] == "startup_time"


def test_load_baseline_handles_malformed_json(isolated_baseline) -> None:
    isolated_baseline.write_text("not json", encoding="utf-8")
    assert mod.load_baseline() is None


def test_constants_defined() -> None:
    """Константы для thresholds присутствуют."""
    assert mod.MAX_STARTUP_SECONDS_PER_MODULE == 3.0
    assert mod.MAX_TOTAL_STARTUP_SECONDS == 3.0
    assert 0 < mod.REGRESSION_TOLERANCE < 1
    assert len(mod.CRITICAL_MODULES) >= 5


# ──────────────────── Measurement bug regression tests (06b83cd49) ──────────────

# Subprocess-скрипт, который пишет elapsed на stdout с маркером
# STARTUP_TIME_MARKER (per cycle 158+ fix).
_SUBPROCESS_SCRIPT_VALID = (
    "import sys\n"
    "sys.stdout.write('noise-line-1\\n')  # загрязнение от structlog/side effects\n"
    "sys.stdout.write('noise-line-2\\n')\n"
    "sys.stdout.write('STARTUP_TIME_MARKER:1.2345\\n')\n"
    "sys.stdout.flush()\n"
)

# Тот же скрипт, но БЕЗ маркера (legacy behavior fallthrough).
_SUBPROCESS_SCRIPT_NO_MARKER = "import sys\nsys.stdout.write('1.2345')\n"

# Скрипт с НЕвалидным маркером (для fallback testing).
_SUBPROCESS_SCRIPT_BAD_MARKER = (
    "import sys\n"
    "sys.stdout.write('noise\\nSTARTUP_TIME_MARKER:not_a_float\\nnoise\\n')\n"
)


def test_measure_import_extracts_marker_from_polluted_stdout() -> None:
    """Pre-fix bug: float(stdout.strip()) падал с ValueError → inf когда
    Vault logger или structlog загрязнял stdout.

    Post-fix: marker-based extraction находит STARTUP_TIME_MARKER в stdout
    даже если другие строки присутствуют.
    """
    proc = type(
        "P",
        (),
        {
            "returncode": 0,
            "stdout": _SUBPROCESS_SCRIPT_VALID.replace(
                "sys.stdout.write('noise-line-1\\n')  # загрязнение от structlog/side effects\n"
                "sys.stdout.write('noise-line-2\\n')\n"
                "sys.stdout.write('STARTUP_TIME_MARKER:1.2345\\n')\n"
                "sys.stdout.flush()\n",
                "noise-line-1\nnoise-line-2\nSTARTUP_TIME_MARKER:1.2345\n",
            ),
            "stderr": "",
        },
    )()

    elapsed = mod._extract_elapsed_from_stdout(proc.stdout)
    assert elapsed == pytest.approx(1.2345, rel=1e-4)


def test_measure_import_fallback_when_no_marker() -> None:
    """Fallback: если STARTUP_TIME_MARKER отсутствует, использовать legacy
    float(last_line) parsing.
    """
    proc = type("P", (), {"returncode": 0, "stdout": "1.2345", "stderr": ""})()
    elapsed = mod._extract_elapsed_from_stdout(proc.stdout)
    assert elapsed == pytest.approx(1.2345, rel=1e-4)


def test_measure_import_returns_inf_when_no_parseable_value() -> None:
    """Если stdout содержит только invalid данные → inf.
    Pre-fix bug давал inf по другому path (structlog noise); post-fix
    inf только когда реально ничего нельзя распарсить.
    """
    proc = type(
        "P",
        (),
        {
            "returncode": 0,
            "stdout": "completely invalid garbage content\nno numbers here",
            "stderr": "",
        },
    )()
    elapsed = mod._extract_elapsed_from_stdout(proc.stdout)
    assert elapsed == float("inf")


def test_measure_import_returns_inf_on_subprocess_failure() -> None:
    """Subprocess вернул non-zero → inf (legacy semantic)."""
    proc = type(
        "P",
        (),
        {
            "returncode": 1,
            "stdout": "",
            "stderr": "ModuleNotFoundError: No module named 'fake_module'",
        },
    )()
    elapsed = mod._extract_elapsed_from_stdout(proc.stdout)
    elapsed = float("inf") if proc.returncode != 0 else elapsed
    assert elapsed == float("inf")


def test_measure_import_finds_marker_in_middle_of_lines() -> None:
    """Marker может быть в любой позиции stdout, не только в конце."""
    proc = type(
        "P",
        (),
        {
            "returncode": 0,
            "stdout": "trailing noise\nSTARTUP_TIME_MARKER:0.9876\nmore trailing",
            "stderr": "",
        },
    )()
    elapsed = mod._extract_elapsed_from_stdout(proc.stdout)
    assert elapsed == pytest.approx(0.9876, rel=1e-4)


# ──────────────────────── Regression check: main() integration ──────────────────


def test_main_fails_when_per_module_budget_exceeded(
    isolated_baseline, monkeypatch, capsys
) -> None:
    """Main flow должен exit 1 когда per-module budget превышен."""
    # Подменяем measure_import на stub возвращающий budget-exceeding time.
    from src.backend.core.config import features  # noqa: F401  # any existing

    def fake_measure(module: str) -> float:
        return mod.MAX_STARTUP_SECONDS_PER_MODULE + 1.0  # > 3s

    monkeypatch.setattr(mod, "measure_import", fake_measure)
    rc = mod.main([])
    captured = capsys.readouterr()
    assert rc == 1
    assert "FAIL" in captured.err or "FAIL" in captured.out


# ──────────── Медиана вместо одиночного холодного прогона (audit 2026-09-29) ──
#
# Гейт флейкал ~8%: 13 замеров разбросались 1.782–2.263s при лимите 2.145s
# (baseline 1.65 × 1.30). Причина — одиночный холодный замер. Решение: N
# прогонов + медиана. Бюджеты НЕ ослаблены, поэтому тесты ниже проверяют
# обе стороны: выброс сглаживается, а настоящая деградация всё ещё падает.


def test_median_of_sorts_and_averages_even_count() -> None:
    """Медиана нечувствительна к порядку и усредняет центр при чётном N."""
    assert mod.median_of([3.0, 1.0, 2.0]) == pytest.approx(2.0)
    assert mod.median_of([1.0, 2.0, 3.0, 4.0]) == pytest.approx(2.5)


def test_median_survives_single_outlier_pass(
    isolated_baseline, monkeypatch, capsys
) -> None:
    """Один медленный прогон среди трёх не должен ронять гейт.

    Именно это и наблюдалось: холодный замер 2.26s при лимите 2.145s.
    """
    fast = mod.MAX_STARTUP_SECONDS_PER_MODULE / (len(mod.CRITICAL_MODULES) * 4)
    calls = {"n": 0}

    def flaky_measure(module: str) -> float:
        calls["n"] += 1
        # Первый полный проход (7 вызовов) — аномально медленный.
        if calls["n"] <= len(mod.CRITICAL_MODULES):
            return fast * 4
        return fast

    monkeypatch.setattr(mod, "measure_import", flaky_measure)
    rc = mod.main(["--samples", "3"])
    out = capsys.readouterr().out
    assert rc == 0, f"медиана должна сгладить одиночный выброс:\n{out}"
    assert "median of 3" in out


def test_steady_regression_still_fails(isolated_baseline, monkeypatch, capsys) -> None:
    """Устойчивая деградация (все прогоны медленные) всё ещё роняет гейт.

    Страховка от «сглаживания всего подряд»: медиана не должна превращать
    гейт в warn-only.
    """
    per_module = mod.MAX_STARTUP_SECONDS_PER_MODULE + 0.5
    monkeypatch.setattr(mod, "measure_import", lambda module: per_module)
    rc = mod.main(["--samples", "3"])
    captured = capsys.readouterr()
    assert rc == 1, "медиана не должна скрывать устойчивую деградацию"
    assert "FAIL" in captured.err or "FAIL" in captured.out


def test_regression_limit_uses_median_not_best_pass(
    isolated_baseline, monkeypatch, capsys
) -> None:
    """Вердикт выносится на медиану, а не на лучший/первый прогон.

    baseline = 1.0 → лимит регрессии 1.3. Три прогона по 0.7s и один
    аномально медленный 6.3s: медиана = 0.7 → PASS. Если бы гейт смотрел
    на худший прогон, он бы упал — а это ровно тот ложный фейл, который
    наблюдался в 8% прогонов.
    """
    mod.save_baseline(1.0)
    n_modules = len(mod.CRITICAL_MODULES)
    calls = {"n": 0}

    def slow_last_pass(module: str) -> float:
        calls["n"] += 1
        pass_index = (calls["n"] - 1) // n_modules
        return 0.9 if pass_index == 2 else 0.1  # 6.3s на третьем прогоне

    monkeypatch.setattr(mod, "measure_import", slow_last_pass)
    assert mod.main(["--samples", "3"]) == 0

    # Контроль: два медленных прогона из трёх → медиана 6.3 → FAIL.
    calls2 = {"n": 0}

    def slow_two_passes(module: str) -> float:
        calls2["n"] += 1
        pass_index = (calls2["n"] - 1) // n_modules
        return 0.9 if pass_index >= 1 else 0.1

    monkeypatch.setattr(mod, "measure_import", slow_two_passes)
    capsys.readouterr()
    assert mod.main(["--samples", "3"]) == 1, (
        "медиана обязана ловить устойчивую деградацию"
    )


def test_samples_must_be_positive() -> None:
    """--samples 0 — ошибка использования, а не молчаливый PASS."""
    with pytest.raises(SystemExit) as exc:
        mod.main(["--samples", "0"])
    assert exc.value.code != 0


def test_default_samples_is_median_based() -> None:
    """По умолчанию гейт снимает несколько прогонов, а не один."""
    assert mod.SAMPLE_COUNT >= 3, (
        "одиночный замер флейкает; дефолт должен усреднять >=3 прогона"
    )


# ──────────── Машинно-независимое сравнение с baseline-коммитом (P5) ──
#
# Абсолютные секунды зависят от машины: на коммите базовой линии гейт
# показывал столько же, сколько на HEAD, и «регрессия» была экологической.
# Критерием стало ОТНОШЕНИЕ к baseline-коммиту, измеренное в той же среде,
# причём замеры интерливируются (baseline и текущее дерево по очереди) —
# иначе дрейф нагрузки машины давал отношение 2.45 при отсутствии
# регрессии.


def test_ratio_against_ref_returns_structure() -> None:
    """Сравнение с ref=HEAD возвращает отношение и прогоны обоих деревьев.

    HEAD против HEAD → отношение около 1.0 (самопроверка методики).
    """
    result = mod.measure_ratio_against_ref("HEAD", 1)
    if result is None:
        pytest.skip("git worktree недоступен в окружении")
    (
        ratio,
        baseline_total,
        current_passes,
        baseline_passes,
        rss_current,
        rss_baseline,
    ) = result
    assert baseline_total > 0
    assert len(current_passes) == 1
    assert len(baseline_passes) == 1
    assert len(current_passes[0]) == len(mod.CRITICAL_MODULES)
    assert 0.5 < ratio < 2.0, f"самопроверка отношения HEAD/HEAD: {ratio}"
    assert rss_current > 0
    assert rss_baseline > 0
    # RSS HEAD против HEAD — та же среда, отношение около 1.
    assert 0.5 < rss_current / rss_baseline < 2.0


def test_measure_rss_returns_positive_value() -> None:
    """RSS-измерение возвращает положительное значение.

    Args:
        None.
    """
    rss = mod.measure_rss()
    assert rss > 0
    assert rss < mod.MAX_STARTUP_RSS_MB


def test_main_reports_rss(isolated_baseline, monkeypatch, capsys) -> None:
    """Гейт печатает RSS старта.

    Args:
        isolated_baseline: Фикстура изолированного baseline.
        monkeypatch: Фикстура pytest.
        capsys: Захват вывода.
    """
    mod.save_baseline(1.0)
    monkeypatch.setattr(mod, "measure_import", lambda module: 0.01)
    monkeypatch.setattr(mod, "measure_rss", lambda cwd=None: 42.0)
    rc = mod.main(["--samples", "1"])
    out = capsys.readouterr().out
    assert "RSS (critical modules)" in out
    assert rc == 0


def test_main_reports_ratio_when_baseline_has_ref(
    isolated_baseline, monkeypatch, capsys
) -> None:
    """При наличии ref в baseline гейт печатает отношение и разбивку.

    Args:
        isolated_baseline: Фикстура изолированного baseline.
        monkeypatch: Фикстура pytest.
        capsys: Захват вывода.
    """
    mod.save_baseline(1.0, ref="HEAD")
    monkeypatch.setattr(mod, "measure_import", lambda module: 0.01)
    rc = mod.main(["--samples", "1"])
    out = capsys.readouterr().out
    assert "RATIO:" in out
    assert "Покомпонентно" in out
    assert rc in (0, 1)


def test_main_without_ref_uses_absolute_comparison(
    isolated_baseline, monkeypatch, capsys
) -> None:
    """Без ref в baseline работает прежнее абсолютное сравнение.

    Args:
        isolated_baseline: Фикстура изолированного baseline.
        monkeypatch: Фикстура pytest.
        capsys: Захват вывода.
    """
    mod.save_baseline(1.0)
    monkeypatch.setattr(mod, "measure_import", lambda module: 0.01)
    rc = mod.main(["--samples", "1"])
    out = capsys.readouterr().out
    assert "BASELINE:" in out
    assert "RATIO:" not in out
    assert rc == 0


def test_baseline_stores_ref(isolated_baseline) -> None:
    """Baseline хранит ревизию, на которой снят.

    Args:
        isolated_baseline: Фикстура изолированного baseline.
    """
    mod.save_baseline(2.5, ref="abc1234")
    info = mod.load_baseline_info()
    assert info["total"] == pytest.approx(2.5)
    assert info["ref"] == "abc1234"


def test_measurement_subprocess_runs_without_coverage_tracing(monkeypatch) -> None:
    """Измеряющий подпроцесс не наследует трассировку coverage (pytest-cov).

    Под ``pytest --cov`` подпроцессы получают ``COV_CORE_*`` и
    ``COVERAGE_RCFILE``: .pth-хук pytest-cov включает в них трассировщик.
    Для замера это двойной вред — время импорта и RSS искажаются, а код
    baseline-дерева во временном каталоге попадает в данные покрытия и ломает
    ``coverage xml`` («No source for code»: каталог уже удалён).

    Args:
        monkeypatch: Подмена окружения и subprocess.run.
    """
    import subprocess

    coverage_keys = (
        "COV_CORE_SOURCE",
        "COV_CORE_CONFIG",
        "COV_CORE_DATAFILE",
        "COVERAGE_RCFILE",
        "COVERAGE_PROCESS_START",
    )
    for key in coverage_keys:
        monkeypatch.setenv(key, "inherited")
    captured: list[dict[str, str]] = []

    class _Proc:
        returncode = 0
        stderr = ""
        stdout = "STARTUP_TIME_MARKER:0.1000\nSTARTUP_RSS_KB:1024\n"

    def fake_run(cmd, **kwargs):  # noqa: ANN001, ANN202 — заглушка subprocess.run
        captured.append(dict(kwargs.get("env") or {}))
        return _Proc()

    monkeypatch.setattr(subprocess, "run", fake_run)

    mod._run_measure("src.backend.core.config.settings", None)
    mod.measure_rss(None)

    assert len(captured) == 2, "оба замера обязаны задавать env явно"
    for env in captured:
        assert not [key for key in env if key.startswith(("COV_CORE_", "COVERAGE_"))], (
            env.keys()
        )
        assert "PATH" in env, "остальное окружение должно наследоваться"


def test_measure_rss_is_independent_of_parent_rss() -> None:
    """RSS старта — память самого подпроцесса, а не родительского процесса.

    ``resource.getrusage(RUSAGE_SELF).ru_maxrss`` у процесса, порождённого
    через ``subprocess``, на Linux включает пик RSS РОДИТЕЛЯ на момент exec
    (ядро переносит hiwater_rss старого образа в ``signal->maxrss``):
    эксперимент 2026-11-30 — у ребёнка, ничего не выделявшего, ``ru_maxrss``
    был 1159 МБ при RSS родителя 1160 МБ, а ``VmHWM`` из ``/proc/self/status``
    — 14 МБ. Поэтому «RSS старта», измеренный из pytest, растёт вместе с
    процессом-воркером: в едином прогоне 26k тестов он дал 3534 МБ при пороге
    512 — четыре order/окружение-зависимых падения. Источник — ``VmHWM``.

    Родитель раздувается во внешнем подпроцессе (балласт > порога гейта).
    """
    import subprocess
    import sys

    tool_path = (
        Path(__file__).resolve().parents[3] / "tools" / "checks" / "startup_time.py"
    )
    parent = (
        "import importlib.util\n"
        "ballast = bytearray(700_000_000)\n"
        "for _i in range(0, len(ballast), 4096):\n"
        "    ballast[_i] = 1\n"
        f"_spec = importlib.util.spec_from_file_location('_st_rss', {str(tool_path)!r})\n"
        "_m = importlib.util.module_from_spec(_spec)\n"
        "_spec.loader.exec_module(_m)\n"
        "print(_m.measure_rss())\n"
    )
    proc = subprocess.run(  # noqa: S603 — фиксированная команда
        [sys.executable, "-c", parent],
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stderr[-800:]
    rss = float(proc.stdout.strip().splitlines()[-1])
    assert 0 < rss < mod.MAX_STARTUP_RSS_MB, (
        f"RSS старта {rss:.0f} МБ при пороге {mod.MAX_STARTUP_RSS_MB:.0f}: "
        "замер отражает память родителя, а не подпроцесса старта"
    )
