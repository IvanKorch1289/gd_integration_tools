"""Round-trip тесты процессоров, задействованных в исполняемых blueprint'ах.

12 из 19 библиотечных blueprint'ов собираются материализатором; процессоры
их шагов обязаны сериализоваться ``to_spec`` и собираться обратно YAML-лоадером
(round-trip ``Pipeline.to_dict`` → YAML → ``load_pipeline_from_yaml``). До
реализации ``to_spec`` шаги молча выпадали из ``to_dict`` (WARN о потере) —
экспортированный маршрут нельзя было ни выполнить, ни сгенерировать код.

Покрытие: http_call / ml_predict / schema_validate / parse_llm_output /
restore_pii / publish_event / proxy (expose+forward парой) / parallel.
"""

from __future__ import annotations

import pytest
import yaml

from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.yaml_loader import load_pipeline_from_yaml


def _round_trip(builder: RouteBuilder) -> tuple[dict, dict]:
    pipeline = builder.build()
    dump = pipeline.to_dict()
    yaml_str = yaml.safe_dump(dump, sort_keys=False, allow_unicode=True)
    rebuilt = load_pipeline_from_yaml(yaml_str)
    return dump, rebuilt.to_dict()


def _builder() -> RouteBuilder:
    return RouteBuilder.from_("rt.bp", source="test:rt.bp")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("method", "kwargs"),
    [
        (
            "http_call",
            {
                "url": "http://bki/query",
                "method": "POST",
                "result_property": "bki_report",
            },
        ),
        (
            "ml_predict",
            {
                "model": "score_v1",
                "input_field": "body.report",
                "output_property": "score",
            },
        ),
        ("schema_validate", {"schema": {"type": "object", "required": ["a"]}}),
        ("parse_llm_output", {}),
        ("restore_pii", {}),
        ("publish_event", {"channel": "orders.created"}),
    ],
    ids=[
        "http_call",
        "ml_predict",
        "schema_validate",
        "parse_llm_output",
        "restore_pii",
        "publish_event",
    ],
)
def test_blueprint_step_round_trip(method: str, kwargs: dict) -> None:
    """Шаг сериализуется to_spec и пересобирается YAML-лоадером без потерь."""
    original, rebuilt = _round_trip(getattr(_builder(), method)(**kwargs))
    # шаг обязан присутствовать в дампе (иначе сравнение пустых пайплайнов вакуумно)
    assert any(method in p for p in original["processors"]), (
        f"{method}: шаг потерян в to_dict (to_spec вернул None): {original}"
    )
    assert original == rebuilt, f"{method}: {original} != {rebuilt}"


@pytest.mark.unit
def test_proxy_pair_round_trip() -> None:
    """proxy = expose_proxy + forward_to: сериализуются парой шагов."""
    original, rebuilt = _round_trip(
        _builder().proxy(
            src="http:/internal/notify", dst="http://upstream/api", methods=["POST"]
        )
    )
    assert original == rebuilt
    keys = [next(iter(p)) for p in original["processors"]]
    assert keys == ["expose_proxy", "forward_to"]


@pytest.mark.unit
def test_proxy_header_map_round_trip() -> None:
    """Кастомная header-политика (strip-auth/tenant-inject) переживает round-trip.

    Проверка security-инварианта: экспортированный маршрут обязан сохранять
    drop=["Authorization"] — молчаливая потеря политики в to_spec означала бы
    утечку авторизационных заголовков в upstream после reload из YAML.
    """
    original, rebuilt = _round_trip(
        _builder().proxy(
            src="http:/internal/notify",
            dst="http://upstream/api",
            header_map={"drop": ["Authorization"], "add": {"X-Tenant": "acme"}},
        )
    )
    assert original == rebuilt
    expose = original["processors"][0]["expose_proxy"]
    forward = original["processors"][1]["forward_to"]
    assert expose["header_map"]["drop"] == ["Authorization"]
    assert forward["header_map"]["add"] == {"X-Tenant": "acme"}


@pytest.mark.unit
def test_parallel_branches_round_trip() -> None:
    """parallel с ветками из сериализуемых шагов проходит round-trip."""
    spec = """
route_id: rt.par
source: test:rt.par
processors:
  - parallel:
      branches:
        fast:
          - transform: {expression: "{a: a}"}
        slow:
          - delay: {delay_ms: 10}
          - log: {level: info}
      strategy: all
"""
    pipeline = load_pipeline_from_yaml(spec)
    dump = pipeline.to_dict()
    rebuilt = load_pipeline_from_yaml(yaml.safe_dump(dump, sort_keys=False))
    assert dump == rebuilt.to_dict()
    assert (
        dump["processors"][0]["parallel"]["branches"]["slow"][1]["log"]["level"]
        == "info"
    )


@pytest.mark.unit
def test_parallel_degenerate_branches_not_serializable() -> None:
    """parallel с не-dict branches (битая конфигурация) — None, не краш."""
    from src.backend.dsl.engine.processors.control_flow.parallel import (
        ParallelProcessor,
    )

    proc = ParallelProcessor(branches="not-a-dict", strategy="all")  # type: ignore[arg-type]
    assert proc.to_spec() is None
