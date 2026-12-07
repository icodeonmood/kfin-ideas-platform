"""BLD-C269, part 2, item 175 (L-HIDE.detect, DEC-103, non-negotiable 4; lane E's W-735, W-736; lane A's T2, runs 47905866741
and 47907139859): from a customer's name of three words or more, the words after its last given name are looked for too,
when they are two or more, with only spaces between them, and the last is a surname we know. "Kumar Sharma" of "Ravi Kumar Sharma": our tables don't hold
"Kumar" as a given name, so to them it was no full name, and a text that said it alone stayed readable while the whole name
was hidden. `names_in` already did this where the middle word is a given name ("Mohan Sharma" of "Ravi Mohan Sharma").

For one person's name the last given name is the first, as lane A measured T2; reading from the last one keeps a value
that holds two people to the second one's words ("Ramesh Verma / Sunita Joshi" gives no "Verma / Sunita Joshi", pinned in
test_c272_name_alone.py). One word alone is never looked for ("Joshi" of "Ms Sunita Joshi"): it stands in colleagues' and
clients' names (lane A's T1). A colleague's name that ends the same way stays readable (limit (c), `theirs`).

No database: `names_in` and `find` with the assistant off, as the server runs. Made-up values only (non-negotiable 11)."""

from __future__ import annotations

import pytest

from hide import detect
from pii.detect import Directory, normalise_name
from tests.test_c269_same_text import PHONE, _hidden, _next_save


@pytest.mark.parametrize(
    ("name", "tail"),
    [
        ("Ravi Kumar Sharma", "Kumar Sharma"),
        ("Sunita Devi Joshi", "Devi Joshi"),
        ("Koteswara Rao Vemula", "Rao Vemula"),
        ("Ravi Kumar Sharma Rao", "Kumar Sharma Rao"),
        ("रवि कुमार शर्मा", "कुमार शर्मा"),
    ],
)
def test_bld_c269_the_words_after_the_last_given_name_are_among_the_names_in_it(name: str, tail: str) -> None:
    assert tail in detect.names_in(name)


@pytest.mark.parametrize(
    ("name", "word"),
    [("Ms Sunita Joshi", "Joshi"), ("Jaipur Sunita Joshi", "Joshi"), ("Ravi Kumar Branch", "Kumar Branch")],
)
def test_bld_c269_one_word_alone_or_a_tail_that_ends_in_no_surname_is_not(name: str, word: str) -> None:
    """Guard, the same before and after: one word alone (T1 is out), or "Branch", no surname."""
    assert word not in detect.names_in(name)


def test_bld_c269_the_tail_said_alone_is_hidden_where_the_text_says_it_again() -> None:
    text = f"Ravi Kumar Sharma called from {PHONE}. Kumar Sharma wants a refund."
    assert _hidden(text) == [
        ("name", "Ravi Kumar Sharma", 0),
        ("phone", PHONE, 30),
        ("name", "Kumar Sharma", 42),
    ]
    assert _next_save(text) == _hidden(text)


def test_bld_c269_a_colleague_whose_name_ends_the_same_way_stays_readable() -> None:
    """Guard, the same before and after: the colleague "Anil Kumar Sharma" (limit (c), `theirs`)."""
    staff = Directory(employee_names={normalise_name("Anil Kumar Sharma"): "user-1"}).compile()
    text = f"Ravi Kumar Sharma called from {PHONE}. Anil Kumar Sharma from ops will call."
    assert _hidden(text, staff) == [("name", "Ravi Kumar Sharma", 0), ("phone", PHONE, 30)]
    assert _next_save(text, staff) == _hidden(text, staff)
