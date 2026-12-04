"""Enrichment processors package (decomp from enrichment.py 523 LOC).

8 processor classes decomposed в 5 files (per enrichment type):
- ``geo_ip.py``: GeoIpProcessor
- ``jwt.py``: JwtSignProcessor, JwtVerifyProcessor
- ``compression.py``: CompressProcessor, DecompressProcessor
- ``webhook.py``: WebhookSignProcessor, WebhookSignVerifyProcessor
- ``deadline.py``: DeadlineProcessor

Backward-compat: ``from src.backend.dsl.engine.processors.enrichment import GeoIpProcessor`` works.
"""

from __future__ import annotations

from src.backend.dsl.engine.processors.enrichment.compression import (
    CompressProcessor,
    DecompressProcessor,
)
from src.backend.dsl.engine.processors.enrichment.deadline import DeadlineProcessor
from src.backend.dsl.engine.processors.enrichment.geo_ip import GeoIpProcessor
from src.backend.dsl.engine.processors.enrichment.jwt import (
    JwtSignProcessor,
    JwtVerifyProcessor,
)
from src.backend.dsl.engine.processors.enrichment.webhook import (
    WebhookSignProcessor,
    WebhookSignVerifyProcessor,
)

__all__ = (
    "CompressProcessor",
    "DeadlineProcessor",
    "DecompressProcessor",
    "GeoIpProcessor",
    "JwtSignProcessor",
    "JwtVerifyProcessor",
    "WebhookSignProcessor",
    "WebhookSignVerifyProcessor",
)
