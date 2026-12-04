"""BLD-C264, from lane B's read and lane E's decisions of 4 Dec: what a person or the review desk chose to hide is masked
in every copy, always; what only the rules or the gatekeeper found is not spread to words everyone can still read.

The name rules take some words beside a folio or a phone for a customer's name: a reason code ("R07"), a fund house
("Aditya Birla"). In the sentence they were found in, the person can press "Show it". A title, a stored preview or a match
reason has no such button, so nothing may be masked there that its own source still shows, and the one-time job may not
mask words nobody chose to hide.

The first six cases are lane B's. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

import json
import secrets
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from draft import runs
from hide import backfill, desk, desk_hide, hide_again, hide_message, rehidden, show
from hide import core as hide_core
from hide import detect as hide_detect
from hide.core import details_for
from hide.detect import mask
from onepc.context import seal_text
from similar import matching
from tests.test_hide_store import hdb, idea, made_up, made_up_name, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

CODE_TITLE = "Nobody knows what R07 means"


def _title(db: Any, iid: str) -> str:
    return str(db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"])


def _ref(db: Any, iid: str) -> str:
    return str(db.execute("SELECT idea_id FROM ideas WHERE id = %s", (iid,)).fetchone()["idea_id"])


def _match(ref: str, title: str, reason: str = "Close match: the same problem") -> dict[str, Any]:
    return {
        "idea": {"id": ref, "title": title, "in_their_words": "It is late."},
        "strength": "close",
        "reason": reason,
    }


def _keep(db: Any, near: str, match: dict[str, Any]) -> None:
    """The list a colleague's draft stored."""
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'similar', 'filled', %s)",
        (near, Jsonb([match])),
    )


def _kept(db: Any, near: str) -> dict[str, Any]:
    (match,) = db.execute(
        "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = 'similar'", (near,)
    ).fetchone()["value"]
    return dict(match)


def _detail_id(db: Any, iid: str, source_id: str, kind: str = "name") -> str:
    return next(str(d["id"]) for d in details_for(db, iid, "message", source_id) if d["kind"] == kind)


def _old_hide_it(db: Any, iid: str, mid: str, hid: str, uid: str) -> None:
    """What "Hide it" did before BLD-C264: the detail, the text it sits in, and the audit row."""
    with db.transaction():
        hide_core.lock(db, iid)
        row = dict(db.execute("SELECT * FROM hidden_details WHERE id = %s", (hid,)).fetchone())
        new = desk._rehide(db, row)
        desk._rewrite(db, iid, new, lambda: details_for(db, iid, "message", mid))
        hide_core.audit(db, uid, "hide.rehidden", iid, {"hidden_id": hid, "kind": new["kind"]})


def _rows(db: Any, iid: str, action: str) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in db.execute(
            "SELECT actor, after, reason FROM audit_log WHERE action = %s AND entity = %s ORDER BY id",
            (action, f"idea:{iid}"),
        ).fetchall()
    ]


def _coded(db: Any, uid: str, iid: str) -> None:
    """The name rules take a rejection code beside a folio for a customer's name, in that one sentence only. The person's
    next sentence still reads it."""
    first, _ = message(db, iid, uid, "Redemption for folio 12345678 was rejected with code R07.")
    second, _ = message(db, iid, uid, "Nobody knows what R07 means, so they call the branch.", seq=2)
    assert "R07" not in masked_message(db, first) and "R07" in masked_message(db, second)


def _chosen_then_typed_alone(db: Any, uid: str, iid: str, name: str) -> str:
    """The person shows a name, hides it again, and has another message that still reads it, as a save before BLD-C265 left
    one typed with nothing else to hide in its sentence. The choice still stands. Returns the detail's id."""
    mid, _ = message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
    hid = _detail_id(db, iid, mid)
    show(db, iid, hid, reason="made_up_example", by=uid)
    hide_again(db, iid, hid, by=uid)
    words = f"We told {name} to wait a week."
    again, _ = message(db, iid, uid, words, seq=2)
    db.execute(
        "DELETE FROM hidden_details WHERE idea_uuid = %s AND source = 'message' AND source_id = %s",
        (iid, again),
    )
    db.execute(
        "UPDATE idea_messages SET text_encrypted = %s, spans = '[]' WHERE id = %s",
        (seal_text("idea_messages", "text_encrypted", again, words), again),
    )
    assert name not in masked_message(db, mid) and name in masked_message(db, again)
    return hid


