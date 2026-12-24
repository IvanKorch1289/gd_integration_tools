# ADR-0462 — Системный pip удалён из runtime-образа: его SBOM блокировал скан

* Статус: Accepted (2026-12-24)
* Затрагивает: `ops/compose/Dockerfile`,
  `tests/unit/deploy/test_ops_compose_integrity.py`
* Дополняет: ADR-0460 (обновление базового образа)

## Контекст

Job `image` (Trivy, `HIGH,CRITICAL`, `ignore-unfixed: true`, `exit-code: 1`) падал
на находке `setuptools 70.3.0` — CVE-2025-47273, исправление 78.1.1, — хотя в
`.venv` образа установлен setuptools 84.2.1 из `uv.lock`.

Источник — `/usr/local/lib/python3.14/site-packages/pip/_vendor/bom.cdx.json`:
pip 26.3 из базового образа `python:3.14-slim-bookworm` поставляет CycloneDX SBOM
своих vendored пакетов, среди них `setuptools 70.3.0`. Trivy читает этот SBOM и
относит находку к образу. `ignore-unfixed` её не пропускает — исправление есть.

Локальный скан образа, собранного после ADR-0460, в режиме CI: ОС — 0 находок
(100 уязвимостей Debian bookworm без исправлений отсеиваются `ignore-unfixed`),
Python — эта одна.

## Решение

В runtime-стадии Dockerfile системный pip удаляется:
`RUN python -m pip uninstall -y pip`. Приложение и его зависимости работают из
`/app/.venv`, собранного uv в builder-стадии; системный pip в runtime ничем не
используется.

Отклонено:

* обновить pip в образе — SBOM перечисляет 18 vendored пакетов, уязвимость
  любого из них снова блокирует скан;
* `.trivyignore` с CVE-2025-47273 — скрыл бы ту же уязвимость у настоящего
  setuptools в `.venv`.

## Последствия

* В контейнере больше нет пакетного менеджера: ни pip, ни uv (uv есть только в
  builder-стадии). Зависимости меняются пересборкой образа.
* Базовый образ приносит pip в каждом обновлении digest'а: шаг удаления обязан
  оставаться в runtime-стадии (регрессия закреплена тестом). Если новый digest
  перестанет содержать pip, шаг упадёт — это сигнал пересмотреть его, а не
  замалчивать через `|| true`.
* `ensurepip --remove` в Python 3.14 недоступен, поэтому удаление идёт через
  сам pip.

## Проверка

* Локальная сборка образа из ветки и `trivy image` в режиме CI
  (`--ignore-unfixed --exit-code 1 --severity HIGH,CRITICAL`): код 0,
  «Clean (no security findings detected)».
* `tests/unit/deploy/test_ops_compose_integrity.py` —
  `test_system_pip_removed_from_runtime_image`.

## Не покрыто

* Прогон в CI после слияния: база уязвимостей Trivy на момент прогона может
  отличаться от локальной.
