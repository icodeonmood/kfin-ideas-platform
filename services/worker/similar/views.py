"""`GET /ideas/:id/similar` (A-API, L-SIMILAR.rules/4–6, C-SIMGRID, BLD-C092): SimilarMatch[] read from the stored
links, so Check it never waits on matching.

- Who: the sharer of the draft or idea, and the review desk and the Ones Committee for shared ideas. Anyone else
  gets None (answer 404). With `matching.show` off the sharer sees none; the desk keeps the list.
- What: the ideas found for this one (forward links), and for a shared idea also the newer shared ideas that
  found it (reverse links: "Colleagues on something similar" for its sharer, "Similar ideas" for the reviewer).
  Merged ideas resolve to the surviving idea; one entry per idea, the stronger link kept, `close` first, at most 8
  after sorting (L-SIMILAR.rules/3, BLD-C099). Withdrawn ideas and every idea of the sharer (all their contributor
  codes, as retrieval has them) never show.
- Each `idea` is the IdeaPreview this viewer may see (masked, names unless hidden from the Wall); for the desk its
  `compare` sits next to this idea's (`compare_with`). `my_request` is the viewer's own team-up request to that
  idea (lane F's table, read only), unless they withdrew it.
- `can_team_up` (boolean) and `team_up_why_not` (`idea_closed`, `already_on_crew` or null) are lane F's
  L-TEAMUP.rules/1 check for this viewer (`teamup.store.team_up_refusal`, BLD-C187): codes only, never words, so a
  tile offers "Team up" only where the send would go. A waiting request is `my_request`, not a refusal.
"""

from __future__ import annotations

from typing import Any

from core import killswitch
from core.db import Conn
from hide.core import own_words
from onepc.context import open_text
from similar.matching import MAX_MATCHES, owner_codes, survivor
from similar.preview import Viewer, find_idea, idea_preview, iso, person_refs

RANK = {"close": 0, "related": 1}