def _written(db: Any, iid: str, key: str, value: Any) -> Any:
    """What a build that has this answer in hand stores for the part now."""
    with db.transaction():
        hide_core.lock(db, iid)
        return runs._as_hidden_now(db, iid, key, value, None, None)[0]


# ---- "Hide this" and the desk's hide ------------------------------------------------------------------------


@pytest.mark.parametrize("slash", ["/", " / ", " /", "/ "])
def test_bld_c264_hide_this_reaches_the_other_copies_of_a_folio_with_spaces_round_its_slash(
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
        db, iid, source_kind="message", source_id=mid, start=at, end=at + len(folio), by=reviewer, selected=folio
    )  # fmt: skip
    assert folio not in masked_message(db, mid)
    assert folio not in _title(db, iid)


def _shown_in_title_then_hidden_by_the_desk(db: Any) -> tuple[str, str, str]:
    """A title typed by hand: its detail is an `edit` row. Shown by the sharer, then hidden by the desk. The desk's hide
    wins (BLD-C066), but the `edit` row still says "shown". Returns the idea, the name and the title as it was shown."""
    name = made_up_name()
    uid, code = person(db)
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
    at = title.index(name)
    desk_hide(db, iid, source_kind="title", source_id="title", start=at, end=at + len(name), by=reviewer)
    assert name not in _title(db, iid)
    return iid, name, title


def test_bld_c264_the_job_masks_a_preview_of_a_value_the_desk_hid_after_the_sharer_showed_it_in_a_title(
    hdb: Any,
) -> None:
    db = hdb
    iid, name, title = _shown_in_title_then_hidden_by_the_desk(db)
    near = idea(db, person(db)[1])
    _keep(db, near, _match(_ref(db, iid), title))

    out = rehidden.run(db, {"ideas": [iid]})

    assert name not in json.dumps(_kept(db, near), ensure_ascii=False), out
    assert out["still_shown"] == 0


def test_bld_c264_the_desks_hide_wins_in_a_build_and_in_a_list_stored_later_too(hdb: Any) -> None:
    db = hdb
    iid, name, title = _shown_in_title_then_hidden_by_the_desk(db)
    near = idea(db, person(db)[1])
    built = _written(
        db, iid, "title", {"title": f"Refunds for {name} are late", "summary": None, "pinned": []}
    )
    assert built["title"] == f"Refunds for {mask('name', name)} are late"
    _keep(db, near, _match(_ref(db, iid), title))
    desk.settle_preview(db, iid, near)
    assert name not in json.dumps(_kept(db, near), ensure_ascii=False)


# ---- the one-time job: only what someone chose to hide --------------------------------------------------------


