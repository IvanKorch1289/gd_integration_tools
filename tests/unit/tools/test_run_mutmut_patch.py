"""Заплатки к установленному mutmut: применяются, идемпотентны, безопасны на чужой версии.

Заплатки строковые: если искомая строка изменится при обновлении mutmut,
правка молча перестанет применяться. Тесты держат сам механизм — на макете
venv, без установки mutmut.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "checks"))

import run_mutmut  # noqa: E402


def _fake_venv(root: Path, files: dict[str, str]) -> Path:
    """Построить макет venv с пакетом mutmut; вернуть путь к ``bin/python``."""
    python = root / "bin" / "python"
    package = (
        root
        / "lib"
        / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "site-packages"
        / "mutmut"
    )
    for relative, body in files.items():
        target = package / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return python


def _unpatched_sources() -> dict[str, str]:
    """Файлы «до»: каждая искомая строка внутри чужого кода."""
    files: dict[str, str] = {}
    for relative, old, _new, _label in run_mutmut._MUTMUT_PATCHES:
        files[relative] = files.get(relative, "") + f"before\n{old}after\n"
    return files


def _sources() -> dict[str, str]:
    """Содержимое файлов пакета после правок (через ту же функцию пути)."""
    return {
        relative: (run_mutmut._mutmut_package() / relative).read_text(encoding="utf-8")
        for relative in _unpatched_sources()
    }


def test_patches_replace_every_target_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Все заплатки применяются, повторное применение ничего не меняет."""
    monkeypatch.setattr(
        sys, "executable", str(_fake_venv(tmp_path, _unpatched_sources()))
    )

    run_mutmut._patch_mutmut()
    patched = _sources()
    run_mutmut._patch_mutmut()

    assert _sources() == patched, "повторное применение изменило файлы"
    for relative, old, new, _label in run_mutmut._MUTMUT_PATCHES:
        assert old not in patched[relative], relative
        assert f"before\n{new}after\n" in patched[relative], relative


def test_unknown_mutmut_version_is_left_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Нет искомых строк (другая версия mutmut) — файлы не меняются."""
    sources = {"__main__.py": "something else\n", "utils/format_utils.py": "x = 1\n"}
    monkeypatch.setattr(sys, "executable", str(_fake_venv(tmp_path, sources)))

    run_mutmut._patch_mutmut()

    assert _sources() == sources


def test_patch_leaves_other_hardlinks_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Файл venv — жёсткая ссылка на кэш uv: правится только эта ссылка.

    Запись «на месте» меняла бы общий inode: заплатка попадала бы в кэш и во
    все остальные окружения, включая созданные позже.
    """
    sources = _unpatched_sources()
    monkeypatch.setattr(sys, "executable", str(_fake_venv(tmp_path, sources)))
    twins: dict[str, Path] = {}
    for relative in sources:
        twin = tmp_path / "uv-cache" / relative
        twin.parent.mkdir(parents=True, exist_ok=True)
        os.link(run_mutmut._mutmut_package() / relative, twin)
        twins[relative] = twin

    run_mutmut._patch_mutmut()

    for relative, twin in twins.items():
        assert twin.read_text(encoding="utf-8") == sources[relative], relative
        assert twin.stat().st_nlink == 1, relative
