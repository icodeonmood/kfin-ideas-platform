"""BLD-F120 against a migrated test database: the stored-words pass reads the words about an idea that the assistant wrote,
its title, summary, parts, fix, saved versions, receipts and the previews of it that others keep, and hides in them what
today's rules find and what the sharer hid in their own texts (L-HIDE.detect, L-HIDE.rules/2 and /3, DEC-103, non-negotiable
4). Each is written here as r8 left it. No model call. Values are made up for each test."""

from __future__ import annotations

import json
import logging
import secrets
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from core.crypto import decrypt_json, encrypt_json
from core.db import connect
from hide import backfill, show, stored
from hide.core import carried_marks, lock
from hide.detect import mask
from onepc.context import sealed_context
from pii.vectors import in_script
from tests import helpers
from tests.test_bld_f119_hindi_numbers import digits
from tests.test_bld_f119_hindi_numbers_db import calls
from tests.test_hide_store import (
    conversation,
    count,
    hdb,
    idea,
    masked_in,
    masked_message,
    message,
    pass_counts,
    person,
)

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

NAME, OTHER_NAME = "Sunita Joshi", "Rakesh Verma"  # given names and surnames in our tables
PREVIEW = ("preview.title", "preview.in_their_words", "preview.looking_for", "preview.reason")
PLACES = (
    "title", "summary", "often", "helper_text",
    "fix.how", "fix.needs", "fix.solved_note", "fix.risks",
    "part.title", "part.summary", "part.why", "part.source_quote", "part.often",
    "version.title", "version.fix", "similar.ours", "similar.theirs", "run.receipt", "run.suggestions",
    *PREVIEW,
)  # fmt: skip
COPIES = 13  # `title` 4, `fix` 4, two parts, a version, the link between two ideas, a run


def a_phone() -> tuple[str, str]:
    """(in Hindi digits, its mask)."""
    phone = in_script(digits(8, "6789") + "10")
    return phone, mask("phone", phone)


