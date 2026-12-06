"""BLD-C287 (L-HIDE.rules/7, DEC-103, non-negotiable 4; lane A's finding (a) on BLD-C279) against a migrated test
database: "Hide it" gives every other text on the idea what the next save of that text would give, also where a place
of the value meets a detail already there, as the desk's "Hide this" does since BLD-C279. The step that reads such a
text again now runs in every sweep, not only the desk's.

The case is BLD-C279's, with the assistant in place of the desk. The sharer's first message says "Pandey Dhruv rang the
branch." and the assistant quoted "Pandey Dhruv" as a name when it was saved. Another text on the idea says "Gomathi
pandey dhruv folio …", where the rules hid "Gomathi pandey". The sharer shows "Pandey Dhruv", then hides it again. Before
BLD-C287 "Hide it" left the other place alone, because it met a detail, so "dhruv" stayed readable until that text was
saved again, which hides it.

The assistant is off for every save after the first message's (as on the server at launch). Synthetic values only
(non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from hide import detect, hide_again, hide_message, hide_text, show
from hide.core import details_for
from tests.test_c279_press_whole_db import VALUE, _note, _note_now, _quoting, _spans, _texts
from tests.test_hide_store import hdb, idea, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

REASON = "made_up_example"


@pytest.fixture(autouse=True)
def _the_assistant_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([]))


def _shown_then(db: Any, iid: str, uid: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """The sharer's first message, where the assistant quoted "Pandey Dhruv"; the sharer shows it. Returns its detail."""
    with monkeypatch.context() as then:
        then.setattr(detect, "gatekeeper_finds", _quoting(VALUE))
        first, out = message(db, iid, uid, f"{VALUE} rang the branch.", gatekeeper=True)
    assert VALUE not in out.masked
    (theirs,) = [d for d in details_for(db, iid, "message", first) if d["found_by"] == "gatekeeper"]
    hid = str(theirs["id"])
    show(db, iid, hid, reason=REASON, by=uid)
    return hid


def _now(db: Any, source: str, sid: str) -> str:
    return masked_message(db, sid) if source == "message" else _note_now(db, sid)


def _saved(db: Any, iid: str, source: str, sid: str, words: str, typer: str) -> str:
    """The same text saved again by the person who typed it, the assistant off."""
    if source == "message":
        with db.transaction():
            return str(hide_message(db, iid, words, by=typer, source_id=sid, gatekeeper=False).masked)
    saved, _ = hide_text(db, iid, words, by=typer, source="teamup", source_id=sid)
    return saved


@pytest.mark.parametrize("text", ["a message", "a team-up note"])
def test_bld_c287_hide_it_gives_another_text_what_its_next_save_gives(
    hdb: Any, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    db = hdb
    uid, code = person(db)
    other, other_code = person(db)
    iid = idea(db, code, shared=True)
    words, before, _ = _texts()
    if text == "a message":
        source, typer = "message", uid
        sid, out = message(db, iid, uid, words, seq=2)
        assert out.masked == before
    else:
        source, typer = "teamup", other
        sid, masked = _note(db, iid, other, other_code, words)
        assert masked == before
    hid = _shown_then(db, iid, uid, monkeypatch)
    assert "dhruv" in _now(db, source, sid)  # the place meets "Gomathi pandey", so no sweep has touched it

    hide_again(db, iid, hid, by=uid)
    pressed, pressed_spans = _now(db, source, sid), _spans(db, iid, source, sid)
    assert "dhruv" not in pressed

    assert pressed == _saved(db, iid, source, sid, words, typer)
    assert pressed_spans == _spans(db, iid, source, sid)


def test_bld_c287_hide_it_leaves_a_text_as_it_was_where_the_value_meets_a_part_the_person_shows(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A guard: "Hide it" touches no shown detail (BLD-C264). Where a place of the value meets a part the person shows in
    another text, that text keeps today's way: the part stays shown, and the text is as it was until it is saved again
    (the known limit). Reading it again as the next save does would drop the shown part, because the save keeps a shown
    part beside the desk's value only (`core._beside_shown`): CI run 47698415864 failed the first assertion after the press
    on the code before this guard."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, shared=True)
    words, before, _ = _texts()
    mid, out = message(db, iid, uid, words, seq=2)
    assert out.masked == before
    (part,) = [d for d in details_for(db, iid, "message", mid) if d["kind"] == "name"]
    show(db, iid, str(part["id"]), reason=REASON, by=uid)
    hid = _shown_then(db, iid, uid, monkeypatch)
    then, then_spans = masked_message(db, mid), _spans(db, iid, "message", mid)
    assert (0, 14, "name", "patterns", "shown") in then_spans  # "Gomathi pandey", as the person chose
    assert "dhruv" in then

    hide_again(db, iid, hid, by=uid)
    pressed, pressed_spans = masked_message(db, mid), _spans(db, iid, "message", mid)
    assert (0, 14, "name", "patterns", "shown") in pressed_spans  # still shown, as the person chose
    assert (pressed, pressed_spans) == (then, then_spans)  # as it was, until the text is saved again


def test_bld_c287_hide_it_leaves_a_text_with_a_shown_part_as_it_was_also_where_a_place_meets_a_hidden_part(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lane A's case for the guard: one text with both. A place of the value meets a part the rules hid, and another place
    meets a part the person shows. Reading the text again would read the whole of it and drop the shown part, so the text
    keeps today's way: the shown row stays, and nothing else in the text changes (BLD-C264; lane E, 7 Dec)."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, shared=True)
    # A name in lower case is hidden only in a sentence that holds a detail, so the second sentence has the folio too
    # (CI run 47702720143 failed this setup when it had none).
    first = _texts()[0]
    folio = first.split("folio ")[1].split(" ")[0]
    words = f"{first} Gomathi pandey dhruv folio {folio} rang."
    second = words.index("Gomathi pandey", 1)
    mid, _ = message(db, iid, uid, words, seq=2)
    rows = {int(d["span_start"]): d for d in details_for(db, iid, "message", mid) if d["kind"] == "name"}
    assert sorted(rows) == [0, second]  # the rules hid "Gomathi pandey" at both places: the setup holds
    show(db, iid, str(rows[second]["id"]), reason=REASON, by=uid)  # the person shows the second only
    hid = _shown_then(db, iid, uid, monkeypatch)
    then, then_spans = masked_message(db, mid), _spans(db, iid, "message", mid)
    assert (0, 14, "name", "patterns", "hidden") in then_spans  # the first place of the value meets this
    assert (second, second + 14, "name", "patterns", "shown") in then_spans  # and the second meets this
    assert "dhruv" in then

    hide_again(db, iid, hid, by=uid)
    pressed, pressed_spans = masked_message(db, mid), _spans(db, iid, "message", mid)
    # Still shown, as the person chose, and nothing else changes until the text is saved again.
    assert (second, second + 14, "name", "patterns", "shown") in pressed_spans
    assert (pressed, pressed_spans) == (then, then_spans)
