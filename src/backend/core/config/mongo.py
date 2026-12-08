"""Настройки подключения к MongoDB.

Выделено из ``core/config/database.py`` для разделения SQL/NoSQL слоёв
конфигурации (заранее, до появления потребителей).
"""

from typing import ClassVar

from pydantic import Field, SecretStr, computed_field, field_serializer
from pydantic_settings import SettingsConfigDict

from src.backend.core.config.base import mask_url_password
from src.backend.core.config.config_loader import BaseSettingsWithLoader

__all__ = ("MongoConnectionSettings", "mongo_connection_settings")


class MongoConnectionSettings(BaseSettingsWithLoader):
    """Настройки подключения к MongoDB.

    Содержит параметры для работы с MongoDB, включая настройки пула соединений.
    """

    yaml_group: ClassVar[str] = "mongo"
    model_config = SettingsConfigDict(env_prefix="MONGO_", extra="forbid")

    enabled: bool = Field(
        default=True,
        description=(
            "Включить интеграцию с MongoDB. Для dev_light устанавливается "
            "``false`` через ``config_profiles/dev_light.yml``."
        ),
    )

    username: str = Field(
        ...,
        title="Пользователь",
        description="Имя пользователя с правами на базу",
        examples=["mongo_admin"],
    )

    password: SecretStr = Field(
        ...,
        title="Пароль",
        min_length=8,
        description="Пароль для аутентификации в MongoDB",
        examples=["M0ng0Pa$$w0rd"],
    )

    name: str = Field(
        ...,
        title="База данных",
        description="Наименование базы данных, к которой будет осуществляться подключение",
        examples=["myapp_prod", "mydb"],
    )

    host: str = Field(
        ..., title="Хост", description="Сервер MongoDB", examples=["mongo.example.com"]
    )

    port: int = Field(
        ...,
        title="Порт",
        ge=1,
        le=65535,
        description="Порт для подключения к MongoDB",
        examples=[27017],
    )

    min_pool_size: int = Field(
        ...,
        title="Мин. размер пула",
        ge=1,
        le=500,
        description="Минимальное количество соединений в пуле",
        examples=[50],
    )

    max_pool_size: int = Field(
        ...,
        title="Макс. размер пула",
        ge=1,
        le=500,
        description="Максимальное количество соединений в пуле",
        examples=[100],
    )

    timeout: int = Field(
        ...,
        title="Таймаут",
        description="Время ожидания подключения (миллисекунды)",
        examples=[5000],
    )

    @computed_field(repr=False, description="Строка подключения MongoDB")
    def connection_string(self) -> str:
        """Формирует полную строку подключения с аутентификацией."""
        return (
            f"mongodb://{self.username}:{self.password.get_secret_value()}@"
            f"{self.host}:{self.port}/{self.name}?authSource=admin"
        )

    @field_serializer("connection_string")
    def _serialize_connection_string(self, value: str) -> str:
        """Маскирует пароль в дампе модели (ADR-0378).

        ``repr=False`` скрывает строку подключения только из ``__repr__`` —
        в ``model_dump()`` пароль утекал открытым текстом. Атрибут
        ``connection_string`` остаётся рабочим: драйвер подключается с
        настоящим паролем.
        """
        return mask_url_password(value)


mongo_connection_settings = MongoConnectionSettings()
"""Глобальные настройки MongoDB."""