class Idea:
    """One idea with a text in every place. Those not given one have nothing to hide in them."""

    def __init__(self, db: Any, texts: dict[str, str], *, shared: bool = True) -> None:
        assert set(texts) <= set(PLACES)
        self.db = db
        self.uid, self.code = person(db)
        _, other_code = person(db)
        t = dict.fromkeys(PLACES, "Nothing to hide here") | texts
        self.id = idea(db, self.code, shared=shared)
        self.other = idea(db, other_code, shared=True)  # a similar idea, with a list of its own
        ref = db.execute("SELECT idea_id FROM ideas WHERE id = %s", (self.id,)).fetchone()["idea_id"]
        db.execute(
            "UPDATE ideas SET title = %s, summary = %s, often = %s, helper_text = %s WHERE id = %s",
            (t["title"], t["summary"], t["often"], t["helper_text"], self.id),
        )
        db.execute(
            "INSERT INTO idea_fix (idea_uuid, how, needs, solved_note, risks) VALUES (%s, %s, %s, %s, %s)",
            (self.id, t["fix.how"], t["fix.needs"], t["fix.solved_note"], t["fix.risks"]),
        )
        panel = {"title": t["part.title"], "summary": t["part.summary"], "pinned": []}
        self.part("title", panel, why=t["part.why"], quote=t["part.source_quote"])
        self.part("often", t["part.often"])
        self.version(1, {"before": {"title": t["version.title"], "fix": {"how": t["version.fix"]}}})
        for one, two, reason in (
            (self.id, self.other, t["similar.ours"]),
            (self.other, self.id, t["similar.theirs"]),
        ):
            db.execute(
                "INSERT INTO similar_links (idea_uuid, other_idea_uuid, strength, reason) "
                "VALUES (%s, %s, 'related', %s)",
                (one, two, reason),
            )
        db.execute(
            "INSERT INTO draft_runs (idea_uuid, state, receipt, suggestions) VALUES (%s, 'done', %s, %s)",
            (self.id, Jsonb([t["run.receipt"]]), Jsonb([t["run.suggestions"]])),
        )
        seen = {k: t[f"preview.{k}"] for k in ("title", "in_their_words", "looking_for")}
        self.part("similar", [{"idea": {"id": ref, **seen}, "strength": "close", "reason": t["preview.reason"]}],
                  on=self.other)  # fmt: skip

    def part(
        self, key: str, value: Any, *, why: str | None = None, quote: str | None = None, on: str = ""
    ) -> None:
        self.db.execute(
            "INSERT INTO idea_parts (idea_uuid, key, state, value, why, source_quote) "
            "VALUES (%s, %s, 'filled', %s, %s, %s)",
            (on or self.id, key, Jsonb(value), why, quote),
        )

    def _context(self, n: int) -> Any:
        return sealed_context("idea_versions", "snapshot_encrypted", f"{self.id}:{n}")

    def version(self, n: int, snapshot: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO idea_versions (idea_uuid, n, changed_fields, snapshot_encrypted) "
            "VALUES (%s, %s, '{title}', %s)",
            (self.id, n, encrypt_json(snapshot, self._context(n))),
        )

    def _one(self, sql: str, *args: Any) -> dict[str, Any]:
        return dict(self.db.execute(sql, args or (self.id,)).fetchone())

    def value(self, key: str, *, on: str = "") -> Any:
        return self._one(
            "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = %s", on or self.id, key
        )["value"]

    def snapshot(self, n: int) -> Any:
        row = self._one(
            "SELECT snapshot_encrypted AS s FROM idea_versions WHERE idea_uuid = %s AND n = %s", self.id, n
        )
        return decrypt_json(bytes(row["s"]), self._context(n))

    def texts(self) -> dict[str, str]:
        """What is in every place now."""
        out = self._one("SELECT title, summary, often, helper_text FROM ideas WHERE id = %s")
        fix = self._one("SELECT how, needs, solved_note, risks FROM idea_fix WHERE idea_uuid = %s")
        out |= {f"fix.{k}": v for k, v in fix.items()}
        part = self._one("SELECT why, source_quote FROM idea_parts WHERE idea_uuid = %s AND key = 'title'")
        panel, before = self.value("title"), self.snapshot(1)["before"]
        run = self._one("SELECT receipt, suggestions FROM draft_runs WHERE idea_uuid = %s")
        reason = "SELECT reason FROM similar_links WHERE idea_uuid = %s AND other_idea_uuid = %s"
        (match,) = self.value("similar", on=self.other)
        out |= {
            "part.title": panel["title"], "part.summary": panel["summary"], "part.why": part["why"],
            "part.source_quote": part["source_quote"], "part.often": self.value("often"),
            "version.title": before["title"], "version.fix": before["fix"]["how"],
            "similar.ours": self._one(reason, self.id, self.other)["reason"],
            "similar.theirs": self._one(reason, self.other, self.id)["reason"],
            "run.receipt": run["receipt"][0], "run.suggestions": run["suggestions"][0],
            "preview.reason": match["reason"], **{f"preview.{k}": v for k, v in match["idea"].items() if k != "id"},
        }  # fmt: skip
        assert set(out) == set(PLACES)
        return out

    def run(self) -> dict[str, int]:
        return backfill.run(self.db, {"ideas": [self.id]})


# ---- every place -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("shared", [True, False], ids=["shared", "draft"])
def test_bld_f120_the_pass_hides_in_every_line_about_an_idea_what_r8_left_in_it_once(
    hdb: Any, shared: bool
) -> None:
    """Each has a number of its own, so each is read for itself. Nobody has a preview of an idea never shared."""
    db = hdb
    places = [p for p in PLACES if shared or p not in PREVIEW]
    phones = {p: a_phone() for p in places}
    it = Idea(db, {p: f"फोन {phone} पर कोई नहीं उठाता" for p, (phone, _) in phones.items()}, shared=shared)

    out = it.run()

    now = it.texts()
    assert {p: now[p] for p in places} == {
        p: f"फोन {masked} पर कोई नहीं उठाता" for p, (_, masked) in phones.items()
    }
    assert out == pass_counts(details=len(places), other_copies=COPIES + shared)
    for p in ("title", "part.why", "run.receipt", places[-1]):
        assert helpers.tables_containing(db, phones[p][0]) == [], p
    rows = "SELECT count(*) AS n FROM hidden_details WHERE idea_uuid = %s AND state = 'hidden' AND found_by = 'patterns'"
    assert count(db, rows, it.id) == len(PLACES) - len(PREVIEW)  # a preview has no row of its own
    assert calls(db, it.id) == 0  # no model call, with the assistant on

    assert it.run() == pass_counts()
    assert it.texts() == now and count(db, rows, it.id) == len(PLACES) - len(PREVIEW)


