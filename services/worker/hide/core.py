"""Storing what was hidden, and every change to it (L-HIDE.rules, L-HIDE.audit; DEC-103).

Where things live (cut-over 20261121500100):
- the masked copy: the text's own column (`idea_messages.text_encrypted`, `answers.text_encrypted`,
  `conversation_entries.text_encrypted`, sealed with the data key; `ideas.title`, `idea_parts.value`), the only copy
  anyone else gets;
- the person's own words: `idea_words_sealed` (worker-only, vault key), keyed by (source, `sealed_key`): a row id as
  it is, any other id under the idea's uuid, so two ideas' "version 2" never meet (BLD-C066);
- each value: `pseudonym_vault` (worker-only, encrypted) under the idea's hide scope `DRAFT-<idea uuid>`, which
  never changes when the draft is shared;
- `hidden_details`: kind, span in the owner's text, the masked form, the vault tag, who found it and whether the
  owner chose "Show it" (with the reason). Never the value.

Every detect, show and hide is written to `audit_log` with IDs, kinds and reason codes only.

A value hidden in one of a person's texts on an idea is hidden in their next texts on it ("carried", BLD-C265:
`carried_values`). Two audit rows keep track, each written once for a place: `hide.carried` (`chosen`: someone pressed "Hide
it" on it, not only the rules found it) and `hide.found_here`, when a later save finds the value in that text itself.

A name the rules hid and the assistant quoted later, from the same text, is looked for in everyone's texts on the idea, as
what the assistant finds by itself is (BLD-C277: `agreed_names`). Its row stays the rules' find. The audit row
`hide.also_found` says which characters of the stored value both found.
"""

from __future__ import annotations

import dataclasses
import re
import uuid
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Container, Iterable
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any

from psycopg.types.json import Jsonb

from core.db import Conn
from core.logging import get_logger
from hide import detect
from onepc.context import open_text, seal_text
from pii import vault

log = get_logger("hide")

SEALED_SOURCES = (
    "message",
    "answer",
    "conversation",
    "edit",
    "teamup",
)  # idea_words_sealed.source (E-ENUMS sealed_source)
DETAIL_SOURCES = (*SEALED_SOURCES, "file", "desk", "title", "part")  # what hide_into takes (BLD-C062)
SWEPT_SOURCES = ("fix", "version", "similar", "run")  # hidden_details.source for swept copies only (BLD-C066)
SHOW_REASONS = ("scheme_or_product_code", "internal_reference", "made_up_example")  # E-ENUMS show_reason
VAULT_TYPE = {
    "folio": "FOLIO_NUMBER",
    "pan": "PAN",
    "phone": "PHONE",
    "email": "EMAIL",
    "account": "ACCOUNT_NUMBER",
    "aadhaar": "AADHAAR",
    "name": "PERSON",
}


