# How-To Guides

Решают **конкретную проблему**: «как сделать X» без обучения матчасти.

## Содержание

- [Как добавить кастомную логику в DSL-маршрут](01_add_processor.md)
- [Run perf locally](run_perf_locally.md)
- [Run chaos locally](run_chaos_locally.md)
- [Sign release](sign_release.md)

## Часто решаемые задачи

- [Добавить кастомную логику в маршрут](01_add_processor.md) — `call_function` / `@processor` / builder-шаг
- [Запуск perf-тестов локально](run_perf_locally.md) — k6 + locust
- [Запуск chaos-тестов локально](run_chaos_locally.md) — fallback chains V15
- [Подписать релиз](sign_release.md) — cosign supply-chain V4
- Настроить capability-gate для плагина — см. `extensions/<name>/plugin.toml`
- Добавить Workflow через DSL — см. `dsl/workflow/`
