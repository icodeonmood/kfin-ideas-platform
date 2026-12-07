"""BLD-C267 (L-HIDE.rules/6, BLD-C066): the review desk's hide wins over "Show it", on the idea the desk looked at and
for the value it hid, however that value is written or was found.

Asha asks from her draft to join Ravi's idea, and the ask holds a customer's name. Meera at the review desk hides that
name on Ravi's idea, which masks the ask too, as it must (BLD-C235). The ask's words are kept under Asha's draft, so the
draft then looked as if the desk had hidden something on it: "Show it" was refused for her own words, on a draft the desk
never sees. The ask itself stays masked for Ravi whatever she does.

The other way round, a number the desk hid in one text could be shown in another, when the rules had found it there as a
folio and the desk had hidden it as a name.

Synthetic people and values only (non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from core.db import Conn
from hide import HideError, desk_hide, detect, hide_again, hide_message, show
from hide import core as hide_core
from hide.core import details_for
from hide.detect import mask
from teamup import drafts
from tests import f_teamup_fixtures as f
from tests.test_c235_desk_hide_teamup_db import _stored, _teamup_rows, cast, db, inbox, name
from tests.test_hide_store import hdb, idea, made_up, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["cast", "db", "hdb", "inbox", "name"]  # the fixtures, used by name

REASON = "made_up_example"


def _row(conn: Any, idea_uuid: str, mid: str, kind: str = "name") -> dict[str, Any]:
    (row,) = [d for d in details_for(conn, idea_uuid, "message", mid) if d["kind"] == kind]
    return row


def _shows(conn: Any, idea_uuid: str, hid: str, by: str) -> bool:
    """Presses "Show it". False when it is refused, as it is for what the desk hid."""
    try:
        show(conn, idea_uuid, hid, reason=REASON, by=by)
    except HideError as exc:
        assert (exc.status, exc.code) == (403, "forbidden")
        return False
    return True


def _asked(conn: Conn, c: dict[str, Any], name: str) -> dict[str, str]:
    """Asha's draft with the name in a message (beside a folio, so the rules hide it) and in her ask to Ravi; then Meera
    hides the name on Ravi's idea."""
    lead, ravi, asha = str(c["lead"]["id"]), c["ravi"]["id"], c["asha"]["id"]
    draft = str(f.draft(conn, c["asha"])["id"])
    own, _ = message(conn, draft, asha, f"Folio {made_up()[0]} belongs to {name}.")
    ask = f"{name} wrote to our Pune desk about the same SMS and the code it gives."
    mrid = drafts.ask(conn, draft, asha, {"other_idea_id": c["lead"]["idea_id"], "note": ask})["id"]
    assert name in str(_stored(conn, "merge_requests", "note_encrypted", mrid))
    text = f"Investors such as {name} call our branch because the SMS gives a code and not a reason."
    mid, _ = message(conn, lead, ravi, text)
    at = text.index(name)
    desk_hide(
        conn, lead, source_kind="message", source_id=mid, start=at, end=at + len(name), by=c["meera"]["id"]
    )
    assert [(r["found_by"], r["state"]) for r in _teamup_rows(conn, draft)] == [("reviewer", "hidden")]
    return {"lead": lead, "draft": draft, "own": own, "mrid": mrid, "mid": mid}


def _ask_is_masked(conn: Conn, w: dict[str, str], name: str) -> None:
    ask = str(_stored(conn, "merge_requests", "note_encrypted", w["mrid"]))
    assert name not in ask and mask("name", name) in ask


# ---- the desk's hide on another idea -------------------------------------------------------------------------------


def test_bld_c267_the_desks_hide_on_another_idea_leaves_the_persons_own_draft_to_them(
    db: Conn, cast: dict[str, Any], inbox: f.Inbox, name: str
) -> None:
    w = _asked(db, cast, name)
    asha = cast["asha"]["id"]
    hid = str(_row(db, w["draft"], w["own"])["id"])

    assert _shows(db, w["draft"], hid, asha)
    assert name in masked_message(db, w["own"])
    _ask_is_masked(db, w, name)

    assert hide_again(db, w["draft"], hid, by=asha)["state"] == "hidden"
    assert name not in masked_message(db, w["own"])
    _ask_is_masked(db, w, name)


