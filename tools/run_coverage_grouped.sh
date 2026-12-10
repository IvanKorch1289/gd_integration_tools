#!/usr/bin/env bash
# Прогон тестов с coverage по группам + объединение (ADR-0453).
#
# Зачем: один монолитный `pytest tests --cov=src/backend` на dev-box падает
# с OOM (артефакт покрытия растёт на 24k тестов, ~45 мин). По группам
# память ограничена размером группы, а итоговый coverage.xml собирается
# через `coverage combine` — цифра сопоставима с монолитным прогоном.
#
# Честность прогона: падение ОДНОЙ группы не прерывает остальные — иначе в
# логе CI группа, которая не выполнялась, неотличима от группы, которая
# прошла. Итог фиксируется в машинно-читаемом файле
# (`artifacts/release/coverage-groups.json`): выполненные, упавшие,
# пропущенные и НЕ ВЫПОЛНЕННЫЕ (исключённые) наборы. Код возврата скрипта —
# ненулевой, если упала хотя бы одна группа (fail-closed на уровне агрегата),
# но `coverage combine`/`coverage xml` выполняются в любом случае → coverage.xml
# собирается даже при частичных падениях.
#
# Использование:
#   tools/run_coverage_grouped.sh [--out coverage.xml] [--pytest-args "..."]
#   tools/run_coverage_grouped.sh --list-groups       # только план, без pytest
#
# Переменные окружения:
#   PYTHON        — интерпретатор (по умолчанию .venv/bin/python)
#   COVERAGE_DIR  — каталог частей покрытия (по умолчанию .coverage-parts)
#   STATUS_OUT    — JSON со статусом групп (по умолчанию
#                   artifacts/release/coverage-groups.json)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

PYTHON="${PYTHON:-.venv/bin/python}"
COVERAGE_DIR="${COVERAGE_DIR:-.coverage-parts}"
OUT="coverage.xml"
STATUS_OUT="${STATUS_OUT:-artifacts/release/coverage-groups.json}"
PYTEST_ARGS=()
LIST_GROUPS=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --out) OUT="$2"; shift 2 ;;
        --pytest-args) read -r -a PYTEST_ARGS <<< "$2"; shift 2 ;;
        --status-out) STATUS_OUT="$2"; shift 2 ;;
        --list-groups) LIST_GROUPS=1; shift ;;
        *) PYTEST_ARGS+=("$1"); shift ;;
    esac
done

shopt -s nullglob

# Наборы, исключённые из основного CI-прогона (ADR-0453):
#   * tests/chaos — свой workflow (.github/workflows/chaos.yml) с живыми
#     брокерами и toxiproxy; фикстуры toxiproxy_* недоступны в обычном
#     прогоне (pytest-toxiproxy не в lock-файле) → «fixture not found»;
#     (testcontainers/pg/redis/browser-кейсы tests/integration — отдельный
#     workflow integration-services.yml; sentinel-integration.yml остаётся
#     под Redis Sentinel failover)
#   * tests/perf — требует optional pytest-benchmark; под xdist benchmark
#     отключается;
# tests/{property,security,tools,workflow} ВОЗВРАЩЕНЫ в CI-прогон
# (2026-12-08): падения починены (дрейф тестов от контрактов ADR-0395/
# fail-fast F-AT3, dead API Exchange.to_dict → clone/model_dump, метка
# runtime в generate_current_metrics, CSP-тест переведён на ASGITransport
# без subprocess-сервера).
#
# tests/smoke ВОЗВРАЩЁН в CI-прогон (2026-12-09): granian/ws-тесты
# приведены к контрактам (graceful_shutdown_timeout, ws-auth 1008),
# skb/http_contract-обёртки поднимают реальные ASGI-серверы в потоках
# (loop-интерференция синглтонов resilience) — сняты точечным
# --deselect по файлам; сами скрипты выполняются в CI отдельными
# шагами release evidence. Маркер `security_env` (make cve-gate,
# зависит от CVE-состояния lock — ADR-0455) исключается -m-фильтром.
#
# Список хранится структурно (массив), а не в `case`-паттерне: из него же
# собираются машинно-читаемый отчёт о НЕ выполненных наборах и план
# `--list-groups` (единый источник правды о том, что вообще выполняется).
EXCLUDED_SUITES=(
    tests/chaos
    tests/perf
)

