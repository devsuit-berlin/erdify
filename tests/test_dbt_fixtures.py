"""The committed dbt manifests and catalogs (scripts/gen_dbt_fixtures.py, #356)."""

import json
from pathlib import Path

import pytest

DBT = Path(__file__).parent / "fixtures" / "dbt"
VERSIONS = ("1.8", "1.11", "2.1")
FILES = [
    DBT / version / name
    for version in VERSIONS
    for name in ("parse/manifest.json", "docs/manifest.json", "docs/catalog.json")
] + [DBT / "snowflake" / "docs" / name for name in ("manifest.json", "catalog.json")]


@pytest.mark.parametrize("path", FILES, ids=lambda p: "/".join(p.parts[-3:]))
def test_fixtures_are_clean(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for local in ("/Users/", "/home/", "/private/", "user_id", "invocation_id"):
        assert local not in text
    last = "errors" if path.name == "catalog.json" else "disabled"
    assert set(json.loads(text)) == {"metadata", "nodes", "sources", last}


@pytest.mark.parametrize("version", VERSIONS)
def test_constraint_targets_before_and_after_compiling(version: str) -> None:
    def target(command: str) -> tuple[str, str]:
        manifest = json.loads((DBT / version / command / "manifest.json").read_text("utf-8"))
        assert manifest["metadata"]["dbt_version"].startswith(f"{version}.")
        assert manifest["metadata"]["dbt_schema_version"].endswith("manifest/v12.json")
        nodes = manifest["nodes"]
        column = nodes["model.shop.fct_loose"]["columns"]["order_id"]
        return column["constraints"][0]["to"], nodes["model.shop.fct_order"]["relation_name"]

    assert target("parse")[0] == "ref('fct_order')"
    to, relation = target("docs")
    # dbt 1.8 keeps the ref() when it compiles; 1.11 writes the relation.
    assert to == (relation if version == "1.11" else "ref('fct_order')")


def test_project_has_no_build_output() -> None:
    names = {p.name for p in (DBT / "project").rglob("*")}
    assert not names & {"target", "dbt_packages", "logs", "shop.duckdb"}
