"""Unit tests for tools/checks/release_evidence.py (аудит 2026-11-20).

Manifest о готовности должен быть машинно-читаемым и честным: ``READY_RC``
возможен только при выполненных проверках, нулевых кодах возврата, чистом
рабочем дереве и отсутствии внешних блокеров. Отсутствие доказательств —
это блокер, а не успех.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tools.checks import release_evidence as evidence


@pytest.fixture()
def clean_repo(tmp_path: Path) -> Path:
    """Временный git-репозиторий с одним коммитом (чистое дерево).

    Args:
        tmp_path: Временный каталог pytest.

    Returns:
        Путь к корню репозитория.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README.md").write_text("test\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, timeout=30)
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=smoke@example.com",
            "-c",
            "user.name=smoke",
            "add",
            ".",
        ],
        cwd=repo,
        check=True,
        timeout=30,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=smoke@example.com",
            "-c",
            "user.name=smoke",
            "commit",
            "-qm",
            "init",
        ],
        cwd=repo,
        check=True,
        timeout=30,
    )
    return repo


def _collect(repo: Path, **kwargs: object) -> evidence.EvidenceManifest:
    """Собрать manifest с дефолтами для тестов.

    Args:
        repo: Корень репозитория.
        **kwargs: Переопределения параметров.

    Returns:
        Готовый manifest.
    """
    params: dict[str, object] = {
        "root": repo,
        "profile": "test",
        "scopes": ["unit"],
        "commands": [],
        "artifacts": [],
        "blockers": [],
        "image": None,
        "image_digest": "sha256:" + "a" * 64,
        "log_dir": None,
        "run_commands": True,
        "attestation": "https://ghcr.io/example/attestation.sig",
    }
    params.update(kwargs)
    return evidence.collect_manifest(**params)  # type: ignore[arg-type]


class TestNormalizeCommand:
    """Подстановка интерпретатора."""

    def test_python_command_uses_current_interpreter(self) -> None:
        """``python ...`` выполняется тем же интерпретатором.

        Args:
            None.
        """
        import sys

        result = evidence._normalize_command("python tools/checks/x.py")
        assert result.startswith(sys.executable)
        assert result.endswith("tools/checks/x.py")

    def test_other_command_is_unchanged(self) -> None:
        """Прочие команды не переписываются.

        Args:
            None.
        """
        assert evidence._normalize_command("make lint") == "make lint"

    def test_python3_command_keeps_arguments(self) -> None:
        """``python3 ...`` выполняется тем же интерпретатором без «3» в аргументах.

        Регрессия: префикс отрезался по длине ``python`` (6 символов), поэтому
        для ``python3`` остаток начинался с «3» — команда запускала
        несуществующий скрипт «3», а проверка фиксировалась как проваленная.

        Args:
            None.
        """
        import sys

        result = evidence._normalize_command("python3 tools/checks/x.py")
        assert result == f"{sys.executable} tools/checks/x.py"

    def test_python3_with_leading_spaces(self) -> None:
        """Ведущие пробелы и флаги после ``python3`` сохраняются.

        Args:
            None.
        """
        import sys

        result = evidence._normalize_command("  python3 -c 'print(1)'")
        assert result == f"{sys.executable} -c 'print(1)'"

    def test_python_like_word_is_unchanged(self) -> None:
        """Слово, лишь начинающееся с ``python``, не переписывается.

        Args:
            None.
        """
        assert evidence._normalize_command("pythonpath tools/x.py") == (
            "pythonpath tools/x.py"
        )


class TestParsePair:
    """Разбор аргументов ``имя:значение``."""

    def test_valid_pair(self) -> None:
        """Пара разбирается.

        Args:
            None.
        """
        assert evidence._parse_pair("label:command here", ":", "проверки") == (
            "label",
            "command here",
        )

    def test_invalid_pair_raises(self) -> None:
        """Нет разделителя → ValueError.

        Args:
            None.
        """
        with pytest.raises(ValueError):
            evidence._parse_pair("no-separator", ":", "проверки")


