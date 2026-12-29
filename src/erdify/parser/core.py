"""The parser entry points: :class:`ASTDatabaseParser` and :func:`parse_models_directory`."""

import ast
import copy
from collections import Counter
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Tuple

from ..config import EntityInfo, EnumInfo, is_structural_link_table, normalize_key_uniqueness
from ..edges import warn_ambiguous_foreign_keys
from ..messages import report
from .aliases import AliasResolver
from .common import is_enum_class, is_module_file, module_name, original_class_name
from .dialects import DIALECTS, ParseContext
from .discovery import discover_model_files
from .namespaces import display_text, namespace_models
from .inheritance import ClassIndex


class ModelParseError(Exception):
    """Raised in strict mode when one or more input files could not be parsed.

    Attributes:
        errors: ``(file, message)`` for every failure, in scan order: one per
            file, or one per statement of a ``.sql`` file.
    """

    def __init__(self, errors: List[Tuple[Path, str]]):
        self.errors = errors
        paths = list(dict.fromkeys(str(path) for path, _ in errors))
        super().__init__(
            f"{len(paths)} file(s) could not be parsed (strict mode): {', '.join(paths)}"
        )


class ASTDatabaseParser:
    """Parses database models using AST to extract schema information.

    Handles Python model files only; use :func:`parse_models_directory` for
    SQL DDL or mixed input.

    Public API: the constructor and :meth:`parse_all_models`. Every other
    attribute and method is internal and may change in any release.

    Args:
        database_path: Directory to scan for model files.
        exclude_patterns: Case-sensitive globs; an entity is dropped if one
            matches its name (``module.Class`` for same-name classes, #367),
            its class name or its table name.
        infer_keys: For keyless sources (Pydantic/dataclass), infer a primary
            key from ``id`` and a foreign key from ``<x>_id``.
        sources: Restrict which model kinds become entities (subset of
            ``MODEL_SOURCES``). ``None`` includes all kinds.
        django_raw_types: Show Django field names (``CharField``) instead of
            mapped Python types (``str``).
        exclude_paths: Case-sensitive globs matched against each file path
            (relative to ``database_path``) or any path segment.
        use_default_excludes: Skip ``DEFAULT_EXCLUDE_DIRS`` (venv,
            site-packages, caches) during the walk.
        include_patterns: Globs selecting which files are scanned. Defaults to
            ``["models.py"]``.
        hint_unmatched_model_packages: Warn once on stderr about a ``models/``
            package the include patterns skip.
        base_classes: Extra base-class names to treat as Pydantic models.
        strict: Raise :class:`ModelParseError` if any file fails to parse,
            instead of reporting it on stderr and skipping it.
    """

    def __init__(
        self,
        database_path: Path,
        *,
        exclude_patterns: List[str] | None = None,
        infer_keys: bool = False,
        sources: List[str] | None = None,
        django_raw_types: bool = False,
        exclude_paths: List[str] | None = None,
        use_default_excludes: bool = True,
        include_patterns: List[str] | None = None,
        hint_unmatched_model_packages: bool = False,
        base_classes: List[str] | None = None,
        strict: bool = False,
    ):
        self.database_path = database_path
        self.strict = strict
        #: (file, message) for every file that failed to parse in the last run.
        self._parse_errors: List[Tuple[Path, str]] = []
        self.exclude_patterns = exclude_patterns or []
        self.infer_keys = infer_keys
        #: Show original Django field names (CharField) instead of mapped Python types.
        self.django_raw_types = django_raw_types
        #: Glob patterns (path or segment) for models.py files to skip during the scan.
        self.exclude_paths = exclude_paths or []
        #: Whether to skip DEFAULT_EXCLUDE_DIRS (venv/site-packages/caches) during the scan.
        self.use_default_excludes = use_default_excludes
        #: Glob patterns selecting which files are scanned; default mirrors the
        #: historical models.py-only behavior. Slash patterns match the path
        #: relative to the input (with **); slashless patterns match basenames.
        self.include_patterns = include_patterns or ["models.py"]
        #: When True, warn (once, on stderr) about a models/ package that the
        #: current include patterns skip. The CLI sets this only at the default;
        #: the library stays silent so programmatic callers get no stderr noise.
        self.hint_unmatched_model_packages = hint_unmatched_model_packages
        self._unmatched_model_packages: List[Path] = []
        #: Number of .py/.sql files seen during the last discovery walk, after
        #: directory pruning. This is the population --include selects from;
        #: the CLI reports it when a run produces no entities.
        self._candidate_file_count = 0
        #: Extra base-class names to treat as Pydantic models. Pydantic detection
        #: resolves ancestors only across the scanned files, so a base defined in
        #: an installed package (``ninja.Schema``) or an unscanned internal library
        #: is invisible; naming it here closes that gap.
        self.base_classes = set(base_classes) if base_classes else set()
        #: Restrict which model kinds become entities; None = all of MODEL_SOURCES.
        self.sources = set(sources) if sources else None
        self._entities: Dict[str, EntityInfo] = {}
        self._enums: Dict[str, EnumInfo] = {}
        self._all_classes: Dict[str, ast.ClassDef] = {}  # Store all class definitions
        self._file_trees: Dict[Path, ast.Module] = {}
        #: The file each class definition (by ``id`` of its node) was read from.
        self._class_files: Dict[int, Path] = {}
        #: Names given to the definitions a namesake extends -> their own name (#300).
        self._shadowed: Dict[str, str] = {}
        #: id() of such a definition -> the name it is kept under.
        self._renamed: Dict[int, str] = {}
        #: (replaced, kept) definitions of one class name in different files.
        self._replaced: List[Tuple[ast.ClassDef, ast.ClassDef]] = []
        #: Internal name of a same-name model class -> its entity name (#367).
        self._display: Dict[str, str] = {}
        #: Classes and dialects (with their caches); renewed for each parse run.
        self._ctx = self._new_context()

    def parse_all_models(self) -> Tuple[Dict[str, EntityInfo], Dict[str, EnumInfo]]:
        """Parse all model files under ``database_path``.

        Returns:
            Tuple of (entities, enums), both keyed by name: the class name, or
            ``module.Class`` for same-name model classes in several modules (#367).

        Raises:
            ModelParseError: ``strict`` is set and at least one file failed to
                parse. Every failure is still reported on stderr first.
        """
        model_files = self._discover_model_files()
        self._parse_errors = []

        # First pass: parse all files and collect class definitions
        definitions: List[Tuple[ast.ClassDef, Path]] = []
        for model_file in model_files:
            try:
                with open(model_file, encoding="utf-8") as f:  # PEP 3120 default
                    content = f.read()
                tree = ast.parse(content)
                self._file_trees[model_file] = tree

                # Collect all class definitions
                for node in ast.walk(tree):
                    if isinstance(node, ast.ClassDef):
                        definitions.append((node, model_file))
            except Exception as e:
                report(f"Error parsing {model_file}: {e}")
                self._parse_errors.append((model_file, str(e)))

        if self.strict and self._parse_errors:
            raise ModelParseError(self._parse_errors)
        self._collect_classes(definitions)
        self._namespace_models(definitions)

        # Second pass: process enum and model classes. Dialects (and their
        # caches) are fresh for each run.
        self._ctx = self._new_context()
        for class_node in self._all_classes.values():
            if class_node.name in self._shadowed:
                continue
            if is_enum_class(class_node, self._all_classes):
                self._parse_enum_class(class_node)
                continue
            source = self._classify_source(class_node)
            if source is not None and (self.sources is None or source in self.sources):
                reason = self._ctx.dialect(source).skip_reason(class_node)
                if reason is not None:
                    report(display_text(reason, self._display))
                    continue
                self._parse_table_class(class_node, source)

        # Entities that are not classes, e.g. SQLAlchemy Core tables (#34, #305).
        table_files: Dict[str, List[Path]] = {}
        for dialect in self._ctx.all_dialects():
            if self.sources is not None and dialect.kind not in self.sources:
                continue
            for model_file, tree in self._file_trees.items():
                for entity in dialect.extra_entities([tree]):
                    if entity.name not in self._entities:
                        entity.module = module_name(model_file)
                        self._entities[entity.name] = entity
                        table_files[entity.name] = [model_file]
                    elif entity.name in table_files and table_files[entity.name][-1] != model_file:
                        table_files[entity.name].append(model_file)

        # Cross-entity adjustments, once every entity is built, Core tables
        # included (e.g. renamed columns that foreign keys elsewhere point at,
        # #275, #292).
        for dialect in self._ctx.all_dialects():
            dialect.finalize(self._entities)
        for entity in self._entities.values():
            normalize_key_uniqueness(entity.fields)

        self._apply_display_names()

        # Third pass: apply exclude patterns
        self._apply_exclude_patterns()
        self._warn_replaced_models()
        for name, paths in table_files.items():
            if len(paths) > 1 and name in self._entities:
                files = [self._relative(path) for path in paths]
                report(
                    f"Warning: Core table variable {name!r} is defined in "
                    f"{', '.join(files[:-1])} and {files[-1]}; "
                    f"only the one in {files[0]} is drawn. Rename one of them."
                )

        return self._entities, self._enums

    def _namespace_models(self, definitions: List[Tuple[ast.ClassDef, Path]]) -> None:
        """Keep same-name model classes of different files apart (#367).

        A name defined at the top level of two or more files as a model
        (a class one of the dialects draws, not an enum) is namespaced (see
        :mod:`erdify.parser.namespaces`) and the classes indexed again. A
        class extending a namesake (``class Item(Item)``, #300) keeps its own
        handling. Without such a name nothing changes.
        """
        ctx = self._new_context()
        top_level = {
            id(stmt)
            for tree in self._file_trees.values()
            for stmt in tree.body
            if isinstance(stmt, ast.ClassDef)
        }
        by_name: Dict[str, Dict[Path, ast.ClassDef]] = {}
        for node, model_file in definitions:
            if id(node) in top_level:
                by_name.setdefault(node.name, {})[model_file] = node  # the file's last one
        groups: Dict[str, List[Tuple[ast.ClassDef, Path]]] = {}
        for name, per_file in by_name.items():
            if len(per_file) < 2 or any(_extends_namesake(node) for node in per_file.values()):
                continue
            models = [
                (node, model_file)
                for model_file, node in per_file.items()
                if not is_enum_class(node, self._all_classes) and ctx.classify(node) is not None
            ]
            if len(models) >= 2:
                groups[name] = models
        if not groups:
            return
        done = namespace_models(
            groups, self._file_trees, list(self._all_classes), self.database_path
        )
        self._display = done.display
        for model_file, name, files in done.unresolved:
            where = " and ".join(self._relative(path) for path in files)
            report(
                f"Warning: {self._relative(model_file)} refers to {name!r}, which is defined in "
                f"{where}; it can't tell which one, so the reference is not drawn. Import it "
                "from one of them."
            )
        self._collect_classes(definitions)

    def _apply_display_names(self) -> None:
        """Name same-name model classes ``module.Class``, in entities and references.

        Only a class name that more than one built entity has is qualified
        (counted before ``--exclude``): a namesake left out by ``--sources`` or
        skipped leaves the built one its plain name. A reference to a namesake
        that isn't built keeps its ``module.Class`` name.
        """
        if not self._display:
            return
        built_keys = [key for key in self._entities if key in self._display]
        built = Counter(original_class_name(key) for key in built_keys)
        display = {
            internal: (
                original_class_name(internal)
                if internal in built_keys and built[original_class_name(internal)] == 1
                else shown
            )
            for internal, shown in self._display.items()
        }
        self._display = display

        def shown(name: str) -> str:
            return display.get(name, name)

        renamed: Dict[str, EntityInfo] = {}
        for key, entity in self._entities.items():
            entity.name = shown(entity.name)
            entity.relationships = [
                (shown(t), kind, attr) for t, kind, attr in entity.relationships
            ]
            entity.base_classes = [shown(base) for base in entity.base_classes]
            for f in entity.fields:
                f.type_str = display_text(f.type_str, display)
                if f.default_value is not None:
                    f.default_value = display_text(f.default_value, display)
            renamed[shown(key)] = entity
        self._entities = renamed

    def _relative(self, path: Path) -> str:
        """``path`` relative to the scanned directory, if it is under it."""
        try:
            return path.relative_to(self.database_path).as_posix()
        except ValueError:
            return path.as_posix()

    def _warn_replaced_models(self) -> None:
        """Warn about a model hidden by a same-name class erdify keeps instead.

        Same-name model classes are kept apart (:meth:`_namespace_models`,
        #367); what remains is a model replaced by a same-name class that is
        not a top-level model (a plain class, a nested one), reported on
        stderr instead of happening silently (#353), and same-name models when
        one of them extends a namesake (``class Item(Item)``), which are not
        namespaced. A table model extending a same-named table model is not
        reported: drawing only the extending class is documented behaviour.
        """
        hidden: Dict[str, List[ast.ClassDef]] = {}
        for replaced, kept in self._replaced:
            if _extends_namesake(kept):
                continue
            source = self._classify_source(replaced)
            if source is not None and (self.sources is None or source in self.sources):
                hidden.setdefault(kept.name, []).append(replaced)
        for name, nodes in hidden.items():
            drawn = self._display_path(self._all_classes[name])
            files = ", ".join(self._display_path(node) for node in nodes)
            if name not in self._entities:
                kind = self._classify_source(self._all_classes[name])
                if kind is not None and (self.sources is None or kind in self.sources):
                    continue  # a model left out on purpose (--exclude)
                report(
                    f"Warning: model class {name!r} in {files} is not drawn: the class of "
                    f"that name in {drawn}, which is not drawn as a model, replaces it. "
                    "Rename one of them."
                )
                continue
            report(
                f"Warning: model class {name!r} is defined in {files} and in {drawn}; "
                f"only the one in {drawn} is drawn. Rename one of them."
            )

    def _display_path(self, class_node: ast.ClassDef) -> str:
        """The file ``class_node`` is defined in, relative to the scanned directory."""
        return self._class_files[id(class_node)].relative_to(self.database_path).as_posix()

    def _collect_classes(self, definitions: List[Tuple[ast.ClassDef, Path]]) -> None:
        """Index every class by name; a later definition replaces an earlier one.

        ``class Item(Item)`` extends another definition of ``Item`` (#300): a
        class cannot extend itself. Its base is the latest ``Item`` before it
        in the same file or, in another file, the ``Item`` its ``from ...
        import Item`` names. That base is kept under a name of its own,
        ``Item@<line>``, which a copy of the extending class names as its base
        instead; it is not drawn, as the extending definition replaces it. A
        base that is a table model of its own (a Django model, a mapped
        SQLAlchemy class, a SQLModel table) would need drawing as a separate
        table, so it is not linked: the classes are indexed as before.
        """
        links: Dict[int, ast.ClassDef] = {}  # id() of an extending class -> its base
        for index, (node, model_file) in enumerate(definitions):
            if not _extends_namesake(node):
                continue
            base = next(
                (
                    earlier
                    for earlier, earlier_file in reversed(definitions[:index])
                    if earlier.name == node.name and earlier_file == model_file
                ),
                None,
            )
            if base is None:
                base = self._imported_namesake(node, model_file)
            if base is not None:
                links[id(node)] = base
        while True:
            self._index_classes(definitions, links)
            if not links:
                return
            ctx = self._new_context()
            tables = [
                extending
                for extending, base in links.items()
                for kind in [ctx.classify(self._all_classes[self._renamed[id(base)]])]
                if kind is not None and not ctx.dialect(kind).keyless
            ]
            if not tables:
                return
            for extending in tables:
                del links[extending]

    def _index_classes(
        self, definitions: List[Tuple[ast.ClassDef, Path]], links: Mapping[int, ast.ClassDef]
    ) -> None:
        """Fill the class index from ``definitions``, applying the namesake ``links``."""
        self._all_classes = {}
        self._class_files = {}
        self._shadowed = {}
        self._renamed = {}
        self._replaced = []
        files = {id(node): model_file for node, model_file in definitions}
        bases = {id(base) for base in links.values()}
        for node, model_file in definitions:
            self._class_files[id(node)] = model_file
        for node, model_file in definitions:
            if id(node) in bases:
                continue
            if id(node) in links:
                node = self._extend(node, links, files)
                self._class_files[id(node)] = model_file
            earlier = self._all_classes.get(node.name)
            if earlier is not None and self._class_files.get(id(earlier)) != model_file:
                self._replaced.append((earlier, node))
            self._all_classes[node.name] = node
        # Framework base classes the scanned models build on but whose source
        # isn't scanned (e.g. Django's AbstractUser, #277). They have no file.
        defined = set(self._all_classes)
        for dialect_class in DIALECTS:
            builtins = dialect_class.builtin_classes(self._file_trees.values(), defined)
            for name, builtin in builtins.items():
                self._all_classes.setdefault(name, builtin)

    def _extend(
        self, node: ast.ClassDef, links: Mapping[int, ast.ClassDef], files: Mapping[int, Path]
    ) -> ast.ClassDef:
        """A copy of ``node`` whose base of its own name is its linked base, renamed.

        The base is kept under a new name; one that extends a namesake itself
        is linked the same way first.
        """
        base = links[id(node)]
        name = self._renamed.get(id(base))
        if name is None:
            name = f"{node.name}@{base.lineno}"
            while name in self._shadowed:
                name += "'"
            self._renamed[id(base)] = name
            self._shadowed[name] = node.name
            renamed = copy.copy(self._extend(base, links, files) if id(base) in links else base)
            renamed.name = name
            self._all_classes[name] = renamed
            self._class_files[id(renamed)] = files[id(base)]
        extending = copy.copy(node)
        extending.bases = [
            ast.copy_location(ast.Name(id=name, ctx=ast.Load()), b)
            if isinstance(b, ast.Name) and b.id == node.name
            else b
            for b in node.bases
        ]
        return extending

    def _imported_namesake(self, node: ast.ClassDef, model_file: Path) -> ast.ClassDef | None:
        """The class ``from <module> import <name>`` binds, when exactly one scanned file is it.

        That is the module's last top-level definition of the name; several
        files matching the module path leave it unresolved.
        """
        imported = self._import_source(model_file, node.name)
        if imported is None:
            return None
        found: List[ast.ClassDef] = []
        for other_file, tree in self._file_trees.items():
            if other_file == model_file or not is_module_file(other_file, model_file, imported):
                continue
            top = [
                stmt
                for stmt in tree.body
                if isinstance(stmt, ast.ClassDef) and stmt.name == node.name
            ]
            if top:
                found.append(top[-1])
        return found[0] if len(found) == 1 else None

    def _import_source(self, model_file: Path, name: str) -> Tuple[int, str] | None:
        """``(level, module)`` of the ``from <module> import <name>`` in a file, if any."""
        tree = self._file_trees.get(model_file)
        if tree is None:
            return None
        for stmt in tree.body:
            if isinstance(stmt, ast.ImportFrom) and any(
                alias.name == name and alias.asname in (None, name) for alias in stmt.names
            ):
                return stmt.level, stmt.module or ""
        return None

    def _discover_model_files(self) -> List[Path]:
        """Find model files (see :func:`discover_model_files`) and record the walk."""
        found = discover_model_files(
            self.database_path,
            self.include_patterns,
            self.exclude_paths,
            self.use_default_excludes,
            self.hint_unmatched_model_packages,
        )
        self._candidate_file_count = found.candidate_count
        self._unmatched_model_packages = found.unmatched_model_packages
        return found.files

    def _apply_exclude_patterns(self) -> None:
        """Remove excluded entities and strip relationships pointing at them.

        A pattern matches an entity if its case-sensitive glob matches its
        name (``module.Class`` for a same-name class, #367), its table name
        or, for such a class, its class name. Relationships in surviving
        entities that target an excluded entity are dropped so no dangling
        lines remain.
        """
        if not self.exclude_patterns:
            return

        namespaced = set(self._display.values())

        def is_excluded(entity: EntityInfo) -> bool:
            names = [entity.name, entity.table_name]
            if entity.name in namespaced:  # module.Class: the class name matches too (#367)
                names.append(entity.name.rpartition(".")[2])
            return any(fnmatchcase(n, p) for n in names for p in self.exclude_patterns)

        excluded_names = {name for name, e in self._entities.items() if is_excluded(e)}

        self._entities = {
            name: e for name, e in self._entities.items() if name not in excluded_names
        }

        for entity in self._entities.values():
            entity.relationships = [
                rel for rel in entity.relationships if rel[0] not in excluded_names
            ]
            kept = {attr for _, _, attr in entity.relationships}
            entity.nullable_relationships = [
                attr for attr in entity.nullable_relationships if attr in kept
            ]
            entity.inverse_relationships = {
                attr: inverse
                for attr, inverse in entity.inverse_relationships.items()
                if attr in kept
            }

    def _parse_enum_class(self, class_node: ast.ClassDef) -> None:
        """Parse an enum class and extract its values."""
        values: List[str] = []
        for node in class_node.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and not target.id.startswith("_"):
                        values.append(target.id)

        if values:
            self._enums[class_node.name] = EnumInfo(name=class_node.name, values=values)

    def _new_context(self) -> ParseContext:
        """A parse context over the collected classes, with fresh dialects."""
        return ParseContext(
            classes=ClassIndex(self._all_classes),
            infer_keys=self.infer_keys,
            django_raw_types=self.django_raw_types,
            base_classes=self.base_classes,
            aliases_for=self._alias_lookup(),
            file_of=lambda class_node: self._class_files.get(id(class_node)),
            trees=list(self._file_trees.values()),
            tree_of=self._tree_of,
        )

    def _tree_of(self, class_node: ast.ClassDef) -> ast.Module | None:
        """The syntax tree of the file ``class_node`` is defined in, if scanned."""
        model_file = self._class_files.get(id(class_node))
        return self._file_trees.get(model_file) if model_file is not None else None

    def _alias_lookup(self) -> "Callable[[ast.ClassDef], Mapping[str, ast.expr]]":
        """Class -> the column type aliases visible where it is defined (#249, #250)."""
        resolver = AliasResolver(self._file_trees, self._all_classes)
        class_files = self._class_files

        def aliases_for(class_node: ast.ClassDef) -> Mapping[str, ast.expr]:
            return resolver.aliases_for(class_files.get(id(class_node)), class_node.lineno)

        return aliases_for

    def _classify_source(self, class_node: ast.ClassDef) -> str | None:
        """Classify which model framework a class belongs to (:meth:`ParseContext.classify`).

        Returns one of ``MODEL_SOURCES``, or None if the class is not a
        drawable entity.
        """
        return self._ctx.classify(class_node)

    def _parse_table_class(self, class_node: ast.ClassDef, source: str) -> None:
        """Parse a table class and all its inherited fields."""
        dialect = self._ctx.dialect(source)
        table_name = dialect.table_name(class_node) or dialect.default_table_name(class_node)

        # Get base classes
        base_classes: List[str] = []
        for base in class_node.bases:
            if isinstance(base, ast.Name):
                base_classes.append(self._shadowed.get(base.id, base.id))

        model_file = self._class_files.get(id(class_node))
        entity = EntityInfo(
            name=class_node.name,
            table_name=table_name,
            base_classes=base_classes,
            source=source,
            schema=dialect.schema(class_node),
            module=module_name(model_file) if model_file is not None else None,
            app=dialect.app_label(class_node),
        )

        # Collect fields from this class and all base classes (recursively)
        fields_dict, relationships_dict = dialect.collect(class_node)

        entity.fields = list(fields_dict.values())
        rels = list(relationships_dict.values())
        entity.relationships = [(r.target, r.kind, r.attr) for r in rels]
        entity.nullable_relationships = [r.attr for r in rels if r.nullable]
        entity.inverse_relationships = {r.attr: r.inverse for r in rels if r.inverse}

        dialect.finish(entity, class_node)

        # Detect join tables structurally: an entity whose composite primary
        # key is made up entirely of foreign keys (with no payload columns) is
        # an association table regardless of its class name (#35, #118).
        entity.is_link_table = is_structural_link_table(entity.fields)

        self._entities[class_node.name] = entity


