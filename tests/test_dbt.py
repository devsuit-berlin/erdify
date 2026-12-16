"""The dbt manifest reader (#356)."""

import json
from pathlib import Path
from typing import Any

import pytest

from erdify import EntityInfo
from erdify.dbt_parser import DbtManifestError, DbtParser

DBT = Path(__file__).parent / "fixtures" / "dbt"
V12 = "https://schemas.getdbt.com/dbt/manifest/v12.json"

versions = pytest.mark.parametrize("version", ["1.8", "1.11"])
commands = pytest.mark.parametrize("command", ["parse", "docs"])


def _fixture(version: str, command: str, **options: Any) -> dict[str, EntityInfo]:
    return DbtParser(DBT / version / command / "manifest.json", **options).parse()


def _node(name: str, columns: dict[str, dict[str, Any]] | None = None, **extra: Any) -> dict:
    """A model node as dbt writes it, reduced to what the reader uses."""
    node = {
        "resource_type": "model",
        "unique_id": f"model.shop.{name}",
        "name": name,
        "alias": name,
        "package_name": "shop",
        "database": "db",
        "schema": "main",
        "relation_name": f'"db"."main"."{name}"',
        "original_file_path": f"models/{name}.sql",
        "tags": [],
        "config": {"materialized": "table"},
        "columns": {c: {"name": c, **info} for c, info in (columns or {}).items()},
        "constraints": [],
        "version": None,
    }
    return {**node, **extra}


