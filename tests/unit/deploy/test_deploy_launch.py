"""Запуск в кластере: манифесты против контрактов запуска приложения.

Каждая проверка закрывает дефект, из-за которого отгружаемая конфигурация
работала не так, как объявлена:

* ConfigMap задаёт профиль приложения — без него приложение стартует на
  ``dev`` (``core/config/profile.py``);
* воркер запускается с подкомандой ``run`` — без неё CLI выходит с кодом 2;
* ключи-переключатели ``values.yaml`` работают — мёртвый ключ создаёт
  иллюзию, что ресурс можно выключить;
* NetworkPolicy пускает DNS и Prometheus, покрывает воркера и открывает
  порты всех бэкендов, к которым обращается конфигурация;
* Service метрик, пробы и ServiceMonitor указывают на порты, которые реально
  слушают приложение и сервер проб воркера;
* каждый под проходит PodSecurity restricted — этот профиль namespace
  включает принудительно.

Шаблоны Helm разбираются офлайн (без Helm CLI): простые выражения
``{{ .Values.a.b }}`` подставляются из values.yaml, тела циклов
``range`` вырезаются, остальные Go-template директивы вырезаются — условия
считаются выполненными. Проверяются статическая структура и порты, а не
результат рендера; условия и циклы шаблона закрывает реальный
``helm template`` в CI (lint.yml).
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
import yaml

pytestmark = pytest.mark.unit

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]

WORKER_MODULE: str = "src.backend.infrastructure.workflow.worker"
WORKER_FILE = (
    PROJECT_ROOT / "src" / "backend" / "infrastructure" / "workflow" / "worker.py"
)
PROFILE_FILE = PROJECT_ROOT / "src" / "backend" / "core" / "config" / "profile.py"

HELM_DIR = PROJECT_ROOT / "deploy" / "helm" / "gd-integration-tools"
HELM_VALUES_FILE = HELM_DIR / "values.yaml"
HELM_TEMPLATES_DIR = HELM_DIR / "templates"

K8S_DIR = PROJECT_ROOT / "deploy" / "k8s"

VALID_PROFILES: frozenset[str] = frozenset({"dev", "dev_light", "staging", "prod"})

# Порт, на котором raw-манифесты отдают пробы и метрики воркера.
RAW_WORKER_PROBES_PORT: int = 9100

# ``{{ .Values.a.b }}`` и ``{{ .Values.a.b | quote }}``.
_VALUES_EXPR = re.compile(
    r"\{\{\s*\.Values\.([A-Za-z_][A-Za-z0-9_.]*)\s*(\|\s*quote)?\s*\}\}"
)
# Тело цикла: от строки с range до первой строки с end (без учёта вложенности;
# остаток вложенности вырезает общий strip).
_LOOP_BLOCK = re.compile(
    r"[ \t]*\{\{-?[^\n]*\brange\b[^\n]*\}\}[ \t]*\n.*?[ \t]*\{\{-?[^\n]*\bend\b[^\n]*\}\}[ \t]*\n?",
    re.DOTALL,
)


def _strip_helm_template(text: str) -> str:
    """Удаляет ``{{ ... }}`` — остаток парсится как обычный YAML."""
    return re.sub(r"\{\{[^}]*\}\}", "", text)


def _load_yaml(path: Path) -> list[Any]:
    """Мультидокументная загрузка обычного YAML."""
    return [doc for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")) if doc]


def _helm_values() -> dict[str, Any]:
    return yaml.safe_load(HELM_VALUES_FILE.read_text(encoding="utf-8"))


def _render_offline(text: str) -> str:
    """Подставляет ``{{ .Values.a.b }}`` из values.yaml, остальное вырезает."""
    values = _helm_values()

    def substitute(match: re.Match[str]) -> str:
        node: Any = values
        for part in match.group(1).split("."):
            if not isinstance(node, dict) or part not in node:
                return ""
            node = node[part]
        if isinstance(node, bool):
            return "true" if node else "false"
        if match.group(2):  # | quote — строка в кавычках, как в реальном рендере
            return '""' if node is None else json.dumps(str(node))
        return "" if node is None else str(node)

    text = _VALUES_EXPR.sub(substitute, text)
    while match := _LOOP_BLOCK.search(text):
        text = text[: match.start()] + text[match.end() :]
    return _strip_helm_template(text)


def _load_helm_yaml(name: str) -> list[dict[str, Any]]:
    """Шаблон чарта после офлайн-подстановки и вырезания Go-template директив."""
    text = (HELM_TEMPLATES_DIR / name).read_text(encoding="utf-8")
    return [doc for doc in yaml.safe_load_all(_render_offline(text)) if doc]


def _first_container(doc: dict[str, Any]) -> dict[str, Any]:
    return doc["spec"]["template"]["spec"]["containers"][0]


def test_configmaps_set_app_profile_explicitly() -> None:
    """ConfigMap задаёт ``APP_PROFILE`` — иначе приложение стартует на dev-профиле.

    ``core/config/profile.py`` при пустой переменной возвращает ``dev`` — с
    ``debug_mode: true`` и ``ssl_mode: prefer``. ``APP_ENV`` профиль не задаёт.
    """
    assert "AppProfileChoices.dev" in PROFILE_FILE.read_text(encoding="utf-8"), (
        "DEFAULT_PROFILE больше не dev — пересмотрите проверку APP_PROFILE"
    )

    helm_data = _load_helm_yaml("configmap.yaml")[0]["data"]
    assert "APP_PROFILE" in helm_data, "helm ConfigMap не задаёт APP_PROFILE"
    profile = _helm_values()["app"]["env"]["APP_PROFILE"]
    assert profile in VALID_PROFILES, (
        f"app.env.APP_PROFILE={profile!r} — не профиль приложения"
    )

    # Воркер читает те же настройки: профиль приходит ему через тот же ConfigMap.
    env_from = _first_container(_load_helm_yaml("deployment-worker.yaml")[0])["envFrom"]
    assert any(
        ref.get("configMapRef", {}).get("name") == "gd-app-config" for ref in env_from
    ), "воркер обязан получать тот же ConfigMap, что и приложение"

    raw_data = _load_yaml(K8S_DIR / "configmap.yaml")[0]["data"]
    assert raw_data.get("APP_PROFILE") in VALID_PROFILES, (
        "raw ConfigMap не задаёт APP_PROFILE"
    )


def _effective_command(container: dict[str, Any]) -> list[str]:
    """``command`` + ``args`` — то, что реально запускает kubelet."""
    parts = (container.get("command") or []) + (container.get("args") or [])
    return [str(part) for part in parts]


def _worker_cli_commands() -> frozenset[str]:
    """Подкоманды Typer-приложения воркера — функции под ``@app.command``."""
    commands: set[str] = set()
    for node in ast.walk(ast.parse(WORKER_FILE.read_text(encoding="utf-8"))):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            target = decorator.func if isinstance(decorator, ast.Call) else decorator
            if isinstance(target, ast.Attribute) and target.attr == "command":
                commands.add(node.name)
    return frozenset(commands)


def test_worker_is_started_with_run_subcommand() -> None:
    """После модуля следует подкоманда ``run``.

    ``run`` — команда Typer; вызов без подкоманды печатает ``Missing command``
    и выходит с кодом 2, а ``CMD ["run"]`` образа при явном ``command`` kubelet
    отбрасывает.
    """
    commands = _worker_cli_commands()
    assert "run" in commands, f"CLI воркера не объявляет run: {sorted(commands)}"
    manifests = (
        ("helm", _first_container(_load_helm_yaml("deployment-worker.yaml")[0])),
        ("k8s", _first_container(_load_yaml(K8S_DIR / "deployment-worker.yaml")[0])),
    )
    for origin, container in manifests:
        effective = _effective_command(container)
        tail = effective[effective.index(WORKER_MODULE) + 1 :]
        assert tail and tail[0] == "run", f"{origin}: нет подкоманды run: {effective}"


# Ресурс целиком зависит от переключателя: шаблон обязан начинаться условием
# (после ведущих комментариев) и заканчиваться ``{{- end }}`` — иначе
# «выключенный» ресурс всё равно попадает в рендер.
TOGGLED_TEMPLATES: list[tuple[str, str]] = [
    ("namespace.create", "namespace.yaml"),
    ("ingress.enabled", "ingress.yaml"),
    ("networkPolicy.enabled", "networkpolicy.yaml"),
    ("pdb.enabled", "pdb.yaml"),
    ("hpa.app.enabled", "hpa-app.yaml"),
    ("hpa.worker.enabled", "hpa-worker.yaml"),
    ("migration.enabled", "job-migration.yaml"),
    ("serviceMonitor.enabled", "servicemonitor.yaml"),
    ("serviceMonitor.enabled", "servicemonitor-worker.yaml"),
]


_GUARD_START = re.compile(
    r"(?:\s*#[^\n]*\n)*\s*\{\{-?\s*if\s+\.Values\.(?P<path>[A-Za-z0-9_.]+)"
)


def _value_leaves(node: Any, prefix: str = "") -> Iterator[str]:
    """Пути ``a.b.c`` до каждого листа values.yaml."""
    if not isinstance(node, dict):
        yield prefix
        return
    for key, value in node.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        yield from _value_leaves(value, path)


def _template_value_paths() -> set[str]:
    """Все ``.Values.a.b`` из шаблонов чарта (yaml, tpl, NOTES)."""
    found: set[str] = set()
    templates = [
        *sorted(HELM_TEMPLATES_DIR.glob("*.yaml")),
        *sorted(HELM_TEMPLATES_DIR.glob("*.tpl")),
        HELM_TEMPLATES_DIR / "NOTES.txt",
    ]
    for template in templates:
        found.update(
            re.findall(
                r"\.Values\.([A-Za-z_][A-Za-z0-9_.]*)",
                template.read_text(encoding="utf-8"),
            )
        )
    return found


def _is_read(leaf: str, referenced: set[str]) -> bool:
    """Лист читается шаблоном напрямую или через родительский узел."""
    parts = leaf.split(".")
    return any(
        ".".join(parts[:index]) in referenced for index in range(1, len(parts) + 1)
    )


def test_helm_values_keys_are_read_by_templates() -> None:
    """Каждый ключ values.yaml читается шаблоном.

    Ключ, который ничего не делает, создаёт иллюзию, что ресурс можно
    выключить или настроить.
    """
    referenced = _template_value_paths()
    unread = sorted(
        leaf for leaf in _value_leaves(_helm_values()) if not _is_read(leaf, referenced)
    )
    assert unread == [], f"мёртвые ключи в values.yaml: {unread}"


def test_helm_namespace_is_opt_in() -> None:
    """Namespace рендерится только при ``namespace.create=true``.

    При ``false`` Namespace исчезает из манифеста релиза. Создай его сам Helm
    (`--create-namespace`), upgrade удалил бы его вместе с PostgreSQL, Redis
    и Temporal — поэтому по умолчанию namespace создаёт оператор.
    """
    assert _helm_values()["namespace"]["create"] is False


def test_helm_toggles_guard_whole_template() -> None:
    """Переключатель оберегает ресурс целиком, а не часть шаблона."""
    for path, name in TOGGLED_TEMPLATES:
        text = (HELM_TEMPLATES_DIR / name).read_text(encoding="utf-8")
        match = _GUARD_START.match(text)
        assert match and match["path"] == path, (
            f"{name}: не начинается условием по {path}"
        )
        assert text.rstrip().endswith("{{- end }}"), f"{name}: условие не закрыто"


def test_hpa_enabled_deployments_leave_replicas_to_autoscaler() -> None:
    """При включённом HPA ``replicas`` рендерится только на первом install.

    Иначе каждый ``helm upgrade`` сбрасывает число реплик до values, и HPA
    вынужден масштабировать заново.
    """
    for name, toggle in (
        ("deployment-app.yaml", "hpa.app.enabled"),
        ("deployment-worker.yaml", "hpa.worker.enabled"),
    ):
        lines = (HELM_TEMPLATES_DIR / name).read_text(encoding="utf-8").splitlines()
        index = next(
            i for i, line in enumerate(lines) if line.startswith("  replicas:")
        )
        guard = f"  {{{{- if or (not .Values.{toggle}) .Release.IsInstall }}}}"
        assert lines[index - 1] == guard, f"{name}: перед replicas нет условия HPA"
        assert lines[index + 1] == "  {{- end }}", f"{name}: условие HPA не закрыто"


def test_helm_migration_job_is_bounded_and_switchable() -> None:
    """Job миграций включается ``migration.enabled`` и ограничен по времени."""
    raw = (HELM_TEMPLATES_DIR / "job-migration.yaml").read_text(encoding="utf-8")
    assert ".Values.migration.timeout" in raw
    job = _load_helm_yaml("job-migration.yaml")[0]
    assert "activeDeadlineSeconds" in job["spec"], (
        "у Job миграций нет activeDeadlineSeconds"
    )


def test_raw_migration_job_is_bounded() -> None:
    """Raw Job миграций ограничен по времени, как helm.

    Job, зависший на ожидании базы, иначе не завершается никогда.
    """
    job = _load_yaml(K8S_DIR / "jobs" / "migration.yaml")[0]
    assert job["spec"].get("activeDeadlineSeconds"), "у raw Job нет предела времени"


# ``$VAR`` и ``${VAR…}`` — то, что заменяет envsubst.
_ENV_REFERENCE = re.compile(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)")
# Образы raw-манифестов: подставляются envsubst из этих переменных.
_RAW_IMAGE_VARIABLES: dict[str, str] = {
    "GD_IMAGE": "registry.invalid/gd-integration-tools:sha-test",
    "GD_INIT_IMAGE": "registry.invalid/postgres:16-alpine",
}


def test_raw_manifests_survive_envsubst() -> None:
    """После ``envsubst`` в raw-манифестах не остаётся ссылок на переменные.

    README предлагает ``export GD_IMAGE=…; envsubst < манифест | kubectl apply
    -f -``. envsubst подставляет только ``$VAR`` и ``${VAR}``: запись с
    дефолтом (``${VAR:-default}``) остаётся литералом в ``image``, и под не
    стартует. Разрешены две переменные — теги образов. Скрипты в контейнерах
    читают переменные pod'а через ``printenv`` внутри ``"$( ... )"`` — их
    envsubst не трогает.
    """
    if shutil.which("envsubst") is None:
        pytest.skip("envsubst не установлен (пакет gettext)")
    references: dict[str, set[str]] = {}
    for path in sorted(K8S_DIR.rglob("*.yaml")):
        if "secret" in path.name.lower():  # Secret кладёт оператор
            continue
        text = path.read_text(encoding="utf-8")
        name = str(path.relative_to(K8S_DIR))
        references[name] = set(_ENV_REFERENCE.findall(text))
        rendered = subprocess.run(
            ["envsubst"],
            input=text,
            env={**os.environ, **_RAW_IMAGE_VARIABLES},
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout
        leftover = [
            line.strip()
            for line in rendered.splitlines()
            if "${" in line or "$GD_" in line
        ]
        assert leftover == [], f"{name}: envsubst не раскрыл переменные: {leftover}"
        for variable, image in _RAW_IMAGE_VARIABLES.items():
            assert f"image: {image}" in rendered or variable not in references[name], (
                f"{name}: {variable} не попала в image"
            )
    assert references
    assert {name: refs for name, refs in references.items() if refs} == {
        "deployment-app.yaml": {"GD_IMAGE"},
        "deployment-worker.yaml": {"GD_IMAGE"},
        "jobs/migration.yaml": {"GD_IMAGE", "GD_INIT_IMAGE"},
    }


# Метки процесса в комментариях и лейблах манифестов (D281: история — в git).
_PROCESS_MARKER = re.compile(
    r"(?i)\bsprint\b|\bcycle\s+\d|\bwave:|\bS\d{2,3}\b(?=[\s:)/])|\bB\d{2}\b|спринт|цикл\s+\d"
)


def test_deploy_manifests_have_no_process_markers() -> None:
    """В манифестах нет координат процесса — номеров спринтов, волн, циклов.

    Комментарий и лейбл описывают текущее состояние ресурса, а не историю
    правки. Рэтчет D281 разбирает только Python, манифесты закрывает эта
    проверка.
    """
    files = [
        *sorted(K8S_DIR.rglob("*.yaml")),
        *sorted(HELM_DIR.rglob("*.yaml")),
        *sorted(HELM_DIR.rglob("*.tpl")),
    ]
    assert len(files) > 10
    offenders = [
        f"{path.relative_to(PROJECT_ROOT)}:{number}"
        for path in files
        if "secret" not in path.name.lower()  # Secret кладёт оператор
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if _PROCESS_MARKER.search(line)
    ]
    assert offenders == [], f"координаты процесса в манифестах: {offenders}"


def test_prometheusrule_values_define_selector_labels() -> None:
    """``prometheusRule.selectorLabels`` есть в values и совпадает с ServiceMonitor.

    Шаблон читает ``.Values.prometheusRule.selectorLabels.release``: без ключа
    в values включение правила падает с nil pointer.
    """
    values = _helm_values()
    assert (
        values["prometheusRule"]["selectorLabels"]["release"]
        == values["serviceMonitor"]["selectorLabels"]["release"]
    )


def test_helm_pdb_covers_each_deployment_separately() -> None:
    """Каждый Deployment покрыт собственным PodDisruptionBudget.

    Один PDB по общей метке name считал ``minAvailable`` по подам приложения и
    воркера вместе: все поды приложения можно было вывести из строя, пока
    оставался один под воркера.
    """
    deployments = [
        (name, _load_helm_yaml(name)[0]["spec"]["template"]["metadata"]["labels"])
        for name in ("deployment-app.yaml", "deployment-worker.yaml")
    ]
    covered_by_budget = []
    for budget in _load_helm_yaml("pdb.yaml"):
        selector = budget["spec"]["selector"]["matchLabels"].items()
        covered = [name for name, labels in deployments if selector <= labels.items()]
        assert len(covered) == 1, (
            f"{budget['metadata']['labels']['app.kubernetes.io/component']}: бюджет "
            f"должен покрывать ровно один Deployment, покрыто {covered}"
        )
        covered_by_budget.extend(covered)
    assert sorted(covered_by_budget) == sorted(name for name, _ in deployments), (
        "каждый Deployment покрыт ровно одним PDB"
    )


def test_helm_namespace_is_kept_on_uninstall() -> None:
    """Namespace помечен ``resource-policy: keep`` — Helm его не удаляет.

    Без пометки ``helm uninstall`` (или исчезновение Namespace из манифеста при
    upgrade) удалил бы его вместе с PostgreSQL, Redis и Temporal, которые
    живут в этом же namespace.
    """
    namespace = _load_helm_yaml("namespace.yaml")[0]
    assert namespace["metadata"]["annotations"]["helm.sh/resource-policy"] == "keep"


def test_helm_ingress_uses_ingress_class_name_only() -> None:
    """Класс ingress задаёт ``spec.ingressClassName``; issuer — values.

    Аннотация ``kubernetes.io/ingress.class`` устарела и дублировала бы
    ``ingressClassName``; ``clusterIssuer`` был зашит в шаблон.
    """
    raw = (HELM_TEMPLATES_DIR / "ingress.yaml").read_text(encoding="utf-8")
    ingress = _load_helm_yaml("ingress.yaml")[0]
    assert "kubernetes.io/ingress.class" not in ingress["metadata"]["annotations"]
    assert "ingressClassName" in ingress["spec"]
    assert ".Values.ingress.tls.clusterIssuer" in raw
    assert _helm_values()["ingress"]["tls"]["clusterIssuer"]


# ── NetworkPolicy ──────────────────────────────────────────────────────


def _policy_rules(policy: dict[str, Any], direction: str) -> list[dict[str, Any]]:
    return policy["spec"].get(direction) or []


def _rule_peers(rule: dict[str, Any]) -> list[dict[str, Any]]:
    return rule.get("from", []) + rule.get("to", [])


def _rule_ports(rule: dict[str, Any]) -> set[tuple[str, Any]]:
    return {
        (port.get("protocol", "TCP"), port["port"]) for port in rule.get("ports", [])
    }


def _rule_peer_label_values(rule: dict[str, Any]) -> set[str]:
    """Все значения label'ов всех селекторов правила (namespace и pod)."""
    values: set[str] = set()
    for peer in _rule_peers(rule):
        for selector_key in ("namespaceSelector", "podSelector"):
            labels = (peer.get(selector_key) or {}).get("matchLabels") or {}
            values.update(str(value) for value in labels.values())
    return values


