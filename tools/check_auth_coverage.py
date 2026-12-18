#!/usr/bin/env python3
"""Линтер auth-покрытия endpoints (V7): явная auth-зависимость или публичный путь.

Гарантирует, что каждый маршрут, зарегистрированный декоратором
``@<router>.<method>("...")`` в ``entrypoints/api`` (роутер — объект
``APIRouter(...)`` модуля или ``app``), либо защищён явной auth-зависимостью,
либо лежит на публичном пути.

1. Явная зависимость — ``dependencies=[...]`` на декораторе маршрута или на
   самом ``APIRouter(dependencies=[...])`` (в том числе через константу
   модуля: ``_ADMIN_GUARD = Depends(require_admin(...))``) с выражением,
   упоминающим одну из ``REQUIRE_AUTH_NAMES``. Guard роутера защищает все его
   маршруты и не распространяется на другие роутеры файла.
2. Публичный путь — полный путь маршрута начинается с одного из
   ``DEFAULT_PUBLIC_PREFIXES``. Полный путь складывается из префикса API,
   префикса ``include_router`` в агрегаторе (``routers.py``), ``prefix``
   роутера и пути декоратора.

``DEFAULT_PUBLIC_PREFIXES`` повторяет allowlist ``AuthRequiredMiddleware``
(``DEFAULT_PUBLIC_PATH_PREFIXES``): маршрут, публичный для гейта, должен быть
публичным и в рантайме; расхождение ловит тест. Роутеры, не подключённые
агрегатором, недостижимы и не проверяются (перечисляются в выводе). Отсутствие
агрегатора — ошибка гейта, а не пустой результат.

Исключения с открытым долгом — ``tools/check_auth_coverage_allowlist.txt``:
полный путь и причина. Устаревшие записи (маршрут стал защищён или исчез)
гейт выводит отдельным списком.

V7 defense-in-depth: даже если разработчик забыл require_auth,
:class:`AuthRequiredMiddleware` блокирует запрос. Этот линтер гарантирует,
что **разработчик** явно описывает auth-намерение вместо неявной зависимости
от middleware.

Гейт статический: не видит guard родительского роутера
(``include_router(dependencies=[...])``) и маршруты, зарегистрированные
без декоратора (``ActionRouterBuilder``).

Запуск::

    python tools/check_auth_coverage.py [--strict]

Поведение:
* без ``--strict``: выводит warning список, exit 0;
* со ``--strict``: при наличии нарушений exit 1 (CI gate).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

ROUTER_DECORATOR_METHODS = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "options"}
)
REQUIRE_AUTH_NAMES = frozenset(
    {
        "require_auth",
        "require_api_key",
        "require_admin",
        "verify_admin",
        "require_permission",
    }
)
#: Зеркало ``DEFAULT_PUBLIC_PATH_PREFIXES`` из
#: ``src/backend/entrypoints/middlewares/auth_required.py`` (тест сверяет списки).
DEFAULT_PUBLIC_PREFIXES = (
    "/health",
    "/healthz",
    "/health/live",
    "/ready",
    "/readyz",
    "/livez",
    "/metrics",
    "/asyncapi",
    "/api/v1/asyncapi.yaml",
    "/api/v1/asyncapi.json",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/static",
    "/favicon.ico",
    "/api/v1/auth/methods",
    "/api/v1/auth/login",
    "/api/v1/auth/step-up-request",
)
DEFAULT_ROOT = "src/backend/entrypoints/api"
DEFAULT_ROUTERS = "src/backend/entrypoints/api/v1/routers.py"
DEFAULT_API_PREFIX = "/api/v1"
DEFAULT_ALLOWLIST = "tools/check_auth_coverage_allowlist.txt"

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True, slots=True)
class _Finding:
    """Маршрут без явной auth-зависимости, не публичный и не в allowlist."""

    file: Path
    line: int
    method: str
    path: str
    full_path: str
    function: str

    def format(self) -> str:
        return (
            f"{self.file}:{self.line} {self.method.upper()} {self.full_path} "
            f"(handler={self.function})"
        )


@dataclass(slots=True)
class _Scan:
    """Результат разбора файла: нарушения, все проверенные пути, неподключённые роутеры."""

    findings: list[_Finding] = field(default_factory=list)
    checked_paths: set[str] = field(default_factory=set)
    unmounted: set[str] = field(default_factory=set)


def _is_router_decorator(
    node: ast.expr, router_names: set[str]
) -> Optional[tuple[str, Optional[str]]]:
    """Возвращает (method, path) если ``node`` это ``@<router>.<method>(...)``.

    ``path`` извлекается из позиционного аргумента (строковая константа).
    Роутер — переменная из ``router_names``.
    """
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if not isinstance(func, ast.Attribute):
        return None
    if not isinstance(func.value, ast.Name):
        return None
    if func.value.id not in router_names:
        return None
    method = func.attr.lower()
    if method not in ROUTER_DECORATOR_METHODS:
        return None
    path: Optional[str] = None
    if node.args and isinstance(node.args[0], ast.Constant):
        if isinstance(node.args[0].value, str):
            path = node.args[0].value
    return method, path


def _has_auth_dependency(call: ast.Call) -> bool:
    for kw in call.keywords:
        if kw.arg != "dependencies":
            continue
        if not isinstance(kw.value, (ast.List, ast.Tuple)):
            continue
        for elt in kw.value.elts:
            if _expr_mentions_auth(elt):
                return True
    return False


def _expr_mentions_auth(expr: ast.expr) -> bool:
    """True если AST-выражение упоминает один из ``REQUIRE_AUTH_NAMES``."""
    for sub in ast.walk(expr):
        if isinstance(sub, ast.Name) and sub.id in REQUIRE_AUTH_NAMES:
            return True
        if isinstance(sub, ast.Attribute) and sub.attr in REQUIRE_AUTH_NAMES:
            return True
    return False


def _path_is_public(path: str, prefixes: tuple[str, ...]) -> bool:
    for prefix in prefixes:
        if path == prefix or path.startswith(prefix + "/"):
            return True
    return False


def _join(*parts: str) -> str:
    """Склеивает сегменты пути: слэш в начале, без слэша в конце."""
    segments = [part.strip("/") for part in parts if part.strip("/")]
    return "/" + "/".join(segments) if segments else "/"


def _assigned_names(node: ast.stmt) -> list[str]:
    """Имена, которым присваивается значение в module-level ``x = ...`` / ``x: T = ...``."""
    if isinstance(node, ast.Assign):
        return [target.id for target in node.targets if isinstance(target, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return [node.target.id]
    return []


def _is_name_or_attr(expr: ast.expr, names: set[str]) -> bool:
    """Выражение — это ``name`` или ``obj.name`` из ``names``."""
    if isinstance(expr, ast.Name):
        return expr.id in names
    if isinstance(expr, ast.Attribute):
        return expr.attr in names
    return False


def _decorator_router_name(dec: ast.Call) -> Optional[str]:
    """Имя объекта, на котором вызван декоратор: ``@router.get(...)`` → ``router``."""
    func = dec.func
    if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Name):
        return None
    return func.value.id


def _router_level_guards(tree: ast.AST) -> set[str]:
    """Имена роутеров с guard на уровне ``APIRouter(dependencies=[...])``.

    Guard — выражение, упоминающее ``REQUIRE_AUTH_NAMES``, либо константа
    модуля, которой такое выражение присвоено
    (``_ADMIN_GUARD = Depends(require_admin(...))``). Guard защищает все
    маршруты своего роутера и не распространяется на другие роутеры файла.
    """
    body = getattr(tree, "body", [])
    auth_consts: set[str] = set()
    guarded: set[str] = set()
    for node in body:
        value = getattr(node, "value", None)
        if value is None:
            continue
        if _expr_mentions_auth(value):
            auth_consts.update(_assigned_names(node))
        if not (
            isinstance(value, ast.Call) and _is_name_or_attr(value.func, {"APIRouter"})
        ):
            continue
        if any(
            isinstance(kw.value, (ast.List, ast.Tuple))
            and any(
                _expr_mentions_auth(elt) or _is_name_or_attr(elt, auth_consts)
                for elt in kw.value.elts
            )
            for kw in value.keywords
            if kw.arg == "dependencies"
        ):
            guarded.update(_assigned_names(node))
    return guarded


def _router_prefixes(tree: ast.AST) -> dict[str, str]:
    """Имя роутера → ``prefix`` из ``APIRouter(prefix=...)`` (без prefix — пустая строка)."""
    prefixes: dict[str, str] = {}
    for node in getattr(tree, "body", []):
        value = getattr(node, "value", None)
        if not (
            isinstance(value, ast.Call) and _is_name_or_attr(value.func, {"APIRouter"})
        ):
            continue
        prefix = next(
            (
                kw.value.value
                for kw in value.keywords
                if kw.arg == "prefix"
                and isinstance(kw.value, ast.Constant)
                and isinstance(kw.value.value, str)
            ),
            "",
        )
        prefixes.update(dict.fromkeys(_assigned_names(node), prefix))
    return prefixes


def include_prefixes(routers_path: Path) -> dict[tuple[str, str], tuple[str, ...]]:
    """Префиксы ``include_router`` агрегатора: ``(модуль, имя роутера)`` → префиксы.

    Модуль и исходное имя берутся из ``from <module> import router as <alias>``.
    """
    if not routers_path.exists():
        return {}
    tree = ast.parse(routers_path.read_text(encoding="utf-8"))
    origins: dict[str, tuple[str, str]] = {}
    prefixes: dict[tuple[str, str], list[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                origins[alias.asname or alias.name] = (node.module, alias.name)
            continue
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "include_router"
            and node.args
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id in origins
        ):
            continue
        prefix = next(
            (
                kw.value.value
                for kw in node.keywords
                if kw.arg == "prefix"
                and isinstance(kw.value, ast.Constant)
                and isinstance(kw.value.value, str)
            ),
            "",
        )
        prefixes.setdefault(origins[node.args[0].id], []).append(prefix)
    return {key: tuple(value) for key, value in prefixes.items()}


def _module_name(file: Path) -> Optional[str]:
    """Имя модуля по пути к файлу; вне репозитория — ``None``."""
    try:
        relative = file.resolve().relative_to(REPO_ROOT)
    except ValueError:
        return None
    return ".".join(relative.with_suffix("").parts)


def _include_options(
    includes: Optional[dict[tuple[str, str], tuple[str, ...]]],
    module: Optional[str],
    router_name: Optional[str],
) -> Optional[tuple[str, ...]]:
    """Префиксы, с которыми роутер подключён к API.

    ``None`` — роутер не подключён (недостижим). Файл вне репозитория или
    разбор без агрегатора даёт один пустой префикс.
    """
    if includes is None or module is None or router_name == "app":
        return ("",)
    return includes.get((module, router_name or ""))


def load_allowlist(path: Path) -> dict[str, str]:
    """Читает allowlist: ``полный путь  # причина`` → ``{путь: причина}``."""
    if not path.exists():
        return {}
    entries: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        route_path, _, reason = stripped.partition("#")
        entries[route_path.strip()] = reason.strip()
    return entries


