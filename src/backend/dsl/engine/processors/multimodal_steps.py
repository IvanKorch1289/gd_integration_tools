"""DSL processors multimodal-ingest: modality/markitdown/chunk/медиа-AI.

- ``detect_modality`` — расширение/MIME → строка модальности;
- ``markitdown_extract`` — текст из pdf/docx/html через markitdown;
- ``chunk_text`` — разбивка текста на чанки по границе слов;
- ``clip_embed`` / ``blip2_caption`` / ``whisper_transcribe`` — медиа-AI
  через litellm (модель по умолчанию задаётся параметром ``model``,
  фолбэки — text-embedding-3-small / gpt-4o-mini / whisper-1; провайдер
  может не поддерживать операцию — шаг честно fail'ит с сообщением).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from src.backend.dsl.engine.processors._path_safety import (
    PathTraversalError,
    validate_path,
)
from src.backend.dsl.engine.processors.base import BaseProcessor

if TYPE_CHECKING:
    from src.backend.dsl.engine.context import ExecutionContext
    from src.backend.dsl.engine.exchange import Exchange

__all__ = (
    "Blip2CaptionProcessor",
    "ChunkTextProcessor",
    "ClipEmbedProcessor",
    "DetectModalityProcessor",
    "MarkitdownExtractProcessor",
    "WhisperTranscribeProcessor",
)

_B64_RE = re.compile(r"[A-Za-z0-9+/=]{256,}")
"""Inline base64 (полноценное изображение: binary ≥ ~200 байт содержит
``/`` с вероятностью ~1), а не путь.

Пути отсекаются ДО матча — признаком абсолютности (``/``, ``~``):
``/root/``+252 буквы не «base64», хотя и матчится классом. Потолки:
реальный b64, начинающийся с ``/`` (~1.6% сэмплов), неотличим от
абсолютного пути и блокируется — префиксуйте data-байты или передавайте
файлом внутри allowlist; относительный путь из 256+ b64-символов
пройдёт как b64, но такого файла под cwd не бывает (лимит имени 255) —
litellm зафейлится сам."""


def _guarded_image_source(
    exchange: Exchange[Any], label: str, source: str
) -> str | None:
    """Медиа-источник для litellm: http(s)/base64 — как есть, путь — guard.

    Локальный путь из недоверенного body проходит ``validate_path``
    (allowlist): litellm кодирует локальные пути в base64 и отправляет
    внешнему API — иначе произвольный файл ФС уходит наружу. Потолок:
    короткое имя без ``/`` (не b64, не URL) пропускается как есть —
    litellm не найдёт такой файл относительно cwd и зафейлится сам.
    """
    if source.startswith(("http://", "https://")):
        return source
    if not source.startswith(("/", "~")) and _B64_RE.fullmatch(source):
        return source
    try:
        return validate_path(source)
    except PathTraversalError as exc:
        exchange.fail(f"{label} blocked: {exc}")
        return None


_EXT_TO_MODALITY = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "docx",
    ".html": "html",
    ".htm": "html",
    ".md": "html",
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".webp": "webp",
    ".gif": "image",
    ".wav": "audio",
    ".mp3": "audio",
    ".ogg": "audio",
    ".m4a": "audio",
    ".mp4": "video",
}


def _resolve_value(exchange: Exchange[Any], expr: str | None) -> Any:
    """``${expr}``/dotted → значение (общий резолвер, см. ``_resolve_helper``)."""
    from src.backend.dsl.engine.processors.entity._resolve_helper import (
        resolve_path_or_literal,
    )

    return resolve_path_or_literal(exchange, expr)


class DetectModalityProcessor(BaseProcessor):
    """Определить модальность файла (расширение → имя модальности)."""

    def __init__(
        self,
        *,
        source_from: str = "body.file",
        to: str = "body.modality",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "detect_modality")
        self._source_from = source_from
        self._to = to

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Расширение/MIME источника → модальность в ``to``."""
        import mimetypes
        from pathlib import PurePosixPath

        source = _resolve_value(exchange, self._source_from)
        if not isinstance(source, str):
            exchange.fail(f"detect_modality: {self._source_from!r} не строка-имя файла")
            return
        suffix = PurePosixPath(source).suffix.lower()
        modality = _EXT_TO_MODALITY.get(suffix)
        if modality is None:
            mime, _ = mimetypes.guess_type(source)
            modality = mime.split("/")[0] if mime else None
        if modality is None:
            exchange.fail(f"detect_modality: неизвестное расширение {suffix!r}")
            return
        self.set_result(exchange, self._to, modality)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {"detect_modality": {"from": self._source_from, "to": self._to}}


