"""Texts the stored-words pass reads that are not a person's sealed words (BLD-F121; L-HIDE.files, L-HIDE.detect,
non-negotiable 4).

- A link's address is kept as it was typed, sealed with the data key. Everyone but the person who added it gets it with its
  details masked (`attachments.files._shown_url`), and its row's name is made from that masked copy. So `link` reads the
  address again, as `hide.files.hide_name` read it when it was added.
- A file's name and the review desk's texts (`desk.text_recheck.COLUMNS`) are kept only as their masked copy. `file_name` and
  `desk_text` read that copy and mask in it what today's rules find. What was masked before stays as it is, with its row.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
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
    from attachments.files import URL_MAX, link_name, parse_link

    with conn.transaction():
        desk.lock_copies(conn, idea_uuid)
        row = conn.execute(
            f"SELECT a.name, a.url_encrypted, {_ADDED_BY}",
            (att_id, idea_uuid),
        ).fetchone()
        if row is None:
            return None
        address = open_text("attachments", "url_encrypted", att_id, row["url_encrypted"])
        if address is None:
            raise CryptoError("open_failed")
        source_id = f"{att_id}{NAME_SUFFIX}"
        before = {str(d["vault_tag"]) for d in details_for(conn, idea_uuid, "file", source_id)}
        done, kept = _hide(
            conn, idea_uuid, address, by=str(row["added_by"] or "system:hide"), source="file", source_id=source_id,
            gatekeeper=False, seal=False, add_only=True, read=links,
        )  # fmt: skip
        name = link_name(done.masked, parse_link(address)[1])[:URL_MAX]
        if kept and name != row["name"]:
            conn.execute("UPDATE attachments SET name = %s WHERE id = %s", (name, att_id))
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

        def write(name: str) -> None:
            conn.execute("UPDATE attachments SET name = %s WHERE id = %s", (name[:FILE_NAME_MAX], att_id))

        source_id, by = f"{att_id}{NAME_SUFFIX}", str(row["added_by"] or "system:hide")
        return _mask_copy(conn, idea_uuid, "file", source_id, str(row["name"]), by=by, write=write)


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

        return _mask_copy(conn, t.idea_uuid, "desk", t.detail_id, text, by=t.by, write=write)


def _mask_copy(
    conn: Conn,
    idea_uuid: str,
    source: str,
    source_id: str,
    text: str,
    *,
    by: str,
    write: Callable[[str], None],
) -> tuple[int, int]:
    """Mask in a text that is kept only as its masked copy what today's rules find, with a `hidden_details` row for each
    value, then mask the values in the idea's other copies. Returns (new details, other copies changed). Under the locks of
    every idea the text is read on."""
    found = core.read_copy(conn, text, idea_uuid=idea_uuid, by=by)
    if not found:
        return 0, 0
    chosen = core.carried_values(conn, idea_uuid, by) if any(f.carried for f in found) else core.Carried()
    for f in reversed(found):
        text = text[: f.start] + detect.mask(f.kind, f.value) + text[f.end :]
    write(text)
    for f in found:
        if not f.carried:
            desk._copy_detail(conn, idea_uuid, source, source_id, f.kind, f.value, f.found_by)
            continue
        row = desk._new_detail(conn, idea_uuid, source, source_id, None, None, f.kind, f.value, f.found_by)
        about = {"hidden_id": str(row["id"]), "kind": f.kind, "chosen": chosen.is_chosen(f.value)}
        core.audit(conn, by, "hide.carried", idea_uuid, about)
    core.audit(conn, by, "hide.detected", idea_uuid, {
        "source": source, "source_id": source_id, "kinds": dict(Counter(f.kind for f in found)),
        "found_by": dict(Counter(f.found_by for f in found)), "removed": 0,
    })  # fmt: skip
    new = [(f.kind, f.value) for f in found if f.found_by == "patterns" and not f.carried]
    return len(found), _mask_elsewhere(conn, idea_uuid, new)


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
