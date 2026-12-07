"""S-09, a colleague's idea: what everyone at KFintech sees of someone else's idea once it is shared. The short
summary, where it is, and one action, Team up (lane F's sheet).

Nothing private (S-09.rules/1, DEC-104): no raw words, no answers, no files, no reason for a decision beyond the
stage. The crew alone also get the idea's own checked files, under "Attached" (BLD-F125, P-PRODUCT.privacy). The decision itself is lane B's (`GET /ideas/:id/decision`, the stage only for anyone but the sharer, crew,
desk and committee); this view reads it for the track's stage and date alone. The sharer's name is left out when
they hide it from the Wall (S-09.layout/2, NOT DRAWN default). The Back link names where the person came from
(P-ROUTES.state).

A withdrawn idea is seen by nobody else (L-SUBMIT.withdraw/2). Someone who was on its crew or asked to join it,
and so was told it was withdrawn (L-SUBMIT.withdraw/4), gets the one line S-09.rules/2 asks for and nothing of the
idea itself (BLD-E011); everyone else gets "not found".
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from attachments.files import Viewer as FileViewer
from attachments.files import effective_state, gatekeeper_ran, rights
from core import killswitch
from core.db import Conn
from ideapage import read
from ideapage.shape import REF, crew_of, public_idea, safe_back
from ideapage.sharer import _file as file_tile
from ideapage.track import decided
from ideapage.words import affects_words, brings_words, count, day, pill

CLOSED_FOR_TEAM_UP = (
    "not_picked",
    "withdrawn",
    "merged",
)  # L-TEAMUP/1: "not closed, withdrawn or merged away"

# BLD-F125: the kinds of the idea's own attachments the crew see on S-09. Links wait for the lead (P18): adding
# "link" here, and to the web guard's list (`CREW_SEES_KINDS` in apps/web/src/server/idea-page.ts), is the change.
CREW_SEES_KINDS: tuple[str, ...] = ("file",)


class Paused(Exception):
    """The Wall is switched off (kill switch `wall.public`): nobody sees anyone else's ideas (§7.6)."""


def back_link(came_from: str | None, back: str | None) -> dict[str, str]:
    """'Back to the Wall' / 'Back to My ideas' / 'Back to IDEA-2026-001481' (S-09.layout/1). `back` may carry the
    list state to return to (the Wall's or My ideas' query); anything off-site is dropped."""
    if came_from and REF.match(came_from):
        return {"from": came_from, "label": f"Back to {came_from}", "to": f"/ideas/{came_from}"}
    if came_from == "my-ideas":
        return {
            "from": "my-ideas",
            "label": "Back to My ideas",
            "to": safe_back(back, ("/my-ideas",)) or "/my-ideas",
        }
    return {"from": "wall", "label": "Back to the Wall", "to": safe_back(back, ("/wall",)) or "/wall"}


def _team_up(
    conn: Conn, idea: dict[str, Any], me: read.Viewer, crew: dict[str, Any], lead: dict[str, Any] | None
) -> dict[str, Any]:
    """The Team up card (S-09.layout/6, S-09.states). Read only: requests and crews are lane F's (L-TEAMUP);
    `op` names the action their sheet and endpoints carry out."""
    status = str(idea["status"])
    key = read.key_of(idea)
    first = lead["first_name"] if lead else None
    who = first or "The person who shared it"
    n = int(crew["count"])
    count_line = (
        f"{count(n, 'colleague')} on it. {who} leads it and decides who joins. The crew helps the review desk with "
        "detail and, if it’s picked, helps build it."
    )
    faces = ([crew["lead"]] if crew["lead"] else []) + list(crew["members"])
    out: dict[str, Any] = {"count": n, "count_line": count_line, "faces": faces[:4]}
    if status in CLOSED_FOR_TEAM_UP:
        merged = read.live_merge_into(conn, str(idea["id"])) if status == "merged" else None
        if merged and merged.get("lead_ref"):
            out.update(
                {
                    "state": "merged",
                    "line": f"This idea is now part of {merged['lead_ref']}. Team up there.",
                    "link": {
                        "label": f"Open {merged['lead_ref']}",
                        "to": f"/ideas/{merged['lead_ref']}?from={key}",
                    },
                }
            )  # NOT DRAWN wording; S-09.rules/2
        else:
            out.update({"state": "closed", "line": "This idea isn’t going ahead, so it isn’t taking a crew."})
        out["can_team_up"] = False
        return out
    on_crew = me.code is not None and me.code in crew["_codes"]
    mine = read.my_teamup(conn, str(idea["id"]), me.code)
    if on_crew:
        out.update(
            {
                "state": "on_crew",
                "line": "You’re on the crew. You’ll get its updates.",
                "action": {"label": "Say hello", "to": f"/ideas/{key}/conversation#say-hello"},  # BLD-F069
                "can_team_up": False,
            }
        )
    elif mine and mine["state"] == "sent":
        out.update(
            {
                "state": "request_sent",
                "heading": f"Waiting for {first}" if first else "Waiting for the lead",
                "line": f"{first or 'The lead'} reads your note and decides. You’ll hear in your Inbox.",
                "action": {"label": "Withdraw", "op": "teamup.withdraw", "request_id": str(mine["id"])},
                "can_team_up": False,
            }
        )
    else:
        out.update(
            {
                "state": "not_asked",
                "line": (
                    f"Send {first or 'the lead'} a note about what you bring. Raised the same thing? Bring your idea "
                    f"along, and if {first or 'the lead'} approves, it joins this one with credit to you."
                ),
                "action": {"label": "Team up", "op": "teamup.open", "sheet": "C-SHEET-TEAMUP"},
                "can_team_up": True,
            }
        )
    return out


