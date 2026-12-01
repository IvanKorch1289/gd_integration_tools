"""W24 — WSDL backend тесты (через zeep)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from src.backend.core.interfaces.import_gateway import ImportSource, ImportSourceKind
from src.backend.infrastructure.import_gateway.wsdl import WsdlImportGateway

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "import_gateway" / "wsdl"


@pytest.mark.asyncio
async def test_wsdl_simple_service_imports_one_operation() -> None:
    src = ImportSource(
        kind=ImportSourceKind.WSDL,
        content=(FIXTURES / "simple_service.wsdl").read_bytes(),
        prefix="hello",
    )
    spec = await WsdlImportGateway().import_spec(src)
    assert spec.metadata.get("transport") == "soap"
    assert len(spec.endpoints) == 1
    op = spec.endpoints[0]
    assert op.method == "SOAP"
    assert "sayHello" in op.operation_id
    assert spec.source_kind == "wsdl"


@pytest.mark.asyncio
async def test_wsdl_invalid_xml_raises() -> None:
    """Невалидный/неполный WSDL → ImportError или ValueError (зависит от того,
    отвалится ли zeep на парсинге или мы сами бросим на отсутствии <service>).
    """
    src = ImportSource(
        kind=ImportSourceKind.WSDL, content=b"<not-wsdl>broken</not-wsdl>", prefix="x"
    )
    with pytest.raises((ImportError, ValueError)):
        await WsdlImportGateway().import_spec(src)


@pytest.mark.asyncio
async def test_wsdl_includes_service_in_tags() -> None:
    src = ImportSource(
        kind=ImportSourceKind.WSDL,
        content=(FIXTURES / "simple_service.wsdl").read_bytes(),
        prefix="hello",
    )
    spec = await WsdlImportGateway().import_spec(src)
    op = spec.endpoints[0]
    assert "HelloService" in op.tags


@pytest.mark.asyncio
async def test_wsdl_client_is_built_off_loop_thread() -> None:
    """``zeep.Client(wsdl)`` (файловый/сетевой I/O + разбор XML) — вне event loop."""
    import zeep

    threads: list[int] = []
    real_client = zeep.Client

    def _spy_client(*args: Any, **kwargs: Any) -> Any:
        threads.append(threading.get_ident())
        return real_client(*args, **kwargs)

    src = ImportSource(
        kind=ImportSourceKind.WSDL,
        content=(FIXTURES / "simple_service.wsdl").read_bytes(),
        prefix="hello",
    )
    with patch("zeep.Client", side_effect=_spy_client):
        spec = await WsdlImportGateway().import_spec(src)

    assert len(spec.endpoints) == 1
    assert len(threads) == 1
    assert threads[0] != threading.get_ident()
