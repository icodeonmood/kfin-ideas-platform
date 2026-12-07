"""BLD-C269, part 1 (L-HIDE.detect, DEC-103, non-negotiable 4; W-208, lane E's W-710) against a migrated test database: a name
the rules hide beside a phone is hidden where the same message says it again, at the first save, with a row of its own, so
that "Show it" works on each place. The next save of the same words changes nothing. It is the message's own find, not a
value carried from another text (BLD-C265): no `hide.carried` row. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from hide import hide_message, show
from hide.core import details_for
from hide.detect import mask
from tests.test_hide_store import hdb, idea, made_up, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name


def _rows(db: Any, iid: str, mid: str) -> list[tuple[str, str, str]]:
    return sorted((d["kind"], d["found_by"], d["state"]) for d in details_for(db, iid, "message", mid))


def _said_twice(db: Any) -> tuple[str, str, str, str, str]:
    phone = made_up()[2]
    words = f"Sunita Joshi called from {phone}. Sunita Joshi wants a refund."
    uid, code = person(db)
    iid = idea(db, code, shared=True)
    mid, _ = message(db, iid, uid, words)
    return uid, iid, mid, words, phone


HIDDEN_ROWS = [
    ("name", "patterns", "hidden"),
    ("name", "patterns", "hidden"),
    ("phone", "patterns", "hidden"),
]


def test_bld_c269_a_save_hides_the_name_where_the_message_says_it_again(hdb: Any) -> None:
    db = hdb
    _, iid, mid, _, phone = _said_twice(db)
    name = mask("name", "Sunita Joshi")
    assert masked_message(db, mid) == f"{name} called from {mask('phone', phone)}. {name} wants a refund."
    assert _rows(db, iid, mid) == HIDDEN_ROWS
    carried = db.execute(
        "SELECT count(*) AS n FROM audit_log WHERE action = 'hide.carried' AND entity = %s", (f"idea:{iid}",)
    ).fetchone()
    assert carried["n"] == 0


def test_bld_c269_the_next_save_of_the_same_words_changes_nothing(hdb: Any) -> None:
    db = hdb
    uid, iid, mid, words, _ = _said_twice(db)
    before = masked_message(db, mid)
    ids = sorted(str(d["id"]) for d in details_for(db, iid, "message", mid))
    with db.transaction():
        out = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert out.masked == before
    assert sorted(str(d["id"]) for d in details_for(db, iid, "message", mid)) == ids


def test_bld_c269_the_place_the_person_shows_stays_shown_and_the_other_stays_hidden(hdb: Any) -> None:
    db = hdb
    uid, iid, mid, words, phone = _said_twice(db)
    second = max(
        (d for d in details_for(db, iid, "message", mid) if d["kind"] == "name"),
        key=lambda d: d["span_start"],
    )
    show(db, iid, str(second["id"]), reason="made_up_example", by=uid)
    shown = f"{mask('name', 'Sunita Joshi')} called from {mask('phone', phone)}. Sunita Joshi wants a refund."
    assert masked_message(db, mid) == shown
    with db.transaction():
        out = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert out.masked == shown
    assert _rows(db, iid, mid) == [
        ("name", "patterns", "hidden"),
        ("name", "patterns", "shown"),
        ("phone", "patterns", "hidden"),
    ]
