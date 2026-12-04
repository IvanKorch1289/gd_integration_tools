"""SAML package.

Расширение flat-модуля :mod:`src.backend.core.auth.saml_backend` до пакета
с разделением:

* :mod:`saml_backend` — низкоуровневый класс :class:`SamlBackend`;
* :mod:`sp_handler` — высокоуровневый orchestrator SP-initiated SSO flow
  (login redirect + ACS endpoint helpers).

Re-export для backwards-compat: импорт ``from src.backend.core.auth.saml import
SamlBackend`` работает наравне с историческим ``saml_backend`` модулем.
"""

from __future__ import annotations

from src.backend.core.auth.saml.sp_handler import SamlSpHandler, SpInitiatedLoginResult
from src.backend.core.auth.saml_backend import (
    IdpMetadata,
    SamlAuthResult,
    SamlBackend,
    SamlConfig,
    SamlError,
)

__all__ = (
    "IdpMetadata",
    "SamlAuthResult",
    "SamlBackend",
    "SamlConfig",
    "SamlError",
    "SamlSpHandler",
    "SpInitiatedLoginResult",
)
