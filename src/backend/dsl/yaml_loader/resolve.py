"""Раскрывает директивы extends и include в YAML-спеке DSL-маршрута.

_is_route_composition_include_enabled читает feature flag.
_resolve_include_extends рекурсивно обрабатывает файлы: extends объединяет
словари (дочерний перекрывает родительский, steps конкатенируются), include
дописывает steps, циклы дают RuntimeError. Отдельные шаги — _apply_extends,
_merge_parent_child, _apply_includes; _load_referenced_spec читает файл
директивы с проверками. _resolve_contained_path не даёт выйти за пределы
каталога-корня.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _is_route_composition_include_enabled() -> bool:
    """Check if route_composition_include feature flag is enabled."""
    try:
        from src.backend.core.config.features import feature_flags

        return getattr(feature_flags, "route_composition_include", False)
    except ImportError:
        return False


def _resolve_contained_path(
    ref: str, base_path: Path | None, trusted_root: Path
) -> Path:
    """Резолвит ``ref`` относительно ``base_path`` и проверяет containment.

    Defense-in-depth против path traversal: ``extends: ../../../etc/passwd``
    и абсолютные пути (``extends: /etc/passwd``) режутся здесь, до
    ``read_text``. Возвращает ``.resolve()``-нутый путь; бросает
    ``ValueError`` если итоговый путь выходит за ``trusted_root``.

    Args:
        ref: Строка из YAML (``extends``/``include``).
        base_path: Директория файла-источника (или None → ``Path.cwd()``).
        trusted_root: Граница, наружу которую нельзя выходить.

    Returns:
        Path: Абсолютный путь к YAML-файлу.

    Raises:
        ValueError: Путь выходит за ``trusted_root``.
    """
    candidate = (
        (base_path / ref).resolve() if base_path is not None else Path(ref).resolve()
    )
    if not candidate.is_relative_to(trusted_root):
        raise ValueError(
            f"extends/include path escapes trusted root {trusted_root}: "
            f"{ref!r} resolves to {candidate}"
        )
    return candidate


def _resolve_include_extends(
    data: dict[str, Any],
    base_path: Path | None = None,
    _visited: set[str] | None = None,
    _is_root: bool = True,
    _trusted_root: Path | None = None,
) -> dict[str, Any]:
    """Resolve include: and extends: fields in a YAML spec with cycle detection.

    Args:
        data: Parsed YAML dict.
        base_path: Base directory for resolving relative paths.
            On first call from load_pipeline_from_yaml, this is the directory
            containing the YAML file (file_path.parent). On recursive calls it's
            the parent directory of the extended/included file.
        _visited: Internal set for cycle detection (files being processed).
        _is_root: True for the initial call, False for recursive calls.
        _trusted_root: Граница containment для path-traversal защиты.
            Пинится на первом вызове из ``base_path`` (или ``Path.cwd()``,
            если ``base_path`` не задан — для прямых вызовов
            ``load_pipeline_from_yaml`` без файла).

    Raises:
        RuntimeError: If a cycle is detected in include/extends chain.
        ValueError: If extends/include path escapes ``_trusted_root``.
    """
    if _visited is None:
        _visited = set()

    # Pin trusted_root на первом вызове — все extends/include
    # должны оставаться внутри этой директории.
    if _is_root:
        _trusted_root = (
            base_path.resolve() if base_path is not None else Path.cwd().resolve()
        )

    # Work on a copy to avoid mutating the original
    spec = dict(data)
    spec = _apply_extends(spec, base_path, _visited, _trusted_root)
    return _apply_includes(spec, base_path, _visited, _trusted_root)


def _apply_extends(
    spec: dict[str, Any],
    base_path: Path | None,
    visited: set[str],
    trusted_root: Path | None,
) -> dict[str, Any]:
    """Заменяет ``extends`` в ``spec`` данными родителя (рекурсивно раскрытыми).

    Args:
        spec: Спек без директивы ``extends`` (она извлекается).
        base_path: Директория файла спека.
        visited: Цепочка обрабатываемых файлов.
        trusted_root: Граница containment.

    Returns:
        Результат слияния родителя с ``spec`` либо сам ``spec`` без ``extends``.

    """
    extends_path = spec.pop("extends", None)
    if extends_path is None:
        return spec

    base_data, base_file = _load_referenced_spec(
        str(extends_path),
        base_path=base_path,
        trusted_root=trusted_root,
        visited=visited,
        directive="extends",
    )
    # Recursively resolve the base (in case it also has include/extends)
    base_data = _resolve_include_extends(
        base_data, base_file.parent, visited, _is_root=False, _trusted_root=trusted_root
    )
    return _merge_parent_child(base_data, spec)


def _merge_parent_child(
    parent: dict[str, Any], child: dict[str, Any]
) -> dict[str, Any]:
    """Наследование ``extends``: ребёнок перекрывает родителя, ``steps`` конкатенируются.

    Args:
        parent: Данные родителя.
        child: Данные ребёнка.

    Returns:
        Слитый спек; ``steps`` родителя идут перед ``steps`` ребёнка.

    """
    merged: dict[str, Any] = {
        key: value for key, value in parent.items() if key not in ("include", "extends")
    }
    merged.update(
        {
            key: value
            for key, value in child.items()
            if key not in ("include", "extends")
        }
    )
    if "steps" in parent and "steps" in child:
        merged["steps"] = parent["steps"] + child["steps"]
    return merged


def _apply_includes(
    spec: dict[str, Any],
    base_path: Path | None,
    visited: set[str],
    trusted_root: Path | None,
) -> dict[str, Any]:
    """Дописывает в ``steps`` шаги из файлов ``include`` (рекурсивно раскрытых).

    Args:
        spec: Спек без директивы ``include`` (она извлекается).
        base_path: Директория файла спека.
        visited: Цепочка обрабатываемых файлов.
        trusted_root: Граница containment.

    Returns:
        Спек с ``steps``, дополненными шагами включённых файлов.

    Raises:
        ValueError: ``include`` не строка и не список либо ``steps`` не список.

    """
    include_paths = spec.pop("include", None)
    if include_paths is None:
        return spec
    if isinstance(include_paths, str):
        include_paths = [include_paths]
    if not isinstance(include_paths, list):
        raise ValueError(
            f"include: must be a string or list of strings, got: "
            f"{type(include_paths).__name__}"
        )

    included_steps: list[Any] = []
    for include_path in include_paths:
        inc_data, inc_file = _load_referenced_spec(
            str(include_path),
            base_path=base_path,
            trusted_root=trusted_root,
            visited=visited,
            directive="include",
        )
        # Recursive resolution for nested includes
        inc_data = _resolve_include_extends(
            inc_data,
            inc_file.parent,
            visited,
            _is_root=False,
            _trusted_root=trusted_root,
        )
        inc_steps = inc_data.get("steps", [])
        if not isinstance(inc_steps, list):
            raise ValueError(
                f"steps: in included file must be a list, got: "
                f"{type(inc_steps).__name__}"
            )
        included_steps.extend(inc_steps)

    own_steps = spec.get("steps", [])
    if not isinstance(own_steps, list):
        raise ValueError(f"steps: must be a list, got: {type(own_steps).__name__}")
    spec["steps"] = own_steps + included_steps
    return spec


def _load_referenced_spec(
    ref: str,
    *,
    base_path: Path | None,
    trusted_root: Path | None,
    visited: set[str],
    directive: str,
) -> tuple[dict[str, Any], Path]:
    """Читает файл, на который ссылается ``extends``/``include``, с проверками.

    Args:
        ref: Строка из YAML (``extends``/``include``).
        base_path: Директория файла, где встретилась директива.
        trusted_root: Граница containment (``Path()`` если не задана).
        visited: Цепочка обрабатываемых файлов; файл добавляется в неё.
        directive: ``"extends"`` или ``"include"`` — задаёт тексты ошибок.

    Returns:
        Данные файла (отображение) и путь к файлу.

    Raises:
        ValueError: путь выходит за ``trusted_root`` либо файл не отображение.
        FileNotFoundError: файл не существует.
        RuntimeError: цикл в цепочке.

    """
    path = _resolve_contained_path(ref, base_path, trusted_root or Path())
    subject = "Extended" if directive == "extends" else "Included"
    if not path.exists():
        raise FileNotFoundError(f"{subject} YAML file not found: {path}")
    path_str = str(path)
    if path_str in visited:
        raise RuntimeError(
            f"Cycle detected in {directive}: chain: {path_str} is already "
            f"being processed. Chain: {visited}"
        )
    visited.add(path_str)
    content = path.read_text(encoding="utf-8")
    import yaml

    data = yaml.safe_load(content)
    if not isinstance(data, dict):
        raise ValueError(
            f"{subject} YAML must be a mapping, got: {type(data).__name__}"
        )
    return data, path
