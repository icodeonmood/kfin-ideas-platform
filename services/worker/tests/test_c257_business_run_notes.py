"""L-DRAFT.parts and L-SORT, the business idea's small notes (lane C, BLD-C257, T48): a title that lost only its kind
records its time for the loader's means, and the kind the sorting shows reads the area the way the sorting's own
suggestion does (the area part, else the idea's column, in the configured spelling). Pure unit tests, no database;
the draft page's read is covered by the business DB test in CI. Synthetic words only."""

from __future__ import annotations

import contextlib
from typing import Any

import pytest

from draft import parts, runs
from submit import config

OPERATIONS, NEW_BUSINESS = "Operations", parts.NEW_BUSINESS
AGENT_PROBLEM = {"title": "Bank proofs are keyed twice", "kind": "problem", "kind_quote": "keyed twice"}


def _lists(*areas: str) -> config.Lists:
    return config.Lists(
        affects_shown=(), affects_more=(), areas_shown=areas, areas_more=(), helpers=(), routing_areas={}
    )


@pytest.fixture
def area_list(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    areas = [OPERATIONS, NEW_BUSINESS]
    monkeypatch.setattr(config, "lists", lambda: _lists(*areas))
    return areas


def _row(
    area: str | None = None, sources: dict[str, Any] | None = None, kind: str | None = None
) -> dict[str, Any]:
    return {"kind": kind, "area": area, "sorting_sources": sources or {}}


def test_bld_c257_l_sort_the_kind_reads_the_area_column_when_no_area_part_shows(area_list: list[str]) -> None:
    """A draft written before its parts were: no area part, the idea's own column says New business."""
    assert runs.kind_for(_row(area=NEW_BUSINESS), None, None) == "business_idea"
    assert runs.kind_for(_row(area=OPERATIONS), None, None) == "problem"
    assert runs.kind_for(_row(), None, None) == "problem"


def test_bld_c257_l_sort_the_area_part_wins_over_the_column_and_is_read_in_the_configured_spelling(
    area_list: list[str],
) -> None:
    assert runs.kind_for(_row(area=OPERATIONS), None, "new  BUSINESS") == "business_idea"
    assert runs.kind_for(_row(area=NEW_BUSINESS), None, OPERATIONS) == "problem"
    area_list.remove(NEW_BUSINESS)  # off the list: no area, as the sorting's own suggestion reads it
    assert runs.kind_for(_row(), None, NEW_BUSINESS) == "problem"


def test_bld_c257_l_sort_the_persons_own_area_is_used_as_they_set_it(area_list: list[str]) -> None:
    confirmed = {"area": {"source": "confirmed"}}
    changed = {"area": {"source": "changed"}}
    assert runs.kind_for(_row(area=OPERATIONS, sources=confirmed), None, NEW_BUSINESS) == "problem"
    assert (
        runs.kind_for(_row(area=NEW_BUSINESS, sources=changed), AGENT_PROBLEM, OPERATIONS) == "business_idea"
    )
    assert runs.kind_for(_row(kind="problem", area=NEW_BUSINESS), None, NEW_BUSINESS) == "problem"


def test_bld_c257_an_unreadable_area_list_uses_the_value_as_it_stands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken() -> config.Lists:
        raise RuntimeError("rules file unreadable")

    monkeypatch.setattr(config, "lists", broken)
    assert runs.area_label(NEW_BUSINESS) == NEW_BUSINESS
    assert runs.area_label(None) is None
    assert runs.kind_for(_row(area=NEW_BUSINESS), None, None) == "business_idea"


class _Out:
    def __init__(self, dropped: tuple[str, ...]) -> None:
        self.data: dict[str, Any] = {}
        self.dropped = dropped


@pytest.mark.parametrize(
    ("dropped", "code", "timed"),
    [
        ((), None, True),
        (("kind", "kind_evidence"), None, True),  # BLD-C257: was DROPPED and 0 ms
        (("kind",), None, True),
        (("summary",), "dropped", False),
        (("kind", "summary"), "dropped", False),
    ],
)
def test_bld_c257_l_draft_parts_a_title_that_lost_only_its_kind_records_its_time(
    monkeypatch: pytest.MonkeyPatch, dropped: tuple[str, ...], code: str | None, timed: bool
) -> None:
    title = {"title": "Bank proofs are keyed twice", "summary": "Ops key each bank proof twice."}
    monkeypatch.setattr(runs, "_open", lambda: contextlib.nullcontext(object()))
    monkeypatch.setattr(runs, "_still_ours", lambda *_a: True)  # BLD-C261: the part is still this run's
    monkeypatch.setattr(runs, "run_agent", lambda *_a, **_k: _Out(dropped))
    monkeypatch.setattr(runs, "scope", lambda _idea: "DRAFT-test")
    monkeypatch.setattr(runs, "options_for", lambda _key: None)
    monkeypatch.setattr(runs, "_prior", lambda *_a: (None, None))
    monkeypatch.setattr(runs, "_restored", lambda _conn, _idea, data: data)
    monkeypatch.setattr(runs, "result_of", lambda *_a: (title, None, "keyed twice", ["keyed twice"]))
    monkeypatch.setattr(parts, "landing", lambda *_a, **_k: "filled")
    logged: dict[str, Any] = {}

    class _Log:
        def info(self, event: str, **kw: Any) -> None:
            logged.update(kw, event=event)

    monkeypatch.setattr(runs, "log", _Log())
    written: dict[str, Any] = {}

    def write(*args: Any, timed: bool) -> bool:
        written.update(state=args[4], took=args[8], timed=timed)
        return True

    monkeypatch.setattr(runs, "_write", write)
    runs._run_part("RUN-1", "IDEA-1", "title", [{"text": "Ops key each bank proof twice."}])
    assert written == {"state": "filled", "took": written["took"], "timed": timed}
    assert written["took"] >= 1
    assert logged["error_code"] == (runs.DROPPED if code else None)
    assert logged["kind_dropped"] is (bool(dropped) and code is None)
