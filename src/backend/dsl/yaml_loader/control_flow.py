"""Материализует параметры control-flow шагов YAML для RouteBuilder.

Каждый шаг (``do_try``, ``retry``, ``parallel``, ``saga``, ``choice``) приводит
свои вложенные спецификации к готовым объектам: списки процессоров — в списки
``BaseProcessor``, шаги saga — в ``SagaStep`` (forward и compensate), ветки
choice — в ``ChoiceBranch`` (JMESPath-выражение expr) плюс ветку otherwise.
Импорты ``_build_sub`` и типов процессоров отложены: модуль ``build`` импортирует
этот модуль на уровне модуля.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

from src.backend.dsl.builder import RouteBuilder

if TYPE_CHECKING:
    from src.backend.dsl.engine.processors import ChoiceBranch, SagaStep

#: Ключи ``do_try``, значением которых является список вложенных процессоров.
_TRY_LIST_KEYS: Final[tuple[str, ...]] = (
    "try_processors",
    "catch_processors",
    "finally_processors",
)


def _materialize_control_flow_params(
    builder: RouteBuilder, proc_name: str, params: dict[str, Any]
) -> dict[str, Any]:
    """Рекурсивно превращает nested-spec'и в готовые объекты для builder.

    Args:
        builder: Родительский RouteBuilder (для context route_id/source).
        proc_name: Имя control-flow процессора.
        params: Сырые kwargs из YAML.

    Returns:
        Новый dict kwargs с подставленными ``BaseProcessor`` / ``ChoiceBranch``
        / ``SagaStep`` объектами.

    """
    match proc_name:
        case "do_try":
            return _with_processor_lists(builder, params, _TRY_LIST_KEYS)
        case "retry":
            return _with_processor_lists(builder, params, ("processors",))
        case "parallel":
            return _materialize_parallel(builder, params)
        case "saga":
            return _materialize_saga(builder, params)
        case "choice":
            return _materialize_choice(builder, params)
        case _:
            return dict(params)


def _with_processor_lists(
    builder: RouteBuilder, params: dict[str, Any], keys: tuple[str, ...]
) -> dict[str, Any]:
    """Копия ``params``, где списки по ключам ``keys`` собраны в ``BaseProcessor``.

    Значения, не являющиеся списками (и отсутствующие ключи), не меняются.

    Args:
        builder: Родительский RouteBuilder.
        params: Сырые kwargs из YAML.
        keys: Ключи со списками вложенных процессоров.

    Returns:
        Новый dict kwargs.

    """
    from src.backend.dsl.yaml_loader.build import _build_sub

    materialized = dict(params)
    for key in keys:
        if isinstance(materialized.get(key), list):
            materialized[key] = _build_sub(builder, materialized[key])
    return materialized


def _materialize_parallel(
    builder: RouteBuilder, params: dict[str, Any]
) -> dict[str, Any]:
    """Собирает ветки ``parallel``: именованные (dict) или blueprint-форму (list).

    Args:
        builder: Родительский RouteBuilder.
        params: Сырые kwargs из YAML.

    Returns:
        Новый dict kwargs; для blueprint-формы у ``for_each`` срезается
        префикс ``body.`` — jmespath вычисляется от body.

    """
    from src.backend.dsl.yaml_loader.build import _build_sub

    materialized = dict(params)
    branches = materialized.get("branches")
    if isinstance(branches, dict):
        materialized["branches"] = {
            name: _build_sub(builder, sub_specs) for name, sub_specs in branches.items()
        }
    elif isinstance(branches, list):
        materialized["branches"] = _build_sub(builder, branches)
        each = materialized.get("for_each")
        if isinstance(each, str) and each.startswith("body."):
            materialized["for_each"] = each[len("body.") :]
    return materialized


def _materialize_saga(builder: RouteBuilder, params: dict[str, Any]) -> dict[str, Any]:
    """Собирает список ``steps`` saga в ``SagaStep``; не-список не меняется.

    Args:
        builder: Родительский RouteBuilder.
        params: Сырые kwargs из YAML.

    Returns:
        Новый dict kwargs.

    Raises:
        ValueError: шаг saga не является отображением или без ``forward``.

    """
    materialized = dict(params)
    steps = materialized.get("steps")
    if isinstance(steps, list):
        materialized["steps"] = [_build_saga_step(builder, entry) for entry in steps]
    return materialized


def _build_saga_step(builder: RouteBuilder, entry: Any) -> SagaStep:
    """Один шаг saga из ``{forward, compensate?}``.

    Args:
        builder: Родительский RouteBuilder.
        entry: Спецификация шага из YAML.

    Returns:
        Собранный ``SagaStep``.

    Raises:
        ValueError: шаг не является отображением или без ``forward``.

    """
    from src.backend.dsl.engine.processors import SagaStep
    from src.backend.dsl.yaml_loader.build import _build_sub

    if not isinstance(entry, dict):
        raise ValueError(f"Saga step must be a mapping, got: {entry!r}")
    forward_spec = entry.get("forward")
    if forward_spec is None:
        raise ValueError("Saga step missing 'forward'")
    forward = _build_sub(builder, [forward_spec])[0]
    compensate = None
    if entry.get("compensate") is not None:
        compensate = _build_sub(builder, [entry["compensate"]])[0]
    return SagaStep(forward=forward, compensate=compensate)


def _materialize_choice(
    builder: RouteBuilder, params: dict[str, Any]
) -> dict[str, Any]:
    """Собирает ветки ``when`` в ``ChoiceBranch``, ``otherwise`` — в процессоры.

    Args:
        builder: Родительский RouteBuilder.
        params: Сырые kwargs из YAML.

    Returns:
        Новый dict kwargs; значения, не являющиеся списками, не меняются.

    Raises:
        ValueError: ветка ``when`` без выражения.

    """
    from src.backend.dsl.yaml_loader.build import _build_sub

    materialized = dict(params)
    when = materialized.get("when")
    if isinstance(when, list):
        materialized["when"] = [_build_choice_branch(builder, entry) for entry in when]
    if isinstance(materialized.get("otherwise"), list):
        materialized["otherwise"] = _build_sub(builder, materialized["otherwise"])
    return materialized


def _build_choice_branch(builder: RouteBuilder, entry: Any) -> ChoiceBranch:
    """Одна ветка choice: ``{expr, processors}`` или blueprint-форма ``{condition, steps}``.

    Args:
        builder: Родительский RouteBuilder.
        entry: Спецификация ветки из YAML.

    Returns:
        Собранный ``ChoiceBranch``.

    Raises:
        ValueError: ветка не является отображением с выражением.

    """
    from src.backend.dsl.engine.processors import ChoiceBranch
    from src.backend.dsl.yaml_loader.build import _build_sub

    # две документированные формы: ``{expr, processors}`` и
    # blueprint-форма ``{condition, steps}`` — эквивалентны
    expr = entry.get("expr") if isinstance(entry, dict) else None
    if expr is None and isinstance(entry, dict):
        expr = entry.get("condition")
    if not isinstance(entry, dict) or expr is None:
        raise ValueError(
            "Choice branch must be a mapping with 'expr' "
            "(JMESPath) or blueprint-form 'condition'"
        )
    sub_specs = entry.get("processors") or entry.get("steps") or []
    return ChoiceBranch(expr=expr, processors=_build_sub(builder, sub_specs))
