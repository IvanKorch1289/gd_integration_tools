"""Тестовый protobuf-message (динамический, без protoc-codegen).

Собирается через ``descriptor_pb2`` + message factory — минимальный
OrderMessage для runtime-тестов конвертеров.
"""

from __future__ import annotations

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

_field_id = descriptor_pb2.FieldDescriptorProto(
    name="order_id",
    number=1,
    type=descriptor_pb2.FieldDescriptorProto.TYPE_INT64,
    label=descriptor_pb2.FieldDescriptorProto.LABEL_OPTIONAL,
)
_field_amount = descriptor_pb2.FieldDescriptorProto(
    name="amount",
    number=2,
    type=descriptor_pb2.FieldDescriptorProto.TYPE_DOUBLE,
    label=descriptor_pb2.FieldDescriptorProto.LABEL_OPTIONAL,
)
_file = descriptor_pb2.FileDescriptorProto(
    name="test_pb_order.proto",
    package="test_pb",
    syntax="proto3",
    message_type=[
        descriptor_pb2.DescriptorProto(
            name="OrderMessage", field=[_field_id, _field_amount]
        )
    ],
)

_pool = descriptor_pool.DescriptorPool()
_pool.Add(_file)

OrderMessage = message_factory.GetMessageClass(
    _pool.FindMessageTypeByName("test_pb.OrderMessage")
)

__all__ = ("OrderMessage",)
