"""Enforces the core/plugin boundary (R-02, R-13) mechanically, so it holds even
if an agent or a human ignores the written rules."""

import ast
import re
import sys
from pathlib import Path

import pytest

import app.core
import app.plugins

CORE_DIR = Path(app.core.__file__).parent
PLUGINS_DIR = Path(app.plugins.__file__).parent
APP_DIR = CORE_DIR.parent
ALLOWED_THIRD_PARTY = {"pydantic"}

# Generic layers below the API. None may import a plugin or the web layer; each
# may import only the internal layers listed.
GENERIC_LAYERS = {
    "core": {"app.core"},
    "persistence": {"app.persistence", "app.core"},
    "services": {"app.services", "app.persistence", "app.core"},
}

# Application vocabulary that must not appear in core identifiers.
FORBIDDEN_TOKENS = {
    "question", "questions", "answer", "answers", "chunk", "chunks", "retrieval",
    "retrieved", "retriever", "rag", "chat", "chatbot", "conversation", "conversations",
    "turn", "turns", "prediction", "predictions", "predict", "label", "labels",
    "probability", "probabilities", "classifier", "fairness", "refusal",
}


def _python_files(directory: Path) -> list[Path]:
    return sorted(p for p in directory.rglob("*.py") if "__pycache__" not in p.parts)


def _imports(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            # a relative import inside the core stays inside the core
            found.append((node.lineno, "app.core" if node.level else node.module or ""))
    return found


def _core_import_allowed(module: str) -> bool:
    top = module.split(".")[0]
    return (top in sys.stdlib_module_names or top in ALLOWED_THIRD_PARTY
            or module == "app.core" or module.startswith("app.core."))


def test_core_imports_only_stdlib_pydantic_and_core():
    violations = [
        f"{path.relative_to(CORE_DIR.parent.parent)}:{line} imports {module}"
        for path in _python_files(CORE_DIR)
        for line, module in _imports(path)
        if not _core_import_allowed(module)
    ]
    assert not violations, "core must stay application-agnostic:\n" + "\n".join(violations)


@pytest.mark.parametrize("layer", ["persistence", "services"])
def test_generic_layers_import_only_lower_layers(layer):
    allowed = GENERIC_LAYERS[layer]
    violations = []
    for path in _python_files(APP_DIR / layer):
        for line, module in _imports(path):
            if not module.startswith("app."):
                continue  # third-party and stdlib are reviewed via pyproject dependencies
            if not any(module == a or module.startswith(a + ".") for a in allowed):
                violations.append(f"{layer}/{path.name}:{line} imports {module}")
    assert not violations, f"{layer} reaches outside its layer:\n" + "\n".join(violations)


def _identifier_tokens(name: str) -> set[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return {t.lower() for t in spaced.split("_") if t}


def _identifiers(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.lineno, node.name
        elif isinstance(node, ast.Name):
            yield node.lineno, node.id
        elif isinstance(node, ast.Attribute):
            yield node.lineno, node.attr
        elif isinstance(node, ast.arg):
            yield node.lineno, node.arg


@pytest.mark.parametrize("layer", sorted(GENERIC_LAYERS))
def test_generic_layers_use_no_application_vocabulary(layer):
    violations = []
    for path in _python_files(APP_DIR / layer):
        tree = ast.parse(path.read_text(), filename=str(path))
        for line, name in _identifiers(tree):
            hits = _identifier_tokens(name) & FORBIDDEN_TOKENS
            if hits:
                violations.append(f"{path.name}:{line} '{name}' ({', '.join(sorted(hits))})")
    assert not violations, f"application vocabulary in {layer}:\n" + "\n".join(violations)


def test_plugins_do_not_import_each_other():
    packages = sorted(p.name for p in PLUGINS_DIR.iterdir()
                      if p.is_dir() and (p / "__init__.py").exists())
    violations = []
    for package in packages:
        for path in _python_files(PLUGINS_DIR / package):
            for line, module in _imports(path):
                parts = module.split(".")
                if parts[:2] == ["app", "plugins"] and len(parts) > 2 and parts[2] != package:
                    violations.append(f"{package}/{path.name}:{line} imports {module}")
    assert not violations, "plugins must not depend on each other:\n" + "\n".join(violations)


def test_evaluator_never_imports_the_applications_it_evaluates():
    """Demo targets are reached over HTTP like any third-party service, never imported."""
    violations = [
        f"{path.relative_to(APP_DIR)}:{line} imports {module}"
        for path in _python_files(APP_DIR)
        for line, module in _imports(path)
        if module.split(".")[0] in {"rag_demo", "assistant_demo", "credit_demo", "applications"}
    ]
    assert not violations, "evaluator imports an application under test:\n" + "\n".join(violations)


def test_boundary_check_catches_a_violation():
    """Guard against the boundary test silently passing on everything."""
    assert not _core_import_allowed("app.plugins.rag")
    assert not _core_import_allowed("fastapi")
    assert not _core_import_allowed("sqlalchemy.orm")
    assert _core_import_allowed("app.core.contracts")
    assert _identifier_tokens("retrievedChunks") & FORBIDDEN_TOKENS
    assert not _identifier_tokens("average_score") & FORBIDDEN_TOKENS  # "rag" inside "average"
