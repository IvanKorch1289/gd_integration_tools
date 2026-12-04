"""RPA (Robotic Process Automation) processors package.

16 processor classes, decomposed в ``documents.py`` / ``operations.py`` / ``system.py``
per domain.

Backward-compat: ``from src.backend.dsl.engine.processors.rpa import ArchiveProcessor``
works через re-exports ниже.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.rpa.documents import (
    ExcelReadProcessor,
    PdfMergeProcessor,
    PdfReadProcessor,
    WordReadProcessor,
    WordWriteProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations import (
    ArchiveProcessor,
    DecryptProcessor,
    EncryptProcessor,
    FileMoveProcessor,
    HashProcessor,
    ImageOcrProcessor,
    ImageResizeProcessor,
    RegexProcessor,
    TemplateRenderProcessor,
)
from src.backend.dsl.engine.processors.rpa.system import (
    EmailComposeProcessor,
    ShellExecProcessor,
)

__all__ = (
    "ArchiveProcessor",
    "DecryptProcessor",
    "EmailComposeProcessor",
    "EncryptProcessor",
    "ExcelReadProcessor",
    "FileMoveProcessor",
    "HashProcessor",
    "ImageOcrProcessor",
    "ImageResizeProcessor",
    "PdfMergeProcessor",
    "PdfReadProcessor",
    "RegexProcessor",
    "ShellExecProcessor",
    "TemplateRenderProcessor",
    "WordReadProcessor",
    "WordWriteProcessor",
)
