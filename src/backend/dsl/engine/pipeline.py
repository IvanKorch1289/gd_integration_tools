from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from src.backend.dsl.adapters.types import ProtocolType, TransportConfig
from src.backend.dsl.engine.processors.base import BaseProcessor

__all__ = ("CompiledPipeline", "Pipeline", "PipelineCompiler", "ResponseBinding")


@dataclass(slots=True)
class ResponseBinding:
    """Контракт response-билдинга для DSL-маршрута (ADR-0349).

    Если задано, после выполнения pipeline ``ExecutionEngine`` запишет
    в ``exchange.out_message`` результат рендеринга:
    * ``body`` — literal mapping; строковые значения вида ``${expr}``
      подставляются через :func:`_resolve_binding_value` (использует
      ``_resolve``-helper, как остальные референсы в DSL);
    * ``headers`` — плоский ``dict[str, str]``, подставляются в
      ``out_message.headers`` буквально.

    Сейчас status-код намеренно НЕ входит в контракт: его добавление —
    отдельное решение (см. ADR-0349, раздел «Варианты»). Поддерживающие
    поверхности (первый срез: builder_facade, dsl_console,
    route_execution_check) читают ``out_message`` и формируют ответ из
    ``body`` и ``headers``.

    Attrs:
        body: Literal mapping для тела ответа. Строки вида ``${expr}``
            резолвятся против exchange (body.X, properties.X, result.X,
            header.X — те же неймспейсы, что в :func:`_resolve`).
        headers: Плоский ``dict[str, str]`` для HTTP-заголовков ответа.
    """

    body: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class Pipeline:
    """Описание DSL-маршрута.

    Attrs:
        route_id: Уникальный идентификатор маршрута.
        source: Источник маршрута (например,
            ``internal:tech.send_email``).
        description: Человекочитаемое описание.
        processors: Последовательность шагов обработки.
        protocol: Протокол, через который обслуживается
            маршрут. ``None`` — протоколо-агностичный.
        transport_config: Конфигурация транспорта
            (endpoint, timeout, retry и т.д.).
        feature_flag: Имя feature-флага, защищающего маршрут.
            Если флаг присутствует в ``disabled_feature_flags``
            (runtime_state), маршрут недоступен для выполнения.
            ``None`` — маршрут всегда доступен.
        tenant_aware: Если ``True`` — pipeline требует наличия
            ``tenant_id`` в RequestContext / TenantContext на момент
            выполнения. K-ARCH-4: RouteLoader пробрасывает
            значение из ``RouteManifest.tenant_aware`` через
            ``pipeline_registrar``. ExecutionEngine проверяет
            invariant в начале ``execute()`` и валит с
            :class:`TenantContextRequiredError` если tenant_id
            отсутствует.
        route_overrides: per-route override settings
            (``pool_size``, ``max_message_size``, ``message_timeout_s``).
            Устанавливаются через ``RouteBuilder.with_pool_size()`` и т.п.
            (см. ``dsl/builders/base/config_mixin.py``). Читаются handlers
            (ws_handler, grpc_server, graphql) для override стандартных
            settings (``WSSettings``, ``GRPCSettings``, ``GraphQLSettings``).
            Дефолт — пустой dict (handlers используют settings defaults).
        security: кортеж ``requires_permission`` из
            ``route.toml [security]``. Непустое значение активирует
            enforcement в :class:`src.backend.dsl.service.DslService.dispatch`
            через :func:`src.backend.services.routes.route_authz.check_route_permission`.
            ``None`` (default) — маршрут без security-декларации,
            enforcement пропускается (backward-compat).
    """

    route_id: str
    source: str | None = None
    description: str | None = None
    processors: list[BaseProcessor] = field(default_factory=list)
    protocol: ProtocolType | None = None
    transport_config: TransportConfig | None = None
    feature_flag: str | None = None
    tenant_aware: bool = False
    middlewares: list[Any] = field(default_factory=list)
    route_overrides: dict[str, Any] = field(default_factory=dict)
    security: tuple[str, ...] | None = None  # requires_permission enforcement
    response: ResponseBinding | None = (
        None  # ADR-0349: response-binding. См. :class:`ResponseBinding`.
    )

    def add_processor(self, processor: BaseProcessor) -> Pipeline:
        """Добавляет процессор в конец маршрута.

        Args:
            processor: Экземпляр процессора.

        Returns:
            Pipeline: Текущий маршрут для fluent-chain.

        """
        self.processors.append(processor)
        return self

    def extend(self, processors: list[BaseProcessor]) -> Pipeline:
        """Добавляет несколько процессоров.

        Args:
            processors: Список процессоров.

        Returns:
            Pipeline: Текущий маршрут для fluent-chain.

        """
        self.processors.extend(processors)
        return self

    def to_dict(self) -> dict[str, Any]:
        """Сериализует Pipeline в словарь совместимый с YAML-лоадером.

        Процессоры без реализации ``to_spec()`` пропускаются с WARN-логом
        (имена классов). Поле
        ``apiVersion`` всегда выставляется равным ``CURRENT_VERSION`` —
        новая запись на диск или БД считается актуальной.

        Returns:
            Словарь с ключами apiVersion, route_id, source, description,
            processors.

        """
        from src.backend.dsl.versioning import CURRENT_VERSION

        result: dict[str, Any] = {
            "apiVersion": CURRENT_VERSION,
            "route_id": self.route_id,
        }
        if self.source:
            result["source"] = self.source
        if self.description:
            result["description"] = self.description
        if self.feature_flag:
            result["feature_flag"] = self.feature_flag

        specs = []
        dropped: list[str] = []
        for proc in self.processors:
            spec = proc.to_spec()
            if spec is None:
                dropped.append(type(proc).__name__)
                continue
            specs.append(spec)
        if specs:
            result["processors"] = specs
        if dropped:
            # Молчаливая потеря шагов делала экспорт «почти полным» без
            # признаков проблемы: YAML собирался, а маршрут при загрузке
            # терял процессоры. WARN с именами классов — видимый сигнал
            # (полный round-trip — O26/программа to_spec).
            from src.backend.core.logging import get_logger

            get_logger("dsl.pipeline").warning(
                "to_dict: теряны %d/%d процессоров без to_spec: %s",
                len(dropped),
                len(self.processors),
                ", ".join(sorted(set(dropped))[:10]),
            )

        return result

    def to_yaml(self) -> str:
        """Сериализует Pipeline в YAML-строку.

        Returns:
            YAML-строка пригодная для передачи в ``load_pipeline_from_yaml()``.

        Raises:
            ImportError: Если PyYAML не установлен.

        """
        try:
            import yaml
        except ImportError as exc:
            raise ImportError("PyYAML required: pip install pyyaml") from exc
        return yaml.dump(self.to_dict(), allow_unicode=True, sort_keys=False)

    def to_python(self) -> str:
        """Генерирует Python-код для воссоздания Pipeline через RouteBuilder.

        Returns:
            Строка Python-кода.

        """
        lines = [
            "from src.backend.dsl.builder import RouteBuilder",
            "",
            "pipeline = (",
            f"    RouteBuilder.from_({self.route_id!r}, source={self.source!r}",
        ]
        if self.description:
            lines[-1] += f", description={self.description!r}"
        lines[-1] += ")"

        for proc in self.processors:
            spec = proc.to_spec()
            if spec is not None:
                method, kwargs = next(iter(spec.items()))
                args_str = ", ".join(f"{k}={v!r}" for k, v in kwargs.items())
                lines.append(f"    .{method}({args_str})")
            else:
                lines.append(f"    # {proc.name} (сериализация недоступна)")

        lines.append("    .build()")
        lines.append(")")
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class CompiledPipeline:
    """Скомпилированный pipeline — кэшируемый результат компиляции.

    Attrs:
        pipeline: Исходный pipeline (исключён из hash/eq — unhashable).
        processor_names: Список имён процессоров в порядке выполнения.
        is_valid: Флаг валидности pipeline.
    """

    pipeline: Pipeline = field(compare=False, hash=False)
    processor_names: tuple[str, ...]
    is_valid: bool