def test_bld_f120_the_ids_the_figures_and_our_own_labels_stay(hdb: Any) -> None:
    """And another idea's title in this one's list, which is read with that idea."""
    db = hdb
    it = Idea(db, {})
    (phone, masked), (theirs, _), number = a_phone(), a_phone(), digits(8, "6789") + "10"
    who = [{"id": number, "label": f"फोन {theirs}", "count": int(number)}]
    it.part("who", who)
    match = {
        "idea": {"id": "IDEA-000000", "title": f"फोन {theirs}"},
        "strength": "close",
        "reason": f"फोन {phone}",
    }
    it.part("similar", [match])
    it.version(2, {"id": number, "area": f"फोन {theirs}", "title": f"फोन {phone}"})

    assert it.run() == pass_counts(details=2, other_copies=2)

    assert it.value("who") == who
    assert it.value("similar") == [{**match, "reason": f"फोन {masked}"}]
    assert it.snapshot(2) == {"id": number, "area": f"फोन {theirs}", "title": f"फोन {masked}"}


# ---- names -----------------------------------------------------------------------------------------------------------


def test_bld_f120_what_the_sharer_hid_in_their_words_is_hidden_in_the_title_and_not_in_a_colleagues_text(
    hdb: Any,
) -> None:
    db = hdb
    it = Idea(
        db, {"title": f"Refunds for {NAME} are late", "run.receipt": f"Drafted a title: “{NAME} waits”."}
    )
    colleague, _ = person(db)
    message(db, it.id, it.uid, f"Folio {digits(7)}/89 belongs to {NAME}.")
    entry, _ = conversation(db, it.id, colleague, f"I met {NAME} today")

    assert it.run() == pass_counts(texts=2, details=2, other_copies=2)

    now, masked = it.texts(), mask("name", NAME)
    assert (now["title"], now["run.receipt"]) == (
        f"Refunds for {masked} are late",
        f"Drafted a title: “{masked} waits”.",
    )
    assert masked_in(db, "conversation_entries", entry) == f"I met {NAME} today"
    (row,) = db.execute(
        "SELECT * FROM hidden_details WHERE idea_uuid = %s AND source = 'title'", (it.id,)
    ).fetchall()
    assert carried_marks(db, it.id, [dict(row)]) == {str(row["id"]): "carried"}
    assert it.run() == pass_counts(texts=2)


@pytest.mark.parametrize("kind", ["name", "phone"])
def test_bld_f120_what_the_sharer_shows_stays_in_the_words_made_from_theirs(hdb: Any, kind: str) -> None:
    db = hdb
    value = NAME if kind == "name" else digits(8, "6789") + "10"
    phone, masked = a_phone()
    lines = {"title": f"{value} is kept waiting", "summary": f"{value} and फोन {phone}"}
    it = Idea(db, lines)
    mid, out = message(db, it.id, it.uid, f"Folio {digits(7)}/89 belongs to {value}.")
    (row,) = [d for d in out.details if d["kind"] == kind]
    show(db, it.id, str(row["id"]), reason="made_up_example", by=it.uid)

    it.run()

    now = it.texts()
    assert now["title"] == lines["title"] and value in masked_message(db, mid)
    assert now["summary"] == f"{value} and फोन {masked}"
    assert it.run()["details"] == 0


def test_bld_f120_a_name_found_in_one_line_is_hidden_in_the_others_and_so_is_the_name_beside_it_there(
    hdb: Any,
) -> None:
    """The summary has no number in it: its first name hides because the title's did, and its second beside that one."""
    db = hdb
    folio = in_script(f"{digits(7)}/89")
    it = Idea(db, {
        "title": f"Folio {folio} of {NAME} is late",
        "summary": f"{NAME} and {OTHER_NAME} wait a week",
        "helper_text": f"Ask {OTHER_NAME} what came",
    })  # fmt: skip

    it.run()

    now, name, other = it.texts(), mask("name", NAME), mask("name", OTHER_NAME)
    assert now["title"] == f"Folio {mask('folio', folio)} of {name} is late"
    assert now["summary"] == f"{name} and {other} wait a week"
    assert now["helper_text"] == f"Ask {other} what came"
    assert it.run() == pass_counts()


@pytest.mark.parametrize("shown", [False, True], ids=["hidden", "shown"])
def test_bld_f120_a_name_found_with_the_place_before_it_is_hidden_without_it_in_the_others(
    hdb: Any, shown: bool
) -> None:
    """The rules read "Jaipur Sunita Joshi 62…" as one name (BLD-C272). Not where the sharer shows "Sunita Joshi"."""
    db = hdb
    phone, masked = a_phone()
    it = Idea(db, {"title": f"{NAME} is kept waiting", "summary": f"Jaipur {NAME} {phone}"})
    if shown:
        _, out = message(db, it.id, it.uid, f"Folio {digits(7)}/89 belongs to {NAME}.")
        (row,) = [d for d in out.details if d["kind"] == "name"]
        show(db, it.id, str(row["id"]), reason="made_up_example", by=it.uid)

    it.run()

    now = it.texts()
    assert now["title"] == f"{NAME if shown else mask('name', NAME)} is kept waiting"
    assert NAME not in now["summary"] and now["summary"].endswith(masked)
    assert it.run()["details"] == 0