def _url_port(url: str) -> int:
    parsed = urlparse(url)
    return parsed.port or (443 if parsed.scheme == "https" else 80)


def test_networkpolicy_allows_dns_to_kube_system() -> None:
    """Egress на CoreDNS обязателен: без него не резолвится ни одно имя."""
    manifests = (
        ("helm", _load_helm_yaml("networkpolicy.yaml")),
        ("k8s", _load_yaml(K8S_DIR / "networkpolicy.yaml")),
    )
    for origin, policies in manifests:
        dns_rules = [
            rule
            for policy in policies
            for rule in _policy_rules(policy, "egress")
            if {"kube-system", "kube-dns"} <= _rule_peer_label_values(rule)
            and {("UDP", 53), ("TCP", 53)} <= _rule_ports(rule)
        ]
        assert dns_rules, f"{origin}: нет правила egress на DNS в kube-system"


def test_helm_networkpolicy_covers_worker_and_prometheus() -> None:
    """Политика покрывает поды воркера и пускает Prometheus к метрикам."""
    values = _helm_values()
    policy = _load_helm_yaml("networkpolicy.yaml")[0]
    assert (
        "app.kubernetes.io/component"
        not in policy["spec"]["podSelector"]["matchLabels"]
    ), "селектор по component оставляет воркера без политики"

    app_port = int(values["app"]["env"]["APP_PORT"])
    probes_port = values["worker"]["probesPort"]
    scrape_rules = [
        rule
        for rule in _policy_rules(policy, "ingress")
        if values["networkPolicy"]["prometheusNamespace"]
        in _rule_peer_label_values(rule)
    ]
    assert scrape_rules, "нет ingress-правила для Prometheus"
    ports = set().union(*(_rule_ports(rule) for rule in scrape_rules))
    assert {("TCP", app_port), ("TCP", probes_port)} <= ports, (
        f"Prometheus пускается только на {sorted(ports, key=str)}"
    )

    ingress_rules = [
        rule
        for rule in _policy_rules(policy, "ingress")
        if values["networkPolicy"]["ingressNamespace"] in _rule_peer_label_values(rule)
    ]
    assert ingress_rules, "нет ingress-правила для контроллера ingress"
    exposed = set().union(*(_rule_ports(rule) for rule in ingress_rules))
    assert exposed == {("TCP", app_port)}, (
        f"контроллеру ingress открыты порты {sorted(exposed, key=str)}"
    )


