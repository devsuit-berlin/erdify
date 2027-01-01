---
description: "PlantUML, Mermaid, JSON and standalone HTML output from erdify, how --output extensions are normalized, and Markdown injection."
---

# Output Formats

erdify renders to four formats, chosen (one or more) with `--format`:

| Format | Extension | What it is |
| ------ | --------- | ---------- |
| `plantuml` (default) | `.puml` | PlantUML ERD source |
| `mermaid` | `.mmd` | Mermaid `erDiagram` source (renders natively on GitHub/GitLab) |
| `json` | `.json` | The parsed model as structured JSON, for downstream tools |
| `html` | `.html` | A self-contained page that draws the ERD with Mermaid |

```bash
erdify ./src/database --format mermaid -o docs/erd.mmd
erdify ./src/database --format plantuml mermaid -o docs/erd   # writes both
```

## How `--output` and extensions work

The extension of `-o` is **normalized to match the format**: erdify strips any
existing suffix and appends the format's extension (`.puml`, `.mmd`, `.json`,
`.html`). So `-o docs/erd`, `-o docs/erd.puml` and `-o docs/erd.txt` all produce
`docs/erd.puml` for PlantUML.

- One format, no `-o` → printed to stdout.
- Multiple formats → require `-o`; each is written to `<base>.<ext>`.
- `--check` validates **every** target file and exits non-zero if any is missing
  or stale.

Set a default in `pyproject.toml`:

```toml
[tool.erdify]
format = ["plantuml", "mermaid"]
output = "docs/erd"
```

## Mermaid

Mermaid `erDiagram` output renders natively on GitHub and GitLab, so you can
embed an ERD directly in Markdown without a PlantUML/Graphviz toolchain. The
left tab is what erdify writes to the `.mmd` file; the right tab is what GitHub
(and this page) draws from it:

=== "Source"

    ```
    erDiagram
        User {
            int id PK
            str name
            str email
        }
        Order {
            int id PK
            int user_id FK
            float total
        }
        Order }o--|| User : "user_id"
    ```

=== "Rendered"

    ```mermaid
    erDiagram
        User {
            int id PK
            str name
            str email
        }
        Order {
            int id PK
            int user_id FK
            float total
        }
        Order }o--|| User : "user_id"
    ```

Notes:

- Relationships use crow's-foot cardinalities identical to PlantUML
  (`}o--||` N:1, `||--o{` 1:N, `||--||` 1:1, `}o--o{` M:N). The parent end
  of a foreign-key edge follows the FK's nullability: a nullable FK is drawn
  `}o--o|` (the child may have no parent). A unique single-column foreign key
  is a 1:1 rendered `|o--||` (NOT NULL FK) or `|o--o|` (nullable FK), and so
  is a foreign key that is its table's only primary-key column (shared
  primary key).
- A model reference without a foreign key (Pydantic / dataclass, or a
  `relationship()` whose pair no FK column connects) typed as optional
  (`user: User | None`, `None | User`, `Optional[User]`, `Union[User, None]`,
  or any of these inside `Annotated[...]`) is drawn `}o--o|`, a required one
  (`user: User`) `}o--||`.
- A unique column is marked `UK` in the entity block, alongside `PK`/`FK`.
  A table's only primary-key column is unique by being the key and never
  gets `UK`; a member of a composite primary key that is unique on its own
  does (and, as a foreign key, is drawn 1:1, also in a link table).
- Mermaid has no enum construct, so each used enum is rendered as an entity block
  listing its values; the referencing column keeps the enum name as its type.
- Attribute types are reduced to a single Mermaid-safe token (e.g. `list[str]`
  becomes `list_str`).
- Names with spaces or special characters are encoded, see below.

## Names with spaces or special characters

A SQL quoted identifier (`"Order Items"`), a Django `db_column` or a class
named like a Mermaid keyword (`Class`, `Style`, `One`, `To`) is not valid
diagram syntax as it is. erdify encodes such names so every format parses,
and shows the real name wherever the syntax allows it. JSON always keeps the
real names.

