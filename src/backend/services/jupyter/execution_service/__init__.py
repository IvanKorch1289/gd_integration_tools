"""Предоставляет сервисы выполнения Jupyter-ноутбуков и фабрику backend-ов.

:class:`NotebookExecutionService` (``core_mixin.py``, ``io_mixin.py``,
``jupyter_mixin.py``) выполняет ячейки на сервере пользователя JupyterHub.
Остальные backend-ы — ``backend.py`` (nbclient), ``papermill_backend.py``,
``e2b_backend.py``; выбирает их :class:`ExecutionBackendFactory`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING as TYPE_CHECKING

from src.backend.core.clients.jupyter_hub import JupyterHubClient as JupyterHubClient
from src.backend.core.config.services.jupyter_hub import (
    JupyterHubSettings as JupyterHubSettings,
)
from src.backend.services.jupyter.execution_service.backend import (
    NbClientExecutionBackend,
)
from src.backend.services.jupyter.execution_service.core_mixin import CoreMixin  # MRO
from src.backend.services.jupyter.execution_service.e2b_backend import (
    E2BExecutionBackend,
)
from src.backend.services.jupyter.execution_service.errors import JupyterExecutionError
from src.backend.services.jupyter.execution_service.factory import (
    BackendKind,
    ExecutionBackendFactory,
)
from src.backend.services.jupyter.execution_service.io_mixin import IOMixin  # MRO
from src.backend.services.jupyter.execution_service.jupyter_mixin import (
    JupyterBackendMixin,  # MRO
)
from src.backend.services.jupyter.execution_service.kernelspec import (
    DEFAULT_FALLBACK_SPECS,
    KernelSpecDiscovery,
)
from src.backend.services.jupyter.execution_service.papermill_backend import (
    PapermillExecutionBackend,
)

__all__ = (
    "DEFAULT_FALLBACK_SPECS",
    "BackendKind",
    "E2BExecutionBackend",
    "ExecutionBackendFactory",
    "JupyterExecutionError",
    "KernelSpecDiscovery",
    "NbClientExecutionBackend",
    "NotebookExecutionService",
    "PapermillExecutionBackend",
)


class NotebookExecutionService(CoreMixin, IOMixin, JupyterBackendMixin):
    """Jupyter notebook execution service (3 mixins = 8 methods + 2 core)."""

    # Без ``__slots__``: нужны атрибуты экземпляра (``_settings``/``_hub``).
    # Обычный ``__dict__``; лишняя память незначительна (один экземпляр на приложение).
    def __init__(self, settings: JupyterHubSettings) -> None:
        self._settings = settings
        self._hub = JupyterHubClient(settings)

    @staticmethod
    def _server_to_ws_url(server_url: str) -> str:
        """Convert ``http(s)://host`` to ``ws(s)://host``."""
        if server_url.startswith("https://"):
            return server_url.replace("https://", "wss://", 1)
        return server_url.replace("http://", "ws://", 1)
