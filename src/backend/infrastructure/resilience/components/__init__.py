"""Wiring-модули для компонентов.

Модули внутри пакета регистрируют реальные backend'ы в
``ResilienceCoordinator`` вместо stub'ов из ``registration.py``.

Структура:
    * ``audit_chain``       — ClickHouse → PG audit → JSONL
    * ``antivirus_chain``   — ClamAV → HTTP-AV → skip+warn
    * ``mq_chain``          — Kafka → Redis Streams → memory_mq
    * ``cache_chain``       — Redis → Memcached → memory
    * ``object_storage_chain`` — MinIO → LocalFS
    * ``database_chain``    — PG → SQLite RO
    * ``secrets_chain``     — Vault → .env+keyring
    * ``mongo_chain``       — Mongo → PG jsonb
    * ``search_chain``      — ES → SQLite FTS5
    * ``smtp_chain``        — SMTP → file-mailer
    * ``express_chain``     — Express → Email → Slack
"""

from __future__ import annotations

__all__ = ()
