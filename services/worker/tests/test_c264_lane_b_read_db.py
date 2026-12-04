"""Lane B's second read of BLD-C264: four cases, each written as it should end. Synthetic values only."""

from __future__ import annotations

import json
import secrets
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from hide import backfill, desk, desk_hide, hide_message, rehidden, show
from hide import core as hide_core
from hide import detect as hide_detect
from hide.core import details_for
from tests.test_hide_store import hdb, idea, made_up, made_up_name, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name


def _title(db: Any, iid: str) -> str:
    return str(db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"])


def _ref(db: Any, iid: str) -> str:
    return str(db.execute("SELECT idea_id FROM ideas WHERE id = %s", (iid,)).fetchone()["idea_id"])


def _keep_preview(db: Any, near: str, ref: str, title: str) -> None:
    """The list a colleague's draft stored before BLD-C264."""
    match = {
        "idea": {"id": ref, "title": title, "in_their_words": "It is late."},
        "strength": "close",
        "reason": "x",
    }
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'similar', 'filled', %s)",
        (near, Jsonb([match])),
    )


def _kept(db: Any, near: str) -> str:
    row = db.execute(
        "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = 'similar'", (near,)
    ).fetchone()
    return json.dumps(row["value"], ensure_ascii=False)


@pytest.mark.parametrize("slash", ["/", " / ", " /"])
def test_lane_b_1_hide_this_reaches_the_other_copies_of_a_folio_with_spaces_round_its_slash(
    hdb: Any, slash: str
) -> None:
    db = hdb
    folio = f"{secrets.randbelow(90_000_000) + 10_000_000}{slash}89"
    uid, code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True, title=f"Statement for {folio} is late")
    mid, _ = message(db, iid, uid, f"The statement for {folio} came twice.")
    seen = masked_message(db, mid)
    assert folio in seen  # no word "folio" near it, so the rules leave it to the reviewer
    at = seen.index(folio)
    desk_hide(
        db,
        iid,
        source_kind="message",
        source_id=mid,
        start=at,
        end=at + len(folio),
        by=reviewer,
        selected=folio,
    )
    assert folio not in masked_message(db, mid)
    assert folio not in _title(db, iid)


def test_lane_b_2_the_job_masks_a_preview_of_a_value_the_desk_hid_after_the_sharer_showed_it_in_a_title(
    hdb: Any,
) -> None:
    """A title typed by hand: its detail is an `edit` row. Shown by the sharer, then hidden by the desk. The desk's hide
    wins (BLD-C066), but the `edit` row still says "shown"."""
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    _, near_code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True)
    words = f"Folio {made_up()[0]} of {name} is late"
    source_id = f"{iid}:2:title"

    def typed() -> str:
        with db.transaction():
            out = hide_message(db, iid, words, by=uid, source="edit", source_id=source_id, gatekeeper=False)
            db.execute("UPDATE ideas SET title = %s WHERE id = %s", (out.masked, iid))
        return str(out.masked)

    assert name not in typed()
    row = db.execute(
        "SELECT id FROM hidden_details WHERE idea_uuid = %s AND source = 'edit' AND kind = 'name'", (iid,)
    ).fetchone()
    show(db, iid, str(row["id"]), reason="made_up_example", by=uid)
    title = typed()  # saved again: the choice to show it is kept
    assert name in title
    at = title.index(name)
    desk_hide(db, iid, source_kind="title", source_id="title", start=at, end=at + len(name), by=reviewer)
    assert name not in _title(db, iid)
    near = idea(db, near_code)
    _keep_preview(db, near, _ref(db, iid), title)

    out = rehidden.run(db, {"ideas": [iid]})

    states = [
        (r["source"], r["state"], r["found_by"])
        for r in db.execute(
            "SELECT source, state, found_by FROM hidden_details WHERE idea_uuid = %s AND kind = 'name' ORDER BY source",
            (iid,),
        ).fetchall()
    ]
    assert name not in _kept(db, near), (out, states)


