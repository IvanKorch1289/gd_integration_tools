"""Пакет RPA-операций: фасад с реэкспортом 17 процессоров (по одному на файл).

Классы <Name>Processor лежат в <name>processor.py: archive, csvread,
csvwrite, decrypt, encrypt, filedelete, filelist, filemove, filewatch,
filtereddirectoryscan, ftpupload, hash, httprequest, imageocr,
imageresize, regex, templaterender. У всех required_capability и audit_event.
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
