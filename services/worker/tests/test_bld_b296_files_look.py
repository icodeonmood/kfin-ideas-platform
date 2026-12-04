"""BLD-B296 (non-negotiable 4, DEC-107, L-HIDE.rules/7): when a value is hidden on an idea, the idea's checked files
close at once, then each is read for what is hidden and opens again when nothing is in it. These are the parts that need
no database: where a value is in a file's text, what the rows say while a file is only being looked at, and who gets one.
The whole of it is in test_bld_b296_files_look_db.py. Synthetic people, files and values only (non-negotiable 11)."""

from __future__ import annotations

import random
from typing import Any

import pytest

from attachments import files as F
from attachments import look
from attachments.files import Viewer, rights
from desk.store import CUSTOMER_DETAIL, closed_to_look, has_detail, state_shown
from hide import detect
from hide import files as hide_files
from ideapage import sharer
from tests.test_bld_b297_convo_found_files import _get
from tests.test_bld_b297_convo_found_files import _row as found_row

LOOKING = {"type": "pdf", "result": "clean", "found": [], "gatekeeper": "ran", "ocr": False,
           "look": {"was": "checked", "at": "2026-12-04T10:00:00+00:00"}}  # fmt: skip


def _looked_at(**over: Any) -> dict[str, Any]:
    """A checked file of Kavya's, closed only until it has been looked at."""
    return found_row(
        CUSTOMER_DETAIL, checks={**LOOKING, **over.pop("checks", {})}, name="returns.pdf", **over
    )


# ---- what the rows say ---------------------------------------------------------------------------------------------


def test_a_file_only_being_looked_at_has_no_detail_and_says_the_state_it_had() -> None:
    f = _looked_at()
    assert closed_to_look(f) and not has_detail(f) and state_shown(f) == "checked"
    blacked_out = _looked_at(checks={"look": {"was": "hidden_checked", "at": "2026-12-04T10:00:00+00:00"}})
    assert state_shown(blacked_out) == "hidden_checked"


@pytest.mark.parametrize("file_state", ["checked", "hidden_checked", "checking", "infected", "ok", None])
def test_any_other_file_says_its_own_state(file_state: str | None) -> None:
    f = found_row(file_state, checks={"result": "clean"})
    assert not closed_to_look(f) and not has_detail(f) and state_shown(f) == file_state


@pytest.mark.parametrize("checks", [None, {}, {"found": [{"kind": "phone", "page": 2}]}])
def test_a_found_file_has_a_detail_whatever_its_record(checks: dict[str, Any] | None) -> None:
    f = found_row(CUSTOMER_DETAIL, checks=checks)
    assert has_detail(f) and not closed_to_look(f) and state_shown(f) == CUSTOMER_DETAIL


@pytest.mark.parametrize("of", ["message", "answer"])
def test_in_the_conversation_the_desk_and_whoever_added_it_read_it_as_before(of: str) -> None:
    for who in ("desk", "committee", "adder"):
        [f] = _get(who, _looked_at(), of=of)
        assert f["state"] == "checked" and f["view_url"] == "/api/files/ATT-2026-000931/view", who
        assert "customer_detail" not in f and "problem" not in f, who
    for who in ("crew", "sharer", "build", "mentioned", "admin"):
        assert _get(who, _looked_at(), of=of) == [], who


def test_on_the_ideas_page_only_the_person_who_added_it_can_still_open_it() -> None:
    row = {**_looked_at(), "link_scope": None}
    mine = sharer._file(row, row["uploaded_by_code"])
    assert (mine["state"], mine["state_label"]) == ("checked", "Checked") and mine["view_url"]
    assert "problem" not in mine
    for code in ("CTR-11aa22", None):  # a co-sharer: never "Personal details found", which nobody has found
        theirs = sharer._file(row, code)
        assert (theirs["state"], theirs["state_label"]) == ("checking", "Checking"), code
        assert "view_url" not in theirs and "problem" not in theirs, code
    found = {**found_row(), "link_scope": None}
    assert sharer._file(found, found["uploaded_by_code"])["state_label"] == "Personal details found"


def test_who_opens_it_goes_by_the_state_it_is_in_never_by_what_its_row_says() -> None:
    f = _looked_at()
    for viewer, opens in (
        (Viewer(uploader=True), True), (Viewer(desk=True), True), (Viewer(crew=True), False),
        (Viewer(sharer=True, lead=True), False), (Viewer(), False),
    ):  # fmt: skip
        for conversation in (False, True):
            state = F.effective_state(f)
            got = rights(
                state, "file", draft=False, answer_unsent=False, viewer=viewer, conversation=conversation
            )
            assert got == (opens, opens), (viewer, conversation)


# ---- where a value is in a file's text -----------------------------------------------------------------------------

PIECES = [
    ("page 1", "Calls double on Mondays at the branch."),
    ("page 2", "REKHA  SHARMA called twice. Ask Rekha Sharma for the form."),
    ("page 3", ""),
    ("page 4 comment", "Rekha Sharmaji is someone else."),
    ("sheet Returns, B7", "98765 43210"),
]


def test_a_value_is_found_on_its_page_as_whole_words_in_any_case() -> None:
    pages = hide_files.finder(PIECES)
    assert pages("Rekha Sharma") == [2, 2]
    assert pages("Calls double") == [1]
    assert pages("9876543210") == [None]  # a cell is not a page
    assert pages("Sharm") == [] and pages("Vikram Rao") == []


