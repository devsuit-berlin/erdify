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
from pathlib import Path
from typing import Any

from .config import EntityInfo, FieldInfo

#: The manifest schema version erdify is tested with.
SUPPORTED_VERSION = "v12"
_SCHEMA = re.compile(r"/dbt/manifest/(v\d+)\.json$")
_TABLE_TYPES = frozenset({"model", "seed", "snapshot"})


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
                _field(
                    name or self._display(column["name"], real),
                    column.get("type") or described_type,
                )
            )
        fields += [_field(name, c.get("data_type")) for name, c in described.items()]
        return fields

    def _display(self, name: str, real: set[str]) -> str:
        """Snowflake stores an unquoted name in upper case: show it as it is written."""
        lower = name.lower()
        return (
            lower if self._adapter == "snowflake" and name.isupper() and lower not in real else name
        )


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


def _field(name: str, type_str: str | None) -> FieldInfo:
    return FieldInfo(name, (type_str or "unknown").lower(), is_nullable=True)
