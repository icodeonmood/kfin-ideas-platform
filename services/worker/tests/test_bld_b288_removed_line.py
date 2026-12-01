"""BLD-B288 (the lead's L1 of 1 Dec): lane E's `ideapage.sharer._answers_under` keeps a sent answer whose only file was
removed after sending and passes S-R2's line, so S-06 never shows a blank answer. Pure."""

from __future__ import annotations

import datetime as dt
from typing import Any

from desk.questions import ANSWER_FILES_REMOVED
from ideapage.sharer import _answers_under

NOW = dt.datetime(2026, 11, 16, 15, 0, tzinfo=dt.UTC)
AT = "2026-11-16T05:00:00+00:00"


def test_bld_b288_an_answer_emptied_by_remove_keeps_its_place_with_the_line() -> None:
    raw: dict[str, list[dict[str, Any]]] = {
        "evidence": [
            {
                "question_id": "q1",
                "answer": "",
                "answered_at": AT,
                "files": [],
                "files_removed": ANSWER_FILES_REMOVED,
            },
            {"question_id": "q2", "answer": "", "answered_at": AT, "files": [], "files_removed": None},
        ]
    }
    got = _answers_under(raw, "evidence", NOW, names_desk=False)
    assert [(a["id"], a["text"], a.get("files_removed")) for a in got] == [("q1", "", ANSWER_FILES_REMOVED)]