def test_bld_c267_the_name_typed_again_in_the_draft_is_still_hidden_and_is_the_persons_to_show(
    db: Conn, cast: dict[str, Any], inbox: f.Inbox, name: str
) -> None:
    """Hidden as before this change, alone in a sentence and with the assistant off. Only who hid it reads differently."""
    w = _asked(db, cast, name)
    asha = cast["asha"]["id"]
    again, out = message(db, w["draft"], asha, f"We told {name} to wait a week.", seq=2)
    assert out.masked == f"We told {mask('name', name)} to wait a week."
    row = _row(db, w["draft"], again)
    assert row["found_by"] == "patterns"

    assert _shows(db, w["draft"], str(row["id"]), asha)
    assert masked_message(db, again) == f"We told {name} to wait a week."
    assert name not in masked_message(db, w["own"])  # each place is shown by itself, as before
    assert hide_again(db, w["draft"], str(row["id"]), by=asha)["state"] == "hidden"
    assert name not in masked_message(db, again)
    _ask_is_masked(db, w, name)


def test_bld_c267_a_place_stored_as_the_desks_before_this_change_can_be_shown_and_hidden_again(
    db: Conn, cast: dict[str, Any], inbox: f.Inbox, name: str
) -> None:
    w = _asked(db, cast, name)
    asha = cast["asha"]["id"]
    again, _ = message(db, w["draft"], asha, f"We told {name} to wait a week.", seq=2)
    hid = str(_row(db, w["draft"], again)["id"])
    db.execute("UPDATE hidden_details SET found_by = 'reviewer' WHERE id = %s", (hid,))  # what r8 stored

    assert _shows(db, w["draft"], hid, asha)
    assert name in masked_message(db, again)
    assert hide_again(db, w["draft"], hid, by=asha)["state"] == "hidden"
    assert name not in masked_message(db, again)


def test_bld_c267_once_the_desk_hides_the_name_on_that_persons_idea_too_it_is_the_desks(
    db: Conn, cast: dict[str, Any], inbox: f.Inbox, name: str
) -> None:
    """The draft is shared later and the desk hides another name on it first: that says nothing about this one. Then the
    desk hides this one."""
    w = _asked(db, cast, name)
    asha, meera = cast["asha"]["id"], cast["meera"]["id"]
    other = name[::-1].title()
    text = f"{other} and the branch called. {name} rang too."
    late, _ = message(db, w["draft"], asha, text, seq=2)
    hid = str(_row(db, w["draft"], late)["id"])
    assert _shows(db, w["draft"], hid, asha)
    db.execute(
        "UPDATE ideas SET status = 'with_review_desk', idea_id = next_idea_ref() WHERE id = %s", (w["draft"],)
    )
    seen = masked_message(db, late)
    assert seen == text
    desk_hide(db, w["draft"], source_kind="message", source_id=late, start=0, end=len(other), by=meera)
    own = str(_row(db, w["draft"], w["own"])["id"])
    assert _shows(db, w["draft"], own, asha)
    assert hide_again(db, w["draft"], own, by=asha)["state"] == "hidden"

    assert name not in masked_message(db, late)  # their other shown places are hidden with it (BLD-C264)
    assert _shows(db, w["draft"], hid, asha)
    at = masked_message(db, late).index(name)
    desk_hide(db, w["draft"], source_kind="message", source_id=late, start=at, end=at + len(name), by=meera)
    assert not _shows(db, w["draft"], hid, asha) and not _shows(db, w["draft"], own, asha)


def test_bld_c267_on_the_idea_the_desk_looked_at_its_hide_still_wins(
    db: Conn, cast: dict[str, Any], inbox: f.Inbox, name: str
) -> None:
    w = _asked(db, cast, name)
    ravi = cast["ravi"]["id"]
    assert hide_core.known_values(db, w["lead"]) == {name: ("name", "reviewer")}
    assert hide_core.known_values(db, w["draft"]) == {name: ("name", "patterns")}
    again, _ = message(db, w["lead"], ravi, f"We told {name} to wait a week.", seq=2)
    assert _row(db, w["lead"], again)["found_by"] == "reviewer"
    for mid in (w["mid"], again):
        assert not _shows(db, w["lead"], str(_row(db, w["lead"], mid)["id"]), ravi)
        assert name not in masked_message(db, mid)


# ---- the same value, found as something else -----------------------------------------------------------------------


@pytest.mark.parametrize("digits", ["0123456789", "०१२३४५६७८९"], ids=["the same digits", "Hindi digits"])
def test_bld_c267_the_desks_hide_holds_for_the_same_number_found_as_a_folio(hdb: Any, digits: str) -> None:
    """With no word "folio" near it the desk's hide is a name's, with another vault tag than the folio's (BLD-C264). The
    sharer typed the folio in either kind of digits (BLD-F119)."""
    db = hdb
    folio = made_up()[0]
    typed = folio.translate(str.maketrans("0123456789", digits))
    uid, code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True)
    ruled, _ = message(db, iid, uid, f"Folio {typed} is wrong.")
    text = f"The statement for {folio} went out late."
    plain, _ = message(db, iid, uid, text, seq=2)
    assert masked_message(db, plain) == text
    at = text.index(folio)
    desks = desk_hide(
        db, iid, source_kind="message", source_id=plain, start=at, end=at + len(folio), by=reviewer
    )
    row = _row(db, iid, ruled, "folio")
    assert desks["kind"] == "name" and row["found_by"] == "patterns"

    assert not _shows(db, iid, str(row["id"]), uid)
    assert typed not in masked_message(db, ruled)


