"""BLD-B296 (non-negotiable 4, DEC-107, L-HIDE.rules/7), the whole of it: a value hidden on an idea closes the idea's
checked files to the crew in the same step, and each file opens again once it has been read and nothing hidden is in it.
Real files in the dev stack's store, lane C's check, the desk's own "Hide this" and the job runner. Synthetic people, files
and values only (non-negotiable 11). A database test: it runs in CI only (BLD-A251)."""
# ruff: noqa: F811 (`cast` is a fixture of another module: imported once, then named by each test that takes it)

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any

import psycopg
import pytest
from botocore.exceptions import EndpointConnectionError
from psycopg.types.json import Jsonb

from attachments import files as F
from attachments import look, sandbox, store
from attachments.extract import Extracted
from core.config import get_settings
from core.db import Conn
from desk import asking, reads
from desk.store import CUSTOMER_DETAIL, closed_to_look, has_detail
from hide import core as hide_core
from hide import desk as hide_desk
from jobs import handlers  # noqa: F401 (registers the job types)
from jobs.runner import JobWaits, reap_stale, run_one
from tests import desk_fixtures as f
from tests import files as make
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes the people and ideas)
from tests.test_1pc_files_db import _add, _audits, _refused, _row, cast, repo  # noqa: F401 (fixtures)
from tests.test_hide_store import made_up_name as made_up

pytestmark = pytest.mark.stack

CLOSED = {"kavya", "meera", "rohan"}  # who added it, the review desk, the Ones Committee (DEC-107)
OPEN = CLOSED | {"arjun"}  # and the crew
PLAIN = "Calls double on Mondays at the branch."


@pytest.fixture(autouse=True)
def only_these_looks(db: Conn) -> Iterator[None]:
    """No look of another test is in the queue, and none of these stays in it."""
    db.execute("DELETE FROM jobs WHERE type = %s", (F.LOOK_JOB,))
    yield
    db.execute("DELETE FROM jobs WHERE type = %s", (F.LOOK_JOB,))


def checked(db: Conn, cast: dict[str, Any], *lines: str, **target: Any) -> str:
    """A file of Kavya's that passed its checks, one page per line."""
    to = target or {"idea_id": cast["idea"]["idea_id"]}
    att = str(_add(db, cast["kavya"], make.pdf(list(lines)), **to)["id"])
    assert F.check(db, att) == "checked"
    return att


def hide(db: Conn, cast: dict[str, Any], value: str, column: str = "summary") -> None:
    """The review desk hides `value` in one of the idea's own lines."""
    idea, before = str(cast["idea"]["id"]), "Minutes sent to "
    db.execute(
        f"UPDATE ideas SET {column} = %s WHERE id = %s",  # noqa: S608 (fixed names only)
        (f"{before}{value} in the evening.", idea),
    )
    hide_desk.desk_hide(
        db, idea, source_kind="title", source_id=column, start=len(before), end=len(before) + len(value),
        by=cast["meera"]["id"],
    )  # fmt: skip


def opens_for(db: Conn, cast: dict[str, Any], att: str) -> set[str]:
    out = set()
    for who in ("kavya", "arjun", "meera", "rohan", "sam"):
        try:
            F.content(db, att, cast[who]["id"])
        except F.FileRefused:
            continue
        out.add(who)
    return out


def looks(db: Conn, att: str) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in db.execute(
            "SELECT id, state, payload, attempts, last_error FROM jobs WHERE type = %s "
            "AND payload->>'attachment_id' = %s ORDER BY id",
            (F.LOOK_JOB, att),
        ).fetchall()
    ]


def run_look(db: Conn, att: str, *, last_try: bool = False) -> None:
    """The job runner takes this file's look that is waiting, before anything else in the queue."""
    n = db.execute(
        "UPDATE jobs SET run_at = '2000-01-01', attempts = CASE WHEN %s THEN max_attempts - 1 ELSE attempts END "
        "WHERE type = %s AND state = 'queued' AND payload->>'attachment_id' = %s",
        (last_try, F.LOOK_JOB, att),
    ).rowcount
    assert n == 1 and run_one(db, "test-look")


