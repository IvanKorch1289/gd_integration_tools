"""Пакет переэкспортирует процессоры — аналоги Camel-компонентов для DSL.
Каждый класс лежит в отдельном одноимённом модуле в нижнем регистре:
работа с БД и HTTP (``DatabaseQueryProcessor``, ``HttpCallProcessor``),
файлы и S3 (``FileReadProcessor``, ``FileWriteProcessor``,
``S3ReadProcessor``, ``S3WriteProcessor``), опрос action и таймер
(``PollingConsumerProcessor``, ``TimerProcessor``).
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
