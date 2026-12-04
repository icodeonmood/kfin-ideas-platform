"""THROWAWAY, never merged: the two counts r9's IT pack adds for BLD-F119 (numbers written in Hindi) and BLD-B293 (files
already checked). The SQL IT will paste is read from here word for word, so what ran is what is sent. Made-up data."""

from __future__ import annotations

import secrets
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from tests.test_hide_store import hdb, idea, person

pytestmark = pytest.mark.stack
__all__ = ["hdb"]


def _u(*points: int) -> str:
    """The characters as the escapes Postgres's regex reads, so the command IT pastes is plain ASCII."""
    return "".join(f"{chr(92)}u{p:04X}" for p in points)


# The zero of each Indian script's digits: Urdu's two sets, Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Tamil,
# Telugu, Kannada, Malayalam. A number is six digits or more, with a space or a hyphen between any two.
ZEROS = (0x0660, 0x06F0, 0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66)
DIGIT = "[" + "".join(f"{_u(z)}-{_u(z + 9)}" for z in ZEROS) + "]"
OWN = f"({DIGIT}[ -]?){{5,}}{DIGIT}"
# "folio" (its first letter plain, with the dot as its own character, or as one character), "khata" in any of its
# endings, "bank".
WORD = (
    f"(({_u(0x092B)}{_u(0x093C)}?|{_u(0x095E)}){_u(0x094B, 0x0932, 0x093F, 0x092F, 0x094B)}"
    f"|{_u(0x0916, 0x093E, 0x0924)}|{_u(0x092C, 0x0948, 0x0902, 0x0915)})"
)
NEAR = f"({WORD}.{{0,30}}[0-9]{{6,}}|[0-9]{{6,}}.{{0,30}}{WORD})"

NUMBERS = (
    "WITH t(place, idea, txt) AS ( "  # noqa: S608 (made of the constants above only)
    "SELECT 'title, summary, how often, helpers', i.id, x FROM ideas i CROSS JOIN LATERAL "
    "unnest(ARRAY[i.title, i.summary, i.often, i.helper_text]) x "
    "UNION ALL SELECT 'draft parts', p.idea_uuid, x FROM idea_parts p CROSS JOIN LATERAL "
    "unnest(ARRAY[p.value::text, p.why, p.source_quote]) x "
    "UNION ALL SELECT 'my fix', f.idea_uuid, x FROM idea_fix f CROSS JOIN LATERAL "
    "unnest(ARRAY[f.how, f.needs, f.risks, f.solved_note]) x "
    "UNION ALL SELECT 'file names', a.idea_uuid, a.name FROM attachments a "
    f"), m AS (SELECT place, idea, txt ~ '{OWN}' AS own, txt ~ '{NEAR}' AS near FROM t WHERE txt IS NOT NULL) "
    "SELECT place, count(*) AS texts_read, count(*) FILTER (WHERE own) AS indian_digits, "
    "count(*) FILTER (WHERE near) AS beside_a_hindi_word, count(DISTINCT idea) FILTER (WHERE own OR near) AS ideas "
    "FROM m GROUP BY place ORDER BY place"
)
FILES = (
    "SELECT coalesce(file_state, 'none') AS file_state, state AS old_state, count(*) AS files, "
    "count(*) FILTER (WHERE checks->>'gatekeeper' IN ('ran', 'true')) AS assistant_read_it, "
    "count(*) FILTER (WHERE delivery_id IS NOT NULL) AS on_a_delivery "
    "FROM attachments WHERE kind = 'file' GROUP BY 1, 2 ORDER BY 1, 2"
)


def _digits(n: int, zero: int = ord("0")) -> str:
    """A made-up number, its digits counted from `zero` (0x966 is Hindi's 0). The first one is never 0."""
    return "".join(
        chr(zero + (secrets.randbelow(9) + 1 if i == 0 else secrets.randbelow(10))) for i in range(n)
    )