def file_details(db: Conn, att: str) -> list[tuple[str, str, str]]:
    return [
        (str(r["kind"]), str(r["state"]), str(r["found_by"]))
        for r in db.execute(
            "SELECT kind, state, found_by FROM hidden_details WHERE source = 'file' AND source_id = %s ORDER BY id",
            (att,),
        ).fetchall()
    ]


# ---- it closes at once, and opens again ----------------------------------------------------------------------------


def test_BLD_B296_a_hide_closes_the_ideas_files_at_once_and_a_file_without_the_value_opens_again(
    db: Conn, cast: dict[str, Any]
) -> None:
    name, idea = made_up(), str(cast["idea"]["id"])
    att = checked(db, cast, PLAIN)
    before = _row(db, att)
    assert opens_for(db, cast, att) == OPEN

    hide(db, cast, name)

    row = _row(db, att)
    assert (row["file_state"], row["state"]) == (CUSTOMER_DETAIL, "quarantine") and closed_to_look(row)
    assert opens_for(db, cast, att) == CLOSED
    assert _refused(F.get_item, db, att, cast["arjun"]["id"]).code == "not_found"
    assert F.items_for(db, idea, cast["arjun"]["id"]) == []
    for who in CLOSED:  # nobody has found a detail in it, so nobody's row says so
        item = F.get_item(db, att, cast[who]["id"])
        assert (item["state"], item["customer_detail"]) == ("checked", False) and item["view_url"], who
        assert "problem" not in item, who
    [job] = looks(db, att)
    assert (job["state"], job["payload"]) == ("queued", {"attachment_id": att, "scan": False})

    run_look(db, att)

    row = _row(db, att)
    assert (row["file_state"], row["state"], row["checks"]) == ("checked", "clean", before["checks"])
    assert opens_for(db, cast, att) == OPEN and file_details(db, att) == []
    assert _audits(db, idea, "file.closed_to_look") == [{"file_ids": [att]}]
    assert _audits(db, idea, "file.looked_at") == [
        {"file_id": att, "state": "checked", "kinds": [], "count": 0}
    ]


def test_BLD_B296_a_file_with_the_value_in_it_stays_closed_as_one_with_a_detail_found(
    db: Conn, cast: dict[str, Any]
) -> None:
    name, idea = made_up(), str(cast["idea"]["id"])
    att = checked(db, cast, PLAIN, f"Minutes sent to {name.upper()} in the evening.")
    hide(db, cast, name)
    run_look(db, att)

    row = _row(db, att)
    assert (row["file_state"], row["state"]) == (CUSTOMER_DETAIL, "quarantine") and has_detail(row)
    assert (row["checks"]["result"], row["checks"]["found"]) == ("found", [{"kind": "name", "page": 2}])
    assert opens_for(db, cast, att) == CLOSED
    mine = F.get_item(db, att, cast["kavya"]["id"])
    assert (mine["state"], mine["customer_detail"]) == (CUSTOMER_DETAIL, True)
    assert (
        mine["problem"]
        == "Found a name on page 2. Only you, the review desk and the Ones Committee can open it."
    )
    assert F.get_item(db, att, cast["meera"]["id"])["customer_detail"] is True
    assert file_details(db, att) == [("name", "hidden", "reviewer")]

    hide(db, cast, made_up(), "often")  # another hide: it has been found, so it is not looked at again
    assert [j["state"] for j in looks(db, att)] == ["done"] and has_detail(_row(db, att))
    assert look.look(db, att) == CUSTOMER_DETAIL  # nor does a job left over change it

    kept = [
        *_audits(db, idea, "file.closed_to_look"), *_audits(db, idea, "file.looked_at"), row["checks"],
        *(j["payload"] for j in looks(db, att)),
    ]  # fmt: skip
    assert kept and name.lower() not in json.dumps(kept).lower()  # IDs, kinds and counts (non-negotiable 3)


