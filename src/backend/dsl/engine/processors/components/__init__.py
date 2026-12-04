"""Components processors package (decomp from components.py 479 LOC).

8 processor classes → 8 files (per-processor file split).

Backward-compat: ``from src.backend.dsl.engine.processors.components import HttpCallProcessor`` works.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.components.databasequeryprocessor import (
    DatabaseQueryProcessor,
)
from src.backend.dsl.engine.processors.components.filereadprocessor import (
    FileReadProcessor,
)
from src.backend.dsl.engine.processors.components.filewriteprocessor import (
    FileWriteProcessor,
)
from src.backend.dsl.engine.processors.components.httpcallprocessor import (
    HttpCallProcessor,
)
from src.backend.dsl.engine.processors.components.pollingconsumerprocessor import (
    PollingConsumerProcessor,
)
from src.backend.dsl.engine.processors.components.s3readprocessor import S3ReadProcessor
from src.backend.dsl.engine.processors.components.s3writeprocessor import (
    S3WriteProcessor,
)
from src.backend.dsl.engine.processors.components.timerprocessor import TimerProcessor

__all__ = (
    "DatabaseQueryProcessor",
    "FileReadProcessor",
    "FileWriteProcessor",
    "HttpCallProcessor",
    "PollingConsumerProcessor",
    "S3ReadProcessor",
    "S3WriteProcessor",
    "TimerProcessor",
)
