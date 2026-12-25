"""Характеризационные тесты раскрытия директив ``extends`` и ``include``.

Вызывают :func:`_resolve_include_extends` напрямую и закрепляют слияние
родителя с ребёнком, конкатенацию ``steps``, рекурсию и тексты ошибок.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from src.backend.dsl.yaml_loader.resolve import (
    _is_route_composition_include_enabled,
    _resolve_include_extends,
)


def _write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _load(root: Path, name: str, text: str) -> dict[str, Any]:
    """Раскрыть спек ``text``, записанный в ``root/name``."""
    _write(root, name, text)
    return _resolve_include_extends(_parse(text), root)


def _parse(text: str) -> dict[str, Any]:
    import yaml

    data = yaml.safe_load(text)
    assert isinstance(data, dict)
    return data


def test_no_directives_returns_equal_copy(tmp_path: Path) -> None:
    data: dict[str, Any] = {"route_id": "r", "steps": [{"log": {"message": "m"}}]}
    result = _resolve_include_extends(data, tmp_path)
    assert result == data
    assert result is not data


def test_extends_merges_child_overrides_and_concatenates_steps(tmp_path: Path) -> None:
    _write(tmp_path, "base.yaml", "route_id: base\ntimeout: 10\nsteps:\n- id: 1\n")
    result = _load(
        tmp_path, "child.yaml", "extends: base.yaml\ntimeout: 20\nsteps:\n- id: 2\n"
    )
    assert result == {
        "route_id": "base",
        "timeout": 20,
        "steps": [{"id": 1}, {"id": 2}],
    }


def test_extends_without_steps_in_child_keeps_base_steps(tmp_path: Path) -> None:
    _write(tmp_path, "base.yaml", "steps:\n- id: 1\n")
    result = _load(tmp_path, "child.yaml", "extends: base.yaml\nroute_id: c\n")
    assert result == {"steps": [{"id": 1}], "route_id": "c"}


def test_extends_resolves_base_recursively(tmp_path: Path) -> None:
    _write(tmp_path, "a.yaml", "steps:\n- id: a\n")
    _write(tmp_path, "b.yaml", "extends: a.yaml\nsteps:\n- id: b\n")
    result = _load(tmp_path, "c.yaml", "extends: b.yaml\nsteps:\n- id: c\n")
    assert result == {"steps": [{"id": a} for a in "abc"]}


def test_extends_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Extended YAML file not found"):
        _load(tmp_path, "child.yaml", "extends: missing.yaml\n")


def test_extends_non_mapping(tmp_path: Path) -> None:
    _write(tmp_path, "base.yaml", "- just\n- a list\n")
    with pytest.raises(ValueError, match="Extended YAML must be a mapping, got: list"):
        _load(tmp_path, "child.yaml", "extends: base.yaml\n")


def test_extends_cycle(tmp_path: Path) -> None:
    _write(tmp_path, "a.yaml", "extends: b.yaml\n")
    _write(tmp_path, "b.yaml", "extends: a.yaml\n")
    with pytest.raises(RuntimeError, match="Cycle detected in extends: chain"):
        _resolve_include_extends(_parse("extends: a.yaml\n"), tmp_path)


def test_include_accepts_single_string(tmp_path: Path) -> None:
    _write(tmp_path, "inc.yaml", "steps:\n- id: inc\n")
    result = _load(tmp_path, "main.yaml", "route_id: m\ninclude: inc.yaml\n")
    assert result == {"route_id": "m", "steps": [{"id": "inc"}]}


def test_include_accepts_list_and_appends_after_own_steps(tmp_path: Path) -> None:
    _write(tmp_path, "x.yaml", "steps:\n- id: x\n")
    _write(tmp_path, "y.yaml", "steps:\n- id: y\n")
    result = _load(
        tmp_path, "main.yaml", "steps:\n- id: own\ninclude:\n- x.yaml\n- y.yaml\n"
    )
    assert result == {"steps": [{"id": "own"}, {"id": "x"}, {"id": "y"}]}


def test_include_rejects_non_string_non_list(tmp_path: Path) -> None:
    with pytest.raises(
        ValueError, match="include: must be a string or list of strings, got: int"
    ):
        _load(tmp_path, "main.yaml", "include: 5\n")


def test_include_non_mapping(tmp_path: Path) -> None:
    _write(tmp_path, "inc.yaml", "just a string\n")
    with pytest.raises(ValueError, match="Included YAML must be a mapping, got: str"):
        _load(tmp_path, "main.yaml", "include: inc.yaml\n")


def test_include_steps_must_be_list(tmp_path: Path) -> None:
    _write(tmp_path, "inc.yaml", "steps:\n  id: not-a-list\n")
    with pytest.raises(
        ValueError, match=r"steps: in included file must be a list, got: dict"
    ):
        _load(tmp_path, "main.yaml", "include: inc.yaml\n")


def test_include_own_steps_must_be_list(tmp_path: Path) -> None:
    _write(tmp_path, "inc.yaml", "steps:\n- id: inc\n")
    with pytest.raises(ValueError, match="steps: must be a list, got: dict"):
        _load(tmp_path, "main.yaml", "steps:\n  id: bad\ninclude: inc.yaml\n")


def test_include_nested(tmp_path: Path) -> None:
    _write(tmp_path, "inner.yaml", "steps:\n- id: inner\n")
    _write(tmp_path, "outer.yaml", "include: inner.yaml\n")
    result = _load(tmp_path, "main.yaml", "include: outer.yaml\n")
    assert result == {"steps": [{"id": "inner"}]}


def test_directives_are_not_leaked_into_result(tmp_path: Path) -> None:
    """``include``/``extends`` не попадают в результат раскрытия."""
    _write(tmp_path, "base.yaml", "route_id: base\n")
    _write(tmp_path, "inc.yaml", "steps:\n- id: inc\n")
    extends_only = _load(tmp_path, "child.yaml", "extends: base.yaml\n")
    include_only = _load(tmp_path, "main.yaml", "include: inc.yaml\n")
    assert extends_only == {"route_id": "base"}
    assert include_only == {"steps": [{"id": "inc"}]}


def test_include_is_dropped_when_file_also_extends(tmp_path: Path) -> None:
    """Закреплено текущее поведение: ``include`` в файле с ``extends`` не обрабатывается.

    При слиянии родителя с ребёнком директива ``include`` отбрасывается вместе с
    ``extends``, поэтому шаги включённого файла в результат не попадают.
    """
    _write(tmp_path, "base.yaml", "route_id: base\n")
    _write(tmp_path, "inc.yaml", "steps:\n- id: inc\n")
    result = _load(
        tmp_path,
        "child.yaml",
        "extends: base.yaml\ninclude: inc.yaml\nroute_id: child\n",
    )
    assert result == {"route_id": "child"}


def test_traversal_outside_root_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "routes"
    root.mkdir()
    _write(tmp_path, "outside.yaml", "steps: []\n")
    with pytest.raises(ValueError, match="extends/include path escapes trusted root"):
        _load(root, "child.yaml", "extends: ../outside.yaml\n")


def test_flag_defaults_to_false_when_features_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "src.backend.core.config.features", None)
    assert _is_route_composition_include_enabled() is False


def test_source_data_is_not_mutated(tmp_path: Path) -> None:
    _write(tmp_path, "base.yaml", "steps:\n- id: base\n")
    data = _parse("extends: base.yaml\nsteps:\n- id: child\n")
    snapshot = {k: list(v) if isinstance(v, list) else v for k, v in data.items()}
    _resolve_include_extends(data, tmp_path)
    assert data == snapshot
