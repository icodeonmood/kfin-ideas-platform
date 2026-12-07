"""BLD-F125: on S-09 the crew see the idea's own checked files, under "Attached" (P-PRODUCT.privacy: "Attached files
(after checking)" are for the sharer, crew, desk and committee). Files only: a link stays off S-09 for the crew until
the lead decides P18. DEC-107 holds: a file with a customer detail found never reaches the crew, nor one closed while it
is looked at again (BLD-B296). Nobody off the crew gets the key, so S-09.rules/1 still holds for colleagues.

Synthetic people and files only (non-negotiable 11).
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from attachments import files as F
from ideapage.route import idea_view
from onepc.context import seal_text
from tests import convo_fixtures as fx

NOW = fx.at(18, 11, 0)  # Wednesday 18 November 2026, IST
# A checked file closed only while it is looked at again for a value hidden since (BLD-B296, `attachments/look.py`)
LOOKED = {"was": "checked", "at": "2026-11-17T16:00:00+05:30"}


@pytest.fixture
def db(db: Any) -> Iterator[Any]:
    """The shared `db` fixture, plus clean-up: the people and ideas made here are deleted when the test ends."""
    yield db
    fx.clean(db)


def _add(
    db: Any,
    idea: dict[str, Any],
    by: dict[str, str],
    name: str,
    *,
    state: str | None,
    minute: int,
    kind: str = "file",
    purpose: str = "idea",
    answer: str | None = None,
    entry: str | None = None,
    checks: dict[str, Any] | None = None,
    hidden_note: str | None = None,
    old_state: str = "clean",
) -> str:
    """One attachments row as the checks leave it, written directly, `minute` minutes after the idea was shared."""
    att = F._next_id(db)
    link = kind == "link"
    db.execute(
        "INSERT INTO attachments (id, idea_uuid, uploaded_by_code, uploaded_by_user, name, mime, bytes, store_key, "
        "state, kind, file_state, checks, purpose, answer_id, conversation_entry_id, hidden_note, link_scope, "
        "url_encrypted, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (att, idea["id"], by["code"], by["id"], name, None if link else "application/pdf", 0 if link else 2048,
         None if link else f"clean/{att}", old_state, kind, state, Jsonb(checks or {}), purpose, answer, entry,
         hidden_note, "internal" if link else None,
         seal_text("attachments", "url_encrypted", att, f"https://{name}") if link else None,
         idea["shared_at"] + dt.timedelta(minutes=minute)),
    )  # fmt: skip
    return att


@pytest.fixture
def world(db: Any) -> dict[str, Any]:
    """Revathi's idea with eight attachments of every kind the crew must or must not see on S-09; Arjun on its crew,
    Kunal who left it, Farah who never joined."""
    revathi = fx.person(db, "Revathi Iyer")
    arjun = fx.person(db, "Arjun Menon", city="Chennai")
    kunal = fx.person(db, "Kunal Bhatt", city="Pune")
    farah = fx.person(db, "Farah Siddiqui", city="Mumbai")
    meera = fx.person(db, "Meera Pillai", roles=(("reviewer", None),))
    idea = fx.idea(db, revathi, shared_at=fx.at(16, 10, 0))
    fx.join_crew(db, idea, arjun, fx.at(17, 9, 0))
    fx.join_crew(db, idea, kunal, fx.at(17, 9, 30))
    fx.leave_crew(db, idea, kunal)

    set_id = fx.question_set(db, idea, meera, ("often",), fx.at(17, 12, 0))
    fx.answer_all(db, set_id, revathi, fx.at(17, 15, 0))
    answer = db.execute(
        "SELECT a.id FROM answers a JOIN questions q ON q.id = a.question_id WHERE q.set_id = %s", (set_id,)
    ).fetchone()["id"]
    entry = db.execute(
        "INSERT INTO conversation_entries (idea_uuid, type, author_code) VALUES (%s, 'message', %s) RETURNING id",
        (idea["id"], revathi["code"]),
    ).fetchone()["id"]

    # (key, name, file_state, the rest of the row), added a minute apart in this order
    rows: list[tuple[str, str, str, dict[str, Any]]] = [
        ("checked", "branch-queue-log.pdf", "checked", {}),
        ("hidden", "rejection-codes-week-46.pdf", "hidden_checked", {"hidden_note": "Folio hidden"}),
        ("found", "counter-register-scan.pdf", "personal_data_found", {"checks": {"found": ["phone"]}}),
        ("checking", "sms-templates-draft.pdf", "checking", {"old_state": "quarantine"}),
        ("look", "redemption-desk-notes.pdf", "personal_data_found", {"checks": {"look": LOOKED}}),
        ("link", "intranet.kfintech.com/ops/rejection-codes", "ok", {"kind": "link"}),
        (
            "conversation",
            "counter-photo-notes.pdf",
            "checked",
            {"purpose": "conversation", "entry": str(entry)},
        ),
        ("answer", "answer-attachment-tally.pdf", "checked", {"answer": str(answer)}),
    ]
    ids = {
        key: _add(db, idea, revathi, name, state=state, minute=n, **rest)
        for n, (key, name, state, rest) in enumerate(rows, start=1)
    }
    names = {key: name for key, name, _, _ in rows}
    return {
        "idea": idea,
        "revathi": revathi,
        "arjun": arjun,
        "kunal": kunal,
        "farah": farah,
        "ids": ids,
        "names": names,
    }


def _s09(db: Any, w: dict[str, Any], who: str) -> dict[str, Any]:
    v = idea_view(db, w["idea"]["idea_id"], w[who]["id"], now=NOW)
    assert v["screen"] == "S-09"
    return v


NEVER = ("found", "checking", "look", "link", "conversation", "answer")


def test_bld_f125_s09_the_crew_see_the_ideas_own_checked_files_in_order(
    db: Any, world: dict[str, Any]
) -> None:
    w = world
    files = _s09(db, w, "arjun")["page"]["files"]
    assert [f["id"] for f in files] == [w["ids"]["checked"], w["ids"]["hidden"]]
    assert [f["state"] for f in files] == ["checked", "hidden_checked"]
    assert [f["state_label"] for f in files] == ["Checked", "Checked, details hidden"]
    assert files[1]["hidden_note"] == "Folio hidden"
    for f in files:
        assert f["kind"] == "file"
        assert f["view_url"] == f"/api/files/{f['id']}/view"  # the masked copy, A-API.files
        assert "problem" not in f  # the found line is the uploader's alone (BLD-B289)
        assert "url" not in f


@pytest.mark.parametrize("left_out", NEVER)
def test_bld_f125_dec107_p18_the_crew_never_get_a_found_unchecked_link_conversation_or_answer_file(
    db: Any, world: dict[str, Any], left_out: str
) -> None:
    w = world
    page = json.dumps(_s09(db, w, "arjun"), default=str)
    assert w["ids"][left_out] not in page
    assert w["names"][left_out] not in page


@pytest.mark.parametrize("who", ["farah", "kunal"])
def test_bld_f125_s09_rules_1_off_the_crew_no_files_at_all(db: Any, world: dict[str, Any], who: str) -> None:
    w = world
    v = _s09(db, w, who)
    assert "files" not in v["page"]
    page = json.dumps(v, default=str)
    for k in w["ids"]:
        assert w["ids"][k] not in page
        assert w["names"][k] not in page


def test_bld_f125_s09_the_crew_of_an_idea_with_no_files_get_an_empty_list(db: Any) -> None:
    sunil = fx.person(db, "Sunil Rao")
    divya = fx.person(db, "Divya Nair", city="Kochi")
    idea = fx.idea(
        db, sunil, title="Nominee forms come back for one missing tick", shared_at=fx.at(16, 11, 0)
    )
    fx.join_crew(db, idea, divya, fx.at(17, 10, 0))
    v = idea_view(db, idea["idea_id"], divya["id"], now=NOW)
    assert v["page"]["files"] == []
