"""Runs: the parts of a draft built again after a message (L-DRAFT.parts, A-API.draft-stream). BLD-C073.

`begin` (inside the caller's transaction) records the run and marks only the parts the message could change as
`updating`, never a part the person pinned. `dispatch` then runs them after the commit, in parallel, each part its
own call through the gateway (`run_agent("draft-part", …)`, non-negotiable 1) on the masked words only
(L-DRAFT.parts/4), and `_finish` writes the receipt and the next prompts. Each part writes its result only while
the part is still this run's and still `updating`: a newer run, or the person's own change, always wins.

With `ai.all` (or `agent.draft-part`) off, no agent part runs: each part being rebuilt is left as it was, or marked
`failed` when it has nothing yet, so the screen offers to fill it by hand (DEC-105, `C-DRAFT-LOADER.failure`).

A run reads the masked words when it starts, so a value the person was showing then can be in its answers. What it
writes is masked again by what is hidden at that moment, under hide's lock (`_as_hidden_now`, BLD-C264).
A run still going after `run_stale_seconds` (a worker restart) is settled the same way on the next read.
"""

from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor, wait
from functools import partial
from typing import Any

from psycopg.types.json import Jsonb

from core import killswitch
from core.db import Conn, connect
from core.logging import get_logger
from draft import adapters, parts
from draft.config import PART_KEYS, rules
from gateway import AgentFailed, run_agent
from gateway.checks import KIND_FIELDS
from gateway.core import DROPPED
from hide import core as hide_core
from hide import desk as hide_desk
from onepc import enums
from onepc.context import open_text
from pii import vault
from pii.restore import restore

log = get_logger("draft.runs")
AGENT = "draft-part"
RUN_TIMEOUT_S = 45.0
MEANS_TTL_S = 60.0
_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="draft-run")
_PART_POOL = ThreadPoolExecutor(max_workers=24, thread_name_prefix="draft-part")
_means_cache: dict[str, Any] = {"at": 0.0, "means": None}


def _open() -> Conn:
    """A connection for work off the request (the run and each part). Tests point it at their database."""
    return connect(autocommit=True)


def scope(idea_uuid: str) -> str:
    """The draft's vault scope, as L-HIDE, the seed and the gateway's auto switch-offs know it (`DRAFT-…`), from
    `hide.core.scope_for` (BLD-C151)."""
    return adapters.vault_scope(idea_uuid)


def ai_on(conn: Conn) -> bool:
    return killswitch.is_on("ai.all", conn) and killswitch.is_on(f"agent.{AGENT}", conn)


def current(conn: Conn, idea_uuid: str) -> dict[str, tuple[str, Any]]:
    rows = conn.execute(
        "SELECT key, state, value FROM idea_parts WHERE idea_uuid = %s", (idea_uuid,)
    ).fetchall()
    return {str(r["key"]): (str(r["state"]), r["value"]) for r in rows}


def values(conn: Conn, idea_uuid: str) -> dict[str, Any]:
    return {k: v for k, (_, v) in current(conn, idea_uuid).items()}