class HideError(Exception):
    """A refusal the API turns into `{error: {code, message}}`. The code is safe to log. `audit` (by, action,
    idea_uuid, after; IDs and codes only) is written by `hide/api.py` after the rollback, so a refused attempt that
    must leave a trace keeps it."""

    def __init__(
        self, status: int, code: str, *, audit: tuple[str, str, str, dict[str, Any]] | None = None
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.audit = audit


class GatekeeperUnavailable(Exception):
    """A re-check found the gateway still down: the job runner tries again later. Carries the gateway's code only."""


@dataclass
class Hidden:
    """What `hide_message` did to one text. `masked` is the only copy anyone else may get."""

    masked: str
    spans: list[dict[str, Any]] = field(default_factory=list)  # {start, end, kind, hid}: the owner's own text
    details: list[dict[str, Any]] = field(default_factory=list)  # E-ENTITIES HiddenDetail
    counts: dict[str, int] = field(default_factory=dict)  # hidden (not shown) details by kind
    receipt: str | None = None  # "Hid 3 personal details from everyone but you: …"
    kinds_line: str = ""  # "Folio number, PAN and phone number"
    # The gatekeeper's check of this text is complete (it answered, or the text is blank). False while the assistant
    # is off or the gateway failed, so a caller that keeps its own re-check marker (lane B's desk texts, BLD-B278)
    # never marks such a text done (BLD-C231).
    gatekeeper_checked: bool = False

    @property
    def hidden_count(self) -> int:
        return sum(self.counts.values())


# ---- helpers -----------------------------------------------------------------------------------------------


def is_uuid(value: object) -> bool:
    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True


def scope_for(idea_uuid: str) -> str:
    """The vault scope for hidden values: one per idea, the same before and after it is shared."""
    return f"DRAFT-{uuid.UUID(idea_uuid)}"


def idea_row(conn: Conn, idea_uuid: str) -> dict[str, Any]:
    if not is_uuid(idea_uuid):
        raise HideError(404, "not_found")
    row = conn.execute(
        "SELECT i.id, i.idea_id, i.status, i.contributor_code, cm.user_id AS sharer_user_id FROM ideas i "
        "LEFT JOIN contributor_map cm ON cm.contributor_code = i.contributor_code WHERE i.id = %s",
        (idea_uuid,),
    ).fetchone()
    if row is None:
        raise HideError(404, "not_found")
    return dict(row)


def lock(conn: Conn, idea_uuid: str) -> None:
    """One change at a time per idea (desk hide, an edit's re-run, Show it), inside the caller's transaction."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"hide:{idea_uuid}",))


def try_lock(conn: Conn, idea_uuid: str) -> bool:
    """`lock` without waiting: False when someone else holds it. For a transaction that already holds rows, which must
    never wait for hide's lock (BLD-C067, BLD-C264)."""
    row = conn.execute(
        "SELECT pg_try_advisory_xact_lock(hashtext(%s)) AS got", (f"hide:{idea_uuid}",)
    ).fetchone()
    return bool(row and row["got"])


def audit(
    conn: Conn, by: str, action: str, idea_uuid: str, after: dict[str, Any], reason: str | None = None
) -> None:
    actor = f"user:{by}" if is_uuid(by) else str(by)
    conn.execute(
        "INSERT INTO audit_log (actor, action, entity, after, reason) VALUES (%s, %s, %s, %s, %s)",
        (actor, action, f"idea:{idea_uuid}", Jsonb(after), reason),
    )


def detail_view(row: dict[str, Any]) -> dict[str, Any]:
    """E-ENTITIES HiddenDetail."""
    out: dict[str, Any] = {
        "id": str(row["id"]),
        "kind": row["kind"],
        "masked": row["masked"],
        "state": row["state"],
    }
    if row.get("reason"):
        out["reason"] = row["reason"]
    if row.get("shown_at") is not None:
        out["shown_at"] = row["shown_at"].isoformat()
    return out


def details_for(conn: Conn, idea_uuid: str, source: str, source_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM hidden_details WHERE idea_uuid = %s AND source = %s AND source_id = %s "
        "ORDER BY span_start NULLS LAST, created_at",
        (idea_uuid, source, source_id),
    ).fetchall()
    return [dict(r) for r in rows]


# A detail the review desk hid on this idea: it hid something here (its `hide.desk_hidden` audit row), and not only a team-up
# text. Its hide on another idea also marks 'reviewer' the ask a draft sent there, kept under the draft. The desk never looked
# at that draft, so what its sharer shows there stays their choice (BLD-C264, BLD-C267). Params: `entity` (`idea:<uuid>`).
BY_DESK = (
    "found_by = 'reviewer' AND source <> 'teamup' AND EXISTS (SELECT 1 FROM audit_log "
    "WHERE entity = %(entity)s AND action = 'hide.desk_hidden')"
)


def known_values(
    conn: Conn, idea_uuid: str, extra_tags: set[str] | None = None, agreed: Iterable[str] = ()
) -> dict[str, tuple[str, str]]:
    """Values hidden on this idea by a reviewer or the gatekeeper (and `extra_tags`), to hide again wherever they
    appear: value -> (kind, found_by). One the desk hid on another idea only is hidden too, as a find of the rules, so
    that the person can show it (`BY_DESK`). With a name the rules found, the full names in it (`detect.names_in`).
    `agreed`: the names both the rules and the gatekeeper found in other people's texts (`agreed_names`). Read from the
    vault; never leaves the worker."""
    both = dict.fromkeys(agreed, ("name", "gatekeeper"))
    rows = conn.execute(
        f"SELECT DISTINCT vault_tag, kind, CASE WHEN found_by = 'reviewer' AND NOT ({BY_DESK}) THEN 'patterns' "  # noqa: S608
        "ELSE found_by END AS found_by FROM hidden_details WHERE idea_uuid = %(idea)s AND vault_tag IS NOT NULL "
        "AND state = 'hidden' AND (found_by IN ('reviewer', 'gatekeeper') OR vault_tag = ANY(%(tags)s::text[])) "
        "ORDER BY found_by, kind",
        {
            "idea": idea_uuid,
            "entity": f"idea:{uuid.UUID(idea_uuid)}",
            "tags": sorted(extra_tags or set()),
        },
    ).fetchall()
    if not rows:
        return both
    mapping = vault.mapping(conn, scope_for(idea_uuid))
    out: dict[str, tuple[str, str]] = {}
    for r in rows:
        if r["vault_tag"] in mapping:
            value = mapping[r["vault_tag"]][1]
            found_by = str(r["found_by"])
            if value and (value not in out or found_by == "reviewer"):
                out[value] = (str(r["kind"]), found_by)
    for value, hidden in list(out.items()):
        for name in detect.names_in(value) if hidden == ("name", "patterns") else ():
            out.setdefault(name, hidden)
    return both | out


# A value someone chose to hide: any row the desk stored (`BY_DESK` or not, a team-up text's included), and one hidden with
# "Hide it" or carried as such a choice. Params: `idea`, `entity` (`idea:<uuid>`).
_CHOSEN_SQL = """
SELECT DISTINCT vault_tag, kind FROM hidden_details WHERE idea_uuid = %(idea)s AND vault_tag IS NOT NULL
  AND state = 'hidden' AND (found_by = 'reviewer' OR id::text IN (
    SELECT after->>'hidden_id' FROM audit_log WHERE entity = %(entity)s
    AND (action = 'hide.rehidden' OR (action = 'hide.carried' AND after->>'chosen' = 'true'))))
"""


def chosen_values(conn: Conn, idea_uuid: str, agreed: Iterable[Agreed] = ()) -> tuple[str, ...]:
    """The values `detect.find` looks for in a colleague's or a client's name too (`everywhere`), as the sweeps hide them
    there (BLD-C264, BLD-C277, BLD-C287): what the desk hid, on this idea or another, also in a row stored before BLD-C267
    that `known_values` reads as a find of the rules; what someone hid with "Hide it"; and the names both the rules and the
    assistant found (`agreed`, DEC-163). With a name, the full names inside it, which "Hide it" hides too (`desk._sweep`).
    Any other name the rules found is not looked for there (BLD-C269, part 2). Read from the vault; never leaves the
    worker."""
    out = [v for a in agreed for v in a.values]
    rows = conn.execute(_CHOSEN_SQL, {"idea": idea_uuid, "entity": f"idea:{idea_uuid}"}).fetchall()
    real = vault.mapping(conn, scope_for(idea_uuid)) if rows else {}
    for r in rows:
        value = real[str(r["vault_tag"])][1] if str(r["vault_tag"]) in real else ""
        out += [value, *detect.names_in(value)] if value and r["kind"] == "name" else [value]
    return tuple(v for v in dict.fromkeys(out) if v)


# ---- what a person's other texts on the idea hide here (BLD-C265) --------------------------------------------


@dataclass(frozen=True)
class Carried:
    """What one person hid in their texts on an idea, for the text they save now. Never leaves the worker.

    `values`: value -> (kind, found_by), for `detect.find`. `chosen`: those of them someone chose to hide. `shown`: vault
    tag -> value they show on the idea now, which is their latest choice and never carried."""

    values: dict[str, tuple[str, str]] = field(default_factory=dict)
    chosen: tuple[str, ...] = ()
    shown: dict[str, str] = field(default_factory=dict)

    def is_chosen(self, value: str) -> bool:
        return any(detect.same_value(c, value) for c in self.chosen)

    def is_shown(self, value: str) -> bool:
        return any(detect.same_value(s, value) for s in self.shown.values())


# Whose text a detail stands in. Nobody's: a desk text, and a title or a part masked in place.
_TYPER_JOINS = """
JOIN ideas i ON i.id = d.idea_uuid
LEFT JOIN idea_words_sealed w ON w.idea_uuid = d.idea_uuid AND w.source = d.source
  AND w.source_id IN (d.source_id, d.idea_uuid::text || ':' || d.source_id)
LEFT JOIN contributor_map sharer ON sharer.contributor_code = i.contributor_code
LEFT JOIN attachments f ON d.source = 'file' AND f.id = split_part(d.source_id, ':', 1)
LEFT JOIN contributor_map adder ON adder.contributor_code = f.uploaded_by_code
"""
_TYPER = """CASE d.source
      WHEN 'file' THEN coalesce(f.uploaded_by_user, adder.user_id)
      WHEN 'edit' THEN coalesce(w.owner_user_id, sharer.user_id)
      ELSE w.owner_user_id END"""

# A choice is the person's who made it: the actor of "Hide it" on this detail, or of the save that carried one there. A name
# the rules found is the person's whose text it stands in.
_CARRIED_SQL = f"""
WITH chosen AS (
  SELECT DISTINCT after->>'hidden_id' AS id FROM audit_log WHERE entity = %(entity)s AND actor = %(actor)s
  AND (action = 'hide.rehidden' OR (action = 'hide.carried' AND after->>'chosen' = 'true'))
)
SELECT d.*, c.id IS NOT NULL AS chosen FROM hidden_details d
{_TYPER_JOINS}
LEFT JOIN chosen c ON c.id = d.id::text
WHERE d.idea_uuid = %(idea)s AND d.vault_tag IS NOT NULL AND (
  (d.state = 'shown' AND d.shown_by = %(by)s)
  OR (d.state = 'hidden' AND (c.id IS NOT NULL OR (
    d.kind = 'name' AND d.found_by = 'patterns' AND d.span_start IS NOT NULL AND %(by)s = {_TYPER})))
)
ORDER BY d.created_at, d.id
"""  # noqa: S608 (fixed words only)

_AGREED_SQL = f"""
SELECT DISTINCT d.id, d.vault_tag, (a.after->>'start')::int AS s, (a.after->>'end')::int AS e, ({_TYPER})::text AS typer
FROM audit_log a JOIN hidden_details d ON d.id::text = a.after->>'hidden_id'
{_TYPER_JOINS}
WHERE a.entity = %s AND a.action = 'hide.also_found' AND d.idea_uuid = %s AND d.state = 'hidden'
  AND d.vault_tag IS NOT NULL
ORDER BY d.id, s, e
"""  # noqa: S608 (fixed words only)


@dataclass(frozen=True)
class Agreed:
    """A hidden name that both the rules and the assistant found in one text (BLD-C277). Never leaves the worker."""

    hidden_id: str
    typer: str | None  # whose text it stands in
    quote: str
    values: tuple[str, ...]  # `agreed_values`


def agreed_names(conn: Conn, idea_uuid: str) -> list[Agreed]:
    """The names the rules hid on this idea that the assistant quoted from the same text later, whole or in part. They are
    looked for in everyone's texts, as if the assistant had read the text first. One the person shows is none of them."""
    rows = conn.execute(_AGREED_SQL, (f"idea:{idea_uuid}", idea_uuid)).fetchall()
    if not rows:
        return []
    real = vault.mapping(conn, scope_for(idea_uuid))
    staff = _staff(conn)
    out = []
    for r in rows:
        whole = real[str(r["vault_tag"])][1] if str(r["vault_tag"]) in real else ""
        if quote := whole[r["s"] : r["e"]]:
            out.append(Agreed(str(r["id"]), r["typer"], quote, agreed_values(whole, quote, staff)))
    return out


def _staff(conn: Conn) -> Container[str]:
    """Our colleagues' names. Read once for all the names of an idea: a sheet can hold thousands."""
    from pii.detect import directory

    return directory(conn).employee_names


def agreed_values(whole: str, quote: str, staff: Container[str]) -> tuple[str, ...]:
    """What to look for: the name as it is hidden, the full names in it that the quote has or is a part of, and the quote by
    itself ("Joshi"), as it was looked for in r8. A colleague's name beside the customer's is none."""
    from pii.detect import normalise_name

    names = detect.names_in(whole)
    if quote != whole:
        names = [n for n in names if detect.value_places(n, quote) or detect.value_places(quote, n)]
    return tuple(dict.fromkeys([whole, *(n for n in names if normalise_name(n) not in staff), quote]))


def others_agreed(agreed: Iterable[Agreed], by: str | None, shown: Iterable[str]) -> list[str]:
    """Those values for a text `by` typed: from other people's texts, and none inside a name shown in this one."""
    inside = holding(shown)
    return [v for a in agreed if by is None or a.typer != by for v in a.values if not inside(v)]


def holding(names: Iterable[str]) -> Callable[[str], bool]:
    """Whether one of `names` holds a value as whole words."""
    text = "\n\u2022\n".join(names)  # no value reaches from one name into the next
    may_be = detect.quick_look(text)
    return lambda value: may_be(value) and bool(detect.value_places(text, value))


def _words(value: str) -> list[str]:
    return re.findall(r"\w+", detect.plain(value))


def _places_in(whole: str, part: str) -> list[tuple[int, int]]:
    """`detect.value_places`, with a pattern built only where it can find something: most names are quoted whole."""
    if whole == part:
        return [(0, len(whole))] if whole else []
    return detect.value_places(whole, part) if detect.quick_look(whole)(part) else []


def _note_agreed(
    conn: Conn,
    idea_uuid: str,
    by: str,
    text: str,
    kept: list[dict[str, Any]],
    quoted: list[detect.Found],
    elsewhere: Iterable[str],
) -> None:
    """One `hide.also_found` row for each part of a name the rules hid here that the assistant found too: what it quotes from
    this text now (`quoted`), and what it found in another text of the idea (`elsewhere`), as each text had a detail of its own
    for it before. The place is the one in the stored value, as the text may have other gaps and capitals. What it quotes
    now also goes into the row's `agreed`, for the sweep (`recheck.settle`)."""
    names = [d for d in kept if (d["kind"], d["found_by"]) == ("name", "patterns")]
    elsewhere = list(elsewhere)
    if not names or not (quoted or elsewhere):
        return
    real = vault.mapping(conn, scope_for(idea_uuid))
    wholes = [real[tag][1] if (tag := str(d["vault_tag"])) in real else "" for d in names]
    spans = [(int(d["span_start"]), int(d["span_end"])) for d in names]
    said: list[tuple[int, int, int, bool]] = []  # which name, the part's place in it, quoted here now
    for q in quoted:
        i = bisect_right(spans, q.start, key=lambda span: span[1])
        while i < len(names) and spans[i][0] < q.end:
            s, e = spans[i]
            part = detect.also_quoted(detect.Found(s, e, "name", text[s:e]), q)
            said += [(i, a, b, True) for a, b in _places_in(wholes[i], part or "")[:1]]
            i += 1
    # A sheet can hold thousands: each value is looked for only in the names that have its first word.
    with_word: dict[str, list[int]] = defaultdict(list)
    for i, whole in enumerate(wholes):
        for word in dict.fromkeys(_words(whole)):
            with_word[word].append(i)
    for value in elsewhere:
        for i in with_word.get(next(iter(_words(value)), ""), ()):
            said += [(i, a, b, False) for a, b in _places_in(wholes[i], value)]
    if not said:
        return
    noted = {
        (r["id"], r["s"], r["e"])
        for r in conn.execute(
            "SELECT after->>'hidden_id' AS id, (after->>'start')::int AS s, (after->>'end')::int AS e FROM audit_log "
            "WHERE entity = %s AND action = 'hide.also_found' AND after->>'hidden_id' = ANY(%s)",
            (f"idea:{idea_uuid}", [str(names[i]["id"]) for i, *_ in said]),
        ).fetchall()
    }
    staff = _staff(conn)
    for i, s, e, now in said:
        hid = str(names[i]["id"])
        if (hid, s, e) in noted:
            continue
        noted.add((hid, s, e))
        audit(conn, by, "hide.also_found", idea_uuid, {"hidden_id": hid, "kind": "name", "start": s, "end": e})  # fmt: skip
        if now:
            names[i].setdefault("agreed", []).extend(agreed_values(wholes[i], wholes[i][s:e], staff))


def carried_marks(conn: Conn, idea_uuid: str, details: list[dict[str, Any]]) -> dict[str, str]:
    """Which of these details are there only because of what the person hid in another text: detail id -> "carried",
    "chosen" (carried, and a choice) or "kept" (shown in this text until the folio beside it went; the row stays so that
    the value is not carried back in). A detail its own text has by itself, since or again (`hide.found_here`), is not one
    of them. Before BLD-C265 none of these had a row, so a shown one counts for nothing but the carrying."""
    if not details:
        return {}
    rows = conn.execute(
        "SELECT DISTINCT ON (after->>'hidden_id') after->>'hidden_id' AS id, CASE action "
        "WHEN 'hide.found_here' THEN '' WHEN 'hide.show_kept' THEN 'kept' "
        "ELSE CASE WHEN after->>'chosen' = 'true' THEN 'chosen' ELSE 'carried' END END AS mark "
        "FROM audit_log WHERE entity = %s AND action IN ('hide.carried', 'hide.show_kept', 'hide.found_here') "
        "AND after->>'hidden_id' = ANY(%s) ORDER BY after->>'hidden_id', audit_log.id DESC",
        (f"idea:{idea_uuid}", [str(d["id"]) for d in details]),
    ).fetchall()
    return {str(r["id"]): str(r["mark"]) for r in rows if r["mark"]}


def _hidden_by_a_text(conn: Conn, idea_uuid: str, tags: set[str]) -> set[str]:
    """Those of `tags` that some text of the idea hides by itself, not only because the value was carried there."""
    rows = conn.execute(
        "SELECT id, vault_tag FROM hidden_details WHERE idea_uuid = %s AND state = 'hidden' "
        "AND vault_tag = ANY(%s::text[])",
        (idea_uuid, sorted(tags)),
    ).fetchall()
    marks = carried_marks(conn, idea_uuid, [dict(r) for r in rows])
    return {str(r["vault_tag"]) for r in rows if str(r["id"]) not in marks}


def carried_values(
    conn: Conn,
    idea_uuid: str,
    by: str,
    here: list[dict[str, Any]] | None = None,
    agreed: Iterable[Agreed] = (),
) -> Carried:
    """What `by` hid in their texts on this idea, to hide in the text they save now (BLD-C265): what they chose to hide,
    whatever it is, and the names only the rules found that are a given name and a surname in our tables
    (`detect.in_name_tables`, `detect.names_in`). Not what they show now. `here`: the details this text already has for values carried into
    it, which stay whatever happened to the text they came from. What the desk or the gatekeeper hid is `known_values`.
    `agreed`: a name in their own text that the gatekeeper found too is carried whatever our tables know, with the part it
    quoted, but not against what they show (BLD-C277)."""
    here = here or []
    entity, rows = f"idea:{idea_uuid}", []
    if is_uuid(by):
        params = {"idea": idea_uuid, "entity": entity, "by": by, "actor": f"user:{by}"}
        rows = [dict(r) for r in conn.execute(_CARRIED_SQL, params).fetchall()]
    if not rows and not here:
        return Carried()
    real = {tag: value for tag, (_, value) in vault.mapping(conn, scope_for(idea_uuid)).items()}
    tags = {str(r["vault_tag"]) for r in rows if r["state"] == "shown"}
    showing = Carried(shown={tag: real[tag] for tag in tags if tag in real})
    choices = {str(r["id"]) for r in rows if r["chosen"]}
    stay = {str(d["id"]) for d in here}
    values: dict[str, tuple[str, str]] = {}
    chosen: list[str] = []
    typed: dict[str, list[str]] = defaultdict(list)  # a name of one word, as it stands in each place
    for r in [*here, *(r for r in rows if r["state"] == "hidden" and str(r["id"]) not in stay)]:
        rid, whole = str(r["id"]), real.get(str(r["vault_tag"]))
        if not whole:
            continue
        hidden = (str(r["kind"]), str(r["found_by"]))
        keep = rid in stay or (
            not showing.is_shown(whole) and (rid in choices or detect.in_name_tables(whole))
        )
        names = detect.names_in(whole, showing.shown.values()) if hidden == ("name", "patterns") else []
        for value in [whole, *names] if keep else names:
            if rid in choices:
                chosen.append(value)
            if hidden[0] == "name" and len(value.split()) == 1:
                typed[value].append(_words_at(conn, idea_uuid, r))
            values.setdefault(value, hidden)
    values = {_form(v, typed.get(v)): hidden for v, hidden in values.items()}
    inside = holding(showing.shown.values())
    for value in [v for a in agreed if a.typer == by for v in a.values]:
        if not inside(value):
            # As what the gatekeeper finds is: one word in any case.
            values.setdefault(value if len(value.split()) > 1 else value.lower(), ("name", "patterns"))
    return Carried(values, tuple(chosen), showing.shown)


def _words_at(conn: Conn, idea_uuid: str, d: dict[str, Any]) -> str:
    """What the person typed where this detail stands; "" when there are no words of theirs to read (a file, a title)."""
    if d["span_start"] is None or d["span_end"] is None:
        return ""
    words = own_words(conn, str(d["source"]), str(d["source_id"]), idea_uuid=idea_uuid)
    return (words or "")[int(d["span_start"]) : int(d["span_end"])]


def _form(value: str, typed: list[str] | None) -> str:
    """A name of one word in the form it was hidden in, which decides where it is found (`detect.carried_finds`). The vault
    has one entry for "Asha" and "asha", in the form typed first. One place in lower case, or with no words to read, is
    enough to find it in any case."""
    if typed is None:
        return value
    return typed[0] if all(t[:1].isupper() for t in typed) else value.lower()


# ---- layout: the masked copy from the owner's words and the details -----------------------------------------


@dataclass(frozen=True)
class Seg:
    m_start: int
    m_end: int
    o_start: int
    o_end: int
    detail: dict[str, Any] | None


def layout(owner: str, details: list[dict[str, Any]]) -> tuple[str, list[Seg]]:
    """The masked copy: the owner's words with every hidden span replaced by its mask; shown ones stay as typed."""
    parts: list[str] = []
    segs: list[Seg] = []
    pos = mpos = 0
    for d in sorted(
        (d for d in details if d.get("span_start") is not None and d.get("span_end") is not None),
        key=lambda d: int(d["span_start"]),
    ):
        s, e = int(d["span_start"]), int(d["span_end"])
        if d["state"] == "hidden" and s < pos < e:
            s = pos  # it starts inside the one before it: what is left of it is hidden too (BLD-F121)
        if s < pos or e > len(owner) or e <= s:
            continue  # a stale or overlapping span never breaks the copy
        plain = owner[pos:s]
        segs.append(Seg(mpos, mpos + len(plain), pos, s, None))
        parts.append(plain)
        mpos += len(plain)
        rep = str(d["masked"]) if d["state"] == "hidden" else owner[s:e]
        segs.append(Seg(mpos, mpos + len(rep), s, e, d))
        parts.append(rep)
        mpos += len(rep)
        pos = e
    tail = owner[pos:]
    segs.append(Seg(mpos, mpos + len(tail), pos, len(owner), None))
    parts.append(tail)
    return "".join(parts), segs


def spans_of(details: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"start": int(d["span_start"]), "end": int(d["span_end"]), "kind": d["kind"], "hid": str(d["id"])}
        for d in details
        if d.get("span_start") is not None
    ]


