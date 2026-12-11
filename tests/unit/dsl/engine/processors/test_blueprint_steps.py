"""Контрактные тесты шагов, закрывших собираемость всех 19 blueprint'ов.

Покрывает: parse_file, detect_modality, chunk_text, saml_assertion_parse,
dlq_scan, hitl_request/hitl_wait, RespondProcessor, call_function
(input/to), choice(condition/steps), for_each(list/steps),
parallel(branches+for_each), es_delete, crud_upsert, browser
multi-extract/close.
"""

from __future__ import annotations

import base64
from typing import Any

import pytest

from src.backend.dsl.engine.context import ExecutionContext
from src.backend.dsl.engine.exchange import Exchange, Message
from src.backend.dsl.engine.processors.base import BaseProcessor


def _ex(body: Any = None) -> Exchange[Any]:
    return Exchange(in_message=Message(body=body, headers={}))


def _ctx(**kwargs: Any) -> ExecutionContext:
    return ExecutionContext(**kwargs)


class _NoopProcessor(BaseProcessor):
    async def process(self, exchange: Exchange[Any], context: ExecutionContext) -> None:
        return None


# ── parse_file ──


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fmt", "raw", "expected"),
    [
        ("csv", b"a,b\n1,2\n3,4", [{"a": "1", "b": "2"}, {"a": "3", "b": "4"}]),
        ("json", b'[{"x": 1}]', [{"x": 1}]),
        ("json", b'{"x": 1}', [{"x": 1}]),
        ("xml", b"<root><a>1</a></root>", [{"root": {"a": "1"}}]),
    ],
)
async def test_parse_file_formats(
    fmt: str, raw: bytes, expected: list[dict[str, Any]]
) -> None:
    from src.backend.dsl.engine.processors.parse_file import ParseFileProcessor

    proc = ParseFileProcessor(format=fmt, source_from="body.data")
    ex = _ex({"data": raw})
    await proc.process(ex, _ctx())
    assert ex.status.value != "failed", ex.error
    assert ex.in_message.body["records"] == expected


@pytest.mark.asyncio
async def test_parse_file_unsupported_format_fails() -> None:
    from src.backend.dsl.engine.processors.parse_file import ParseFileProcessor

    proc = ParseFileProcessor(format="xlsx", source_from="body.data")
    ex = _ex({"data": b"..."})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "не поддерживается" in (ex.error or "")


# ── detect_modality / chunk_text ──


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("filename", "modality"),
    [
        ("report.pdf", "pdf"),
        ("doc.docx", "docx"),
        ("page.html", "html"),
        ("img.png", "png"),
        ("photo.jpg", "jpeg"),
        ("voice.mp3", "audio"),
    ],
)
async def test_detect_modality_by_extension(filename: str, modality: str) -> None:
    from src.backend.dsl.engine.processors.multimodal_steps import (
        DetectModalityProcessor,
    )

    proc = DetectModalityProcessor(source_from="body.file")
    ex = _ex({"file": filename})
    await proc.process(ex, _ctx())
    assert ex.in_message.body["modality"] == modality


@pytest.mark.asyncio
async def test_chunk_text_word_boundaries() -> None:
    from src.backend.dsl.engine.processors.multimodal_steps import ChunkTextProcessor

    proc = ChunkTextProcessor(source_from="body.text", chunk_size=10)
    ex = _ex({"text": "alpha beta gamma delta"})
    await proc.process(ex, _ctx())
    chunks = ex.in_message.body["chunks"]
    assert all(len(c) <= 10 for c in chunks)
    assert " ".join(chunks) == "alpha beta gamma delta"


# ── saml_assertion_parse ──


@pytest.mark.asyncio
async def test_saml_parse_base64() -> None:
    from src.backend.dsl.engine.processors.saml_assertion_parse import (
        SamlAssertionParseProcessor,
    )

    xml = (
        '<samlp:Response xmlns:samlp="urn:x" xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion">'
        "<saml:Assertion><saml:Subject><saml:NameID>user@bank</saml:NameID></saml:Subject>"
        "<saml:AttributeStatement>"
        '<saml:Attribute Name="mail"><saml:AttributeValue>user@bank</saml:AttributeValue></saml:Attribute>'
        "</saml:AttributeStatement></saml:Assertion></samlp:Response>"
    )
    encoded = base64.b64encode(xml.encode()).decode()
    proc = SamlAssertionParseProcessor(raw_xml_from="body.SAMLResponse")
    ex = _ex({"SAMLResponse": encoded})
    await proc.process(ex, _ctx())
    assertion = ex.in_message.body["assertion"]
    assert assertion["nameID"] == "user@bank"
    assert assertion["attributes"]["mail"] == "user@bank"


