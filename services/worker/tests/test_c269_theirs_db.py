"""BLD-C269, part 2, limit (c) of part 1 (L-HIDE.detect, DEC-103, non-negotiable 4; lane E's W-716, W-718, W-727; lane B's
checks of 8 Dec) against a migrated test database, with a colleague named "Meera Kulkarni" among the users.

A customer "Meera" hidden beside a phone stays readable inside the colleague's name at the first save (part 1, `theirs`), and
now at the next save of the same words too, and in the person's next text, where the value is carried (BLD-C265).

What someone chose to hide stays hidden inside the colleague's name, as the sweep put it there, and the next save keeps that
copy (BLD-C264, BLD-C279, BLD-C287): "Hide it" after "Show it", the desk's "Hide this" in another text, and a row stored as
the desk's before BLD-C267 (`known_values` reads it as a find of the rules, so that the person can show it).

The gatekeeper is off (the assistant off, as on the server). Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from hide import desk_hide, detect, hide_again, hide_message, show
from hide.core import details_for
from hide.detect import mask
from pii.detect import clear_cache
from tests.test_hide_store import hdb, idea, made_up, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

COLLEAGUE = "Meera Kulkarni"
REASON = "made_up_example"


@pytest.fixture(autouse=True)
def _the_assistant_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([]))


def _world(db: Any) -> tuple[str, str, str]:
    """The sharer, their idea, and a colleague named "Meera Kulkarni" in the people table."""
    uid, code = person(db)
    colleague, _ = person(db)
    db.execute("UPDATE users SET name = %s WHERE id = %s", (COLLEAGUE, colleague))
    clear_cache()
    return uid, idea(db, code, shared=True), colleague


def _rows(db: Any, iid: str, mid: str) -> list[tuple[int, int, str, str, str]]:
    return sorted(
        (int(d["span_start"]), int(d["span_end"]), d["kind"], d["found_by"], d["state"])
        for d in details_for(db, iid, "message", mid)
    )


def _saved_again(db: Any, iid: str, uid: str, mid: str, words: str) -> str:
    """The next save of the same words: the copy others read and every row stay as they are. Returns the copy."""
    before, rows = masked_message(db, mid), _rows(db, iid, mid)
    with db.transaction():
        out = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert out.masked == before
    assert _rows(db, iid, mid) == rows
    return out.masked


def test_bld_c269_the_next_save_leaves_a_colleagues_name_as_the_first_save_does(hdb: Any) -> None:
    db = hdb
    uid, iid, _ = _world(db)
    phone = made_up()[2]
    words = f"Meera called from {phone}. {COLLEAGUE} from our team called her back."
    mid, out = message(db, iid, uid, words)
    assert (
        out.masked
        == f"{mask('name', 'Meera')} called from {mask('phone', phone)}. {COLLEAGUE} from our team called her back."
    )
    ids = sorted(str(d["id"]) for d in details_for(db, iid, "message", mid))
    _saved_again(db, iid, uid, mid, words)
    assert sorted(str(d["id"]) for d in details_for(db, iid, "message", mid)) == ids


def test_bld_c269_a_name_carried_into_the_next_text_is_not_hidden_in_a_colleagues_name(hdb: Any) -> None:
    """The customer "Asha Verma" (our tables know her name whole, so it is carried) and the colleague "Asha Verma Iyer"."""
    db = hdb
    uid, code = person(db)
    colleague, _ = person(db)
    db.execute("UPDATE users SET name = 'Asha Verma Iyer' WHERE id = %s", (colleague,))
    clear_cache()
    iid = idea(db, code, shared=True)
    phone = made_up()[2]
    message(db, iid, uid, f"Asha Verma called from {phone}.")
    _, out = message(db, iid, uid, "Asha Verma Iyer from our team will call Asha Verma.", seq=2)
    assert out.masked == f"Asha Verma Iyer from our team will call {mask('name', 'Asha Verma')}."


def test_bld_c269_after_show_it_and_hide_it_the_next_save_keeps_the_place_in_the_colleagues_name(
    hdb: Any,
) -> None:
    """Guard, the same before and after: "Hide it" masks the value wherever it stands, as whole words (BLD-C264)."""
    db = hdb
    uid, iid, _ = _world(db)
    phone = made_up()[2]
    words = f"Meera called from {phone}. {COLLEAGUE} from our team called her back."
    mid, _ = message(db, iid, uid, words)
    (hid,) = [str(d["id"]) for d in details_for(db, iid, "message", mid) if d["kind"] == "name"]
    show(db, iid, hid, reason=REASON, by=uid)
    hide_again(db, iid, hid, by=uid)
    pressed = masked_message(db, mid)
    assert pressed == (
        f"{mask('name', 'Meera')} called from {mask('phone', phone)}. "
        f"{mask('name', 'Meera')} Kulkarni from our team called her back."
    )
    assert _saved_again(db, iid, uid, mid, words) == pressed


def test_bld_c269_after_the_desk_hides_the_name_the_next_save_keeps_the_place_in_the_colleagues_name(
    hdb: Any,
) -> None:
    """Guard, the same before and after: the desk's "Hide this" in another text reaches this one as its next save reads it
    (BLD-C279), inside the colleague's name too."""
    db = hdb
    uid, iid, _ = _world(db)
    desk, _ = person(db)
    phone = made_up()[2]
    words = f"Meera called from {phone}. {COLLEAGUE} from our team called her back."
    mid, _ = message(db, iid, uid, words, seq=2)
    first, out = message(db, iid, uid, "Meera rang the branch.")
    assert out.masked == "Meera rang the branch."
    desk_hide(db, iid, source_kind="message", source_id=first, start=0, end=5, by=desk)
    pressed = masked_message(db, mid)
    assert pressed == (
        f"{mask('name', 'Meera')} called from {mask('phone', phone)}. "
        f"{mask('name', 'Meera')} Kulkarni from our team called her back."
    )
    assert _saved_again(db, iid, uid, mid, words) == pressed


