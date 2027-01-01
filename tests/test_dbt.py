"""The dbt manifest reader (#356)."""

import json
from pathlib import Path
from typing import Any

import pytest

from erdify import (
    ConfigError,
    EntityInfo,
    diagram_edges,
    generate_json,
    generate_mermaid,
    generate_plantuml,
    parse_models_directory,
)
from erdify import dbt_parser
from erdify.dbt_parser import DbtManifestError, DbtParser, Target, _parse_target, validate_selectors

DBT = Path(__file__).parent / "fixtures" / "dbt"
V12 = "https://schemas.getdbt.com/dbt/manifest/v12.json"

versions = pytest.mark.parametrize("version", ["1.8", "1.11", "2.1"])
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


class TestGroup:
    """EntityInfo.group: the top folder of a model, the name of a source (#418)."""

    @versions
    @commands
    def test_groups(self, version: str, command: str) -> None:
        groups = {name: e.group for name, e in _fixture(version, command).items()}
        assert groups == {
            **dict.fromkeys(("dim_customer", "fct_order", "fct_line", "fct_loose"), "marts"),
            **dict.fromkeys(("dim_v.v1", "dim_v.v2", "bridge", "fct_pkg"), "marts"),
            "stg_customers": "staging",
            "country": None,  # directly in the seeds folder
            "raw.customers": "raw",
            "raw.orders": "raw",
        }

    @pytest.mark.parametrize(
        ("path", "group"),
        [
            ("marts/finance/t.sql", "marts"),
            ("marts\\finance\\t.sql", "marts"),  # written on Windows
            ("t.sql", None),
            (None, None),
        ],
    )
    def test_top_folder(self, tmp_path: Path, path: str | None, group: str | None) -> None:
        entities = DbtParser(_write(tmp_path, [_node("t", path=path)])).parse()
        assert entities["t"].group == group

    @pytest.mark.parametrize(
        ("path", "file", "group"),
        [
            # Defined in YAML: dbt 1.9 to 1.11 count the YAML file as a folder, dbt 2 doesn't.
            ("snaps.yml/t.sql", "snapshots/snaps.yml", None),
            ("sales/snaps.yml/t.sql", "snapshots/sales/snaps.yml", "sales"),
            ("t.sql", "snapshots/snaps.yml", None),
            ("sales/t.sql", "snapshots/sales/snaps.yml", "sales"),
            # A snapshot block in a .sql file.
            ("t.sql", "snapshots/t.sql", None),
            ("sales/t.sql", "snapshots/sales/t.sql", "sales"),
        ],
    )
    def test_snapshots(self, tmp_path: Path, path: str, file: str, group: str | None) -> None:
        node = _node("t", resource_type="snapshot", path=path, original_file_path=file)
        assert DbtParser(_write(tmp_path, [node])).parse()["t"].group == group

    def test_models_of_another_package(self, tmp_path: Path) -> None:
        def model(name: str, path: str) -> dict:
            file = {"path": path, "original_file_path": f"models/{path}"}
            return _node(name, unique_id=f"model.other.{name}", package_name="other", **file)

        nodes = [model("deep", "core/deep/deep.sql"), model("root", "root.sql")]
        entities = DbtParser(_write(tmp_path, nodes)).parse()
        assert {name: e.group for name, e in entities.items()} == {"deep": "core", "root": None}

    def test_does_not_depend_on_the_schema(self, tmp_path: Path) -> None:
        def group(schema: str) -> str | None:
            node = _node("t", path="marts/t.sql", schema=schema)
            return DbtParser(_write(tmp_path, [node])).parse()["t"].group

        assert group("dbt_jane") == group("analytics") == "marts"

    def test_other_sources_have_none(self, tmp_path: Path) -> None:
        (tmp_path / "models.py").write_text(
            "from pydantic import BaseModel\n\n\nclass Item(BaseModel):\n    id: int\n", "utf-8"
        )
        entities, _ = parse_models_directory(tmp_path)
        assert entities["Item"].group is None


