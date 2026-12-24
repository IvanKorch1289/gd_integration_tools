# ADR-0464 — `markdown_to_html` переведён на `markdown-it-py`; дубль конвертеров `dsl/codec/format_converters` удалён

* Статус: Accepted (2026-12-24)
* Затрагивает: `src/backend/dsl/engine/processors/format_convert/encodings.py`,
  `src/backend/dsl/builders/converters_mixin.py`, `src/backend/dsl/codec/__init__.py`,
  `pyproject.toml`, `uv.lock`, `tools/check_declared_dependencies.py`,
  `tools/check_declared_dependencies_allowlist.txt`,
  `tests/unit/dsl/engine/processors/test_format_convert_runtime.py`; удалены
  `src/backend/dsl/codec/format_converters/` и `tests/unit/dsl/test_format_converters.py`
* Пересматривает: ADR-0132 (разбиение `format_converters.py` на файлы по кодекам)

## Контекст

Шаг DSL `markdown_to_html` (YAML и `RouteBuilder.markdown_to_html()`) шёл в
`FormatConvertProcessor`, которому нужен пакет `markdown`. В зависимостях проекта
пакета нет: в окружение он попадал только со стеком mkdocs из extra `docs`. В CI и
в образе шаг падал, локально работал. `preset` задавался именем расширения
`markdown.extensions`, и его словарь был словарём другой библиотеки.

Там же: `src/backend/dsl/codec/format_converters/` — вторая реализация
Avro/Protobuf/TOML/Markdown/JSONL-конвертаций. Ни маршрут, ни плагин, ни модуль
`src/backend` его не импортировали; живой путь — `FormatConvertProcessor`.

## Решение

1. **`_markdown_to_html` работает через `markdown-it-py`**:
   `MarkdownIt(preset, options_update=...).render(...)`.
2. **Словарь `preset` сменился**: `default` (по умолчанию — таблицы и
   зачёркивания) и `commonmark` (ядро спецификации, без таблиц). Прежние значения
   — имена расширений `markdown.extensions` (`tables` и другие) — отклоняются
   `ValueError` до вызова библиотеки: конфигурацию можно задать словарём, и
   произвольное значение открыло бы больше, чем декларировано.
3. **Разметка HTML во входном тексте экранируется при любом `preset`**
   (`html: False`), автоссылки выключены (`linkify: False`). У пресетов
   `commonmark` и `gfm-like` библиотеки `html=True`, поэтому они не берутся как
   есть. `gfm-like` построен на базе `commonmark` с таблицами и зачёркиваниями и
   при тех же переопределениях отличается от `default` (`xhtmlOut`, `maxNesting`,
   набор правил ядра) — отдельное значение не добавлено.
4. **`markdown-it-py` объявлен в `dependencies`** (`>=4.0,<5.0`): прежде приходил
   транзитивно (через `rich`). Пакет в `uv.lock` уже был — добавлены две строки в
   описание проекта; запись исключения из
   `tools/check_declared_dependencies_allowlist.txt` снята.
5. **`dsl/codec/format_converters/` и его тест удалены.**

## Последствия

* Шаг работает в CI и в образе без extra `docs`.
* DSL-файлы с `preset: tables` (и другими именами расширений) теперь падают с
  понятной ошибкой. Таблицы включены по умолчанию — значение достаточно убрать.
* Вывод содержит экранированную разметку вместо сырой: конвертер больше не
  пропускает HTML из входного текста.
* Отказ без пакета — `ImportError` с именем модуля `markdown_it`.

## Проверка

* Пресеты `markdown-it-py` 4.4.0 исполнением: `default` даёт таблицы и
  зачёркивания, `commonmark` — нет; с `html: False` разметка `<script>` во
  входном тексте экранируется в обоих. Без переопределения у `commonmark` и
  `gfm-like` `html=True`, и та же разметка уходит в вывод как есть.
* `tests/unit/dsl/engine/processors/test_format_convert_runtime.py`: round-trip
  Markdown → HTML → Markdown без `importorskip`; отказ без пакета; `preset` —
  таблица и зачёркивание по умолчанию, `commonmark` без таблиц, экранирование
  разметки, отклонение `tables`, `gfm-like`, словаря и неизвестного имени.
* Наборы `test_format_convert_runtime.py`, `tests/unit/dsl/round_trip/test_format_converters.py`,
  `tests/unit/dsl/builders/test_converters_mixin.py`,
  `tests/unit/docs/test_doc_references.py`,
  `tests/unit/docs/test_workflow_docs_wave20.py` и рэтчет D281 — 284 passed,
  3 skipped (предсуществующие skip);
  `tests/unit/tools/test_check_declared_dependencies.py` и `tests/unit/dsl/codec`
  — 54 passed.
* `tools/check_declared_dependencies.py` — 0 новых необъявленных; ruff и mypy по
  трём изменённым модулям — чисто.
* Полная серия по группам CI (`tools/run_coverage_grouped.sh`): 54 группы,
  26 326 passed, 219 skipped, невыполненных групп нет — на 10 тестов меньше, чем
  в серии ADR-0463 (удалён тест дубля). Две группы упали по 8 тестам, каждый
  запускает subprocess через `.venv/bin/python`; в каталоге прогона (worktree)
  `.venv` нет. Это те же тесты, что в серии ADR-0463, где они пройдены в основном
  дереве.
* Не запускались: сборка образа, `mkdocs build --strict`.

## Не покрыто

* Обратная конвертация `html_to_markdown` не менялась (BeautifulSoup; таблицы и
  вложенные структуры сложнее списков не преобразуются).
* Словарь `preset` и опции сверены с `markdown-it-py` 4.4.0.
