"""Генерация блока «текущие метрики» в README из кода.

Зачем
----
README содержал inline-число ``ActionHandlerRegistry (109 actions)``, которое
разошлось с фактическим runtime-значением. Ручные метрики в документации
устаревают молча: их никто не пересчитывает и ничто не проверяет.

Этот инструмент решает обе проблемы:

* ``--write`` пересчитывает метрики и перезаписывает блок между маркерами
  ``<!-- BEGIN GENERATED METRICS -->`` / ``<!-- END GENERATED METRICS -->``;
* ``--check`` (по умолчанию) ничего не пишет и возвращает exit 1, если блок
  разошёлся с кодом — то есть пригоден как CI-гейт против повторного
  устаревания.

Каждая метрика берётся из фактического состояния, а не из документации:

===========================  ==================================================
Метрика                      Источник
===========================  ==================================================
HEAD                         ``git rev-parse HEAD``
action count                 ``ActionHandlerRegistry.list_actions()``
                             после ``create_app()`` — регистрация действий
                             происходит в startup-фазах, до него реестр пуст
DSL route count              ``RouteRegistry.list_routes()``
protocol count               число протокольных entrypoint-пакетов
                             (исключаются ``middlewares``/``dependencies``/
                             приватные модули)
middleware count             длина ``app.user_middleware`` — фактический стек
OpenAPI paths/schemas        ``app.openapi()``
test count                   ``pytest --collect-only -q`` (последняя строка)
coverage threshold           ``[tool.coverage.report] fail_under`` в pyproject
layer baseline               вывод ``tools/check_layers.py``
===========================  ==================================================

Использование::

    uv run python tools/generate_current_metrics.py --write
    uv run python tools/generate_current_metrics.py --check
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
README = PROJECT_ROOT / "README.md"

BEGIN_MARKER = "<!-- BEGIN GENERATED METRICS -->"
END_MARKER = "<!-- END GENERATED METRICS -->"

#: Пакеты entrypoints, не являющиеся самостоятельными протоколами.
_NON_PROTOCOL_PACKAGES = {"middlewares", "dependencies", "__pycache__"}


def _git(*args: str) -> str:
    """Выполнить git-команду и вернуть stdout без пробелов.

    Args:
        args: аргументы git.

    Returns:
        stdout команды или пустая строка при ошибке.

    """
    git_bin = shutil.which("git")
    if git_bin is None:
        return ""
    try:
        proc = subprocess.run(  # noqa: S603 — фиксированный список аргументов, shell=False
            [git_bin, *args],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except OSError, subprocess.SubprocessError:
        return ""


def _protocol_packages() -> list[str]:
    """Перечислить протокольные пакеты entrypoints.

    Returns:
        Отсортированные имена пакетов-протоколов.

    """
    base = PROJECT_ROOT / "src" / "backend" / "entrypoints"
    if not base.is_dir():
        return []
    return sorted(
        p.name
        for p in base.iterdir()
        if p.is_dir()
        and p.name not in _NON_PROTOCOL_PACKAGES
        and not p.name.startswith("_")
        and not p.name.startswith(".")
    )


def _pytest_count() -> str:
    """Получить количество собранных тестов.

    Returns:
        Строка вида ``20679 tests collected`` либо ``unavailable``.

    """
    try:
        proc = subprocess.run(  # noqa: S603 — литеральный argv, shell=False
            [
                sys.executable,
                "-m",
                "pytest",
                "--collect-only",
                "-q",
                "--no-header",
                "-p",
                "no:cacheprovider",
            ],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=1800,
        )
    except OSError, subprocess.SubprocessError:
        return "unavailable"
    for line in reversed(proc.stdout.strip().splitlines()):
        if "collected" in line:
            match = re.search(r"(\d+)\s+tests?\s+collected", line)
            if match:
                return match.group(1)
        if "error" in line.lower():
            return f"COLLECTION_ERROR: {line.strip()}"
    return "unavailable"


def _coverage_threshold() -> str:
    """Извлечь порог покрытия из pyproject.

    Returns:
        Значение ``fail_under`` или ``unset``.

    """
    text = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r"fail_under\s*=\s*([0-9.]+)", text)
    return match.group(1) if match else "unset"


def _layer_baseline() -> str:
    """Получить строку baseline слоёв из канонического гейта.

    Returns:
        Строка вида ``0 новых / 22 legacy`` либо ``unavailable``.

    """
    try:
        proc = subprocess.run(  # noqa: S603 — литеральный argv, shell=False
            [sys.executable, str(PROJECT_ROOT / "tools" / "check_layers.py")],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=600,
        )
    except OSError, subprocess.SubprocessError:
        return "unavailable"
    for line in proc.stdout.splitlines():
        if "Нарушений" in line:
            return line.strip()
    return "unavailable"


def _static_route_packages() -> int:
    """Подсчитать число static route-пакетов на диске.

    Static route-пакет = директория в ``routes/<name>/`` с манифестом
    ``route.toml``. Это отличается от ``dsl_route_count`` (runtime
    зарегистрированных маршрутов после ``create_app()``): static
    packages могут существовать на диске, но не загружаться, если
    не вызван ``RouteLoader``.

    P1 (2026-10-15): audit asks явно разделить эти две метрики,
    чтобы ``DSL-маршрутов = 0`` не вводил в заблуждение относительно
    реального наличия route-пакетов.

    Returns:
        Число static route-пакетов с валидным manifest.

    """
    routes_dir = PROJECT_ROOT / "routes"
    if not routes_dir.is_dir():
        return 0
    count = 0
    for entry in routes_dir.iterdir():
        if not entry.is_dir() or entry.name.startswith(("_", ".")):
            continue
        if (entry / "route.toml").is_file():
            count += 1
    return count


def _plugin_metrics() -> dict[str, object]:
    """Собрать метрики плагинов (детерминированные: состав extensions/).

    Returns:
        Словарь с числом обнаруженных манифестов и загруженных плагинов.
    """
    result: dict[str, object] = {"plugin_manifests": "n/a", "plugins_loaded": "n/a"}
    try:
        extensions_dir = Path(
            os.environ.get("EXTENSIONS_DIR", PROJECT_ROOT / "extensions")
        )
        if extensions_dir.is_dir():
            result["plugin_manifests"] = len(list(extensions_dir.rglob("plugin.toml")))
    except Exception as exc:  # noqa: BLE001 — метрики не должны ронять инструмент
        result["plugin_error"] = f"{type(exc).__name__}: {exc}"
    return result


def _loaded_plugins(app: object) -> dict[str, object]:
    """Число загруженных плагинов — только у ЗАПУЩЕННОГО приложения.

    PluginLoader требует явного DI или ``app.state.plugin_loader``, который
    выставляется в startup-фазе. У собранного (``create_app()``) приложения
    загрузчика ещё нет — это и есть разница между «собранное» и «запущенное».

    Args:
        app: Приложение (может быть ``None``).

    Returns:
        Словарь с числом загруженных плагинов либо ``n/a`` с причиной.
    """
    state = getattr(app, "state", None)
    loader = getattr(state, "plugin_loader", None)
    if loader is None:
        return {
            "plugins_loaded": "n/a",
            "plugins_loaded_note": "загрузчик появляется только после startup",
        }
    try:
        return {"plugins_loaded": len(loader.loaded())}
    except Exception as exc:  # noqa: BLE001 — метрики не должны ронять инструмент
        return {
            "plugins_loaded": "n/a",
            "plugins_loaded_error": f"{type(exc).__name__}: {exc}",
        }


def _lifespan_metrics(app: object) -> dict[str, object]:
    """Посчитать startup/shutdown-хуки lifespan зарегистрированного приложения.

    Это «сколько фаз запуска приложение обещает выполнить», а не «сколько
    памяти они съедят» — измеряется без запуска lifespan, поэтому детерминировано.

    Args:
        app: Приложение, собранное ``create_app()``.

    Returns:
        Словарь с числом startup/shutdown-хуков.
    """
    router = getattr(app, "router", None)
    if router is None:
        return {"lifespan": "n/a", "lifespan_startup_handlers": "n/a"}
    custom = getattr(router, "lifespan_context", None) is not None
    return {
        "lifespan": "custom" if custom else "default",
        "lifespan_startup_handlers": len(getattr(router, "on_startup", []) or []),
        "lifespan_shutdown_handlers": len(getattr(router, "on_shutdown", []) or []),
    }


def _environment_metrics() -> dict[str, object]:
    """Собрать окруженческие метрики (зависят от машины — только для --json).

    Returns:
        Словарь с профилем развёртывания и числом включённых фич-флагов.
    """
    result: dict[str, object] = {
        "deployment_profile": "n/a",
        "enabled_features": "n/a",
        "feature_flags_total": "n/a",
    }
    try:
        from src.backend.core.config.profile import get_active_profile

        result["deployment_profile"] = str(get_active_profile())
    except Exception as exc:  # noqa: BLE001 — метрики не должны ронять инструмент
        result["profile_error"] = f"{type(exc).__name__}: {exc}"
    try:
        from src.backend.core.config.features import feature_flags

        flags = [f for f in type(feature_flags).model_fields]
        result["feature_flags_total"] = len(flags)
        result["enabled_features"] = sum(
            1 for name in flags if bool(getattr(feature_flags, name, False) is True)
        )
    except Exception as exc:  # noqa: BLE001 — метрики не должны ронять инструмент
        result["features_error"] = f"{type(exc).__name__}: {exc}"
    return result


def _started_app_metrics(timeout: float = 90.0) -> dict[str, object]:
    """Измерить приложение ПОСЛЕ выполнения ASGI lifespan.

    ``create_app()`` собирает приложение, но не запускает его: lifespan
    (БД, кэш, планировщик) выполняется уже при старте сервера. Поэтому
    «runtime»-метрики собранного приложения не равны метрикам запущенного.
    Чтобы не блокировать инструмент (lifespan может поднимать инфраструктуру
    или висеть), замер идёт в отдельном процессе с жёстким таймаутом.

    Args:
        timeout: Таймаут подпроцесса, секунды.

    Returns:
        Словарь с признаком успеха, числом маршрутов/действий и ошибкой.
    """
    script = (
        "import asyncio, json\n"
        "from src.backend.plugins.composition.app_factory import create_app\n"
        "from src.backend.dsl.commands.registry import action_handler_registry\n"
        "from src.backend.dsl.registry import route_registry\n"
        "async def main():\n"
        "    app = create_app()\n"
        "    async with app.router.lifespan_context(app):\n"
        "        print(json.dumps({\n"
        "            'routes': len(route_registry.list_routes()),\n"
        "            'actions': len(action_handler_registry.list_actions()),\n"
        "        }))\n"
        "asyncio.run(main())\n"
    )
    try:
        proc = subprocess.run(  # noqa: S603 — фиксированная команда
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=PROJECT_ROOT,
        )
    except subprocess.TimeoutExpired:
        return {"started": False, "error": f"таймаут {timeout:.0f} с на lifespan"}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"started": False, "error": f"{type(exc).__name__}: {exc}"}
    if proc.returncode != 0:
        return {
            "started": False,
            "error": (proc.stderr or "").strip()[-300:] or "lifespan не завершился",
        }
    for line in reversed(proc.stdout.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                payload = json.loads(line)
            except ValueError:
                continue
            return {"started": True, **payload}
    return {"started": False, "error": "не удалось разобрать ответ подпроцесса"}


def collect_metrics() -> dict[str, object]:
    """Собрать все метрики из фактического состояния кода.

    Returns:
        Словарь метрик.

    """
    metrics: dict[str, object] = {
        "HEAD": _git("rev-parse", "HEAD"),
        "protocol_count": len(_protocol_packages()),
        "protocols": _protocol_packages(),
        "coverage_fail_under": _coverage_threshold(),
        "layer_baseline": _layer_baseline(),
        "test_count": _pytest_count(),
        "static_route_packages": _static_route_packages(),
    }

    actions = routes = middleware = paths = schemas = "n/a"
    app = None
    try:
        from src.backend.plugins.composition.app_factory import create_app

        app = create_app()
        from src.backend.dsl.commands.registry import action_handler_registry
        from src.backend.dsl.registry import route_registry

        actions = len(action_handler_registry.list_actions())
        routes = len(route_registry.list_routes())
        middleware = len(app.user_middleware)
        openapi = app.openapi()
        paths = len(openapi.get("paths", {}))
        schemas = len(openapi.get("components", {}).get("schemas", {}))
    except Exception as exc:  # noqa: BLE001 — метрики не должны ронять инструмент
        metrics["runtime_error"] = f"{type(exc).__name__}: {exc}"

    metrics["action_count"] = actions
    metrics["dsl_route_count"] = routes
    metrics["middleware_count"] = middleware
    metrics["openapi_paths"] = paths
    metrics["openapi_schemas"] = schemas
    metrics.update(_plugin_metrics())
    metrics.update(_loaded_plugins(locals().get("app")))
    metrics.update(_lifespan_metrics(locals().get("app")))
    metrics.update(_environment_metrics())
    return metrics


def render_block(metrics: dict[str, object]) -> str:
    """Отрисовать блок метрик для README.

    Args:
        metrics: Собранные метрики.

    Returns:
        Текст блока между маркерами.

    """
    generated_at = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
    head = str(metrics.get("HEAD", "n/a"))[:12]
    protocols = ", ".join(metrics.get("protocols", []) or [])  # type: ignore[arg-type]
    lines = [
        BEGIN_MARKER,
        "",
        "<!-- СГЕНЕРИРОВАНО: `uv run python tools/generate_current_metrics.py --write`.",
        "     Проверка актуальности (CI-гейт): "
        "`... --check` → exit 1 при расхождении с кодом.",
        "     Правьте код, а не этот блок. -->",
        "",
        f"**Снимок кода:** `{head}` · сгенерировано {generated_at}",
        "",
        "| Метрика | Значение | Источник |",
        "|---|---:|---|",
        f"| HEAD | `{head}` | `git rev-parse HEAD` |",
        f"| Actions (после create_app) | {metrics.get('action_count')} | "
        "`ActionHandlerRegistry.list_actions()` после `create_app()` "
        "(без ASGI lifespan — см. `--json`) |",
        f"| DSL-маршрутов (runtime) после create_app | {metrics.get('dsl_route_count')} | "
        "`RouteRegistry.list_routes()` после `create_app()` "
        "(без ASGI lifespan — см. `--json`) |",
        f"| Плагинов загружено | {metrics.get('plugins_loaded')} | "
        f"манифестов в extensions/: {metrics.get('plugin_manifests')} |",
        f"| Lifespan | {metrics.get('lifespan')} "
        f"({metrics.get('lifespan_startup_handlers')} startup / "
        f"{metrics.get('lifespan_shutdown_handlers')} shutdown) | "
        "`app.router.lifespan_context` / `on_startup` / `on_shutdown` |",
        f"| Route-пакетов (static) | {metrics.get('static_route_packages')} | "
        "`routes/<name>/route.toml` на диске |",
        f"| Протоколов | {metrics.get('protocol_count')} | "
        f"пакеты entrypoints: {protocols} |",
        f"| Middleware в стеке | {metrics.get('middleware_count')} | "
        "`len(app.user_middleware)` |",
        f"| OpenAPI paths / schemas | {metrics.get('openapi_paths')} / "
        f"{metrics.get('openapi_schemas')} | `app.openapi()` |",
        f"| Тестов собрано | {metrics.get('test_count')} | "
        "`pytest --collect-only -q` |",
        f"| Порог покрытия | {metrics.get('coverage_fail_under')}% | "
        "`[tool.coverage.report] fail_under` |",
        f"| Layer baseline | {metrics.get('layer_baseline')} | "
        "`tools/check_layers.py` |",
        "",
    ]
    if metrics.get("runtime_error"):
        lines += [
            f"> ⚠️ Метрики времени выполнения недоступны: "
            f"`{metrics['runtime_error']}` — вероятно, требуется окружение "
            "(переменные БД/Redis). Числа выше тогда неполны.",
            "",
        ]
    lines.append(END_MARKER)
    return "\n".join(lines)


def _current_block(text: str) -> str | None:
    """Извлечь текущий сгенерированный блок из README.

    Args:
        text: содержимое README.

    Returns:
        Текст блока или ``None``, если маркеров нет.

    """
    match = re.search(
        rf"{re.escape(BEGIN_MARKER)}.*?{re.escape(END_MARKER)}", text, re.S
    )
    return match.group(0) if match else None


def main(argv: list[str] | None = None) -> int:
    """Точка входа CLI.

    Args:
        argv: аргументы командной строки.

    Returns:
        0 при успехе, 1 при расхождении блока с кодом (``--check``).

    """
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="перезаписать блок в README")
    mode.add_argument(
        "--check", action="store_true", help="только проверить актуальность (CI-гейт)"
    )
    mode.add_argument("--json", action="store_true", help="вывести метрики в JSON")
    parser.add_argument(
        "--started",
        action="store_true",
        help=(
            "в режиме --json дополнительно измерить приложение ПОСЛЕ ASGI "
            "lifespan (в отдельном процессе, с таймаутом)"
        ),
    )
    args = parser.parse_args(argv)

    # Вывод приложения (structlog пишет в stdout) не должен попадать в stdout
    # инструмента: в режиме --json stdout — это машинно-читаемый JSON.
    with contextlib.redirect_stdout(sys.stderr):
        metrics = collect_metrics()

    if args.json:
        if args.started:
            metrics["started_app"] = _started_app_metrics()
        print(json.dumps(metrics, ensure_ascii=False, indent=2, default=str))
        return 0

    block = render_block(metrics)
    text = README.read_text(encoding="utf-8")
    existing = _current_block(text)

    if args.write:
        if existing is None:
            print(
                "Маркеры не найдены в README — вставьте блок вручную:\n"
                f"{BEGIN_MARKER}\n...\n{END_MARKER}",
                file=sys.stderr,
            )
            return 2
        README.write_text(text.replace(existing, block, 1), encoding="utf-8")
        print(
            f"README обновлён: {metrics.get('action_count')} actions, "
            f"{metrics.get('test_count')} тестов"
        )
        return 0

    # По умолчанию и при --check — проверка.
    if existing is None:
        print(
            f"В README нет сгенерированного блока метрик ({BEGIN_MARKER} не найден).",
            file=sys.stderr,
        )
        return 1

    fresh = _strip_volatile(block)
    stale_stripped = _strip_volatile(existing)
    if fresh != stale_stripped:
        print(
            "Сгенерированный блок метрик в README устарел.\n"
            "Исправить: uv run python tools/generate_current_metrics.py --write",
            file=sys.stderr,
        )
        print("--- в README ---", file=sys.stderr)
        print(stale_stripped, file=sys.stderr)
        print("--- из кода ---", file=sys.stderr)
        print(fresh, file=sys.stderr)
        return 1

    print("Метрики README актуальны.")
    return 0


def _strip_volatile(block: str) -> str:
    """Убрать нестабильные части блока для сравнения.

    Нестабильны два поля, и оба меняются сами по себе, без изменения кода:

    * метка времени генерации — ``· сгенерировано <ts>``;
    * SHA коммита — ``git rev-parse HEAD``, попадающий и в строку
      «Снимок кода», и в строку таблицы ``| HEAD |``.

    SHA принципиально нельзя сравнивать: README — коммитируемый файл,
    поэтому любой коммит, включающий перегенерированный блок, меняет
    ``HEAD`` и роняет ``--check`` (F-MD1). Без исключения SHA гейт
    был бы зелёным только на незакоммиченном README.

    Args:
        block: текст блока.

    Returns:
        блок без метки времени и без SHA коммита.

    """
    stripped = re.sub(r"· сгенерировано [^\n|]*", "", block)
    stripped = re.sub(
        r"(\*\*Снимок кода:\*\*\s*`)[0-9a-f]{7,40}(`)", r"\1<volatile>\2", stripped
    )
    return re.sub(r"(\|\s*HEAD\s*\|\s*`)[0-9a-f]{7,40}(`)", r"\1<volatile>\2", stripped)


if __name__ == "__main__":
    raise SystemExit(main())
