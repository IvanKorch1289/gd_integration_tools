# RouteBuilder — Python (Camel-style) fluent API

`RouteBuilder` строит маршрут из Python вместо YAML: те же шаги и процессоры,
плюс подсказки IDE. Типовой маршрут короче описать в YAML; Python нужен там,
где шаги зависят от параметров, — их выносят в функцию-макрос
(`src/backend/dsl/blueprints/macros/`).

Вызовы на этой странице сверяются с сигнатурами тестом
`tests/unit/docs/test_tutorial_builder_signatures.py`, YAML-блок — загрузкой
через `load_pipeline_from_yaml`.

## Базовый пример

```python
from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.engine.processors.respond import RespondProcessor
from src.backend.dsl.registry import route_registry

pipeline = (
    RouteBuilder.from_("credit_check_v2", source="internal:credit_check_v2")
    .policy.idempotency(key="header.X-Idempotency-Key")
    .get_setting("skb.api_url", to="body.api_url")
    .proxy(src="http:/legacy", dst="http://legacy:8080")
    .call_function("extensions.credit.normalizer:apply_rules")
    .crud_create("orders", body="${body.order}")
    .validate_response(schema="CreditDecision", on_error="dlq")
    .dispatch_action("credit.score.calculate")
    .invoke_workflow("credit_assessment_ai", mode="async-api")
    .process(
        RespondProcessor(
            response={"code": 202, "body": {"invocation_id": "${body.invocation_id}"}}
        )
    )
    .build()
)
route_registry.register(pipeline)
```

## Эквивалентный YAML

```yaml
route_id: credit_check_v2
source: internal:credit_check_v2
steps:
  - get_setting: { path: "skb.api_url", to: body.api_url }
  - proxy: { src: "http:/legacy", dst: "http://legacy:8080" }
  - call_function: { ref: "extensions.credit.normalizer:apply_rules" }
  - crud_create: { entity: orders, body: "${body.order}" }
  - validate_response: { schema: CreditDecision, on_error: dlq }
  - dispatch_action:
      action: credit.score.calculate
  - invoke_workflow: { name: credit_assessment_ai, mode: async-api }
  - to:
      response:
        code: 202
        body:
          invocation_id: "${body.invocation_id}"
```

Имена шагов YAML — публичные методы `RouteBuilder`, параметры — аргументы
этих методов; шаг `to.response` собирается в `RespondProcessor`. Политика
`idempotency` в YAML-примере опущена.

## Точка входа и источники

```python
from src.backend.dsl.builder import RouteBuilder

RouteBuilder.from_("orders.etl", source="timer:60s")
RouteBuilder.from_("orders.webhook", source="webhook:/hooks/orders", description="Приём заказов")
RouteBuilder.from_kafka("orders.kafka", "orders", bootstrap_servers="kafka:9092", group_id="etl")
RouteBuilder.from_schedule("orders.cron", "0 9 * * 1-5")
```

`from_(route_id, source, *, description=None)` — общая точка входа; `source` —
строка вида `timer:60s`, `internal:<имя>`, `webhook:/path`. Фабрики
`from_kafka`, `from_rabbit`, `from_nats`, `from_mqtt`, `from_cdc_capture`,
`from_filewatcher`, `from_sse` и другие создают маршрут от конкретного
транспорта — полный список даёт `dir(RouteBuilder)` по префиксу `from_`.

## Полный набор fluent-методов

Ниже `route` — цепочка, начатая `RouteBuilder.from_(...)`. Каждый метод
возвращает builder, поэтому вызовы соединяются в цепочку.

### Источники-триггеры внутри цепочки

```python
route.from_interval(30)
route.from_cron("*/5 * * * *", timezone_name="UTC")
route.from_http("https://api.example.com/health", poll_interval_s=10)
route.from_file("/data/in", pattern="*.csv", recursive=True)
route.from_s3("data", "inbound/orders.csv")
```

### CRUD

```python
route.crud_create("orders", body="${body.order}")
route.crud_read("orders", id_from="header.order_id")
route.crud_update("orders", id_from="body.id", payload_from="body")
route.crud_delete("orders", id_from="header.order_id")
route.crud_list("orders", filters_from="body.filters", page=1, size=50)
```

