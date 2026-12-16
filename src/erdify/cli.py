"""Command-line interface for erdify."""

import argparse
import sys
from pathlib import Path
from typing import Any, Dict

from . import __version__
from .dbt_parser import validate_selectors
from .generator import generate_html, generate_json, generate_mermaid, generate_plantuml
from .inject import MarkerError, current_region, inject, render_region
from .parser import MODEL_SOURCES, scan_report
from .project import _resolve, parse_settings
from .pyproject import ConfigError

#: Supported output formats: name -> (generator function, file extension).
FORMATS = {
    "plantuml": (generate_plantuml, ".puml"),
    "mermaid": (generate_mermaid, ".mmd"),
    "json": (generate_json, ".json"),
    "html": (generate_html, ".html"),
}


def build_parser() -> argparse.ArgumentParser:
    """Construct the argument parser (shared by the CLI and docs generation)."""
    parser = argparse.ArgumentParser(
        prog="erdify",
        description=(
            "Generate ERD diagrams from SQLModel, SQLAlchemy, Django, Pydantic and "
            "dataclass models, SQL DDL and dbt projects"
        ),
        epilog="Example: erdify ./src/database -o database_erd.puml",
    )
    parser.add_argument(
        "input",
        type=Path,
        help=(
            "Directory or file with models (.py) or SQL DDL (.sql), "
            "or a dbt project's target/manifest.json"
        ),
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output .puml file (default: stdout)",
    )
    parser.add_argument(
        "--title",
        default=None,
        help="Diagram title (default: 'Database ERD')",
    )
    parser.add_argument(
        "--exclude",
        nargs="*",
        default=None,
        metavar="PATTERN",
        help=(
            "Glob patterns (case-sensitive) to exclude entities by class name, "
            "table name or module.Class, e.g. --exclude '*Link' audit_log"
        ),
    )
    parser.add_argument(
        "--exclude-paths",
        nargs="*",
        default=None,
        metavar="PATTERN",
        help=(
            "Glob patterns (case-sensitive) for models.py files to skip before "
            "parsing, matched against the path relative to input or any path "
            "segment, e.g. --exclude-paths migrations legacy 'apps/experimental/*'"
        ),
    )
    parser.add_argument(
        "--no-default-excludes",
        action="store_true",
        help=(
            "Do not auto-skip models.py under venv/site-packages/cache dirs "
            "(.venv, site-packages, __pycache__, ...); scan them too"
        ),
    )
    parser.add_argument(
        "--sources",
        nargs="*",
        choices=MODEL_SOURCES,
        metavar="KIND",
        help=(
            "Restrict which model kinds become entities. Choices: "
            f"{', '.join(MODEL_SOURCES)}. Default: all. "
            "e.g. --sources sqlmodel sqlalchemy for DB tables only"
        ),
    )
    parser.add_argument(
        "--include",
        nargs="+",
        default=None,
        metavar="PATTERN",
        help=(
            "Glob patterns for files to scan (default: models.py). A pattern "
            "with '/' matches the path relative to input ('**' crosses dirs); a "
            "pattern without '/' matches a filename at any depth. Replaces the "
            "default, so list models.py too if you want it, e.g. --include "
            "models.py '**/models/*.py' tables.py"
        ),
    )
    parser.add_argument(
        "--base-classes",
        nargs="+",
        default=None,
        metavar="NAME",
        help=(
            "Extra base-class names to treat as Pydantic models, for bases "
            "defined outside the scanned files (erdify resolves ancestors only "
            "across those), e.g. --base-classes Schema for django-ninja, or a "
            "shared BaseSchema from an internal library"
        ),
    )
    parser.add_argument(
        "--sql-dialect",
        default=None,
        metavar="NAME",
        help=(
            "SQL dialect hint for parsing .sql DDL with the [sql] extra "
            "(e.g. postgres, mysql, sqlite, snowflake). Default: a permissive generic read"
        ),
    )
    parser.add_argument(
        "--dbt-select",
        nargs="+",
        default=None,
        metavar="SELECTOR",
        help=(
            "Draw only these tables of a dbt manifest: tag:<tag>, "
            "path:<folder or file> or package:<name>; a table any selector "
            "matches is drawn, e.g. --dbt-select tag:mart path:models/core"
        ),
    )
    parser.add_argument(
        "--infer-keys",
        action="store_true",
        help=(
            "For keyless models (Pydantic/dataclass), infer a primary key from a "
            "field named 'id' and a foreign key from '<x>_id' (target table '<x>')"
        ),
    )
    parser.add_argument(
        "--django-raw-types",
        action="store_true",
        help=(
            "For Django models, show original field names (CharField, TextField) "
            "instead of mapped Python types (str, int, datetime)"
        ),
    )
    parser.add_argument(
        "--no-enums",
        action="store_true",
        help="Skip enum definitions in output",
    )
    parser.add_argument(
        "--no-relationships",
        action="store_true",
        help="Draw no relationship lines (edges) in any format, foreign-key edges included",
    )
    parser.add_argument(
        "--format",
        nargs="+",
        default=None,
        choices=tuple(FORMATS),
        metavar="FMT",
        help=(
            "Output format(s): plantuml (.puml), mermaid (.mmd), json (.json), "
            "html (.html). Default: plantuml. With -o the extension is set per "
            "format; multiple formats require -o, e.g. --format plantuml mermaid"
        ),
    )
    parser.add_argument(
        "--inject",
        metavar="FILE",
        default=None,
        help=(
            "Inject the diagram into a markdown file between "
            "'<!-- erdify:start -->' and '<!-- erdify:end -->' markers (only that "
            "region is rewritten). Uses a single --format (default mermaid). "
            "Combine with --check to fail on drift, e.g. --inject README.md"
        ),
    )
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help=(
            "Treat 'no tables found' as a warning instead of an error: write "
            "the empty diagram and exit 0 (default since 0.13.0: exit 1)"
        ),
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help=(
            "Fail (exit 1, write nothing) if any model or .sql file, or a dbt "
            "catalog.json, cannot be parsed. Without it, such a file is "
            "reported on stderr and skipped"
        ),
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "Don't write; exit non-zero if the --output file is missing or differs "
            "from the freshly generated diagram (for CI / pre-commit drift checks)"
        ),
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def _overrides(args: argparse.Namespace) -> Dict[str, Any]:
    """The settings the command line gives, by ``[tool.erdify]`` key; None: not given.

    A ``store_true`` flag that isn't given is None, not False, so the config
    can still turn it on: flags merge by OR on the command line.
    """
    return {
        "title": args.title,
        "sources": args.sources,
        "sql_dialect": args.sql_dialect,
        "dbt_select": args.dbt_select,
        "exclude": args.exclude,
        "exclude_paths": args.exclude_paths,
        "include": args.include,
        "base_classes": args.base_classes,
        "infer_keys": args.infer_keys or None,
        "django_raw_types": args.django_raw_types or None,
        "no_enums": args.no_enums or None,
        "no_relationships": args.no_relationships or None,
        "no_default_excludes": args.no_default_excludes or None,
        "allow_empty": args.allow_empty or None,
        "strict": args.strict or None,
        "output": args.output,
        "inject": args.inject,
        "format": args.format,
    }


