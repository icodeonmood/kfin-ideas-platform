"""BLD-C272 (L-HIDE.detect, L-HIDE.rules/7, non-negotiable 4) against a migrated test database: when the rules find a name
together with the place or the name before it, the idea's other texts are searched for the name alone too, as r8 did.

Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from hide import backfill, desk, detect, hide_again, recheck, show
from hide.core import details_for
from hide.detect import mask
from tests.test_bld_f121_masked_copies_db import a_file, name_of
from tests.test_hide_store import conversation, hdb, idea, masked_in, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

NAME = "Sunita Joshi"
READ = f"Jaipur {NAME}"  # what the name model reads with the number after it
WORDS = f"{READ} 6230017121."
ALONE = f"We told {NAME} to wait a week."
HIDDEN = f"We told {mask('name', NAME)} to wait a week."
PLACE = "The Jaipur branch called twice."


@pytest.fixture(autouse=True)
def _the_gatekeeper_finds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([], checked=True))


def _title(db: Any, iid: str) -> str:
    return str(db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"])


def _show_name(db: Any, iid: str, uid: str, mid: str) -> str:
    """The person shows the name in this message. Returns the detail's id."""
    (detail,) = [d for d in details_for(db, iid, "message", mid) if d["kind"] == "name"]
    show(db, iid, str(detail["id"]), reason="made_up_example", by=uid)
    return str(detail["id"])


def _stored_before(db: Any, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str, str, str]:
    """An idea whose texts were stored when the rules did not find the name. Returns the idea, the message with the phone, and
    a colleague's two conversation texts."""
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True, title=f"{NAME} waits for the statement")
    with monkeypatch.context() as before:
        before.setattr(detect, "people_in", lambda conn, text, d=None: [])
        mid, _ = message(db, iid, uid, WORDS)
        theirs, _ = conversation(db, iid, other, ALONE)
        place, _ = conversation(db, iid, other, PLACE)
    assert NAME in masked_message(db, mid) and NAME in masked_in(db, "conversation_entries", theirs)
    return iid, mid, theirs, place


@pytest.mark.parametrize("again", ["the names pass", "the re-check"])
def test_bld_c272_the_name_alone_is_hidden_in_the_ideas_other_texts(
    hdb: Any, monkeypatch: pytest.MonkeyPatch, again: str
) -> None:
    db = hdb
    iid, mid, theirs, place = _stored_before(db, monkeypatch)
    if again == "the names pass":
        backfill.run(db, {"ideas": [iid]})
    else:
        by = str(
            db.execute(
                "SELECT owner_user_id AS u FROM idea_words_sealed WHERE source_id = %s", (mid,)
            ).fetchone()["u"]
        )
        recheck.run(db, {"idea_uuid": iid, "source": "message", "source_id": mid, "by": by})

    assert masked_message(db, mid) == f"{mask('name', READ)} {mask('phone', '6230017121')}."
    assert masked_in(db, "conversation_entries", theirs) == HIDDEN
    assert _title(db, iid) == f"{mask('name', NAME)} waits for the statement"
    assert masked_in(db, "conversation_entries", place) == PLACE
    row = [d for d in details_for(db, iid, "conversation", theirs) if d["kind"] == "name"]
    assert [(d["masked"], d["found_by"], d["state"]) for d in row] == [
        (mask("name", NAME), "patterns", "hidden")
    ]


def test_bld_c272_the_name_alone_is_hidden_in_the_persons_next_message(hdb: Any) -> None:
    """As BLD-C265 carries a name the rules found, and only into the person's own texts."""
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    message(db, iid, uid, WORDS)
    assert message(db, iid, uid, ALONE, seq=2)[1].masked == HIDDEN
    assert message(db, iid, uid, PLACE, seq=3)[1].masked == PLACE
    _, theirs = conversation(db, iid, other, ALONE)
    assert theirs.masked == ALONE


def test_bld_c272_the_name_alone_is_hidden_in_the_same_text_on_its_next_save(hdb: Any) -> None:
    """As a name the rules found alone is: what a text hides is looked for in all of it (BLD-C252)."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    words = f"{WORDS} {ALONE}"
    mid, _ = message(db, iid, uid, words)
    again = recheck.run
    again(db, {"idea_uuid": iid, "source": "message", "source_id": mid, "by": uid})
    assert masked_message(db, mid) == f"{mask('name', READ)} {mask('phone', '6230017121')}. {HIDDEN}"


def test_bld_c272_a_title_made_from_the_words_does_not_hold_the_name(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    message(db, iid, uid, WORDS)
    hide = desk.hidden_now(db, iid).masker(lambda: "")
    assert hide(f"{NAME} waits") == f"{mask('name', NAME)} waits"
    assert hide("Jaipur waits") == "Jaipur waits"


def test_bld_c272_hide_it_reaches_the_name_alone(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, shared=True)
    mid, _ = message(db, iid, uid, WORDS)
    detail = _show_name(db, iid, uid, mid)
    db.execute("UPDATE ideas SET title = %s WHERE id = %s", (f"{NAME} waits", iid))
    hide_again(db, iid, detail, by=uid)
    assert _title(db, iid) == f"{mask('name', NAME)} waits"


@pytest.mark.parametrize(("before", "name"), [("Jaipur", NAME), ("Kiran Raxqzv", "Asha Farhan Qureshi")])
def test_bld_c272_a_name_the_person_shows_stays_shown(hdb: Any, before: str, name: str) -> None:
    """They showed it in one message. The longer name in another does not hide it there again, nor a part of it ("Farhan
    Qureshi"): not in the copies made from their words, not at "Hide it", not in their next message."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, title=f"{name} waits")
    shown, _ = message(db, iid, uid, f"Folio 1234567/89 belongs to {name}.")
    _show_name(db, iid, uid, shown)
    mid, _ = message(db, iid, uid, f"{before} {name} 6230017121.", seq=2)
    detail = _show_name(db, iid, uid, mid)
    hide_again(db, iid, detail, by=uid)
    backfill.run(db, {"ideas": [iid]})

    assert masked_message(db, mid) == f"{mask('name', f'{before} {name}')} {mask('phone', '6230017121')}."
    assert name in masked_message(db, shown)
    assert _title(db, iid) == f"{name} waits"
    alone = f"We told {name} to wait a week."
    assert message(db, iid, uid, alone, seq=3)[1].masked == alone
    assert desk.hidden_now(db, iid).masker(lambda: "")(f"{name} waits") == f"{name} waits"


@pytest.mark.parametrize("shows", [False, True])
def test_bld_c272_the_pass_finds_the_name_in_a_files_name(hdb: Any, shows: bool) -> None:
    """The whole value is no name in our tables, so the pass looked for it nowhere else (BLD-F121)."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, title=f"{NAME} waits")
    if shows:
        mid, _ = message(db, iid, uid, f"Folio 1234567/89 belongs to {NAME}.")
        _show_name(db, iid, uid, mid)
    att = a_file(db, iid, uid, code, f"{READ} 6230017121.pdf", hide=False)
    backfill.run(db, {"ideas": [iid]})
    assert name_of(db, att) == f"{mask('name', READ)} {mask('phone', '6230017121')}.pdf"
    assert _title(db, iid) == f"{NAME if shows else mask('name', NAME)} waits"
