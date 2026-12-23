"""Расширенный locust-профиль.

Имитирует правдоподобный mix запросов: пробы доступности и административные
списки (маршруты, действия).

Без ``PERF_API_KEY`` профиль нагружает только публичные пробы —
``/health/live`` и ``/health/ready``. Административные пути требуют API-ключ:
с переменной ``PERF_API_KEY`` запросы идут с заголовком ``X-API-Key``, без неё
эти задачи не выполняются. Анонимный запрос к ним получает 401 ещё в
middleware аутентификации — нагрузка до приложения не доходит.

Запуск (headless)::

    PERF_API_KEY=... uv run --extra perf locust -f tests/perf/locust_full_profile.py \\
        --host=http://127.0.0.1:8000 --users 100 --spawn-rate 10 \\
        --run-time 3m --headless

SLO: p95 < 200ms, RPS > 1000, error < 1%.
"""

from __future__ import annotations

import os

from locust import HttpUser, between, task


class IntegrationBusUser(HttpUser):
    """Mixed-profile нагрузка: пробы + административные списки."""

    wait_time = between(0.05, 0.2)

    api_key: str | None = None

    def on_start(self) -> None:
        self.api_key = os.environ.get("PERF_API_KEY") or None

    def _auth_headers(self) -> dict[str, str]:
        return {"X-API-Key": self.api_key or ""}

    @task(weight=8)
    def healthcheck(self) -> None:
        """Liveness-проба — самый высокий вес."""
        with self.client.get("/health/live", catch_response=True) as resp:
            if resp.status_code != 200:
                resp.failure(f"unexpected status {resp.status_code}")

    @task(weight=3)
    def admin_routes(self) -> None:
        """List routes — read-heavy, проверяет middleware-стек."""
        if not self.api_key:
            return
        with self.client.get(
            "/api/v1/admin/routes", headers=self._auth_headers(), catch_response=True
        ) as resp:
            if resp.status_code != 200:
                resp.failure(f"unexpected status {resp.status_code}")

    @task(weight=2)
    def admin_actions(self) -> None:
        """List actions — отдельный read-heavy путь."""
        if not self.api_key:
            return
        with self.client.get(
            "/api/v1/admin/actions", headers=self._auth_headers(), catch_response=True
        ) as resp:
            if resp.status_code != 200:
                resp.failure(f"unexpected status {resp.status_code}")

    @task(weight=1)
    def readiness(self) -> None:
        """Readiness-проба — 200 либо 503, когда зависимость недоступна.

        503 отмечается успехом явно: в блоке ``catch_response`` ответ с
        ошибкой без явной отметки locust считает отказом.
        """
        with self.client.get("/health/ready", catch_response=True) as resp:
            if resp.status_code in (200, 503):
                resp.success()
            else:
                resp.failure(f"unexpected readiness status {resp.status_code}")