def words(conn: Conn, idea_uuid: str) -> list[dict[str, Any]]:
    """The person's words as every service receives them: masked (DEC-103), one message at a time, with the English
    copy of a voice note or another language as context (DEC-108)."""
    rows = conn.execute(
        "SELECT id, text_encrypted, text_en_encrypted FROM idea_messages WHERE idea_uuid = %s "
        "ORDER BY created_at, seq",
        (idea_uuid,),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        mid = str(r["id"])
        text = open_text("idea_messages", "text_encrypted", mid, r["text_encrypted"])
        if not text:
            continue
        item: dict[str, Any] = {"n": len(out) + 1, "text": text}
        english = open_text("idea_messages", "text_en_encrypted", mid, r["text_en_encrypted"])
        if english:
            item["english"] = english
        out.append(item)
    return out


def options_for(key: str) -> dict[str, Any] | None:
    r = rules()
    if key == "who":
        return {"choices": [{"label": o.label, "cues": list(o.cues)} for o in r.affects]}
    if key == "area":
        return {"choices": [{"label": o.label, "cues": list(o.cues)} for o in r.area]}
    if key == "value":
        labels = enums.labels("brings")
        return {"choices": [{"id": b, "label": labels.get(b, b)} for b in enums.BRINGS]}
    return None


# ---- the loader's means (L-DRAFT.parts/6, C-DRAFT-LOADER.maths) ---------------------------------------------------


def means(conn: Conn) -> dict[str, int]:
    """The median time per part over the last `latency_days` (finished runs, real calls only), else the defaults."""
    now = time.monotonic()
    if _means_cache["means"] is not None and now - _means_cache["at"] < MEANS_TTL_S:
        return dict(_means_cache["means"])
    r = rules()
    rows = conn.execute(
        "SELECT e.key, percentile_cont(0.5) WITHIN GROUP (ORDER BY e.value::int) AS p50 "
        "FROM draft_runs d, jsonb_each_text(d.part_ms) e "
        "WHERE d.state = 'done' AND d.started_at > now() - make_interval(days => %s) AND e.value::int > 0 "
        "GROUP BY e.key",
        (r.latency_days,),
    ).fetchall()
    out = dict(r.default_means_ms)
    for row in rows:
        if row["key"] in out and row["p50"] is not None:
            out[str(row["key"])] = int(row["p50"])
    _means_cache.update(at=now, means=out)
    return out


# ---- begin: inside the caller's transaction -----------------------------------------------------------------------


def plan(
    conn: Conn, idea_uuid: str, *, trigger: str, new_text: str = "", only: list[str] | None = None
) -> list[str]:
    """The parts this run builds again (L-DRAFT.parts/4): what the message could change, never a pinned part,
    nothing below `parts_from_chars`; similar ideas from `similar_from_chars`, when the title is rebuilt."""
    r = rules()
    row = conn.execute("SELECT char_count FROM ideas WHERE id = %s", (idea_uuid,)).fetchone()
    chars = int(row["char_count"]) if row else 0
    if chars < r.parts_from_chars:
        return []
    now = current(conn, idea_uuid)
    if only is not None:
        keys = [
            k for k in only if k in parts.AGENT_PARTS and parts.runnable(k, *now.get(k, ("waiting", None)))
        ]
    elif trigger == "message":
        keys = parts.affected(new_text, now, r.affects, r.area)
    else:  # an edited message, a retry or a build after the interview: everything not pinned
        keys = [k for k in parts.AGENT_PARTS if parts.runnable(k, *now.get(k, ("waiting", None)))]
    similar_state = now.get("similar", ("waiting", None))[0]
    if chars >= r.similar_from_chars and only is None and ("title" in keys or similar_state != "filled"):
        keys.append("similar")
    return keys


def begin(
    conn: Conn,
    idea_uuid: str,
    *,
    trigger: str,
    message_id: str | None = None,
    new_text: str = "",
    only: list[str] | None = None,
) -> str | None:
    """Record a run and mark its parts `updating`. None when there is nothing to build yet.

    BLD-C261, the take-over: a run with parts of its own also takes every part an older run is still building (a
    pinned part never is), so one run always owns everything that is building, as the screen and the stream assume.
    The older run's answer for such a part would be thrown away anyway (`_write` checks the run), and it no longer
    asks the model for it (`_run_part`). `started_at` is the insert's own clock, not the transaction's start, so two
    runs begun in one transaction keep their order."""
    keys = plan(conn, idea_uuid, trigger=trigger, new_text=new_text, only=only)
    if not keys:
        return None
    building = conn.execute(
        "SELECT key FROM idea_parts WHERE idea_uuid = %s AND state = 'updating' AND run_id IS NOT NULL ORDER BY key",
        (idea_uuid,),
    ).fetchall()
    keys += [str(r["key"]) for r in building if str(r["key"]) not in keys]
    run_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO draft_runs (id, idea_uuid, message_id, state, parts, started_at) "
        "VALUES (%s, %s, %s, 'running', %s, clock_timestamp())",
        (run_id, idea_uuid, message_id, keys),
    )
    for key in keys:
        conn.execute(
            "INSERT INTO idea_parts (idea_uuid, key, state, run_id) VALUES (%s, %s, 'updating', %s) "
            "ON CONFLICT (idea_uuid, key) DO UPDATE SET state = 'updating', run_id = EXCLUDED.run_id",
            (idea_uuid, key, run_id),
        )
    if not ai_on(conn):
        # DEC-105: no model. Each agent part keeps what it had, or asks the person to fill it ("failed").
        skipped = [k for k in keys if k in parts.AGENT_PARTS]
        for key in skipped:
            _settle(conn, idea_uuid, key, run_id)
        conn.execute(
            "UPDATE draft_runs SET part_ms = part_ms || %s WHERE id = %s",
            (Jsonb(dict.fromkeys(skipped, 0)), run_id),
        )
        if "similar" not in keys:
            finish(conn, run_id, before=None)
    log.info("draft.run_begun", run_id=run_id, part_count=len(keys), trigger_code=trigger)
    return run_id


