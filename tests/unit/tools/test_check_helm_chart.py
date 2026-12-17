"""Гейт helm-чарта: разбор рендера и покрытие переключателей без docker.

Сценарии с реальным Helm и kubeconform требуют docker и выполняются в
CI-шаге lint; здесь — то, на чём держатся их проверки: Secret не проходит
дальше разбора, дубликат ресурса ловится, правила ``ipBlock`` находятся по
CIDR, а каждый переключатель чарта попадает в сценарий «выключено».
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from tools.checks import check_helm_chart as gate

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[3]
CHART_DIR = REPO_ROOT / "deploy" / "helm" / "gd-integration-tools"

RENDER = """\
apiVersion: v1
kind: Secret
metadata:
  name: gd-app-secrets
stringData:
  TOKEN: placeholder-value
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: gd-app
spec:
  replicas: 3
  template:
    spec:
      containers:
        - name: app
          envFrom:
            - secretRef:
                name: gd-app-secrets
"""


def test_parse_manifests_drops_secret() -> None:
    """Secret удаляется при разборе: его значения не попадают в проверки и вывод."""
    documents = gate.parse_manifests(RENDER)
    assert [doc["kind"] for doc in documents] == ["Deployment"]
    assert "placeholder-value" not in str(documents)


def test_resource_requires_exactly_one() -> None:
    """Ресурс находится по (kind, name) и только в единственном экземпляре."""
    documents = gate.parse_manifests(RENDER)
    assert gate.resource(documents, "Deployment", "gd-app")["spec"]["replicas"] == 3
    with pytest.raises(gate.GateFailure, match="ожидался один"):
        gate.resource(documents, "Deployment", "gd-worker")
    with pytest.raises(gate.GateFailure, match="найдено 2"):
        gate.resource(documents + documents, "Deployment", "gd-app")


def test_ip_block_rules_match_cidr_and_direction() -> None:
    """Правило ``ipBlock`` находится по CIDR и направлению."""
    rules = [
        {"to": [{"ipBlock": {"cidr": "10.20.0.0/16"}}], "ports": [{"port": 443}]},
        {"to": [{"ipBlock": {"cidr": "10.0.0.0/8"}}]},
        {"from": [{"ipBlock": {"cidr": "10.20.0.0/16"}}]},
    ]
    assert gate.ip_block_rules(rules, "to", "10.20.0.0/16") == [rules[0]]
    assert gate.ip_block_rules(rules, "from", "10.20.0.0/16") == [rules[2]]
    assert gate.ip_block_rules(rules, "to", "192.0.2.0/24") == []


def test_lint_workflow_runs_the_gate() -> None:
    """CI-шаг вызывает скрипт гейта, а не встроенные команды."""
    text = (REPO_ROOT / ".github" / "workflows" / "lint.yml").read_text(
        encoding="utf-8"
    )
    assert "uv run python tools/checks/check_helm_chart.py" in text


def test_gate_switches_off_every_toggled_template() -> None:
    """Каждый шаблон под переключателем попадает в сценарий «выключено».

    Новый переключатель, забытый в ``TOGGLES_OFF``, оставил бы свой ресурс
    незамеченным, когда он включён по умолчанию.
    """
    values = yaml.safe_load((CHART_DIR / "values.yaml").read_text(encoding="utf-8"))
    switched_off = {
        arg.split("=", 1)[0].removeprefix("--set") for arg in gate.TOGGLES_OFF
    }
    # Условие после ведущих комментариев шаблона.
    guard = re.compile(
        r"(?:\s*#[^\n]*\n)*\s*\{\{-?\s*if\s+\.Values\.([A-Za-z0-9_.]+)\s*\}\}"
    )
    checked: list[str] = []
    for template in sorted((CHART_DIR / "templates").glob("*.yaml")):
        if "secret" in template.name.lower():
            continue
        text = template.read_text(encoding="utf-8")
        match = guard.match(text)
        if not match or not match.group(1).endswith((".enabled", ".create")):
            continue
        toggle = match.group(1)
        node: object = values
        for part in toggle.split("."):
            assert isinstance(node, dict), toggle
            node = node.get(part)  # type: ignore[union-attr]
        assert toggle in switched_off or node is False, (
            f"{template.name}: {toggle} не покрыт сценарием «выключено»"
        )
        kind = re.search(r"^kind: (\w+)$", text, re.MULTILINE)
        assert kind and kind.group(1) in gate.TOGGLED_KINDS, (
            f"{template.name}: kind {kind and kind.group(1)} не проверяется на исчезновение"
        )
        checked.append(toggle)
    assert {
        "ingress.enabled",
        "pdb.enabled",
        "hpa.worker.enabled",
        "namespace.create",
    } <= set(checked)
