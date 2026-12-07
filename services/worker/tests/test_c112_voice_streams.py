"""BLD-C112 (DEC-108 (1), (2); L-DRAFT.voice; J-SHARE/3 "By voice"; J-RESUME/1): drafts by voice, streamed through
the worker. The logic runs against an in-memory store and the fake or a local fake Sarvam, so no stack is needed;
the SQL itself is covered by the stack tests at the end (marked stack)."""

from __future__ import annotations

import io
from collections.abc import Iterator
from typing import Any, ClassVar

import httpx
import pytest

from core.config import get_settings
from core.crypto import decrypt_bytes, decrypt_json
from gateway import sarvam, speech
from speech import drafts
from tests.sarvam_fakes import FakeSarvamWs, MeterConn, configure, ws_server
from voice.service import Limits

IDEA = "11111111-2222-4333-8444-555555555555"
ME = "CTR-a1b2c3"
PAN = "ABCPE1234F"  # synthetic
SECOND = bytes(drafts.BYTES_PER_SECOND)


class MemStore(drafts.Store):
    """The Store's contract, in memory."""

    rows: ClassVar[dict[str, dict[str, Any]]] = {}
    ideas: ClassVar[dict[str, tuple[str, str]]] = {}
    this_hour: int = 0

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def owned_draft(self, idea_uuid: str, by_code: str) -> str:
        found = self.ideas.get(idea_uuid)
        if found is None or found[1] != by_code:
            return "not_found"
        return "draft" if found[0] == "draft" else "not_a_draft"

    def begin(self, stream_id: str, idea_uuid: str, by_code: str, per_hour: int) -> bool:
        if MemStore.this_hour >= per_hour:
            return False
        MemStore.this_hour += 1
        self.rows[stream_id] = {
            "id": stream_id, "idea_uuid": idea_uuid, "by_code": by_code, "state": "live", "failure": None,
            "ended_by": None, "speech_seconds": 0, "chunk_count": 0, "lang": None, "own_words_sealed": None,
            "masked_encrypted": None, "text_en_encrypted": None, "translated": None, "spans": [],
            "hidden_count": 0, "handed_at": None,
        }  # fmt: skip
        return True

    def live_of(self, by_code: str) -> list[str]:
        return [k for k, r in self.rows.items() if r["by_code"] == by_code and r["state"] == "live"]

    def row(self, stream_id: str) -> dict[str, Any] | None:
        return dict(self.rows[stream_id]) if stream_id in self.rows else None

    def done(self, stream_id: str, v: dict[str, Any]) -> None:
        r = self.rows[stream_id]
        if r["state"] != "live":
            return
        r.update(
            state="done", ended_by=v["ended_by"], speech_seconds=v["seconds"], chunk_count=v["chunks"],
            lang=v["lang"], own_words_sealed=v["own_words_sealed"], masked_encrypted=v["masked_encrypted"],
            text_en_encrypted=v["text_en_encrypted"], translated=v["translated"], spans=v["spans"],
            hidden_count=v["hidden_count"], failure=v.get("failure"),
        )  # fmt: skip

    def failed(self, stream_id: str, code: str, ended_by: str | None, seconds: float, chunks: int) -> None:
        r = self.rows[stream_id]
        if r["state"] == "live":
            r.update(
                state="failed", failure=code, ended_by=ended_by, speech_seconds=seconds, chunk_count=chunks
            )

    def handed(self, stream_id: str) -> None:
        self.rows[stream_id].update(
            handed_at="now", own_words_sealed=None, masked_encrypted=None, text_en_encrypted=None
        )


