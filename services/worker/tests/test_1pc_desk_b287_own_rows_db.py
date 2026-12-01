"""BLD-B287 (DEC-144 (2)): an answer sent with its only file still being checked is never blank to the person who
sent it. `desk.asking.answers_by_part`, read for the sharer's idea page (S-06), gives the viewer their own files that
are still being checked or that failed, each with its `check`; every other reader gets the files the desk sees only,
as before (non-negotiables 4 and 8). Synthetic people and files only (non-negotiable 11). A database test: it runs
in CI only (BLD-A251)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from core.db import Conn
from desk import asking
from tests import convo_fixtures as fx
from tests import desk_fixtures as f
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes what the helpers made)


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
    f.install_fake_notify(monkeypatch)
    kavya = f.person(db, "Kavya Menon")
    return {
        "kavya": kavya, "meera": f.person(db, "Meera Iyer", roles=("reviewer",)), "idea": f.idea(db, kavya),
        "nisha": f.person(db, "Nisha Rao"),
    }  # fmt: skip


def test_BLD_B287_DEC_144_2_the_sharer_reads_their_own_held_and_failed_files_and_nobody_else_does(
    db: Conn, cast: dict[str, Any]
) -> None:
    idea, kavya = cast["idea"], cast["kavya"]
    sent = asking.send_set(
        db, idea["idea_id"], cast["meera"]["id"],
        {"questions": [{"part": "evidence", "text": "Can you add the November returns count for branch R07?"},
                       {"part": "evidence", "text": "And the call log for that week?"}],
         "time_to_answer": "3d"},
        f.at(16, 9),
    )  # fmt: skip
    q1, q2 = (q["id"] for q in sent["questions"])
    held = fx.attachment(db, idea, kavya, file_state="checking", name="returns-R07.xlsx", purpose="idea")
    ok = fx.attachment(db, idea, kavya, file_state="checked", name="call-log-w47.pdf", purpose="idea")
    failed = fx.attachment(
        db, idea, kavya, file_state="infected", name="call-log-w47-scan.pdf", purpose="idea"
    )
    asking.save_answer(db, q1, kavya["id"], "", [held], f.at(16, 10))  # its only file is still being checked
    asking.save_answer(db, q2, kavya["id"], "Here it is.", [ok, failed], f.at(16, 10))
    out = asking.send_answers(db, sent["id"], kavya["id"], f.at(16, 11))
    assert out["sent"] == 2  # BLD-B287: the held one goes without waiting

    def files(viewer: str | None) -> list[list[tuple[str, str | None]]]:
        rows = asking.answers_by_part(db, idea["id"], viewer)["evidence"]
        return [[(x["id"], x.get("check")) for x in r["files"]] for r in rows]

    # Kavya, who sent them: her held file as "checking", her failed one as "failed", the checked one as before
    assert files(kavya["code"]) == [[(held, "checking")], [(ok, None), (failed, "failed")]]
    # Anyone else (no viewer, or another person): the files the desk sees only, with no `check`
    for viewer in (None, cast["nisha"]["code"]):
        assert files(viewer) == [[], [(ok, None)]], viewer
