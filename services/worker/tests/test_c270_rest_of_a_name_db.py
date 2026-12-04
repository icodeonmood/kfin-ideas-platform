"""BLD-C270 (L-HIDE.detect, non-negotiable 4) against a migrated test database: when a part of a customer's name is hidden,
the rest of it is hidden with it, in the copy everyone else reads, in a text stored before this, and in the person's list,
where "Show it" works on it as on any other detail.

The gatekeeper is stood in for: it quotes one word of the name. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from hide import backfill, desk_hide, detect, hide_message, recheck, show
from hide.core import details_for
from hide.detect import mask
from tests.test_hide_store import conversation, hdb, idea, made_up, masked_in, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

WORDS = "We told Sunita Joshi to wait a week."
HIDDEN = f"We told {mask('name', 'Sunita')} {mask('name', 'Joshi')} to wait a week."


@pytest.fixture(autouse=True)
def _the_gatekeeper_quotes_the_surname(monkeypatch: pytest.MonkeyPatch) -> None:
    def quotes(conn: Any, text: str, scope: str) -> detect.Gate:
        found = [
            detect.Found(s, e, "name", "Joshi", "gatekeeper") for s, e in detect.occurrences(text, "Joshi")
        ]
        return detect.Gate(found, checked=True)

    monkeypatch.setattr(detect, "gatekeeper_finds", quotes)


def _names(db: Any, iid: str, mid: str) -> list[tuple[str, str, str]]:
    return [(d["masked"], d["found_by"], d["state"]) for d in details_for(db, iid, "message", mid)]


def test_bld_c270_others_read_no_part_of_the_name(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    mid, out = message(db, iid, uid, WORDS, gatekeeper=True)
    assert out.masked == HIDDEN
    assert sorted(_names(db, iid, mid)) == sorted(
        [(mask("name", "Sunita"), "patterns", "hidden"), (mask("name", "Joshi"), "gatekeeper", "hidden")]
    )


def test_bld_c270_show_it_on_the_rest_holds_on_the_next_save(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    mid, _ = message(db, iid, uid, WORDS, gatekeeper=True)
    (rest,) = [d for d in details_for(db, iid, "message", mid) if d["found_by"] == "patterns"]
    show(db, iid, str(rest["id"]), reason="made_up_example", by=uid)
    with db.transaction():
        out = hide_message(db, iid, WORDS, by=uid, source_id=mid, gatekeeper=True)
    assert out.masked == f"We told Sunita {mask('name', 'Joshi')} to wait a week."


@pytest.mark.parametrize("again", ["the names pass", "the re-check"])
def test_bld_c270_a_text_stored_before_is_mended(
    hdb: Any, monkeypatch: pytest.MonkeyPatch, again: str
) -> None:
    """The pass runs with the assistant left out: what it found here before is known on the idea."""
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    with monkeypatch.context() as before:  # the name that ran into the quote was dropped whole
        before.setattr(detect, "people_in", lambda conn, text, d=None: [])
        mid, out = message(db, iid, uid, WORDS, gatekeeper=True)
        theirs, _ = conversation(db, iid, other, WORDS)
    half = f"We told Sunita {mask('name', 'Joshi')} to wait a week."
    assert (out.masked, masked_in(db, "conversation_entries", theirs)) == (half, half)

    if again == "the names pass":
        backfill.run(db, {"ideas": [iid]})
        assert masked_in(db, "conversation_entries", theirs) == HIDDEN
    else:
        recheck.run(db, {"idea_uuid": iid, "source": "message", "source_id": mid, "by": uid})
    assert masked_message(db, mid) == HIDDEN


def test_bld_c270_with_the_assistant_off_a_word_the_desk_hid_does_not_keep_a_name_readable(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name model reads "Kiran Raxqzv Axis Bank" as one name. With "Bank" hidden on the idea, it was dropped whole, and
    the customer's name beside the folio stayed readable."""
    db = hdb
    folio = made_up()[0]
    uid, code = person(db)
    desk, _ = person(db)
    iid = idea(db, code, shared=True)
    first, _ = message(db, iid, uid, "The Bank replied on Monday.")
    words = masked_message(db, first)
    at = words.index("Bank")
    desk_hide(db, iid, source_kind="message", source_id=first, start=at, end=at + 4, by=desk)
    _, out = message(db, iid, uid, f"Kiran Raxqzv Axis Bank folio {folio}.", seq=2)
    assert "Kiran" not in out.masked and "Raxqzv" not in out.masked
    assert folio not in out.masked