def summary(masked: str, details: list[dict[str, Any]], *, gatekeeper_checked: bool = False) -> Hidden:
    hidden = [d for d in details if d["state"] == "hidden"]
    counts = dict(Counter(str(d["kind"]) for d in hidden))
    return Hidden(
        masked=masked,
        spans=spans_of(details),
        details=[detail_view(d) for d in details],
        counts=counts,
        receipt=detect.receipt([str(d["masked"]) for d in hidden]),
        kinds_line=detect.kinds_line(str(d["kind"]) for d in hidden),
        gatekeeper_checked=gatekeeper_checked,
    )


# ---- hiding a text ---------------------------------------------------------------------------------------


def sealed_key(idea_uuid: str, source_id: str) -> str:
    """`idea_words_sealed.source_id` for one text. `UNIQUE (source, source_id)` spans every idea, so an id that is
    not a row id ("2" for an edit's version) is kept under the idea's uuid ("<uuid>:2"). Row ids, and ids that
    already start with the idea's uuid (lane C's drafts and edits), are kept as they are, so callers that remove
    their own rows by id still find them (BLD-C066)."""
    sid = str(source_id)
    if is_uuid(sid) or sid.startswith(f"{uuid.UUID(idea_uuid)}:"):
        return sid
    return f"{uuid.UUID(idea_uuid)}:{sid}"


