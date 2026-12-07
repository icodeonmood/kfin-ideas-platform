"""A reviewer's "Hide this" (L-HIDE.rules/7, S-R2) and the sharer's "Show it" / "Hide it" (L-HIDE.rules/6, C-HIDDEN.list).

"Hide this": the reviewer selects text in what they read (offsets in the masked copy, in code points, or in UTF-16
units when the browser sends them). It is masked at once in that text and, as whole words in any case, in every
other copy of the idea (`_sweep`): messages (and their English copy), answers, conversation messages, the title,
summary, how-often line and helper line, the parts, the fix, the desk's questions, the saved versions, the
similar-idea reasons, the draft's receipts, the names of files, the links (BLD-F122) and the team-up texts others read about the idea (a team-up note on it,
its lead's decline reason and a draft's ask to it, BLD-C235). Each changed copy gets a `hidden_details` row, the
value is stored sealed, the action is audited and the sharer is told (`detail_hidden_by_desk`). A selection must be
at least three characters with a letter or digit in it, and at most 300 (`selection_too_long` above that). When the
page sends the words it selected (`selected`, the masked words as the desk sees them) and the stored text no longer
has them at those offsets, the hide is refused with `stale` (409), so a range never lands on words the reviewer did
not select. A reviewer never hides on their own idea or on one their contribution was merged into (`forbidden`, as
lane B's `refuse_own`; the attempt is audited).

"Show it" needs one of the three reasons and puts the value back in the copy others read; "Hide it" masks it again,
there and in every copy made meanwhile, with the same sweep (BLD-C264). Both are the owner's alone and are audited;
the desk reads "Shown, because …" from `hidden_details`. A detail the review desk hid, or any detail holding a value
the desk hid, cannot be shown: the desk's hide wins (BLD-C066).

`hidden_now` is what is hidden on an idea at this moment. A writer that read the idea earlier (a draft's build, a match)
masks by it, under hide's lock, before it stores what it made (BLD-C264). What a person or the desk chose to hide is
always masked. What only the rules or the gatekeeper found is masked unless the texts it was made from still show it: the
rules take some words beside a folio for a name, and only the sentence they were found in has a "Show it".
"""

from __future__ import annotations

import datetime as dt
import importlib
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import partial
from types import ModuleType
from typing import Any, NamedTuple

from core.crypto import CryptoError, decrypt_json, encrypt_json
from core.db import Conn
from core.logging import get_logger
from hide import detect, lines, links
from hide.core import (
    BY_DESK,
    SHOW_REASONS,
    VAULT_TYPE,
    HideError,
    _seal_words,
    agreed_names,
    audit,
    carried_marks,
    detail_view,
    details_for,
    has_words,
    holding,
    idea_row,
    is_uuid,
    layout,
    lock,
    own_words,
    read_again,
    scope_for,
    sealed_key,
    spans_of,
    try_lock,
)
from hide.files import NAME_SUFFIX
from onepc.context import open_text, seal_text, sealed_context
from pii import vault

log = get_logger("hide")

DESK_SOURCES = ("part", "message", "answer", "title", "conversation", "fix", "link")
NOTIFY_KIND = "detail_hidden_by_desk"
MAX_SELECTION = 300  # code points; a longer selection is `selection_too_long` (422)
SELECTED_MAX = 10_000  # UTF-16 units of `selected`: twice the longest text (a 5,000-character message, V-FIELDS.submit/2)
MIN_SELECTION = 3  # shorter selections ("a", "5") would mask pieces of other words (BLD-C066)
PART_KEYS = ("title", "often", "who", "value", "area", "similar")
TITLE_FIELDS = ("title", "summary", "often", "helper_text")  # ideas columns the desk reads
FIX_FIELDS = ("how", "needs", "solved_note", "risks")  # idea_fix columns the desk reads
UNITS = ("cp", "utf16")


# ---- texts with a sealed owner's copy: messages, answers, conversation messages --------------------------------


@dataclass
class Sealed:
    source: str  # message | answer | conversation
    id: str
    table: str
    owner_user: str | None
    masked_now: str
    owner_text: str
    has_words: bool

    @property
    def in_place(self) -> bool:
        """No owner's words, and no owner to seal them for (an author no longer mapped, or words that will not open): the
        masked copy is the only one to read, so it is masked in place and its details carry no span. Spans would point into a copy that changes
        with each hide, and a second hide would garble it (BLD-C066)."""
        return not self.has_words and not self.owner_user


_SEALED_SQL = {
    "message": (
        "idea_messages",
        "SELECT m.id, m.text_encrypted, cm.user_id AS owner FROM idea_messages m JOIN ideas i ON i.id = m.idea_uuid "
        "LEFT JOIN contributor_map cm ON cm.contributor_code = i.contributor_code "
        "WHERE m.idea_uuid = %s {where} ORDER BY m.seq",
    ),
    "answer": (
        "answers",
        "SELECT a.id, a.text_encrypted, cm.user_id AS owner FROM answers a JOIN questions q ON q.id = a.question_id "
        "JOIN question_sets s ON s.id = q.set_id LEFT JOIN contributor_map cm ON cm.contributor_code = a.by_code "
        "WHERE s.idea_uuid = %s AND a.text_encrypted IS NOT NULL {where} ORDER BY a.saved_at",
    ),
    "conversation": (
        "conversation_entries",
        "SELECT e.id, e.text_encrypted, coalesce(e.author_user_id, cm.user_id) AS owner FROM conversation_entries e "
        "LEFT JOIN contributor_map cm ON cm.contributor_code = e.author_code "
        "WHERE e.idea_uuid = %s AND e.type = 'message' AND e.text_encrypted IS NOT NULL {where} ORDER BY e.at",
    ),
}
_WHERE_ID = {"message": "AND m.id = %s", "answer": "AND a.id = %s", "conversation": "AND e.id = %s"}


def load_sealed(conn: Conn, idea_uuid: str, source: str, source_id: str | None = None) -> list[Sealed]:
    table, sql = _SEALED_SQL[source]
    params: tuple[Any, ...] = (idea_uuid,)
    where = ""
    if source_id is not None:
        if not is_uuid(source_id):
            return []
        where, params = _WHERE_ID[source], (idea_uuid, source_id)
    out: list[Sealed] = []
    for r in conn.execute(sql.format(where=where), params).fetchall():
        sid = str(r["id"])
        masked = open_text(table, "text_encrypted", sid, r["text_encrypted"])
        if masked is None:
            continue
        words = own_words(conn, source, sid, idea_uuid=idea_uuid)
        owner = str(r["owner"]) if r["owner"] else None
        if words is None and has_words(conn, source, sid, idea_uuid=idea_uuid):
            # Their words are kept and will not open: masked in place, never sealed over (BLD-F121).
            owner = None
        out.append(
            Sealed(
                source,
                sid,
                table,
                owner,
                masked,
                words or masked,
                words is not None,
            )
        )
    return out


def _write_in_place(conn: Conn, src: Sealed, new: str) -> None:
    """Store a new masked copy for a text masked in place (`Sealed.in_place`)."""
    conn.execute(
        f"UPDATE {src.table} SET text_encrypted = %s WHERE id = %s",  # noqa: S608 (one of three fixed names)
        (seal_text(src.table, "text_encrypted", src.id, new), src.id),
    )
    src.masked_now = src.owner_text = new


def _write_sealed(conn: Conn, idea_uuid: str, src: Sealed, details: list[dict[str, Any]]) -> str:
    if src.in_place:
        return src.masked_now  # never rebuilt from spans: its callers mask it in place (`_write_in_place`)
    masked, _ = layout(src.owner_text, details)
    conn.execute(
        f"UPDATE {src.table} SET text_encrypted = %s WHERE id = %s",  # noqa: S608 (one of three fixed names)
        (seal_text(src.table, "text_encrypted", src.id, masked), src.id),
    )
    if src.source == "message":
        conn.execute(
            "UPDATE idea_messages SET spans = %s WHERE id = %s",
            (_jsonb([{k: v for k, v in s.items() if k != "hid"} for s in spans_of(details)]), src.id),
        )
    if not src.has_words and src.owner_user:
        _seal_words(conn, idea_uuid, src.source, src.id, src.owner_user, src.owner_text)
        src.has_words = True
    src.masked_now = masked
    return masked


def _jsonb(value: Any) -> Any:
    from psycopg.types.json import Jsonb

    return Jsonb(value)


