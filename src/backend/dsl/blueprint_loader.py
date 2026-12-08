"""Loader и материализатор blueprint YAML-файлов.

Сканирует ``src/backend/dsl/blueprints/*.yaml``, парсит manifest каждого
blueprint и возвращает list[BlueprintSpec] для регистрации в
:class:`ServiceDSLRegistry` или :class:`ProcessorRegistry`.
:func:`instantiate` превращает blueprint в исполняемый
:class:`~src.backend.dsl.engine.pipeline.Pipeline` подстановкой параметров
и сборкой через YAML-лоадер.

Контракт YAML файла blueprint::

    blueprint: <name>
    version: <semver>
    description: <text>
    tags: [...]
    params:
      - name: <param>
        type: string|integer|number|boolean
        required: true|false
        description: <text>
    from: { ... }       # source-spec
    steps: [...]        # pipeline steps
    to: { ... }         # destination-spec

Все параметры в pipeline используются через ``${blueprint.<name>}`` placeholders.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from src.backend.core.logging import get_logger

__all__ = (
    "DEFAULT_BLUEPRINTS_DIR",
    "BlueprintParam",
    "BlueprintSpec",
    "discover_blueprints",
    "instantiate",
    "load_blueprint",
)


_logger = get_logger("dsl.blueprints.loader")


DEFAULT_BLUEPRINTS_DIR = Path(__file__).parent / "blueprints"


@dataclass(frozen=True, slots=True)
class BlueprintParam:
    """Параметр blueprint (использовался в YAML через ``${blueprint.<name>}``)."""

    name: str
    type: str = "string"
    required: bool = False
    description: str = ""

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> BlueprintParam:
        """Construct ``BlueprintParam`` from raw dict (DSL/JSON loader)."""
        return cls(
            name=str(d.get("name", "")),
            type=str(d.get("type", "string")),
            required=bool(d.get("required", False)),
            description=str(d.get("description", "")),
        )


@dataclass(frozen=True, slots=True)
class BlueprintSpec:
    """Спецификация blueprint (parsed from YAML).

    Args:
        name: Имя blueprint (значение поля ``blueprint`` в YAML).
        version: Semver-версия.
        description: Описание сценария.
        tags: Теги для категоризации.
        params: Список параметров (BlueprintParam).
        source: dict ``from`` из YAML.
        steps: list ``steps[]`` из YAML.
        destination: dict ``to`` из YAML.
        path: Путь до исходного YAML-файла.

    """

    name: str
    version: str
    description: str
    tags: tuple[str, ...]
    params: tuple[BlueprintParam, ...]
    source: dict[str, Any]
    steps: tuple[dict[str, Any], ...]
    destination: dict[str, Any]
    path: Path = field(default_factory=Path)

    def required_param_names(self) -> tuple[str, ...]:
        """Возвращает имена required-параметров (для валидации запроса)."""
        return tuple(p.name for p in self.params if p.required)


def load_blueprint(path: Path) -> BlueprintSpec:
    """Загрузить один blueprint YAML-файл.

    Args:
        path: Путь до .yaml файла.

    Returns:
        ``BlueprintSpec``.

    Raises:
        ValueError: Manifest невалиден (нет ``blueprint``/``steps``).

    """
    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    if not isinstance(raw, dict):
        raise ValueError(f"Blueprint {path}: top-level must be dict")

    name = raw.get("blueprint")
    if not name or not isinstance(name, str):
        raise ValueError(f"Blueprint {path}: missing required 'blueprint' field")

    steps = raw.get("steps") or []
    if not isinstance(steps, list):
        raise ValueError(f"Blueprint {path}: 'steps' must be list")

    params_raw = raw.get("params") or []
    params = tuple(
        BlueprintParam.from_dict(p) for p in params_raw if isinstance(p, dict)
    )

    return BlueprintSpec(
        name=name,
        version=str(raw.get("version", "1.0.0")),
        description=str(raw.get("description", "")),
        tags=tuple(raw.get("tags") or ()),
        params=params,
        source=dict(raw.get("from") or {}),
        steps=tuple(steps),
        destination=dict(raw.get("to") or {}),
        path=path,
    )


def discover_blueprints(
    directory: Path | None = None, *, glob: str = "*.yaml"
) -> list[BlueprintSpec]:
    """Найти все *.yaml blueprint в каталоге.

    Args:
        directory: Каталог для скана (default — каталог с этим модулем).
        glob: Паттерн для поиска.

    Returns:
        Список ``BlueprintSpec``, отсортированный по имени.

    """
    directory = directory or DEFAULT_BLUEPRINTS_DIR
    if not directory.is_dir():
        _logger.warning("blueprints discover: directory %s not found", directory)
        return []
    specs: list[BlueprintSpec] = []
    for yaml_path in sorted(directory.glob(glob)):
        try:
            specs.append(load_blueprint(yaml_path))
        except (ValueError, yaml.YAMLError) as exc:
            _logger.error("Failed to load blueprint %s: %s", yaml_path, exc)
    return specs


_PLACEHOLDER_RX = re.compile(r"\$\{blueprint\.([A-Za-z_]\w*)\}")


def _substitute(value: Any, params: Mapping[str, Any]) -> Any:
    """Рекурсивно подставить ``${blueprint.<name>}`` в строках/dict/list.

    Raises:
        ValueError: Объявленный в тексте параметр не передан.
    """
    if isinstance(value, str):

        def _repl(match: re.Match[str]) -> str:
            name = match.group(1)
            if name not in params:
                raise ValueError(
                    f"Blueprint parameter '{name}' referenced in YAML but not provided"
                )
            return str(params[name])

        return _PLACEHOLDER_RX.sub(_repl, value)
    if isinstance(value, dict):
        return {k: _substitute(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [_substitute(v, params) for v in value]
    return value


def instantiate(spec: BlueprintSpec, params: Mapping[str, Any] | None = None) -> Any:
    """Собрать :class:`Pipeline` из blueprint подстановкой параметров.

    Раньше blueprint'ы были только документацией: loader парсил YAML, но
    никто не строил Pipeline. ``instantiate`` подставляет значения
    ``${blueprint.<name>}`` (required-параметры обязательны), приводит
    ``to.response`` к формату response-binding лоадера и собирает маршрут
    штатным :mod:`~src.backend.dsl.yaml_loader`.

    Args:
        spec: Blueprint из :func:`load_blueprint` / :func:`discover_blueprints`.
            Файл не перечитывается — используются поля spec'а.
        params: Значения параметров; отсутствующие required → ``ValueError``.

    Returns:
        Готовый ``Pipeline``.

    Raises:
        ValueError: Нет required-параметра, ссылка на неизвестный параметр
            или неизвестный шаг (ругается YAML-лоадер).

    """
    from src.backend.dsl.yaml_loader import load_pipeline_from_yaml

    provided = dict(params or {})
    missing = [p.name for p in spec.params if p.required and p.name not in provided]
    if missing:
        raise ValueError(
            f"Blueprint '{spec.name}' missing required params: {', '.join(missing)}"
        )

    build_spec: dict[str, Any] = {
        "route_id": f"blueprint.{spec.name}",
        "from": _substitute(spec.source, provided),
        "steps": _substitute(list(spec.steps), provided),
        "description": spec.description or None,
    }
    # Blueprint-форма ``to.response.{code, body}`` → response-binding лоадера
    # (``{body, headers}``); HTTP-код фиксирует транспорт, binding — тело.
    to = _substitute(spec.destination, provided)
    response = to.get("response") if isinstance(to, dict) else None
    if isinstance(response, dict) and ("body" in response or "headers" in response):
        build_spec["to"] = {
            "body": response.get("body", {}),
            "headers": response.get("headers", {}),
        }

    return load_pipeline_from_yaml(
        yaml.safe_dump(build_spec, allow_unicode=True, sort_keys=False)
    )