# Есть ли в каталоге тесты. Пустая группа → pytest «no tests ran» (exit 5)
# и весь прогон падал бы на tests/fixtures/, tests/factories/, __pycache__/.
has_tests() {
    find "$1" -type f -name 'test_*.py' -print -quit 2>/dev/null | grep -q .
}

is_excluded() {
    local dir="${1%/}" suite
    for suite in "${EXCLUDED_SUITES[@]}"; do
        if [[ "$dir" == "$suite" ]]; then
            return 0
        fi
    done
    return 1
}

# План прогонов: "имя<TAB>путь" — общий для реального прогона и
# `--list-groups`. Пустые каталоги (tests/fixtures, tests/factories,
# __pycache__) в план не попадают: pytest всё равно вернул бы «no tests ran».
plan_groups() {
    local dir
    for dir in tests/*/; do
        if [[ "$dir" == "tests/unit/" ]]; then
            continue
        fi
        if is_excluded "${dir%/}"; then
            continue
        fi
        if ! has_tests "${dir%/}"; then
            continue
        fi
        printf 'planned\ttop_%s\t%s\n' "$(basename "${dir%/}")" "${dir%/}"
    done
    for dir in tests/unit/*/; do
        if ! has_tests "${dir%/}"; then
            continue
        fi
        printf 'planned\tunit_%s\t%s\n' "$(basename "${dir%/}")" "${dir%/}"
    done
}

# Результаты групп — для машинно-читаемого отчёта и агрегированного
# fail-closed (одна упавшая группа не должна прятать судьбу остальных).
GROUP_NAMES=()
GROUP_PATHS=()
GROUP_STATUSES=()
GROUP_CODES=()

record_group() {
    GROUP_NAMES+=("$1")
    GROUP_PATHS+=("$2")
    GROUP_STATUSES+=("$3")
    GROUP_CODES+=("$4")
}