class Clock:
    t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    monkeypatch.setenv("VAULT_ENCRYPTION_KEY", "t" * 40)  # synthetic, tests only
    configure(monkeypatch, SPEECH_MODE="fake")
    MemStore.rows, MemStore.ideas, MemStore.this_hour = {}, {IDEA: ("draft", ME)}, 0
    switches = {"capture.voice": True}
    refer: dict[str, str | None] = {"value": None}
    clock = Clock()
    monkeypatch.setattr(drafts, "_store", MemStore)
    monkeypatch.setattr(drafts, "_clock", clock)
    monkeypatch.setattr(drafts, "_ensure_reaper", lambda: None)
    monkeypatch.setattr(drafts.killswitch, "is_on", lambda name, conn=None: switches.get(name, False))
    monkeypatch.setattr(drafts.prefs, "refer_as", lambda conn, user_id: refer["value"])
    monkeypatch.setattr("voice.service.limits", lambda: Limits(max_waiting=3, max_per_hour=10))
    # MeterConn has no vault and no users table, so here the English copy's words go untagged (no sentence in this
    # file holds a name); test_c200_speech_tags.py tags them for real, against a migrated test database (BLD-C200).
    monkeypatch.setattr(sarvam, "tag_for_service", lambda text, **k: sarvam.Outgoing(text=text, tags={}))
    drafts._live.clear()
    yield {"switches": switches, "refer": refer, "clock": clock, "conn": MeterConn()}
    drafts._live.clear()
    monkeypatch.setattr(sarvam, "_transport", None)
    get_settings.cache_clear()


def say(words: str) -> bytes:
    pcm = speech.FAKE_MARKER + words.encode() + b"\0"
    return pcm + bytes(len(pcm) % 2)


def started(conn: Any) -> str:
    return str(drafts.start(conn, idea_uuid=IDEA, by_code=ME, user_id="u-1")["id"])


def test_BLD_C112_a_note_streams_and_ends_with_own_words_and_a_masked_copy(env: dict[str, Any]) -> None:
    conn = env["conn"]
    body = drafts.start(conn, idea_uuid=IDEA, by_code=ME, user_id="u-1")
    assert body["encoding"] == "pcm_s16le" and body["sample_rate"] == 16000 and body["max_seconds"] == 180
    sid = body["id"]
    first = drafts.chunk(
        conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=say(f"Investor PAN {PAN} redemption stuck")
    )
    assert first["state"] == "live" and PAN in first["text"]  # the person's own words, to them alone
    assert first["spans"] == [{"start": 13, "end": 23, "kind": "pan"}]
    done = drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert done["state"] == "done" and done["text"] == f"Investor PAN {PAN} redemption stuck"
    # DEC-169 (BLD-C286): Sarvam hears a draft's note in English, so no English copy is made and nothing is translated
    assert done["text_en"] is None and done["translated"] is False and done["hidden_count"] == 1
    row = MemStore.rows[sid]
    assert (
        decrypt_bytes(row["own_words_sealed"], f"voice_streams.own_words:{sid}", kind="vault").decode()
        == done["text"]
    )
    masked = decrypt_json(row["masked_encrypted"], f"voice_streams.masked:{sid}")["text"]
    assert PAN not in masked and "••••4F" in masked
    assert conn.calls[-1]["call"] == "stt_stream" and conn.calls[-1]["ref_id"] == sid


def test_BLD_C112_voice_to_message_hands_the_note_over_once(env: dict[str, Any]) -> None:
    conn = env["conn"]
    sid = started(conn)
    drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=say(f"Folio 12345678 PAN {PAN}"))
    drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert drafts.voice_to_message(conn, sid, idea_uuid=IDEA, by_code="CTR-other") is None
    msg = drafts.voice_to_message(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert msg is not None and msg.via == "voice" and msg.stream_id == sid
    assert (
        PAN in msg.text and PAN not in msg.text_masked and msg.text_en is None  # no copy (DEC-169, BLD-C286)
    )
    assert MemStore.rows[sid]["own_words_sealed"] is None  # the held copies went with the hand-over
    assert drafts.voice_to_message(conn, sid, idea_uuid=IDEA, by_code=ME) is None
    assert drafts.status(conn, sid, idea_uuid=IDEA, by_code=ME)["state"] == "handed"


def test_BLD_C112_chunks_are_numbered_retries_are_not_sent_twice(env: dict[str, Any]) -> None:
    conn = env["conn"]
    sid = started(conn)
    drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=SECOND)
    again = drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=SECOND)
    assert again["next_seq"] == 1 and again["seconds"] == 1.0  # counted once
    with pytest.raises(drafts.VoiceRefused) as exc:
        drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=3, data=SECOND)
    assert (exc.value.status, exc.value.code, exc.value.body) == (409, "chunk_out_of_order", {"next_seq": 1})


