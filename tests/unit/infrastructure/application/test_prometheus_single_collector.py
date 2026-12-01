"""HTTP-метрики Prometheus собирает ровно один middleware.

До правки в стеке стояли два разных сборщика с именем ``PrometheusMiddleware``:
собственный (`infrastructure/application/monitoring.py`: ``http_requests_total``,
``http_request_duration_seconds`` — их используют дашборды, алерты и recording
rules) и ``starlette_exporter`` из реестра middleware (метрики ``starlette_*`` —
их не использует ничего в репозитории). Каждый запрос инструментировался дважды.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from src.backend.entrypoints.middlewares import setup_middlewares
from src.backend.plugins.composition import app_factory


def _prometheus_classes(app: FastAPI) -> list[type]:
    return [
        middleware.cls
        for middleware in app.user_middleware
        if middleware.cls.__name__ == "PrometheusMiddleware"
    ]


def test_registry_does_not_add_second_http_collector() -> None:
    """Реестр middleware не добавляет starlette_exporter.PrometheusMiddleware."""
    app = FastAPI()

    setup_middlewares.build_default_registry().apply_to_app(app)

    foreign = [
        cls
        for cls in _prometheus_classes(app)
        if cls.__module__.startswith("starlette_exporter")
    ]
    assert foreign == [], f"дублирующий сборщик HTTP-метрик в реестре: {foreign}"


def test_app_stack_has_exactly_one_http_metric_collector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """В стеке приложения ровно один PrometheusMiddleware — собственный."""
    from src.backend.core.config.settings import settings

    monkeypatch.setattr(settings.app, "monitoring_enabled", True)

    app = app_factory.create_app()

    collectors = _prometheus_classes(app)
    assert len(collectors) == 1, collectors
    assert (
        collectors[0].__module__ == "src.backend.infrastructure.application.monitoring"
    )
