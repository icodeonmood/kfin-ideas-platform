"""BLD-F126 (DEC-170, W-624): once an idea is not picked, withdrawn or merged, a crew member's earlier link to one of its
files no longer opens it. While the idea is open the crew open its checked files (BLD-F125, P-PRODUCT.privacy), so the
link is real; after it closes, `GET /files/:id` and `/view` answer the crew as they answer anyone off the crew: not
found. The sharer and the review desk still open it. A conversation file is not the idea's own file and keeps its
rights for the crew (S-08). And S-09 gives the crew of a closed idea no files (BLD-F125's `team_up` gate, lane B's
note).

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
from tests import convo_fixtures as fx

NOW = fx.at(18, 11, 0)  # Wednesday 18 November 2026, IST
CLOSED = ("not_picked", "withdrawn", "merged")


@pytest.fixture
def db(db: Any) -> Iterator[Any]:
    """The shared `db` fixture, plus clean-up: the people and ideas made here are deleted when the test ends."""
    yield db
    fx.clean(db)


def _add(db: Any, idea: dict[str, Any], by: dict[str, str], name: str, *, purpose: str, minute: int,
         entry: str | None = None, answer: str | None = None) -> str:  # fmt: skip
    """One checked file, as the checks leave it, written directly `minute` minutes after the idea was shared."""
    att = F._next_id(db)
    db.execute(
        "INSERT INTO attachments (id, idea_uuid, uploaded_by_code, uploaded_by_user, name, mime, bytes, store_key, "
        "state, kind, file_state, checks, purpose, conversation_entry_id, answer_id, created_at) "
        "VALUES (%s, %s, %s, %s, %s, 'application/pdf', 2048, %s, 'clean', 'file', 'checked', %s, %s, %s, %s, %s)",
        (att, idea["id"], by["code"], by["id"], name, f"clean/{att}", Jsonb({}), purpose, entry, answer,
         idea["shared_at"] + dt.timedelta(minutes=minute)),
    )  # fmt: skip
    return att


@pytest.fixture
def world(db: Any) -> dict[str, Any]:
    """Nandini's idea with one checked file of its own, one in its conversation and one on her answer to the review
    desk's question; Vikram on its crew; Lakshmi on the review desk, who asked."""
    nandini = fx.person(db, "Nandini Rao")
    vikram = fx.person(db, "Vikram Shetty", city="Bengaluru")
    lakshmi = fx.person(db, "Lakshmi Narayan", roles=(("reviewer", None),))
    idea = fx.idea(
        db, nandini, title="Branch staff retype the same KYC form twice", shared_at=fx.at(16, 10, 0)
    )
    fx.join_crew(db, idea, vikram, fx.at(17, 9, 0))
    entry = db.execute(
        "INSERT INTO conversation_entries (idea_uuid, type, author_code) VALUES (%s, 'message', %s) RETURNING id",
        (idea["id"], nandini["code"]),
    ).fetchone()["id"]
    own = _add(db, idea, nandini, "kyc-retype-tally-week-46.pdf", purpose="idea", minute=1)
    talk = _add(
        db, idea, nandini, "counter-queue-photo-notes.pdf", purpose="conversation", minute=2, entry=str(entry)
    )
    set_id = fx.question_set(db, idea, lakshmi, ("evidence",), fx.at(17, 12, 0))
    fx.answer_all(db, set_id, nandini, fx.at(17, 15, 0))
    answer = db.execute(
        "SELECT a.id FROM answers a JOIN questions q ON q.id = a.question_id WHERE q.set_id = %s", (set_id,)
    ).fetchone()["id"]
    answered = _add(
        db, idea, nandini, "kyc-form-sample-masked.pdf", purpose="idea", minute=3, answer=str(answer)
    )
    return {
        "idea": idea, "nandini": nandini, "vikram": vikram, "lakshmi": lakshmi,
        "own": own, "talk": talk, "answered": answered,
    }  # fmt: skip


def _close(db: Any, idea: dict[str, Any], status: str) -> None:
    db.execute("UPDATE ideas SET status = %s WHERE id = %s", (status, idea["id"]))


