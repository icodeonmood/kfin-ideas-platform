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

from hide import desk_hide, detect, hide_message, hide_text, show
from hide.core import details_for
from hide.detect import mask
from onepc.context import open_text, seal_text
from tests.test_hide_store import hdb, idea, made_up, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

VALUE = "Pandey Dhruv"


@pytest.fixture(autouse=True)
def _the_assistant_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([]))


def _quoting(quote: str) -> Any:
    """The assistant, as it was when a text was saved: it quotes `quote` as a name."""

    def finds(conn: Any, text: str, scope: str) -> detect.Gate:
        places = detect.occurrences(text, quote)
        return detect.Gate(
            [detect.Found(s, e, "name", text[s:e], "gatekeeper") for s, e in places], checked=True
        )

    return finds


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


def _note(db: Any, iid: str, other: str, other_code: str, words: str) -> tuple[str, str]:
    """A team-up note on the idea, as lane F's request stores it: its id and the copy the idea's people read."""
    rid = str(uuid.uuid4())
    masked, _ = hide_text(db, iid, words, by=other, source="teamup", source_id=rid)
    db.execute(
        "INSERT INTO teamup_requests (id, idea_uuid, from_code, note_encrypted, state, sent_at) "
        "VALUES (%s, %s, %s, %s, 'sent', now())",
        (rid, iid, other_code, seal_text("teamup_requests", "note_encrypted", rid, masked)),
    )
    return rid, masked


def _note_now(db: Any, rid: str) -> str:
    row = db.execute("SELECT note_encrypted FROM teamup_requests WHERE id = %s", (rid,)).fetchone()
    text = open_text("teamup_requests", "note_encrypted", rid, row["note_encrypted"])
    assert text is not None
    return text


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
    rid, masked = _note(db, iid, other, other_code, words)
    assert masked == before

    _press(db, iid, uid, desk)
    pressed, pressed_spans = _note_now(db, rid), _spans(db, iid, "teamup", rid)
    assert "dhruv" not in pressed

    saved, _ = hide_text(db, iid, words, by=other, source="teamup", source_id=rid)
    assert pressed == saved == after
    assert pressed_spans == _spans(db, iid, "teamup", rid)


# ---- what is in the way: the assistant's detail, a part the person shows ---------------------------------------------

AIDED = "zorvex pandey dhruv folio {folio} is late."  # the rules find no name here; the assistant quotes "zorvex pandey"