@pytest.mark.parametrize(
    ("hidden", "name", "ends"),
    [
        ("Groww", "Groww", "checked"),
        ("Asha Verma", "Asha Verma", CUSTOMER_DETAIL),
        ("Jaipur Sunita Joshi", "Sunita Joshi", CUSTOMER_DETAIL),
    ],
)
def test_BLD_B296_a_name_only_the_rules_found_is_looked_for_if_it_is_in_our_tables(
    db: Conn, cast: dict[str, Any], hidden: str, name: str, ends: str
) -> None:
    """The rules take "Groww" beside a number for a name. A new file is not read for it either (BLD-C265). A name they found
    together with the place before it is looked for alone (BLD-C272)."""
    att = checked(db, cast, f"{name} calls double on Mondays.")
    hide_desk._copy_detail(db, str(cast["idea"]["id"]), "part", "often", "name", hidden, "patterns")
    hide(db, cast, made_up())
    run_look(db, att)
    assert _row(db, att)["file_state"] == ends and not closed_to_look(_row(db, att))


def test_BLD_B296_the_close_is_part_of_the_hide(db: Conn, cast: dict[str, Any]) -> None:
    """A hide that fails closes nothing and leaves no job."""
    att = checked(db, cast, PLAIN)
    with db.transaction():
        hide(db, cast, made_up())
        assert closed_to_look(_row(db, att)) and len(looks(db, att)) == 1
        raise psycopg.Rollback
    assert _row(db, att)["file_state"] == "checked" and looks(db, att) == []
    assert opens_for(db, cast, att) == OPEN


@pytest.mark.parametrize(
    ("found_by", "again"), [("gatekeeper", False), ("reviewer", False), ("patterns", True)]
)
def test_BLD_B296_every_kind_of_hide_closes_them(
    db: Conn, cast: dict[str, Any], found_by: str, again: bool
) -> None:
    """A find of the assistant's second look, "Hide this", and "Hide it" after "Show it": all go through the sweep."""
    att, idea = checked(db, cast, PLAIN), str(cast["idea"]["id"])
    with db.transaction():
        hide_core.lock(db, idea)
        hide_desk._sweep(db, idea, made_up(), "name", found_by=found_by, again=again)
    assert closed_to_look(_row(db, att)) and opens_for(db, cast, att) == CLOSED


def test_BLD_B296_only_the_ideas_checked_files_close(db: Conn, cast: dict[str, Any]) -> None:
    ref = cast["idea"]["idea_id"]
    other = f.idea(db, cast["kavya"])
    theirs = checked(db, cast, PLAIN, idea_id=other["idea_id"])
    kept = [theirs]
    for state, checks in (
        ("checking", {"type": "pdf"}), ("infected", {"result": "virus"}), ("upload_failed", {"waiting_for": "none"}),
        (CUSTOMER_DETAIL, {"type": "pdf", "result": "found", "found": [{"kind": "pan", "page": 1}]}),
    ):  # fmt: skip
        att = str(_add(db, cast["kavya"], make.pdf([PLAIN]), idea_id=ref)["id"])
        db.execute(
            "UPDATE attachments SET file_state = %s, checks = %s WHERE id = %s", (state, Jsonb(checks), att)
        )
        kept.append(att)
    kept.append(
        str(
            F.accept_link(db, user_id=cast["kavya"]["id"], url="https://example.com/notes", idea_id=ref)["id"]
        )
    )
    columns = ("file_state", "state", "checks")
    before = [[_row(db, a)[c] for c in columns] for a in kept]
    hide(db, cast, made_up())
    assert [[_row(db, a)[c] for c in columns] for a in kept] == before
    assert [looks(db, a) for a in kept] == [[]] * len(kept)
    F.drop(db, _row(db, theirs))  # the cast's clean-up knows its own two ideas only


def test_BLD_B296_a_file_from_before_the_cut_over_closes_only_if_the_gatekeeper_had_read_it(
    db: Conn, cast: dict[str, Any]
) -> None:
    """One the old pipeline passed on the patterns alone is its uploader's only, and a hide must not widen that."""
    read, unread = checked(db, cast, PLAIN), checked(db, cast, PLAIN)
    for att, ran in ((read, True), (unread, False)):
        db.execute(
            "UPDATE attachments SET file_state = NULL, checks = %s WHERE id = %s",
            (Jsonb({"gatekeeper": ran}), att),
        )
    assert opens_for(db, cast, read) == OPEN and opens_for(db, cast, unread) == {"kavya"}
    hide(db, cast, made_up())
    assert opens_for(db, cast, read) == CLOSED and opens_for(db, cast, unread) == {"kavya"}
    assert looks(db, unread) == []
    run_look(db, read)
    assert opens_for(db, cast, read) == OPEN and _row(db, read)["state"] == "clean"


