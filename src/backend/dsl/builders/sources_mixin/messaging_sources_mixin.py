from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.backend.dsl.builders.base import RouteBuilder


class MessagingSourcesMixin:
    """messaging source registration (Kafka, Rabbit, MQTT) для ``RouteBuilder``."""

    __slots__ = ()

    @classmethod
    def _from_mq(
        cls,
        route_id: str,
        *,
        transport: str,
        source_label: str,
        topic: str,
        connect_url: str,
        group: str | None = None,
        **kwargs: Any,
    ) -> RouteBuilder:
        """Общий каркас from_kafka/from_rabbit: MQSource + ``<label>:<topic>``."""
        import importlib

        mod = importlib.import_module("src.backend.infrastructure.sources.mq")
        MQSource = mod.MQSource
        source_instance = MQSource(
            source_id=route_id,
            transport=transport,  # type: ignore[arg-type]
            topic=topic,
            group=group,
            connect_url=connect_url,
            **kwargs,
        )
        builder: RouteBuilder = cls(  # type: ignore[call-arg]
            route_id=route_id, source=f"{source_label}:{topic}"
        )
        object.__setattr__(builder, "_source_instance", source_instance)
        return builder

    @classmethod
    def from_kafka(
        cls,
        route_id: str,
        topic: str,
        bootstrap_servers: str,
        group_id: str,
        **kwargs: Any,
    ) -> RouteBuilder:
        """Создаёт маршрут с источником Apache Kafka.

        Лениво импортирует :class:`MQSource` с transport ``kafka``
        из ``infrastructure.sources.mq`` (FastStream + aiokafka).

        Args:
            route_id: Уникальный ID маршрута.
            topic: Имя Kafka-топика.
            bootstrap_servers: Kafka bootstrap servers (``host:port``).
            group_id: Consumer group ID.
            **kwargs: Дополнительные параметры для :class:`MQSource`.

        Returns:
            RouteBuilder с ``source`` установленным в ``kafka:<topic>``.

        Example::

            route = (
                RouteBuilder.from_kafka(
                    "payments.stream",
                    topic="payments",
                    bootstrap_servers="kafka:9092",
                    group_id="payments-consumer",
                )
                .dispatch_action("payments.process")
                .build()
            )

        """
        return cls._from_mq(
            route_id,
            transport="kafka",
            source_label="kafka",
            topic=topic,
            connect_url=bootstrap_servers,
            group=group_id,
            **kwargs,
        )

    @classmethod
    def from_rabbit(
        cls, route_id: str, queue: str, url: str, **kwargs: Any
    ) -> RouteBuilder:
        """Создаёт маршрут с источником RabbitMQ.

        Лениво импортирует :class:`MQSource` с transport ``rabbitmq``
        из ``infrastructure.sources.mq`` (FastStream + aio-pika).

        Args:
            route_id: Уникальный ID маршрута.
            queue: Имя очереди RabbitMQ.
            url: AMQP URL (``amqp://user:pass@host/vhost``).
            **kwargs: Дополнительные параметры для :class:`MQSource`.

        Returns:
            RouteBuilder с ``source`` установленным в ``rabbitmq:<queue>``.

        Example::

            route = (
                RouteBuilder.from_rabbit(
                    "notifications.consumer",
                    queue="notifications",
                    url="amqp://guest:guest@rabbitmq/",
                )
                .dispatch_action("notifications.process")
                .build()
            )

        """
        return cls._from_mq(
            route_id,
            transport="rabbitmq",
            source_label="rabbitmq",
            topic=queue,
            connect_url=url,
            **kwargs,
        )

    @classmethod
    def from_mqtt(
        cls, route_id: str, topic: str, broker_url: str, **kwargs: Any
    ) -> RouteBuilder:
        """Создаёт маршрут с источником MQTT.

        MQTT Source — лёгкий wrapper поверх ``aiomqtt`` (lazy-import).
        ``source`` строка: ``mqtt:<topic>``.

        Args:
            route_id: Уникальный ID маршрута.
            topic: MQTT-топик (поддерживаются wildcards: ``+``, ``#``).
            broker_url: URL брокера (``mqtt://host:1883`` или ``mqtts://host:8883``).
            **kwargs: Дополнительные параметры (qos, client_id и др.).

        Returns:
            RouteBuilder с ``source`` установленным в ``mqtt:<topic>``.

        Example::

            route = (
                RouteBuilder.from_mqtt(
                    "sensors.telemetry",
                    topic="sensors/+/temperature",
                    broker_url="mqtt://iot-broker:1883",
                )
                .dispatch_action("sensors.store_reading")
                .build()
            )

        """
        # MQTT Source-класса пока нет в infrastructure/sources/
        # — используем строковый DSN; source_instance = None (будущее расширение)
        builder: RouteBuilder = cls(route_id=route_id, source=f"mqtt:{topic}")  # type: ignore[call-arg,assignment]
        # Сохраняем параметры для будущей регистрации MQTTSource
        object.__setattr__(
            builder,
            "_source_config",
            {"transport": "mqtt", "topic": topic, "broker_url": broker_url, **kwargs},
        )
        return builder