def _owner_range(
    src: Sealed, details: list[dict[str, Any]], start: int, end: int
) -> tuple[int, int, dict[str, Any] | None]:
    """The reviewer's range in the masked copy -> the same range in the owner's words. A range on a shown detail
    returns that detail (the reviewer masks it again)."""
    rebuilt, segs = layout(src.owner_text, details)
    if rebuilt == src.masked_now:
        hit = [s for s in segs if s.m_end > s.m_start and s.m_start < end and start < s.m_end]
        for s in hit:
            if s.detail is not None and s.detail["state"] == "hidden":
                inside = s.m_start <= start and end <= s.m_end
                raise HideError(409, "already_hidden") if inside else HideError(400, "range_invalid")
        shown = [s for s in hit if s.detail is not None]
        if shown:
            s = shown[0]
            if len(shown) == 1 and s.m_start == start and s.m_end == end:
                return s.o_start, s.o_end, s.detail
            raise HideError(400, "range_invalid")
        first, last = hit[0], hit[-1]
        return first.o_start + (start - first.m_start), last.o_start + (end - last.m_start), None
    # The stored copy and the details disagree (written by another path): match by occurrence instead.
    selected = src.masked_now[start:end]
    k = len(detect.occurrences(src.masked_now[:start], selected))
    taken = [(int(d["span_start"]), int(d["span_end"])) for d in details if d.get("span_start") is not None]
    free = [
        (s, e)
        for s, e in detect.occurrences(src.owner_text, selected)
        if all(e <= a or s >= b for a, b in taken)
    ]
    if len(free) <= k:
        raise HideError(400, "range_invalid")
    return free[k][0], free[k][1], None


def _new_detail(
    conn: Conn,
    idea_uuid: str,
    source: str,
    source_id: str,
    start: int | None,
    end: int | None,
    kind: str,
    value: str,
    found_by: str = "reviewer",
) -> dict[str, Any]:
    tag = vault.assign(conn, scope_for(idea_uuid), VAULT_TYPE[kind], value)
    row = conn.execute(
        "INSERT INTO hidden_details (idea_uuid, source, source_id, span_start, span_end, kind, masked, vault_tag, "
        "found_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (idea_uuid, source, source_id, start, end, kind, detect.mask(kind, value), tag, found_by),
    ).fetchone()
    assert row is not None
    return dict(row)


def _copy_detail(
    conn: Conn, idea_uuid: str, source: str, source_id: str, kind: str, value: str, found_by: str
) -> dict[str, Any] | None:
    """A copy with no owner's words (a title, a part, a saved version…) that was masked in place: one row per copy and
    value, with no span, so it can be traced and listed (BLD-C066). Returns the row when it is new."""
    tag = vault.assign(conn, scope_for(idea_uuid), VAULT_TYPE[kind], value)
    row = conn.execute(
        "INSERT INTO hidden_details (idea_uuid, source, source_id, kind, masked, vault_tag, found_by) "
        "SELECT %s, %s, %s, %s, %s, %s, %s WHERE NOT EXISTS (SELECT 1 FROM hidden_details WHERE idea_uuid = %s "
        "AND source = %s AND source_id = %s AND vault_tag = %s AND span_start IS NULL) RETURNING *",
        (idea_uuid, source, source_id, kind, detect.mask(kind, value), tag, found_by,
         idea_uuid, source, source_id, tag),
    ).fetchone()  # fmt: skip
    return dict(row) if row else None


def _rehide(conn: Conn, detail: dict[str, Any], *, by_desk: bool = False) -> dict[str, Any]:
    """Hide a shown detail again. `by_desk`: the review desk hid it, so it becomes the desk's (the owner cannot show
    it again, BLD-C066)."""
    row = conn.execute(
        "UPDATE hidden_details SET state = 'hidden', reason = NULL, shown_by = NULL, shown_at = NULL, "
        "found_by = CASE WHEN %s THEN 'reviewer' ELSE found_by END WHERE id = %s RETURNING *",
        (by_desk, detail["id"]),
    ).fetchone()
    assert row is not None
    return dict(row)


# ---- texts with no owner's copy: title, summary, often, parts ---------------------------------------------------


# (the field a text is in, as "title" or "fix.how", the text) -> the text to keep.
Change = Callable[[str, str], str]


def _walk(node: Any, change: Change, field: str) -> Any:
    if isinstance(node, str):
        return change(field, node)
    if isinstance(node, list):
        return [_walk(x, change, field) for x in node]
    if isinstance(node, dict):
        return {k: _walk(v, change, f"{field}.{k}") for k, v in node.items()}
    return node


def _part_path(source_id: str) -> tuple[str, list[str]]:
    key, *path = source_id.split(".")
    if key not in PART_KEYS:
        raise HideError(404, "not_found")
    return key, path


def _get_path(node: Any, path: list[str]) -> Any:
    for p in path:
        if isinstance(node, list) and p.isdigit() and int(p) < len(node):
            node = node[int(p)]
        elif isinstance(node, dict) and p in node:
            node = node[p]
        else:
            raise HideError(404, "not_found")
    return node


def _set_path(node: Any, path: list[str], value: str) -> Any:
    if not path:
        return value
    head, rest = path[0], path[1:]
    if isinstance(node, list):
        out = list(node)
        out[int(head)] = _set_path(node[int(head)], rest, value)
        return out
    out_d = dict(node)
    out_d[head] = _set_path(node[head], rest, value)
    return out_d


def _plain_text(conn: Conn, idea_uuid: str, kind: str, source_id: str) -> tuple[str, Callable[[str], None]]:
    """The text a reviewer sees for a title, a fix field or a part, and how to write it back."""
    if kind in ("title", "fix"):
        fields, table, key = (
            (TITLE_FIELDS, "ideas", "id") if kind == "title" else (FIX_FIELDS, "idea_fix", "idea_uuid")
        )
        if kind == "fix" and source_id not in fields:
            raise HideError(404, "not_found")
        column = source_id if source_id in fields else "title"
        row = conn.execute(
            f"SELECT {column} AS t FROM {table} WHERE {key} = %s",  # noqa: S608 (fixed names only)
            (idea_uuid,),
        ).fetchone()
        if row is None or not isinstance(row["t"], str):
            raise HideError(404, "not_found")

        def write_plain(new: str) -> None:
            conn.execute(f"UPDATE {table} SET {column} = %s WHERE {key} = %s", (new, idea_uuid))  # noqa: S608

        return row["t"], write_plain
    key, path = _part_path(source_id)
    row = conn.execute(
        "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = %s", (idea_uuid, key)
    ).fetchone()
    if row is None or row["value"] is None:
        raise HideError(404, "not_found")
    whole = row["value"]
    text = _get_path(whole, path)
    if not isinstance(text, str):
        raise HideError(400, "range_invalid")

    def write_part(new: str) -> None:
        conn.execute(
            "UPDATE idea_parts SET value = %s WHERE idea_uuid = %s AND key = %s",
            (_jsonb(_set_path(whole, path, new)), idea_uuid, key),
        )

    return text, write_part


def _has_column(conn: Conn, table: str, column: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = %s "
            "AND column_name = %s",
            (table, column),
        ).fetchone()
        is not None
    )


@dataclass
class Swept:
    copies: int = 0  # texts changed, the lists among them
    lists: list[str] = field(default_factory=list)  # the ideas whose stored list of similar ideas changed
    rehidden: int = 0  # the owner's "Show it" undone because the desk hid the same value


def _sweep_places(
    conn: Conn,
    idea_uuid: str,
    source: str,
    source_id: str,
    words: str,
    value: str,
    kind: str,
    found_by: str,
    out: Swept,
    *,
    again: bool,
    read: ModuleType = detect,
    typer: str | None = None,
) -> list[dict[str, Any]] | None:
    """A detail for each new place of `value` in what a person typed. Returns the text's details to make its masked copy from,
    None when nothing changed. `read`: `links` for an address. `typer`: who typed the words, when they are kept: where a
    place of the value meets a detail already there, the text is read again as its next save reads it (`_meets`, BLD-C279;
    in every sweep since BLD-C287, "Hide it" and the agreed names included, except in a text where the person shows a part,
    `_held`)."""
    details = details_for(conn, idea_uuid, source, source_id)
    flipped = False

    def is_value(d: dict[str, Any]) -> bool:
        s, e = d.get("span_start"), d.get("span_end")
        return d["state"] == "shown" and s is not None and read.same_value(value, words[s:e])

    if found_by == "reviewer" and not again:
        for i, d in enumerate(details):
            if is_value(d):
                details[i] = _rehide(conn, d, by_desk=True)
                flipped = True
                out.rehidden += 1
    # One shown only against the carrying (BLD-C265) does not hold a sweep off: its place is new to this text, as before.
    marks = carried_marks(conn, idea_uuid, [d for d in details if is_value(d)])
    if marks:
        conn.execute("DELETE FROM hidden_details WHERE id = ANY(%s::uuid[])", (list(marks),))
        details = [d for d in details if str(d["id"]) not in marks]
    taken = [(int(d["span_start"]), int(d["span_end"])) for d in details if d.get("span_start") is not None]
    places = read.value_places(words, value)
    new = [(s, e) for s, e in places if all(e <= a or s >= b for a, b in taken)]
    met = _meets(details, places) if read is detect and typer and not _held(details, found_by) else []
    for s, e in new + met:
        written = words[s:e] if read is detect else value  # an address writes it "Kiran%20Rao"
        details.append(_new_detail(conn, idea_uuid, source, source_id, s, e, kind, written, found_by))
    if met and typer:
        return read_again(conn, idea_uuid, words, by=typer, source=source, source_id=source_id)
    return details if new or flipped else None


