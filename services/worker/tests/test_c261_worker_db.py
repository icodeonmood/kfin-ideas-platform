"""BLD-C261 step 3, the worker (design note v3, lane A passed it; S-04B, L-DRAFT.parts/10; lane E's W-763, W-764): the
newest draft always wins on Tell it. Red first: these fail on main for the reason the note gives for each.

- Every draft read carries the number (`as_of`, step 1) and is one snapshot: a commit in the middle of a read stays out.
- A new build takes over the parts an older build has not finished, and the older build pays for no model call.
- Builds begun in one transaction keep their order (`started_at` is the insert's own clock).
- A build's receipt speaks only for the parts it wrote; one that times out still says it couldn't build the draft.
- Case 11: the person changes the title while the summary builds, and the summary still lands beside their title.
- "Show it" and "Hide it" reply with the number, read with the detail after the change (W-764).

Synthetic words and made-up values only (non-negotiable 11); the fake model route."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import wait as wait_all
from typing import Any

import pytest

from core import killswitch
from core.config import get_settings
from core.db import connect
from draft import runs, store
from draft.store import Device, Owner
from gateway import AgentFailed, limits
from gateway.routes import FAKE_SCRIPT
from tests import helpers

LAPTOP = Device("laptop", "laptop-device-0261")
WORDS = (
    "Investors who change their bank mandate at the branch wait a week before the new mandate shows, so they call "
    "the branch again and again to ask about it."
)
MORE = "Investors now call 60 times a day about it."  # the rules read it as about how often (`often`)
MINE = "Mandates wait a week at the branch"
TOKEN = "lane-c-newest-wins-test-token-0123456789"
COULDNT = "We couldn't build the draft just now. Your words are saved. Try again."


@pytest.fixture
def drafting(db: Any, test_database: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Any, Owner]]:
    get_settings.cache_clear()
    killswitch.clear_cache()
    limits.reset()
    FAKE_SCRIPT.clear()
    monkeypatch.setattr(runs, "_open", lambda: connect(helpers.db_url(test_database), autocommit=True))
    runs._means_cache.update(at=0.0, means=None)
    tag = uuid.uuid4().hex[:6]
    uid = db.execute(
        "INSERT INTO users (emp_id_hash, name, email, first_name) VALUES (%s, 'Synthetic Sharer', %s, 'Synthetic') "
        "RETURNING id",
        (f"h-c261-{tag}", f"sharer.c261.{tag}@kfintech.example"),
    ).fetchone()["id"]
    code = f"CTR-{tag}"
    db.execute("INSERT INTO contributor_map (contributor_code, user_id) VALUES (%s, %s)", (code, uid))
    yield db, Owner(str(uid), code)
    killswitch.clear_cache()
    get_settings.cache_clear()


def _rows(db: Any, idea: str) -> dict[str, dict[str, Any]]:
    rows = db.execute(
        "SELECT key, state, value, run_id FROM idea_parts WHERE idea_uuid = %s", (idea,)
    ).fetchall()
    return {str(r["key"]): {**r, "run_id": str(r["run_id"]) if r["run_id"] else None} for r in rows}


def _calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The parts the model is asked for, in order."""
    asked: list[str] = []
    real = runs.run_agent

    def counted(agent: str, inputs: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        asked.append(str(inputs.get("part")))
        return real(agent, inputs, *args, **kwargs)

    monkeypatch.setattr(runs, "run_agent", counted)
    return asked


# ---- the number, and one snapshot -------------------------------------------------------------------------------


def test_bld_c261_every_draft_read_carries_the_number_and_it_rises_when_a_part_lands(drafting: Any) -> None:
    db, owner = drafting
    idea, run_id = store.create(db, owner, LAPTOP, text=WORDS)
    assert run_id
    first = store.view(db, owner, idea, LAPTOP)
    assert isinstance(first["as_of"], int)
    runs.execute(run_id)
    after = store.view(db, owner, idea, LAPTOP)
    assert after["as_of"] > first["as_of"]
    live = store.live(db, owner, idea, run_id)
    assert isinstance(live["as_of"], int) and live["as_of"] >= after["as_of"]


def test_bld_c261_a_draft_read_is_one_snapshot_and_a_commit_in_the_middle_stays_out(
    drafting: Any, test_database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A part changed by another connection while the read is out: this reply keeps the part as it was and a lower
    number; the next read has the change and a higher one. On main each query reads what is committed at that moment."""
    db, owner = drafting
    idea, run_id = store.create(db, owner, LAPTOP, text=WORDS)
    assert run_id
    runs.execute(run_id)
    before = _rows(db, idea)["often"]["value"]
    real = runs.means

    def a_commit_meanwhile(conn: Any) -> dict[str, int]:
        with connect(helpers.db_url(test_database), autocommit=True) as other:
            other.execute(
                "UPDATE idea_parts SET value = to_jsonb(%s::text) WHERE idea_uuid = %s AND key = 'often'",
                ("Twice a week at one branch", idea),
            )
        return real(conn)

    monkeypatch.setattr(runs, "means", a_commit_meanwhile)
    out = store.view(db, owner, idea, LAPTOP)
    monkeypatch.setattr(runs, "means", real)
    assert out["parts"]["often"]["value"] == before
    again = store.view(db, owner, idea, LAPTOP)
    assert again["parts"]["often"]["value"] == "Twice a week at one branch"
    assert again["as_of"] > out["as_of"]


def test_bld_c261_a_draft_is_never_read_inside_an_open_transaction(drafting: Any) -> None:
    """Inside one, a read can see its own change, which a read elsewhere cannot, under the same number."""
    db, owner = drafting
    idea, run_id = store.create(db, owner, LAPTOP, text=WORDS)
    with db.transaction():
        db.execute("SELECT 1")
        with pytest.raises(RuntimeError):
            store.view(db, owner, idea, LAPTOP)
        with pytest.raises(RuntimeError):
            store.live(db, owner, idea, run_id)


# ---- the take-over ------------------------------------------------------------------------------------------------


def test_bld_c261_a_new_build_takes_over_the_parts_an_older_build_has_not_finished(
    drafting: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Case 7: a second build plans only the title ("Suggest again", or a message that changes only it) while the
    first still builds the rest. The second owns everything still building, so one build fills every slot, and the
    first asks the model for nothing. On main, How often stays the first build's."""
    db, owner = drafting
    idea, first = store.create(db, owner, LAPTOP, text=WORDS)
    assert first
    building = {k for k, r in _rows(db, idea).items() if r["state"] == "updating"}
    assert {"title", "often"} <= building
    with db.transaction():
        second = runs.begin(db, idea, trigger="unpin", only=["title"])
    assert second
    now = _rows(db, idea)
    still = {k for k, r in now.items() if r["state"] == "updating"}
    assert building <= still
    assert {now[k]["run_id"] for k in still} == {second}
    taken = db.execute("SELECT parts FROM draft_runs WHERE id = %s", (second,)).fetchone()["parts"]
    assert still <= set(taken)
    asked = _calls(monkeypatch)
    runs.execute(first)
    assert asked == []
    runs.execute(second)
    assert not [k for k, r in _rows(db, idea).items() if r["state"] == "updating"]


def test_bld_c261_a_part_an_older_build_queued_is_not_asked_once_a_newer_build_has_it(
    drafting: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The older build listed the part before the take-over: just before the model call it looks again."""
    db, owner = drafting
    idea, first = store.create(db, owner, LAPTOP, text=WORDS)
    assert first
    _, second = store.add_message(db, owner, idea, LAPTOP, text=MORE)
    assert second
    asked = _calls(monkeypatch)
    runs._run_part(first, idea, "often", runs.words(db, idea))
    assert asked == []
    assert _rows(db, idea)["often"]["run_id"] == second
    assert _rows(db, idea)["often"]["state"] == "updating"


def test_bld_c261_a_build_with_no_parts_of_its_own_takes_over_nothing(drafting: Any) -> None:
    """Guard: "Suggest again" on a part the person has pinned plans nothing, starts no build and takes nothing."""
    db, owner = drafting
    idea, first = store.create(db, owner, LAPTOP, text=WORDS)
    store.set_part(db, owner, idea, "often", LAPTOP, {"value": "About 20 times a week"})
    before = _rows(db, idea)
    with db.transaction():
        assert runs.begin(db, idea, trigger="unpin", only=["often"]) is None
    assert _rows(db, idea) == before
    assert {r["run_id"] for r in before.values() if r["state"] == "updating"} == {first}


def test_bld_c261_builds_begun_in_one_transaction_keep_their_order(drafting: Any) -> None:
    """`started_at` is each insert's own clock, not the transaction's start, so the newest build is the newest."""
    db, owner = drafting
    idea, first = store.create(db, owner, LAPTOP, text=WORDS)
    assert first
    runs.execute(first)
    with db.transaction():
        a = runs.begin(db, idea, trigger="retry")
        b = runs.begin(db, idea, trigger="retry")
    assert a and b
    at = {
        str(r["id"]): r["started_at"]
        for r in db.execute("SELECT id, started_at FROM draft_runs WHERE id = ANY(%s)", ([a, b],)).fetchall()
    }
    assert at[a] < at[b]


# ---- the receipt --------------------------------------------------------------------------------------------------


def test_bld_c261_an_older_build_does_not_repeat_what_a_newer_one_did(
    drafting: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An edit builds everything again, so the newer build owns every part. It ends first and drafts the title; the
    older one ends after it and wrote nothing, so its receipt says nothing about the title (on main it says "Drafted a
    title" too: it compares the parts before and after, whoever wrote them)."""
    db, owner = drafting
    idea, first = store.create(db, owner, LAPTOP, text=WORDS)
    message = str(db.execute("SELECT id FROM idea_messages WHERE idea_uuid = %s", (idea,)).fetchone()["id"])
    _, second = store.edit_message(db, owner, idea, message, LAPTOP, text=WORDS + " " + MORE)
    assert first and second
    real_wait = runs.wait

    def the_newer_ends_first(futures: Any, timeout: float | None = None) -> Any:
        runs.wait = real_wait  # only the older build's own wait
        runs.execute(second)
        return real_wait(futures, timeout=timeout)

    monkeypatch.setattr(runs, "wait", the_newer_ends_first)
    runs.execute(first)
    newer = db.execute("SELECT receipt FROM draft_runs WHERE id = %s", (second,)).fetchone()["receipt"]
    older = db.execute("SELECT receipt FROM draft_runs WHERE id = %s", (first,)).fetchone()["receipt"]
    assert any(line.startswith("Drafted a title") for line in newer)
    assert not any(line.startswith("Drafted a title") for line in older)


def test_bld_c261_a_build_whose_parts_never_answer_still_says_it_could_not_build_the_draft(
    drafting: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guard: parts settled at the time limit write no time of their own (`part_ms`), and still count."""
    db, owner = drafting
    _, run_id = store.create(db, owner, LAPTOP, text=WORDS)
    assert run_id
    let_go = threading.Event()

    def never_in_time(*_a: Any, **_k: Any) -> Any:
        let_go.wait(10)
        raise AgentFailed("timeout")

    out: list[Any] = []

    def none_in_time(futures: Any, timeout: Any = None) -> Any:
        out.extend(futures)
        return set(), set(futures)

    monkeypatch.setattr(runs, "run_agent", never_in_time)
    monkeypatch.setattr(runs, "wait", none_in_time)
    try:
        runs.execute(run_id)
    finally:
        let_go.set()
        # The parts finish writing before the next test empties the tables (lane A's N5).
        wait_all(out, timeout=30)
    receipt = db.execute("SELECT receipt FROM draft_runs WHERE id = %s", (run_id,)).fetchone()["receipt"]
    assert COULDNT in receipt


def test_bld_c261_a_build_that_built_a_part_the_person_then_changed_does_not_say_it_could_not_build_the_draft(
    drafting: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lane A's N1: the build wrote How often, the person then set their own, and every other part failed. It did
    build a part, so its receipt does not say it could not build the draft (as on main)."""
    db, owner = drafting
    idea, first = store.create(db, owner, LAPTOP, text=WORDS)
    assert first
    with db.transaction():
        run_id = runs.begin(db, idea, trigger="unpin", only=["title", "often", "who"])
    assert run_id

    class _Answer:
        dropped: tuple[str, ...] = ()

        def __init__(self, data: dict[str, Any]) -> None:
            self.data = data

    def only_often(_agent: str, inputs: dict[str, Any], *_a: Any, **_k: Any) -> Any:
        if inputs.get("part") == "often":
            return _Answer({"often": "again and again", "evidence": ["again and again"]})
        raise AgentFailed("timeout")

    real_finish = runs.finish

    def theirs_first(conn: Any, rid: str, *, before: Any) -> None:
        store.set_part(db, owner, idea, "often", LAPTOP, {"value": "About 20 times a week"})
        real_finish(conn, rid, before=before)

    monkeypatch.setattr(runs, "run_agent", only_often)
    monkeypatch.setattr(runs, "finish", theirs_first)
    runs.execute(run_id)
    rows = _rows(db, idea)
    assert rows["often"]["state"] == "pinned"
    assert rows["title"]["state"] == "failed"
    receipt = db.execute("SELECT receipt FROM draft_runs WHERE id = %s", (run_id,)).fetchone()["receipt"]
    assert COULDNT not in receipt


# ---- case 11: the half that is being built ------------------------------------------------------------------------


def test_bld_c261_case_11_the_title_changed_while_the_summary_builds_keeps_the_title_and_the_summary_lands(
    drafting: Any,
) -> None:
    db, owner = drafting
    idea, run_id = store.create(db, owner, LAPTOP, text=WORDS)
    assert run_id and _rows(db, idea)["title"]["state"] == "updating"
    store.set_part(db, owner, idea, "title", LAPTOP, {"value": MINE})
    runs.execute(run_id)
    title = _rows(db, idea)["title"]
    assert title["value"]["title"] == MINE
    assert title["value"]["pinned"] == ["title"]
    assert title["value"]["summary"], "the summary's answer has somewhere to land"
    assert title["state"] == "filled"


def test_bld_c261_case_11_the_title_changed_between_the_read_and_the_write_stays(
    drafting: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards the lock in `_write`: the build read the title before the person changed it."""
    db, owner = drafting
    idea, run_id = store.create(db, owner, LAPTOP, text=WORDS)
    assert run_id
    real = runs._prior

    def changed_after_the_read(conn: Any, idea_uuid: str, key: str) -> Any:
        out = real(conn, idea_uuid, key)
        if key == "title":
            store.set_part(db, owner, idea, "title", LAPTOP, {"value": MINE})
        return out

    monkeypatch.setattr(runs, "_prior", changed_after_the_read)
    runs.execute(run_id)
    title = _rows(db, idea)["title"]
    assert title["value"]["title"] == MINE
    assert title["value"]["pinned"] == ["title"]
    assert title["value"]["summary"]


def test_bld_c261_case_11_the_summary_changed_while_the_title_builds_keeps_the_summary_and_the_title_lands(
    drafting: Any,
) -> None:
    """Case 11 the other way round (lane A's review)."""
    db, owner = drafting
    idea, run_id = store.create(db, owner, LAPTOP, text=WORDS)
    assert run_id and _rows(db, idea)["title"]["state"] == "updating"
    store.set_part(db, owner, idea, "summary", LAPTOP, {"value": MINE})
    runs.execute(run_id)
    title = _rows(db, idea)["title"]
    assert title["value"]["summary"] == MINE
    assert title["value"]["pinned"] == ["summary"]
    assert title["value"]["title"], "the title's answer has somewhere to land"
    assert title["state"] == "filled"


def test_bld_c261_case_11_an_empty_answer_keeps_the_summary_the_person_set_after_the_read(
    drafting: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lane A's F1: the model says nothing for the title, and the person set the summary after the build read the
    row. The answer's write must not empty the half they typed."""
    db, owner = drafting
    idea, run_id = store.create(db, owner, LAPTOP, text=WORDS)
    assert run_id
    real_prior, real_result = runs._prior, runs.result_of

    def changed_after_the_read(conn: Any, idea_uuid: str, key: str) -> Any:
        out = real_prior(conn, idea_uuid, key)
        if key == "title":
            store.set_part(db, owner, idea, "summary", LAPTOP, {"value": MINE})
        return out

    def nothing_for_the_title(key: str, data: dict[str, Any], said: Any, prior: Any) -> Any:
        return (None, None, None, []) if key == "title" else real_result(key, data, said, prior)

    monkeypatch.setattr(runs, "_prior", changed_after_the_read)
    monkeypatch.setattr(runs, "result_of", nothing_for_the_title)
    runs.execute(run_id)
    title = _rows(db, idea)["title"]
    assert title["value"] is not None, "the person's summary was emptied"
    assert title["value"]["summary"] == MINE
    assert title["value"]["pinned"] == ["summary"]


# ---- "Show it" and "Hide it" (W-764) ------------------------------------------------------------------------------


def test_bld_c261_show_it_and_hide_it_reply_with_the_number(
    drafting: Any, test_database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import generators
    from fastapi.testclient import TestClient

    db, owner = drafting
    rng = generators.default_rng(261)
    idea, _ = store.create(
        db, owner, LAPTOP, text=f"{WORDS} One investor read out folio {generators.folio(rng)} on the call."
    )
    hid = str(
        db.execute("SELECT id FROM hidden_details WHERE idea_uuid = %s LIMIT 1", (idea,)).fetchone()["id"]
    )
    monkeypatch.setenv("DATABASE_URL", helpers.db_url(test_database))
    monkeypatch.setenv("INTERNAL_API_TOKEN", TOKEN)
    get_settings.cache_clear()
    from api.app import app

    client = TestClient(app, headers={"X-Internal-Token": TOKEN})
    read = store.view(db, owner, idea, LAPTOP)["as_of"]
    shown = client.post(
        f"/internal/hide/{idea}/details/{hid}/show", json={"reason": "made_up_example", "by": owner.user_id}
    )
    assert shown.status_code == 200
    assert shown.json()["state"] == "shown" and shown.json()["as_of"] > read
    # The reply's shape is as before, with the number besides (lane B's nit (a)).
    assert set(shown.json()) - {"as_of"} == {"id", "kind", "masked", "state", "reason", "shown_at"}
    hidden = client.post(f"/internal/hide/{idea}/details/{hid}/hide", json={"by": owner.user_id})
    assert hidden.status_code == 200
    assert hidden.json()["state"] == "hidden" and hidden.json()["as_of"] > shown.json()["as_of"]
    after = store.view(db, owner, idea, LAPTOP)
    assert after["as_of"] >= hidden.json()["as_of"]
    assert {d["id"]: d["state"] for d in after["hidden"]}[hid] == "hidden"
    # Besides the number, the reply is the detail as a draft read shows it (lane B's nit (a)).
    assert {k: v for k, v in hidden.json().items() if k != "as_of"} == next(
        d for d in after["hidden"] if d["id"] == hid
    )
