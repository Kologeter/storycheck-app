"""Architecture guard: keep the `app/` import graph acyclic by enforcing that
leaf packages never import domain packages.

This test is intentionally tolerant of the in-progress refactor: it scans whatever
files currently exist under `app/` (statically, via AST — no imports executed), so it
passes trivially while the tree is empty and automatically tightens as each migration
slice (see docs/REFACTOR-PLAN.md) lands new modules.
"""

import ast
import pathlib

BACKEND = pathlib.Path(__file__).resolve().parent.parent
APP = BACKEND / "app"

# Domain packages a leaf module must never import (would create cycles: db_com is a
# universal leaf that everyone imports; if core/bot/providers reach back into the
# domain, the DAG breaks).
DOMAIN_PREFIXES = (
    "app.db",
    "app.repositories",
    "app.services",
    "app.providers",
    "app.payments",
    "app.api",
    "app.tasks",
    "app.bot.handlers",
    "app.bot.dispatcher",
)


def _imported_modules(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mods.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods.add(node.module)
    return mods


def _py_files(*rel_paths: str) -> list[pathlib.Path]:
    files: list[pathlib.Path] = []
    for rel in rel_paths:
        target = APP / rel
        if target.is_dir():
            files += [p for p in target.glob("*.py") if p.name != "__init__.py"]
        elif target.is_file():
            files.append(target)
    return files


def _offenders(files, forbidden, allowed_extra=()):
    bad = []
    for f in files:
        for mod in _imported_modules(f):
            if any(mod == a or mod.startswith(a + ".") for a in allowed_extra):
                continue
            if any(mod == p or mod.startswith(p + ".") for p in forbidden):
                bad.append((str(f.relative_to(BACKEND)), mod))
    return bad


def test_core_and_bot_instance_are_leaves():
    """app/core/* and app/bot/instance.py may import only app.core.* (no domain)."""
    files = _py_files("core", "bot/instance.py")
    offenders = _offenders(files, DOMAIN_PREFIXES, allowed_extra=("app.core",))
    assert not offenders, f"leaf modules import domain packages: {offenders}"


def test_provider_internals_do_not_reach_into_domain():
    """app/providers/_internal/* may import each other + app.core.* but no domain pkg."""
    files = _py_files("providers/_internal")
    offenders = _offenders(
        files,
        DOMAIN_PREFIXES,
        allowed_extra=("app.core", "app.providers._internal"),
    )
    assert not offenders, f"provider internals import domain packages: {offenders}"