`payload_from`, `id_from`, `filters_from` — путь к значению: `body`,
`body.<поле>`, `header.<имя>`, `properties.<имя>`, `result.<поле>`.

### Proxy / Forward

```python
route.proxy(src="http:/legacy", dst="http://legacy:8080")
route.forward_to("http://internal:9000/api", timeout=10)
route.expose_proxy("http:/api/payments", methods=["POST"])
```

### Вызовы

```python
route.call_function("extensions.credit.normalizer:apply_rules", to="body.normalized")
route.dispatch_action("orders.send_notification", result_property="notification")
route.invoke("orders.charge", mode="async-queue")
route.invoke_workflow("order_fulfillment", mode="async-api", args={"order_id": "${body.id}"})
```

* `call_function` — функция `module:fn`, вход из `payload_from`, результат в
  `result_property` или в приёмник `to` (`body.<поле>`);
* `dispatch_action` — зарегистрированный action, синхронно;
* `invoke` — тот же action в шести режимах (`sync`, `async-api`,
  `async-queue`, `deferred`, `background`, `streaming`), возвращает
  `invocation_id`;
* `invoke_workflow` — запуск workflow (Temporal или облегчённый бэкенд).

### Settings и валидация

```python
route.get_setting("skb.api_url", to="body.api_url", default="https://default.example.com")
route.validate(OrderModel)  # Pydantic-модель
route.validate_response(schema="CreditDecision", on_error="dlq")
route.validate_response(schema="OrderConfirmation", on_error="warn")
```

### Policy

```python
route.policy.idempotency(key="header.X-Idempotency-Key", ttl_seconds=3600)
route.policy.rate_limit(rate=100, per_seconds=1)
route.policy.circuit_breaker(threshold=5, timeout_seconds=30, recovery_seconds=60)
route.policy.bulkhead(max_concurrent=10, wait_timeout_seconds=5)
```

### Устойчивость вокруг группы шагов

```python
from src.backend.dsl.engine.processors import DispatchActionProcessor, LogProcessor

route.retry(processors=[DispatchActionProcessor(action="orders.charge")], max_attempts=3)
route.circuit_breaker(
    processors=[DispatchActionProcessor(action="orders.charge")],
    failure_threshold=5,
    recovery_timeout=30,
)
route.do_try(
    try_processors=[DispatchActionProcessor(action="orders.charge")],
    catch_processors=[LogProcessor(level="error")],
)
```

Отличие от `policy.*`: здесь процессоры передаются явно, и обёртка действует
только на них.

### Базы данных

```python
route.db_query("SELECT id, status FROM orders WHERE id = :id", result_property="orders")
route.db_insert("orders", {"id": "${body.id}", "status": "new"})
route.db_call_procedure("oracle_prod", "compute_order_totals", result_property="totals")
route.db_query_external("remote_db", "SELECT * FROM orders", params_from="body", fetch="all")
```

`db_query` — запрос к основной БД, bind-параметры `:name` берутся из тела
сообщения. `db_call_procedure` и `db_query_external` работают с внешней БД;
`profile` — имя профиля из `settings.external_databases`, параметры — из
источника `params_from`.

### Файлы и S3

```python
route.read_file(path="${header.file_path}")
route.read_file(path="${header.file_path}", binary=True)
route.write_file(path="/tmp/${body.filename}", format="json")
route.read_s3(bucket="data", key="${header.s3_key}")
route.write_s3(bucket="output", key="${body.key}", content_type="application/json")
```

`write_file` и `write_s3` записывают текущее тело сообщения.

### Форматы

```python
route.to_json(indent=2)
route.from_json(from_property="body")
route.to_xml(root_tag="order")
route.from_yaml(yaml_string="${body.raw}")
route.markdown_to_html()
```

### Email / Shell / Webhook

```python
route.email(to="${body.recipient}", subject="Order confirmed", body_template="Заказ {order_id} подтверждён")
route.shell("python", args=["/scripts/process.py", "--dry-run"], allowed_commands=["python"])
route.webhook_sign(secret="${settings.webhook_secret}")
route.webhook_verify(secret="${settings.webhook_secret}", header="X-Signature")
```

