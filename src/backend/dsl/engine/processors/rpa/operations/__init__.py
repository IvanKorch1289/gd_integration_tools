"""RPA operations package (decomp from rpa/operations.py 478 LOC).

9 processor classes → 9 files (per-processor file split).
Expansion: +8 processors (CsvRead/Write, FileDelete/List/Watch,
FilteredDirectoryScan, FtpUpload, HttpRequest).

Backward-compat: ``from src.backend.dsl.engine.processors.rpa.operations import FileMoveProcessor``
and ``FileDeleteProcessor`` etc. work — все 17 процессоров re-exported.

(multi-agent audit, general-8): 7 processors были
в files но НЕ в ``__all__`` → external ``from src.backend.dsl.engine.processors.rpa.operations
import FileDeleteProcessor`` падал с ImportError. Все 8 missing добавляются
ниже (1 дополнительный — FilteredDirectoryScanProcessor из D166).
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.rpa.operations.archiveprocessor import (
    ArchiveProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.csvreadprocessor import (
    CsvReadProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.csvwriteprocessor import (
    CsvWriteProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.decryptprocessor import (
    DecryptProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.encryptprocessor import (
    EncryptProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.filedeleteprocessor import (
    FileDeleteProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.filelistprocessor import (
    FileListProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.filemoveprocessor import (
    FileMoveProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.filewatchprocessor import (
    FileWatchProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.filtereddirectoryscanprocessor import (
    FilteredDirectoryScanProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.ftpuploadprocessor import (
    FtpUploadProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.hashprocessor import HashProcessor
from src.backend.dsl.engine.processors.rpa.operations.httprequestprocessor import (
    HttpRequestProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.imageocrprocessor import (
    ImageOcrProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.imageresizeprocessor import (
    ImageResizeProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.regexprocessor import (
    RegexProcessor,
)
from src.backend.dsl.engine.processors.rpa.operations.templaterenderprocessor import (
    TemplateRenderProcessor,
)

__all__ = (
    "ArchiveProcessor",
    # Для backward-compat после разделения operations:
    "CsvReadProcessor",
    "CsvWriteProcessor",
    "DecryptProcessor",
    "EncryptProcessor",
    "FileDeleteProcessor",
    "FileListProcessor",
    "FileMoveProcessor",
    "FileWatchProcessor",
    "FilteredDirectoryScanProcessor",
    "FtpUploadProcessor",
    "HashProcessor",
    "HttpRequestProcessor",
    "ImageOcrProcessor",
    "ImageResizeProcessor",
    "RegexProcessor",
    "TemplateRenderProcessor",
)
