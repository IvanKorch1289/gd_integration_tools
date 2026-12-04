"""Флаги функциональности: AI/RAG и DSL/workflow.

Поля — default-OFF; переменная окружения = ``FEATURE_<ИМЯ_ПОЛЯ>``.
Миксин ``Sprint7Flags`` входит в :class:`FeatureFlags` через множественное наследование.

AI+RAG:
- ``multi_agent_supervisor_enabled``
- ``voice_image_gen_enabled``
- ``voice_stt_tts_enabled``

DSL+Workflow:
- ``dsl_blueprints_migrate``
- ``workflow_versioning_strict``
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Sprint7Flags(BaseSettings):
    """AI/RAG и DSL/workflow — mixin :class:`FeatureFlags`."""

    model_config = SettingsConfigDict(env_prefix="FEATURE_", extra="forbid")

    # ─── К4 AI+RAG (multi-agent + voice/image) ─────────────────
    multi_agent_supervisor_enabled: bool = Field(
        default=True,
        title="LangGraph multi-agent supervisor (handoff между специализированными агентами)",
        description=(
            "K4 Sprint 7. Owner: K4 AI/RAG. ETA: S7. "
            "Активирует MultiAgentSupervisor (services/ai/multi_agent/supervisor.py) — "
            "LangGraph supervisor pattern + handoff_to(agent_name) tool. "
            "Reference implementation для credit-pipeline "
            "(supervisor=credit_orchestrator, agents=[scoring_agent, document_parser_agent, decision_agent]). "
            "default-OFF до staging-smoke с реальным LLM-провайдером."
        ),
    )

    voice_image_gen_enabled: bool = Field(
        default=True,
        title="Voice (Whisper STT + Coqui TTS) + Image generation wrappers",
        description=(
            "K4 Sprint 7. Owner: K4 AI/RAG. ETA: S7. "
            "Активирует WhisperSTTService / CoquiTTSService (services/ai/voice/) + "
            "LiteLLMImageGenerationService (services/ai/image_generation/litellm_image.py). "
            "Lazy-import openai-whisper / TTS / litellm.image_generation(). "
            "default-OFF до установки voice extras и staging-smoke."
        ),
    )

    voice_stt_tts_enabled: bool = Field(
        default=True,
        title="Whisper STT + Coqui TTS wrappers (voice pipeline)",
        description=(
            "K4 Sprint 7. Owner: K4 AI/RAG. ETA: S7. "
            "Активирует WhisperSTTService.transcribe() / CoquiTTSService.synthesize() "
            "поверх openai-whisper и Coqui TTS (extras [ai-voice]). "
            "Lazy-import тяжёлых SDK; default-OFF до установки extras и staging-smoke."
        ),
    )

    # ─── DSL+Workflow ────────────────────────────────────────
    dsl_blueprints_migrate: bool = Field(
        default=True,
        title="Deprecation-warning для legacy импортов src.backend.dsl.macros",
        description=(
            "K3 Sprint 7 (wave:s7/k3-dsl-blueprints-migrate). Owner: K3 DSL/Workflow. "
            "ETA: S7. Активирует DeprecationWarning при импорте через shim "
            "'from src.backend.dsl.macros import X' — реальная реализация теперь "
            "в src.backend.dsl.blueprints.macros. default-OFF (1-2 sprint grace-period). "
            "После shim удаляется."
        ),
    )

    workflow_versioning_strict: bool = Field(
        default=True,
        title="Strict workflow versioning + Temporal patched-API integration",
        description=(
            "K3 Sprint 7 (wave:s7/k3-workflow-versioning). Owner: K3 DSL/Workflow. "
            "ETA: S7. Активирует WorkflowVersionRegistry strict-mode: "
            "несовместимая мажорная версия → ValueError на register; "
            "интеграция с temporalio.workflow.patched(patch_id) для миграций между "
            "версиями. default-OFF до интеграции с Temporal cluster и staging-smoke."
        ),
    )


__all__ = ("Sprint7Flags",)
