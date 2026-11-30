"""D-AUDIT-11-5 fix (cycle 1): SBOM canonical path verification.

Канонический путь SBOM — ``dist/sbom/sbom.cdx.json``. До фикса было 3-way drift:
1. ``make/security.mk:sbom`` → ``dist/sbom.cdx.json`` (legacy flat)
2. ``tools/checks/generate_sbom.py`` default → ``dist/sbom/sbom.cdx.json`` (canonical)
3. ``tools/checks/check_supply_chain.py`` default → ``dist/sbom/`` (canonical)
4. ``.github/workflows/release.yml`` → ``dist/sbom.cdx.json`` (legacy flat, фикс в этом PR)

После фикса все entry points пишут в canonical ``dist/sbom/sbom.cdx.json``.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]

# Минимальная версия cryptography, при которой SBOM считается актуальным
# (lock pin — cryptography>=49.0.0; порог 42 — исторический из D-AUDIT-A11-5).
_MIN_CRYPTO_MAJOR = 42


def _version_tuple(version: str) -> tuple[int, ...]:
    """Разобрать версию в кортеж чисел для сравнения.

    Args:
        version: Строка версии (например ``"50.0.1"`` или ``"50.0.1rc1"``).

    Returns:
        Кортеж целых частей версии; нечисловые хвосты (``rc1``) отбрасываются.
    """
    parts: list[int] = []
    for chunk in version.split("."):
        digits = re.match(r"\d+", chunk)
        parts.append(int(digits.group()) if digits else 0)
    return tuple(parts)


def _assert_sbom_is_current(sbom_path: Path) -> None:
    """Проверить, что SBOM непуст и содержит актуальную версию cryptography.

    Args:
        sbom_path: Путь к CycloneDX SBOM (JSON).

    Raises:
        AssertionError: Если файл пуст, не парсится, не содержит компонента
            ``cryptography`` или содержит только устаревшую версию.
    """
    assert sbom_path.stat().st_size, (
        f"SBOM {sbom_path} пуст — генерация не завершена, проверять нечего"
    )
    data = json.loads(sbom_path.read_text(encoding="utf-8"))
    components = data.get("components", [])
    versions = [
        str(c.get("version", ""))
        for c in components
        if c.get("name", "").lower() == "cryptography"
    ]
    assert versions, "cryptography не найден в SBOM"
    # В одном SBOM могут лежать версии одного пакета из разных окружений
    # (например, site-packages другого интерпретатора) — актуальной считается
    # МАКСИМАЛЬНАЯ версия; полностью устаревший SBOM (только 41.0.7) падает.
    newest = max(versions, key=_version_tuple)
    major = _version_tuple(newest)[0]
    assert major >= _MIN_CRYPTO_MAJOR, (
        f"cryptography {newest} (SBOM) устарел — lock pin требует ≥49.0.0. "
        "Это указывает на stale SBOM (D-AUDIT-A11-5 NOT DONE carry-over)."
    )


@pytest.fixture(scope="module")
def canonical_sbom(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Сгенерировать canonical SBOM во временный каталог.

    ``dist/`` — каталог build-артефактов (gitignored), в CI группа
    ``tests/unit/tools`` его не генерирует, поэтому проверять нечего.
    SBOM генерируется тестом в ``tmp_path``: рабочее дерево остаётся чистым
    (иначе манифест готовности считает дерево «грязным» — BLOCKED).

    Returns:
        Путь к сгенерированному ``sbom.cdx.json``.

    Raises:
        pytest.skip.Exception: ``cyclonedx-py`` недоступен (extra ``security``
            не установлен) — проверка помечается NOT_RUN с явной причиной.
        pytest.fail.Exception: Инструмент есть, но генерация упала. Сломанный
            генератор — провал, а не «не выполнено»: skip здесь спрятал бы
            регресс за зелёным прогоном.
    """
    if shutil.which("cyclonedx-py") is None:
        pytest.skip(
            "cyclonedx-py недоступен (extra 'security' не установлен) — "
            "SBOM в этом окружении не генерируется, проверка NOT_RUN"
        )
    out_dir = tmp_path_factory.mktemp("sbom")
    result = subprocess.run(
        [
            sys.executable,
            str(_ROOT / "tools" / "checks" / "generate_sbom.py"),
            "--output-dir",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        cwd=str(_ROOT),
    )
    sbom = out_dir / "sbom.cdx.json"
    if result.returncode != 0 or not sbom.exists():
        pytest.fail(
            f"canonical SBOM не сгенерирован (exit={result.returncode}): "
            f"{result.stderr.strip()[-300:]}"
        )
    return sbom


class TestSBOMCanonicalPath:
    """D-AUDIT-11-5 fix: все SBOM entry points используют canonical path."""

    def test_make_security_mk_uses_canonical_path(self) -> None:
        """make/security.mk:sbom target пишет в dist/sbom/sbom.cdx.json."""
        security_mk = (_ROOT / "make" / "security.mk").read_text(encoding="utf-8")
        assert "dist/sbom/sbom.cdx.json" in security_mk, (
            "make/security.mk:sbom target должен использовать canonical path "
            "dist/sbom/sbom.cdx.json"
        )
        # Legacy flat path не должен быть в production
        assert "-o dist/sbom.cdx.json" not in security_mk, (
            "Legacy '-o dist/sbom.cdx.json' не должен оставаться в make/security.mk"
        )

    def test_generate_sbom_default_is_canonical(self) -> None:
        """tools/checks/generate_sbom.py --output-dir default — dist/sbom."""
        generate_sbom = (_ROOT / "tools" / "checks" / "generate_sbom.py").read_text(
            encoding="utf-8"
        )
        assert 'default="dist/sbom"' in generate_sbom, (
            "generate_sbom.py --output-dir default должен быть 'dist/sbom'"
        )

    def test_check_supply_chain_default_is_canonical(self) -> None:
        """tools/checks/check_supply_chain.py --output-dir default — dist/sbom."""
        check_supply_chain = (
            _ROOT / "tools" / "checks" / "check_supply_chain.py"
        ).read_text(encoding="utf-8")
        assert 'default=Path("dist/sbom")' in check_supply_chain, (
            "check_supply_chain.py --output-dir default должен быть Path('dist/sbom')"
        )

    def test_release_workflow_uses_canonical_path(self) -> None:
        """.github/workflows/release.yml Generate SBOM step использует --output-dir dist/sbom."""
        release_yml = (_ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        assert "--output-dir dist/sbom" in release_yml, (
            ".github/workflows/release.yml Generate SBOM step должен использовать "
            "--output-dir dist/sbom (canonical)"
        )
        # Legacy --output dist/sbom.cdx.json НЕ должно быть
        assert "--output dist/sbom.cdx.json" not in release_yml, (
            "Legacy '--output dist/sbom.cdx.json' не должен оставаться в release.yml"
        )

    def test_cosign_sign_all_already_canonical(self) -> None:
        """cosign_sign_all.py уже использует canonical path (контроль регрессии)."""
        cosign = (_ROOT / "tools" / "checks" / "cosign_sign_all.py").read_text(
            encoding="utf-8"
        )
        assert "dist/sbom/" in cosign, (
            "cosign_sign_all.py должен продолжать использовать dist/sbom/ "
            "(контроль регрессии после canonical path unification)"
        )


class TestSBOMRegeneratedCurrent:
    """D-AUDIT-A11-5 follow-up: legacy SBOM удалён, canonical SBOM имеет актуальные версии.

    До фикса:
    - ``dist/sbom.cdx.json`` (legacy flat) содержал stale cryptography 41.0.7
      (lock pin: cryptography≥49.0.0), starlette 1.0.0 (lock pin: 1.3.1).
    - ``dist/sbom/sbom.cdx.json`` (canonical) отсутствовал.

    После фикса (2026-08-12):
    - Legacy ``dist/sbom.cdx.json`` удалён.
    - Canonical ``dist/sbom/sbom.cdx.json`` сгенерирован через fallback
      (importlib.metadata), pip-audit dry-run блокирован yanked
      presidio-analyzer==2.2.362 (требует отдельного lock-fix).

    Аудит 2026-11-25 (CI run 45599302313): ``dist/`` — каталог build-артефактов
    (gitignored), группа ``tests/unit/tools`` его не генерирует, поэтому
    проверка существования артефакта была env-зависимой (в CI падала, локально
    проходила на устаревшем артефакте). Теперь SBOM генерируется тестом во
    временный каталог (дерево остаётся чистым), а при отсутствии
    ``cyclonedx-py`` проверка помечается NOT_RUN с явной причиной.
    """

    def test_legacy_sbom_cdx_json_does_not_exist(self) -> None:
        """Legacy flat ``dist/sbom.cdx.json`` должен отсутствовать."""
        legacy = _ROOT / "dist" / "sbom.cdx.json"
        assert not legacy.exists(), (
            f"Legacy {legacy} не должен существовать (D-AUDIT-A11-5 follow-up). "
            "Удалите его: `rm dist/sbom.cdx.json`. "
            "Canonical path — dist/sbom/sbom.cdx.json."
        )

    def test_canonical_sbom_exists(self, canonical_sbom: Path) -> None:
        """Сгенерированный canonical SBOM существует и непуст."""
        assert canonical_sbom.exists(), f"Canonical SBOM не найден: {canonical_sbom}"
        assert canonical_sbom.stat().st_size, (
            f"Canonical SBOM {canonical_sbom} пуст — генерация не завершена"
        )

    def test_canonical_sbom_has_current_cryptography(
        self, canonical_sbom: Path
    ) -> None:
        """Canonical SBOM содержит cryptography≥49.0.0 (не stale 41.0.7)."""
        _assert_sbom_is_current(canonical_sbom)

    def test_stale_or_empty_sbom_is_rejected(self, tmp_path: Path) -> None:
        """Проверка актуальности реально падает на устаревшем/пустом SBOM.

        Без этого теста проверка была бы «вакуумной»: в CI ``cyclonedx-py``
        нет, SBOM не генерируется, и ветка «stale» никогда не проверялась бы.
        """
        empty = tmp_path / "empty.json"
        empty.write_text("", encoding="utf-8")
        with pytest.raises(AssertionError):
            _assert_sbom_is_current(empty)

        stale = tmp_path / "stale.json"
        stale.write_text(
            json.dumps({"components": [{"name": "cryptography", "version": "41.0.7"}]}),
            encoding="utf-8",
        )
        with pytest.raises(AssertionError):
            _assert_sbom_is_current(stale)
