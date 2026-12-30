---
description: "Generate an ERD from .sql DDL files with the optional erdify[sql] extra: CREATE TABLE, foreign keys, enums and dialect handling."
---

# SQL DDL Frontend

erdify can generate an ERD directly from `.sql` files — no database connection, no
ORM models required. The SQL frontend is an **optional extra** that pulls in
[sqlglot](https://github.com/tobymao/sqlglot) as the only additional dependency.

## Installation

```bash
pip install "erdify[sql]"
# or with uv
uv add "erdify[sql]"
```

The core `erdify` package remains dependency-free; sqlglot is only installed when
you request the `[sql]` extra.

## Usage

Point erdify at a single `.sql` file, or at a directory together with
`--include '*.sql'` to discover `.sql` files recursively. Passing a directory
**without** `--include` uses the default `models.py` pattern and will not pick
up any `.sql` files.

```bash
# Single file — no --include needed
erdify schema.sql

# Directory — must add --include to discover .sql files
erdify ./db/migrations --include '*.sql'

# Deeper trees use the same pattern
erdify ./db --include '*.sql'

# Specify the SQL dialect explicitly
erdify schema.sql --sql-dialect postgres
```

### `--sql-dialect`

erdify passes the dialect to sqlglot's parser. Omitting it uses sqlglot's generic
dialect, which handles standard SQL well but silently drops dialect-specific
constructs. Notable case:

- **`CREATE TYPE ... AS ENUM`** is a PostgreSQL extension. It is only recognised
  when you pass `--sql-dialect postgres`. Under the generic dialect those statements
  are skipped and no enum entities are emitted.
  A column of an enum type is matched to it by name, folded like PostgreSQL
  folds identifiers: a quoted name (`"order state"`) is read without its quotes
  and keeps its case, an unquoted one is case-insensitive. The schema is not
  part of the match, so enums of the same name in two schemas are one enum.

The flag is also settable in `pyproject.toml`:

```toml
[tool.erdify]
sql_dialect = "postgres"
```

## Supported DDL Subset

| Construct | Support | Notes |
|-----------|---------|-------|
| `CREATE TABLE` | ✅ | Table name becomes the entity name; schema-qualified names (`schema.table`) are normalised to the table name part, and the schema is kept as the entity's `schema` (API and [JSON](../usage/output-formats.md#json); a database / catalog part, `db.schema.table`, is dropped). Tables of the same name in different schemas stay separate entities, each named `schema.table` (`core.customer`, `mart.customer`); one declared without a schema keeps its bare name, and a table in one schema only keeps its short name ([#353](https://github.com/devsuit-berlin/erdify/issues/353)). Trailing table options sqlglot doesn't know (SQLite's `WITHOUT ROWID`) are ignored |
| `CREATE TABLE … AS SELECT`, Snowflake dynamic tables | ✅ | Columns are named by the statement's column list, else by the `SELECT` list: a plain column (`id`) or an alias (`x AS y`). MySQL adds the selected columns to a column list. They have no type (Mermaid shows `unknown`), no keys, and are nullable. `*` and expressions without an alias are left out, with a warning on stderr ([#354](https://github.com/devsuit-berlin/erdify/issues/354)) |
| `CREATE TABLE … CLONE t` / `LIKE t` | ✅ | Copies the columns of `t`, with what the database copies: a clone and Snowflake's `LIKE` take every key; elsewhere `LIKE` takes no foreign keys, and in PostgreSQL primary and unique keys only with `INCLUDING INDEXES` / `ALL` and defaults only with `INCLUDING DEFAULTS` / `ALL`. When `t` is not in the input (or has no known columns), the table is skipped with a warning |
| Primary keys — inline (`col INT PRIMARY KEY`) | ✅ | |
| Primary keys — table constraint (`PRIMARY KEY (col, …)`) | ✅ | Composite PKs supported |
| Foreign keys — inline (`col INT REFERENCES other(id)`) | ✅ | Without a column list (`REFERENCES other`), the key references `other`'s primary key, paired in key order for a composite key |
| Foreign keys — table constraint (`FOREIGN KEY … REFERENCES …`) | ✅ | |
| Foreign keys — `ALTER TABLE … ADD FOREIGN KEY` | ✅ | Two-pass resolution; forward references resolved after all tables are parsed |
| `NOT NULL` / `NULL` | ✅ | Reflected in the `nullable` field attribute; an explicit `NULL` (or no constraint) is nullable. A primary-key column is always treated as `NOT NULL` (SQL standard), including under `--sql-dialect sqlite`, where a non-`INTEGER` or composite key of a rowid table technically accepts `NULL` (a legacy quirk SQLite documents as a bug) |
| `DEFAULT` | ✅ | Default expression captured as a string |
| `CREATE TYPE … AS ENUM` | ✅ | Requires `--sql-dialect postgres`; silently skipped under the generic dialect. A column of the type links to the enum, also with a quoted (`"order state"`) or differently cased unquoted type name |
| `CREATE INDEX` | ✅ (JSON only) | Detected and emitted in `--format json`; not drawn in PlantUML or Mermaid diagrams (consistent with the Indexes note in the [feature matrix](../features.md)) |
| `CREATE UNIQUE INDEX` | ✅ | On one plain column and without `WHERE`, the column is unique like a `UNIQUE` constraint (`UK`, 1:1 for a foreign key). A composite, partial or expression unique index doesn't make a column unique |
| Identifier case | ✅ | Names are resolved the way the dialect folds them: unquoted names are case-insensitive (`REFERENCES Customer(ID)` is `customer.id`), and with `--sql-dialect postgres` a quoted `"Account"` stays apart from `account`. A name that still matches nothing exactly is matched case-insensitively when that is unambiguous |
| Schemas in references | ✅ | `REFERENCES core.customer(id)` is the `customer` table in schema `core`. When that schema has no `customer`, a `customer` declared without a schema is meant, never one in another schema (else no edge is drawn). An unqualified `REFERENCES customer` is the only table of that name; of several in different schemas, the one in the referencing table's schema, else the one declared without a schema, else none is drawn (ambiguous). `ALTER TABLE` and `CREATE INDEX` find their table the same way, except that they have no referencing table: an unqualified name among several schemas only falls back to a table declared without a schema. The JSON `foreign_table` names the target as `schema.table.column` when the table it resolves to is in a schema; an unresolved reference keeps the schema it names ([#353](https://github.com/devsuit-berlin/erdify/issues/353)) |
| Quoted names with spaces or punctuation (`"Order Items"`) | ✅ | Kept in the IR and JSON; each diagram format encodes what its syntax can't take ([Names with spaces or special characters](../usage/output-formats.md#names-with-spaces-or-special-characters)) |

> **NOTE:** Functional/expression indexes (e.g. `CREATE INDEX ... ON t(lower(col))`) are not mapped
> to a column — only plain-column indexes set the JSON `index` flag. Expression indexes are silently
> ignored.

## Snowflake

erdify never connects to Snowflake ([overview of both ways to draw a Snowflake
schema](snowflake.md)). Export the schema yourself, in a worksheet:

```sql
SELECT GET_DDL('SCHEMA', 'ANALYTICS.CORE', TRUE);  -- or GET_DDL('DATABASE', 'ANALYTICS', TRUE)
```

Save the result as `schema.sql` and draw it:

```bash
erdify schema.sql --sql-dialect snowflake
```

or set the dialect once in `pyproject.toml`:

```toml
[tool.erdify]
sql_dialect = "snowflake"
```

For [this export](https://github.com/devsuit-berlin/erdify/blob/main/tests/fixtures/sql_snowflake/export.sql)
(`GET_DDL` of a small test database), `--format mermaid` produces:

```mermaid
erDiagram
    CUSTOMER {
        decimal_38_0 ID PK
        varchar_255 EMAIL UK
        varchar_16777216 displayName "nullable"
        variant ATTRS "nullable"
        timestampntz_9 CREATED_AT "nullable, default CURRENT_TIMESTAMP()"
    }
    CUSTOMER_TOTALS {
        unknown CUSTOMER_ID "nullable"
        unknown TOTAL "nullable"
    }
    ORDERS {
        decimal_38_0 ID PK
        decimal_38_0 CUSTOMER_ID FK
        decimal_10_2 TOTAL "nullable"
    }
    ORDER_ITEM {
        decimal_38_0 ORDER_ID PK,FK
        varchar_40 SKU PK,FK
        decimal_5_0 QTY "nullable, default 1"
    }
    PRODUCT {
        varchar_40 SKU PK
        array TAGS "nullable"
        object META "nullable"
        geography ORIGIN "nullable"
        timestampltz_9 SEEN_LTZ "nullable"
        timestamptz_9 SEEN_TZ "nullable"
    }
    ORDERS }o--|| CUSTOMER : "CUSTOMER_ID"
    ORDER_ITEM }o--|| ORDERS : "ORDER_ID"
    ORDER_ITEM }o--|| PRODUCT : "SKU"
```

- **Constraints are informational.** Snowflake doesn't enforce primary, unique
  and foreign keys on standard tables, and many warehouses (dbt-built ones in
  particular) never declare them. erdify draws only the relationships the DDL
  declares: without foreign keys, you get the tables but no lines between them.
  If dbt builds the warehouse, draw the [dbt project](dbt.md) instead: its
  tests have the relationships.
- **Dynamic tables** are exported with column names but no types, so their
  columns show `unknown` in Mermaid and no type in PlantUML.
- **Types** are shown with sqlglot's names: `NUMBER(38,0)` is `decimal(38, 0)`,
  `TIMESTAMP_NTZ(9)` is `timestampntz(9)`.
- **Hybrid tables** are drawn like any other table. Their inline `INDEX`
  clauses set the JSON `index` flag, like a `CREATE INDEX`.
- **Views** are not drawn.

## Relationship Cardinality

A foreign key is rendered as **N:1**: `}o--||` when the column is `NOT NULL`,
and `}o--o|` when it is nullable. A single-column
`UNIQUE` foreign key is a **1:1** relationship, drawn `child ... parent`: the
child end is `|o` (uniqueness caps a parent at zero-or-one child), and the
parent end follows FK nullability — so it renders `|o--||` when the column is
`NOT NULL`, and `|o--o|` when it is nullable. Both
column-level `col ... UNIQUE` and single-column table-level `UNIQUE (col)`
(anonymous or named `CONSTRAINT ... UNIQUE (col)`) and a single-column
`CREATE UNIQUE INDEX` are recognized; composite `UNIQUE (a, b)` is not. A unique column is also
flagged with a `UK` marker (not a table's only primary-key column, which the
key already makes unique; a member of a composite primary key, yes) in the entity block ([#97](https://github.com/devsuit-berlin/erdify/issues/97)).
A foreign key that is also the table's only primary-key column (a shared
primary key, e.g. `id INTEGER PRIMARY KEY REFERENCES users(id)`) is unique by
definition and is drawn 1:1 as well; one that is part of a composite primary
key stays N:1, unless it is unique on its own.

When erdify skips a table because it has no known columns, the warning
includes the schema if given. For example, `--exclude mart.b` silences
the warning for `mart.b` alone, while `--exclude b` matches any schema.

A statement that fails to parse is reported on stderr and skipped; the rest of
its file is still read (with [`--strict`](../usage/cli.md#files-that-cannot-be-parsed-strict),
erdify exits `1` instead).

erdify's reading of DDL is checked against the schema SQLite builds from the
same statements (tables, keys, nullability, uniqueness) by the
[ground-truth tests](https://github.com/devsuit-berlin/erdify/blob/main/CONTRIBUTING.md#ground-truth-tests).

## Deferred / Not Supported

The following constructs are intentionally out of scope for v1:

| Item | Status |
|------|--------|
| Composite `UNIQUE (a, b)` → relationship | Not supported (single-column only) |
| `CREATE VIEW` | Not supported |
| `*` and unnamed expressions in `CREATE TABLE … AS SELECT` | Left out, with a warning; a table with only `SELECT *` is drawn without columns |
| Tables without a column list (PostgreSQL `PARTITION OF`) | Skipped, with a warning |
| `CREATE VIRTUAL TABLE` (SQLite FTS, R*Tree, …) | Not supported (skipped) |
| `CHECK` constraints | Not supported |
| Generated columns with `STORED` / `VIRTUAL` without `--sql-dialect` | sqlglot's generic dialect can't parse them: that `CREATE TABLE` is skipped with a parse error. Pass `--sql-dialect` (e.g. `postgres`, `mysql`, `sqlite`) |
| Enum types in several schemas | The schema is not part of an enum's name: `a.mood` and `b.mood` are one enum `mood` ([#371](https://github.com/devsuit-berlin/erdify/issues/371)) |
| Schema-qualified references to enum names containing a dot (e.g. `public."billing.state"`) | The schema prefix can prevent an exact match. Unqualified `"billing.state"` works. |
| Triggers / stored procedures | Not supported |
| Live database introspection | Not supported (no connection required by design) |

## Example

```sql
-- schema.sql (PostgreSQL)
CREATE TYPE user_role AS ENUM ('admin', 'member', 'guest');

CREATE TABLE users (
    id   SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    role user_role NOT NULL DEFAULT 'member'
);

CREATE TABLE orders (
    id         SERIAL PRIMARY KEY,
    user_id    INT NOT NULL REFERENCES users(id),
    total      NUMERIC(10, 2) NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
```

```bash
erdify schema.sql --sql-dialect postgres --format mermaid
```

produces a Mermaid ERD with `users`, `orders` and the `user_role` enum, with a
foreign-key edge from `orders.user_id` to `users`.
