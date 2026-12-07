"""Health introspection commands для ``manage.py``.

Извлечено из ``manage.py``
для bounded maintainability. ``health`` + ``breakers`` — read-only
introspection, нет side effects.

Принцип: ``manage.py`` декомпозирован малыми командами на уже используемом
Typer/Rich, с сохранением CLI contract и help snapshots. Второй CLI не
создаётся.

CLI contract (preserved 100%):
- ``python manage.py health`` — OK/FAIL каждого компонента (redis, db).
- ``python manage.py breakers`` — состояние circuit breakers.

NOT @app.command() decorated здесь — manage.py imports + decorates для
сохранения CLI contract (top-level команды).

Diagnostic command (``diagnose``) ОСТАЁТСЯ в manage.py — он big enough
(140 LOC, multi-domain aggregates) для отдельной wave — candidate.
"""

from __future__ import annotations

import typer

from src.backend.cli._bootstrap import bootstrap


def health() -> None:
    """Проверка здоровья всех компонентов."""
    import asyncio

    bootstrap()

    async def _check() -> dict[str, bool]:
        checks: dict[str, bool] = {}
        try:
            from src.backend.infrastructure.clients.storage.redis import redis_client

            checks["redis"] = await redis_client.check_connection()
        except Exception:
            checks["redis"] = False

        try:
            from src.backend.infrastructure.database.database import db_initializer

            checks["database"] = await db_initializer.check_connection()
        except Exception:
            checks["database"] = False

        return checks

    results = asyncio.run(_check())
    for name, ok in results.items():
        status = (
            typer.style("OK", fg=typer.colors.GREEN)
            if ok
            else typer.style("FAIL", fg=typer.colors.RED)
        )
        typer.echo(f"  {name:<20} {status}")


def breakers() -> None:
    """Состояние circuit breakers."""
    from src.backend.infrastructure.clients.external.circuit_breakers import (  # type: ignore[import-not-found]
        breaker_registry,
    )

    for info in breaker_registry.get_all_status():
        state = info["state"]
        color = typer.colors.GREEN if state == "closed" else typer.colors.RED
        typer.echo(
            f"  {info['name']:<20} {typer.style(state, fg=color)} "
            f"(failures: {info['failure_count']})"
        )


__all__ = ("breakers", "health")
