---
description: "What the AST parser cannot see in Python models — runtime-constructed classes, most of __table_args__, composite foreign keys, settings inside sa_column — and what to do about each."
---

# Python Parsing Limitations

erdify reads your models with the standard library's `ast` module. It never
imports them, so it sees **the text of the file, not the classes Python would
build from it**. Almost every limitation below follows from that one fact.

The [SQL DDL frontend](sql.md#deferred-not-supported) and
[dbt projects](dbt.md#not-supported) have their own lists.

!!! tip "How to tell"
    Render to `--format json` and look at what erdify actually extracted. It is
    the fastest way to confirm whether a field, key or relationship was seen.
    See [Troubleshooting](../troubleshooting.md).

## Only scanned files exist

Class names, relationship targets and foreign keys are resolved **within the set
of files the scan selected**. `--include` defaults to `models.py`, so a model
that lives anywhere else is invisible — and a relationship pointing at it
silently produces no line:

```python
# app/models.py                     # other/entities.py holds Team
class Hero(SQLModel, table=True):
    team_id: int = Field(foreign_key="team.id")
    team: Optional["Team"] = Relationship()
```

erdify draws `Hero` with a `foreign_key(team_id)` column and **no relationship
to `Team`**, because `Team` was never parsed. Widen the scan:

```bash
erdify . --include models.py entities.py
```

## Anything built at runtime

| Construct | What erdify does |
|---|---|
| `Model = type("Model", (SQLModel,), {...})` | Invisible — there is no `class` statement to walk. |
| A class defined inside a factory function | Picked up, but under its **source** name: `class _Generated` inside `make_model()` becomes entity `_Generated` / table `__generated`, not whatever the factory returns. |
| Fields attached with `setattr()` or in a loop | Invisible. Only class-body assignments and annotations are read. |
| Fields under `if TYPE_CHECKING:` | Invisible. |
| Models registered by a third-party package | Invisible unless their source is in the scanned files. |
| A **base class** defined outside the scan (`ninja.Schema`, a shared internal `BaseSchema`) | Its subclasses are skipped, because the inheritance chain to `BaseModel` cannot be resolved. The same goes for a base built on an aliased import (`from pydantic import BaseModel as PydBase`). Name it with [`--base-classes`](../usage/cli.md#bases-defined-outside-the-scan-base-classes). |

If your schema is genuinely assembled at runtime, an import-based tool is the
right instrument — see the [comparison](../comparison.md).

## Non-literal `__tablename__`

The table name is read only when it is a string literal. Anything else falls
back to the default name (for SQLModel the lower-cased class name), **without a
warning**:

```python
class Computed(SQLModel, table=True):
    __tablename__ = "prefix_" + "computed"   # erdify reports: computed
```

The same applies to a `declared_attr`-computed `__tablename__`. A SQLAlchemy
subclass of a mapped class that gets its table name from a `declared_attr`
(e.g. on a mixin) is not drawn, and its columns are not added to the parent's
table either. Django's
`Meta.db_table` *is* read when it is a literal.

## `__table_args__` is mostly not read

Only single-column uniqueness inside `__table_args__` reaches the diagram:

```python
class Match(Base):
    __table_args__ = (
        ForeignKeyConstraint(["season_year", "season_league"],
                             ["season.year", "season.league"]),
        UniqueConstraint("slug"),
        Index("ix_match_played_at", "played_at"),
    )
```

- **Composite foreign keys** are missed entirely — the columns appear as plain
  columns and no relationship is drawn. (Composite *primary* keys are fine; see
  below.)
- A single-column `UniqueConstraint("col")` or `Index("ix", "col", unique=True)`
  marks `col` as unique (`UK`, and 1:1 when it is a foreign key). A string
  names the database column, so it matches an explicit name set with
  `mapped_column("col", ...)`, `mapped_column(..., name="col")`,
  `Field(sa_column=Column("col", ...))` or `Field(sa_column_kwargs={"name": "col"})`;
  a bare reference (`UniqueConstraint(attr)`) names the attribute. Composite
  constraints, partial indexes (`postgresql_where=` / `sqlite_where=`) and
  non-unique `Index` entries are ignored; the index marker comes only from
  per-column `index=`. These constraints are read only when `__table_args__`
  is assigned directly in the model class: one inherited from a mixin or
  returned by a `@declared_attr` method is not seen.
- `"schema"` is read into the entity's `schema` (API and
  [JSON](../usage/output-formats.md#json)), as SQLAlchemy takes it: the
  class's own `__table_args__`, else the one a mixin or abstract base passes
  on (a mapped parent alone doesn't, unless it declares it with
  `@declared_attr`). Without a `"schema"` (or with `None`),
  the table is in the default schema of the declarative base's
  `metadata = MetaData(schema=...)`. A `@declared_attr` `__table_args__` is
  read when its body is a single `return`. A Core `Table(...)` takes its
  `schema=`, else that of its metadata: a module-level `MetaData(schema=...)`
  variable (from the table's own file, else the one scanned file defining
  it) or `Base.metadata`. A non-literal value (`{"schema": SCHEMA}`, a tuple ending in a variable), a
  metadata reached any other way (`md = Base.metadata`, a `MetaData` passed
  to `declarative_base()` / `registry()`) and a variable defined in several
  other files give no schema. A foreign key naming a schema
  (`ForeignKey("core.customer.id")`) is drawn to the table of that name in
  that schema; two tables of the same name in different schemas are told
  apart in the diagram (PlantUML titles their boxes `schema.table`). A schema
  erdify doesn't read (a non-literal one) draws no edge from a foreign key
  that names it ([#353](https://github.com/devsuit-berlin/erdify/issues/353)).
  An unqualified foreign key (`ForeignKey("customer.id")`) on a table whose
  metadata has a default schema (`MetaData(schema="core")`) targets that
  schema, as in SQLAlchemy: `foreign_table` is `core.customer.id`
  ([#370](https://github.com/devsuit-berlin/erdify/issues/370)). It is
  qualified only when erdify sees a `customer` table in that schema: a target
  whose schema it can't read keeps `customer.id`, and its edge.

A Django model's `__table_args__` is ignored, as Django ignores it. Django's
own single-field `Meta.constraints` / `Meta.unique_together` uniqueness is read
([Django](django.md)); composite ones and `Meta.indexes` are not.

## Composite keys

**Composite primary keys work.** Several columns marked `primary_key=True` are
all rendered as primary keys, and the structural link-table detection depends on
exactly that.

**Composite foreign keys do not**, because SQLAlchemy can only express them
through `__table_args__` (above). A multi-column foreign key produces plain
columns and no relationship line.

## Settings inside `sa_column`

With SQLModel's `Field(sa_column=Column(...))`, erdify reads only the column
name (`Column("tag_code", ...)`). The other settings of that `Column` — a
`ForeignKey(...)`, `unique=`, `primary_key=`, `nullable=` — are **not** read;
declare them on `Field()` instead:

```python
# foreign key not detected
team_id: Optional[int] = Field(default=None, sa_column=Column(Integer, ForeignKey("team.id")))

# detected
team_id: Optional[int] = Field(default=None, foreign_key="team.id")
```

## Classic `Column()` attributes are not read

Only SQLAlchemy 2.0's annotated style (`id: Mapped[int] = mapped_column(...)`)
is read. Classic declarative attributes (`id = Column(Integer, ...)`) have no
annotation, so they are not drawn as columns. A class needs at least one
`Mapped[...]` (or `WriteOnlyMapped` / `DynamicMapped`) member of its own to be
detected; one mixing both styles shows only its `Mapped` columns. A
single-table subclass of an undetected class does not add its columns to any
table either.

## Tables declared outside a class body

A mapped class is read from its class body: `__tablename__` plus `Mapped[...]`
members, under any declarative base (`class Base(DeclarativeBase)`,
`Base = declarative_base()`, or the `@registry.mapped` decorator). Core tables
are drawn too:

- **Every module-level `name = Table(...)`** becomes an entity named after the
  variable. One whose columns form a composite primary key made up of foreign
  keys (two FKs or more, no payload columns) is a link table, drawn as the path
  of a many-to-many. Column options are read as SQLAlchemy applies them: a
  column is nullable unless it is a primary key or says `nullable=False`, and a
  `ForeignKey`-only column has the referenced column's type. Single-column
  `PrimaryKeyConstraint`, `ForeignKeyConstraint`, `UniqueConstraint` and
  unique `Index` arguments count; column types are shown as their Python type
  (`Integer` → `int`, `Enum(Status)` → `Status`).
- **A class with `__table__ = Table(...)`** (inline, or a module-level table
  variable) is drawn under the class name with that table's name and columns,
  and the relationships its body declares.
- **Imperative mapping**, `registry.map_imperatively(Cls, table,
  properties={...})`, anywhere in a scanned file (also inside a
  `start_mappers()` function), draws `Cls` with the table's name and columns.
  A plain class or a dataclass can be mapped this way, also one imported from
  a domain module (`map_imperatively(model.Customer, customers)`).

Not read:

- A `Table(...)` that is not assigned at module level (e.g. created inside a
  function), one without `Column(...)` arguments (a reflected
  `Table("t", metadata, autoload_with=engine)`), or one without a metadata
  argument (another library's `Table`).
- A `__table__` that is neither a `Table(...)` nor a table variable
  (`tables["engineer"]`, a function call): the class is not drawn, and a
  single-table subclass of it does not add its columns to any table.
- A table variable that the mapping file imports is found when one scanned
  file defines it; when several do, the class is not mapped. Two Core tables
  with the same variable name in different files are drawn once. erdify
  warns with the file names. Rename the variables to draw both tables.
- The relationships of `map_imperatively()` have no annotation, so their
  cardinality is inferred like SQLAlchemy does: a foreign key from the mapped
  table to the target's table makes a to-one reference, otherwise it is a
  collection (`uselist=False`: to-one); a self-referential one is a collection
  unless it sets `remote_side=`. `foreign_keys=` and `primaryjoin=` are not
  read, and `properties=` must be a dict literal. Whether a foreign key
  points at the target's table is decided by table name, without its schema
  ([#372](https://github.com/devsuit-berlin/erdify/issues/372); see
  [`__table_args__`](#__table_args__-is-mostly-not-read)).

## Column type aliases

SQLAlchemy column type aliases are resolved like Python resolves the name when
the class body runs: a module-level `Annotated[...]` alias whose metadata
holds a `mapped_column(...)` (`intpk = Annotated[int,
mapped_column(primary_key=True)]`, also `X: TypeAlias = ...`, a re-export
`UserId = intpk`, or one built on another alias: `Annotated[intpk, ...]`).

- In the model's module, the name's last module-level binding **before the
  class** counts; a rebinding after it does not.
- An import is followed into the scanned file it names: relative, absolute
  (when several scanned files match, the one in the importing file's package
  wins; if that still leaves several, the alias applies only if all of them
  define the same one), renamed, or `*` (in order, honouring `__all__`, and through further
  star imports). An import from elsewhere (`from uuid import UUID`), a
  function, a class or any other binding means the name is not an alias there.
- A name the module does not bind at all (e.g. imported under
  `TYPE_CHECKING`) uses the alias of that name if it is defined identically
  wherever it is defined and is not a model class's name, also when it is
  built on another alias (`UserId = intpk`).
- Only module-level statements count, not ones inside `if` / `try` blocks. A
  module-qualified alias (`Mapped[coltypes.intpk]`) is not expanded.
- Other `Annotated` aliases (e.g. Pydantic's `PositiveInt`) keep their name as
  the type. A PEP 695 `type X = ...` alias is not read, since SQLAlchemy does
  not take a `mapped_column()` from it, and neither is a subscripted one
  (`Pk[int]`).
- Only SQLAlchemy models read `mapped_column()` metadata and column type
  aliases; SQLModel, Pydantic and dataclass fields keep the alias name and get
  no settings from it. SQLModel models read a `Field()` in inline
  `Annotated[...]` metadata (`id: Annotated[int, Field(primary_key=True)]`)
  the way SQLModel 0.0.32 and later do: the first `Field()` of a top-level
  `Annotated[...]` applies (not one inside `Optional[...]`), an assigned plain
  value is its default, and an assigned `Field()` replaces it. Older SQLModel
  releases ignore it, so their tables differ. A module-level alias of such an
  `Annotated[...]` is not expanded.
- The defining module must be scanned: with the default `--include models.py`,
  aliases in `coltypes.py` are only found with `--include '**/*.py'` (or a
  pattern that matches the file).

## Relationships need an annotation

The relationship target comes from the **annotation**, not from the call
argument. An annotated attribute works whether the target is a real name or a
string; a bare assignment is ignored:

```python
annotated: Mapped["Coach"] = relationship("Coach")   # drawn
bare = relationship("Coach")                          # ignored
```

A SQLAlchemy `@declared_attr` method (the form SQLAlchemy requires for a
relationship on a mixin) is read like that annotated attribute when it has a
return annotation and its body is a single `return` (after a docstring):

```python
@declared_attr
def owner(cls) -> Mapped["Owner"]:                    # drawn
    return relationship()
```

The same goes for one that returns `mapped_column(...)`. One without a return
annotation, or with more statements, is not read, although SQLAlchemy maps it.
A `@declared_attr.cascading` column is drawn once, on the table of the class
that inherits it first; SQLAlchemy repeats it on every joined-table subclass's
table.

The annotation must name **exactly one class**, possibly optional (`X | None`,
`Optional[X]`, `Union[X, None]`), wrapped (`Mapped`, `Annotated`), or in a
collection (`list`, `set`, `Sequence`, `Iterable`, `tuple[X, ...]`, a mapping's
value, and SQLAlchemy's collection-only `WriteOnlyMapped` / `DynamicMapped`). A union of several classes
(`Mapped[Union["Cat", "Dog"]]`) names no single class, so nothing is drawn for
it (SQLAlchemy maps it to the first one,
[#319](https://github.com/devsuit-berlin/erdify/issues/319)). A type alias for a relationship (`Mapped[ChildList]`) is taken as a class
name, so it draws an edge only if a model of that name exists.
A module-qualified name (`schemas.User`) resolves by its last part inside `relationship()` /
`Relationship()`; on a plain Pydantic / dataclass field it stays a column,
because it may be an external class that shares a model's name.

Django is the exception: its relationship fields are calls, so string targets
(`"Author"`, `"catalog.Author"`, `"self"`) and direct class references are all
resolved from the call argument.

## Both sides of a relationship

A relationship declared on both models (`User.posts` and `Post.user`) is drawn
as **one edge**. Each end shows what its own side declares: `list[Post]` on
`User` and `user: User | None` on `Post` give `Post }o--o| User`, and a list on
both sides gives `}o--o{`. The edge is drawn from the model whose name sorts
first (by code point, so case-sensitive) and labelled with that side's
attribute; for a self-reference, from the attribute whose name sorts first. So
the edge's text does not depend on file order (its position among the other
edges still follows the models' order). Within a model, a guessed pair can
still change when you reorder ambiguous declarations, since ties go by
declaration order (see below); `back_populates` removes the ambiguity.

Which two attributes form a pair:

- **Named explicitly:** a SQLAlchemy / SQLModel `back_populates=` (also in
  SQLModel's `sa_relationship_kwargs`) pairs exactly with the attribute it
  names; mutual declarations win over one-sided ones. A name the other model
  does not declare is ignored and the pair is guessed. (`backref=` and
  Django's `related_name` create the other side implicitly, so there is
  nothing to pair.)
- **Guessed** for everything else, e.g. Pydantic and dataclass models, which
  have no such marker. Each reference of the model whose name sorts first folds
  at most one reference declared back from the other model, preferring the
  inverse cardinality (a `list[Post]` pairs with a `User` reference) and
  attributes named after the class they point at (`Post.user` / `User.posts`,
  also `categories` for `Category`); ties go by declaration order.
  - Every reference left over gets its own edge, so `Post.author` beside
    `Post.user` is a second edge.
  - A reference back with a *different* cardinality is folded too, because it
    may be the other side of a 1:1 (`User.profile` / `Profile.user`), and is
    then drawn 1:1 (`||--||`). Two independent references in opposite
    directions (`User.pinned_post` and `Post.author`) therefore show as one
    1:1 edge; use `back_populates` where the framework has it to keep them
    apart.
  - A self-reference has no other model, so only an N:1 / 1:N inverse is
    folded: `Node.parent` and `Node.children` are one edge, while
    `Employee.manager` and `Employee.mentor`, or two `ManyToManyField("self")`
    fields, stay two.

A foreign-key column already draws the edge between two models, so their
declared relationships (which usually mirror it) are not drawn again. A
many-to-many is the exception: it never mirrors a foreign-key column, so a
Django `ManyToManyField` is drawn even when a foreign key also connects the
two models.

## Keyless models

Pydantic models and dataclasses have no keys to read. Without `--infer-keys`,
`id` and `<x>_id` stay ordinary columns and no relationships are drawn — see
[Filtering & Key Inference](../usage/filtering.md). Inference is a heuristic on
names, so it can be wrong in both directions.

A Pydantic field annotated `Final` with a default (`version: Final[int] = 1`)
is drawn as a field. Pydantic 2 treats it as a class variable instead, which
it deprecated in 2.11, announcing that it becomes a field in Pydantic 3, as in
a dataclass.
Annotate a class variable with `ClassVar` to leave it out.

A leading underscore (`_balance: int`) marks a private attribute in Pydantic,
but a dataclass draws it like any other field. For double leading underscores
(`__balance`), erdify uses the spelling in the source, without Python's name
mangling. A subclass and its base declaring the same double-underscore
name therefore share one field in the diagram.

## Deferred / Not supported

| Item | Status |
|------|--------|
| Runtime-constructed models (`type()`, registries) | Not supported by design (no imports) |
| Fields added via `setattr` / loops / `if TYPE_CHECKING` | Not supported |
| Non-literal `__tablename__` / `declared_attr` | Falls back to the class name, silently; a SQLAlchemy class with a `declared_attr` table name is not drawn ([details](#non-literal-__tablename__)) |
| Non-literal Django `db_column` / `Meta.db_table` | Falls back to the attribute name / Django's default table name, silently |
| Non-literal `CompositePrimaryKey(*names)` arguments | No implicit `id` is added, but no column is marked as the primary key |
| `__table_args__` (composite FKs, composite `UniqueConstraint`, partial or non-unique `Index`) | Not read; single-column `UniqueConstraint` / unique `Index` and `"schema"` are read |
| A reference to a model name defined in several modules that its file neither defines nor imports (`address: Address` with no `from billing.models import Address`) | Not drawn; a warning on stderr names the candidates. Same-name model classes are otherwise kept apart as `module.Class` ([#367](https://github.com/devsuit-berlin/erdify/issues/367)) |
| A foreign key by table name that cannot distinguish same-name model classes | No edge. A warning on stderr names the field and candidates ([#438](https://github.com/devsuit-berlin/erdify/issues/438)) |
| A model class and a same-name class that is not a model (a plain class) in another module | Only the one scanned last is kept; a model hidden this way is reported on stderr |
| Same-name model classes when one of them extends a namesake (`class Item(Item)`) | Not kept apart: the namesake handling below (`class Item(Item)`) applies, and the others collapse to the class scanned last |
| Same-name model classes defined under a module-level `if` / `try` | Not kept apart: only top-level definitions are. Without top-level namesakes the class scanned last is kept, with a warning on stderr; next to them it stays a separate entity under its plain name |
| A package re-export other than a top-level `from .x import Name` / `from .x import *` (one under `try` / `except` / `if`, a renamed one; `if TYPE_CHECKING:` imports don't count, as nothing exports them at runtime) | Not followed: a reference imported through it is not drawn, and is reported on stderr |
| A Django models file that gets `models` through a project wrapper (`from core.db import models`), with same-name models in several apps | Its `ForeignKey("Model")` strings are not resolved among them: no edge, no warning |
| Same-name enum classes in different modules | One enum, the class scanned last; a field of either type uses it |
| Same-name SQLAlchemy Core `Table` variables in different modules | Only the first one scanned is drawn, with a warning |
| A dotted reference longer than the scanned module path (`relationship("app.billing.models.Address")` with the scan inside `app`) | Not resolved among same-name classes: no edge, no warning |
| Django composite `Meta.unique_together` / `Meta.constraints`, conditional or expression `UniqueConstraint`, `Meta.indexes` | Not read; a single-field, unconditional unique constraint is |
| Django app label from an `AppConfig` named in `INSTALLED_APPS` (`"shop.apps.Custom"`), or a non-literal `label` | The app's default `AppConfig` or the package name is used |
| Django base built on a class outside the scanned files (`class Stamped(LibBase)`) | Read like an abstract model: its fields are columns. A scanned plain class (not a `models.Model` subclass, also on `Generic[...]` / `Protocol` / `ABC`) adds none |
| Django `to_field=` naming a field the target inherits from a multi-table parent | Drawn to the parent's column; Django rejects it (`FieldError`) |
| A foreign key to a Django model with a `CompositePrimaryKey` | Drawn to `<table>.id`, which doesn't exist; Django doesn't support such a key and rejects it |
| Django `AUTH_USER_MODEL` | Not read from `settings.py`; the one scanned model built on `AbstractBaseUser` is assumed, else `auth.User` |
| Django contrib bases imported under another name (`import AbstractUser as Base`), or subclassing the concrete `auth.User` | Fields of the contrib base are not added |
| A base class named `AbstractUser` / `AbstractBaseUser` / `PermissionsMixin` imported from a non-Django module, while another scanned file imports Django's | Gets Django's fields: base classes are resolved by name across the scan. Relation targets, by contrast, follow each module's own imports |
| Django table names longer than the database's identifier limit | Shown in full; Django truncates them per backend (e.g. 63 characters on PostgreSQL) |
| Enum bases (`IntEnum`, `StrEnum`, `Flag`, `IntFlag`, …) | Recognised by name, not by import: a scanned class of that name (a model called `Flag`) shadows the enum base for every file, and an unscanned class of that name is taken for the enum base |
| SQLAlchemy `x: Mapped[T] = <value>` without `mapped_column()` | Not drawn for a constant or a member of the column's own type / a scanned enum (`= Status.NEW`), as SQLAlchemy maps no column. Any call, name or other attribute (`= datetime(2020, 1, 1)`, `= Defaults.NAME`) is still drawn as a column, since it may be a `mapped_column()` |
| Composite foreign keys | Not supported |
| Settings inside `sa_column=Column(...)` (foreign key, `unique=`, `nullable=`, …) | Not read; only the column name is ([#309](https://github.com/devsuit-berlin/erdify/issues/309)) |
| Unannotated `x = relationship("Target")` | Not detected |
| SQLAlchemy `@declared_attr` without a return annotation, or with a body other than a single `return` | Not read ([details](#relationships-need-an-annotation)) |
| A table model extending a same-named table model (`class Item(Item)` with a `__tablename__` / Django model of its own) | Only the extending class is drawn; the base's table is not. A non-table base (SQLModel without `table=True`, Pydantic, mixin, abstract model) is inherited from |
| SQLAlchemy `@declared_attr.cascading` column on a joined-table hierarchy | Drawn on the first table only, not repeated on each subclass's table |
| A to-one relationship whose reverse one-to-one foreign key erdify can't see (inside `sa_column=`, `ForeignKeyConstraint`) or isn't unique, or whose class also has a foreign key to the target's table (`foreign_keys=` picks the other one) | Optionality comes from the annotation |
| Relationships declared on a SQLAlchemy single-table inheritance subclass, or pointing at one | Not drawn; the subclass's columns and foreign-key edges are, on the parent's table ([#317](https://github.com/devsuit-berlin/erdify/issues/317)) |
| ninja-style `ModelSchema` (fields from an inner `Meta`/`Config`) | Detected and skipped with a warning, rather than drawn empty ([#171](https://github.com/devsuit-berlin/erdify/issues/171)) |
| `attrs` / `msgspec` models | Not supported ([erdantic](../comparison.md) covers these) |
| Live database introspection | Not supported by design |

Hitting one of these in a way that looks fixable within the AST approach? Please
[open an issue](https://github.com/devsuit-berlin/erdify/issues) — several of
these are "not implemented yet" rather than "impossible".
