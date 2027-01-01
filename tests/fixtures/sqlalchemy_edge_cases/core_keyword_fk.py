"""A single-column Core constraint can name a target by its name instead of its key."""

from sqlalchemy import Column, ForeignKeyConstraint, Integer, MetaData, String, Table

metadata = MetaData()
code = Table(
    "code",
    metadata,
    Column("id", Integer, key="pk", primary_key=True),
    Column("pk", String(10), key="alias", unique=True),
)
usage = Table(
    "usage",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("code_pk", String(10), key="ref"),
    ForeignKeyConstraint(columns=["ref"], refcolumns=["code.pk"], link_to_name=True),
)
