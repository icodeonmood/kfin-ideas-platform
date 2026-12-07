"""BLD-F126 (DEC-170, W-624): once an idea is not picked, withdrawn or merged, its crew's earlier links to its own files
stop opening. S-09 already shows the crew of such an idea no files (BLD-F125); the files route (`GET /files/:id` and
`/view`) now agrees, so a saved "View" link never opens after S-09 says "nobody else can see it now". Conversation
files are not the idea's own files and keep their rights (S-08). No database: the rule alone; the route's tests with
the database are in `test_bld_f126_closed_crew_links_db.py`.
"""

from __future__ import annotations

import pytest

from attachments import files as F
from ideapage import colleague

CLOSED = ("not_picked", "withdrawn", "merged")
# Closed for team-up but not withdrawn: the conversation stays open to the crew there (DEC-170). A withdrawn idea
# closes everything to them (DEC-171, BLD-F127, `test_bld_f127_withdrawn_closed_to_crew.py`).
NOT_WITHDRAWN = ("not_picked", "merged")
# Every other idea status (`ideas_status_check`, E-ENUMS.idea-status); a draft's files stay the uploader's anyway.
OPEN = ("draft", "checking", "with_review_desk", "needs_you", "picked", "being_built", "shipped", "not_now")


@pytest.mark.parametrize("status", CLOSED)
def test_bld_f126_the_idea_s_own_file_closes_to_the_crew_when_the_idea_closes(status: str) -> None:
    assert F.closed_to_crew({"purpose": "idea", "idea_status": status}) is True


@pytest.mark.parametrize("status", OPEN)
def test_bld_f126_the_idea_s_own_file_stays_open_to_the_crew_while_the_idea_is_open(status: str) -> None:
    assert F.closed_to_crew({"purpose": "idea", "idea_status": status}) is False


@pytest.mark.parametrize("status", NOT_WITHDRAWN)
def test_bld_f126_a_conversation_file_keeps_its_rights_when_the_idea_closes(status: str) -> None:
    assert F.closed_to_crew({"purpose": "conversation", "idea_status": status}) is False


@pytest.mark.parametrize("status", NOT_WITHDRAWN)
def test_bld_f126_an_answer_s_file_keeps_its_rights_when_the_idea_closes(status: str) -> None:
    # S-08 lists an answer's checked files to the crew (convo/reads.py `_answer_files`, DEC-129); S-09 never does, so
    # only the files S-09 lists close (lane B's review of a6e3018a, lane E's W-626)
    assert F.closed_to_crew({"purpose": "idea", "answer_id": "an-answer", "idea_status": status}) is False


def test_bld_f126_the_route_closes_on_the_same_statuses_that_close_s09_s_team_up_card() -> None:
    # S-09 gives the crew no files on exactly these (colleague.py, BLD-F125); the route must never drift from it.
    assert set(F.CREW_CLOSED) == set(colleague.CLOSED_FOR_TEAM_UP) == set(CLOSED)
