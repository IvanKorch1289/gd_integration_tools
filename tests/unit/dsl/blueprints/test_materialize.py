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
# История: 0/19 → 12/19 (параметрический ремонт) → 19/19 (2026-12-10:
# реализованы шаги es_delete/dlq_scan/parse_file/saml_assertion_parse/
# hitl_request/hitl_wait/detect_modality/markitdown_extract/chunk_text/
# clip_embed/blip2_caption/whisper_transcribe/rag_ingest/browser_open/
# browser_extract/browser_close/crud_upsert/crud_bulk_create/assign_group +
# лоадер: blueprint-формы choice{condition,steps}, for_each{list,steps},
# шаг to{response}, алиасы параметров from/input/body/sink_kind).
# Известное расхождение: описание sink_kind в rpa_web_scrape обещает
# kafka|db|log, GenericSinkPublish поддерживает email|file|http|nats_js|
# s3|webhook (kafka — шаг sink_mq); решение за владельцем blueprint'а.
# Известные runtime-расхождения (сборка ≠ исполнение): choice-условия
# multimodal_ingest ("modality in [...]") — не JMESPath; jmespath-пути
# for_each/parallel нормализуются со срезом префикса body. в лоадере.
BASELINE_BUILDABLE: frozenset[str] = frozenset(
    {
        "ai_pipeline",
        "api_normalize",
        "api_to_api_bridge",
        "cdc_enrich",
        "cdc_to_search_index",
        "credit_scoring",
        "dlq_replay",
        "fan_out_fan_in",
        "file_to_db_pipeline",
        "hitl_approval",
        "hybrid_rag",
        "multimodal_ingest",
        "rate_limit_burst",
        "request_reply_async",
        "rpa_web_scrape",
        "saga_with_compensation",
        "saml_user_sync",
        "scheduled_report",
        "webhook_to_kafka",
    }
)


@pytest.mark.unit
def test_blueprint_library_materialization_ratchet() -> None:
    """Множество собирающихся blueprint'ов равно замороженному baseline."""
    # dispatch_action-шаги валидируются по action-реестру; без явной
    # регистрации 'notify.email' тест order-зависим от того, импортировал
    # ли соседний тест воркера настройку actions (наблюдалось под
    # xdist --dist loadfile: scheduled_report «не собрался»)
    from src.backend.dsl.commands.action_registry import action_handler_registry

    if "notify.email" not in action_handler_registry.list_actions():
        action_handler_registry.register(
            action="notify.email",
            service_getter=lambda: None,
            service_method="email",
        )
    # строковый dummy валиден как module:fn (call_function) и как имя
    # entity (crud_create: без точек) — коллизий с валидаторами нет;
    # для *kind*-параметров (create-time валидация enum'ом) — «file»
    dummy = {
        "string": "test_module:test_fn",
        "integer": 1,
        "number": 1.0,
        "boolean": True,
    }

    def _value_for(param: BlueprintParam) -> object:
        if "kind" in param.name:
            return "file"
        return dummy.get(param.type, "test_value")

    buildable: list[str] = []
    failures: list[str] = []
    for spec in discover_blueprints():
        params = {p.name: _value_for(p) for p in spec.params}
        try:
            instantiate(spec, params)
            buildable.append(spec.name)
        except Exception as exc:  # noqa: BLE001 — рэтчет собирает инвентарь ошибок
            failures.append(f"{spec.name}: {exc}")
    extra = sorted(set(buildable) - BASELINE_BUILDABLE)
    assert not extra, (
        f"Новые исполняемые blueprint'ы (обновить BASELINE_BUILDABLE): {extra}"
    )
    missing = sorted(BASELINE_BUILDABLE - set(buildable))
    assert not buildable or set(buildable) == BASELINE_BUILDABLE, (
        f"Собрались: {sorted(buildable)}; baseline: {sorted(BASELINE_BUILDABLE)}; "
        f"не собрались: {missing}; причины: {failures}"
    )
