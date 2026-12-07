"""BLD-C278: a long sheet that the same person attaches or types again is read in a few seconds, with the same places. Each of
its names was looked for with a pattern built for it, holding the class of every mark of the Indian scripts, and the cache
of 256 patterns held fewer than the names of one such sheet. Made-up names from our tables and made-up numbers only
(non-negotiable 11)."""

from __future__ import annotations

import random
import re
import time

import pytest

from hide import detect
from hide import files as hide_files
from pii.detect import NAMES_DIR
from pii.patterns import fold_digits


def _places_before(text: str, value: str) -> list[tuple[int, int]]:
    """`value_places` as it was before BLD-C278: one pattern per value, edges and all."""
    places: list[tuple[int, int]] = []
    for t, v in dict.fromkeys(((fold_digits(text), fold_digits(value)), (text, value))):
        rx = detect.value_pattern(v)
        if rx is None or not t:
            continue
        masks = detect.mask_tokens(t)
        long = detect._long_number(v) is not None
        found = [
            m.span()
            for m in rx.finditer(t)
            if all(m.end() <= a or m.start() >= b for a, b in masks)
            and not (long and detect._in_a_longer_one(t, m.start(), m.end(), v, masks))
        ]
        places += [(s, e) for s, e in found if all(e <= a or s >= b for a, b in places)]
    return sorted(places)


CASES = [
    ("yx x x", "x x"),
    ("Raona Rao rao RAO", "Rao"),
    ("किरणों किरण किरण्", "किरण"),
    ("Name ••••ao Rao, Kiran  Rao\tkiran\nrao", "Kiran Rao"),
    ("call 98765 43210 or 9876543210 or 1 98765 43210 9", "9876543210"),
    ("call ९८७६५४३२१० now", "9876543210"),
    ("İsha ısha Isha isha", "Isha"),
    ("a-Rao Rao-b _Rao Rao_ Rao's d'Rao", "Rao"),
    ("Rao9 9Rao A1Rao Rao 1 Rao\u2019s", "Rao"),
    ("x9 x 9x x", "x"),
]


@pytest.mark.parametrize(("text", "value"), CASES)
def test_bld_c278_the_places_are_those_found_before(text: str, value: str) -> None:
    assert detect.value_places(text, value) == _places_before(text, value)


def test_bld_c278_the_places_are_those_found_before_in_made_up_texts() -> None:
    rnd = random.Random(278)
    words = [
        "Rao",
        "rao",
        "x",
        "X",
        "किरण",
        "किरणों",
        "ों",
        "Kiran",
        "9876543210",
        "९८७६",
        "Name ••••ab",
        "a_b",
        "İ",
        "ı",
    ]
    gaps = [" ", "  ", "\n", "\t", "-", ", ", "", "'", "\u2019", "'s "]
    for _ in range(3000):
        text = "".join(rnd.choice(words) + rnd.choice(gaps) for _ in range(rnd.randint(1, 12)))
        value = " ".join(rnd.choice(words) for _ in range(rnd.randint(1, 3)))
        assert detect.value_places(text, value) == _places_before(text, value), (text, value)


def test_bld_c278_a_sheet_of_1600_customers_saved_again_is_read_in_a_few_seconds() -> None:
    """Every name of the sheet is carried, as when the same person attaches it again: 1,600 customers took 4 seconds here
    and 19 with all of a save around it."""
    rnd = random.Random(1600)

    def table(name: str) -> list[str]:
        return (NAMES_DIR / name).read_text(encoding="utf-8").split()

    given, surnames = (
        table("given.txt") + table("given_more.txt"),
        table("surnames.txt") + table("surnames_more.txt"),
    )
    names = list(
        dict.fromkeys(f"{rnd.choice(given).title()} {rnd.choice(surnames).title()}" for _ in range(1600))
    )
    text = "\n".join(
        f"{name}, {rnd.randrange(6 * 10**9, 10**10)}, folio {rnd.randrange(10**6, 10**7)}/12"
        for name in names
    )
    carried = {name: ("name", "patterns") for name in names}
    detect.value_pattern.cache_clear()
    started = time.monotonic()
    found = detect.carried_finds(text, carried)
    assert time.monotonic() - started < 2.5
    assert {f.value for f in found} == set(names)
    assert not re.search(r"\d", "".join(f.value for f in found))


# ---- the values the assistant names in a file (`hide/files.py` `_placed`) ----------------------------------------


def test_bld_c278_many_named_values_are_placed_as_each_one_by_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    """The pass over the text gives what `detect.occurrences` gives for each value: a place once the one before has ended,
    so "aaaa" is found twice in "aaaaaaaaa", and values that begin alike, or are shorter than the look-up, each their own."""
    monkeypatch.setattr(hide_files, "FEW", 0)
    rnd = random.Random(2278)
    letters = ["a", "A", "b", "किरण", "ों", " ", "\n", "9", "/"]
    for _ in range(2000):
        text = "".join(rnd.choice(letters) for _ in range(rnd.randint(0, 40)))
        values = list(
            {"".join(rnd.choice(letters) for _ in range(rnd.randint(1, 7))) for _ in range(rnd.randint(1, 8))}
        )
        values += ["aaaa", "aaaab", "aa"]
        places = hide_files._occurrences(text, values)
        assert places == {v: detect.occurrences(text, v) for v in values}, (text, values)


def test_bld_c278_a_sheet_of_20000_rows_the_assistant_named_is_placed_in_a_few_seconds() -> None:
    """The assistant names a customer and a phone number on every row. Each was searched for in the whole file, twice:
    39 s for 20,000 rows."""
    rnd = random.Random(20000)
    rows = [(f"Asha{rnd.randrange(10**9)} Rao", str(rnd.randrange(6 * 10**9, 10**10))) for _ in range(20_000)]
    text = "\n".join(f"{name}\t{phone}\tfolio {rnd.randrange(10**6, 10**7)}/12" for name, phone in rows)
    named = {**{name: "name" for name, _ in rows}, **{phone: "phone" for _, phone in rows}}
    started = time.monotonic()
    gate = hide_files._placed(text, named)
    again = hide_files._placed(text, {f.value: f.kind for f in gate.finds})
    assert time.monotonic() - started < 3
    assert again.finds == gate.finds
    assert len(gate.finds) >= 2 * len(rows)
