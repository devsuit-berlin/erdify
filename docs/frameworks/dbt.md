---
description: "Generate an ERD from a dbt project's target/manifest.json: tables, keys and relationships from dbt tests and constraints, without a warehouse connection."
---

# dbt Projects

Warehouses built with [dbt](https://www.getdbt.com/) rarely declare foreign
keys, so their DDL has no relationships to draw. The dbt project knows them: as
`relationships` tests and as constraints. erdify reads both from
`target/manifest.json`, which dbt writes. It never runs dbt and never connects
to the warehouse.

## Usage

```bash
dbt parse                                    # writes target/manifest.json
erdify target/manifest.json -o docs/erd.puml
```

No extra is needed. Always name the file: erdify doesn't look for manifests
when it scans a directory. Output formats, `--check`, `--inject` and
`--exclude` work as for any other input.

```mermaid
erDiagram
    country {
        integer id "nullable"
        varchar name "nullable"
    }
    dim_customer {
        integer id PK
        integer country_id FK "nullable"
        varchar email "nullable"
    }
    fct_order {
        integer order_id PK
        integer customer_id FK
        integer raw_id FK "nullable"
        integer parent_id FK "nullable"
        integer eph_id "nullable"
    }
    dim_customer }o--o| country : "country_id"
    fct_order }o--|| dim_customer : "customer_id"
    fct_order }o--o| fct_order : "parent_id"
```

## Columns and types

The manifest has only the columns the project's YAML **describes**, and their
type only if it has a `data_type`. All columns with their real types are in
`catalog.json`, which dbt writes from the warehouse:

```bash
dbt docs generate                            # dbt 2: add --write-catalog
erdify target/manifest.json -o docs/erd.puml
```

erdify reads `catalog.json` when it is in the same folder as the manifest, and
says on stderr whether it found one.

| | Without a catalog | With a catalog |
|---|---|---|
| Columns | Described ones, and those a test or constraint names | All of the table's |
| Types | The YAML's `data_type`, else none (Mermaid shows `unknown`; PlantUML then leaves out the `?` for nullable too) | The warehouse's |
| Link tables | Drawn as ordinary tables | Detected, as for other inputs |

Column names match ignoring case, and the YAML's spelling is shown. Snowflake
stores unquoted names in upper case; a column that only the catalog has is
shown in lower case there. ([More on Snowflake](snowflake.md).) A table that is missing in the catalog (not built
yet) is drawn from the YAML, and a warning names it.

## What is drawn

| dbt resource | Drawn |
|---|---|
| Models, seeds, snapshots | Yes |
| Sources | Only when a relationship joins them with a drawn table |
| Ephemeral models | No, they have no table; a relationship to one is named in a warning |
| Disabled resources, tests, analyses | No |

Tables have their dbt name, because it is the same for every developer, unlike
the database and schema. A versioned model is `dim_customer.v2`, a source
`raw.customers`. Two packages with a model of one name give `package.name`.

For tools that split a large project into several diagrams, `--format json` and
the [Python API](../usage/cli.md#python-api) also give each table a `group`:

| Table | `group` |
|---|---|
| Model, seed or snapshot in a folder (`models/marts/finance/x.sql`) | The top folder: `marts` |
| Source | The source's name: `raw` |
| File directly in `models/`, `seeds/` or `snapshots/` | None |

Models of installed packages follow the same rule. The diagrams don't show the
group.

### Keys

- **Primary key:** a `primary_key` constraint. Without one, the column tested as
  both `unique` and `not_null`; without such a column, the columns of a
  `dbt_utils.unique_combination_of_columns` test. If several qualify, erdify
  picks none: the project doesn't say which one is meant. erdify reads
  `combination_of_columns` only as a list, so an unrendered Jinja string
  contributes no columns or key.
- **Unique:** a `unique` test or constraint on one column.
- **Nullable:** every column without a `not_null` test or constraint that is not
  in the primary key.
- A `unique` or `not_null` test with a `where` filter doesn't count, and neither
  does one on an expression (`lower(email)`).

### Relationships

- `relationships` and `dbt_utils.relationships_where` tests, also filtered ones.
- `foreign_key` constraints with `to` and `to_columns`, on a column or the model.
  The contract doesn't have to be enforced.

Cardinality follows the keys: a unique column gives 1:1, a nullable one an
optional parent ([details](sql.md#relationship-cardinality)). erdify guesses
nothing from column names. A relationship it can't resolve is left out with a
warning on stderr that names the table and column.

## Show only some tables (`--dbt-select`)

```bash
erdify target/manifest.json --dbt-select tag:mart
erdify target/manifest.json --dbt-select path:models/marts path:models/core
```

| Selector | Matches |
|---|---|
| `tag:mart` | Resources with the tag |
| `path:models/marts` | Resources defined in the folder or below, or in that file |
| `package:shop` | Resources of the package |

A table is drawn if any selector matches; sources are selected the same way.
Keys and relationships are read from the whole project first, so the selection
never changes them. dbt's graph operators (`+model`),
intersections (`a,b`) and wildcards (`*`) are not supported.

```toml
[tool.erdify]
dbt_select = ["tag:mart"]
```

## Checking the diagram in CI

`--check` compares the text of the diagram, so generate it the same way
everywhere:

- **Use a catalog in both places or in neither.** A CI job that only runs
  `dbt parse` has none, and a diagram made with one then fails the check. A
  stale `target/catalog.json` on your machine counts too: delete it if CI has
  none.
- For `--format json`, use one fixed `dbt --target`: the output names the
  schema, which usually differs per developer.

`dbt parse` needs a profile, but no working credentials. If the project uses
packages, run `dbt deps` first.

## Supported dbt versions

dbt Core 1.8 to 1.11 and dbt 2 (checked with the 2.1 beta), which all write
manifest schema v12. erdify is tested with the output of DuckDB and Snowflake
projects. See
[Installation](../installation.md#supported-framework-versions). Another schema
version is read with a warning.

## Not supported

- Lineage (which model is built from which): dbt's own docs show it.
- The semantic layer's entities, and `accepted_values` tests as enums.
- Tests of the `dbt_constraints` package and of other packages.
- A foreign key constraint with only an `expression`.
