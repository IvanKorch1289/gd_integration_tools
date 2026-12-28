"""Immutable append-only audit log с HMAC-chain (IL-SEC2).

Каждое событие содержит:

    * ``prev_hash`` — HMAC-SHA256 предыдущего события (или "0"*64 для первого);
    * ``event_hash`` — HMAC-SHA256(canonical_json(this_event) || prev_hash).

Цепочка связывает события: если злоумышленник удалит или отредактирует
любое событие, ``verify()`` обнаружит разрыв цепи — HMAC не сойдётся.

**Почему Postgres, а не Redis stream?**

* Redis stream — mutable (XDEL / XTRIM / FLUSHDB доступны).
* Postgres table с HMAC-chain — durable, replicable, exportable (для
  соответствия SOC 2 Type II CC7.2 и внешних аудитов).
* Backup-ы можно подписывать отдельно (WAL + pg_basebackup).

**Политика целостности (tamper detection):**

* на запись — lock-free (INSERT + последний seq читается без FOR UPDATE,
  так как seq monotonic через BIGSERIAL), но для корректной цепочки
  используется advisory lock на таблицу во время append;
* на верификацию — sequential walk от seq=1 до последнего.

HMAC-секрет хранится в ``settings.secure.audit_secret_key`` (env
``AUDIT_SECRET_KEY``). При отсутствии — fallback на ``settings.secure.secret_key``
с warning в лог.

Пример использования::

    store = ImmutableAuditStore(session_factory=db.get_session)
    await store.append(
        actor="user_42",
        action="orders.delete",
        resource="order:1337",
        outcome="success",
        tenant_id="acme",
        metadata={"reason": "customer request"},
    )

    # Периодически (cron / startup / admin endpoint):
    result = await store.verify()
    if not result.valid:
        alert(f"audit log tampered at seq={result.first_broken_seq}")
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.backend.core.codec.json import canonical_json_bytes, dumps_str
from src.backend.core.config.secret import secret_value
from src.backend.core.logging import get_logger
from src.backend.core.utils.sql_identifiers import validate_identifier

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


__all__ = ("AuditIntegrityError", "ImmutableAuditStore", "VerifyResult")


logger = get_logger("observability.immutable_audit")

_TABLE = "audit_log_immutable"
_GENESIS_HASH = "0" * 64  # prev_hash для первого события цепи
# Ключ pg_advisory_xact_lock — bigint: старшее значение из первых 8 байт
# b"audit_log" (полные 9 байт не помещаются в int64, и append падал
# DataError «value out of range» на каждом событии).
_ADVISORY_LOCK_KEY = 0x61756469745F6C6F
# Строк за один запрос проверки цепочки. Между запросами цикл отдаёт
# управление event loop: большая таблица не блокирует приложение, а в памяти
# держится одна пачка. Меньше пачка — больше запросов, больше — дольше пауза.
_VERIFY_BATCH = 1000


class AuditIntegrityError(RuntimeError):
    """Нарушение целостности цепи audit log."""


@dataclass(slots=True, frozen=True)
class VerifyResult:
    """Результат проверки цепочки audit log."""

    valid: bool
    total_checked: int
    first_broken_seq: int | None
    details: str


class ImmutableAuditStore:
    """Append-only HMAC-chained audit log поверх Postgres.

    Параметры:
        session_factory: async-callable → ``AsyncSession`` (контекст-менеджер
            или async generator). Обычно ``db.get_session`` проекта.
        secret_key: HMAC-ключ (bytes/str). Если None — читается из
            ``AUDIT_SECRET_KEY``, затем из ``settings.secure.secret_key``.
        table_name: имя таблицы (default ``audit_log_immutable``).

    Raises:
        ValueError: Если ``table_name`` не является валидным
            SQL-идентификатором (fail-fast на старте).

    """

    def __init__(
        self,
        session_factory: Callable[[], Any],
        *,
        secret_key: bytes | str | None = None,
        table_name: str = _TABLE,
    ) -> None:
        self._session_factory = session_factory
        # имя таблицы подставляется в SQL как
        # идентификатор — bind-параметры неприменимы, валидируем allowlist'ом
        # ДО любых запросов (fail-fast на старте).
        self._table = validate_identifier(table_name, context="immutable_audit.table")
        self._secret = self._resolve_secret(secret_key)

    # ------------------------------------------------------------------ utils

    @staticmethod
    def _resolve_secret(explicit: bytes | str | None) -> bytes:
        if explicit is not None:
            return explicit.encode("utf-8") if isinstance(explicit, str) else explicit
        env_key = os.getenv("AUDIT_SECRET_KEY")
        if env_key:
            return env_key.encode("utf-8")
        # Fallback на глобальный secret_key; это не идеально (shared blast
        # radius), но лучше чем hardcoded default.
        try:
            from src.backend.core.config.settings import settings  # local import

            fallback = getattr(settings.secure, "secret_key", None)
            fallback_value = secret_value(fallback) if fallback else ""
            if fallback_value:
                logger.warning(
                    "AUDIT_SECRET_KEY не задан — использую secure.secret_key "
                    "как fallback. Рекомендуется выделить отдельный ключ."
                )
                return fallback_value.encode("utf-8")
        except Exception as exc:
            logger.error("Не удалось прочитать fallback secret_key: %s", exc)
        # Dev-only bypass: позволяет запустить инстанс без секретного ключа
        # в защищённой среде разработки. В production это должно быть выключено.
        if os.environ.get("ALLOW_INSECURE_AUDIT_KEY"):
            logger.warning(
                "AUDIT_SECRET_KEY отсутствует — ALLOW_INSECURE_AUDIT_KEY=1, "
                "использую пустой ключ (ТОЛЬКО для dev/test!)."
            )
            return b""
        raise RuntimeError(
            "AUDIT_SECRET_KEY не задан — невозможно инициализировать "
            "tamper-evident audit chain. Установите AUDIT_SECRET_KEY или "
            "ALLOW_INSECURE_AUDIT_KEY=1 для dev/test."
        )

    @staticmethod
    def _canonical_json(event: dict[str, Any]) -> bytes:
        """Детерминированный JSON для HMAC.

        Делегирует в общий ``canonical_json_bytes`` (codecs.json) — единая
        формула канонизации для HMAC-chain / doc_id / dedup-key. На stdlib
        json для byte-стабильности с ранее записанными в БД хешами.
        """
        return canonical_json_bytes(event)

    def _hmac(self, payload: bytes, prev_hash: str) -> str:
        h = hmac.new(self._secret, digestmod=hashlib.sha256)
        h.update(payload)
        h.update(b"|")
        h.update(prev_hash.encode("ascii"))
        return h.hexdigest()

    # ---------------------------------------------------------------- session

    def _acquire_session(self) -> Any:
        """Возвращает либо async context manager, либо async generator-обёртку.

        Поддерживает оба варианта session_factory, использующихся в проекте:
        ``async with factory() as session:`` и ``async for session in factory():``.
        """
        return self._session_factory()

    # ----------------------------------------------------------------- append

    async def append(
        self,
        *,
        actor: str,
        action: str,
        resource: str | None = None,
        outcome: str,
        metadata: dict[str, Any] | None = None,
        tenant_id: str | None = None,
        correlation_id: str | None = None,
    ) -> str:
        """Добавляет событие, возвращает его ``event_hash`` (hex).

        Алгоритм:
            1. Берём advisory lock на уровне БД (предотвращает race с другим
               writer-ом в пределах кластера Postgres).
            2. Читаем последний ``event_hash`` (или GENESIS).
            3. Строим canonical JSON + считаем HMAC.
            4. INSERT-им запись.
            5. Отпускаем lock (автоматически на commit/rollback).

        :returns: hex-строка ``event_hash`` — клиент может сохранить для
            последующего ad-hoc verify.
        """
        from sqlalchemy import text  # local import, чтобы модуль был ленивым

        occurred_at = datetime.now(UTC)
        event_dict = {
            "actor": actor,
            "action": action,
            "resource": resource,
            "outcome": outcome,
            "metadata": metadata or {},
            "tenant_id": tenant_id,
            "correlation_id": correlation_id,
            # occurred_at в canonical-форме, чтобы HMAC не зависел от
            # форматирования БД.
            "occurred_at": occurred_at.isoformat(),
        }
        payload = self._canonical_json(event_dict)

        async with self._session_scope() as session:
            # pg_advisory_xact_lock — отпускается на commit/rollback.
            await session.execute(
                text("SELECT pg_advisory_xact_lock(:k)"), {"k": _ADVISORY_LOCK_KEY}
            )
            prev_row = (
                await session.execute(
                    text(
                        f"SELECT event_hash FROM {self._table} "  # noqa: S608  # nosec B608 — table: allowlist (validate_identifier в __init__)
                        f"ORDER BY seq DESC LIMIT 1"
                    )
                )
            ).first()
            prev_hash = prev_row[0] if prev_row else _GENESIS_HASH
            event_hash = self._hmac(payload, prev_hash)

            await session.execute(
                text(
                    f"INSERT INTO {self._table} "  # noqa: S608  # nosec B608 — table: allowlist (validate_identifier в __init__)
                    f"(actor, action, resource, outcome, metadata, "
                    f" tenant_id, correlation_id, prev_hash, event_hash, "
                    f" occurred_at) "
                    f"VALUES (:actor, :action, :resource, :outcome, "
                    f" CAST(:metadata AS JSONB), :tenant_id, "
                    f" :correlation_id, :prev_hash, :event_hash, "
                    f" :occurred_at)"
                ),
                {
                    "actor": actor,
                    "action": action,
                    "resource": resource,
                    "outcome": outcome,
                    "metadata": dumps_str(metadata or {}),
                    "tenant_id": tenant_id,
                    "correlation_id": correlation_id,
                    "prev_hash": prev_hash,
                    "event_hash": event_hash,
                    "occurred_at": occurred_at,
                },
            )
            await session.commit()

        return event_hash

    # ----------------------------------------------------------------- verify

    async def verify(
        self, from_seq: int = 0, to_seq: int | None = None
    ) -> VerifyResult:
        """Проверяет HMAC-цепочку от ``from_seq`` до ``to_seq`` (включительно).

        Если ``to_seq is None`` — до последнего события. Цепочка читается пачками
        по ``seq``; между пачками управление возвращается event loop.

        Окна читаются без общего снимка: строка, удалённая после проверки её
        пачки, при этом вызове уже не замечается.

        :returns: ``VerifyResult(valid, total_checked, first_broken_seq, details)``.
            При `valid=False` ``first_broken_seq`` содержит seq первой
            скомпрометированной записи.
        """
        from sqlalchemy import text

        # Ограничение на строку больше пачки: лишняя строка сообщает, что
        # проверка не закончена, не читая следующую пачку.
        select = (
            f"SELECT seq, actor, action, resource, outcome, metadata, "  # noqa: S608  # nosec B608 — table: allowlist (validate_identifier в __init__)
            f" tenant_id, correlation_id, prev_hash, event_hash, occurred_at "
            f"FROM {self._table} "
            f"WHERE seq >= :lo "
            + ("AND seq <= :to_seq " if to_seq is not None else "")
            + "ORDER BY seq ASC LIMIT :limit"
        )
        params: dict[str, Any] = {"limit": _VERIFY_BATCH + 1}
        if to_seq is not None:
            params["to_seq"] = to_seq

        running_prev = _GENESIS_HASH
        checked = 0
        lo = from_seq
        while True:
            params["lo"] = lo
            async with self._session_scope() as session:
                rows = (await session.execute(text(select), params)).fetchall()
            if not rows:
                break
            if checked == 0:
                # Для первого события диапазона prev_hash должен совпадать
                # с event_hash предыдущего seq.
                running_prev = await self._anchor_hash(int(rows[0][0]))

            for row in rows[:_VERIFY_BATCH]:
                (
                    seq,
                    actor,
                    action,
                    resource,
                    outcome,
                    metadata,
                    tenant_id,
                    correlation_id,
                    prev_hash,
                    event_hash,
                    occurred_at,
                ) = row
                # Проверка 1: prev_hash в записи совпадает с ожидаемым якорем.
                if prev_hash != running_prev:
                    return VerifyResult(
                        valid=False,
                        total_checked=checked,
                        first_broken_seq=int(seq),
                        details=(
                            f"seq={seq}: prev_hash mismatch "
                            f"(expected {running_prev[:12]}…, got {prev_hash[:12]}…)"
                        ),
                    )
                # Проверка 2: HMAC payload-а совпадает с сохранённым event_hash.
                event_dict = {
                    "actor": actor,
                    "action": action,
                    "resource": resource,
                    "outcome": outcome,
                    "metadata": metadata if metadata is not None else {},
                    "tenant_id": tenant_id,
                    "correlation_id": correlation_id,
                    "occurred_at": (
                        occurred_at.isoformat()
                        if hasattr(occurred_at, "isoformat")
                        else str(occurred_at)
                    ),
                }
                expected_hash = self._hmac(self._canonical_json(event_dict), prev_hash)
                if expected_hash != event_hash:
                    return VerifyResult(
                        valid=False,
                        total_checked=checked,
                        first_broken_seq=int(seq),
                        details=(
                            f"seq={seq}: event_hash mismatch — запись "
                            f"отредактирована или HMAC-ключ сменён"
                        ),
                    )
                running_prev = event_hash
                checked += 1

            if len(rows) <= _VERIFY_BATCH:
                break
            lo = int(rows[_VERIFY_BATCH - 1][0]) + 1
            await asyncio.sleep(0)

        if checked == 0:
            return VerifyResult(
                valid=True,
                total_checked=0,
                first_broken_seq=None,
                details="audit log пуст в указанном диапазоне",
            )
        return VerifyResult(
            valid=True,
            total_checked=checked,
            first_broken_seq=None,
            details=f"цепочка валидна ({checked} событий)",
        )

    async def _anchor_hash(self, first_seq: int) -> str:
        """``event_hash`` последней записи перед ``first_seq`` — ожидаемый её prev_hash.

        Ищется по ``seq < first_seq``, а не по ``seq - 1``: при добавлении записи
        её prev_hash берётся у последней строки, а нумерация seq может иметь
        пропуски (например, после отката транзакции).
        """
        from sqlalchemy import text

        if first_seq <= 1:
            return _GENESIS_HASH
        async with self._session_scope() as session:
            row = (
                await session.execute(
                    text(
                        f"SELECT event_hash FROM {self._table} "  # noqa: S608  # nosec B608 — table: allowlist (validate_identifier в __init__)
                        f"WHERE seq < :s ORDER BY seq DESC LIMIT 1"
                    ),
                    {"s": first_seq},
                )
            ).first()
        return row[0] if row else _GENESIS_HASH

    # ------------------------------------------------------------- internals

    def _session_scope(self):
        """Возвращает async-context-manager поверх session_factory.

        session_factory в проекте может быть:
            * async generator (``async def get_session(): yield session``)
            * async context manager (``async with factory() as s: ...``)

        Мы оборачиваем оба варианта в единый интерфейс.
        """
        factory_result = self._session_factory()
        return _SessionScope(factory_result)


class _SessionScope:
    """Унифицированный async-context-manager поверх generator/CM."""

    def __init__(self, factory_result: Any) -> None:
        self._src = factory_result
        self._gen: Any = None

    async def __aenter__(self) -> AsyncSession:
        # Вариант 1: async context manager.
        if hasattr(self._src, "__aenter__"):
            self._gen = self._src
            return await self._src.__aenter__()
        # Вариант 2: async generator.
        if hasattr(self._src, "__anext__"):
            self._gen = self._src
            return await self._src.__anext__()
        # Вариант 3: awaitable, отдающий session напрямую.
        if hasattr(self._src, "__await__"):
            session = await self._src
            self._gen = None
            return session
        raise TypeError(
            f"session_factory вернул объект неподдерживаемого типа: "
            f"{type(self._src).__name__}"
        )

    async def __aexit__(self, exc_type, exc, tb) -> None:  # type: ignore[no-untyped-def]
        if self._gen is None:
            return
        if hasattr(self._gen, "__aexit__"):
            await self._gen.__aexit__(exc_type, exc, tb)
            return
        if hasattr(self._gen, "aclose"):
            try:
                await self._gen.aclose()
            except StopAsyncIteration:
                pass