def test_helm_networkpolicy_egress_matches_configured_backends() -> None:
    """Порты, куда обращается конфигурация, открыты на выход."""
    env = _helm_values()["app"]["env"]
    ports = set(_helm_values()["networkPolicy"]["egressPorts"])
    for key in ("DB_PORT", "REDIS_PORT"):
        assert int(env[key]) in ports, f"{key}={env[key]} закрыт NetworkPolicy"
    for key in ("OTEL_EXPORTER_OTLP_ENDPOINT", "VAULT_ADDR"):
        assert _url_port(env[key]) in ports, f"порт {key} ({env[key]}) закрыт"


# Сетевые адреса профиля, до которых под должен дойти: путь в YAML-профиле →
# (переключатель внутри секции или None, переменная app.env, которая адрес
# переопределяет, или None). Секция с выключенным переключателем пропускается.
_PROFILE_ENDPOINTS: dict[str, tuple[str | None, str | None]] = {
    "database.port": (None, "DB_PORT"),
    "redis.port": ("enabled", "REDIS_PORT"),
    "mongo.port": ("enabled", None),
    "queue.port": ("enabled", None),
    "clickhouse.port": ("enabled", None),
    "mail.port": (None, None),
    "log.port": (None, None),
    # Объектное хранилище (fs.enabled): S3/MinIO, адрес — URL.
    "fs.endpoint": ("enabled", "FS_ENDPOINT"),
    # ClamAV включён всегда (waf.clamav_enabled), в prod — fail-closed.
    "waf.clamav_port": ("clamav_enabled", "WAF_CLAMAV_PORT"),
    # Движок авторизации: OPA (данные) — в staging/prod включён.
    "policy.opa_url": ("engine_enabled", "POLICY_OPA_URL"),
    "jupyter_hub.base_url": ("enabled", None),
    "open_webui.base_url": (None, None),
}


def _merged_profile(profile: str) -> dict[str, Any]:
    """``base.yml`` с наложением профиля — как читает ``config_loader``."""

    def merge(base: Any, overlay: Any) -> Any:
        if isinstance(base, dict) and isinstance(overlay, dict):
            return {**base, **{k: merge(base.get(k), v) for k, v in overlay.items()}}
        return overlay

    root = PROJECT_ROOT / "config_profiles"
    merged = yaml.safe_load((root / "base.yml").read_text(encoding="utf-8"))
    return merge(
        merged, yaml.safe_load((root / f"{profile}.yml").read_text(encoding="utf-8"))
    )


