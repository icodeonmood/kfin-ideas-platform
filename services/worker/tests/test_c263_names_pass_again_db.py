"""The names pass runs once more on r8 (BLD-C263; L-HIDE.detect, DEC-103, non-negotiable 4). r7's rules ended a name's
sentence at "Dr.", so a text stored then kept "Dr. Ramesh Verma" visible beside a hidden folio. r8's rules reach back
over the title (BLD-C256, BLD-C259), but the pass that applies the rules to stored texts (BLD-C252) had finished on r7
and did not run again. Its audit row now carries the rule set, so a finished r7 row does not count for r8.

The queueing tests give the pass an audit name of their own: `audit_log` is append-only, so a full run in one test
would count in the next. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Iterator
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from hide import backfill, show
from hide import detect as hide_detect
from hide.core import scope_for
from tests.test_hide_store import (
    count,
    hdb,
    idea,
    made_up,
    masked_message,
    message,
    pass_counts,
    person,
    sealed_done,
)

__all__ = ["hdb"]  # the fixture, used by name

NAME = "Ramesh Verma"
R7_ENTITY = "job:hide.names_backfill"  # what r7's full run wrote, as it is on a server that ran it
NO_LEAD = re.compile(r"(?!)")  # r7's rule: no title or initial before a name reaches back


def whole_or_not_at_all(_text: str, people: Iterable[Any], finds: list[Any]) -> list[Any]:
    """r7's rule, and r8's: a name that runs into another find is dropped whole (BLD-C270 hides its rest)."""
    return [p for p in people if all(f.end <= p.start or f.start >= p.end for f in finds)]


def test_bld_c263_the_audit_name_carries_the_rule_set_and_the_job_keeps_its_name() -> None:
    """A finished r7 run does not count for r8. The job's type and dedupe key stay r7's (`JOB`), so a job left over
    from r7 still has a handler and counts as r8's run."""
    assert backfill.JOB == "hide.names_backfill"
    assert backfill.ENTITY == f"{R7_ENTITY}:{backfill.RULES}" != R7_ENTITY
    assert backfill.SOME != backfill.ENTITY


# ---- what it hides -----------------------------------------------------------------------------------------


