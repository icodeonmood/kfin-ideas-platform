"""Lane A's review of BLD-C279 (L-HIDE.rules/7, DEC-103, non-negotiable 4): the two cases lane E asked for (W-404),
against a migrated test database. On a throwaway review branch; it never lands.

1. Lane F's F121 case: beside a part the person shows, the desk's find stays whole, with its own row. No word of it is
   stored as a find of the rules', so it is not looked for alone in the idea's other texts, and "Show it" is refused
   on it, at the press and after the next save.
2. The desk's value starts before the part the person shows: more is hidden, never less. The value never shows, none
   of its words can be read, and the press gives what the next save gives, twice.

The assistant is off at the press and at every save after it, as at launch. Made-up values only (non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from hide import HideError, desk_hide, detect, hide_message, show
from hide.core import details_for
from tests.test_c279_press_whole_db import _press, _quoting, _spans, _texts
from tests.test_hide_store import hdb, idea, made_up, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

DESK = "vrelka tomsin"  # made-up words: no rule and no table knows them
BEFORE = "vrelka tomsin qarvo folio {folio} is late."  # the assistant quotes "tomsin qarvo", inside the desk's place


@pytest.fixture(autouse=True)
def _the_assistant_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([]))


def _show_names(db: Any, iid: str, mid: str, uid: str) -> None:
    for d in details_for(db, iid, "message", mid):
        if d["kind"] == "name":
            show(db, iid, str(d["id"]), reason="made_up_example", by=uid)


def _names(db: Any, iid: str, mid: str) -> list[tuple[int, int, str, str]]:
    return [(s, e, by, state) for s, e, kind, by, state in _spans(db, iid, "message", mid) if kind == "name"]


def _says_dhruv(db: Any, iid: str, uid: str) -> str:
    """Another message of the sharer's on the idea, saved after the press, with one word of the desk's value alone."""
    _, out = message(db, iid, uid, "We told dhruv to wait at the branch.", seq=3)
    return str(out.masked)


def test_lane_a_c279_f121_the_desk_s_find_stays_whole_beside_a_part_the_person_shows(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    desk, _ = person(db)
    iid = idea(db, code, shared=True)
    words, _, _ = _texts()
    mid, _ = message(db, iid, uid, words, seq=2)
    _show_names(db, iid, mid, uid)
    want = [(0, 14, "patterns", "shown"), (8, 20, "reviewer", "hidden")]

    _press(db, iid, uid, desk)
    assert _names(db, iid, mid) == want
    (desks,) = [d for d in details_for(db, iid, "message", mid) if d["found_by"] == "reviewer"]
    with pytest.raises(HideError) as refused:
        show(db, iid, str(desks["id"]), reason="made_up_example", by=uid)
    assert (refused.value.status, refused.value.code) == (403, "forbidden")

    with db.transaction():
        hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert _names(db, iid, mid) == want

    # No word of the desk's value became a value of its own: another text says "dhruv" alone, and reads as it does on
    # an idea where the desk hid the same value and nobody showed anything.
    plain = idea(db, code, shared=True)
    message(db, plain, uid, words, seq=2)
    _press(db, plain, uid, desk)
    assert _says_dhruv(db, iid, uid) == _says_dhruv(db, plain, uid)


def test_lane_a_c279_a_desk_value_that_starts_before_the_shown_part_hides_more_never_less(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = hdb
    uid, code = person(db)
    desk, _ = person(db)
    iid = idea(db, code, shared=True)
    words = BEFORE.format(folio=made_up()[0])
    with monkeypatch.context() as then:
        then.setattr(detect, "gatekeeper_finds", _quoting("tomsin qarvo"))
        mid, _ = message(db, iid, uid, words, seq=2, gatekeeper=True)
    _show_names(db, iid, mid, uid)
    shown = [(s, e) for s, e, _, state in _names(db, iid, mid) if state == "shown"]
    assert shown == [(7, 19)]  # "tomsin qarvo": it starts inside the desk's place, 0 to 13
    assert detect.value_places(masked_message(db, mid), DESK)

    first, out = message(db, iid, uid, f"{DESK} rang the branch.")
    assert out.masked == f"{DESK} rang the branch."
    desk_hide(db, iid, source_kind="message", source_id=first, start=0, end=len(DESK), by=desk)

    pressed, pressed_spans = masked_message(db, mid), _spans(db, iid, "message", mid)
    assert detect.value_places(pressed, DESK) == []
    assert "vrelka" not in pressed
    assert "tomsin" not in pressed
    assert (0, len(DESK), "name", "reviewer", "hidden") in pressed_spans
    for _ in range(2):
        with db.transaction():
            saved = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False).masked
        assert saved == pressed
        assert _spans(db, iid, "message", mid) == pressed_spans
