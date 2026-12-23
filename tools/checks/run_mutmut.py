#!/usr/bin/env python3
"""Wrapper для запуска mutmut в gd_integration_tools.

Проблемы, которые решает wrapper:
1. mutmut 3.x жёстко кодирует отбрасывание префикса ``src.`` из имён модулей
   (get_mutant_name) и падает с AssertionError при trampoline-hit для модулей,
   начинающихся с ``src.``. В проекте ``src`` — это реальное имя пакета.
2. mutmut копирует в ``mutants/`` только мутируемые файлы; ``mutants/src/``
   получается неполной копией, и импорты из ``mutants/`` ломаются.
3. _resolve_repo_root() находит ``mutants/pyproject.toml`` и считает repo root
   ``mutants/`` вместо проектного корня — config loader не находит YAML-профили.
4. mutmut 3.7.0 читает приватный атрибут pytest ``Function._nodeid``, удалённый
   в pytest 9: сборка тестов падает в teardown каждого теста.

Решение:
- Патчим установленный mutmut в venv (idempotent).
- Делаем ``mutants/src/`` полной копией ``src/`` (rsync).
- Выставляем ``GD_REPO_ROOT`` (поддержка добавлена в config_loader.py).
- Запускаем ``mutmut run`` с переданными аргументами.

Использование::

    uv run python tools/checks/run_mutmut.py [-- mutmut-args]
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

#: Заплатки к установленному mutmut: файл в пакете, искомая строка, замена,
#: метка. На чужой версии mutmut искомой строки нет — заплатка не применяется.
_MUTMUT_PATCHES: tuple[tuple[str, str, str, str], ...] = (
    (
        "__main__.py",
        # Убрать assert на src. в record_trampoline_hit.
        'assert not name.startswith("src."), "Failed trampoline hit. Module name '
        'starts with `src.`, which is invalid"',
        "pass  # src. assertion removed for gd_integration_tools (src is real package name)",
        "src. assertion",
    ),
    (
        "__main__.py",
        # pytest 9 убрал приватный атрибут Function._nodeid, а mutmut 3.7.0 читает
        # его в teardown каждого теста: сборка тестов падает с AttributeError, счёт
        # мутантов не собирается. Публичный nodeid — та же строка.
        'strip_prefix(item._nodeid, prefix="mutants/")',
        'strip_prefix(item.nodeid, prefix="mutants/")',
        "pytest 9: item.nodeid",
    ),
    (
        "utils/format_utils.py",
        # Не отбрасывать src. из module_name в get_mutant_name.
        '    module_name = strip_prefix(module_name, prefix="src.")\n',
        "    # gd_integration_tools: src. is the actual package name, not a directory prefix.\n"
        '    # module_name = strip_prefix(module_name, prefix="src.")\n',
        "src. strip",
    ),
)


def _mutmut_package() -> Path:
    """Каталог пакета ``mutmut`` в окружении текущего интерпретатора."""
    return (
        Path(sys.executable).parent.parent
        / "lib"
        / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "site-packages"
        / "mutmut"
    )


def _replace_file(target: Path, content: str) -> None:
    """Подменить файл новым inode, сохранив права доступа.

    Файлы venv — жёсткие ссылки на распакованный wheel в кэше uv. Запись «на
    месте» меняет общий inode: заплатка попадает в кэш и во все остальные
    окружения, включая созданные позже. Временный файл с ``os.replace``
    подменяет только эту ссылку.
    """
    mode = stat.S_IMODE(target.stat().st_mode)
    tmp = target.with_name(f"{target.name}.gd-patch-tmp")
    tmp.write_text(content, encoding="utf-8")
    os.chmod(tmp, mode)
    os.replace(tmp, target)


def _patch_mutmut() -> None:
    """Idempotent patch mutmut в venv: поддержка пакета ``src`` и pytest 9."""
    for relative, old, new, label in _MUTMUT_PATCHES:
        target = _mutmut_package() / relative
        if not target.exists():
            continue
        content = target.read_text(encoding="utf-8")
        if old in content:
            _replace_file(target, content.replace(old, new))
            print(f"[run_mutmut] Patched mutmut/{relative} ({label})")


def _sync_mutants_assets() -> None:
    """Синхронизировать вспомогательные каталоги с ``mutants/``.

    Без этого в рабочей копии мутантов:

    * остаются **удалённые** тесты (например, ``test_cache_namespace.py``
      после его удаления) → сборка падает с ``ModuleNotFoundError``;
    * отсутствуют манифесты Helm/профили конфигурации → падают тесты,
      читающие ``deploy/`` и ``config_profiles/`` (например,
      ``test_adr0412_deploy_manifests``).

    Синхронизируются: ``tests/``, ``deploy/``, ``config/``, ``config_profiles/``,
    ``docs/`` (тесты читают документацию, например SETTINGS_GUIDE),
    ``extensions/``, ``routes/`` и ``ops/`` (тесты сканируют потребителей
    констант и читают Dockerfile/compose).
    """
    repo_root = Path(__file__).resolve().parents[2]
    for name in (
        "tests",
        "deploy",
        "config",
        "config_profiles",
        "docs",
        "extensions",
        "routes",
        "ops",
    ):
        source = repo_root / name
        if not source.exists():
            continue
        target = repo_root / "mutants" / name
        target.mkdir(parents=True, exist_ok=True)
        subprocess.run(  # noqa: S603  # dev-tool: rsync — фиксированные локальные пути
            # --exclude='*.meta' обязателен: mutmut хранит результаты
            # мутаций в mutants/<path>.meta, а --delete удаляет всё, чего
            # нет в источнике. Без исключения каждый запуск гейта стирал
            # кэш и прогон начинался с нуля (часы вместо минут).
            ["rsync", "-a", "--delete", "--exclude=*.meta", f"{source}/", f"{target}/"],  # noqa: S607  # dev-tool: rsync — PATH binary
            check=True,
        )
        print(f"[run_mutmut] Synced mutants/{name}/ from {name}/")
    # Отдельные файлы, которые читают тесты (``.env.example`` и т.п.).
    for filename in (".env.example",):
        source = repo_root / filename
        if not source.exists():
            continue
        shutil.copy2(source, repo_root / "mutants" / filename)
        print(f"[run_mutmut] Copied {filename} → mutants/")


def _sync_mutants_src() -> None:
    """Синхронизировать ``mutants/src/`` с полным деревом ``src/``."""
    repo_root = Path(__file__).resolve().parents[2]
    mutants_src = repo_root / "mutants" / "src"
    src_dir = repo_root / "src"
    if not src_dir.exists():
        raise RuntimeError(f"Source dir not found: {src_dir}")
    mutants_src.mkdir(parents=True, exist_ok=True)
    # rsync с сохранением прав и удалением лишнего.
    # --exclude='*.meta' защищает кэш результатов мутаций
    # (mutants/<path>.meta) от --delete — иначе каждый запуск был бы
    # полным прогоном с нуля.
    subprocess.run(  # noqa: S603  # dev-tool wrapper: фиксированная команда
        [  # noqa: S607  # dev-tool: rsync — PATH binary
            "rsync",
            "-a",
            "--delete",
            "--exclude=*.meta",
            f"{src_dir}/",
            f"{mutants_src}/",
        ],
        check=True,
    )
    print("[run_mutmut] Synced mutants/src/ from src/")


def main() -> int:
    """Синхронизировать рабочую копию мутантов и запустить ``mutmut run``.

    Returns:
        Exit-код процесса mutmut.

    """
    _patch_mutmut()
    _sync_mutants_src()
    _sync_mutants_assets()

    repo_root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env["GD_REPO_ROOT"] = str(repo_root)

    mutmut_args = [sys.executable, "-m", "mutmut", "run"] + sys.argv[1:]
    print(f"[run_mutmut] Executing: {' '.join(mutmut_args)}")
    return subprocess.run(  # noqa: S603  # dev-tool wrapper: args от пользователя CLI
        mutmut_args, cwd=repo_root, env=env
    ).returncode


if __name__ == "__main__":
    sys.exit(main())