@pytest.mark.stack
def test_bld_c263_a_name_r7_left_visible_after_a_title_hides_in_every_copy(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = hdb
    folio = made_up()[0]
    uid, code = person(db)
    iid = idea(db, code)
    with monkeypatch.context() as r7:
        r7.setattr(hide_detect, "_LEAD", NO_LEAD)
        first, _ = message(db, iid, uid, f"Folio {folio} belongs to Dr. {NAME}. The form came back twice.")
        second, _ = message(db, iid, uid, f"{NAME} called the branch again.", seq=2)
        assert backfill.run(db, {"ideas": [iid]})["details"] == 0  # r7's own pass left it
    assert folio not in masked_message(db, first) and NAME in masked_message(db, first)
    assert NAME in masked_message(db, second)
    done = sealed_done(db, first), sealed_done(db, second)
    calls = count(db, "SELECT count(*) AS n FROM llm_calls WHERE ref_id = %s", scope_for(iid))

    out = backfill.run(db, {"ideas": [iid]})

    assert out["texts"] == 2 and out["details"] == 1 and out["other_copies"] >= 1
    assert NAME not in masked_message(db, first) and folio not in masked_message(db, first)
    assert "belongs to Dr. " in masked_message(db, first)  # only the name hides
    assert NAME not in masked_message(db, second)
    # No model call, the gatekeeper's re-check is left as it was, and the audit row has counts only.
    assert count(db, "SELECT count(*) AS n FROM llm_calls WHERE ref_id = %s", scope_for(iid)) == calls
    assert (sealed_done(db, first), sealed_done(db, second)) == done
    audit = db.execute(
        "SELECT entity, after FROM audit_log WHERE action = %s ORDER BY id DESC LIMIT 1", (backfill.DONE,)
    ).fetchone()
    assert audit["entity"] == backfill.SOME
    assert audit["after"] == out and all(isinstance(n, int) for n in out.values())

    masked = masked_message(db, first), masked_message(db, second)
    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(texts=2)
    assert (masked_message(db, first), masked_message(db, second)) == masked


@pytest.mark.stack
def test_bld_c263_a_name_the_person_chose_to_show_stays_shown(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The likely case on a server that ran r7: r7 hid a name, its typer chose "Show it", and r8's pass reads the same
    text again for the name after "Dr."."""
    db = hdb
    folio, pan, _, _ = made_up()
    uid, code = person(db)
    iid = idea(db, code)
    with monkeypatch.context() as r7:
        r7.setattr(hide_detect, "_LEAD", NO_LEAD)
        mid, _ = message(db, iid, uid, f"Anita Sharma gave PAN {pan}. Folio {folio} belongs to Dr. {NAME}.")
    shown = db.execute(
        "SELECT id FROM hidden_details WHERE idea_uuid = %s AND source_id = %s AND kind = 'name'", (iid, mid)
    ).fetchall()
    assert len(shown) == 1
    hid = str(shown[0]["id"])
    show(db, iid, hid, reason="made_up_example", by=uid)
    assert "Anita Sharma" in masked_message(db, mid) and NAME in masked_message(db, mid)

    assert backfill.run(db, {"ideas": [iid]})["details"] == 1

    row = db.execute("SELECT state, reason FROM hidden_details WHERE id = %s", (hid,)).fetchone()
    assert (row["state"], row["reason"]) == ("shown", "made_up_example")
    seen = masked_message(db, mid)
    assert "Anita Sharma" in seen and NAME not in seen and pan not in seen and folio not in seen


@pytest.mark.stack
@pytest.mark.parametrize(
    ("phrase", "still_shown"),
    [
        (f"Dr. {NAME}", True),  # it starts before the name
        (f"{NAME}, Pune", True),  # it starts with the name, and was there first
        ("Verma", False),  # it starts inside the name
    ],
)
def test_bld_c263_a_shown_gatekeeper_find_over_the_same_name_as_it_is_today(
    hdb: Any, monkeypatch: pytest.MonkeyPatch, phrase: str, still_shown: bool
) -> None:
    """Pinned, not chosen here (lane E's question on BLD-C263). The person chose to show a gatekeeper find, and r8's
    rules find the name with another span. Both details are kept; where they overlap, the masked copy takes the one
    that starts first (`core.layout`). The idea's other copies of the name hide in every case."""
    db = hdb
    folio = made_up()[0]
    uid, code = person(db)
    iid = idea(db, code)
    text = f"Folio {folio} belongs to Dr. {NAME}, Pune. The form came back twice."
    start = text.index(phrase)
    found = hide_detect.Found(start, start + len(phrase), "name", phrase, "gatekeeper")
    with monkeypatch.context() as r7:
        r7.setattr(hide_detect, "_LEAD", NO_LEAD)
        r7.setattr(hide_detect, "gatekeeper_finds", lambda *_a, **_k: hide_detect.Gate([found], checked=True))
        r7.setattr(hide_detect, "_outside", whole_or_not_at_all)
        mid, _ = message(db, iid, uid, text, gatekeeper=True)
        row = db.execute(
            "SELECT id FROM hidden_details WHERE idea_uuid = %s AND source_id = %s AND found_by = 'gatekeeper'",
            (iid, mid),
        ).fetchone()
        assert row is not None
        hid = str(row["id"])
        show(db, iid, hid, reason="made_up_example", by=uid)
        other, _ = message(db, iid, uid, f"{NAME} called the branch again.", seq=2)
    assert NAME in masked_message(db, mid) and NAME in masked_message(db, other)

    backfill.run(db, {"ideas": [iid]})

    state = db.execute("SELECT state, reason FROM hidden_details WHERE id = %s", (hid,)).fetchone()
    assert (state["state"], state["reason"]) == ("shown", "made_up_example")
    assert (NAME in masked_message(db, mid)) is still_shown
    assert folio not in masked_message(db, mid)
    assert NAME not in masked_message(db, other)
    masked = masked_message(db, mid)
    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(texts=2)
    assert masked_message(db, mid) == masked


# ---- when it runs ------------------------------------------------------------------------------------------


@pytest.fixture
def fresh(hdb: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """No pass queued, and an audit name no other test has finished. A full run reads no text here: the test database
    holds other tests' texts."""

    def clear() -> None:
        hdb.execute("DELETE FROM jobs WHERE type = %s", (backfill.JOB,))

    entity = f"{R7_ENTITY}:test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(backfill, "ENTITY", entity)
    monkeypatch.setattr(backfill, "SOME", f"{entity}:ideas")
    monkeypatch.setattr(backfill, "_tried", lambda *_a, **_k: None)
    clear()
    try:
        yield hdb
    finally:
        clear()


def _r7_finished(db: Any) -> None:
    """What a full run on r7 leaves behind: its audit row, and its job done under the same dedupe key."""
    db.execute(
        "INSERT INTO audit_log (actor, action, entity, after) VALUES (%s, %s, %s, %s)",
        (backfill.ACTOR, backfill.DONE, R7_ENTITY, Jsonb({"texts": 4, "details": 1, "other_copies": 0})),
    )
    db.execute(
        "INSERT INTO jobs (type, payload, dedupe_key, state) VALUES (%s, '{}', %s, 'done')",
        (backfill.JOB, backfill.JOB),
    )


@pytest.mark.stack
def test_bld_c263_a_finished_r7_run_does_not_stop_r8s_and_a_finished_r8_run_does(fresh: Any) -> None:
    db = fresh
    _r7_finished(db)
    assert backfill.queue_once(db) is not None
    assert backfill.queue_once(db) is None  # queued already

    backfill.run(db, {"ideas": [str(uuid.uuid4())]})  # some ideas only: r8's run has not finished
    db.execute("UPDATE jobs SET state = 'done' WHERE type = %s", (backfill.JOB,))
    assert backfill.queue_once(db) is not None

    backfill.run(db, {})
    db.execute("UPDATE jobs SET state = 'done' WHERE type = %s", (backfill.JOB,))
    assert backfill.queue_once(db) is None


@pytest.mark.stack
@pytest.mark.parametrize("state", ["queued", "running"])
def test_bld_c263_a_job_left_over_from_r7_counts_as_r8s_run(fresh: Any, state: str) -> None:
    """r7's worker stopped before its pass finished. r8 queues no second job; the one left over is run by r8's code,
    with r8's rules, and writes r8's audit row."""
    from jobs.handlers import hide_names_backfill

    db = fresh
    db.execute(
        "INSERT INTO jobs (type, payload, dedupe_key, state) VALUES (%s, '{}', %s, %s)",
        (backfill.JOB, backfill.JOB, state),
    )
    assert backfill.queue_once(db) is None
    hide_names_backfill(db, {})
    db.execute("UPDATE jobs SET state = 'done' WHERE type = %s", (backfill.JOB,))
    assert backfill.queue_once(db) is None
    assert count(db, "SELECT count(*) AS n FROM audit_log WHERE entity = %s", backfill.ENTITY) == 1
