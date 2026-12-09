"""Pilot batch — YAML round-trip тесты для builder-методов S5.

Покрывает реально реализованные: ``webhook_verify`` (security),
``jsonpath`` (utils_mixin). ``convert_units`` / ``parse_ics`` из
первоначального плана НЕ реализованы (процессоров нет — Planned в
converters.py); ``ics_calendar`` указывает на несуществующий модуль —
мёртвый метод, отдельная задача.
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


@pytest.mark.parametrize(
    "method,kwargs",
    [
        ("webhook_verify", {"secret": "K"}),
        ("webhook_verify", {"secret": "K", "header": "X-Sig", "algorithm": "sha512"}),
        ("webhook_verify", {"secret": "K", "prefix": "v1", "on_mismatch": "warn"}),
        ("jsonpath", {"expr": "$.user.email"}),
        ("jsonpath", {"expr": "$.x", "to": "props.x", "mode": "first"}),
        ("jsonpath", {"expr": "$.status", "mode": "scalar", "default": "unknown"}),
    ],
)
def test_pilot_batch_s5_round_trip(method: str, kwargs: dict) -> None:
    """Builder → YAML → builder идентичен для реализованных процессоров."""
    builder = RouteBuilder.from_(f"rt.s5.{method}", source="test:rt.s5")
    getattr(builder, method)(**kwargs)
    original, rebuilt = _round_trip(builder)
    assert any(method in p for p in original["processors"]), (
        f"{method}: шаг потерян в to_dict (to_spec вернул None): {original}"
    )
    assert original == rebuilt, (
        f"Round-trip mismatch for {method}({kwargs}): {original} != {rebuilt}"
    )


def test_pilot_batch_s5_full_chain() -> None:
    """Полный pipeline: webhook_verify → jsonpath."""
    builder = (
        RouteBuilder.from_(
            "rt.s5.full", source="test:rt.s5.full", description="pilot batch"
        )
        .webhook_verify(secret="K", header="X-Hub-Signature-256", prefix="sha256")
        .jsonpath("$.payload.distance_km", to="props.distance_km", mode="first")
    )
    original, rebuilt = _round_trip(builder)
    assert original == rebuilt
    methods = [next(iter(p)) for p in original["processors"]]
    assert methods == ["webhook_verify", "jsonpath"]