class MarkitdownExtractProcessor(BaseProcessor):
    """Извлечь текст из документа через markitdown (pdf/docx/html/…).

    Источник — только локальный путь внутри path-allowlist; URL (http…)
    блокируется тем же guard'ом — внешних fetch'ей шаг не делает (SSRF).
    """

    def __init__(
        self,
        *,
        source_from: str = "body.file",
        to: str = "body.text",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "markitdown_extract")
        self._source_from = source_from
        self._to = to

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """markitdown.convert(path) → text."""
        import asyncio

        source = _resolve_value(exchange, self._source_from)
        if not isinstance(source, str):
            exchange.fail(f"markitdown_extract: {self._source_from!r} не путь (str)")
            return
        try:
            # guard до импорта библиотеки: путь из недоверенного body —
            # только внутри path-allowlist (иначе чтение произвольного файла ФС)
            source = validate_path(source)
        except PathTraversalError as exc:
            exchange.fail(f"markitdown_extract blocked: {exc}")
            return
        try:
            from markitdown import MarkItDown
        except ImportError as exc:
            exchange.fail(f"markitdown_extract: markitdown недоступен ({exc})")
            return

        def convert() -> str:
            result = MarkItDown().convert(source)
            text = getattr(result, "text_content", None) or getattr(result, "text", "")
            return str(text or "")

        try:
            text = await asyncio.to_thread(convert)
        except Exception as exc:
            exchange.fail(f"markitdown_extract: {type(exc).__name__}: {exc}")
            return
        self.set_result(exchange, self._to, text)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {"markitdown_extract": {"input": self._source_from, "to": self._to}}


