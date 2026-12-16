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
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Any

from .config import (
    EntityInfo,
    FieldInfo,
    is_structural_link_table,
    normalize_key_uniqueness,
)
from .pyproject import ConfigError

#: The manifest schema version erdify is tested with.
SUPPORTED_VERSION = "v12"
_SCHEMA = re.compile(r"/dbt/manifest/(v\d+)\.json$")
_TABLE_TYPES = frozenset({"model", "seed", "snapshot", "source"})
_RELATIONSHIPS = frozenset({("dbt", "relationships"), ("dbt_utils", "relationships_where")})
_METHODS = frozenset({"tag", "path", "package"})
_IDENTIFIER = re.compile(r"[^\W\d]\w*")
#: dbt's graph operator, intersection and wildcard: not supported in a selector.
_OPERATOR = re.compile(r"\+\d*$|[,*]")
_UNRESOLVED = "its target can't be resolved"
_QUOTES = {'"': '"', "`": "`", "[": "]"}
_TARGET = re.compile(
    r"""\s*(?:\{\{\s*)?(?P<kind>ref|source)\s*\(\s*
    (?P<q1>['"])(?P<first>[^'"]+)(?P=q1)\s*
    (?:,\s*(?P<q2>['"])(?P<second>[^'"]+)(?P=q2)\s*)?
    (?:,\s*(?:v|version)\s*=\s*(?P<q3>['"]?)(?P<version>[\w.-]+)(?P=q3)\s*)?
    \)\s*(?:\}\}\s*)?""",
    re.VERBOSE,
)


class DbtManifestError(ValueError):
    """The file is not a dbt manifest erdify can read."""


@dataclass(frozen=True)
class Target:
    """What ``ref()`` / ``source()`` names; ``package`` is the source's name for a source."""

    kind: str
    package: str | None
    name: str
    version: str | None


