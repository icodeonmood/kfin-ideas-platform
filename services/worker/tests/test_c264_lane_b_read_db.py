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
