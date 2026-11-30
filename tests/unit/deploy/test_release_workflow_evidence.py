"""Регресс-тесты целостности release-evidence в ``release.yml``.

Аудит 2026-11-25 (ЭТАП 6) подтвердил два дефекта доказательной базы:

* шаг ``pip-audit`` заканчивался на ``|| true`` — код возврата OR-list в
  bash всегда 0, поэтому ``steps.pip_audit.outcome`` в манифесте готовности
  был **всегда** ``success`` (результат обёртки, а не сканера);
* подписывался только SBOM, а релизное свидетельство (manifest готовности)
  оставалось неподписанным — при этом документация называла релиз
  «подписанным».

Тесты закрывают оба класса на уровне исходника workflow: ни один
существующий гейт их не ловил.

Согласуется с ``tests/unit/deploy/test_release_gate_workflow.py`` и
``tests/unit/deploy/test_image_workflow.py``.
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]
RELEASE_WORKFLOW: Path = PROJECT_ROOT / ".github" / "workflows" / "release.yml"

#: ``--attested "<артефакт>:<тип предиката>"`` в шаге сборки manifest'а.
_ATTESTED_RE = re.compile(r'--attested "([^"]+)"')
#: ``--predicate <путь>`` в шагах ``cosign attest``.
_PREDICATE_RE = re.compile(r"--predicate (\S+)")
#: ``--type <тип предиката>`` в шагах ``cosign attest``.
_TYPE_RE = re.compile(r"--type (\S+)")


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    """Разобранный ``release.yml``.

    Returns:
        YAML-маппинг workflow.
    """
    return yaml.safe_load(RELEASE_WORKFLOW.read_text(encoding="utf-8"))


def _steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    """Шаги джоба ``release-dry-run``.

    Args:
        workflow: Разобранный workflow.

    Returns:
        Список шагов.
    """
    return list(workflow["jobs"]["release-dry-run"]["steps"])


def _step(workflow: dict[str, Any], name: str) -> dict[str, Any]:
    """Найти шаг по имени.

    Args:
        workflow: Разобранный workflow.
        name: Имя шага.

    Returns:
        Описание шага.

    Raises:
        AssertionError: Шаг не найден.
    """
    for step in _steps(workflow):
        if step.get("name") == name:
            return step
    raise AssertionError(f"шаг {name!r} не найден в release.yml")


def _attest_steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    """Шаги, в которых вызывается ``cosign attest``.

    Args:
        workflow: Разобранный workflow.

    Returns:
        Список шагов подписания.
    """
    return [
        step for step in _steps(workflow) if "cosign attest" in str(step.get("run", ""))
    ]


# ── A.1/A.2: результат сканирования не подменяется обёрткой ─────────────


def test_pip_audit_step_does_not_swallow_exit_code(workflow: dict[str, Any]) -> None:
    """В шаге сканирования нет ``|| true``: outcome = результат сканера.

    Args:
        workflow: Разобранный workflow.
    """
    run = str(_step(workflow, "pip-audit dependency vulnerability scan")["run"])
    assert "|| true" not in run, (
        "`|| true` обнуляет код возврата (в bash OR-list всегда 0) — "
        "outcome шага всегда был 'success', и это ломало доказательную базу"
    )


def test_pip_audit_step_classifies_outcome(workflow: dict[str, Any]) -> None:
    """Сканирование идёт через инструмент, пишущий классификацию исхода.

    Args:
        workflow: Разобранный workflow.
    """
    run = str(_step(workflow, "pip-audit dependency vulnerability scan")["run"])
    assert "tools/checks/pip_audit_gate.py" in run
    assert "--status-out dist/pip-audit-status.json" in run


def test_audit_gate_step_is_mandatory(workflow: dict[str, Any]) -> None:
    """Отдельный обязательный гейт решает по сохранённой классификации.

    Args:
        workflow: Разобранный workflow.
    """
    step = _step(workflow, "Dependency audit gate (pip-audit)")
    run = str(step["run"])
    assert "--gate-status dist/pip-audit-status.json" in run
    assert not step.get("continue-on-error"), (
        "гейт аудита обязан быть блокирующим: неуспешный аудит = BLOCKED"
    )


def test_manifest_records_real_audit_result(workflow: dict[str, Any]) -> None:
    """Манифест получает фактический исход аудита, а не outcome обёртки.

    Args:
        workflow: Разобранный workflow.
    """
    run = str(_step(workflow, "Release evidence manifest")["run"])
    assert "--audit-status dist/pip-audit-status.json" in run, (
        "без --audit-status манифест не знает, состоялось ли сканирование"
    )


# ── A.5: контракт attestation ────────────────────────────────────────────


def test_manifest_is_attested_as_custom_predicate(workflow: dict[str, Any]) -> None:
    """Релизное свидетельство (manifest) подписывается как предикат custom.

    Args:
        workflow: Разобранный workflow.
    """
    run = str(_step(workflow, "Attest release evidence manifest (in-toto)")["run"])
    assert "--predicate dist/release-evidence.json" in run
    assert "--type custom" in run


def test_manifest_attestation_follows_manifest_creation(
    workflow: dict[str, Any],
) -> None:
    """Manifest собирается ДО своей подписи: предикат = финальный файл.

    Args:
        workflow: Разобранный workflow.
    """
    names = [str(step.get("name")) for step in _steps(workflow)]
    assert names.index("Release evidence manifest") < names.index(
        "Attest release evidence manifest (in-toto)"
    ), "подписывать manifest можно только после его сборки"


def test_declared_attestations_match_attest_steps(workflow: dict[str, Any]) -> None:
    """Контракт в манифесте совпадает с фактически подписываемыми артефактами.

    Args:
        workflow: Разобранный workflow.
    """
    declared = set(
        _ATTESTED_RE.findall(str(_step(workflow, "Release evidence manifest")["run"]))
    )
    signed = {
        f"{_PREDICATE_RE.search(str(step['run'])).group(1)}:"
        f"{_TYPE_RE.search(str(step['run'])).group(1)}"
        for step in _attest_steps(workflow)
    }
    assert declared == signed, (
        f"контракт подписи в манифесте {declared} не совпадает "
        f"с подписываемыми артефактами {signed}"
    )


def test_release_gate_checks_both_attestations(workflow: dict[str, Any]) -> None:
    """Гейт проверяет наличие attestation'а каждого объявленного артефакта.

    Args:
        workflow: Разобранный workflow.
    """
    step = _step(workflow, "Release gate (attestation обязательна)")
    run = str(step["run"])
    assert "steps.attest_sbom.outcome" in run
    assert "steps.attest_manifest.outcome" in run
    assert "--type cyclonedx" in run
    assert "--type custom" in run
    assert not step.get("continue-on-error")


def test_release_gate_verifies_attestation_presence(workflow: dict[str, Any]) -> None:
    """Гейт проверяет наличие attestation'а в registry, а не только факт шага.

    Args:
        workflow: Разобранный workflow.
    """
    run = str(_step(workflow, "Release gate (attestation обязательна)")["run"])
    assert "cosign verify-attestation" in run
    assert "COSIGN_IDENTITY_REGEXP" in run


# ── F8: подпись артефактов — реальный CLI и явный статус ──────────────────


def test_cosign_step_uses_real_tool_cli(workflow: dict[str, Any]) -> None:
    """Шаг подписи вызывает инструмент с существующими флагами.

    Args:
        workflow: Разобранный workflow.
    """
    run = str(_step(workflow, "Cosign sign artifacts")["run"])
    assert "--dist-dir" not in run, (
        "у tools/checks/cosign_sign_all.py нет флага --dist-dir (есть "
        "--output-dir): вызов падал на argparse, а `|| echo` это маскировал"
    )
    assert "--keyless" not in run, (
        "у tools/checks/cosign_sign_all.py нет флага --keyless"
    )
    assert "--key " in run
    assert "--output-dir" in run


def test_cosign_step_records_explicit_status(workflow: dict[str, Any]) -> None:
    """Пропуск подписи фиксируется явно, а не молчаливым «success».

    Args:
        workflow: Разобранный workflow.
    """
    run = str(_step(workflow, "Cosign sign artifacts")["run"])
    assert "status=skipped: cosign unavailable" in run
    assert "status=skipped: no cosign key" in run
    assert "status=success" in run


def test_manifest_records_explicit_cosign_status(workflow: dict[str, Any]) -> None:
    """В манифест уходит явный статус шага подписи, а не только outcome.

    Args:
        workflow: Разобранный workflow.
    """
    run = str(_step(workflow, "Release evidence manifest")["run"])
    assert "steps.cosign.outputs.status" in run


# ── Статус наборов в манифесте ────────────────────────────────────────────


def test_release_manifest_has_no_dead_suite_status_reference(
    workflow: dict[str, Any],
) -> None:
    """Release-job не передаёт ``--suite-status``: отчёта раннера там не создаётся.

    В release-job нет шага, который пишет или скачивает
    ``artifacts/release/coverage-groups.json``: ссылка была мёртвой, а manifest
    всегда нёс запись ``unknown``. Статус наборов фиксирует manifest в
    ``test.yml`` (там отчёт создаёт раннер); для релиза выполнение наборов
    гарантирует шаг проверки обязательных workflow на этом SHA.

    Args:
        workflow: Разобранный release.yml.
    """
    run = str(_step(workflow, "Release evidence manifest")["run"])
    assert "--suite-status" not in run


def test_ci_workflow_receives_suite_status() -> None:
    """В test.yml манифест тоже получает статус наборов.

    Отсутствие файла не должно ронять шаг — это обеспечивает сам
    инструмент (``--suite-status`` переживает отсутствие файла).
    """
    doc = yaml.safe_load(
        (PROJECT_ROOT / ".github" / "workflows" / "test.yml").read_text(
            encoding="utf-8"
        )
    )
    runs = [
        str(step.get("run", ""))
        for job in doc["jobs"].values()
        for step in job.get("steps", [])
        if "release_evidence.py" in str(step.get("run", ""))
    ]
    assert runs, "в test.yml не найден шаг сборки release-evidence"
    assert any(
        "--suite-status artifacts/release/coverage-groups.json" in r for r in runs
    )


def _conftest_test_env_keys() -> set[str]:
    """Ключи словаря ``test_env`` из ``tests/conftest.py`` (читается через ast).

    Returns:
        Множество имён переменных окружения.

    Raises:
        AssertionError: Словарь ``test_env`` не найден.
    """
    tree = ast.parse(
        (PROJECT_ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if any(
            isinstance(target, ast.Name) and target.id == "test_env"
            for target in node.targets
        ):
            assert isinstance(node.value, ast.Dict)
            return {
                str(key.value)
                for key in node.value.keys
                if isinstance(key, ast.Constant)
            }
    raise AssertionError("в tests/conftest.py не найден словарь test_env")


def test_ci_release_evidence_step_env_matches_conftest() -> None:
    """Шаг release-evidence в test.yml получает то же окружение, что и pytest.

    Команды шага (HTTP-контракт на uvicorn и Granian, сценарий СКБ) импортируют
    настройки приложения, часть полей обязательна. pytest получает их из
    ``tests/conftest.py`` (``os.environ.setdefault``), самостоятельные CLI —
    нет: в CI без этого блока все три команды падают с ``ValidationError``
    (воспроизведено в дереве без ``.env``: ``DatabaseConnectionSettings`` →
    ``DadataAPISettings`` → ``MongoConnectionSettings``). Шаг ни разу не
    выполнялся — его всегда пропускал красный шаг pytest.
    """
    doc = yaml.safe_load(
        (PROJECT_ROOT / ".github" / "workflows" / "test.yml").read_text(
            encoding="utf-8"
        )
    )
    steps = [
        step
        for job in doc["jobs"].values()
        for step in job.get("steps", [])
        if "release_evidence.py" in str(step.get("run", ""))
    ]
    assert len(steps) == 1, (
        "в test.yml ожидается ровно один шаг сборки release-evidence"
    )
    env = steps[0].get("env") or {}
    assert set(env) == _conftest_test_env_keys(), (
        "окружение шага разошлось с tests/conftest.py::test_env: "
        f"нет {sorted(_conftest_test_env_keys() - set(env))}, "
        f"лишние {sorted(set(env) - _conftest_test_env_keys())}"
    )
    assert all(str(value).strip() for value in env.values()), (
        "пустое значение переменной окружения в шаге release-evidence"
    )


# ── Условие READY_RC «7 обязательных workflow зелёные на одном SHA» ──────

#: Массив ``REQUIRED=( "lint.yml" ... )`` в скрипте шага.
_REQUIRED_RE = re.compile(r"REQUIRED=\(([^)]*)\)", re.S)
#: Имя шага release-job, проверяющего обязательные workflow.
_REQUIRED_STEP = "Required workflows on this SHA"


def _required_list(run: str) -> list[str]:
    """Перечень обязательных workflow из скрипта шага.

    Args:
        run: Скрипт шага (``run:``).

    Returns:
        Имена workflow-файлов в порядке перечисления.
    """
    match = _REQUIRED_RE.search(run)
    assert match, "в скрипте нет массива REQUIRED=(...)"
    return re.findall(r'"([^"]+)"', match.group(1))


def test_required_workflows_are_checked_on_release_sha(
    workflow: dict[str, Any],
) -> None:
    """Release-job проверяет 7 обязательных workflow на SHA тега.

    Регрессия: условие ``READY_RC`` «обязательные workflow зелёные на одном
    SHA» проверял только ``release-gate.yml`` (push в master, pull_request,
    merge_group) — на тег релиза он не запускается, и release-job мог
    подписать ``READY_RC`` при красных lint/test/security/image на том же
    коммите.

    Args:
        workflow: Разобранный release.yml.
    """
    step = _step(workflow, _REQUIRED_STEP)
    run = str(step["run"])
    assert "tools/checks/release_gate_check.py" in run, (
        "нужен тот же инструмент, что и в release-gate.yml (ожидание завершения, "
        "различение missing/error)"
    )
    assert "github.sha" in str(step.get("env", {}).get("SHA", "")), (
        "проверяются прогоны именно того коммита, на который поставлен тег"
    )
    assert "secrets.GITHUB_TOKEN" in str(step.get("env", {}))
    assert step.get("continue-on-error"), (
        "исход шага должен попасть в manifest: без continue-on-error job "
        "оборвётся до сборки свидетельства"
    )
    permissions = workflow["jobs"]["release-dry-run"]["permissions"]
    assert permissions.get("actions") == "read", (
        "gh api для списка прогонов требует права actions: read"
    )


def test_required_list_matches_release_gate_workflow(workflow: dict[str, Any]) -> None:
    """Перечень обязательных workflow в release.yml совпадает с release-gate.yml.

    Args:
        workflow: Разобранный release.yml.
    """
    gate = yaml.safe_load(
        (PROJECT_ROOT / ".github" / "workflows" / "release-gate.yml").read_text(
            encoding="utf-8"
        )
    )
    gate_runs = [
        str(step["run"])
        for job in gate["jobs"].values()
        for step in job.get("steps", [])
        if "release_gate_check.py" in str(step.get("run", ""))
    ]
    assert gate_runs, "в release-gate.yml нет вызова release_gate_check.py"
    release = _required_list(str(_step(workflow, _REQUIRED_STEP)["run"]))
    assert release == _required_list(gate_runs[0])
    assert len(release) == 7
    for name in release:
        assert (PROJECT_ROOT / ".github" / "workflows" / name).is_file(), name


def test_manifest_records_required_workflows_outcome(workflow: dict[str, Any]) -> None:
    """В manifest попадает исход проверки обязательных workflow.

    Args:
        workflow: Разобранный release.yml.
    """
    run = str(_step(workflow, "Release evidence manifest")["run"])
    assert "steps.required_workflows.outcome" in run
    names = [str(step.get("name")) for step in _steps(workflow)]
    assert names.index(_REQUIRED_STEP) < names.index("Release evidence manifest")


# ── По итогам независимого ревью 2026-11-30 ───────────────────────────────


def test_cosign_is_installed_before_artifact_signing(workflow: dict[str, Any]) -> None:
    """cosign устанавливается до шага подписи артефактов.

    Шаг подписи проверяет ``command -v cosign``: пока установка шла позже,
    проверка не находила бинар (на ``ubuntu-latest`` его нет из коробки), и
    подпись в CI всегда была ``skipped: cosign unavailable`` — правка вызова
    инструмента не проверялась живьём.

    Args:
        workflow: Разобранный release.yml.
    """
    names = [str(step.get("name")) for step in _steps(workflow)]
    assert names.index("Install cosign") < names.index("Cosign sign artifacts")


def test_release_gate_fails_fast_explicitly(workflow: dict[str, Any]) -> None:
    """Шаг «Release gate» прерывается на первой упавшей проверке.

    Раньше шаг полагался на неявный ``bash -e`` раннера: без него упавшее
    ``cosign verify-attestation`` не останавливало скрипт, и последний
    ``--assert-ready`` мог вернуть 0.

    Args:
        workflow: Разобранный release.yml.
    """
    run = str(_step(workflow, "Release gate (attestation обязательна)")["run"])
    first_command = next(
        line
        for line in run.splitlines()
        if line.strip() and not line.strip().startswith("#")
    )
    assert first_command.strip() == "set -euo pipefail"


#: Путь вида ``artifacts/…`` в скрипте шага.
_ARTIFACT_PATH_RE = re.compile(r"\b(artifacts/[A-Za-z0-9_./-]+)")


def test_paths_created_by_workflows_are_gitignored() -> None:
    """Файлы, которые шаги создают в рабочем дереве, игнорируются git.

    Manifest считает дерево грязным по ``git status --porcelain``. Файл,
    созданный шагом ДО сборки manifest'а и не попавший в ``.gitignore`` (так
    было с ``artifacts/release/attestation.ref``), даёт «рабочее дерево не
    чистое» при любом состоянии кода — а с ``--assert-ready`` это блокирует
    каждый релиз. Каталоги, которые шаг лишь создаёт (``mkdir -p …``), не
    проверяются: в ``artifacts/release/<sha>/`` есть отслеживаемые файлы.
    """
    created: set[str] = set()
    for name in ("release.yml", "test.yml"):
        doc = yaml.safe_load(
            (PROJECT_ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        )
        for job in doc["jobs"].values():
            for step in job.get("steps", []):
                run = str(step.get("run", ""))
                created.update(_ARTIFACT_PATH_RE.findall(run))
    files = {
        path for path in created if path.endswith("/") or "." in path.rsplit("/", 1)[-1]
    }
    assert files, "в release.yml / test.yml не найдено путей artifacts/…"
    not_ignored = [
        path
        for path in sorted(files)
        if subprocess.run(  # noqa: S603 — фиксированная команда git
            ["git", "check-ignore", "-q", "--", path], cwd=PROJECT_ROOT, check=False
        ).returncode
        != 0
    ]
    assert not_ignored == [], (
        "шаги создают в рабочем дереве файлы вне .gitignore — manifest "
        f"готовности всегда увидит грязное дерево: {not_ignored}"
    )


def test_release_gate_asserts_ready_verdict(workflow: dict[str, Any]) -> None:
    """Гейт релиза блокирует job при вердикте BLOCKED — вердикт не справка.

    Args:
        workflow: Разобранный release.yml.
    """
    run = str(_step(workflow, "Release gate (attestation обязательна)")["run"])
    assert "--assert-ready dist/release-evidence.json" in run
