"""Path safety utility — защита от path traversal для файловых процессоров.

Проверяет что путь:
- Не содержит '..' (traversal)
- Начинается с allowed префикса (allowlist)
- Не абсолютный путь вне allowed областей

Allowed префиксы конфигурируются в конфиг-системе:
``settings.dsl.allowed_paths`` (секция ``dsl:`` в ``config_profiles/*.yml``).
Env var ``DSL_ALLOWED_PATHS`` (разделитель ``:``) остаётся override'ом
поверх конфига.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.backend.dsl.engine.exchange import Exchange

__all__ = ("PathTraversalError", "guarded_path", "is_path_allowed", "validate_path")


class PathTraversalError(ValueError):
    """Raised when path violates safety rules."""


def _default_allowed_prefixes() -> tuple[str, ...]:
    """Встроенные fallback-префиксы (когда конфиг недоступен)."""
    return (
        "/data/uploads",
        "/data/exports",
        os.path.join(tempfile.gettempdir(), "dsl"),
        "/var/data",
    )


def _get_allowed_prefixes() -> tuple[str, ...]:
    """Читает разрешённые префиксы: env → конфиг → defaults.

    Приоритет источников:
    1. env ``DSL_ALLOWED_PATHS`` (override, разделитель ``:``);
    2. конфиг ``settings.dsl.allowed_paths`` (YAML-профиль);
    3. встроенные defaults (конфиг недоступен).

    Returns:
        Кортеж разрешённых префиксов.

    """
    env = os.environ.get("DSL_ALLOWED_PATHS", "")
    if env:
        prefixes = tuple(p.strip() for p in env.split(":") if p.strip())
        if prefixes:
            return prefixes

    try:
        from src.backend.core.config.settings import settings

        configured = tuple(
            str(p).strip() for p in settings.dsl.allowed_paths if str(p).strip()
        )
    except Exception as exc:  # noqa: BLE001 - конфиг недоступен → defaults
        from src.backend.core.logging import get_logger

        get_logger("dsl.path_safety").warning(
            "allowed_paths: settings unavailable (%s) — fallback to defaults", exc
        )
        configured = ()
    if configured:
        return configured

    return _default_allowed_prefixes()


def validate_path(path: str) -> str:
    """Валидирует путь — raises PathTraversalError при нарушениях.

    Args:
        path: Пользовательский путь (может быть относительный).

    Returns:
        Нормализованный абсолютный путь (resolved).

    Raises:
        PathTraversalError: При попытке path traversal или выхода
            за пределы allowed префиксов.

    """
    if not isinstance(path, str) or not path:
        raise PathTraversalError("Path must be a non-empty string")

    if ".." in path.split("/"):
        raise PathTraversalError(f"Path traversal detected: {path}")

    try:
        resolved = Path(path).resolve(strict=False)
    except (OSError, ValueError) as exc:
        raise PathTraversalError(f"Invalid path '{path}': {exc}") from exc

    resolved_str = str(resolved)
    allowed = _get_allowed_prefixes()
    for prefix in allowed:
        prefix_resolved = str(Path(prefix).resolve())
        if resolved_str == prefix_resolved or resolved_str.startswith(
            prefix_resolved + os.sep
        ):
            return resolved_str

    raise PathTraversalError(
        f"Path '{path}' is outside allowed directories. "
        f"Allowed prefixes: {', '.join(allowed)}"
    )


def is_path_allowed(path: str) -> bool:
    """True, если путь проходит allowlist (без исключения).

    Используется там, где нужно **отфильтровать** результат (например,
    glob-матчи :class:`FileListProcessor`), а не упасть с ошибкой.

    ADR-0390: проверка каждого найденного файла — второй барьер; раньше
    проверялся только статический префикс паттерна, и результат мог
    оказаться вне allowlist (symlink/``..`` внутри паттерна).

    Args:
        path: Путь для проверки.

    Returns:
        ``True`` — путь внутри allowlist, ``False`` — нет.

    """
    try:
        validate_path(path)
    except PathTraversalError:
        return False
    return True


def guarded_path(exchange: Exchange[Any], raw: Any, *, label: str) -> str | None:
    """Провалидировать путь из недоверенного ввода; при нарушении — ``exchange.fail``.

    Единая точка конвенции ``f"{label} blocked: ..."`` для файловых
    процессоров (pdf/word/excel, markitdown, whisper, clip/blip2): путь
    из body — недоверенный ввод, capability-гейт ограничивает только факт
    вызова.

    Args:
        exchange: Текущий exchange (при нарушении помечается failed).
        raw: Значение из body (ожидается str-путь).
        label: Префикс сообщения об ошибке (имя процессора).

    Returns:
        Нормализованный абсолютный путь либо ``None`` (exchange failed).

    """
    try:
        return validate_path(raw)
    except PathTraversalError as exc:
        exchange.fail(f"{label} blocked: {exc}")
        return None