| Name in | Mermaid / HTML | PlantUML |
| ------- | -------------- | -------- |
| Entity / table, enum | Quoted (`"Order Items" {`) when it isn't one plain word or starts with a keyword | Real name as the display name, one-word alias (`entity "Order Items" as Order_Items`) |
| Column | Invalid characters become `_`, a leading digit or key (`pk`, `fk`, `uk`) gets a `_` prefix, and the real name leads the comment: `int Item_Key PK "Item Key"` | Real name; quoted in the macro when it holds `,`, `(`, `)`, `"` or `<` (`column("a,b")`) |
| Enum value | Same as a column: `enum in_progress "in progress"` | Real value |
| Relationship label, comment, default | Real text; `"`, `#`, `%`, `\`, `&`, `<`, `>` and `~` are written as Mermaid entity codes (`#quot;`, `#lt;`, ...), which Mermaid draws as the character | Real text; `"` and `<` as `&#34;` / `&#60;` |

In both formats a line break (any control character) in a name or text becomes a space.

- An encoded name that collides with another one (`"a b"` and `a_b` both
  become the PlantUML alias `a_b`, or an entity and an enum share a name) gets
  a `_2`, `_3`, ... suffix. A name that is valid as it is keeps it.
- Mermaid reads `direction TB` (`BT`, `LR`, `RL`) in a quoted entity name as
  a layout statement, so its space is written `#32;` (in all quoted text; it
  draws the same).
- `--format html` HTML-escapes the Mermaid source in the page.
- PlantUML reads a backslash followed by `n` as a line break in any text; a
  name containing `\n` is drawn on two lines.

## JSON

`--format json` emits the parsed model as structured JSON — the integration
point for downstream tools that want erdify's model without re-parsing source.

```json
{
  "schema_version": 1,
  "title": "Database ERD",
  "entities": [
    {
      "name": "Order",
      "table_name": "order",
      "schema": null,
      "source": "sqlmodel",
      "module": "shop.models",
      "app": null,
      "group": null,
      "is_link_table": false,
      "fields": [
        {"name": "id", "type": "int", "primary_key": true, "foreign_key": false,
         "nullable": false, "foreign_table": null, "index": false, "unique": false,
         "default": null}
      ],
      "relationships": [
        {"target": "User", "type": "one", "attribute": "user", "nullable": false,
         "inverse": null}
      ]
    }
  ],
  "edges": [
    {"from_entity": "Order", "to_entity": "User", "label": "user_id", "kind": "foreign_key",
     "from_end": {"optional": true, "many": true}, "to_end": {"optional": false, "many": false}}
  ],
  "enums": [{"name": "Status", "values": ["DRAFT", "PUBLISHED"], "used_by": ["Order"]}]
}
```

### Schema