def caller_id(idea_uuid: str, source: str, key: str) -> str:
    """The caller's source id for a sealed row's key: the inverse of `sealed_key` for every caller today
    (BLD-C231). Message, answer and conversation ids and a team-up request's id are uuids, kept as they are; lane C's
    edits already start with the idea's uuid; a team-up decline reason ("<request id>:decline") or a draft's ask
    ("<merge request id>:ask") was kept under the idea's uuid, which is dropped here."""
    prefix = f"{uuid.UUID(idea_uuid)}:"
    if source == "teamup" and key.startswith(prefix) and not is_uuid(key):
        return key[len(prefix) :]
    return key


def _seal_words(
    conn: Conn,
    idea_uuid: str,
    source: str,
    source_id: str,
    owner_user: str,
    text: str,
    *,
    checked: bool = False,
) -> None:
    """Seal the person's own words. A row under the same key for another idea or person is never overwritten.
    `checked`: the gatekeeper's check of these words is complete; when not, `gatekeeper_done_at` stays NULL and the
    re-check sweep asks once the assistant is back (BLD-C231). New words replace the mark too."""
    key = sealed_key(idea_uuid, source_id)
    row = conn.execute(
        "INSERT INTO idea_words_sealed (idea_uuid, source, source_id, owner_user_id, text_encrypted, gatekeeper_done_at) "
        "VALUES (%s, %s, %s, %s, %s, CASE WHEN %s THEN now() END) ON CONFLICT (source, source_id) DO UPDATE SET "
        "text_encrypted = EXCLUDED.text_encrypted, gatekeeper_done_at = EXCLUDED.gatekeeper_done_at "
        "WHERE idea_words_sealed.idea_uuid = EXCLUDED.idea_uuid AND idea_words_sealed.owner_user_id = EXCLUDED.owner_user_id "
        "RETURNING id",
        (idea_uuid, source, key, owner_user,
         seal_text("idea_words_sealed", "text_encrypted", f"{source}:{key}", text, vault=True), checked),
    ).fetchone()  # fmt: skip
    if row is None:
        raise HideError(409, "conflict")


