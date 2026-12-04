# ruff: noqa: F401 — false positive (optional-import probe / re-export / availability check)
"""AI / RPA / Banking-AI миксин для ``RouteBuilder``.

AILlMMixin (18 AI/LLM methods).
RPAMixin (20 RPA methods).
TextOpsMixin (5) + SystemOpsMixin (7) + BankingScriptsMixin (11) = 23 methods.

All 61 methods now distributed across 5 mixin files.
Stateless: использует ``self._add`` / ``self._add_lazy`` через MRO.
"""

from __future__ import annotations

from typing import TYPE_CHECKING as TYPE_CHECKING

if TYPE_CHECKING:
    from src.backend.dsl.builder import RouteBuilder  # forward ref only

from src.backend.dsl.builders.ai_rpa.ai_llm import (
    AILlMMixin,  # MRO as AILlMMixin  # MRO
)
from src.backend.dsl.builders.ai_rpa.banking_scripts import BankingScriptsMixin  # MRO
from src.backend.dsl.builders.ai_rpa.rpa import RPAMixin  # MRO as RPAMixin  # MRO
from src.backend.dsl.builders.ai_rpa.system_ops import (
    SystemOpsMixin,  # MRO as SystemOpsMixin  # MRO
)
from src.backend.dsl.builders.ai_rpa.text_ops import (
    TextOpsMixin,  # MRO as TextOpsMixin  # MRO
)


class AIRPAMixin(
    BankingScriptsMixin, SystemOpsMixin, TextOpsMixin, RPAMixin, AILlMMixin
):
    """MRO composition: 5 mixins = 18 + 20 + 5 + 7 + 11 = 61 methods."""

    __slots__ = ()