@pytest.mark.parametrize("text", ["a message", "a team-up note"])
def test_bld_c279_the_press_gives_what_the_next_save_gives_with_the_assistant_s_detail_in_the_way(
    hdb: Any, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    """The assistant was on when the text was saved, and off at the press and at the next save, as at launch."""
    db = hdb
    uid, code = person(db)
    other, other_code = person(db)
    desk, _ = person(db)
    iid = idea(db, code, shared=True)
    folio = made_up()[0]
    words = AIDED.format(folio=folio)
    with monkeypatch.context() as then:
        then.setattr(detect, "gatekeeper_finds", _quoting("zorvex pandey"))
        if text == "a message":
            source, sid = "message", message(db, iid, uid, words, seq=2, gatekeeper=True)[0]
            stored = masked_message(db, sid)
        else:
            source, (sid, stored) = "teamup", _note(db, iid, other, other_code, words)
    assert stored == f"{mask('name', 'zorvex pandey')} dhruv folio {mask('folio', folio)} is late."

    _press(db, iid, uid, desk)
    pressed = masked_message(db, sid) if source == "message" else _note_now(db, sid)
    pressed_spans = _spans(db, iid, source, sid)
    assert "dhruv" not in pressed

    if source == "message":
        with db.transaction():
            saved = hide_message(db, iid, words, by=uid, source_id=sid, gatekeeper=False).masked
    else:
        saved, _ = hide_text(db, iid, words, by=other, source="teamup", source_id=sid)
    assert pressed == saved
    assert pressed_spans == _spans(db, iid, source, sid)


def test_bld_c279_a_part_the_person_shows_stays_shown_and_the_rest_of_the_desk_s_name_is_hidden(
    hdb: Any,
) -> None:
    """Lane E, 5 Dec: where the desk's value meets a part that the person chose to show, the shown part stays and the rest
    of the name is hidden, at the press and at the next save."""
    db = hdb
    uid, code = person(db)
    desk, _ = person(db)
    iid = idea(db, code, shared=True)
    words, before, _ = _texts()
    folio = words.split()[4]
    mid, out = message(db, iid, uid, words, seq=2)
    assert out.masked == before
    (theirs,) = [d for d in details_for(db, iid, "message", mid) if d["kind"] == "name"]
    show(db, iid, str(theirs["id"]), reason="made_up_example", by=uid)

    _press(db, iid, uid, desk)
    # The desk's value keeps its row; the copy masks what is left of it after the shown part, as BLD-F121 does.
    rest = f"Gomathi pandey{mask('name', 'pandey dhruv')} folio {mask('folio', folio)} is late."
    pressed, pressed_spans = masked_message(db, mid), _spans(db, iid, "message", mid)
    assert pressed == rest
    assert (0, 14, "name", "patterns", "shown") in pressed_spans
    assert (8, 20, "name", "reviewer", "hidden") in pressed_spans

    with db.transaction():
        saved = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert saved.masked == rest
    assert pressed_spans == _spans(db, iid, "message", mid)


@pytest.mark.parametrize(
    "words",
    ["Gomathi pandey dhruv folio {folio} is late.", "Gomathi Pandey Dhruv folio {folio} is late."],
    ids=["a part of it shown", "all of it inside a name shown"],
)
def test_bld_c279_the_desk_s_value_itself_never_shows_after_the_press_or_a_save(hdb: Any, words: str) -> None:
    """Lane E, 6 Dec: keeping a part the person shows lets more be read than the save did before, so the desk's value itself
    never shows, in the copy the press makes nor after any save, also where the person shows the name next to it or around
    it. A name shown around the whole of it is hidden with it, as before."""
    db = hdb
    uid, code = person(db)
    desk, _ = person(db)
    iid = idea(db, code, shared=True)
    text = words.format(folio=made_up()[0])
    mid, _ = message(db, iid, uid, text, seq=2)
    for d in details_for(db, iid, "message", mid):
        if d["kind"] == "name":
            show(db, iid, str(d["id"]), reason="made_up_example", by=uid)
    assert detect.value_places(masked_message(db, mid), VALUE)

    _press(db, iid, uid, desk)
    pressed = masked_message(db, mid)
    assert detect.value_places(pressed, VALUE) == []
    for _ in range(2):
        with db.transaction():
            saved = hide_message(db, iid, text, by=uid, source_id=mid, gatekeeper=False).masked
        assert detect.value_places(saved, VALUE) == []
        assert saved == pressed


def test_bld_c279_a_part_the_person_shows_is_hidden_when_the_desk_hides_that_same_value(hdb: Any) -> None:
    """The rule for a shown part is the one we have: the desk hiding that same value hides it again. A guard: true before
    BLD-C279, and it stays so."""
    db = hdb
    uid, code = person(db)
    desk, _ = person(db)
    iid = idea(db, code, shared=True)
    words, before, _ = _texts()
    mid, _ = message(db, iid, uid, words, seq=2)
    (theirs,) = [d for d in details_for(db, iid, "message", mid) if d["kind"] == "name"]
    show(db, iid, str(theirs["id"]), reason="made_up_example", by=uid)
    assert masked_message(db, mid).startswith("Gomathi pandey dhruv")
    desk_hide(db, iid, source_kind="message", source_id=mid, start=0, end=14, by=desk)

    pressed, pressed_spans = masked_message(db, mid), _spans(db, iid, "message", mid)
    assert pressed == before
    with db.transaction():
        saved = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert pressed == saved.masked
    assert pressed_spans == _spans(db, iid, "message", mid)


# ---- part 2: a message typed over -----------------------------------------------------------------------------------

# Lane A's typed-over misses (next_mix.py, seed 10145, 6 Dec; made-up names from our tables and made-up words): the old
# words, the new words, and the name r8 hid whole in the new words, which main left readable.
TYPED_OVER = [
    ("Nitin smita Syiemlieh Salma 8789483110", "Nitin", "Nitin"),
    (
        "Khedkar Nilesh Natwarlal Vikas Elumalai maity anurag Chopra Vikram Pervin Agarwal Ahmed 6923621659",
        "Ahmed",
        "Ahmed",
    ),
    (
        "ABCPK8283L Sharmila Olvenu Mehmood Rathod Selin Branch Dsouza Shanthakumar Jinal Sahil, Nominee with.",
        "We told Sahil to wait.",
        "Sahil",
    ),
    (
        "Bhagwat Parthapratim Thimqa 9770924330 Subhamoy Ramegowda Reshma Vrontka. Aarya Goel Subramanian Samareshlate "
        "again.",
        "Reshma Vrontka rang again about it.",
        "Reshma Vrontka",
    ),
    (
        "Abhay Dsouza folio 7461692/23 Mukesh ilqamba sudhanshu Pegu Raxqzv",
        "We told Pegu Raxqzv to wait.",
        "Pegu Raxqzv",
    ),
    (
        "zulfiqar borse 7922664278 Moidu Parwez Meera Vrontka Simanta Agnes Surendran late again",
        "The form of Meera Vrontka is late",
        "Meera Vrontka",
    ),
]


@pytest.mark.parametrize(("old", "new", "name"), TYPED_OVER, ids=[n for _, _, n in TYPED_OVER])
def test_bld_c279_a_name_of_the_old_words_is_hidden_whole_in_the_words_typed_over_them(
    hdb: Any, old: str, new: str, name: str
) -> None:
    """The customers typed in a row are one longer value now, and the first name or the name with a made-up word in it, said
    alone in the new words, was not looked for. The old words are read again with the first tables, as r8 read them."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    mid, out = message(db, iid, uid, old)
    assert name.split()[0] not in out.masked

    with db.transaction():
        again = hide_message(db, iid, new, by=uid, source_id=mid, gatekeeper=False)
    for word in name.split():
        assert word not in again.masked


def test_bld_c279_a_name_the_person_shows_in_the_old_words_stays_readable_in_the_new(hdb: Any) -> None:
    """Only a name that meets a detail still hidden in the old words is looked for. A guard: true before BLD-C279."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    old, new, name = TYPED_OVER[0]
    mid, _ = message(db, iid, uid, old)
    for d in details_for(db, iid, "message", mid):
        if d["kind"] == "name":
            show(db, iid, str(d["id"]), reason="made_up_example", by=uid)

    with db.transaction():
        again = hide_message(db, iid, new, by=uid, source_id=mid, gatekeeper=False)
    assert again.masked == name
