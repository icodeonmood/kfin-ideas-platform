"""BLD-B292 (lane E's week-of-30-Nov item (3), its default; DEC-107, BLD-B280, BLD-B288): a sent answer that kept its
words, or a file, and lost a file its sharer removed after sending says so under them, on S-R2 (`desk.reads`) and on
the sharer's idea page (`desk.asking.answers_by_part`): "A file sent with this answer was removed.", "2 files sent
with this answer were removed.". Remove names the answer in its `file.removed` audit row (IDs only); a removal before
the answer was sent never counts; B280's line still stands alone for an answer left with nothing; each page read
counts once for all its answers. Synthetic people and files only (non-negotiable 11). A database test: it runs in CI
only (BLD-A251)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from attachments import files as F
from attachments import store
from core.db import Conn
from desk import asking, reads
from desk import store as desk_store
from desk.questions import ANSWER_FILE_REMOVED_NOTE, ANSWER_FILES_REMOVED
from tests import convo_fixtures as fx
from tests import desk_fixtures as f
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes what the helpers made)

WORDS = "Branch R07 only."
TWO = "2 files sent with this answer were removed."


@pytest.fixture
def repo(company_repo: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    from core.config import get_settings

    monkeypatch.setenv("COMPANY_REPO_PATH", str(company_repo))
    get_settings.cache_clear()
    yield company_repo
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture
def cast(db: Conn, repo: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    _ = repo
    monkeypatch.setattr(store, "delete", lambda bucket, key: None)  # no object store here
    f.install_fake_notify(monkeypatch)
    kavya = f.person(db, "Kavya Menon")
    return {
        "kavya": kavya, "meera": f.person(db, "Meera Iyer", roles=("reviewer",)), "idea": f.idea(db, kavya),
    }  # fmt: skip


def _ask(db: Conn, cast: dict[str, Any], n: int) -> dict[str, Any]:
    return asking.send_set(
        db, cast["idea"]["idea_id"], cast["meera"]["id"],
        {"questions": [{"part": "evidence", "text": f"Can you add the November call log for branch R0{i}?"}
                       for i in range(1, n + 1)],
         "time_to_answer": "3d"},
        f.at(16, 9),
    )  # fmt: skip


def _file(db: Conn, cast: dict[str, Any], name: str) -> str:
    return str(
        fx.attachment(db, cast["idea"], cast["kavya"], file_state="checked", name=name, purpose="idea")
    )


def _desk(db: Conn, cast: dict[str, Any]) -> list[dict[str, Any]]:
    return [q["answer"] for q in reads._questions(db, cast["idea"]["id"], f.at(17, 9))["evidence"]]


def _sharer(db: Conn, cast: dict[str, Any]) -> list[dict[str, Any]]:
    return asking.answers_by_part(db, cast["idea"]["id"], cast["kavya"]["code"])["evidence"]


def test_BLD_B292_remove_names_the_answer_in_its_audit_row_ids_only(db: Conn, cast: dict[str, Any]) -> None:
    idea, kavya = cast["idea"], cast["kavya"]
    sent = _ask(db, cast, 1)
    on_answer, on_idea = _file(db, cast, "call-log-1.xlsx"), _file(db, cast, "branch-list.xlsx")
    asking.save_answer(db, sent["questions"][0]["id"], kavya["id"], WORDS, [on_answer], f.at(16, 10))
    assert asking.send_answers(db, sent["id"], kavya["id"], f.at(16, 13))["sent"] == 1
    row = db.execute("SELECT answer_id FROM attachments WHERE id = %s", (on_answer,)).fetchone()
    assert row is not None and row["answer_id"] is not None
    answer_id = row["answer_id"]
    F.remove(db, on_answer, kavya["id"])
    F.remove(db, on_idea, kavya["id"])
    after = {
        r["after"]["file_id"]: r["after"]
        for r in db.execute(
            "SELECT after FROM audit_log WHERE entity = %s AND action = 'file.removed'",
            (f"idea:{idea['id']}",),
        ).fetchall()
    }
    assert after[on_answer]["answer_id"] == str(answer_id)
    assert set(after[on_answer]) == {"file_id", "state", "kind", "answer_id"}  # IDs, a state and a kind only
    assert "answer_id" not in after[on_idea]  # a file not on an answer names none


def test_BLD_B292_S_R2_and_S_06_say_a_file_was_removed_under_a_kept_answer(
    db: Conn, cast: dict[str, Any]
) -> None:
    kavya = cast["kavya"]
    sent = _ask(db, cast, 4)
    q1, q2, q3, q4 = (q["id"] for q in sent["questions"])
    a, b, c = _file(db, cast, "log-a.xlsx"), _file(db, cast, "log-b.xlsx"), _file(db, cast, "log-c.xlsx")
    d, e, g = _file(db, cast, "log-d.xlsx"), _file(db, cast, "log-e.xlsx"), _file(db, cast, "log-g.xlsx")
    asking.save_answer(db, q1, kavya["id"], WORDS, [a], f.at(16, 10))  # words, its one file removed
    asking.save_answer(db, q2, kavya["id"], WORDS, [b, c], f.at(16, 10))  # words, both files removed
    asking.save_answer(db, q3, kavya["id"], "", [d], f.at(16, 10))  # no words, its only file removed: B280
    asking.save_answer(db, q4, kavya["id"], "", [e, g], f.at(16, 10))  # no words, one of two files removed
    assert asking.send_answers(db, sent["id"], kavya["id"], f.at(16, 13))["sent"] == 4
    for x in (a, b, c, d, e):
        F.remove(db, x, kavya["id"])  # DEC-107: the sharer may remove a file after sending

    notes = [ANSWER_FILE_REMOVED_NOTE, TWO, None, ANSWER_FILE_REMOVED_NOTE]
    desk = _desk(db, cast)
    assert [x["removed_note"] for x in desk] == notes
    assert [x["files_removed"] for x in desk] == [None, None, ANSWER_FILES_REMOVED, None]
    assert [x["text"] or "" for x in desk] == [WORDS, WORDS, "", ""]  # an answer with no words reads None
    assert [[y["name"] for y in x["files"]] for x in desk] == [[], [], [], ["log-g.xlsx"]]
    for viewer in (kavya["code"], None):
        rows = asking.answers_by_part(db, cast["idea"]["id"], viewer)["evidence"]
        assert [r["removed_note"] for r in rows] == notes, viewer
        assert [r["files_removed"] for r in rows] == [None, None, ANSWER_FILES_REMOVED, None], viewer


def test_BLD_B292_a_file_removed_before_sending_never_counts(db: Conn, cast: dict[str, Any]) -> None:
    kavya = cast["kavya"]
    sent = _ask(db, cast, 1)
    kept = _file(db, cast, "log-kept.xlsx")
    asking.save_answer(db, sent["questions"][0]["id"], kavya["id"], WORDS, [kept], f.at(16, 10))
    assert asking.send_answers(db, sent["id"], kavya["id"], f.at(16, 13))["sent"] == 1
    answer = db.execute(
        "SELECT id, sent_at FROM answers WHERE question_id = %s", (sent["questions"][0]["id"],)
    ).fetchone()
    assert answer is not None
    # A file taken off the answer while it was still being written: Remove's row, dated before the answer was sent
    db.execute(
        "INSERT INTO audit_log (actor, action, entity, after, at) VALUES (%s, 'file.removed', %s, %s, %s)",
        (f"user:{kavya['id']}", f"idea:{cast['idea']['id']}",
         Jsonb({"file_id": "ATT-2026-000001", "state": "checked", "kind": "file", "answer_id": str(answer["id"])}),
         answer["sent_at"] - dt.timedelta(minutes=5)),
    )  # fmt: skip
    assert [x["removed_note"] for x in _desk(db, cast)] == [None]
    assert [r["removed_note"] for r in _sharer(db, cast)] == [None]
    # One at the moment of sending counts (audit_log is append-only, so it is a second row, not the first moved)
    db.execute(
        "INSERT INTO audit_log (actor, action, entity, after, at) VALUES (%s, 'file.removed', %s, %s, %s)",
        (f"user:{kavya['id']}", f"idea:{cast['idea']['id']}",
         Jsonb({"file_id": "ATT-2026-000002", "state": "checked", "kind": "file", "answer_id": str(answer["id"])}),
         answer["sent_at"]),
    )  # fmt: skip
    assert [x["removed_note"] for x in _desk(db, cast)] == [ANSWER_FILE_REMOVED_NOTE]
    assert [r["removed_note"] for r in _sharer(db, cast)] == [ANSWER_FILE_REMOVED_NOTE]


def test_BLD_B292_each_page_read_counts_once_for_all_its_answers(
    db: Conn, cast: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    kavya = cast["kavya"]
    sent = _ask(db, cast, 3)
    for q in sent["questions"]:
        asking.save_answer(db, q["id"], kavya["id"], WORDS, [], f.at(16, 10))
    assert asking.send_answers(db, sent["id"], kavya["id"], f.at(16, 13))["sent"] == 3
    calls: list[int] = []
    real = desk_store.removed_after_sending

    def counted(conn: Conn, idea_uuid: Any, answer_ids: Any) -> dict[str, int]:
        ids = list(answer_ids)
        calls.append(len(ids))
        return real(conn, idea_uuid, ids)

    monkeypatch.setattr(desk_store, "removed_after_sending", counted)  # S-R2 imports it when it reads
    monkeypatch.setattr(asking, "removed_after_sending", counted)
    _desk(db, cast)
    _sharer(db, cast)
    assert calls == [3, 3]  # one grouped count per page, for all three answers
