# ADR-0460 — Уязвимые зависимости обновлены до исправленных версий; исключения аудита — с обоснованием

* Статус: Accepted (2026-12-24)
* Затрагивает: `pyproject.toml`, `uv.lock`, `ops/compose/Dockerfile`,
  `.security/uv-audit-allowlist.txt`, `.security/pip-audit-allowlist.txt`
* Дополняет: ADR-0290 (allowlist pip-audit), ADR-0385 (allowlist `uv audit`)

## Контекст

Первый прогон CI на `2c57bdd0d` после пуша: `security` упал на двух гейтах, `image` — на
скане Trivy.

`uv audit --frozen` — 25 уязвимостей, 20 идентификаторов отсутствовали в allowlist:

| Пакет | Версия | Уязвимость | Исправление |
|---|---|---|---|
| zeep | 4.3.3 | GHSA-26xg-pprf-xrpv — подмена XML-подписи в WS-Security | 5.0.0 |
| mlflow, mlflow-skinny | 3.17.2 | GHSA-28fh-3wp4-rx6v, GHSA-wqmh-qccw-pqwf — обход авторизации, path traversal | 3.18.0 |
| wcmatch | 11.0.1 | GHSA-53pm-wgxf-c6qf, GHSA-5fhc-4v76-7q52 — ReDoS | 11.2 / 13.0.0 |
| transformers | 5.17.0 | GHSA-p9cj-vqc4-6qf6 — `transformers serve` model-pin bypass | 5.25.0 |
| virtualenv | 21.14.5 | 13 × PYSEC-2026-43xx, 12 × GHSA — создание окружений | 21.14.6–21.14.10 |
| pillow | 13.0.0 | GHSA-rr9w-vmjp-9cg9 — ImageMath, аппаратное исключение | нет |

`pyproject.toml` ограничивал zeep `<5.0.0`. Базовый образ закреплён digest'ом от
2026-11-18; Trivy в CI-прогоне завершился с exit 1 на пороге HIGH/CRITICAL.

## Решение

1. **zeep 5.0.0.** Ограничение в `pyproject.toml` — `>=5.0.0,<6.0.0`. Проект использует
   `Client`, `AsyncClient`, `Transport`, `AsyncTransport`, `XMLParseError` — в 5.0.0 они
   не переименованы. Ломающее изменение 5.0.0 — подписанные ответы, у которых SOAP Body
   не покрыт подписью, отклоняются; `zeep.wsse` в проекте не используется.
2. **mlflow 3.19.0** (вместе с `mlflow-skinny`, `mlflow-tracing`).
3. **wcmatch исключён из lock.** Его требовал только `e2b` (extra с песочницей кода);
   `e2b` 2.68.1 от этой зависимости отказался, вместе с `wcmatch` и `bracex` ушли оба
   advisory. Вместе с `e2b` обновлены `protobuf-py` 0.7.0 (+ `protobuf-py-pure`),
   `connectrpc` 0.14.0. Всё перечисленное входит только в extra с песочницей кода.
4. **Базовый образ** — `python:3.14-slim-bookworm@sha256:4d84f2ac…` в обеих стадиях
   сборки.
5. **Исключения аудита** — только там, где обновление заблокировано или исправления нет:
   * transformers 5.17.0 (GHSA-p9cj-vqc4-6qf6): 5.25.0 требует `huggingface-hub>=2.4`,
     а `pydantic-ai` 1.107.x (ограничен `<2`) требует `huggingface-hub<2`. Уязвимый
     вектор — `transformers serve` — проект не использует.
   * virtualenv 21.14.5 (25 идентификаторов): 21.14.6+ требует `packaging>=26`, а
     `xai-sdk` (зависимость `pydantic-ai` 1.107.x) — `packaging<26`. Пакет входит
     только в dev-группу (`pre-commit`), в образ не попадает (`uv sync --no-dev`).
   * pillow 13.0.0 (GHSA-rr9w-vmjp-9cg9, CVE-2026-137940): исправления нет; `ImageMath`
     в проекте не используется.

Обновление `pydantic-ai` до 2.x снимает блокировки transformers и virtualenv — это
отдельное решение (мажорное обновление).

## Последствия

* Подмена XML-подписи в WS-Security закрыта для всех SOAP-подключений.
* Три пакета остаются с известными уязвимостями по обоснованным исключениям; условия
  снятия записаны в allowlist.
* `uv audit` на новом lock: 35 advisory в 690 пакетах (chromadb, pillow, transformers,
  virtualenv), новых идентификаторов нет.
* Рантайм-образ пересобирается на новом базовом слое; состав OS-пакетов меняется.
  Скан образа в режиме CI чист после удаления системного pip (ADR-0462).

## Проверка

* В окружении с новым lock: импорт API zeep 5.0.0 проходит;
  `tests/unit/import_gateway/test_wsdl.py` — 4 passed,
  `tests/unit/infrastructure/sinks/test_soap_sink.py` — 13 passed,
  `tests/unit/dsl/adapters/test_soap.py` — 11 passed.
* `tools/uv_audit_gate.py` на отчёте нового lock: «35 advisory, allowlist: 62,
  новых: 0» — PASS.

## Не покрыто

* `e2b` 2.68.1 и `protobuf-py` 0.7.0 не запускались: extra с песочницей кода локально
  не установлен, проверка — по разрешению зависимостей.
* Скан Trivy нового образа выполняется только в CI.
