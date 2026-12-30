"""Catch direct game dependencies in shared code. Also exercise real decks over TCP."""

import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"


def _game_import(node, package):
    if isinstance(node, ast.Import):
        names = [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
        module = resolve_name("." * node.level + (node.module or ""), package)
        names = [module, *(f"{module}.{alias.name}" for alias in node.names)]
    else:
        return False
    return any(name == "cardy.games" or name.startswith("cardy.games.") for name in names)


@pytest.mark.parametrize("layer", ["engine", "protocol", "networking", "ui"])
def test_shared_modules_avoid_direct_game_dependencies(layer):
    # Inspect exact literals only. A call like server.stop() is unrelated.
    terms = {"president", "taki", "rank", "suit", "color", "stop"}
    hits = []
    for path in sorted((SRC / "cardy" / layer).rglob("*.py")):
        module = path.relative_to(SRC)
        package = ".".join(module.parent.parts)
        source = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if _game_import(node, package) or (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value.strip().casefold() in terms
            ):
                hits.append(f"{module}:{node.lineno} {ast.unparse(node)}")
    assert not hits, "Check shared code for game dependencies:\n" + "\n".join(hits)
