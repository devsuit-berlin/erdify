"""Read a dbt project's tables from its ``target/manifest.json`` (#356).

dbt writes the manifest without a warehouse connection (``dbt parse``). It has
the project's models, and their keys and relationships as tests and
constraints, but only the columns the project's YAML describes. ``catalog.json``
(``dbt docs generate``), read when it is in the same folder, has every column
with its type.
"""

import json
import re
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from .config import EntityInfo, FieldInfo, normalize_key_uniqueness

#: The manifest schema version erdify is tested with.
SUPPORTED_VERSION = "v12"
_SCHEMA = re.compile(r"/dbt/manifest/(v\d+)\.json$")
_TABLE_TYPES = frozenset({"model", "seed", "snapshot"})
_IDENTIFIER = re.compile(r"[^\W\d]\w*")
_QUOTES = {'"': '"', "`": "`", "[": "]"}


class DbtManifestError(ValueError):
    """The file is not a dbt manifest erdify can read."""


class DbtParser:
    """Turn a dbt manifest into entities.

    Args:
        manifest: Path to ``manifest.json``.
    """

    def __init__(self, manifest: Path) -> None:
        self.manifest = manifest
        self._parse_errors: list[tuple[Path, str]] = []
        self._adapter: str | None = None
        #: The tables that can be drawn, by dbt ``unique_id``.
        self._nodes: dict[str, dict[str, Any]] = {}
        self._entities: dict[str, EntityInfo] = {}
        self._tests: list[dict[str, Any]] = []

    def parse(self) -> dict[str, EntityInfo]:
        """The project's tables, keyed by name.

        Raises:
            DbtManifestError: The file is not a dbt manifest.
        """
        self._parse_errors = []
        data = self._read_manifest()
        catalog = self._read_catalog()
        self._nodes = {uid: node for uid, node in data["nodes"].items() if self._is_table(node)}
        names = self._names()
        self._entities = {
            uid: EntityInfo(
                name=names[uid],
                table_name=node.get("alias") or node["name"],
                fields=self._columns(node, catalog.get(uid, [])),
                source="dbt",
                schema=node.get("schema"),
            )
            for uid, node in self._nodes.items()
        }
        self._tests = [
            node
            for _, node in sorted(data["nodes"].items())
            if node.get("resource_type") == "test" and node.get("test_metadata")
        ]
        self._read_keys()
        for entity in self._entities.values():
            normalize_key_uniqueness(entity.fields)
        # By name: the order of the nodes in the file may vary between runs.
        return {e.name: e for e in sorted(self._entities.values(), key=lambda e: e.name)}

    def _read_manifest(self) -> dict[str, Any]:
        def error(reason: str) -> DbtManifestError:
            return DbtManifestError(
                f"{self.manifest} is not a dbt manifest ({reason}); expected the "
                "target/manifest.json that `dbt parse` writes"
            )

        try:
            data = _load(self.manifest)
        except ValueError as e:
            raise error(f"not valid JSON: {e}") from e
        metadata = data.get("metadata") if isinstance(data, dict) else None
        if not isinstance(data, dict) or not isinstance(metadata, dict):
            raise error("no metadata")
        schema = metadata.get("dbt_schema_version")
        version = _SCHEMA.search(schema) if isinstance(schema, str) else None
        if version is None:
            raise error("no dbt manifest schema version")
        if not isinstance(data.get("nodes"), dict):
            raise error("no nodes")
        if version[1] != SUPPORTED_VERSION:
            print(
                f"Warning: {self.manifest} has manifest schema {version[1]}; erdify is tested "
                f"with {SUPPORTED_VERSION}, so tables or relationships may be missing.",
                file=sys.stderr,
            )
        self._adapter = metadata.get("adapter_type")
        return data

    def _read_catalog(self) -> dict[str, list[dict[str, Any]]]:
        """The columns of each table by ``unique_id``, in table order; empty without a catalog."""
        path = self.manifest.with_name("catalog.json")
        if not path.is_file():
            print(
                f"No catalog.json next to {self.manifest}: only columns described in the "
                "project's YAML are drawn (`dbt docs generate` writes the catalog).",
                file=sys.stderr,
            )
            return {}
        try:
            data = _load(path)
            tables = {**data["nodes"], **data.get("sources", {})}
            columns = {uid: _catalog_columns(table) for uid, table in tables.items()}
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            reason = str(e) if isinstance(e, ValueError) else "not a dbt catalog"
            print(f"Error parsing {path}: {reason}", file=sys.stderr)
            self._parse_errors.append((path, reason))
            return {}
        print(f"Columns and types from {path}", file=sys.stderr)
        return columns

    @staticmethod
    def _is_table(node: dict[str, Any]) -> bool:
        """Whether dbt builds a table or view for the node; an ephemeral model has none."""
        return (
            node.get("resource_type") in _TABLE_TYPES
            and node.get("config", {}).get("materialized") != "ephemeral"
        )

    def _names(self) -> dict[str, str]:
        """Entity name by ``unique_id``: the dbt name, which unlike database and
        schema is the same for every developer; ``package.name`` if several share it."""
        names = {}
        for uid, node in self._nodes.items():
            version = node.get("version")
            names[uid] = node["name"] + (f".v{version}" if version is not None else "")
        count = Counter(names.values())
        return {
            uid: f"{self._nodes[uid]['package_name']}.{name}" if count[name] > 1 else name
            for uid, name in names.items()
        }

    def _columns(self, node: dict[str, Any], catalog: list[dict[str, Any]]) -> list[FieldInfo]:
        """The catalog's columns, then those only the YAML describes."""
        described = {c["name"]: c for c in (node.get("columns") or {}).values()}
        real = {c["name"] for c in catalog}
        fields = []
        for column in catalog:
            name = _match(column["name"], described)
            if name is not None and name != column["name"] and name in real:
                name = None  # the catalog has a column of exactly that name
            described_type = described.pop(name).get("data_type") if name is not None else None
            fields.append(
                _new_field(
                    name or self._display(column["name"], real),
                    column.get("type") or described_type,
                )
            )
        fields += [_new_field(name, c.get("data_type")) for name, c in described.items()]
        return fields

    def _display(self, name: str, real: set[str]) -> str:
        """Snowflake stores an unquoted name in upper case: show it as it is written."""
        lower = name.lower()
        return (
            lower if self._adapter == "snowflake" and name.isupper() and lower not in real else name
        )

    def _child(self, test: dict[str, Any], target: str | None = None) -> str | None:
        """The table a test is on. dbt names it, except for a source: then it is the
        table the test depends on besides the relationship's ``target``."""
        if test.get("attached_node"):
            return str(test["attached_node"])
        tables = test.get("depends_on", {}).get("nodes", [])
        others = [uid for uid in tables if uid != target] or tables
        return others[0] if len(others) == 1 else None

    def _field(self, uid: str, column: str) -> FieldInfo | None:
        """The column a test or constraint names, added if the table doesn't list it;
        None for an expression."""
        fields = self._entities[uid].fields
        quoted = len(column) > 2 and _QUOTES.get(column[0]) == column[-1]
        bare = column[1:-1] if quoted else column
        name = _match(bare, [f.name for f in fields])
        if name is not None:
            return next(f for f in fields if f.name == name)
        if not quoted and not _IDENTIFIER.fullmatch(bare):
            return None
        fields.append(_new_field(bare, None))
        return fields[-1]

    def _constraints(self, uid: str) -> Iterator[tuple[dict[str, Any], list[str]]]:
        """Each constraint of a table with its columns, the table's own first."""
        node = self._nodes[uid]
        for constraint in node.get("constraints") or []:
            yield constraint, constraint.get("columns") or []
        for column in (node.get("columns") or {}).values():
            for constraint in column.get("constraints") or []:
                yield constraint, [column["name"]]

    def _read_keys(self) -> None:
        """Mark primary keys, unique and required columns.

        The primary key is the declared one, else the only column tested as
        ``unique`` and ``not_null``, else the only tested combination. Several
        candidates of a kind end the search: which one is meant is not stated.
        """
        combinations: dict[str, list[list[str]]] = {}
        for test in self._tests:
            uid = self._child(test)
            # A filtered test says nothing about the other rows.
            if uid not in self._entities or test.get("config", {}).get("where"):
                continue
            metadata = test["test_metadata"]
            kind = (metadata.get("namespace") or "dbt", metadata["name"])
            kwargs = metadata.get("kwargs", {})
            if kind == ("dbt_utils", "unique_combination_of_columns"):
                combinations.setdefault(uid, []).append(kwargs.get("combination_of_columns") or [])
            elif kind in (("dbt", "unique"), ("dbt", "not_null")):
                self._mark(uid, kind[1], [test.get("column_name") or kwargs.get("column_name")])
        for uid, entity in self._entities.items():
            for constraint, columns in self._constraints(uid):
                if constraint["type"] in ("unique", "not_null", "primary_key"):
                    self._mark(uid, constraint["type"], columns)
            if any(f.is_primary_key for f in entity.fields):
                continue
            tested = [[f.name] for f in entity.fields if f.is_unique and not f.is_nullable]
            candidates = tested or self._combined(uid, combinations.get(uid, []))
            if len(candidates) == 1:
                self._mark(uid, "primary_key", candidates[0])

    def _combined(self, uid: str, combinations: list[list[str]]) -> list[list[str]]:
        """The different column combinations, without those that use an expression."""
        found: dict[frozenset[str], list[str]] = {}
        for columns in combinations:
            fields = [self._field(uid, c) for c in columns]
            names = [f.name for f in fields if f is not None]
            if names and len(names) == len(columns):
                found.setdefault(frozenset(names), names)
        return list(found.values())

    def _mark(self, uid: str, kind: str, columns: Sequence[str | None]) -> None:
        """Apply a ``unique``, ``not_null`` or ``primary_key`` rule to its columns."""
        if kind == "unique" and len(columns) != 1:
            return  # unique together: not a property of one column
        for field in [self._field(uid, c) for c in columns if c]:
            if field is None:
                continue
            if kind == "unique":
                field.is_unique = True
            else:
                field.is_nullable = False
                field.is_primary_key = field.is_primary_key or kind == "primary_key"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _catalog_columns(table: dict[str, Any]) -> list[dict[str, Any]]:
    """A catalog entry's columns in order; dbt writes them by name or as a list."""
    columns = table["columns"]
    items = list(columns.values()) if isinstance(columns, dict) else list(columns)
    return sorted(items, key=lambda c: c.get("index") or 0)


def _match(name: str, names: Any) -> str | None:
    """``name`` among ``names``: exactly, else ignoring case."""
    if name in names:
        return name
    return next((n for n in names if n.lower() == name.lower()), None)


def _new_field(name: str, type_str: str | None) -> FieldInfo:
    return FieldInfo(name, (type_str or "unknown").lower(), is_nullable=True)