# ---- no hide is missed ---------------------------------------------------------------------------------------------


def _during_the_read(monkeypatch: pytest.MonkeyPatch, act: Callable[[], None]) -> None:
    """`act` once, after the look has read the file's text and before it has decided."""
    read = F._extract
    done: list[int] = []

    def spied(kind: str, data: bytes, types: tuple[str, ...]) -> Extracted:
        got = read(kind, data, types)
        if not done:
            done.append(1)
            act()
        return got

    monkeypatch.setattr(F, "_extract", spied)


@pytest.mark.parametrize("second_is_in_it", [True, False])
def test_BLD_B296_a_hide_while_a_look_is_running_ends_with_the_file_looked_at_for_both_values(
    db: Conn, cast: dict[str, Any], monkeypatch: pytest.MonkeyPatch, second_is_in_it: bool
) -> None:
    """Lane E's case (4 Dec). Only the second value is in the file, if any."""
    first, second = made_up(), made_up()
    att = checked(db, cast, f"Minutes sent to {second} in the evening." if second_is_in_it else PLAIN)
    hide(db, cast, first)
    _during_the_read(monkeypatch, lambda: hide(db, cast, second, "often"))

    run_look(db, att)

    ends = CUSTOMER_DETAIL if second_is_in_it else "checked"
    assert _row(db, att)["file_state"] == ends and not closed_to_look(_row(db, att))
    assert file_details(db, att) == ([("name", "hidden", "reviewer")] if second_is_in_it else [])
    # the second hide could not know what the first look had read, so it left a look of its own: nothing to do now
    assert [j["state"] for j in looks(db, att)] == ["done", "queued"]
    run_look(db, att)
    assert _row(db, att)["file_state"] == ends and [j["state"] for j in looks(db, att)] == ["done", "done"]