def test_bld_c269_a_row_stored_as_the_desks_before_c267_is_hidden_in_a_colleagues_name_as_before(
    hdb: Any,
) -> None:
    """Guard, the same before and after: `known_values` reads a desk row with no desk press on the idea (`BY_DESK`) as a find
    of the rules, so that the person can show it. It is still the desk's choice, found wherever it stands (lane B)."""
    db = hdb
    uid, iid, _ = _world(db)
    phone = made_up()[2]
    first, _ = message(db, iid, uid, f"Meera called from {phone}.")
    (hid,) = [str(d["id"]) for d in details_for(db, iid, "message", first) if d["kind"] == "name"]
    db.execute("UPDATE hidden_details SET found_by = 'reviewer' WHERE id = %s", (hid,))  # what r8 stored
    words = f"{COLLEAGUE} from our team called her back. Meera is waiting."
    mid, out = message(db, iid, uid, words, seq=2)
    assert (
        out.masked
        == f"{mask('name', 'Meera')} Kulkarni from our team called her back. {mask('name', 'Meera')} is waiting."
    )
    _saved_again(db, iid, uid, mid, words)


def test_bld_c269_a_chosen_value_carried_into_a_text_stays_hidden_in_a_colleagues_name_there(
    hdb: Any,
) -> None:
    """Guard, pins the `hide.carried` branch of `core._CHOSEN_SQL` (lane B's ask): "Hide it" on "Meera" in text A carries it
    into text B as a choice, inside the colleague's name too. Then A shows it again, so only B's own row says it was chosen
    (`hide.carried`, `chosen`), and B's next save keeps its copy."""
    db = hdb
    uid, iid, _ = _world(db)
    phone = made_up()[2]
    first, _ = message(db, iid, uid, f"Meera called from {phone}.")
    (hid,) = [str(d["id"]) for d in details_for(db, iid, "message", first) if d["kind"] == "name"]
    show(db, iid, hid, reason=REASON, by=uid)
    hide_again(db, iid, hid, by=uid)
    words = f"{COLLEAGUE} from our team called her back."
    mid, out = message(db, iid, uid, words, seq=2)
    assert out.masked == f"{mask('name', 'Meera')} Kulkarni from our team called her back."
    (carried,) = [str(d["id"]) for d in details_for(db, iid, "message", mid)]
    assert (
        db.execute(
            "SELECT count(*) AS n FROM audit_log WHERE action = 'hide.carried' AND after->>'hidden_id' = %s "
            "AND after->>'chosen' = 'true'",
            (carried,),
        ).fetchone()["n"]
        == 1
    )
    show(db, iid, hid, reason=REASON, by=uid)
    assert _saved_again(db, iid, uid, mid, words) == out.masked
