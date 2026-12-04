"""Can this server open the texts stored on it? (BLD-F121)

`onepc.context.open_text` gives None for a text that will not open, and the two one-time jobs take that for a text that was
removed. A server started with another key would read nothing, and a job would say that it had finished. Each job asks here
first, and changes nothing until both keys open what was sealed with them.

One text that will not open among others is not a wrong key: the job counts it and goes on (`backfill`).
"""

from __future__ import annotations

from core.db import Conn
from core.logging import get_logger
from onepc.context import open_text

log = get_logger("hide")

SAMPLE = 50  # this many of the oldest and of the newest texts under each key
WRONG_KEY = "stored_texts_wrong_key"  # the job's error

# The key's code, the table, and what to select as the id its text is sealed under, by age. "vault" is
# PSEUDONYM_VAULT_KEY (people's own words, hidden values), "data" is VAULT_ENCRYPTION_KEY (every masked copy and links).
_SEALED = (
    ("vault", "idea_words_sealed", "source || ':' || source_id", "updated_at"),
    ("data", "idea_messages", "id::text", "created_at"),
)


def check(conn: Conn, only: list[str]) -> None:
    """Raises a LookupError when there are texts under a key and none of those tried opens. `only`: these ideas' texts, all
    of them when empty. Logs which key, as a code, and how many it tried: never a part of a key or of a text."""
    for code, table, sealed_under, age in _SEALED:
        some = (
            f"(SELECT {sealed_under} AS id, text_encrypted FROM {table} "  # noqa: S608 (the fixed names above)
            f"WHERE (cardinality(%(only)s::uuid[]) = 0 OR idea_uuid = ANY(%(only)s::uuid[])) ORDER BY {age} "
        )
        rows = conn.execute(
            f"{some} LIMIT %(n)s) UNION {some} DESC LIMIT %(n)s)", {"only": only, "n": SAMPLE}
        ).fetchall()
        if rows and not any(
            open_text(table, "text_encrypted", str(r["id"]), r["text_encrypted"], vault=code == "vault")
            is not None
            for r in rows
        ):
            log.error("hide.wrong_key", key_code=code, checked_count=len(rows))
            raise LookupError(WRONG_KEY)