def test_bld_f120_a_word_that_is_no_persons_name_is_hidden_in_its_own_line_alone(hdb: Any) -> None:
    db = hdb
    folio = in_script(f"{digits(7)}/89")
    it = Idea(db, {"summary": f"फोलियो {folio} {NAME} (Groww)", "title": "Groww is slow to answer"})
    it.run()
    now = it.texts()
    assert all(x not in now["summary"] for x in (folio, NAME, "Groww"))
    assert now["title"] == "Groww is slow to answer"


# ---- what can go wrong ------------------------------------------------------------------------------------------------


def test_bld_f120_a_saved_version_that_will_not_open_is_counted_and_the_rest_is_read(
    hdb: Any, caplog: pytest.LogCaptureFixture
) -> None:
    db = hdb
    caplog.set_level(logging.DEBUG)
    (phone, masked), (second, its_mask) = a_phone(), a_phone()
    it = Idea(db, {"title": f"फोन {phone}"})
    it.version(2, {"title": f"फोन {second}"})
    it.version(3, {"title": f"फोन {second}"})
    db.execute(
        "UPDATE idea_versions SET snapshot_encrypted = %s WHERE idea_uuid = %s AND n = 2", (b"\x00", it.id)
    )

    assert it.run() == pass_counts(details=2, other_copies=2, unreadable=1)

    title = db.execute("SELECT title FROM ideas WHERE id = %s", (it.id,)).fetchone()["title"]
    assert title == f"फोन {masked}" and it.snapshot(3) == {"title": f"फोन {its_mask}"}
    (line,) = [r for r in caplog.records if r.getMessage() == "hide.stored_unreadable"]
    assert line.fields == {"idea_id": it.id, "source_code": "version", "stored_id": "2"}
    assert not any(n in str(r.__dict__) for r in caplog.records for n in (phone, second))


def test_bld_f120_lines_that_do_not_settle_are_left_as_they_were_and_the_pass_is_not_done(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = hdb
    phone, masked = a_phone()
    it = Idea(db, {"title": f"फोन {phone}"})
    before = it.texts()
    monkeypatch.setattr(stored, "ROUNDS", 1)
    with pytest.raises(LookupError, match=r"^names_backfill_incomplete$"):
        it.run()
    assert it.texts() == before
    monkeypatch.undo()
    assert it.run() == pass_counts(details=1, other_copies=1)
    assert it.texts()["title"] == f"फोन {masked}"


def test_bld_f120_the_lines_wait_for_a_hide_that_has_not_finished(hdb: Any, test_database: str) -> None:
    db = hdb
    it = Idea(db, {})
    other = connect(helpers.db_url(test_database), autocommit=True)
    try:
        with other.transaction():
            lock(other, it.id)
            with pytest.raises(psycopg.errors.LockNotAvailable), db.transaction():
                db.execute("SET LOCAL lock_timeout = '300ms'")
                stored.idea_lines(db, it.id, lambda _n: None)
    finally:
        other.close()
    assert stored.idea_lines(db, it.id, lambda _n: None) == (0, 0)


def test_bld_f120_an_idea_whose_sharer_is_not_known_any_more_is_read_too(hdb: Any) -> None:
    """A person's record can be erased (DPDPA): the idea stays, with a code that leads to nobody."""
    db = hdb
    phone, masked = a_phone()
    it = Idea(db, {"title": f"फोन {phone}"})
    db.execute("UPDATE ideas SET contributor_code = %s WHERE id = %s", (f"CTR-{secrets.token_hex(4)}", it.id))
    try:
        assert it.run() == pass_counts(details=1, other_copies=1)
        assert it.texts()["title"] == f"फोन {masked}"
        row = db.execute(
            "SELECT actor, after FROM audit_log WHERE entity = %s AND action = 'hide.detected' "
            "ORDER BY id DESC LIMIT 1",
            (f"idea:{it.id}",),
        ).fetchone()
        assert row["after"]["source"] == "idea" and phone not in json.dumps(row["after"], ensure_ascii=False)
    finally:
        db.execute("UPDATE ideas SET contributor_code = %s WHERE id = %s", (it.code, it.id))
