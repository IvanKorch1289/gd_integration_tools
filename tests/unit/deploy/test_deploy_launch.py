"""Запуск в кластере: манифесты против контрактов запуска приложения.

Каждая проверка закрывает дефект, из-за которого отгружаемая конфигурация
работала не так, как объявлена.

Шаблоны Helm разбираются офлайн (без Helm CLI): Go-template директивы
вырезаются регулярным выражением, поэтому проверяются статическая структура
и литеральные порты, а не результат рендера.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

pytestmark = pytest.mark.unit

PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]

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
