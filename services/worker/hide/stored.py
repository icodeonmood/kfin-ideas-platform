"""Texts the stored-words pass reads that are not a person's sealed words (BLD-F121; L-HIDE.files, L-HIDE.detect,
non-negotiable 4).

- A link's address is kept as it was typed, sealed with the data key. Everyone but the person who added it gets it with its
  details masked (`attachments.files._shown_url`), and its row's name is made from that masked copy. So `link` reads the
  address again, as `hide.files.hide_name` read it when it was added.
- A file's name and the review desk's texts (`desk.text_recheck.COLUMNS`) are kept only as their masked copy. `file_name` and
  `desk_text` read that copy and mask in it what today's rules find. What was masked before stays as it is, with its row.
- So are the words about an idea that the assistant wrote: its title, summary and parts, the draft's receipts, the saved
  versions and the rest (`desk._lines_about`), and the previews of the idea that others keep. `idea_lines` reads an idea's
  together (BLD-F120). It is the last to run: what the sharer hid in their own words is hidden in these too.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from core.crypto import CryptoError
from core.db import Conn
from hide import core, desk, detect, links
from hide.core import _hide, details_for, scope_for
from hide.files import NAME_SUFFIX
from onepc.context import open_text
from pii import vault

if TYPE_CHECKING:
    from desk.text_recheck import Text

FILE_NAME_MAX = 200  # attachments.name, as `attachments.files` writes it
# The fields of `desk._lines_about` that hold words, by the last part of their name. The others hold ids, figures, and
# labels of our own lists.
WORDS = {
    "title", "summary", "often", "helper_text", "text", "how", "needs", "solved_note", "risks", "kind_quote", "why",
    "source_quote", "reason", "receipt", "suggestions",
}  # fmt: skip
OTHER_IDEA = "similar.idea."  # the preview of another idea: read with that idea
ROUNDS = 20  # each one masks something, so three are many

_ON = "a.idea_uuid IS NOT NULL AND (cardinality(%s::uuid[]) = 0 OR a.idea_uuid = ANY(%s::uuid[]))"
_ADDED_BY = (
    "coalesce(a.uploaded_by_user, cm.user_id) AS added_by FROM attachments a "
    "LEFT JOIN contributor_map cm ON cm.contributor_code = a.uploaded_by_code "
    "WHERE a.id = %s AND a.idea_uuid = %s FOR UPDATE OF a"
)


def attachments_on(conn: Conn, only: list[str], *, are_links: bool) -> list[tuple[str, str]]:
    """(attachment id, idea's uuid) of every stored link, or of every file, oldest first; `only`: on these ideas, when not
    empty."""
    rows = conn.execute(
        f"SELECT a.id, a.idea_uuid FROM attachments a WHERE (a.kind = 'link') = %s AND {_ON} "  # noqa: S608 (fixed text)
        "ORDER BY a.created_at, a.id",
        (are_links, only, only),
    ).fetchall()
    return [(str(r["id"]), str(r["idea_uuid"])) for r in rows]


def link(conn: Conn, att_id: str, idea_uuid: str) -> tuple[int, int] | None:
    """One link: hide what today's rules find in its address, make its row's name again, and mask each new detail in the
    idea's other copies. Only adds, so what the person who added it chose to show stays. Returns (new details, other
    copies changed), None when the link is gone; raises CryptoError when its address will not open."""
    with conn.transaction():
        desk.lock_copies(conn, idea_uuid)
        row = conn.execute(
            f"SELECT a.url_encrypted, {_ADDED_BY}",
            (att_id, idea_uuid),
        ).fetchone()
        if row is None:
            return None
        address = open_text("attachments", "url_encrypted", att_id, row["url_encrypted"])
        if address is None:
            raise CryptoError("open_failed")
        source_id = f"{att_id}{NAME_SUFFIX}"
        before = {str(d["vault_tag"]) for d in details_for(conn, idea_uuid, "file", source_id)}
        _, kept = _hide(
            conn, idea_uuid, address, by=str(row["added_by"] or "system:hide"), source="file", source_id=source_id,
            gatekeeper=False, seal=False, add_only=True, read=links,
        )  # fmt: skip
        if kept:
            desk.name_link(conn, att_id, address, kept)
        fresh = [d for d in kept if str(d["vault_tag"]) not in before or d.get("new_find")]
        # The value as it reads decoded, from the vault: the address may write its space as "%20".
        values = vault.mapping(conn, scope_for(idea_uuid)) if fresh else {}
        found = [
            (str(d["kind"]), values[str(d["vault_tag"])][1])
            for d in fresh
            if d["found_by"] == "patterns" and not d.get("carried")
        ]
        return len(fresh), _mask_elsewhere(conn, idea_uuid, found)


def file_name(conn: Conn, att_id: str, idea_uuid: str) -> tuple[int, int] | None:
    """One file's name, as `link`. Nobody can show a detail in it: the name they typed is not kept."""
    with conn.transaction():
        desk.lock_copies(conn, idea_uuid)
        row = conn.execute(f"SELECT a.name, {_ADDED_BY}", (att_id, idea_uuid)).fetchone()
        if row is None:
            return None
        by = str(row["added_by"] or "system:hide")
        read = replace(core.copy_reader(conn, idea_uuid=idea_uuid, by=by), read=links)
        found = _mask_name(conn, idea_uuid, att_id, str(row["name"]), read, by)
        return len(found), _mask_elsewhere(conn, idea_uuid, _rules_only(found))