# ── dlq_scan ──


@pytest.mark.asyncio
async def test_dlq_scan_requires_registered_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.backend.core import svcs_registry
    from src.backend.dsl.engine.processors.dlq_scan import DlqScanProcessor

    saved = (
        dict(svcs_registry._factories) if hasattr(svcs_registry, "_factories") else {}
    )
    monkeypatch.setattr(svcs_registry, "has_service", lambda key: False)
    proc = DlqScanProcessor(queue="orders.dlq")
    ex = _ex({})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "dlq_reader" in (ex.error or "")
    if saved and hasattr(svcs_registry, "_factories"):
        svcs_registry._factories.update(saved)


@pytest.mark.asyncio
async def test_dlq_scan_reads_records(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.backend.core import svcs_registry
    from src.backend.dsl.engine.processors.dlq_scan import DlqScanProcessor

    class _Reader:
        async def scan(
            self, queue: str, limit: int | None = None
        ) -> list[dict[str, Any]]:
            return [{"dlq_id": "1", "queue": queue, "limit": limit}]

    monkeypatch.setattr(svcs_registry, "has_service", lambda key: True)
    monkeypatch.setattr(svcs_registry, "get_service", lambda key: _Reader())
    proc = DlqScanProcessor(queue="orders.dlq", limit=5)
    ex = _ex({})
    await proc.process(ex, _ctx())
    assert ex.in_message.body["batch"] == [
        {"dlq_id": "1", "queue": "orders.dlq", "limit": 5}
    ]


# ── hitl_request / hitl_wait ──


class _FakeHitlService:
    def __init__(self) -> None:
        self.signals: dict[str, Any] = {}

    async def register_pending(self, signal: Any) -> None:
        self.signals[signal.signal_id] = signal

    async def wait_for(
        self,
        signal_id: str,
        *,
        timeout: float | None = None,
        tenant_id: str | None = None,
    ) -> bool:
        return self.signals[signal_id].resolved_at is not None

    async def get(self, signal_id: str, *, tenant_id: str | None = None) -> Any | None:
        return self.signals.get(signal_id)


@pytest.mark.asyncio
async def test_hitl_request_wait_roundtrip() -> None:
    from src.backend.dsl.engine.processors.hitl_steps import (
        HitlRequestProcessor,
        HitlWaitProcessor,
    )

    service = _FakeHitlService()
    req = HitlRequestProcessor(
        topic="approve",
        context_from="body.order",
        timeout_minutes=5,
        to="body.hitl_request_id",
        hitl_service=service,
    )
    ex = _ex({"order": {"id": "o-1"}})
    await req.process(ex, _ctx())
    request_id = ex.in_message.body["hitl_request_id"]
    assert request_id in service.signals

    # оператор approve'ит
    signal = service.signals[request_id]
    signal.resolved_at = object()
    signal.resolved_action = "approve"
    signal.resolved_by = "manager"

    wait = HitlWaitProcessor(
        request_id_from="body.hitl_request_id", to="body.decision", hitl_service=service
    )
    await wait.process(ex, _ctx())
    assert ex.in_message.body["decision"] == {
        "approved": True,
        "action": "approve",
        "resolved_by": "manager",
        "timed_out": False,
    }


@pytest.mark.asyncio
async def test_hitl_wait_timeout_decision() -> None:
    from src.backend.dsl.engine.processors.hitl_steps import HitlWaitProcessor

    service = _FakeHitlService()
    service.signals["pending-1"] = type(
        "S", (), {"resolved_at": None, "resolved_action": None, "resolved_by": None}
    )()
    wait = HitlWaitProcessor(
        request_id_from="body.rid",
        to="body.decision",
        timeout_minutes=0.01,
        hitl_service=service,
    )
    ex = _ex({"rid": "pending-1"})
    await wait.process(ex, _ctx())
    decision = ex.in_message.body["decision"]
    assert decision["approved"] is False
    assert decision["timed_out"] is True


@pytest.mark.asyncio
async def test_hitl_request_uses_ambient_tenant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Сигнал регистрируется с tenant текущего контекста (fail-closed store)."""
    from src.backend.core import tenancy
    from src.backend.dsl.engine.processors.hitl_steps import HitlRequestProcessor

    captured: dict[str, str] = {}

    class _TenantService(_FakeHitlService):
        async def register_pending(self, signal: Any) -> None:
            captured["tenant_id"] = signal.tenant_id
            await super().register_pending(signal)

    monkeypatch.setattr(tenancy, "get_tenant_id", lambda: "tenant-42")
    req = HitlRequestProcessor(
        topic="approve", to="body.rid", hitl_service=_TenantService()
    )
    ex = _ex({})
    await req.process(ex, _ctx())
    assert captured["tenant_id"] == "tenant-42"


@pytest.mark.asyncio
async def test_hitl_wait_accepts_template_form() -> None:
    """Blueprint-форма request_id: ${body.hitl_request_id} разворачивается."""
    from src.backend.dsl.engine.processors.hitl_steps import HitlWaitProcessor

    service = _FakeHitlService()
    service.signals["sig-1"] = type(
        "S",
        (),
        {
            "resolved_at": object(),
            "resolved_action": "approve",
            "resolved_by": "m",
            "timeout_seconds": 60,
        },
    )()
    wait = HitlWaitProcessor(
        request_id_from="${body.hitl_request_id}",
        to="body.decision",
        hitl_service=service,
    )
    ex = _ex({"hitl_request_id": "sig-1"})
    await wait.process(ex, _ctx())
    assert ex.in_message.body["decision"]["approved"] is True


@pytest.mark.asyncio
async def test_hitl_request_stores_timeout_in_signal() -> None:
    """timeout_minutes пишется в сам сигнал — переживает exchange/воркер.

    Общий exchange-property «hitl_timeout_seconds» коллидировал при двух
    hitl_request в маршруте и терялся в async-сценарии (ответ клиенту,
    продолжение в другом exchange) — wait оставался без таймаута навсегда.
    """
    from src.backend.dsl.engine.processors.hitl_steps import HitlRequestProcessor

    service = _FakeHitlService()
    req = HitlRequestProcessor(
        topic="approve", timeout_minutes=5, to="body.rid", hitl_service=service
    )
    ex = _ex({})
    await req.process(ex, _ctx())
    signal = service.signals[ex.in_message.body["rid"]]
    assert signal.timeout_seconds == 300.0
    assert ex.get_property("hitl_timeout_seconds") is None  # общий property удалён


@pytest.mark.asyncio
async def test_hitl_wait_uses_timeout_from_signal() -> None:
    """wait берёт таймаут из своего сигнала (не из общего property)."""
    from src.backend.dsl.engine.processors.hitl_steps import (
        HitlRequestProcessor,
        HitlWaitProcessor,
    )

    class _RecordingService(_FakeHitlService):
        def __init__(self) -> None:
            super().__init__()
            self.timeouts: list[float | None] = []

        async def wait_for(
            self,
            signal_id: str,
            *,
            timeout: float | None = None,
            tenant_id: str | None = None,
        ) -> bool:
            self.timeouts.append(timeout)
            return True

    service = _RecordingService()
    req = HitlRequestProcessor(
        topic="a", timeout_minutes=2, to="body.rid", hitl_service=service
    )
    ex = _ex({})
    await req.process(ex, _ctx())
    service.signals[ex.in_message.body["rid"]].resolved_at = object()

    wait = HitlWaitProcessor(
        request_id_from="body.rid", to="body.decision", hitl_service=service
    )
    await wait.process(ex, _ctx())
    assert service.timeouts == [120.0]


@pytest.mark.asyncio
async def test_hitl_wait_without_timeout_fails_fast() -> None:
    """Таймаута нет нигде → fail с диагностикой (а не бесконечное ожидание)."""
    from src.backend.dsl.engine.processors.hitl_steps import HitlWaitProcessor

    service = _FakeHitlService()
    service.signals["pending-1"] = type(
        "S",
        (),
        {
            "resolved_at": None,
            "resolved_action": None,
            "resolved_by": None,
            "timeout_seconds": None,
        },
    )()
    wait = HitlWaitProcessor(
        request_id_from="body.rid", to="body.decision", hitl_service=service
    )
    ex = _ex({"rid": "pending-1"})
    await wait.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "таймаут" in (ex.error or "")


@pytest.mark.asyncio
async def test_hitl_wait_unknown_signal_fails_distinctly() -> None:
    """Несуществующий/невидимый сигнал — своя диагностика (не «нет таймаута»)."""
    from src.backend.dsl.engine.processors.hitl_steps import HitlWaitProcessor

    service = _FakeHitlService()  # сигналов нет вообще
    wait = HitlWaitProcessor(
        request_id_from="body.rid",
        to="body.decision",
        timeout_minutes=1,
        hitl_service=service,
    )
    ex = _ex({"rid": "no-such-signal"})
    await wait.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "не найден" in (ex.error or "")
    assert "таймаут" not in (ex.error or "")


@pytest.mark.asyncio
async def test_crud_upsert_renders_dict_payload_template() -> None:
    """Blueprint body-шаблон с ${...}-values рендерится в payload."""
    from src.backend.core.types.invocation_command import ActionCommandSchema
    from src.backend.dsl.engine.processors.entity.upsert import EntityUpsertProcessor

    seen: list[ActionCommandSchema] = []

    class _Registry:
        async def dispatch(self, command: ActionCommandSchema) -> Any:
            seen.append(command)
            return command.payload

    proc = EntityUpsertProcessor(
        entity="users",
        key_field="nameID",
        payload_from={
            "nameID": "${body.assertion.nameID}",
            "email": "${body.assertion.attributes.mail}",
        },
    )
    ex = _ex({"assertion": {"nameID": "u@bank", "attributes": {"mail": "u@bank"}}})
    await proc.process(ex, _ctx(action_registry=_Registry()))
    assert seen[0].payload == {"nameID": "u@bank", "email": "u@bank"}


# ── RespondProcessor (шаг to внутри steps) ──


@pytest.mark.asyncio
async def test_respond_renders_expressions() -> None:
    from src.backend.dsl.engine.processors.respond import RespondProcessor

    proc = RespondProcessor(response={"code": 201, "body": {"id": "${body.order.id}"}})
    ex = _ex({"order": {"id": "o-9"}})
    await proc.process(ex, _ctx())
    assert ex.out_message is not None
    assert ex.out_message.body == {"id": "o-9"}
    assert ex.get_property("response_code") == 201


# ── call_function input/to ──


@pytest.mark.asyncio
async def test_call_function_input_to_body(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.backend.dsl.engine.processors.function_call import CallFunctionProcessor

    monkeypatch.setattr(
        CallFunctionProcessor, "_validate_module_whitelist", lambda self, *a: None
    )
    monkeypatch.setattr(
        CallFunctionProcessor, "_check_capability", lambda self, *a: None
    )
    proc = CallFunctionProcessor(
        "tests.unit.dsl.engine.processors.test_blueprint_steps:_double",
        input="body.n",
        to="body.doubled",
    )
    ex = _ex({"n": 21})
    await proc.process(ex, _ctx())
    assert ex.in_message.body["doubled"] == 42


def _double(value: int) -> int:
    return value * 2


# ── лоадер: blueprint-формы choice/for_each/parallel/to ──


def _builder():
    from src.backend.dsl.builders.base import RouteBuilder

    return RouteBuilder.from_(
        "t.blueprint", source={"http": {"method": "POST", "path": "/x"}}
    )


def test_loader_choice_condition_form() -> None:
    b = _builder()
    from src.backend.dsl.yaml_loader.build import _apply_processor

    _apply_processor(
        b,
        {
            "choice": {
                "when": [
                    {
                        "condition": "operation == 'delete'",
                        "steps": [{"audit": {"action": "x"}}],
                    }
                ]
            }
        },
    )
    assert len(b.build().processors) == 1


def test_loader_for_each_list_steps_form() -> None:
    b = _builder()
    from src.backend.dsl.yaml_loader.build import _apply_processor

    _apply_processor(
        b, {"for_each": {"list": "body.items", "steps": [{"audit": {"action": "y"}}]}}
    )
    assert len(b.build().processors) == 1


def test_loader_parallel_branches_for_each_form() -> None:
    b = _builder()
    from src.backend.dsl.yaml_loader.build import _apply_processor

    _apply_processor(
        b,
        {
            "parallel": {
                "branches": [{"audit": {"action": "z"}}],
                "for_each": "body.groups",
            }
        },
    )
    assert len(b.build().processors) == 1


def test_loader_to_response_step() -> None:
    b = _builder()
    from src.backend.dsl.yaml_loader.build import _apply_processor

    _apply_processor(b, {"to": {"response": {"code": 204}}})
    assert len(b.build().processors) == 1


# ── es_delete ──


@pytest.mark.asyncio
async def test_es_delete_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.backend.dsl.builders.infrastructure_dsl import ElasticsearchDeleteProcessor

    calls: list[tuple[str, str]] = []

    class _Client:
        async def delete_document(self, index: str, doc_id: str) -> bool:
            calls.append((index, doc_id))
            return True

    import src.backend.infrastructure.clients.storage.elasticsearch as es_mod

    monkeypatch.setattr(es_mod, "get_elasticsearch_client", lambda: _Client())
    proc = ElasticsearchDeleteProcessor(index="orders", id="${body.id}")
    ex = _ex({"id": "doc-7"})
    await proc.process(ex, _ctx())
    assert calls == [("orders", "doc-7")]
    assert ex.get_property("es_delete_result") == "deleted"


@pytest.mark.asyncio
async def test_es_index_resolves_doc_id_from(monkeypatch: pytest.MonkeyPatch) -> None:
    """builder-параметр doc_id_from резолвится в doc_id (upsert-идемпотентность).

    Раньше параметр клёлся в params и не читался: ES генерировал _id сам —
    повторная индексация того же документа создавала дубли.
    """
    captured: dict[str, Any] = {}

    class _Client:
        async def index_document(
            self, index: str, document: Any, *, doc_id: str | None = None
        ) -> None:
            captured.update(index=index, doc_id=doc_id)

    import src.backend.infrastructure.clients.storage.elasticsearch as es_mod

    monkeypatch.setattr(es_mod, "get_elasticsearch_client", lambda: _Client())
    from src.backend.dsl.builder import RouteBuilder

    pipeline = (
        RouteBuilder.from_("t.es", source="test:t")
        .es_index("events-2026", doc_id_from="body.id", doc={"a": 1})
        .build()
    )
    proc = pipeline.processors[0]
    ex = _ex({"id": "doc-9"})
    await proc.process(ex, _ctx())
    assert captured == {"index": "events-2026", "doc_id": "doc-9"}


# ── crud_upsert ──


@pytest.mark.asyncio
async def test_crud_upsert_validates_key_and_dispatches() -> None:
    from src.backend.core.types.invocation_command import ActionCommandSchema
    from src.backend.dsl.engine.processors.entity.upsert import EntityUpsertProcessor

    dispatched: list[ActionCommandSchema] = []

    class _Registry:
        async def dispatch(self, command: ActionCommandSchema) -> Any:
            dispatched.append(command)
            return {"ok": True, "id": command.payload["nameID"]}

    proc = EntityUpsertProcessor(
        entity="users",
        key_field="nameID",
        payload_from="body",
        result_property="body.user",
    )
    ex = _ex({"nameID": "u@bank", "email": "u@bank"})
    await proc.process(ex, _ctx(action_registry=_Registry()))
    assert dispatched[0].action == "users.upsert"
    assert ex.in_message.body["user"] == {"ok": True, "id": "u@bank"}

    missing = EntityUpsertProcessor(entity="users", key_field="nameID")
    ex2 = _ex({"email": "u@bank"})
    await missing.process(ex2, _ctx(action_registry=_Registry()))
    assert ex2.status.value == "failed"


# ── browser multi-extract / close ──


@pytest.mark.asyncio
async def test_browser_multi_extract(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.backend.dsl.engine.processors import rpa_browser

    class _El:
        def __init__(self, text: str) -> None:
            self._text = text

        async def inner_text(self) -> str:
            return self._text

    class _Page:
        async def query_selector(self, sel: str) -> _El | None:
            return {"h1": _El("Title"), ".price": None}.get(sel)

    ex = _ex({})
    ex.set_property("rpa.page", _Page())
    monkeypatch.setattr(
        rpa_browser.BaseProcessor,
        "auth_check",
        lambda self, exchange, action: _auth_ok(),
    )
    proc = rpa_browser.MultiExtractProcessor(
        selectors={"title": "h1", "price": ".price"}, to="body.extracted"
    )
    await proc.process(ex, _ctx())
    assert ex.in_message.body["extracted"] == {"title": "Title", "price": None}


async def _auth_ok() -> bool:
    return True


@pytest.mark.asyncio
async def test_browser_close_idempotent() -> None:
    from src.backend.dsl.engine.processors import rpa_browser

    closed: list[bool] = []

    class _Page:
        async def close(self) -> None:
            closed.append(True)

    ex = _ex({})
    ex.set_property("rpa.page", _Page())
    proc = rpa_browser.BrowserCloseProcessor()
    await proc.process(ex, _ctx())
    await proc.process(ex, _ctx())  # второй вызов — no-op
    assert closed == [True]
