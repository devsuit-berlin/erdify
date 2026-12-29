"""SQL DDL frontend for erdify (optional, requires the `sql` extra: sqlglot)."""

import logging
import os
import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from .config import (
    EntityInfo,
    EnumInfo,
    FieldInfo,
    is_structural_link_table,
    normalize_key_uniqueness,
)
from .messages import report, report_log
from .parser import ModelParseError
from .parser.discovery import DEFAULT_EXCLUDE_DIRS, _match_include


def discover_sql_files(
    base: Path,
    include_patterns: list[str],
    exclude_paths: list[str],
    use_default_excludes: bool,
) -> list[Path]:
    """Find .sql files under `base` matching `include_patterns`.

    Mirrors the Python scan: prunes DEFAULT_EXCLUDE_DIRS during the walk and
    skips files matching `exclude_paths` (path relative to base, or any segment).
    """
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(base):
        if use_default_excludes:
            dirnames[:] = [d for d in dirnames if d not in DEFAULT_EXCLUDE_DIRS]
        dpath = Path(dirpath)
        for filename in filenames:
            if not filename.endswith(".sql"):
                continue
            candidate = dpath / filename
            try:
                rel = candidate.relative_to(base).as_posix()
            except ValueError:
                rel = candidate.as_posix()
            if not _match_include(rel, filename, include_patterns):
                continue
            segments = rel.split("/")[:-1]
            if use_default_excludes and any(s in DEFAULT_EXCLUDE_DIRS for s in segments):
                continue
            if any(
                fnmatchcase(rel, p) or any(fnmatchcase(s, p) for s in segments)
                for p in exclude_paths
            ):
                continue
            found.append(candidate)
    return sorted(found)


def _lookup(key: str, keys: dict[str, str]) -> str | None:
    """The declared name ``key`` names: an exact key, else the one case-insensitive match."""
    if key in keys:
        return keys[key]
    matches = [name for k, name in keys.items() if k.lower() == key.lower()]
    return matches[0] if len(matches) == 1 else None


#: A table's identity: (schema key, table key), both as the dialect folds
#: them; the schema key is ``""`` for a table declared without a schema.
TableId = tuple[str, str]


def _split_statements(tokens: list[Any], semicolon: Any) -> list[list[Any]]:
    """Group tokens into statements at each semicolon (empty statements dropped)."""
    statements: list[list[Any]] = [[]]
    for token in tokens:
        if token.token_type == semicolon:
            statements.append([])
        else:
            statements[-1].append(token)
    return [s for s in statements if s]


#: Words that may stand between CREATE and TABLE in a plain table definition.
_TABLE_PREFIXES = {"TEMP", "TEMPORARY", "UNLOGGED", "GLOBAL", "LOCAL"}


def _index(names: list[str], name: str) -> int:
    return names.index(name) if name in names else len(names)


def _matching_paren(names: list[str]) -> int | None:
    """Index of the parenthesis closing the first one opened, if any."""
    depth = 0
    for i, name in enumerate(names):
        if name == "L_PAREN":
            depth += 1
        elif name == "R_PAREN":
            depth -= 1
            if depth == 0:
                return i
    return None


def _plain_hybrid_table(tokens: list[Any], text: str) -> tuple[list[Any], list[str]]:
    """A Snowflake ``CREATE HYBRID TABLE`` as a plain ``CREATE TABLE`` and the
    ``CREATE INDEX`` statements of its inline ``INDEX name (col, ...)`` clauses.

    sqlglot reads ``HYBRID`` only from 30.34 on, and the clauses not at all
    (#355). Any other statement is returned as it is.
    """
    names = [t.token_type.name for t in tokens]
    at = _index(names, "TABLE")
    if names[:1] != ["CREATE"] or at == len(names) or tokens[at - 1].text.upper() != "HYBRID":
        return tokens, []
    tokens = tokens[: at - 1] + tokens[at:]
    names = [t.token_type.name for t in tokens]
    start, end = _index(names, "L_PAREN"), _matching_paren(names)
    if end is None:
        return tokens, []

    def source(part: list[Any]) -> str:
        return text[part[0].start : part[-1].end + 1]

    table = tokens[at:start]  # at: TABLE moved to the place of HYBRID, plus one
    if [t.text.upper() for t in table[:3]] == ["IF", "NOT", "EXISTS"]:
        table = table[3:]
    # The column list's items, each with the comma after it.
    items: list[list[Any]] = [[]]
    depth = 0
    for token, name in zip(tokens[start + 1 : end], names[start + 1 : end], strict=True):
        items[-1].append(token)
        depth += {"L_PAREN": 1, "R_PAREN": -1}.get(name, 0)
        if name == "COMMA" and depth == 0:
            items.append([])
    kept: list[list[Any]] = []
    indexes: list[str] = []
    for item in items:
        kinds = [t.token_type.name for t in item]
        if (
            len(item) > 3
            and item[0].text.upper() == "INDEX"
            and kinds[0] != "IDENTIFIER"  # a column named "INDEX"
            and kinds[2] == "L_PAREN"
            and kinds[3] != "NUMBER"  # a column INDEX of type NUMBER(38, 0)
        ):
            close = _matching_paren(kinds)
            if close is not None:
                columns = source(item[2 : close + 1])
                indexes.append(f"CREATE INDEX {source(item[1:2])} ON {source(table)} {columns}")
                continue
        kept.append(item)
    body = [token for item in kept for token in item]
    if body and body[-1].token_type.name == "COMMA":
        body.pop()  # the last item was an index
    return tokens[: start + 1] + body + tokens[end:], indexes