class TestReleaseEvidenceAttestation:
    """ЭТАП 4: вердикт требует подтверждённый digest И attestation."""

    def test_missing_digest_blocks(self, clean_repo: Path) -> None:
        """Без подтверждённого digest'а образа вердикт — BLOCKED.

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            image_digest=None,
            image=None,
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("digest" in reason for reason in manifest.verdict_reasons)

    def test_missing_attestation_blocks(self, clean_repo: Path) -> None:
        """Образ без attestation — BLOCKED (подписывать нечем).

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            attestation=None,
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("attestation" in reason for reason in manifest.verdict_reasons)

    def test_attestation_placeholder_is_treated_as_missing(
        self, clean_repo: Path
    ) -> None:
        """Плейсхолдер «n/a» = attestation не предъявлена → BLOCKED.

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            attestation="n/a",
        )
        assert manifest.attestation == {}
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("attestation" in reason for reason in manifest.verdict_reasons)

    def test_attestation_for_another_image_blocks(self, clean_repo: Path) -> None:
        """Attestation чужого образа → BLOCKED.

        Свидетельство должно относиться к ТОМУ ЖЕ digest'у, что и образ в
        манифесте, иначе можно приложить свидетельство другого образа.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            attestation="ghcr.io/example/image@sha256:" + "b" * 64,
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("другому образу" in reason for reason in manifest.verdict_reasons)

    def test_attestation_file_is_hashed(self, clean_repo: Path, tmp_path: Path) -> None:
        """Attestation-файл попадает в manifest со sha256 и размером.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        predicate = tmp_path / "attestation.json"
        predicate.write_text('{"_type": "https://in-toto.io/Statement/v1"}\n')
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            attestation=str(predicate),
        )
        assert manifest.attestation["ref"] == str(predicate)
        assert len(manifest.attestation["sha256"]) == 64
        assert manifest.verdict == evidence.VERDICT_READY

    def test_local_image_digest_is_normalized(
        self, clean_repo: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Digest из локального образа не даёт ложный BLOCKED.

        Регрессия: ``docker image inspect … {{index .RepoDigests 0}}``
        возвращает ссылку вида ``repo@sha256:…``, а не голый digest. Манифест
        сравнивал её с digest'ом из attestation как с «другим образом» —
        ``READY_RC`` был недостижим для локально собранного образа даже при
        корректном свидетельстве.

        Args:
            clean_repo: Временный репозиторий.
            monkeypatch: Подмена вызова docker.
        """
        digest = "sha256:" + "c" * 64
        monkeypatch.setattr(
            evidence, "_run_docker", lambda cmd: f"ghcr.io/example/image@{digest}"
        )
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            image_digest=None,
            image="ghcr.io/example/image:dev",
            attestation=f"ghcr.io/example/image@{digest}",
        )
        assert manifest.image_digest == digest
        assert manifest.verdict == evidence.VERDICT_READY, manifest.verdict_reasons

    @pytest.mark.parametrize(
        "garbage", ["garbage", "N/A", "none", "unknown", "sha256:", "sha256:x"]
    )
    def test_malformed_explicit_digest_is_not_confirmed(
        self, clean_repo: Path, garbage: str
    ) -> None:
        """Явный digest не вида ``sha256:<64 hex>`` не считается подтверждённым.

        Проверка вердикта смотрела только на ``""``/``"n/a"``: любое другое
        значение проходило как «digest подтверждён», и при приложенном
        свидетельстве вердикт был ``READY_RC`` без единой причины
        (независимое ревью 2026-11-30, MINOR-3).

        Args:
            clean_repo: Временный репозиторий.
            garbage: Некорректное значение digest.
        """
        digest = "sha256:" + "b" * 64
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            image_digest=garbage,
            image=None,
            attestation=f"ghcr.io/example/image@{digest}",
        )
        assert manifest.image_digest == "n/a"
        assert manifest.verdict == evidence.VERDICT_BLOCKED, manifest.verdict_reasons
        assert any("digest" in reason for reason in manifest.verdict_reasons)

    def test_malformed_digest_from_docker_is_not_confirmed(
        self, clean_repo: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Некорректный ответ docker не становится «подтверждённым» digest'ом.

        Args:
            clean_repo: Временный репозиторий.
            monkeypatch: Подмена вызова docker.
        """
        monkeypatch.setattr(evidence, "_run_docker", lambda cmd: "not-a-digest")
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            image_digest=None,
            image="ghcr.io/example/image:dev",
            attestation="ghcr.io/example/image@sha256:" + "b" * 64,
        )
        assert manifest.image_digest == "n/a"
        assert manifest.verdict == evidence.VERDICT_BLOCKED


class TestCollectManifest:
    """Правила вычисления вердикта."""

    def test_clean_tree_and_successful_command_is_ready(self, clean_repo: Path) -> None:
        """Все проверки зелёные, дерево чистое, блокеров нет → READY_RC.

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo, commands=[("ok", f"{evidence.sys.executable} -c pass")]
        )
        assert manifest.verdict == evidence.VERDICT_READY
        assert manifest.verdict_reasons == []
        assert manifest.image_digest.startswith("sha256:")
        assert manifest.attestation["ref"]
        assert manifest.commands[0].exit_code == 0
        assert manifest.dirty is False
        assert len(manifest.sha) == 40

    def test_failed_command_blocks(self, clean_repo: Path) -> None:
        """Проверка с ненулевым кодом → BLOCKED с указанием проверки.

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo,
            commands=[
                ("broken", f"{evidence.sys.executable} -c 'raise SystemExit(3)'")
            ],
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("broken=3" in reason for reason in manifest.verdict_reasons)

    def test_no_commands_is_blocked(self, clean_repo: Path) -> None:
        """Нет выполненных проверок → BLOCKED (нет доказательств).

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(clean_repo, commands=[])
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("не выполнена" in reason for reason in manifest.verdict_reasons)

    def test_no_scope_is_blocked(self, clean_repo: Path) -> None:
        """Без объёма проверок вердикт нечитаем → BLOCKED.

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            scopes=[],
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("test_scope" in reason for reason in manifest.verdict_reasons)

    def test_external_blocker_is_blocked(self, clean_repo: Path) -> None:
        """Внешний блокер → BLOCKED.

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            blockers=[("skb-stand", "нет доступа к стенду")],
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert manifest.external_blockers == [
            {"name": "skb-stand", "reason": "нет доступа к стенду"}
        ]

    def test_dirty_tree_is_blocked(self, clean_repo: Path) -> None:
        """Грязное рабочее дерево → BLOCKED (артефакт невоспроизводим).

        Args:
            clean_repo: Временный репозиторий.
        """
        (clean_repo / "README.md").write_text("changed\n", encoding="utf-8")
        manifest = _collect(
            clean_repo, commands=[("ok", f"{evidence.sys.executable} -c pass")]
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert manifest.dirty is True
        assert any("не чистое" in reason for reason in manifest.verdict_reasons)

    def test_artifacts_are_hashed(self, clean_repo: Path) -> None:
        """Артефакты фиксируются с sha256 и размером.

        Args:
            clean_repo: Временный репозиторий.
        """
        artifact = clean_repo / "coverage.xml"
        artifact.write_text("<coverage/>", encoding="utf-8")
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            artifacts=[str(artifact)],
        )
        assert len(manifest.artifacts) == 1
        assert manifest.artifacts[0].bytes == len("<coverage/>")
        assert len(manifest.artifacts[0].sha256) == 64

    def test_missing_artifact_is_skipped(self, clean_repo: Path) -> None:
        """Отсутствующий артефакт не ломает сборку manifest'а.

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            artifacts=[str(clean_repo / "missing.xml")],
        )
        assert manifest.artifacts == []
        assert manifest.verdict == evidence.VERDICT_READY

    def test_logs_are_written_and_hashed(
        self, clean_repo: Path, tmp_path: Path
    ) -> None:
        """Лог команды сохраняется, в manifest попадает его sha256.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог pytest.
        """
        log_dir = tmp_path / "logs"
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c 'print(\"marker\")'")],
            log_dir=log_dir,
        )
        command = manifest.commands[0]
        assert command.log_path is not None
        assert command.log_sha256 is not None
        assert "marker" in Path(command.log_path).read_text(encoding="utf-8")


class TestRecordedChecks:
    """Проверки, выполненные другим шагом CI (--record)."""

    def test_record_parsing_uses_last_equals(self) -> None:
        """Метка может содержать двоеточие: делим по последнему '='.

        Args:
            None.
        """
        assert evidence._parse_record("dist:uv build=success") == (
            "dist:uv build",
            "success",
        )

    def test_outcome_to_exit_code(self) -> None:
        """Outcome шага CI переводится в код возврата.

        Args:
            None.
        """
        assert evidence._outcome_to_exit_code("success") == 0
        assert evidence._outcome_to_exit_code("failure") == 1
        assert evidence._outcome_to_exit_code("skipped") is None
        assert evidence._outcome_to_exit_code("3") == 3

    def test_recorded_success_does_not_block(self, tmp_path) -> None:
        """Успешные зафиксированные проверки не блокируют вердикт.

        Args:
            tmp_path: Временный каталог.
        """
        manifest = evidence.collect_manifest(
            root=tmp_path,
            profile="release",
            scopes=["dist:uv build"],
            commands=[],
            artifacts=[],
            blockers=[],
            image=None,
            image_digest=None,
            log_dir=None,
            run_commands=False,
            recorded=[("dist:uv build", "success")],
        )
        assert manifest.recorded[0].exit_code == 0
        assert not any("неуспешна" in reason for reason in manifest.verdict_reasons)

    def test_recorded_failure_blocks(self, tmp_path) -> None:
        """Неуспешная зафиксированная проверка блокирует вердикт.

        Args:
            tmp_path: Временный каталог.
        """
        manifest = evidence.collect_manifest(
            root=tmp_path,
            profile="release",
            scopes=["dist:uv build"],
            commands=[],
            artifacts=[],
            blockers=[],
            image=None,
            image_digest=None,
            log_dir=None,
            run_commands=False,
            recorded=[("dist:uv build", "failure")],
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("неуспешна" in reason for reason in manifest.verdict_reasons)


class TestDependencyAudit:
    """Фактический исход аудита зависимостей (аудит 2026-11-25).

    Раньше manifest получал outcome шага, а шаг заканчивался на ``|| true``
    — исход всегда читался как «успех». Теперь результат аудита передаётся
    явно (--audit-status) и влияет на вердикт.
    """

    def _status_file(self, tmp_path: Path, payload: dict[str, object]) -> Path:
        """Записать status-файл классификации аудита.

        Args:
            tmp_path: Временный каталог.
            payload: Содержимое status-файла.

        Returns:
            Путь к status-файлу.
        """
        path = tmp_path / "pip-audit-status.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_clean_audit_does_not_block(self, clean_repo: Path, tmp_path: Path) -> None:
        """Статус CLEAN — вердикт не блокируется.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        status = self._status_file(tmp_path, {"status": "CLEAN", "detail": "чисто"})
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            audit_status=str(status),
        )
        assert manifest.dependency_audit["status"] == "CLEAN"
        assert manifest.verdict == evidence.VERDICT_READY

    def test_vulnerabilities_block(self, clean_repo: Path, tmp_path: Path) -> None:
        """Найденные уязвимости → BLOCKED с явной причиной.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        status = self._status_file(
            tmp_path,
            {"status": "VULNERABILITIES", "vulnerabilities": 3, "detail": "найдено 3"},
        )
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            audit_status=str(status),
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any(
            "аудит зависимостей" in reason and "VULNERABILITIES" in reason
            for reason in manifest.verdict_reasons
        )

    def test_scan_error_blocks(self, clean_repo: Path, tmp_path: Path) -> None:
        """«Сканирование не состоялось» — тоже не успех.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        status = self._status_file(tmp_path, {"status": "ERROR", "detail": "сеть"})
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            audit_status=str(status),
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("ERROR" in reason for reason in manifest.verdict_reasons)

    def test_missing_status_file_blocks(self, clean_repo: Path, tmp_path: Path) -> None:
        """Отсутствие status-файла → BLOCKED (fail-closed).

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            audit_status=str(tmp_path / "absent.json"),
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any(
            "аудит зависимостей" in reason for reason in manifest.verdict_reasons
        )

    def test_audit_is_not_required_when_not_requested(self, clean_repo: Path) -> None:
        """Без --audit-status поведение прежнее (интерфейс не сломан).

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo, commands=[("ok", f"{evidence.sys.executable} -c pass")]
        )
        assert manifest.dependency_audit == {}
        assert manifest.verdict == evidence.VERDICT_READY


