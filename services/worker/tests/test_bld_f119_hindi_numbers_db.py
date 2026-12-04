"""BLD-F119 against a migrated test database: a number written in Hindi goes to the model as a tag with the assistant
on, and hides with it off (L-HIDE.detect, DEC-103, non-negotiables 2 and 4); the gateway refuses one that is not tagged;
the stored-words pass hides in texts written under r8 what r8's rules missed, with no model call, once; and "Hide it"
and the desk's "Hide this" reach one number in both kinds of digits. Numbers are made up for each test."""

from __future__ import annotations

from typing import Any

import pytest

from gateway import core as gateway_core
from gateway.routes import FakeRoute
from hide import backfill, desk_hide, hide_again, show
from hide import detect as hide_detect
from hide.core import own_words, scope_for
from hide.detect import mask
from pii import tagger, vault
from pii.patterns import scan
from pii.vectors import in_script
from tests import helpers
from tests.test_bld_f119_hindi_numbers import digits, r8_rules
from tests.test_hide_store import (
    conversation,
    count,
    hdb,
    idea,
    made_up,
    masked_in,
    masked_message,
    message,
    person,
)

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name


def folio_beside_a_hindi_word() -> tuple[str, str, str]:
    """(the text, the number in it, its mask)."""
    folio = f"{digits(7)}/89"
    return f"फोलियो {folio} में SIP अटकी है", folio, "Folio ••••89"


def phone_in_hindi_digits() -> tuple[str, str, str]:
    phone = in_script(digits(8, "6789") + "10")
    return f"{phone} पर फोन करने पर कोई नहीं उठाता", phone, "Phone ••••१०"


WRITTEN = pytest.mark.parametrize("written", [folio_beside_a_hindi_word, phone_in_hindi_digits])


class Spy(FakeRoute):
    """The fake model, keeping what it was sent."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    def call(self, spec: Any, system: str, messages: list[dict[str, Any]], inputs: dict[str, Any]) -> Any:
        self.sent.append(str(messages))
        return super().call(spec, system, messages, inputs)


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Spy:
    spy = Spy()
    monkeypatch.setattr(gateway_core, "get_route", lambda: spy)
    return spy


@pytest.fixture
def off(hdb: Any) -> Any:
    from core import killswitch

    hdb.execute("UPDATE kill_switches SET state = 'off' WHERE name = 'ai.all'")
    killswitch.clear_cache()
    yield hdb
    hdb.execute("UPDATE kill_switches SET state = 'on' WHERE name = 'ai.all'")
    killswitch.clear_cache()


def calls(db: Any, iid: str) -> int:
    return count(db, "SELECT count(*) AS n FROM llm_calls WHERE ref_id = %s", scope_for(iid))


# ---- as it is written ------------------------------------------------------------------------------------------


@WRITTEN
def test_bld_f119_nn2_with_the_assistant_on_the_model_sees_a_tag(hdb: Any, model: Spy, written: Any) -> None:
    db = hdb
    text, value, mask = written()
    uid, code = person(db)
    iid = idea(db, code)
    mid, out = message(db, iid, uid, text, gatekeeper=True)
    assert len(model.sent) == 1 and value not in model.sent[0]  # asked, not refused by the leak check
    assert "[[FOLIO_NUMBER_1]]" in model.sent[0] or "[[PHONE_1]]" in model.sent[0]
    assert out.masked == text.replace(value, mask) == masked_message(db, mid)
    assert own_words(db, "message", mid, idea_uuid=iid) == text  # their own digits, for them alone
    assert value in {v for _, v in vault.mapping(db, scope_for(iid)).values()}
    assert helpers.tables_containing(db, value) == []


@WRITTEN
def test_bld_f119_nn4_with_the_assistant_off_it_hides_the_same(off: Any, written: Any) -> None:
    db = off
    text, value, mask = written()
    uid, code = person(db)
    iid = idea(db, code)
    mid, _ = message(db, iid, uid, text, gatekeeper=True)
    assert masked_message(db, mid) == text.replace(value, mask)
    assert calls(db, iid) == 0 and helpers.tables_containing(db, value) == []


@WRITTEN
def test_bld_f119_nn2_the_gateway_refuses_one_that_is_not_tagged(
    hdb: Any, model: Spy, monkeypatch: pytest.MonkeyPatch, written: Any
) -> None:
    """The leak check reads the same rules as the tagger, so it stops what the tagger would ever miss."""
    db = hdb
    text, _, _ = written()
    _, code = person(db)
    scope = scope_for(idea(db, code))
    monkeypatch.setattr(tagger, "detect", lambda *_a, **_k: [])
    with pytest.raises(gateway_core.LeakAbort):
        gateway_core.run_agent(
            "gatekeeper", {"mode": "submission", "submission": {"text": text}}, scope, conn=db
        )
    assert model.sent == []


# ---- the stored-words pass ---------------------------------------------------------------------------------------


@pytest.fixture
def r8(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Hiding with r8's rules, until `undo`."""
    rules = r8_rules()
    monkeypatch.setattr(hide_detect, "scan", lambda text, **kw: scan(text, rules=rules, **kw))
    return monkeypatch


