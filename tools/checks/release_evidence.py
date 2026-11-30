#!/usr/bin/env python3
"""Release evidence manifest — машинно-читаемый отчёт о готовности.

Зачем
-----
Аудит prod-readiness (2026-11-20) требует заменить ручной «процент
готовности» машинным manifest'ом: правка отчёта на глаз не является
доказательством, а «всё зелёное» без привязки к коммиту, образу и профилю
нельзя проверить.

Этот инструмент собирает такой manifest:

* ``sha`` — коммит, на котором выполнялись проверки (+ признак грязного
  рабочего дерева: некоммиченные правки не имеют воспроизводимого
  артефакта);
* ``image_digest`` — digest образа (из аргумента, переменной окружения
  или ``docker image inspect``), иначе явный ``n/a``;
* ``profile`` — профиль развёртывания;
* ``commands`` — выполненные проверки: команда, exit code, длительность;
* ``test_scope`` — что именно проверялось;
* ``artifacts`` — файлы артефактов с sha256 и размером;
* ``dependency_audit`` — фактический исход аудита зависимостей
  (``CLEAN`` / ``VULNERABILITIES`` / ``ERROR``) из status-файла
  ``tools/checks/pip_audit_gate.py``;
* ``attestations`` — контракт подписи: какие артефакты защищены
  attestation'ом и каким типом предиката;
* ``not_run_suites`` — наборы тестов, которые НЕ выполнялись
  (исключённые наборы + группы с статусом не ``passed``);
* ``external_blockers`` — внешние блокеры с указанием причины;
* ``verdict`` — ``READY_RC`` либо ``BLOCKED`` с причинами.

Вердикт вычисляется строго: ``READY_RC`` возможен только если выполнен
хотя бы один проверочный command, все команды завершились с кодом 0 и
внешних блокеров нет. Отсутствие доказательств — это блокер, а не успех.

Аудит зависимостей (опция ``--audit-status``) трактуется так же строго:
``CLEAN`` — единственный допустимый исход; ``VULNERABILITIES`` и
``ERROR`` (включая отсутствие status-файла) дают ``BLOCKED`` с явной
причиной. Молчаливый «успех» обёртки вместо результата сканера больше не
возможен (аудит 2026-11-25).

Наборы тестов (опция ``--suite-status``) попадают в ``not_run_suites``
всегда — они видны и в манифесте, и в сводке CLI. По умолчанию блокируют
два статуса: ``failed`` (провал реально выполненной проверки) и ``unknown``
(отчёта нет или он нечитаем — отсутствие доказательства не читается как
«наборы выполнены»). ``not_run`` и ``skipped`` блокируют только при явном
требовании ``--require-full-suite``: иначе наборы, исключённые по решению
проекта (``config/test_suites.yml``), делали бы ``READY_RC`` недостижимым.

Логи команд пишутся отдельными файлами (``<out_dir>/logs/<label>.log``), а
в manifest попадает только их sha256: секреты из вывода команд не должны
попадать в отчёт о готовности.

Запуск::

    python tools/checks/release_evidence.py \\
        --profile dev \\
        --scope "unit:tests/unit/entrypoints" \\
        --command "http-contract-smoke:python tools/checks/http_contract_smoke.py" \\
        --artifact coverage.xml \\
        --blocker "skb-stand:нет доступа к стенду СКБ" \\
        --out artifacts/release/evidence.json

Код возврата: 0 — manifest собран (READY_RC или BLOCKED зафиксированы в
самом manifest'е), 2 — ошибка конфигурации/окружения.

Режим ``--assert-ready <manifest>`` превращает вердикт в гейт: 0 —
``READY_RC``; 1 — ``BLOCKED`` (вердикт отсутствует — тоже блокер); 2 —
manifest не читается.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

#: Куда по умолчанию пишется manifest.
DEFAULT_OUT = Path("artifacts/release/evidence.json")
#: Сколько байт лога команды сохранять в manifest (только sha256 и размер).
MAX_LOG_TAIL = 200_000

VERDICT_READY = "READY_RC"
VERDICT_BLOCKED = "BLOCKED"

#: Единственный вид подтверждённого digest'а образа: sha256 + 64 hex-символа.
_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")


@dataclass(frozen=True, slots=True)
class CommandResult:
    """Результат одной выполненной проверки.

    Attributes:
        label: Имя проверки.
        command: Выполненная команда.
        exit_code: Код возврата.
        duration_s: Длительность, секунды.
        log_path: Путь к файлу лога (если логирование включено).
        log_sha256: Контрольная сумма лога.
        note: Дополнение к результату (для проверок, выполненных другим
            шагом CI, — исходный outcome шага, например
            ``skipped: cosign unavailable``).
    """

    label: str
    command: str
    exit_code: int
    duration_s: float
    log_path: str | None = None
    log_sha256: str | None = None
    note: str = ""


@dataclass(frozen=True, slots=True)
class ArtifactResult:
    """Артефакт проверки.

    Attributes:
        path: Путь к файлу.
        sha256: Контрольная сумма.
        bytes: Размер, байт.
    """

    path: str
    sha256: str
    bytes: int


@dataclass
class EvidenceManifest:
    """Машинно-читаемый manifest о готовности.

    Attributes:
        schema_version: Версия схемы manifest'а.
        generated_at: Время формирования (UTC, ISO 8601).
        sha: Полный SHA коммита.
        sha_short: Короткий SHA.
        dirty: True — в рабочем дереве есть незакоммиченные правки.
        dirty_files: Количество изменённых файлов.
        image_digest: Digest образа либо ``n/a``.
        attestation: Свидетельство (attestation) образа: путь/URI, sha256
            и размер (пусто — образ не подписан как attestation).
        attestations: Контракт подписи — список защищённых артефактов
            (путь + тип предиката).
        profile: Профиль развёртывания.
        python_version: Версия интерпретатора.
        platform: Платформа.
        test_scope: Что проверялось.
        commands: Результаты выполненных проверок.
        artifacts: Артефакты с контрольными суммами.
        dependency_audit: Фактический исход аудита зависимостей.
        not_run_suites: Наборы тестов, которые НЕ были выполнены
            (исключённые наборы + группы с статусом не ``passed``).
        external_blockers: Внешние блокеры.
        verdict: ``READY_RC`` либо ``BLOCKED``.
        verdict_reasons: Почему такой вердикт.
    """

    schema_version: int = 4
    generated_at: str = ""
    sha: str = ""
    sha_short: str = ""
    dirty: bool = False
    dirty_files: int = 0
    image_digest: str = "n/a"
    attestation: dict[str, str] = field(default_factory=dict)
    attestations: list[dict[str, str]] = field(default_factory=list)
    profile: str = "n/a"
    python_version: str = ""
    platform: str = ""
    test_scope: list[str] = field(default_factory=list)
    commands: list[CommandResult] = field(default_factory=list)
    recorded: list[CommandResult] = field(default_factory=list)
    artifacts: list[ArtifactResult] = field(default_factory=list)
    dependency_audit: dict[str, object] = field(default_factory=dict)
    not_run_suites: list[dict[str, str]] = field(default_factory=list)
    external_blockers: list[dict[str, str]] = field(default_factory=list)
    verdict: str = VERDICT_BLOCKED
    verdict_reasons: list[str] = field(default_factory=list)


def _run_git(args: list[str], cwd: Path) -> str | None:
    """Выполнить git-команду и вернуть stdout.

    Args:
        args: Аргументы git.
        cwd: Рабочий каталог.

    Returns:
        stdout без хвостовых пробелов либо ``None`` при ошибке.
    """
    cmd = ["git", *args]
    try:
        proc = subprocess.run(  # noqa: S603 — фиксированная команда git
            cmd, capture_output=True, text=True, check=False, cwd=cwd, timeout=30
        )
    except OSError, subprocess.SubprocessError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _sha256_file(path: Path) -> tuple[str, int] | None:
    """Посчитать sha256 и размер файла.

    Args:
        path: Путь к файлу.

    Returns:
        Кортеж ``(sha256, размер)`` либо ``None``, если файла нет.
    """
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _resolve_image_digest(explicit: str | None, image: str | None) -> str:
    """Определить digest образа.

    Порядок источников:

    1. явно переданный digest;
    2. переменная окружения ``IMAGE_DIGEST`` (CI прокидывает digest из
       image-workflow);
    3. локальный образ (``docker image inspect``);
    4. registry без локального образа (``docker buildx imagetools inspect``) —
       это то, что нужно в release-джобе: образ уже отправлен в ghcr.io,
       но локально его нет.

    Args:
        explicit: Явно переданный digest.
        image: Имя образа (например ``ghcr.io/owner/repo:tag``).

    Returns:
        Digest вида ``sha256:<64 hex>`` либо ``"n/a"``.
    """
    if explicit:
        return _confirmed_digest(explicit)
    env_digest = os.environ.get("IMAGE_DIGEST")
    if env_digest:
        return _confirmed_digest(env_digest)
    if not image:
        return "n/a"
    resolved = _run_docker(
        ["docker", "image", "inspect", image, "--format", "{{index .RepoDigests 0}}"]
    )
    if not resolved:
        resolved = _run_docker(
            [
                "docker",
                "buildx",
                "imagetools",
                "inspect",
                image,
                "--format",
                "{{.Manifest.Digest}}",
            ]
        )
    return _confirmed_digest(resolved)


def _confirmed_digest(value: str) -> str:
    """Нормализовать и проверить digest образа.

    ``docker image inspect`` возвращает ссылку ``repo@sha256:…``, а не голый
    digest: в manifest попадает именно digest, иначе сверка с attestation
    принимала корректное свидетельство за свидетельство «другого образа».
    Всё, что не сводится к ``sha256:<64 hex>``, — не подтверждённый digest:
    раньше проверка вердикта смотрела лишь на ``""``/``"n/a"``, и явное
    значение вроде ``garbage`` проходило как подтверждённое.

    Args:
        value: Явный digest либо ссылка ``repo@sha256:…``.

    Returns:
        Digest либо ``"n/a"``.
    """
    digest = _digest_from_ref(value) or value.strip()
    return digest if _DIGEST_RE.fullmatch(digest) else "n/a"


def _run_docker(cmd: list[str]) -> str:
    """Выполнить команду docker и вернуть stdout (пустая строка при ошибке).

    Args:
        cmd: Команда.

    Returns:
        stdout без хвостовых пробелов либо ``""``.
    """
    try:
        proc = subprocess.run(  # noqa: S603 — фиксированная команда docker
            cmd, capture_output=True, text=True, check=False, timeout=60
        )
    except OSError, subprocess.SubprocessError:
        return ""
    if proc.returncode != 0:
        return ""
    return proc.stdout.strip()


def _outcome_to_exit_code(outcome: str) -> int | None:
    """Перевести outcome шага CI в код возврата.

    Args:
        outcome: ``success`` / ``failure`` / ``skipped`` / ``cancelled`` либо
            числовой код. Значение с префиксом ``skipped`` (например
            ``skipped: cosign unavailable``) трактуется как пропуск: шаг не
            выполнялся, но и не провалился — исход сохраняется в ``note``.

    Returns:
        Код возврата (0 для success) либо ``None`` для пропущенного шага.
    """
    value = outcome.strip().lower()
    if value in ("success", "0"):
        return 0
    if value in ("skipped", "cancelled", "") or value.startswith("skipped"):
        return None
    if value in ("failure", "failed", "error"):
        return 1
    try:
        return int(value)
    except ValueError:
        return 1


def _parse_record(raw: str) -> tuple[str, str]:
    """Разобрать ``метка=результат`` — деление по ПОСЛЕДНЕМУ ``=``.

    Метки проверок содержат двоеточие сами (``dist:uv build``), поэтому
    разделителем служит ``=``, а разбирается он с конца: метка может
    содержать ``=``? Нет — но результат может содержать что угодно.

    Args:
        raw: Исходная строка.

    Returns:
        Кортеж ``(метка, результат)``.

    Raises:
        ValueError: Разделитель не найден.
    """
    name, sep, value = raw.rpartition("=")
    if not sep or not name.strip() or not value.strip():
        raise ValueError(
            f"неверный формат зафиксированной проверки: {raw!r} "
            "(ожидается 'метка=результат')"
        )
    return name.strip(), value.strip()


def _parse_pair(raw: str, separator: str, what: str) -> tuple[str, str]:
    """Разобрать аргумент вида ``имя:значение``.

    Args:
        raw: Исходная строка.
        separator: Разделитель.
        what: Что разбираем (для сообщения об ошибке).

    Returns:
        Кортеж ``(имя, значение)``.

    Raises:
        ValueError: Разделитель не найден.
    """
    name, _, value = raw.partition(separator)
    if not name or not value:
        raise ValueError(
            f"неверный формат {what}: {raw!r} (ожидается 'имя{separator}значение')"
        )
    return name.strip(), value.strip()


def _normalize_command(command: str) -> str:
    """Подставить интерпретатор текущего процесса вместо абстрактного ``python``.

    Код проекта форматируется ruff под ``target-version = py314`` и местами
    использует синтаксис PEP 758 (``except A, B:``) — такой файл не
    парсится системным Python 3.12. Если команда проверки начинается с
    ``python``/``python3``, она выполняется тем же интерпретатором, что и
    сам инструмент → поведение воспроизводимо и не зависит от PATH.

    Args:
        command: Команда как задана оператором.

    Returns:
        Команда с подставленным интерпретатором (при необходимости).
    """
    stripped = command.lstrip()
    for prefix in ("python ", "python3 "):
        # Префикс отрезается целиком: раньше срез шёл по длине ``python``
        # (6 символов), и для ``python3`` остаток начинался с «3».
        if stripped.startswith(prefix):
            return f"{sys.executable} {stripped[len(prefix) :].lstrip()}"
    return command


def _run_command(
    label: str, command: str, log_dir: Path | None, cwd: Path
) -> CommandResult:
    """Выполнить проверку и записать её лог.

    Args:
        label: Имя проверки.
        command: Команда для выполнения.
        log_dir: Каталог для логов (``None`` — без логирования).
        cwd: Рабочий каталог.

    Returns:
        Результат выполнения.
    """
    started = time.monotonic()
    try:
        proc = subprocess.run(  # noqa: S602 — команда задана оператором запуска
            command,
            shell=True,
            capture_output=True,
            text=True,
            check=False,
            cwd=cwd,
            timeout=3600,
        )
        exit_code = proc.returncode
        output = f"{proc.stdout}\n{proc.stderr}"
    except subprocess.TimeoutExpired:
        exit_code = 124
        output = "таймаут выполнения команды (3600 с)"
    duration = round(time.monotonic() - started, 3)

    log_path: str | None = None
    log_sha: str | None = None
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / f"{label}.log"
        path.write_text(output[-MAX_LOG_TAIL:], encoding="utf-8")
        computed = _sha256_file(path)
        if computed is not None:
            log_path = str(path)
            log_sha = computed[0]
    return CommandResult(
        label=label,
        command=command,
        exit_code=exit_code,
        duration_s=duration,
        log_path=log_path,
        log_sha256=log_sha,
    )


def _digest_from_ref(ref: str) -> str:
    """Извлечь digest образа из ссылки вида ``repo@sha256:…``.

    Args:
        ref: Ссылка или путь.

    Returns:
        Digest (``sha256:…``) либо пустая строка, если digest'а в ссылке нет.
    """
    if "@" not in ref:
        return ""
    tail = ref.rsplit("@", 1)[-1]
    if tail.startswith("sha256:") and len(tail) > len("sha256:"):
        return tail
    return ""


def _describe_attestation(attestation: str | None) -> dict[str, str]:
    """Описать attestation образа (путь к предикату или URI).

    Args:
        attestation: Путь к файлу-предикату или URI attestation'а.

    Returns:
        Словарь ``{"ref": ..., "sha256": ..., "bytes": ...}`` (пустой —
        attestation не предъявлен).
    """
    if not attestation or attestation.strip().lower() in ("n/a", "none", "null"):
        return {}
    ref = attestation
    candidate = Path(attestation)
    if candidate.is_file():
        computed = _sha256_file(candidate)
        if computed is None:
            return {"ref": ref, "error": "нечитаемый файл attestation"}
        return {"ref": ref, "sha256": computed[0], "bytes": str(computed[1])}
    return {"ref": ref}


def _as_int(value: object) -> int | None:
    """Привести значение к ``int`` (или ``None``, если это невозможно).

    Args:
        value: Значение из внешнего JSON.

    Returns:
        Целое число либо ``None``.
    """
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    try:
        return int(str(value))
    except TypeError, ValueError:
        return None


def _load_audit_status(path: Path) -> dict[str, object] | None:
    """Прочитать классификацию аудита зависимостей.

    Args:
        path: Путь к status-файлу ``tools/checks/pip_audit_gate.py``.

    Returns:
        Словарь с полями классификации либо ``None``, если файл отсутствует
        или нечитаем (сканирование не состоялось).
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    return {
        "status": str(data.get("status", "")),
        "vulnerabilities": _as_int(data.get("vulnerabilities")),
        "vulnerabilities_found": _as_int(data.get("vulnerabilities_found")),
        "packages": _as_int(data.get("packages")),
        "packages_affected": _as_int(data.get("packages_affected")),
        "scanner_exit_code": _as_int(data.get("scanner_exit_code")),
        "report": str(data.get("report", "")),
        "detail": str(data.get("detail", "")),
    }


