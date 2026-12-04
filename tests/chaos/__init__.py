"""К5 chaos-suite — 11 chains × 3 scenarios = 33 теста.

Все тесты помечены маркером ``chaos`` + ``requires_toxiproxy``.
В CI выполняются с ``--continue-on-error`` (warn-only), пока
feature-flag ``chaos_tests_blocking`` не переведён в ON.
"""