def _extends_namesake(node: ast.ClassDef) -> bool:
    """Whether a class names a base of its own name (``class Item(Item)``)."""
    return any(isinstance(base, ast.Name) and base.id == node.name for base in node.bases)


def parse_models_directory(
    path: Path,
    *,
    exclude_patterns: List[str] | None = None,
    infer_keys: bool = False,
    sources: List[str] | None = None,
    django_raw_types: bool = False,
    exclude_paths: List[str] | None = None,
    use_default_excludes: bool = True,
    include_patterns: List[str] | None = None,
    hint_unmatched_model_packages: bool = False,
    sql_dialect: str | None = None,
    base_classes: List[str] | None = None,
    strict: bool = False,
    dbt_select: List[str] | None = None,
) -> Tuple[Dict[str, EntityInfo], Dict[str, EnumInfo]]:
    """
    Parse Python model frameworks (SQLModel, SQLAlchemy, Django, Pydantic, dataclass)
    and SQL DDL (`.sql` files via the SQL frontend) from ``path``, or the tables of
    a dbt project when ``path`` is its ``target/manifest.json``.

    ``path`` may be a single file or a directory; ``sql_dialect`` selects the SQL
    dialect passed to sqlglot (e.g. ``"postgres"``), or ``None`` for generic mode.

    Args:
        path: Path to directory containing model files, or a single file. When
            a file is given it is treated as the sole include target (base is the
            parent directory).
        exclude_patterns: List of case-sensitive glob patterns. An entity is
            excluded if a pattern matches its name (a class name, a Core
            ``Table`` variable name, a SQL table's name, or ``schema.table``
            for same-name SQL tables in several schemas), its table name or,
            for a same-name model named ``module.Class``, its class name.
        infer_keys: For keyless sources (Pydantic/dataclass), infer a primary
            key from a field named ``id`` and a foreign key from ``<x>_id``.
        sources: Restrict which model kinds become entities (subset of
            ``MODEL_SOURCES``). ``None`` includes all kinds.
        django_raw_types: Show original Django field names (``CharField``)
            instead of mapped Python types (``str``).
        exclude_paths: Case-sensitive globs matched against each ``models.py``
            path (relative to ``path``) or any single path segment; matches are
            skipped before parsing.
        use_default_excludes: Skip ``models.py`` files under known non-project
            directories (venv/site-packages/caches). Set ``False`` to scan them.
        include_patterns: Glob patterns selecting which files are scanned.
            Slash patterns match the path relative to ``path`` (``**`` crosses
            dirs); slashless patterns match a basename at any depth. Defaults to
            ``["models.py"]``.
        hint_unmatched_model_packages: Warn once on stderr about a ``models/``
            package that the include patterns skip. Ignored when ``path`` is a
            file. The CLI enables it only for the default include pattern.
        sql_dialect: Optional SQL dialect hint passed to ``SqlSchemaParser``
            (e.g. ``"postgres"``). ``None`` uses sqlglot's dialect-agnostic mode.
        base_classes: Extra base-class names to treat as Pydantic models, for
            bases defined outside the scanned files (``["Schema"]`` for
            django-ninja, or an internal shared ``BaseSchema``).
        strict: Raise :class:`ModelParseError` if any Python or ``.sql`` file,
            or a dbt ``catalog.json``, fails to parse. Without it, such a file
            is reported on stderr and skipped, and the rest is still returned.
        dbt_select: Draw only these tables of a dbt manifest: ``tag:<tag>``,
            ``path:<folder or file>`` or ``package:<name>``; any match counts.
            No effect on other inputs.

    Returns:
        Tuple of (entities, enums), both keyed by name: a class name
        (``module.Class`` for same-name model classes in several modules,
        #367), a Core ``Table`` variable name, a SQL table's name, or
        ``schema.table`` when SQL tables of that name exist in several
        schemas (#353). Python models
        win over SQL tables of the same name.

    Raises:
        SqlDependencyError: ``.sql`` files were found but the optional
            ``sqlglot`` dependency (``erdify[sql]``) is not installed.
        ModelParseError: ``strict`` is set and at least one file failed to
            parse. It lists the failures from both the Python and SQL scans.
        ConfigError: A ``dbt_select`` selector has another form.
        DbtManifestError: ``path`` is a ``.json`` file but not a dbt manifest
            (a ``ValueError``).
    """
    if path.suffix.lower() == ".json" and path.is_file():
        from ..dbt_parser import DbtParser

        dbt_parser = DbtParser(path, exclude_patterns=exclude_patterns, select=dbt_select)
        dbt_entities = dbt_parser.parse()
        if strict and dbt_parser._parse_errors:
            raise ModelParseError(dbt_parser._parse_errors)
        return dbt_entities, {}

    # Normalize a file input: treat it as base=parent with that file as the sole include.
    if path.is_file():
        base = path.parent
        include = [path.name]
        hint = False
    else:
        base = path
        include = include_patterns if include_patterns is not None else ["models.py"]
        hint = hint_unmatched_model_packages

    parser = ASTDatabaseParser(
        base,
        exclude_patterns=exclude_patterns,
        infer_keys=infer_keys,
        sources=sources,
        django_raw_types=django_raw_types,
        exclude_paths=exclude_paths,
        use_default_excludes=use_default_excludes,
        include_patterns=include,
        hint_unmatched_model_packages=hint,
        base_classes=base_classes,
    )
    entities, enums = parser.parse_all_models()
    parse_errors = list(parser._parse_errors)

    from ..sql_parser import SqlSchemaParser, discover_sql_files

    sql_files = discover_sql_files(base, include, exclude_paths or [], use_default_excludes)
    if sql_files:
        sql_parser = SqlSchemaParser(
            sql_files, dialect=sql_dialect, exclude_patterns=exclude_patterns
        )
        sql_entities, sql_enums = sql_parser.parse()
        parse_errors.extend(sql_parser._parse_errors)
        # A Python model drawn as module.Class (#367) still wins over a SQL
        # table of its class name. The display map also includes models
        # left out by --sources, which must not hide a table (#384).
        namespaced = {
            name.rpartition(".")[2] for name in parser._display.values() if name in entities
        }
        for name, entity in sql_entities.items():
            if name not in namespaced:
                entities.setdefault(name, entity)
        for name, enum in sql_enums.items():
            enums.setdefault(name, enum)

    # Collect failures from both scans before raising, so one run reports them all.
    if strict and parse_errors:
        raise ModelParseError(parse_errors)

    warn_ambiguous_foreign_keys(entities)
    return entities, enums


