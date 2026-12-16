"""Data classes for erdify."""

from dataclasses import dataclass, field
from typing import Dict, List, Tuple


@dataclass
class FieldInfo:
    """Represents a database field/column.

    Attributes:
        name: Column / attribute name.
        type_str: Type as written in the source (or the mapped Python type for
            Django unless ``django_raw_types``; the lower-cased SQL type for DDL).
        is_primary_key: Part of the primary key.
        is_foreign_key: References another table.
        is_nullable: Column accepts ``NULL``.
        foreign_table: Referenced ``"table.column"`` when ``is_foreign_key``;
            ``"schema.table.column"`` when the source names the schema, when
            SQLAlchemy resolves an unqualified target in its
            ``MetaData(schema=...)``, or, for SQL DDL, when the table the
            reference resolves to is in a schema (an unresolved reference
            keeps the schema it names).
        index: Column is indexed.
        default_value: Default value as source text, if any.
        is_unique: Unique on its own (implies a 1:1 relationship when the
            column is also a foreign key). Never set on a table's *sole*
            primary-key column, which the key already makes unique; a member
            of a composite primary key keeps its own uniqueness (#331), see
            :func:`normalize_key_uniqueness`.
        foreign_entity: Name of the referenced entity (its key in the entities
            dict), set by a reader that knows it exactly (dbt, #356). It then
            decides the edge instead of ``foreign_table``: no edge if that
            entity is not drawn.
    """

    name: str
    type_str: str
    is_primary_key: bool = False
    is_foreign_key: bool = False
    is_nullable: bool = False
    foreign_table: str | None = None
    index: bool = False
    default_value: str | None = None
    is_unique: bool = False
    foreign_entity: str | None = None


@dataclass
class EnumInfo:
    """Represents an enum type.

    Attributes:
        name: Enum class (or SQL type) name.
        values: Enum members, in declaration order.
    """

    name: str
    values: List[str] = field(default_factory=list)


@dataclass
class EntityInfo:
    """Represents a database table/entity.

    Attributes:
        name: Class name (or table name for SQL DDL); the key in the entities
            dict. Same-name SQL tables in different schemas are each named
            ``schema.table``; one declared without a schema keeps its bare
            name (#353). Same-name model classes in different modules are
            each named ``module.Class`` (``billing.models.Address``, #367)
            when more than one of them is built (before ``--exclude``).
        table_name: Database table name.
        fields: Columns, in declaration order.
        relationships: ``(target, type, attribute)`` tuples, where ``target`` is
            the related entity name and ``type`` is one of ``"one"``, ``"many"``,
            ``"one_to_one"``, ``"many_to_many"``.
        is_link_table: A detected many-to-many join table (see
            :func:`is_structural_link_table`).
        base_classes: Names of the class's direct base classes.
        source: The model kind that produced the entity: one of ``MODEL_SOURCES``
            (``sqlmodel``, ``sqlalchemy``, ``django``, ``dataclass``,
            ``pydantic``), ``sql`` for SQL DDL or ``dbt`` for a dbt manifest.
        nullable_relationships: Attribute names of ``"one"`` relationships whose
            reference is optional (e.g. ``user: User | None``); drawn as
            zero-or-one on the target side. Foreign-key columns carry their own
            ``FieldInfo.is_nullable`` instead.
        inverse_relationships: Relationship attribute -> the attribute of the
            other side's relationship it pairs with, when the source names it
            (SQLAlchemy / SQLModel ``back_populates=``). Both sides are then
            drawn as one edge.
        schema: The database schema the table is in: a schema-qualified SQL
            table (``core.customer``), SQLAlchemy / SQLModel
            ``__table_args__ = {"schema": ...}``, a Core ``Table(...,
            schema=...)`` or a declarative base's ``MetaData(schema=...)``.
            None when the source names none.
        module: The dotted Python module the class (or Core table) is
            defined in, named from its package: the directories above the
            file with an ``__init__.py`` (``shop/models.py`` in package
            ``shop`` -> ``shop.models``). None for SQL DDL and dbt.
        app: The Django app label (``Meta.app_label``, else the app's
            ``AppConfig`` or package). None for every other source.
        group: What a dbt project groups the table by: the top folder a model,
            seed or snapshot is in (``marts`` for ``models/marts/finance/x.sql``),
            or the name of a source. It doesn't depend on the dbt target,
            unlike ``schema``. None for a file directly in its resource folder
            and for every other source.
    """

    name: str
    table_name: str
    fields: List[FieldInfo] = field(default_factory=list)
    relationships: List[Tuple[str, str, str]] = field(
        default_factory=list
    )  # (target, type, attribute_name)
    is_link_table: bool = False
    base_classes: List[str] = field(default_factory=list)
    source: str = "sqlmodel"
    nullable_relationships: List[str] = field(default_factory=list)
    inverse_relationships: Dict[str, str] = field(default_factory=dict)
    schema: str | None = None
    module: str | None = None
    app: str | None = None
    group: str | None = None


def normalize_key_uniqueness(fields: List[FieldInfo]) -> None:
    """Clear ``is_unique`` on a sole primary-key column, where it is redundant.

    A member of a composite primary key is not unique by the key, so its own
    ``unique`` / single-column unique constraint stays (#331). Shared by every
    parser backend, which keep ``is_unique`` as declared until this runs.
    """
    pks = [f for f in fields if f.is_primary_key]
    if len(pks) == 1:
        pks[0].is_unique = False


def is_sole_primary_key(field: FieldInfo, fields: List[FieldInfo]) -> bool:
    """Whether ``field`` is the only primary-key column among ``fields``."""
    return field.is_primary_key and sum(f.is_primary_key for f in fields) == 1


def is_structural_link_table(fields: List[FieldInfo]) -> bool:
    """Return True if fields describe a join table: a composite primary key
    made up entirely of foreign keys, with no payload columns.

    This covers binary association tables (two FKs) as well as ternary and
    higher-order ones (three or more FKs), regardless of the class or table
    name (#35, #118). A single-column PK/FK is an extension table, not a join
    table, so at least two columns are required.

    Shared by every parser backend so the definition cannot drift between them.
    """
    if len(fields) < 2:
        return False
    return all(f.is_foreign_key and f.is_primary_key for f in fields)
