"""Path-safety guard в файловых DSL-процессорах (parse_file, multimodal).

Путь из недоверенного body обязан проходить ``validate_path`` (allowlist
``DSL_ALLOWED_PATHS``, запрет ``..``) — как file_watch/fs_directory_scan/
rpa/documents. Без guard'а процессор читал произвольный файл ФС
(эксфильтрация в body / отправка внешнему LLM-API).
"""

from __future__ import annotations

import tempfile
from typing import Any

import pytest

from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange, Message


def _ex(body: Any = None) -> Exchange[Any]:
    return Exchange(in_message=Message(body=body, headers={}))


def _ctx(**kwargs: Any) -> ExecutionContext:
    return ExecutionContext(**kwargs)


def _allow_tmp(monkeypatch: pytest.MonkeyPatch) -> str:
    """Разрешить tempdir (там же пишем fixture-файлы)."""
    monkeypatch.setenv("DSL_ALLOWED_PATHS", tempfile.gettempdir())
    return tempfile.gettempdir()


# ── parse_file ──


@pytest.mark.asyncio
async def test_parse_file_blocks_path_outside_allowlist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Путь вне allowlist (/etc/passwd) → exchange.fail, файл не читается."""
    from src.backend.dsl.engine.processors.parse_file import ParseFileProcessor

    _allow_tmp(monkeypatch)
    proc = ParseFileProcessor(format="json", source_from="body.path")
    ex = _ex({"path": "/etc/passwd"})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "blocked" in (ex.error or "")
    assert "records" not in (ex.in_message.body or {})


@pytest.mark.asyncio
async def test_parse_file_blocks_traversal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """``..`` в пути к СУЩЕСТВУЮЩЕМУ файлу → fail (несуществующий
    path-подобный — контент, читать нечего)."""
    from pathlib import Path as _P

    from src.backend.dsl.engine.processors.parse_file import ParseFileProcessor

    secret = _P(str(tmp_path) + "-sibling") / "secret.json"
    secret.parent.mkdir(exist_ok=True)
    secret.write_text("{}")
    monkeypatch.setenv("DSL_ALLOWED_PATHS", str(tmp_path))
    proc = ParseFileProcessor(format="json", source_from="body.path")
    ex = _ex({"path": str(tmp_path / ".." / secret.parent.name / "secret.json")})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "traversal" in (ex.error or "").lower()


@pytest.mark.asyncio
async def test_parse_file_reads_allowed_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """Путь внутри allowlist читается как раньше (regression-guard фикса)."""
    from src.backend.dsl.engine.processors.parse_file import ParseFileProcessor

    target = tmp_path / "rows.json"
    target.write_text('[{"x": 1}]')
    monkeypatch.setenv("DSL_ALLOWED_PATHS", str(tmp_path))
    proc = ParseFileProcessor(format="json", source_from="body.path")
    ex = _ex({"path": str(target)})
    await proc.process(ex, _ctx())
    assert ex.status.value != "failed", ex.error
    assert ex.in_message.body["records"] == [{"x": 1}]


@pytest.mark.asyncio
async def test_parse_file_content_string_not_validated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """str-контент (json/xml-эвристика и не-path-подобные) — не путь."""
    from src.backend.dsl.engine.processors.parse_file import ParseFileProcessor

    # allowlist = заведомо пустой префикс: если контент уйдёт в validate_path — fail
    monkeypatch.setenv("DSL_ALLOWED_PATHS", "/nonexistent")
    proc = ParseFileProcessor(format="json", source_from="body.data")
    ex = _ex({"data": '{"x": 1}'})
    await proc.process(ex, _ctx())
    assert ex.status.value != "failed", ex.error
    assert ex.in_message.body["records"] == [{"x": 1}]

    # однострочный csv-контент без признаков пути тоже не guard'ится
    # (первая строка — header, данных нет: важно, что не «blocked»)
    csv_proc = ParseFileProcessor(format="csv", source_from="body.data")
    ex2 = _ex({"data": "1,foo"})
    await csv_proc.process(ex2, _ctx())
    assert ex2.status.value != "failed", ex2.error
    assert ex2.in_message.body["records"] == []


@pytest.mark.asyncio
async def test_parse_file_rejects_oversized_input(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """Вход сверх max-bytes — fail до парсинга (OOM-guard).

    Гигантский файл (или сконструированный bytes в body) не должен
    попадать целиком в память без отказа.
    """
    from src.backend.dsl.engine.processors import parse_file
    from src.backend.dsl.engine.processors.parse_file import ParseFileProcessor

    monkeypatch.setenv("DSL_ALLOWED_PATHS", str(tmp_path))
    monkeypatch.setattr(parse_file, "_MAX_INPUT_BYTES", 64)
    big = b"x" * 65
    proc = ParseFileProcessor(format="json", source_from="body.data")
    ex = _ex({"data": big})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "max" in (ex.error or "").lower()


@pytest.mark.asyncio
async def test_parse_file_relative_path_like_blocked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """str с os.sep к СУЩЕСТВУЮЩЕМУ файлу вне allowlist — blocked."""
    from src.backend.dsl.engine.processors.parse_file import ParseFileProcessor

    outside = tmp_path / "secret.json"
    outside.write_text("{}")
    monkeypatch.setenv("DSL_ALLOWED_PATHS", str(tmp_path / "allowed"))
    proc = ParseFileProcessor(format="json", source_from="body.path")
    ex = _ex({"path": str(outside)})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "blocked" in (ex.error or "")


@pytest.mark.asyncio
async def test_parse_file_nonexistent_path_like_is_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """path-подобная строка, которой НЕТ на диске — контент, не атака.

    «1,2,01/02/2026» (однострочная csv-строка с '/' в дате, без
    переводов строк) — легитимный контент; после path-эвристики ложно
    блокировался как путь вне allowlist. Fail-closed остаётся для
    СУЩЕСТВУЮЩИХ путей вне allowlist.
    """
    from src.backend.dsl.engine.processors.parse_file import ParseFileProcessor

    monkeypatch.setenv("DSL_ALLOWED_PATHS", "/nonexistent")
    proc = ParseFileProcessor(format="csv", source_from="body.data")
    ex = _ex({"data": "1,2,01/02/2026"})  # однострочный, без \n
    await proc.process(ex, _ctx())
    assert ex.status.value != "failed", ex.error
    # первая строка — header, строк данных нет; важно — не «blocked»
    assert ex.in_message.body["records"] == []


# ── markitdown_extract ──


@pytest.mark.asyncio
async def test_markitdown_blocks_path_outside_allowlist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.backend.dsl.engine.processors.multimodal_steps import (
        MarkitdownExtractProcessor,
    )

    _allow_tmp(monkeypatch)
    proc = MarkitdownExtractProcessor(source_from="body.file")
    ex = _ex({"file": "/etc/passwd"})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "blocked" in (ex.error or "")


# ── whisper_transcribe ──


@pytest.mark.asyncio
async def test_whisper_blocks_path_outside_allowlist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Произвольный путь не уходит внешнему LLM-API (guard до litellm)."""
    from src.backend.dsl.engine.processors.multimodal_steps import (
        WhisperTranscribeProcessor,
    )

    _allow_tmp(monkeypatch)
    proc = WhisperTranscribeProcessor(source_from="body.file")
    ex = _ex({"file": "/etc/passwd"})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "blocked" in (ex.error or "")


