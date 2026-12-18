"""Линтер auth-покрытия endpoints: что считается explicit auth-guard.

Долгое время линтер видел только ``dependencies=[Depends(require_auth(...))]``
на декораторе маршрута и помечал роутеры с guard на уровне
``APIRouter(dependencies=[...])`` — ложные нарушения, из-за которых гейт
нельзя было сделать блокирующим. Публичность проверяется по полному пути
маршрута (префикс API + ``include_router`` + ``prefix`` роутера), поэтому гейт
и ``AuthRequiredMiddleware`` не расходятся.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from tools import check_auth_coverage as gate

pytestmark = pytest.mark.unit

PUBLIC: tuple[str, ...] = ()
AUTH_MODULE = "src.endpoints.auth"


def _scan(tmp_path: Path, source: str, **kwargs: Any) -> list[tuple[str, str]]:
    target = tmp_path / "endpoints.py"
    target.write_text(source, encoding="utf-8")
    scan = gate._scan_file(target, PUBLIC, **kwargs)
    return [(finding.method, finding.full_path) for finding in scan.findings]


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


def test_router_level_permission_guard_is_recognised(tmp_path: Path) -> None:
    """``require_permission`` — такой же guard, как ``require_auth``."""
    assert (
        _scan(
            tmp_path,
            "from fastapi import APIRouter, Depends\n"
            "from x import require_permission\n"
            "router = APIRouter(dependencies=[Depends(require_permission('x.y'))])\n"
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
    assert gate._scan_file(target, ("/health",)).findings == []


def test_include_prefixes_follow_import_aliases(tmp_path: Path) -> None:
    """Префикс подключения привязан к модулю и исходному имени роутера, а не к алиасу."""
    routers = tmp_path / "routers.py"
    routers.write_text(
        "def build() -> None:\n"
        "    from src.endpoints.auth import router as auth_router\n"
        "    from src.endpoints.files import router, storage_router\n"
        "    api.include_router(auth_router, prefix='/auth', tags=['Auth'])\n"
        "    api.include_router(router, prefix='/file')\n"
        "    api.include_router(storage_router, prefix='/storage')\n",
        encoding="utf-8",
    )

    assert gate.include_prefixes(routers) == {
        ("src.endpoints.auth", "router"): ("/auth",),
        ("src.endpoints.files", "router"): ("/file",),
        ("src.endpoints.files", "storage_router"): ("/storage",),
    }


def test_publicity_is_checked_by_full_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Полный путь = префикс API + include_router + prefix роутера + путь декоратора."""
    monkeypatch.setattr(gate, "_module_name", lambda file: AUTH_MODULE)
    target = tmp_path / "endpoints.py"
    target.write_text(
        "from fastapi import APIRouter\n"
        "router = APIRouter(prefix='')\n"
        "@router.post('/login')\n"
        "def login() -> None: ...\n"
        "@router.get('/sessions')\n"
        "def sessions() -> None: ...\n",
        encoding="utf-8",
    )

    scan = gate._scan_file(
        target,
        ("/api/v1/auth/login",),
        includes={(AUTH_MODULE, "router"): ("/auth",)},
        api_prefix="/api/v1",
    )

    assert [(finding.method, finding.full_path) for finding in scan.findings] == [
        ("get", "/api/v1/auth/sessions")
    ]
    assert scan.checked_paths == {"/api/v1/auth/login", "/api/v1/auth/sessions"}


def test_unmounted_router_is_skipped_and_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Роутер, не подключённый агрегатором, недостижим: не нарушение, но виден в отчёте."""
    monkeypatch.setattr(gate, "_module_name", lambda file: AUTH_MODULE)
    target = tmp_path / "endpoints.py"
    target.write_text(
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n"
        "@router.get('/profile')\n"
        "def profile() -> None: ...\n",
        encoding="utf-8",
    )

    scan = gate._scan_file(target, PUBLIC, includes={("src.other", "router"): ("",)})

    assert scan.findings == []
    assert scan.unmounted == {"router"}


def test_routes_on_any_router_object_are_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Роутер — любой объект APIRouter(...): маршруты на ``plugins_router`` тоже проверяются."""
    monkeypatch.setattr(gate, "_module_name", lambda file: AUTH_MODULE)
    target = tmp_path / "endpoints.py"
    target.write_text(
        "from fastapi import APIRouter\n"
        "plugins_router = APIRouter()\n"
        "@plugins_router.get('/inventory')\n"
        "def inventory() -> None: ...\n",
        encoding="utf-8",
    )
    includes = {(AUTH_MODULE, "plugins_router"): ("/plugins",)}

    scan = gate._scan_file(target, PUBLIC, includes=includes, api_prefix="/api/v1")

    assert [finding.full_path for finding in scan.findings] == [
        "/api/v1/plugins/inventory"
    ]


def test_missing_aggregator_is_an_error_not_a_green_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Без агрегатора проверять нечего: гейт падает, а не сообщает пустой успех."""
    monkeypatch.chdir(gate.REPO_ROOT)

    result = CliRunner().invoke(
        gate.app, ["--strict", "--routers", "does-not-exist/routers.py"]
    )

    assert result.exit_code == 1, result.output


def test_allowlisted_full_path_is_not_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Исключение из allowlist снимает нарушение; путь остаётся в проверенных."""
    monkeypatch.setattr(gate, "_module_name", lambda file: AUTH_MODULE)
    source = (
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n"
        "@router.post('/acs')\n"
        "def acs() -> None: ...\n"
        "@router.get('/other')\n"
        "def other() -> None: ...\n"
    )
    target = tmp_path / "endpoints.py"
    target.write_text(source, encoding="utf-8")

    scan = gate._scan_file(
        target,
        PUBLIC,
        includes={(AUTH_MODULE, "router"): ("/auth/saml",)},
        api_prefix="/api/v1",
        allow=frozenset({"/api/v1/auth/saml/acs"}),
    )

    assert [finding.full_path for finding in scan.findings] == [
        "/api/v1/auth/saml/other"
    ]


def test_allowlist_file_is_parsed(tmp_path: Path) -> None:
    """Формат ``полный путь  # причина``; комментарии и пустые строки пропускаются."""
    path = tmp_path / "allowlist.txt"
    path.write_text(
        "# комментарий\n\n/api/v1/a  # причина A\n/api/v1/b\n", encoding="utf-8"
    )

    assert gate.load_allowlist(path) == {"/api/v1/a": "причина A", "/api/v1/b": ""}


def test_public_prefixes_mirror_runtime_allowlist() -> None:
    """Список публичных префиксов гейта совпадает с allowlist AuthRequiredMiddleware."""
    from src.backend.entrypoints.middlewares.auth_required import (
        DEFAULT_PUBLIC_PATH_PREFIXES,
    )

    assert gate.DEFAULT_PUBLIC_PREFIXES == DEFAULT_PUBLIC_PATH_PREFIXES


def test_repo_has_no_unprotected_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    """На текущем репозитории гейт в режиме --strict зелёный."""
    monkeypatch.chdir(gate.REPO_ROOT)

    result = CliRunner().invoke(gate.app, ["--strict"])

    assert result.exit_code == 0, result.output
