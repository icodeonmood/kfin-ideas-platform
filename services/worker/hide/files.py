"""L-HIDE.files: customers' details in the text of a file (lane C, BLD-C105 to BLD-C107).

The file's text layer (OCR for images and scanned pages, cells for spreadsheets) goes through the same detection
and the same store as every other text (`hide.core.hide_into`): each value sealed in the vault under the idea's
scope, a `hidden_details` row per detail with `source = 'file'` and the attachment id, never the value anywhere
else. A file has no "your words" copy: `file` is not a sealed source.

The gatekeeper reads every file, however long (non-negotiable 4, DEC-103): `gate_for` asks it about the text one
piece at a time (about 8,000 characters, overlapping so a name cut by a boundary is whole in the next piece), each
piece through the gateway (`run_agent`, which tags the patterns' finds before sending), and every value it names is
then hidden wherever it appears in the file. The first piece starts with the file's name as it is stored, so a name only the
gatekeeper finds is masked there too (`asked_of`, BLD-F122). When it cannot run, the file waits (`GatekeeperWaits`): the check job
tries again, and the file is never `checked` on the patterns alone. That holds whoever switched `ai.all` or
`agent.gatekeeper` off, a person or a process: a file never skips the gatekeeper, so it is never opened by the crew
without it (BLD-C107, lane E's check of non-negotiable 4, 18 Nov).

What comes back is kinds and page numbers only, for the file row's lines (`reference/copy/Edit.md`,
`reference/copy/DeskIdea.md`):
- `found_line`: "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it."
  (C-FILE.row, the personal-data state, its second sentence as the product lead approved it on 20 Nov 2026 for
  DEC-107: BLD-C199), shown to the person who added the file;
- `hidden_note`: "A phone number on page 2 is hidden." or "Folio hidden" (L-HIDE.files/4), only once a black-out
  has hidden the regions in the stored copy ("Hide it for me", not built: DEC-107). A file with a detail found and
  nothing blacked out has no hidden note.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache

from core.db import Conn
from hide import detect, links
from hide.core import _hide, hide_into, scope_for

CHUNK_CHARS = 8_000  # about 2,000 tokens: what the gatekeeper reads at once
CHUNK_OVERLAP = 200  # a name or a number cut by a piece's end is whole at the start of the next
GATEKEEPER_SWITCHES = ("ai.all", "agent.gatekeeper")
_SEP = "\n\n"
_PAGE = re.compile(r"^page (\d+)\b")
NAME_SUFFIX = ":name"  # the file name's details are stored under `<attachment id>:name`


@dataclass(frozen=True)
class FileFinds:
    """What the check hid in one file: each detail's kind and page (None when the place is not a page)."""

    found: list[tuple[str, int | None]] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.found)

    @property
    def kinds(self) -> list[str]:
        return list(dict.fromkeys(k for k, _ in self.found))

    @property
    def page(self) -> int | None:
        """The one page every detail is on, if there is exactly one."""
        pages = {p for _, p in self.found}
        return next(iter(pages)) if len(pages) == 1 else None

    def codes(self) -> list[dict[str, object]]:
        """For `attachments.checks`: kinds and pages only, never a value or the text around it."""
        return [{"kind": k, "page": p} for k, p in self.found]

    @classmethod
    def from_codes(cls, codes: object) -> FileFinds:
        out: list[tuple[str, int | None]] = []
        for c in codes if isinstance(codes, list) else []:
            if isinstance(c, dict) and c.get("kind") in detect.KINDS:
                page = c.get("page")
                out.append((str(c["kind"]), int(page) if isinstance(page, int) else None))
        return cls(out)


def page_of(location: str) -> int | None:
    """ "page 2", "page 2 comment", "page 2 (scanned)" -> 2; anything else (a slide, a cell, a ZIP member) -> None."""
    m = _PAGE.match(location)
    return int(m.group(1)) if m else None


def _join(pieces: list[tuple[str, str]]) -> tuple[str, list[int], list[str]]:
    starts: list[int] = []
    where: list[str] = []
    parts: list[str] = []
    pos = 0
    for location, text in pieces:
        if not (text and text.strip()):
            continue
        starts.append(pos)
        where.append(location)
        parts.append(text)
        pos += len(text) + len(_SEP)
    return _SEP.join(parts), starts, where


def text_of(pieces: list[tuple[str, str]]) -> str:
    """The file's text as hide reads it: its pieces joined, empty ones left out."""
    return _join(pieces)[0]