def own_words(conn: Conn, source: str, source_id: str, *, idea_uuid: str) -> str | None:
    """The person's own words for one text of this idea (worker only; the API hands them to their owner alone)."""
    key = sealed_key(idea_uuid, source_id)
    row = conn.execute(
        "SELECT text_encrypted FROM idea_words_sealed WHERE idea_uuid = %s AND source = %s AND source_id = %s",
        (idea_uuid, source, key),
    ).fetchone()
    if row is None:
        return None
    return open_text(
        "idea_words_sealed", "text_encrypted", f"{source}:{key}", row["text_encrypted"], vault=True
    )


def has_words(conn: Conn, source: str, source_id: str, *, idea_uuid: str) -> bool:
    """Whether the person's own words are kept for this text, though they may not open: `own_words` is None for both a
    text that is gone and one that will not open (BLD-F121)."""
    row = conn.execute(
        "SELECT 1 FROM idea_words_sealed WHERE idea_uuid = %s AND source = %s AND source_id = %s",
        (idea_uuid, source, sealed_key(idea_uuid, source_id)),
    ).fetchone()
    return row is not None


def forget(conn: Conn, idea_uuid: str, *, source: str, source_id: str) -> int:
    """Drop what hide kept for one text that is removed (lane F's L-CONVO/10: a conversation message removed within
    five minutes; lane C's own removals): its `hidden_details` rows, the person's sealed words, and each vault value
    of those rows that no other `hidden_details` row of the idea still holds. A value also hidden in another text of
    the idea stays. Returns how many `hidden_details` rows were removed (0 when nothing was kept).

    Takes the idea's advisory lock first (`lock`), so call it before any row lock of your own and in the same
    transaction as the removal of the text: the lock is held until that transaction ends. Logged and audited with
    IDs and counts only."""
    if source not in (*DETAIL_SOURCES, *SWEPT_SOURCES):
        raise ValueError("unknown hide source")
    if not is_uuid(idea_uuid):
        return 0
    sid = str(source_id)
    with conn.transaction():
        lock(conn, idea_uuid)
        tags = [
            str(r["vault_tag"])
            for r in conn.execute(
                "SELECT DISTINCT vault_tag FROM hidden_details WHERE idea_uuid = %s AND source = %s "
                "AND source_id = %s AND vault_tag IS NOT NULL",
                (idea_uuid, source, sid),
            ).fetchall()
        ]
        removed = conn.execute(
            "DELETE FROM hidden_details WHERE idea_uuid = %s AND source = %s AND source_id = %s",
            (idea_uuid, source, sid),
        ).rowcount
        sealed = 0
        if source in SEALED_SOURCES:
            sealed = conn.execute(
                "DELETE FROM idea_words_sealed WHERE idea_uuid = %s AND source = %s AND source_id = %s",
                (idea_uuid, source, sealed_key(idea_uuid, sid)),
            ).rowcount
        values = 0
        if tags:
            values = conn.execute(
                "DELETE FROM pseudonym_vault v WHERE v.scope_id = %s AND v.tag = ANY(%s::text[]) AND NOT EXISTS "
                "(SELECT 1 FROM hidden_details d WHERE d.idea_uuid = %s AND d.vault_tag = v.tag)",
                (scope_for(idea_uuid), tags, idea_uuid),
            ).rowcount
        if removed or sealed or values:
            audit(
                conn,
                "system",
                "hide.forgotten",
                idea_uuid,
                {"source": source, "source_id": sid, "hidden": removed, "sealed": sealed, "vault": values},
            )
    log.info(
        "hide.forgotten",
        idea_id=idea_uuid,
        source_code=source,
        hidden_count=removed,
        sealed_count=sealed,
        vault_count=values,
    )
    return removed


def gate(conn: Conn, idea_uuid: str, text: str, *, source: str) -> detect.Gate:
    """The gatekeeper's finds for `text`, asked with no hide lock and no row lock held (BLD-C234, L-HIDE.detect).

    A caller that must take hide's lock first (BLD-C228: the lock before any row lock) asks here BEFORE it opens the
    transaction that takes the lock, then passes the result as `gate=` to `hide_text`, `hide_message` or
    `hide_into`. The model call (seconds on the real route) then runs with nothing held, and the lock covers only the
    writes. Hide uses the finds only if the text is unchanged (`Gate.text_hash`); otherwise it asks again, as it does
    today. Values the desk hides in between are still applied, because hide reads them under the lock (BLD-C067).
    Nothing is stored. Call it with no transaction open: inside one, it still works but holds what that transaction
    holds. With `ai.all` off the gate is empty and no model is called, as in `hide_into`. Check that the caller may
    write on the idea before asking."""
    if source not in DETAIL_SOURCES:
        raise ValueError("unknown hide source")
    idea_row(conn, idea_uuid)
    with conn.transaction():  # the gateway's own writes, as in `_hide`
        found = detect.gatekeeper_finds(conn, text, scope_for(idea_uuid))
    return dataclasses.replace(found, text_hash=detect.text_hash(text))


