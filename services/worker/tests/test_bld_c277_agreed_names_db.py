"""BLD-C277 (L-HIDE.detect, L-HIDE.rules/7, non-negotiable 4) against a migrated test database: a name the rules hid first
and the assistant found later, in the same text, is hidden in everyone's texts on the idea, as if the assistant had read the
text first. It is also so when the assistant quotes only "Joshi" of "Sunita Joshi".

The assistant is stood in for: it quotes the words in `said`. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from hide import desk, desk_hide, detect, forget, hide_again, hide_message, recheck, show
from hide.core import details_for
from hide.detect import mask
from tests.test_hide_store import conversation, hdb, idea, made_up, masked_in, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

NAME = "Sunita Joshi"
REASON = "made_up_example"
QUOTES = pytest.mark.parametrize("quote", [NAME, "Joshi", "Sunita", "Mrs Sunita Joshi"])


@pytest.fixture(autouse=True)
def said(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What the assistant quotes from any text that holds it; nothing until a test adds to it."""
    quotes: list[str] = []

    def finds(conn: Any, text: str, scope: str) -> detect.Gate:
        return detect.Gate(
            [detect.Found(s, e, "name", v, "gatekeeper") for v in quotes for s, e in detect.occurrences(text, v)],
            checked=True,
        )  # fmt: skip

    monkeypatch.setattr(detect, "gatekeeper_finds", finds)
    return quotes


def _beside(name: str) -> str:
    return f"Folio {made_up()[0]} belongs to Mrs {name}. The form came back twice."


def _alone(name: str) -> str:
    return f"We told {name} to wait a week."


def _shows(text: str) -> list[str]:
    return [w for w in NAME.split() if w.casefold() in text.casefold()]


def _recheck(db: Any, iid: str, uid: str, mid: str, source: str = "message") -> None:
    recheck.run(db, {"idea_uuid": iid, "source": source, "source_id": mid, "by": uid})


def _save(db: Any, iid: str, uid: str, sid: str, text: str, source: str = "message") -> str:
    with db.transaction():
        return str(hide_message(db, iid, text, by=uid, source=source, source_id=sid, gatekeeper=False).masked)


def _names(db: Any, iid: str, sid: str, source: str = "message") -> list[dict[str, Any]]:
    return [d for d in details_for(db, iid, source, sid) if d["kind"] == "name"]


def _agreed(db: Any, said: list[str], quote: str, **idea_: Any) -> tuple[str, str, str, str]:
    """The rules hide the name in the sharer's message with the assistant off, and the re-check then quotes it. Returns the
    idea, the sharer, a colleague and the message."""
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True, **idea_)
    mid, out = message(db, iid, uid, _beside(NAME))
    assert not _shows(out.masked)
    said.append(quote)
    _recheck(db, iid, uid, mid)
    return iid, uid, other, mid


@QUOTES
def test_bld_c277_a_colleagues_next_text_hides_the_name(hdb: Any, said: list[str], quote: str) -> None:
    iid, _, other, _ = _agreed(hdb, said, quote)
    for text in (_alone(NAME), _alone(NAME.lower()), f"{NAME} rang twice."):
        assert _shows(conversation(hdb, iid, other, text)[1].masked) == [], text
    third, _ = person(hdb)
    assert _shows(conversation(hdb, iid, third, _alone(NAME))[1].masked) == []


@QUOTES
def test_bld_c277_the_persons_own_text_and_its_details_stay_as_they_were(
    hdb: Any, said: list[str], quote: str
) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, shared=True)
    mid, _ = message(db, iid, uid, _beside(NAME))
    copy = masked_message(db, mid)
    (before,) = _names(db, iid, mid)
    said.append(quote)
    _recheck(db, iid, uid, mid)
    held = [d for d in _names(db, iid, mid) if d["id"] == before["id"]]
    assert held == [before]
    if quote != "Mrs Sunita Joshi":  # the title is a find of the assistant's own, as before
        assert masked_message(db, mid) == copy