def test_lane_b_3_the_job_masks_a_preview_of_a_value_the_names_pass_hid(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A name today's rules find and the rules of its day did not (BLD-C252, BLD-C263): the pass masks the idea's own
    copies. Before BLD-C264 it did not reach a colleague's stored preview, and it leaves no `hide.rehidden` row."""
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    _, near_code = person(db)
    title = f"Refunds for {name} are late"
    iid = idea(db, code, shared=True, title=title)
    with monkeypatch.context() as old_rules:
        old_rules.setattr(hide_detect, "people_in", lambda *_a, **_k: [])
        mid, _ = message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
    assert name in masked_message(db, mid)
    with monkeypatch.context() as before_c264:
        before_c264.setattr(desk, "_sweep_previews", lambda *_a, **_k: 0)
        assert backfill.run(db, {"ideas": [iid]})["details"] >= 1
    assert name not in _title(db, iid)
    near = idea(db, near_code)
    _keep_preview(db, near, _ref(db, iid), title)

    out = rehidden.run(db, {"ideas": [iid, near]})

    assert name not in _kept(db, near), out


def test_lane_b_4_the_job_leaves_a_title_whose_words_nobody_chose_to_hide(hdb: Any) -> None:
    """The name rules take "Aditya Birla" beside a folio for a customer's name. The sharer never showed or hid it. They
    once showed and hid a phone number on the same idea."""
    db = hdb
    phone = made_up()[2]
    uid, code = person(db)
    title = "Aditya Birla statements come late"
    iid = idea(db, code, shared=True, title=title)
    first, _ = message(db, iid, uid, "Folio 12345678 Aditya Birla came back.")
    second, _ = message(db, iid, uid, f"Call {phone} after 6.", seq=2)
    assert "Aditya Birla" not in masked_message(db, first)
    hid = str(details_for(db, iid, "message", second)[0]["id"])
    show(db, iid, hid, reason="made_up_example", by=uid)
    with db.transaction():  # what "Hide it" did before BLD-C264
        hide_core.lock(db, iid)
        row = dict(db.execute("SELECT * FROM hidden_details WHERE id = %s", (hid,)).fetchone())
        new = desk._rehide(db, row)
        desk._rewrite(db, iid, new, lambda: details_for(db, iid, "message", second))
        hide_core.audit(db, uid, "hide.rehidden", iid, {"hidden_id": hid, "kind": new["kind"]})

    out = rehidden.run(db, {"ideas": [iid]})
    after = _title(db, iid)

    name = next(d for d in details_for(db, iid, "message", first) if d["kind"] == "name")
    show(db, iid, str(name["id"]), reason="scheme_or_product_code", by=uid)
    assert "Aditya Birla" in masked_message(db, first)
    rows = db.execute(
        "SELECT source, state FROM hidden_details WHERE idea_uuid = %s AND kind = 'name'", (iid,)
    ).fetchall()
    assert (after, _title(db, iid)) == (title, title), (out, [dict(r) for r in rows])


def _coded(db: Any, uid: str, iid: str) -> None:
    """The name rules take a rejection code beside a folio for a customer's name, in that one sentence only. The person's
    next sentence still reads it, for everyone."""
    first, _ = message(db, iid, uid, "Redemption for folio 12345678 was rejected with code R07.")
    second, _ = message(db, iid, uid, "Nobody knows what R07 means, so they call the branch.", seq=2)
    assert "R07" not in masked_message(db, first) and "R07" in masked_message(db, second)


def test_lane_b_5_a_build_keeps_words_the_persons_own_text_still_shows_everyone(hdb: Any) -> None:
    from draft import runs

    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    _coded(db, uid, iid)
    built = {"title": "Nobody knows what R07 means", "summary": "The SMS only says R07.", "pinned": []}
    with db.transaction():
        hide_core.lock(db, iid)
        value, _, _ = runs._as_hidden_now(db, iid, "title", built, None, None)
    assert value == built


def test_lane_b_6_a_preview_reads_as_the_idea_itself_does(hdb: Any) -> None:
    from draft import runs

    db = hdb
    uid, code = person(db)
    _, near_code = person(db)
    title = "Nobody knows what R07 means"
    iid = idea(db, code, shared=True, title=title)
    _coded(db, uid, iid)
    near = idea(db, near_code)
    match = {"idea": {"id": _ref(db, iid), "title": title, "in_their_words": "It is late."}, "reason": "x"}
    with db.transaction():
        hide_core.lock(db, near)
        value, _, _ = runs._as_hidden_now(db, near, "similar", [match], None, None)
    assert value[0]["idea"]["title"] == _title(db, iid)


def test_lane_b_7_how_long_the_job_takes_for_forty_ideas(hdb: Any) -> None:
    """Not a check: it ends by printing the time (jobs run one at a time, so nothing else runs meanwhile)."""
    import time

    db = hdb
    ideas = []
    for _ in range(40):
        uid, code = person(db)
        iid = idea(db, code, shared=True)
        for seq in range(1, 4):
            folio, pan, phone, _ = made_up()
            message(
                db,
                iid,
                uid,
                f"Folio {folio} of {made_up_name()}, PAN {pan}, call {phone}. It is late.",
                seq=seq,
            )
        hide_core.audit(db, uid, "hide.rehidden", iid, {"hidden_id": iid, "kind": "name"})
        ideas.append(iid)
    started = time.monotonic()
    out = rehidden.run(db, {"ideas": ideas})
    raise AssertionError(f"TIMING {time.monotonic() - started:.1f} s for {out}")