def finder(pieces: list[tuple[str, str]]) -> Callable[[str], list[int | None]]:
    """For one file's text: where a value is in it, in any case and as whole words, as the page of each place (None when
    the place is not a page). A value asked for twice is looked for once, and one that can't be there costs a plain search: an
    idea with a list of customers has thousands (BLD-B296)."""
    text, starts, where = _join(pieces)
    may_be = detect.quick_look(text)

    @cache
    def pages(value: str) -> list[int | None]:
        if not may_be(value):
            return []
        return [
            page_of(where[bisect.bisect_right(starts, s) - 1]) for s, _ in detect.value_places(text, value)
        ]

    return pages


def asked_of(name: str, pieces: list[tuple[str, str]]) -> str:
    """What the gatekeeper reads of a file: the words of its stored name, then its text. Nothing when there is no text: the rules alone
    read the name of such a file (lane E, 4 Dec), so a picture with no words in it costs no call."""
    text = text_of(pieces)
    return f"{links.spaced(name)}{_SEP}{text}" if text else ""


def chunks(text: str) -> list[tuple[int, str]]:
    """(offset, piece) for the gatekeeper: pieces of at most `CHUNK_CHARS`, each overlapping the one before by
    `CHUNK_OVERLAP`."""
    if not text.strip():
        return []
    out: list[tuple[int, str]] = []
    start = 0
    while True:
        out.append((start, text[start : start + CHUNK_CHARS]))
        if start + CHUNK_CHARS >= len(text):
            return out
        start += CHUNK_CHARS - CHUNK_OVERLAP


class GatekeeperWaits(Exception):
    """The gatekeeper could not read a file's text (the gateway failed or timed out, `ai.all` or `agent.gatekeeper`
    is switched off by anyone, or the day's budget is spent): the file stays `checking` and the check job tries
    again. Carries the gateway's code (or `switched_off`) only."""


def _switched_off(conn: Conn) -> bool:
    """`ai.all` or `agent.gatekeeper` is off, whoever switched it (a person, the gateway, the eval runner, the
    watcher): for a file that is always a wait, never a choice to skip the gatekeeper (BLD-C107)."""
    from core import killswitch

    return not all(killswitch.is_on(name, conn) for name in GATEKEEPER_SWITCHES)


HEAD = 4  # characters a value is looked up by in `_occurrences`
FEW = 2_000_000  # values times characters below which each value is searched for by itself


def _occurrences(text: str, values: list[str]) -> dict[str, list[tuple[int, int]]]:
    """`detect.occurrences` of each value, read in one pass over the text when there are many (BLD-C278): the assistant
    can name a value on every row of a long sheet, and each was searched for in the whole file, 39 s for 20,000 rows. Each
    place of the text is looked up by its first `HEAD` characters, then by the length of the values that begin so; a value
    is taken there once its place before has ended, as `occurrences` takes it."""
    if len(values) * len(text) < FEW:
        return {v: detect.occurrences(text, v) for v in values}
    out: dict[str, list[tuple[int, int]]] = {v: [] for v in values}
    by_head: dict[str, dict[int, set[str]]] = {}
    for v in values:
        if len(v) < HEAD:
            out[v] = detect.occurrences(text, v)
        else:
            by_head.setdefault(v[:HEAD], {}).setdefault(len(v), set()).add(v)
    free_from: dict[str, int] = {}
    for at in range(len(text) - HEAD + 1):
        for size, alike in by_head.get(text[at : at + HEAD], {}).items():
            v = text[at : at + size]
            if v in alike and at >= free_from.get(v, 0):
                out[v].append((at, at + size))
                free_from[v] = at + size
    return out


def _placed(text: str, named: dict[str, str]) -> detect.Gate:
    """Every value the gatekeeper named, wherever it appears in the whole text (a piece names it once)."""
    found: dict[tuple[int, int, str], detect.Found] = {}
    places = _occurrences(text, list(named))
    for value, kind in named.items():
        for s, e in places[value]:
            found.setdefault((s, e, kind), detect.Found(s, e, kind, value, "gatekeeper"))
    return detect.Gate(sorted(found.values(), key=lambda f: (f.start, f.end)))


def gate_for(conn: Conn, idea_uuid: str, text: str) -> detect.Gate:
    """The gatekeeper's finds in a file's text, asked piece by piece (`chunks`), each value it names placed wherever
    it appears in the whole text. Call it before taking any lock: each piece is a model call.

    Raises `GatekeeperWaits` whenever the gatekeeper cannot read a piece: the gateway failed, or `ai.all` or
    `agent.gatekeeper` is switched off, whoever switched it (a person or a process). A file never skips the
    gatekeeper (non-negotiable 4): it waits in `checking` and the check job tries again."""

    def held() -> None:
        if _switched_off(conn):  # by a person or a process: wait, never skip
            raise GatekeeperWaits("switched_off")

    held()
    scope = scope_for(idea_uuid)
    named: dict[str, str] = {}
    for _offset, piece in chunks(text):
        with conn.transaction():  # its own savepoint, as `hide_into` asks it (BLD-C067)
            gate = detect.gatekeeper_finds(conn, piece, scope)
        for f in gate.finds:
            named.setdefault(f.value, f.kind)
        held()  # switched off while the file was read
        if gate.skipped:
            raise GatekeeperWaits(gate.skipped)
    return _placed(text, named)