@pytest.mark.parametrize("quote", [NAME, "Joshi"])
def test_bld_c277_it_hides_no_less_than_with_the_assistant_on_from_the_start(
    hdb: Any, said: list[str], quote: str
) -> None:
    db = hdb
    iid, _, other, _ = _agreed(db, said, quote)
    uid, code = person(db)
    first = idea(db, code, shared=True)
    message(db, first, uid, _beside(NAME), gatekeeper=True)
    for text in (_alone(NAME), "Joshi rang twice.", "Sunita rang twice."):
        now = conversation(db, iid, other, text)[1].masked
        then = conversation(db, first, other, text)[1].masked
        assert set(_shows(now)) <= set(_shows(then)), text


def test_bld_c277_the_part_the_assistant_quoted_is_hidden_by_itself_too(hdb: Any, said: list[str]) -> None:
    """As in r8, where the quote was a detail of its own."""
    iid, uid, other, _ = _agreed(hdb, said, "Joshi")
    assert "Joshi" not in conversation(hdb, iid, other, "Joshi rang twice.")[1].masked
    assert conversation(hdb, iid, other, "Sunita rang twice.")[1].masked == "Sunita rang twice."
    assert "Joshi" not in message(hdb, iid, uid, "Joshi rang twice.", seq=2)[1].masked


@QUOTES
def test_bld_c277_the_re_check_reaches_the_copies_that_exist(hdb: Any, said: list[str], quote: str) -> None:
    """Lane C's point: the re-check searched the idea only for what was new on the text, and the name was not."""
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True, title=f"Refunds for {NAME} are late")
    theirs, out = conversation(db, iid, other, _alone(NAME))
    assert out.masked == _alone(NAME)
    mid, _ = message(db, iid, uid, _beside(NAME))
    assert masked_in(db, "conversation_entries", theirs) == _alone(
        NAME
    )  # the rules' find is the sharer's alone

    said.append(quote)
    _recheck(db, iid, uid, mid)

    assert _shows(masked_in(db, "conversation_entries", theirs)) == []
    title = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
    assert _shows(title) == [] and title.startswith("Refunds for ")


def test_bld_c277_lane_as_story(hdb: Any, said: list[str]) -> None:
    """Seed 35 case 240: the rules hid the name together with another one, then alone in the same text. The assistant quotes
    the surname, and a colleague types the name."""
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    mid, _ = message(db, iid, uid, f"Kiran Raxqzv {NAME} PAN ABCPK1234L, folio 1234567/89.", seq=3)
    words = f"{NAME} rang. We told Farhan Qureshi and {NAME} to wait."
    assert _shows(_save(db, iid, uid, mid, words)) == []
    said.append("Joshi")
    _recheck(db, iid, uid, mid)
    assert _shows(masked_message(db, mid)) == []
    assert _shows(conversation(db, iid, other, _alone(NAME))[1].masked) == []


def test_bld_c277_only_what_the_assistant_quoted_is_looked_for(hdb: Any, said: list[str]) -> None:
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    mid, out = message(db, iid, uid, f"Folio {made_up()[0]} is for {NAME} and Farhan Qureshi.")
    assert "Farhan" not in out.masked and _shows(out.masked) == []
    assert conversation(db, iid, other, _alone(NAME))[1].masked == _alone(NAME)  # the rules alone, as today
    said.append(NAME)
    _recheck(db, iid, uid, mid)
    assert _shows(conversation(db, iid, other, _alone(NAME))[1].masked) == []
    assert conversation(db, iid, other, _alone("Farhan Qureshi"))[1].masked == _alone("Farhan Qureshi")


@pytest.mark.parametrize("quote", [NAME, "Joshi"])
def test_bld_c277_show_it_in_the_persons_text_still_stops_the_carrying(
    hdb: Any, said: list[str], quote: str
) -> None:
    db = hdb
    iid, uid, _, _ = _agreed(db, said, quote)
    second, out = message(db, iid, uid, _alone(NAME), seq=2)
    assert out.masked == _alone(mask("name", NAME))  # one detail, as today
    (detail,) = _names(db, iid, second)
    show(db, iid, str(detail["id"]), reason=REASON, by=uid)
    assert masked_message(db, second) == _alone(NAME)
    assert message(db, iid, uid, f"{NAME} rang twice.", seq=3)[1].masked == f"{NAME} rang twice."
    assert _save(db, iid, uid, second, f"{NAME} called.") == f"{NAME} called."