def name_after_check(
    conn: Conn, idea_uuid: str, att_id: str, name: str, gate: detect.Gate, *, by: str
) -> None:
    """A new file's name, read again once its text is hidden (`files.hide_file`, BLD-F122): what the gatekeeper named in either
    is masked in it, and so is what that text now hides, such as the name in a quote of a name and a number. The rules have
    read it already, and beside a mask they would take "KYC" for a name. What is found stays here, as a find in a file never
    spreads to the idea's other copies. `name`: as it is stored, under the file's lock."""
    read = core.copy_reader(conn, idea_uuid=idea_uuid, by=by)
    named = {f.value: (f.kind, f.found_by) for f in gate.finds}
    _mask_name(
        conn, idea_uuid, att_id, name, replace(read, read=links, names=False, known=named | read.known), by
    )


def _mask_name(
    conn: Conn, idea_uuid: str, att_id: str, name: str, read: core.CopyReader, by: str
) -> list[detect.Found]:
    def write(new: str) -> None:
        conn.execute("UPDATE attachments SET name = %s WHERE id = %s", (new[:FILE_NAME_MAX], att_id))

    return _mask_copy(conn, idea_uuid, "file", f"{att_id}{NAME_SUFFIX}", name, read, by=by, write=write)


def desk_text(conn: Conn, t: Text) -> tuple[int, int] | None:
    """One of the review desk's texts, as `link`. Nobody can show a detail in it: the desk's words are not kept."""
    from desk import text_recheck

    with conn.transaction():
        # A merge's note is read on two ideas and masked under either one's lock.
        desk.lock_copies(conn, t.idea_uuid, *([t.other_idea] if t.other_idea else []))
        text = text_recheck.masked_now(conn, t)
        if text is None:
            return None

        def write(new: str) -> None:
            text_recheck.write(conn, t, new)

        read = core.copy_reader(conn, idea_uuid=t.idea_uuid, by=t.by)
        found = _mask_copy(conn, t.idea_uuid, "desk", t.detail_id, text, read, by=t.by, write=write)
        return len(found), _mask_elsewhere(conn, t.idea_uuid, _rules_only(found))


def _mask_copy(
    conn: Conn,
    idea_uuid: str,
    source: str,
    source_id: str,
    text: str,
    read: core.CopyReader,
    *,
    by: str,
    write: Callable[[str], None],
) -> list[detect.Found]:
    """Mask in a text that is kept only as its masked copy what `read` finds, with a `hidden_details` row for each value.
    Returns what it found. Under the locks of every idea the text is read on."""
    found = read(text)
    if not found:
        return []
    write(_masked(text, found))
    for f in found:
        _row(conn, idea_uuid, source, source_id, f, by=by, chosen=read.carried)
    _detected(conn, idea_uuid, found, by=by, about={"source": source, "source_id": source_id})
    return found


def _rules_only(found: list[detect.Found]) -> list[tuple[str, str]]:
    """What the rules alone found: the rest was masked everywhere when it was hidden, or is the person's own choice."""
    return [(f.kind, f.value) for f in found if f.found_by == "patterns" and not f.carried]


def _masked(text: str, found: list[detect.Found]) -> str:
    for f in reversed(found):
        text = text[: f.start] + detect.mask(f.kind, f.value) + text[f.end :]
    return text


def _row(
    conn: Conn, idea_uuid: str, source: str, source_id: str, f: detect.Found, *, by: str, chosen: core.Carried
) -> None:
    row = desk._copy_detail(conn, idea_uuid, source, source_id, f.kind, f.value, f.found_by)
    if f.carried and row:
        about = {"hidden_id": str(row["id"]), "kind": f.kind, "chosen": chosen.is_chosen(f.value)}
        core.audit(conn, by, "hide.carried", idea_uuid, about)


def _detected(
    conn: Conn, idea_uuid: str, found: list[detect.Found], *, by: str, about: dict[str, object]
) -> None:
    core.audit(conn, by, "hide.detected", idea_uuid, {
        **about, "kinds": dict(Counter(f.kind for f in found)),
        "found_by": dict(Counter(f.found_by for f in found)), "removed": 0,
    })  # fmt: skip