def test_helm_networkpolicy_covers_profile_backends() -> None:
    """Каждый включённый бэкенд профиля ``APP_PROFILE`` достижим через политику.

    ``egressPorts`` сверяется с YAML-профилем: включённая интеграция с
    закрытым портом означала бы, что она включена, а соединения отклоняются —
    для fail-closed зависимостей (ClamAV, OPA) это отказ в обслуживании.
    Публичные HTTPS-адреса открыты правилом ``externalHttps``; частные —
    только через ``egressCidrs`` (deploy/k8s/README.md).
    """
    values = _helm_values()
    env = values["app"]["env"]
    profile = env["APP_PROFILE"]
    allowed = set(values["networkPolicy"]["egressPorts"])
    if values["networkPolicy"]["externalHttps"]:
        allowed.add(443)
    merged = _merged_profile(profile)
    blocked = []
    for dotted, (toggle, env_key) in _PROFILE_ENDPOINTS.items():
        section, _, key = dotted.rpartition(".")
        node: Any = merged
        for part in dotted.split("."):
            node = (node or {}).get(part)
        if not node or (toggle and (merged.get(section) or {}).get(toggle) is False):
            continue
        address = env[env_key] if env_key and env_key in env else node
        port = _url_port(str(address)) if "://" in str(address) else int(address)
        if port not in allowed:
            blocked.append(f"{dotted}:{port}")
    assert blocked == [], (
        f"включённые бэкенды профиля {profile} закрыты NetworkPolicy: {blocked}"
    )


def test_helm_egress_to_external_cidrs_allows_https() -> None:
    """Правило ``egressCidrs`` открывает и 443.

    Частные диапазоны исключены из правила ``externalHttps``: сервис в VPC,
    слушающий HTTPS, иначе недостижим.
    """
    text = (HELM_TEMPLATES_DIR / "networkpolicy.yaml").read_text(encoding="utf-8")
    block = text[text.index("range .Values.networkPolicy.egressCidrs") :]
    block = block[: block.index("if .Values.networkPolicy.externalHttps")]
    assert "port: 443" in block


def test_raw_networkpolicy_selects_only_platform_pods() -> None:
    """Raw-политики не задевают инфраструктуру в том же namespace.

    ``default-deny`` с пустым селектором резал бы входящие соединения
    PostgreSQL, Redis и Temporal, пока приложение — к ним.
    """
    policies = _load_yaml(K8S_DIR / "networkpolicy.yaml")
    assert policies
    for policy in policies:
        labels = policy["spec"]["podSelector"].get("matchLabels") or {}
        assert labels.get("app.kubernetes.io/name") == "gd-integration-tools", (
            f"{policy['metadata']['name']}: селектор шире подов приложения"
        )


def test_raw_networkpolicy_egress_matches_configured_backends() -> None:
    """Порты, куда обращается ConfigMap, открыты на выход."""
    data = _load_yaml(K8S_DIR / "configmap.yaml")[0]["data"]
    ports = {
        port
        for policy in _load_yaml(K8S_DIR / "networkpolicy.yaml")
        for rule in _policy_rules(policy, "egress")
        for _, port in _rule_ports(rule)
    }
    for key in ("DB_PORT", "REDIS_PORT", "WAF_CLAMAV_PORT"):
        assert int(data[key]) in ports, f"{key}={data[key]} закрыт NetworkPolicy"
    for key in (
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "APP_OPENTELEMETRY_ENDPOINT",
        "VAULT_ADDR",
        "OPEN_WEBUI_BASE_URL",
    ):
        assert _url_port(data[key]) in ports, f"порт {key} ({data[key]}) закрыт"


def test_raw_networkpolicy_covers_profile_backends() -> None:
    """Raw-политика открывает каждый включённый бэкенд своего профиля — по адресу.

    Тот же состав, что у helm-политики, но профиль берётся из raw ConfigMap
    (``staging``): в нём включены MinIO, MongoDB, RabbitMQ, OPA, SMTP и
    Graylog. Raw-правила адресуются по меткам подов, поэтому проверяется и
    адресат: порт без правила к нужному сервису (9000 только для Graylog при
    включённом MinIO) закрыт для этого бэкенда. Адрес берётся тот, который
    увидит приложение: ConfigMap, затем YAML-профиля.
    """
    data = _load_yaml(K8S_DIR / "configmap.yaml")[0]["data"]
    profile = str(data["APP_PROFILE"])
    merged = _merged_profile(profile)
    policies = _load_yaml(K8S_DIR / "networkpolicy.yaml")
    rules = [rule for policy in policies for rule in _policy_rules(policy, "egress")]

    def labels_for(port: int) -> set[str]:
        return {
            label
            for rule in rules
            if port in {number for _, number in _rule_ports(rule)}
            for label in _rule_peer_label_values(rule)
        }

    def opened_to(port: int, service: str) -> bool:
        """Есть egress-правило, открывающее ``port`` подам сервиса ``service``."""
        # Порт и адресат — в одном правиле: общий порт двух бэкендов (9000 —
        # MinIO и Graylog) не должен маскировать отсутствие правила для одного.
        return any(
            port in {number for _, number in _rule_ports(rule)}
            and any(
                label.split("-")[0] == service or label.startswith(service)
                for label in _rule_peer_label_values(rule)
            )
            for rule in rules
        )

    blocked = []
    for dotted, (toggle, env_key) in _PROFILE_ENDPOINTS.items():
        section, _, key = dotted.rpartition(".")
        node: Any = merged
        for part in dotted.split("."):
            node = (node or {}).get(part)
        if not node or (toggle and (merged.get(section) or {}).get(toggle) is False):
            continue
        address = data.get(env_key) if env_key and env_key in data else node
        is_url = "://" in str(address)
        host_env = env_key.removesuffix("_PORT") + "_HOST" if env_key else ""
        if is_url:
            host = str(urlparse(str(address)).hostname or "")
        elif host_env in data:
            host = str(data[host_env])
        else:
            # Адрес лежит рядом с портом: ``host``, иначе единственный ``*host``.
            section_node = merged.get(section) or {}
            host = str(
                section_node.get("host")
                or next(
                    (
                        value
                        for name, value in section_node.items()
                        if name.endswith("host")
                    ),
                    "",
                )
            )
        # Без адреса сверить адресата нельзя: проверка не должна молчать.
        assert host, f"{dotted}: не найден адрес бэкенда"
        port = _url_port(str(address)) if is_url else int(address)
        # Первая DNS-метка имени сервиса ↔ метка пода app.kubernetes.io/name
        # (``mongo-staging`` → ``mongodb``, ``open-webui`` → ``open-webui``).
        service = host.split(".")[0].split("-")[0]
        if not opened_to(port, service):
            blocked.append(
                f"{dotted}:{port} не открыт подам {service!r} "
                f"(порт открыт для {sorted(labels_for(port))})"
            )
    assert blocked == [], (
        f"включённые бэкенды профиля {profile} закрыты raw NetworkPolicy: {blocked}"
    )


def test_raw_networkpolicy_prometheus_reaches_metrics_ports() -> None:
    """Prometheus пущен на порты, где метрики реально отдаются."""
    configmap = _load_yaml(K8S_DIR / "configmap.yaml")[0]["data"]
    policies = _load_yaml(K8S_DIR / "networkpolicy.yaml")

    def prometheus_ports(component: str) -> set[Any]:
        ports: set[Any] = set()
        for policy in policies:
            labels = policy["spec"]["podSelector"].get("matchLabels") or {}
            if labels.get("app.kubernetes.io/component") != component:
                continue
            for rule in _policy_rules(policy, "ingress"):
                if "prometheus" in _rule_peer_label_values(rule):
                    ports.update(port for _, port in _rule_ports(rule))
        return ports

    assert int(configmap["APP_PORT"]) in prometheus_ports("app"), (
        "Prometheus не допущен к /metrics приложения"
    )
    assert RAW_WORKER_PROBES_PORT in prometheus_ports("workflow-worker"), (
        "Prometheus не допущен к серверу проб воркера"
    )


# ── Метрики и пробы ────────────────────────────────────────────────────


def _container_ports(container: dict[str, Any]) -> dict[str | int, int]:
    """Имя или номер порта контейнера → номер ``containerPort``."""
    resolved: dict[str | int, int] = {}
    for port in container.get("ports", []):
        resolved[port["containerPort"]] = port["containerPort"]
        if "name" in port:
            resolved[port["name"]] = port["containerPort"]
    return resolved


def _option_value(command: list[str], option: str) -> str:
    return command[command.index(option) + 1]


def _probe_server_paths() -> frozenset[str]:
    """Пути HTTP-сервера проб — ``Route("…", …)`` в ``worker_probes.py``."""
    source = (WORKER_FILE.parent / "worker_probes.py").read_text(encoding="utf-8")
    return frozenset(re.findall(r'Route\(\s*"([^"]+)"', source))


