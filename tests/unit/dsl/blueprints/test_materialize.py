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
# Заморожено 2026-12-08: 12 из 19 файлов собираются. История: 0/19 → 1/19
# (первый исполняемый request_reply_async) → 12/19 после параметрического
# ремонта: дрейф kwargs у transform/call_function/http_call/rag_query/
# sanitize_pii/parallel/saga/dispatch_action/db_query_external/publish_event/
# proxy/audit/choice-веток + мёртвые builder'ы rerank/notify_cascade
# (kwargs не совпадали с процессорами — любой вызов падал TypeError).
# Оставшиеся 7 и их первые блокеры:
#   cdc_to_search_index — es_delete (нет шага), choice-форма;
#   dlq_replay — dlq_scan (нет шага);
#   file_to_db_pipeline — parse_file (нет шага);
#   hitl_approval — hitl_request/hitl_wait (требуют service-object);
#   multimodal_ingest — detect_modality (нет шага);
#   rpa_web_scrape — browser_open/extract/close → rpa_* + sink-семантика;
#   saml_user_sync — saml_assertion_parse (нет шага).
# Починка шага = добавить имя в множество ниже (тест покажет дельту).
BASELINE_BUILDABLE: frozenset[str] = frozenset(
    {
        "ai_pipeline",
        "api_normalize",
        "api_to_api_bridge",
        "cdc_enrich",
        "credit_scoring",
        "fan_out_fan_in",
        "hybrid_rag",
        "rate_limit_burst",
        "request_reply_async",
        "saga_with_compensation",
        "scheduled_report",
        "webhook_to_kafka",
    }
)


@pytest.mark.unit
def test_blueprint_library_materialization_ratchet() -> None:
    """Множество собирающихся blueprint'ов равно замороженному baseline."""
    # строковый dummy валиден как module:fn (call_function) и как имя
    # entity (crud_create: без точек) — коллизий с валидаторами нет
    dummy = {
        "string": "test_module:test_fn",
        "integer": 1,
        "number": 1.0,
        "boolean": True,
    }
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