class PipelineCompiler:
    """Компилятор DSL-pipeline с LRU-кэшированием результатов.

    Кэширует результаты компиляции по route_id, чтобы повторные
    вызовы ``compile()`` для одного и того же pipeline не выполняли
    повторную работу.
    """

    @staticmethod
    @lru_cache(maxsize=512)
    def _compile_cached(route_id: str, processor_count: int) -> tuple[str, bool]:
        """Внутренняя кэшируемая функция (принимает только хешируемые аргументы).

        Args:
            route_id: Уникальный идентификатор pipeline.
            processor_count: Количество процессоров (для валидации).

        Returns:
            Кортеж (route_id, is_valid).

        """
        is_valid = processor_count > 0
        return (route_id, is_valid)

    def compile(self, pipeline: Pipeline) -> CompiledPipeline:
        """Компилирует pipeline в кэшируемую структуру.

        Args:
            pipeline: Исходный DSL-pipeline.

        Returns:
            CompiledPipeline — скомпилированное представление.

        """
        processor_names = tuple(
            getattr(p, "name", p.__class__.__name__) for p in pipeline.processors
        )
        processor_count = len(pipeline.processors)

        # Используем кэшируемую внутреннюю функцию
        cached_result = self._compile_cached(pipeline.route_id, processor_count)

        return CompiledPipeline(
            pipeline=pipeline,
            processor_names=processor_names,
            is_valid=cached_result[1],
        )

    def clear_cache(self) -> None:
        """Очищает LRU-кеш компилятора."""
        self._compile_cached.cache_clear()