@WRITTEN
def test_bld_f119_the_pass_hides_a_number_r8_left_in_every_copy_once(
    off: Any, r8: pytest.MonkeyPatch, written: Any
) -> None:
    """A text with a number and no name, and a title made from it. Run with the assistant off, as on the server."""
    db = off
    text, value, mask = written()
    uid, code = person(db)
    iid = idea(db, code, title=f"निवेशक का {value} अटका है")
    first, _ = message(db, iid, uid, text)
    assert masked_message(db, first) == text  # r8 left it
    r8.undo()

    out = backfill.run(db, {"ideas": [iid]})

    assert out["texts"] == 1 and out["details"] == 1 and out["other_copies"] >= 1
    assert masked_message(db, first) == text.replace(value, mask)
    title = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
    assert title == f"निवेशक का {mask} अटका है"
    assert own_words(db, "message", first, idea_uuid=iid) == text
    assert calls(db, iid) == 0 and helpers.tables_containing(db, value) == []

    assert backfill.run(db, {"ideas": [iid]}) == {"texts": 1, "details": 0, "other_copies": 0}
    assert masked_message(db, first) == text.replace(value, mask)


def test_bld_f119_the_pass_leaves_a_number_the_person_chose_to_show(off: Any, r8: pytest.MonkeyPatch) -> None:
    db = off
    folio = made_up()[0]
    text, phone, mask = phone_in_hindi_digits()
    uid, code = person(db)
    iid = idea(db, code)
    mid, out = message(db, iid, uid, f"Folio {folio} is an example. {text}")
    (shown,) = out.details  # r8 hid the folio and not the phone
    show(db, iid, shown["id"], reason="made_up_example", by=uid)
    r8.undo()

    assert backfill.run(db, {"ideas": [iid]})["details"] == 1

    assert masked_message(db, mid) == f"Folio {folio} is an example. {text.replace(phone, mask)}"
    row = db.execute("SELECT state, reason FROM hidden_details WHERE id = %s", (shown["id"],)).fetchone()
    assert (row["state"], row["reason"]) == ("shown", "made_up_example")
    assert backfill.run(db, {"ideas": [iid]}) == {"texts": 1, "details": 0, "other_copies": 0}


# ---- "Hide it" and "Hide this" ------------------------------------------------------------------------------------

EITHER_WAY = pytest.mark.parametrize("typed_in_hindi", [True, False])


@EITHER_WAY
def test_bld_f119_hide_it_reaches_the_number_in_the_other_digits(hdb: Any, typed_in_hindi: bool) -> None:
    """Typed in one kind of digits, shown, and carried into the title and a part in both kinds. The person's other
    message has it in the other kind, shown as well: one press hides all of them."""
    db = hdb
    phone = digits(8, "6789") + "10"
    value, other = (in_script(phone), phone) if typed_in_hindi else (phone, in_script(phone))
    spaced = f"{other[:5]} {other[5:]}"
    uid, code = person(db)
    iid = idea(db, code, shared=True)
    first, out = message(db, iid, uid, f"{value} पर कोई नहीं उठाता")
    second, also = message(db, iid, uid, f"Call {spaced} after 6", seq=2)
    (one,), (two,) = out.details, also.details
    for d in (one, two):
        show(db, iid, d["id"], reason="made_up_example", by=uid)
    db.execute(
        "UPDATE ideas SET title = %s, summary = %s WHERE id = %s", (f"{other} rings out", f"{value} too", iid)
    )
    assert helpers.tables_containing(db, value) and helpers.tables_containing(db, other)

    hide_again(db, iid, one["id"], by=uid)

    tail = mask("phone", value)
    assert masked_message(db, first) == f"{tail} पर कोई नहीं उठाता"
    assert masked_message(db, second) == f"Call {mask('phone', other)} after 6"
    row = db.execute("SELECT title, summary FROM ideas WHERE id = %s", (iid,)).fetchone()
    assert (row["title"], row["summary"]) == (f"{tail} rings out", f"{tail} too")
    for left in (value, other, spaced):
        assert helpers.tables_containing(db, left) == []
    assert own_words(db, "message", second, idea_uuid=iid) == f"Call {spaced} after 6"
    states = db.execute(
        "SELECT state FROM hidden_details WHERE id IN (%s, %s)", (one["id"], two["id"])
    ).fetchall()
    assert [r["state"] for r in states] == ["hidden", "hidden"]


@EITHER_WAY
def test_bld_f119_hide_this_reaches_the_number_in_the_other_digits(hdb: Any, typed_in_hindi: bool) -> None:
    """A number no rule finds, with no word beside it. The desk selects it in one message; the sharer's other message,
    a colleague's and the title have it in the other digits."""
    db = hdb
    number = digits(8)
    value, other = (in_script(number), number) if typed_in_hindi else (number, in_script(number))
    uid, code = person(db)
    crew, _ = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True, title=f"{other} is stuck")
    first, out = message(db, iid, uid, f"The form {value} came back")
    second, _ = message(db, iid, uid, f"{other} came back too", seq=2)
    eid, _ = conversation(db, iid, crew, f"I saw {other} today")
    assert out.details == [] and value in masked_message(db, first)

    start = masked_message(db, first).index(value)
    detail = desk_hide(
        db, iid, source_kind="message", source_id=first, start=start, end=start + len(value), by=reviewer
    )

    assert detail["state"] == "hidden"
    for text in (
        masked_message(db, first),
        masked_message(db, second),
        masked_in(db, "conversation_entries", eid),
        db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"],
    ):
        assert "••••" in text and value not in text and other not in text
    assert helpers.tables_containing(db, value) == [] and helpers.tables_containing(db, other) == []
    assert own_words(db, "message", second, idea_uuid=iid) == f"{other} came back too"

    # Typed again on the idea, in either digits, it hides as it is typed.
    for seq, again in enumerate((value, other), start=3):
        _, later = message(db, iid, uid, f"{again} again", seq=seq)
        assert again not in later.masked and later.masked.endswith(" again")
