---
description: "Draw an ERD of a Snowflake schema from a GET_DDL export or a dbt project. erdify never connects to Snowflake and needs no credentials."
---

# Snowflake

erdify draws Snowflake schemas from files you export. It never connects to
Snowflake, so it needs no account, role, warehouse or credentials, and it runs
offline.

## Which way to use

| | [`GET_DDL` export](#from-a-get_ddl-export) | [dbt project](#from-a-dbt-project) |
|---|---|---|
| Use it when | The schema declares its foreign keys, or dbt doesn't build it | dbt builds the schema |
| Input | `schema.sql` | `target/manifest.json`, with `catalog.json` for all columns |
| Relationships from | Declared foreign keys | dbt `relationships` tests and constraints |
| Install | `erdify[sql]` | `erdify` |

Snowflake doesn't enforce foreign keys on standard tables, so many warehouses
never declare them. A `GET_DDL` export of such a schema gives tables without
lines between them. If dbt builds it, use the dbt project: its tests usually
state the relationships.

## From a `GET_DDL` export

Run this in a worksheet and save the result as `schema.sql`:

```sql
SELECT GET_DDL('SCHEMA', 'ANALYTICS.CORE', TRUE);
```

```bash
pip install 'erdify[sql]'
erdify schema.sql --sql-dialect snowflake -o docs/erd.puml
```

Standard, dynamic and hybrid tables are drawn, also those created with
`AS SELECT`, `CLONE` or `LIKE`. An example with its diagram, and the limits
(dynamic tables have no column types), are on the
[SQL DDL page](sql.md#snowflake).

## From a dbt project

```bash
dbt docs generate                            # writes manifest.json and catalog.json
erdify target/manifest.json -o docs/erd.puml
```

dbt connects to Snowflake with your own profile to read the column types;
erdify only reads the two files. `dbt parse` alone needs no connection, but then
only the columns described in the project's YAML are drawn. Snowflake's
upper-case names are matched with the names in the YAML. See
[dbt Projects](dbt.md) for what is drawn, and for `--dbt-select` to draw only a
part of a large project.

## Keeping the diagram up to date

Commit the diagram and run the same command with `--check` in CI: it fails when
the diagram no longer matches. CI needs no Snowflake access for a committed
`schema.sql` or for a manifest from `dbt parse`. See
[CI/CD & pre-commit](../usage/ci.md) and, for dbt,
[Checking the diagram in CI](dbt.md#checking-the-diagram-in-ci).

## What is tested

The test suite contains output of a real Snowflake account for both ways: a
`GET_DDL` export, and the manifest and catalog of a dbt project built in
Snowflake. CI itself doesn't connect to Snowflake.