def test_bld_c264_the_job_masks_a_preview_of_a_value_the_names_pass_hid(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A name today's rules find and the rules of its day did not (BLD-C252, BLD-C263): the pass masks the idea's own
    copies. Before BLD-C264 it did not reach a colleague's stored preview, and it leaves no `hide.rehidden` row."""
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    title = f"Refunds for {name} are late"
    iid = idea(db, code, shared=True, title=title)
    with monkeypatch.context() as old_rules:
        old_rules.setattr(hide_detect, "people_in", lambda *_a, **_k: [])
        mid, _ = message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
    assert name in masked_message(db, mid)
    with monkeypatch.context() as before_c264:
        before_c264.setattr(desk, "_sweep_previews", lambda *_a, **_k: [])
        assert backfill.run(db, {"ideas": [iid]})["details"] >= 1
    assert name not in _title(db, iid)
    near = idea(db, person(db)[1])
    _keep(db, near, _match(_ref(db, iid), title))

    out = rehidden.run(db, {"ideas": [iid, near]})

    assert name not in json.dumps(_kept(db, near), ensure_ascii=False), out
    assert out["copies"] == 1
    (row,) = _rows(db, iid, rehidden.CHANGED)
    assert row["actor"] == rehidden.ACTOR and row["after"] == {"values": 0, "copies": 1, "lists_on": [near]}


def test_bld_c264_the_job_leaves_words_nobody_chose_to_hide(hdb: Any) -> None:
    """The name rules take "Aditya Birla" beside a folio for a customer's name. The sharer never showed or hid it. They
    once showed and hid a phone number on the same idea. A mask in the title could not be undone by "Show it"."""
    db = hdb
    phone = made_up()[2]
    uid, code = person(db)
    title = "Aditya Birla statements come late"
    iid = idea(db, code, shared=True, title=title)
    db.execute("UPDATE ideas SET summary = %s WHERE id = %s", (f"The branch rings {phone} each week", iid))
    first, _ = message(db, iid, uid, "Folio 12345678 Aditya Birla came back.")
    second, _ = message(db, iid, uid, f"Call {phone} after 6.", seq=2)
    assert "Aditya Birla" not in masked_message(db, first)
    hid = _detail_id(db, iid, second, "phone")
    show(db, iid, hid, reason="made_up_example", by=uid)
    _old_hide_it(db, iid, second, hid, uid)

    out = rehidden.run(db, {"ideas": [iid]})

    after = _title(db, iid)
    show(db, iid, _detail_id(db, iid, first), reason="scheme_or_product_code", by=uid)
    assert "Aditya Birla" in masked_message(db, first)
    assert (after, _title(db, iid)) == (title, title), out
    # The number they did hide is gone, and the row says which idea changed: counts and IDs only.
    summary = db.execute("SELECT summary FROM ideas WHERE id = %s", (iid,)).fetchone()["summary"]
    assert summary == f"The branch rings {mask('phone', phone)} each week"
    (row,) = _rows(db, iid, rehidden.CHANGED)
    assert row["after"] == {"values": 1, "copies": 1, "lists_on": []}
    assert out["values"] == 1 and out["copies"] == 1 and out["skipped"] == 0


def _hidden_before_then_edited_away(db: Any, *, last: str = "hide") -> tuple[str, str, str]:
    """ "Hide it" of before, then the sentence edited, so the detail itself is gone: what was hidden is not known any more.
    Returns the idea, the name and the gone detail's id."""
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code, title=f"Refunds for {name} are late")
    mid, _ = message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
    hid = _detail_id(db, iid, mid)
    show(db, iid, hid, reason="made_up_example", by=uid)
    _old_hide_it(db, iid, mid, hid, uid)
    if last == "show":
        show(db, iid, hid, reason="made_up_example", by=uid)
    with db.transaction():  # the edit, as the draft stores it
        hide_message(db, iid, "The form came back twice.", by=uid, source_id=mid, gatekeeper=False)
    assert db.execute("SELECT 1 FROM hidden_details WHERE id = %s", (hid,)).fetchone() is None
    # Another name the rules hid, which nobody chose: the job may not guess that it was this one.
    message(db, iid, uid, "Folio 12345678 Aditya Birla came back.", seq=2)
    db.execute("UPDATE ideas SET summary = 'Aditya Birla statements come late' WHERE id = %s", (iid,))
    return iid, name, hid


def test_bld_c264_the_job_names_the_idea_whose_hidden_detail_is_gone_and_changes_nothing(hdb: Any) -> None:
    db = hdb
    iid, name, hid = _hidden_before_then_edited_away(db)

    out = rehidden.run(db, {"ideas": [iid]})

    assert out["skipped"] == 1 and out["copies"] == 0 and out["values"] == 0
    assert _title(db, iid) == f"Refunds for {name} are late"
    summary = db.execute("SELECT summary FROM ideas WHERE id = %s", (iid,)).fetchone()["summary"]
    assert summary == "Aditya Birla statements come late"
    (row,) = _rows(db, iid, rehidden.SKIPPED)
    assert row["actor"] == rehidden.ACTOR and row["reason"] == "detail_gone"
    assert row["after"] == {"hidden_id": hid, "kind": "name", "reason_code": "detail_gone"}
    assert _rows(db, iid, rehidden.CHANGED) == []

    assert rehidden.run(db, {"ideas": [iid]})["skipped"] == 1  # safe twice: one row
    assert len(_rows(db, iid, rehidden.SKIPPED)) == 1


