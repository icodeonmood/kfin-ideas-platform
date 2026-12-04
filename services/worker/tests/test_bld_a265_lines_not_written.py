"""BLD-A265 (non-negotiable 3): a log line that can't be written leaves no words on stderr.

Python's own report (`logging.Handler.handleError`) prints the record's message and arguments, and the traceback with the
error being handled at that moment: a database error there can quote a row. The three cases are lane F's, found in its
review of BLD-A261, and they were there before it. Also: what is written is the copy that was checked, so a record that
reads differently the second time can't pass with one text and be written with another.

Each test uses a logger of its own, as test_bld_a261_log_records.py does. Pure: no database, no stack."""

from __future__ import annotations

import io
import json
import logging
import sys
from collections.abc import Callable
from typing import Any

import generators as g
import pytest

from core import logging as klog
from pii.log_rules import scan_log_line

WORDS = "Kiran Rao asked for the nominee form"
NOT_WRITTEN = '{"level":"error","logger":"core.logging","event":"log.line_not_written"}\n'


class FullDisk(io.StringIO):
    def write(self, _: str) -> int:
        raise OSError("no space left on device")


def utf8() -> io.TextIOWrapper:
    return io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True)


def own(stream: Any) -> logging.Logger:
    """A logger with no parent, so its lines go through this handler and nowhere else."""
    logger = logging.Logger("test.bld_a265")
    logger.addHandler(klog.line_handler(stream))
    return logger


def our_exception(stream: Any, **fields: Any) -> None:
    """`log.exception` while a database error that quotes a row is being handled."""
    log = klog.Log("test.bld_a265")
    log._logger = own(stream)
    try:
        raise ValueError(f"Failing row contains ({WORDS}, {g.mobile(g.default_rng(11))})")
    except ValueError:
        log.exception("db.write_failed", **fields)


LOST: dict[str, Callable[[], None]] = {
    "our error line, and the disk is full": lambda: our_exception(FullDisk(), ref_id="x"),
    "our error line, with a broken character in an ID": lambda: our_exception(utf8(), ref_id="x\udc80"),
    "our error line, with a number too long to write": lambda: our_exception(utf8(), job_id=10**5000),
    "a library's free text, and the disk is full": lambda: own(FullDisk()).error("row %s", WORDS),
}


@pytest.mark.parametrize("env", ["uat", "prod"])
@pytest.mark.parametrize("case", LOST)
def test_bld_a265_nn3_a_line_that_cant_be_written_says_so_and_no_more(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], env: str, case: str
) -> None:
    monkeypatch.setenv("APP_ENV", env)
    LOST[case]()
    out = capsys.readouterr()
    assert (out.out, out.err) == ("", NOT_WRITTEN)
    assert json.loads(NOT_WRITTEN)["event"] == "log.line_not_written" and scan_log_line(NOT_WRITTEN) == []


@pytest.mark.parametrize("stderr", [FullDisk(), None])
@pytest.mark.parametrize("case", LOST)
def test_bld_a265_the_caller_goes_on_when_stderr_cant_be_written_either(
    monkeypatch: pytest.MonkeyPatch, case: str, stderr: Any
) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setattr(sys, "stderr", stderr)
    LOST[case]()


def test_bld_a265_dev_still_prints_pythons_own_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The data is made up there, and whoever broke the line needs to see where."""
    monkeypatch.setenv("APP_ENV", "dev")
    our_exception(FullDisk(), ref_id="x")
    assert "no space left on device" in capsys.readouterr().err


# ---- what is written is what was checked -------------------------------------------------------------------------


class Changes:
    """Reads as an event name once, and as someone's words after that."""

    reads = 0

    def __str__(self) -> str:
        self.reads += 1
        return "scan.done" if self.reads == 1 else WORDS


class Lies(dict[str, Any]):
    """Shows the check one thing and holds another."""

    def items(self) -> Any:
        return {"job_id": 4}.items()


class Turns(list[Any]):
    """The same for a list: clean the first time it is read, someone's words after that."""

    reads = 0

    def __iter__(self) -> Any:
        self.reads += 1
        return iter(["A"] if self.reads == 1 else [g.mobile(g.default_rng(11))])


@pytest.mark.parametrize("env", ["dev", "uat"])
@pytest.mark.parametrize(
    ("message", "args", "fields", "written"),
    [
        ("%s", (Changes,), {"job_id": 4}, {"job_id": 4}),
        ("scan.done", (), Lies(title=WORDS), {"job_id": 4}),
        ("scan.done", (), {"codes": Turns}, {"codes": ["A"]}),
    ],
)
def test_bld_a265_nn3_a_record_is_read_once(
    monkeypatch: pytest.MonkeyPatch, env: str, message: str, args: Any, fields: Any, written: dict[str, Any]
) -> None:
    monkeypatch.setenv("APP_ENV", env)
    stream = io.StringIO()
    args = tuple(made() for made in args)
    if "codes" in fields:
        fields = {"codes": fields["codes"]()}
    own(stream).info(message, *args, extra={"fields": fields})
    line = json.loads(stream.getvalue())
    assert {k: v for k, v in line.items() if k not in ("ts", "level", "logger")} == {
        "event": "scan.done",
        **written,
    }
