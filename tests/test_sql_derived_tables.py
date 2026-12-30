"""Tables created from a query or another table (#354): CTAS, dynamic tables, CLONE, LIKE."""

from pathlib import Path

import pytest

from erdify import EntityInfo, generate_mermaid, generate_plantuml
from erdify.sql_parser import SqlSchemaParser

BASE = (
    "create table keep (id int primary key, email text not null unique, "
    "boss_id int references keep(id));\n"
)


def _parse(
    tmp_path: Path, ddl: str, dialect: str | None = "snowflake", exclude: list[str] | None = None
) -> dict[str, EntityInfo]:
    path = tmp_path / "schema.sql"
    path.write_text(ddl, encoding="utf-8")
    return SqlSchemaParser([path], dialect=dialect, exclude_patterns=exclude).parse()[0]


def _names(entity: EntityInfo) -> list[str]:
    return [f.name for f in entity.fields]


@pytest.mark.parametrize("dialect", [None, "snowflake", "postgres", "sqlite"])
def test_ctas_columns_come_from_the_select_list(
    tmp_path: Path, dialect: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    entities = _parse(
        tmp_path, BASE + "create table b as select k.id, email as mail from keep k;", dialect
    )
    assert _names(entities["b"]) == ["id", "mail"]
    assert all(f.type_str == "" and f.is_nullable for f in entities["b"].fields)
    assert capsys.readouterr().err == ""


def test_unnamed_select_items_are_left_out_with_a_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    entities = _parse(
        tmp_path, BASE + "create table b as select id, id, 1, count(*), k.* from keep k;"
    )
    assert _names(entities["b"]) == ["id"]
    err = capsys.readouterr().err
    assert err.count("Warning:") == 1
    assert "'b'" in err and "COUNT(*)" in err and "k.*" in err


def test_select_star_keeps_the_table(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    entities = _parse(tmp_path, BASE + "create table b as select * from keep;")
    assert entities["b"].fields == []
    assert "Warning: table 'b'" in capsys.readouterr().err


def test_dynamic_table(tmp_path: Path) -> None:
    entities = _parse(
        tmp_path,
        "create or replace DYNAMIC TABLE MART.DYN target_lag = '1 hour' warehouse = WH"
        " as select 1 as X;",
    )
    assert _names(entities["DYN"]) == ["X"]
    assert entities["DYN"].schema == "MART"


def test_column_list_names_the_columns_of_the_query(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    entities = _parse(
        tmp_path,
        "create or replace dynamic table MART.DYN(ID, NAME) target_lag = '1 hour'"
        " warehouse = WH as select 1, 'x';\n"
        "create table REF (ID int primary key, DYN_ID int references MART.DYN(ID));",
    )
    assert _names(entities["DYN"]) == ["ID", "NAME"]
    assert entities["REF"].fields[1].foreign_table == "MART.DYN.ID"
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("verb", ["clone", "like"])
def test_snowflake_copy_takes_columns_and_constraints(tmp_path: Path, verb: str) -> None:
    entities = _parse(tmp_path, BASE + f"create table b {verb} keep;")
    assert entities["b"].fields == entities["keep"].fields
    assert entities["b"].fields is not entities["keep"].fields
    assert entities["b"].relationships == entities["keep"].relationships


def test_mysql_like_copies_keys_but_no_foreign_keys(tmp_path: Path) -> None:
    b = _parse(tmp_path, BASE + "create table b like keep;", "mysql")["b"]
    assert b.fields[0].is_primary_key and b.fields[1].is_unique
    assert not b.fields[2].is_foreign_key


@pytest.mark.parametrize(("option", "keys"), [("", False), (" including all", True)])
def test_postgres_like_copies_keys_only_including_indexes(
    tmp_path: Path, option: str, keys: bool
) -> None:
    b = _parse(tmp_path, BASE + f"create table b (a int, like keep{option}, z int);", "postgres")[
        "b"
    ]
    assert _names(b) == ["a", "id", "email", "boss_id", "z"]
    assert b.fields[1].is_primary_key is keys and b.fields[2].is_unique is keys
    assert not b.fields[1].is_nullable  # NOT NULL is always copied
    assert not b.fields[3].is_foreign_key


@pytest.mark.parametrize(
    ("dialect", "options", "default"),
    [
        ("postgres", "", None),
        ("postgres", " including defaults", "5"),
        ("postgres", " including all", "5"),
        ("postgres", " including all excluding defaults", None),
        ("redshift", "", None),
        ("redshift", " including defaults", "5"),
        ("snowflake", "", "5"),
    ],
)
def test_like_copies_defaults_as_the_dialect_does(
    tmp_path: Path, dialect: str, options: str, default: str | None
) -> None:
    body = "like a" if dialect == "snowflake" else f"(like a{options})"
    ddl = "create table a (n int default 5);\n" + f"create table b {body};"
    assert _parse(tmp_path, ddl, dialect)["b"].fields[0].default_value == default


def test_ctas_with_an_unsupported_tail_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ddl = BASE + "create table b as select id, coalesce(id, 0) as x, email from keep frob nicate y;"
    assert list(_parse(tmp_path, ddl)) == ["keep"]
    assert "Error parsing" in capsys.readouterr().err


def test_copied_enum_column_links_to_the_enum(tmp_path: Path) -> None:
    ddl = "create type Mood as enum ('ok');\ncreate table a (m \"mood\");\ncreate table b (like a);"
    entities = _parse(tmp_path, ddl, "postgres")
    assert entities["b"].fields[0].type_str == entities["a"].fields[0].type_str == "Mood"


def test_copy_of_a_table_defined_later(tmp_path: Path) -> None:
    entities = _parse(tmp_path, "create table c clone b;\ncreate table b clone keep;\n" + BASE)
    assert list(entities) == ["c", "b", "keep"]
    assert _names(entities["c"]) == ["id", "email", "boss_id"]
    assert entities["c"].fields[2].foreign_table == "keep.id"


def test_foreign_key_added_after_the_copy_is_not_copied(tmp_path: Path) -> None:
    ddl = (
        "create table a (id int primary key);\ncreate table t (a_id int);\n"
        "create table b clone t;\nalter table t add foreign key (a_id) references a(id);"
    )
    entities = _parse(tmp_path, ddl)
    assert entities["t"].fields[0].is_foreign_key
    assert not entities["b"].fields[0].is_foreign_key


def test_constraint_on_a_copied_column(tmp_path: Path) -> None:
    b = _parse(tmp_path, BASE + "create table b (like keep, primary key (id));", "postgres")["b"]
    assert b.fields[0].is_primary_key


def test_copy_of_a_table_with_a_repeated_column(tmp_path: Path) -> None:
    b = _parse(tmp_path, "create table a (Id int, id int);\ncreate table b clone a;")["b"]
    assert _names(b) == ["Id", "id"]


def test_partly_resolved_copy_is_drawn(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    b = _parse(tmp_path, BASE + "create table b (z int, like core.ghost);", "postgres")["b"]
    assert _names(b) == ["z"]
    assert "lacks the columns of core.ghost" in capsys.readouterr().err


def test_copy_replacing_its_own_source(tmp_path: Path) -> None:
    entities = _parse(tmp_path, BASE + "create or replace table keep clone keep;")
    assert _names(entities["keep"]) == ["id", "email", "boss_id"]
    assert entities["keep"].fields[2].foreign_table == "keep.id"


def test_copy_of_a_table_replaced_later_keeps_its_foreign_keys(tmp_path: Path) -> None:
    ddl = BASE + "create table b clone keep;\ncreate or replace table keep (id int primary key);"
    entities = _parse(tmp_path, ddl)
    assert _names(entities["keep"]) == ["id"]
    assert entities["b"].fields[2].foreign_table == "keep.id"


def test_chained_copies_of_a_table_defined_last(tmp_path: Path) -> None:
    ddl = "create table b clone keep;\ncreate table c clone b;\n" + BASE
    entities = _parse(tmp_path, ddl)
    assert entities["b"].fields[2].foreign_table == "keep.id"
    assert entities["c"].fields[2].foreign_table == "keep.id"


@pytest.mark.parametrize(
    ("statement", "dialect", "copied"),
    [
        ("create table b like t", "mysql", True),
        ("create table b (like public.t including indexes)", "postgres", True),
        ("create table b (like public.t)", "postgres", False),
    ],
)
def test_copy_takes_an_earlier_unique_index(
    tmp_path: Path, statement: str, dialect: str, copied: bool
) -> None:
    ddl = f"create table t (a int);\ncreate unique index ux on t (a);\n{statement};"
    field = _parse(tmp_path, ddl, dialect)["b"].fields[0]
    assert (field.is_unique, field.index) == (copied, copied)


def test_copy_of_a_partly_resolved_copy(tmp_path: Path) -> None:
    ddl = "create table c (like b);\ncreate table b (z int, like core.ghost);"
    entities = _parse(tmp_path, ddl, "postgres")
    assert _names(entities["c"]) == _names(entities["b"]) == ["z"]


def test_copy_of_a_table_without_readable_columns_names_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ddl = BASE + "create table b as select * from keep;\ncreate table c clone b;"
    assert list(_parse(tmp_path, ddl)) == ["keep", "b"]
    assert "table 'c' is skipped: no known columns in b" in capsys.readouterr().err


def test_mysql_adds_the_selected_columns_to_the_column_list(tmp_path: Path) -> None:
    ddl = BASE + "create table b (pk int primary key, id int) as select id, email from keep;"
    assert _names(_parse(tmp_path, ddl, "mysql")["b"]) == ["pk", "id", "email"]
    assert _names(_parse(tmp_path, ddl, "postgres")["b"]) == ["pk", "id"]


def test_untyped_column_of_a_plain_table(tmp_path: Path) -> None:
    ddl = "create table t (id integer primary key, name);"
    assert _names(_parse(tmp_path, ddl, "sqlite")["t"]) == ["id", "name"]


def test_later_definition_replaces_an_unresolved_copy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    entities = _parse(
        tmp_path, "create table b clone ghost;\ncreate or replace table b (id int primary key);"
    )
    assert _names(entities["b"]) == ["id"]
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    ("statement", "dialect"),
    [
        ("create table b clone ghost;", "snowflake"),
        ("create table b like ghost;", "snowflake"),
        ("create table b clone b;", "snowflake"),
        ("create table b partition of keep for values in (1);", "postgres"),
    ],
)
def test_table_without_known_columns_is_skipped_with_a_warning(
    tmp_path: Path, statement: str, dialect: str, capsys: pytest.CaptureFixture[str]
) -> None:
    entities = _parse(tmp_path, BASE + statement, dialect)
    assert list(entities) == ["keep"]
    assert "Warning: table 'b' is skipped" in capsys.readouterr().err


@pytest.mark.parametrize("exclude", [[], ["mart.b"], ["mart.*"], ["core.b"], ["b"]])
def test_skipped_table_warning_uses_schema(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], exclude: list[str]
) -> None:
    ddl = "create table core.b (id int); create table mart.b clone ghost;"
    entities = _parse(tmp_path, ddl, exclude=exclude)
    # The skipped table must not change the surviving table's display name.
    assert list(entities) == ([] if exclude == ["b"] else ["b"])
    warning = capsys.readouterr().err
    if exclude in ([], ["core.b"]):
        assert "Warning: table 'mart.b' is skipped" in warning
    else:
        assert warning == ""


def test_excluded_tables_do_not_warn(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ddl = BASE + "create table b as select * from keep;\ncreate table c clone ghost;"
    assert list(_parse(tmp_path, ddl, exclude=["b", "c"])) == ["keep"]
    assert capsys.readouterr().err == ""


def test_untyped_columns_render(tmp_path: Path) -> None:
    entities = _parse(tmp_path, BASE + "create table b as select id from keep;")
    assert "column(id)\n" in generate_plantuml(entities, {})
    assert "unknown id" in generate_mermaid(entities, {})