def hide_into(
    conn: Conn,
    idea_uuid: str,
    text: str,
    *,
    by: str,
    source: str,
    source_id: str,
    gatekeeper: bool = True,
    seal: bool = True,
    gate: detect.Gate | None = None,
) -> Hidden:
    """Detect, store each value sealed, keep earlier "Show it" choices for the same values, and return the result.
    Re-running on an edited text keeps each detail's id where its value is still there. `gate`: the gatekeeper's
    finds the caller already has (a file's text, asked piece by piece, `hide/files.py`; or `gate()` before the lock,
    BLD-C234); then no model is called here, unless the gate belongs to another text.

    Call it inside the same transaction as the write that stores the masked copy (see `hide/__init__.py`): the
    idea's lock is held until that transaction ends, so a desk hide cannot land in between. Its own work runs in
    savepoints, so a failure here leaves the caller's transaction usable."""
    return _hide(
        conn, idea_uuid, text, by=by, source=source, source_id=source_id, gatekeeper=gatekeeper, seal=seal,
        gate=gate,
    )[0]  # fmt: skip


def _prior(rows: list[dict[str, Any]], marks: dict[str, str], f: detect.Found) -> dict[str, Any] | None:
    """The row this find had, taken out of `rows` (its value's, in text order). A find of the text's own never takes a
    shown one that is only there against the carrying: the name is hidden again, as it was when that row did not exist."""
    own = [d for d in rows if str(d["id"]) not in marks]
    other = [d for d in rows if str(d["id"]) in marks]
    order = other + own if f.carried else own + [d for d in other if d["state"] == "hidden"]
    if not order:
        return None
    rows.remove(order[0])
    return order[0]


def _in_a_shown_name(rows: list[dict[str, Any]], f: detect.Found) -> bool:
    """The rules' find is a piece of a longer name they had found, which the person shows here: "Ramesh" of "Ramesh Verma",
    when someone else hid "Verma, Pune" (BLD-C270). Others read the name as it is shown, so the stored-words pass adds no
    hidden piece of it. A name inside a longer find of the assistant's is hidden in the other copies (BLD-C263)."""
    return (f.kind, f.found_by, f.carried) == ("name", "patterns", False) and any(
        (d["state"], d["kind"], d["found_by"]) == ("shown", "name", "patterns")
        and d["span_start"] is not None
        and (int(d["span_start"]), int(d["span_end"])) != (f.start, f.end)
        and int(d["span_start"]) <= f.start
        and f.end <= int(d["span_end"])
        for d in rows
    )


def _old_names(
    conn: Conn, idea_uuid: str, text: str, *, source: str, source_id: str, before: list[dict[str, Any]]
) -> list[str]:
    """At a save that replaces a text: the names in its old words as r8 read them (`detect.first_names`) that meet a detail
    still hidden there and no part the person shows, to look for in the new words, for this save alone (BLD-C279). The
    customers typed in a row are one longer value now, and "Nitin" of "Nitin smita Syiemlieh Salma", said alone in the new
    words, was not looked for. Nothing new is stored, and the old words are read only when a name was hidden in them."""
    spans = [
        (int(d["span_start"]), int(d["span_end"]), d["state"]) for d in before if d["span_start"] is not None
    ]
    if not any(
        d["kind"] == "name" and d["state"] == "hidden" and d["span_start"] is not None for d in before
    ):
        return []
    old = own_words(conn, source, source_id, idea_uuid=idea_uuid)
    if not old or old == text:
        return []

    def meets(s: int, e: int, state: str) -> bool:
        return any(e > a and s < b for a, b, st in spans if st == state)

    return list(
        dict.fromkeys(
            old[s:e]
            for s, e in detect.first_names(conn, old)
            if meets(s, e, "hidden") and not meets(s, e, "shown")
        )
    )


@dataclass(frozen=True)
class _Shown:
    """A part the person shows in a text, where it stands in the words saved now (`_shown_places`)."""

    start: int
    end: int
    value: str  # as it was hidden (the vault's)
    find: detect.Found  # the part, found whole as it is written here


def _shown_places(text: str, before: list[dict[str, Any]], shown: dict[str, str]) -> list[_Shown]:
    """Where each part the person shows in this text stands in `text` now: the place nearest the one it had. `shown`: vault
    tag -> value of what they show (`Carried.shown`)."""
    out: list[_Shown] = []
    for d in before:
        value = shown.get(str(d["vault_tag"]), "")
        if d["state"] != "shown" or d["span_start"] is None or not value:
            continue
        places = detect.value_places(text, value)
        if places:
            s, e = min(places, key=lambda place: abs(place[0] - int(d["span_start"])))
            out.append(_Shown(s, e, value, detect.Found(s, e, str(d["kind"]), text[s:e], str(d["found_by"]))))
    return out


def _of_shown_parts(text: str, f: detect.Found, shown: list[_Shown]) -> bool:
    """A name whose every word stands in parts the person shows here, two or more of them: "Sunita Joshi", found whole
    now, where "Sunita" and "Joshi" were found apart and the person showed each (BLD-C271, the limit (c) of BLD-C270).
    The person reads it as they show it, and so does everyone else: the stored-words pass and a save with the assistant
    off no longer hide it, or a piece of it, again. A part found whole is its own row (`_prior`), and a piece of one shown name
    is `_in_a_shown_name`. The desk's value never shows (BLD-C267), and one carried from the person's other texts keeps
    today's way (BLD-C265)."""
    if f.kind != "name" or f.found_by == "reviewer" or f.carried:
        return False
    parts = [p for p in shown if p.start < f.end and f.start < p.end]
    words = [(f.start + m.start(), f.start + m.end()) for m in re.finditer(r"\S+", text[f.start : f.end])]
    return len(parts) > 1 and all(any(p.start <= s and e <= p.end for p in parts) for s, e in words)


def _beside_shown(found: list[detect.Found], shown: list[_Shown]) -> list[detect.Found]:
    """Where a value the desk hid meets a part the person shows here, the shown part stays and the rest of the value is
    hidden beside it (lane E, 5 Dec; BLD-C279). The desk's find stays whole, with its own row and value, and the copy
    masks what is left of it after the shown part (`layout`, BLD-F121): no word of it becomes a value of its own, and it
    stays the desk's, so "Show it" is refused on it. A desk's value that starts before the part is masked over it. Another
    find that runs into such a part keeps its words outside it, and the part is found whole, so it keeps its row and stays
    shown. The desk's value itself never shows (lane E, 6 Dec): a part that holds the whole of one, or that the desk hid
    itself, is hidden with it, as before (`desk._sweep_places`)."""

    def meets(f: detect.Found, p: _Shown) -> bool:
        return f.start < p.end and p.start < f.end

    def desk_values(p: _Shown) -> list[detect.Found]:
        return [f for f in found if f.found_by == "reviewer" and meets(f, p)]

    held = [
        p
        for p in shown
        if (values := desk_values(p))
        and all(f.start < p.start or f.end > p.end for f in values)
        and not any(detect.same_value(p.value, f.value) for f in values)
    ]
    if not held:
        return found
    out: list[detect.Found] = [p.find for p in held]
    for f in found:
        over = [p for p in held if meets(f, p)]
        if not over or f.found_by == "reviewer":
            out.append(f)
            continue
        out += [
            dataclasses.replace(f, start=f.start + m.start(), end=f.start + m.end(), value=m.group())
            for m in re.finditer(r"\S+", f.value)
            if all(f.start + m.end() <= p.start or f.start + m.start() >= p.end for p in over)
        ]
    return sorted(out, key=lambda f: f.start)