def _settle(conn: Conn, idea_uuid: str, key: str, run_id: str) -> bool:
    """A part this run will not build: back to what it showed, or `failed` when it had nothing. False when the part
    is no longer this run's to settle."""
    return (
        conn.execute(
            "UPDATE idea_parts SET state = CASE WHEN value IS NULL OR value IN ('null'::jsonb, '[]'::jsonb, '\"\"'::jsonb) "
            "OR (key = 'title' AND coalesce(value->>'title', '') = '') THEN 'failed' "
            "WHEN key = 'title' AND value->'pinned' @> '[\"title\", \"summary\"]'::jsonb THEN 'pinned' ELSE 'filled' END "
            "WHERE idea_uuid = %s AND key = %s AND run_id = %s AND state = 'updating'",
            (idea_uuid, key, run_id),
        ).rowcount
        > 0
    )


def settle_stale(conn: Conn, idea_uuid: str) -> None:
    """Runs left going by a worker that stopped: failed, and their parts back to what they showed."""
    stale = conn.execute(
        "UPDATE draft_runs SET state = 'failed', finished_at = now() WHERE idea_uuid = %s AND state = 'running' "
        "AND started_at < now() - make_interval(secs => %s) RETURNING id",
        (idea_uuid, rules().run_stale_seconds),
    ).fetchall()
    for row in stale:
        for key in PART_KEYS:
            _settle(conn, idea_uuid, key, str(row["id"]))
        log.warning("draft.run_stale", run_id=str(row["id"]))


# ---- execute: after the commit, off the request ------------------------------------------------------------------


def dispatch(run_id: str | None) -> None:
    if run_id:
        _POOL.submit(_safe_execute, run_id)


def _safe_execute(run_id: str) -> None:
    try:
        execute(run_id)
    except Exception:
        log.exception("draft.run_crashed", run_id=run_id)
        try:
            with _open() as conn:
                row = conn.execute(
                    "UPDATE draft_runs SET state = 'failed', finished_at = now() WHERE id = %s AND state = 'running' "
                    "RETURNING idea_uuid",
                    (run_id,),
                ).fetchone()
                if row:
                    for key in PART_KEYS:
                        _settle(conn, str(row["idea_uuid"]), key, run_id)
        except Exception:
            log.exception("draft.run_settle_failed", run_id=run_id)


