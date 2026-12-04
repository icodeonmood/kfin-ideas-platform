"""BLD-C264, from lane A's review: the second check of the previews a draft stored (`draft.runs._settle_previews`) goes on
past an idea it fails on, and says so in the log with IDs only (non-negotiable 3)."""

from __future__ import annotations

import logging
from typing import Any, cast

import pytest

from draft import runs

DRAFT = "3f1e0c1e-0000-4000-8000-000000000001"
BAD = "3f1e0c1e-0000-4000-8000-00000000000a"
GOOD = "3f1e0c1e-0000-4000-8000-00000000000b"


@pytest.mark.parametrize("times", [1, 2])
def test_bld_c264_a_preview_that_cannot_be_checked_is_tried_again_and_the_others_still_are(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, times: int
) -> None:
    caplog.set_level(logging.DEBUG)
    tried: list[str] = []

    def settle(_conn: Any, idea_uuid: str, kept_on: str) -> None:
        assert kept_on == DRAFT
        tried.append(idea_uuid)
        if idea_uuid == BAD and tried.count(BAD) <= times:
            raise RuntimeError("Kiran Rao")  # an error's text can hold a person's words

    monkeypatch.setattr(runs, "_preview_ideas", lambda *_a: {"IDEA-1": GOOD, "IDEA-2": BAD})
    monkeypatch.setattr(runs.hide_desk, "settle_preview", settle)

    runs._settle_previews(cast(Any, None), DRAFT, [])

    assert tried == [BAD, BAD, GOOD]
    failures = [str(r.__dict__) for r in caplog.records if "preview_not_settled" in str(r.__dict__)]
    assert len(failures) == times
    assert all(BAD in f and "RuntimeError" in f and "Kiran" not in f for f in failures)