def _load_suite_status(path: Path) -> list[dict[str, str]]:
    """Собрать список наборов, которые НЕ были выполнены.

    Источник — машинно-читаемый отчёт раннера
    ``tools/run_coverage_grouped.sh`` (``artifacts/release/coverage-groups.json``):
    ``excluded`` (наборы, исключённые из прогона) + все группы, чей
    ``status`` отличается от ``passed``.

    Отсутствующий или битый файл — не «всё выполнено»: фиксируется одна
    запись со статусом ``unknown``, чтобы отсутствие данных не читалось
    как успех.

    Args:
        path: Путь к отчёту раннера.

    Returns:
        Список записей ``{"suite", "status", "reason"}``.
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return [
            {
                "suite": "n/a",
                "status": "unknown",
                "reason": f"отчёт о выполненных наборах отсутствует: {path}",
            }
        ]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return [
            {
                "suite": "n/a",
                "status": "unknown",
                "reason": f"отчёт о выполненных наборах нечитаем (битый JSON): {path}",
            }
        ]
    if not isinstance(data, dict):
        return [
            {
                "suite": "n/a",
                "status": "unknown",
                "reason": f"отчёт о выполненных наборах имеет неверный формат: {path}",
            }
        ]

    entries: list[dict[str, str]] = []
    for item in data.get("excluded") or []:
        if not isinstance(item, dict):
            continue
        entries.append(
            {
                "suite": str(item.get("path", "n/a")),
                "status": str(item.get("status", "not_run")),
                "reason": str(item.get("reason", "")),
            }
        )
    for group in data.get("groups") or []:
        if not isinstance(group, dict):
            continue
        status = str(group.get("status", ""))
        if status == "passed":
            continue
        code = group.get("exit_code")
        reason = f"группа {group.get('name', 'n/a')}: {status or 'unknown'}"
        if code is not None:
            reason = f"{reason} (exit_code={code})"
        entries.append(
            {
                "suite": str(group.get("path", "n/a")),
                "status": status or "unknown",
                "reason": reason,
            }
        )
    return entries


def collect_manifest(
    *,
    root: Path,
    profile: str,
    scopes: list[str],
    commands: list[tuple[str, str]],
    artifacts: list[str],
    blockers: list[tuple[str, str]],
    image: str | None,
    image_digest: str | None,
    log_dir: Path | None,
    run_commands: bool = True,
    recorded: list[tuple[str, str]] | None = None,
    attestation: str | None = None,
    audit_status: str | None = None,
    attested: list[tuple[str, str]] | None = None,
    suite_status: str | None = None,
    require_full_suite: bool = False,
) -> EvidenceManifest:
    """Собрать manifest о готовности.

    Args:
        root: Корень репозитория.
        profile: Профиль развёртывания.
        scopes: Что проверялось (свободные формулировки).
        commands: Пары ``(имя, команда)``.
        artifacts: Пути к артефактам.
        blockers: Пары ``(имя, причина)``.
        image: Имя образа для определения digest.
        image_digest: Явно заданный digest.
        log_dir: Каталог для логов команд.
        run_commands: Выполнять команды (False — только зафиксировать,
            что проверки не выполнялись).
        recorded: Результаты проверок, выполненных другим шагом CI.
        attestation: Attestation образа (путь к файлу-предикату или URI).
            Путь → в manifest попадает sha256 и размер; URI → сам URI.
        audit_status: Путь к status-файлу аудита зависимостей
            (``tools/checks/pip_audit_gate.py``). Если задан, вердикт
            ``READY_RC`` возможен только при статусе ``CLEAN``.
        attested: Пары ``(артефакт, тип предиката)`` — контракт подписи:
            какие артефакты защищены attestation'ом.
        suite_status: Путь к отчёту раннера о выполненных наборах
            (``artifacts/release/coverage-groups.json``). Наборы, которые
            не выполнялись, попадают в ``not_run_suites``.
        require_full_suite: Требовать, чтобы ВСЕ наборы были выполнены.
            По умолчанию выключено: наборы, исключённые по решению проекта
            (``config/test_suites.yml``), видимы в манифесте, но не делают
            вердикт ``READY_RC`` недостижимым.

    Returns:
        Готовый manifest.
    """
    manifest = EvidenceManifest()
    manifest.generated_at = datetime.now(UTC).isoformat()
    manifest.profile = profile
    manifest.python_version = sys.version.split()[0]
    manifest.platform = sys.platform

    sha = _run_git(["rev-parse", "HEAD"], root)
    manifest.sha = sha or "n/a"
    manifest.sha_short = sha[:12] if sha else "n/a"
    status = _run_git(["status", "--porcelain"], root)
    if status is not None:
        changed = [line for line in status.splitlines() if line.strip()]
        manifest.dirty_files = len(changed)
        manifest.dirty = bool(changed)

    manifest.image_digest = _resolve_image_digest(image_digest, image)
    manifest.attestation = _describe_attestation(attestation)
    manifest.attestations = [
        {"artifact": artifact, "type": predicate_type}
        for artifact, predicate_type in (attested or [])
    ]
    manifest.test_scope = list(scopes)

    for path in artifacts:
        computed = _sha256_file(Path(path))
        if computed is None:
            continue
        manifest.artifacts.append(
            ArtifactResult(path=path, sha256=computed[0], bytes=computed[1])
        )

    manifest.external_blockers = [
        {"name": name, "reason": reason} for name, reason in blockers
    ]

    # Аудит зависимостей: фиксируем ФАКТИЧЕСКИЙ исход сканирования, а не
    # результат обёртки (аудит 2026-11-25: `|| true` в workflow'е делал
    # outcome шага всегда «success» — отчёт получал результат обёртки).
    if audit_status:
        audit = _load_audit_status(Path(audit_status))
        if audit is None:
            manifest.dependency_audit = {
                "status": "ERROR",
                "detail": (
                    "status-файл аудита отсутствует или нечитаем: "
                    f"{audit_status} — сканирование не состоялось"
                ),
            }
        else:
            manifest.dependency_audit = audit

    # Наборы тестов, которые НЕ выполнялись: видимы в манифесте всегда.
    # failed и unknown блокируют и без --require-full-suite; not_run и
    # skipped — только при явном требовании.
    if suite_status:
        manifest.not_run_suites = _load_suite_status(Path(suite_status))

    # Проверки, выполненные ДРУГИМ шагом (например, самим workflow'ом):
    # их результат известен, повторно запускать их не нужно.
    for label, outcome in recorded or []:
        code = _outcome_to_exit_code(outcome)
        manifest.recorded.append(
            CommandResult(
                label=label,
                command="(выполнено другим шагом CI)",
                exit_code=code if code is not None else -1,
                duration_s=0.0,
                note=outcome,
            )
        )

    if run_commands:
        for label, command in commands:
            manifest.commands.append(
                _run_command(label, _normalize_command(command), log_dir, root)
            )

    reasons: list[str] = []
    failed = [cmd for cmd in manifest.commands if cmd.exit_code != 0]
    if failed:
        reasons.append(
            "проверки завершились с ненулевым кодом: "
            + ", ".join(f"{cmd.label}={cmd.exit_code}" for cmd in failed)
        )
    recorded_failed = [cmd for cmd in manifest.recorded if cmd.exit_code not in (0, -1)]
    for cmd in recorded_failed:
        reasons.append(
            f"зафиксированная проверка неуспешна: {cmd.label}={cmd.exit_code}"
        )
    if not manifest.commands and not manifest.recorded:
        reasons.append("ни одна проверка не выполнена — доказательств нет")
    if audit_status:
        audit_state = str(manifest.dependency_audit.get("status", "")) or "UNKNOWN"
        if audit_state != "CLEAN":
            detail = str(manifest.dependency_audit.get("detail", ""))
            reasons.append(
                f"аудит зависимостей не пройден: {audit_state}"
                + (f" ({detail})" if detail else "")
            )
    if require_full_suite:
        if not suite_status:
            reasons.append(
                "требуется полный прогон наборов, но статус наборов не "
                "предоставлен (--suite-status)"
            )
        elif manifest.not_run_suites:
            reasons.append(
                "наборы тестов выполнены не полностью: "
                + ", ".join(
                    f"{entry['suite']}={entry['status']}"
                    for entry in manifest.not_run_suites
                )
            )
    else:
        # Упавшая группа — это провал РЕАЛЬНО выполненной проверки, а не
        # конфигурация прогона: такие наборы блокируют вердикт всегда.
        # Исключённые по решению проекта наборы (config/test_suites.yml)
        # остаются видимыми, но не блокируют — иначе READY_RC был бы
        # недостижим ни при каком состоянии кода.
        failed_groups = [
            entry for entry in manifest.not_run_suites if entry["status"] == "failed"
        ]
        if failed_groups:
            reasons.append(
                "наборы тестов провалились: "
                + ", ".join(entry["suite"] for entry in failed_groups)
            )
        # Статус unknown — отчёта нет или он нечитаем: отсутствие
        # доказательства выполнявшихся наборов не читается как «проведены».
        unknown_suites = [
            entry for entry in manifest.not_run_suites if entry["status"] == "unknown"
        ]
        if unknown_suites:
            reasons.append(
                "статус наборов тестов неизвестен: "
                + "; ".join(entry["reason"] for entry in unknown_suites)
            )
    if not manifest.test_scope:
        reasons.append(
            "не указан test_scope — неясно, что именно проверено, "
            "зелёный вердикт без объёма проверок читается как «всё хорошо»"
        )
    if manifest.dirty:
        reasons.append(
            f"рабочее дерево не чистое ({manifest.dirty_files} файлов) — "
            "артефакт невоспроизводим по SHA"
        )
    if manifest.external_blockers:
        reasons.append(
            "внешние блокеры: "
            + ", ".join(block["name"] for block in manifest.external_blockers)
        )
    if manifest.image_digest in ("", "n/a"):
        reasons.append(
            "digest образа не подтверждён — вердикт без привязки к "
            "конкретному образу невалиден"
        )
    elif not manifest.attestation:
        reasons.append(
            "образ не подписан как attestation (cosign attest / GitHub "
            "artifact attestations) — подтверждать релиз нечем"
        )
    else:
        # Свидетельство должно относиться к ТОМУ ЖЕ образу: ref вида
        # «repo@sha256:…» — сверяем digest; иначе можно было бы приложить
        # свидетельство чужого образа и получить зелёный вердикт.
        attested_digest = _digest_from_ref(manifest.attestation.get("ref", ""))
        if attested_digest and attested_digest != manifest.image_digest:
            reasons.append(
                "attestation относится к другому образу: "
                f"{attested_digest} != {manifest.image_digest}"
            )
    manifest.verdict_reasons = reasons
    manifest.verdict = VERDICT_READY if not reasons else VERDICT_BLOCKED
    return manifest


def assert_ready(path: Path) -> int:
    """Заблокировать релиз, если вердикт manifest'а не ``READY_RC``.

    Вердикт должен решать исход релиза, а не быть справкой: до этого
    блокировали только отдельные шаги-гейты, и job мог остаться зелёным при
    ``BLOCKED`` в подписанном manifest'е.

    Args:
        path: Путь к manifest'у.

    Returns:
        0 — ``READY_RC``; 1 — ``BLOCKED`` либо вердикт отсутствует;
        2 — manifest не читается.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"ОШИБКА: manifest не читается ({exc}): {path}", file=sys.stderr)
        return 2
    if not isinstance(data, dict):
        print(f"ОШИБКА: manifest имеет неверный формат: {path}", file=sys.stderr)
        return 2
    verdict = str(data.get("verdict", ""))
    if verdict == VERDICT_READY:
        print(f"Вердикт релизного свидетельства: {verdict}")
        return 0
    print(
        f"::error::вердикт релизного свидетельства — "
        f"{verdict or 'отсутствует'}: релиз заблокирован",
        file=sys.stderr,
    )
    reasons = data.get("verdict_reasons") or []
    if isinstance(reasons, list):
        for reason in reasons:
            print(f"  - {reason}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: Аргументы командной строки (по умолчанию ``sys.argv[1:]``).

    Returns:
        0 — manifest собран; 2 — ошибка конфигурации. Для ``--assert-ready``:
        0 — ``READY_RC``; 1 — ``BLOCKED``; 2 — manifest не читается.
    """
    parser = argparse.ArgumentParser(
        description="Машинно-читаемый manifest о готовности к релизу"
    )
    parser.add_argument("--root", default=".", help="Корень репозитория")
    parser.add_argument(
        "--assert-ready",
        default=None,
        metavar="MANIFEST",
        help=(
            "Гейт: прочитать готовый manifest и завершиться нулём только при "
            "вердикте READY_RC (1 — BLOCKED, 2 — manifest не читается)"
        ),
    )
    parser.add_argument(
        "--profile",
        default=os.environ.get("DEPLOYMENT_PROFILE", "n/a"),
        help="Профиль развёртывания (по умолчанию env DEPLOYMENT_PROFILE)",
    )
    parser.add_argument(
        "--scope",
        action="append",
        default=[],
        help=(
            "Что проверялось (можно указать несколько раз). Обязателен: "
            "без объёма проверок вердикт нечитаем"
        ),
    )
    parser.add_argument(
        "--command",
        action="append",
        default=[],
        metavar="ИМЯ:КОМАНДА",
        help="Проверка к выполнению (метка:команда); можно указать несколько раз",
    )
    parser.add_argument(
        "--artifact",
        action="append",
        default=[],
        help="Артефакт для фиксации (путь к файлу)",
    )
    parser.add_argument(
        "--record",
        action="append",
        default=[],
        metavar="МЕТКА=РЕЗУЛЬТАТ",
        help=(
            "Зафиксировать проверку, выполненную ДРУГИМ шагом CI "
            "(метка=результат, где результат — success/failure/skipped или "
            "код возврата). Команда не перезапускается, её исход берётся "
            "из отчёта CI."
        ),
    )
    parser.add_argument(
        "--blocker",
        action="append",
        default=[],
        metavar="ИМЯ:ПРИЧИНА",
        help="Внешний блокер (имя:причина)",
    )
    parser.add_argument("--image", default=None, help="Имя образа для digest")
    parser.add_argument("--image-digest", default=None, help="Явный digest образа")
    parser.add_argument(
        "--attestation",
        default=None,
        help=(
            "Attestation образа (cosign attest / GitHub artifact attestations): "
            "путь к файлу-предикату или URI. Без него образ не считается "
            "подписанным свидетельством"
        ),
    )
    parser.add_argument(
        "--audit-status",
        default=None,
        help=(
            "Status-файл аудита зависимостей "
            "(tools/checks/pip_audit_gate.py → --status-out). При статусе, "
            "отличном от CLEAN, вердикт — BLOCKED с указанием причины"
        ),
    )
    parser.add_argument(
        "--attested",
        action="append",
        default=[],
        metavar="АРТЕФАКТ:ТИП",
        help=(
            "Контракт подписи: артефакт, защищённый attestation'ом, и тип "
            "предиката (например 'dist/sbom/sbom.cdx.json:cyclonedx'); "
            "можно указать несколько раз"
        ),
    )
    parser.add_argument(
        "--suite-status",
        default=None,
        help=(
            "Отчёт раннера о выполненных наборах "
            "(tools/run_coverage_grouped.sh → artifacts/release/"
            "coverage-groups.json). Наборы, которые не выполнялись, "
            "попадают в not_run_suites"
        ),
    )
    parser.add_argument(
        "--require-full-suite",
        action="store_true",
        help=(
            "Требовать, чтобы все наборы тестов были выполнены: любой "
            "невыполненный набор блокирует вердикт. По умолчанию выключено "
            "(наборы, исключённые по решению проекта, видимы, но не блокируют)"
        ),
    )
    parser.add_argument(
        "--out",
        default=str(DEFAULT_OUT),
        help=f"Путь к manifest'у (по умолчанию {DEFAULT_OUT})",
    )
    parser.add_argument(
        "--no-run",
        action="store_true",
        help="Не выполнять команды — только зафиксировать их состав",
    )
    parser.add_argument(
        "--no-logs",
        action="store_true",
        help="Не сохранять логи команд (в manifest попадут только коды)",
    )
    args = parser.parse_args(argv)

    if args.assert_ready:
        return assert_ready(Path(args.assert_ready))

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"ОШИБКА: корня репозитория нет: {root}", file=sys.stderr)
        return 2

    try:
        commands = [_parse_pair(raw, ":", "проверки") for raw in args.command]
        blockers = [_parse_pair(raw, ":", "блокера") for raw in args.blocker]
        recorded = [_parse_record(raw) for raw in args.record]
        attested = [_parse_pair(raw, ":", "артефакта подписи") for raw in args.attested]
    except ValueError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 2

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = root / out_path
    log_dir = None if args.no_logs else out_path.parent / "logs"

    manifest = collect_manifest(
        root=root,
        profile=args.profile,
        scopes=list(args.scope),
        commands=commands,
        artifacts=list(args.artifact),
        blockers=blockers,
        image=args.image,
        image_digest=args.image_digest,
        log_dir=log_dir,
        run_commands=not args.no_run,
        recorded=recorded,
        attestation=args.attestation,
        audit_status=args.audit_status,
        attested=attested,
        suite_status=args.suite_status,
        require_full_suite=args.require_full_suite,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Manifest: {out_path}")
    print(
        f"  sha:            {manifest.sha}{' (грязное дерево)' if manifest.dirty else ''}"
    )
    print(f"  profile:        {manifest.profile}")
    print(f"  image_digest:   {manifest.image_digest}")
    print(f"  проверки:       {len(manifest.commands)}")
    print(f"  артефакты:      {len(manifest.artifacts)}")
    if manifest.dependency_audit:
        print(f"  аудит зависим.: {manifest.dependency_audit.get('status', 'n/a')}")
    print(f"  блокеры:        {len(manifest.external_blockers)}")
    if manifest.not_run_suites:
        print(f"  наборы не выполнены: {len(manifest.not_run_suites)}")
        for entry in manifest.not_run_suites:
            print(f"    - {entry['suite']} ({entry['status']}): {entry['reason']}")
    print(f"  вердикт:        {manifest.verdict}")
    for reason in manifest.verdict_reasons:
        print(f"    - {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
