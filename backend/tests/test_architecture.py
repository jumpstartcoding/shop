"""The module borders, kept by a test instead of by memory. See docs/ARCHITECTURE.md."""

import ast
from pathlib import Path

import pytest

MODULES = Path(__file__).resolve().parent.parent / "app" / "modules"
NAMES = sorted(p.name for p in MODULES.iterdir() if (p / "__init__.py").exists())

# What each module may use, always through its public.py.
ALLOWED = {
    "identity": set(),
    "store": {"identity"},
    "notifications": {"store", "identity"},
    "staff": {"identity", "notifications"},
    "inventory": {"identity"},
    "catalog": {"identity", "inventory"},
    "payments": set(),
    "shipping": set(),
    "orders": {
        "identity", "store", "notifications", "inventory", "catalog", "payments", "shipping",
    },
    "web": {"catalog", "store"},
    # Reports answer questions about the whole database, so they may read any table.
    "reporting": {"identity", "store", "inventory", "catalog", "orders", "payments", "shipping"},
}  # fmt: skip
OUTSIDE_WORLD = ("fastapi", "sqlalchemy", "boto3", "stripe", "app.db", "app.config")


def imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found |= {f"{node.module}.{a.name}" for a in node.names}
    return found


def test_every_module_has_a_rule():
    assert set(NAMES) == set(ALLOWED)


@pytest.mark.parametrize("module", NAMES)
def test_modules_use_only_each_others_public_side(module):
    for path in (MODULES / module).glob("*.py"):
        for name in imports(path):
            parts = name.split(".")
            if parts[:2] != ["app", "modules"] or len(parts) < 4 or parts[2] == module:
                continue
            other, door = parts[2], parts[3]
            assert other in ALLOWED[module], f"{path.name}: {module} must not depend on {other}"
            doors = {"public", "models"} if module == "reporting" else {"public"}
            assert door in doors, f"{module}/{path.name} reaches into {other}.{door}"


def test_no_cycles():
    def visit(m, trail):
        assert m not in trail, " -> ".join([*trail, m])
        for other in ALLOWED[m]:
            visit(other, [*trail, m])

    for m in ALLOWED:
        visit(m, [])


def test_core_knows_nothing_about_modules():
    for path in (MODULES.parent / "core").glob("*.py"):
        assert not any(n.startswith("app.modules") for n in imports(path)), path.name


@pytest.mark.parametrize("module", [m for m in NAMES if (MODULES / m / "domain.py").exists()])
def test_rules_are_free_of_frameworks(module):
    used = imports(MODULES / module / "domain.py")
    assert not [n for n in used if n.startswith(OUTSIDE_WORLD)]