def _write(
    folder: Path,
    nodes: list[dict],
    *,
    sources: list[dict] | None = None,
    catalog: Any = None,
    adapter: str = "duckdb",
    schema: str = V12,
) -> Path:
    path = folder / "manifest.json"
    data = {
        "metadata": {"dbt_schema_version": schema, "adapter_type": adapter},
        "nodes": {n["unique_id"]: n for n in nodes},
        "sources": {s["unique_id"]: s for s in sources or []},
        "disabled": {},
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    if catalog is not None:
        (folder / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    return path


def _catalog(columns: Any) -> dict:
    return {"nodes": {"model.shop.t": {"columns": columns}}, "sources": {}}


def _columns(entity: EntityInfo) -> list[tuple[str, str]]:
    return [(f.name, f.type_str) for f in entity.fields]


class TestTables:
    @versions
    def test_tables_drawn(self, version: str) -> None:
        entities = _fixture(version, "parse")
        models = {n for n in entities if not n.startswith("raw.")}
        assert models == {
            *("country", "stg_customers", "dim_customer", "fct_order", "fct_line"),
            *("fct_loose", "dim_v.v1", "dim_v.v2", "bridge", "fct_pkg"),
        }
        assert {e.source for e in entities.values()} == {"dbt"}
        assert entities["dim_v.v1"].table_name == "dim_v_v1"
        assert entities["dim_customer"].schema == "main"

    def test_same_name_in_two_packages(self, tmp_path: Path) -> None:
        other = _node("t", unique_id="model.other.t", package_name="other", schema="x")
        entities = DbtParser(_write(tmp_path, [_node("t"), other, _node("u")])).parse()
        assert list(entities) == ["other.t", "shop.t", "u"]

    def test_order_does_not_depend_on_the_file(self, tmp_path: Path) -> None:
        # dbt's node order may vary between runs; --check compares the text.
        nodes = [_node("b"), _node("c"), _node("a")]
        assert list(DbtParser(_write(tmp_path, nodes)).parse()) == ["a", "b", "c"]


class TestColumns:
    @versions
    def test_columns_without_a_catalog(self, version: str) -> None:
        entities = _fixture(version, "parse")
        assert _columns(entities["dim_customer"]) == [("id", "unknown"), ("country_id", "unknown")]
        assert _columns(entities["fct_order"])[0] == ("order_id", "int")

    @versions
    def test_columns_with_a_catalog(self, version: str) -> None:
        assert _columns(_fixture(version, "docs")["dim_customer"]) == [
            ("id", "integer"),
            ("country_id", "integer"),
            ("email", "varchar"),
        ]

    def test_snowflake_names_match_ignoring_case(self, tmp_path: Path) -> None:
        catalog = _catalog(
            {
                "EMAIL": {"name": "EMAIL", "type": "TEXT", "index": 2},
                "CUSTOMER_ID": {"name": "CUSTOMER_ID", "type": "NUMBER", "index": 1},
            }
        )
        path = _write(
            tmp_path, [_node("t", {"Customer_Id": {}})], catalog=catalog, adapter="snowflake"
        )
        assert _columns(DbtParser(path).parse()["t"]) == [
            ("Customer_Id", "number"),
            ("email", "text"),
        ]

    def test_upper_case_is_kept_outside_snowflake(self, tmp_path: Path) -> None:
        catalog = _catalog({"EMAIL": {"name": "EMAIL", "type": "TEXT", "index": 1}})
        path = _write(tmp_path, [_node("t")], catalog=catalog)
        assert _columns(DbtParser(path).parse()["t"]) == [("EMAIL", "text")]

    def test_columns_that_differ_only_in_case_stay_apart(self, tmp_path: Path) -> None:
        catalog = _catalog(
            {
                "ID": {"name": "ID", "type": "NUMBER", "index": 1},
                "id": {"name": "id", "type": "TEXT", "index": 2},
            }
        )
        path = _write(tmp_path, [_node("t")], catalog=catalog, adapter="snowflake")
        assert _columns(DbtParser(path).parse()["t"]) == [("ID", "number"), ("id", "text")]

    def test_yaml_column_missing_in_the_catalog_is_kept(self, tmp_path: Path) -> None:
        catalog = _catalog({"b": {"name": "b", "type": "INT", "index": 1}})
        node = _node("t", {"a": {"data_type": "DATE"}, "b": {"data_type": "text"}})
        path = _write(tmp_path, [node], catalog=catalog)
        assert _columns(DbtParser(path).parse()["t"]) == [("b", "int"), ("a", "date")]

    def test_catalog_columns_as_a_list(self, tmp_path: Path) -> None:
        catalog = _catalog([{"name": "b", "type": "INT", "index": 2}, {"name": "a", "index": 1}])
        path = _write(tmp_path, [_node("t")], catalog=catalog)
        assert _columns(DbtParser(path).parse()["t"]) == [("a", "unknown"), ("b", "int")]


class TestFiles:
    @pytest.mark.parametrize("text", ["", "{", "[]", '{"a": 1}', '{"metadata": null}', "\x00"])
    def test_not_a_manifest(self, tmp_path: Path, text: str) -> None:
        path = tmp_path / "manifest.json"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(DbtManifestError, match=r"manifest\.json.*dbt parse") as error:
            DbtParser(path).parse()
        assert str(path) in str(error.value) and "\n" not in str(error.value)

    def test_a_catalog_is_not_a_manifest(self) -> None:
        with pytest.raises(DbtManifestError):
            DbtParser(DBT / "1.11" / "docs" / "catalog.json").parse()

    def test_not_utf8(self, tmp_path: Path) -> None:
        path = tmp_path / "manifest.json"
        path.write_bytes(b'{"metadata": "\xff"}')
        with pytest.raises(DbtManifestError):
            DbtParser(path).parse()

    def test_byte_order_mark(self, tmp_path: Path) -> None:
        path = _write(tmp_path, [_node("t")])
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        assert list(DbtParser(path).parse()) == ["t"]

    def test_other_schema_version_warns(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = _write(tmp_path, [_node("t")], schema=V12.replace("v12", "v11"))
        assert list(DbtParser(path).parse()) == ["t"]
        assert capsys.readouterr().err.count("v11") == 1

    @pytest.mark.parametrize("catalog", ["{", "[]", '{"nodes": []}', '{"nodes": {"a": 1}}'])
    def test_unreadable_catalog(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], catalog: str
    ) -> None:
        path = _write(tmp_path, [_node("t", {"a": {}})])
        (tmp_path / "catalog.json").write_text(catalog, encoding="utf-8")
        parser = DbtParser(path)
        assert _columns(parser.parse()["t"]) == [("a", "unknown")]
        assert [file.name for file, _ in parser._parse_errors] == ["catalog.json"]
        assert "Error parsing" in capsys.readouterr().err

    def test_says_which_catalog(self, capsys: pytest.CaptureFixture[str]) -> None:
        _fixture("1.11", "docs")
        assert str(DBT / "1.11" / "docs" / "catalog.json") in capsys.readouterr().err
        _fixture("1.11", "parse")
        err = capsys.readouterr().err
        assert "No catalog.json" in err and "only columns described" in err