def _refused(fn: Any, *args: Any) -> F.FileRefused:
    with pytest.raises(F.FileRefused) as e:
        fn(*args)
    return e.value


def test_bld_f126_while_the_idea_is_open_the_crew_open_its_checked_file(
    db: Any, world: dict[str, Any]
) -> None:
    w = world
    got = F.get_item(db, w["own"], w["vikram"]["id"])
    assert got["view_url"] == f"/api/files/{w['own']}/view"


@pytest.mark.parametrize("status", CLOSED)
def test_bld_f126_once_the_idea_closes_the_crew_s_earlier_link_no_longer_opens(
    db: Any, world: dict[str, Any], status: str
) -> None:
    w = world
    _close(db, w["idea"], status)
    for route in (F.get_item, F.content):
        e = _refused(route, db, w["own"], w["vikram"]["id"])
        assert (e.status, e.code) == (404, "not_found"), route.__name__  # as for anyone off the crew
    opened = db.execute(
        "SELECT count(*) AS n FROM audit_log WHERE entity = %s AND action = 'file.opened'",
        (f"idea:{w['idea']['id']}",),
    ).fetchone()["n"]
    assert opened == 0


@pytest.mark.parametrize("status", CLOSED)
def test_bld_f126_once_the_idea_closes_the_sharer_and_the_desk_still_open_it(
    db: Any, world: dict[str, Any], status: str
) -> None:
    w = world
    _close(db, w["idea"], status)
    for who in ("nandini", "lakshmi"):
        assert F.get_item(db, w["own"], w[who]["id"])["view_url"] == f"/api/files/{w['own']}/view", who


# Withdrawn is left out: a withdrawn idea closes its conversation's files to the crew too (DEC-171, BLD-F127,
# `test_bld_f127_withdrawn_closed_to_crew_db.py`).
@pytest.mark.parametrize("status", ("not_picked", "merged"))
def test_bld_f126_a_conversation_file_keeps_its_rights_for_the_crew(
    db: Any, world: dict[str, Any], status: str
) -> None:
    w = world
    before = F.get_item(db, w["talk"], w["vikram"]["id"])
    assert (
        before["view_url"] == f"/api/files/{w['talk']}/view"
    )  # the crew open a checked conversation file (DEC-129)
    _close(db, w["idea"], status)
    after = F.get_item(db, w["talk"], w["vikram"]["id"])
    assert (after["state"], after.get("view_url")) == (before["state"], before.get("view_url"))


@pytest.mark.parametrize("status", CLOSED)
def test_bld_f126_s09_gives_the_crew_of_a_closed_idea_no_files(
    db: Any, world: dict[str, Any], status: str
) -> None:
    w = world
    while_open = idea_view(db, w["idea"]["idea_id"], w["vikram"]["id"], now=NOW)
    assert [f["id"] for f in while_open["page"]["files"]] == [
        w["own"]
    ]  # open: listed, the conversation's file not
    _close(db, w["idea"], status)
    v = idea_view(db, w["idea"]["idea_id"], w["vikram"]["id"], now=NOW)
    assert "files" not in v["page"]
    page = json.dumps(v, default=str)
    assert w["own"] not in page and "kyc-retype-tally-week-46.pdf" not in page


# Withdrawn is left out: an idea can be withdrawn only before the review desk opens it (withdraw.py), so before any
# question, and an answer's file never sits on a withdrawn idea.
@pytest.mark.parametrize("status", ("not_picked", "merged"))
def test_bld_f126_an_answer_s_file_keeps_opening_for_the_crew_as_s08_lists_it(
    db: Any, world: dict[str, Any], status: str
) -> None:
    # S-08 lists an answer's checked files to the crew (convo/reads.py `_answer_files`, DEC-129), and the conversation
    # stays open to them on these, so its View keeps opening (lane B's review of a6e3018a, lane E's W-626)
    w = world
    view = f"/api/files/{w['answered']}/view"
    assert F.get_item(db, w["answered"], w["vikram"]["id"])["view_url"] == view
    _close(db, w["idea"], status)
    assert F.get_item(db, w["answered"], w["vikram"]["id"])["view_url"] == view
