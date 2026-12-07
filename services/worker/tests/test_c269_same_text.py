"""BLD-C269, part 1 (L-HIDE.detect, L-HIDE.rules/1, DEC-103, non-negotiable 4; W-208, lane E's W-710): in one text, a name the
rules hide beside a detail is hidden at its other places in that text too. A name hides only in a sentence that has another
detail (rule 4), so in "Sunita Joshi called from 98…10. Sunita Joshi wants a refund." the second "Sunita Joshi" stayed
readable until the person's next save of the text, which looks for the name everywhere in it because the text hides it then
(`core.known_values`). A save now gives at once what the next save gives, and the next save gives nothing more.

No database: `find` with the assistant off, as the server runs. Made-up values only (non-negotiable 11)."""

from __future__ import annotations

import pytest

from hide import detect
from pii.detect import Directory, normalise_name

PHONE = "9876543210"
FOLIO = "1234567/89"


def _found(text: str, directory: Directory | None = None, **known: tuple[str, str]) -> list[detect.Found]:
    return detect.find(None, text, gatekeeper=False, directory=directory, known=known or None)


def _hidden(text: str, directory: Directory | None = None) -> list[tuple[str, str, int]]:
    return [(f.kind, f.value, f.start) for f in _found(text, directory)]


def _next_save(text: str, directory: Directory | None = None) -> list[tuple[str, str, int]]:
    """What the person's next save of the same words finds: what the first one hid is hidden wherever it stands, and of a
    name the rules found, the full names inside it, as `core.known_values` reads them from the rows."""
    known = {f.value: (f.kind, f.found_by) for f in _found(text, directory)}
    for value, hidden in list(known.items()):
        for name in detect.names_in(value) if hidden == ("name", "patterns") else ():
            known.setdefault(name, hidden)
    return [(f.kind, f.value, f.start) for f in _found(text, directory, **known)]


@pytest.fixture
def colleagues() -> Directory:
    names = ("Sanjay Menon", "Arjun Nair")
    return Directory(employee_names={normalise_name(n): f"user-{i}" for i, n in enumerate(names)}).compile()


def test_bld_c269_a_name_hidden_beside_a_phone_is_hidden_where_the_text_says_it_again() -> None:
    text = f"Sunita Joshi called from {PHONE}. Sunita Joshi wants a refund."
    found = _found(text)
    assert [(f.kind, f.value, f.start) for f in found] == [
        ("name", "Sunita Joshi", 0),
        ("phone", PHONE, 25),
        ("name", "Sunita Joshi", 37),
    ]
    # Found in the text itself, as the next save finds it: not a value carried from another text (BLD-C265).
    assert {(f.found_by, f.carried) for f in found} == {("patterns", False)}


def test_bld_c269_in_any_case_and_in_devanagari_as_the_next_save_finds_it() -> None:
    assert _hidden(f"Sunita Joshi called from {PHONE}. SUNITA JOSHI wants a refund.") == [
        ("name", "Sunita Joshi", 0),
        ("phone", PHONE, 25),
        ("name", "SUNITA JOSHI", 37),
    ]
    assert _hidden(f"Asha Verma called from {PHONE}. We had asha verma on the list.") == [
        ("name", "Asha Verma", 0),
        ("phone", PHONE, 23),
        ("name", "asha verma", 42),
    ]
    assert _hidden(f"सुनीता जोशी ने {PHONE} से फोन किया। सुनीता जोशी को रिफंड चाहिए।") == [
        ("name", "सुनीता जोशी", 0),
        ("phone", PHONE, 15),
        ("name", "सुनीता जोशी", 39),
    ]


def test_bld_c269_the_full_name_inside_a_longer_one_is_hidden_where_it_is_said_alone() -> None:
    """The name model reads "Jaipur Sunita Joshi" as one name; the text says "Sunita Joshi" again (BLD-C272, `names_in`)."""
    text = f"Jaipur Sunita Joshi {PHONE} called. We told Sunita Joshi to wait."
    assert _hidden(text) == [
        ("name", "Jaipur Sunita Joshi", 0),
        ("phone", PHONE, 20),
        ("name", "Sunita Joshi", 47),
    ]


def test_bld_c269_a_name_beside_the_one_said_again_is_hidden_as_the_next_save_hides_it() -> None:
    """The name said again is a hidden detail in its own sentence, so a customer beside it is hidden there (rule 4), and where
    that one is said again too, as saving the text again and again would hide them."""
    text = f"Sunita Joshi called from {PHONE}. Sunita Joshi met Ravi Sharma. Ravi Sharma rang twice."
    assert _hidden(text) == [
        ("name", "Sunita Joshi", 0),
        ("phone", PHONE, 25),
        ("name", "Sunita Joshi", 37),
        ("name", "Ravi Sharma", 54),
        ("name", "Ravi Sharma", 67),
    ]


TEXTS = [
    f"Sunita Joshi called from {PHONE}. Sunita Joshi wants a refund.",
    f"Sunita Joshi called from {PHONE}. SUNITA JOSHI wants a refund.",
    f"Jaipur Sunita Joshi {PHONE} called. We told Sunita Joshi to wait.",
    f"Sunita Joshi called from {PHONE}. Sunita Joshi met Ravi Sharma. Ravi Sharma rang twice.",
    f"Folio {FOLIO} belongs to Meena Iyer.\nMeena Iyer asked twice.\nMeena Iyer is waiting.",
    f"सुनीता जोशी ने {PHONE} से फोन किया। सुनीता जोशी को रिफंड चाहिए।",
    f"Asha called from {PHONE}. Asha wants a refund.",
]


@pytest.mark.parametrize("text", TEXTS)
def test_bld_c269_a_save_hides_at_once_what_the_next_save_of_the_same_words_hides(text: str) -> None:
    assert _hidden(text) == _next_save(text)


def test_bld_c269_half_a_name_said_alone_stays_as_before() -> None:
    """Only the value and the full names in it are looked for, never a first name alone (BLD-C265's known limits)."""
    text = f"Sunita Joshi called from {PHONE}. Sunita wants a refund."
    assert _hidden(text) == [("name", "Sunita Joshi", 0), ("phone", PHONE, 25)]


def test_bld_c269_a_colleague_beside_the_name_said_again_stays_readable(colleagues: Directory) -> None:
    text = f"Sunita Joshi called from {PHONE}. Sunita Joshi and Sanjay Menon want a refund."
    values = [value for _, value, _ in _hidden(text, colleagues)]
    assert not any("Sanjay" in v or "Menon" in v for v in values)


def test_bld_c269_a_name_hidden_without_a_detail_beside_it_is_not_looked_for() -> None:
    """Nothing hides with no detail in the text: the rule starts only from a name hidden beside one."""
    assert _hidden("Sunita Joshi called. Sunita Joshi wants a refund.") == []
