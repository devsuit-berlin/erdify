"""Generate the dbt manifests and catalogs in ``tests/fixtures/dbt/`` (#356).

Builds ``tests/fixtures/dbt/project`` in a temporary folder with each dbt
version, on a local DuckDB file, and keeps the parts erdify reads:

- ``<version>/parse/manifest.json``: after ``dbt parse``
- ``<version>/docs/{manifest,catalog}.json``: after ``dbt docs generate``

``snowflake/docs/`` is the same project built once by hand in a Snowflake trial
account with dbt 1.11 and saved with ``save()``; this script doesn't touch it.

dbt is not a dependency of erdify: uv installs it for this script only
(needs network access, also for the dbt_utils package).

Run: ``uv run python scripts/gen_dbt_fixtures.py``
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "dbt"
#: What uv installs for each version; dbt 2 has its DuckDB adapter built in.
VERSIONS = {
    "1.8": ("dbt-core~=1.8.0", "dbt-duckdb"),
    "1.11": ("dbt-core~=1.11.0", "dbt-duckdb"),
    "2.1": ("dbt==2.1.0b1", "duckdb"),  # a pre-release: move to 2.1.0 once it is out
}

#: Top-level keys kept of each file; a manifest also holds all of dbt's macros.
KEEP = {
    "manifest.json": ("metadata", "nodes", "sources", "disabled"),
    "catalog.json": ("metadata", "nodes", "sources", "errors"),
}
METADATA = ("dbt_schema_version", "dbt_version", "adapter_type", "project_name")
#: Dropped anywhere: local paths, ids and timestamps, and code erdify doesn't read.
DROP = {
    *("root_path", "build_path", "compiled_path", "checksum", "created_at"),
    *("raw_code", "compiled_code", "compiled", "extra_ctes", "extra_ctes_injected"),
    *("unrendered_config", "stats", "docs", "invocation_id", "user_id"),
}

RAW_TABLES = """
import duckdb
db = duckdb.connect("shop.duckdb")
db.execute("create table customers (id integer, raw_name varchar)")
db.execute("create table orders (id integer, customer_id integer, parent_id integer)")
"""


def clean(value: Any) -> Any:
    """``value`` without the ``DROP`` keys, at any depth."""
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if k not in DROP}
    return [clean(v) for v in value] if isinstance(value, list) else value


def save(source: Path, target: Path) -> None:
    """Write the kept part of a dbt artifact to the fixtures."""
    data = json.loads(source.read_text(encoding="utf-8"))
    kept = {key: clean(data[key]) for key in KEEP[source.name]}
    kept["metadata"] = {k: data["metadata"][k] for k in METADATA if k in data["metadata"]}
    target.mkdir(parents=True, exist_ok=True)
    for key in ("nodes", "sources"):  # the order of nodes varies; that of columns matters
        kept[key] = dict(sorted(kept[key].items()))
    text = json.dumps(kept, indent=1) + "\n"
    (target / source.name).write_text(text, encoding="utf-8")


def generate(version: str, project: Path) -> None:
    """Build ``project`` (a scratch copy) with one dbt version."""
    env = {
        **os.environ,
        "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
        "DBT_PROFILES_DIR": str(project / "profiles"),
    }
    packages = [arg for name in VERSIONS[version] for arg in ("--with", name)]
    if version == "2.1":
        packages += ["--prerelease", "allow"]
    uv = ("uv", "run", "--no-project", "--python", "3.12", *packages)

    def run(*command: str) -> None:
        subprocess.run([*uv, *command], cwd=project, env=env, check=True)

    if version == "1.8":  # `arguments:` came with 1.10.5
        for path in project.rglob("*.yml"):
            text = path.read_text(encoding="utf-8")
            path.write_text(re.sub(r"arguments: \{([^}]*)\}", inline, text), encoding="utf-8")

    target = project / "target"
    run("dbt", "deps")
    run("dbt", "parse", "--no-partial-parse")
    save(target / "manifest.json", FIXTURES / version / "parse")
    run("python", "-c", RAW_TABLES)
    run("dbt", "seed")
    run("dbt", "run", "--exclude", "fct_line")
    run("dbt", "docs", "generate", *(["--write-catalog"] if version == "2.1" else []))
    for name in KEEP:
        save(target / name, FIXTURES / version / "docs")


def inline(match: re.Match[str]) -> str:
    """The arguments themselves, one level up: in braces, or one per line."""
    start = match.string.rfind("\n", 0, match.start()) + 1
    indent = match.string[start : match.start()]
    arguments = match[1]
    if indent.strip():
        return arguments
    pairs = re.findall(r"(\w+: (?:\[[^\]]*\]|\"[^\"]*\"|[^,]+))", arguments)
    return f"\n{indent}".join(pairs)


def main() -> None:
    for version in VERSIONS:
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "shop"
            shutil.copytree(FIXTURES / "project", project)
            generate(version, project)


if __name__ == "__main__":
    main()