def hide_file(
    conn: Conn,
    idea_uuid: str,
    pieces: list[tuple[str, str]],
    *,
    by: str,
    att_id: str,
    gate: detect.Gate | None = None,
) -> FileFinds:
    """Detect and store the details in a file's text, in the caller's transaction. Re-running it on the same file
    (a retry) keeps the same rows. `by` is the users.id of whoever added the file: the one person who may read the
    values. `gate`: `gate_for` on this text, its name in front or not, asked before the caller took its locks (asked here
    when not given; it may raise `GatekeeperWaits`). Returns kinds and pages only."""
    text, starts, where = _join(pieces)
    if gate is None:
        gate = gate_for(conn, idea_uuid, text)
    gate = _placed(text, {f.value: f.kind for f in gate.finds})
    done = hide_into(conn, idea_uuid, text, by=by, source="file", source_id=att_id, seal=False, gate=gate)
    found: list[tuple[str, int | None]] = []
    for span in done.spans:
        i = bisect.bisect_right(starts, int(span["start"])) - 1
        found.append((str(span["kind"]), page_of(where[i]) if i >= 0 else None))
    return FileFinds(found)


def hide_name(conn: Conn, idea_uuid: str, name: str, *, by: str, att_id: str) -> str:
    """A file name or a link is shown on every row that lists the file: its details are hidden like any text
    (patterns, names and the idea's hidden values; no model call, so adding a file never waits on one), read as typed, decoded,
    and with spaces between its words (`hide.links`, BLD-F121, BLD-F123). Returns the masked copy, which is what is stored and
    shown."""
    done, _ = _hide(
        conn,
        idea_uuid,
        name,
        by=by,
        source="file",
        source_id=f"{att_id}{NAME_SUFFIX}",
        gatekeeper=False,
        seal=False,
        read=links,
    )
    return done.masked


def forget(conn: Conn, att_id: str) -> None:
    """A removed file's details go with it (the vault keeps the idea's values for its other texts)."""
    conn.execute(
        "DELETE FROM hidden_details WHERE source = 'file' AND source_id = ANY(%s)",
        ([att_id, f"{att_id}{NAME_SUFFIX}"],),
    )


# ---- the words (reference/copy/Edit.md, DeskIdea.md; hide/config.yaml nouns, articles and labels) ----------------


def _listed(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


# The found line's second sentence (BLD-C199, the product lead's of 20 Nov 2026 for DEC-107), alone when the check kept
# no kinds: S-06's fallback for the person who added the file (BLD-B289, lane C's OK). Check it's `CHECK_COPY.proof.found`
# is the same words; a test pins them equal.
FOUND_WHO = "Only you, the review desk and the Ones Committee can open it."


def found_line(finds: FileFinds) -> str | None:
    """C-FILE.row, personal data found: "Found a phone number on page 2. Only you, the review desk and the Ones
    Committee can open it." The first sentence is the board's; the second is the product lead's, approved on
    20 Nov 2026 for DEC-107 (BLD-C199), in place of the board's "Nobody can open it until it’s hidden." Several
    kinds are listed with their articles; the page is said only when every detail is on one page."""
    if not finds.count:
        return None
    what = _listed([detect.noun(k, article=True) for k in finds.kinds])
    where = f" on page {finds.page}" if finds.page is not None else ""
    return f"Found {what}{where}. {FOUND_WHO}"


def hidden_note(finds: FileFinds) -> str | None:
    """L-HIDE.files/4, after a black-out only ("Hide it for me", not built: DEC-107): "A phone number on page 2 is
    hidden." for one kind on one page; otherwise the labels, as the answer rows have it: "Folio hidden", "Folio
    number, PAN and phone number hidden". Never for a file whose details were found and not blacked out."""
    if not finds.count:
        return None
    kinds = finds.kinds
    if len(kinds) == 1 and finds.page is not None:
        noun = detect.noun(kinds[0], article=True)
        return f"{noun[0].upper()}{noun[1:]} on page {finds.page} is hidden."
    if len(kinds) == 1:
        return f"{detect.config().labels[kinds[0]]} hidden"
    return f"{detect.kinds_line(kinds)} hidden"