# run_group <имя> <путь для отчёта> <аргументы pytest...>
# Всегда возвращает 0: «прогон упал» решает агрегат в конце скрипта, а не
# первая упавшая группа (иначе в логе CI «не выполнялось» неотличимо от
# «упало»).
run_group() {
    local name="$1" report_path="$2"; shift 2
    local target="$1"
    if [[ ! -e "$target" ]]; then
        record_group "$name" "$report_path" "skipped" 0
        return 0
    fi
    if ! has_tests "$target"; then
        echo "[coverage] группа ${name}: тестов нет — пропуск"
        record_group "$name" "$report_path" "skipped" 0
        return 0
    fi
    echo "[coverage] группа: ${name}"
    # Имя части — `.coverage.<group>`: `coverage combine` ищет именно
    # `<dir>/.coverage.*` (при parallel=true ещё и с суффиксом хоста/ pid).
    # Префикс `.coverage.<group>` без точки-разделителя combine не видел →
    # «No data to combine» (exit 1) и итоговый coverage.xml не создавался.
    #
    # `--cov-fail-under=0`: порог 70 % из pyproject применяется к КАЖДОЙ
    # группе, где он недостижим (группа покрывает поддерево src/). Итоговый
    # порог проверяется один раз — на объединённом отчёте (coverage xml) и
    # гейтом tools/check_coverage_gate.py (порог из baseline).
    #
    # `-n 2 --dist loadfile` — канонический CI-режим регрессии. `-n auto`
    # на 15 ГБ / 4 ядра запускает 4 воркера и может привести к OOM.
    #
    # `< /dev/null`: группа запускается из цикла, чей stdin — канал плана
    # (`done < <(plan_groups)`). pytest, читающий унаследованный fd 0, съел бы
    # оставшиеся строки плана, и остальные группы молча выпали бы из отчёта
    # (даже не как «skipped»). stdin группы закрывается явно.
    set +e
    COVERAGE_FILE="${COVERAGE_DIR}/.coverage.${name}" \
        "$PYTHON" -m pytest "$@" \
        --cov=src/backend \
        --cov-report= \
        --cov-fail-under=0 \
        --maxfail=20 \
        -n 2 \
        --dist loadfile \
        -m "not security_env and not requires_pg and not testcontainers and not postgres and not chaos" \
        --deselect tests/smoke/test_http_contract_smoke.py \
        "${PYTEST_ARGS[@]}" < /dev/null
    # Обёртка http_contract_smoke снимается ТОЧЕЧНО по файлу, а не
    # маркером integration: `-m 'not integration'` выкидывал и 8 зелёных
    # штаб-тестов tests/e2e (regression покрытия, находка ревью).
    # skb_mock_e2e вернул в прогон: loop-гонка закрыта rebind'ом
    # HttpClient (10/10 rc=0), обёртка изолирована subprocess'ом. NB: `-m` стоит ДО PYTEST_ARGS намеренно — явный `-m` из
    # --pytest-args осознанно перекрывает фильтр security_env
    # (в pytest побеждает последний `-m`).
    local rc=$?
    set -e
    # 5 = «no tests ran» (например, каталог есть, а собираемых тестов в нём
    # нет). Это не падение: группа пропускается. Любой другой код — ошибка
    # тестов: группа помечается упавшей, прогон продолжается, общий код
    # возврата в конце скрипта — ненулевой (fail-closed на уровне агрегата).
    if [[ $rc -eq 5 ]]; then
        echo "[coverage] группа ${name}: тестов не собрано — пропуск"
        record_group "$name" "$report_path" "skipped" 5
        return 0
    fi
    if [[ $rc -eq 0 ]]; then
        record_group "$name" "$report_path" "passed" 0
    else
        record_group "$name" "$report_path" "failed" "$rc"
        echo "[coverage] группа ${name}: УПАЛА (код ${rc}) — продолжаю остальные" >&2
    fi
    return 0
}

# Машинно-читаемый отчёт: какие группы выполнены, какие упали, какие были
# пропущены и какие наборы НЕ выполнялись вовсе (исключены из прогона).
write_status() {
    local out="$1" combine_rc="$2"
    local i
    mkdir -p "$(dirname "$out")"
    {
        for i in "${!GROUP_NAMES[@]}"; do
            printf '%s\t%s\t%s\t%s\n' \
                "${GROUP_NAMES[$i]}" "${GROUP_PATHS[$i]}" \
                "${GROUP_STATUSES[$i]}" "${GROUP_CODES[$i]}"
        done
    } | "$PYTHON" -c '
import json, sys, time

out, coverage_out, coverage_dir, combine_rc = sys.argv[1:5]
excluded = sys.argv[5:]
groups = []
for line in sys.stdin.read().splitlines():
    if not line.strip():
        continue
    name, path, status, code = line.split("\t")
    groups.append({"name": name, "path": path, "status": status, "exit_code": int(code)})
counts = {"passed": 0, "failed": 0, "skipped": 0}
for group in groups:
    counts[group["status"]] = counts.get(group["status"], 0) + 1
data = {
    "schema_version": 1,
    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "coverage_out": coverage_out,
    "coverage_dir": coverage_dir,
    "coverage_combine_exit_code": int(combine_rc),
    "groups": groups,
    "excluded": [
        {
            "path": path,
            "status": "not_run",
            "reason": "исключён из основного CI-прогона (ADR-0453)",
        }
        for path in excluded
    ],
    "summary": {
        "groups": len(groups),
        "passed": counts.get("passed", 0),
        "failed": counts.get("failed", 0),
        "skipped": counts.get("skipped", 0),
        "not_run": len(excluded),
    },
}
with open(out, "w", encoding="utf-8") as handle:
    json.dump(data, handle, ensure_ascii=False, indent=2)
    handle.write("\n")
' "$out" "$OUT" "$COVERAGE_DIR" "$combine_rc" "${EXCLUDED_SUITES[@]}"
}

