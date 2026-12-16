---
description: "erdify generates PlantUML, Mermaid, JSON and HTML ER diagrams from SQLModel, SQLAlchemy, Django, Pydantic, dataclass, SQL DDL (including Snowflake) and dbt sources — by parsing them, with no imports and no database."
---

# erdify

**One ERD generator for the Python models, SQL DDL and dbt projects in your
repository — parsed from source, with no imports, no database connection and no
runtime dependencies.**

![The same User/Order schema in SQLModel, SQLAlchemy, Django, Pydantic and dataclasses, all producing one ERD](examples/frameworks.png "Five frameworks, one diagram")

The same two tables, written in SQLModel, SQLAlchemy 2.0, Django, Pydantic and
dataclasses, all render to the same diagram (Pydantic and dataclasses with
`--infer-keys`, as they have no keys).

## Install and run

```bash
uvx erdify ./src/database -o docs/erd.puml        # no install
pip install erdify                                 # or install it
erdify ./src/database --format mermaid -o docs/erd.mmd
```

That is the whole tool: point it at a directory, get PlantUML, Mermaid, JSON or
a self-contained HTML page. `--inject` writes the diagram straight into a
Markdown file, and `--check` fails your build when it drifts out of date.

## Why erdify?

erdify reads your source with the standard library's `ast` module. It never
imports your code and never opens a connection, so it runs in a docs pipeline, a
pre-commit hook or a CI job against a repository it cannot even install — and it
covers five frameworks plus SQL DDL and dbt with one command.

That includes **[Snowflake](frameworks/snowflake.md)**: draw a schema from a
`GET_DDL` export or a dbt project, without giving erdify any credentials.

→ **[How it compares to eralchemy, erdantic, graph_models and DBML](comparison.md)**,
including where each of those is the better choice.

## Contents

- [Installation](installation.md) — install via pip, uv, pipx or run with uvx
- [Quickstart](quickstart.md) — the handful of commands you'll use most, with links to the details
- [Features](features.md) — the full matrix of what erdify recognizes in models, SQL DDL and dbt projects
- [Comparison](comparison.md) — erdify next to the other ERD generators
- [CLI & Python API](usage/cli.md) — command-line options, running as a module, and the Python API (incl. programmatic access)
- [Output Formats](usage/output-formats.md) — PlantUML, Mermaid, JSON and HTML, `--format`, output naming
- [Filtering & Key Inference](usage/filtering.md) — `--exclude`, `--exclude-paths`, `--sources`, `--dbt-select`, and `--infer-keys`
- [Viewing the Diagram](usage/viewing.md) — render online, locally with PlantUML, or in VS Code
- [CI/CD & pre-commit](usage/ci.md) — keep ERDs up to date in CI and via pre-commit hooks
- [Arrange with erdify-studio](usage/studio.md) — drag and drop your ERDs, commit the layout, check it in CI
- [Frameworks Overview](frameworks/index.md) — the five frameworks side by side, how each is detected, and a worked example with the generated PlantUML
- [Django ORM](frameworks/django.md) — Django-specific parsing details (table names, FK mapping, `db_column`, type mapping, enums, abstract bases, the user model)
- [SQL DDL](frameworks/sql.md) — generate ERDs from `.sql` files via the optional `erdify[sql]` extra (`CREATE TABLE`, foreign keys, enums)
- [dbt Projects](frameworks/dbt.md) — generate ERDs from a dbt `target/manifest.json`, with relationships from dbt tests and constraints
- [Snowflake](frameworks/snowflake.md) — from a `GET_DDL` export or a dbt project, without a connection
- [Python Parsing Limitations](frameworks/limitations.md) — what the AST parser cannot see, and what to do instead
- [Troubleshooting](troubleshooting.md) — symptom-first fixes for the common surprises
