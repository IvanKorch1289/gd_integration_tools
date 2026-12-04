"""DSL Lint — static analysis для DSL routes (DX #28).

Проблема (EP-R1):
    Ошибки в DSL выявляются только при runtime:
    - Отсутствует timeout → request hangs forever.
    - Нет idempotency для write-route → дубли.
    - Нет DLQ → poison message блокирует queue.
    - Нет PII policy → sensitive data утекает.

Решение:
    ``DSLLinter`` — static analyzer для route.toml + dsl.yaml:

    Rules:
    -: route без timeout → ERROR.
    -: write-route без idempotency_key_field → ERROR.
    -: route без DLQ topic → WARNING.
    -: route с sensitive fields без PII policy → WARNING.
    -: timeout > 300s → WARNING.
    -: retry max_attempts > 10 → WARNING.
    -: route без owner → ERROR (orphan route).

    ``lint_route(content)`` → ``LintResult`` с violations list.
"""

from __future__ import annotations

from src.backend.core.dsl_lint.linter import (
    DSLLinter,
    LintResult,
    LintSeverity,
    LintViolation,
    get_dsl_linter,
)

__all__ = ("DSLLinter", "LintResult", "LintSeverity", "LintViolation", "get_dsl_linter")
