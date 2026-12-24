"""Гейт: вызовы ``RouteBuilder`` в документации соответствуют сигнатурам.

Python-блоки страниц с примерами разбираются AST: каждый вызов метода
существует, именованные аргументы входят в сигнатуру, позиционных не больше,
чем она принимает, обязательные заданы. Импорты разрешаются, YAML-блок
туториала загружается штатным загрузчиком.

Ограничение: цепочка вызовов в python-блоке должна начинаться именем из
``_ROOTS`` (``RouteBuilder``, ``route``, ``builder``, ``route_registry``).
Вызов вида ``os.path.join(...)`` в примере уронит тест — новое имя-корень
добавляется в ``_ROOTS`` вместе с классом.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import re
from collections.abc import Iterator
from pathlib import Path

from src.backend.dsl.builder import RouteBuilder
from src.backend.dsl.builders.policy_mixin import PolicyChain
from src.backend.dsl.registry import route_registry
from src.backend.dsl.yaml_loader.loaders import load_pipeline_from_yaml

_DOCS = Path(__file__).resolve().parents[3] / "docs"
_TUTORIAL = _DOCS / "tutorials" / "14_routebuilder_python_api.md"
#: Страницы, чьи python-блоки показывают вызовы ``RouteBuilder``.
_PAGES = (_TUTORIAL, _DOCS / "dsl" / "index.md")
#: Страницы, для которых достаточно, что импорты в python-блоках разрешаются.
_IMPORT_PAGES = (*_PAGES, _DOCS / "middleware" / "MIDDLEWARE.md")
_BLOCK_RE = re.compile(r"^```(\w+)\n(.*?)^```", re.MULTILINE | re.DOTALL)

#: Имена, с которых может начинаться цепочка вызовов в примерах.
_ROOTS: dict[str, type] = {
    "RouteBuilder": RouteBuilder,
    "route": RouteBuilder,
    "builder": RouteBuilder,
    "route_registry": type(route_registry),
}


def _blocks(page: Path) -> list[tuple[str, str]]:
    match = _BLOCK_RE.findall(page.read_text(encoding="utf-8"))
    assert match, f"в {page} нет блоков кода"
    return match


def _python_trees(pages: tuple[Path, ...]) -> Iterator[tuple[str, ast.AST]]:
    """AST python-блоков страниц и отметка, где блок находится."""
    for page in pages:
        for number, (lang, code) in enumerate(_blocks(page), start=1):
            if lang == "python":
                yield f"{page.name}, блок {number}", ast.parse(code)


def _chain_root(call: ast.Call) -> tuple[str, list[str]]:
    """Корень цепочки и имена звеньев от корня к вызываемому."""
    attributes: list[str] = []
    node: ast.expr = call.func
    while isinstance(node, ast.Attribute) or isinstance(node, ast.Call):
        if isinstance(node, ast.Attribute):
            attributes.append(node.attr)
            node = node.value
        else:
            node = node.func
    assert isinstance(node, ast.Name), "цепочка вызовов должна начинаться именем"
    return node.id, attributes[::-1]


def _parameters(owner: type, name: str) -> list[inspect.Parameter]:
    """Параметры метода без ``self``/``cls``."""
    function = getattr(owner, name)
    parameters = list(inspect.signature(function).parameters.values())
    if inspect.isfunction(function) and parameters[0].name in ("self", "cls"):
        return parameters[1:]
    return parameters


def test_python_blocks_match_builder_signatures() -> None:
    """Каждый вызов в python-блоках проходит по сигнатуре реального метода."""
    checked = 0
    for where, tree in _python_trees(_PAGES):
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(
                node.func, ast.Attribute
            ):
                continue
            checked += 1
            root_name, chain = _chain_root(node)
            assert root_name in _ROOTS, (
                f"{where}: неизвестное начало цепочки {root_name!r}"
            )
            # Любой вызов в цепочке возвращает builder; исключение — свойство
            # ``policy``, открывающее цепочку политик.
            owner = _ROOTS[root_name]
            for attribute in chain[:-1]:
                assert hasattr(owner, attribute), (
                    f"{where}: у {owner.__name__} нет {attribute}"
                )
                owner = PolicyChain if attribute == "policy" else RouteBuilder
            where = f"{where}: {root_name}.{'.'.join(chain)}"
            name = chain[-1]
            parameters = _parameters(owner, name)
            by_name = {parameter.name: parameter for parameter in parameters}
            positional = [
                parameter
                for parameter in parameters
                if parameter.kind
                in (
                    inspect.Parameter.POSITIONAL_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                )
            ]
            keywords = [keyword.arg for keyword in node.keywords]
            assert None not in keywords, f"{where}: **kwargs в примере"
            assert not any(isinstance(arg, ast.Starred) for arg in node.args), (
                f"{where}: *args в примере"
            )
            if not any(
                parameter.kind == inspect.Parameter.VAR_POSITIONAL
                for parameter in parameters
            ):
                assert len(node.args) <= len(positional), (
                    f"{where}: принимает не более {len(positional)} позиционных, "
                    f"в примере {len(node.args)}"
                )
            for keyword in keywords:
                assert keyword in by_name or any(
                    parameter.kind == inspect.Parameter.VAR_KEYWORD
                    for parameter in parameters
                ), f"{where}: нет аргумента {keyword}"
            supplied = {parameter.name for parameter in positional[: len(node.args)]}
            missing = [
                parameter.name
                for parameter in parameters
                if parameter.default is inspect.Parameter.empty
                and parameter.kind
                in (
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    inspect.Parameter.KEYWORD_ONLY,
                )
                and parameter.name not in supplied
                and parameter.name not in keywords
            ]
            assert not missing, f"{where}: не заданы обязательные аргументы {missing}"
    assert checked >= 60, f"проверено слишком мало вызовов: {checked}"


def test_python_blocks_imports_resolve() -> None:
    """Каждый ``from module import name`` в python-блоках разрешается."""
    for where, tree in _python_trees(_IMPORT_PAGES):
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                module = importlib.import_module(node.module)
                for alias in node.names:
                    assert hasattr(module, alias.name), (
                        f"{where}: в {node.module} нет {alias.name}"
                    )


def test_yaml_block_loads() -> None:
    """YAML-блок туториала строится в Pipeline штатным загрузчиком."""
    yaml_blocks = [code for lang, code in _blocks(_TUTORIAL) if lang == "yaml"]
    assert len(yaml_blocks) == 1, "в туториале должен быть один YAML-блок"
    pipeline = load_pipeline_from_yaml(yaml_blocks[0])
    assert pipeline.route_id == "credit_check_v2"
    assert [type(processor).__name__ for processor in pipeline.processors] == [
        "GetSettingProcessor",
        "ExposeProxyProcessor",
        "ForwardToProcessor",
        "CallFunctionProcessor",
        "EntityCreateProcessor",
        "ResponseValidatorProcessor",
        "DispatchActionProcessor",
        "InvokeWorkflowProcessor",
        "RespondProcessor",
    ]