class ChunkTextProcessor(BaseProcessor):
    """Разбить текст на чанки до ``chunk_size`` по границе слов."""

    def __init__(
        self,
        *,
        source_from: str,
        chunk_size: int = 1000,
        to: str = "body.chunks",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or f"chunk_text:{chunk_size}")
        if chunk_size <= 0:
            raise ValueError(f"chunk_text: chunk_size должен быть > 0 ({chunk_size})")
        self._source_from = source_from
        self._chunk_size = chunk_size
        self._to = to

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Простой word-boundary сплит (без токенизатора — ceiling: длинные
        неразрывные слова дают чанк длиннее chunk_size; апгрейд — tiktoken)."""
        text = _resolve_value(exchange, self._source_from)
        if not isinstance(text, str):
            exchange.fail(f"chunk_text: {self._source_from!r} не строка")
            return
        chunks: list[str] = []
        current = ""
        for word in text.split():
            candidate = f"{current} {word}".strip()
            if len(candidate) > self._chunk_size and current:
                chunks.append(current)
                current = word
            else:
                current = candidate
        if current:
            chunks.append(current)
        self.set_result(exchange, self._to, chunks)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        return {
            "chunk_text": {
                "input": self._source_from,
                "chunk_size": self._chunk_size,
                "to": self._to,
            }
        }


class ClipEmbedProcessor(BaseProcessor):
    """Эмбеддинг изображения через litellm (image-embedding модель)."""

    def __init__(
        self,
        *,
        source_from: str = "body.file",
        model: str | None = None,
        to: str = "body.embedding",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "clip_embed")
        self._source_from = source_from
        self._model = model
        self._to = to

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """litellm.aembedding(input=[image_path_or_b64])."""
        source = _resolve_value(exchange, self._source_from)
        if not isinstance(source, str):
            exchange.fail(f"clip_embed: {self._source_from!r} не путь (str)")
            return
        source = _guarded_image_source(exchange, "clip_embed", source)
        if source is None:
            return
        try:
            import litellm
        except ImportError as exc:
            exchange.fail(f"clip_embed: litellm недоступен ({exc})")
            return
        model = self._model or "text-embedding-3-small"
        try:
            response = await litellm.aembedding(model=model, input=[source])
        except Exception as exc:
            exchange.fail(f"clip_embed: {type(exc).__name__}: {exc}")
            return
        data = getattr(response, "data", None) or []
        embedding = data[0].get("embedding") if data else None
        self.set_result(exchange, self._to, embedding)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        spec: dict[str, Any] = {"input": self._source_from}
        if self._model:
            spec["model"] = self._model
        spec["to"] = self._to
        return {"clip_embed": spec}


class Blip2CaptionProcessor(BaseProcessor):
    """Описание изображения (caption) через vision-completion litellm."""

    def __init__(
        self,
        *,
        source_from: str = "body.file",
        model: str | None = None,
        to: str = "body.caption",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "blip2_caption")
        self._source_from = source_from
        self._model = model
        self._to = to

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """Vision-модель описывает изображение (image_url из пути/b64)."""
        source = _resolve_value(exchange, self._source_from)
        if not isinstance(source, str):
            exchange.fail(f"blip2_caption: {self._source_from!r} не путь (str)")
            return
        source = _guarded_image_source(exchange, "blip2_caption", source)
        if source is None:
            return
        try:
            import litellm
        except ImportError as exc:
            exchange.fail(f"blip2_caption: litellm недоступен ({exc})")
            return
        model = self._model or "gpt-4o-mini"
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Опиши изображение одним абзацем."},
                    {"type": "image_url", "image_url": {"url": source}},
                ],
            }
        ]
        try:
            response = await litellm.acompletion(model=model, messages=messages)
        except Exception as exc:
            exchange.fail(f"blip2_caption: {type(exc).__name__}: {exc}")
            return
        caption = response.choices[0].message.content if response.choices else None
        self.set_result(exchange, self._to, caption)

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        spec: dict[str, Any] = {"input": self._source_from}
        if self._model:
            spec["model"] = self._model
        spec["to"] = self._to
        return {"blip2_caption": spec}


class WhisperTranscribeProcessor(BaseProcessor):
    """Транскрипция аудио через litellm.atranscription (whisper-семейство)."""

    def __init__(
        self,
        *,
        source_from: str = "body.file",
        model: str | None = None,
        to: str = "body.text",
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "whisper_transcribe")
        self._source_from = source_from
        self._model = model
        self._to = to

    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        """litellm.atranscription(file=path, model=whisper)."""
        source = _resolve_value(exchange, self._source_from)
        if not isinstance(source, str):
            exchange.fail(f"whisper_transcribe: {self._source_from!r} не путь (str)")
            return
        try:
            # guard до litellm: путь из недоверенного body — только внутри
            # path-allowlist (иначе произвольный файл уходит внешнему LLM-API)
            source = validate_path(source)
        except PathTraversalError as exc:
            exchange.fail(f"whisper_transcribe blocked: {exc}")
            return
        try:
            import litellm
        except ImportError as exc:
            exchange.fail(f"whisper_transcribe: litellm недоступен ({exc})")
            return
        model = self._model or "whisper-1"
        try:
            with open(source, "rb") as audio:  # noqa: ASYNC230 — litellm требует file-object
                response = await litellm.atranscription(model=model, file=audio)
        except OSError as exc:
            exchange.fail(f"whisper_transcribe: файл недоступен: {exc}")
            return
        except Exception as exc:
            exchange.fail(f"whisper_transcribe: {type(exc).__name__}: {exc}")
            return
        self.set_result(exchange, self._to, getattr(response, "text", None))

    def to_spec(self) -> dict[str, Any] | None:
        """YAML-spec round-trip."""
        spec: dict[str, Any] = {"input": self._source_from}
        if self._model:
            spec["model"] = self._model
        spec["to"] = self._to
        return {"whisper_transcribe": spec}