@pytest.mark.parametrize("quote", [NAME, "Joshi"])
def test_bld_c277_a_colleague_who_shows_the_name_keeps_it_shown(
    hdb: Any, said: list[str], quote: str
) -> None:
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    words = _beside(NAME)
    theirs, _ = conversation(db, iid, other, words)
    (detail,) = _names(db, iid, theirs, "conversation")
    show(db, iid, str(detail["id"]), reason=REASON, by=other)
    mid, _ = message(db, iid, uid, _beside(NAME))
    said.append(quote)
    _recheck(db, iid, uid, mid)
    assert NAME in masked_in(db, "conversation_entries", theirs)
    assert NAME in _save(db, iid, other, theirs, words, "conversation")


@pytest.mark.parametrize("quote", [NAME, "Joshi"])
def test_bld_c277_show_it_on_the_name_itself_ends_it_and_hide_it_starts_it_again(
    hdb: Any, said: list[str], quote: str
) -> None:
    db = hdb
    iid, uid, other, mid = _agreed(db, said, quote)
    hid = str(_names(db, iid, mid)[0]["id"])
    show(db, iid, hid, reason=REASON, by=uid)
    theirs, out = conversation(db, iid, other, _alone(NAME))
    assert out.masked == _alone(NAME)
    hide_again(db, iid, hid, by=uid)
    assert _shows(masked_in(db, "conversation_entries", theirs)) == []
    assert _shows(conversation(db, iid, other, f"{NAME} rang twice.")[1].masked) == []


def test_bld_c277_the_desks_hide_after_show_it_hides_the_quoted_part_too(hdb: Any, said: list[str]) -> None:
    """Lane B's point: what a colleague typed while the name was shown must not stay readable."""
    db = hdb
    iid, uid, other, mid = _agreed(db, said, "Joshi")
    show(db, iid, str(_names(db, iid, mid)[0]["id"]), reason=REASON, by=uid)
    theirs, out = conversation(db, iid, other, "Joshi rang twice.")
    assert out.masked == "Joshi rang twice."
    reviewer, _ = person(db)
    at = masked_message(db, mid).index(NAME)
    desk_hide(db, iid, source_kind="message", source_id=mid, start=at, end=at + len(NAME), by=reviewer)
    assert _shows(masked_message(db, mid)) == []
    assert "Joshi" not in masked_in(db, "conversation_entries", theirs)
    assert "Joshi" not in conversation(db, iid, other, "Joshi rang again.")[1].masked


def test_bld_c277_a_name_both_found_counts_as_the_assistants(hdb: Any, said: list[str]) -> None:
    """For the reader of the idea's files (BLD-B296), which leaves out the names only the rules found."""
    db = hdb
    iid, *_ = _agreed(db, said, NAME)
    assert [(v.value, v.found_by) for v in desk.hidden_now(db, iid).values if v.kind == "name"] == [
        (NAME, "gatekeeper")
    ]


def test_bld_c277_show_it_brings_back_a_colleagues_last_name_and_the_word_beside_it(
    hdb: Any, said: list[str]
) -> None:
    """The price, as with any last name the assistant finds (lane E, 4 Dec): the customer is Sunita Joshi and Meera Joshi is a
    colleague. "Groww" goes because it then stands beside a customer's detail."""
    db = hdb
    iid, _, other, _ = _agreed(db, said, "Joshi")
    colleague, _ = person(db)
    db.execute("UPDATE users SET name = 'Meera Joshi' WHERE id = %s", (colleague,))
    text = "Meera Joshi from ops has the list, and Groww wants a refund."
    theirs, out = conversation(db, iid, other, text)
    assert out.masked == text.replace("Joshi", mask("name", "Joshi")).replace("Groww", mask("name", "Groww"))
    details = _names(db, iid, theirs, "conversation")
    assert len(details) == 2
    for d in details:
        show(db, iid, str(d["id"]), reason=REASON, by=other)
    assert masked_in(db, "conversation_entries", theirs) == text
    _recheck(db, iid, other, theirs, "conversation")
    assert masked_in(db, "conversation_entries", theirs) == text


