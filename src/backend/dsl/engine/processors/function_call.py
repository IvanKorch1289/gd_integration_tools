"""DSL processor ``call_function`` (R-V15-6, V21 security — Step 7).

Вызов Python-функции ``module:fn`` напрямую из DSL без обёрток в Action.
Реализует принцип 80/20 (R-V15-6): декларативная часть pipeline + точечная
кастомная Python-логика через ``call_function('module:fn')``.

Безопасность V21:
    * module-whitelist через ``plugin.toml::call_function_modules``
      (валидация на load-time + runtime fallback на ``settings``);
    * capability ``function.call.<module>`` (через :class:`CapabilityGate`,
      если он доступен в ``context``);
    * audit-log каждого вызова (success / error).
"""

from __future__ import annotations

import importlib
import logging
import os
from typing import TYPE_CHECKING, Any, Iterable

from src.backend.core.security.module_whitelist import validate_module_whitelist
from src.backend.dsl.engine.processors.base import BaseProcessor
from src.backend.dsl.registry import processor

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange


__all__ = ("CallFunctionProcessor",)


@processor(
    "call_function",
    namespace="core",
    spec_schema={
        "type": "object",
        "properties": {
            "ref": {
                "type": "string",
                "pattern": r"^[A-Za-z_][A-Za-z0-9_\.]*:[A-Za-z_][A-Za-z0-9_]*$",
            },
            "payload_from": {"type": "string"},
            "result_property": {"type": "string"},
            "inject": {
                "type": "array",
                "items": {
                    "oneOf": [
                        {"type": "string"},
                        {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 2,
                            "maxItems": 2,
                        },
                    ]
                },
            },
        },
        "required": ["ref"],
    },
    capabilities=("function.call",),
    meta={"tier": 1, "category": "integration"},
)
class CallFunctionProcessor(BaseProcessor):
    """Вызов Python-функции ``module:fn``.

    Args:
        ref: ``module.path:function_name``. Модуль валидируется через
            whitelist (``settings.call_function_modules`` или per-plugin
            ``plugin.toml``).
        payload_from: Откуда брать аргументы. По умолчанию ``"body"`` —
            ``exchange.in_message.body``. Поддерживается JMESPath-подобный
            путь ``body.<field>`` или ``properties.<name>``.
        result_property: Имя property для результата.

    """

    def __init__(
        self,
        ref: str,
        *,
        payload_from: str = "body",
        result_property: str = "function_result",
        inject: list[str] | None = None,
        input: str | None = None,  # noqa: A002 — YAML-имя шага (алиас payload_from)
        to: str | None = None,
    ) -> None:
        super().__init__(name=f"call_function:{ref}")
        if ":" not in ref:
            raise ValueError(f"call_function ref must be 'module:fn', got {ref!r}")
        module_name, fn_name = ref.split(":", 1)
        if not module_name or not fn_name:
            raise ValueError(
                f"call_function ref must be non-empty 'module:fn', got {ref!r}"
            )
        self.ref = ref
        self.module_name = module_name
        self.fn_name = fn_name
        # YAML-формы blueprint'ов: ``input`` — источник, ``to`` — приёмник
        # (``body.<field>`` или property)
        self.payload_from = input if input is not None else payload_from
        self.result_property = to if to is not None else result_property
        self._to_body = to is not None and to.startswith("body.")
        self._inject = inject or []

    @staticmethod
    def _is_strict_whitelist() -> bool:
        """K-ARCH-5: strict-режим whitelist.

        Источники (любой True → strict):
            * ENV ``ENVIRONMENT`` ∈ ``{"production", "prod", "staging", "dev_staging"}``
              (D-AUDIT-#20: добавлен staging/dev_staging чтобы
              staging-профиль не получал dev-bypass);
            * ``feature_flags.call_function_whitelist_strict == True``.

        В strict-режиме пустой whitelist → PermissionError.
        Dev-light остаётся permissive (per project convention — см. CLAUDE.md/dev).
        """
        env_value = os.environ.get("ENVIRONMENT", "").strip().lower()
        if env_value in {"production", "prod", "staging", "dev_staging"}:
            return True
        try:
            from src.backend.core.config.features import feature_flags

            return bool(feature_flags.call_function_whitelist_strict)
        except ImportError as exc:
            # D-AUDIT-12401 fix: narrow от bare
            # 'except Exception: _' (которое swallow'ило ВСЕ exceptions
            # включая SystemExit/KeyboardInterrupt) до конкретного
            # ImportError от feature_flags module. Fallback False
            # — safe default (whitelist strict mode OFF в degraded env).
            logger.debug(
                "_is_strict_environment: feature_flags import failed "
                "(exc_type=%s exc_msg=%s) — returning False",
                type(exc).__name__,
                exc,
            )
            return False

    # Active whitelist (process-global, populated by PluginLoader from
    # manifests). See :func:`register_active_whitelist` /
    # :func:`get_active_whitelist`. ADR-замена для пустого разрешителя:
    # раньше whitelist всегда был пуст, а strict=True по умолчанию
    # → PermissionError на каждом call_function (отчёт 2026-10-06).
    _active_whitelist: set[str] = set()

    @classmethod
    def register_active_whitelist(cls, modules: Iterable[str]) -> None:
        """Пополнить process-global whitelist ``call_function`` модулями.

        (D-AUDIT-call_function_whitelist, 2026-10-06).
        PluginLoader вызывает на старте для каждого загруженного плагина
        с его ``manifest.call_function_modules``. Также используется
        миграционным авто-импортом (чтобы whitelist собирался даже при
        выключенном PluginLoader).
        """
        cls._active_whitelist |= set(modules)

    @classmethod
    def get_active_whitelist(cls) -> frozenset[str]:
        """Snapshot текущего whitelist (для диагностики и admin-tools)."""
        return frozenset(cls._active_whitelist)

    @staticmethod
    def _validate_module_whitelist(module_name: str, context: ExecutionContext) -> None:
        """V21 + K-ARCH-5: проверяет module в whitelist.

        Источники whitelist (в порядке приоритета, объединяются):
            1. ``context.properties.call_function_modules`` — route-scoped
               whitelist от loader'а маршрута (из ``requires_plugins``
               каждого плагина);
            2. :data:`PROCESS_WHITELIST` — собрано при bootstrap из
               ``plugin.toml::call_function_modules`` всех загруженных
               плагинов через :meth:`register_active_whitelist`.

        Если whitelist пуст:
            * production / strict-mode → PermissionError (K-ARCH-5);
            * dev (default-OFF) → fallback на ``True``.
        """
        whitelist: set[str] = set(CallFunctionProcessor._active_whitelist)
        candidates = getattr(context, "properties", None)
        if isinstance(candidates, dict):
            raw = candidates.get("call_function_modules")
            if raw:
                whitelist |= {str(m) for m in raw}
        if not whitelist:
            try:
                from src.backend.core.config.settings import settings as app_settings

                global_wl = getattr(
                    getattr(app_settings, "security", app_settings),
                    "call_function_modules",
                    None,
                )
                if global_wl:
                    whitelist |= set(global_wl)
            except (
                ImportError,
                AttributeError,
                RuntimeError,
                ValueError,
                TypeError,
            ) as wl_exc:
                # D-AUDIT-941: narrow exceptions + observability.
                # ImportError — settings missing, AttributeError — schema
                # change, RuntimeError — settings unavailable, ValueError —
                # invalid config, TypeError — wrong type. Bare `except
                # Exception` маскировал unrelated runtime errors.
                import logging

                logging.getLogger(__name__).debug(
                    "function_call.global_wl_failed", extra={"error": str(wl_exc)}
                )

        strict = CallFunctionProcessor._is_strict_whitelist()
        validate_module_whitelist(
            module_name,
            whitelist,
            context="call_function",
            denied_suffix=" (call_function_modules)",
            empty_mode="error" if strict else "allow",
            empty_error=PermissionError,
            empty_message=(
                "call_function: empty whitelist in production / strict mode "
                f"(module {module_name!r}); declare plugin.toml::"
                "call_function_modules или settings.call_function_modules"
            ),
        )

    @staticmethod
    def _check_capability(module_name: str, context: ExecutionContext) -> None:
        """K-ARCH-5: CapabilityGate.check(``function.call.<module>``).

        Если gate доступен через ``context.capability_gate`` (или
        ``context.properties['capability_gate']``) — выполнить check.
        plugin_name берётся из ``context.properties['plugin']`` (default 'core').
        Лучшее усилие: при отсутствии gate — no-op (dev-mode).
        """
        gate = getattr(context, "capability_gate", None)
        if gate is None:
            props = getattr(context, "properties", None)
            if isinstance(props, dict):
                gate = props.get("capability_gate")
        if gate is None:
            return
        plugin = "core"
        props = getattr(context, "properties", None)
        if isinstance(props, dict):
            plugin = str(props.get("plugin", plugin))
        try:
            gate.check(plugin, f"function.call.{module_name}", None)
        except AttributeError:
            return

    def _resolve_payload(self, exchange: Exchange[Any]) -> Any:
        """Извлекает payload из exchange по ``payload_from``."""
        if self.payload_from == "body":
            return exchange.in_message.body
        if self.payload_from.startswith("body."):
            field = self.payload_from[len("body.") :]
            body = exchange.in_message.body
            return body.get(field) if isinstance(body, dict) else None
        if self.payload_from.startswith("properties."):
            field = self.payload_from[len("properties.") :]
            return exchange.get_property(field)
        return exchange.in_message.body

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Импортирует ``module``, вызывает ``fn(payload)``, пишет результат."""
        self._validate_module_whitelist(self.module_name, context)
        self._check_capability(self.module_name, context)

        try:
            module = importlib.import_module(self.module_name)
        except ImportError as exc:
            raise PermissionError(
                f"call_function: cannot import {self.module_name!r}: {exc}"
            ) from exc

        fn = getattr(module, self.fn_name, None)
        if fn is None or not callable(fn):
            raise PermissionError(
                f"call_function: {self.ref!r} not found or not callable"
            )

        payload = self._resolve_payload(exchange)

        result = fn(payload)
        if hasattr(result, "__await__"):
            result = await result
        if self._to_body:
            self.set_result(exchange, self.result_property, result)
        else:
            exchange.set_property(self.result_property, result)

    def to_spec(self) -> dict[str, Any] | None:
        """Round-trip DSL-спецификация ``{"call_function": {...}}``."""
        spec: dict[str, Any] = {"ref": self.ref}
        if self.payload_from != "body":
            spec["payload_from"] = self.payload_from
        if self.result_property != "function_result":
            spec["result_property"] = self.result_property
        if self._inject:
            spec["inject"] = self._inject
        return {"call_function": spec}