def execute(run_id: str) -> None:
    """Build the run's parts in parallel, then write the receipt. Tests call this directly; the API dispatches it."""
    with _open() as conn:
        run = conn.execute(
            "SELECT idea_uuid, state, parts FROM draft_runs WHERE id = %s", (run_id,)
        ).fetchone()
        if run is None or run["state"] != "running":
            return
        idea_uuid = str(run["idea_uuid"])
        before = values(conn, idea_uuid)
        said = words(conn, idea_uuid)
        ai = ai_on(conn)
        waiting = {
            str(r["key"])
            for r in conn.execute(
                "SELECT key FROM idea_parts WHERE idea_uuid = %s AND run_id = %s AND state = 'updating'",
                (idea_uuid, run_id),
            ).fetchall()
        }  # still this run's: not settled, pinned or taken by a newer run since
        todo = [
            k for k in run["parts"] if k in waiting and (k == "similar" or (ai and k in parts.AGENT_PARTS))
        ]
        futures = [_PART_POOL.submit(_run_part, run_id, idea_uuid, k, said) for k in todo]
        done, pending = wait(futures, timeout=RUN_TIMEOUT_S)
        for f in pending:
            f.cancel()
        for f in done:
            if (failed := f.exception()) is not None:
                log.error("draft.part_error", run_id=run_id, error_type=type(failed).__name__)
        for k in todo:  # a part that never answered is settled, not left spinning
            _settle(conn, idea_uuid, k, run_id)
        finish(conn, run_id, before=before)


def _restored(conn: Conn, idea_uuid: str, node: Any) -> Any:
    """Tags back to the masked words they stand for: what the person typed, customer details still hidden."""
    return restore(node, vault.mapping(conn, scope(idea_uuid)), "real")


def result_of(
    key: str, data: dict[str, Any], said: list[dict[str, Any]], prior: Any
) -> tuple[Any, str | None, str | None, list[str]]:
    """(value, why, source quote, quotes) from one answer, restored first (`_restored`), so its quotes are in the
    person's masked words as `said` is and the "why" finds their sentence. `prior` keeps a pinned title or summary
    as the person left it."""
    quotes = [str(q) for q in data.get("evidence") or []]
    texts = [str(w["text"]) for w in said]
    if key == "title":
        old = prior if isinstance(prior, dict) else {}
        pinned = parts.pinned_fields(old)
        value: Any = {
            "title": old.get("title") if "title" in pinned else data.get("title"),
            "summary": old.get("summary") if "summary" in pinned else data.get("summary"),
            "pinned": sorted(pinned),
        }
        # The kind rides with the title (BLD-C201). An answer with none keeps the kind before it while that kind's
        # quote still stands in the words (a kind the checks dropped, or a run that said nothing new about it).
        kind, kind_quote = parts.agent_kind(
            {"kind": data.get("kind"), "kind_quote": data.get("kind_evidence")}
        )
        if kind is None:
            kind, kind_quote = parts.agent_kind(old)
            if kind is not None and not parts.still_said(kind_quote, texts):
                kind = kind_quote = None
        if kind is not None:
            value.update(kind=kind, kind_quote=kind_quote)
        if not value["title"] and not value["summary"]:
            value = None if not pinned else value
    elif key == "value":
        value = list(data.get("worth") or [])
    else:
        value = data.get(key)
    why = parts.why_for(key, value, quotes, data.get("reason"), texts)
    return value, why, (quotes[0] if quotes else None), quotes


def _prior(conn: Conn, idea_uuid: str, key: str) -> tuple[Any, str | None]:
    """What the part shows now, and the quote it came from."""
    row = conn.execute(
        "SELECT value, source_quote FROM idea_parts WHERE idea_uuid = %s AND key = %s", (idea_uuid, key)
    ).fetchone()
    return (row["value"], row["source_quote"]) if row else (None, None)


def _still_ours(conn: Conn, run_id: str, idea_uuid: str, key: str) -> bool:
    """The part is still this run's to build: not settled, pinned or taken over by a newer run (BLD-C261)."""
    return (
        conn.execute(
            "SELECT 1 FROM idea_parts WHERE idea_uuid = %s AND key = %s AND run_id = %s AND state = 'updating'",
            (idea_uuid, key, run_id),
        ).fetchone()
        is not None
    )


