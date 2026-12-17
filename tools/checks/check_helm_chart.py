"""Гейт helm-чарта: реальный ``helm lint`` / ``helm template`` и строгая проверка схем.

Запуск (нужны docker и envsubst)::

    python tools/checks/check_helm_chart.py [путь-к-чарту]

Образы: ``alpine/helm:3.15`` (Helm CLI) и ``ghcr.io/yannh/kubeconform:v0.6.7``
(манифесты сверяются с OpenAPI-схемами Kubernetes в режиме ``-strict``).

Сценарии — всё, что ломалось при запуске в кластере или ловилось только
ревью:

* ``helm lint`` и рендер по умолчанию;
* выключенный переключатель убирает ресурс из рендера целиком;
* upgrade при включённом HPA не рендерит ``replicas`` (иначе автоскейлер
  сбрасывается на каждом upgrade), install — рендерит;
* ``image.pullSecrets`` и ``secrets.extraSecrets`` попадают в поды,
  ``app.extraEnv`` — в ConfigMap, CIDR'ы — в правила NetworkPolicy,
  ``namespace.create=true`` рендерит Namespace с пометкой ``keep``;
* дубль ``app.extraEnv`` ↔ ``app.env`` останавливает рендер;
* рендеры всех сценариев и raw-манифесты проходят ``kubeconform -strict``.

Secret из рендеров не читается и не печатается: из разобранных документов он
удаляется сразу, в вывод попадают только имена ресурсов и сообщения helm.

Код выхода: 0 — все сценарии прошли; 1 — есть нарушения; 2 — инструмент
недоступен (нет docker или envsubst, образ не запустился).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CHART = REPO_ROOT / "deploy" / "helm" / "gd-integration-tools"

HELM_IMAGE = "alpine/helm:3.15"
KUBECONFORM_IMAGE = "ghcr.io/yannh/kubeconform:v0.6.7"
KUBERNETES_VERSION = "1.29.0"
# Схемы CRD (ServiceMonitor, PrometheusRule) — каталог datreeio: встроенных
# в kubeconform схем для них нет.
CRD_SCHEMA_LOCATION = (
    "https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/"
    "{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"
)

# Рендер с плейсхолдерами вместо секретов и с тегом образа (обязателен).
BASE_ARGS: tuple[str, ...] = (
    "--set",
    "image.tag=ci",
    "--set",
    "secrets.allowPlaceholders=true",
)
TOGGLES_OFF: tuple[str, ...] = (
    "--set",
    "ingress.enabled=false",
    "--set",
    "networkPolicy.enabled=false",
    "--set",
    "pdb.enabled=false",
    "--set",
    "hpa.app.enabled=false",
    "--set",
    "hpa.worker.enabled=false",
    "--set",
    "migration.enabled=false",
    "--set",
    "serviceMonitor.enabled=false",
)
TOGGLED_KINDS: frozenset[str] = frozenset(
    {
        "Ingress",
        "NetworkPolicy",
        "PodDisruptionBudget",
        "HorizontalPodAutoscaler",
        "Job",
        "ServiceMonitor",
        "PrometheusRule",
        "Namespace",
        "ServiceAccount",
    }
)
DEPLOYMENTS: tuple[str, ...] = ("gd-app", "gd-worker")
POD_WORKLOADS: tuple[tuple[str, str], ...] = (
    ("Deployment", "gd-app"),
    ("Deployment", "gd-worker"),
    ("Job", "gd-migration"),
)


class ToolError(Exception):
    """Инструмент не запустился (нет docker или envsubst, недоступен образ)."""


class GateFailure(Exception):
    """Сценарий провален; сообщение не содержит данных Secret."""


# ---------------------------------------------------------------------- инструменты
def _run(
    command: Sequence[str], stdin: str | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Команда с таймаутом; недоступность и таймаут — ``ToolError``."""
    try:
        return subprocess.run(  # noqa: S603 — фиксированные команды docker/envsubst без shell
            list(command),
            input=stdin,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ToolError(f"не найден {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ToolError(f"таймаут: {' '.join(command[:4])} …") from exc


def helm(chart: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Команда Helm в контейнере; чарт примонтирован read-only как ``/chart``."""
    if shutil.which("docker") is None:
        raise ToolError(
            "docker не найден: helm и kubeconform запускаются в контейнерах"
        )
    return _run(
        ("docker", "run", "--rm", "-v", f"{chart}:/chart:ro", HELM_IMAGE, *args)
    )


def kubeconform(
    documents: Sequence[dict[str, Any]],
) -> subprocess.CompletedProcess[str]:
    """``kubeconform -strict`` по документам (Secret в них уже нет)."""
    payload = yaml.safe_dump_all(documents, explicit_start=True, sort_keys=False)
    return _run(
        (
            "docker",
            "run",
            "--rm",
            "-i",
            KUBECONFORM_IMAGE,
            "-strict",
            "-summary",
            "-ignore-missing-schemas",
            "-kubernetes-version",
            KUBERNETES_VERSION,
            "-schema-location",
            "default",
            "-schema-location",
            CRD_SCHEMA_LOCATION,
            "-",
        ),
        stdin=payload,
    )


# ---------------------------------------------------------------------- разбор
def parse_manifests(text: str) -> list[dict[str, Any]]:
    """Документы манифеста без Secret: значения секретов дальше не передаются."""
    documents = [doc for doc in yaml.safe_load_all(text) if doc]
    return [doc for doc in documents if doc.get("kind") != "Secret"]


def render(chart: Path, *args: str) -> list[dict[str, Any]]:
    """``helm template`` с базовыми аргументами; ошибка рендера — ``GateFailure``."""
    proc = helm(chart, "template", "gd", "/chart", *BASE_ARGS, *args)
    if proc.returncode != 0:
        raise GateFailure(
            f"helm template {' '.join(args)}:\n{proc.stderr.strip()[:600]}"
        )
    return parse_manifests(proc.stdout)


def resource(
    documents: Sequence[dict[str, Any]], kind: str, name: str
) -> dict[str, Any]:
    """Единственный документ с ``kind`` и ``metadata.name``."""
    found = [
        doc
        for doc in documents
        if doc.get("kind") == kind and doc.get("metadata", {}).get("name") == name
    ]
    if len(found) != 1:
        raise GateFailure(f"ожидался один {kind}/{name}, найдено {len(found)}")
    match: dict[str, Any] = found[0]
    return match


def pod_spec(workload: dict[str, Any]) -> dict[str, Any]:
    """Спецификация пода Deployment или Job."""
    pod: dict[str, Any] = workload["spec"]["template"]["spec"]
    return pod


def ip_block_rules(
    rules: list[dict[str, Any]], direction: str, cidr: str
) -> list[dict[str, Any]]:
    """Правила NetworkPolicy с ``ipBlock`` ``cidr`` в направлении ``direction``."""
    return [
        rule
        for rule in rules
        if any(
            peer.get("ipBlock", {}).get("cidr") == cidr
            for peer in rule.get(direction, [])
        )
    ]


# Образы raw-манифестов. envsubst раскрывает только ``$VAR`` и ``${VAR}``:
# запись с дефолтом (``${VAR:-default}``) осталась бы литералом в ``image``.
RAW_IMAGE_VARIABLES: dict[str, str] = {
    "GD_IMAGE": "registry.invalid/gd-integration-tools:ci",
    "GD_INIT_IMAGE": "registry.invalid/postgres:16-alpine",
}


def raw_documents(chart: Path) -> list[dict[str, Any]]:
    """Raw-манифесты после ``envsubst``; Secret пропускается по имени файла."""
    if shutil.which("envsubst") is None:
        raise ToolError("envsubst не найден (пакет gettext)")
    raw_dir = chart.parents[1] / "k8s"
    documents: list[dict[str, Any]] = []
    for path in sorted(raw_dir.rglob("*.yaml")):
        if "secret" in path.name.lower():
            continue
        proc = _run(
            ("envsubst",),
            stdin=path.read_text(encoding="utf-8"),
            env={**os.environ, **RAW_IMAGE_VARIABLES},
        )
        if proc.returncode != 0:
            raise GateFailure(f"envsubst {path.name}: {proc.stderr.strip()[:200]}")
        if "${" in proc.stdout or "$GD_" in proc.stdout:
            raise GateFailure(
                f"{path.name}: после envsubst осталась ссылка на переменную"
            )
        documents.extend(parse_manifests(proc.stdout))
    if len(documents) < 15:
        raise GateFailure(f"raw-манифестов слишком мало: {len(documents)}")
    return documents


# ---------------------------------------------------------------------- сценарии
def check_toggles_off(chart: Path) -> list[dict[str, Any]]:
    """Выключенный переключатель убирает ресурс целиком; без HPA — ``replicas``."""
    documents = render(chart, *TOGGLES_OFF)
    left = sorted({str(doc.get("kind")) for doc in documents} & TOGGLED_KINDS)
    if left:
        raise GateFailure(f"при выключенных переключателях остались: {left}")
    for name in DEPLOYMENTS:
        if "replicas" not in resource(documents, "Deployment", name)["spec"]:
            raise GateFailure(f"{name}: при выключенном HPA нет replicas")
    return documents


def check_replicas_left_to_hpa(chart: Path) -> list[dict[str, Any]]:
    """Upgrade при включённом HPA не рендерит ``replicas``, install — рендерит."""
    upgrade = render(chart, "--is-upgrade")
    install = render(chart)
    for name in DEPLOYMENTS:
        if "replicas" in resource(upgrade, "Deployment", name)["spec"]:
            raise GateFailure(f"upgrade рендерит replicas у {name}: HPA сбросится")
        if "replicas" not in resource(install, "Deployment", name)["spec"]:
            raise GateFailure(f"install не рендерит replicas у {name}")
    return install


def check_operator_wiring(chart: Path) -> list[dict[str, Any]]:
    """Значения оператора доходят до подов, ConfigMap, NetworkPolicy и Namespace."""
    documents = render(
        chart,
        "--set",
        "image.pullSecrets[0]=ghcr-pull",
        "--set",
        "secrets.extraSecrets[0]=creds",
        "--set",
        "secrets.extraSecrets[1]=second",
        "--set",
        "app.extraEnv.REDIS_MAX_CONNECTIONS=50",
        "--set",
        "networkPolicy.egressCidrs[0]=10.20.0.0/16",
        "--set",
        "networkPolicy.probeSourceCIDRs[0]=10.0.0.0/8",
        "--set",
        "namespace.create=true",
        "--set",
        "app.extraVolumes[0].name=casbin,app.extraVolumes[0].secret.secretName=casbin-files",
        "--set",
        "app.extraVolumeMounts[0].name=casbin,app.extraVolumeMounts[0].mountPath=/etc/casbin",
        "--set",
        "app.extraVolumeMounts[0].readOnly=true",
    )
    for kind, name in POD_WORKLOADS:
        pod = pod_spec(resource(documents, kind, name))
        pulled = [item["name"] for item in pod.get("imagePullSecrets") or []]
        if pulled != ["ghcr-pull"]:
            raise GateFailure(f"{name}: imagePullSecrets = {pulled}")
        env_from = [
            reference["secretRef"]["name"]
            for container in pod["containers"]
            for reference in container.get("envFrom", [])
            if "secretRef" in reference
        ]
        if env_from != ["gd-app-secrets", "creds", "second"]:
            raise GateFailure(f"{name}: Secret в envFrom = {env_from}")
        if kind == "Deployment":
            volumes = {item["name"]: item for item in pod["volumes"]}
            if (
                volumes.get("casbin", {}).get("secret", {}).get("secretName")
                != "casbin-files"
            ):
                raise GateFailure(f"{name}: app.extraVolumes не попал в под")
            mounts = {
                item["name"]: item for item in pod["containers"][0]["volumeMounts"]
            }
            if mounts.get("casbin", {}).get("mountPath") != "/etc/casbin":
                raise GateFailure(f"{name}: app.extraVolumeMounts не попал в контейнер")

    config = resource(documents, "ConfigMap", "gd-app-config")["data"]
    if config.get("REDIS_MAX_CONNECTIONS") != "50":
        raise GateFailure("app.extraEnv не попал в ConfigMap")

    policy = resource(documents, "NetworkPolicy", "gd-app")["spec"]
    external = ip_block_rules(policy["egress"], "to", "10.20.0.0/16")
    if not external or 443 not in {port["port"] for port in external[0]["ports"]}:
        raise GateFailure("egressCidrs не рендерит правило с портом 443")
    if not ip_block_rules(policy["ingress"], "from", "10.0.0.0/8"):
        raise GateFailure("probeSourceCIDRs не рендерит ingress-правило")

    namespace = resource(documents, "Namespace", "gd-integration")
    keep = namespace["metadata"].get("annotations", {}).get("helm.sh/resource-policy")
    if keep != "keep":
        raise GateFailure("Namespace без пометки helm.sh/resource-policy: keep")
    return documents


def check_placeholder_guard(chart: Path) -> list[dict[str, Any]]:
    """Рендер без секретов остановлен (ADR-0444): плейсхолдеры в prod запрещены."""
    proc = helm(chart, "template", "gd", "/chart", "--set", "image.tag=ci")
    if proc.returncode == 0:
        raise GateFailure(
            "рендер с пустыми секретами прошёл — guard плейсхолдеров не работает"
        )
    return []


def check_optional_resources(chart: Path) -> list[dict[str, Any]]:
    """Opt-in ресурсы рендерятся: правила Prometheus, Sentinel-пример values."""
    rules = render(chart, "--set", "prometheusRule.enabled=true")
    if "PrometheusRule" not in {str(doc.get("kind")) for doc in rules}:
        raise GateFailure("prometheusRule.enabled=true не рендерит PrometheusRule")
    sentinel = render(chart, "-f", "/chart/values-sentinel.example.yaml")
    config = resource(sentinel, "ConfigMap", "gd-app-config")["data"]
    if config.get("REDIS_SENTINEL_MODE") != "true":
        raise GateFailure("values-sentinel.example.yaml не попал в ConfigMap")
    return [*rules, *sentinel]


def check_env_duplicate_fails(chart: Path) -> list[dict[str, Any]]:
    """Дубль ``app.extraEnv`` ↔ ``app.env`` останавливает рендер."""
    proc = helm(
        chart,
        "template",
        "gd",
        "/chart",
        *BASE_ARGS,
        "--set",
        "app.extraEnv.DB_HOST=other",
    )
    if proc.returncode == 0:
        raise GateFailure("дубль app.extraEnv.DB_HOST не остановил рендер")
    if "дублирует" not in proc.stderr:
        raise GateFailure(
            f"рендер упал с неожиданным сообщением: {proc.stderr.strip()[:300]}"
        )
    return []


def check_schemas(label: str, documents: Sequence[dict[str, Any]]) -> None:
    """``kubeconform -strict``; невалидный ресурс — ``GateFailure``."""
    proc = kubeconform(documents)
    if proc.returncode != 0:
        summary = "\n".join(
            line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()
        )
        raise GateFailure(f"kubeconform ({label}):\n{summary[-2500:]}")


# ---------------------------------------------------------------------- main
def main() -> int:
    """Все сценарии; 0 — прошли, 1 — нарушения, 2 — инструмент недоступен."""
    chart = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_CHART
    checks: tuple[tuple[str, Callable[[Path], list[dict[str, Any]]]], ...] = (
        ("переключатели выключены", check_toggles_off),
        ("replicas остаётся HPA", check_replicas_left_to_hpa),
        ("значения оператора доходят до подов", check_operator_wiring),
        ("дубль app.extraEnv", check_env_duplicate_fails),
        ("рендер без секретов остановлен", check_placeholder_guard),
        ("opt-in ресурсы", check_optional_resources),
    )
    problems: list[str] = []
    renders: list[tuple[str, Sequence[dict[str, Any]]]] = []
    try:
        lint = helm(chart, "lint", "/chart", "--set", "image.tag=ci")
    except ToolError as exc:
        print(f"ERROR helm lint: {exc}")
        return 2
    if lint.returncode != 0:
        problems.append("helm lint")
        print(f"FAIL helm lint:\n{lint.stdout.strip()[-1500:]}")
    else:
        print("OK   helm lint")

    for name, check in checks:
        try:
            documents = check(chart)
        except GateFailure as exc:
            problems.append(name)
            print(f"FAIL {name}: {exc}")
            continue
        except ToolError as exc:
            print(f"ERROR {name}: {exc}")
            return 2
        print(f"OK   {name}")
        if documents:
            renders.append((name, documents))

    try:
        renders.append(("raw-манифесты", raw_documents(chart)))
    except GateFailure as exc:
        problems.append("raw-манифесты")
        print(f"FAIL raw-манифесты: {exc}")
    except ToolError as exc:
        print(f"ERROR raw-манифесты: {exc}")
        return 2

    for label, documents in renders:
        try:
            check_schemas(label, documents)
        except GateFailure as exc:
            problems.append(f"kubeconform {label}")
            print(f"FAIL kubeconform ({label}): {exc}")
            continue
        except ToolError as exc:
            print(f"ERROR kubeconform ({label}): {exc}")
            return 2
        print(f"OK   kubeconform ({label})")

    print("ИТОГ: OK" if not problems else f"ИТОГ: НАРУШЕНИЯ — {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