class TestAttestationContract:
    """Контракт подписи фиксируется в манифесте."""

    def test_attested_artifacts_are_recorded(self, clean_repo: Path) -> None:
        """Список защищённых артефактов попадает в manifest.

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            attested=[
                ("dist/sbom/sbom.cdx.json", "cyclonedx"),
                ("dist/release-evidence.json", "custom"),
            ],
        )
        assert manifest.attestations == [
            {"artifact": "dist/sbom/sbom.cdx.json", "type": "cyclonedx"},
            {"artifact": "dist/release-evidence.json", "type": "custom"},
        ]

    def test_schema_version_is_bumped(self, clean_repo: Path) -> None:
        """Схема манифеста версионируется (новые поля → новая версия).

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo, commands=[("ok", f"{evidence.sys.executable} -c pass")]
        )
        assert manifest.schema_version == 4


class TestNotRunSuites:
    """Наборы, которые не выполнялись: видимы всегда; блокируют failed и unknown."""

    def _suite_report(self, tmp_path: Path) -> Path:
        """Записать отчёт раннера о выполненных наборах.

        Args:
            tmp_path: Временный каталог.

        Returns:
            Путь к отчёту.
        """
        path = tmp_path / "coverage-groups.json"
        path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "groups": [
                        {
                            "name": "top_core",
                            "path": "tests/core",
                            "status": "passed",
                            "exit_code": 0,
                        },
                        {
                            "name": "top_tools",
                            "path": "tests/unit/tools",
                            "status": "failed",
                            "exit_code": 1,
                        },
                    ],
                    "excluded": [
                        {
                            "path": "tests/smoke",
                            "status": "not_run",
                            "reason": "исключён из основного CI-прогона (ADR-0453)",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        return path

    def test_excluded_and_failed_groups_are_listed(
        self, clean_repo: Path, tmp_path: Path
    ) -> None:
        """В манифест попадают исключённые наборы и упавшие группы.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        report = self._suite_report(tmp_path)
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            suite_status=str(report),
        )
        suites = {entry["suite"]: entry for entry in manifest.not_run_suites}
        assert set(suites) == {"tests/smoke", "tests/unit/tools"}
        assert suites["tests/smoke"]["status"] == "not_run"
        assert "ADR-0453" in suites["tests/smoke"]["reason"]
        assert suites["tests/unit/tools"]["status"] == "failed"
        assert "top_tools" in suites["tests/unit/tools"]["reason"]

    def test_passed_groups_are_not_listed(
        self, clean_repo: Path, tmp_path: Path
    ) -> None:
        """Успешно выполненные группы в список не попадают.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        report = self._suite_report(tmp_path)
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            suite_status=str(report),
        )
        assert "tests/core" not in {entry["suite"] for entry in manifest.not_run_suites}

    def test_missing_report_does_not_crash_and_is_visible(
        self, clean_repo: Path, tmp_path: Path
    ) -> None:
        """Отсутствующий отчёт не роняет сборку, но и не читается как «всё ок».

        Отсутствие доказательства — блокер: статус наборов ``unknown`` даёт
        ``BLOCKED`` (независимое ревью 2026-11-30, MINOR-4: раньше запись была
        видна, но вердикт оставался ``READY_RC``).

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            suite_status=str(tmp_path / "absent.json"),
        )
        assert len(manifest.not_run_suites) == 1
        assert manifest.not_run_suites[0]["status"] == "unknown"
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("неизвестен" in reason for reason in manifest.verdict_reasons)

    def test_not_run_suites_do_not_block_by_default(
        self, clean_repo: Path, tmp_path: Path
    ) -> None:
        """Исключённые по решению проекта наборы не делают READY_RC недостижимым.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        report = tmp_path / "excluded-only.json"
        report.write_text(
            json.dumps(
                {
                    "groups": [
                        {
                            "name": "top_core",
                            "path": "tests/core",
                            "status": "passed",
                            "exit_code": 0,
                        }
                    ],
                    "excluded": [
                        {
                            "path": "tests/smoke",
                            "status": "not_run",
                            "reason": "исключён из основного CI-прогона (ADR-0453)",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            suite_status=str(report),
        )
        assert manifest.verdict == evidence.VERDICT_READY
        assert not any("наборы" in reason for reason in manifest.verdict_reasons)

    def test_require_full_suite_blocks(self, clean_repo: Path, tmp_path: Path) -> None:
        """Явное требование полного прогона блокирует вердикт.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        report = self._suite_report(tmp_path)
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            suite_status=str(report),
            require_full_suite=True,
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("не полностью" in reason for reason in manifest.verdict_reasons)

    def test_require_full_suite_without_report_blocks(self, clean_repo: Path) -> None:
        """Требование полного прогона без отчёта — блокер (fail-closed).

        Args:
            clean_repo: Временный репозиторий.
        """
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            require_full_suite=True,
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("статус наборов" in reason for reason in manifest.verdict_reasons)

    def test_failed_group_blocks_regardless_of_require_flag(
        self, clean_repo: Path, tmp_path: Path
    ) -> None:
        """Упавшая группа — провал реально выполненной проверки: блокирует.

        Исключённые наборы (решение проекта) — не блокируют, но провал
        выполненной группы блокирует всегда: семантика «READY_RC только
        если всё зелёное» для реально выполненных проверок не ослаблена.

        Args:
            clean_repo: Временный репозиторий.
            tmp_path: Временный каталог.
        """
        report = self._suite_report(tmp_path)
        manifest = _collect(
            clean_repo,
            commands=[("ok", f"{evidence.sys.executable} -c pass")],
            suite_status=str(report),
        )
        assert manifest.verdict == evidence.VERDICT_BLOCKED
        assert any("провалились" in reason for reason in manifest.verdict_reasons)


class TestRecordedOutcomeNote:
    """Исход шага CI сохраняется в манифесте дословно."""

    def test_skipped_outcome_is_preserved_and_not_a_failure(
        self, tmp_path: Path
    ) -> None:
        """``skipped: <причина>`` — не провал, но причина видна в манифесте.

        Args:
            tmp_path: Временный каталог.
        """
        manifest = evidence.collect_manifest(
            root=tmp_path,
            profile="release",
            scopes=["dist:uv build"],
            commands=[],
            artifacts=[],
            blockers=[],
            image=None,
            image_digest=None,
            log_dir=None,
            run_commands=False,
            recorded=[("sign:cosign", "skipped: cosign unavailable")],
        )
        assert manifest.recorded[0].exit_code == -1
        assert manifest.recorded[0].note == "skipped: cosign unavailable"
        assert not any("неуспешна" in reason for reason in manifest.verdict_reasons)


class TestAssertReady:
    """``--assert-ready``: вердикт manifest'а блокирует релиз, а не справка.

    До этого вердикт никто не проверял: блокировали только отдельные шаги-
    гейты, и job мог остаться зелёным при ``BLOCKED`` в подписанном manifest'е
    (например, при красных обязательных workflow или упавшей подписи
    артефактов).
    """

    def _write(
        self, tmp_path: Path, payload: dict[str, object] | None, raw: str | None = None
    ) -> Path:
        """Записать manifest во временный файл.

        Args:
            tmp_path: Временный каталог pytest.
            payload: Содержимое manifest'а.
            raw: Сырое содержимое файла (для битого JSON).

        Returns:
            Путь к файлу.
        """
        path = tmp_path / "release-evidence.json"
        path.write_text(
            raw if raw is not None else json.dumps(payload), encoding="utf-8"
        )
        return path

    def test_ready_manifest_passes(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Вердикт READY_RC → exit 0.

        Args:
            tmp_path: Временный каталог pytest.
            capsys: Захват вывода.
        """
        path = self._write(tmp_path, {"verdict": "READY_RC", "verdict_reasons": []})
        assert evidence.main(["--assert-ready", str(path)]) == 0
        assert "READY_RC" in capsys.readouterr().out

    def test_blocked_manifest_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Вердикт BLOCKED → exit 1, причины — в stderr.

        Args:
            tmp_path: Временный каталог pytest.
            capsys: Захват вывода.
        """
        path = self._write(
            tmp_path,
            {
                "verdict": "BLOCKED",
                "verdict_reasons": ["зафиксированная проверка неуспешна: gate:x=1"],
            },
        )
        assert evidence.main(["--assert-ready", str(path)]) == 1
        captured = capsys.readouterr()
        assert "BLOCKED" in captured.err
        assert "gate:x=1" in captured.err

    def test_manifest_without_verdict_fails(self, tmp_path: Path) -> None:
        """Manifest без вердикта — не успех (отсутствие доказательства = блокер).

        Args:
            tmp_path: Временный каталог pytest.
        """
        path = self._write(tmp_path, {"sha": "abc"})
        assert evidence.main(["--assert-ready", str(path)]) == 1

    def test_missing_manifest_is_error(self, tmp_path: Path) -> None:
        """Manifest не создан → exit 2.

        Args:
            tmp_path: Временный каталог pytest.
        """
        assert evidence.main(["--assert-ready", str(tmp_path / "absent.json")]) == 2

    def test_broken_manifest_is_error(self, tmp_path: Path) -> None:
        """Битый JSON → exit 2, без traceback.

        Args:
            tmp_path: Временный каталог pytest.
        """
        path = self._write(tmp_path, None, raw="{not json")
        assert evidence.main(["--assert-ready", str(path)]) == 2