@pytest.mark.parametrize(
    ("data", "status", "code"),
    [
        (b"", 400, "chunk_empty"),
        (bytes(3), 400, "not_pcm"),
        (bytes(drafts.MAX_CHUNK_BYTES + 2), 413, "chunk_too_large"),
    ],
)
def test_BLD_C112_a_chunk_must_be_pcm_and_about_a_second(
    env: dict[str, Any], data: bytes, status: int, code: str
) -> None:
    sid = started(env["conn"])
    with pytest.raises(drafts.VoiceRefused) as exc:
        drafts.chunk(env["conn"], sid, idea_uuid=IDEA, by_code=ME, seq=0, data=data)
    assert (exc.value.status, exc.value.code) == (status, code)


def test_BLD_C112_three_minutes_is_counted_from_the_bytes_and_ends_the_note(env: dict[str, Any]) -> None:
    conn = env["conn"]
    sid = started(conn)
    live = drafts._live[sid]
    two = SECOND * 2
    seq = 0
    body: dict[str, Any] = {}
    while body.get("state") != "failed" and body.get("state") != "done":
        body = drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=seq, data=two)
        seq += 1
    assert live.bytes == 180 * drafts.BYTES_PER_SECOND  # nothing past the cap was relayed
    assert body["ended_by"] == "limit" and sid not in drafts._live


@pytest.mark.parametrize(
    ("idea", "by", "status", "code"),
    [(IDEA, "CTR-other", 404, "not_found"), ("99999999-2222-4333-8444-555555555555", ME, 404, "not_found")],
)
def test_BLD_C112_only_the_sharer_on_their_own_draft(
    env: dict[str, Any], idea: str, by: str, status: int, code: str
) -> None:
    with pytest.raises(drafts.VoiceRefused) as exc:
        drafts.start(env["conn"], idea_uuid=idea, by_code=by)
    assert (exc.value.status, exc.value.code) == (status, code)


def test_BLD_C112_a_sent_idea_is_not_a_draft(env: dict[str, Any]) -> None:
    MemStore.ideas[IDEA] = ("with_review_desk", ME)
    with pytest.raises(drafts.VoiceRefused) as exc:
        drafts.start(env["conn"], idea_uuid=IDEA, by_code=ME)
    assert (exc.value.status, exc.value.code) == (409, "not_a_draft")


def test_BLD_C112_capture_voice_off_and_the_hourly_limit_refuse_a_start(env: dict[str, Any]) -> None:
    env["switches"]["capture.voice"] = False
    with pytest.raises(drafts.VoiceRefused) as exc:
        started(env["conn"])
    assert (exc.value.status, exc.value.code) == (503, "voice_paused")
    env["switches"]["capture.voice"] = True
    MemStore.this_hour = 10
    with pytest.raises(drafts.VoiceRefused) as exc:
        started(env["conn"])
    assert (exc.value.status, exc.value.code) == (429, "too_many_this_hour")


def test_BLD_C112_switched_off_mid_note_ends_it_and_keeps_the_words(env: dict[str, Any]) -> None:
    conn = env["conn"]
    sid = started(conn)
    drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=say("Forms typed twice"))
    env["switches"]["capture.voice"] = False
    with pytest.raises(drafts.VoiceRefused) as exc:
        drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=1, data=SECOND)
    assert exc.value.status == 503 and exc.value.code == "voice_paused"
    assert exc.value.body["state"] == "done" and exc.value.body["ended_by"] == "paused"
    assert exc.value.body["text"] == "Forms typed twice"


