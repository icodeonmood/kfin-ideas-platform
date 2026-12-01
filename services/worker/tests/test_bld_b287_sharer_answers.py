"""BLD-B287 (DEC-144 (2)), S-06's half, lane E's `ideapage.sharer._answers_under`: a sent answer with no words is
kept when it has files, so the sharer's own file still being checked shows as its row and the answer is never blank
or missing; a question not answered yet stays the questions card's. Pure: the reader's output as a dict."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ideapage.sharer import _answers_under

NOW = dt.datetime(2026, 11, 16, 15, 0, tzinfo=dt.UTC)
AT = "2026-11-16T05:00:00+00:00"
HELD = {"id": "ATT-2026-000971", "name": "returns-R07.xlsx", "state": "checking", "check": "checking"}


def test_bld_b287_a_file_only_answer_shows_with_its_row_and_an_unanswered_question_does_not() -> None:
    raw: dict[str, list[dict[str, Any]]] = {
        "evidence": [
            {"question_id": "q1", "answer": "", "answered_at": AT, "files": [HELD]},
            {"question_id": "q2", "answer": None, "answered_at": None, "files": []},
            {"question_id": "q3", "answer": "Every branch.", "answered_at": AT, "files": []},
            {"question_id": "q4", "answer": "", "answered_at": AT, "files": []},
        ]
    }
    got = _answers_under(raw, "evidence", NOW, names_desk=False)
    assert [(a["id"], a["text"], a["files"]) for a in got] == [
        ("q1", "", [HELD]),
        ("q3", "Every branch.", []),
    ]
    assert all(a["line"].startswith("From your answer to the review desk") for a in got)
