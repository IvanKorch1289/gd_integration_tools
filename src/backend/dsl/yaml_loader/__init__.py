"""Загружает DSL-маршруты из YAML и собирает из них Pipeline.
loaders.py — load_pipeline_from_yaml, load_pipeline_from_file,
load_all_from_directory; build.py — сборка Pipeline через RouteBuilder и
применение шагов (_build_pipeline, _apply_processor); control_flow.py —
материализация вложенных шагов do_try, retry, parallel, saga, choice;
resolve.py — раскрытие extends и include. Все имена входят в __all__.
"""

from __future__ import annotations

from src.backend.dsl.yaml_loader.build import (
    _apply_processor,
    _build_pipeline,
    _build_sub,
    _is_allowed_processor,
)
from src.backend.dsl.yaml_loader.control_flow import _materialize_control_flow_params
from src.backend.dsl.yaml_loader.loaders import (
    load_all_from_directory,
    load_pipeline_from_file,
    load_pipeline_from_yaml,
)
from src.backend.dsl.yaml_loader.resolve import (
    _is_route_composition_include_enabled,
    _resolve_include_extends,
)

__all__ = (
    "_apply_processor",
    "_build_pipeline",
    "_build_sub",
    "_is_allowed_processor",
    "_is_route_composition_include_enabled",
    "_materialize_control_flow_params",
    "_resolve_include_extends",
    "load_all_from_directory",
    "load_pipeline_from_file",
    "load_pipeline_from_yaml",
)
