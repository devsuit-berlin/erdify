"""``erdify target/manifest.json`` on the command line and in the API (#356)."""

import json
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from erdify import ConfigError, load_project, parse_models_directory, resolve_settings
from erdify.cli import main

DOCS = Path(__file__).parent / "fixtures" / "dbt" / "1.11" / "docs"


def _run(*argv: "str | Path") -> int:
    with patch.object(sys, "argv", ["erdify", *map(str, argv)]):
        return main()


@pytest.fixture
def target(tmp_path: Path) -> Path:
    """A copy of dbt's target folder, with manifest and catalog."""
    return Path(shutil.copytree(DOCS, tmp_path / "target"))


@pytest.mark.parametrize("fmt", ["plantuml", "mermaid", "json", "html"])
def test_every_format(fmt: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(DOCS / "manifest.json", "--format", fmt) == 0
    out = capsys.readouterr().out
    assert "dim_customer" in out and "fct_order" in out


def test_json_source(capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(DOCS / "manifest.json", "--format", "json") == 0
    entities = json.loads(capsys.readouterr().out)["entities"]
    assert {e["source"] for e in entities} == {"dbt"}


def test_check(target: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = (target / "manifest.json", "-o", tmp_path / "erd.puml")
    assert _run(*args) == 0
    assert _run(*args, "--check") == 0
    (target / "catalog.json").unlink()
    capsys.readouterr()
    assert _run(*args, "--check") == 1
    assert "No catalog.json" in capsys.readouterr().err


def test_broken_manifest(target: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (target / "manifest.json").write_text("{", encoding="utf-8")
    assert _run(target / "manifest.json") == 1
    err = capsys.readouterr().err
    assert err.startswith("Error") and len(err.splitlines()) == 1


def test_broken_catalog(target: Path) -> None:
    (target / "catalog.json").write_text("{", encoding="utf-8")
    assert _run(target / "manifest.json") == 0
    assert _run(target / "manifest.json", "--strict") == 1


def test_select(capsys: pytest.CaptureFixture[str]) -> None:
    args = (DOCS / "manifest.json", "--format", "json", "--dbt-select", "tag:mart")
    assert _run(*args) == 0
    names = {e["name"] for e in json.loads(capsys.readouterr().out)["entities"]}
    assert "dim_customer" in names and "stg_customers" not in names


def test_select_keeps_the_link_to_the_selected_parent(capsys: pytest.CaptureFixture[str]) -> None:
    args = (DOCS / "manifest.json", "--format", "mermaid", "--dbt-select")
    assert _run(*args, "path:models/marts/bridge.sql", "path:models/marts/fct_order.sql") == 0
    out = capsys.readouterr().out
    assert 'bridge }o--|| fct_order : "order_id"' in out
    assert "dim_customer" not in out


def test_bad_selector_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(DOCS / "manifest.json", "--dbt-select", "mart") == 2
    assert "tag:<tag>" in capsys.readouterr().err


def test_select_needs_a_manifest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sql = tmp_path / "schema.sql"
    sql.write_text("select 1;", encoding="utf-8")
    for path in (sql, tmp_path):
        assert _run(path, "--dbt-select", "tag:mart") == 2
        assert "manifest.json" in capsys.readouterr().err


def test_select_in_the_config(
    target: Path, sample_models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = '[tool.erdify]\ndbt_select = "tag:mart"\n'
    (target / "pyproject.toml").write_text(config, encoding="utf-8")
    project = load_project(target / "manifest.json")
    assert project.settings.dbt_select == ("tag:mart",)
    assert "stg_customers" not in project.entities
    (target / "models.py").write_text(
        "from pydantic import BaseModel\n\n\nclass User(BaseModel):\n    id: int\n",
        encoding="utf-8",
    )
    assert set(load_project(target).entities) == {"User"}  # no effect on other inputs
    (target / "pyproject.toml").write_text(config.replace("tag:", ""), encoding="utf-8")
    capsys.readouterr()
    assert _run(target / "manifest.json") == 1
    assert "tag:<tag>" in capsys.readouterr().err


def test_nothing_selected(capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(DOCS / "manifest.json", "--dbt-select", "tag:none") == 1
    err = capsys.readouterr().err
    assert "No tables found" in err and "--dbt-select" in err and "--include" not in err
    assert _run(DOCS / "manifest.json", "--dbt-select", "tag:none", "--allow-empty") == 0


def test_folder_with_a_manifest(target: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(target) == 1
    assert f"erdify {target / 'manifest.json'}" in capsys.readouterr().err


def test_api_matches_the_command() -> None:
    path = DOCS / "manifest.json"
    project = load_project(path, dbt_select=["tag:mart"])
    entities, enums = parse_models_directory(path, dbt_select=["tag:mart"])
    assert project.entities == entities and enums == {}
    assert "stg_customers" not in entities and "dim_customer" in entities


def test_api_checks_the_type() -> None:
    with pytest.raises(ConfigError, match="dbt_select"):
        resolve_settings(DOCS, dbt_select="tag:mart")