# ── clip_embed / blip2_caption (guard медиа-источников) ──


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("processor_name", "label"),
    [("clip_embed", "clip_embed"), ("blip2_caption", "blip2_caption")],
)
async def test_media_processors_block_local_path(
    monkeypatch: pytest.MonkeyPatch, processor_name: str, label: str
) -> None:
    """Локальный путь вне allowlist не уходит litellm (он бы b64-кодировал
    файл и отправил внешнему API)."""
    from src.backend.dsl.engine.processors import multimodal_steps as mod

    _allow_tmp(monkeypatch)
    proc_cls = getattr(
        mod,
        {"clip_embed": "ClipEmbedProcessor", "blip2_caption": "Blip2CaptionProcessor"}[
            processor_name
        ],
    )
    proc = proc_cls(source_from="body.file")
    ex = _ex({"file": "/etc/passwd"})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert f"{label} blocked" in (ex.error or "")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("processor_name", "factory_name"),
    [("clip_embed", "ClipEmbedProcessor"), ("blip2_caption", "Blip2CaptionProcessor")],
)
async def test_media_processors_pass_url_and_b64(
    monkeypatch: pytest.MonkeyPatch, processor_name: str, factory_name: str
) -> None:
    """http(s)-URL и inline base64 проходят guard (ошибка — от litellm,
    не «blocked»)."""
    import base64 as _b64
    import secrets as _secrets

    from src.backend.dsl.engine.processors import multimodal_steps as mod

    _allow_tmp(monkeypatch)
    proc_cls = getattr(mod, factory_name)
    # реальный base64 бинарного шума: '/'+padding в середине неизбежны
    # (первый байт фиксирован: старшие 6 бит дают 'L' — фикстура не
    # флакает на законный блок b64-с-первым-'/', это отдельный кейс)
    b64 = _b64.b64encode(b"/" + _secrets.token_bytes(511)).decode()
    assert b64[0] == "L"
    for source in ("https://cdn.example.com/img.png", b64):
        proc = proc_cls(source_from="body.file")
        ex = _ex({"file": source})
        await proc.process(ex, _ctx())
        assert "blocked" not in (ex.error or ""), source


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("processor_name", "factory_name"),
    [("clip_embed", "ClipEmbedProcessor"), ("blip2_caption", "Blip2CaptionProcessor")],
)
async def test_media_processors_block_slashy_b64_lookalike(
    monkeypatch: pytest.MonkeyPatch, processor_name: str, factory_name: str
) -> None:
    """Абсолютный путь 256+ из b64-символов — не «base64»: guard.

    Путь ``/root/``+252 буквы матчится b64-классом (в нём есть ``/``),
    но отсекается ДО матча признаком абсолютности — иначе уходил в
    litellm без validate_path (эксфильтрация).
    """
    from src.backend.dsl.engine.processors import multimodal_steps as mod

    _allow_tmp(monkeypatch)
    proc_cls = getattr(mod, factory_name)
    source = "/root/" + "s" * 252
    proc = proc_cls(source_from="body.file")
    ex = _ex({"file": source})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "blocked" in (ex.error or "")
