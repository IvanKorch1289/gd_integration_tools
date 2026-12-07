"""Пакет отвечает за классы LLM-провайдеров и их подключение к AI-агенту.

Реэкспортирует :class:`ClaudeProvider`, :class:`GeminiProvider`,
:class:`OllamaProvider`, :class:`OpenAIProvider`, ``YandexGPTProvider``,
``GigaChatProvider`` и ``SaluteSpeechProvider`` (интерфейс ``name``,
``extract_text``, ``chat``, ``embeddings``); ``register_extended_providers``.
"""

from __future__ import annotations

from src.backend.services.ai.ai_providers.claude import ClaudeProvider
from src.backend.services.ai.ai_providers.gemini import GeminiProvider
from src.backend.services.ai.ai_providers.helpers import register_extended_providers
from src.backend.services.ai.ai_providers.ollama import OllamaProvider
from src.backend.services.ai.ai_providers.openai import OpenAIProvider
from src.backend.services.ai.ai_providers.russian import (
    GigaChatProvider,  # FW4
    SaluteSpeechProvider,  # FW4
    YandexGPTProvider,  # FW4
)

__all__ = (
    "ClaudeProvider",
    "GeminiProvider",
    "GigaChatProvider",  # FW4: Russian provider
    "OllamaProvider",
    "OpenAIProvider",
    "SaluteSpeechProvider",  # FW4: Russian provider
    "YandexGPTProvider",  # FW4: Russian provider
    "register_extended_providers",
)