class TestColumns:
    @versions
    def test_columns_without_a_catalog(self, version: str) -> None:
        entities = _fixture(version, "parse")
        assert _columns(entities["dim_customer"]) == [("id", ""), ("country_id", "")]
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
        assert _columns(DbtParser(path).parse()["t"]) == [("a", ""), ("b", "int")]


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
        assert _columns(parser.parse()["t"]) == [("a", "")]
        assert [file.name for file, _ in parser._parse_errors] == ["catalog.json"]
        assert "Error parsing" in capsys.readouterr().err

    def test_says_which_catalog(self, capsys: pytest.CaptureFixture[str]) -> None:
        _fixture("1.11", "docs")
        assert str(DBT / "1.11" / "docs" / "catalog.json") in capsys.readouterr().err
        _fixture("1.11", "parse")
        err = capsys.readouterr().err
        assert "No catalog.json" in err and "only columns described" in err


def _test(
    table: str, name: str, column: str | None = None, *, where: str | None = None, **kwargs: Any
) -> dict:
    """A generic test on ``table`` as dbt writes it."""
    namespace, _, name = name.rpartition(".")
    if column is not None:
        kwargs["column_name"] = column
    return {
        "resource_type": "test",
        "unique_id": f"test.shop.{table}.{name}.{column}.{json.dumps(kwargs, sort_keys=True)}",
        "name": name,
        "package_name": "shop",
        "attached_node": f"model.shop.{table}",
        "column_name": column,
        "test_metadata": {"name": name, "namespace": namespace or None, "kwargs": kwargs},
        "config": {"where": where, "materialized": "test"},
        "depends_on": {"nodes": [f"model.shop.{table}"]},
    }


def _combination(table: str, *columns: str) -> dict:
    name = "dbt_utils.unique_combination_of_columns"
    return _test(table, name, combination_of_columns=list(columns))


def _keys(entity: EntityInfo) -> list[str]:
    return [f.name for f in entity.fields if f.is_primary_key]


def _unique(entity: EntityInfo) -> list[str]:
    return [f.name for f in entity.fields if f.is_unique]


class TestKeys:
    @versions
    @commands
    def test_primary_keys(self, version: str, command: str) -> None:
        entities = _fixture(version, command)
        assert {n: _keys(e) for n, e in entities.items() if _keys(e) and "raw." not in n} == {
            "stg_customers": ["id"],
            "dim_customer": ["id"],
            "dim_v.v1": ["id"],
            "dim_v.v2": ["id"],
            "fct_order": ["order_id"],
            "fct_line": ["order_id", "line_no"],
            "bridge": ["customer_id", "order_id"],
        }

    @versions
    def test_nullability(self, version: str) -> None:
        entities = _fixture(version, "parse")
        nullable = {f.name: f.is_nullable for f in entities["fct_order"].fields}
        assert nullable["order_id"] is False
        assert nullable["customer_id"] is False
        assert nullable["raw_id"] is True
        assert not any(f.is_nullable for f in entities["bridge"].fields)

    def _parse(self, tmp_path: Path, node: dict, *tests: dict) -> EntityInfo:
        return DbtParser(_write(tmp_path, [node, *tests])).parse()["t"]

    def test_several_candidates_choose_none(self, tmp_path: Path) -> None:
        tests = [_test("t", kind, c) for kind in ("unique", "not_null") for c in ("a", "b")]
        entity = self._parse(
            tmp_path, _node("t", {"a": {}, "b": {}}), *tests, _combination("t", "a", "b")
        )
        assert _keys(entity) == []
        assert _unique(entity) == ["a", "b"]
        assert [f.is_nullable for f in entity.fields] == [False, False]

    def test_two_combinations_choose_none(self, tmp_path: Path) -> None:
        node = _node("t", {"a": {}, "b": {}, "c": {}})
        tests = [_combination("t", "a", "b"), _combination("t", "b", "c")]
        assert _keys(self._parse(tmp_path, node, *tests)) == []

    def test_the_same_combination_twice_is_one(self, tmp_path: Path) -> None:
        tests = [_combination("t", "a", "b"), _combination("t", "B", "A")]
        node = _node("t", {"a": {}, "b": {}})
        assert _keys(self._parse(tmp_path, node, *tests)) == ["a", "b"]

    def test_a_constraint_wins_over_tests(self, tmp_path: Path) -> None:
        constraint = {"type": "primary_key", "columns": ["b"]}
        node = _node("t", {"a": {}, "b": {}}, constraints=[constraint])
        entity = self._parse(tmp_path, node, _test("t", "unique", "a"), _test("t", "not_null", "a"))
        assert _keys(entity) == ["b"]
        assert _unique(entity) == ["a"]

    def test_column_constraints(self, tmp_path: Path) -> None:
        def column(*types: str) -> dict:
            return {"constraints": [{"type": t} for t in types]}

        node = _node(
            "t", {"a": column("primary_key"), "b": column("unique"), "c": column("not_null")}
        )
        entity = self._parse(tmp_path, node)
        assert (_keys(entity), _unique(entity)) == (["a"], ["b"])
        assert [f.is_nullable for f in entity.fields] == [False, True, False]

    def test_filtered_tests_do_not_count(self, tmp_path: Path) -> None:
        tests = [_test("t", "unique", "a", where="a > 0"), _test("t", "not_null", "a", where="b")]
        entity = self._parse(tmp_path, _node("t", {"a": {}}), *tests)
        assert (_keys(entity), _unique(entity)) == ([], [])
        assert entity.fields[0].is_nullable

    def test_unique_alone_is_no_primary_key(self, tmp_path: Path) -> None:
        entity = self._parse(tmp_path, _node("t", {"a": {}}), _test("t", "unique", "a"))
        assert (_keys(entity), _unique(entity)) == ([], ["a"])
        assert entity.fields[0].is_nullable

    def test_a_test_of_another_package_does_not_count(self, tmp_path: Path) -> None:
        entity = self._parse(tmp_path, _node("t", {"a": {}}), _test("t", "other.unique", "a"))
        assert _unique(entity) == []

    def test_column_only_a_test_names_is_drawn(self, tmp_path: Path) -> None:
        entity = self._parse(tmp_path, _node("t"), _combination("t", "a", "b"))
        assert _columns(entity) == [("a", ""), ("b", "")]

    @pytest.mark.parametrize("value", ["{{ var('k') }}", {"other": True}, 42])
    def test_non_list_combination_is_ignored(self, tmp_path: Path, value: Any) -> None:
        test = _test("t", "dbt_utils.unique_combination_of_columns", combination_of_columns=value)
        entity = self._parse(tmp_path, _node("t"), test, _combination("t", "a", "b"))
        assert _columns(entity) == [("a", ""), ("b", "")]
        assert _keys(entity) == ["a", "b"]

    def test_expression_is_not_a_column(self, tmp_path: Path) -> None:
        tests = [
            _test("t", "unique", "lower(email)"),
            _test("t", "unique", '"Order ID"'),
            _combination("t", "email", "date_trunc('day', at)"),
        ]
        entity = self._parse(tmp_path, _node("t", {"email": {}, "Order ID": {}}), *tests)
        assert _columns(entity) == [("email", ""), ("Order ID", "")]
        assert (_keys(entity), _unique(entity)) == ([], ["Order ID"])