def _file(
    conn: Any, idea_uuid: str | None, code: str, name: str, states: tuple[str | None, str], checks: dict[str, Any],
    delivery: Any = None,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO attachments (id, idea_uuid, delivery_id, uploaded_by_code, name, mime, bytes, store_key, kind, "
        "file_state, state, checks) VALUES ('ATT-2026-' || lpad((600000 + floor(random() * 300000))::int::text, 6, '0'), "
        "%s, %s, %s, %s, 'application/pdf', 10, %s, 'file', %s, %s, %s)",
        (idea_uuid, delivery, code, name, f"made-up/{secrets.token_hex(8)}", *states, Jsonb(checks)),
    )


def test_the_read_counts_numbers_in_indian_digits_and_beside_a_hindi_word(hdb: Any) -> None:
    for table in ("attachments", "idea_fix", "idea_parts"):
        assert hdb.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0, table  # noqa: S608
    _, code = person(hdb)
    dev = 0x966
    folio = "".join(map(chr, (0x092B, 0x094B, 0x0932, 0x093F, 0x092F, 0x094B)))
    folio_dot = folio[0] + chr(0x093C) + folio[1:]
    folio_one = chr(0x095E) + folio[1:]
    khata = "".join(map(chr, (0x0916, 0x093E, 0x0924, 0x093E)))
    khate = khata[:-1] + chr(0x0947)
    phone = _digits(10, dev)
    # idea 1: a phone in Hindi digits in the title; a folio in English digits beside the Hindi word in the summary.
    one = idea(hdb, code, shared=True, title=f"{phone} gets no reply")
    hdb.execute("UPDATE ideas SET summary = %s WHERE id = %s", (f"{folio} {_digits(7)}/89 is stuck", one))
    # idea 2: what must NOT count: five digits, a year, a masked folio, an English word beside an English number.
    two = idea(hdb, code, shared=True, title=f"{_digits(5, dev)} calls in {_digits(4, dev)}")
    hdb.execute(
        "UPDATE ideas SET summary = %s, often = %s WHERE id = %s",
        (f"{folio} Folio {chr(0x2022) * 4}89", f"order {_digits(8)} again", two),
    )
    # idea 3: the number typed in groups; Tamil digits in a part; both spellings of "folio" with a dot; "khata" after.
    three = idea(hdb, code, title="Statements come late")
    hdb.execute("UPDATE ideas SET often = %s WHERE id = %s", (f"{phone[:5]} {phone[5:]}", three))
    for key, value, why in (
        ("title", {"title": _digits(8, 0xBE6)}, f"{folio_dot} {_digits(8)}"),
        ("similar", [], f"{folio_one}: {_digits(9)}"),
        ("often", {"often": "nothing here"}, "nothing here"),
    ):
        hdb.execute(
            "INSERT INTO idea_parts (idea_uuid, key, state, value, why) VALUES (%s, %s, 'filled', %s, %s)",
            (three, key, Jsonb(value), why),
        )
    hdb.execute(
        "INSERT INTO idea_fix (idea_uuid, how, needs) VALUES (%s, %s, %s)",
        (three, f"check {_digits(12)} {khate} first", f"{khata}{' x' * 20} {_digits(12)}"),
    )
    ran = {"gatekeeper": "ran"}
    _file(hdb, one, code, f"{_digits(8, dev)}.pdf", ("checked", "clean"), {**ran, "result": "clean"})
    _file(hdb, two, code, "statement.pdf", ("checking", "quarantine"), {"waiting_for": "gatekeeper"})
    _file(hdb, two, code, "letter.pdf", ("personal_data_found", "quarantine"), {**ran, "result": "found"})
    # the old check, which can mark a file clean on the rules alone: one on a draft, one as a delivery's evidence
    _file(hdb, two, code, "old.pdf", (None, "clean"), {"gatekeeper": False})
    did = hdb.execute(
        "INSERT INTO deliveries (subject_type, subject_id, state) VALUES ('cluster', %s, 'in_delivery') RETURNING id",
        (f"CL-{secrets.randbelow(9000) + 1000}",),
    ).fetchone()["id"]
    _file(hdb, None, code, "proof.pdf", (None, "clean"), {"gatekeeper": True}, delivery=did)

    got = {r["place"]: r for r in hdb.execute(NUMBERS).fetchall()}
    counts = {p: (r["indian_digits"], r["beside_a_hindi_word"], r["ideas"]) for p, r in got.items()}
    assert counts == {
        "title, summary, how often, helpers": (2, 1, 2),
        "draft parts": (1, 2, 1),
        "my fix": (0, 1, 1),
        "file names": (1, 0, 1),
    }
    files = {
        (r["file_state"], r["old_state"]): (r["files"], r["assistant_read_it"], r["on_a_delivery"])
        for r in hdb.execute(FILES).fetchall()
    }
    assert files == {
        ("checked", "clean"): (1, 1, 0),
        ("checking", "quarantine"): (1, 0, 0),
        ("personal_data_found", "quarantine"): (1, 1, 0),
        ("none", "clean"): (2, 1, 1),
    }


def test_the_reads_can_be_pasted_inside_double_quotes() -> None:
    for sql in (NUMBERS, FILES):
        assert not set(sql) & set('"$`!\n') and sql.isascii()
        assert "\\\\" not in sql
    print("\nNUMBERS:", NUMBERS, "\nFILES:", FILES)