class DbtParser:
    """Turn a dbt manifest into entities.

    Args:
        manifest: Path to ``manifest.json``.
        exclude_patterns: Case-sensitive globs of entity or table names to
            leave out.
        select: Draw only the tables one of these selectors matches:
            ``tag:<tag>``, ``path:<folder or file>`` or ``package:<name>``.

    Raises:
        ConfigError: A selector has another form.
    """

    def __init__(
        self,
        manifest: Path,
        *,
        exclude_patterns: Sequence[str] | None = None,
        select: Sequence[str] | None = None,
    ) -> None:
        validate_selectors(select or ())
        self.manifest = manifest
        self.exclude_patterns = list(exclude_patterns or ())
        self.select = list(select or ())
        self._parse_errors: list[tuple[Path, str]] = []
        self._adapter: str | None = None
        #: The tables that can be drawn, by dbt ``unique_id``.
        self._nodes: dict[str, dict[str, Any]] = {}
        self._entities: dict[str, EntityInfo] = {}
        self._tests: list[dict[str, Any]] = []
        #: Every node and source, by ``unique_id``.
        self._all: dict[str, dict[str, Any]] = {}
        #: Warnings, with the ``unique_id`` of each table they may be about.
        self._notes: list[tuple[list[str], str]] = []

    def parse(self) -> dict[str, EntityInfo]:
        """The project's tables, keyed by name.

        Raises:
            DbtManifestError: The file is not a dbt manifest.
        """
        self._parse_errors = []
        self._notes = []
        data = self._read_manifest()
        found = self._read_catalog()
        catalog = found or {}
        sources = data.get("sources") or {}
        self._all = {**data["nodes"], **sources}
        self._nodes = {uid: node for uid, node in self._all.items() if self._is_table(node)}
        names = self._names()
        self._entities = {
            uid: EntityInfo(
                name=names[uid],
                table_name=node.get("alias") or node.get("identifier") or node["name"],
                fields=self._columns(node, catalog.get(uid, [])),
                source="dbt",
                schema=node.get("schema"),
                group=_group(node),
            )
            for uid, node in self._nodes.items()
        }
        self._tests = [
            node
            for _, node in sorted(data["nodes"].items())
            if node.get("resource_type") == "test" and node.get("test_metadata")
        ]
        self._read_keys()
        self._read_relationships()
        for uid, entity in self._entities.items():
            normalize_key_uniqueness(entity.fields)
            # Without the catalog, columns nobody described may be missing: a
            # fact table with two described keys would look like a link table.
            entity.is_link_table = uid in catalog and is_structural_link_table(entity.fields)
        # Only now: keys and relationships come from the whole project.
        self._entities = {uid: e for uid, e in self._entities.items() if self._is_wanted(uid)}
        # A source whose only relationship can't be drawn goes too, but is warned about.
        wanted = set(self._entities)
        self._drop_unconnected_sources()
        if found is not None:
            self._warn_not_in_catalog(catalog)
        for tables, note in self._notes:
            # A table left out on purpose needs no warning; an ephemeral one has no entity.
            if not tables or any(uid in wanted or uid not in self._nodes for uid in tables):
                print(f"Warning: {note}", file=sys.stderr)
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
        sources = data.get("sources") or {}
        if not isinstance(sources, dict):
            raise error("unreadable sources")
        for uid, node in {**data["nodes"], **sources}.items():
            keys = ["name", "package_name", "resource_type"]
            if uid in sources:
                keys.append("source_name")
            if not isinstance(node, dict) or not all(isinstance(node.get(k), str) for k in keys):
                raise error(f"unreadable node {uid}")
        if version[1] != SUPPORTED_VERSION:
            print(
                f"Warning: {self.manifest} has manifest schema {version[1]}; erdify is tested "
                f"with {SUPPORTED_VERSION}, so tables or relationships may be missing.",
                file=sys.stderr,
            )
        self._adapter = metadata.get("adapter_type")
        return data

    def _read_catalog(self) -> dict[str, list[dict[str, Any]]] | None:
        """The columns of each table by ``unique_id``, in table order; None without a catalog."""
        path = self.manifest.with_name("catalog.json")
        if not path.is_file():
            print(
                f"No catalog.json next to {self.manifest}: only columns described in the "
                "project's YAML are drawn (`dbt docs generate` writes the catalog; with dbt 2, "
                "add `--write-catalog`).",
                file=sys.stderr,
            )
            return None
        try:
            data = _load(path)
            tables = {**data["nodes"], **data.get("sources", {})}
            columns = {uid: _catalog_columns(table) for uid, table in tables.items()}
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            reason = str(e) if isinstance(e, (OSError, ValueError)) else "not a dbt catalog"
            print(f"Error parsing {path}: {reason}", file=sys.stderr)
            self._parse_errors.append((path, reason))
            return None
        print(f"Columns and types from {path}", file=sys.stderr)
        return columns

    @staticmethod
    def _is_table(node: dict[str, Any]) -> bool:
        """Whether dbt builds a table or view for the node; an ephemeral model has none."""
        return (
            node.get("resource_type") in _TABLE_TYPES
            and (node.get("config") or {}).get("materialized") != "ephemeral"
        )

    def _names(self) -> dict[str, str]:
        """Entity name by ``unique_id``: the dbt name, which unlike database and
        schema is the same for every developer; ``package.name`` if several share it."""
        names = {}
        for uid, node in self._nodes.items():
            version = node.get("version")
            source = f"{node['source_name']}." if node["resource_type"] == "source" else ""
            names[uid] = source + node["name"] + (f".v{version}" if version is not None else "")
        count = Counter(names.values())
        for uid, name in names.items():
            if count[name] > 1:
                names[uid] = f"{self._nodes[uid]['package_name']}.{name}"
        count = Counter(names.values())
        return {uid: uid if count[name] > 1 else name for uid, name in names.items()}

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
        end = _QUOTES.get(column[:1])
        # A quote inside: an expression between two quoted names ("a" || "b").
        quoted = end is not None and len(column) > 2 and column.find(end, 1) == len(column) - 1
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
            if uid not in self._entities:
                continue
            metadata = test["test_metadata"]
            kind = (metadata.get("namespace") or "dbt", metadata["name"])
            kwargs = metadata.get("kwargs", {})
            combination = kwargs.get("combination_of_columns") or []
            # A test shows that its columns exist, whatever else it says.
            for column in [test.get("column_name") or kwargs.get("column_name"), *combination]:
                self._field(uid, column or "")
            # A filtered test says nothing about the other rows.
            if (test.get("config") or {}).get("where"):
                continue
            if kind == ("dbt_utils", "unique_combination_of_columns"):
                combinations.setdefault(uid, []).append(combination)
            elif kind in (("dbt", "unique"), ("dbt", "not_null")):
                self._mark(uid, kind[1], [test.get("column_name") or kwargs.get("column_name")])
        for uid, entity in self._entities.items():
            for constraint, columns in self._constraints(uid):
                for column in columns:
                    self._field(uid, column)
                if constraint["type"] in ("unique", "not_null", "primary_key"):
                    self._mark(uid, constraint["type"], columns)
            combined = self._combined(uid, combinations.get(uid, []))
            if any(f.is_primary_key for f in entity.fields):
                continue
            tested = [[f.name] for f in entity.fields if f.is_unique and not f.is_nullable]
            candidates = tested or combined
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
        fields = [self._field(uid, c) for c in columns if c]
        if kind == "unique" and len(columns) != 1:
            return  # unique together: not a property of one column
        for field in fields:
            if field is None:
                continue
            if kind == "unique":
                field.is_unique = True
            else:
                field.is_nullable = False
                field.is_primary_key = field.is_primary_key or kind == "primary_key"

    def _read_relationships(self) -> None:
        """Set the foreign keys from constraints, then from relationship tests."""
        # Sorted: it adds columns nobody described, in an order the file must not decide.
        for uid in sorted(self._entities):
            for constraint, columns in self._constraints(uid):
                if constraint["type"] == "foreign_key":
                    target = self._constraint_target(uid, constraint)
                    self._relate(uid, columns, target, constraint.get("to_columns") or [])
        for test in self._tests:
            metadata = test["test_metadata"]
            if (metadata.get("namespace") or "dbt", metadata["name"]) not in _RELATIONSHIPS:
                continue
            kwargs = metadata.get("kwargs", {})
            tables = test.get("depends_on", {}).get("nodes", [])
            target = self._resolve(kwargs.get("to"), tables, test.get("package_name"))
            column = test.get("column_name") or kwargs.get("column_name")
            child = self._child(test, target)
            if child is None:
                tables = [uid for uid in tables if uid != target]
                labels = " or ".join(self._label(uid) for uid in tables) or "unknown table"
                what = f"relationship of ({labels}).{column or '?'}"
                reason = "dbt doesn't say which of them has it" if target else _UNRESOLVED
                self._notes.append((tables, f"{what} is not drawn: {reason}"))
            else:
                self._relate(child, [column], target, [kwargs.get("field")])

    def _constraint_target(self, uid: str, constraint: dict[str, Any]) -> str | None:
        """dbt 1.9+ replaces ``ref()`` by the table's full name when it compiles."""
        to = constraint.get("to")
        for other, node in self._all.items():
            if to and node.get("relation_name") == to:
                return other
        return self._resolve(to, self._all, self._nodes[uid].get("package_name"))

    def _resolve(self, text: str | None, among: Iterable[str], package: str | None) -> str | None:
        """The table ``ref(...)`` / ``source(...)`` names, one of ``package`` first."""
        target = _parse_target(text or "")
        if target is None:
            return None
        found = [uid for uid in among if uid in self._all and _names(target, self._all[uid])]
        own = [uid for uid in found if self._all[uid].get("package_name") == package]
        found = own or found
        return found[0] if len(found) == 1 else None

    def _label(self, uid: str) -> str:
        """The table's name in a warning; an ephemeral model has no entity."""
        entity = self._entities.get(uid)
        return entity.name if entity else str(self._all.get(uid, {}).get("name", uid))

    def _relate(
        self,
        uid: str,
        columns: Sequence[str | None],
        target: str | None,
        to_columns: Sequence[str | None],
    ) -> None:
        """Make ``columns`` of one table reference ``to_columns`` of another, or note why not."""
        child = self._entities.get(uid)
        label = self._label(uid)
        what = f"relationship of {label}.{', '.join(c or '?' for c in columns)}"

        def skip(reason: str) -> None:
            self._notes.append(([uid], f"{what} is not drawn: {reason}"))

        # Before any skip: the columns exist even if the relationship can't be drawn.
        fields = [self._field(uid, c or "") for c in columns] if child else []
        keys = (
            [self._field(target, c or "") for c in to_columns] if target in self._entities else []
        )
        if uid not in self._all:
            return skip(f"{label} is not in the manifest")
        if target is None:
            return skip(_UNRESOLVED)
        if child is None or target not in self._entities:
            model = label if child is None else self._label(target)
            return skip(f"{model} is ephemeral, so there is no such table")
        if not columns or len(columns) != len(to_columns):
            return skip("its columns don't match those of the target")
        pairs = list(zip(fields, keys))
        if any(field is None or key is None for field, key in pairs):
            return skip("it uses an expression instead of a column")
        parent = self._entities[target]
        table = f"{parent.schema}.{parent.table_name}" if parent.schema else parent.table_name
        for field, key in pairs:
            assert field is not None and key is not None
            reference = (parent.name, f"{table}.{key.name}")
            if not field.is_foreign_key:
                field.is_foreign_key = True
                field.foreign_entity, field.foreign_table = reference
            elif reference != (field.foreign_entity, field.foreign_table):
                first = f"{field.foreign_entity}.{(field.foreign_table or '').rpartition('.')[2]}"
                skip(f"the column already references {first}, not also {parent.name}.{key.name}")

    def _is_wanted(self, uid: str) -> bool:
        """Whether ``select`` and ``exclude_patterns`` keep the table."""
        entity = self._entities[uid]
        if any(
            fnmatchcase(entity.name, p) or fnmatchcase(entity.table_name, p)
            for p in self.exclude_patterns
        ):
            return False
        return not self.select or any(_selects(s, self._nodes[uid]) for s in self.select)

    def _warn_not_in_catalog(self, catalog: Iterable[str]) -> None:
        """Name the drawn tables whose columns may be incomplete despite the catalog."""
        missing = sorted(e.name for uid, e in self._entities.items() if uid not in catalog)
        if missing:
            more = f" and {len(missing) - 10} more" if len(missing) > 10 else ""
            print(
                f"Warning: not in catalog.json: {', '.join(missing[:10])}{more}; only columns "
                "described in the project's YAML are drawn (build the table, then run "
                "`dbt docs generate`; with dbt 2, add `--write-catalog`).",
                file=sys.stderr,
            )

    def _drop_unconnected_sources(self) -> None:
        """Keep a source only if a relationship joins it with a drawn table."""
        drawn = {e.name for e in self._entities.values()}
        connected: set[str | None] = set()
        for entity in self._entities.values():
            targets = {f.foreign_entity for f in entity.fields if f.is_foreign_key} & drawn
            if targets:
                connected |= {entity.name, *targets}
        self._entities = {
            uid: entity
            for uid, entity in self._entities.items()
            if self._nodes[uid]["resource_type"] != "source" or entity.name in connected
        }