def test_a_file_with_no_text_has_nothing_in_it() -> None:
    assert hide_files.finder([])("Rekha Sharma") == []
    assert hide_files.finder([("page 1", "  ")])("Rekha Sharma") == []


# As hidden, then ways to write it in a file. "I" has four forms when case is left out.
WRITTEN = {
    "Rekha Sharma": [
        "REKHA  sharma",
        "rekha\nSharma",
        "Rekha\u00a0Sharma",
        "Rekha Sharmaji",
        "Rekha  K Sharma",
    ],
    "Meena\n \u00a0Patil": ["meena patil", "MEENA\u2003Patil", "Meena\u3000\r\nPatil", "MeenaPatil"],
    "Sunita Iyer": ["SUN\u0130TA IYER", "sun\u0131ta \u0131yer", "Sunita\tIyer"],
    "stra\u00dfe": ["STRASSE", "STRA\u1e9eE", "stra\u00dfe"],
    "सुनीता जोशी": ["सुनीता  जोशी", "सुनीता जोशी,", "सुनीता जोशीजी"],
    "D'Souza-Rao": ["d'souza-rao", "D'Souza Rao"],
    "9876543210": [
        "98765 43210",
        "९८७६५४३२१०",
        "९८७६५ ४३२१०",
        "no9876543210",
        "98765-432\n10",
        "19876543210",
    ],
    "९८७६५ ४३२१०": ["9876543210", "98765 43210", "९८७६५ ४३२१०"],
    "1234567/89": ["1234567 / 89", "12345 67/89", "१२३४५६७/८९", "1234567/891"],
    "+91 98765 43210": ["+919876543210", "+ 91-98765-43210", "919876543210"],
    "+91-98111\n22233": ["+91 98111 22233", "+919811122233", "+९१ ९८१११ २२२३३"],
    "7654321\u00a0/\t12": ["7654321/12", "7654321 /12", "76543-21/1\n2"],
    "4417": ["4417", "४४१७", "44 17"],
}


def test_the_quick_look_never_rules_out_a_value_that_is_there() -> None:
    """Lane A's read: a file is read for every value hidden on its idea, and an idea with a list of customers has thousands.
    So the text is made ready once, and most values are ruled out by one plain search."""
    rnd = random.Random(296)
    ways = [w for written in WRITTEN.values() for w in written] + list(WRITTEN)
    there = 0
    for _ in range(300):
        text = rnd.choice([" ", ", ", "\n"]).join(
            rnd.sample(ways, 4) + rnd.sample(["and", "•••• 10", "फोन"], 2)
        )
        may_be, pages = detect.quick_look(text), hide_files.finder([("page 1", text)])
        for value in WRITTEN:
            places = detect.value_places(text, value)
            assert may_be(value) or not places, (value, text)
            assert len(pages(value)) == len(places)
            there += bool(places)
    assert there > 500
    assert not detect.quick_look("Rekha")("") and not detect.quick_look("")("Rekha")


def test_only_the_values_that_may_be_in_the_file_are_looked_for_in_full(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []
    places = detect.value_places

    def spied(text: str, value: str, **kw: Any) -> list[tuple[int, int]]:
        asked.append(value)
        return places(text, value, **kw)

    monkeypatch.setattr(detect, "value_places", spied)
    pages = hide_files.finder(PIECES)
    hidden = [f"Rekha {n}" for n in ("Verma", "Iyer", "Rao")] + [str(9_000_000_000 + n) for n in range(500)]
    assert [v for v in [*hidden, "Rekha Sharma", "9876543210"] if pages(v)] == ["Rekha Sharma", "9876543210"]
    assert asked == ["Rekha Sharma", "9876543210"]


def test_a_file_is_read_again_as_the_type_its_check_found() -> None:
    def kind(type_: str | None, data: bytes = b"", name: str = "notes") -> str:
        return look.kind_of({"checks": {"type": type_} if type_ else None, "name": name}, data)

    assert [kind(t) for t in ("pdf", "png", "csv", "md", "html")] == ["pdf", "png", "csv", "md", "html"]
    # a Word, Excel or PowerPoint file and a ZIP are read from their directory, as the check read them
    assert {kind(t) for t in ("docx", "xlsx", "pptx", "zip")} == {"container"}
    assert kind(None, b"%PDF-1.7\n") == "pdf" and kind(None, b"# Notes\n", "notes.md") == "md"  # an older row
    assert kind(None, b"\x00\x01") == ""


def test_the_job_and_its_last_try_are_registered() -> None:
    from jobs import handlers  # noqa: F401 (registers the job types)
    from jobs.runner import DEAD_HANDLERS, HANDLERS

    assert F.LOOK_JOB == "file.look" and F.LOOK_JOB in HANDLERS and F.LOOK_JOB in DEAD_HANDLERS


def test_BLD_B296_a_file_is_read_for_the_names_a_new_file_would_be(monkeypatch: pytest.MonkeyPatch) -> None:
    """Everything hidden on the idea, without the words only the rules took for a name ("Groww" beside a number)."""
    from hide.desk import HiddenNow, HiddenValue

    every = (
        HiddenValue("name", "Groww", "patterns", False),
        HiddenValue("name", "Groww desk", "patterns", True),  # someone chose to hide it
        HiddenValue("name", "Groww app", "gatekeeper", False),
        HiddenValue("name", "Asha Verma", "patterns", False),
        HiddenValue("folio", "1234567/89", "patterns", False),
    )
    monkeypatch.setattr(look.hide_desk, "hidden_now", lambda *_: HiddenNow(every, 0))
    assert look._sought(None, "idea") == list(every[1:])  # type: ignore[arg-type]