def _source(source: str, name: str, columns: dict | None = None, **extra: Any) -> dict:
    return _node(
        name,
        columns,
        **{
            "resource_type": "source",
            "unique_id": f"source.shop.{source}.{name}",
            "source_name": source,
            "identifier": name,
            "relation_name": f'"raw"."main"."{name}"',
            "database": "raw",
            **extra,
        },
    )


def _relationship(table: str, column: str, to: str, target: str, field: str = "id") -> dict:
    test = _test(table, "relationships", column, to=to, field=field)
    test["depends_on"]["nodes"] = [target, f"model.shop.{table}"]
    return test


def _foreign_key(to: str | None, *to_columns: str, **extra: Any) -> dict:
    return {"type": "foreign_key", "to": to, "to_columns": list(to_columns), **extra}


def _references(entities: dict[str, EntityInfo]) -> dict[str, str]:
    return {
        f"{e.name}.{f.name}": f"{f.foreign_entity}.{(f.foreign_table or '').rpartition('.')[2]}"
        for e in entities.values()
        for f in e.fields
        if f.is_foreign_key
    }


REFERENCES = {
    "dim_customer.country_id": "country.id",
    "fct_order.customer_id": "dim_customer.id",
    "fct_order.raw_id": "raw.customers.id",
    "fct_order.parent_id": "fct_order.order_id",
    "fct_line.order_id": "fct_order.order_id",
    "fct_line.customer_id": "dim_customer.id",
    "fct_loose.order_id": "fct_order.order_id",
    "bridge.customer_id": "dim_customer.id",
    "bridge.order_id": "fct_order.order_id",
    "fct_pkg.VID": "dim_v.v2.id",
    "fct_pkg.vid1": "dim_v.v1.id",
    "fct_pkg.cid": "dim_customer.id",
    "raw.orders.customer_id": "raw.customers.id",
    "raw.orders.parent_id": "raw.orders.id",
}


