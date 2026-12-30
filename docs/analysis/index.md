# Analysis Documents — Index

Главные документы анализа проекта `gd_integration_tools`. Обновлено 2026-12-30.

## Повторный анализ перед production

- [`2026-12-30-blocker-fixes.md`](./2026-12-30-blocker-fixes.md) —
  закрытие шести блокеров (F-02/F-25, F-03, F-06, F-23, F-24): причина по
  повторному анализу, правка и доказательство для каждого; сквозная
  проверка на реальном стеке (вход, bootstrap-admin, user/create + вход
  созданным, order create/update с файлами, аудит); что осталось открытым.
- [`2026-12-25-functional-readiness-recheck.md`](./2026-12-25-functional-readiness-recheck.md) —
  повторная проверка после отчёта от 2026-12-24: код не менялся, вердикт тот же;
  уточнение про вход по паролю (на `master` — 500) и пять новых находок
  (инвалидация кэша без действия, SAML-вход всегда 503 и недостижимые
  HITL-эндпоинты, инвентарь плагинов,
  `include` с `extends`), 15 неподтверждённых кандидатов по коду, что сделано
  в документации и какие четыре функции переработаны, решения 12–17.
- [`2026-12-24-functional-readiness.md`](./2026-12-24-functional-readiness.md) —
  проверка готовности **исполнением**: `master` поднят без `.env` на реальных
  PostgreSQL, Redis, RabbitMQ; таблица «заявлено → доказательство → вердикт»,
  24 находки (7 блокирующих, 4 критичных), почему их не ловит зелёная серия,
  11 решений за владельцем. Заменяет вердикт документа
  `2026-12-24-production-readiness-re-check.md`.
- [`2026-12-24-production-readiness-re-check.md`](./2026-12-24-production-readiness-re-check.md) —
  повторная проверка после исполнения решений 13–21: семь read-only уровней
  (CI/CD, тесты, безопасность, надёжность, данные, наблюдаемость,
  документация), вердикт с тремя позициями до подписи релиза, что
  исправлено в итерации (ADR-0464, ADR-0465, гейт сигнатур документации) и
  14 решений за владельцем.
- [`2026-12-16-production-readiness-review.md`](./2026-12-16-production-readiness-review.md) —
  два этапа (7 аналитиков, затем 7 независимых перепроверщиков) по блокам:
  документация, читаемость, функционал, безопасность, корректность,
  архитектура, production-практики. Сводный реестр из 86 строк с приоритетами
  и доказательствами; статистика по 82 находкам первой ступени: 39
  подтверждено, 43 уточнено, 0 опровергнуто, 36 добавлено перепроверщиками;
  статус CI и зависимостей, сквозные корневые причины, решения владельца и
  план из семи волн.

## Оценка проекта

- [`2026-12-01-project-review.md`](./2026-12-01-project-review.md) — оценка всех
  компонентов по шкале зрелости, разбор DSL (381 процессор, >400 шагов
  RouteBuilder, 30 из 35 семейств EIP), сравнение с Apache Camel, WSO2 MI,
  MuleSoft, Boomi, n8n, Logic Apps, NiFi, Airflow, Temporal (срез 2026-12-01,
  первоисточники), реестр из 23 находок и приоритизированные предложения.

## Читаемость кода

- [`2026-12-07-readability-review.md`](./2026-12-07-readability-review.md) —
  волна читаемости: координаты процесса 10 830 → 0 (рэтчет с двумя наборами
  правил), 197 docstring-заглушек, 7 найденных дефектов, дубликаты, скан
  игнорируемых параметров, статические находки производительности,
  независимое ревью и решения владельца O14–O28.


## Профиль ресурсов и оптимизация

- [`2026-11-23-resource-profile.md`](./2026-11-23-resource-profile.md) —
  измеренный профиль потребления ресурсов (старт, per-request, образ,
  контейнер) и 7 предложений по оптимизации: Presidio на старте (−4.2 с в
  прод-образе), дублирующий слой образа (−1.15 ГБ), лимит маскирования PII
  (5 МБ JSON: 1399 → 44–250 мс), per-request overhead (37 middleware:
  +0.95 мс), гейт стартового времени, память тестового прогона, гейт
  стартового RSS.

## Сводные gap-анализы

- [`../audit/CURRENT_STATE_2026-08-27.md`](../audit/CURRENT_STATE_2026-08-27.md) —
  WAVE 1 verification audit, 20 пунктов production-grade задачи с
  file:line-evidence и VERDICT.
- [`GAP_ANALYSIS_2026-08-27.md`](./GAP_ANALYSIS_2026-08-27.md) — gap-анализ WAVE 2:
  5 OPEN items + 3 NS recommendations.
- [`CYCLES_22_27_GAP_ANALYSIS_2026-08-27.md`](./CYCLES_22_27_GAP_ANALYSIS_2026-08-27.md) —
  re-verified cycles 22-27 (исправил предыдущие false-claims), 8 OPEN items + 3 NS.
- Sprint 32/33 gap-анализы (`SPRINT_32_GAP_ANALYSIS_2026-08-27.md`,
  `SPRINT_33_GAP_ANALYSIS_2026-08-27.md`) в репозитории **отсутствуют** —
  отдельных файлов нет; их выводы перенесены в ретроспективы
  (`../retros/SPRINT_32_RETRO_2026-08-27.md`,
  `../retros/SPRINT_33_RETRO_2026-08-27.md`) и в ADR-0280.

## Сводные retrospectives

- [`../retros/SPRINT_32_RETRO_2026-08-27.md`](../retros/SPRINT_32_RETRO_2026-08-27.md) —
  Sprint 32 retrospective (313 lines).
- [`../retros/CURRENT_CYCLE_RETRO_2026-08-27.md`](../retros/CURRENT_CYCLE_RETRO_2026-08-27.md) —
  WAVE 1+2 retro.
- [`../retros/CYCLES_22_27_RETRO_2026-08-27.md`](../retros/CYCLES_22_27_RETRO_2026-08-27.md) —
  cycles 22-27 retro (508 lines).

## Audit reports

- [`../audit/PRINCIPAL_RE_AUDIT_2026-08-27.md`](../audit/PRINCIPAL_RE_AUDIT_2026-08-27.md) —
  22 audit items, 12 false claims archived.
- [`../audit/CYCLE_208_REPORT_2026-08-14.md`](../audit/CYCLE_208_REPORT_2026-08-14.md) —
  cycle 208 gRPC + Router analysis.
- [`./storage-coverage-status.md`](./storage-coverage-status.md) —
  storage coverage baseline.

## Сводные ADR-ы

- [`../adr/0279-circuit-breaker-metrics-refactor.md`](../adr/0279-circuit-breaker-metrics-refactor.md) —
  P1.9 NEW violation fix.
- [`../adr/0280-listen-notify-defer-pg-runner-removal.md`](../adr/0280-listen-notify-defer-pg-runner-removal.md) —
  LISTEN/NOTIFY defer (pg_runner DEPRECATED).

---

**Maintenance**: при добавлении нового analysis doc — добавить link сюда.
**Method**: verify-first (НЕ trust прошлые claims), file:line-evidence обязательно.