def _run_part(run_id: str, idea_uuid: str, key: str, said: list[dict[str, Any]]) -> None:
    started = time.monotonic()
    with _open() as conn:
        if not _still_ours(conn, run_id, idea_uuid, key):
            # A part waiting in the pool that a newer run took over: no model call whose answer would be thrown away.
            log.info("draft.part_taken", run_id=run_id, part=key)
            return
        state, value, why, quote, code = "keep", None, None, None, None
        kind_dropped = False
        try:
            if key == "similar":
                title = (values(conn, idea_uuid).get("title") or {}) or {}
                found = adapters.similar_for(
                    conn, idea_uuid, str(title.get("title") or ""), str(title.get("summary") or "")
                )
                if found is not None:
                    state, value = "filled", found[:8]
                else:
                    code = "similar_unavailable"
            else:
                inputs: dict[str, Any] = {"part": key, "words": said}
                opts = options_for(key)
                if opts is not None:
                    inputs["options"] = opts
                out = run_agent(AGENT, inputs, scope(idea_uuid), conn=conn)
                prior, prior_quote = _prior(conn, idea_uuid, key)
                value, why, quote, _ = result_of(key, _restored(conn, idea_uuid, out.data), said, prior)
                texts = [str(w["text"]) for w in said]
                # A title that lost only its kind still lands; the kind falls back as `result_of` says (BLD-C201). Its
                # time counts in the loader's means like any answer used (BLD-C257): llm_calls keeps the gateway's
                # DROPPED, and this line says `kind_dropped`.
                dropped = bool(set(out.dropped) - set(KIND_FIELDS))
                kind_dropped = bool(out.dropped) and not dropped
                if dropped:
                    code = DROPPED  # the gateway's own code, on llm_calls as on this line
                state = parts.landing(key, value, prior, prior_quote, texts, dropped=dropped)
                if state == "failed" and key != "title":
                    value = None  # emptied: what it showed is no longer in the words
                if state == "failed":
                    why = quote = None
        except AgentFailed as exc:
            code = exc.code
        took = max(1, int((time.monotonic() - started) * 1000))
        landed = _write(conn, run_id, idea_uuid, key, state, value, why, quote, took, timed=code is None)
        if key == "similar" and landed and state == "filled":
            _settle_previews(conn, idea_uuid, value)
        log.info(
            "draft.part_done", run_id=run_id, part=key, state_code=state, error_code=code, latency_ms=took,
            landed=landed, kind_dropped=kind_dropped,
        )  # fmt: skip


def _preview_ideas(conn: Conn, matches: Any) -> dict[str, str]:
    """Reference -> uuid of the ideas a similar part holds previews of."""
    refs = [str((m.get("idea") or {}).get("id")) for m in matches or [] if isinstance(m, dict)]
    rows = conn.execute("SELECT id, idea_id FROM ideas WHERE idea_id = ANY(%s)", (refs,)).fetchall()
    return {str(r["idea_id"]): str(r["id"]) for r in rows}


def _settle_previews(conn: Conn, idea_uuid: str, matches: Any) -> None:
    """The stored list checked once more against each idea in it, one at a time under that idea's hide lock, with no
    other lock held: that idea's own check after Send can hold it for seconds, and nobody else may wait for it."""
    for other in sorted(_preview_ideas(conn, matches).values()):
        for attempt in (1, 2):
            try:
                hide_desk.settle_preview(conn, other, idea_uuid)
                break
            except Exception as exc:  # the other ideas in the list are still checked
                log.error(
                    "draft.preview_not_settled", idea_id=idea_uuid, other_idea_id=other,
                    error_type=type(exc).__name__, attempt=attempt,
                )  # fmt: skip


def _said_now(conn: Conn, idea_uuid: str) -> str:
    """The person's masked messages as they are now, with their English copies: what a part is built from."""
    return "\n".join(t for w in words(conn, idea_uuid) for t in (w["text"], w.get("english")) if t)


