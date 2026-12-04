"""PII fail-CLOSED policy package (D-AUDIT-109).

Централизованный fail-CLOSED contract для всех PII processing paths.
Заменил ранее fail-OPEN поведение (silent return raw PII при sanitizer
exception) на raise + audit + DLQ enqueue.
"""
