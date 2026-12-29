"""Snowflake hybrid tables (#355), which older sqlglot releases can't parse and
whose inline ``INDEX`` clauses none can."""

from pathlib import Path

import pytest

from erdify import EntityInfo
from erdify.sql_parser import SqlSchemaParser

CUSTOMER = "create table CORE.CUSTOMER (ID NUMBER PRIMARY KEY);\n"


def _parse(tmp_path: Path, ddl: str) -> dict[str, EntityInfo]:
    path = tmp_path / "schema.sql"
    path.write_text(ddl, encoding="utf-8")
    return SqlSchemaParser([path], dialect="snowflake", strict=True).parse()[0]


@pytest.mark.parametrize(
    "head",
    ["create HYBRID TABLE", "create or replace hybrid table", "create hybrid table if not exists"],
)
def test_hybrid_table_is_drawn(
    tmp_path: Path,
    head: str,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    ddl = CUSTOMER + (
        f"{head} CORE.CART (ID NUMBER(38,0) PRIMARY KEY, C_ID NUMBER NOT NULL, "
        "FOREIGN KEY (C_ID) REFERENCES CORE.CUSTOMER(ID)) COMMENT = 'carts';"
    )
    cart = _parse(tmp_path, ddl)["CART"]
    assert cart.schema == "CORE"
    assert cart.fields[0].is_primary_key
    assert cart.fields[1].foreign_table == "CORE.CUSTOMER.ID"
    assert capsys.readouterr().err == "" and caplog.text == ""


def test_inline_indexes_mark_their_columns(tmp_path: Path) -> None:
    ddl = """
    create or replace hybrid table CORE.CART (
        index IX_FIRST (A),
        ID NUMBER PRIMARY KEY,
        A NUMBER(38,0),
        B VARCHAR(40),
        "c d" VARCHAR,
        E NUMBER,
        INDEX IX_MANY (B, "c d") INCLUDE (E)
    );
    """
    fields = {f.name: f for f in _parse(tmp_path, ddl)["CART"].fields}
    assert list(fields) == ["ID", "A", "B", "c d", "E"]
    assert [n for n, f in fields.items() if f.index] == ["A", "B", "c d"]
    assert not any(f.is_unique for f in fields.values())


def test_column_named_index_stays_a_column(tmp_path: Path) -> None:
    ddl = 'create hybrid table T (ID NUMBER PRIMARY KEY, INDEX NUMBER(38,0), "INDEX" VARCHAR(4));'
    assert [f.name for f in _parse(tmp_path, ddl)["T"].fields] == ["ID", "INDEX", "INDEX"]


def test_table_named_hybrid_is_not_touched(tmp_path: Path) -> None:
    assert list(_parse(tmp_path, "create table HYBRID (ID NUMBER PRIMARY KEY);")) == ["HYBRID"]


@pytest.mark.parametrize(
    "statement", ["create or replace schema DB.HYBRID", "create view V as select ID from HYBRID"]
)
def test_other_statements_ending_in_hybrid_are_read_as_they_are(
    tmp_path: Path, statement: str, caplog: pytest.LogCaptureFixture
) -> None:
    ddl = f"{statement};\ncreate table T (ID NUMBER PRIMARY KEY);"
    assert list(_parse(tmp_path, ddl)) == ["T"]  # strict: a parse error would raise
    assert caplog.text == ""


def test_if_not_exists_skips_inline_indexes_only_for_the_existing_table(tmp_path: Path) -> None:
    ddl = """
    CREATE HYBRID TABLE A.T (ID NUMBER PRIMARY KEY, X NUMBER, Y NUMBER);
    CREATE HYBRID TABLE IF NOT EXISTS A.T (ID NUMBER PRIMARY KEY, X NUMBER, INDEX IX (X));
    CREATE HYBRID TABLE IF NOT EXISTS B.T (ID NUMBER PRIMARY KEY, X NUMBER, INDEX IX (X));
    CREATE INDEX IY ON A.T (Y);
    """
    tables = _parse(tmp_path, ddl)
    assert [f.name for f in tables["A.T"].fields if f.index] == ["Y"]
    assert [f.name for f in tables["B.T"].fields if f.index] == ["X"]
