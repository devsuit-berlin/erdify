"""Report what the user should know while a project is read (#419).

Everything but the CLI reports its notes, warnings and skipped files through
:func:`report`. It prints to stderr, and :func:`collect` keeps the messages for
``load_project`` (``Project.messages``), optionally without printing them.
"""

import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass
class _Collector:
    quiet: bool
    messages: list[str] = field(default_factory=list)


# A context variable, not a global: projects may be loaded in several threads.
_collector: ContextVar[_Collector | None] = ContextVar("erdify_messages", default=None)


@contextmanager
def collect(*, quiet: bool) -> Iterator[list[str]]:
    """Collect the messages reported inside the block; ``quiet`` doesn't print them."""
    collector = _Collector(quiet)
    token = _collector.set(collector)
    try:
        yield collector.messages
    finally:
        _collector.reset(token)


def _keep(message: str) -> bool:
    """Collect ``message``; whether it should be shown as well."""
    collector = _collector.get()
    if collector is None:
        return True
    collector.messages.append(message)
    return not collector.quiet


def report(message: str) -> None:
    """Print ``message`` to stderr, unless the caller of ``load_project`` is quiet."""
    if _keep(message):
        print(message, file=sys.stderr)


def report_log(logger: logging.Logger, record: logging.LogRecord) -> None:
    """Report a log record of a library: ``logger`` handles it instead of printing it."""
    if _keep(record.getMessage()):
        logger.handle(record)