def _as_hidden_now(
    conn: Conn, idea_uuid: str, key: str, value: Any, why: str | None, quote: str | None
) -> tuple[Any, str | None, str | None]:
    """One part's result with every value hidden on the idea at this moment masked in it, for the caller to write in
    the same transaction, under hide's lock. Only free text: who, area and value hold labels of our own lists. A title
    or summary the person set is theirs: it is taken from the row as it is now, where "Hide it" may have masked it
    since this run read it. The previews of other ideas are masked by what is hidden on each of those. A value that was
    only found, not chosen, stays where its source still shows it (`HiddenNow.masker`): the person's masked messages for
    what was built from them, an idea's own lines for its preview and its reason."""
    hidden = hide_desk.hidden_now(conn, idea_uuid)
    hide = hidden.masker(lambda: _said_now(conn, idea_uuid))
    if key == "title" and isinstance(value, dict):
        theirs = parts.pinned_fields(value)
        if theirs:
            row = conn.execute(
                "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = 'title' FOR UPDATE", (idea_uuid,)
            ).fetchone()
            now = row["value"] if row and isinstance(row["value"], dict) else {}
            value = {**value, **{f: now.get(f) for f in theirs & parts.pinned_fields(now)}}
        texts = {"title", "summary", "kind_quote"} - theirs
        value = {k: hide(v) if k in texts and isinstance(v, str) else v for k, v in value.items()}
    elif key == "often" and isinstance(value, str):
        value = hide(value)
    elif key == "similar" and isinstance(value, list):
        hide = hidden.masker(partial(hide_desk.own_lines, conn, idea_uuid))
        hides = {
            ref: hide_desk.hidden_now(conn, other).masker(partial(hide_desk.own_lines, conn, other))
            for ref, other in _preview_ideas(conn, value).items()
        }
        value = [
            hide_desk.mask_preview(m, hides.get(str((m.get("idea") or {}).get("id")), lambda t: t))
            for m in value
        ]
        value = [{**m, "reason": hide(m["reason"])} if isinstance(m.get("reason"), str) else m for m in value]
    return value, hide(why) if why else why, hide(quote) if quote else quote


def _with_halves_now(conn: Conn, idea_uuid: str, value: dict[str, Any]) -> dict[str, Any]:
    """The title's answer with the halves the person has set taken from the row as it is now, under its lock (BLD-C261,
    case 11). The run read the row before asking the model; the person may have changed the title or the summary since,
    and the row stays this run's while the other half is being built (`store.set_part`)."""
    row = conn.execute(
        "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = 'title' FOR UPDATE", (idea_uuid,)
    ).fetchone()
    now = row["value"] if row and isinstance(row["value"], dict) else {}
    theirs = parts.pinned_fields(now)
    return {**value, **{f: now.get(f) for f in theirs}, "pinned": sorted(theirs)}


def _write(
    conn: Conn, run_id: str, idea_uuid: str, key: str, state: str, value: Any, why: str | None,
    quote: str | None, took: int, *, timed: bool,
) -> bool:  # fmt: skip
    """One part's result, written only while the part is still this run's and `updating`. `keep` settles it back to
    what it showed. The run's `part_ms` (the loader's means, and the stream's "this part has landed") records the
    time of an answer that was used, 0 for a part that failed or was dropped (the means leave those out), and
    nothing for a write a newer run or the person's own change overtook (BLD-C033). Hide's lock comes first (BLD-C067):
    the person may have pressed "Hide it" since the run read their words (BLD-C264)."""
    with conn.transaction():
        hide_core.lock(conn, idea_uuid)
        if key == "title" and state != "keep":
            # Also beside an empty answer: a half the person set after the read is never emptied (lane A's F1).
            empty = {"title": None, "summary": None}
            mine = _with_halves_now(conn, idea_uuid, value if isinstance(value, dict) else empty)
            value = mine if mine["pinned"] or mine.get("title") or mine.get("summary") else None
        value, why, quote = _as_hidden_now(conn, idea_uuid, key, value, why, quote)
        if state == "keep":
            # Keeps a value it had; failed only when there was none.
            landed = _settle(conn, idea_uuid, key, run_id)
            if landed:
                conn.execute(
                    "UPDATE idea_parts SET took_ms = %s WHERE idea_uuid = %s AND key = %s AND run_id = %s",
                    (took, idea_uuid, key, run_id),
                )
        else:
            row_state = (
                "pinned" if key == "title" and parts.pinned_fields(value) >= {"title", "summary"} else state
            )
            landed = (
                conn.execute(
                    "UPDATE idea_parts SET state = %s, value = %s, why = %s, source_quote = %s, took_ms = %s "
                    "WHERE idea_uuid = %s AND key = %s AND run_id = %s AND state = 'updating'",
                    (row_state, Jsonb(value) if value is not None else None, why, quote, took, idea_uuid, key,
                     run_id),
                ).rowcount
                > 0
            )  # fmt: skip
        if landed:
            conn.execute(
                "UPDATE draft_runs SET part_ms = part_ms || jsonb_build_object(%s::text, %s::int) WHERE id = %s",
                (key, took if timed else 0, run_id),
            )
    return landed