# 0) план прогонов (--list-groups): без pytest — для чекера карты наборов
#    (tools/checks/check_test_suite_map.py) и для диагностики «что вообще
#    пойдёт в прогон».
if [[ "$LIST_GROUPS" -eq 1 ]]; then
    plan_groups
    top_files=(tests/unit/test_*.py)
    if [[ ${#top_files[@]} -gt 0 ]]; then
        printf 'planned\tunit_root_files\ttests/unit/test_*.py\n'
    fi
    for suite in "${EXCLUDED_SUITES[@]}"; do
        printf 'excluded\t%s\n' "$suite"
    done
    exit 0
fi

rm -rf "$COVERAGE_DIR"
mkdir -p "$COVERAGE_DIR"
# Старый отчёт о статусе удаляется на старте: прерванный прогон (kill,
# таймаут job'а) не оставляет файл прошлого запуска, выглядящий свежим.
rm -f "$STATUS_OUT"

# 1–2) подкаталоги верхнего уровня tests/ и подкаталоги tests/unit/
# (план формирует plan_groups — тот же список, что и в --list-groups).
while IFS=$'\t' read -r _kind name path; do
    run_group "$name" "$path" "$path"
done < <(plan_groups)

# 3) тестовые модули верхнего уровня tests/unit/test_*.py
# Только test_*.py: первым элементом массива раньше мог быть __init__.py,
# из-за чего has_tests() считал всю группу пустой и пропускал её.
top_files=(tests/unit/test_*.py)
if [[ ${#top_files[@]} -gt 0 ]]; then
    run_group "unit_root_files" "tests/unit/test_*.py" "${top_files[@]}"
fi

# 4) объединение частей и генерация XML
# Старый .coverage в корне (артефакт монолитного прогона) не должен
# смешиваться с частями: иначе цифра покрытия не соответствует этому
# прогону. Файл в .gitignore, артефакт локального прогона.
#
# Combine выполняется ДАЖЕ при упавших группах: покрытие собирается из тех
# частей, которые успели записаться, а не теряется вместе с первой ошибкой.
rm -f .coverage
echo "[coverage] combine: ${COVERAGE_DIR}"
COMBINE_RC=0
if compgen -G "${COVERAGE_DIR}/.coverage.*" > /dev/null; then
    "$PYTHON" -m coverage combine "$COVERAGE_DIR" || COMBINE_RC=$?
    if [[ "$COMBINE_RC" -eq 0 ]]; then
        "$PYTHON" -m coverage xml -o "$OUT" || COMBINE_RC=$?
    fi
else
    echo "[coverage] частей покрытия нет — ${OUT} не создан" >&2
    COMBINE_RC=1
fi

# 5) статус групп + агрегированный fail-closed
write_status "$STATUS_OUT" "$COMBINE_RC"

FAILED_COUNT=0
for status in "${GROUP_STATUSES[@]}"; do
    if [[ "$status" == "failed" ]]; then
        FAILED_COUNT=$((FAILED_COUNT + 1))
    fi
done
if [[ "$FAILED_COUNT" -gt 0 ]]; then
    echo "[coverage] упавших групп: ${FAILED_COUNT} (подробности: ${STATUS_OUT})" >&2
fi
if [[ "$COMBINE_RC" -ne 0 ]]; then
    echo "[coverage] coverage.xml не собран (код ${COMBINE_RC})" >&2
fi
if [[ "$FAILED_COUNT" -gt 0 || "$COMBINE_RC" -ne 0 ]]; then
    exit 1
fi
echo "[coverage] готов: ${OUT}"
