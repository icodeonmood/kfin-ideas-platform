"""Texts the stored-words pass reads that are not a person's sealed words (BLD-F121; L-HIDE.files, non-negotiable 4).

A link's address is kept as it was typed, sealed with the data key. Everyone but the person who added it gets it with its
details masked (`attachments.files._shown_url`), and its row's name is made from that masked copy. So `link` can read the
address again, as `hide.files.hide_name` read it when it was added.
"""

from __future__ import annotations

from core.crypto import CryptoError
from core.db import Conn
from hide import desk, detect
from hide.core import _hide, details_for, scope_for
from hide.files import NAME_SUFFIX
from onepc.context import open_text
from pii import vault


def links_on(conn: Conn, only: list[str]) -> list[tuple[str, str]]:
    """(attachment id, idea's uuid) of every stored link, oldest first; `only`: on these ideas, when not empty."""
    rows = conn.execute(
        "SELECT id, idea_uuid FROM attachments WHERE kind = 'link' AND idea_uuid IS NOT NULL "
        "AND (cardinality(%s::uuid[]) = 0 OR idea_uuid = ANY(%s::uuid[])) ORDER BY created_at, id",
        (only, only),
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
            "SELECT a.name, a.url_encrypted, coalesce(a.uploaded_by_user, cm.user_id) AS added_by FROM attachments a "
            "LEFT JOIN contributor_map cm ON cm.contributor_code = a.uploaded_by_code "
            "WHERE a.id = %s AND a.idea_uuid = %s FOR UPDATE OF a",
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
            gatekeeper=False, seal=False, add_only=True, find=detect.find,
        )  # fmt: skip
        name = link_name(done.masked, parse_link(address)[1])[:URL_MAX]
        if kept and name != row["name"]:
            conn.execute("UPDATE attachments SET name = %s WHERE id = %s", (name, att_id))
        fresh = [d for d in kept if str(d["vault_tag"]) not in before]
        values = vault.mapping(conn, scope_for(idea_uuid)) if fresh else {}
        copies = 0
        for d in fresh:
            if d["found_by"] == "reviewer":
                continue  # the desk's "Hide this" swept it when it was hidden
            # The value as it reads decoded, from the vault: the address may write its space as "%20".
            value = values[str(d["vault_tag"])][1]
            copies += desk._sweep(conn, idea_uuid, value, str(d["kind"]), found_by=str(d["found_by"])).copies
        return len(fresh), copies
