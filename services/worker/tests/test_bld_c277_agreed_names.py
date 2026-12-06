"""BLD-C277 (L-HIDE.detect): which part of a name the rules hid the assistant's quote covers too, and what is then looked for in
the idea's other texts. The rest is in `test_bld_c277_agreed_names_db.py`. Made-up names only."""

from __future__ import annotations

import pytest

from hide.core import agreed_values, holding
from hide.detect import Found, also_quoted


def _part(text: str, name: str, quote: str) -> str | None:
    def found(value: str, by: str) -> Found:
        at = text.index(value)
        return Found(at, at + len(value), "name", value, by)

    return also_quoted(found(name, "patterns"), found(quote, "gatekeeper"))


@pytest.mark.parametrize(
    ("quote", "part"),
    [
        ("Sunita Joshi", "Sunita Joshi"),
        ("Joshi", "Joshi"),
        ("Mrs Sunita Joshi", "Sunita Joshi"),
        ("Sunita Joshi called", "Sunita Joshi"),
        ("customer Mrs Sunita Joshi called twice", "Sunita Joshi"),
        # About more than the name: what is left of the quote is a detail of its own.
        ("Sunita Joshi called twice from 12 Lake View Road", None),
        ("Jaipur customer Mrs Sunita Joshi", None),
        ("12 Lake View Road", None),
    ],
)
def test_bld_c277_the_part_of_the_name_that_the_quote_covers(quote: str, part: str | None) -> None:
    text = "The Jaipur customer Mrs Sunita Joshi called twice from 12 Lake View Road."
    assert _part(text, "Sunita Joshi", quote) == part


def test_bld_c277_a_quote_that_runs_over_the_end_of_the_name() -> None:
    text = "Jaipur Kiran Raxqzv folio 1234567/89"
    assert _part(text, "Jaipur Kiran", "Kiran Raxqzv") == "Kiran"


@pytest.mark.parametrize(
    ("whole", "quote", "values"),
    [
        ("Sunita Joshi", "Sunita Joshi", ("Sunita Joshi",)),
        ("Sunita Joshi", "Joshi", ("Sunita Joshi", "Joshi")),
        ("Jaipur Sunita Joshi", "Joshi", ("Jaipur Sunita Joshi", "Sunita Joshi", "Joshi")),
        ("Jaipur Sunita Joshi", "Jaipur Sunita Joshi", ("Jaipur Sunita Joshi", "Sunita Joshi")),
        ("Jaipur Sunita Joshi", "Jaipur", ("Jaipur Sunita Joshi", "Jaipur")),
        ("Kiran Raxqzv", "Raxqzv", ("Kiran Raxqzv", "Raxqzv")),
        ("Kiran Raxqzv", "Kiran Raxqzv", ("Kiran Raxqzv",)),
        ("Groww Priya Verma", "Groww Priya Verma", ("Groww Priya Verma",)),  # a colleague
    ],
)
def test_bld_c277_what_is_looked_for(whole: str, quote: str, values: tuple[str, ...]) -> None:
    assert agreed_values(whole, quote, {"priya verma"}) == values


def test_bld_c277_a_name_is_inside_one_shown_name_never_two() -> None:
    inside = holding(["Sunita Joshi", "Farhan  Qureshi", "रवि शर्मा"])
    for value in ("Sunita Joshi", "joshi", "FARHAN QURESHI", "शर्मा"):
        assert inside(value), value
    for value in ("Joshi Farhan", "Josh", "Sunita Joshi Rao", "Verma"):
        assert not inside(value), value
    assert not holding([])("Joshi")