def _hide(
    conn: Conn,
    idea_uuid: str,
    text: str,
    *,
    by: str,
    source: str,
    source_id: str,
    gatekeeper: bool = True,
    seal: bool = True,
    recheck: bool = False,
    gate: detect.Gate | None = None,
    add_only: bool = False,
    read: ModuleType = detect,
) -> tuple[Hidden, list[dict[str, Any]]]:
    """`hide_into`, also returning the stored rows. `recheck`: a queued re-check, which raises
    `GatekeeperUnavailable` instead of going on without the gatekeeper. `add_only`: no detail is removed; one not
    found again stays as it was, shown or hidden, and is returned with the rest (the names backfill, BLD-C252: with
    the gatekeeper left out, a detail it found and the person chose to show is not found again). `read`: the module
    that reads the text with its `find` and `value_places`, `hide.links` for a link's address (BLD-F121)."""
    if source not in DETAIL_SOURCES:
        raise ValueError("unknown hide source")
    idea_row(conn, idea_uuid)
    scope = scope_for(idea_uuid)
    if gate is not None and detect.usable(gate, text) is None:
        log.info("hide.gate_stale", idea_id=idea_uuid, source_code=source)  # asked again below (BLD-C234)
        gate = None
    if gate is None:
        gate = detect.Gate([])
        if gatekeeper:
            with conn.transaction():  # the model call comes before the idea's lock (BLD-C067)
                gate = detect.gatekeeper_finds(conn, text, scope)
    if recheck and gate.skipped:
        raise GatekeeperUnavailable(gate.skipped)
    with conn.transaction():
        lock(conn, idea_uuid)
        before = details_for(conn, idea_uuid, source, source_id)
        marks = carried_marks(conn, idea_uuid, before)
        found_here = {str(d["vault_tag"]) for d in before if d["vault_tag"] and str(d["id"]) not in marks}
        hidden_here = {str(d["vault_tag"]) for d in before if d["vault_tag"] and d["state"] == "hidden"}
        agreed = agreed_names(conn, idea_uuid)
        carried = carried_values(
            conn, idea_uuid, by, [d for d in before if str(d["id"]) in marks and d["state"] == "hidden"], agreed
        )  # fmt: skip
        shown_here = [carried.shown.get(str(d["vault_tag"]), "") for d in before if d["state"] == "shown"]
        known = known_values(
            conn,
            idea_uuid,
            _hidden_by_a_text(conn, idea_uuid, found_here),
            others_agreed(agreed, by, shown_here),
        )
        if read is detect:
            for value in _old_names(conn, idea_uuid, text, source=source, source_id=source_id, before=before):
                known.setdefault(value, ("name", "patterns"))
        found = read.find(
            conn,
            text,
            scope=scope,
            known=known,
            gatekeeper=False,
            gate=gate.finds,
            carried=carried.values,
            everywhere=chosen_values(conn, idea_uuid, agreed),
        )
        shown_now: list[_Shown] = []
        if read is detect:  # a part shown only against the carrying (`carried_marks`) is left as it was
            unmarked = [d for d in before if str(d["id"]) not in marks]
            shown_now = _shown_places(text, unmarked, carried.shown)
            found = _beside_shown(found, shown_now)
        by_tag: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for d in before:
            by_tag[str(d["vault_tag"])].append(d)
        kept: list[dict[str, Any]] = []
        for f in sorted(found, key=lambda f: f.carried):  # what the text has by itself first, as before
            if add_only and _in_a_shown_name(before, f):
                continue
            if _of_shown_parts(text, f, shown_now):
                continue
            tag = vault.assign(conn, scope, VAULT_TYPE[f.kind], f.value)
            masked_form = detect.mask(f.kind, f.value)
            prior = _prior(by_tag[tag], marks, f)
            if prior is None and f.carried and tag not in hidden_here and carried.is_shown(f.value):
                continue  # a name beside a carried one: the person shows it
            # Found in the text itself now, a carried detail is a find like any other from here on.
            mark = marks.get(str(prior["id"])) if prior is not None else None
            now_found = mark is not None and not f.carried
            new_find = not f.carried and tag not in found_here
            if prior is not None:
                row = conn.execute(
                    "UPDATE hidden_details SET span_start = %s, span_end = %s, kind = %s, masked = %s, "
                    "found_by = CASE WHEN %s THEN %s ELSE found_by END WHERE id = %s RETURNING *",
                    (f.start, f.end, f.kind, masked_form, now_found and new_find, f.found_by, prior["id"]),
                ).fetchone()
            else:
                row = conn.execute(
                    "INSERT INTO hidden_details (idea_uuid, source, source_id, span_start, span_end, kind, masked, "
                    "vault_tag, found_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
                    (idea_uuid, source, source_id, f.start, f.end, f.kind, masked_form, tag,
                     "reviewer" if f.found_by == "reviewer" else f.found_by),
                ).fetchone()  # fmt: skip
            assert row is not None
            kept.append({**row, "carried": f.carried, "new_find": new_find})
            about = {"hidden_id": str(row["id"]), "kind": f.kind}
            chosen = f.carried and carried.is_chosen(f.value)
            if now_found:
                audit(conn, by, "hide.found_here", idea_uuid, about)
            elif f.carried and (prior is None or (chosen and mark == "carried")):
                audit(conn, by, "hide.carried", idea_uuid, {**about, "chosen": chosen})
            elif f.carried and mark is None and row["state"] == "shown" and not add_only:
                audit(conn, by, "hide.show_kept", idea_uuid, about)
        for d in [d for rows in by_tag.values() for d in rows if d["state"] == "shown"]:
            # What they show here keeps its row while it is still in the text, with no folio beside it to find it by: the
            # next save would otherwise carry it back in from another text. It stops nothing else (`carried_marks`).
            if add_only and str(d["id"]) not in marks:
                continue
            free = [
                (s, e)
                for s, e in read.value_places(text, carried.shown.get(str(d["vault_tag"]), ""))
                if all(e <= k["span_start"] or s >= k["span_end"] for k in kept)
            ]
            if free and d["span_start"] is not None:
                s, e = min(free, key=lambda place: abs(place[0] - int(d["span_start"])))
                row = conn.execute(
                    "UPDATE hidden_details SET span_start = %s, span_end = %s WHERE id = %s RETURNING *",
                    (s, e, d["id"]),
                ).fetchone()
                assert row is not None
                kept.append(dict(row))
                by_tag[str(d["vault_tag"])].remove(d)
                if str(d["id"]) not in marks:
                    about = {"hidden_id": str(d["id"]), "kind": d["kind"]}
                    audit(conn, by, "hide.show_kept", idea_uuid, about)
        kept.sort(key=lambda d: int(d["span_start"]))
        looked_for = {v for a in agreed for v in a.values}
        said = [v for v, hidden in known.items() if hidden == ("name", "gatekeeper") and v not in looked_for]
        _note_agreed(
            conn,
            idea_uuid,
            by,
            text,
            kept,
            [f for f in gate.finds if f.kind == "name"],
            dict.fromkeys([a.quote for a in agreed] + said),
        )
        left = [d for rows in by_tag.values() for d in rows]
        if add_only:  # a shown place with a mark goes when its text hides the value by itself
            stays = [d for d in left if d["state"] == "hidden" or str(d["id"]) not in marks]
            kept.extend(dict(d) for d in stays)
            left = [d for d in left if d not in stays]
        gone = [str(d["id"]) for d in left]
        if gone:
            conn.execute("DELETE FROM hidden_details WHERE id = ANY(%s::uuid[])", (gone,))
        masked, _ = layout(text, kept)
        sealed = seal and source in SEALED_SOURCES and is_uuid(by)
        if sealed:
            _seal_words(conn, idea_uuid, source, source_id, by, text, checked=gate.checked)
        if kept or gone:
            audit(
                conn,
                by,
                "hide.detected",
                idea_uuid,
                {
                    "source": source,
                    "source_id": source_id,
                    "kinds": dict(Counter(str(d["kind"]) for d in kept)),
                    "found_by": dict(Counter(str(d["found_by"]) for d in kept)),
                    "removed": len(gone),
                },
            )
        if gate.skipped:
            _gatekeeper_skipped(conn, idea_uuid, by, source, source_id, gate, recheck=sealed)
    log.info("hide.text_hidden", idea_id=idea_uuid, source_code=source, hidden_count=len(kept))
    return summary(masked, kept, gatekeeper_checked=gate.checked), kept