@dataclass(frozen=True)
class ScanReport:
    """How a discovery walk selected files — used to explain an empty result.

    Attributes:
        base: Directory the walk started from.
        include_patterns: Patterns that were in effect.
        candidate_files: ``.py``/``.sql`` files seen after directory pruning,
            i.e. the population ``include_patterns`` selected from.
        matched_files: Files the patterns selected, after ``exclude_paths``.
    """

    base: Path
    include_patterns: List[str]
    candidate_files: int
    matched_files: int


def scan_report(
    path: Path,
    exclude_paths: List[str] | None = None,
    use_default_excludes: bool = True,
    include_patterns: List[str] | None = None,
) -> ScanReport:
    """Re-run file discovery for ``path`` and report what it selected.

    Runs the same discovery as :func:`parse_models_directory` without parsing
    anything, so a caller that got no entities can tell "nothing matched the
    include patterns" apart from "files matched but held no recognized models".
    The arguments mirror the discovery-related parameters of
    :func:`parse_models_directory`.
    """
    if path.is_file():
        base = path.parent
        include = [path.name]
    else:
        base = path
        include = include_patterns if include_patterns is not None else ["models.py"]

    parser = ASTDatabaseParser(
        base,
        exclude_paths=exclude_paths,
        use_default_excludes=use_default_excludes,
        include_patterns=include,
    )
    python_files = parser._discover_model_files()

    from ..sql_parser import discover_sql_files

    sql_files = discover_sql_files(base, include, exclude_paths or [], use_default_excludes)

    return ScanReport(
        base=base,
        include_patterns=list(include),
        candidate_files=parser._candidate_file_count,
        matched_files=len(python_files) + len(sql_files),
    )