@contextmanager
def _held_warnings(logger: logging.Logger) -> Iterator[list[logging.LogRecord]]:
    """Hold back what ``logger`` logs in this thread; the caller may replay the records."""
    held: list[logging.LogRecord] = []

    thread = threading.get_ident()

    def hold(record: logging.LogRecord) -> bool:
        if threading.get_ident() != thread:  # filters run in the logging thread
            return True
        held.append(record)
        return False

    logger.addFilter(hold)
    try:
        yield held
    finally:
        logger.removeFilter(hold)


class SqlDependencyError(RuntimeError):
    """Raised when SQL parsing is requested without the optional sqlglot dep."""


class SqlSchemaParser:
    """Parse SQL DDL files into erdify's IR using sqlglot (lazy-imported).

    Public API: the constructor and :meth:`parse`. Every other attribute and
    method is internal and may change in any release.

    Args:
        files: The ``.sql`` files to parse, in order. Use
            :func:`erdify.parse_models_directory` to discover them from a directory.
        dialect: sqlglot dialect name (e.g. ``"postgres"``). ``None`` uses
            sqlglot's dialect-agnostic mode.
        exclude_patterns: Case-sensitive globs; a table is dropped if one
            matches its name (``schema.table`` for same-name tables in several
            schemas) or its table name.
        strict: Raise :class:`~erdify.ModelParseError` if any file fails to
            parse, instead of reporting it on stderr and skipping it.
    """

    def __init__(
        self,
        files: list[Path],
        *,
        dialect: str | None = None,
        exclude_patterns: list[str] | None = None,
        strict: bool = False,
    ):
        self.files = files
        self.strict = strict
        #: (file, message) for every file that failed to parse in the last run.
        self._parse_errors: list[tuple[Path, str]] = []
        self.dialect = dialect
        self.exclude_patterns = exclude_patterns or []
        self._entities: dict[str, EntityInfo] = {}
        self._enums: dict[str, EnumInfo] = {}
        #: Every table by its identity: same-name tables in different schemas
        #: are different tables (#353).
        self._tables: dict[TableId, EntityInfo] = {}
        #: Table key -> the tables of that name; the same by lower-case key.
        self._by_table: dict[str, list[TableId]] = {}
        self._by_lower: dict[str, list[TableId]] = {}
        #: id() of each current table's entity -> its identity.
        self._id_of: dict[int, TableId] = {}
        #: id() of each CREATE TABLE statement -> the entity it made.
        self._made_by: dict[int, EntityInfo] = {}
        #: id() of each definition's entity, replaced ones included -> its
        #: primary-key columns, in key order.
        self._primary_keys: dict[int, list[str]] = {}
        #: The same -> its column name keys (identifiers as the dialect folds
        #: them) -> declared names.
        self._column_keys: dict[int, dict[str, str]] = {}
        #: Enum type name keys -> declared names.
        self._enum_keys: dict[str, str] = {}
        #: Columns of a user-defined type: (field, schema prefix, type name key),
        #: matched to the enums in _finalize().
        self._typed_fields: list[tuple[FieldInfo, str, str]] = []
        #: CREATE TABLE ... CLONE / LIKE whose source table isn't known yet.
        self._pending: list[tuple[Any, EntityInfo]] = []
        #: id() of each statement -> the tables it copies, each with whether
        #: their (primary / unique keys, foreign keys) are copied too.
        self._copied_from: dict[int, list[tuple[EntityInfo, bool, bool]]] = {}
        #: Tables without any column to draw; dropped once all are read.
        self._skipped: list[EntityInfo] = []
        #: Warnings about a table's columns, printed unless it is excluded.
        self._notes: list[tuple[EntityInfo, str]] = []
        self._dialect: Any = None

    def parse(self) -> tuple[dict[str, EntityInfo], dict[str, EnumInfo]]:
        """Parse ``CREATE TABLE``, ``CREATE TYPE ... AS ENUM``, ``CREATE INDEX``
        and ``ALTER TABLE ... FOREIGN KEY`` statements from all files.

        Each statement is parsed on its own: one that fails to parse is
        reported on stderr and skipped (the rest of its file is still read),
        unless ``strict`` is set. A file that can't be read or tokenized is
        skipped as a whole.

        Returns:
            Tuple of (entities, enums), both keyed by name: a table's name,
            or ``schema.table`` when tables of that name exist in several
            schemas (#353); a type's name.

        Raises:
            SqlDependencyError: ``sqlglot`` (``erdify[sql]``) is not installed.
            ModelParseError: ``strict`` is set and at least one file or
                statement failed to parse. Every failure is still reported on
                stderr first.
        """
        try:
            import sqlglot
            from sqlglot import exp
        except ImportError as e:
            raise SqlDependencyError(
                "SQL support requires sqlglot. Install it with: pip install erdify[sql]"
            ) from e

        statements: list[object] = []
        defined: set[TableId] = set()
        self._parse_errors = []
        self._entities, self._tables, self._id_of, self._made_by = {}, {}, {}, {}
        self._by_table, self._by_lower = {}, {}
        self._enums, self._enum_keys, self._typed_fields = {}, {}, []
        self._primary_keys, self._column_keys = {}, {}
        self._pending, self._copied_from, self._skipped, self._notes = [], {}, [], []
        for f in self.files:
            try:
                # Read inside the try: an unreadable or non-UTF-8 file is a parse
                # failure for this file only, like a syntax error.
                text = f.read_text(encoding="utf-8")
                dialect = self._dialect = sqlglot.Dialect.get_or_raise(self.dialect)
                tokens = dialect.tokenize(text)
            except Exception as err:
                self._report(f, err)
                continue
            for chunk in _split_statements(tokens, sqlglot.TokenType.SEMICOLON):
                try:
                    chunk, indexes = _plain_hybrid_table(chunk, text)
                    parsed = self._parse_statement(chunk, text, dialect, exp)
                    if len(parsed) == 1 and isinstance(parsed[0], exp.Create):
                        create = parsed[0]
                        if (create.args.get("kind") or "").upper() == "TABLE":
                            tid = self._table_id(self._table_node(create, exp))
                            # Skip both passes and any inline indexes of a hybrid table.
                            if create.args.get("exists") and tid in defined:
                                continue
                            defined.add(tid)
                    statements.extend(parsed)
                    for index in indexes:
                        statements.extend(dialect.parse(index))
                except Exception as err:
                    self._report(f, err)

        if self.strict and self._parse_errors:
            raise ModelParseError(self._parse_errors)

        for stmt in statements:
            if isinstance(stmt, exp.Create) and (stmt.args.get("kind") or "").upper() == "TABLE":
                self._add_table(stmt, exp)
            elif isinstance(stmt, exp.Create) and (stmt.args.get("kind") or "").upper() == "TYPE":
                self._add_enum(stmt, exp)
        self._resolve_pending(exp)

        # Second pass: resolve foreign keys (handles forward references + ALTER TABLE)
        # and mark indexed columns.
        seen: set[int] = set()
        late: list[Any] = []  # copies of a table defined further down
        for stmt in statements:
            if isinstance(stmt, exp.Create) and (stmt.args.get("kind") or "").upper() == "TABLE":
                self._table_foreign_keys(stmt, exp)
                if all(id(source) in seen for source, _, _ in self._copied_from.get(id(stmt), [])):
                    self._copy_constraints(stmt)
                    seen.add(id(self._made_by[id(stmt)]))
                else:
                    late.append(stmt)
            elif isinstance(stmt, exp.Alter):
                self._alter_foreign_keys(stmt, exp)
            elif isinstance(stmt, exp.Create) and (stmt.args.get("kind") or "").upper() == "INDEX":
                self._mark_index(stmt, exp)
        # In the order the copies were resolved: a source before its copy.
        order = {key: i for i, key in enumerate(self._copied_from)}
        for stmt in sorted(late, key=lambda s: order[id(s)]):
            self._copy_constraints(stmt)

        self._finalize()
        return self._entities, self._enums

    def _report(self, file: Path, err: Exception) -> None:
        report(f"Error parsing {file}: {err}")
        self._parse_errors.append((file, str(err)))

    @staticmethod
    def _parse_statement(tokens: list[Any], text: str, dialect: Any, exp: Any) -> list[object]:
        """Parse one statement's tokens.

        sqlglot parses a ``CREATE TABLE`` it doesn't fully support (e.g. SQLite's
        ``WITHOUT ROWID``) as an opaque ``Command``. The table is then parsed
        again from its head up to the closing parenthesis of the column list,
        so trailing table options it doesn't know are ignored.

        Raises:
            ValueError: the statement is a ``CREATE TABLE`` that can't be read.
        """
        # sqlglot warns when it falls back to a Command; the warning is replayed
        # unless the table is read after all.
        logger = logging.getLogger("sqlglot")
        with _held_warnings(logger) as held:
            parsed = [s for s in dialect.parser().parse(tokens, text) if s is not None]
            head = SqlSchemaParser._table_head(parsed, tokens, text, dialect, exp)
        if head is not None:
            return head
        for record in held:
            report_log(logger, record)
        if not (len(parsed) == 1 and isinstance(parsed[0], exp.Command)):
            return parsed
        if SqlSchemaParser._is_plain_create_table(tokens):
            raise ValueError(f"Unsupported CREATE TABLE syntax. Line {tokens[0].line}.")
        return parsed

    @staticmethod
    def _is_plain_create_table(tokens: list[Any]) -> bool:
        """``CREATE [TEMP | TEMPORARY | UNLOGGED | GLOBAL | LOCAL] TABLE ... (``."""
        names = [t.token_type.name for t in tokens]
        head_words = [t.text.upper() for t in tokens[: _index(names, "TABLE")]]
        return (
            names[:1] == ["CREATE"]
            and "TABLE" in names[: _index(names, "L_PAREN")]
            and set(head_words[1:]) <= _TABLE_PREFIXES
        )

    @staticmethod
    def _table_head(
        parsed: list[Any], tokens: list[Any], text: str, dialect: Any, exp: Any
    ) -> list[object] | None:
        """A plain ``CREATE TABLE`` that fell back to a Command, parsed again from
        its head up to the closing parenthesis of its column list, or ``None``."""
        if not (len(parsed) == 1 and isinstance(parsed[0], exp.Command)):
            return None
        if not SqlSchemaParser._is_plain_create_table(tokens):
            return None
        end = _matching_paren([t.token_type.name for t in tokens])
        if end is None:
            return None
        try:
            head = dialect.parser().parse(tokens[: end + 1], text)
        except Exception:
            return None
        if (
            len(head) == 1
            and isinstance(head[0], exp.Create)
            and (head[0].args.get("kind") or "").upper() == "TABLE"
            # Cut off inside a query, the SELECT list would lose columns.
            and head[0].args.get("expression") is None
        ):
            return list(head)
        return None

    def _add_table(self, create: Any, exp: Any) -> None:
        """Register a ``CREATE TABLE`` as an entity with its columns (no FKs yet).

        A copy (``CLONE`` / ``LIKE``) of a table that isn't defined yet is
        registered without columns; :meth:`_resolve_pending` adds them.
        """
        table = self._table_node(create, exp)
        entity = EntityInfo(
            name=table.name, table_name=table.name, source="sql", schema=table.db or None
        )
        # Looked up before the table is registered: `CREATE OR REPLACE TABLE t
        # CLONE t` copies the definition it replaces.
        sources = self._copy_sources(create, exp)
        if None in sources:
            self._pending.append((create, entity))
        else:
            self._read_columns(create, entity, sources, exp)
        # A second definition of the same table (CREATE OR REPLACE) replaces it.
        tid = self._table_id(table)
        replaced = self._tables.get(tid)
        if replaced is None:
            self._by_table.setdefault(tid[1], []).append(tid)
            self._by_lower.setdefault(tid[1].lower(), []).append(tid)
        else:
            del self._id_of[id(replaced)]
        self._tables[tid] = entity
        self._id_of[id(entity)] = tid
        self._made_by[id(create)] = entity

    @staticmethod
    def _table_node(create: Any, exp: Any) -> Any:
        """The Table node of a ``CREATE TABLE``, which has a Schema around it only
        when the statement has a column list."""
        return create.this.this if isinstance(create.this, exp.Schema) else create.this

    @staticmethod
    def _copy_clauses(create: Any, exp: Any) -> list[Any]:
        """The ``CLONE t`` / ``LIKE t`` clauses of a ``CREATE TABLE``."""
        clone = create.args.get("clone")
        properties = create.args.get("properties")
        clauses = [clone] if clone is not None else []
        for node in (properties, create.this):
            clauses += [
                e for e in getattr(node, "expressions", []) if isinstance(e, exp.LikeProperty)
            ]
        return clauses

    def _copy_sources(self, create: Any, exp: Any) -> list[EntityInfo | None]:
        """The table each copy clause names; ``None`` for one without known columns (yet)."""
        pending = {id(entity) for _, entity in self._pending}
        found = [self._entity(clause.this) for clause in self._copy_clauses(create, exp)]
        return [None if e is None or id(e) in pending else e for e in found]

    def _resolve_pending(self, exp: Any) -> None:
        """Add the columns of copies whose source is defined after them.

        Then drop the tables left without any column, with a warning.
        """
        while self._pending:
            ready = next(
                (p for p in self._pending if None not in self._copy_sources(p[0], exp)), None
            )
            # None is complete: take one whose missing source isn't pending
            # itself, so that the copies of it see the columns it does have.
            create, entity = ready or next(
                (p for p in self._pending if not self._awaits_pending(p[0], exp)), self._pending[0]
            )
            sources = self._copy_sources(create, exp)
            self._pending.remove((create, entity))
            self._read_columns(create, entity, sources, exp)
        # A replaced definition is neither drawn nor warned about.
        self._notes = [n for n in self._notes if id(n[0]) in self._id_of]
        for entity in self._skipped:
            tid = self._id_of.pop(id(entity), None)
            if tid is not None:
                del self._tables[tid]
                self._by_table[tid[1]].remove(tid)
                self._by_lower[tid[1].lower()].remove(tid)

    def _awaits_pending(self, create: Any, exp: Any) -> bool:
        """Whether a statement copies a table whose columns aren't known yet."""
        pending = {id(entity) for _, entity in self._pending}
        sources = [self._entity(clause.this) for clause in self._copy_clauses(create, exp)]
        return any(id(source) in pending for source in sources)

    def _read_columns(
        self, create: Any, entity: EntityInfo, sources: list[EntityInfo | None], exp: Any
    ) -> None:
        """Add the statement's columns to ``entity``.

        They come from the column list, else from the ``SELECT`` list of a
        ``CREATE TABLE ... AS`` (#354), and from the tables a ``CLONE`` /
        ``LIKE`` clause copies. A name without a definition has no type.
        Foreign keys follow in the second pass.
        """
        node = create.this
        query = create.args.get("expression")
        clauses = self._copy_clauses(create, exp)
        # (name key, name, column definition or None, copied field or None)
        found: list[tuple[str, str, Any, FieldInfo | None]] = []
        copied_key: list[str] = []
        missing: list[str] = []  # copied tables without known columns

        def copy(clause: Any) -> None:
            source = next(s for c, s in zip(clauses, sources, strict=True) if c is clause)
            if source is None:
                missing.append(clause.this.sql())
                return
            with_keys, with_foreign_keys, with_defaults = self._copies(clause, exp)
            self._copied_from.setdefault(id(create), []).append(
                (source, with_keys, with_foreign_keys)
            )
            if not source.fields:
                missing.append(clause.this.sql())
            keys = {name: key for key, name in self._column_keys[id(source)].items()}
            for f in source.fields:
                new = replace(
                    f,
                    is_primary_key=f.is_primary_key and with_keys,
                    is_unique=f.is_unique and with_keys,
                    default_value=f.default_value if with_defaults else None,
                )
                found.append((keys.get(f.name, f.name), f.name, None, new))
                self._typed_fields += [
                    (new, prefix, key) for field, prefix, key in self._typed_fields if field is f
                ]
            if with_keys:
                copied_key.extend(self._primary_keys[id(source)])

        for clause in clauses:
            if clause.parent is not node:
                copy(clause)
        if isinstance(node, exp.Schema):
            for part in node.expressions:
                if isinstance(part, exp.Identifier):
                    found.append((self._key(part), part.name, None, None))
                elif isinstance(part, exp.LikeProperty):
                    copy(part)
                else:
                    found += [
                        (self._key(c.this), c.name, c, None) for c in part.find_all(exp.ColumnDef)
                    ]
        if not found and query is not None:
            found = [(key, name, None, None) for key, name in self._selected(entity, query, exp)]
        elif query is not None and type(self._dialect).__name__ == "MySQL":
            # MySQL adds the selected columns the list doesn't define.
            listed = {key.lower() for key, _, _, _ in found}
            found += [
                (key, name, None, None)
                for key, name in self._selected(entity, query, exp)
                if key.lower() not in listed
            ]
        elif not found and (clauses or not isinstance(node, exp.Schema)):
            reason = (
                f"no known columns in {', '.join(missing)}" if missing else "it lists no columns"
            )
            self._notes.append((entity, f"is skipped: {reason}"))
            self._skipped.append(entity)
        elif missing:
            self._notes.append((entity, f"lacks the columns of {', '.join(missing)} (not known)"))

        columns = {key: name for key, name, _, _ in found}
        # Constraint columns name declared columns as the dialect folds names.
        pk_order = [
            name
            for name in (
                _lookup(self._key(i), columns) for i in self._table_level_pk_columns(node, exp)
            )
            if name is not None
        ]
        pk_cols = set(pk_order)
        unique_cols = {
            _lookup(self._key(i), columns) for i in self._table_level_unique_columns(node, exp)
        }
        for _, name, coldef, copied in found:
            if coldef is not None:
                entity.fields.append(self._column(coldef, exp, pk_cols, unique_cols))
                continue
            field = copied or FieldInfo(name=name, type_str="", is_nullable=True)
            if name in pk_cols:
                field.is_primary_key, field.is_nullable = True, False
            if name in unique_cols:
                field.is_unique = True
            entity.fields.append(field)
        self._column_keys[id(entity)] = columns
        self._primary_keys[id(entity)] = (
            pk_order or copied_key or [f.name for f in entity.fields if f.is_primary_key]
        )

    def _copies(self, clause: Any, exp: Any) -> tuple[bool, bool, bool]:
        """Whether a copy clause takes over (primary / unique keys, foreign keys, defaults).

        A clone has every constraint of its source, and so has Snowflake's
        ``LIKE``. ``LIKE`` elsewhere never copies foreign keys, and in
        PostgreSQL it copies keys only with ``INCLUDING INDEXES`` / ``ALL`` and
        defaults only with ``INCLUDING DEFAULTS`` / ``ALL``.
        """
        dialect = type(self._dialect).__name__.lower()
        if isinstance(clause, exp.Clone) or dialect == "snowflake":
            return True, True, True
        if dialect not in ("postgres", "redshift"):
            return True, False, True
        options = {
            str(o.args["value"].name).upper(): str(o.this).upper() == "INCLUDING"
            for o in clause.expressions
        }
        everything = options.get("ALL", False)
        return options.get("INDEXES", everything), False, options.get("DEFAULTS", everything)

    def _selected(self, entity: EntityInfo, query: Any, exp: Any) -> list[tuple[str, str]]:
        """The (key, name) of each named column a query returns.

        Only a plain column or an alias names one; ``*`` and other expressions
        are left out, with a warning.
        """
        names: dict[str, str] = {}
        unnamed: list[str] = []
        for item in getattr(query, "selects", []):
            ident = item.args.get("alias") if isinstance(item, exp.Alias) else item.this
            if isinstance(item, (exp.Alias, exp.Column)) and isinstance(ident, exp.Identifier):
                names.setdefault(self._key(ident), ident.name)
            else:
                unnamed.append(item.sql())
        if unnamed or not names:
            what = ", ".join(unnamed) or "its query"
            self._notes.append((entity, f"lacks the columns without a readable name: {what}"))
        return list(names.items())

    def _add_enum(self, create: "object", exp: "object") -> None:
        """Register a ``CREATE TYPE ... AS ENUM`` with its string literal values."""
        # stmt.this is an exp.Table node whose .name is the type name
        name_node = create.this  # type: ignore[attr-defined]
        name = name_node.name if name_node is not None else None
        values: list[str] = []
        expr = create.args.get("expression")  # type: ignore[attr-defined]
        if expr is not None:
            for lit in expr.expressions:
                if isinstance(lit, exp.Literal) and lit.is_string:  # type: ignore[attr-defined]
                    values.append(lit.this)
        if name and values:
            self._enums[name] = EnumInfo(name=name, values=values)
            self._enum_keys[self._key(name_node)] = name

    def _column(
        self,
        coldef: "object",
        exp: "object",
        pk_cols: set[str],
        unique_cols: set[str | None],
    ) -> FieldInfo:
        """Build a FieldInfo from a column definition (PK, nullability, default,
        uniqueness); foreign keys are resolved in the second pass."""
        name = coldef.name  # type: ignore[attr-defined]
        kind = coldef.args.get("kind")  # type: ignore[attr-defined]
        type_str = kind.sql().lower() if kind is not None else ""
        type_ref = self._user_defined_type(kind, exp)
        if type_ref is not None:
            prefix, ident = type_ref
            # Unquoted like the CREATE TYPE name: a quoted name keeps its case (#328).
            type_str = prefix + (ident.name if ident.quoted else ident.name.lower())
        constraints = coldef.constraints  # type: ignore[attr-defined]  # list[exp.ColumnConstraint]
        is_pk = name in pk_cols or self._has_constraint(
            constraints,
            exp.PrimaryKeyColumnConstraint,  # type: ignore[attr-defined]
        )
        # sqlglot reads an explicit NULL as NotNullColumnConstraint(allow_null=True).
        not_null = any(
            isinstance(c.kind, exp.NotNullColumnConstraint)  # type: ignore[attr-defined]
            and not c.kind.args.get("allow_null")
            for c in constraints
        )
        default = self._default_value(constraints, exp)
        # Kept as declared: a member of a composite primary key is unique on
        # its own only through UNIQUE; _finalize() clears it on a sole PK (#331).
        is_unique = name in unique_cols or self._has_constraint(
            constraints,
            exp.UniqueColumnConstraint,  # type: ignore[attr-defined]
        )
        field = FieldInfo(
            name=name,
            type_str=type_str,
            is_primary_key=is_pk,
            # A PRIMARY KEY column is implicitly NOT NULL (#217).
            is_nullable=not not_null and not is_pk,
            default_value=default,
            is_unique=is_unique,
        )
        if type_ref is not None:
            self._typed_fields.append((field, type_ref[0], self._key(type_ref[1])))
        return field

    @staticmethod
    def _user_defined_type(kind: Any, exp: Any) -> tuple[str, Any] | None:
        """A user-defined column type (e.g. an enum) as (schema prefix, name
        identifier), or ``None`` for a built-in type.

        Only a dialect that reads quoted type names (PostgreSQL) has the
        identifier; the generic dialect keeps the name as plain text.
        """
        if not isinstance(kind, exp.DataType) or kind.this != exp.DataType.Type.USERDEFINED:
            return None
        ref = kind.args.get("kind")
        if isinstance(ref, exp.Identifier):
            return "", ref
        if isinstance(ref, exp.Dot) and isinstance(ref.expression, exp.Identifier):
            # Each schema part follows the type name's rule: quoted keeps its case.
            schema = ".".join(
                part.name if part.quoted else part.name.lower()
                for part in ref.this.find_all(exp.Identifier, bfs=False)
            )
            return schema + ".", ref.expression
        return None

    @staticmethod
    def _has_constraint(constraints: list[object], kind: "type") -> bool:
        """Return True if any column constraint is of the given sqlglot type."""
        return any(isinstance(c.kind, kind) for c in constraints)  # type: ignore[attr-defined]

    @staticmethod
    def _default_value(constraints: list[object], exp: "object") -> str | None:
        """Return the ``DEFAULT`` expression as SQL text, or None."""
        for c in constraints:
            if isinstance(c.kind, exp.DefaultColumnConstraint):  # type: ignore[attr-defined]
                return str(c.kind.this.sql())  # type: ignore[attr-defined]
        return None

    @staticmethod
    def _table_level_pk_columns(schema: "object", exp: "object") -> list[Any]:
        """Return the column identifiers of a table-level ``PRIMARY KEY (...)``, in key order."""
        cols: list[Any] = []
        for pk in schema.find_all(exp.PrimaryKey):  # type: ignore[attr-defined]
            for part in pk.expressions:
                # An Identifier, or a part wrapping one (a Column, an Ordered).
                node = part.find(exp.Identifier)  # type: ignore[attr-defined]
                if node is not None:
                    cols.append(node)
        return cols

    @staticmethod
    def _table_level_unique_columns(schema: "object", exp: "object") -> list[Any]:
        """Return the identifiers of columns covered by a single-column table-level UNIQUE.

        sqlglot represents a table-level ``UNIQUE(col)`` as an
        ``exp.UniqueColumnConstraint`` wrapping a nested ``exp.Schema`` whose
        ``.expressions`` are the column Identifiers. This covers both the
        anonymous form (``UNIQUE (col)``, parent is the table's Schema) and the
        named form (``CONSTRAINT name UNIQUE (col)``, parent is exp.Constraint):
        the constraint's own NAME identifier lives on the parent Constraint
        node, not inside the nested Schema, so it is never mistaken for a
        column. Only single-column constraints are returned — composite
        ``UNIQUE(a, b)`` (anonymous or named) is ignored.
        """
        cols: list[Any] = []
        for uc in schema.find_all(exp.UniqueColumnConstraint):  # type: ignore[attr-defined]
            inner = uc.this
            idents = [
                i
                for i in getattr(inner, "expressions", [])
                if isinstance(i, exp.Identifier)  # type: ignore[attr-defined]
            ]
            if len(idents) == 1:
                cols.append(idents[0])
        return cols

    def _key(self, node: Any) -> str:
        """The name of an identifier (or a Table / Column node) as the dialect folds it.

        Unquoted identifiers are case-insensitive (PostgreSQL folds them to lower
        case); quoted ones keep their case where the dialect does, so
        ``"Account"`` and ``account`` stay two tables in PostgreSQL.
        """
        ident = node if type(node).__name__ == "Identifier" else node.this
        if not hasattr(ident, "copy"):
            return str(ident)
        return str(self._dialect.normalize_identifier(ident.copy()).name)

    def _table_id(self, node: Any) -> TableId:
        """The identity of the table a Table node names (its catalog part is dropped)."""
        db = node.args.get("db")
        return (self._key(db) if db is not None else "", self._key(node))

    def _entity(self, node: Any, near: EntityInfo | None = None) -> EntityInfo | None:
        """The table a Table node names, as the dialect resolves names (#353).

        The table name, and the schema when the node has one, match exactly
        as folded, else case-insensitively. With a schema, the table of that
        name in that schema is meant; when that schema has none, a table of
        that name declared without a schema, never one in another schema.
        Without a schema, the one table of that name is meant; of several,
        the one in the schema of ``near`` (the table the reference is made
        from), else the one declared without a schema. Anything else is
        ambiguous and finds nothing.
        """
        schema_key, table_key = self._table_id(node)
        if schema_key:
            same_name = self._by_lower.get(table_key.lower(), [])
            in_schema = [t for t in same_name if t[0] == schema_key] or [
                t for t in same_name if t[0] and t[0].lower() == schema_key.lower()
            ]
            for pool in (in_schema, [t for t in same_name if not t[0]]):
                found = [t for t in pool if t[1] == table_key] or pool
                if pool:
                    return self._tables[found[0]] if len(found) == 1 else None
            return None
        candidates = self._by_table.get(table_key) or self._by_lower.get(table_key.lower(), [])
        if len(candidates) == 1:
            return self._tables[candidates[0]]
        near_id = self._id_of.get(id(near)) if near is not None else None
        for schema in ((near_id[0],) if near_id else ()) + ("",):
            preferred = [t for t in candidates if t[0] == schema]
            if len(preferred) == 1:
                return self._tables[preferred[0]]
        return None

    def _set_fks(
        self, entity: EntityInfo, columns: list[Any], ref: "object", exp: "object"
    ) -> None:
        """Mark ``columns`` (identifiers) of ``entity`` as a foreign key per ``REFERENCES``.

        Composite keys pair local and referenced columns in order. No referenced
        columns (a bare ``REFERENCES t``) pairs them with ``t``'s primary key,
        or with ``id`` when ``t`` is unknown. Names are resolved the way the
        dialect resolves them (:meth:`_entity`); a target that matches no table
        is kept as written. The target is recorded as ``schema.table.column``
        when its table is in a schema, else ``table.column`` (#353).
        """
        table_node = ref.find(exp.Table)  # type: ignore[attr-defined]
        if table_node is None or not table_node.name:
            return  # unresolved target: never record a bogus ".id"
        target = self._entity(table_node, near=entity)
        schema_node = ref.this  # type: ignore[attr-defined]
        ref_idents = list(getattr(schema_node, "expressions", None) or [])
        if target is not None:
            target_columns = self._column_keys[id(target)]
            ref_cols = [_lookup(self._key(i), target_columns) or i.name for i in ref_idents]
            ref_cols = ref_cols or self._primary_keys[id(target)]
            ref_table = f"{target.schema}.{target.table_name}" if target.schema else target.name
        else:
            ref_cols = [i.name for i in ref_idents]
            ref_table = ".".join(p for p in (table_node.db, table_node.name) if p)
        local = self._column_keys[id(entity)]
        for i, ident in enumerate(columns):
            rc = ref_cols[i] if i < len(ref_cols) else (ref_cols[0] if ref_cols else "id")
            name = _lookup(self._key(ident), local)
            for f in entity.fields:
                # A column in two foreign keys keeps the first declared one.
                if f.name == name and not f.is_foreign_key:
                    f.is_foreign_key = True
                    f.foreign_table = f"{ref_table}.{rc}"

    def _table_foreign_keys(self, create: "object", exp: "object") -> None:
        """Apply inline ``REFERENCES`` and table-level ``FOREIGN KEY`` clauses.

        A table defined again (``CREATE OR REPLACE``, or the same name in
        another case) takes the foreign keys of its later definition; those of
        the replaced one only reach the tables that copied it.
        """
        schema = create.this  # type: ignore[attr-defined]
        entity = self._made_by[id(create)]
        # Inline REFERENCES on a column definition: exactly one local column.
        for coldef in schema.find_all(exp.ColumnDef):  # type: ignore[attr-defined]
            for c in coldef.constraints:
                ref = c.kind if hasattr(c, "kind") else None
                if isinstance(ref, exp.Reference):  # type: ignore[attr-defined]
                    self._set_fks(entity, [coldef.this], ref, exp)
        self._foreign_key_clauses(entity, schema, exp)

    def _copy_constraints(self, create: Any) -> None:
        """Give a copy the foreign keys and indexes its sources have by now."""
        entity = self._made_by[id(create)]
        for source, with_keys, with_foreign_keys in self._copied_from.get(id(create), []):
            by_name = {f.name: f for f in source.fields}
            for f in entity.fields:
                original = by_name.get(f.name)
                if original is None:
                    continue
                if with_keys:
                    f.index = f.index or original.index
                    f.is_unique = f.is_unique or original.is_unique
                if with_foreign_keys and original.is_foreign_key and not f.is_foreign_key:
                    f.is_foreign_key, f.foreign_table = True, original.foreign_table

    def _alter_foreign_keys(self, alter: "object", exp: "object") -> None:
        """Apply ``ALTER TABLE ... ADD FOREIGN KEY`` clauses."""
        if alter.this is None:  # type: ignore[attr-defined]
            return
        entity = self._entity(alter.this)  # type: ignore[attr-defined]
        if entity is not None:
            self._foreign_key_clauses(entity, alter, exp)

    def _foreign_key_clauses(self, entity: EntityInfo, node: "object", exp: "object") -> None:
        """Apply every ``FOREIGN KEY (...) REFERENCES t(...)`` below ``node``."""
        for fk in node.find_all(exp.ForeignKey):  # type: ignore[attr-defined]
            cols = [
                e
                for e in fk.expressions
                if isinstance(e, exp.Identifier)  # type: ignore[attr-defined]
            ]
            ref = fk.args.get("reference")
            if ref is not None:
                self._set_fks(entity, cols, ref, exp)

    def _mark_index(self, create: "object", exp: "object") -> None:
        """Mark the columns of a ``CREATE [UNIQUE] INDEX``.

        Each plain column of the index gets ``FieldInfo.index``; an expression
        (``lower(col)``) is not a column. A unique index on one plain column,
        without a ``WHERE`` clause, makes that column unique like a ``UNIQUE``
        constraint (cleared again on a sole primary key, see :meth:`_finalize`).
        """
        index = create.this  # type: ignore[attr-defined]  # exp.Index
        table_node = index.find(exp.Table)  # type: ignore[attr-defined]
        if table_node is None:
            return
        entity = self._entity(table_node)
        if entity is None:
            return
        params = index.args.get("params")
        parts = [
            self._index_part(p, exp)
            for p in (params.args.get("columns") or [] if params is not None else [])
        ]
        columns = self._column_keys[id(entity)]
        indexed = {
            _lookup(self._key(p), columns)
            for p in parts
            if isinstance(p, exp.Column)  # type: ignore[attr-defined]
        }
        unique = (
            bool(create.args.get("unique"))  # type: ignore[attr-defined]
            and len(parts) == 1
            and len(indexed) == 1
            and params.args.get("where") is None
        )
        for f in entity.fields:
            if f.name in indexed:
                f.index = True
                if unique:
                    f.is_unique = True

    @staticmethod
    def _index_part(part: Any, exp: "object") -> Any:
        """An index part without its ordering, collation or operator class."""
        while isinstance(part, (exp.Ordered, exp.Collate, exp.Opclass)):  # type: ignore[attr-defined]
            part = part.this
        return part

    def _finalize(self) -> None:
        """Name enum-typed columns' types as their enum, detect link tables,
        name the tables (:meth:`_name_tables`), then apply ``exclude_patterns``."""
        # Type names fold like table names: `mood` is the enum `Mood` (#328).
        for field, prefix, key in self._typed_fields:
            enum_name = self._enum_keys.get(key)
            if enum_name is not None:
                field.type_str = prefix + enum_name
        for entity in self._tables.values():
            normalize_key_uniqueness(entity.fields)
            entity.is_link_table = is_structural_link_table(entity.fields)
        self._name_tables()
        self._apply_excludes()

    def _name_tables(self) -> None:
        """Name each table, and key the entities by name.

        A table is named as declared, without its schema. Tables of the same
        name in different schemas are each named ``schema.table`` instead, so
        they stay apart (#353); one of them declared without a schema keeps
        the bare name. So do tables in different schemas whose names only
        collide as written (PostgreSQL ``core."Customer"`` and
        ``mart.Customer``). Two tables that still share a name (``"Customer"``
        and ``Customer`` in one schema) can't be told apart: the later one is
        drawn, with a warning on stderr.
        """
        # By table key: CORE.customer and MART.CUSTOMER are one name in Snowflake.
        counts = Counter(tid[1] for tid in self._tables)
        for tid, entity in self._tables.items():
            if counts[tid[1]] > 1 and entity.schema:
                entity.name = f"{entity.schema}.{entity.table_name}"
        names = Counter(e.name for e in self._tables.values())
        for entity in self._tables.values():
            if names[entity.name] > 1 and entity.schema:
                entity.name = f"{entity.schema}.{entity.table_name}"
        names = Counter(e.name for e in self._tables.values())
        for name in sorted(n for n, count in names.items() if count > 1):
            report(
                f"Warning: {names[name]} SQL tables are named {name!r} (they differ only in "
                "quoting); only the last one is drawn."
            )
        self._entities = {e.name: e for e in self._tables.values()}

    def _apply_excludes(self) -> None:
        """Drop excluded tables and relationships pointing at them; print the
        warnings about the columns of the others."""

        def excluded(e: EntityInfo) -> bool:
            return any(
                fnmatchcase(e.name, p) or fnmatchcase(e.table_name, p)
                for p in self.exclude_patterns
            )

        for entity, note in self._notes:
            if not excluded(entity):
                report(f"Warning: table {entity.name!r} {note}")
        if not self.exclude_patterns:
            return
        names = {n for n, e in self._entities.items() if excluded(e)}
        self._entities = {n: e for n, e in self._entities.items() if n not in names}
        for e in self._entities.values():
            e.relationships = [r for r in e.relationships if r[0] not in names]