def _elsewhere(kind: str, value: str, shown: Sequence[str] = ()) -> list[str]:
    """What the idea's other copies are searched for when the rules found `value` in one. Not a name that is no given name and
    surname in our tables, as the rules take "Groww" beside a number for one; but the full names inside it are ("Sunita Joshi"
    of "Jaipur Sunita Joshi", BLD-C272). Not what the sharer shows: the title and the rest were made from their words."""
    if kind != "name":
        names = [value]
    else:
        names = [value] * detect.in_name_tables(value) + detect.names_in(value, shown)
    return [n for n in names if not any(detect.same_value(s, n) for s in shown)]


def _mask_elsewhere(conn: Conn, idea_uuid: str, found: Iterable[tuple[str, str]]) -> int:
    """Mask in the idea's other copies what the rules found in a link, a file's name or a desk text, as (kind, value). Returns
    how many changed. What the desk or the gatekeeper hid was masked everywhere when it was hidden, and each text is read with
    it here."""
    values = list(dict.fromkeys(found))
    if not any(_elsewhere(kind, value) for kind, value in values):
        return 0
    shown = desk._sharer_shows(conn, core.idea_row(conn, idea_uuid), desk._hidden_rows(conn, idea_uuid))
    look_for = dict.fromkeys((kind, v) for kind, value in values for v in _elsewhere(kind, value, shown))
    return sum(
        desk._sweep(conn, idea_uuid, v, kind, found_by="patterns", names=False).copies for kind, v in look_for
    )


def ideas(conn: Conn, only: list[str]) -> list[str]:
    """Every idea's uuid, drafts too, oldest first; `only`: these, when not empty."""
    rows = conn.execute(
        "SELECT id FROM ideas WHERE cardinality(%s::uuid[]) = 0 OR id = ANY(%s::uuid[]) ORDER BY created_at, id",
        (only, only),
    ).fetchall()
    return [str(r["id"]) for r in rows]


def idea_lines(conn: Conn, idea_uuid: str, unopened: Callable[[str], None]) -> tuple[int, int] | None:
    """The words about one idea, as `file_name`, read with what its sharer hid in their own texts. What they show stays.

    What the rules find in one of them is hidden in the others too, and in no text of a person's or of the desk's: those are
    read by themselves. A number hidden in a second line can have a name beside it there, so they are read again until there
    is nothing more to hide. `unopened` is called with the number of each saved version that will not open; the rest is
    masked.
    Returns (new details, copies changed), None when the idea is gone."""
    with conn.transaction():
        desk.lock_copies(conn, idea_uuid)
        if conn.execute("SELECT 1 FROM ideas WHERE id = %s", (idea_uuid,)).fetchone() is None:
            return None
        idea = core.idea_row(conn, idea_uuid)
        by = desk._sharer(idea) or "system:hide"
        read = core.copy_reader(conn, idea_uuid=idea_uuid, by=by)
        shown = desk._sharer_shows(conn, idea, desk._hidden_rows(conn, idea_uuid))
        also: dict[str, tuple[str, str]] = {}  # found in one line, to hide in the others
        here: list[detect.Found] = []  # found in the copy that is being read
        found: list[detect.Found] = []
        copies, lists, closed = set[tuple[str, str]](), set[str](), set[str]()

        def change(name: str, text: str) -> str:
            if name.startswith(OTHER_IDEA) or name.rpartition(".")[2] not in WORDS:
                return text
            every = detect.non_overlapping([*read(text), *detect.known_finds(text, also)])
            new = [f for f in every if not any(detect.same_value(s, f.value) for s in shown)]
            here.extend(new)
            return _masked(text, new)

        def changed(source: str, source_id: str) -> None:
            for f in here:
                _row(conn, idea_uuid, source, source_id, f, by=by, chosen=read.carried)
            copies.add((source, source_id))
            found.extend(here)
            here.clear()

        for _ in range(ROUNDS):
            before = len(found)
            lists.update(desk._sweep_previews(conn, idea_uuid, lambda text: change("title", text)))
            found.extend(here)  # a preview has no row of its own
            here.clear()
            desk._lines_about(conn, idea_uuid, change, changed, closed.add)
            if len(found) == before:
                break
            # What is carried is looked for in every line already, but not a second name hidden beside a carried one.
            also.update(
                (value, (f.kind, f.found_by))
                for f in found
                if f.found_by == "patterns" and (f.kind == "name" or not f.carried)
                for value in _elsewhere(f.kind, f.value, shown)
            )
        else:
            raise LookupError("idea_lines_unsettled")
        if found:
            about: dict[str, object] = {"source": "idea", "copies": len(copies), "lists_on": sorted(lists)}
            _detected(conn, idea_uuid, found, by=by, about=about)
    for n in sorted(closed):
        unopened(n)
    return len(found), len(copies) + len(lists)
