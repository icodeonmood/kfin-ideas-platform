"""BLD-B292 (lane E's week-of-30-Nov item (3), its default): the note under a sent answer that kept its words, or a
file, and lost files after sending, plural from 2; B280's line for an answer left with nothing is unchanged; lane E's
`ideapage.sharer._answers_under` passes the note to S-06. Pure."""

from __future__ import annotations

import datetime as dt
from typing import Any

from desk.questions import ANSWER_FILE_REMOVED_NOTE, ANSWER_FILES_REMOVED, removed_note
from ideapage.sharer import _answers_under

NOW = dt.datetime(2026, 11, 16, 15, 0, tzinfo=dt.UTC)
AT = "2026-11-16T05:00:00+00:00"


def test_bld_b292_the_note_says_how_many_from_two() -> None:
    assert [removed_note(n) for n in (-1, 0, 1, 2, 3)] == [
        None,
        None,
        "A file sent with this answer was removed.",
        "2 files sent with this answer were removed.",
        "3 files sent with this answer were removed.",
    ]
    assert ANSWER_FILE_REMOVED_NOTE == "A file sent with this answer was removed."
    # B280's line stands as it was
    assert ANSWER_FILES_REMOVED == "The file sent with this answer was removed."


def test_bld_b292_s_06_gets_the_note_under_the_kept_words() -> None:
    raw: dict[str, list[dict[str, Any]]] = {
        "evidence": [
            {"question_id": "q1", "answer": "Branch R07 only.", "answered_at": AT, "files": [],
             "files_removed": None, "removed_note": ANSWER_FILE_REMOVED_NOTE},
            {"question_id": "q2", "answer": "Branch R08 too.", "answered_at": AT, "files": [],
             "files_removed": None, "removed_note": None},
        ]
    }  # fmt: skip
    got = _answers_under(raw, "evidence", NOW, names_desk=False)
    assert [(a["id"], a.get("removed_note")) for a in got] == [("q1", ANSWER_FILE_REMOVED_NOTE), ("q2", None)]
    assert "removed_note" not in got[1]  # sent only when there is one