def _scan_file(
    file: Path,
    prefixes: tuple[str, ...],
    *,
    includes: Optional[dict[tuple[str, str], tuple[str, ...]]] = None,
    api_prefix: str = "",
    allow: frozenset[str] = frozenset(),
) -> _Scan:
    try:
        tree = ast.parse(file.read_text(encoding="utf-8"))
    except SyntaxError:
        return _Scan()
    guarded_routers = _router_level_guards(tree)
    router_prefixes = _router_prefixes(tree)
    router_names = set(router_prefixes) | {"app"}
    module = _module_name(file)
    scan = _Scan()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            match = _is_router_decorator(dec, router_names)
            if match is None:
                continue
            method, path = match
            if path is None:
                continue
            assert isinstance(dec, ast.Call)  # noqa: S101
            router_name = _decorator_router_name(dec)
            if router_name in guarded_routers or _has_auth_dependency(dec):
                continue
            include_options = _include_options(includes, module, router_name)
            if include_options is None:
                scan.unmounted.add(router_name or "")
                continue
            full_paths = tuple(
                _join(
                    api_prefix,
                    include,
                    router_prefixes.get(router_name or "", ""),
                    path,
                )
                for include in include_options
            )
            scan.checked_paths.update(full_paths)
            if any(
                _path_is_public(full, prefixes) or full in allow for full in full_paths
            ):
                continue
            scan.findings.append(
                _Finding(
                    file=file,
                    line=dec.lineno,
                    method=method,
                    path=path,
                    full_path=full_paths[0],
                    function=node.name,
                )
            )
    return scan


