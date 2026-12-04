"""AD directory client package (decomp from ad_directory_client.py 457 LOC).

4 classes -> 2 files (per-concern):
- ``state.py``: AdAuthError + AdServerConfig + AdSearchEntry (3 data classes)
- ``client.py``: AdDirectoryClient (7 methods)

Backward-compat: ``from src.backend.services.auth.ad_directory_client import AdDirectoryClient`` works.
"""

from __future__ import annotations

from src.backend.services.auth.ad_directory_client.client import AdDirectoryClient
from src.backend.services.auth.ad_directory_client.state import (
    AdAuthError,
    AdSearchEntry,
    AdServerConfig,
)

__all__ = ("AdAuthError", "AdDirectoryClient", "AdSearchEntry", "AdServerConfig")
