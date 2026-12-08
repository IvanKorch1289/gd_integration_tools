"""Поведенческие тесты MessagingSourcesMixin — кластер с нулевым покрытием.

Фиксируют контракт from_kafka/from_rabbit/from_mqtt перед дедупликацией
kafka/rabbit через общий helper: source-строка, transport/connect_url/group
в MQSource, конфиг MQTT без source-класса. Подключения не открываются —
MQSource только хранит конфигурацию.
"""

from __future__ import annotations

from src.backend.dsl.builders.base import RouteBuilder
from src.backend.infrastructure.sources.mq import MQSource


def test_from_kafka_sets_source_and_instance() -> None:
    """from_kafka: source ``kafka:<topic>``, MQSource с transport/group/url."""
    builder = RouteBuilder.from_kafka(
        "payments.stream",
        topic="payments",
        bootstrap_servers="kafka:9092",
        group_id="payments-consumer",
    )
    assert builder.route_id == "payments.stream"
    assert builder.source == "kafka:payments"
    inst = getattr(builder, "_source_instance", None)
    assert isinstance(inst, MQSource)
    assert inst._transport == "kafka"
    assert inst._topic == "payments"
    assert inst._group == "payments-consumer"
    assert inst._url == "kafka:9092"


def test_from_rabbit_sets_source_and_instance() -> None:
    """from_rabbit: source ``rabbitmq:<queue>``, MQSource с transport/url."""
    builder = RouteBuilder.from_rabbit(
        "notifications.consumer",
        queue="notifications",
        url="amqp://guest:guest@rabbitmq/",
    )
    assert builder.source == "rabbitmq:notifications"
    inst = getattr(builder, "_source_instance", None)
    assert isinstance(inst, MQSource)
    assert inst._transport == "rabbitmq"
    assert inst._topic == "notifications"
    assert inst._url == "amqp://guest:guest@rabbitmq/"
    assert inst._group is None


def test_from_rabbit_forwards_kwargs_to_source() -> None:
    """Поддерживаемые MQSource kwargs (decode_json) доходят до инстанса."""
    builder = RouteBuilder.from_rabbit(
        "r", queue="q", url="amqp://h/", decode_json=False
    )
    inst = getattr(builder, "_source_instance")
    assert inst._decode is False


def test_from_mqtt_sets_source_string_and_config() -> None:
    """from_mqtt: MQTTSource-класса нет — строка source + _source_config."""
    builder = RouteBuilder.from_mqtt(
        "sensors.telemetry", topic="sensors/+/temp", broker_url="mqtt://b:1883"
    )
    assert builder.source == "mqtt:sensors/+/temp"
    assert getattr(builder, "_source_instance", None) is None
    assert getattr(builder, "_source_config") == {
        "transport": "mqtt",
        "topic": "sensors/+/temp",
        "broker_url": "mqtt://b:1883",
    }


def test_messaging_sources_do_not_open_connections() -> None:
    """Регистрация источника не подключается к брокеру (только конфиг)."""
    builder = RouteBuilder.from_kafka(
        "k", topic="t", bootstrap_servers="kafka:9092", group_id="g"
    )
    inst = getattr(builder, "_source_instance")
    assert inst._broker is None  # start() не вызывался — брокера нет