def _links(conn: Conn, idea: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [
        {**dict(r), "forward": True}
        for r in conn.execute(
            "SELECT other_idea_uuid AS other, strength, reason, rank, created_at FROM similar_links "
            "WHERE idea_uuid = %s",
            (idea["id"],),
        ).fetchall()
    ]
    if idea.get("idea_id") and idea.get("shared_at") is not None:
        rows += [
            {**dict(r), "forward": False}
            for r in conn.execute(
                "SELECT l.idea_uuid AS other, l.strength, l.reason, l.rank, l.created_at FROM similar_links l "
                "JOIN ideas i ON i.id = l.idea_uuid WHERE l.other_idea_uuid = %s AND i.idea_id IS NOT NULL "
                "AND i.shared_at IS NOT NULL AND i.status NOT IN ('draft', 'withdrawn')",
                (idea["id"],),
            ).fetchall()
        ]
    return rows


def my_request(conn: Conn, other_uuid: str, viewer: Viewer) -> dict[str, Any] | None:
    """TeamUpRequest from the viewer to `other_uuid` (the latest, unless withdrawn)."""
    if not viewer.codes:
        return None
    r = conn.execute(
        "SELECT r.id, r.from_code, r.note_encrypted, r.state, r.lead_reason_encrypted, r.sent_at, r.answered_at, "
        "i.idea_id FROM teamup_requests r JOIN ideas i ON i.id = r.idea_uuid WHERE r.idea_uuid = %s "
        "AND r.from_code = ANY(%s) ORDER BY r.sent_at DESC LIMIT 1",
        (other_uuid, list(viewer.codes)),
    ).fetchone()
    if r is None or r["state"] == "withdrawn":
        return None
    rid = str(r["id"])
    brought = [
        {
            "id": str(b["idea_id"] or b["id"]),
            "title": str(b["title"] or b["idea_id"] or ""),
            "status": b["status"],
        }
        for b in conn.execute(
            "SELECT i.id, i.idea_id, i.title, i.status FROM teamup_brought t JOIN ideas i ON i.id = t.idea_uuid "
            "WHERE t.request_id = %s ORDER BY i.idea_id NULLS LAST",
            (rid,),
        ).fetchall()
    ]
    code = str(r["from_code"])
    # The viewer sent it (`from_code` is theirs), so the note is their own words, from lane F's sealed 'teamup' copy
    # under the idea asked about (BLD-F097); the masked copy when none was sealed (DEC-103, DEC-104, BLD-F101).
    masked = open_text("teamup_requests", "note_encrypted", rid, r["note_encrypted"])
    note = own_words(conn, "teamup", rid, idea_uuid=str(other_uuid)) if masked is not None else None
    out: dict[str, Any] = {
        "id": rid,
        "idea_id": str(r["idea_id"]),
        "from": person_refs(conn, [code], names_always=True)[code],
        "note": note or masked or "",
        "brought": brought,
        "state": r["state"],
        "sent_at": iso(r["sent_at"]),
    }
    reason = open_text("teamup_requests", "lead_reason_encrypted", rid, r["lead_reason_encrypted"])
    if reason:
        out["lead_reason"] = reason
    if r["answered_at"] is not None:
        out["answered_at"] = iso(r["answered_at"])
    return out


def matches_for(conn: Conn, key: str, viewer: Viewer) -> list[dict[str, Any]] | None:
    """SimilarMatch[] for the draft or idea `key` (IDEA- reference or row ID), or None (answer 404)."""
    idea = find_idea(conn, key)
    if idea is None:
        return None
    owner = idea["contributor_code"] in viewer.codes
    shared = (
        idea.get("idea_id") is not None and idea.get("shared_at") is not None and idea["status"] != "draft"
    )
    if not (owner or (viewer.desk and shared)):
        return None
    if not viewer.desk and not killswitch.is_on("matching.show", conn):
        return []

    own = owner_codes(conn, str(idea["contributor_code"]))
    best: dict[str, dict[str, Any]] = {}
    for link in _links(conn, idea):
        row = survivor(conn, str(link["other"]))
        if row is None or str(row["id"]) == str(idea["id"]) or row["contributor_code"] in own:
            continue
        key_ = str(row["id"])
        order = (RANK[link["strength"]], not link["forward"], link["rank"], -link["created_at"].timestamp())
        if key_ not in best or order < best[key_]["order"]:
            best[key_] = {"order": order, "strength": link["strength"], "reason": link["reason"], "row": row}

    # L-TEAMUP.rules/1 by lane F's own check, the one `POST /ideas/:id/team-up` refuses by (BLD-C187). Imported here,
    # as teamup.store imports similar.preview inside its functions.
    from teamup.store import code_of, team_up_refusal

    me = code_of(conn, viewer.user_id) if viewer.user_id else None
    out: list[dict[str, Any]] = []
    for other, link in sorted(best.items(), key=lambda kv: kv[1]["order"]):
        # Forward links kept after an outcome, and reverse links, have no cap of their own: cap the list here.
        if len(out) == MAX_MATCHES:
            break
        preview = idea_preview(
            conn, other, viewer=viewer, compare_with=str(idea["id"]) if viewer.desk else None
        )
        if preview is None:
            continue
        refused = team_up_refusal(conn, link["row"], me)
        match: dict[str, Any] = {
            "idea": preview,
            "strength": link["strength"],
            "reason": link["reason"],
            "can_team_up": refused is None and me is not None,
            "team_up_why_not": refused,
        }
        request = my_request(conn, other, viewer)
        if request is not None:
            match["my_request"] = request
        out.append(match)
    return out


def as_kept(match: dict[str, Any]) -> dict[str, Any]:
    """One match as a draft's similar part keeps it (`idea_parts`), for the panel on Tell it and its preview card. Not
    the person's own team-up request, whose note is their own words unmasked, nor the review desk's comparison, which
    quotes the other idea: `matches_for` gives both afresh to those who may read them (BLD-C264)."""
    idea = {k: v for k, v in match["idea"].items() if k not in ("compare", "compare_with")}
    return {**{k: v for k, v in match.items() if k != "my_request"}, "idea": idea}


def keep_separate(conn: Conn, key: str, viewer: Viewer, *, on: bool = True) -> dict[str, Any] | None:
    """ "Keep mine separate" on Check it (L-SIMILAR.rules/8, C-SIMGRID.grid/4): recorded on the draft and on each
    similar idea found so far, for the reviewer ("2 found while she wrote. She kept hers separate."). `on=False` is
    "Show them again". The sharer's own unsent draft only, else None (answer 404). A merge request stays as it is."""
    idea = find_idea(conn, key)
    if idea is None or idea["contributor_code"] not in viewer.codes or idea["status"] != "draft":
        return None
    with conn.transaction():
        conn.execute("UPDATE ideas SET kept_separate = %s WHERE id = %s", (on, idea["id"]))
        if on:
            conn.execute(
                "UPDATE similar_links SET outcome = 'kept_separate' WHERE idea_uuid = %s "
                "AND (outcome IS NULL OR outcome = 'previewed')",
                (idea["id"],),
            )
        else:
            conn.execute(
                "UPDATE similar_links SET outcome = NULL WHERE idea_uuid = %s AND outcome = 'kept_separate'",
                (idea["id"],),
            )
        found = conn.execute(
            "SELECT count(*) AS n FROM similar_links WHERE idea_uuid = %s AND found_while = 'drafting'",
            (idea["id"],),
        ).fetchone()
    return {"kept_separate": on, "found_while_drafting": int(found["n"]) if found else 0}