def _group(node: dict[str, Any]) -> str | None:
    """The top folder of the node's file below its resource folder, or the source's name."""
    if node["resource_type"] == "source":
        return node.get("source_name")
    # "marts/finance/x.sql": dbt writes the path from models/ (seeds/, snapshots/) on.
    folder, slash, _ = (node.get("path") or "").replace("\\", "/").partition("/")
    # dbt 1.9 to 1.11 write "snaps.yml/x.sql" for a snapshot defined in snaps.yml.
    file = (node.get("original_file_path") or "").replace("\\", "/").rpartition("/")[2]
    return folder if slash and folder != file else None


def validate_selectors(selectors: Sequence[str]) -> None:
    """Raise :class:`ConfigError` for a selector that isn't ``method:value``."""
    for selector in selectors:
        method, _, value = selector.partition(":")
        if method not in _METHODS or not value or _OPERATOR.search(value):
            raise ConfigError(
                f"unknown dbt selector {selector!r}: use tag:<tag>, path:<folder or file> "
                "or package:<name>"
            )


def _selects(selector: str, node: dict[str, Any]) -> bool:
    method, _, value = selector.partition(":")
    if method == "tag":
        return value in (node.get("tags") or [])
    if method == "package":
        return bool(node.get("package_name") == value)
    path = PurePosixPath((node.get("original_file_path") or "").replace("\\", "/"))
    folder = PurePosixPath(value.replace("\\", "/"))
    return path == folder or folder in path.parents


