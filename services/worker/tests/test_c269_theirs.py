"""BLD-C269, part 2, limit (c) of part 1 (L-HIDE.detect, L-HIDE.rules/1, DEC-103, non-negotiable 4; lane E's W-716, W-718,
W-727): a name only the rules found is never looked for inside a client's or a colleague's name, at the next save of the same
words either, nor in another text the value is carried into (BLD-C265).

Part 1 hides a name where its text says it again, but not inside "Aditya Birla Sun Life" (a client) or "Meera Kulkarni" (a
colleague): `_said_again` leaves out `theirs`. The next save found the value there all the same, because it looks for every
value its text hides wherever it stands (`known_finds`), and so did a later text it was carried into (`carried_finds`). Lane
A: 142 client and 12 colleague texts of 9,298 were read one way at the first save and another at the next.

A value someone chose to hide, with "Hide it" or the desk's "Hide this", stays hidden everywhere, inside such a name too: the
sweeps put it there (BLD-C264, BLD-C287), and the next save keeps what they made. What the assistant found is as it was.

No database: `find` with the assistant off, as the server runs. Made-up values only (non-negotiable 11)."""

from __future__ import annotations

import pytest

from hide import detect
from pii.detect import Directory, normalise_name
from tests.test_c269_same_text import FOLIO, PHONE, _hidden, _next_save

CLIENT_TEXT = f"Aditya Birla Sun Life folio {FOLIO} for Aditya Birla. Aditya Birla called again."
COLLEAGUE_TEXT = f"Meera called from {PHONE}. Meera Kulkarni from our team called her back."


@pytest.fixture
def clients() -> Directory:
    return Directory(
        clients={"Aditya Birla Sun Life": "CLIENT_AMC"}, never_person={"aditya birla sun life"}
    ).compile()


@pytest.fixture
def colleagues() -> Directory:
    names = ("Meera Kulkarni", "Sanjay Menon")
    return Directory(employee_names={normalise_name(n): f"user-{i}" for i, n in enumerate(names)}).compile()


def _carried(
    text: str, directory: Directory, value: str, found_by: str = "patterns"
) -> list[tuple[str, str, int]]:
    """What a text hides when `value` was hidden in the person's other text on the idea (BLD-C265)."""
    found = detect.find(
        None, text, gatekeeper=False, directory=directory, carried={value: ("name", found_by)}
    )
    return [(f.kind, f.value, f.start) for f in found]


def _known(text: str, directory: Directory, value: str, found_by: str) -> list[tuple[str, str, int]]:
    found = detect.find(None, text, gatekeeper=False, directory=directory, known={value: ("name", found_by)})
    return [(f.kind, f.value, f.start) for f in found]


def test_bld_c269_the_next_save_leaves_a_clients_name_as_the_first_save_does(clients: Directory) -> None:
    assert _hidden(CLIENT_TEXT, clients) == [
        ("folio", FOLIO, 28),
        ("name", "Aditya Birla", 43),
        ("name", "Aditya Birla", 57),
    ]
    assert _next_save(CLIENT_TEXT, clients) == _hidden(CLIENT_TEXT, clients)


def test_bld_c269_the_next_save_leaves_a_colleagues_name_as_the_first_save_does(
    colleagues: Directory,
) -> None:
    assert _hidden(COLLEAGUE_TEXT, colleagues) == [("name", "Meera", 0), ("phone", PHONE, 18)]
    assert _next_save(COLLEAGUE_TEXT, colleagues) == _hidden(COLLEAGUE_TEXT, colleagues)


def test_bld_c269_a_name_carried_from_another_text_is_not_looked_for_in_a_clients_name(
    clients: Directory,
) -> None:
    """The customer is hidden where the text names them, and the client's name stays the client's."""
    text = "Aditya Birla Sun Life sent the statement to Aditya Birla."
    assert _carried(text, clients, "Aditya Birla") == [("name", "Aditya Birla", 44)]
    assert _carried("Aditya Birla Sun Life sent the statement.", clients, "Aditya Birla") == []


def test_bld_c269_a_name_carried_from_another_text_is_not_looked_for_in_a_colleagues_name(
    colleagues: Directory,
) -> None:
    text = "Meera Kulkarni from our team will call Meera."
    assert _carried(text, colleagues, "Meera") == [("name", "Meera", 39)]


@pytest.mark.parametrize("found_by", ["reviewer", "gatekeeper"])
def test_bld_c269_what_the_desk_or_the_assistant_found_is_looked_for_as_before(
    clients: Directory, found_by: str
) -> None:
    """Guard, the same before and after: the desk's value and the assistant's are found inside the client's name, as the desk's
    sweep and the assistant's own read find them (BLD-C264, BLD-C277)."""
    text = "Aditya Birla Sun Life sent the statement to Aditya Birla."
    assert _known(text, clients, "Aditya Birla", found_by) == [
        ("name", "Aditya Birla", 0),
        ("name", "Aditya Birla", 44),
    ]