def test_bld_c277_a_line_made_from_the_words_does_not_hold_the_quoted_part(hdb: Any, said: list[str]) -> None:
    db = hdb
    iid, *_ = _agreed(db, said, "Joshi")
    assert desk.hidden_now(db, iid).masker(lambda: "")("Joshi waits for a refund") == (
        f"{mask('name', 'Joshi')} waits for a refund"
    )


@pytest.mark.parametrize("quote", [NAME, "Joshi"])
def test_bld_c277_a_line_made_from_a_text_that_shows_the_name_holds_it(
    hdb: Any, said: list[str], quote: str
) -> None:
    db = hdb
    iid, uid, _, _ = _agreed(db, said, quote)
    second, _ = message(db, iid, uid, _alone(NAME), seq=2)
    show(db, iid, str(_names(db, iid, second)[0]["id"]), reason=REASON, by=uid)
    line = f"{NAME} waits"
    # Carried into this text and shown there: that opens the lines made from this text, and no others (BLD-C265).
    assert desk.hidden_now(db, iid).masker(lambda: masked_message(db, second))(line) == line
    assert NAME not in desk.hidden_now(db, iid).masker(lambda: "")(line)
    third, _ = message(db, iid, uid, f"{NAME} has folio {made_up()[0]} with us.", seq=3)
    (found,) = _names(db, iid, third)
    show(db, iid, str(found["id"]), reason=REASON, by=uid)
    # Found in that text by itself, and shown: that opens every line.
    assert desk.hidden_now(db, iid).masker(lambda: "")(line) == line


def test_bld_c277_it_goes_with_the_text_it_was_found_in(hdb: Any, said: list[str]) -> None:
    db = hdb
    iid, _, other, mid = _agreed(db, said, "Joshi")
    with db.transaction():
        forget(db, iid, source="message", source_id=mid)
        db.execute("DELETE FROM idea_messages WHERE id = %s", (mid,))
    assert conversation(db, iid, other, _alone(NAME))[1].masked == _alone(NAME)


def test_bld_c277_it_stays_while_a_text_still_holds_the_name(hdb: Any, said: list[str]) -> None:
    """In r8 each text that held the quote had a detail of its own for it: one text edited away did not open the rest."""
    db = hdb
    iid, uid, other, mid = _agreed(db, said, "Joshi")
    message(db, iid, uid, _alone(NAME), seq=2)
    _save(db, iid, uid, mid, "The form came back twice.")
    assert _shows(conversation(db, iid, other, _alone(NAME))[1].masked) == []


def test_bld_c277_it_stays_when_the_text_is_saved_again_and_when_only_the_quote_is_left(
    hdb: Any, said: list[str]
) -> None:
    db = hdb
    iid, uid, other, mid = _agreed(db, said, "Joshi")
    said.clear()
    assert _shows(_save(db, iid, uid, mid, _beside(NAME))) == []
    assert _shows(conversation(db, iid, other, _alone(NAME))[1].masked) == []
    assert "Joshi" not in _save(db, iid, uid, mid, "Joshi rang twice.")
    third, _ = person(db)
    assert "Joshi" not in conversation(db, iid, third, "Joshi came twice.")[1].masked


def test_bld_c277_the_audit_row_is_ids_and_numbers_and_is_written_once(hdb: Any, said: list[str]) -> None:
    db = hdb
    iid, uid, _, mid = _agreed(db, said, "Joshi")
    _recheck(db, iid, uid, mid)
    _save(db, iid, uid, mid, _beside(NAME))
    (detail,) = _names(db, iid, mid)
    rows = db.execute(
        "SELECT actor, after FROM audit_log WHERE entity = %s AND action = 'hide.also_found'",
        (f"idea:{iid}",),
    ).fetchall()
    assert [(r["actor"], r["after"]) for r in rows] == [
        (f"user:{uid}", {"hidden_id": str(detail["id"]), "kind": "name", "start": 7, "end": 12})
    ]