def test_bld_c267_another_number_on_that_idea_is_still_the_sharers_to_show(hdb: Any) -> None:
    db = hdb
    folio, _, phone, _ = made_up()
    uid, code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True)
    ruled, _ = message(db, iid, uid, f"Call {phone} after 6.")
    text = f"The statement for {folio} went out late."
    plain, _ = message(db, iid, uid, text, seq=2)
    at = text.index(folio)
    desk_hide(db, iid, source_kind="message", source_id=plain, start=at, end=at + len(folio), by=reviewer)

    assert _shows(db, iid, str(_row(db, iid, ruled, "phone")["id"]), uid)
    assert phone in masked_message(db, ruled)


# ---- the idea's first press (lane B, 7 Dec) -------------------------------------------------------------------------


def test_bld_c267_on_the_ideas_first_press_every_row_of_the_desks_value_is_the_desks(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lane B's case (7 Dec): the desk's first "Hide this" on an idea. Its `hide.desk_hidden` row is what makes a
    'reviewer' row on the idea the desk's (`BY_DESK`), and it was written after the sweep. So where the sweep read a text
    again because the value meets a detail there (BLD-C279), that read took the desk's value for a find of the rules, and
    the person's list called it found rather than hidden by the desk. Now the row is written before the sweep. The detail
    the person had shown with the same value is hidden again as the desk's, and "Show it" is refused on every row of it."""
    # The assistant off, as on the server at launch (as in test_c279_press_whole_db).
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([]))
    db = hdb
    value = "Pandey Dhruv"
    folio, other = made_up()[0], made_up()[0]
    uid, code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True)
    words = f"Gomathi pandey dhruv folio {folio} is late."
    met, _ = message(db, iid, uid, words)
    assert (
        masked_message(db, met)
        == f"{mask('name', 'Gomathi pandey')} dhruv folio {mask('folio', folio)} is late."
    )
    shown, _ = message(db, iid, uid, f"Folio {other} belongs to {value}.", seq=2)
    assert _shows(db, iid, str(_row(db, iid, shown)["id"]), uid)
    assert value in masked_message(db, shown)
    pressed, out = message(db, iid, uid, f"{value} rang the branch.", seq=3)
    assert out.masked == f"{value} rang the branch."
    desks = desk_hide(db, iid, source_kind="message", source_id=pressed, start=0, end=len(value), by=reviewer)

    def spans(mid: str) -> list[tuple[int, int, str, str, str]]:
        return sorted(
            (int(d["span_start"]), int(d["span_end"]), d["kind"], d["found_by"], d["state"])
            for d in details_for(db, iid, "message", mid)
        )

    after = f"{mask('name', 'Gomathi')} {mask('name', 'pandey dhruv')} folio {mask('folio', folio)} is late."
    assert masked_message(db, met) == after
    met_spans = spans(met)
    assert (8, 20, "name", "reviewer", "hidden") in met_spans
    flipped = _row(db, iid, shown)
    assert (flipped["found_by"], flipped["state"]) == ("reviewer", "hidden")
    assert value not in masked_message(db, shown)
    (desk_part,) = [d for d in details_for(db, iid, "message", met) if d["span_start"] == 8]
    for hid in (str(desk_part["id"]), str(flipped["id"]), str(desks["id"])):
        assert not _shows(db, iid, hid, uid)

    # The audit: the press before the sweep, then what the sweep did; IDs and counts only.
    audits = db.execute(
        "SELECT action, after FROM audit_log WHERE entity = %s AND action IN ('hide.desk_hidden', 'hide.desk_swept') "
        "ORDER BY id",
        (f"idea:{iid}",),
    ).fetchall()
    assert [a["action"] for a in audits] == ["hide.desk_hidden", "hide.desk_swept"]
    assert audits[0]["after"]["hidden_id"] == audits[1]["after"]["hidden_id"] == str(desks["id"])
    assert audits[1]["after"]["rehidden"] == 1 and audits[1]["after"]["other_copies"] >= 2
    assert all(v not in str(a["after"]).lower() for a in audits for v in ("pandey", "dhruv", "gomathi"))

    # The next save of the text gives what the press gave.
    with db.transaction():
        saved = hide_message(db, iid, words, by=uid, source_id=met, gatekeeper=False)
    assert saved.masked == after
    assert spans(met) == met_spans