app = typer.Typer(
    name="check_auth_coverage",
    help="Auth coverage linter: каждый endpoint либо явно auth-protected, либо public-allowlisted.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()
console_err = Console(stderr=True, style="red")


@app.command()
def main(
    root: str = typer.Option(
        DEFAULT_ROOT, "--root", help="Корень поиска endpoint-файлов"
    ),
    routers: str = typer.Option(
        DEFAULT_ROUTERS,
        "--routers",
        help="Агрегатор с include_router (префиксы подключения)",
    ),
    api_prefix: str = typer.Option(
        DEFAULT_API_PREFIX, "--api-prefix", help="Префикс API"
    ),
    allowlist: str = typer.Option(
        DEFAULT_ALLOWLIST, "--allowlist", help="Исключения: полный путь + причина"
    ),
    strict: bool = typer.Option(
        False, "--strict", help="Выйти с кодом 1 при наличии нарушений (CI gate)"
    ),
) -> None:
    """CLI-entrypoint (typer)."""
    root_path = Path(root)
    if not root_path.exists():
        console_err.print(
            f"[red]check_auth_coverage: путь {root_path} не существует[/red]"
        )
        raise typer.Exit(1)

    includes = include_prefixes(Path(routers))
    if not includes:
        console_err.print(
            f"[red]check_auth_coverage: агрегатор {routers} не найден или не "
            "подключает ни один роутер — проверять нечего, гейт не может быть зелёным[/red]"
        )
        raise typer.Exit(1)
    allow = frozenset(load_allowlist(Path(allowlist)))
    findings: list[_Finding] = []
    checked_paths: set[str] = set()
    unmounted: set[str] = set()
    for file in sorted(root_path.rglob("*.py")):
        scan = _scan_file(
            file,
            DEFAULT_PUBLIC_PREFIXES,
            includes=includes,
            api_prefix=api_prefix,
            allow=allow,
        )
        findings.extend(scan.findings)
        checked_paths.update(scan.checked_paths)
        unmounted.update(scan.unmounted)

    if unmounted:
        console.print(
            f"[yellow]Не подключены агрегатором (не проверялись): "
            f"{', '.join(sorted(unmounted))}[/yellow]"
        )
    stale = sorted(allow - checked_paths)
    if stale:
        console.print(
            f"[yellow]Устаревшие записи allowlist: {', '.join(stale)}[/yellow]"
        )

    if not findings:
        console.print(
            f"[bold green]✓[/bold green] check_auth_coverage: OK "
            f"(исключений в allowlist: {len(allow & checked_paths)})"
        )
        raise typer.Exit(0)

    console_err.print(
        f"[bold red]✗ check_auth_coverage: найдено {len(findings)} endpoint(ов) "
        f"без явной auth-зависимости:[/bold red]"
    )
    table = Table(show_header=True, header_style="bold red")
    table.add_column("File", style="cyan")
    table.add_column("Line", style="yellow", justify="right")
    table.add_column("Method", style="magenta")
    table.add_column("Path", style="red")
    table.add_column("Handler", style="green")
    for f in findings:
        table.add_row(
            str(f.file), str(f.line), f.method.upper(), f.full_path, f.function
        )
    console_err.print(table)
    raise typer.Exit(1 if strict else 0)


if __name__ == "__main__":
    app()