def _parse_target(text: str) -> Target | None:
    """Read ``ref('x')``, ``ref('package', 'x', v=1)`` or ``source('a', 'b')``."""
    match = _TARGET.fullmatch(text)
    if match is None:
        return None
    first, second = match["first"], match["second"]
    if match["kind"] == "source":
        return Target("source", first, second, None) if second and not match["version"] else None
    return Target("ref", first if second else None, second or first, match["version"])


def _names(target: Target, node: dict[str, Any]) -> bool:
    """Whether ``target`` names this node."""
    kind = node.get("resource_type")
    if target.kind == "source":
        named = (node.get("source_name"), node.get("name"))
        return kind == "source" and named == (target.package, target.name)
    if kind not in _TABLE_TYPES or kind == "source" or node.get("name") != target.name:
        return False
    if target.package and node.get("package_name") != target.package:
        return False
    version = node.get("version")
    if target.version is None:  # the latest version, if the model has any
        return version is None or str(version) == str(node.get("latest_version"))
    return version is not None and str(version) == target.version


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _catalog_columns(table: dict[str, Any]) -> list[dict[str, Any]]:
    """A catalog entry's columns in order; dbt writes them by name or as a list."""
    columns = table["columns"]
    items = list(columns.values()) if isinstance(columns, dict) else list(columns)
    if not all(isinstance(c["name"], str) for c in items):
        raise TypeError("a column without a name")
    return sorted(items, key=lambda c: c.get("index") or 0)


def _match(name: str, names: Any) -> str | None:
    """``name`` among ``names``: exactly, else ignoring case."""
    if name in names:
        return name
    return next((n for n in names if n.lower() == name.lower()), None)


def _new_field(name: str, type_str: str | None) -> FieldInfo:
    return FieldInfo(name, (type_str or "").lower(), is_nullable=True)