def _worker_cli_default(option: str) -> Any:
    """Дефолт опции CLI воркера — ``typer.Option(дефолт, "--option", …)``."""
    for node in ast.walk(ast.parse(WORKER_FILE.read_text(encoding="utf-8"))):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr != "Option":
            continue
        names = [
            arg.value
            for arg in node.args
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
        ]
        if option in names:
            assert isinstance(node.args[0], ast.Constant), option
            return node.args[0].value
    raise AssertionError(f"у CLI воркера нет опции {option}")


def _pod_labels(deployment: dict[str, Any]) -> dict[str, Any]:
    return deployment["spec"]["template"]["metadata"]["labels"]


def _resolve_target_port(
    service: dict[str, Any], deployment: dict[str, Any], port_name: str
) -> int:
    """Контейнерный порт, куда ведёт ``targetPort`` (имя или номер) Service."""
    port = next(item for item in service["spec"]["ports"] if item["name"] == port_name)
    target = port["targetPort"]
    if isinstance(target, int):
        return target
    for container in deployment["spec"]["template"]["spec"]["containers"]:
        for container_port in container.get("ports", []):
            if container_port.get("name") == target:
                return container_port["containerPort"]
    raise AssertionError(f"у контейнеров нет порта с именем {target!r}")


def test_metrics_services_target_listening_ports() -> None:
    """Порт ``metrics`` у Service ведёт туда, где метрики реально отдаются.

    Приложение отдаёт ``/metrics`` на порту Granian, воркер — на порту сервера
    проб. Service приложения указывал на 9090 — порт, который никто не слушал.
    """
    raw_configmap = _load_yaml(K8S_DIR / "configmap.yaml")[0]["data"]
    values = _helm_values()
    suites = (
        (
            "helm",
            _load_helm_yaml("service-app.yaml")
            + _load_helm_yaml("service-worker.yaml"),
            [
                _load_helm_yaml("deployment-app.yaml")[0],
                _load_helm_yaml("deployment-worker.yaml")[0],
            ],
            (int(values["app"]["env"]["APP_PORT"]), values["worker"]["probesPort"]),
        ),
        (
            "k8s",
            _load_yaml(K8S_DIR / "service.yaml"),
            [
                _load_yaml(K8S_DIR / "deployment-app.yaml")[0],
                _load_yaml(K8S_DIR / "deployment-worker.yaml")[0],
            ],
            (int(raw_configmap["APP_PORT"]), RAW_WORKER_PROBES_PORT),
        ),
    )
    for origin, services, deployments, expected in suites:
        assert services and deployments
        for service in services:
            if service.get("kind") != "Service":
                continue
            selector = service["spec"]["selector"]
            owners = [
                deployment
                for deployment in deployments
                if selector.items() <= _pod_labels(deployment).items()
            ]
            if not owners:
                continue  # Service sidecar'ов (clamd, otel, open-webui)
            assert len(owners) == 1, (
                f"{origin}: Service обслуживает несколько Deployment"
            )
            is_app = _pod_labels(owners[0])["app.kubernetes.io/component"] == "app"
            listening = _resolve_target_port(service, owners[0], "metrics")
            assert listening == expected[0 if is_app else 1], (
                f"{origin}: Service metrics ведёт на порт {listening}"
            )


def test_worker_probes_reach_probes_server() -> None:
    """Пробы воркера совпадают с сервером проб, и он слушает pod IP.

    Сервер проб по умолчанию слушает loopback; raw-манифесты ходили по путям
    ``/probe/ready`` и ``/probe/live``, которых на нём нет. Raw-манифесты не
    передают ``--probes-port`` и рассчитаны на дефолт CLI.
    """
    paths = _probe_server_paths()
    assert {"/readyz", "/healthz", "/metrics"} <= paths, sorted(paths)
    assert RAW_WORKER_PROBES_PORT == _worker_cli_default("--probes-port")
    manifests = (
        ("helm", _first_container(_load_helm_yaml("deployment-worker.yaml")[0])),
        ("k8s", _first_container(_load_yaml(K8S_DIR / "deployment-worker.yaml")[0])),
    )
    for origin, container in manifests:
        ports = _container_ports(container)
        probes_port = (
            _helm_values()["worker"]["probesPort"]
            if origin == "helm"
            else RAW_WORKER_PROBES_PORT
        )
        assert probes_port in ports.values(), (
            f"{origin}: у контейнера воркера нет порта {probes_port}"
        )
        for probe_name, expected_path in (
            ("readinessProbe", "/readyz"),
            ("livenessProbe", "/healthz"),
        ):
            probe = container.get(probe_name)
            assert probe, f"{origin}: у воркера нет {probe_name}"
            assert probe["httpGet"]["path"] in paths, (
                f"{origin}: {probe_name} идёт по пути, которого нет на сервере проб"
            )
            assert probe["httpGet"]["path"] == expected_path, (
                f"{origin}: {probe_name} идёт по {probe['httpGet']['path']}"
            )
            assert ports[probe["httpGet"]["port"]] == probes_port, (
                f"{origin}: {probe_name} идёт не на тот порт"
            )
        effective = _effective_command(container)
        assert _option_value(effective, "--probes-host") == "0.0.0.0", (
            f"{origin}: без --probes-host 0.0.0.0 kubelet не достучится до сервера проб"
        )
        if "--probes-port" in effective:
            assert int(_option_value(effective, "--probes-port")) == probes_port


def test_helm_servicemonitors_match_services() -> None:
    """Каждый ServiceMonitor выбирает ровно один Service и его именованный порт."""
    services = _load_helm_yaml("service-app.yaml") + _load_helm_yaml(
        "service-worker.yaml"
    )
    monitors = _load_helm_yaml("servicemonitor.yaml") + _load_helm_yaml(
        "servicemonitor-worker.yaml"
    )
    assert len(monitors) == len(services) == 2
    paths = _probe_server_paths() | {"/metrics"}
    scraped: list[str] = []
    for monitor in monitors:
        selector = monitor["spec"]["selector"]["matchLabels"]
        matched = [
            service
            for service in services
            if selector.items() <= service["metadata"]["labels"].items()
        ]
        assert len(matched) == 1, f"ServiceMonitor выбирает {len(matched)} Service"
        endpoint = monitor["spec"]["endpoints"][0]
        port_names = {port["name"] for port in matched[0]["spec"]["ports"]}
        assert endpoint["port"] in port_names
        assert endpoint.get("path", "/metrics") in paths
        scraped.append(str(matched[0]["metadata"]["name"]))
    assert sorted(scraped) == sorted(
        str(service["metadata"]["name"]) for service in services
    ), "какой-то Service остался без ServiceMonitor"


# ── PodSecurity restricted ─────────────────────────────────────────────


def _assert_restricted(workload: dict[str, Any], origin: str) -> None:
    """Все контейнеры пода удовлетворяют профилю restricted."""
    pod = workload["spec"]["template"]["spec"]
    pod_context = pod.get("securityContext") or {}
    for container in pod.get("initContainers", []) + pod["containers"]:
        context = container.get("securityContext") or {}
        where = f"{origin}/{container['name']}"
        assert context.get("allowPrivilegeEscalation") is False, (
            f"{where}: allowPrivilegeEscalation != false"
        )
        assert "ALL" in (context.get("capabilities") or {}).get("drop", []), (
            f"{where}: capabilities не сбрасывают ALL"
        )
        run_as_non_root = context.get("runAsNonRoot", pod_context.get("runAsNonRoot"))
        assert run_as_non_root is True, f"{where}: runAsNonRoot != true"
        seccomp = (
            context.get("seccompProfile") or pod_context.get("seccompProfile") or {}
        )
        assert seccomp.get("type") in {"RuntimeDefault", "Localhost"}, (
            f"{where}: seccompProfile не задан"
        )
        run_as_user = context.get("runAsUser", pod_context.get("runAsUser"))
        assert run_as_user not in (None, 0), f"{where}: runAsUser={run_as_user!r}"


def test_workload_pods_satisfy_pod_security_restricted() -> None:
    """Каждый под проходит PodSecurity restricted.

    Namespace рендерится с ``pod-security.kubernetes.io/enforce: restricted``:
    под без ``securityContext`` отклоняется admission'ом. Воркер в helm и Job
    миграций (helm и raw) таких полей не имели.
    """
    workloads = [
        (f"helm/{name}", _load_helm_yaml(name)[0])
        for name in (
            "deployment-app.yaml",
            "deployment-worker.yaml",
            "job-migration.yaml",
        )
    ]
    workloads += [
        (f"k8s/{name}", _load_yaml(K8S_DIR / name)[0])
        for name in (
            "deployment-app.yaml",
            "deployment-worker.yaml",
            "jobs/migration.yaml",
        )
    ]
    assert len(workloads) == 6
    for origin, workload in workloads:
        _assert_restricted(workload, origin)


