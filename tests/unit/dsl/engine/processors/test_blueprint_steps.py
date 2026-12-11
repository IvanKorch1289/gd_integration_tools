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

    def _no_reader(key: object) -> object:
        raise KeyError(str(key))

    monkeypatch.setattr(svcs_registry, "get_service", _no_reader)
    proc = DlqScanProcessor(queue="orders.dlq")
    ex = _ex({})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "dlq_reader" in (ex.error or "")


@pytest.mark.asyncio
async def test_dlq_scan_reads_records(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.backend.core import svcs_registry
    from src.backend.dsl.engine.processors.dlq_scan import DlqScanProcessor

    class _Reader:
        async def scan(
            self, queue: str, limit: int | None = None
        ) -> list[dict[str, Any]]:
            return [{"dlq_id": "1", "queue": queue, "limit": limit}]

    monkeypatch.setattr(svcs_registry, "get_service", lambda key: _Reader())
    proc = DlqScanProcessor(queue="orders.dlq", limit=5)
    ex = _ex({})
    await proc.process(ex, _ctx())
    assert ex.in_message.body["batch"] == [
        {"dlq_id": "1", "queue": "orders.dlq", "limit": 5}
    ]


@pytest.mark.asyncio
async def test_dlq_scan_supports_sync_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sync-ридер (scan → list) не роняет маршрут TypeError'ом.

    ``await list`` — TypeError; раньше это падало без exchange.fail.
    """
    from src.backend.core import svcs_registry
    from src.backend.dsl.engine.processors.dlq_scan import DlqScanProcessor

    class _SyncReader:
        def scan(self, queue: str, limit: int | None = None) -> list[dict[str, Any]]:
            return [{"dlq_id": "9", "queue": queue, "sync": True}]

    monkeypatch.setattr(svcs_registry, "get_service", lambda key: _SyncReader())
    proc = DlqScanProcessor(queue="orders.dlq")
    ex = _ex({})
    await proc.process(ex, _ctx())
    assert ex.status.value != "failed", ex.error
    assert ex.in_message.body["batch"] == [
        {"dlq_id": "9", "queue": "orders.dlq", "sync": True}
    ]


@pytest.mark.asyncio
async def test_dlq_scan_reader_error_fails_exchange(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Исключение reader'а — exchange.fail с контекстом, не падение маршрута."""
    from src.backend.core import svcs_registry
    from src.backend.dsl.engine.processors.dlq_scan import DlqScanProcessor

    class _BrokenReader:
        async def scan(self, queue: str, limit: int | None = None) -> list[Any]:
            raise RuntimeError("backend lost")

    monkeypatch.setattr(svcs_registry, "get_service", lambda key: _BrokenReader())
    proc = DlqScanProcessor(queue="orders.dlq")
    ex = _ex({})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "backend lost" in (ex.error or "")


@pytest.mark.asyncio
async def test_dlq_scan_none_result_fails_not_crashes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reader вернул None (нарушение контракта scan -> list) — fail,
    а не TypeError «'NoneType' object is not iterable» мимо exchange."""
    from src.backend.core import svcs_registry
    from src.backend.dsl.engine.processors.dlq_scan import DlqScanProcessor

    class _NoneReader:
        async def scan(self, queue: str, limit: int | None = None) -> list[Any]:
            return None  # type: ignore[return-value]

    monkeypatch.setattr(svcs_registry, "get_service", lambda key: _NoneReader())
    proc = DlqScanProcessor(queue="orders.dlq")
    ex = _ex({})
    await proc.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "None" in (ex.error or "") or "list" in (ex.error or "")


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
@pytest.mark.parametrize("bad_timeout", [float("inf"), 1e307, -5.0])
async def test_hitl_wait_rejects_degenerate_timeout(bad_timeout: float) -> None:
    """inf/гигантский/отрицательный таймаут — fail, а не вечное ожидание.

    ``asyncio.wait_for(timeout=inf)`` не таймаутится вовсе — обходил
    fail-fast «таймаут не задан» (вечная блокировка маршрута).
    """
    from src.backend.dsl.engine.processors.hitl_steps import HitlWaitProcessor

    service = _FakeHitlService()
    service.signals["pending-1"] = type(
        "S",
        (),
        {
            "resolved_at": None,
            "resolved_action": None,
            "resolved_by": None,
            "timeout_seconds": 60,
        },
    )()
    wait = HitlWaitProcessor(
        request_id_from="body.rid",
        to="body.decision",
        timeout_minutes=bad_timeout,
        hitl_service=service,
    )
    ex = _ex({"rid": "pending-1"})
    await wait.process(ex, _ctx())
    assert ex.status.value == "failed", bad_timeout
    assert "таймаут" in (ex.error or ""), bad_timeout


@pytest.mark.asyncio
async def test_hitl_wait_legacy_signal_without_timeout_distinct_message() -> None:
    """Сигнал без timeout_seconds (создан до апгрейда) — свой диагноз."""
    from src.backend.dsl.engine.processors.hitl_steps import HitlWaitProcessor

    service = _FakeHitlService()
    service.signals["legacy-1"] = type(
        "S",
        (),
        {
            "resolved_at": None,
            "resolved_action": None,
            "resolved_by": None,
            "timeout_seconds": None,  # legacy: до поля timeout_seconds
        },
    )()
    wait = HitlWaitProcessor(
        request_id_from="body.rid", to="body.decision", hitl_service=service
    )
    ex = _ex({"rid": "legacy-1"})
    await wait.process(ex, _ctx())
    assert ex.status.value == "failed"
    assert "до апгрейда" in (ex.error or "")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_seconds", [-30.0, float("inf"), float("nan")])
async def test_hitl_wait_rejects_degenerate_signal_timeout(bad_seconds: float) -> None:
    """Невалидный таймаут из signal.timeout_seconds — fail с фактическим значением.

    В signal-ветке у процессора нет ``timeout_minutes``: сообщение
    печатало «таймаут None мин» (атрибут процессора, здесь всегда None).
    Теперь — фактические секунды сигнала; ``wait_for`` не вызывается.
    """
    from src.backend.dsl.engine.processors.hitl_steps import HitlWaitProcessor

    class _RecordingService(_FakeHitlService):
        def __init__(self) -> None:
            super().__init__()
            self.waited = 0

        async def wait_for(
            self,
            signal_id: str,
            *,
            timeout: float | None = None,
            tenant_id: str | None = None,
        ) -> bool:
            self.waited += 1
            return False

    service = _RecordingService()
    service.signals["pending-1"] = type(
        "S",
        (),
        {
            "resolved_at": None,
            "resolved_action": None,
            "resolved_by": None,
            "timeout_seconds": bad_seconds,
        },
    )()
    wait = HitlWaitProcessor(
        request_id_from="body.rid", to="body.decision", hitl_service=service
    )
    ex = _ex({"rid": "pending-1"})
    await wait.process(ex, _ctx())
    assert ex.status.value == "failed", bad_seconds
    assert "таймаут" in (ex.error or ""), bad_seconds
    assert "None" not in (ex.error or ""), bad_seconds
    assert repr(bad_seconds) in (ex.error or ""), bad_seconds  # фактическое значение
    assert service.waited == 0, "невалидный таймаут не должен доходить до wait_for"


@pytest.mark.asyncio
async def test_hitl_wait_no_contradictory_verdict_on_race() -> None:
    """Резолв между wait_for и get не даёт {approved: true, timed_out: true}.

    Race: оператор approves в момент, когда wait_for уже вернул False —
    вердикт обязан опираться на итоговое состояние сигнала.
    """
    from src.backend.dsl.engine.processors.hitl_steps import HitlWaitProcessor

    class _RaceService(_FakeHitlService):
        """wait_for возвращает False, но к моменту get сигнал уже resolved."""

        def __init__(self) -> None:
            super().__init__()
            self._waited = False

        async def wait_for(
            self,
            signal_id: str,
            *,
            timeout: float | None = None,
            tenant_id: str | None = None,
        ) -> bool:
            self._waited = True
            # сигнал резолвится «между» вызовами
            sig = self.signals[signal_id]
            sig.resolved_at = object()
            sig.resolved_action = "approve"
            sig.resolved_by = "op"
            return False  # wait_for этого не увидел

    service = _RaceService()
    service.signals["sig-1"] = type(
        "S",
        (),
        {
            "resolved_at": None,
            "resolved_action": None,
            "resolved_by": None,
            "timeout_seconds": 60,
            "is_resolved": False,
        },
    )()
    wait = HitlWaitProcessor(
        request_id_from="body.rid", to="body.decision", hitl_service=service
    )
    ex = _ex({"rid": "sig-1"})
    await wait.process(ex, _ctx())
    decision = ex.in_message.body["decision"]
    assert decision["approved"] is True
    assert decision["timed_out"] is False  # не противоречие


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


@pytest.mark.asyncio
async def test_crud_bulk_create_publishes_partial_on_failure() -> None:
    """Частичный отказ bulk_create не теряет созданные записи.

    Транзакции нет (последовательные create): записи до отказа уже в БД —
    без partial-property повтор вслепую даёт дубли.
    """
    from src.backend.core.types.invocation_command import ActionCommandSchema
    from src.backend.dsl.engine.processors.entity.upsert import (
        EntityBulkCreateProcessor,
    )

    class _FailingOnSecond:
        def __init__(self) -> None:
            self.calls = 0

        async def dispatch(self, command: ActionCommandSchema) -> Any:
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("db down")
            return {"ok": True, "n": self.calls}

    proc = EntityBulkCreateProcessor(entity="payments", result_property="bulk_result")
    ex = _ex([{"a": 1}, {"b": 2}, {"c": 3}])
    await proc.process(ex, _ctx(action_registry=_FailingOnSecond()))
    assert ex.status.value == "failed"
    assert "2/3" in (ex.error or "")
    # созданные до отказа записи и строка-виновник доступны для компенсации
    assert ex.get_property("bulk_result_created") == [{"ok": True, "n": 1}]
    assert ex.get_property("bulk_result_failed_row") == {"b": 2}


# ── to{response}: namespace-whitelist рендера ──


@pytest.mark.asyncio
async def test_respond_renders_only_body_namespace() -> None:
    """Шаг to{response} рендерит только body.*; properties/header — отказ.

    ``${auth_token}`` (bare → properties) и ``${header.Authorization}``
    отражали sensitive-данные в ответ, обходя PII-маскирование.
    """
    from src.backend.dsl.engine.processors.respond import RespondProcessor

    ok = RespondProcessor(response={"code": 200, "body": {"echo": "${body.x}"}})
    ex = _ex({"x": 42})
    ex.set_property("auth_token", "s3cr3t")
    await ok.process(ex, _ctx())
    assert ex.status.value != "failed", ex.error
    assert ex.out_message is not None
    assert ex.out_message.body == {"echo": 42}

    for bad in ("${auth_token}", "${properties.auth_token}", "${header.Authorization}"):
        leak = RespondProcessor(response={"code": 200, "body": {"t": bad}})
        ex2 = _ex({})
        ex2.set_property("auth_token", "s3cr3t")
        ex2.in_message.headers["Authorization"] = "Bearer x"
        await leak.process(ex2, _ctx())
        assert ex2.status.value == "failed", bad
        assert "body" in (ex2.error or ""), bad


@pytest.mark.asyncio
async def test_respond_bare_namespace_words_are_literals() -> None:
    """Bare «header»/«result» — обычные слова, literal (как в общем резолвере).

    Reference-множество резолвера: ``body.*``/``properties.*``/``header.*``/
    ``result.*`` префиксы + голые ``body``/``properties``; голые
    «header»/«result» ссылками не являются — ответ ``{"section": "result"}``
    не должен падать PermissionError.
    """
    from src.backend.dsl.engine.processors.respond import RespondProcessor

    proc = RespondProcessor(
        response={"code": 200, "body": {"section": "result", "part": "header"}}
    )
    ex = _ex({})
    await proc.process(ex, _ctx())
    assert ex.status.value != "failed", ex.error
    assert ex.out_message is not None
    assert ex.out_message.body == {"section": "result", "part": "header"}

    # но ${...}-форма даже без префикса — ссылка (properties) → запрещена
    leak = RespondProcessor(response={"code": 200, "body": {"t": "${result.x}"}})
    ex2 = _ex({})
    await leak.process(ex2, _ctx())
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