def main() -> int:
    """Main entry point for the CLI."""
    parser = build_parser()
    args = parser.parse_args()

    # Validate input path
    if not args.input.exists():
        print(f"Error: Input path does not exist: {args.input}", file=sys.stderr)
        return 1

    is_manifest = args.input.is_file() and args.input.suffix.lower() == ".json"
    if args.dbt_select is not None:
        try:
            validate_selectors(args.dbt_select)
        except ConfigError as e:
            print(f"Error: --dbt-select: {e}", file=sys.stderr)
            return 2
        if not is_manifest:
            print(
                "Error: --dbt-select needs a dbt manifest as input, e.g. "
                "erdify target/manifest.json",
                file=sys.stderr,
            )
            return 2

    # Resolve settings: explicit CLI flag > [tool.erdify] in pyproject.toml > default.
    try:
        settings, include_is_default = _resolve(args.input, _overrides(args))
    except ConfigError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    title = settings.title
    exclude_paths = list(settings.exclude_paths)
    include = list(settings.include)
    no_enums = settings.no_enums
    no_relationships = settings.no_relationships
    no_default_excludes = settings.no_default_excludes
    allow_empty = settings.allow_empty
    output_path = settings.output
    inject_path = settings.inject
    formats = list(settings.formats)

    if args.check and output_path is None and inject_path is None:
        print(
            "Error: --check requires --output or --inject (or 'output'/'inject' in [tool.erdify])",
            file=sys.stderr,
        )
        return 2

    if output_path is None and len(formats) > 1:
        print("Error: multiple --format values require --output", file=sys.stderr)
        return 2

    if inject_path is not None:
        if len(formats) > 1:
            print("Error: --inject needs a single --format (got multiple)", file=sys.stderr)
            return 2
        if formats[0] == "html":
            print("Error: --inject cannot embed the html format", file=sys.stderr)
            return 2

    # Parse models; the models.py-package hint only at the default --include.
    try:
        entities, enums = parse_settings(settings, hint_unmatched_model_packages=include_is_default)
    except Exception as e:
        print(f"Error parsing models: {e}", file=sys.stderr)
        return 1

    if not entities and is_manifest:
        level = "Warning" if allow_empty else "Error"
        print(f"{level}: No tables found in {args.input}", file=sys.stderr)
        print(
            "  The dbt project has no tables, or --dbt-select / --exclude "
            "(or their [tool.erdify] keys) leave none.",
            file=sys.stderr,
        )
        if not allow_empty:
            return 1
    elif not entities:
        report = scan_report(
            args.input,
            exclude_paths=exclude_paths,
            use_default_excludes=not no_default_excludes,
            include_patterns=include,
        )
        patterns = " ".join(repr(p) for p in report.include_patterns)
        level = "Warning" if allow_empty else "Error"
        print(f"{level}: No tables found in {args.input}", file=sys.stderr)
        print(
            f"  Scanned {report.candidate_files} .py/.sql file(s); "
            f"{report.matched_files} matched --include {patterns}.",
            file=sys.stderr,
        )
        if (args.input / "manifest.json").is_file():
            print(
                f"  For a dbt project, name the file: erdify {args.input / 'manifest.json'}",
                file=sys.stderr,
            )
        if report.matched_files == 0:
            print(
                "  --include defaults to 'models.py'. If your models live in a "
                "differently named file, name it, e.g. --include schema.py.",
                file=sys.stderr,
            )
        else:
            print(
                "  Files matched but held no recognized models. Check --sources "
                "and --exclude, and see the supported frameworks in the docs.",
                file=sys.stderr,
            )
        print(
            "  https://erdify.devsuit.io/troubleshooting/",
            file=sys.stderr,
        )
        if not allow_empty:
            return 1

    # Generate, then write each format to <output>.<ext> (or stdout / --check).
    stale = False
    for fmt in formats:
        generate, ext = FORMATS[fmt]
        rendered = generate(
            entities=entities,
            enums=enums,
            title=title,
            include_enums=not no_enums,
            include_relationships=not no_relationships,
        )
        target = output_path.with_suffix(ext) if output_path is not None else None
        # A file ends with a newline, as POSIX text files and tools such as
        # pre-commit's end-of-file-fixer expect. --check ignores trailing
        # newlines, so a file either way (or one an older erdify wrote) passes.
        text = rendered.rstrip("\n") + "\n"

        if args.check and target is not None:
            existing = target.read_text(encoding="utf-8") if target.exists() else None
            if existing is not None and existing.rstrip("\n") == rendered.rstrip("\n"):
                print(f"{fmt} ERD is up to date: {target}", file=sys.stderr)
            else:
                reason = "differs from" if existing is not None else "is missing at"
                print(
                    f"Error: generated {fmt} ERD {reason} {target}. Re-run erdify to update it.",
                    file=sys.stderr,
                )
                stale = True
            continue

        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            print(f"Generated {fmt} ERD: {target}", file=sys.stderr)
        elif inject_path is None:
            print(rendered)

    if inject_path is not None:
        fmt = formats[0]
        generate, _ = FORMATS[fmt]
        rendered = generate(
            entities=entities,
            enums=enums,
            title=title,
            include_enums=not no_enums,
            include_relationships=not no_relationships,
        )
        region = render_region(rendered, fence=fmt)
        try:
            # Always UTF-8, never the locale encoding: under a C/POSIX locale a
            # non-ASCII character anywhere in the file would otherwise crash or
            # make --check report a fresh region as stale (#219).
            with inject_path.open(encoding="utf-8", newline="") as f:
                existing_text = f.read()
        except FileNotFoundError:
            print(f"Error: --inject target not found: {inject_path}", file=sys.stderr)
            return 1
        try:
            if args.check:
                if current_region(existing_text) == region:
                    print(f"Injected ERD is up to date: {inject_path}", file=sys.stderr)
                else:
                    print(
                        f"Error: injected ERD in {inject_path} is stale. "
                        "Re-run erdify to update it.",
                        file=sys.stderr,
                    )
                    stale = True
            else:
                new_text = inject(existing_text, region)
                with inject_path.open("w", encoding="utf-8", newline="") as f:
                    f.write(new_text)
                print(f"Injected {fmt} ERD into {inject_path}", file=sys.stderr)
        except MarkerError as e:
            print(f"Error: {e} in {inject_path}", file=sys.stderr)
            return 1

    if args.check:
        return 1 if stale else 0

    if output_path is not None:
        print(f"  Found {len(entities)} entities and {len(enums)} enums", file=sys.stderr)

    return 0
