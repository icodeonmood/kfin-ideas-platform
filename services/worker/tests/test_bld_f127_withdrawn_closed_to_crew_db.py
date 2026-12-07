"""BLD-F127 (DEC-171, the product lead's answer to P23, option (b)): a withdrawn idea is closed to its crew. While it is
withdrawn, a person whose only standing on it is the crew can no longer read or write its conversation and can open
neither the idea's files nor the conversation's files; each answers 404, as for anyone off the idea. A mention does not
reopen it and no "mentioned you" item reaches them. A colleague who reads the conversation only because a message
mentions them is closed the same way (lane E's P25: the sharer is told "Nobody else can see it now", L-SUBMIT.rules/2).
The crew stay on the idea: a restore opens all of it again. The sharer and the review desk see what they saw before.

Synthetic people and files only (non-negotiable 11).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from attachments import files as F
from convo.messages import remove, send
from convo.reads import conversation
from convo.store import Refused
from ideapage import withdraw
from tests import convo_fixtures as fx

NOW = fx.at(17, 10, 30)


@pytest.fixture
def db(db: Any) -> Iterator[Any]:
    """The shared `db` fixture, plus clean-up: the people and ideas made here are deleted when the test ends."""
    yield db
    fx.clean(db)


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Every inbox post, as lane A's `notify.post` receives it."""
    calls: list[dict[str, Any]] = []

    def fake(conn: Any, kind: str, recipients: list[str], **kw: Any) -> None:
        calls.append({"kind": kind, "to": list(recipients), **kw})

    monkeypatch.setattr("convo.adapters.notify_post", fake)
    return calls


def _file(db: Any, idea: dict[str, Any], by: dict[str, str], name: str, *, purpose: str,
          entry: str | None = None) -> str:  # fmt: skip
    """One checked file, as the checks leave it, written directly."""
    att = F._next_id(db)
    db.execute(
        "INSERT INTO attachments (id, idea_uuid, uploaded_by_code, uploaded_by_user, name, mime, bytes, store_key, "
        "state, kind, file_state, checks, purpose, conversation_entry_id, created_at) "
        "VALUES (%s, %s, %s, %s, %s, 'application/pdf', 2048, %s, 'clean', 'file', 'checked', %s, %s, %s, now())",
        (att, idea["id"], by["code"], by["id"], name, f"clean/{att}", Jsonb({}), purpose, entry),
    )  # fmt: skip
    return att


@pytest.fixture
def world(db: Any) -> dict[str, Any]:
    """Pooja's idea at the review desk, not yet opened there (so she may withdraw it): Imran on its crew, Lakshmi on
    the review desk, Deepak mentioned once in its conversation and on nothing else; a checked file of the idea's own
    and one in the conversation."""
    pooja = fx.person(db, "Pooja Kulkarni")
    imran = fx.person(db, "Imran Qureshi", city="Lucknow")
    lakshmi = fx.person(db, "Lakshmi Narayan", roles=(("reviewer", None),))
    deepak = fx.person(db, "Deepak Menon", city="Kochi")
    idea = fx.idea(
        db, pooja, title="Nominee change forms wait a week for a second signature", shared_at=fx.at(16, 10)
    )
    fx.join_crew(db, idea, imran, fx.at(16, 15, 0))
    first = send(db, idea["idea_id"], pooja["id"], {"text": "@Deepak Menon you raised this at the branch too.",
                                                     "mentions": [deepak["id"]]}, at=fx.at(16, 16, 0))  # fmt: skip
    entry = str(first["entry"]["id"])
    own = _file(db, idea, pooja, "nominee-form-wait-days.pdf", purpose="idea")
    talk = _file(db, idea, pooja, "second-signature-queue.pdf", purpose="conversation", entry=entry)
    return {"idea": idea, "pooja": pooja, "imran": imran, "lakshmi": lakshmi, "deepak": deepak,
            "entry": entry, "own": own, "talk": talk}  # fmt: skip


def _refused(fn: Any, *args: Any, **kwargs: Any) -> Any:
    with pytest.raises((Refused, F.FileRefused)) as caught:
        fn(*args, **kwargs)
    return caught.value


def _withdraw(db: Any, w: dict[str, Any]) -> None:
    withdraw.withdraw(db, w["idea"]["idea_id"], w["pooja"]["id"], None, now=fx.at(17, 9, 0))


def _restore(db: Any, w: dict[str, Any]) -> None:
    withdraw.restore(db, w["idea"]["idea_id"], w["pooja"]["id"], now=fx.at(17, 11, 0))


def _status(db: Any, w: dict[str, Any]) -> str:
    return str(db.execute("SELECT status FROM ideas WHERE id = %s", (w["idea"]["id"],)).fetchone()["status"])


