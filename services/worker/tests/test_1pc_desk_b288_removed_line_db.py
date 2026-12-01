"""BLD-B288 (the lead's L1 of 1 Dec; DEC-107, BLD-B280): a sent answer whose only file its sharer removed after sending
reads S-R2's own line on the sharer's idea page too, "The file sent with this answer was removed.", never a blank
answer (`desk.asking.answers_by_part`'s `files_removed`). An answer whose file is only held from this reader (still
being checked, BLD-B287) is not "removed": it has its file. Synthetic people and files only (non-negotiable 11). A
database test: it runs in CI only (BLD-A251)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from attachments import files as F
from attachments import store
from core.db import Conn
from desk import asking
from desk.questions import ANSWER_FILES_REMOVED
from tests import convo_fixtures as fx
from tests import desk_fixtures as f
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes what the helpers made)

WORDS = "Branch R07 only."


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


def test_BLD_B288_S_06_a_sent_answer_emptied_by_remove_reads_s_r2s_line(
    db: Conn, cast: dict[str, Any]
) -> None:
    idea, kavya = cast["idea"], cast["kavya"]
    sent = asking.send_set(
        db, idea["idea_id"], cast["meera"]["id"],
        {"questions": [{"part": "evidence", "text": f"Can you add the November call log for branch R0{i}?"}
                       for i in (1, 2, 3)],
         "time_to_answer": "3d"},
        f.at(16, 9),
    )  # fmt: skip
    gone = fx.attachment(db, idea, kavya, file_state="checked", name="call-log-1.xlsx", purpose="idea")
    kept = fx.attachment(db, idea, kavya, file_state="checked", name="call-log-2.xlsx", purpose="idea")
    held = fx.attachment(db, idea, kavya, file_state="checking", name="call-log-3.xlsx", purpose="idea")
    q1, q2, q3 = (q["id"] for q in sent["questions"])
    asking.save_answer(db, q1, kavya["id"], "", [gone], f.at(16, 10))
    asking.save_answer(db, q2, kavya["id"], WORDS, [kept], f.at(16, 10))
    asking.save_answer(db, q3, kavya["id"], "", [held], f.at(16, 10))
    assert asking.send_answers(db, sent["id"], kavya["id"], f.at(16, 13))["sent"] == 3
    F.remove(db, gone, kavya["id"])  # DEC-107: the sharer may remove a file after sending
    F.remove(db, kept, kavya["id"])

    for viewer in (kavya["code"], None):
        rows = asking.answers_by_part(db, idea["id"], viewer)["evidence"]
        assert [r["files_removed"] for r in rows] == [ANSWER_FILES_REMOVED, None, None], viewer
        assert [(r["answer"] or "").strip() for r in rows] == ["", WORDS, ""], viewer
    # the held file is Kavya's row, and only hers; to anyone else that answer has nothing to show (no line, no file)
    assert (
        asking.answers_by_part(db, idea["id"], kavya["code"])["evidence"][2]["files"][0]["check"]
        == "checking"
    )
    assert asking.answers_by_part(db, idea["id"], None)["evidence"][2]["files"] == []