def test_bld_c264_the_job_says_nothing_when_the_persons_last_choice_was_to_show_it(hdb: Any) -> None:
    db = hdb
    iid, _, _ = _hidden_before_then_edited_away(db, last="show")
    assert rehidden.run(db, {"ideas": [iid]})["skipped"] == 0
    assert _rows(db, iid, rehidden.SKIPPED) == []


def test_bld_c264_a_hide_it_of_today_whose_detail_goes_later_is_not_one_to_look_at(hdb: Any) -> None:
    """Every copy was masked when it was pressed, so nothing is left to find."""
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code, title=f"Refunds for {name} are late")
    mid, _ = message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
    hid = _detail_id(db, iid, mid)
    show(db, iid, hid, reason="made_up_example", by=uid)
    hide_again(db, iid, hid, by=uid)
    with db.transaction():
        hide_message(db, iid, "The form came back twice.", by=uid, source_id=mid, gatekeeper=False)
    assert rehidden.run(db, {"ideas": [iid]})["skipped"] == 0
    assert _title(db, iid) == f"Refunds for {mask('name', name)} are late"


def test_bld_c264_one_detail_gone_does_not_stop_the_other_one_on_the_idea(hdb: Any) -> None:
    db = hdb
    iid, _, _ = _hidden_before_then_edited_away(db)
    uid = str(
        db.execute(
            "SELECT m.user_id FROM ideas i JOIN contributor_map m USING (contributor_code) WHERE i.id = %s",
            (iid,),
        ).fetchone()["user_id"]
    )
    phone = made_up()[2]
    mid, _ = message(db, iid, uid, f"Call {phone} after 6.", seq=3)
    hid = _detail_id(db, iid, mid, "phone")
    show(db, iid, hid, reason="made_up_example", by=uid)
    db.execute("UPDATE ideas SET often = %s WHERE id = %s", (f"Each time {phone} rings", iid))
    _old_hide_it(db, iid, mid, hid, uid)

    out = rehidden.run(db, {"ideas": [iid]})

    assert out["skipped"] == 1 and out["values"] == 1 and out["copies"] == 1
    often = db.execute("SELECT often FROM ideas WHERE id = %s", (iid,)).fetchone()["often"]
    assert often == f"Each time {mask('phone', phone)} rings"


# ---- a build -------------------------------------------------------------------------------------------------


def test_bld_c264_a_build_keeps_words_the_persons_own_text_still_shows(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    _coded(db, uid, iid)
    built = {"title": CODE_TITLE, "summary": "The SMS only says R07.", "pinned": []}
    assert _written(db, iid, "title", built) == built
    assert _written(db, iid, "often", "Each time R07 comes") == "Each time R07 comes"


def test_bld_c264_a_build_masks_a_found_value_its_source_no_longer_shows(hdb: Any) -> None:
    """A late find (the gatekeeper's re-check, the names pass) masks the messages; a build that read them before may not
    write the value back."""
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code)
    message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
    built = _written(
        db, iid, "title", {"title": f"Refunds for {name} are late", "summary": None, "pinned": []}
    )
    assert built["title"] == f"Refunds for {mask('name', name)} are late"


def test_bld_c264_a_build_always_masks_what_the_person_chose_to_hide(hdb: Any) -> None:
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code)
    hid = _chosen_then_typed_alone(db, uid, iid, name)
    built = {"title": f"{name} waits a week", "summary": f"We told {name} to wait.", "pinned": []}
    stored = _written(db, iid, "title", built)
    assert stored["title"] == f"{mask('name', name)} waits a week" and name not in stored["summary"]

    show(db, iid, hid, reason="made_up_example", by=uid)  # their latest choice
    assert _written(db, iid, "title", built) == built


# ---- previews and match reasons --------------------------------------------------------------------------------


