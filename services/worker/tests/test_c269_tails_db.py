"""BLD-C269, part 2, item 175 (L-HIDE.detect, L-HIDE.rules/7, DEC-103, non-negotiable 4; lane E's W-735, W-736) against a
migrated test database: "Kumar Sharma" of a customer "Ravi Kumar Sharma" hidden beside a phone is hidden where the person's
next text says it alone (carried, BLD-C265), and where "Hide it" reaches the idea's other texts (BLD-C264), as `names_in`'s
full names are. A colleague "Anil Kumar Sharma" stays readable (limit (c)).

The gatekeeper is off (the assistant off, as on the server). Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from hide import detect, hide_again, show
from hide.core import details_for
from hide.detect import mask
from pii.detect import clear_cache
from tests.test_hide_store import hdb, idea, made_up, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

NAME = "Ravi Kumar Sharma"
TAIL = "Kumar Sharma"


@pytest.fixture(autouse=True)
def _the_assistant_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([]))


def _world(db: Any) -> tuple[str, str]:
    uid, code = person(db)
    return uid, idea(db, code, shared=True)


def test_bld_c269_the_tail_is_hidden_in_the_persons_next_text(hdb: Any) -> None:
    db = hdb
    uid, iid = _world(db)
    phone = made_up()[2]
    _, first = message(db, iid, uid, f"{NAME} called from {phone}.")
    assert first.masked == f"{mask('name', NAME)} called from {mask('phone', phone)}."
    _, out = message(db, iid, uid, f"{TAIL} wants a refund.", seq=2)
    assert out.masked == f"{mask('name', TAIL)} wants a refund."


def test_bld_c269_hide_it_reaches_the_tail_in_the_ideas_other_texts(hdb: Any) -> None:
    """The other text came first, so nothing was carried into it; "Hide it" then hides the name and the full names in it
    wherever they stand (`desk._sweep`)."""
    db = hdb
    uid, iid = _world(db)
    phone = made_up()[2]
    other, out = message(db, iid, uid, f"{TAIL} rang the branch.")
    assert out.masked == f"{TAIL} rang the branch."
    first, _ = message(db, iid, uid, f"{NAME} called from {phone}.", seq=2)
    (hid,) = [str(d["id"]) for d in details_for(db, iid, "message", first) if d["kind"] == "name"]
    show(db, iid, hid, reason="made_up_example", by=uid)
    hide_again(db, iid, hid, by=uid)
    assert masked_message(db, other) == f"{mask('name', TAIL)} rang the branch."


def test_bld_c269_a_colleague_whose_name_ends_the_same_way_stays_readable_in_the_next_text(hdb: Any) -> None:
    """Guard, the same before and after (limit (c), lane A's run 47907139859: 300 of 300 colleagues readable)."""
    db = hdb
    uid, iid = _world(db)
    colleague, _ = person(db)
    db.execute("UPDATE users SET name = 'Anil Kumar Sharma' WHERE id = %s", (colleague,))
    clear_cache()
    phone = made_up()[2]
    message(db, iid, uid, f"{NAME} called from {phone}.")
    _, out = message(db, iid, uid, "Anil Kumar Sharma from ops will call back.", seq=2)
    assert out.masked == "Anil Kumar Sharma from ops will call back."