def test_BLD_B296_a_file_whose_first_check_is_running_is_checked_for_the_value_too(
    db: Conn, cast: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is no checked file yet, so the hide leaves it alone, and its own check finds the value under the lock."""
    name = made_up()
    data = make.pdf([f"Minutes sent to {name} in the evening."])
    att = str(_add(db, cast["kavya"], data, idea_id=cast["idea"]["idea_id"])["id"])
    _during_the_read(monkeypatch, lambda: hide(db, cast, name))
    assert F.check(db, att) == CUSTOMER_DETAIL
    assert has_detail(_row(db, att)) and looks(db, att) == [] and opens_for(db, cast, att) == CLOSED


def test_BLD_B296_a_hide_just_after_a_look_has_decided_gets_its_own_look(
    db: Conn, cast: dict[str, Any]
) -> None:
    """The file is open again and the runner has not yet marked the job done: the file must not stay closed for good."""
    att = checked(db, cast, PLAIN)
    hide(db, cast, made_up())
    run_look(db, att)
    db.execute("UPDATE jobs SET state = 'running' WHERE id = %s", (looks(db, att)[0]["id"],))
    hide(db, cast, made_up(), "often")
    assert [j["state"] for j in looks(db, att)] == ["running", "queued"]
    assert closed_to_look(_row(db, att))


def test_BLD_B296_several_hides_in_a_row_become_one_read(db: Conn, cast: dict[str, Any]) -> None:
    in_it = made_up()
    att = checked(db, cast, f"Minutes sent to {in_it} in the evening.")
    hide(db, cast, made_up())
    closed_at = _row(db, att)["checks"]["look"]
    hide(db, cast, in_it, "often")
    assert len(looks(db, att)) == 1 and _row(db, att)["checks"]["look"] == closed_at
    run_look(db, att)
    assert has_detail(_row(db, att)) and len(file_details(db, att)) == 1


def test_BLD_B296_a_look_the_worker_never_finished_leaves_the_file_closed_and_is_picked_up_again(
    db: Conn, cast: dict[str, Any]
) -> None:
    """Lane E's case (4 Dec): the worker restarts half-way."""
    att = checked(db, cast, PLAIN)
    hide(db, cast, made_up())
    db.execute(
        "UPDATE jobs SET state = 'running', attempts = 1, locked_by = 'gone', locked_at = now() - interval '11 minutes' "
        "WHERE id = %s",
        (looks(db, att)[0]["id"],),
    )
    assert opens_for(db, cast, att) == CLOSED
    assert reap_stale(db) >= 1
    assert [j["state"] for j in looks(db, att)] == ["queued"] and opens_for(db, cast, att) == CLOSED
    run_look(db, att)
    assert opens_for(db, cast, att) == OPEN


# ---- when it cannot be read ----------------------------------------------------------------------------------------


def test_BLD_B296_a_file_no_try_can_read_stays_closed_as_one_with_a_detail_found(
    db: Conn, cast: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    att, idea = checked(db, cast, PLAIN), str(cast["idea"]["id"])
    hide(db, cast, made_up())

    def unreadable(*_: Any) -> Extracted:
        raise sandbox.ExtractionFailed("timeout")

    monkeypatch.setattr(F, "_extract", unreadable)
    run_look(db, att)
    [job] = looks(db, att)
    assert (job["state"], job["attempts"], job["last_error"]) == ("queued", 1, "look_timeout")
    assert closed_to_look(_row(db, att)) and opens_for(db, cast, att) == CLOSED

    run_look(db, att, last_try=True)
    assert [j["state"] for j in looks(db, att)] == ["dead"]
    row = _row(db, att)
    assert has_detail(row) and row["checks"]["result"] == "look_failed"
    assert opens_for(db, cast, att) == CLOSED
    assert F.get_item(db, att, cast["meera"]["id"])["customer_detail"] is True
    assert _audits(db, idea, "file.looked_at") == [
        {"file_id": att, "state": CUSTOMER_DETAIL, "result": "look_failed"}
    ]
    F.remove(db, att, cast["kavya"]["id"])  # the way out for the person who added it


def test_BLD_B296_while_the_store_is_down_the_look_waits_and_uses_no_try(
    db: Conn, cast: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    att = checked(db, cast, PLAIN)
    hide(db, cast, made_up())
    with monkeypatch.context() as m:

        def down(*_: Any) -> bytes:
            raise EndpointConnectionError(endpoint_url="http://store.test")

        m.setattr(store, "get", down)
        run_look(db, att)
    [job] = looks(db, att)
    assert (job["state"], job["attempts"], job["last_error"]) == ("queued", 0, "waiting_store")
    assert closed_to_look(_row(db, att))
    run_look(db, att)
    assert opens_for(db, cast, att) == OPEN


def test_BLD_B296_a_file_whose_copy_is_gone_stays_closed(db: Conn, cast: dict[str, Any]) -> None:
    att = checked(db, cast, PLAIN)
    hide(db, cast, made_up())
    store.delete(get_settings().s3_bucket_clean, _row(db, att)["store_key"])
    run_look(db, att)
    row = _row(db, att)
    assert has_detail(row) and row["checks"]["result"] == "no_copy"
    assert [j["state"] for j in looks(db, att)] == ["done"]


def test_BLD_B296_a_file_removed_meanwhile_takes_its_look_with_it(db: Conn, cast: dict[str, Any]) -> None:
    att = checked(db, cast, PLAIN)
    hide(db, cast, made_up())
    F.remove(db, att, cast["kavya"]["id"])
    assert looks(db, att) == [] and look.look(db, att) == "missing"


def test_BLD_B296_a_scan_is_looked_at_once_nothing_else_is_due(
    db: Conn, cast: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading a scan can take minutes and the worker runs one job at a time, so an idea just sent goes first."""
    scan, page = checked(db, cast, PLAIN), checked(db, cast, PLAIN)
    db.execute("UPDATE attachments SET checks = checks || '{\"ocr\": true}' WHERE id = %s", (scan,))
    monkeypatch.setattr(look, "HANDLERS", {F.LOOK_JOB: None})  # only these looks count as work here
    hide(db, cast, made_up())
    assert [looks(db, a)[0]["payload"]["scan"] for a in (scan, page)] == [True, False]

    with pytest.raises(JobWaits) as wait:
        look.look(db, scan, scan=True)
    assert (wait.value.code, wait.value.seconds) == ("waiting_turn", look.TURN_S)
    assert closed_to_look(_row(db, scan))

    run_look(db, page)
    run_look(db, scan)
    assert opens_for(db, cast, scan) == opens_for(db, cast, page) == OPEN

    # However much other work there is, its crew does not wait for ever.
    hide(db, cast, made_up(), "often")
    db.execute(
        "UPDATE attachments SET checks = jsonb_set(checks, '{look,at}', to_jsonb(now() - interval '31 minutes')) "
        "WHERE id = %s",
        (scan,),
    )
    assert looks(db, page)[-1]["state"] == "queued" and look.look(db, scan, scan=True) == "checked"


# ---- the rows on screen meanwhile ----------------------------------------------------------------------------------


def test_BLD_B296_the_desk_and_the_edit_page_do_not_call_it_a_customer_detail_until_it_is_one(
    db: Conn, cast: dict[str, Any]
) -> None:
    from submit import edit

    name, idea = made_up(), str(cast["idea"]["id"])
    att = checked(db, cast, f"Minutes sent to {name} in the evening.")

    def rows() -> tuple[list[tuple[Any, ...]], list[str]]:
        desk = reads._checked_files(db, idea, reads.DESK_LISTS)
        return [(x["id"], x["customer_detail"], x["check"]) for x in desk], [
            x["state"] for x in edit._files(db, idea)
        ]

    assert rows() == ([(att, False, "checked")], ["checked"])
    hide(db, cast, name)
    assert rows() == ([(att, False, "checked")], ["checked"])
    assert reads._checked_files(db, idea) == []  # what is read to anyone who may open the checked files only
    run_look(db, att)
    assert rows() == ([(att, True, "checked")], [CUSTOMER_DETAIL])


def test_BLD_B296_an_answers_file_reads_as_before_to_its_sharer_and_the_desk_and_to_no_one_else(
    db: Conn, cast: dict[str, Any]
) -> None:
    ref, kavya, meera = cast["idea"]["idea_id"], cast["kavya"], cast["meera"]
    sent = asking.send_set(
        db, ref, meera["id"],
        {"questions": [{"part": "evidence", "text": "Can you add the call log?"}], "time_to_answer": "3d"},
    )  # fmt: skip
    answer = asking.save_answer(db, sent["questions"][0]["id"], kavya["id"], "Here it is.")
    att = checked(db, cast, PLAIN, answer_id=answer["id"])
    asking.send_answers(db, sent["id"], kavya["id"])
    before = asking.answers_by_part(db, str(cast["idea"]["id"]), viewer_code=kavya["code"])
    hide(db, cast, made_up())
    assert asking.answers_by_part(db, str(cast["idea"]["id"]), viewer_code=kavya["code"]) == before
    [kept] = asking._files(db, [answer["id"]])[answer["id"]]
    assert (kept["id"], kept["state"], kept["customer_detail"]) == (att, CUSTOMER_DETAIL, False)
    # A co-sharer's read keeps the checked files only, by the state the file is in.
    assert asking._only([kept], asking.FILES_CHECKED) == []
    [said] = asking._said([kept])
    assert said["state"] == "checked" and "was" not in said


def test_BLD_B296_a_message_goes_with_a_file_being_looked_at_and_the_crew_get_it_when_it_opens(
    db: Conn, cast: dict[str, Any]
) -> None:
    from convo.messages import send
    from convo.reads import conversation

    ref, kavya = cast["idea"]["idea_id"], cast["kavya"]
    att = checked(db, cast, PLAIN)
    db.execute("UPDATE attachments SET purpose = 'conversation' WHERE id = %s", (att,))
    hide(db, cast, made_up())
    entry = send(db, ref, kavya["id"], {"file_ids": [att]})["entry"]["id"]

    def files(who: str) -> list[list[tuple[Any, ...]]]:
        got = conversation(db, ref, cast[who]["id"])["entries"]
        return [
            [(x["id"], x["state"], x.get("customer_detail")) for x in e["files"]]
            for e in got
            if e["id"] == entry
        ]

    assert files("arjun") == []  # the file is all the message has
    assert files("kavya") == files("meera") == [[(att, "checked", None)]]
    run_look(db, att)
    assert files("arjun") == [[(att, "checked", None)]]