def _crew_reaches_everything(db: Any, w: dict[str, Any]) -> None:
    ref, imran = w["idea"]["idea_id"], w["imran"]["id"]
    assert conversation(db, ref, imran, at=NOW)["entries"]
    for att in (w["own"], w["talk"]):
        assert F.get_item(db, att, imran)["view_url"] == f"/api/files/{att}/view"


def test_bld_f127_while_the_idea_is_shared_the_crew_read_write_and_open_its_files(
    db: Any, world: dict[str, Any]
) -> None:
    w = world
    _crew_reaches_everything(db, w)
    assert send(db, w["idea"]["idea_id"], w["imran"]["id"], {"text": "Two branches in Lucknow see it."})[
        "entry"
    ]


def test_bld_f127_withdrawn_the_crew_can_neither_read_nor_write_the_conversation(
    db: Any, world: dict[str, Any]
) -> None:
    w = world
    mine = send(db, w["idea"]["idea_id"], w["imran"]["id"], {"text": "Two branches in Lucknow see it."})
    _withdraw(db, w)
    assert _status(db, w) == "withdrawn"
    ref, imran = w["idea"]["idea_id"], w["imran"]["id"]
    assert _refused(conversation, db, ref, imran, at=NOW).status == 404
    assert _refused(send, db, ref, imran, {"text": "Still here?"}).status == 404
    assert _refused(remove, db, ref, imran, str(mine["entry"]["id"])).status == 404


def test_bld_f127_withdrawn_the_crew_open_neither_the_ideas_files_nor_the_conversations(
    db: Any, world: dict[str, Any]
) -> None:
    w = world
    _withdraw(db, w)
    for att in (w["own"], w["talk"]):
        for route in (F.get_item, F.content):
            e = _refused(route, db, att, w["imran"]["id"])
            assert (e.status, e.code) == (404, "not_found"), (att, route.__name__)


def test_bld_f127_withdrawn_a_mention_neither_reopens_it_nor_reaches_the_crew_or_anyone_off_it(
    db: Any, world: dict[str, Any], told: list[dict[str, Any]]
) -> None:
    w = world
    _withdraw(db, w)
    told.clear()
    sent = send(db, w["idea"]["idea_id"], w["pooja"]["id"],
                {"text": "@Imran Qureshi @Deepak Menon for later.", "mentions": [w["imran"]["id"], w["deepak"]["id"]]},
                at=fx.at(17, 9, 30))  # fmt: skip
    assert sent["entry"]  # the sharer still writes in it
    assert not [c for c in told if c["kind"] == "mention"]
    for who in ("imran", "deepak"):
        assert _refused(conversation, db, w["idea"]["idea_id"], w[who]["id"], at=NOW).status == 404, who


def test_bld_f127_withdrawn_a_colleague_mentioned_earlier_no_longer_reads_it(
    db: Any, world: dict[str, Any]
) -> None:
    w = world
    view = conversation(db, w["idea"]["idea_id"], w["deepak"]["id"], at=NOW)
    assert [e["id"] for e in view["entries"]] == [w["entry"]]  # the message that mentions him, nothing else
    _withdraw(db, w)
    assert _refused(conversation, db, w["idea"]["idea_id"], w["deepak"]["id"], at=NOW).status == 404


def test_bld_f127_withdrawn_the_sharer_and_the_desk_see_what_they_saw_before(
    db: Any, world: dict[str, Any]
) -> None:
    w = world
    ref = w["idea"]["idea_id"]
    before = {
        who: len(conversation(db, ref, w[who]["id"], at=NOW)["entries"]) for who in ("pooja", "lakshmi")
    }
    _withdraw(db, w)
    for who in ("pooja", "lakshmi"):
        assert len(conversation(db, ref, w[who]["id"], at=NOW)["entries"]) >= before[who], who
        for att in (w["own"], w["talk"]):
            assert F.get_item(db, att, w[who]["id"])["view_url"] == f"/api/files/{att}/view", (who, att)


def test_bld_f127_a_restore_opens_it_all_again_for_the_crew_and_the_colleague_mentioned(
    db: Any, world: dict[str, Any]
) -> None:
    w = world
    _withdraw(db, w)
    _restore(db, w)
    assert _status(db, w) != "withdrawn"
    _crew_reaches_everything(db, w)
    assert send(db, w["idea"]["idea_id"], w["imran"]["id"], {"text": "Glad it is back."})["entry"]
    view = conversation(db, w["idea"]["idea_id"], w["deepak"]["id"], at=NOW)
    assert w["entry"] in [e["id"] for e in view["entries"]]
    crew = db.execute(
        "SELECT left_at FROM crew_members WHERE idea_uuid = %s AND contributor_code = %s",
        (w["idea"]["id"], w["imran"]["code"]),
    ).fetchone()
    assert crew["left_at"] is None  # they stayed on the idea all along