# ---- finish: the receipt (L-DRAFT.parts/8) -----------------------------------------------------------------------


def ready(conn: Conn, idea_uuid: str) -> bool:
    """DEC-118 "Move to Review" (it overrides L-DRAFT.parts/7 for launch; BLD-C195): the words have reached the
    minimum to check (`V-FIELDS.tellit/1`) and no run is still building. Title, summary and area are not needed: what
    the draft could not fill is filled on Check it, and Send checks them (`V-FIELDS.checkit`). A run that failed or
    timed out counts as finished: a part it left `updating` (a run marked failed, or one past `run_stale_seconds`
    that no read has settled yet) holds nothing."""
    row = conn.execute("SELECT char_count FROM ideas WHERE id = %s", (idea_uuid,)).fetchone()
    if row is None or int(row["char_count"]) < rules().min_chars_to_check:
        return False
    building = conn.execute(
        "SELECT 1 FROM idea_parts p JOIN draft_runs r ON r.id = p.run_id WHERE p.idea_uuid = %s "
        "AND p.state = 'updating' AND r.state = 'running' "
        "AND r.started_at >= now() - make_interval(secs => %s) LIMIT 1",
        (idea_uuid, rules().run_stale_seconds),
    ).fetchone()
    return building is None


def kind_now(conn: Conn, idea_uuid: str, now: dict[str, tuple[str, Any]] | None = None) -> str:
    """The kind the sorting shows for this draft now (`parts.kind_now`): the person's own, else the suggestion from
    the title's kind and the area. `now` is row key -> (state, value), read when not given."""
    row = conn.execute("SELECT kind, area, sorting_sources FROM ideas WHERE id = %s", (idea_uuid,)).fetchone()
    if row is None:
        return "problem"
    now = now if now is not None else current(conn, idea_uuid)

    def shown(key: str) -> Any:
        state, value = now.get(key, ("waiting", None))
        return value if state in ("filled", "pinned") else None

    return kind_for(row, shown("title"), shown("area"))


def kind_for(row: Any, title: Any, area: Any) -> str:
    """`parts.kind_now` from the idea's `kind`, `area` and `sorting_sources` and the title and area parts as shown.
    The suggested area is read the way `submit.sorting.suggestions` reads it (BLD-C257): the area part, else the
    idea's own column, in the configured spelling, and none when it is not on the list."""
    raw = area if area is not None else row["area"]
    return parts.kind_now(
        row["kind"], row["sorting_sources"], row["area"], title, area_label(raw) if raw else None
    )


def area_label(value: object) -> str | None:
    """`submit.config.Lists.area_label` on the sorting rule's areas. An unreadable rules file must not stop a run
    finishing or a draft opening: the value is used as it stands, as before BLD-C257."""
    from submit.config import lists  # submit.sorting imports draft.parts, so the list is read when needed

    try:
        return lists().area_label(value)
    except Exception:
        log.warning("draft.area_list_unreadable")
        return value if isinstance(value, str) else None