The schema is also published as a [JSON Schema](https://json-schema.org/)
(draft 2020-12): [`output-v1.json`](../schema/output-v1.json)
(`https://erdify.devsuit.io/schema/output-v1.json`). It allows keys it doesn't
list, so a document from a later erdify that adds keys still validates. CI
validates erdify's output for every test fixture against it.

Top level:

| Key | Type | Description |
|---|---|---|
| `schema_version` | integer | Version of this document shape. Currently `1`. |
| `title` | string | The diagram title (`--title`). |
| `entities` | array of entity | One object per table / model. |
| `edges` | array of edge | The relationship lines the diagram draws, in diagram order: the same edges PlantUML and Mermaid draw. Empty when relationships are disabled (`--no-relationships`). Added in 1.7.0. |
| `enums` | array of enum | Every parsed enum; the diagrams draw only those a field uses, those with a non-empty `used_by` (`enum_users()` in the Python API). Empty when enums are disabled (`--no-enums`). |

Entity:

| Key | Type | Description |
|---|---|---|
| `name` | string | Class name (or table name for SQL DDL). Unique within the document: same-name SQL tables in different schemas are named `schema.table` (`core.customer`); one declared without a schema keeps its bare name. Same-name model classes in different modules are named `module.Class` (`billing.models.Address`; the path from the scanned folder when the modules are named alike), only when more than one of them is built (before `--exclude`; `--sources` leaves out the others). A dbt table has its dbt name: `dim_customer`, `dim_customer.v2` for a versioned model, `raw.customers` for a source, `package.name` when two packages share a name. Edges refer to entities by it. |
| `table_name` | string | Database table name. |
| `schema` | string or null | The database schema the table is in: a schema-qualified SQL table (`core.customer` → `core`; a database / catalog part before it is not included), SQLAlchemy / SQLModel `__table_args__ = {"schema": ...}` (also from a mixin or abstract base), a Core `Table(..., schema=...)`, or a declarative base's `metadata = MetaData(schema=...)`. For dbt, the schema of the `--target` the manifest was written with. `null` when the source names none. Added in 1.7.0. |
| `source` | string | One of `sqlmodel`, `sqlalchemy`, `django`, `dataclass`, `pydantic`, `sql`, `dbt` (since 1.10.0). |
| `module` | string or null | The dotted Python module the class (or Core table) is defined in. It is named from the file's package, the directories above it with an `__init__.py`: `src/shop/models.py` in package `shop` is `shop.models`; a file outside a package is its file name (`models`). `null` for SQL DDL and dbt. Added in 1.7.0. |
| `app` | string or null | The Django app label: `Meta.app_label`, else the app's `AppConfig` `label` / `name`, else its package name (the same label erdify's default Django table names use). `null` for every other source. Added in 1.7.0. |
| `group` | string or null | dbt: the top folder a model, seed or snapshot is in (`marts` for `models/marts/finance/x.sql`), or the name of a source. `null` for a file directly in its resource folder (`models/x.sql`) and for every other source. Added in 1.11.0. |
| `is_link_table` | boolean | `true` for a detected many-to-many join table. |
| `fields` | array of field | Columns, in declaration order. |
| `relationships` | array of relationship | Empty when relationships are disabled (`--no-relationships`). |

Field:

| Key | Type | Description |
|---|---|---|
| `name` | string | Column / attribute name. |
| `type` | string | Type as written in the source (or the mapped Python type); a same-name model class drawn as `module.Class` is written so here too. |
| `primary_key` | boolean | Part of the primary key. |
| `foreign_key` | boolean | References another table. |
| `nullable` | boolean | Column accepts `NULL`. |
| `foreign_table` | string or null | Referenced `table.column` when `foreign_key` is `true`; `schema.table.column` when the source names the schema (SQLAlchemy `ForeignKey("core.customer.id")`), when SQLAlchemy resolves an unqualified target in its `MetaData(schema=...)`, or, for SQL DDL, when the table erdify resolves the reference to is in a schema (an unresolved reference keeps the schema it names). For dbt, the referenced table's schema and real name (`alias`). |
| `index` | boolean | Column is indexed. |
| `unique` | boolean | Column is unique on its own. Always `false` on a table's only primary-key column, which the key makes unique; `true` on a member of a composite primary key that is unique by itself. |
| `default` | string or null | Default value as source text, if any. Pydantic’s required marker (`= ...`, `Field(...)` or `Field(default=...)`) gives `null`. |

Relationship:

| Key | Type | Description |
|---|---|---|
| `target` | string | Name of the related entity. |
| `type` | string | One of `one`, `many`, `one_to_one`, `many_to_many`. Django `ForeignKey` / `OneToOneField` are foreign-key columns, not relationships, so the parsers no longer emit `one_to_one`; it remains valid for a hand-built `EntityInfo`. |
| `attribute` | string | Attribute name on this entity. |
| `nullable` | boolean | Always present. `true` when a `one` relationship's annotation admits `None` (`user: User \| None`, `Optional[User]`, `Mapped[Optional["User"]]`); `false` otherwise, including every `many` / `many_to_many` relationship. |
| `inverse` | string or null | The other side's attribute, when the source names it (SQLAlchemy / SQLModel `back_populates=`); `null` otherwise. Added in 1.4.0. |