def crew_files(conn: Conn, idea_uuid: str) -> list[dict[str, Any]]:
    """BLD-F125: the idea's own checked files as its crew see them on S-09, under "Attached" (P-PRODUCT.privacy:
    "Attached files (after checking)"), drawn as S-06 draws them (C-FILE), oldest first. Each is decided by
    `attachments.files.rights` for the crew alone, so DEC-107 holds: a file with a customer detail found, or one
    closed while it is looked at again (BLD-B296), is never one, and the tile carries no found line. Only the
    idea's own files (`read.files`): never an answer's or the conversation's. A file from before the cut-over (no
    `file_state`) is left out, as the conversation leaves it out for the crew (BLD-F104)."""
    out: list[dict[str, Any]] = []
    for f in read.files(conn, idea_uuid):
        kind = str(f["kind"] or "file")
        if kind not in CREW_SEES_KINDS or not f["file_state"]:
            continue
        see, opens = rights(
            effective_state(f), kind, draft=False, answer_unsent=False, viewer=FileViewer(crew=True),
            gatekeeper_ran=gatekeeper_ran(f),
        )  # fmt: skip
        if see and (opens or kind != "file"):
            out.append(file_tile(f))
    return out


def withdrawn_view(
    idea: dict[str, Any], *, came_from: str | None = None, back: str | None = None
) -> dict[str, Any]:
    """S-09.rules/2 for a withdrawn idea, for a former crew member or requester only (BLD-E011): its reference and
    one line. No title, summary, sorting, crew, track or name."""
    key = read.key_of(idea)
    return {
        "view": "colleague",
        "screen": "S-09",
        "idea": {"id": key, "ref": idea["idea_id"], "status": "withdrawn"},
        "page": {
            "state": "withdrawn",
            "back": back_link(came_from, back),
            "pill": pill("withdrawn"),
            "team_up": {
                "state": "withdrawn",
                "line": "The person who shared it withdrew it, so nobody else can see it now.",
                "can_team_up": False,
            },
        },
    }


def colleague_view(
    conn: Conn,
    idea: dict[str, Any],
    me: read.Viewer,
    now: dt.datetime,
    *,
    came_from: str | None = None,
    back: str | None = None,
) -> dict[str, Any]:
    """Everything S-09 shows. The caller has checked that the idea is shared and not withdrawn."""
    if not killswitch.is_on("wall.public", conn):
        raise Paused
    uid = str(idea["id"])
    dec = decided(read.decision(conn, uid))
    carried = read.live_merge_into(conn, uid) if idea["status"] == "not_picked" else None
    crew = crew_of(conn, idea, names_for_all=False)
    # The crew and the Ones Committee may read that the committee moved the decision; a colleague sees the stage
    # only (P-PRODUCT.privacy). The desk never gets here (route.py sends it to S-R2).
    on_crew = me.code is not None and me.code in crew["_codes"]
    insider = on_crew or me.on_desk or me.on_committee
    base = public_idea(
        conn,
        idea,
        now,
        for_sharer=False,
        dec=dec,
        qset=None,
        carried_into=carried["lead_ref"] if carried else None,
        sees_reversal=insider,
    )
    sharer = read.person_by_code(conn, idea["contributor_code"])
    named = sharer if read.shows_name(sharer) else None
    shared_on = day(idea["shared_at"], now) if idea["shared_at"] else None
    place = ", ".join(x for x in (idea["area"], idea["city"]) if x)
    if named:
        shared_line = (
            f"Shared {shared_on} by {named['name']}, {place}"
            if place
            else f"Shared {shared_on} by {named['name']}"
        )
        words_note = f"This is the short summary everyone at KFintech sees. {named['first_name']}’s own words stay with them and the review desk."
    else:
        shared_line = f"Shared {shared_on}, {place}" if place else f"Shared {shared_on}"
        words_note = "This is the short summary everyone at KFintech sees. The sharer’s own words stay with them and the review desk."
    n_similar = int(base["linked_similar_count"])
    team_up = _team_up(conn, idea, me, crew, named)
    # BLD-F125: the crew's files, while the card says they are on it (`on_crew`): the web guard reads that state
    # too, so nobody else, nor the crew of a closed or merged idea, gets the key (S-09.rules/1).
    files = {"files": crew_files(conn, uid)} if team_up["state"] == "on_crew" else {}
    return {
        "view": "colleague",
        "screen": "S-09",
        "idea": {**base, "next_step": {"sentence": pill(base["status"])["label"]}},
        "page": {
            "back": back_link(came_from, back),
            "pill": pill(base["status"]),
            "shared_line": shared_line,
            "summary_heading": "The problem",
            "summary_note": words_note,
            "about": [
                {
                    "label": "Who it affects",
                    "value": affects_words([str(a).strip() for a in idea["affects"] or []]),
                },
                {"label": "What it’s worth", "value": brings_words(list(idea["brings"] or []))},
                {"label": "Area", "value": idea["area"] or ""},
                {"label": "Linked", "value": count(n_similar, "similar idea") + " linked"},
                {"label": "Who can see it", "value": "Everyone at KFintech, as this short summary"},
            ],
            "team_up": team_up,
            **files,
        },
    }
