"""The lines a person types by hand, and "Show it" on a detail in one of them (BLD-C268, L-HIDE.rules/6, C-HIDDEN.list/3).

A message, an answer or a conversation text is made again from the person's words when they show a detail in it
(`desk._rewrite`). The other lines a person types are kept only as their masked copies: the title, the summary, how often
and who it affects; "My fix" and who would help; the same lines on the edit page; and the lines the check after Send
masked. Each detail's row says which line it is on (`homes`). "Show it" makes that line again from the person's own words
when they are kept (`_made`), and otherwise puts the value back where its mask stands once. Nothing else on the idea
changes: the other places keep what they read (DEC-160), and "Hide it" masks the value in all of them (BLD-C264).

A line is written only when the copy standing there is exactly the one its words gave before the press, so "Show it"
can never bring back an older line or open another value. When it can't, the detail stays hidden and says why:
`line_changed` (the line is not the one it was found in) or `cannot_show` (nobody's words are kept for it, and its mask
does not stand there exactly once). Logs carry ids and counts only (non-negotiable 3)."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from core.db import Conn
from core.logging import get_logger
from hide import detect
from hide.core import HideError, audit, detail_view, details_for, layout, own_words, scope_for
from pii import vault

log = get_logger("hide")

LINE_SOURCES = (
    "edit",
    "title",
    "part",
    "fix",
)  # hidden_details.source of a line a person typed, or a copy of one
NOBODYS = (
    "run",
    "version",
    "similar",
    "desk",
)  # copies that are nobody's line: they keep hiding, and nobody shows them
COLUMNS = (
    "title",
    "summary",
    "often",
)  # the idea's own lines, typed on Check it or on the edit page (`PUBLIC_TEXT`)


@dataclass(frozen=True)
class Home:
    """Where a line stands: `kind` and `at` as `desk._plain_text` reads them ("title" and an `ideas` column, "fix" and an
    `idea_fix` column, or "part" and a part's key and path, "title.summary" or "who.1"). `words`: the "edit" source id of
    the person's words for it, when the row says so."""

    kind: str
    at: str
    words: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return self.kind, self.at


def _part_at(conn: Conn, idea_uuid: str, wire: str, n: str) -> str:
    """A draft part's line for the n-th text the person typed in it (`draft.store._mask_value`)."""
    if wire in ("title", "summary"):
        return f"title.{wire}"
    row = conn.execute(
        "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = %s", (idea_uuid, wire)
    ).fetchone()
    return f"{wire}.{n}" if row is not None and isinstance(row["value"], list) else wire


def _edit_homes(conn: Conn, idea: dict[str, Any], sid: str) -> list[Home] | None:
    """Where the line of an "edit" source id stands now; None when the id says nothing about its line (a check after
    Send before BLD-C268)."""
    prefix = f"{uuid.UUID(str(idea['id']))}:"
    if not sid.startswith(prefix):
        return None
    stem, _, rest = sid[len(prefix) :].partition(":")
    if (
        stem == "part"
    ):  # "<idea>:part:<wire>:<n>": a part typed in the draft, and after Send its copy on the idea
        wire, _, n = rest.partition(":")
        homes = [Home("part", _part_at(conn, str(idea["id"]), wire, n), sid)]
        if idea["status"] != "draft" and wire in COLUMNS:
            homes.append(Home("title", wire, sid))
        return homes
    if stem == "sent":  # "<idea>:sent:<column>:<n>": no words of its own are kept
        column = rest.partition(":")[0]
        return [Home("title", column)] if column in COLUMNS else None
    if stem == "draft" or stem.isdigit():  # "<idea>:draft:fix.how", "<idea>:2:title", "<idea>:2:helpers"
        if rest.startswith("fix."):
            return [Home("fix", rest.removeprefix("fix."), sid)]
        if rest == "helpers":
            return [Home("title", "helper_text", sid)]
        if stem.isdigit() and rest in COLUMNS:
            return [Home("title", rest, sid)]
    return None


def _leaves(node: Any, path: str) -> list[tuple[str, str]]:
    """Every text in a part's value, with its path."""
    if isinstance(node, str):
        return [(path, node)]
    if isinstance(node, list):
        return [leaf for i, x in enumerate(node) for leaf in _leaves(x, f"{path}.{i}")]
    if isinstance(node, dict):
        return [leaf for k, x in node.items() for leaf in _leaves(x, f"{path}.{k}")]
    return []


def _lines(conn: Conn, idea_uuid: str) -> list[tuple[Home, str]]:
    """Every line a person types on the idea, as it stands now."""
    from hide.desk import FIX_FIELDS, TITLE_FIELDS

    out: list[tuple[Home, str]] = []
    idea = conn.execute(
        "SELECT title, summary, often, helper_text FROM ideas WHERE id = %s", (idea_uuid,)
    ).fetchone()
    out += [(Home("title", c), idea[c]) for c in TITLE_FIELDS if idea and isinstance(idea[c], str)]
    fix = conn.execute(
        "SELECT how, needs, solved_note, risks FROM idea_fix WHERE idea_uuid = %s", (idea_uuid,)
    ).fetchone()
    out += [(Home("fix", c), fix[c]) for c in FIX_FIELDS if fix and isinstance(fix[c], str)]
    for part in conn.execute(
        "SELECT key, value FROM idea_parts WHERE idea_uuid = %s", (idea_uuid,)
    ).fetchall():
        out += [(Home("part", at), text) for at, text in _leaves(part["value"], str(part["key"]))]
    return out


def homes(
    conn: Conn, idea: dict[str, Any], detail: dict[str, Any], lines: list[tuple[Home, str]]
) -> list[Home]:
    """The lines a detail is on now. A copy a sweep masked is on the lines of its row's place where its mask stands (a
    part's row names the part, not the line in it); a detail whose id says nothing is on the one line where its mask
    stands, or on none."""
    source, sid, masked = str(detail["source"]), str(detail["source_id"]), str(detail["masked"])
    if source == "edit":
        found = _edit_homes(conn, idea, sid)
        if found is not None:
            return found
        held = [h for h, text in lines if masked in text]
        return held if len(held) == 1 else []
    if source in ("title", "fix"):
        return [h for h, _ in lines if h.key == (source, sid)]
    if source == "part":
        return [h for h, text in lines if h.kind == "part" and h.at.split(".")[0] == sid and masked in text]
    return []


def _typed_there(conn: Conn, idea: dict[str, Any], home: Home) -> list[str]:
    """The "edit" source ids of the words the person typed on this line, the latest first."""
    rows = conn.execute(
        "SELECT source_id FROM idea_words_sealed WHERE idea_uuid = %s AND source = 'edit' ORDER BY id DESC",
        (idea["id"],),
    ).fetchall()
    return [
        str(r["source_id"])
        for r in rows
        if any(h.key == home.key for h in _edit_homes(conn, idea, str(r["source_id"])) or [])
    ]


def _made(words: str, own: list[dict[str, Any]], opened: set[str], also: list[tuple[str, str]]) -> str:
    """The line from the person's words: their own details masked but those `opened`, then each value in `also`."""
    text, _ = layout(words, [{**d, "state": "shown" if str(d["id"]) in opened else "hidden"} for d in own])
    for kind, value in sorted(also, key=lambda kv: -len(kv[1])):
        text = detect.mask_in(text, value, detect.mask(kind, value))[0]
    return text


@dataclass
class _Plan:
    home: Home
    now: str
    write: Callable[[str], None]
    words: str | None = None  # the person's words the line is made from; None: its mask goes back in place
    sid: str | None = None
    opened: frozenset[str] = frozenset()  # their own details that read as typed before the press


def show_line(
    conn: Conn, idea: dict[str, Any], detail: dict[str, Any], *, reason: str, by: str
) -> dict[str, Any]:
    """ "Show it" on a detail of a line typed by hand. Inside `desk.show`'s transaction, with hide's lock held and the
    desk's hide already ruled out. Returns the HiddenDetail."""
    from hide.desk import _plain_text

    idea_uuid, hid = str(idea["id"]), str(detail["id"])
    real = vault.mapping(conn, scope_for(idea_uuid))

    def value_of(d: dict[str, Any]) -> str | None:
        hit = real.get(str(d.get("vault_tag")))
        return hit[1] if hit else None

    value = value_of(detail)
    lines = _lines(conn, idea_uuid)
    where = homes(conn, idea, detail, lines)
    if value is None or not where or (detail["source"] == "part" and len(where) > 1):
        raise HideError(409, "cannot_show")
    keys = {h.key for h in where}
    # Every other hidden detail of a typed line, and the lines it is on.
    others = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM hidden_details WHERE idea_uuid = %s AND state = 'hidden' AND source = ANY(%s) AND id <> %s",
            (idea_uuid, list(LINE_SOURCES), hid),
        ).fetchall()
    ]
    on = {str(d["id"]): {h.key for h in homes(conn, idea, d, lines)} for d in others}
    # The same value on the same line, typed there and masked there by a sweep, opens with it, each with its own row.
    partners = [
        d
        for d in others
        if on[str(d["id"])] & keys and (v := value_of(d)) is not None and detect.same_value(v, value)
    ]
    pressed = {hid} | {str(d["id"]) for d in partners}

    def masked_on(home: Home, words_sid: str | None, keep: set[str]) -> list[tuple[str, str]]:
        """The copies masked on this line and not from these words, but those in `keep`: they read as they are now."""
        return [
            (str(d["kind"]), v)
            for d in [detail, *others]
            if home.key in (keys if d is detail else on[str(d["id"])])
            and str(d["id"]) not in keep
            and not (d["source"] == "edit" and str(d["source_id"]) == words_sid)
            and (v := value_of(d)) is not None
        ]

    plans: list[_Plan] = []
    for home in where:
        try:
            now, write = _plain_text(conn, idea_uuid, home.kind, home.at)
        except HideError:
            raise HideError(409, "line_changed") from None
        plan = _Plan(home, now, write)
        for sid in [home.words] if home.words else _typed_there(conn, idea, home):
            words = own_words(conn, "edit", sid, idea_uuid=idea_uuid)
            if words is None:
                continue
            own = details_for(conn, idea_uuid, "edit", sid)
            shown = frozenset(str(d["id"]) for d in own if d["state"] == "shown")
            # A detail shown before BLD-C268 may still read masked in its line: then it stays so.
            for opened in dict.fromkeys([shown, frozenset()]):
                if _made(words, own, set(opened), masked_on(home, sid, set())) == now:
                    plan.words, plan.sid, plan.opened = words, sid, opened
                    break
            if plan.words is not None:
                break
        if plan.words is None:
            if home.words:  # its words are kept, and the line is no longer what they gave
                raise HideError(409, "line_changed")
            times = now.count(str(detail["masked"]))
            if times != 1:
                raise HideError(409, "line_changed" if times == 0 else "cannot_show")
        plans.append(plan)

    at = dt.datetime.now(dt.UTC)
    rows = conn.execute(
        "UPDATE hidden_details SET state = 'shown', reason = %s, shown_by = %s, shown_at = %s, "
        "found_by = CASE found_by WHEN 'reviewer' THEN 'patterns' ELSE found_by END WHERE id = ANY(%s::uuid[]) "
        "RETURNING *",
        (reason, by, at, sorted(pressed)),
    ).fetchall()
    written = 0
    for plan in plans:
        if plan.words is None or plan.sid is None:
            new = plan.now.replace(str(detail["masked"]), value, 1)
        else:
            own = details_for(conn, idea_uuid, "edit", plan.sid)
            new = _made(plan.words, own, set(plan.opened) | pressed, masked_on(plan.home, plan.sid, pressed))
        if new != plan.now:
            plan.write(new)
            written += 1
    if not written:
        raise HideError(409, "cannot_show")  # nothing would read differently: the list must not say "Shown"
    for row in rows:
        audit(conn, by, "hide.shown", idea_uuid,
              {"hidden_id": str(row["id"]), "kind": row["kind"], "reason_code": reason,
               **({"with_hidden_id": hid} if str(row["id"]) != hid else {})},
              reason=reason)  # fmt: skip
    log.info("hide.shown_line", idea_id=idea_uuid, hidden_id=hid, also_shown=len(rows) - 1, lines=written)
    (updated,) = [dict(r) for r in rows if str(r["id"]) == hid]
    return detail_view(updated)