def finish(conn: Conn, run_id: str, *, before: dict[str, Any] | None) -> None:
    """The run's receipt and next prompts, from the parts as they are now. Read and written under hide's lock: the
    receipt quotes the title, and "Hide it" in between would leave the value in it (BLD-C264)."""
    run = conn.execute("SELECT idea_uuid FROM draft_runs WHERE id = %s", (run_id,)).fetchone()
    if run is None:
        return
    with conn.transaction():
        hide_core.lock(conn, str(run["idea_uuid"]))
        _finish(conn, run_id, before=before)


def _finish(conn: Conn, run_id: str, *, before: dict[str, Any] | None) -> None:
    run = conn.execute(
        "SELECT r.idea_uuid, r.message_id, r.parts, r.part_ms, i.channel, "
        "(SELECT count(*) FROM draft_runs o WHERE o.idea_uuid = r.idea_uuid AND o.started_at < r.started_at) AS earlier "
        "FROM draft_runs r JOIN ideas i ON i.id = r.idea_uuid WHERE r.id = %s",
        (run_id,),
    ).fetchone()
    if run is None:
        return
    idea_uuid = str(run["idea_uuid"])
    now = current(conn, idea_uuid)
    after = {k: v for k, (_, v) in now.items()}
    mine = {
        str(r["key"]): str(r["state"])
        for r in conn.execute(
            "SELECT key, state FROM idea_parts WHERE idea_uuid = %s AND run_id = %s", (idea_uuid, run_id)
        ).fetchall()
    }
    # BLD-C261: the receipt speaks for this run's own parts: the ones it wrote (`part_ms`) and the ones still its own.
    # Not for what a newer run took over and wrote, or the person changed, which an older run that ends later would
    # otherwise repeat under its own message.
    wrote = set(run["part_ms"] or {}) | set(mine)
    base = before if before is not None else after
    seen = {k: (base.get(k) if k in wrote else v) for k, v in after.items()}
    hidden = [
        str(r["masked"])
        for r in conn.execute(
            "SELECT masked FROM hidden_details WHERE source = 'message' AND source_id = %s ORDER BY span_start",
            (str(run["message_id"]),),
        ).fetchall()
    ] if run["message_id"] else []  # fmt: skip
    # Every part still this run's failed, including one settled at the time limit with no time of its own, and none
    # it wrote has since become the person's or a newer run's: that one it did build (lane A's N1, as on main).
    built = [k for k in run["parts"] if k in parts.AGENT_PARTS and k in mine]
    all_failed = (
        bool(built)
        and ai_on(conn)
        and set(run["part_ms"] or {}) <= set(mine)
        and all(mine[k] == "failed" for k in built)
    )
    similar_found = 0
    if "similar" in wrote and now.get("similar", ("", None))[0] == "filled":
        similar_found = len(now["similar"][1] or [])
    is_ready = ready(conn, idea_uuid)
    kind = kind_now(conn, idea_uuid, now)
    lines = parts.receipt(
        seen,
        after,
        hidden_masked=hidden,
        similar_found=similar_found,
        # The stored `ready` stays true (DEC-118: a failed run counts as finished, Check it fills the parts), but the
        # receipt never says "Your draft is ready…" beside "We couldn't build the draft just now…" (BLD-C195).
        ready=is_ready and not all_failed,
        all_failed=all_failed,
        email=run["channel"] == "email" and int(run["earlier"]) == 0,
    )
    conn.execute(
        "UPDATE draft_runs SET state = 'done', receipt = %s, suggestions = %s, ready = %s, finished_at = now() "
        "WHERE id = %s AND state = 'running'",
        (Jsonb(lines), Jsonb(parts.suggestions(after, kind=kind)), is_ready, run_id),
    )
    log.info("draft.run_done", run_id=run_id, ready=is_ready, line_count=len(lines))