def test_helm_namespace_enforces_pod_security_restricted() -> None:
    """Условие предыдущей проверки: namespace включает restricted."""
    namespace = _load_helm_yaml("namespace.yaml")[0]
    enforce = namespace["metadata"]["labels"]["pod-security.kubernetes.io/enforce"]
    assert enforce == "restricted"


# ── Состав рендера ─────────────────────────────────────────────────────


def test_helm_renders_each_resource_once() -> None:
    """Пара (kind, name) встречается в рендере один раз.

    ServiceAccount был объявлен дважды — в ``deployment-app.yaml`` и в
    ``serviceaccount-app.yaml``.
    """
    seen: dict[tuple[str, str], str] = {}
    for template in sorted(HELM_TEMPLATES_DIR.glob("*.yaml")):
        for doc in _load_helm_yaml(template.name):
            key = (str(doc.get("kind")), str(doc.get("metadata", {}).get("name")))
            assert key not in seen, f"{key} объявлен в {seen[key]} и {template.name}"
            seen[key] = template.name
    assert seen


def test_helm_service_account_is_created_only_when_requested() -> None:
    """``app.serviceAccount.create=false`` — чарт ServiceAccount не создаёт.

    При ``create: false`` (default) ServiceAccount всё равно рендерился:
    оператор не мог подставить свой — с аннотациями Vault или IAM-роли.
    """
    raw = (HELM_TEMPLATES_DIR / "serviceaccount-app.yaml").read_text(encoding="utf-8")
    match = _GUARD_START.match(raw)
    assert match and match["path"] == "app.serviceAccount.create"
    assert raw.rstrip().endswith("{{- end }}")

    name = _helm_values()["app"]["serviceAccount"]["name"]
    for template in (
        "deployment-app.yaml",
        "deployment-worker.yaml",
        "job-migration.yaml",
    ):
        pod = _load_helm_yaml(template)[0]["spec"]["template"]["spec"]
        assert pod["serviceAccountName"] == name, f"{template}: другой ServiceAccount"


def test_helm_image_tag_is_required() -> None:
    """Без ``image.tag`` чарт не рендерится.

    Тег по умолчанию «1.0.0» ссылался на несуществующий образ: install падал с
    ImagePullBackOff. CI (``.github/workflows/image.yml``) после скана и
    подписи выдаёт теги ``sha-<commit>``, имя ветки и ``latest``.
    """
    values = _helm_values()
    assert values["image"]["tag"] == "", "тег по умолчанию обязан быть пустым"
    assert 'required "image.tag' in (HELM_TEMPLATES_DIR / "_helpers.tpl").read_text(
        encoding="utf-8"
    )
    for name in ("deployment-app.yaml", "deployment-worker.yaml", "job-migration.yaml"):
        raw = (HELM_TEMPLATES_DIR / name).read_text(encoding="utf-8")
        assert 'include "gd-integration-tools.image"' in raw, (
            f"{name}: образ собирается в обход обязательного тега"
        )
        assert "printf" not in raw, f"{name}: образ собирается вручную"


def test_helm_example_values_match_chart_schema() -> None:
    """Ключи примеров values существуют в схеме чарта.

    ``values-sentinel.example.yaml`` задавал ``redis.*``, ``deployment.*``,
    ``podDisruptionBudget.*`` — таких ключей чарт не читает, пример ничего
    не делал.
    """
    referenced = _template_value_paths()
    examples = sorted(HELM_DIR.glob("values-*.example.yaml"))
    assert examples, "в чарте нет примеров values"
    for example in examples:
        unknown = [
            leaf
            for leaf in _value_leaves(
                yaml.safe_load(example.read_text(encoding="utf-8"))
            )
            if not _is_read(leaf, referenced)
        ]
        assert unknown == [], f"{example.name}: ключи вне схемы чарта: {unknown}"