def test_BLD_C112_a_person_who_leaves_keeps_what_was_heard(env: dict[str, Any]) -> None:
    conn = env["conn"]
    sid = started(conn)
    drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=say("Started on the phone"))
    env["clock"].t += drafts.IDLE_S - 1
    assert drafts.reap(conn) == 0
    env["clock"].t += 1
    assert drafts.reap(conn) == 1  # J-RESUME/1: the tab closed or the signal dropped
    view = drafts.status(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert view["state"] == "done" and view["ended_by"] == "idle" and view["text"] == "Started on the phone"


def test_BLD_C112_a_new_start_ends_the_persons_other_live_note(env: dict[str, Any]) -> None:
    conn = env["conn"]
    first = started(conn)
    drafts.chunk(conn, first, idea_uuid=IDEA, by_code=ME, seq=0, data=say("On the laptop"))
    second = started(conn)
    assert first not in drafts._live and second in drafts._live
    assert MemStore.rows[first]["ended_by"] == "replaced" and MemStore.rows[first]["state"] == "done"


def test_BLD_C112_ending_twice_gives_the_same_answer_and_nothing_heard_fails(env: dict[str, Any]) -> None:
    conn = env["conn"]
    sid = started(conn)
    drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=SECOND)
    first = drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert first == {"id": sid, "state": "failed", "failure": "nothing_heard", "ended_by": "person"}
    assert drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME) == first


def test_BLD_C112_a_stream_lost_to_a_restart_says_so(env: dict[str, Any]) -> None:
    conn = env["conn"]
    sid = started(conn)
    drafts._live.clear()  # the worker restarted
    with pytest.raises(drafts.VoiceRefused) as exc:
        drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=SECOND)
    assert (exc.value.status, exc.value.code) == (410, "stream_lost")