`email` отправляет текст `body_template` через SMTP; `{имя_поля}` подставляется
из тела сообщения. Без `allowed_commands` команда не выполняется (fail-closed).

### Таймер / Polling

```python
route.timer(interval_seconds=30)
route.poll("orders.lookup", result_property="polled_data")
route.schedule(cron="0 9 * * 1-5", timezone_name="UTC")
```

### Выход

```python
from src.backend.dsl.engine.pipeline import ResponseBinding

route.to_response(
    ResponseBinding(
        body={"decision": "${body.decision}"},
        headers={"X-Trace-Id": "${header.X-Trace-Id}"},
    )
)
route.publish_event("events.orders")
route.notify_cascade(adapters=[email_adapter], subject="Order shipped")  # экземпляры адаптеров
route.log("info", "credit check done")
```

Два способа задать ответ:

* `to_response(ResponseBinding(...))` — привязка ответа всего маршрута
  (ADR-0349); соответствует YAML-секции `to:` с ключами `body` и `headers`;
  строки вида `${expr}` подставляются из сообщения (`body.*`, `header.*`,
  `properties.*`, `result.*`). Код ответа в привязку не входит.
* `process(RespondProcessor(response={...}))` — ответ с кодом; соответствует
  YAML-шагу `to.response` (см. базовый пример). Ссылки — только на `body.*`:
  ответ клиенту не читает заголовки и свойства обмена.

Строковой формы `to("response", code=...)` в Python-цепочке нет: `to()` принимает
процессор и является синонимом `process()`.

## Параметризация: макрос

Шаги, зависящие от аргументов, выносят в функцию, которая возвращает
`Pipeline`, — так построены макросы `safe_action`, `polling_etl`,
`crud_with_audit` в `src/backend/dsl/blueprints/macros/`.

```python
from collections.abc import Callable

from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.engine.pipeline import Pipeline


def notify_on_event(
    route_id: str,
    channel: str,
    action: str,
    *,
    transform: Callable[[dict], dict] | None = None,
) -> Pipeline:
    """Событие канала → (преобразование) → action → публикация."""
    builder = RouteBuilder.from_(route_id, source=f"internal:{route_id}")
    if transform is not None:
        builder = builder.process_fn(transform)
    return builder.dispatch_action(action).publish_event(channel).build()
```

## Регистрация

```python
from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.registry import route_registry

pipeline = RouteBuilder.from_("my_route", source="internal:my_route").log("info").build()
route_registry.register(pipeline)
```

`build()` собирает `Pipeline`; по умолчанию (`validate_actions=True`) он
проверяет, что имена действий `dispatch_action` зарегистрированы в
`ActionHandlerRegistry`.

## Feature flags и расписание

```python
route.feature_flag("new_credit_flow_enabled")
```

Маршрут недоступен для выполнения, пока его флаг входит в список
выключенных (`disabled_feature_flags`).

## Сравнение с Java Apache Camel

```java
// Java Camel
from("direct:input")
    .idempotentConsumer(header("id"), myMemoryStore)
    .process(new CreditNormalizer())
    .to("sql:INSERT INTO orders VALUES (#)?dataSource=ds")
    .to("log:out");
```

```python
from src.backend.dsl.builder import RouteBuilder

RouteBuilder.from_("credit_flow", source="direct:input").policy.idempotency(
    key="header.id"
).call_function("extensions.credit.normalizer:apply_rules").log("info").build()
```

Ключевые отличия:

- `call_function("module:fn")` вместо классов процессоров;
- `invoke_workflow` для Temporal вместо `to("temporal:...")`;
- `get_setting` вместо property-placeholder;
- ответ — `to_response(ResponseBinding(...))` вместо строковых endpoint'ов.

## См. также

- `docs/tutorials/01_first_route.md` — маршрут на YAML;
- `docs/dsl/index.md` — карта DSL;
- `src/backend/dsl/blueprints/macros/` — Python-макросы на `RouteBuilder`.
