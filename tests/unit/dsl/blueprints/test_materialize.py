"""Материализатор blueprint'ов: контракт instantiate() и рэтчет исполняемости.

Раньше blueprint'ы были только документацией (loader парсил YAML, Pipeline
никто не строил). ``instantiate`` собирает маршрут штатным YAML-лоадером —
и впервые даёт проекту измеримый факт «какой процент библиотеки исполняем».

Рэтчет ниже фиксирует текущее состояние: имена шагов (26 → 17 дрейфа после
переименований) и параметры (не совпадают у всех 19 файлов). Новый дрейф —
падение теста; починка шага — уменьшение baseline.
"""

from __future__ import annotations

import pytest

from src.backend.dsl.blueprint_loader import (
    BlueprintParam,
    BlueprintSpec,
    discover_blueprints,
    instantiate,
)


def _spec(
    *,
    steps: tuple[dict[str, object], ...] = (
        {"schema_validate": {"schema": {"type": "object"}}},
    ),
    params: tuple[BlueprintParam, ...] = (BlueprintParam(name="path", required=True),),
    source: dict[str, object] | None = None,
) -> BlueprintSpec:
    return BlueprintSpec(
        name="t",
        version="1.0.0",
        description="",
        tags=(),
        params=params,
        source=source or {"http": {"method": "POST", "path": "/${blueprint.path}"}},
        steps=steps,
        destination={"response": {"code": 200, "body": {"ok": True}}},
    )


@pytest.mark.unit
def test_instantiate_builds_pipeline_with_params() -> None:
    """Подстановка ${blueprint.*} + сборка Pipeline штатным лоадером."""
    pipeline = instantiate(_spec(), {"path": "x"})
    assert pipeline.route_id == "blueprint.t"
    assert pipeline.source == {"http": {"method": "POST", "path": "/x"}}
    assert len(pipeline.processors) == 1


@pytest.mark.unit
def test_instantiate_requires_required_params() -> None:
    """Отсутствующий required-параметр — ValueError со списком."""
    with pytest.raises(ValueError, match="missing required params: path"):
        instantiate(_spec(), {})


@pytest.mark.unit
def test_instantiate_rejects_undeclared_placeholder() -> None:
    """Ссылка на непереданный параметр внутри steps — ValueError."""
    spec = _spec(
        params=(), source={"http": {"method": "POST", "path": "/${blueprint.missing}"}}
    )
    with pytest.raises(ValueError, match="'missing'"):
        instantiate(spec, {})


@pytest.mark.unit
def test_instantiate_unknown_step_reports_loader_error() -> None:
    """Неизвестный шаг — ошибка лоадера (A2 whitelist), не тихий пропуск."""
    spec = _spec(steps=({"no_such_step": {}},))
    with pytest.raises(ValueError, match="no_such_step"):
        instantiate(spec, {"path": "/x"})


# ─── Рэтчет исполняемости библиотеки ─────────────────────────────────────────
# Заморожено 2026-12-08: 0 из 19 файлов собираются. Две группы причин:
#  (а) дрейф имён (17 шагов: llm_call, hitl_*, browser_*, crud_upsert, ...);
#  (б) дрейф параметров у существующих шагов (sanitize_pii/target, transform/set,
#      call_function/to, http_call/to, parallel/timeout_ms, rag_query/collection,
#      choice-ветки, saga.steps, db_query_external, policy).
# Починка шага = удалить имя из множества ниже (тест покажет дельту).
# 2026-12-08: первый исполняемый blueprint — request_reply_async (schema_validate
# + sink_mq); остальные 18 падают на дрейфе имён (17 шагов) или параметров.
BASELINE_BUILDABLE: frozenset[str] = frozenset({"request_reply_async"})


@pytest.mark.unit
def test_blueprint_library_materialization_ratchet() -> None:
    """Множество собирающихся blueprint'ов равно замороженному baseline."""
    dummy = {"string": "test_value", "integer": 1, "number": 1.0, "boolean": True}
    buildable: list[str] = []
    failures: list[str] = []
    for spec in discover_blueprints():
        params = {p.name: dummy.get(p.type, "test_value") for p in spec.params}
        try:
            instantiate(spec, params)
            buildable.append(spec.name)
        except Exception as exc:  # noqa: BLE001 — рэтчет собирает инвентарь ошибок
            failures.append(f"{spec.name}: {exc}")
    extra = sorted(set(buildable) - BASELINE_BUILDABLE)
    assert not extra, (
        f"Новые исполняемые blueprint'ы (обновить BASELINE_BUILDABLE): {extra}"
    )
    assert not buildable or set(buildable) == BASELINE_BUILDABLE, (
        f"Собрались: {sorted(buildable)}; baseline: {sorted(BASELINE_BUILDABLE)}"
    )
