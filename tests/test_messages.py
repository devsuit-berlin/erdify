"""What load_project reports: Project.messages, quiet and DbtManifestError (#419)."""

import ast
import logging
import shutil
import sys
import threading
from pathlib import Path
from unittest.mock import patch

import pytest

import erdify
from erdify import ConfigError, load_project, parse_models_directory
from erdify.cli import main
from erdify.sql_parser import _held_warnings

SRC = Path(erdify.__file__).parent
DBT = Path(__file__).parent / "fixtures" / "dbt" / "1.11"
USER = "from pydantic import BaseModel\n\n\nclass User(BaseModel):\n    id: int\n"
ADDRESS = USER.replace("User", "Address")


def _write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


def _dbt(tmp_path: Path) -> Path:
    shutil.copytree(DBT / "docs", tmp_path / "target")
    return tmp_path / "target" / "manifest.json"


def _config(root: Path) -> Path:
    return _write(
        root,
        {
            "pyproject.toml": '[tool.erdify]\nnope = 1\nformat = ["x"]\n',
            "models.py": USER,
        },
    )


def _python(root: Path) -> Path:
    return _write(root, {"models.py": "class Broken(\n"})


def _namesakes(root: Path) -> Path:
    return _write(
        root,
        {
            "a/models.py": ADDRESS,
            "b/models.py": ADDRESS,
            "c/models.py": USER + "    address: Address\n",
        },
    )


def _sql(root: Path) -> Path:
    pytest.importorskip("sqlglot")
    sql = 'create table t (id int);\ncreate table "T" (id int);\ncreate table (;\n'
    return _write(root, {"schema.sql": sql}) / "schema.sql"


SOURCES = {
    "config": (_config, ["unknown [tool.erdify] key 'nope'", "unknown format 'x'"]),
    "python": (_python, ["Error parsing"]),
    "namesakes": (_namesakes, ["refers to 'Address'"]),
    "sql": (_sql, ["Error parsing"]),
    "dbt": (_dbt, ["Columns and types from", "is ephemeral"]),
}


@pytest.mark.parametrize("source", SOURCES)
class TestMessages:
    def test_messages_are_what_is_printed(
        self, source: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        build, expected = SOURCES[source]

        project = load_project(build(tmp_path))

        err = capsys.readouterr().err
        assert err == "".join(f"{message}\n" for message in project.messages)
        for text in expected:
            assert any(text in message for message in project.messages), text

    def test_quiet_prints_nothing_and_returns_the_same(
        self, source: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = SOURCES[source][0](tmp_path)
        printed = load_project(path)
        capsys.readouterr()

        quiet = load_project(path, quiet=True)

        assert capsys.readouterr() == ("", "")
        assert quiet.messages == printed.messages


def test_no_messages(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = load_project(_write(tmp_path, {"models.py": USER}))

    assert project.messages == ()
    assert capsys.readouterr().err == ""


def test_each_call_has_its_own_messages(tmp_path: Path) -> None:
    path = _python(tmp_path)

    assert len(load_project(path, quiet=True).messages) == 1
    assert len(load_project(path, quiet=True).messages) == 1


def test_quiet_ends_with_the_call(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Also when the call raises: later calls print again."""
    path = _python(tmp_path)
    with pytest.raises(erdify.ModelParseError):
        load_project(path, quiet=True, strict=True)
    assert capsys.readouterr().err == ""

    parse_models_directory(path)

    assert "Error parsing" in capsys.readouterr().err


def test_quiet_must_be_a_bool(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="'quiet' must be a bool"):
        load_project(_python(tmp_path), quiet="yes")  # type: ignore[arg-type]


class TestSqlglotLog:
    """sqlglot logs a statement it doesn't fully support; that is a message too."""

    SQL = "create table t (id int primary key);\nalter table t frobnicate the widget;\n"

    def _path(self, tmp_path: Path) -> Path:
        pytest.importorskip("sqlglot")
        return _write(tmp_path, {"schema.sql": self.SQL}) / "schema.sql"

    def test_still_logged(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        project = load_project(self._path(tmp_path))

        logged = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert logged and list(project.messages) == logged

    def test_quiet(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        project = load_project(self._path(tmp_path), quiet=True)

        assert project.messages and caplog.records == []

    def test_held_when_records_name_no_thread(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(logging, "logThreads", False)

        with _held_warnings(logging.getLogger("sqlglot")) as held:
            logging.getLogger("sqlglot").warning("ours")

        assert len(held) == 1

    def test_a_log_record_of_another_thread_is_not_taken(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Projects may be loaded in parallel; sqlglot's logger is shared."""
        logger = logging.getLogger("sqlglot")

        with _held_warnings(logger) as held:
            other = threading.Thread(target=logger.warning, args=("theirs",))
            other.start()
            other.join()
            logger.warning("ours")

        assert [record.getMessage() for record in held] == ["ours"]
        assert [record.getMessage() for record in caplog.records] == ["theirs"]


def test_the_cli_prints_the_same(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _dbt(tmp_path)
    messages = load_project(path, quiet=True).messages

    with patch.object(sys, "argv", ["erdify", str(path)]):
        assert main() == 0

    assert capsys.readouterr().err.startswith("".join(f"{m}\n" for m in messages))


def _prints(path: Path) -> bool:
    """Whether the module calls print() or warn(), or names stderr."""
    return any(
        (isinstance(node, ast.Name) and node.id in ("print", "stderr", "warn"))
        or (isinstance(node, ast.Attribute) and node.attr in ("stderr", "warn"))
        or (isinstance(node, ast.alias) and node.name == "stderr")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
    )


def test_only_the_cli_and_report_print() -> None:
    """A message printed elsewhere would be missing in Project.messages."""
    printing = {p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py") if _prints(p)}

    assert printing == {"cli.py", "messages.py"}


def test_dbt_manifest_error_is_public(tmp_path: Path) -> None:
    path = _write(tmp_path, {"other.json": "{}"}) / "other.json"

    with pytest.raises(erdify.DbtManifestError, match="is not a dbt manifest") as info:
        load_project(path)
    assert isinstance(info.value, ValueError)