class TestRelationships:
    @versions
    @commands
    def test_relationships(self, version: str, command: str) -> None:
        assert _references(_fixture(version, command)) == REFERENCES

    @versions
    def test_targets_match_dbt(self, version: str) -> None:
        """Each relationship ends at a table dbt itself resolved for the test."""
        path = DBT / version / "docs" / "manifest.json"
        parser = DbtParser(path)
        parser.parse()
        names = {e.name: uid for uid, e in parser._entities.items()}
        drawn = {
            (names[s.rpartition(".")[0]], names[t.rpartition(".")[0]])
            for s, t in _references(parser.parse()).items()
        }
        nodes = json.loads(path.read_text(encoding="utf-8"))["nodes"].values()
        tested = [
            n for n in nodes if "relationships" in (n.get("test_metadata") or {}).get("name", "")
        ]
        assert len(tested) == 13
        for test in tested:
            uids = test["depends_on"]["nodes"]
            if "model.shop.eph" not in uids:
                child = test.get("attached_node") or "source.shop.raw.orders"
                target = next((u for u in uids if u != child), child)
                assert (child, target) in drawn

    def test_foreign_table_names_the_real_table(self) -> None:
        fields = {f.name: f for f in _fixture("1.11", "docs")["fct_pkg"].fields}
        assert fields["vid1"].foreign_table == "main.dim_v_v1.id"

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("ref('x')", ("ref", None, "x", None)),
            ('ref("p", "x")', ("ref", "p", "x", None)),
            ("ref('x', v=1)", ("ref", None, "x", "1")),
            ('ref( "x" , version = 1 )', ("ref", None, "x", "1")),
            ("ref('p', 'x', v='1a')", ("ref", "p", "x", "1a")),
            ("source('a', 'b')", ("source", "a", "b", None)),
            ("{{ ref('x') }}", ("ref", None, "x", None)),
            ("var('x')", None),
            ("ref(var('x'))", None),
            ("source('a')", None),
            ("other_table", None),
        ],
    )
    def test_target_spellings(self, text: str, expected: tuple | None) -> None:
        assert _parse_target(text) == (Target(*expected) if expected else None)

    def test_ephemeral_target_warns(self, capsys: pytest.CaptureFixture[str]) -> None:
        entities = _fixture("1.11", "parse")
        assert not next(
            f for f in entities["fct_order"].fields if f.name == "eph_id"
        ).is_foreign_key
        warnings = [x for x in capsys.readouterr().err.splitlines() if x.startswith("Warning")]
        assert len(warnings) == 1
        assert "fct_order.eph_id" in warnings[0] and "ephemeral" in warnings[0]

    @pytest.mark.parametrize(
        "constraint",
        [
            _foreign_key("ref('gone')", "id"),
            _foreign_key(None, expression="other (id)"),
            _foreign_key("ref('u')"),
            _foreign_key("ref('u')", "id", "id2"),
            _foreign_key("ref('u')", "lower(id)"),
        ],
    )
    def test_unresolved_constraints_warn(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], constraint: dict
    ) -> None:
        nodes = [_node("t", {"a": {"constraints": [constraint]}}), _node("u", {"id": {}})]
        assert _references(DbtParser(_write(tmp_path, nodes)).parse()) == {}
        assert capsys.readouterr().err.count("Warning: relationship of t.a ") == 1

    def test_unresolved_test_warns(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        test = _relationship("t", "a", "var('x')", "model.shop.u")
        path = _write(tmp_path, [_node("t", {"a": {}}), _node("u"), test])
        assert _references(DbtParser(path).parse()) == {}
        assert capsys.readouterr().err.count("Warning: relationship of t.a ") == 1

    def test_constraint_of_several_columns(self, tmp_path: Path) -> None:
        constraint = _foreign_key("ref('u')", "x", "y", columns=["a", "b"])
        nodes = [_node("t", constraints=[constraint]), _node("u")]
        assert _references(DbtParser(_write(tmp_path, nodes)).parse()) == {
            "t.a": "u.x",
            "t.b": "u.y",
        }

    def test_two_targets_keep_the_constraint(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        node = _node("t", {"a": {"constraints": [_foreign_key("ref('u')", "id")]}})
        same = _relationship("t", "a", "ref('u')", "model.shop.u", "ID")
        other = _relationship("t", "a", "ref('b')", "model.shop.b")
        path = _write(tmp_path, [node, _node("u"), _node("b"), same, other])
        assert _references(DbtParser(path).parse()) == {"t.a": "u.id"}
        err = capsys.readouterr().err
        assert err.count("Warning") == 1 and "b.id" in err

    def test_own_package_wins(self, tmp_path: Path) -> None:
        node = _node("t", {"a": {"constraints": [_foreign_key("ref('u')", "id")]}})
        other = _node("u", unique_id="model.other.u", package_name="other")
        path = _write(tmp_path, [node, other, _node("u")])
        assert _references(DbtParser(path).parse()) == {"t.a": "shop.u.id"}

    def test_unconnected_source_is_not_drawn(self, tmp_path: Path) -> None:
        sources = [_source("raw", "a"), _source("raw", "b")]
        test = _relationship("t", "x", "source('raw', 'a')", "source.shop.raw.a")
        path = _write(tmp_path, [_node("t"), test], sources=sources)
        assert list(DbtParser(path).parse()) == ["raw.a", "t"]

    def test_same_table_in_two_databases(self, tmp_path: Path) -> None:
        tests = [
            _relationship("t", "x", "ref('a')", "model.shop.a"),
            _relationship("t", "y", "source('raw', 'a')", "source.shop.raw.a"),
        ]
        path = _write(tmp_path, [_node("a"), _node("t"), *tests], sources=[_source("raw", "a")])
        edges = diagram_edges(DbtParser(path).parse())
        assert {(e.label, e.to_entity) for e in edges} == {("x", "a"), ("y", "raw.a")}

    @versions
    def test_source_keys(self, version: str) -> None:
        assert _keys(_fixture(version, "parse")["raw.customers"]) == ["id"]

    @versions
    def test_link_table_needs_a_catalog(self, version: str) -> None:
        assert _fixture(version, "docs")["bridge"].is_link_table
        assert not _fixture(version, "parse")["bridge"].is_link_table


MARTS = {"dim_customer", "dim_v.v1", "dim_v.v2", "fct_order", "fct_line", "fct_loose"} | {
    "bridge",
    "fct_pkg",
}


class TestFilter:
    @pytest.mark.parametrize(
        ("select", "expected"),
        [
            (["tag:mart"], MARTS),
            (["path:models/marts"], MARTS),
            (["path:models/marts/"], MARTS),
            (["path:./models/marts"], MARTS),
            (["path:models/marts/bridge.sql"], {"bridge"}),
            (["path:models/mar"], set()),
            (["package:shop", "tag:mart"], {*MARTS, "country", "stg_customers"}),
            (["path:models/marts/bridge.sql", "path:seeds"], {"bridge", "country"}),
            (["package:other"], set()),
        ],
    )
    def test_select(self, select: list[str], expected: set[str]) -> None:
        entities = _fixture("1.11", "parse", select=select)
        assert {n for n in entities if not n.startswith("raw.")} == expected

    def test_windows_paths(self, tmp_path: Path) -> None:
        node = _node("t", original_file_path="models\\marts\\t.sql")
        path = _write(tmp_path, [node, _node("u")])
        assert list(DbtParser(path, select=["path:models/marts"]).parse()) == ["t"]

    def test_select_applies_to_sources(self) -> None:
        entities = _fixture("1.11", "parse", select=["path:models/marts"])
        assert not any(n.startswith("raw.") for n in entities)
        raw_id = next(f for f in entities["fct_order"].fields if f.name == "raw_id")
        assert raw_id.is_foreign_key
        assert "raw_id" not in {e.label for e in diagram_edges(entities)}

    def test_source_whose_only_partner_is_left_out_is_not_drawn(self, tmp_path: Path) -> None:
        test = _relationship("t", "x", "source('raw', 'a')", "source.shop.raw.a")
        path = _write(tmp_path, [_node("t"), _node("u"), test], sources=[_source("raw", "a")])
        assert list(DbtParser(path, exclude_patterns=["t"]).parse()) == ["u"]

    @pytest.mark.parametrize("selector", ["mart", "+tag:mart", "name:x", "tag:", "", "tag:a+"])
    def test_bad_selector(self, selector: str) -> None:
        with pytest.raises(ConfigError, match="tag:.*path:.*package:") as error:
            validate_selectors(["tag:mart", selector])
        assert repr(selector) in str(error.value)

    def test_exclude(self, capsys: pytest.CaptureFixture[str]) -> None:
        entities = _fixture("1.11", "parse", exclude_patterns=["fct_order", "dim_v_v1"])
        assert "fct_order" not in entities and "dim_v.v1" not in entities
        assert "dim_v.v2" in entities
        assert "fct_order" not in {e.to_entity for e in diagram_edges(entities)}
        assert "Warning" not in capsys.readouterr().err

    def test_names_do_not_depend_on_the_filter(self, tmp_path: Path) -> None:
        other = _node("t", unique_id="model.other.t", package_name="other")
        path = _write(tmp_path, [_node("t"), other])
        assert list(DbtParser(path, select=["package:shop"]).parse()) == ["shop.t"]


@pytest.mark.parametrize(
    ("extension", "generate"),
    [("puml", generate_plantuml), ("mmd", generate_mermaid), ("json", generate_json)],
)
def test_golden(extension: str, generate: Any) -> None:
    rendered = generate(_fixture("1.11", "docs"), {}, title="dbt ERD")
    expected = (DBT / f"expected.{extension}").read_text(encoding="utf-8")
    assert rendered.rstrip("\n") == expected.rstrip("\n")


def test_docs_show_the_real_output() -> None:
    page = (DBT.parents[2] / "docs" / "frameworks" / "dbt.md").read_text(encoding="utf-8")
    block = page.split("```mermaid\n", 1)[1].split("```", 1)[0]
    select = ["path:models/marts/dim_customer.sql", "path:models/marts/fct_order.sql", "path:seeds"]
    entities = _fixture("1.11", "docs", select=select)
    assert block.rstrip("\n") == generate_mermaid(entities, {}).rstrip("\n")


def _source_test(to: str, *tables: str, field: str = "id") -> dict:
    """A relationships test on the source ``raw.a``: dbt doesn't name the table."""
    test = _test("", "relationships", "x", to=to, field=field)
    test["attached_node"] = None
    test["depends_on"]["nodes"] = [*tables, "source.shop.raw.a"]
    return test


class TestLostAndMalformed:
    @pytest.mark.parametrize(
        ("to", "field", "reason"),
        [("ref('e')", "id", "ephemeral"), ("ref('t')", "lower(id)", "expression")],
    )
    def test_lost_relationship_of_a_source_warns(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], to: str, field: str, reason: str
    ) -> None:
        ephemeral = _node("e", config={"materialized": "ephemeral"})
        test = _source_test(to, f"model.shop.{to[5]}", field=field)
        path = _write(tmp_path, [_node("t"), ephemeral, test], sources=[_source("raw", "a")])
        assert list(DbtParser(path).parse()) == ["t"]
        err = capsys.readouterr().err
        assert err.count("Warning: relationship of raw.a.x ") == 1 and reason in err
        DbtParser(path, exclude_patterns=["raw.*"]).parse()
        assert "Warning" not in capsys.readouterr().err

    def test_unresolved_relationship_of_a_source_names_the_tables(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        test = _source_test("var('x')", "model.shop.t")
        path = _write(tmp_path, [_node("t"), test], sources=[_source("raw", "a")])
        DbtParser(path).parse()
        assert "relationship of (t or raw.a).x " in capsys.readouterr().err

    def test_relationship_of_an_ephemeral_model_warns(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ephemeral = _node("e", config={"materialized": "ephemeral"})
        test = _relationship("e", "x", "ref('t')", "model.shop.t")
        assert list(DbtParser(_write(tmp_path, [_node("t"), ephemeral, test])).parse()) == ["t"]
        assert "Warning: relationship of e.x " in capsys.readouterr().err

    @pytest.mark.parametrize("column", ['"a" || "b"', "`a` || `b`", "[a] + [b]"])
    def test_expression_between_quoted_names_is_not_a_column(
        self, tmp_path: Path, column: str
    ) -> None:
        tests = [_test("t", "unique", column), _test("t", "not_null", column)]
        path = _write(tmp_path, [_node("t", {"a": {}}), *tests])
        assert _columns(DbtParser(path).parse()["t"]) == [("a", "")]

    def test_constraint_order_does_not_depend_on_the_file(self, tmp_path: Path) -> None:
        def child(name: str, key: str) -> dict:
            return _node(name, {"p": {"constraints": [_foreign_key("ref('u')", key)]}})

        nodes = [_node("u"), child("b", "y"), child("a", "x")]
        one = DbtParser(_write(tmp_path, nodes)).parse()
        assert _columns(one["u"]) == [("x", ""), ("y", "")]
        assert DbtParser(_write(tmp_path, nodes[::-1])).parse() == one

    def test_catalog_column_without_a_name(self, tmp_path: Path) -> None:
        path = _write(tmp_path, [_node("t", {"a": {}})], catalog=_catalog([{"type": "INT"}]))
        parser = DbtParser(path)
        assert _columns(parser.parse()["t"]) == [("a", "")]
        assert len(parser._parse_errors) == 1

    @pytest.mark.parametrize("node", ["text", None, {"resource_type": "model"}])
    def test_malformed_node(self, tmp_path: Path, node: Any) -> None:
        path = _write(tmp_path, [])
        data = json.loads(path.read_text(encoding="utf-8"))
        data["nodes"] = {"model.shop.x": node}
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(DbtManifestError, match="model.shop.x"):
            DbtParser(path).parse()

    def test_snapshot_is_drawn(self, tmp_path: Path) -> None:
        node = _node("s", resource_type="snapshot", unique_id="snapshot.shop.s")
        assert list(DbtParser(_write(tmp_path, [node])).parse()) == ["s"]

    @pytest.mark.parametrize(
        "sources",
        [["x"], {"source.shop.raw.a": {**_source("raw", "a"), "source_name": None}}],
    )
    def test_malformed_sources(self, tmp_path: Path, sources: Any) -> None:
        path = _write(tmp_path, [_node("t")])
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**data, "sources": sources}), encoding="utf-8")
        with pytest.raises(DbtManifestError, match="source"):
            DbtParser(path).parse()

    def test_relationship_without_any_table_warns(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        test = _source_test("ref('gone')")
        test["depends_on"]["nodes"] = []
        DbtParser(_write(tmp_path, [_node("t"), test])).parse()
        assert "Warning: relationship of (unknown table).x " in capsys.readouterr().err

    def test_config_null(self, tmp_path: Path) -> None:
        test = {**_test("t", "unique", "a"), "config": None}
        path = _write(tmp_path, [_node("t", {"a": {}}, config=None), test])
        assert DbtParser(path).parse()["t"].fields[0].is_unique

    def test_unknown_child_of_a_known_target(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        test = _source_test("ref('t')", "model.shop.t", "model.shop.u")
        del test["test_metadata"]["kwargs"]["column_name"]
        test["column_name"] = None
        path = _write(tmp_path, [_node("t"), _node("u"), test], sources=[_source("raw", "a")])
        DbtParser(path).parse()
        err = capsys.readouterr().err
        assert "relationship of (u or raw.a).? is not drawn: dbt doesn't say which" in err
        DbtParser(path, exclude_patterns=["u", "raw.*"]).parse()
        assert "Warning" not in capsys.readouterr().err


class TestSnowflake:
    """The sample project built in Snowflake: upper-case names, its own types."""

    def test_same_diagram_as_duckdb(self) -> None:
        entities, duckdb = _fixture("snowflake", "docs"), _fixture("1.11", "docs")
        assert _references(entities) == REFERENCES
        assert list(entities) == list(duckdb)
        for name, entity in entities.items():
            assert _keys(entity) == _keys(duckdb[name])
            assert [f.name for f in entity.fields] == [f.name for f in duckdb[name].fields]
            assert entity.is_link_table == duckdb[name].is_link_table

    def test_types(self) -> None:
        assert _columns(_fixture("snowflake", "docs")["dim_customer"]) == [
            ("id", "number"),
            ("country_id", "number"),
            ("email", "text"),
        ]


class TestNothingIsLostSilently:
    @pytest.mark.parametrize(
        "extra",
        [
            [_combination("t", "x", "y")],
            [_test("t", "accepted_values", "x"), _test("t", "not_null", "y")],
            [_relationship("t", c, "ref('gone')", "model.shop.gone") for c in "xy"],
        ],
    )
    def test_column_only_a_test_names(self, tmp_path: Path, extra: list[dict]) -> None:
        key = [_test("t", "unique", "id"), _test("t", "not_null", "id")]
        entity = DbtParser(_write(tmp_path, [_node("t", {"id": {}}), *key, *extra])).parse()["t"]
        assert sorted(f.name for f in entity.fields) == ["id", "x", "y"]
        assert _keys(entity) == ["id"]

    def test_column_only_a_filtered_test_names(self, tmp_path: Path) -> None:
        test = _test("t", "unique", "x", where="x > 0")
        field = DbtParser(_write(tmp_path, [_node("t"), test])).parse()["t"].fields[0]
        assert (field.name, field.is_unique) == ("x", False)

    def test_columns_only_a_unique_constraint_names(self, tmp_path: Path) -> None:
        node = _node("t", constraints=[{"type": "unique", "columns": ["x", "y"]}])
        entity = DbtParser(_write(tmp_path, [node])).parse()["t"]
        assert [(f.name, f.is_unique) for f in entity.fields] == [("x", False), ("y", False)]

    def test_columns_only_a_filtered_combination_names(self, tmp_path: Path) -> None:
        test = {**_combination("t", "x", "y"), "config": {"where": "x > 0"}}
        entity = DbtParser(_write(tmp_path, [_node("t"), test])).parse()["t"]
        assert [f.name for f in entity.fields] == ["x", "y"]
        assert _keys(entity) == []

    @pytest.mark.parametrize("kind", ["check", "custom"])
    def test_column_only_another_constraint_names(self, tmp_path: Path, kind: str) -> None:
        node = _node("t", constraints=[{"type": kind, "columns": ["x"], "expression": "x > 0"}])
        field = DbtParser(_write(tmp_path, [node])).parse()["t"].fields[0]
        assert (field.name, field.is_nullable, field.is_unique) == ("x", True, False)

    def test_catalog_without_tables(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        nodes = [_node(f"t{i:02}") for i in range(12)]
        path = _write(tmp_path, nodes, catalog={"nodes": {}, "sources": {}})
        DbtParser(path).parse()
        err = capsys.readouterr().err
        assert "not in catalog.json: t00, " in err and "t09 and 2 more; only" in err

    def test_table_missing_in_the_catalog(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = _write(tmp_path, [_node("t"), _node("u"), _node("v")], catalog=_catalog([]))
        DbtParser(path, exclude_patterns=["v"]).parse()
        assert "Warning: not in catalog.json: u; only " in capsys.readouterr().err
        (tmp_path / "catalog.json").unlink()
        DbtParser(path).parse()
        assert "not in catalog.json" not in capsys.readouterr().err

    def test_catalog_that_cannot_be_opened(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _write(tmp_path, [_node("t", {"a": {}})], catalog=_catalog([]))
        load = dbt_parser._load

        def denied(file: Path) -> Any:
            if file.name == "catalog.json":
                raise PermissionError(13, "Permission denied")
            return load(file)

        monkeypatch.setattr(dbt_parser, "_load", denied)
        parser = DbtParser(path)
        assert _columns(parser.parse()["t"]) == [("a", "")]
        assert "Permission denied" in parser._parse_errors[0][1]

    def test_relationship_of_a_table_that_is_not_in_the_manifest(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        test = _relationship("gone", "x", "ref('t')", "model.shop.t")
        DbtParser(_write(tmp_path, [_node("t"), test])).parse()
        err = capsys.readouterr().err
        assert "gone is not in the manifest" in err and "ephemeral" not in err


@pytest.mark.parametrize("selector", ["tag:a+1", "tag:a,tag:b", "tag:a*"])
def test_dbt_operators_are_rejected(selector: str) -> None:
    with pytest.raises(ConfigError):
        validate_selectors([selector])


def test_titles_do_not_depend_on_the_schema(tmp_path: Path) -> None:
    """A model and its source share a table name; the model's schema is the developer's own."""

    def diagram(schema: str) -> str:
        test = _relationship("a", "x", "source('raw', 'a')", "source.shop.raw.a")
        path = _write(tmp_path, [_node("a", schema=schema), test], sources=[_source("raw", "a")])
        return generate_plantuml(DbtParser(path).parse(), {})

    assert diagram("dbt_jane") == diagram("dbt_joe") == diagram("main")
    assert 'entity "a"' in diagram("main") and 'entity "raw.a"' in diagram("main")


def test_missing_type_is_written_as_for_sql(tmp_path: Path) -> None:
    entities = DbtParser(_write(tmp_path, [_node("t", {"a": {}})])).parse()
    assert "  column(a)\n" in generate_plantuml(entities, {})
    assert 'unknown a "nullable"' in generate_mermaid(entities, {})


def test_catalog_hint_names_the_dbt_2_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    DbtParser(_write(tmp_path, [_node("t")])).parse()
    DbtParser(_write(tmp_path, [_node("t")], catalog=_catalog([]) | {"nodes": {}})).parse()
    assert capsys.readouterr().err.count("--write-catalog") == 2
