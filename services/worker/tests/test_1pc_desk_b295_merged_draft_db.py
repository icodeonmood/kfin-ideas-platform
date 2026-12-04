"""L-HIDE.rules/7, L-MERGE.request/5, S-R2, BLD-B295: a draft merged into someone's idea never gets an IDEA- reference.
The desk's page for the lead idea gives each merged idea's own id, which "Hide this" goes to, and names one with no
reference by its sharer alone ("Kavya’s idea").

The draft is merged through lane F's public entry points (`teamup.drafts.ask`, `teamup.requests.answer`) and hidden
through lane C's `hide.desk_hide`; neither is changed. Synthetic people only (non-negotiable 11): the pack's fictional
cast, and a customer's name made up at run time. Everything made is removed afterwards except `audit_log`, whose
trigger refuses DELETE."""

from __future__ import annotations

import secrets
import string
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from core.config import get_settings
from core.db import Conn
from desk import reads
from notify import inbox, render
from tests import f_teamup_fixtures as f

SEED = Path(__file__).resolve().parents[3] / "seed" / "company-repo"
NOTE = "I take these calls at our Hyderabad branch every day, about 40 a day, and most are about R07."
NOW = f.at(17, 13)


def _name() -> str:
    """A customer's name no rule finds in the sentences below."""
    return "Kiran Ra" + "".join(secrets.choice(string.ascii_lowercase) for _ in range(4))


@pytest.mark.parametrize(
    ("ref", "label"),
    [(None, "Kavya’s idea"), ("IDEA-2026-001412", "Kavya’s idea, IDEA-2026-001412")],
)
def test_S_R2_BLD_B295_a_merged_idea_is_named_by_its_sharer_and_its_reference_when_it_has_one(
    monkeypatch: pytest.MonkeyPatch, ref: str | None, label: str
) -> None:
    own = uuid.uuid4()
    row = {"id": own, "idea_id": ref, "title": None, "into_idea_id": "IDEA-2026-001481", "merged_at": None,
           "contributor_code": "CTR-000001"}  # fmt: skip
    sharer = SimpleNamespace(first_name="Kavya", as_json=lambda: {"first_name": "Kavya"})
    monkeypatch.setattr(reads, "person_by_code", lambda *_: sharer)
    for name in ("_checked_files", "_hidden", "_file_artefacts", "_own_words", "_parts"):
        monkeypatch.setattr(reads, name, lambda *_: [])
    for name in ("_part_texts", "_questions"):
        monkeypatch.setattr(reads, name, lambda *_: {})
    conn: Any = SimpleNamespace(execute=lambda *_: SimpleNamespace(fetchall=lambda: [row]))
    (got,) = reads._contributions(conn, {"id": uuid.uuid4()}, NOW, "user-1")
    assert (got["id"], got["idea_id"], got["label"]) == (str(own), ref, label)


def _wire(status: str, ref: str | None) -> dict[str, Any]:
    """An idea as `notify.render` reads it."""
    return {
        "uuid": "3f2a9c1e-7b4d-4e8a-9c6f-1d2e3f4a5b6d",
        "ref": ref,
        "title": "SMS codes",
        "status": status,
    }


@pytest.mark.parametrize(
    ("status", "ref", "to", "path"),
    [
        ("merged", None, "idea", "/share/3f2a9c1e-7b4d-4e8a-9c6f-1d2e3f4a5b6d"),  # a draft merged in
        ("merged", "IDEA-2026-001412", "idea", "/ideas/IDEA-2026-001412"),  # a shared idea merged in
        ("draft", None, "idea", None),  # an open draft
        ("merged", None, "conversation", None),  # a draft has no conversation, and nothing to answer
        ("merged", None, "answer", None),
    ],
)
def test_L_INBOX_BLD_B295_the_idea_button_of_a_merged_draft_opens_the_draft(
    status: str, ref: str | None, to: str, path: str | None
) -> None:
    assert render.route(to, _wire(status, ref), 7) == path


def test_L_INBOX_BLD_B295_no_conversation_button_is_added_for_a_merged_draft() -> None:
    row = {
        "id": 7,
        "kind": "worth_revised",
        "payload": {},
        "actions": None,
    }  # a kind that gets one when it can
    labels = [a["label"] for a in render.resolved_actions(row, _wire("merged", None))]
    assert labels == ["Open the idea"]
    shared = render.resolved_actions(row, _wire("merged", "IDEA-2026-001412"))
    assert [a["label"] for a in shared] == ["Open the conversation", "Open the idea"]


@pytest.fixture
def db(db: Conn, monkeypatch: pytest.MonkeyPatch) -> Iterator[Conn]:
    """The shared `db` with the seed's configuration; the vault values and jobs this test made go with its ideas."""
    from core import killswitch
    from hide.core import scope_for

    monkeypatch.setenv("COMPANY_REPO_PATH", str(SEED))
    get_settings.cache_clear()
    killswitch.clear_cache()
    last_job = int(db.execute("SELECT coalesce(max(id), 0) AS n FROM jobs").fetchone()["n"])
    yield db
    scopes = [scope_for(i) for i in f._made["ideas"]]
    db.execute("DELETE FROM jobs WHERE id > %s", (last_job,))
    db.execute("DELETE FROM pseudonym_vault WHERE scope_id = ANY(%s)", (scopes,))
    db.execute("DELETE FROM vault_counters WHERE scope_id = ANY(%s)", (scopes,))
    f.clean(db)
    killswitch.clear_cache()
    get_settings.cache_clear()


