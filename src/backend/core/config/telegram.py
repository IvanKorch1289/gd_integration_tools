"""Настройки Telegram Bot.

Класс задаёт единый bot-channel контракт для Telegram. Клиент —
:class:`~src.backend.infrastructure.clients.external.telegram_bot.TelegramBotClient`
(прямые HTTP вызовы к Bot API), DSL-процессоры —
``dsl.engine.processors.telegram``. Здесь только декларация settings.
"""

from typing import ClassVar, Literal

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from src.backend.core.config.integration_base import BaseBotChannelSettings

__all__ = ("TelegramBotSettings", "telegram_bot_settings")


class TelegramBotSettings(BaseBotChannelSettings):
    """Telegram Bot API настройки.

    Контракт совпадает с ``ExpressSettings`` через общий
    ``BaseBotChannelSettings``: одинаковые поля для bot-каналов
    разных мессенджеров. Реализация клиента — ``TelegramBotClient``.

    Telegram Bot API использует токен формата ``{bot_id}:{secret_key}``,
    поэтому ``token`` собирается как computed property.
    """

    yaml_group: ClassVar[str] = "telegram"
    model_config = SettingsConfigDict(env_prefix="TELEGRAM_", extra="forbid")

    # Override base_url default специфичным для Telegram значением.
    base_url: str = Field(
        default="https://api.telegram.org",
        title="Base URL Telegram Bot API",
        description="HTTPS endpoint Telegram Bot API",
        examples=["https://api.telegram.org"],
    )
    default_chat_id: str = Field(
        default="",
        title="Чат по умолчанию",
        description="Numeric chat_id для broadcast notifications",
    )
    parse_mode: Literal["HTML", "MarkdownV2", "Markdown", ""] = Field(
        default="HTML",
        title="Режим разметки",
        description="Режим парсинга сообщений по умолчанию",
    )
    disable_notification: bool = Field(
        default=False,
        title="Без звука",
        description="Отправлять сообщения с отключёнными уведомлениями",
    )
    polling_mode: bool = Field(
        default=False,
        title="Long-polling",
        description=(
            "True = long-polling (getUpdates); False = webhook. "
            "Для prod рекомендуется webhook."
        ),
    )

    @property
    def token(self) -> str:
        """Полный токен бота для Bot API (``{bot_id}:{secret_key}``).

        Возвращает пустую строку, если bot_id или secret_key не заданы,
        чтобы при ``enabled=False`` не падать на пустых полях.

        ADR-0378: ``secret_key`` — ``SecretStr``, поэтому значение
        достаётся через :func:`secret_value` (публичный контракт — строка).
        """
        from src.backend.core.config.secret import secret_value

        secret = secret_value(self.secret_key)
        if not self.bot_id or not secret:
            return ""
        return f"{self.bot_id}:{secret}"


telegram_bot_settings = TelegramBotSettings()