def read_again(
    conn: Conn, idea_uuid: str, text: str, *, by: str, source: str, source_id: str
) -> list[dict[str, Any]]:
    """`text` read as its next save will read it, by the person who typed it, and its details stored so; returns them
    (BLD-C279). The assistant is not asked (what it found is hidden on the idea, and is known), and the words are not sealed
    again: they have not changed. For the desk's "Hide this" where a place of its value meets a detail already there
    (`desk._sweep_places`). Under hide's lock on the idea, taken first."""
    return _hide(
        conn, idea_uuid, text, by=by, source=source, source_id=source_id, gatekeeper=False, seal=False
    )[1]


RECHECK_JOB = "hide.recheck"


def _gatekeeper_skipped(
    conn: Conn, idea_uuid: str, by: str, source: str, source_id: str, gate: detect.Gate, *, recheck: bool
) -> None:
    """The gatekeeper could not run on this text: it went on with the patterns and names. Audited with IDs and the
    gateway's code only, and, when the person's words are sealed and the gatekeeper was not switched off on
    purpose, a re-check is queued that runs it again once the gateway is back (`hide/recheck.py`, BLD-C067)."""
    queued = None
    if recheck and not gate.switched_off:
        from jobs.runner import enqueue

        queued = enqueue(
            conn,
            RECHECK_JOB,
            {"idea_uuid": idea_uuid, "source": source, "source_id": source_id, "by": by},
            dedupe_key=f"{RECHECK_JOB}:{idea_uuid}:{source}:{sealed_key(idea_uuid, source_id)}",
        )
    audit(
        conn,
        by,
        "hide.gatekeeper_skipped",
        idea_uuid,
        {"source": source, "source_id": source_id, "code": gate.skipped, "recheck_job": queued},
    )


@dataclass(frozen=True)
class CopyReader:
    """Finds what to hide in the texts with no words of a person's behind them (`copy_reader`). Never leaves the worker."""

    conn: Conn | None
    known: dict[str, tuple[str, str]]
    carried: Carried
    shows: dict[str, bool]  # value the message shows -> only against the carrying
    read: ModuleType = detect  # `hide.links` for the name of a file or a link
    names: bool = True  # whether a name is looked for beside a detail
    everywhere: tuple[str, ...] = ()  # `chosen_values`

    def __call__(self, text: str) -> list[detect.Found]:
        """What to hide in `text`, which may be masked already; a mask in it stays as it is."""
        found = self.read.find(
            self.conn,
            text,
            known=self.known,
            gatekeeper=False,
            names=self.names,
            carried=self.carried.values,
            masked=True,
            everywhere=self.everywhere,
        )
        return [f for f in found if not self._open(f)]

    def _open(self, f: detect.Found) -> bool:
        return (
            f.kind == "name"
            and f.found_by == "patterns"
            and any(
                detect.same_value(v, f.value) and (f.carried or not only) for v, only in self.shows.items()
            )
        )


def copy_reader(
    conn: Conn | None, *, idea_uuid: str | None = None, by: str | None = None, message: str | None = None
) -> CopyReader:
    """Reads texts with no words of a person's behind them, with nothing stored and no model call: patterns, the idea's
    already-hidden values, names, and with `by` (who typed it) what they hid in their other texts on the idea.

    `message`: the text is the English copy of this message, which `_hide` has read already. The copy then hides what the
    message hides. With no row there is no "Show it" here, so a name only the rules find stays readable while this message
    shows it; what the person shows on another message does not open it. One the message shows only against the carrying
    (`carried_marks`) is hidden beside a folio here, as it would be there."""
    if conn is None or not idea_uuid or not is_uuid(idea_uuid):
        return CopyReader(conn, {}, Carried(), {})
    own = details_for(conn, idea_uuid, "message", message) if message else []
    marks = carried_marks(conn, idea_uuid, own)
    hides = [d for d in own if d["state"] == "hidden"]
    agreed = agreed_names(conn, idea_uuid)
    carried = carried_values(conn, idea_uuid, by or "", hides, agreed)
    shows: dict[str, bool] = {}
    for tag, value in carried.shown.items():
        places = [d for d in own if d["vault_tag"] == tag]
        if places and all(d["state"] == "shown" for d in places):
            shows[value] = all(str(d["id"]) in marks for d in places)
    known = known_values(conn, idea_uuid, agreed=others_agreed(agreed, by, shows))
    return CopyReader(conn, known, carried, shows, everywhere=chosen_values(conn, idea_uuid, agreed))


def preview(
    conn: Conn | None,
    text: str,
    *,
    idea_uuid: str | None = None,
    by: str | None = None,
    message: str | None = None,
) -> Hidden:
    """Spans and the masked copy of a text with no row of its own, with nothing stored and no model call: what
    `copy_reader` finds in it."""
    found = copy_reader(conn, idea_uuid=idea_uuid, by=by, message=message)(text)
    rows = [
        {"id": f"preview-{i}", "span_start": f.start, "span_end": f.end, "kind": f.kind,
         "masked": detect.mask(f.kind, f.value), "state": "hidden"}
        for i, f in enumerate(found)
    ]  # fmt: skip
    masked, _ = layout(text, rows)
    return summary(masked, rows)


def english_again(conn: Conn, idea_uuid: str, message: str, by: str) -> int:
    """The stored English copy of a message, after the message itself was read again (BLD-C265). Only its masked copy is
    kept, so it is read as it stands. Returns 1 when it changed. Inside hide's lock."""
    row = conn.execute("SELECT text_en_encrypted FROM idea_messages WHERE id = %s", (message,)).fetchone()
    now = open_text("idea_messages", "text_en_encrypted", message, row["text_en_encrypted"]) if row else None
    if not now:
        return 0
    masked = preview(conn, now, idea_uuid=idea_uuid, by=by, message=message).masked
    if masked == now:
        return 0
    conn.execute(
        "UPDATE idea_messages SET text_en_encrypted = %s WHERE id = %s",
        (seal_text("idea_messages", "text_en_encrypted", message, masked), message),
    )
    return 1