def _meets(details: list[dict[str, Any]], places: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The places of a value that meet a detail of the text, other than its own place and one inside a hidden detail, where
    nothing of it can be read (BLD-C279). The press used to leave them alone: "Gomathi pandey dhruv", where the rules hid
    "Gomathi pandey", kept "dhruv" readable when the desk hid "Pandey Dhruv", until the text was saved again. Each gets a
    detail of the value, then the text is read again as its next save reads it, which settles the two. Every sweep does
    this: the desk's, "Hide it" and the agreed names (BLD-C287); outside the desk's, not in a text where the person shows
    a part (`_held`)."""
    spans = [
        (int(d["span_start"]), int(d["span_end"]), d["state"])
        for d in details
        if d.get("span_start") is not None
    ]
    return [
        (s, e)
        for s, e in places
        if any(e > a and s < b for a, b, _ in spans)
        and not any((a, b) == (s, e) or (state == "hidden" and a <= s and e <= b) for a, b, state in spans)
    ]


def _held(details: list[dict[str, Any]], found_by: str) -> bool:
    """Whether a text where the person shows a part keeps today's way: in every sweep but the desk's (BLD-C264, BLD-C287).
    Reading a text again reads the whole of it, as its next save does, and that read keeps a shown part only beside the
    desk's value (`core._beside_shown`); against any other value it knows, the shown part goes. So "Hide it" and the agreed
    names read again only a text with no shown part, and touch no shown detail. A text with one keeps today's way until it
    is saved again (lane A's read, lane E's decision of 7 Dec)."""
    return found_by != "reviewer" and any(d["state"] == "shown" for d in details)


def _sweep_files(
    conn: Conn,
    idea_uuid: str,
    value: str,
    kind: str,
    found_by: str,
    out: Swept,
    plain: Callable[[str, str], None],
    *,
    again: bool,
) -> None:
    """The name of each file and link on the idea, and the address of each link (BLD-F122). What a file says is read last, by
    `_sweep`'s step 11.

    A link's address is kept as it was typed, so it gets a detail per place, as a message does. A file's name is kept only as
    its masked copy and is masked in place, and so is the name of a link whose address will not open."""
    for f in conn.execute(
        "SELECT id, name, url_encrypted FROM attachments WHERE idea_uuid = %s ORDER BY id FOR UPDATE",
        (idea_uuid,),
    ).fetchall():
        att_id, name = str(f["id"]), str(f["name"])
        source_id = f"{att_id}{NAME_SUFFIX}"
        address = open_text("attachments", "url_encrypted", att_id, f["url_encrypted"])
        if address is not None:
            details = _sweep_places(
                conn, idea_uuid, "file", source_id, address, value, kind, found_by, out, again=again, read=links
            )  # fmt: skip
            if details is not None:
                name_link(conn, att_id, address, details)
                out.copies += 1
            continue
        places = links.value_places(name, value)
        for s, e in reversed(places):
            name = name[:s] + detect.mask(kind, value) + name[e:]
        if places:
            conn.execute("UPDATE attachments SET name = %s WHERE id = %s", (name, att_id))
            plain("file", source_id)


def name_link(conn: Conn, att_id: str, address: str, details: list[dict[str, Any]]) -> None:
    """A link's row is named after its address as everyone reads it: made again when its details change."""
    from attachments.files import URL_MAX, link_name, parse_link  # it imports this package

    name = link_name(layout(address, details)[0], parse_link(address)[1])[:URL_MAX]
    conn.execute("UPDATE attachments SET name = %s WHERE id = %s AND name <> %s", (name, att_id, name))


# ---- previews other ideas keep (BLD-C264) ---------------------------------------------------------------------

PREVIEW_TEXTS = ("title", "in_their_words", "looking_for")  # an IdeaPreview's texts; its people's names stay


def mask_preview(match: dict[str, Any], fn: Callable[[str], str]) -> dict[str, Any]:
    """One stored SimilarMatch with the idea's own texts and the reason put through `fn`."""
    stored = match.get("idea")
    idea: dict[str, Any] = stored if isinstance(stored, dict) else {}
    texts = {k: fn(idea[k]) for k in PREVIEW_TEXTS if isinstance(idea.get(k), str)}
    out = {**match, "idea": {**idea, **texts}}
    if isinstance(match.get("reason"), str):
        out["reason"] = fn(match["reason"])
    return out


def _sweep_previews(
    conn: Conn, idea_uuid: str, fn: Callable[[str], str], *, on: str | None = None
) -> list[str]:
    """The previews of this idea that others keep: a draft's similar part holds each match's title, a sentence of its
    summary and what its sharer looks for, and the part stays after Send. `on`: that one idea's list only. Locked in
    uuid order, this idea's own list among them, so two sweeps over the same lists wait for each other rather than
    deadlock. Returns the ideas whose list changed. Runs under hide's lock on `idea_uuid`."""
    row = conn.execute("SELECT idea_id FROM ideas WHERE id = %s", (idea_uuid,)).fetchone()
    if row is None or not row["idea_id"]:
        return []  # never shared: nobody has a preview of it
    ref = str(row["idea_id"])
    changed: list[str] = []
    for kept in conn.execute(
        "SELECT idea_uuid, value FROM idea_parts WHERE key = 'similar' AND (idea_uuid = %(own)s OR value @> %(has)s) "
        "AND (%(on)s::uuid IS NULL OR idea_uuid = %(on)s::uuid) ORDER BY idea_uuid FOR UPDATE",
        {"own": idea_uuid, "has": _jsonb([{"idea": {"id": ref}}]), "on": on},
    ).fetchall():
        old = kept["value"] if isinstance(kept["value"], list) else []
        new = [mask_preview(m, fn) if (m.get("idea") or {}).get("id") == ref else m for m in old]
        if new != old:
            conn.execute(
                "UPDATE idea_parts SET value = %s WHERE idea_uuid = %s AND key = 'similar'",
                (_jsonb(new), kept["idea_uuid"]),
            )
            changed.append(str(kept["idea_uuid"]))
    return changed


def own_lines(conn: Conn, idea_uuid: str) -> str:
    """What everyone can read of an idea, as it is now: its title, its summary and the line about what its sharer looks
    for. A draft's title and summary are in its panel. Its previews and the reasons of its matches are made from these."""
    row = conn.execute(
        "SELECT i.title, coalesce(nullif(i.summary, ''), i.canvas->>'neutral_summary') AS summary, i.helper_text, "
        "CASE WHEN i.status = 'draft' THEN p.value END AS panel FROM ideas i "
        "LEFT JOIN idea_parts p ON p.idea_uuid = i.id AND p.key = 'title' WHERE i.id = %s",
        (idea_uuid,),
    ).fetchone()
    if row is None:
        return ""
    panel = row["panel"] if isinstance(row["panel"], dict) else {}
    lines = (panel.get("title") or row["title"], panel.get("summary") or row["summary"], row["helper_text"])
    return "\n".join(str(t) for t in lines if t)


def settle_preview(conn: Conn, idea_uuid: str, kept_on: str) -> None:
    """After `kept_on` stored a list with a preview of this idea: mask in it what is hidden on this idea now, under
    this idea's hide lock and in a transaction of its own. A sweep of this idea that ended before the list was stored
    is seen here; one that starts later finds the list (BLD-C264)."""
    with conn.transaction():
        lock(conn, idea_uuid)
        now = hidden_now(conn, idea_uuid)
        if now.values:
            _sweep_previews(conn, idea_uuid, now.masker(partial(own_lines, conn, idea_uuid)), on=kept_on)


# ---- team-up texts: a note, the lead's reason, a draft's ask (lane F's, BLD-F097) -----------------------------

TEAMUP = "teamup"  # their sealed source (E-ENUMS sealed_source)


def load_teamup(conn: Conn, idea_uuid: str) -> list[tuple[str, str]]:
    """The team-up texts others read about this idea (BLD-F097), as (the idea their words are kept under,
    `source_id`): each kept under the idea (a team-up note on it, "<request id>"; its lead's decline reason,
    "<request id>:decline"; an ask it sent while it was a draft, "<merge request id>:ask"), then each ask a draft
    sent to it, kept under that draft. Lane C's `load_sealed` maps only its own three tables, so these have their
    own loader. A text with no sealed words (sent before BLD-F097, or seeded) is skipped by its caller."""
    from teamup.adapters import ask_id  # lane F's module, loaded when the sweep needs it

    prefix = f"{uuid.UUID(idea_uuid)}:"  # `sealed_key` keeps a source_id that is not a row id under the idea's uuid
    texts = [
        (str(r["idea_uuid"]), str(r["source_id"]).removeprefix(prefix))
        for r in conn.execute(
            "SELECT idea_uuid, source_id FROM idea_words_sealed WHERE idea_uuid = %s AND source = %s ORDER BY id",
            (idea_uuid, TEAMUP),
        ).fetchall()
    ]
    texts += [
        (str(r["draft_uuid"]), ask_id(str(r["id"])))
        for r in conn.execute(
            "SELECT id, draft_uuid FROM merge_requests WHERE other_idea_uuid = %s ORDER BY sent_at, id",
            (idea_uuid,),
        ).fetchall()
    ]
    return list(dict.fromkeys(texts))


def _sweep_teamup(conn: Conn, idea_uuid: str, value: str, kind: str, found_by: str) -> int:
    """Each team-up text with its typer's sealed words: a `hidden_details` row (source `teamup`, under the idea the
    words are kept under) per new place of `value`, and the masked copy others read rebuilt from the words and all
    its details, written through lane F's writer, which also rewrites a copy a merge carried on (`merges`). The
    typer's words are never changed. No one shows a team-up detail (`_owner_of`), so there is no "Show it" to undo.
    Returns how many texts changed. Runs under hide's lock on the idea (`desk_hide`, the re-check), taken first."""
    # lane F's writer, as in hide/recheck.py's `teamup` branch (BLD-F097)
    from teamup.adapters import write_masked

    changed = 0
    for kept_under, source_id in load_teamup(conn, idea_uuid):
        words = own_words(conn, TEAMUP, source_id, idea_uuid=kept_under)
        if words is None:
            continue
        details = details_for(conn, kept_under, TEAMUP, source_id)
        taken = [
            (int(d["span_start"]), int(d["span_end"])) for d in details if d.get("span_start") is not None
        ]
        places = detect.value_places(words, value)
        new = [(s, e) for s, e in places if all(e <= a or s >= b for a, b in taken)]
        # As in `_sweep_places` (BLD-C279, BLD-C287). A draft's ask is kept under the draft, whose lock is taken only if
        # it is free.
        met = (
            [] if _held(details, found_by) else _meets(details, places)
        )  # no one shows a team-up detail; alike
        typer = _typer(conn, kept_under, source_id) if met else None
        if typer is None or (kept_under != idea_uuid and not try_lock(conn, kept_under)):
            met = []
        if not new and not met:
            continue
        for s, e in new + met:
            details.append(_new_detail(conn, kept_under, TEAMUP, source_id, s, e, kind, words[s:e], found_by))
        if met and typer:
            details = read_again(conn, kept_under, words, by=typer, source=TEAMUP, source_id=source_id)
        masked, _ = layout(words, details)
        if write_masked(conn, source_id, masked):
            changed += 1
    return changed


def _typer(conn: Conn, kept_under: str, source_id: str) -> str | None:
    """Who typed a team-up text: the owner of its sealed words."""
    row = conn.execute(
        "SELECT owner_user_id FROM idea_words_sealed WHERE idea_uuid = %s AND source = %s AND source_id = %s",
        (kept_under, TEAMUP, sealed_key(kept_under, source_id)),
    ).fetchone()
    return str(row["owner_user_id"]) if row and row["owner_user_id"] else None


def _sweep(
    conn: Conn,
    idea_uuid: str,
    value: str,
    kind: str,
    *,
    found_by: str = "reviewer",
    again: bool = False,
    names: bool = True,
) -> Swept:
    """Mask `value`, as whole words in any case, in every copy of this idea (L-HIDE.rules/7), the team-up texts others
    read about it included (BLD-C235). Texts with the owner's words get a detail per place (their masked copy is
    rebuilt from them); the other copies are masked in place and get one row each. When the desk hid it, a detail the
    owner chose to show with the same value is hidden again.

    `again`: the value was hidden, shown and hidden again (BLD-C264). The copies masked in place get no row, so the
    person's list reads as it did before "Show it", and no shown detail is touched: `hide_again` has hidden the
    person's own, and another person's is theirs.

    `names`: the full names inside a longer one the rules found ("Sunita Joshi" of "Jaipur Sunita Joshi") are masked after
    it, in the same way, but not what the sharer shows (BLD-C272)."""
    out = Swept()
    masked = detect.mask(kind, value)

    def masker(t: str) -> str:
        return detect.mask_in(t, value, masked)[0]

    # 0. The previews of this idea that others keep. First, because it locks rows of several ideas, in uuid order.
    out.lists = _sweep_previews(conn, idea_uuid, masker)
    out.copies += len(out.lists)

    def plain(source: str, source_id: str) -> None:
        if not again:
            _copy_detail(conn, idea_uuid, source, source_id, kind, value, found_by)
        out.copies += 1

    _sweep_files(conn, idea_uuid, value, kind, found_by, out, plain, again=again)

    # 1. Messages, answers and conversation messages: rebuilt from the owner's words.
    english = _has_column(conn, "idea_messages", "text_en_encrypted")  # lane C's drafts add an English copy
    for source in ("message", "answer", "conversation"):
        for src in load_sealed(conn, idea_uuid, source):
            if src.in_place:
                in_place, n = detect.mask_in(src.masked_now, value, masked)
                if n:
                    _write_in_place(conn, src, in_place)
                    plain(source, src.id)
            else:
                details = _sweep_places(
                    conn, idea_uuid, source, src.id, src.owner_text, value, kind, found_by, out, again=again,
                    typer=src.owner_user if src.has_words else None,
                )  # fmt: skip
                if details is not None:
                    _write_sealed(conn, idea_uuid, src, details)
                    out.copies += 1
            if source == "message" and english:
                row = conn.execute(
                    "SELECT text_en_encrypted FROM idea_messages WHERE id = %s", (src.id,)
                ).fetchone()
                text_en = (
                    open_text("idea_messages", "text_en_encrypted", src.id, row["text_en_encrypted"])
                    if row
                    else None
                )
                if text_en:
                    new_en, n = detect.mask_in(text_en, value, masked)
                    if n:
                        conn.execute(
                            "UPDATE idea_messages SET text_en_encrypted = %s WHERE id = %s",
                            (seal_text("idea_messages", "text_en_encrypted", src.id, new_en), src.id),
                        )
                        out.copies += 1

    # 2 to 4, 6 to 8. The words about the idea.
    _lines_about(conn, idea_uuid, lambda _field, t: masker(t), plain)

    # 5. The desk's questions (masked when written, `hide_text`), sealed per row.
    for q in conn.execute(
        "SELECT q.id, q.text_encrypted FROM questions q JOIN question_sets s ON s.id = q.set_id "
        "WHERE s.idea_uuid = %s",
        (idea_uuid,),
    ).fetchall():
        qid = str(q["id"])
        text = open_text("questions", "text_encrypted", qid, q["text_encrypted"])
        if text and detect.value_places(text, value):
            conn.execute(
                "UPDATE questions SET text_encrypted = %s WHERE id = %s",
                (seal_text("questions", "text_encrypted", qid, masker(text)), qid),
            )
            plain("desk", qid)

    # 9. The team-up texts the other party reads: a note on the idea, its lead's reason, a draft's ask (BLD-C235).
    out.copies += _sweep_teamup(conn, idea_uuid, value, kind, found_by)
    # 10. The review desk's own texts: sent questions, decision reasons, reversal and merge notes, the worth note
    # (lane B's writer, BLD-B278; non-negotiable 4).
    out.copies += _sweep_desk_texts(conn, idea_uuid, value, kind, found_by)
    # 11. The idea's checked files close until each has been read for what is hidden now (lane B's, BLD-B296).
    from attachments.look import close  # it imports this module

    close(conn, idea_uuid)
    if names and (kind, found_by) == ("name", "patterns") and detect.names_in(value):
        shown = _sharer_shows(conn, idea_row(conn, idea_uuid), _hidden_rows(conn, idea_uuid))
        for name in detect.names_in(value, shown):
            also = _sweep(conn, idea_uuid, name, kind, found_by=found_by, again=again, names=False)
            out.copies, out.lists = out.copies + also.copies, [*out.lists, *also.lists]
    return out


def sweep_agreed(conn: Conn, idea_uuid: str, values: Iterable[str], *, again: bool = False) -> int:
    """Mask names that both the rules and the gatekeeper found (`core.agreed_names`) in every copy of the idea, the longest
    first. None inside a name the sharer shows. Returns the copies changed (BLD-C277)."""
    values = sorted(dict.fromkeys(values), key=len, reverse=True)
    if not values:
        return 0
    inside = holding(_sharer_shows(conn, idea_row(conn, idea_uuid), _hidden_rows(conn, idea_uuid)))
    return sum(
        _sweep(conn, idea_uuid, v, "name", found_by="gatekeeper", again=again).copies
        for v in values
        if not inside(v)
    )


def _lines_about(
    conn: Conn,
    idea_uuid: str,
    change: Change,
    changed: Callable[[str, str], None],
    unopened: Callable[[str], None] = lambda _n: None,
) -> None:
    """Every text about the idea that is kept only as its masked copy, put through `change` and written back when it is
    another one: `_sweep`'s steps 2 to 4 and 6 to 8. `changed` is called after each write with the copy's source and id in
    `hidden_details`, `unopened` with the number of a saved version that will not open. The same texts as others keep them,
    in their previews of the idea, are `_sweep_previews`'s."""
    # 2. The idea's own lines: title, summary, how often, the helper line.
    idea = conn.execute(
        "SELECT title, summary, often, helper_text FROM ideas WHERE id = %s", (idea_uuid,)
    ).fetchone()
    for column in TITLE_FIELDS:
        old = idea[column] if idea else None
        if isinstance(old, str) and (new := change(column, old)) != old:
            conn.execute(f"UPDATE ideas SET {column} = %s WHERE id = %s", (new, idea_uuid))  # noqa: S608
            changed("title", column)

    # 3. The fix (masked copies; the person's own words for them are sealed as edits).
    fix = conn.execute(
        "SELECT how, needs, solved_note, risks FROM idea_fix WHERE idea_uuid = %s", (idea_uuid,)
    ).fetchone()
    for column in FIX_FIELDS:
        old = fix[column] if fix else None
        if isinstance(old, str) and (new := change(f"fix.{column}", old)) != old:
            conn.execute(f"UPDATE idea_fix SET {column} = %s WHERE idea_uuid = %s", (new, idea_uuid))  # noqa: S608
            changed("fix", column)

    # 4. The parts: value, why and the quote.
    for part in conn.execute(
        "SELECT key, value, why, source_quote FROM idea_parts WHERE idea_uuid = %s", (idea_uuid,)
    ).fetchall():
        key = str(part["key"])
        new_value = _walk(part["value"], change, key) if part["value"] is not None else None
        new_why = change(f"{key}.why", part["why"]) if part["why"] else part["why"]
        new_quote = part["source_quote"] and change(f"{key}.source_quote", part["source_quote"])
        if (new_value, new_why, new_quote) != (part["value"], part["why"], part["source_quote"]):
            conn.execute(
                "UPDATE idea_parts SET value = %s, why = %s, source_quote = %s WHERE idea_uuid = %s AND key = %s",
                (
                    _jsonb(new_value) if new_value is not None else None,
                    new_why,
                    new_quote,
                    idea_uuid,
                    key,
                ),
            )
            changed("part", key)

    # 6. Saved versions of the idea (the masked idea as saved, sealed as JSON).
    for v in conn.execute(
        "SELECT id, n, snapshot_encrypted FROM idea_versions WHERE idea_uuid = %s AND snapshot_encrypted IS NOT NULL",
        (idea_uuid,),
    ).fetchall():
        context = sealed_context("idea_versions", "snapshot_encrypted", f"{idea_uuid}:{v['n']}")
        try:
            snap = decrypt_json(bytes(v["snapshot_encrypted"]), context)
        except CryptoError:
            unopened(str(v["n"]))
            continue  # sealed another way: left as it is, never opened by the desk
        new_snap = _walk(snap, change, "version")
        if new_snap != snap:
            conn.execute(
                "UPDATE idea_versions SET snapshot_encrypted = %s WHERE id = %s",
                (encrypt_json(new_snap, context), v["id"]),
            )
            changed("version", str(v["n"]))

    # 7. Why another idea looks similar, in either direction.
    for link in conn.execute(
        "SELECT idea_uuid, other_idea_uuid, reason FROM similar_links WHERE idea_uuid = %s OR other_idea_uuid = %s",
        (idea_uuid, idea_uuid),
    ).fetchall():
        reason = change("reason", link["reason"])
        if reason != link["reason"]:
            conn.execute(
                "UPDATE similar_links SET reason = %s WHERE idea_uuid = %s AND other_idea_uuid = %s",
                (reason, link["idea_uuid"], link["other_idea_uuid"]),
            )
            other = link["other_idea_uuid"] if str(link["idea_uuid"]) == idea_uuid else link["idea_uuid"]
            changed("similar", str(other))

    # 8. The draft's receipts and suggestions.
    for run in conn.execute(
        "SELECT id, receipt, suggestions FROM draft_runs WHERE idea_uuid = %s", (idea_uuid,)
    ).fetchall():
        receipt = _walk(run["receipt"], change, "receipt")
        suggestions = _walk(run["suggestions"], change, "suggestions")
        if (receipt, suggestions) != (run["receipt"], run["suggestions"]):
            conn.execute(
                "UPDATE draft_runs SET receipt = %s, suggestions = %s WHERE id = %s",
                (_jsonb(receipt), _jsonb(suggestions), run["id"]),
            )
            changed("run", str(run["id"]))


# Lane B's module and function for the desk's own texts (BLD-B278). Nothing until that module is on main.
DESK_TEXTS = ("desk.text_recheck", "sweep_value")


def _sweep_desk_texts(conn: Conn, idea_uuid: str, value: str, kind: str, found_by: str) -> int:
    """`value` hidden in every desk text of the idea by lane B's own writer: `sweep_value(conn, idea_uuid, value,
    kind, *, found_by) -> int` (texts changed). Runs under hide's lock on the idea, taken first, as the team-up
    sweep does. 0 while lane B's module is not there; a module that is there but breaks on import still raises."""
    name, fn = DESK_TEXTS
    try:
        mod = importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name and name.startswith(exc.name):
            return 0
        raise
    sweep = getattr(mod, fn, None)
    return int(sweep(conn, idea_uuid, value, kind, found_by=found_by)) if callable(sweep) else 0


def _notify_sharer(conn: Conn, idea: dict[str, Any], by: str) -> bool:
    """Tell the sharer the review desk hid a detail (Inbox kind `detail_hidden_by_desk`, BLD-C063). IDs only: no refs,
    so the notice never carries the hidden value (L-HIDE.rules/8). Until lane A's notify knows the kind, the audit
    row is the record and nothing is posted. Returns whether a notice was posted."""
    import notify

    sharer = idea.get("sharer_user_id")
    if not sharer or str(sharer) == by:
        return False
    if NOTIFY_KIND not in notify.INBOX_KINDS:
        log.info("hide.notify_kind_pending", idea_id=str(idea["id"]))
        return False
    notify.post(conn, NOTIFY_KIND, [str(sharer)], idea_id=str(idea["id"]), sender=by)  # type: ignore[arg-type]
    return True


def _selection(text: str, start: int, end: int) -> tuple[int, str]:
    """The selected words without the spaces around them, and where they start. Refuses a selection shorter than
    three characters or with no letter or digit in it (BLD-C066)."""
    raw = text[start:end]
    value = raw.strip()
    if len(value) < MIN_SELECTION or not any(ch.isalnum() for ch in value):
        raise HideError(400, "range_invalid")
    return start + len(raw) - len(raw.lstrip()), value


def _code_points(text: str, start: int, end: int, units: str) -> tuple[int, int]:
    if units == "cp":
        return start, end
    s, e = detect.from_utf16(text, start), detect.from_utf16(text, end)
    if s is None or e is None or e <= s:
        raise HideError(400, "range_invalid")
    return s, e


def _range(text: str, start: int, end: int, units: str, selected: str | None) -> tuple[int, int]:
    """The reviewer's range in `text` (the masked copy they read), in code points. With `selected`, the words must
    still be there: `text[start:end]` and `selected`, each without the spaces at its ends, compared after the UTF-16
    conversion (the same words in either count); a range that no longer fits the text is the same case. Errors:
    `stale` (409) with `selected`, else `range_invalid`; `selection_too_long` (422) above MAX_SELECTION."""
    try:
        s, e = _code_points(text, start, end, units)
        if e > len(text):
            raise HideError(400, "range_invalid")
    except HideError:
        if selected is not None:
            raise HideError(409, "stale") from None
        raise
    if selected is not None and text[s:e].strip() != selected.strip():
        raise HideError(409, "stale")
    if e - s > MAX_SELECTION:
        raise HideError(422, "selection_too_long")
    return s, e


def _refuse_own(conn: Conn, by: str, idea: dict[str, Any]) -> None:
    """A reviewer never hides on their own idea, nor on one their contribution was merged into: lane B's rule for the
    desk page's `own` (`desk.store.is_own`, P-PRODUCT.roles/3). 403 `forbidden`; the attempt is audited after the
    rollback (`hide/api.py`)."""
    from desk.store import is_own

    if is_uuid(by) and is_own(conn, by, idea):
        raise HideError(
            403,
            "forbidden",
            audit=(by, "hide.own_idea_refused", str(idea["id"]), {"action": "desk_hide"}),
        )


def desk_hide(
    conn: Conn,
    idea_uuid: str,
    *,
    source_kind: str,
    source_id: str,
    start: int,
    end: int,
    by: str,
    units: str = "cp",
    selected: object = None,
) -> dict[str, Any]:
    """A reviewer's "Hide this". `units`: "cp" (code points, Python callers) or "utf16" (the browser's offsets, which
    the web passes on as they are). `selected`: optional, the masked words the reviewer selected; when the stored text
    no longer has them at those offsets the hide is refused with `stale` (`_range`). Returns the HiddenDetail.
    Errors: not_found, range_invalid, already_hidden, stale (409), selection_too_long (422), forbidden (403: the
    reviewer's own idea, `_refuse_own`)."""
    if source_kind not in DESK_SOURCES or units not in UNITS:
        raise HideError(400, "range_invalid")
    if (
        not isinstance(start, int)
        or not isinstance(end, int)
        or isinstance(start, bool)
        or isinstance(end, bool)
    ):
        raise HideError(400, "range_invalid")
    if selected is not None and not isinstance(selected, str):
        raise HideError(400, "range_invalid")
    if selected is not None and detect.to_utf16(selected, len(selected)) > SELECTED_MAX:
        raise HideError(422, "selection_too_long")
    if start < 0 or end <= start:
        raise HideError(400, "range_invalid")
    with conn.transaction():
        idea = idea_row(conn, idea_uuid)
        if idea["status"] == "draft":
            raise HideError(404, "not_found")  # the desk never sees a draft
        _refuse_own(conn, by, idea)
        lock(conn, idea_uuid)
        quoted = {a.hidden_id for a in agreed_names(conn, idea_uuid)}
        if source_kind in ("message", "answer", "conversation"):
            found = load_sealed(conn, idea_uuid, source_kind, source_id)
            if not found:
                raise HideError(404, "not_found")
            src = found[0]
            start, end = _range(src.masked_now, start, end, units, selected)
            _selection(src.masked_now, start, end)
            row, value = _hide_sealed(conn, idea_uuid, src, start, end)
        elif source_kind == "link":
            src = _load_link(conn, idea_uuid, source_id)
            start, end = _range(src.masked_now, start, end, units, selected)
            _selection(src.masked_now, start, end)
            row, value = _hide_link(conn, idea_uuid, src, start, end)
        else:
            text, write = _plain_text(conn, idea_uuid, source_kind, source_id)
            start, end = _range(text, start, end, units, selected)
            row, value = _hide_plain(conn, idea_uuid, source_kind, source_id, text, start, end, write)
        hid = str(row["id"])
        notified = _notify_sharer(conn, idea, by)
        # Before the sweep: its `hide.desk_hidden` row makes the desk's 'reviewer' rows on this idea the desk's
        # (`BY_DESK`), and the sweep reads them, also on the idea's first press (lane B, 7 Dec; BLD-C267).
        audit(
            conn,
            by,
            "hide.desk_hidden",
            idea_uuid,
            {"hidden_id": hid, "kind": row["kind"], "source": source_kind, "source_id": source_id,
             "sharer_notified": notified},
        )  # fmt: skip
        swept = _sweep(conn, idea_uuid, value, str(row["kind"]))
        # A name its owner had shown is hidden again, and with it what the gatekeeper quoted from it (BLD-C277).
        again = [v for a in agreed_names(conn, idea_uuid) if a.hidden_id not in quoted for v in a.values]
        copies = swept.copies + sweep_agreed(conn, idea_uuid, again)
        # The audit log is append-only, so what the sweep did is a row of its own, after it.
        audit(
            conn,
            by,
            "hide.desk_swept",
            idea_uuid,
            {"hidden_id": hid, "other_copies": copies, "rehidden": swept.rehidden},
        )
    log.info("hide.desk_hidden", idea_id=idea_uuid, hidden_id=hid, other_copies=copies)
    return detail_view(row)


def _hide_sealed(conn: Conn, idea_uuid: str, src: Sealed, start: int, end: int) -> tuple[dict[str, Any], str]:
    """The selection in a message, answer or conversation message: mapped to the owner's words and rebuilt from them,
    or masked in place when there are none and no owner (`Sealed.in_place`). Returns the detail and the value."""
    if src.in_place:
        return _hide_plain(
            conn, idea_uuid, src.source, src.id, src.masked_now, start, end,
            lambda new: _write_in_place(conn, src, new), spans=False,
        )  # fmt: skip
    details = details_for(conn, idea_uuid, src.source, src.id)
    o_start, o_end, shown = _owner_range(src, details, start, end)
    if shown is not None:
        row = _rehide(conn, shown, by_desk=True)  # the desk's hide now: the owner cannot show it again
        details = [row if str(d["id"]) == str(row["id"]) else d for d in details]
        _write_sealed(conn, idea_uuid, src, details)
        return row, src.owner_text[o_start:o_end]
    o_start, value = _selection(src.owner_text, o_start, o_end)
    kind = detect.classify(value, src.owner_text, o_start)
    row = _new_detail(conn, idea_uuid, src.source, src.id, o_start, o_start + len(value), kind, value)
    details.append(row)
    _write_sealed(conn, idea_uuid, src, details)
    return row, value


def _load_link(conn: Conn, idea_uuid: str, att_id: str) -> Sealed:
    """A link the review desk reads on the idea's page (BLD-B298): the idea's own, or one sent with an answer. Its
    address as typed is the owner's words, kept with the details of its name (`file`, "ATT-…:name", as BLD-F122 keeps
    them), and the address with those masked is what the desk selected in (`attachments.files.masked_address`). Read
    here only, never opened or fetched (non-negotiable 8). Anything else is `not_found`."""
    from attachments.files import IDEA_OWN  # it imports this package

    row = conn.execute(
        "SELECT url_encrypted FROM attachments WHERE id = %s AND idea_uuid = %s AND kind = 'link' "  # noqa: S608 (IDEA_OWN is fixed text)
        f"AND {IDEA_OWN} AND (answer_id IS NULL OR EXISTS (SELECT 1 FROM answers a "
        "WHERE a.id = attachments.answer_id AND a.sent_at IS NOT NULL)) FOR UPDATE",
        (att_id, idea_uuid),
    ).fetchone()
    address = open_text("attachments", "url_encrypted", att_id, row["url_encrypted"]) if row else None
    if address is None:
        raise HideError(404, "not_found")
    sid = f"{att_id}{NAME_SUFFIX}"
    masked = layout(address, details_for(conn, idea_uuid, "file", sid))[0]
    return Sealed("file", sid, "attachments", None, masked, address, True)


def _hide_link(conn: Conn, idea_uuid: str, src: Sealed, start: int, end: int) -> tuple[dict[str, Any], str]:
    """The selection in a link's address (BLD-B298), mapped to the address as typed as a message's is to its owner's
    words (`_owner_range`): a detail at its place there, and the link's name made again (`name_link`). The value is the
    selection decoded ("Kiran%20Rao" is "Kiran Rao"), so the sweep finds it however the idea's other texts write it. A
    range on a shown detail hides it again, the desk's now. Returns the detail and the value."""
    att_id = src.id.removesuffix(NAME_SUFFIX)
    details = details_for(conn, idea_uuid, "file", src.id)
    o_start, o_end, shown = _owner_range(src, details, start, end)
    if shown is not None:
        row = _rehide(conn, shown, by_desk=True)  # the owner cannot show it again
        details = [row if str(d["id"]) == str(row["id"]) else d for d in details]
        name_link(conn, att_id, src.owner_text, details)
        return row, links.decoded(src.owner_text[o_start:o_end])[0]
    o_start, o_end, value, kind = _link_words(src.owner_text, o_start, o_end)
    row = _new_detail(conn, idea_uuid, "file", src.id, o_start, o_end, kind, value)
    name_link(conn, att_id, src.owner_text, [*details, row])
    return row, value


def _link_words(address: str, start: int, end: int) -> tuple[int, int, str, str]:
    """The words selected in an address as typed, read decoded, as the sweep masks them (BLD-B298, lane C's review):
    the range takes whole escapes ("Kiran%2" is "Kiran%20") and drops the spaces around the words ("+a+" is "a"), and
    what is left is refused as `_selection` refuses a selection, when it is shorter than three characters or has no
    letter or digit (BLD-C066): "a" would be masked in every text on the idea. The kind is read in the decoded
    address at its place ("folio=" names a folio, "%40" is an email's "@"). Returns the range in `address`, the
    value and its kind."""
    text, at = links.decoded(address)
    picked = [i for i, (s, e) in enumerate(at) if s < end and e > start]
    while picked and text[picked[0]].isspace():
        picked.pop(0)
    while picked and text[picked[-1]].isspace():
        picked.pop()
    value = text[picked[0] : picked[-1] + 1] if picked else ""
    if len(value) < MIN_SELECTION or not any(ch.isalnum() for ch in value):
        raise HideError(400, "range_invalid")
    return at[picked[0]][0], at[picked[-1]][1], value, detect.classify(value, text, picked[0])


def _hide_plain(
    conn: Conn,
    idea_uuid: str,
    source: str,
    source_id: str,
    text: str,
    start: int,
    end: int,
    write: Callable[[str], None],
    *,
    spans: bool = True,
) -> tuple[dict[str, Any], str]:
    """Mask the selection in a text that is its only copy (a title, a part, the fix, or a text masked in place) and
    store its detail; `spans`: whether the detail keeps where it sits. Returns the detail and the value."""
    for a, b in detect.mask_tokens(text):
        if a < end and start < b:
            raise (
                HideError(409, "already_hidden")
                if a <= start and end <= b
                else HideError(400, "range_invalid")
            )
    s, value = _selection(text, start, end)
    kind = detect.classify(value, text, s)
    at = (s, s + len(value)) if spans else (None, None)
    row = _new_detail(conn, idea_uuid, source, source_id, at[0], at[1], kind, value)
    write(text[:s] + str(row["masked"]) + text[s + len(value) :])
    return row, value


# ---- the owner's "Show it" and "Hide it" ------------------------------------------------------------------


def _owner_of(conn: Conn, idea: dict[str, Any], detail: dict[str, Any]) -> str | None:
    source = str(detail["source"])
    if source == "teamup":  # a team-up text: no one shows or hides it here; its typer reads it (BLD-F097)
        return None
    if source in ("answer", "conversation"):
        found = load_sealed(conn, str(idea["id"]), source, str(detail["source_id"]))
        return found[0].owner_user if found else None
    if source == "file":  # whoever added it (BLD-F122), as `core.carried_values` has it
        row = conn.execute(
            "SELECT coalesce(a.uploaded_by_user, cm.user_id) AS added_by FROM attachments a LEFT JOIN contributor_map cm "
            "ON cm.contributor_code = a.uploaded_by_code WHERE a.id = %s",
            (str(detail["source_id"]).partition(":")[0],),
        ).fetchone()
        return str(row["added_by"]) if row and row["added_by"] else None
    return str(idea["sharer_user_id"]) if idea.get("sharer_user_id") else None


def _value_of(conn: Conn, idea_uuid: str, detail: dict[str, Any]) -> str | None:
    tag = detail.get("vault_tag")
    if not tag:
        return None
    hit = vault.mapping(conn, scope_for(idea_uuid)).get(str(tag))
    return hit[1] if hit else None


def _rewrite(
    conn: Conn, idea_uuid: str, detail: dict[str, Any], details_after: Callable[[], list[dict[str, Any]]]
) -> None:
    """Put the copy others read in line with the detail's new state."""
    source, sid = str(detail["source"]), str(detail["source_id"])
    if source in ("message", "answer", "conversation"):
        found = load_sealed(conn, idea_uuid, source, sid)
        if found:
            _write_sealed(conn, idea_uuid, found[0], details_after())
        return
    if source == "file" and sid.endswith(NAME_SUFFIX):
        att_id = sid.removesuffix(NAME_SUFFIX)
        link = conn.execute("SELECT url_encrypted FROM attachments WHERE id = %s", (att_id,)).fetchone()
        address = open_text("attachments", "url_encrypted", att_id, link["url_encrypted"]) if link else None
        if address is not None:  # a file's name is kept only as its masked copy
            name_link(conn, att_id, address, details_after())
        return
    # A line a person types ("edit", "title", "part", "fix"): "Show it" makes it again (`lines.show_line`), and "Hide it"
    # masks the value in every line (`hide_again`'s sweep), so nothing is written here (BLD-C268).


def _owned_detail(conn: Conn, idea_uuid: str, hid: str, by: str) -> tuple[dict[str, Any], dict[str, Any]]:
    if not is_uuid(hid):
        raise HideError(404, "not_found")
    idea = idea_row(conn, idea_uuid)
    if idea["status"] == "merged" and idea["idea_id"] is None:
        # A draft its lead merged in is read, never written (BLD-C155): refused as every draft write refuses it. A
        # shared idea, merged or not, keeps its sharer's Show it and Hide it.
        raise HideError(404, "not_found")
    lock(conn, idea_uuid)
    row = conn.execute(
        "SELECT * FROM hidden_details WHERE id = %s AND idea_uuid = %s FOR UPDATE",
        (hid, idea_uuid),
    ).fetchone()
    if row is None or _owner_of(conn, idea, dict(row)) != by:
        raise HideError(404, "not_found")  # someone else's detail looks exactly like a missing one
    return idea, dict(row)


def _desk_hid(conn: Conn, idea_uuid: str, detail: dict[str, Any]) -> bool:
    """The review desk hid this detail, or the same value elsewhere on this idea: the desk's hide wins (BLD-C066). Values
    are compared, not vault tags: the same number found as a folio and hidden as a name has two (BLD-C267)."""
    desks = conn.execute(
        f"SELECT id, vault_tag FROM hidden_details WHERE idea_uuid = %(idea)s AND {BY_DESK}",  # noqa: S608
        {"idea": idea_uuid, "entity": f"idea:{uuid.UUID(idea_uuid)}"},
    ).fetchall()
    if any(str(d["id"]) == str(detail["id"]) for d in desks):
        return True
    real = vault.mapping(conn, scope_for(idea_uuid)) if desks else {}
    if str(detail["vault_tag"]) not in real:
        return False
    value = real[str(detail["vault_tag"])][1]
    return any(
        detect.same_value(value, real[str(d["vault_tag"])][1]) for d in desks if str(d["vault_tag"]) in real
    )


def show(conn: Conn, idea_uuid: str, hid: str, *, reason: object, by: str) -> dict[str, Any]:
    """ "Show it" with one of the three reasons (L-HIDE.rules/6). Returns the HiddenDetail."""
    if reason not in SHOW_REASONS:
        raise HideError(400, "reason_required")
    with conn.transaction():
        _, detail = _owned_detail(conn, idea_uuid, hid, by)
        if _desk_hid(conn, idea_uuid, detail):
            raise HideError(403, "forbidden")
        if detail["state"] == "shown":
            return detail_view(detail)
        if detail["source"] in lines.NOBODYS:
            raise HideError(409, "cannot_show")  # a saved version, a receipt, a similar idea, a desk question
        if detail["source"] in lines.LINE_SOURCES:
            shown = lines.show_line(conn, idea_row(conn, idea_uuid), detail, reason=str(reason), by=by)
            log.info("hide.shown", idea_id=idea_uuid, hidden_id=hid, reason_code=str(reason))
            return shown
        # Marked the desk's, and it is not: the desk hid the value on another idea (BLD-C267). "Hide it" must work after.
        row = conn.execute(
            "UPDATE hidden_details SET state = 'shown', reason = %s, shown_by = %s, shown_at = %s, "
            "found_by = CASE found_by WHEN 'reviewer' THEN 'patterns' ELSE found_by END WHERE id = %s RETURNING *",
            (reason, by, dt.datetime.now(dt.UTC), hid),
        ).fetchone()
        assert row is not None
        updated = dict(row)
        _rewrite(
            conn,
            idea_uuid,
            updated,
            lambda: details_for(conn, idea_uuid, str(updated["source"]), str(updated["source_id"])),
        )
        audit(conn, by, "hide.shown", idea_uuid, {"hidden_id": hid, "kind": updated["kind"], "reason_code": reason},
              reason=str(reason))  # fmt: skip
    log.info("hide.shown", idea_id=idea_uuid, hidden_id=hid, reason_code=str(reason))
    return detail_view(updated)


# ---- what is hidden now (BLD-C264) -------------------------------------------------------------------------------


class HiddenValue(NamedTuple):
    kind: str
    value: str
    found_by: str
    chosen: bool  # a person or the review desk chose to hide it; the rest was only found


@dataclass(frozen=True)
class HiddenNow:
    values: tuple[HiddenValue, ...]  # the longest first, so a full name is masked before a part of it
    still_shown: int  # chosen to be hidden in one place, shown by the sharer in another: left as it is

    def masker(self, source: Callable[[], str]) -> Callable[[str], str]:
        """Masks these values in a text made from `source` (read only when needed): always what was chosen, and what
        was only found unless `source` itself still shows it."""
        said = source() if any(not v.chosen for v in self.values) else ""
        values = [v for v in self.values if v.chosen or not detect.value_places(said, v.value)]

        def mask(text: str) -> str:
            for v in values:
                text = detect.mask_in(text, v.value, detect.mask(v.kind, v.value))[0]
            return text

        return mask


def _sharer(idea: dict[str, Any]) -> str | None:
    return str(idea["sharer_user_id"]) if idea.get("sharer_user_id") else None


def _shown(conn: Conn, idea: dict[str, Any], by: str | None) -> list[tuple[dict[str, Any], str]]:
    """The details `by` shows on the idea, with their values."""
    rows = conn.execute(
        "SELECT * FROM hidden_details WHERE idea_uuid = %s AND state = 'shown' AND vault_tag IS NOT NULL "
        "ORDER BY created_at, id",
        (idea["id"],),
    ).fetchall()
    if by is None or not rows:
        return []
    values = vault.mapping(conn, scope_for(str(idea["id"])))
    return [
        (dict(r), values[str(r["vault_tag"])][1])
        for r in rows
        if str(r["vault_tag"]) in values and _owner_of(conn, idea, dict(r)) == by
    ]


def _hidden_rows(conn: Conn, idea_uuid: str) -> list[tuple[str, HiddenValue]]:
    """Every hidden detail on the idea with a value, by its vault tag, the chosen ones first for a tag, the desk's before
    the others. `chosen`: the desk hid it, or someone pressed "Hide it" on it (a `hide.rehidden` audit row names it), or it
    was carried from such a detail into this text (a `hide.carried` row says `chosen`, BLD-C265).

    The desk's are those it hid on this idea (`core.BY_DESK`)."""
    rows = conn.execute(
        "SELECT vault_tag, kind, found_by, desks OR EXISTS (SELECT 1 FROM audit_log a WHERE a.entity = %(entity)s "  # noqa: S608 (fixed SQL)
        "AND (a.action = 'hide.rehidden' OR (a.action = 'hide.carried' AND a.after->>'chosen' = 'true')) "
        "AND a.after->>'hidden_id' = d.id::text) AS chosen FROM ("
        f"SELECT *, {BY_DESK} AS desks FROM hidden_details "
        "WHERE idea_uuid = %(idea)s AND state = 'hidden' AND vault_tag IS NOT NULL) d "
        "ORDER BY vault_tag, desks DESC, chosen DESC, kind, found_by",
        {"idea": idea_uuid, "entity": f"idea:{uuid.UUID(idea_uuid)}"},
    ).fetchall()
    if not rows:
        return []
    real = vault.mapping(conn, scope_for(idea_uuid))
    return [
        (tag, HiddenValue(str(r["kind"]), real[tag][1], str(r["found_by"]), bool(r["chosen"])))
        for r in rows
        if (tag := str(r["vault_tag"])) in real
    ]


def _sharer_shows(conn: Conn, idea: dict[str, Any], hidden: list[tuple[str, HiddenValue]]) -> list[str]:
    """The values the sharer shows on the idea, without those the review desk hid: its hide wins (BLD-C066). And without
    those shown only against the carrying (`core.carried_marks`): that keeps one text as it is and opens nothing else."""
    desks = [v.value for _, v in hidden if v.chosen and v.found_by == "reviewer"]
    shown = _shown(conn, idea, _sharer(idea))
    marks = carried_marks(conn, str(idea["id"]), [d for d, _ in shown])
    return [
        value
        for d, value in shown
        if str(d["id"]) not in marks and not any(detect.same_value(x, value) for x in desks)
    ]


def hidden_now(conn: Conn, idea_uuid: str) -> HiddenNow:
    """Every value with a hidden detail on the idea and none its sharer still shows: a title, a part or a reason made
    from the sharer's words must not hold it. The same value found as two kinds has two vault tags, so values are
    compared, not tags; a chosen value is `found_by` whoever chose it, the desk first. With a name the rules found, the
    full names in it (`detect.names_in`), and the part of it that the gatekeeper quoted (`core.agreed_names`). Empty when the
    idea is gone. Never leaves the worker."""
    rows = _hidden_rows(conn, idea_uuid)
    if not rows:
        return HiddenNow((), 0)
    shown = _sharer_shows(conn, idea_row(conn, idea_uuid), rows)
    own = {v.value.casefold() for _, v in rows}
    rows += [
        (f"{tag} {name}", v._replace(value=name))
        for tag, v in rows
        if (v.kind, v.found_by) == ("name", "patterns")
        for name in detect.names_in(v.value, shown)
        if name.casefold() not in own
    ]
    inside = holding(shown)
    agreed = {v.casefold(): v for a in agreed_names(conn, idea_uuid) for v in a.values if not inside(v)}
    # A name that both found counts as the gatekeeper's: a file is not read for every name the rules alone found (BLD-B296).
    rows = [
        (tag, v._replace(found_by="gatekeeper"))
        if (v.kind, v.found_by, v.chosen) == ("name", "patterns", False) and v.value.casefold() in agreed
        else (tag, v)
        for tag, v in rows
    ]
    own = {v.value.casefold() for _, v in rows}
    rows += [
        (f"agreed {value}", HiddenValue("name", value, "gatekeeper", False))
        for folded, value in agreed.items()
        if folded not in own
    ]
    chosen = sorted((v for _, v in rows if v.chosen), key=lambda v: v.found_by != "reviewer")
    by_tag: dict[str, HiddenValue] = {}
    for tag, v in rows:
        by_tag.setdefault(tag, v)
    hidden: list[HiddenValue] = []
    still_shown = 0
    may_show = detect.quick_look("\n".join(shown))  # a sheet can hold thousands of hidden names
    for v in by_tag.values():
        choice = next((c for c in chosen if detect.same_value(v.value, c.value)), None)
        if may_show(v.value) and any(detect.same_value(v.value, s) for s in shown):
            still_shown += choice is not None
        else:
            hidden.append(v._replace(chosen=choice is not None, found_by=(choice or v).found_by))
    return HiddenNow(tuple(sorted(hidden, key=lambda v: -len(v.value))), still_shown)


def lock_copies(conn: Conn, *idea_uuids: str) -> None:
    """Hide's lock on each idea and on every idea an ask it sent is read on, in uuid order and before any row: the desk
    sweeps an ask under the other idea's lock (BLD-C239)."""
    asked = conn.execute(
        "SELECT DISTINCT other_idea_uuid FROM merge_requests WHERE draft_uuid = ANY(%s::uuid[]) "
        "AND other_idea_uuid IS NOT NULL",
        (list(idea_uuids),),
    ).fetchall()
    own = {str(uuid.UUID(i)) for i in idea_uuids}
    for key in sorted(own | {str(r["other_idea_uuid"]) for r in asked}):
        lock(conn, key)


def hide_again(conn: Conn, idea_uuid: str, hid: str, *, by: str) -> dict[str, Any]:
    """ "Hide it": reverses "Show it", in the detail's own text and in every copy made meanwhile (BLD-C264). Returns the
    HiddenDetail.

    The person's other shown places of the same value are hidden with it, each with its own audit row (lane E for the
    product lead, 4 Dec): one left shown would put the value back in the next build. Another person's shown detail is
    theirs. The title, the parts and the rest were made from the sharer's words, so when someone else hides their own
    detail and the sharer still shows that value, only that person's texts change."""
    with conn.transaction():
        if is_uuid(idea_uuid):
            lock_copies(conn, idea_uuid)
        idea, detail = _owned_detail(conn, idea_uuid, hid, by)
        if detail["found_by"] == "reviewer":
            raise HideError(403, "forbidden")  # the desk's own hide: not the owner's to change
        if detail["state"] == "hidden":
            return detail_view(detail)
        value = _value_of(conn, idea_uuid, detail)
        same = [
            d
            for d, shown in _shown(conn, idea, by)
            if str(d["id"]) != hid and value is not None and detect.same_value(value, shown)
        ]
        done = []
        for d in (detail, *same):
            now = _rehide(conn, d)
            source, source_id = str(now["source"]), str(now["source_id"])
            _rewrite(conn, idea_uuid, now, partial(details_for, conn, idea_uuid, source, source_id))
            done.append(now)
        updated, others = done[0], done[1:]
        copies = 0
        shown_by_sharer = _sharer_shows(conn, idea, _hidden_rows(conn, idea_uuid))
        if value is not None and not any(detect.same_value(value, s) for s in shown_by_sharer):
            copies = _sweep(
                conn, idea_uuid, value, str(updated["kind"]), found_by=str(updated["found_by"]), again=True
            ).copies
        ids = {str(d["id"]) for d in done}
        agreed = [v for a in agreed_names(conn, idea_uuid) if a.hidden_id in ids for v in a.values]
        copies += sweep_agreed(conn, idea_uuid, agreed, again=True)
        audit(conn, by, "hide.rehidden", idea_uuid,
              {"hidden_id": hid, "kind": updated["kind"], "other_copies": copies})  # fmt: skip
        for d in others:
            audit(conn, by, "hide.rehidden", idea_uuid,
                  {"hidden_id": str(d["id"]), "kind": d["kind"], "with_hidden_id": hid})  # fmt: skip
    log.info("hide.rehidden", idea_id=idea_uuid, hidden_id=hid, also_hidden=len(others), other_copies=copies)
    return detail_view(updated)
