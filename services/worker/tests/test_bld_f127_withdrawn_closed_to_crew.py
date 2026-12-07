"""BLD-F127 (DEC-171, the product lead's answer to P23, option (b)): while an idea is withdrawn, its crew open none of
its files: the idea's own, the conversation's, or an answer's. Not picked and merged stay as DEC-170 and BLD-F126 left
them. No database: the rule alone; the routes with the database are in `test_bld_f127_withdrawn_closed_to_crew_db.py`.
"""

from __future__ import annotations

import pytest

from attachments import files as F

ROWS = (
    {"purpose": "idea"},
    {"purpose": "conversation"},
    {"purpose": "idea", "answer_id": "an-answer"},
)


@pytest.mark.parametrize("row", ROWS, ids=("own", "conversation", "answer"))
def test_bld_f127_withdrawn_every_file_closes_to_the_crew(row: dict[str, str]) -> None:
    assert F.closed_to_crew({**row, "idea_status": "withdrawn"}) is True


@pytest.mark.parametrize("row", ROWS[1:], ids=("conversation", "answer"))
@pytest.mark.parametrize("status", ("not_picked", "merged"))
def test_bld_f127_not_picked_or_merged_still_close_only_what_s09_lists(
    row: dict[str, str], status: str
) -> None:
    assert F.closed_to_crew({**row, "idea_status": status}) is False


@pytest.mark.parametrize("row", ROWS, ids=("own", "conversation", "answer"))
def test_bld_f127_restored_every_file_opens_to_the_crew_again(row: dict[str, str]) -> None:
    for status in ("checking", "with_review_desk"):  # what a restore sets (ideapage/withdraw.py `restore`)
        assert F.closed_to_crew({**row, "idea_status": status}) is False