def test_helm_sentinel_example_env_is_accepted_by_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Каждая переменная Sentinel-примера — поле ``RedisSettings``.

    Постфикс после ``REDIS_`` обязан совпадать с именем поля. Неизвестную
    переменную pydantic-settings молча игнорирует: ``extra="forbid"`` действует
    на поля модели, а не на переменные окружения, поэтому опечатка в имени
    просто ничего бы не делала.
    """
    from src.backend.core.config.services.cache import RedisSettings

    example = HELM_DIR / "values-sentinel.example.yaml"
    extra_env = yaml.safe_load(example.read_text(encoding="utf-8"))["app"]["extraEnv"]
    assert extra_env
    fields = RedisSettings.model_fields
    for key in extra_env:
        prefix, _, suffix = key.partition("_")
        assert prefix == "REDIS" and suffix.lower() in fields, (
            f"{key}: не настройка RedisSettings"
        )
    for key, value in extra_env.items():
        monkeypatch.setenv(key, str(value))
    settings = RedisSettings(_env_file=None)
    assert settings.sentinel_mode is True
    assert len(settings.sentinel_nodes) >= 3


def test_helm_sentinel_example_keeps_chart_defaults() -> None:
    """Пример не сужает политику и не спорит с HPA.

    ``egressPorts`` заменяется целиком — пример обязан включать порты чарта.
    Число реплик задаёт HPA (``hpa.app.minReplicas``): две реплики в примере
    противоречили его минимуму.
    """
    values = _helm_values()
    example = yaml.safe_load(
        (HELM_DIR / "values-sentinel.example.yaml").read_text(encoding="utf-8")
    )
    assert set(values["networkPolicy"]["egressPorts"]) <= set(
        example["networkPolicy"]["egressPorts"]
    )
    assert "replicas" not in example["app"]


def test_app_startup_probe_has_explicit_timeout() -> None:
    """У startupProbe задан ``timeoutSeconds``.

    Дефолт kubelet — 1 с: медленный первый ответ при старте считался бы
    отказом, и под перезапускался бы, не успев подняться.
    """
    for origin, app in (
        ("helm", _load_helm_yaml("deployment-app.yaml")[0]),
        ("k8s", _load_yaml(K8S_DIR / "deployment-app.yaml")[0]),
    ):
        startup = _first_container(app)["startupProbe"]
        assert (startup.get("timeoutSeconds") or 1) >= 3, (
            f"{origin}: timeoutSeconds у startupProbe не задан"
        )


def test_helm_worker_hpa_matches_autoscaling_v2_schema() -> None:
    """Селектор внешней метрики лежит в ``external.metric``.

    У ``ExternalMetricSource`` есть только ``metric`` и ``target``; ``selector``
    принадлежит идентификатору метрики. На уровне ``external`` API-сервер такое
    поле отвергает.
    """
    hpa = _load_helm_yaml("hpa-worker.yaml")[0]
    external = hpa["spec"]["metrics"][0]["external"]
    assert set(external) == {"metric", "target"}, sorted(external)
    assert external["metric"]["selector"]["matchLabels"], (
        "у внешней метрики нет селектора"
    )
    assert external["target"]["type"] == "AverageValue"


def test_helm_toggles_do_not_use_default_filter() -> None:
    """К переключателю не применяется фильтр ``default``.

    ``false | default true`` даёт ``true``: так ``serviceMonitor.enabled=false``
    не выключал ServiceMonitor.
    """
    offenders = []
    for template in sorted(HELM_TEMPLATES_DIR.glob("*.yaml")):
        for number, line in enumerate(
            template.read_text(encoding="utf-8").splitlines(), 1
        ):
            if line.strip().startswith("#"):
                continue
            if re.search(
                r"\.Values\.[A-Za-z0-9_.]*\.(enabled|create)\s*\|\s*default", line
            ):
                offenders.append(f"{template.name}:{number}")
    assert offenders == [], f"фильтр default на переключателе: {offenders}"


# ── Окружение пода и старт приложения ─────────────────────────────────

# Шаблоны с подами: приложение, воркер, Job миграций.
_WORKLOAD_TEMPLATES: tuple[str, ...] = (
    "deployment-app.yaml",
    "deployment-worker.yaml",
    "job-migration.yaml",
)

# Ключи Secret чарта. Шаблон с секретами тест не читает — список задан явно.
_CHART_SECRET_KEYS: tuple[str, ...] = (
    "ANTHROPIC_API_KEY",
    "GD_DATABASE_URL",
    "GD_REDIS_URL",
    "GD_TEMPORAL_URL",
    "OPENAI_API_KEY",
    "VAULT_TOKEN",
)

# Учётные данные, обязательные сверх ConfigMap и Secret чарта (раздел
# «Секреты» в deploy/k8s/README.md). Значения — заглушки из CI: проверяется
# достаточность и необходимость набора имён, а не значения.
_CREDENTIALS: dict[str, str] = {
    "DB_USERNAME": "ci_user",
    "DB_PASSWORD": "ci_password",
    "MONGO_USERNAME": "ci_user",
    "MONGO_PASSWORD": "ci_password",
    "DADATA_API_KEY": "0" * 32,
    "SKB_API_KEY": "0" * 32,
    "SEC_SECRET_KEY": "test_secure_secret_key_with_sufficient_length_xxxxx",
    "SEC_API_KEY": "test_secure_api_key_with_sufficient_length_xxxxxx",
    # Требуется только на prod: в профиле jupyter_hub.enabled=true.
    "JUPYTER_HUB_API_TOKEN": "stub-jupyter-token",
}
_CREDENTIALS_BY_PROFILE: dict[str, frozenset[str]] = {
    "staging": frozenset(_CREDENTIALS) - {"JUPYTER_HUB_API_TOKEN"},
    "prod": frozenset(_CREDENTIALS),
}
_START_CHECK = "import src.backend.infrastructure.workflow.worker"


def _hermetic_repo_root(repo: Path, scratch: Path) -> Path:
    """Корень репозитория без ``.env``: симлинки на все остальные записи.

    ``.env`` разработчика не должен ни закрыть недостающий ключ, ни добавить
    лишний: иначе проверка окружения чарта зависела бы от машины.
    """
    root = scratch / "repo"
    root.mkdir()
    for entry in repo.iterdir():
        if not entry.name.startswith(".env"):
            (root / entry.name).symlink_to(entry)
    return root


def _chart_environment(root: Path, profile: str, without: str = "") -> dict[str, str]:
    """Окружение пода: ConfigMap чарта, ключи Secret чарта, учётные данные."""
    values = _helm_values()
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(root),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(root),
        "GD_REPO_ROOT": str(root),
        **values["app"]["env"],
        **values["app"]["extraEnv"],
        # В поде Vault включён и доступен; в тесте его адрес не резолвится, и
        # импорт уходил бы в сетевой таймаут (lookup-self) — проверяется
        # достаточность окружения, а не связь с Vault.
        "VAULT_ENABLED": "false",
        **dict.fromkeys(_CHART_SECRET_KEYS, "stub"),
        **{key: _CREDENTIALS[key] for key in _CREDENTIALS_BY_PROFILE[profile]},
    }
    return {key: str(value) for key, value in env.items() if key != without}


def _start_in_environment(
    root: Path, env: dict[str, str], code: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


@pytest.mark.parametrize("profile", sorted(_CREDENTIALS_BY_PROFILE))
def test_worker_starts_with_chart_environment(tmp_path: Path, profile: str) -> None:
    """Окружение чарта с документированными учётными данными достаточно воркеру.

    ConfigMap задаёт адреса, но не учётные данные: ``DatabaseConnectionSettings``
    требует ``DB_USERNAME`` и ``DB_PASSWORD`` на любом профиле, и ещё часть
    настроек не имеет значений по умолчанию. Без этих ключей под падает на
    импорте с ValidationError — CrashLoopBackOff. Каждый ключ списка обязателен:
    без него импорт ломается.
    """
    root = _hermetic_repo_root(PROJECT_ROOT, tmp_path)
    env = _chart_environment(root, profile)
    env["APP_PROFILE"] = profile
    started = _start_in_environment(root, env, _START_CHECK)
    assert started.returncode == 0, f"{profile}: {started.stderr[-1200:]}"

    # Каждый прогон — процесс с полным импортом приложения (сотни МБ): больше
    # четырёх одновременно исчерпывают память машины разработчика.
    with ThreadPoolExecutor(max_workers=4) as pool:
        broken = list(
            pool.map(
                lambda key: (
                    _start_in_environment(
                        root,
                        _chart_environment(root, profile, without=key),
                        _START_CHECK,
                    ).returncode
                ),
                sorted(_CREDENTIALS_BY_PROFILE[profile]),
            )
        )
    assert all(code != 0 for code in broken), "какой-то ключ списка не обязателен"


_WORKER_LOG_CHECK = """
import asyncio, logging
from src.backend.core.logging import get_logger
from src.backend.infrastructure.workflow import worker
worker._init_logging(None)
logging.getLogger("probe.library").info("library-record")
get_logger("probe.worker").info("worker-record")
asyncio.run(worker._flush_logging())
"""


def test_worker_keeps_library_logs_in_chart_environment(tmp_path: Path) -> None:
    """Записи обычных ``logging``-логгеров (библиотеки) не теряются у воркера.

    Воркер настраивает стек приложения: и structlog-события, и записи
    ``logging.getLogger`` приходят в sink-и профиля — по одному разу в stdout
    (JSON). Раньше вторые попадали в root без обработчиков и пропадали.
    """
    root = _hermetic_repo_root(PROJECT_ROOT, tmp_path)
    env = _chart_environment(root, "prod")
    env["APP_PROFILE"] = "prod"
    done = _start_in_environment(root, env, _WORKER_LOG_CHECK)
    assert done.returncode == 0, done.stderr[-1200:]
    (library,) = [line for line in done.stdout.splitlines() if "library-record" in line]
    assert '"logger":"probe.library"' in library and '"level":"info"' in library
    assert "library-record" not in done.stderr
    # Structlog-событие — тоже один раз в stdout и ни разу в stderr.
    assert "worker-record" not in done.stderr
    assert sum("worker-record" in line for line in done.stdout.splitlines()) == 1


def test_app_starts_with_chart_environment(tmp_path: Path) -> None:
    """Фабрика приложения работает на окружении чарта (профиль из values).

    Та же проверка, что у воркера, плюс ``create_app()``: маршрутам и
    расширениям нужны настройки, которых у воркера нет.
    """
    root = _hermetic_repo_root(PROJECT_ROOT, tmp_path)
    env = _chart_environment(root, _helm_values()["app"]["env"]["APP_PROFILE"])
    started = _start_in_environment(
        root,
        env,
        "from src.backend.main import create_app; app = create_app(); print('STARTED', len(app.routes))",
    )
    assert started.returncode == 0, started.stderr[-1500:]
    assert "STARTED" in started.stdout


def test_readme_lists_required_credentials() -> None:
    """Каждый обязательный ключ назван в README — оператор узнаёт о нём до запуска."""
    readme = (K8S_DIR / "README.md").read_text(encoding="utf-8")
    missing = [key for key in _CREDENTIALS if f"`{key}`" not in readme]
    assert missing == [], f"в deploy/k8s/README.md нет ключей: {missing}"


def test_helm_pods_read_operator_secrets_after_chart_secret() -> None:
    """Поды читают секреты оператора через ``envFrom`` — после Secret чарта.

    В Secret чарта нет учётных данных БД и внешних систем; значения оператор
    кладёт в собственный Secret. Позже в ``envFrom`` — выше приоритет.
    """
    assert _helm_values()["secrets"]["extraSecrets"], (
        "без секретов оператора поды не стартуют"
    )
    for name in _WORKLOAD_TEMPLATES:
        text = (HELM_TEMPLATES_DIR / name).read_text(encoding="utf-8")
        chart_secret = text.index("name: gd-app-secrets")
        operator_secrets = text.index("range .Values.secrets.extraSecrets")
        assert chart_secret < operator_secrets, (
            f"{name}: секреты оператора идут раньше Secret чарта"
        )
        env_from = _first_container(_load_helm_yaml(name)[0])["envFrom"]
        assert [ref["secretRef"]["name"] for ref in env_from if "secretRef" in ref] == [
            "gd-app-secrets"
        ], f"{name}: другой набор Secret в envFrom"


def test_helm_pull_secrets_are_wired_into_pods() -> None:
    """``image.pullSecrets`` попадает в спецификацию каждого пода."""
    for name in _WORKLOAD_TEMPLATES:
        text = (HELM_TEMPLATES_DIR / name).read_text(encoding="utf-8")
        assert re.search(
            r"imagePullSecrets:\s*\n\s*\{\{-? *range \.Values\.image\.pullSecrets", text
        ), f"{name}: imagePullSecrets не подключён"


def test_helm_extra_env_cannot_shadow_app_env() -> None:
    """Дубль ключа ``app.extraEnv`` ↔ ``app.env`` роняет рендер, а не молчит."""
    text = (HELM_TEMPLATES_DIR / "configmap.yaml").read_text(encoding="utf-8")
    assert re.search(r"hasKey \$\.Values\.app\.env \$key", text), "нет проверки дубля"
    assert re.search(r"\{\{-? *fail ", text), "дубль не останавливает рендер"


def test_worker_startup_probe_gives_time_to_connectors() -> None:
    """Окно startupProbe воркера — не меньше окна liveness и не больше пяти минут.

    Сервер проб поднимается после bootstrap (подключение коннекторов). Без
    startupProbe медленный старт диагностирует liveness: 60 с задержки и три
    неудачи с интервалом 60 с — перезапуск через 180 с. StartupProbe даёт на
    bootstrap не меньше, а пока он не пройдён, readiness и liveness не
    опрашиваются.
    """
    for origin, container in (
        ("helm", _first_container(_load_helm_yaml("deployment-worker.yaml")[0])),
        ("k8s", _first_container(_load_yaml(K8S_DIR / "deployment-worker.yaml")[0])),
    ):
        startup = container["startupProbe"]
        assert startup["httpGet"]["path"] == "/healthz", origin
        window = startup["periodSeconds"] * startup["failureThreshold"]
        liveness = container["livenessProbe"]
        liveness_window = (
            liveness["initialDelaySeconds"]
            + liveness["periodSeconds"] * liveness["failureThreshold"]
        )
        assert liveness_window <= window <= 300, (
            f"{origin}: окно старта {window} с при liveness {liveness_window} с"
        )


def test_raw_migration_job_waits_with_app_credentials() -> None:
    """InitContainer ожидания БД читает тот же ключ, что приложение.

    Имя переменной берётся из ``DatabaseConnectionSettings``: ключ Secret с
    другим именем (``DB_USER``) приложение не читает.
    """
    from src.backend.core.config.database import DatabaseConnectionSettings

    prefix = DatabaseConnectionSettings.model_config["env_prefix"]
    # Имя переменной для поля — префикс + имя поля в верхнем регистре
    # (pydantic-settings читает переменные без учёта регистра).
    assert "username" in DatabaseConnectionSettings.model_fields
    username = f"{prefix}USERNAME"
    init = _load_yaml(K8S_DIR / "jobs" / "migration.yaml")[0]["spec"]["template"][
        "spec"
    ]["initContainers"][0]
    from_secret = {
        item["name"]: item["valueFrom"]["secretKeyRef"]["key"]
        for item in init["env"]
        if "secretKeyRef" in item.get("valueFrom", {})
    }
    assert from_secret == {username: username}


# ── Переменные окружения ───────────────────────────────────────────────

# Переменные ConfigMap, которые читают не классы настроек, а код приложения
# и библиотеки: имя → файл, где оно читается.
_NON_SETTINGS_VARIABLES: dict[str, str] = {
    "APP_PROFILE": "src/backend/core/config/profile.py",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "src/backend/infrastructure/observability/otel_auto.py",
    "OTEL_SERVICE_NAME": "src/backend/infrastructure/observability/otel_auto.py",
}


def test_configmap_variables_are_read_by_the_application() -> None:
    """Каждая переменная окружения пода читается приложением.

    Имя переменной — префикс класса настроек плюс имя поля (список собирает
    ``tools/check_env_example.py``). Переменная с чужим именем молча
    игнорируется: чарт задавал ``GRANIAN_PORT``, ``TEMPORAL_HOST`` и
    ``ROUTES_CAPABILITY_GATE_STRICT``, которых приложение не читает, а адрес
    и порт приложения (``APP_HOST``, ``APP_PORT``) не задавал вовсе.
    """
    from tools.check_env_example import collect_expected_env_vars

    expected = collect_expected_env_vars(
        PROJECT_ROOT / "src" / "backend" / "core" / "config"
    )
    for name, source in _NON_SETTINGS_VARIABLES.items():
        assert name not in expected, (
            f"{name} теперь есть в настройках — уберите из списка"
        )
        assert name in (PROJECT_ROOT / source).read_text(encoding="utf-8"), (
            f"{name}: в {source} нет чтения этой переменной"
        )
    declared = set(_NON_SETTINGS_VARIABLES)

    # Что реально попадает в ConfigMap: у чарта — рендер шаблона (values могут
    # содержать ключи для других шаблонов), у raw — файл.
    helm_env = set(_load_helm_yaml("configmap.yaml")[0]["data"])
    raw_data = _load_yaml(K8S_DIR / "configmap.yaml")[0]["data"]
    for origin, keys in (("helm", helm_env), ("k8s", set(raw_data))):
        unread = sorted(keys - expected - declared)
        assert unread == [], (
            f"{origin}: переменные, которых приложение не читает: {unread}"
        )

    # Переменные уровня pod в raw-манифестах — тот же критерий.
    for name in (
        "deployment-app.yaml",
        "deployment-worker.yaml",
        "jobs/migration.yaml",
    ):
        pod = _load_yaml(K8S_DIR / name)[0]["spec"]["template"]["spec"]
        containers = pod.get("initContainers", []) + pod["containers"]
        names = {
            item["name"]
            for container in containers
            for item in container.get("env", [])
        }
        unread = sorted(names - expected - declared)
        assert unread == [], (
            f"k8s/{name}: переменные, которых приложение не читает: {unread}"
        )


def test_app_port_is_a_real_setting() -> None:
    """Порт приложения задаёт ``APP_PORT`` — настройка, которую читает сервер.

    ``containerPort``, Service и NetworkPolicy строятся из того же значения
    values, поэтому смена порта меняет его и для сервера, и для k8s.
    """
    from src.backend.core.config.base.app_base import AppBaseSettings

    prefix = AppBaseSettings.model_config["env_prefix"]
    assert {"host", "port"} <= set(AppBaseSettings.model_fields)
    assert _helm_values()["app"]["env"]["APP_PORT"]
    raw_data = _load_yaml(K8S_DIR / "configmap.yaml")[0]["data"]
    assert {f"{prefix}PORT", f"{prefix}HOST"} <= set(raw_data)


# ── Процессы и тома подов ─────────────────────────────────────────────

_WORKER_DEPLOYMENTS: tuple[tuple[str, str], ...] = (
    ("helm", "deployment-worker.yaml"),
    ("k8s", "deployment-worker.yaml"),
)
_DOCKERFILE = PROJECT_ROOT / "ops" / "compose" / "Dockerfile"


def _image_init_process() -> list[str]:
    """Часть ENTRYPOINT образа до интерпретатора — init-процесс и его разделитель."""
    for line in _DOCKERFILE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("ENTRYPOINT"):
            continue
        entry = re.findall(r'"([^"]+)"', line)
        return entry[: entry.index("python")]
    raise AssertionError("в Dockerfile нет ENTRYPOINT")


def test_worker_runs_under_image_init_process() -> None:
    """Воркер запускается через init-процесс образа (tini), как ENTRYPOINT.

    ``command`` в K8s заменяет ENTRYPOINT целиком. Без tini воркер — PID 1 без
    reaper'а, хотя ScriptRunner и RPA порождают дочерние процессы: зомби
    копятся до перезапуска пода.
    """
    init = _image_init_process()
    assert len(init) == 2, init
    for origin, name in _WORKER_DEPLOYMENTS:
        text = (
            HELM_TEMPLATES_DIR / name if origin == "helm" else K8S_DIR / name
        ).read_text(encoding="utf-8")
        if origin == "helm":
            container = _first_container(_load_helm_yaml(name)[0])
        else:
            container = _first_container(_load_yaml(K8S_DIR / name)[0])
        assert _effective_command(container)[: len(init)] == init, (
            f"{origin}: воркер запущен без {init[0]}"
        )
        assert "ops/compose/Dockerfile" in text, (
            f"{origin}: не сказано, что init-процесс повторяет ENTRYPOINT образа"
        )


def test_helm_extra_volumes_are_wired_into_pods() -> None:
    """``app.extraVolumes``/``extraVolumeMounts`` подключаются к приложению и воркеру.

    Файлы Casbin (``policy.engine_enabled`` в prod) приходят из Secret — без
    возможности смонтировать том проверки ``authorize()`` отвечают deny.
    """
    for name in ("deployment-app.yaml", "deployment-worker.yaml"):
        text = (HELM_TEMPLATES_DIR / name).read_text(encoding="utf-8")
        assert "range .Values.app.extraVolumeMounts" in text, name
        assert "range .Values.app.extraVolumes" in text, name