@pytest.fixture
def merged(db: Conn) -> dict[str, Any]:
    """Kavya's draft, with a customer's name in her own words and in its summary, merged into Ravi's shared idea.
    Meera and Asha are on the review desk; Asha's own draft is merged into it too."""
    from hide import hide_message
    from onepc.context import seal_text
    from teamup import drafts, requests

    ravi, kavya = f.person(db, "Ravi Nair"), f.person(db, "Kavya Menon")
    meera = f.person(db, "Meera Iyer", roles=("reviewer",))
    asha = f.person(db, "Asha Kulkarni", roles=("reviewer",))
    lead = f.idea(db, ravi, title="Rejection SMS codes confuse investors", shared_at=f.at(13, 9))
    customer = _name()
    out: dict[str, Any] = {"ravi": ravi, "kavya": kavya, "meera": meera, "asha": asha, "lead": lead,
                           "customer": customer, "text": f"The agent {customer} keeps asking why it is late."}  # fmt: skip
    for who in ("kavya", "asha"):
        draft = f.draft(db, out[who])
        mid = str(uuid.uuid4())
        with db.transaction():
            masked = hide_message(
                db, str(draft["id"]), out["text"], by=out[who]["id"], source_id=mid, gatekeeper=False
            ).masked
            db.execute(
                "INSERT INTO idea_messages (id, idea_uuid, seq, via, text_encrypted, char_count) "
                "VALUES (%s, %s, 1, 'typed', %s, %s)",
                (
                    mid,
                    draft["id"],
                    seal_text("idea_messages", "text_encrypted", mid, masked),
                    len(out["text"]),
                ),
            )
        assert customer in masked  # missed by the rules, which is why a person hides it
        db.execute(
            "UPDATE ideas SET summary = %s WHERE id = %s",
            (f"Calls from {customer} about a code.", draft["id"]),
        )
        f.similar(db, draft, lead)
        asked = drafts.ask(
            db, str(draft["id"]), out[who]["id"], {"other_idea_id": lead["idea_id"], "note": NOTE}
        )
        requests.answer(db, asked["id"], ravi["id"], {"answer": "merge"})
        assert f.status_of(db, draft) == {"status": "merged", "merged_into": lead["id"]}
        out[f"{who}s"] = {"id": str(draft["id"]), "message": mid}
    return out


def _of(page: dict[str, Any], first: str) -> dict[str, Any]:
    return next(c for c in page["contributions"] if c["sharer"]["first_name"] == first)


def test_L_HIDE_rules_7_BLD_B295_the_desk_hides_a_detail_in_a_draft_merged_into_an_idea(
    db: Conn, merged: dict[str, Any]
) -> None:
    from hide import desk_hide

    ref, meera, customer = merged["lead"]["idea_id"], merged["meera"]["id"], merged["customer"]
    before = _of(reads.reviewer_idea(db, ref, meera, NOW), "Kavya")
    assert (before["id"], before["idea_id"], before["into"], before["label"]) == (
        merged["kavyas"]["id"], None, ref, "Kavya’s idea",
    )  # fmt: skip
    (words,) = before["own_words"]
    start = words["text"].index(customer)
    # as the page sends it: the merged idea's own id, the message and the words selected in it
    desk_hide(db, before["id"], source_kind="message", source_id=words["id"], start=start,
              end=start + len(customer), selected=customer, by=meera)  # fmt: skip
    after = _of(reads.reviewer_idea(db, ref, meera, NOW), "Kavya")
    assert customer not in repr(after) and "••••" in after["own_words"][0]["text"]
    assert "••••" in next(p["text"] for p in after["parts"] if p["part"] == "summary")  # its other copy too
    done = db.execute(
        "SELECT actor, after->>'sharer_notified' AS told FROM audit_log WHERE entity = %s AND action = 'hide.desk_hidden'",
        (f"idea:{before['id']}",),
    ).fetchall()
    assert [(d["actor"], d["told"]) for d in done] == [(f"user:{meera}", "true")]

    # her notice opens the draft, which she reads read-only; the email's link is the same page
    (item,) = (
        i
        for i in inbox.items(db, merged["kavya"]["id"], now=NOW)["items"]
        if i["kind"] == "detail_hidden_by_desk"
    )
    assert item["actions"] == [
        {"label": "Open your idea", "style": "primary", "to": f"/share/{before['id']}"}
    ]
    row = db.execute(
        "SELECT * FROM notifications WHERE user_id = %s AND kind = 'detail_hidden_by_desk' AND channel = 'in_app'",
        (merged["kavya"]["id"],),
    ).fetchone()
    assert row is not None
    mail = render.email(db, dict(row), NOW)
    base = get_settings().app_base_url.rstrip("/")
    assert f'href="{base}/share/{before["id"]}"' in mail.html and customer not in mail.html + mail.text


def test_L_HIDE_rules_7_BLD_B295_the_right_to_hide_is_the_same_as_for_any_merged_idea(
    db: Conn, merged: dict[str, Any]
) -> None:
    """A reviewer whose own draft was merged in may not hide in it (`_refuse_own`), and the page offers them nothing:
    the lead idea is theirs too, by its credit."""
    from hide import desk_hide
    from hide.core import HideError

    ref, asha, customer = merged["lead"]["idea_id"], merged["asha"]["id"], merged["customer"]
    assert reads.reviewer_idea(db, ref, asha, NOW)["own"] is True
    assert reads.reviewer_idea(db, ref, merged["meera"]["id"], NOW)["own"] is False
    start = merged["text"].index(customer)
    with pytest.raises(HideError) as refused:
        desk_hide(db, merged["ashas"]["id"], source_kind="message", source_id=merged["ashas"]["message"], start=start,
                  end=start + len(customer), by=asha)  # fmt: skip
    assert (refused.value.status, refused.value.code) == (403, "forbidden")
