# Как добавить кастомную логику в DSL-маршрут

Три пути — от простого к полному. Выбирайте минимально достаточный.

## Когда что использовать

| Путь | Когда | Кода нужно |
|---|---|---|
| A. `call_function` | Разовая/переиспользуемая Python-функция; 80% случаев | только функция |
| B. Класс-процессор `@processor` | Логика нужна schema-registry/LSP/поиску; переопределение шага плагином | класс |
| C. + builder-метод | Шаг должен вызываться из YAML/blueprint'ов как первый class-гражданин | класс + mixin-метод + стаб |

## Путь A: `call_function` — без процессора

```python
# extensions/<name>/functions/normalize.py
def normalize_customer(body: dict) -> dict:
    """Привести поля клиента к каноническому виду."""
    body["customer_name"] = str(body.get("customer_name", "")).upper()
    return body
```

```yaml
steps:
  - call_function:
      ref: extensions.<name>.functions.normalize:normalize_customer
      input: body
      to: body.normalized   # запись в body требует формы body.<field>
```

Примечание: голое ``to: body`` кладёт результат в exchange-property
``body``, а не в тело сообщения (``to`` без ``body.``-префикса —
property-имя).

Вызов модуля проходит module-whitelist (`call_function_modules` в
properties маршрута, plugin.toml или settings; в prod/staging — strict).

## Путь B: класс-процессор в реестре `@processor`

Декоратор регистрирует **класс** `BaseProcessor` (не функцию) в
`ProcessorRegistry` — он попадает в schema-registry, LSP и поиск
процессоров. Контракт — `process(exchange, context)` + `to_spec()`:

```python
# extensions/<name>/processors/normalize.py
"""Кастомный процессор нормализации клиента."""
from typing import Any

from src.backend.dsl.engine.processors.base import BaseProcessor
from src.backend.dsl.registry import processor


@processor(name="normalize_customer", namespace="<name>", version="1.0.0")
class NormalizeCustomerProcessor(BaseProcessor):
    """Привести поля клиента к каноническому виду (body.customer_name)."""

    async def process(self, exchange: Any, context: Any) -> None:
        body = exchange.in_message.body
        body["customer_name"] = str(body.get("customer_name", "")).upper()

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {"normalize_customer": {}}
```

Проверка регистрации:

```bash
.venv/bin/python -c "
from src.backend.dsl.registry import get_processor_registry
print([s.name for s in get_processor_registry().list_all()])
"
```

Из YAML такой процессор напрямую НЕ вызывается (см. путь C);
реестр обслуживает схемы, поиск и переопределения (`replaces=`).

## Путь C: полноценный DSL-шаг (builder-метод)

YAML-шаг резолвится лоадером в **метод RouteBuilder**
(`getattr(builder, <шаг>)`). Образец для копирования — компактные
процессоры волн 8–12: `dsl/engine/processors/hitl_steps.py`
(класс + `to_spec`) и mixin-метод в `dsl/builders/control_flow.py`
(`_add(ProcessorCls(...))` → `return self`).

Чек-лист (4 обязательных места):

1. Класс-процессор: `dsl/engine/processors/<name>.py` — `process()` +
   `to_spec()` (round-trip для экспорта YAML);
2. Builder-метод: соответствующий mixin (`return self._add(...)`);
3. Стаб: `tools/gen_dsl_stubs.py` (регенерирует `builders/base.pyi`);
4. Каталог/число шагов: `docs/reference/index.md` обновляется гейтом
   (`tests/unit/docs/test_workflow_docs_wave20.py` подскажет).

Как шаг выглядит в YAML (ключ шага = имя метода builder'а):

```yaml
steps:
  - normalize_customer: {}      # -> RouteBuilder.normalize_customer(...)
```

Контрактный тест добавляйте в `tests/unit/dsl/engine/processors/
test_blueprint_steps.py` — там готовы хелперы `_ex(body)` / `_ctx(**kw)`
и примеры на каждый шаг (имя теста = поведение).

Feature-flag нужен не каждому шагу: флаги `proc_*` в
`core/config/features/` — для процессоров с optional-зависимостью
(pint, webdav4) или повышенным риском; обычные шаги (hitl_*, parse_file,
format-конвертеры) идут без флага.

После правки:

```bash
.venv/bin/ruff check src && .venv/bin/ruff format --check src
.venv/bin/python -m pytest tests/unit/dsl/engine/processors/ -q
```

## Важно (все пути)

- Процессор — `async`, без blocking I/O в event loop (`asyncio.to_thread`).
- Docstrings — на русском (V15).
- Не импортируйте `infrastructure` напрямую — только capability-checked
  фасады `src.backend.core.*`.
- Файлы из недоверенного ввода — через `validate_path`
  (`_path_safety`, см. `parse_file.py` как образец guard'а).
