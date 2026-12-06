"""BLD-A261 (non-negotiable 3): the log policy is applied where the line is written, to every record with `fields`.

`Log` checks what it is given. A record made another way, `logging.getLogger("x").info(..., extra={"fields": {...}})`,
by a library or by code that does not use `get_logger`, was written as it came: its message as the event, its fields as
they were, over the line's own `event`, `level` and `ts` as well. Now the handler checks it too. In dev and test that
raises; in UAT and prod what is refused is left out and counted, and logging never raises.

Each test uses a logger of its own with `propagate` off: conftest.py's capture has no filter, on purpose, so that it
still finds a refused line that someone's `except` swallowed, and it would find these. Pure: no database, no stack."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Callable, Iterator
from typing import Any

import generators as g
import pytest

from core import logging as klog
from pii.log_rules import event_name_ok, scan_log_line

WORDS = "Nominee forms are slow"


class Own:
    """A logger whose lines come here and nowhere else."""

    def __init__(self) -> None:
        self.stream = io.StringIO()
        self.logger = logging.Logger(
            "test.bld_a261"
        )  # not from getLogger: it has no parent to pass a record to
        self.handler = klog.line_handler(self.stream)
        self.logger.addHandler(self.handler)

    def line(self) -> dict[str, Any]:
        lines = self.stream.getvalue().splitlines()
        assert len(lines) == 1, lines
        assert scan_log_line(lines[0]) == []
        got: dict[str, Any] = json.loads(lines[0])
        return got


@pytest.fixture
def uat(monkeypatch: pytest.MonkeyPatch) -> Iterator[Own]:
    monkeypatch.setenv("APP_ENV", "uat")
    yield Own()


@pytest.fixture
def dev(monkeypatch: pytest.MonkeyPatch) -> Iterator[Own]:
    monkeypatch.setenv("APP_ENV", "dev")
    yield Own()


def test_bld_a261_uat_leaves_out_a_refused_field_and_counts_it(uat: Own) -> None:
    pan = g.pan(g.default_rng(5))
    uat.logger.info(
        "scan.done", extra={"fields": {"idea_id": "IDEA-2026-000001", "title": WORDS, "ref": f"near {pan}"}}
    )
    line = uat.line()
    assert (line["event"], line["idea_id"], line["refused_count"]) == ("scan.done", "IDEA-2026-000001", 2)
    assert not {"title", "ref", "dropped_fields"} & set(line)
    assert WORDS not in uat.stream.getvalue() and pan not in uat.stream.getvalue()


def test_bld_a261_uat_drops_a_message_that_is_not_an_event_name(uat: Own) -> None:
    uat.logger.warning("Saved %s", WORDS, extra={"fields": {"idea_id": "IDEA-2026-000001"}})
    line = uat.line()
    assert (line["event"], line["level"]) == ("log.event_dropped", "warning")
    assert "idea_id" not in line  # none of its fields, as `Log` does
    assert WORDS not in uat.stream.getvalue()


@pytest.mark.parametrize("key", ["ts", "level", "logger", "event"])
def test_bld_a261_a_field_never_takes_the_place_of_the_lines_own(uat: Own, key: str) -> None:
    uat.logger.error("scan.failed", extra={"fields": {key: "x.y"}})
    line = uat.line()
    assert (line["event"], line["level"], line["logger"]) == ("scan.failed", "error", "test.bld_a261")
    assert line["ts"].startswith("20") and line["refused_count"] == 1


@pytest.mark.parametrize("key", [WORDS, "Nominee", "nominee-forms", "_x", "", 7, None, ("a", "b")])
def test_bld_a261_a_name_that_is_not_snake_case_is_refused_and_never_written(uat: Own, key: Any) -> None:
    uat.logger.info("scan.done", extra={"fields": {key: 1, "job_id": 4}})
    line = uat.line()
    assert (line["job_id"], line["refused_count"]) == (4, 1)
    assert set(line) == {"ts", "level", "logger", "event", "job_id", "refused_count"}


def test_bld_a261_a_name_that_holds_personal_data_is_refused_and_never_written(uat: Own) -> None:
    mobile = g.mobile(g.default_rng(11)).replace(" ", "").replace("+91", "")
    uat.logger.info("scan.done", extra={"fields": {f"call_{mobile}": 1}})
    assert uat.line()["refused_count"] == 1
    assert mobile not in uat.stream.getvalue()


@pytest.mark.parametrize("fields", [WORDS, None, 3, [WORDS], [("title", WORDS)]])
def test_bld_a261_uat_fields_that_are_not_a_dict_are_left_out(uat: Own, fields: Any) -> None:
    uat.logger.info("scan.done", extra={"fields": fields})
    line = uat.line()
    assert (line["event"], line["refused_count"]) == ("scan.done", 1)
    assert WORDS not in uat.stream.getvalue()


def test_bld_a261_uat_never_raises_and_still_writes_a_line(
    uat: Own, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    uat.logger.info("Saved %s and %s", WORDS, extra={"fields": {"job_id": 4}})  # one argument short
    assert uat.line()["event"] == "log.event_dropped"

    def broken(_: Any) -> Any:
        raise RuntimeError(WORDS)

    other = Own()
    monkeypatch.setattr(klog, "_clean", broken)
    other.logger.info("scan.done", extra={"fields": {"title": WORDS}})
    line = other.line()
    assert line["event"] == "log.event_dropped" and "title" not in line
    out = capsys.readouterr()
    assert WORDS not in out.out + out.err  # logging's own error report prints the message and its arguments


def test_bld_a261_uat_leaves_the_record_as_it_was_for_other_handlers(uat: Own) -> None:
    seen: list[logging.LogRecord] = []

    class Other(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record)

    uat.logger.addHandler(Other())
    fields = {"title": WORDS, "job_id": 4}
    uat.logger.info("scan.done", extra={"fields": fields})
    assert "title" not in uat.line()
    assert seen[0].fields is fields
    assert fields == {"title": WORDS, "job_id": 4}


@pytest.mark.parametrize(
    ("message", "fields"),
    [
        ("scan.done", {"title": WORDS}),
        ("scan.done", {"ref": "PAN"}),
        ("scan.done", {WORDS: 1}),
        ("scan.done", {"event": "x.y"}),
        ("scan.done", WORDS),
        (WORDS, {"job_id": 4}),
    ],
)
def test_bld_a261_dev_raises_at_once_and_says_no_words(dev: Own, message: str, fields: Any) -> None:
    pan = g.pan(g.default_rng(5))
    if isinstance(fields, dict) and "ref" in fields:
        fields = {"ref": f"near {pan}"}
    with pytest.raises(klog.LogPolicyError) as refused:
        dev.logger.info(message, extra={"fields": fields})
    assert dev.stream.getvalue() == ""
    assert WORDS not in str(refused.value) and pan not in str(refused.value)


def test_bld_a261_dev_names_the_field_when_its_name_is_safe_to_say(dev: Own) -> None:
    with pytest.raises(klog.LogPolicyError, match="title"):
        dev.logger.info("scan.done", extra={"fields": {"title": WORDS}})


@pytest.mark.parametrize("env", ["dev", "uat"])
def test_bld_a261_our_own_lines_stay_exactly_the_same(monkeypatch: pytest.MonkeyPatch, env: str) -> None:
    """Every record `Log` makes, what it dropped included, is written as it was before there was a filter."""
    monkeypatch.setenv("APP_ENV", env)
    made: list[logging.LogRecord] = []

    class Keep(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            made.append(record)

    log = klog.Log("test.bld_a261")
    log._logger = logging.Logger("test.bld_a261")
    log._logger.addHandler(Keep())
    log.info(
        "scan.done", idea_id="IDEA-2026-000001", took_ms=12.5, ok=True, who=None, codes=["A", "B"], ids=(1, 2)
    )
    log.debug("jobs.idle")
    try:
        raise ValueError(WORDS)
    except ValueError:
        log.exception("jobs.failed", job_id=4, error_type="Other")
    if env == "uat":
        log.info("scan.done", title=WORDS, idea_id="IDEA-2026-000001", shape={"a": 1})
        log.info(WORDS, job_id=4)
        assert made[-1].getMessage() == "log.event_dropped" and made[-1].fields == {}
    assert len(made) == (5 if env == "uat" else 3)
    before, now = io.StringIO(), io.StringIO()
    plain = logging.StreamHandler(before)
    plain.setFormatter(klog._JsonFormatter())
    ours = klog.line_handler(now)
    for record in made:
        plain.handle(record)
        ours.handle(record)
    assert now.getvalue() == before.getvalue() != ""


def test_bld_a261_a_library_line_stays_as_it_was(uat: Own) -> None:
    uat.logger.info("Started server for %s", "someone@example.com")
    line = uat.line()
    assert line["event"] == "external.test.bld_a261" and set(line) == {"ts", "level", "logger", "event"}


def test_bld_a261_the_worker_writes_through_this_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[Any] = []
    real = klog.line_handler

    def seen(stream: Any) -> logging.Handler:
        made.append(real(stream))
        return made[-1]

    monkeypatch.setattr(klog, "line_handler", seen)
    try:
        klog.configure("INFO", io.StringIO())
        assert [h for h in logging.getLogger().handlers if getattr(h, "_kfin", False)] == made
    finally:
        monkeypatch.undo()
        klog.configure("INFO")


@pytest.mark.parametrize("form", ["{0}", "call.{0}", "saved_{0}"])
def test_bld_a261_a_message_that_holds_a_phone_number_is_no_event(
    monkeypatch: pytest.MonkeyPatch, form: str
) -> None:
    """Lane F's find: a bare phone number has the shape of an event name, and was written as one, by `Log` too."""
    mobile = g.mobile(g.default_rng(11)).replace(" ", "").replace("+91", "")
    message = form.format(mobile)
    monkeypatch.setenv("APP_ENV", "uat")
    plain, ours, filled = Own(), Own(), Own()
    plain.logger.info(message, extra={"fields": {"job_id": 4}})
    filled.logger.info(form.format("%s"), mobile, extra={"fields": {"job_id": 4}})
    log = klog.Log("test.bld_a261")
    log._logger = ours.logger
    log.info(message, job_id=4)
    for own in (plain, filled, ours):
        assert own.line()["event"] == "log.event_dropped"
        assert mobile not in own.stream.getvalue()
    monkeypatch.setenv("APP_ENV", "dev")
    calls: list[Callable[[], None]] = [
        lambda: Own().logger.info(message, extra={"fields": {"job_id": 4}}),
        lambda: log.info(message, job_id=4),
    ]
    for call in calls:
        with pytest.raises(klog.LogPolicyError) as refused:
            call()
        assert mobile not in str(refused.value)


def test_bld_a261_an_event_name_is_one_whole_name() -> None:
    assert event_name_ok("scan.done") and not event_name_ok("scan.done\n") and not event_name_ok("")
