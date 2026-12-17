"""Запуск в кластере: манифесты против контрактов запуска приложения.

Каждая проверка закрывает дефект, из-за которого отгружаемая конфигурация
работала не так, как объявлена:

* ConfigMap задаёт профиль приложения — без него приложение стартует на
  ``dev`` (``core/config/profile.py``);
* воркер запускается с подкомандой ``run`` — без неё CLI выходит с кодом 2;
* ключи-переключатели ``values.yaml`` работают — мёртвый ключ создаёт
  иллюзию, что ресурс можно выключить.

Шаблоны Helm разбираются офлайн (без Helm CLI): Go-template директивы
вырезаются регулярным выражением, поэтому проверяются статическая структура
и литеральные порты, а не результат рендера.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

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


def _strip_helm_template(text: str) -> str:
    """Удаляет ``{{ ... }}`` — остаток парсится как обычный YAML."""
    return re.sub(r"\{\{[^}]*\}\}", "", text)


def _load_yaml(path: Path) -> list[Any]:
    """Мультидокументная загрузка обычного YAML."""
    return [doc for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")) if doc]


def _load_helm_yaml(name: str) -> list[dict[str, Any]]:
    """Шаблон чарта после вырезания Go-template директив."""
    path = HELM_TEMPLATES_DIR / name
    stripped = _strip_helm_template(path.read_text(encoding="utf-8"))
    return [doc for doc in yaml.safe_load_all(stripped) if doc]


def _helm_values() -> dict[str, Any]:
    return yaml.safe_load(HELM_VALUES_FILE.read_text(encoding="utf-8"))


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
TOGGLED_TEMPLATES: dict[str, str] = {
    "ingress.enabled": "ingress.yaml",
    "networkPolicy.enabled": "networkpolicy.yaml",
    "pdb.enabled": "pdb.yaml",
    "hpa.app.enabled": "hpa-app.yaml",
    "hpa.worker.enabled": "hpa-worker.yaml",
    "migration.enabled": "job-migration.yaml",
}

_GUARD_START = re.compile(
    r"(?:\s*#[^\n]*\n)*\s*\{\{-?\s*if\s+\.Values\.(?P<path>[A-Za-z0-9_.]+)"
)


def _toggle_paths(node: Any, prefix: str = "") -> Iterator[str]:
    """Пути ``a.b.enabled`` / ``a.b.create`` с булевым значением."""
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            yield from _toggle_paths(value, path)
        elif key in {"enabled", "create"} and isinstance(value, bool):
            yield path


def _template_value_paths() -> set[str]:
    """Все ``.Values.a.b`` из шаблонов чарта."""
    found: set[str] = set()
    for template in sorted(HELM_TEMPLATES_DIR.glob("*.yaml")):
        found.update(
            re.findall(
                r"\.Values\.([A-Za-z_][A-Za-z0-9_.]*)",
                template.read_text(encoding="utf-8"),
            )
        )
    return found


def test_helm_toggle_keys_are_honored_or_declared() -> None:
    """Каждый ``*.enabled``/``*.create`` в values читается шаблоном."""
    referenced = _template_value_paths()
    unhonored = set(_toggle_paths(_helm_values())) - referenced
    # namespace.create не используется: honoring ``false`` заставил бы Helm 3 при
    # upgrade удалить Namespace, исчезнувший из релиза, — вместе со всеми
    # ресурсами в нём (PostgreSQL, Redis, Temporal в том же namespace).
    assert unhonored == {"namespace.create", "app.serviceAccount.create"}, (
        f"мёртвые переключатели в values: {sorted(unhonored)}"
    )


def test_helm_toggles_guard_whole_template() -> None:
    """Переключатель оберегает ресурс целиком, а не часть шаблона."""
    for path, name in TOGGLED_TEMPLATES.items():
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
