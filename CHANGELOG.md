# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- `CREATE TABLE … LIKE` now follows PostgreSQL's copy options for sqlglot
  dialects derived from PostgreSQL, including RisingWave and Materialize.
  SingleStore now follows MySQL for `CREATE TABLE … AS SELECT` with a column list
  ([#407](https://github.com/devsuit-berlin/erdify/issues/407)).

### Output changes

- In PostgreSQL dialects, copied columns can lose primary keys, unique keys
  and defaults that the `LIKE` clause did not request. SingleStore tables can
  gain selected columns missing from the column list
  ([#407](https://github.com/devsuit-berlin/erdify/issues/407)).

## [1.11.2] - 2026-12-29

### Fixed

- A foreign key that cannot distinguish same-name models now reports the
  field and candidate classes on stderr. It still draws no edge
  ([#438](https://github.com/devsuit-berlin/erdify/issues/438)).
- Django default table names now respect aliased `AppConfig` imports and
  Python's method resolution order for local config classes
  ([#284](https://github.com/devsuit-berlin/erdify/issues/284)).
- SQLAlchemy relationship inference now distinguishes same-name tables in
  different schemas, including a table without a schema. An unqualified
  foreign key uses the default schema of its `MetaData` when present
  ([#372](https://github.com/devsuit-berlin/erdify/issues/372)).

### Output changes

- PlantUML uses module-qualified names for same-name classes whose titles
  still collide after adding the schema. Regenerate affected diagrams once
  for `--check` to pass ([#438](https://github.com/devsuit-berlin/erdify/issues/438)).
- Django tables can gain a different app label prefix for aliased or
  multiply inherited configs. Regenerate affected diagrams once for
  `--check` to pass
  ([#284](https://github.com/devsuit-berlin/erdify/issues/284)).
- With same-name tables in different schemas, JSON can now show a collection
  for a `map_imperatively()` relationship or mark a reverse one-to-one as
  optional. Regenerate affected files once for `--check` to pass
  ([#372](https://github.com/devsuit-berlin/erdify/issues/372)).

## [1.11.1] - 2026-12-29

### Fixed

- A SQL table is no longer hidden when `--sources` filters out all
  same-name Python models in different modules
  ([#384](https://github.com/devsuit-berlin/erdify/issues/384)).
- SQL columns with a quoted enum type such as `"billing.state"` now use the
  exact enum name before trying `state` ([#336](https://github.com/devsuit-berlin/erdify/issues/336)).
- A link table with two foreign keys keeps its relationship to the remaining
  parent when `--exclude` or `--dbt-select` filters out the other one
  ([#414](https://github.com/devsuit-berlin/erdify/issues/414)).
- Dataclasses now include fields and relationships whose names start with
  an underscore, such as `_balance`. Pydantic private attributes stay hidden
  ([#341](https://github.com/devsuit-berlin/erdify/issues/341)).
- erdify now warns when SQLAlchemy Core tables in different files share
  a variable name and only the first table is drawn
  ([#313](https://github.com/devsuit-berlin/erdify/issues/313)).

### Output changes

- Mixed Python and SQL diagrams can regain tables hidden by filtered
  models. Regenerate affected files once for `--check` to pass
  ([#384](https://github.com/devsuit-berlin/erdify/issues/384)).
- Diagrams can now include previously missing enums with dots in their
  names. JSON `used_by` reflects the same match. Regenerate affected files
  once for `--check` to pass ([#336](https://github.com/devsuit-berlin/erdify/issues/336)).
- Diagrams where one parent of a two-key link table is missing (filtered
  out or not scanned) can gain a link-table edge in PlantUML, Mermaid, JSON
  and HTML. Regenerate affected files once for `--check` to pass
  ([#414](https://github.com/devsuit-berlin/erdify/issues/414)).
- Dataclass diagrams can gain columns or relationships for underscore-prefixed
  fields. Regenerate affected files once for `--check` to pass
  ([#341](https://github.com/devsuit-berlin/erdify/issues/341)).

## [1.11.0] - 2026-12-16

### Added

- dbt: `EntityInfo.group` and the JSON key `group` name the top folder of a
  model, seed or snapshot (`marts`), or the source
  ([#418](https://github.com/devsuit-berlin/erdify/issues/418)).
- Python API: `Project.messages` has the notes and warnings `load_project`
  prints to stderr, from every parser, and `load_project(path, quiet=True)`
  returns them without printing
  ([#419](https://github.com/devsuit-berlin/erdify/issues/419)).
- Python API: `DbtManifestError`, raised for a `.json` input that is not a dbt
  manifest, is public. It is still a `ValueError`.

### Changed

- Docs: dbt projects work with erdify-studio 0.2.2 or newer, see
  [Arrange with erdify-studio](https://erdify.devsuit.io/usage/studio/).

### Output changes

- `--format json`: every entity gains the `group` key (`null` except for dbt); a
  committed `.json` file fails `--check` once
  ([#418](https://github.com/devsuit-berlin/erdify/issues/418)).

## [1.10.0] - 2026-12-16

### Added

- dbt: `erdify target/manifest.json` draws a dbt project's models, seeds,
  snapshots and joined sources, with primary keys and relationships from its
  tests and constraints. dbt writes the file without a warehouse connection.
  With `catalog.json` in the same folder, all columns and their real types are
  drawn. `--dbt-select` (`dbt_select`) draws only the tables with a tag, in a
  folder or of a package. Supported: dbt Core 1.8 to 1.11 and dbt 2. See
  [dbt Projects](https://erdify.devsuit.io/frameworks/dbt/)
  ([#356](https://github.com/devsuit-berlin/erdify/issues/356)).
- `--format json`: `source` can be `dbt`.
- Docs: a [Snowflake page](https://erdify.devsuit.io/frameworks/snowflake/) with
  both ways to draw a Snowflake schema, a `GET_DDL` export and a dbt project.

## [1.9.1] - 2026-12-16

### Added

- Docs: how to draw a Snowflake schema from a `GET_DDL` export, with the
  limits that come with it (undeclared foreign keys, untyped columns of dynamic tables)
  ([#351](https://github.com/devsuit-berlin/erdify/issues/351)). A real export
  is now part of the test suite
  ([#352](https://github.com/devsuit-berlin/erdify/issues/352)).
- Docs: pages on arranging a diagram with erdify-studio
  ([#390](https://github.com/devsuit-berlin/erdify/issues/390)) and on the
  erdify brand ([#386](https://github.com/devsuit-berlin/erdify/issues/386)).
  The docs site serves its fonts itself
  ([#388](https://github.com/devsuit-berlin/erdify/issues/388)).

### Fixed

- SQL DDL: Snowflake hybrid tables are drawn with every supported sqlglot;
  before 30.34 they were missing. One with an inline `INDEX` clause, which no
  sqlglot release parses, was skipped with a parse error and is now drawn, with
  its indexed columns marked in the JSON
  ([#355](https://github.com/devsuit-berlin/erdify/issues/355)).
- SQL DDL: a table created from a query or from another table no longer stops
  the whole run with `'Identifier' object has no attribute 'db'`.
  `CREATE TABLE ... AS SELECT` and Snowflake dynamic tables are drawn with the
  columns their column list or `SELECT` list names, without types; `*` and
  expressions without an alias are left out, with a warning. `CLONE` / `LIKE`
  copy the columns and keys of their source table. A table whose columns can't
  be known (the source is not in the input, PostgreSQL `PARTITION OF`) is
  skipped with a warning
  ([#354](https://github.com/devsuit-berlin/erdify/issues/354)).

### Output changes

- SQL DDL: Snowflake hybrid tables that were missing are drawn
  ([#355](https://github.com/devsuit-berlin/erdify/issues/355)).
- SQL DDL: a `CREATE TABLE name (a, b) AS SELECT ...` (a column list without
  types) is drawn with its columns; it used to be an empty entity. The same
  goes for the columns of a PostgreSQL `LIKE` inside a column list and for a
  column declared without a type (SQLite `CREATE TABLE t (id INTEGER, name)`),
  which were missing ([#354](https://github.com/devsuit-berlin/erdify/issues/354)).
- SQL DDL: a MySQL `CREATE TABLE b (pk INT) AS SELECT id, ...` also shows the
  columns of its `SELECT`, not only the declared ones. A table that only
  consists of `(LIKE other)`, with `other` not in the input, is skipped with a
  warning; it used to be an empty entity
  ([#354](https://github.com/devsuit-berlin/erdify/issues/354)).

## [1.9.0] - 2026-11-20

### Added

- `--format json`: each enum has `used_by`, the names of the entities with a
  field of it (as in `edges` endpoints), from the same rule the diagrams use
  (`enum_users()`). An empty list means the diagrams don't draw the enum, so
  a tool reading the JSON no longer has to re-implement the rule
  ([#378](https://github.com/devsuit-berlin/erdify/issues/378)).

### Fixed

- Model classes of the same name in different modules (a Pydantic `Address`
  in `billing` and `shipping`, a Django `Profile` in two apps) are separate
  entities, named `module.Class` (`billing.models.Address`) when more than
  one of them is built (before `--exclude`; `--sources` can leave one). They
  used to be one entity, the class scanned last. Each reference goes to the
  class its file defines or imports: `from ... import X [as Y]` (also through
  a package's `__init__.py` re-export, `from .x import X` or `from .x import
  *`), `from pkg import module`, a star import, `module.X`, a quoted name,
  `relationship("billing.models.X")`; a Django string by its app label
  (`"app.Model"`, the model name in any case, `Meta.app_label` included) or,
  bare, the referencing model's app (its `Meta.app_label`, else its app).
  `Literal[...]` values and SQLAlchemy `ForeignKey("table.column")` strings
  stay as written. A reference several of them could mean is not drawn and
  is reported on stderr; one that names none of them is not drawn. A foreign
  key by table name goes to the namesake in the referencing model's module,
  else its Django app, else another entity of that table (a SQL table), and
  is not drawn when none of these decides.
  `--exclude X` still matches each of them, and a Python model still wins
  over a SQL table of its class name. Projects without same-name model
  classes are unchanged
  ([#367](https://github.com/devsuit-berlin/erdify/issues/367)).

### Output changes

- Same-name model classes in different modules: one entity per class, named
  `module.Class`, with the edges to the right one. In PlantUML their boxes
  are titled `module.Class` too where they draw the same table name (two
  Pydantic `Address` classes); Django's app-prefixed tables keep their
  table titles ([#367](https://github.com/devsuit-berlin/erdify/issues/367)).
- `--format json`: every enum gains the `used_by` key; a committed `.json`
  file fails `--check` once
  ([#378](https://github.com/devsuit-berlin/erdify/issues/378)).

## [1.8.0] - 2026-11-20

### Added

- `enum_users(entities, enums, *, include_enums=True)`: the enums erdify
  draws (a field's type names them), each with the entities that use it, in
  the public API. The PlantUML and Mermaid generators draw exactly these, so
  a tool built on erdify no longer has to copy the rule; `include_enums=False`
  (the `no_enums` setting) gives none
  ([#369](https://github.com/devsuit-berlin/erdify/issues/369)).

### Fixed

- SQLAlchemy: an unqualified `ForeignKey("customer.id")` on a table whose
  metadata has a default schema (`MetaData(schema="core")`) targets that
  schema, as in SQLAlchemy (`foreign_table` `core.customer.id`), when erdify
  sees a `customer` table in that schema (see Limitations); a renamed
  column key and a `ForeignKey`-only Core column's type are also resolved for
  a schema-qualified target
  ([#370](https://github.com/devsuit-berlin/erdify/issues/370)).
- A table defined again (`CREATE OR REPLACE`) kept the foreign keys of its
  first definition; it now has those of the definition that is drawn
  ([#353](https://github.com/devsuit-berlin/erdify/issues/353)).
- Same-name SQL tables in different schemas (`core.customer`, `mart.customer`)
  are no longer merged into one entity. Each one in a schema is its own entity
  named `schema.table`; one declared without a schema keeps its bare name, and
  a table name used in one schema only keeps its short name.
  `REFERENCES`, `ALTER TABLE` and `CREATE INDEX` find the table in the schema
  they name (else a same-name table without a schema), never one in another
  schema. An unqualified `REFERENCES` prefers the referencing table's schema,
  then a table without a schema; an unqualified `ALTER TABLE` / `CREATE INDEX`
  only a table without a schema. Two tables that
  still share a name (PostgreSQL `"Customer"` and `Customer` in one schema)
  are reported on stderr
  ([#353](https://github.com/devsuit-berlin/erdify/issues/353)).
- A foreign key that names a schema (SQLAlchemy
  `ForeignKey("core.customer.id")`, SQLModel
  `Field(foreign_key="core.customer.id")`) drew no edge; it is now drawn to
  the table of that name in that schema
  ([#353](https://github.com/devsuit-berlin/erdify/issues/353),
  [#373](https://github.com/devsuit-berlin/erdify/issues/373)).
- Of two model classes of the same name in different modules, only the class
  scanned last is drawn (none if it is not a model); erdify now warns about
  it on stderr instead of dropping the other silently
  ([#353](https://github.com/devsuit-berlin/erdify/issues/353); telling them
  apart is [#367](https://github.com/devsuit-berlin/erdify/issues/367)).

### Output changes

- SQL DDL with same-name tables in several schemas: two entities named
  `schema.table` instead of one, and edges to the right one. PlantUML titles a
  box `schema.table` when the entities drawing its table name are in more than
  one schema, no schema counting as one (SQL and SQLAlchemy / SQLModel).
- SQLAlchemy / SQLModel: a schema-qualified `ForeignKey(...)` /
  `Field(foreign_key="core.customers.id")` now draws its edge
  ([#373](https://github.com/devsuit-berlin/erdify/issues/373)).
- SQLAlchemy under `MetaData(schema=...)`: an unqualified foreign key has
  `foreign_table` `schema.table.column` in `--format json`, and its edge goes
  to the table in that schema (a same-name table without a schema used to
  win); a `ForeignKey`-only Core column with a schema-qualified target now
  shows its type in every format
  ([#370](https://github.com/devsuit-berlin/erdify/issues/370)).
- SQL DDL: a foreign key naming a schema that has no table of that name
  (`REFERENCES core.customer` with only `staging.customer` scanned) no longer
  draws an edge to the same-name table in another schema.
- SQL DDL: an unqualified `REFERENCES`, `ALTER TABLE` or `CREATE INDEX` naming
  a table that exists in several schemas is ambiguous and ignored (it used to
  apply to the merged entity), unless one of them has no schema or, for
  `REFERENCES`, is in the referencing table's schema.
- `--format json`: a SQL DDL foreign key to a table in a schema has
  `foreign_table` `schema.table.column` (was `table.column`).
- Python models together with SQL DDL: a SQL foreign key that names a schema
  (`REFERENCES public.customer(id)`) is drawn to the SQL table in that
  schema, no longer to a same-name Python model without a schema.
- SQL DDL: one table declared twice in different case (`CREATE TABLE Customer`
  and later `CREATE TABLE CUSTOMER`, unquoted) is one entity, the later
  definition (its columns and foreign keys), as the database sees it; it used
  to be two.

## [1.7.0] - 2026-11-20

### Added

- Where an entity comes from: `EntityInfo.schema`, `.module` and `.app`, and
  `schema`, `module` and `app` keys on each JSON entity
  ([#358](https://github.com/devsuit-berlin/erdify/issues/358)). `schema` is
  the database schema (a schema-qualified SQL table, SQLAlchemy / SQLModel
  `__table_args__ = {"schema": ...}` also from a mixin or abstract base, a
  Core `Table(..., schema=...)`, a declarative base's `MetaData(schema=...)`),
  `module` the dotted Python module named from the file's package, `app` the
  Django app label; each is `null` where it doesn't apply. The ground-truth
  tests compare `schema` with SQLAlchemy's `Table.schema` and `app` with
  Django's `_meta.app_label`. The JSON `schema_version` stays `1`: adding a
  key is not a shape change. The diagrams don't change.
- A public edge model: `erdify.diagram_edges(entities)` returns the
  relationship lines erdify draws as `Edge` objects (both entities, each
  end's `EdgeEnd` with `optional` / `many`, the label and the kind (`EdgeKind`):
  `foreign_key`, `link_table` or `relationship`), and `--format json` lists
  them in a new top-level `edges` key
  ([#359](https://github.com/devsuit-berlin/erdify/issues/359)). PlantUML and
  Mermaid now draw their relationship lines from it, so a tool built on
  erdify gets exactly the same edges. A detected link table stays an entity
  with its two edges (or a star), as in the diagrams. The JSON
  `schema_version` stays `1`: adding a key is not a shape change. The
  diagrams don't change.
- `erdify.load_project(path, ...)` resolves the settings for a path exactly
  like the `erdify` command (explicit option > `[tool.erdify]` > default,
  config paths relative to the `pyproject.toml`) and parses the models; its
  keyword arguments are the `[tool.erdify]` keys, and a boolean `False` turns
  off a flag the config turns on. `resolve_settings()` returns just the
  `Settings`, which name the `pyproject.toml` they come from
  ([#360](https://github.com/devsuit-berlin/erdify/issues/360)). The CLI
  uses them, so a tool built on erdify reads the same model set `erdify`
  draws. An invalid `[tool.erdify]` value raises the new `ConfigError`; the
  CLI's message and exit code are unchanged.

### Output changes

- `--format json` gains the `schema`, `module` and `app` keys on every
  entity. Regenerate a committed JSON file once if you gate CI on `--check`.
- `--format json` gains the top-level `edges` key. Regenerate a committed
  JSON file once if you gate CI on `--check`.

### Fixed

- A `[tool.erdify]` list setting (`include`, `exclude`, `exclude_paths`,
  `sources`, `base_classes`) given as one string is read as a list of that
  string: `exclude = "AuditLog"` excludes `AuditLog`. Before, the string was
  read letter by letter, so it matched nothing. A value of another wrong type
  (`inject = 42`, `format = 42`, `exclude = [1]`) is reported as
  `Error: [tool.erdify] '<key>' must be ...` (exit 1) instead of crashing
  with a traceback.

## [1.6.0] - 2026-11-13

### Fixed

- A diagram file erdify writes (`-o`, PlantUML / Mermaid / JSON) now ends
  with a newline, and `--check` ignores trailing newlines. Before, pre-commit's
  `end-of-file-fixer` added the newline erdify left out, after which `--check`
  (and the `erdify-check` hook) failed on every run
  ([#269](https://github.com/devsuit-berlin/erdify/issues/269)). A file an
  older erdify wrote gains the newline once when it is regenerated (the
  `erdify` pre-commit hook then reports it modified once); `--check` accepts
  it either way.
- Docs: the Frameworks page's worked example showed PlantUML from an older
  erdify (no `skinparam` block); it now shows the current output, and its
  image is re-rendered.

### Added

- The JSON output's schema is published as a JSON Schema (draft 2020-12),
  [`output-v1.json`](https://erdify.devsuit.io/schema/output-v1.json), linked
  from the [JSON output docs](https://erdify.devsuit.io/usage/output-formats/#schema).
  CI validates the JSON of every test fixture against it, and checks the
  PlantUML, Mermaid and HTML output with the real renderers
  ([#268](https://github.com/devsuit-berlin/erdify/issues/268)).
- CI checks that every `docs/examples/<framework>` draws the committed
  `docs/examples/erd.puml`, and runs the `erdify` / `erdify-check` pre-commit
  hooks in a sample project
  ([#269](https://github.com/devsuit-berlin/erdify/issues/269)).

## [1.5.4] - 2026-11-13

### Fixed

- Pydantic / dataclasses: a `ClassVar` member is no longer drawn as a field,
  nor is a dataclass `InitVar` parameter; neither is a field
  (`Model.model_fields` / `dataclasses.fields()` leave them out). A
  dataclass `KW_ONLY` sentinel with a name other than `_` is no longer drawn
  either; it hides no inherited field. A `ClassVar` (and, in a dataclass, an
  `InitVar`) redeclaring an inherited field removes it, also for further
  subclasses, as in the standard library and Pydantic. A SQLModel model
  skips `ClassVar` members too.
- Pydantic: with diamond inheritance, a field one base merely inherits wins
  over a later base's redeclaration (`Post(Left, Right)` gets `Left`'s copy),
  as Pydantic merges its bases' `model_fields`; erdify followed Python's
  attribute lookup instead. Likewise a model base's field now wins over a
  plain mixin's bare annotation of the same name, even when the mixin comes
  first in the MRO; a mixin that also gives it a default still wins there.
- Dataclasses: an annotation on a plain (undecorated) mixin is no longer drawn
  as a field; `dataclasses.fields()` ignores it. A Pydantic model still gets a
  plain mixin's annotations as fields, as Pydantic does.
- Docs: Pydantic 2 treats a `Final` field with a default as a class variable;
  erdify draws it as a field (documented in
  [Limitations](https://erdify.devsuit.io/frameworks/limitations/#keyless-models)).

These were found by new ground-truth tests that check erdify's reading of
Pydantic models and dataclasses against `Model.model_fields` and
`dataclasses.fields()`
([#267](https://github.com/devsuit-berlin/erdify/issues/267)).

### Output changes

- Pydantic / dataclass / SQLModel diagrams lose `ClassVar` (and dataclass
  `InitVar` and named `KW_ONLY`) members, a dataclass loses the columns of undecorated mixins, and
  a Pydantic model with diamond inheritance, or with a plain mixin that
  redeclares a model base's field, may get another base's field (its type,
  nullability, or a relationship instead of a column). Regenerate the
  diagram once if you gate CI on `--check`.

## [1.5.3] - 2026-11-13

### Fixed

- SQL (`--sql-dialect postgres`): a column typed with a quoted enum name
  (`"order state"`) or with an unquoted name in another case (`mood` for
  `CREATE TYPE Mood`) is matched to the enum, so the enum is drawn. Any quoted
  user-defined column type (an enum or not) is read without its quotes and
  keeps its case (`"MyDomain"` → `MyDomain`, was `"mydomain"`) ([SQL](https://erdify.devsuit.io/frameworks/sql/), #328).
- Docs: the Frameworks overview said a field declared in several bases always
  resolves like Python's MRO, and that every mixin's columns are inherited;
  Django follows its `ModelBase` instead, and a plain (non-`Model`) mixin adds
  no fields (#272, #280). The Django page said any class in the MRO could hide
  an abstract base's field; only a class earlier in the MRO does.

### Output changes

- PostgreSQL DDL (`--sql-dialect postgres`): a column of a quoted enum type, or
  of an unquoted one cased differently from its `CREATE TYPE`, now draws the
  enum block and shows the enum's name as its type. Any quoted user-defined
  column type is shown without quotes and with its own case (`"MyDomain"` →
  `MyDomain`). Regenerate the diagram once if you gate CI on `--check`.

## [1.5.2] - 2026-11-13

### Fixed

- Django: `pk = models.CompositePrimaryKey(...)` (Django 5.2) makes the named
  columns the primary key; erdify no longer invents an `id` ([Django](https://erdify.devsuit.io/frameworks/django/), #276).
- Django: `Meta.db_table` and `Meta.app_label` inherited from an abstract
  base's `Meta` (a model without its own `Meta`, or `class Meta(Base.Meta)`)
  name the table, as in Django (#279).
- Django: a field on a plain mixin (not a `models.Model` subclass) is no longer
  drawn as a column; Django ignores it (#280).
- Django: SQLAlchemy `__table_args__` no longer makes a Django model's column
  unique; a single-field `UniqueConstraint` in `Meta.constraints` or a
  one-field `Meta.unique_together` entry does (#274).
- Django: with diamond abstract inheritance, a model gets the first copy of a
  field along the MRO, as Django builds it, not the one Python's attribute
  lookup finds (#272).
- Docs: a `to_field=` naming a field the target inherits from a multi-table
  parent was described as supported; Django rejects it (#273).
- A column that is part of a composite primary key and unique on its own
  (`unique=True`, a `OneToOneField`, a single-column `UNIQUE` / unique index or
  Django `Meta` constraint) lost its uniqueness: no `UK`, and a foreign key was
  drawn N:1 instead of 1:1. Every source keeps it now; only a table's sole
  primary-key column, which the key already makes unique, drops it (#331).

### Output changes

- Django diagrams with any of the above change: a composite-key table loses
  its `id` and marks the key columns `PK` (a key made only of foreign keys
  becomes a link table), an inherited `db_table` / `app_label` renames the
  table, plain-mixin columns disappear, `Meta` uniqueness adds `UK` (and draws
  a unique foreign key 1:1), and a diamond-inherited field may change its
  target or primary-key status. Regenerate the diagram once if you gate CI on
  `--check`.
- A composite primary-key member that is unique on its own is marked `UK`
  (Mermaid / PlantUML) and `"unique": true` (JSON), and such a foreign key is
  drawn 1:1, also in a link table (`||--o|` / `|o--||` instead of `||--o{` / `}o--||`). Regenerate the
  diagram once if you gate CI on `--check`.

## [1.5.1] - 2026-11-13

### Fixed

- Mermaid / HTML / PlantUML: a table, column, enum or relationship name the
  diagram syntax can't take as it is produced a diagram the renderer rejects:
  a SQL quoted identifier (`"Order Items"`, `"1st"`, `"a,b"`), a Django
  `db_column` with spaces, a column named `pk` / `fk` / `uk`, or a model named
  like a Mermaid keyword (`Class`, `Style`, `One`, `To`). Each format now
  encodes such names and shows the real one where its syntax allows; JSON is
  unchanged ([Output formats](https://erdify.devsuit.io/usage/output-formats/#names-with-spaces-or-special-characters), #288).
- `--format html`: the Mermaid source is HTML-escaped in the page, so a `<` or
  `&` in a name no longer becomes markup.

### Output changes

- Diagrams with such names change. Mermaid: an entity name that isn't one
  plain word or starts with a keyword is quoted, an invalid column name or enum
  value is replaced by a valid word with the real name leading its comment
  (`int Item_Key PK "Item Key"`), and `"`, `#`, `%`, `\`, `&`, `<`, `>`, `~`
  in quoted text are written as Mermaid entity codes (`#quot;`, ...).
  PlantUML: an entity or enum alias is one word (`as Order_Items`), a column
  name with `,`, `(`, `)`, `"` or `<` is quoted in its macro, and `"` / `<` in
  text are written `&#34;` / `&#60;`; a line break in a name or default
  becomes a space.
- An entity and a used enum of the same name (`Status`) no longer share one
  block: the enum is `Status_2` in Mermaid and `enum "Status" as Status_2` in
  PlantUML.
- A Mermaid type token that starts with a digit or is `pk` / `fk` / `uk` gets
  a leading `_` (`3D` -> `_3D`).
- Regenerate the diagram once if you gate CI on `--check` and your schema has
  such names.

## [1.5.0] - 2026-11-12

### Changed

- `erdify[sql]` requires sqlglot 30.8 or later (was 25). Older releases parse
  `CREATE TYPE ... AS ENUM` as an opaque command, so enums were silently
  missing, and before 30.1 a table with a table-level `UNIQUE` was lost. CI
  now runs the SQL tests on sqlglot 30.8, 30.17 and the current release
  ([Installation](https://erdify.devsuit.io/installation/#supported-framework-versions)).

### Fixed

- SQL DDL: an explicit `NULL` column constraint (`label TEXT NULL`) is nullable;
  it was read as `NOT NULL`.
- SQL DDL: a foreign key without a column list (`REFERENCES country`)
  references the parent's primary key, paired in key order for a composite
  key, instead of a column `id` that may not exist.
- SQL DDL: table and column names are resolved the way the dialect folds
  them: `REFERENCES Customer(ID)` is an edge to `customer`, and
  `FOREIGN KEY (PAYER_ID)` finds the column `payer_id` (it was dropped). With
  `--sql-dialect postgres`, a quoted `"Account"` stays apart from `account`.
- SQL DDL: a `CREATE UNIQUE INDEX` on one plain column, without `WHERE`, makes
  the column unique like a `UNIQUE` constraint (`UK`, and a one-to-one edge for
  a foreign key), also with `COLLATE` or an operator class. An expression
  index (`lower(col)`) no longer sets the JSON `index` flag on the column
  inside it, as documented.
- SQL DDL: each statement is parsed on its own, so one that fails to parse
  (e.g. a generated column with `STORED` without `--sql-dialect`, now
  documented) no longer drops every table of its file. A `CREATE TABLE` with
  trailing options sqlglot doesn't know (SQLite's `WITHOUT ROWID`) is read
  instead of being dropped silently. A `CREATE TABLE` that can't be read
  either is now reported (`Error parsing ...`) instead of being skipped
  silently, so it fails `--strict`; `ModelParseError.errors` lists one entry
  per failing statement, and the message names each file once.

These were found by new ground-truth tests that check erdify's reading of SQL
DDL against the schema SQLite builds
([#266](https://github.com/devsuit-berlin/erdify/issues/266)).

### Output changes

Diagrams of SQL schemas change where they use the constructs above: columns
declared `NULL` become optional (and their edges `o|`), bare `REFERENCES`
point at the right column (JSON `foreign_table`), edges written with
differently-cased names appear, unique-indexed foreign keys are drawn 1:1, and
tables that were dropped appear. Regenerate the diagram once if you gate CI on
`--check`.

## [1.4.5] - 2026-11-12

### Fixed

- A SQLAlchemy joined-table inheritance subclass (a subclass of a mapped class
  with a `__tablename__` of its own) is drawn with only its own table's
  columns: its own body and the mixins only it inherits. The mapped parent's
  columns, and those of the parent's mixins, stay on the parent
  ([#293](https://github.com/devsuit-berlin/erdify/issues/293)).
- The columns of a SQLAlchemy single-table inheritance subclass (a subclass of
  a mapped class without a table of its own) are drawn on the table it is
  stored in: the nearest ancestor that has one, also when that is mapped to a
  Core table or the subclass sets `__tablename__ = None`. A column declared
  again with `use_existing_column=True` keeps its first declaration and only
  takes the later annotation's nullability, as in SQLAlchemy
  ([#302](https://github.com/devsuit-berlin/erdify/issues/302)). Relationships
  declared on or pointing at such a subclass are not drawn yet
  ([#317](https://github.com/devsuit-berlin/erdify/issues/317)).
- A SQLAlchemy class with `__abstract__ = True` is not drawn, also when it
  sets `__tablename__`: SQLAlchemy ignores it and copies the class's columns
  into its subclasses.
- A SQLAlchemy `@declared_attr` method (also `@declared_attr.cascading`) is read
  like the annotated attribute it maps: `def owner(cls) -> Mapped["Owner"]:
  return relationship()` on a mixin is the relationship `owner`, and one that
  returns `mapped_column(...)` is a column. SQLAlchemy only accepts a
  relationship on a mixin in this form. A method needs a return annotation and
  a body that is a single `return`
  ([#298](https://github.com/devsuit-berlin/erdify/issues/298)).
- A SQLAlchemy / SQLModel to-one relationship declared on the referenced side
  of a one-to-one (a unique foreign key is on the target's table, none on its own
  or a mapped parent's) is optional, whatever its annotation says: nothing in
  the database forces the other row to exist. A foreign key erdify can't read
  (inside `sa_column=`) leaves the annotation in charge
  ([#299](https://github.com/devsuit-berlin/erdify/issues/299)).
- SQLModel `Field()` settings given in `Annotated[...]` metadata are applied,
  as SQLModel 0.0.32 and later do: the first `Field()` of a top-level
  `Annotated[...]`, with an assigned plain value as its default; an assigned
  `Field()` replaces it
  ([#295](https://github.com/devsuit-berlin/erdify/issues/295)).
- A class that extends another class of the same name (`class
  Item(Item, table=True)`, the base defined earlier in the file or imported
  with `from ... import Item`) inherits that class's fields, unless that base
  is a table model of its own
  ([#300](https://github.com/devsuit-berlin/erdify/issues/300)).

### Output changes

SQLAlchemy projects with joined-table inheritance lose the parent's columns
and relationships on each subclass entity (they stay on the parent's);
projects with single-table inheritance gain the subclasses' columns on the
parent's entity, and a subclass with `__tablename__ = None` is no longer drawn
as an entity of its own (with the table name `None`), nor is an
`__abstract__` class that sets `__tablename__`. Columns and relationships
from SQLAlchemy `@declared_attr` methods, SQLModel keys, uniques and foreign
keys from `Annotated[...]` metadata, and the fields of a same-named base class
appear where they were missing. In `--format json`, a to-one relationship on
the referenced side of a one-to-one has `"nullable": true`, and its edge is
drawn optional when no foreign key already draws one. Regenerate the diagram
once if you gate CI on `--check`.

## [1.4.4] - 2026-11-12

### Fixed

- Every module-level SQLAlchemy Core `Table(...)` is drawn, not only
  association tables: a lookup or log table with payload columns, and the
  foreign-key edges that point at it, used to be missing. Columns are nullable
  unless they are a primary key or say `nullable=False` (as in SQLAlchemy);
  `unique=`, `index=`, `default=`, `name=`, `key=`, `type_=` and
  single-column `PrimaryKeyConstraint` / `ForeignKeyConstraint` /
  `UniqueConstraint` / unique `Index` arguments are read. Core column types are
  shown as their Python type (`Integer` → `int`), and a column declared with
  only a `ForeignKey` gets the referenced column's type
  ([#305](https://github.com/devsuit-berlin/erdify/issues/305)).
- A declarative class mapped with `__table__ = Table(...)` (inline or a
  module-level table variable) is drawn under its class name with the table's
  columns ([#297](https://github.com/devsuit-berlin/erdify/issues/297)).
- Classes mapped with `registry.map_imperatively(Cls, table, properties=...)`
  are drawn, also when mapped inside a function and when `Cls` is a dataclass.
  Their `relationship()` properties are drawn with the cardinality SQLAlchemy
  infers from the foreign keys
  ([#306](https://github.com/devsuit-berlin/erdify/issues/306)).

### Output changes

SQLAlchemy projects with Core tables other than association tables, with
`__table__` classes or with imperative mapping get new entities and edges.
Columns of Core association tables declared with only a `ForeignKey` now show
the referenced column's type, and typed Core columns show the Python type
(`int` instead of `Integer`). A dataclass mapped with `map_imperatively()` is
now a `sqlalchemy` entity and shows its table's columns; `--sources dataclass`
no longer selects it, so add `sqlalchemy` to `--sources` (or `sources` in
`[tool.erdify]`) to keep it. Regenerate the diagram once if you gate CI on
`--check`.

## [1.4.3] - 2026-11-12

### Added

- The supported framework versions are documented in
  [Installation](https://erdify.devsuit.io/installation/#supported-framework-versions):
  SQLModel 0.0.22 and later, SQLAlchemy 2.0 and 2.1, Django 5.2 / 6.0 / 6.1,
  Pydantic 2 and sqlglot 25 and later (`erdify[sql]`), and what CI tests for
  each. The SQLModel / SQLAlchemy ground-truth tests now also run on the oldest
  supported SQLModel. Dropping a framework version happens only in a minor
  release ([Stability](https://erdify.devsuit.io/stability/)). A weekly
  scheduled run also tests the newest framework releases and reports new
  release series.
- [Limitations](https://erdify.devsuit.io/frameworks/limitations/#tables-declared-outside-a-class-body)
  documents which SQLAlchemy Core tables are drawn (association tables) and
  which are not yet (other Core tables, `__table__`, `map_imperatively`).

### Fixed

- Django models without `Meta.db_table` now get the table name Django creates,
  `<app_label>_<model name>`: the class name lower-cased (`OrderItem` →
  `shop_orderitem`, not `order_item`) and prefixed with the app label. The app
  label is read from source: `Meta.app_label`, else the app's `AppConfig` in
  `apps.py` (a literal `label`, or the last part of `name`), else the name of
  the app package (the directory holding `models.py`, or the parent of a
  `models/` package). Foreign keys reference the same names
  ([#271](https://github.com/devsuit-berlin/erdify/issues/271)).
- A Django user model built on `AbstractUser`, or on `AbstractBaseUser` and
  `PermissionsMixin`, is drawn with the fields and many-to-many relations those
  bases define. A model on `AbstractUser` used to be missing from the diagram
  ([#277](https://github.com/devsuit-berlin/erdify/issues/277)).
- Django relations to `django.contrib` models reference their real tables:
  `auth_user`, `auth_group`, `auth_permission`, `django_content_type`.
  `settings.AUTH_USER_MODEL` and `get_user_model()` resolve to the project's
  user model (the one scanned model built on `AbstractBaseUser`), else to
  `auth_user`, instead of a table named `auth_user_model`
  ([#278](https://github.com/devsuit-berlin/erdify/issues/278)).

- A literal Django `db_column="..."` now names the column, including on
  foreign keys, primary keys and explicit `parent_link` fields, and foreign
  keys referencing a renamed column use its name
  ([#275](https://github.com/devsuit-berlin/erdify/issues/275)).
- A SQLModel table without `__tablename__` gets SQLModel's default name, the
  lower-cased class name (`HeroTeam` → `heroteam`, not `hero_team`). A foreign
  key written as `foreign_key="heroteam.id"` now finds its table, so the edge
  that was missing is drawn
  ([#291](https://github.com/devsuit-berlin/erdify/issues/291)).
- An explicit column name names the column: SQLAlchemy's
  `mapped_column("account_id")` / `mapped_column(name="account_id")` and
  SQLModel's `Field(sa_column=Column("tag_code", ...))` /
  `Field(sa_column_kwargs={"name": "pet_nickname"})`, also when inherited from
  a mixin. A `ForeignKey("account.id")` written against an explicit
  `key="id"` points at that column's name. The column used to be drawn under
  the attribute name
  ([#292](https://github.com/devsuit-berlin/erdify/issues/292)).
- Enums based on `IntEnum`, `StrEnum`, `Flag` or `IntFlag`, or on a project's
  own enum base class (`class Kind(LabeledEnum)`), are drawn; only classes
  based directly on `Enum` (and Django's choices) used to be
  ([#296](https://github.com/devsuit-berlin/erdify/issues/296)).
- SQLAlchemy: `x: Mapped[T] = <value>` (a plain value, not `mapped_column()`)
  is no longer drawn as a column, since SQLAlchemy creates none, also with
  `MappedAsDataclass`. `x: Mapped[T | None] = None` still is
  ([#294](https://github.com/devsuit-berlin/erdify/issues/294)).

### Output changes

Every Django model without `Meta.db_table` changes its table name, in the
diagram, in JSON `table_name` / `foreign_table`, and for `--exclude` patterns
matched against table names. Regenerate the diagram once if you gate CI on
`--check`, and update `--exclude` patterns that name Django tables.

Django projects with a custom user model on Django's abstract user bases, or
with relations to `auth.User` / `Group` / `Permission` / `ContentType` or to
`settings.AUTH_USER_MODEL`, get new columns and different foreign-key targets.
Regenerate the diagram once if you gate CI on `--check`.

Django fields with `db_column` show that column name instead of the attribute
name (`writer` instead of `author_id`), also as foreign-key targets.

SQLModel tables without `__tablename__` change their table name
(`hero_team` → `heroteam`), also in JSON and for `--exclude` patterns matched
against table names. SQLAlchemy / SQLModel columns with an explicit name show
that name (and so does the label of a foreign-key edge), more enums appear, and
SQLAlchemy attributes assigned a plain value disappear. Regenerate the diagram
once if you gate CI on `--check`.

## [1.4.2] - 2026-11-06

### Fixed

- An ambiguous absolute import of a column type alias (several scanned
  modules match) now uses the alias if every matching module defines the same
  one, instead of looking the name up across all modules. So an alias built on
  it (`UserId = intpk`) is found again, also through the by-name fallback for
  names a module does not bind (e.g. imported under `TYPE_CHECKING`), and
  re-exports of an ambiguous alias resolve in linear time
  ([#254](https://github.com/devsuit-berlin/erdify/issues/254)).

### Output changes

Only SQLAlchemy models using a column type alias through an ambiguous
absolute import can change. A derived alias built on it now carries its
settings and underlying type instead of the alias name. Conversely, where the
matching modules disagree (one of them does not define the alias, or defines
a different one), the column now keeps the alias name and loses the type and
settings 1.4.1 took from the other definition, since it is unknown which
module the import names. Regenerate the diagram once if you gate CI on
`--check`.

## [1.4.1] - 2026-11-06

### Fixed

- Column type aliases (#241) are resolved per module, like Python names: the
  name's last module-level binding before the class counts, and an import
  (relative, absolute, renamed or `*`) is followed into the scanned file it
  names. A model module importing an unrelated object under an alias's name
  (`from uuid import UUID` while `coltypes.py` defines a `UUID` alias) no
  longer gets the alias, and a re-export (`UserId = intpk`) counts as one
  ([#250](https://github.com/devsuit-berlin/erdify/issues/250)).
- An alias built on another one (`taggedpk = Annotated[intpk, "tag"]`) now
  carries its column settings, as `typing` flattens it
  ([#249](https://github.com/devsuit-berlin/erdify/issues/249)).

### Output changes

The #250 fix drops a column type alias's settings and underlying type where
the using module binds the name to something else; the #249 fix applies them
where a derived alias was shown as a plain column. Only SQLAlchemy models
using `Annotated` type aliases are affected.

## [1.4.0] - 2026-11-06

### Added

- `EntityInfo.inverse_relationships` and an `inverse` key on each JSON
  relationship: the other side's attribute when the source names it
  (SQLAlchemy / SQLModel `back_populates=`)
  ([#240](https://github.com/devsuit-berlin/erdify/issues/240)). The JSON
  `schema_version` stays `1`: adding a key is not a shape change.

### Fixed

- SQLAlchemy column settings in `Annotated` metadata are read: a
  `mapped_column(...)` inside `Mapped[Annotated[int, mapped_column(primary_key=True)]]` sets the
  primary key, foreign key (`ForeignKey(...)`), `unique`, `index`, `nullable`
  and default. As in SQLAlchemy, the first one in the metadata is merged with
  an assigned `mapped_column()`: what the assigned call sets wins, except that
  `primary_key=True` from either sticks. Column type aliases
  (`intpk = Annotated[int, mapped_column(primary_key=True)]`, also
  `X: TypeAlias = ...`) are resolved from any scanned file, so
  `id: Mapped[intpk]` is a primary key typed `int` (was a plain column typed
  `intpk`). Aliases without a `mapped_column()` keep their name, a name
  defined differently in two places (or rebound, e.g. by an import) is
  ignored, and other frameworks (SQLModel, Pydantic, dataclasses), which do not
  read `mapped_column()` metadata, are unaffected
  ([#241](https://github.com/devsuit-berlin/erdify/issues/241)).
- Both sides of a relationship are drawn as one edge whose ends each show what
  their own side declares. A list on both sides is now `}o--o{` (was 1:N), and
  an optional reference keeps its `o|` when the other side is a list.
  `back_populates=` (also SQLModel's `sa_relationship_kwargs`) pairs the two
  sides exactly; elsewhere they are still paired by cardinality and name, now
  preferring attributes named after the class on *either* side (including
  plurals like `categories`). The edge is drawn from the model whose name
  sorts first (for a self-reference, the attribute whose name sorts first), so
  renaming or moving a file no longer changes its text (reordering ambiguous
  declarations within a model still can, since ties go by declaration order)
  ([#239](https://github.com/devsuit-berlin/erdify/issues/239),
  [#240](https://github.com/devsuit-berlin/erdify/issues/240)).

### Output changes

The #239 fix changes every relationship declared on both models (e.g.
Pydantic / dataclass `User.posts` with `Post.user`): the edge is now drawn
from the model whose name sorts first, labelled with that side's attribute,
and its ends combine both sides (`Warehouse ||--o{ Item : "items"` becomes
`Item }o--o| Warehouse : "warehouse"` when `Item.warehouse` is optional). A
self-reference is labelled with the attribute whose name sorts first
(`Node }o--o| Node : "parent"` becomes `Node |o--o{ Node : "children"`), and
two references guessed to be a 1:1 (`User.profile` / `Profile.user`) are
drawn `||--||`.
`--format json` gains the `inverse` key on every relationship. The #241 fix
turns columns declared through `Annotated` metadata or a column type alias
into the keys they declare (a model with only `id: Mapped[intpk]` gains its
primary key) and shows the alias's underlying type (`int`, not `intpk`). Other
`Annotated` aliases, such as Pydantic constraint types, are unchanged. If you gate CI
on `--check`, regenerate the diagram once after upgrading.

## [1.3.0] - 2026-11-06

### Changed

- The Python model parser is split into one module per framework
  (`erdify.parser` is now a package with a `Dialect` class per framework),
  so a new framework can be added without touching the others. The public
  API (`erdify.ASTDatabaseParser`, `erdify.parse_models_directory`, …) and
  the generated output are unchanged. Internals moved: code importing from
  `erdify.parser` beyond what it re-exports (e.g. `DJANGO_FIELD_TYPE_MAP`, now
  in `erdify.parser.dialects.django`) may need updating
  ([#81](https://github.com/devsuit-berlin/erdify/issues/81)).

### Fixed

- Model references are now read from the annotation's syntax tree instead of
  its text, so these spellings are recognized
  ([#229](https://github.com/devsuit-berlin/erdify/issues/229)):
  - optional: `Union[User, None]`, `None | User`, `typing.Optional[User]`, and
    `"None"` as a string forward reference;
  - wrappers: Pydantic's `Annotated[User | None, Field(...)]`, and
    SQLAlchemy's collection-only `WriteOnlyMapped["X"]` / `DynamicMapped["X"]`
    (drawn as 1:N);
  - module-qualified classes in `relationship()` / `Relationship()`
    (`Mapped["models.Team"]`), and module-qualified calls
    (`orm.relationship()`, `sqlmodel.Relationship()`);
  - collections: `set`, `frozenset`, `Sequence`, `Iterable`, `deque`,
    `tuple[User, ...]` and a mapping's value type (`dict[str, User]`,
    SQLAlchemy keyed-dict collections) besides `list` (nested lists keep
    working);
  - `NoneType` as the optional part (`Union[User, NoneType]`).

  For Pydantic and dataclass models, such a field was rendered as a column
  with its raw type (e.g. `Union_User_None` in Mermaid) and no edge; it is now
  a relationship. For SQLModel `Relationship()` and SQLAlchemy
  `relationship()`, the relationship's target was garbled (e.g.
  `Union[Team,`), so no edge was drawn; it now names the class. A
  `relationship()` whose annotation names no single class (e.g.
  `Mapped[Union["A", "B"]]`) is no longer listed with a garbled target, and
  still replaces a relationship of the same name inherited from a base. A
  module-qualified name on a plain Pydantic / dataclass field
  (`ext: other_service.User`) stays a column, since it may be an external
  class that merely shares a model's name.
- A model with several declared references to the same model (e.g.
  `Post.user` and `Post.author`, both `User`) now gets one edge per
  reference; previously only the first was drawn. Both sides of a
  bidirectional relationship are still drawn as one edge
  ([#230](https://github.com/devsuit-berlin/erdify/issues/230)).
- `--no-relationships` (and `no_relationships = true` in `[tool.erdify]`) now
  removes every edge from PlantUML, Mermaid and HTML output, foreign-key edges
  included; previously only `--format json` honored it
  ([#232](https://github.com/devsuit-berlin/erdify/issues/232)).
- A column's nullability and displayed type are now read from the
  annotation's syntax tree, like model references since #229
  ([#236](https://github.com/devsuit-berlin/erdify/issues/236)):
  - `None` / `Optional` anywhere other than the column's own optional wrapper
    no longer marks it nullable or is stripped from its type: in a type's
    *name* (`Mapped[OptionalSettings]`, `NoneableJSON`), a string literal
    (`Literal["None"]`), `Annotated` metadata (`Field(description="Optional
    …")`), or a generic argument (`list[int | None]` now stays
    `list[int | None]`, not nullable; previously `list[int]`, nullable);
  - `None | X`, `Union[X, None]` and `typing.Optional[X]` now display as `X`
    (previously the raw spelling), and a union of several types drops only its
    `None` member (`int | str | None` → `int | str`);
  - `Annotated[...]`, a qualified `orm.Mapped[...]` and type qualifiers
    (`Final`, `InitVar`, `Required` / `NotRequired`, `ReadOnly`) are unwrapped
    like `Mapped[...]`, and quoted names lose their quotes, whether the whole
    annotation is quoted (`"int | None"`) or a name inside it
    (`Mapped[Optional["Decimal"]]` → `Decimal`).
- A SQLAlchemy model is now detected when its columns are annotated with a
  qualified `orm.Mapped[...]`, or when its own body only declares
  `WriteOnlyMapped[...]` / `DynamicMapped[...]` relationships (its columns
  coming from a mixin); previously such a class was skipped ([#236](https://github.com/devsuit-berlin/erdify/issues/236)).
- Django multi-table inheritance is modeled like Django creates it: a model
  that subclasses a *concrete* model gets its own table with only its own
  fields (plus those of its abstract bases) and a `<parent>_ptr_id` one-to-one
  link to the parent, which is its primary key unless it declares one. An
  explicit `OneToOneField(parent_link=True)` replaces the implicit link, and a
  foreign key to the subclass references the link column (a `to_field=` naming
  a parent's field references the parent's table). Previously the parent's
  fields were copied into the subclass as if the parent were abstract, and a
  foreign key to it referenced a column that does not exist. Proxy models
  (`class Meta: proxy = True`) have no table and are no longer drawn; a
  relation to a proxy points at the model it stands for
  ([#233](https://github.com/devsuit-berlin/erdify/issues/233)).
- A Django `ManyToManyField` between two models that a foreign key also
  connects (e.g. `parent = ForeignKey("self")` beside
  `peers = ManyToManyField("self")`, or the new parent link of #233) is now
  drawn; previously the foreign key hid it.
- A Django string reference names its model case-insensitively, as in Django:
  `ManyToManyField("catalog.tag")` now draws its edge to `Tag`, and a
  lower-case `parent_link` reference is matched to its parent.

### Output changes

The #229 fix above changes the generated diagram where a model reference
uses one of these spellings: a Pydantic / dataclass column with the raw type becomes an
edge, and a SQLModel / SQLAlchemy relationship gains its edge unless a foreign
key already draws it. In `--format json`, the Pydantic / dataclass field moves
from `fields` to `relationships`, a relationship's `target` becomes the class
name, its `type` becomes `many` for `set` / `Sequence` / `tuple[X, ...]` /
mapping collections and `WriteOnlyMapped` / `DynamicMapped` (previously only
`list` counted), and a relationship that names no single class is dropped. If you commit
the diagram and gate CI on `--check` (or the `erdify-check` pre-commit hook),
the check fails once after upgrading: regenerate the diagram and commit it. See
[Stability & Versioning](https://erdify.devsuit.io/stability/#diagram-output).

The #230 fix adds an edge for each further reference to an already-referenced
model; existing edges are unchanged. With `--no-relationships`, PlantUML,
Mermaid and HTML output lose all edges, and PlantUML loses its
`' Relationships` section (#232).

The #236 fix changes the `nullable` / `?` marker and the displayed type of the
columns listed above (no longer nullable when `None` / `Optional` only appears
in a name, literal, metadata or generic argument; shorter types for the
optional spellings, `Annotated`, qualified `Mapped`, type qualifiers and
quoted names), and adds
SQLAlchemy models, with their edges, that were previously not detected. In
`--format json`, the affected columns' `type` and `nullable` change
accordingly.

The #233 fix changes every Django model that subclasses a concrete model: its
copied parent columns and inherited relationships are replaced by a
`<parent>_ptr_id` link drawn 1:1 to the parent (`|o--||`), which also replaces
the implicit `id` primary key unless the model declares its own. Foreign keys
to such a model now reference its primary-key column. Proxy models disappear
from the diagram, and edges to them now end at the proxied model. A
`ManyToManyField` between two models that a foreign key also connects now
gets its `}o--o{` edge.

## [1.2.0] - 2026-11-06

### Added

- `EntityInfo.nullable_relationships` lists the attributes of `"one"`
  relationships whose reference is optional, and each JSON relationship has a
  `nullable` key. `EntityInfo.relationships` keeps its `(target, type,
  attribute)` shape
  ([#223](https://github.com/devsuit-berlin/erdify/issues/223)).

### Fixed

- A Django `OneToOneField` is now modeled as the unique `<name>_id` foreign-key
  column it creates, like `ForeignKey`, and follows `null=`: it is drawn
  `|o--||`, or `|o--o|` with `null=True`, instead of always `||--||`. It now
  renders the same as the equivalent `ForeignKey(unique=True)`. A model
  reference typed as optional (`user: User | None`, `Optional[User]`,
  `Mapped[Optional["User"]]`) is drawn `}o--o|` instead of `}o--||` when no
  foreign-key column draws that edge, as for Pydantic and dataclass models
  ([#223](https://github.com/devsuit-berlin/erdify/issues/223)).
- A Django `ForeignKey` / `OneToOneField` column now references the target's
  actual primary key (including one inherited from an abstract base) or its
  `to_field=` column, and takes that column's type. Previously `foreign_table`
  always named `<table>.id`, a column that may not exist. A relation to
  `"self"` declared in an abstract base or a plain mixin now points at each
  concrete model that uses it, as in Django, instead of a non-existent table,
  so its edge is drawn
  ([#226](https://github.com/devsuit-berlin/erdify/issues/226)).
- Inherited fields and relationships now resolve like Python's MRO: when two
  bases declare the same attribute, the first base wins (previously the last),
  and in a diamond hierarchy a sibling base's redeclaration replaces the one
  from the shared root instead of leaving a stale edge or column. Field order
  is unchanged. A class body that redeclares an inherited column as a model
  reference (or the reverse) now replaces it instead of keeping both. A Django
  `name = None`, which removes a field inherited from an abstract base, now
  removes it from the diagram too
  ([#228](https://github.com/devsuit-berlin/erdify/issues/228)).

### Output changes

The fixes above change the generated diagram for:

- any Django model with a `OneToOneField`: an `<name>_id FK,UK` column
  replaces the relationship, and the edge label becomes `<name>_id`. A
  `ForeignKey` plus a `OneToOneField` to the same model draw two edges instead
  of one;
- any Django foreign key to a model whose primary key is not the implicit `id`,
  or with `to_field=`: the FK column takes the referenced column's type (e.g.
  `UUID` instead of `int`), and any Django model inheriting a relation to
  `"self"` from an abstract base or a plain mixin: its self-edge is now drawn;
- any Pydantic / dataclass model with an optional model reference;
- any model whose bases declare the same attribute differently, or whose body
  redeclares an inherited attribute as another kind, and any Django model with
  `name = None`.

`--format json` changes accordingly: `OneToOneField` moves from
`relationships` to `fields`, `foreign_table` names the referenced column for
Django foreign keys to a non-`id` key, and relationships gain `nullable`. These
are content changes, not shape changes, so `schema_version` stays `1`; the
[JSON compatibility](https://erdify.devsuit.io/usage/output-formats/#compatibility)
rules now say so explicitly. If you commit the diagram and gate CI on `--check`
(or the `erdify-check` pre-commit hook), the check fails once after upgrading:
regenerate the diagram and commit it. See
[Stability & Versioning](https://erdify.devsuit.io/stability/#diagram-output).

## [1.1.1] - 2026-11-05

### Fixed

- A nullable foreign key is now drawn as optional on the referenced side
  (`}o--o|` instead of `}o--||`), in PlantUML and Mermaid. An explicit
  `nullable=` on `Field(...)` / `mapped_column(...)` now takes precedence over
  the type annotation
  ([#216](https://github.com/devsuit-berlin/erdify/issues/216)).
- A primary key is no longer reported as nullable, in Python models and SQL
  DDL (a `PRIMARY KEY` column is implicitly `NOT NULL`). SQLModel's idiomatic
  `id: int | None = Field(default=None, primary_key=True)` now renders as a
  plain `PK`, without `nullable` / `default None` (`int? = None` in PlantUML),
  and JSON reports `"nullable": false, "default": null` for it
  ([#217](https://github.com/devsuit-berlin/erdify/issues/217)).
- A unique foreign key in Python models is now drawn 1:1 (`|o--||`, or `|o--o|`
  when nullable) instead of N:1, and unique columns get the `UK` marker.
  Uniqueness is read from `Field(unique=True)` (SQLModel),
  `mapped_column(unique=True)` (SQLAlchemy), `unique=True` (Django, including
  `ForeignKey`), and a single-column `UniqueConstraint` or
  `Index(..., unique=True)` in `__table_args__`. Previously only SQL DDL was
  checked ([#218](https://github.com/devsuit-berlin/erdify/issues/218)).
- A `__table_args__` constraint that names the database column now matches a
  column with an explicit name: `mapped_column("db_name", ...)`,
  `mapped_column(..., name="db_name")`, or SQLModel's
  `Field(sa_column=Column("db_name", ...))` /
  `Field(sa_column_kwargs={"name": "db_name"})`, including one inherited from a
  mixin. A string constraint no longer matches an attribute whose DB column has
  a different name. The column name passed to `mapped_column()` is no longer
  misreported as a default value
  ([#221](https://github.com/devsuit-berlin/erdify/issues/221)).
- A foreign key that is its table's only primary-key column (the
  shared-primary-key 1:1) is now drawn 1:1 (`|o--||`) instead of N:1. A
  foreign key in a composite primary key stays N:1
  ([#222](https://github.com/devsuit-berlin/erdify/issues/222)).
- Django `ForeignKey(..., primary_key=True)` and
  `OneToOneField(..., primary_key=True)` now make `<name>_id` the primary key,
  instead of adding a spurious implicit `id` column, and are drawn 1:1. A
  Django model that redeclares an inherited relationship attribute as a
  different kind of field (e.g. a `OneToOneField` overridden by a
  `ForeignKey`) no longer keeps the base's stale edge or column
  ([#224](https://github.com/devsuit-berlin/erdify/issues/224)).
- erdify now always reads and writes text files as UTF-8, independent of the
  locale: model and `.sql` files, the `-o` output (and its `--check`), and the
  `--inject` Markdown file. Under a C/POSIX locale (as on some CI runners), a
  non-ASCII character anywhere in the Markdown file crashed `--inject` or made
  `--inject --check` report an up-to-date region as stale, and a non-ASCII
  model file was skipped. `PYTHONUTF8=1` is no longer needed as a workaround
  ([#219](https://github.com/devsuit-berlin/erdify/issues/219)).

### Output changes

The fixes above change the generated diagram for any schema with a nullable
foreign key, an `Optional` primary key (or any SQL primary key without an
explicit `NOT NULL`), a unique column, a foreign key that is the table's only
primary key, a Django `ForeignKey` / `OneToOneField(primary_key=True)`, or a
column with an explicit DB name. `--format json` changes accordingly
(`nullable` / `default` on primary keys, `unique` on the newly detected
columns, `primary_key` and the removed implicit `id` for Django). If you commit
the diagram and gate CI on `--check` (or the `erdify-check` pre-commit hook), the
check fails once after upgrading: regenerate the diagram and commit it. See
[Stability & Versioning](https://erdify.devsuit.io/stability/#diagram-output).

## [1.1.0] - 2026-10-26

### Added

- `--strict` (and `strict = true` under `[tool.erdify]`) makes a model or
  `.sql` file that cannot be parsed fail the run: erdify reports every failing
  file on stderr, then exits `1` without writing anything. Without it, such a
  file is still reported and skipped, and the run exits `0`, as before. From
  Python, pass `strict=True` to `parse_models_directory`, `ASTDatabaseParser`
  or `SqlSchemaParser`. They raise the new `erdify.ModelParseError`, whose
  `errors` attribute lists every `(file, message)` pair.

### Fixed

- A `.sql` file that is not valid UTF-8 (or cannot be read) no longer aborts
  the whole run. Like a file with a syntax error, it is reported on stderr and
  skipped, and the other files are still rendered. With `--strict` it is
  reported together with all other failures.

## [1.0.0] - 2026-10-26

erdify 1.0.0 is **0.16.0 with a stability promise**. There are no functional
changes: the CLI, configuration, Python API and output are identical to 0.16.0,
so upgrading from 0.16.0 needs no changes.

From this release on, erdify follows the
[Stability & Versioning](https://erdify.devsuit.io/stability/) policy:

- **Covered by semver:** CLI flags, exit codes, `[tool.erdify]` keys,
  pre-commit hook ids, the Python API (`erdify.__all__`) and the JSON schema
  (`schema_version`). Breaking changes to any of these ship only in a major
  release.
- **Diagram output:** what the diagram shows is stable. Formatting may change
  in a minor release and is always listed under **Output changes**.
- **Deprecations:** anything deprecated keeps working until the next major
  release.

Upgrading from 0.15.x or earlier? See the breaking Python API changes in
[0.16.0](https://github.com/devsuit-berlin/erdify/releases/tag/v0.16.0) (CLI users are unaffected).

### Changed

- The package classifier is now `Development Status :: 5 - Production/Stable`
  (was `4 - Beta`).

## [0.16.0] - 2026-10-26

### Changed — **breaking**

- **The public Python API is now defined and narrowed** ahead of 1.0 (#195).
  Only the names in `erdify.__all__` are public; the CLI is unaffected.
  - Options after the first argument are now **keyword-only** on
    `parse_models_directory`, `ASTDatabaseParser` and `SqlSchemaParser`, and
    after `enums` on the `generate_*` functions and the generator classes.
    `parse_models_directory(path, ["Base*"])` becomes
    `parse_models_directory(path, exclude_patterns=["Base*"])`.
  - Parser state is now private: `ASTDatabaseParser.entities`, `.enums`,
    `.all_classes`, `.file_trees`, `.candidate_file_count` and
    `SqlSchemaParser.entities` / `.enums` gained a `_` prefix. Use the values
    returned by `parse_all_models()` / `parse()` instead.

### Added

- New documentation page **Stability & Versioning**. It defines which surfaces
  are covered by semver: CLI flags, exit codes, `[tool.erdify]` keys,
  pre-commit hook ids, the Python API and the JSON schema. It also states the
  policies for diagram output changes, deprecations, Python version support and
  the `sqlglot` range. Exit codes `0`/`1`/`2` are documented there for the
  first time, including that a file which fails to parse is skipped with an
  error on stderr rather than failing the run.
- `SqlSchemaParser`, `MermaidGenerator` and the `generate_mermaid`,
  `generate_json` and `generate_html` functions are now documented, together
  with a "What is public" section in the CLI & Python API page.
- Every public class and function now has a Google-style docstring covering
  its parameters, return value and raised errors, and `EntityInfo`,
  `FieldInfo` and `EnumInfo` document each field (e.g. `foreign_table` is
  `"table.column"`, the allowed relationship types and `source` values).
- `SqlDependencyError` is exported from `erdify`, so callers of
  `SqlSchemaParser` can catch it without importing an internal module.
- `--format json` output now starts with a `"schema_version": 1` key, so
  downstream tools can detect the document shape. Adding keys never bumps it;
  removing or renaming a key, or changing a value's type, bumps it and ships
  only in a major release. The Output Formats page now documents every key, its
  type and nullability, plus these compatibility rules. The version is also
  available as `erdify.JSON_SCHEMA_VERSION`.

## [0.15.0] - 2026-10-26

### Added

- Official support for **Python 3.15**. The 3.15 CI leg is no longer
  allowed to fail, macOS and Windows now smoke-test 3.15 instead of 3.14, and
  the package carries the `Python :: 3.15` classifier.
- The installation page lists the supported Python versions, as its
  description already promised.

### Fixed

- The CI test matrix now runs each leg on its named Python version. uv
  honoured the repository's `.python-version` (3.13) over the interpreter set up
  for the leg, so every job — 3.11 through 3.15, on all three OSes — had in fact
  been testing 3.13. A new step fails the job if the versions ever diverge again.

## [0.14.1] - 2026-09-14

### Fixed

- erdify now recognises ninja-style `ModelSchema` classes — those taking their
  fields from a Django model via an inner `Meta` (django-ninja) or `Config`
  (ninja-schema) — and **skips them with an explanatory warning** instead of
  drawing an entity with no fields. Naming `ModelSchema` via `--base-classes`
  previously produced an empty box beside the real table, which was worse than
  no support at all. Detection is narrow: only an inner `Meta`/`Config` that
  assigns `model` counts, so an ordinary Pydantic model with a nested config
  class and Django's own `class Meta` are both untouched. Resolving those
  schemas properly remains open in
  [#171](https://github.com/devsuit-berlin/erdify/issues/171).
- `docs/examples/frameworks.svg` is well-formed XML again. Its header comment
  contained a command-line flag, and XML comments may not contain a double
  hyphen, so the file failed to parse — harmless for the site, which serves the
  PNG, but the file documented as "the editable source" would not open in a
  browser or vector editor.
- The image footer reads "and raw SQL DDL" rather than listing it as a sixth
  bullet. The headline counts five *frameworks*; SQL DDL is an input format, and
  the flat list made the two numbers look like they disagreed.

### Changed

- The README and the documentation home page now open with a "five frameworks,
  one diagram" image — the same `User`/`Order` schema written in SQLModel,
  SQLAlchemy, Django, Pydantic and dataclasses, converging on the ERD they all
  produce. The previous image was the bare ERD under a caption claiming five
  frameworks, which the picture itself never showed. The snippets are taken
  from the runnable examples in `docs/examples/`, and it is drawn in the devsuit
  brand palette. `docs/examples/frameworks.svg` is the editable source; the
  now-unreferenced `docs/examples/erd.png` is removed.

## [0.14.0] - 2026-09-14

### Added

- `--base-classes NAME [NAME ...]` (and `base_classes` in `[tool.erdify]`) names
  extra base classes to treat as Pydantic models. Pydantic detection resolves
  ancestors only across the scanned files, so a base defined in an installed
  package — `ninja.Schema` from django-ninja — or in an internal library that
  `--include` does not match was unresolvable, and every subclass of it was
  silently skipped. Both the bare (`Schema`) and qualified (`ninja.Schema`)
  forms are matched, and intermediate bases defined in scanned files still
  resolve transitively. Partially addresses
  [#171](https://github.com/devsuit-berlin/erdify/issues/171); the
  `ModelSchema` variants, whose fields come from an inner `Meta`/`Config`
  rather than the class body, remain unsupported.

### Fixed

- The comparison page and the README comparison table were wrong about two
  rows. Both claimed no alternative ships a Markdown-injection or a CI
  drift-check feature; [paracelsus](https://github.com/tedivm/paracelsus) ships
  both, along with `[tool.paracelsus]` configuration and Mermaid output. It is
  now a column in the comparison table and a named entry under "when to use
  something else": it reaches models by importing them (`--import-module`), so
  it sees the fully-resolved metadata an AST scan cannot, and for a
  single-SQLAlchemy project that accuracy may be worth more than erdify's
  independence.

## [0.13.0] - 2026-09-14

### Changed — **breaking**

- **A run that finds no tables now exits `1` instead of `0`**, and writes
  nothing. Up to 0.12.3 it warned, wrote a structurally valid but empty
  diagram, and exited `0` — so a CI job that commits the regenerated ERD
  silently replaced a good diagram with an empty one whenever `--include`
  stopped matching, which a rename or a moved package is enough to cause. The
  overwhelmingly likely cause of zero entities is a misconfiguration, so that
  is now an error.

  Failing before generation means an existing output file is left untouched.

  If an empty schema is a legitimate outcome for your project — everything
  filtered out by `--exclude`, a `--sources` filter that matches nothing, a
  schema mid-migration — pass `--allow-empty` or set `allow_empty = true` under
  `[tool.erdify]`. That restores the previous behavior exactly.

### Added

- New documentation page **Comparison** — erdify next to eralchemy,
  sqlalchemy-schemadisplay, erdantic, `django-extensions graph_models` and
  DBML/dbdiagram, on the axes that actually differ (live connection, importing
  your code, frameworks covered, runtime dependencies, output formats, CI drift
  gate), including where each alternative is the better choice.
- New documentation page **Python Parsing Limitations** — the Python-side
  counterpart to the SQL frontend's "Deferred / Not Supported" table: what the
  AST parser cannot see (runtime-constructed models, non-literal
  `__tablename__`, `__table_args__`, composite foreign keys, foreign keys inside
  `sa_column`, unannotated `relationship()` assignments) and what to do instead.
- New documentation page **Troubleshooting** — symptom-first fixes for models
  not being found, too many entities, missing relationships and missing keys on
  Pydantic/dataclass models.
- Every documentation page now carries its own `description` frontmatter, so
  each page gets its own search-engine snippet and social-card subtitle instead
  of repeating `site_description`.
- `--allow-empty` (and `allow_empty` in `[tool.erdify]`) opts back in to the
  pre-0.13.0 behavior for an empty result: warn, write the empty diagram, exit
  `0`. See the breaking change below.
- erdify now ships `.pre-commit-hooks.yaml`, so it can be used as a pre-commit
  repository instead of a `repo: local` / `language: system` hook that requires
  erdify to be installed in the consumer's environment first. Two ids are
  provided: `erdify` regenerates the diagram (pre-commit fails the commit when
  the file changed), and `erdify-check` never writes and exits non-zero when the
  committed diagram has drifted. `--check` is part of the latter's entry point,
  so overriding `args` cannot drop it. SQL DDL projects add
  `additional_dependencies: ['sqlglot>=25']` rather than using a separate id.
- The documentation site now renders a social card (`og:image`) for every page,
  so links shared on chat, social and link-preview surfaces show a real card
  instead of a bare text entry. This enables mkdocs-material's `social` plugin,
  which pulls in the `mkdocs-material[imaging]` dependencies and their system
  libraries in the docs workflow.
- The changelog is published as a page on the documentation site. It includes
  the repository's `CHANGELOG.md` verbatim via `pymdownx.snippets`, so there is
  still a single source of truth.
- Every documentation page now has an edit link back to its source on GitHub
  (`content.action.edit`; `edit_uri` was already configured but Material never
  rendered the button without the feature) and previous/next navigation in the
  footer (`navigation.footer`).

### Changed

- The "No tables found" message now ends with a link to the troubleshooting
  page, which did not exist when the message was written.

- The Datadog coverage upload is now also skipped for Dependabot. The existing
  fork check covers pull requests from forks, but a Dependabot pull request's
  head branch lives in this repository, and GitHub runs those with Dependabot
  secrets rather than Actions secrets — so the step would have run with an
  empty key and failed the required `Tests passed` check on every dependency
  bump. The condition matches on the actor: secrets cannot be referenced in an
  `if:` conditional, and the documented job-level-env workaround would put the
  API key in the environment of every step in the job.
- `SECURITY.md` scopes its absolute claims to the core install. "Does not
  execute / import / connect / send" holds for the stdlib-only core; the
  `erdify[sql]` extra runs third-party code (sqlglot) in your process and is now
  described as its own trust boundary. Added: `--output`/`--inject` do write to
  the paths you name, and the rendering step (PlantUML server, Mermaid, browser)
  is outside erdify's control. The response times are stated as what a small
  team aims for rather than a service-level guarantee.
- `docs/usage/ci.md` leads with the `--check` drift gate and presents the
  auto-commit workflow as the alternative, with its trade-off stated. The
  workflow examples keep floating action tags for readability, and a note now
  says so explicitly and tells readers to pin to a SHA in their own repository —
  as erdify's own workflows do.
- Reduced decorative emoji in `SECURITY.md` and `CONTRIBUTING.md`, which people
  reach when something is wrong or when they are trying to get set up.
- The "No tables found" warning is now actionable: it names the active
  `--include` patterns, reports how many `.py`/`.sql` files were scanned and how
  many matched, and distinguishes "nothing matched the patterns" (the usual
  cause — `--include` defaults to `models.py`, so models in e.g. `schema.py` are
  never seen) from "files matched but held no recognized models".
- The README now answers "why erdify and not X" right after the feature list,
  with a condensed comparison table and a link to the full one.
- The README shows its example ERD as a live Mermaid diagram injected with
  `erdify --inject` instead of a committed PNG — the format the README itself
  advertises as rendering natively on GitHub. A `readme-erd` pre-commit hook
  runs the same command with `--check`, so the embedded diagram cannot go stale
  (and it dogfoods both flags on the project's own front page).
- The README badge row is down from ten to six: PyPI version, Python versions,
  License, Tests, Coverage and a new docs badge. The Linting, Ruff, mypy and
  download badges added rows without adding information a reader acts on.
- The PyPI project page now links to the documentation site
  (https://erdify.devsuit.io/) instead of the README anchor on GitHub, and
  gains `Changelog` and `Issues` links.
- `[tool.ruff] target-version` is `py311`, matching `requires-python = ">=3.11"`
  instead of contradicting it with `py310`.
- The documentation home page now leads with what erdify is, the
  framework-comparison diagram and a three-line install-and-run, instead of
  restating the sidebar. The `Comparison`, `Python Parsing Limitations` and
  `Troubleshooting` pages are in the nav.
- `docs/frameworks/index.md` loads its second example image from the repository
  instead of `raw.githubusercontent.com`, matching the first one on the page.
- The Mermaid section of `docs/usage/output-formats.md` shows the `.mmd` source
  and the rendered diagram in side-by-side tabs; the rendered-only fence never
  showed readers what the file actually contains.

- The required `Tests passed` check now fails for a pull request from the
  machine-written `badges` branch into `main` (the only base the test workflow
  runs for). GitHub cannot bar a branch from being a pull-request source, and
  such a pull request would otherwise look mergeable while replacing the README
  on `main` with the branch's own.
- Test coverage is now uploaded to Datadog Code Coverage from the Linux /
  Python 3.13 matrix leg, with `code-coverage.datadog.yaml` defining the
  service mapping and 90% total/patch PR gates (matching the existing
  `fail_under`), and `service.datadog.yaml` registering erdify in the Datadog
  Software Catalog. The upload is skipped on pull requests from forks, which
  have no access to repository secrets; the workflow deliberately stays on the
  `pull_request` trigger.
- The README now carries a coverage badge. Datadog exposes no public badge
  endpoint, so pushes to `main` publish the percentage as a shields.io endpoint
  payload on the orphan `badges` branch of this repository, committed by
  `github-actions[bot]` with the workflow's built-in `GITHUB_TOKEN`. Pull
  requests never update it. Keeping the payload in the repository rather than in
  a Gist or a third-party badge service means no personal credential is involved
  and the badge survives any contributor leaving.
- CI now resolves `uv` to `latest-known` instead of `latest`, so the version
  installed in every workflow (including the PyPI publish job) is one whose
  checksum ships with the pinned `setup-uv` release. New `uv` versions reach CI
  only through a `setup-uv` bump, which arrives as a reviewed, cooldown-gated
  Dependabot PR.
- Dependabot's `github-actions` version-update group now includes `major`, so
  major action bumps arrive as a single grouped PR instead of one PR each. The
  `uv` entry deliberately keeps majors separate, and security updates are
  unaffected in both.

## [0.12.3] - 2026-08-24

### Security

- Updated two transitive development dependencies carrying open advisories,
  resolving all six Dependabot alerts (4 high, 2 moderate):
  - `sqlparse` 0.5.5 → 0.6.0 — GHSA-prg7-hcfm-mfcr (ReDoS via dollar-quoted SQL
    literals), GHSA-pwgv-4x5q-6m9f, GHSA-f2ff-p2ww-7p4p, GHSA-3496-9g83-7v6x.
  - `pymdown-extensions` 10.21.3 → 11.0.1 — GHSA-gm37-52c6-37mw,
    GHSA-9xwg-3r6f-jcx2.

  Neither package is a dependency of the published distribution: `erdify`
  declares no runtime dependencies, and both are reached only through the
  development and documentation groups (`sqlparse` via `django`,
  `pymdown-extensions` via `mkdocs-material`). Installations of any previous
  release were therefore never affected; this hardens the development and CI
  toolchain only.

### Changed

- Bumped CI actions to their latest majors (combines Dependabot #142-#145 into
  one change): `astral-sh/setup-uv` 9.0.0 → 10.0.1, `actions/configure-pages`
  5.0.0 → 6.0.0, `actions/upload-pages-artifact` 4.0.0 → 5.0.0, and
  `actions/deploy-pages` 4.0.5 → 5.0.0. The Pages actions move to Node 24;
  `setup-uv` v10 disables its cache by default on `release`/`workflow_run`/
  `pull_request_target` events, which only affects the publish workflow's cache
  hit rate, not its behavior. CI only; no runtime or user-facing change.
- Dependabot now holds freshly published versions back for 7 days
  (`cooldown.default-days: 7` on every `updates` entry) before proposing a
  version update, giving the ecosystem and security researchers time to catch a
  compromised or broken release. Security updates are unaffected — `cooldown`
  applies to version updates only. Repository infrastructure only; no runtime
  or user-facing change.

## [0.12.2] - 2026-08-19

### Changed

- Bumped development dependencies (`version-updates` group): `sqlglot`
  (30.15.0 → 30.17.0), `ruff` (0.16.2 → 0.16.3), `mypy` (2.3.0 → 2.3.1), and
  `sqlalchemy` (2.0.51 → 2.0.52). No runtime or user-facing change; the core
  install stays dependency-free.
- The documentation site is now deployed through the GitHub Pages Actions
  workflow (upload-pages-artifact/deploy-pages) instead of pushing to the
  `gh-pages` branch, which the "Protect GH Pages" ruleset blocks. Repository
  infrastructure only — the published site is unchanged.

## [0.12.1] - 2026-08-12

### Changed

- Bumped development dependencies: `ruff` (0.16.0 → 0.16.2), `sqlglot`
  (30.14.0 → 30.15.0), and `django` (5.2.16 → 5.2.17). No runtime or
  user-facing change; the core install stays dependency-free.

## [0.12.0] - 2026-08-03

### Added

- SQL frontend: a single-column `UNIQUE` foreign key is now rendered as a **1:1**
  relationship instead of N:1 — `|o--||` when the column is `NOT NULL`, `|o--o|`
  when it is nullable (the child end is `|o`, since a `UNIQUE` FK caps a parent
  at zero-or-one child). Both column-level `UNIQUE` and single-column table-level
  `UNIQUE (col)` (anonymous or named `CONSTRAINT ... UNIQUE (col)`) are
  recognized; composite `UNIQUE (a, b)` is out of scope. A unique non-primary-key
  column is also marked `UK` in the entity block, and the `--format json` output
  gains a `unique` boolean per field. Other frontends are unaffected (#97).

## [0.11.5] - 2026-07-29

### Changed

- Bumped development dependencies (`version-updates` group): `sqlglot`
  (30.13.0 → 30.14.0) and `ruff` (0.15.22 → 0.16.0); relaxed the `uv-build`
  build requirement to `>=0.11.19,<0.13.0`. No runtime or user-facing change;
  the core install stays dependency-free.
- Pinned the ruff rule set (`[tool.ruff.lint] select = ["E", "F"]`) so the
  ruff 0.16.0 default-rule expansion (59 → 413 rules) stays behavior-neutral;
  adopting the new rules is tracked separately.

## [0.11.4] - 2026-07-23

### Fixed

- Structural link-table detection now recognizes composite-PK association
  tables with more than two foreign keys (ternary and higher-order joins), not
  just two-FK tables. A table whose primary key is made up entirely of foreign
  keys — with no payload columns — is flagged as a link table regardless of its
  name or arity, and higher-order ones are drawn as a star of edges from each
  parent to the link entity. The rule is shared by every parser backend (Python
  AST, Core `Table(...)` synthesis, and the SQL DDL frontend), so it can no
  longer drift between them (#118).

## [0.11.3] - 2026-07-21

### Changed

- Bumped development dependencies (`version-updates` group): `ast-serialize`,
  `librt`, `mkdocs-material`, `mypy`, `ruff`, `sqlglot`, and `django`
  (5.2.15 → 5.2.16). No runtime or user-facing change; the core install stays
  dependency-free.

## [0.11.2] - 2026-07-01

### Changed

- Bumped CI actions: `actions/setup-python` 6.2.0 → 6.3.0,
  `astral-sh/setup-uv` 7.6.0 → 8.2.0, `actions/checkout` 6.0.3 → 7.0.0.
- Bumped development dependencies (`version-updates` group): `sqlglot`,
  `ruff`, `sqlmodel`.

## [0.11.1] - 2026-06-24

### Changed

- Documentation: expanded SQL DDL frontend coverage across quickstart, CLI, CI,
  filtering and frameworks pages; added a pepy.tech download badge to the README.
- Bumped development dependencies (`version-updates` group).

## [0.11.0] - 2026-06-19

### Added

- SQL DDL frontend via the optional `erdify[sql]` extra (sqlglot): generate an
  ERD from `.sql` files (`CREATE TABLE`, inline/table/`ALTER TABLE` foreign
  keys, `NOT NULL`/`DEFAULT`, `CREATE TYPE ... AS ENUM`, `CREATE INDEX`) with
  no database connection. New `--sql-dialect` flag / `sql_dialect` config key;
  `input` now accepts a file as well as a directory. Core install stays
  dependency-free.

## [0.10.0] - 2026-06-17

### Added

- `--inject FILE` — write the diagram into a markdown file between
  `<!-- erdify:start -->` / `<!-- erdify:end -->` markers, so it renders natively
  on GitHub/GitLab. Only the marked region is rewritten; the rest of the file is
  preserved. Uses a single `--format` (default `mermaid`); combine with `--check`
  to fail on drift in CI. Also settable as `inject` in `[tool.erdify]`.

## [0.9.0] - 2026-06-17

### Added

- `--include` — scan model files beyond `models.py` via glob patterns (e.g.
  `--include '**/models/*.py' tables.py`). Patterns with `/` match the path
  relative to the input (`**` crosses directories); patterns without `/` match a
  filename at any depth. `--include` replaces the default `models.py`, and is
  also settable as `include` in `[tool.erdify]`. When run at the default, erdify
  now hints (once, on stderr) about a `models/` package it skipped.

## [0.8.0] - 2026-06-17

> **⚠️ Heads-up — your committed ERDs will reorder once after upgrading.**
> Model files are now discovered in **sorted** order, so the elements in the
> generated `.puml` / `.mmd` output appear in a new, deterministic order. The
> **diagram content is unchanged** — identical entities, columns and
> relationships — only their ordering differs. Expect a **one-time diff** the
> next time erdify regenerates (e.g. in a pre-commit hook or CI `--check`);
> commit it once and output is stable across machines thereafter.

### Changed

- The `models.py` scan now prunes excluded directories (venv/site-packages/
  caches) **during** the directory walk instead of filtering them out after a
  full `rglob`. Large non-project trees like `.venv` are no longer traversed,
  cutting scan time substantially on real repos (e.g. ~6800 → ~120 directories
  walked, ~3.5× faster end-to-end on a repo with erdify running from its root).
- Discovered model files are now sorted, so the generated ERD has a
  deterministic, machine-independent element order. Existing diagrams may show a
  one-time reordering diff on regeneration; output is stable thereafter.

## [0.7.2] - 2026-06-16

### Changed

- Refined the PyPI project summary to "A zero-dependency ERD generator for your
  Python models — pure AST, no database required." No code changes — this release
  refreshes the published project metadata.

## [0.7.1] - 2026-06-16

### Changed

- Documentation now lives at a dedicated site, **<https://erdify.devsuit.io>**
  (MkDocs Material, auto-deployed). The README links point there and its footer
  credits devsuit GmbH. No code changes — this release refreshes the published
  project metadata/README.

## [0.7.0] - 2026-06-16

### Added

- `--format json` — emit the parsed model (entities, columns with PK/FK/nullable/
  default, relationships, enums) as structured JSON, so downstream tools can
  consume erdify's model without re-parsing.
- `--format html` — wrap the Mermaid diagram in a self-contained HTML page
  (pinned Mermaid CDN) that renders in a browser. Composes with multi-format
  output, `--check` and `[tool.erdify]` like the other formats.

## [0.6.0] - 2026-06-16

### Added

- Mermaid output via `--format` (`plantuml` and/or `mermaid`). Mermaid
  `erDiagram` renders natively in GitHub/GitLab markdown. `--format` accepts
  multiple values; with `-o` the file extension is set per format (`.puml` /
  `.mmd`) and multiple formats are written side by side; `--check` validates all
  targets. Configurable via `format` in `[tool.erdify]`.
- Configuration via `[tool.erdify]` in `pyproject.toml`. erdify reads the nearest
  `pyproject.toml` (searching upward from the input) for `title`, `output`,
  `sources`, `exclude`, `exclude_paths`, `infer_keys`, `django_raw_types`,
  `no_enums`, `no_relationships` and `no_default_excludes`. Precedence is explicit
  CLI flag > config value > default; a relative `output` resolves from the project
  root.
- `--check` mode: regenerate in memory and compare to the `--output` file without
  writing, exiting non-zero if it is missing or stale — for CI / pre-commit drift
  checks.
- Django `models.TextChoices` / `models.IntegerChoices` classes are now rendered
  as enums, and a field referencing one via `choices=Status.choices` (or
  `choices=Status`) is linked to that enum. Inline `choices=[("a", "A"), …]`
  tuples are anonymous and not rendered.

### Changed

- **Minimum Python is now 3.11** (was 3.10), enabling the stdlib `tomllib` parser
  for `[tool.erdify]` config with no new runtime dependency.
- Documentation restructured: the README is slimmed to a quickstart, the
  framework showcase and feature overview, with the detailed reference (CLI,
  filtering, viewing, CI, framework specifics) moved into a `docs/` tree.

## [0.5.0] - 2026-06-16

### Added

- Path-based scan filtering. `models.py` files under common non-project
  directories (`site-packages`, `.venv`, `venv`, `node_modules`, `__pycache__`,
  `.git`, …) are now auto-skipped, so running on a Django project picks up only
  your own apps and not installed third-party packages. `--exclude-paths` skips
  additional folders by path/segment glob (e.g. `--exclude-paths migrations
  legacy`), and `--no-default-excludes` disables the built-in skip list. Unlike
  `--exclude` (which filters by class/table name after parsing), this filters
  files before the scan.
- Django ORM is now a supported model source. `models.Model` subclasses become
  entities; columns, `primary_key=True` / implicit `id`, `ForeignKey` (N:1),
  `OneToOneField` (1:1) and `ManyToManyField` (M:N, including `through=`) are
  translated. `class Meta: db_table` overrides the table name and `class Meta:
  abstract = True` bases are inherited but not drawn; `"self"` and `"app.Model"`
  relationship targets are resolved. Django participates in `--sources` (the
  `django` kind). Field types are mapped to readable Python types by default
  (`CharField` → `str`, `AutoField` → `int`, `DateTimeField` → `datetime`, …),
  with ambiguous/unknown fields falling back to their Django name; pass
  `--django-raw-types` to show the original Django field names instead.

## [0.4.2] - 2026-06-16

### Fixed

- Link tables are now detected **structurally** — an entity whose columns are
  exactly two foreign keys, both part of the primary key — instead of by the
  `*Link*` class-name heuristic. Association tables not named `*Link*` (e.g.
  `PostTag`) are now drawn as a proper M:N path, and normal entities that merely
  contain "Link" in their name (e.g. `LinkPreview`) are no longer misclassified
  as link tables (#35).
- A SQLAlchemy `relationship(secondary=Table(...))` that references a module-level
  Core `Table(...)` (rather than a mapped link-table class) is now modelled: the
  association table is synthesized into a link entity and the M:N is drawn through
  it. Previously the table was not parsed at all, so the relationship was dropped
  and the two endpoints were left disconnected (#34).
- Columns with no known type (an untyped Core `Column`) no longer render a
  dangling `:` with an empty type.

## [0.4.1] - 2026-06-15

### Fixed

- Many-to-many relationships declared via `Relationship(link_model=...)`
  (SQLModel) or `relationship(secondary=...)` (SQLAlchemy) no longer emit a
  spurious, mis-cardinalized direct edge between the two endpoints. The
  association is drawn solely through the link table. Such relationships are
  skipped during parsing, and the generator also suppresses any direct edge for
  entity pairs already joined by a link table.

## [0.4.0] - 2026-06-15

### Added

- `--sources` flag to restrict which model kinds become entities (`sqlmodel`,
  `sqlalchemy`, `dataclass`, `pydantic`). Default is unchanged (all kinds). Use
  `--sources sqlmodel sqlalchemy` for a pure DB-table ERD that excludes Pydantic
  DTOs and `@dataclass` query wrappers by kind rather than by name.

### Fixed

- Type strings for generic columns lost their closing bracket (`list[str]` was
  rendered as `list[str`). The optional-wrapper cleanup no longer strips every
  `]`; it unwraps only a leading `Optional[...]`.

## [0.3.1] - 2026-06-15

### Changed

- Packaging: dev tooling is no longer published as installable extras. The
  `[project.optional-dependencies]` table was removed (it surfaced
  `mypy`/`pytest`/`pytest-cov`/`ruff`/`sqlmodel` as public `erdify[dev]` extras
  on PyPI); dev dependencies now live solely in the PEP 735 `[dependency-groups]`
  table. No change to runtime dependencies — erdify still has none.

### Internal

- Added `sqlalchemy` and `pydantic` as explicit dev dependencies (previously
  only pulled in transitively via `sqlmodel`).
- Added a fixture smoke test that imports every non-malformed test fixture to
  guard against fixtures rotting into non-importable code.

## [0.3.0] - 2026-06-12

First public PyPI release. Extends erdify well beyond SQLModel into a
multi-framework ERD generator, and adds the tooling and project setup for
open-source maintenance.

### Added

- **SQLAlchemy 2.0 support** — parse `Mapped[...]` / `mapped_column()` models,
  including positional `ForeignKey(...)` and lowercase `relationship()`. Mixins
  and abstract bases are inherited but not drawn. Detected automatically.
- **Pydantic support** — every `BaseModel` subclass (including transitive)
  becomes an entity; fields typed as another model become relationships.
- **Dataclass support** — every `@dataclass` becomes an entity; nested model
  references become relationships.
- `--exclude` — exclude entities by case-sensitive glob matched against the
  class name or table name; dangling relationships to excluded entities are
  dropped.
- `--infer-keys` — opt-in name heuristic for keyless models (Pydantic/dataclass):
  `id` → primary key, `<x>_id` → foreign key targeting table `<x>`. Does not
  affect SQLModel/SQLAlchemy.
- Framework comparison docs with runnable examples in `docs/examples/` (the same
  schema in all four frameworks renders an identical ERD).

### Changed

- `--exclude` is now implemented (previously a no-op placeholder).
- The package version is single-sourced from the installed metadata
  (`importlib.metadata`); `erdify --version` and `erdify.__version__` no longer
  hardcode the number.
- Project metadata: SPDX `license = "MIT"` (PEP 639), updated description and
  keywords, added `devsuit GmbH` as author.

### Fixed

- `mypy --strict` passes with no errors; type checking is enforced in CI.

### Internal

- CI test matrix covers Python 3.10–3.15 (3.15 pre-release, non-blocking);
  coverage gate at 90%.
- Release publishing via GitHub Actions with the version stamped from the release
  tag (`vX.Y.Z` → `X.Y.Z`); a manual TestPyPI dry-run workflow.

## [0.1.0]

### Added

- Initial release: generate PlantUML ERD diagrams from SQLModel models via AST.

[Unreleased]: https://github.com/devsuit-berlin/erdify/compare/v1.11.2...HEAD
[1.11.2]: https://github.com/devsuit-berlin/erdify/compare/v1.11.1...v1.11.2
[1.11.1]: https://github.com/devsuit-berlin/erdify/compare/v1.11.0...v1.11.1
[1.11.0]: https://github.com/devsuit-berlin/erdify/compare/v1.10.0...v1.11.0
[1.10.0]: https://github.com/devsuit-berlin/erdify/compare/v1.9.1...v1.10.0
[1.9.1]: https://github.com/devsuit-berlin/erdify/compare/v1.9.0...v1.9.1
[1.9.0]: https://github.com/devsuit-berlin/erdify/compare/v1.8.0...v1.9.0
[1.8.0]: https://github.com/devsuit-berlin/erdify/compare/v1.7.0...v1.8.0
[1.7.0]: https://github.com/devsuit-berlin/erdify/compare/v1.6.0...v1.7.0
[1.6.0]: https://github.com/devsuit-berlin/erdify/compare/v1.5.4...v1.6.0
[1.5.4]: https://github.com/devsuit-berlin/erdify/compare/v1.5.3...v1.5.4
[1.5.3]: https://github.com/devsuit-berlin/erdify/compare/v1.5.2...v1.5.3
[1.5.2]: https://github.com/devsuit-berlin/erdify/compare/v1.5.1...v1.5.2
[1.5.1]: https://github.com/devsuit-berlin/erdify/compare/v1.5.0...v1.5.1
[1.5.0]: https://github.com/devsuit-berlin/erdify/compare/v1.4.5...v1.5.0
[1.4.5]: https://github.com/devsuit-berlin/erdify/compare/v1.4.4...v1.4.5
[1.4.4]: https://github.com/devsuit-berlin/erdify/compare/v1.4.3...v1.4.4
[1.4.3]: https://github.com/devsuit-berlin/erdify/compare/v1.4.2...v1.4.3
[1.4.2]: https://github.com/devsuit-berlin/erdify/compare/v1.4.1...v1.4.2
[1.4.1]: https://github.com/devsuit-berlin/erdify/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/devsuit-berlin/erdify/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/devsuit-berlin/erdify/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/devsuit-berlin/erdify/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/devsuit-berlin/erdify/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/devsuit-berlin/erdify/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/devsuit-berlin/erdify/compare/v0.16.0...v1.0.0
[0.16.0]: https://github.com/devsuit-berlin/erdify/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/devsuit-berlin/erdify/compare/v0.14.1...v0.15.0
[0.14.1]: https://github.com/devsuit-berlin/erdify/compare/v0.14.0...v0.14.1
[0.14.0]: https://github.com/devsuit-berlin/erdify/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/devsuit-berlin/erdify/compare/v0.12.3...v0.13.0
[0.12.3]: https://github.com/devsuit-berlin/erdify/compare/v0.12.2...v0.12.3
[0.12.2]: https://github.com/devsuit-berlin/erdify/compare/v0.12.1...v0.12.2
[0.12.1]: https://github.com/devsuit-berlin/erdify/compare/v0.12.0...v0.12.1
[0.12.0]: https://github.com/devsuit-berlin/erdify/compare/v0.11.5...v0.12.0
[0.11.5]: https://github.com/devsuit-berlin/erdify/compare/v0.11.4...v0.11.5
[0.11.4]: https://github.com/devsuit-berlin/erdify/compare/v0.11.3...v0.11.4
[0.11.3]: https://github.com/devsuit-berlin/erdify/compare/v0.11.2...v0.11.3
[0.11.2]: https://github.com/devsuit-berlin/erdify/compare/v0.11.1...v0.11.2
[0.11.1]: https://github.com/devsuit-berlin/erdify/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/devsuit-berlin/erdify/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/devsuit-berlin/erdify/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/devsuit-berlin/erdify/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/devsuit-berlin/erdify/compare/v0.7.2...v0.8.0
[0.7.2]: https://github.com/devsuit-berlin/erdify/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/devsuit-berlin/erdify/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/devsuit-berlin/erdify/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/devsuit-berlin/erdify/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/devsuit-berlin/erdify/compare/v0.4.2...v0.5.0
[0.4.2]: https://github.com/devsuit-berlin/erdify/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/devsuit-berlin/erdify/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/devsuit-berlin/erdify/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/devsuit-berlin/erdify/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/devsuit-berlin/erdify/compare/v0.1.0...v0.3.0
[0.1.0]: https://github.com/devsuit-berlin/erdify/releases/tag/v0.1.0
