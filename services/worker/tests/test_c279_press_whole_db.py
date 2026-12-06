"""BLD-C279 (L-HIDE.rules/7, DEC-103, non-negotiable 4) against a migrated test database: the review desk's "Hide this"
gives every other text on the idea what the next save of that text would give, also where part of the value is hidden
already.

Lane A's case: the desk hides "Pandey Dhruv" in one message. Another text on the idea says "Gomathi pandey dhruv folio
…", where the rules hid "Gomathi pandey". The press left that place alone because it met a detail, so "dhruv" stayed
readable until the text was saved again. The same text saved again hides "pandey dhruv" whole and "Gomathi" beside it.

The gatekeeper is off (the assistant off, as on the server at launch). Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from hide import desk_hide, hide_message, hide_text
from hide.core import details_for
from hide.detect import mask
from onepc.context import open_text, seal_text
from tests.test_hide_store import hdb, idea, made_up, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

VALUE = "Pandey Dhruv"


def _texts() -> tuple[str, str, str]:
    """The words, what the rules alone give them, and what they give with "Pandey Dhruv" hidden by the desk."""
    folio = made_up()[0]
    words = f"Gomathi pandey dhruv folio {folio} is late."
    before = f"{mask('name', 'Gomathi pandey')} dhruv folio {mask('folio', folio)} is late."
    after = f"{mask('name', 'Gomathi')} {mask('name', 'pandey dhruv')} folio {mask('folio', folio)} is late."
    return words, before, after


def _press(db: Any, iid: str, uid: str, desk: str) -> None:
    """The desk hides "Pandey Dhruv" in the sharer's first message, where no rule found it."""
    first, out = message(db, iid, uid, f"{VALUE} rang the branch.")
    assert out.masked == f"{VALUE} rang the branch."
    at = masked_message(db, first).index(VALUE)
    desk_hide(db, iid, source_kind="message", source_id=first, start=at, end=at + len(VALUE), by=desk)


def _spans(db: Any, iid: str, source: str, source_id: str) -> list[tuple[int, int, str, str, str]]:
    return sorted(
        (int(d["span_start"]), int(d["span_end"]), d["kind"], d["found_by"], d["state"])
        for d in details_for(db, iid, source, source_id)
    )


def test_bld_c279_the_press_gives_a_message_what_its_next_save_gives(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    desk, _ = person(db)
    iid = idea(db, code, shared=True)
    words, before, after = _texts()
    mid, out = message(db, iid, uid, words, seq=2)
    assert out.masked == before

    _press(db, iid, uid, desk)
    pressed, pressed_spans = masked_message(db, mid), _spans(db, iid, "message", mid)
    assert "dhruv" not in pressed

    with db.transaction():
        saved = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert pressed == saved.masked == after
    assert pressed_spans == _spans(db, iid, "message", mid)


def test_bld_c279_the_press_gives_a_team_up_note_what_its_next_save_gives(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    other, other_code = person(db)
    desk, _ = person(db)
    iid = idea(db, code, shared=True)
    words, before, after = _texts()
    rid = str(uuid.uuid4())
    masked, _ = hide_text(db, iid, words, by=other, source="teamup", source_id=rid)
    assert masked == before
    db.execute(
        "INSERT INTO teamup_requests (id, idea_uuid, from_code, note_encrypted, state, sent_at) "
        "VALUES (%s, %s, %s, %s, 'sent', now())",
        (rid, iid, other_code, seal_text("teamup_requests", "note_encrypted", rid, masked)),
    )

    _press(db, iid, uid, desk)
    row = db.execute("SELECT note_encrypted FROM teamup_requests WHERE id = %s", (rid,)).fetchone()
    pressed = open_text("teamup_requests", "note_encrypted", rid, row["note_encrypted"])
    pressed_spans = _spans(db, iid, "teamup", rid)
    assert pressed is not None and "dhruv" not in pressed

    saved, _ = hide_text(db, iid, words, by=other, source="teamup", source_id=rid)
    assert pressed == saved == after
    assert pressed_spans == _spans(db, iid, "teamup", rid)