def test_BLD_C286_DEC_169_L_DRAFT_voice_through_sarvam_a_drafts_note_is_heard_in_english_and_nothing_is_translated(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch, captured_logs: io.StringIO
) -> None:
    configure(monkeypatch, SPEECH_MODE="sarvam")
    sent: list[httpx.Request] = []

    def refuse(request: httpx.Request) -> httpx.Response:  # any HTTP call (translate) is seen and refused
        sent.append(request)
        return httpx.Response(500)

    monkeypatch.setattr(sarvam, "_transport", httpx.MockTransport(refuse))
    conn = env["conn"]
    english = f"The investor PAN {PAN} is typed twice."  # what translate mode hands back (synthetic)
    with ws_server(monkeypatch, FakeSarvamWs(heard=english)) as fake:
        sid = started(conn)
        drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=SECOND)
        drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=1, data=SECOND)
        done = drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert bytes(fake.audio) == SECOND * 2  # relayed as is
    assert len(fake.paths) == 1 and "mode=translate" in fake.paths[0] and "mode=codemix" not in fake.paths[0]
    # What Sarvam heard is the person's words, in English; the language they spoke is kept for the summary.
    assert (done["text"], done["lang"], done["language"]) == (english, "hi-IN", "Hindi")
    assert done["summary"] == "Voice message, 2 seconds, in Hindi"
    assert (done["text_en"], done["translated"], done["translation_failure"]) == (None, False, None)
    assert sent == []  # no text went to any service: no mayura call, no copy
    assert [c["call"] for c in conn.calls] == ["stt_stream"] and conn.calls[0]["seconds"] == 2.0
    # Non-negotiables 2 and 4 hold in translate mode (DEC-108, DEC-103): the English words are masked as they
    # return, the masked copy is the only one kept for anyone else, and the unmasked words are sealed with the vault
    # key for the person alone.
    assert done["spans"] == [{"start": 17, "end": 27, "kind": "pan"}] and done["hidden_count"] == 1
    row = MemStore.rows[sid]
    masked = decrypt_json(row["masked_encrypted"], f"voice_streams.masked:{sid}")["text"]
    assert masked == "The investor PAN PAN ••••4F is typed twice."
    sealed = decrypt_bytes(row["own_words_sealed"], f"voice_streams.own_words:{sid}", kind="vault").decode()
    assert sealed == english
    with pytest.raises(drafts.VoiceRefused) as other:
        drafts.status(conn, sid, idea_uuid=IDEA, by_code="CTR-other")  # anyone else: not found
    assert other.value.status == 404
    msg = drafts.voice_to_message(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert msg is not None and msg.text == english and PAN not in msg.text_masked and msg.text_en is None
    assert PAN not in captured_logs.getvalue() and "typed twice" not in captured_logs.getvalue()


def test_BLD_C286_DEC_169_P20_a_drafts_note_in_another_language_never_reaches_the_english_copy_or_mayura(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """P20 (lane F, r9.1): the English copy sent a draft note's words to mayura masked by patterns, the tagger and
    the leak check, but before the gatekeeper. Translate mode removes that path: `_finish` never calls `_english`,
    and nothing calls `sarvam.translate`, even for a note heard in another language."""
    calls = {"_english": 0, "translate": 0}

    def english(*a: Any, **k: Any) -> Any:
        calls["_english"] += 1
        return None, None, None

    def translate(*a: Any, **k: Any) -> Any:
        calls["translate"] += 1
        raise AssertionError("no text goes to mayura")

    monkeypatch.setattr(drafts, "_english", english)
    monkeypatch.setattr(sarvam, "translate", translate)
    conn = env["conn"]
    sid = started(conn)
    drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=say("Form do baar type hota hai"))
    drafts._live[sid].stream._language = "hi-IN"  # heard as Hindi: the old path translated it
    done = drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert done["state"] == "done" and done["text"] == "Form do baar type hota hai"
    assert calls == {"_english": 0, "translate": 0}


def test_BLD_C286_DEC_169_an_answer_to_the_review_desk_keeps_codemix(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lane B's answers by voice (BLD-B276) open through `_open` with `english=False`: their own words as spoken."""
    configure(monkeypatch, SPEECH_MODE="sarvam")
    conn = env["conn"]
    with ws_server(monkeypatch, FakeSarvamWs(heard="Form do baar type hota hai")) as fake:
        sid = str(drafts._open(conn, idea_uuid=IDEA, by_code=ME, user_id=None, english=False)["id"])
        drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=SECOND)
        done = drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert len(fake.paths) == 1 and "mode=codemix" in fake.paths[0]
    assert done["text"] == "Form do baar type hota hai" and done["text_en"] is None


def test_BLD_C286_DEC_169_no_fallback_a_translate_stream_that_cannot_open_refuses_the_note(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lead's word (DEC-169): translate mode only. When it cannot open, the note is refused as any outage is;
    nothing opens a second stream in another mode."""
    configure(monkeypatch, SPEECH_MODE="sarvam")
    asked: list[dict[str, str]] = []

    def refused(path: str, params: dict[str, str]) -> Any:
        asked.append(dict(params))
        raise sarvam.SarvamFailed("hosted_unreachable")

    monkeypatch.setattr(sarvam, "_ws_open", refused)
    with pytest.raises(drafts.VoiceRefused) as exc:
        started(env["conn"])
    assert (exc.value.status, exc.value.code) == (502, "voice_unavailable")
    assert [a["mode"] for a in asked] == ["translate"]


def test_BLD_C112_english_needs_no_copy(env: dict[str, Any]) -> None:
    conn = env["conn"]
    sid = started(conn)
    drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=say(f"PAN {PAN} again"))
    done = drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME)
    assert (done["lang"], done["translated"], done["text_en"]) == ("en-IN", False, None)


def test_BLD_C112_summary_reads_like_the_ways_copy() -> None:
    assert drafts.summary(72, "te-IN") == "Voice message, 1 minute 12 seconds, in Telugu"
    assert drafts.summary(120, None) == "Voice message, 2 minutes"
    assert drafts.summary(1, "hi-IN") == "Voice message, 1 second, in Hindi"


def test_BLD_C116_the_notice_names_no_vendor_and_the_contract_is_pcm() -> None:
    assert drafts.NOTICE == (
        "Your voice note goes to an Indian speech service to turn it into text. You can check the text before you send it."
    )
    assert "sarvam" not in drafts.NOTICE.lower()
    c = drafts.chunk_contract()
    assert (c["encoding"], c["sample_rate"], c["channels"], c["max_chunk_bytes"]) == (
        "pcm_s16le",
        16000,
        1,
        64000,
    )


def test_BLD_C112_no_words_in_the_logs(env: dict[str, Any], captured_logs: io.StringIO) -> None:
    conn = env["conn"]
    sid = started(conn)
    drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=say(f"Secret PAN {PAN} words"))
    drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME)
    logged = captured_logs.getvalue()
    assert sid in logged and PAN not in logged and "Secret" not in logged


# ---- the SQL, against the running stack ---------------------------------------------------------------------


@pytest.mark.stack
def test_BLD_C112_the_store_against_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    from core.db import connect
    from tests.web import people

    configure(monkeypatch, SPEECH_MODE="fake")
    monkeypatch.setattr(drafts.killswitch, "is_on", lambda name, conn=None: True)
    with connect(autocommit=True) as db, people(db) as make:
        person = make()
        idea = db.execute(
            "INSERT INTO ideas (contributor_code, status) VALUES (%s, 'draft') RETURNING id",
            (person.contributor_code,),
        ).fetchone()
        idea_uuid = str(idea["id"])
        sid = str(
            drafts.start(db, idea_uuid=idea_uuid, by_code=person.contributor_code, user_id=person.user_id)[
                "id"
            ]
        )
        drafts.chunk(
            db, sid, idea_uuid=idea_uuid, by_code=person.contributor_code, seq=0, data=say(f"PAN {PAN}")
        )
        done = drafts.end(db, sid, idea_uuid=idea_uuid, by_code=person.contributor_code)
        assert done["state"] == "done" and PAN in done["text"]
        row = db.execute(
            "SELECT state, spans, hidden_count FROM voice_streams WHERE id = %s", (sid,)
        ).fetchone()
        assert row["state"] == "done" and row["hidden_count"] == 1
        msg = drafts.voice_to_message(db, sid, idea_uuid=idea_uuid, by_code=person.contributor_code)
        assert msg is not None and PAN not in msg.text_masked
        held = db.execute("SELECT own_words_sealed FROM voice_streams WHERE id = %s", (sid,)).fetchone()
        assert held["own_words_sealed"] is None


def test_BLD_C117_BLD_C286_a_distributors_arn_is_masked_and_nothing_goes_to_translation(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []

    def translate(text: str, **k: Any) -> sarvam.Translation:
        sarvam.check_masked(text)  # the gateway's leak check, as the real call runs it
        sent.append(text)
        return sarvam.Translation(text=text, source_language="hi-IN", translated=True)

    monkeypatch.setattr(sarvam, "translate", translate)
    conn = env["conn"]
    sid = started(conn)
    drafts.chunk(conn, sid, idea_uuid=IDEA, by_code=ME, seq=0, data=say("ARN-123456 wale distributor"))
    drafts._live[sid].stream._language = "hi-IN"
    done = drafts.end(conn, sid, idea_uuid=IDEA, by_code=ME)
    # DEC-169: a draft's note is heard in English, so nothing goes to translation and no copy is made; the ARN was
    # masked only for that call (a distributor's code is not a customer's detail, so the masked copy keeps it)
    assert sent == [] and done["text_en"] is None
    assert done["text"] == "ARN-123456 wale distributor"  # the person's own words keep it