def test_bld_c264_a_preview_reads_as_the_idea_itself_does(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, shared=True, title=CODE_TITLE)
    _coded(db, uid, iid)
    near = idea(db, person(db)[1])
    match = _match(_ref(db, iid), CODE_TITLE, f"Close match: {CODE_TITLE}")
    (stored,) = _written(db, near, "similar", [match])
    assert stored == match
    _keep(db, near, match)
    desk.settle_preview(db, iid, near)
    assert _kept(db, near) == match
    assert rehidden.run(db, {"ideas": [iid, near]})["copies"] == 0 and _kept(db, near) == match


def test_bld_c264_a_preview_of_an_idea_with_an_empty_summary_reads_as_the_idea_does(hdb: Any) -> None:
    """The preview then shows the neutral summary (`similar.preview`), so that is what the idea itself shows."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, shared=True)
    _coded(db, uid, iid)
    neutral = "The SMS only says R07."
    db.execute(
        "UPDATE ideas SET summary = '', canvas = jsonb_build_object('neutral_summary', %s::text) WHERE id = %s",
        (neutral, iid),
    )
    near = idea(db, person(db)[1])
    match = _match(_ref(db, iid), _title(db, iid))
    match["idea"]["in_their_words"] = neutral
    assert _written(db, near, "similar", [match]) == [match]


def test_bld_c264_a_preview_masks_a_found_value_the_idea_no_longer_shows(hdb: Any) -> None:
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code, shared=True, title="Refunds are late")  # corrected since the list was read
    message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
    message(
        db, iid, uid, f"We told {name} to wait a week.", seq=2
    )  # the desk reads this; everyone reads a preview
    near = idea(db, person(db)[1])
    (stored,) = _written(db, near, "similar", [_match(_ref(db, iid), f"Refunds for {name} are late")])
    assert stored["idea"]["title"] == f"Refunds for {mask('name', name)} are late"


def _reason_kept(db: Any, near: str, iid: str, reason: str) -> str:
    """What a match that has this reason in hand stores."""
    with db.transaction():
        matching.save(db, near, [matching.Found(iid, "related", reason, 0.9)], "drafting")
    return str(
        db.execute(
            "SELECT reason FROM similar_links WHERE idea_uuid = %s AND other_idea_uuid = %s", (near, iid)
        ).fetchone()["reason"]
    )


@pytest.mark.parametrize("hidden_on", ["the other idea", "the draft"])
def test_bld_c264_a_match_reason_keeps_words_that_idea_still_shows(hdb: Any, hidden_on: str) -> None:
    db = hdb
    uid, code = person(db)
    near_uid, near_code = person(db)
    iid = idea(db, code, shared=True, title=CODE_TITLE)
    near = idea(db, near_code, title="")  # a draft's title is in its panel
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'title', 'filled', %s)",
        (near, Jsonb({"title": CODE_TITLE, "summary": None, "pinned": []})),
    )
    _coded(db, *((uid, iid) if hidden_on == "the other idea" else (near_uid, near)))
    assert (
        _reason_kept(db, near, iid, "Related: both ask what R07 means") == "Related: both ask what R07 means"
    )


@pytest.mark.parametrize("hidden_on", ["the other idea", "the draft"])
def test_bld_c264_a_match_reason_masks_what_was_chosen_or_is_no_longer_shown(
    hdb: Any, hidden_on: str
) -> None:
    db = hdb
    chosen, found = made_up_name(), made_up_name()
    uid, code = person(db)
    near_uid, near_code = person(db)
    iid = idea(db, code, shared=True, title="Refunds are late")
    near = idea(db, near_code, title="Refunds reach the investor late")
    who, where = (uid, iid) if hidden_on == "the other idea" else (near_uid, near)
    _chosen_then_typed_alone(db, who, where, chosen)
    message(db, where, who, f"Folio {made_up()[0]} belongs to {found}. It came back.", seq=3)
    # Typed by hand, alone, after the hide: the rules leave it, but the person had chosen to hide this name.
    db.execute("UPDATE ideas SET title = %s WHERE id = %s", (f"{chosen} waits a week", where))
    stored = _reason_kept(db, near, iid, f"Related: both mention {chosen} and {found}")
    assert stored == f"Related: both mention {mask('name', chosen)} and {mask('name', found)}"
