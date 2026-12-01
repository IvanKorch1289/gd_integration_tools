"""Линтер auth-покрытия endpoints (V7): что считается explicit auth-guard.

Долгое время линтер видел только ``dependencies=[Depends(require_auth(...))]``
на декораторе маршрута и помечал роутеры с guard на уровне
``APIRouter(dependencies=[...])`` (``webhook_scheduler``, ``rag_ingest`` …) —
ложные нарушения, из-за которых гейт нельзя было сделать блокирующим.
"""

from __future__ import annotations

from pathlib import Path

from tools import check_auth_coverage as gate

PUBLIC = ()


def _scan(tmp_path: Path, source: str) -> list[tuple[str, str]]:
    target = tmp_path / "endpoints.py"
    target.write_text(source, encoding="utf-8")
    return [
        (finding.method, finding.path) for finding in gate._scan_file(target, PUBLIC)
    ]


def test_decorator_level_guard_is_recognised(tmp_path: Path) -> None:
    """Guard на декораторе маршрута — нарушения нет."""
    assert _scan(
        tmp_path,
        "from fastapi import APIRouter, Depends\n"
        "from x import require_auth\n"
        "router = APIRouter()\n"
        "@router.get('/items')\n"
        "@router.get('/items2', dependencies=[Depends(require_auth())])\n"
        "def handler() -> None: ...\n",
    ) == [("get", "/items")]


def test_router_level_guard_is_recognised(tmp_path: Path) -> None:
    """APIRouter(dependencies=[Depends(require_auth(...))]) защищает все маршруты роутера."""
    assert (
        _scan(
            tmp_path,
            "from fastapi import APIRouter, Depends\n"
            "from x import require_auth\n"
            "router = APIRouter(\n"
            "    dependencies=[Depends(require_auth([1, 2]))],\n"
            ")\n"
            "@router.get('/items')\n"
            "def handler() -> None: ...\n"
            "@router.post('/items')\n"
            "def create() -> None: ...\n",
        )
        == []
    )


def test_router_level_guard_via_constant_is_recognised(tmp_path: Path) -> None:
    """Guard, вынесенный в константу (``_ADMIN_GUARD = Depends(require_admin(...))``)."""
    assert (
        _scan(
            tmp_path,
            "from fastapi import APIRouter, Depends\n"
            "from x import require_admin\n"
            "_ADMIN_GUARD = Depends(require_admin((1, 2)))\n"
            "router = APIRouter(dependencies=[_ADMIN_GUARD])\n"
            "@router.get('/items')\n"
            "def handler() -> None: ...\n",
        )
        == []
    )


def test_guard_on_one_router_does_not_cover_another(tmp_path: Path) -> None:
    """Guard одного роутера не защищает маршруты другого роутера в том же файле."""
    assert _scan(
        tmp_path,
        "from fastapi import APIRouter, Depends\n"
        "from x import require_auth\n"
        "router = APIRouter(dependencies=[Depends(require_auth())])\n"
        "app = APIRouter()\n"
        "@router.get('/items')\n"
        "def handler() -> None: ...\n"
        "@app.get('/public-ish')\n"
        "def other() -> None: ...\n",
    ) == [("get", "/public-ish")]


def test_unguarded_route_is_reported(tmp_path: Path) -> None:
    """Маршрут без guard — нарушение с методом и путём."""
    assert _scan(
        tmp_path,
        "from fastapi import APIRouter\nrouter = APIRouter()\n@router.delete('/items/{id}')\ndef d() -> None: ...\n",
    ) == [("delete", "/items/{id}")]


def test_public_prefix_is_ignored(tmp_path: Path) -> None:
    """Публичный префикс — не нарушение."""
    target = tmp_path / "endpoints.py"
    target.write_text(
        "from fastapi import APIRouter\nrouter = APIRouter()\n@router.get('/health/live')\ndef h() -> None: ...\n",
        encoding="utf-8",
    )
    assert gate._scan_file(target, ("/health",)) == []
