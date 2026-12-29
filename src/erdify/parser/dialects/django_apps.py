"""Django app labels, read statically: the prefix of a default table name.

Django names a model's table ``<app_label>_<model name, lower-cased>`` unless
``Meta.db_table`` says otherwise. The app label is resolved in Django's order,
from what the source shows:

1. ``Meta.app_label`` on the model (read by the dialect).
2. The ``AppConfig`` in the app's ``apps.py``, chosen like
   ``AppConfig.create``: configs with ``default = False`` are dropped, then the
   only one left, else the one with ``default = True``. Its ``label``, else the
   last component of its ``name``; attributes are looked up through config
   classes defined in the same file, and the last assignment wins.
3. The name of the app package.

The app package is found by walking up the Python package chain (directories
with an ``__init__.py``) from the model file: the nearest directory with an
``apps.py``; else the parent of the nearest ``models`` package
(``shop/models/billing/invoice.py`` -> ``shop``); else the directory of the
file. The walk never leaves the package chain, so an unrelated ``models``
directory above the project can't be picked up.

A ``Meta.app_label``, also one inherited from an abstract base's ``Meta``
(#279), takes precedence; the dialect reads it before asking this module.

An ``AppConfig`` chosen explicitly in ``INSTALLED_APPS`` (``"shop.apps.Custom"``)
is not known to erdify; the app's default config is used instead.
"""

import ast
from pathlib import Path
from typing import Dict, List

from ..inheritance import ClassIndex

_MISSING = object()


def app_package(model_file: Path) -> Path:
    """The app package a model file belongs to (see the module docstring).

    The path is resolved first, so the result doesn't depend on how the input
    path was written (``.``, ``..``).
    """
    chain = _package_chain(model_file.resolve().parent)
    for directory in chain:
        if (directory / "apps.py").is_file():
            return directory
    for directory in chain:
        if directory.name == "models":
            return directory.parent
    return chain[0]


def _package_chain(start: Path) -> List[Path]:
    """``start`` and those of its ancestors that are Python packages.

    The walk stops below the first ancestor without an ``__init__.py``, so a
    directory outside the package (an unrelated ``apps.py`` or ``models``
    directory above the project) is never considered.
    """
    chain = [start]
    directory = start.parent
    while (directory / "__init__.py").is_file() and directory.parent != directory:
        chain.append(directory)
        directory = directory.parent
    return chain


def app_label(package: Path) -> str:
    """The app label of the Django app in ``package``."""
    configs = ClassIndex(_app_configs(package / "apps.py"))
    config = _default_config(configs)
    if config is not None:
        label = _attr(config, "label", configs)
        if isinstance(label, str) and label:
            return label
        name = _attr(config, "name", configs)
        if isinstance(name, str) and name:
            return name.rpartition(".")[2]
    return package.name


def _app_configs(apps_file: Path) -> Dict[str, ast.ClassDef]:
    """The ``AppConfig`` subclasses defined in ``apps_file``, by name.

    Subclasses of another config in the same file count too.
    """
    try:
        tree = ast.parse(apps_file.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError, RecursionError):
        # ValueError: a null byte on Python 3.11 (3.12+ raises SyntaxError);
        # UnicodeDecodeError is a ValueError too.
        return {}
    # Resolve bases at the class definition: a later import can rebind an alias.
    config_names = {"AppConfig"}
    configs: Dict[str, ast.ClassDef] = {}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                name = alias.asname or alias.name.partition(".")[0]
                config_names.discard(name)
                if not isinstance(node, ast.ImportFrom) or alias.name != "AppConfig":
                    continue
                # Custom bases can keep the name AppConfig. Only follow aliases
                # when the import is known to come from Django.
                if name == "AppConfig" or (
                    not node.level and node.module in ("django.apps", "django.apps.config")
                ):
                    config_names.add(name)
        elif isinstance(node, ast.ClassDef):
            is_config = any(
                (isinstance(base, ast.Name) and base.id in config_names)
                or (isinstance(base, ast.Attribute) and base.attr == "AppConfig")
                for base in node.bases
            )
            if is_config:
                configs[node.name] = node
                config_names.add(node.name)
            else:
                configs.pop(node.name, None)
                config_names.discard(node.name)
    return configs


def _default_config(configs: ClassIndex) -> ast.ClassDef | None:
    """The config Django picks as the app's default, if it can be told from source."""
    candidates = [c for c in configs.all.values() if _attr(c, "default", configs) is not False]
    if len(candidates) == 1:
        return candidates[0]
    marked = [c for c in candidates if _attr(c, "default", configs) is True]
    return marked[0] if len(marked) == 1 else None


def _attr(node: ast.ClassDef, attr: str, configs: ClassIndex) -> object | None:
    """Use the first binding in Python's MRO, even if its value is unknown."""
    for name in configs.mro(node.name) or [node.name]:
        value = _own_attr(configs.all[name], attr)
        if value is not _MISSING:
            return value
    return None


def _own_attr(node: ast.ClassDef, attr: str) -> object | None:
    """The last value assigned to ``attr`` in the class body; ``None`` if not literal."""
    value: object = _MISSING
    for statement in node.body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            targets = [statement.target]
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == attr for t in targets):
            assigned = statement.value
            value = assigned.value if isinstance(assigned, ast.Constant) else None
    return value