Edge:

| Key | Type | Description |
|---|---|---|
| `from_entity` | string | Name of the entity the edge starts at: the one holding the foreign-key column, a link table's first parent or the link table itself, or the kept side of a relationship. |
| `to_entity` | string | Name of the entity the edge ends at. |
| `from_end` | edge end | How many `from_entity` rows relate to one `to_entity` row. |
| `to_end` | edge end | How many `to_entity` rows relate to one `from_entity` row. |
| `label` | string | The foreign-key column or relationship attribute the edge is labelled with. |
| `kind` | string | `foreign_key` (a foreign-key column), `link_table` (a column of a detected link table: the table stays an entity, with a path of two edges when both parents are present, a single edge when one is missing, or a star for three or more keys) or `relationship` (a declared relationship between entities no foreign-key column or link table connects, a many-to-many one where no link table does; both sides of a bidirectional one are one edge). New values may be added in a minor release. |

Edge end:

| Key | Type | Description |
|---|---|---|
| `optional` | boolean | The minimum is zero (else one). |
| `many` | boolean | The maximum is many (else one). |

In crow's-foot notation, an end is `||` (exactly one), `o|` (zero or one), `o{` (zero or many) or `|{` (one or many).

Enum:

| Key | Type | Description |
|---|---|---|
| `name` | string | Enum class name. |
| `values` | array of string | Enum members, in declaration order. |
| `used_by` | array of string | Names of the entities with a field of this enum, in entity order (as in `edges` endpoints); empty when no field uses it, and the diagrams then don't draw it. The same as `enum_users()`. Added in 1.9.0. |

### Compatibility

- **Adding** a key is non-breaking and does not change `schema_version`.
  Consumers must ignore keys they do not know.
- **Removing or renaming** a key, or changing a value's type or meaning, bumps
  `schema_version` and ships only in a major erdify release.
- A new value of `source` (a framework added in a minor release), of a
  relationship's `type` or of an edge's `kind` is not a new shape either: `schema_version` stays,
  and the published JSON Schema is updated in place with the release that
  adds it. A consumer validating with a copy of the schema should refresh it,
  or accept unknown values.
- Check `schema_version` before reading the document if your tool must fail
  loudly on an incompatible shape.
- These rules cover the document's *shape*. Its *content* follows what the
  parser recognizes: a bug fix may change values or move an item between
  `fields` and `relationships` (e.g. a Django `OneToOneField` became a
  `<name>_id` field in 1.2.0). Such changes are listed under **Output changes**
  in the changelog and do not bump `schema_version`.

## HTML

`--format html` wraps the Mermaid diagram in a self-contained HTML page — open it
in a browser to view the ERD (double-click). It loads Mermaid from a **pinned
CDN** version, so it needs internet access to render. For offline/raster export,
render the `.mmd` with [`@mermaid-js/mermaid-cli`](https://github.com/mermaid-js/mermaid-cli)
or the `.puml` with PlantUML.

## Embedding the diagram in Markdown (`--inject`)

`--inject` writes the diagram into an existing markdown file between marker
comments, so it renders natively on GitHub/GitLab. Add the markers once:

```markdown
## Database

<!-- erdify:start -->
<!-- erdify:end -->
```

Then run:

```bash
erdify ./db --inject README.md
```

erdify replaces only the text between the markers — everything else in the file
is untouched. It uses a single `--format` (default `mermaid`, which renders on
GitHub); the fenced block's language follows the format. `--format html` and
multiple `--format` values are rejected with `--inject`.

Settable via config:

```toml
[tool.erdify]
inject = "README.md"
```

In CI or pre-commit, combine with `--check` to fail when the embedded diagram is
out of date (nothing is written):

```bash
erdify ./db --inject README.md --check
```

If the file is missing or has no `<!-- erdify:start -->` / `<!-- erdify:end -->`
markers, erdify errors and changes nothing.
