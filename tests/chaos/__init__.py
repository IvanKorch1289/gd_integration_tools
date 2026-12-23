"""Chaos-suite: сценарии целей через toxiproxy и smoke импорта цепочек.

``test_*_chain.py`` — 11 целей × 3 сценария (latency / disconnect /
data-corruption) на уровне proxy. ``test_*_chain_chaos.py`` — smoke импорта
модулей resilience-цепочек. Маркеры ``chaos`` и ``requires_toxiproxy``
ставит ``conftest.py``.

Workflow ``chaos`` не входит в обязательные: его падение видно в статусе,
но не блокирует слияние.
"""
