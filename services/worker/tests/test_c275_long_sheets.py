"""BLD-C275: a long sheet of customers, with a number on each row, is read in a time that grows in a straight line. The whole
file is read under hide's lock. The finds stay the same; `test_bld_c275_the_finds_are_those_of_reading_every_pair` says which."""

from __future__ import annotations

import random
import time

from hide import detect
from pii.detect import meeting, settle

ROWS = 20_000


def test_bld_c275_a_long_sheet_with_a_number_on_each_row_is_settled_in_a_few_seconds() -> None:
    """The finds beside a name were gone through once for every name: 20,000 rows took more than a minute."""
    row = "Sunita Joshi\t9876543210\n"
    text = row * ROWS
    starts = range(0, len(text), len(row))
    numbers = [detect.Found(at + 13, at + 23, "phone", "9876543210", "patterns") for at in starts]
    started = time.monotonic()
    chosen = detect.non_overlapping(numbers)
    near = detect._outside(text, detect.names_near(text, [(at, at + 12) for at in starts], chosen), chosen)
    both = detect.non_overlapping([*chosen, *near])
    assert time.monotonic() - started < 10
    assert len(both) == 2 * ROWS


def test_bld_c275_a_message_on_an_idea_with_a_long_list_is_read_at_once() -> None:
    """Each text was searched, with a pattern built for each, for every name the person's earlier texts carry: 5,000
    names took 5 seconds. Names quoted by the assistant or hidden by the desk were already quick (BLD-C277)."""
    rnd = random.Random(275)
    names = {f"Asha{rnd.randrange(10**9)} Rao": ("name", "gatekeeper") for _ in range(5000)}
    text = "We told SUNITA  Joshi on 98765 43210 to wait. "
    said = {"Sunita Joshi": ("name", "gatekeeper"), "९८७६५४३२१०": ("phone", "gatekeeper")}
    started = time.monotonic()
    known = detect.known_finds(text, {**names, **said})
    carried = detect.carried_finds(text, {**names, **said})
    assert time.monotonic() - started < 2
    assert [f.value for f in known] == [f.value for f in carried] == ["SUNITA  Joshi", "98765 43210"]


def test_bld_c275_a_list_that_a_person_hid_before_is_found_again_in_a_few_seconds() -> None:
    row = "Sunita Joshi\t9876543210\n"
    text = row * ROWS
    numbers = detect.pattern_finds(text)
    started = time.monotonic()
    out = detect._with_carried(
        text, numbers, detect.carried_finds(text, {"Sunita Joshi": ("name", "patterns")}), list
    )
    assert time.monotonic() - started < 10
    assert [f.value for f in out[:2]] == ["Sunita Joshi", "9876543210"] and len(out) == 2 * ROWS


def test_bld_c275_the_finds_are_those_of_reading_every_pair() -> None:
    """Made-up finds that run into each other, against the plain way: each one beside every other."""
    rnd = random.Random(275)

    def finds(text: str, most: int) -> list[detect.Found]:
        out = []
        for _ in range(rnd.randint(0, most)):
            s = rnd.randrange(len(text))
            e = min(len(text), s + rnd.randint(1, 14))
            out.append(
                detect.Found(s, e, "name", text[s:e], rnd.choice(["reviewer", "patterns", "gatekeeper"]))
            )
        return out

    def meet(a: detect.Found, b: detect.Found) -> bool:
        return a.start < b.end and b.start < a.end

    def cut(f: detect.Found, over: list[detect.Found]) -> list[detect.Found]:
        assert over == [c for c in over if meet(c, f)]
        return detect._parts(f, over)

    for _ in range(400):
        any_ = finds("x" * 60, 12)
        run_into = meeting(any_)
        for s, e in ((s, s + rnd.randint(1, 14)) for s in range(60)):
            assert run_into(s, e) == [f for f in any_ if f.start < e and s < f.end]

        text = "".join(rnd.choice("ab  c.\n") for _ in range(rnd.randint(1, 60)))
        found = finds(text, 12)
        kept = settle(found, lambda f: detect.PRIORITY[f.found_by], cut)
        assert kept == sorted(kept, key=lambda f: f.start)
        assert not any(meet(a, b) for i, a in enumerate(kept) for b in kept[i + 1 :])
        best = min((detect.PRIORITY[f.found_by] for f in found), default=0)
        assert all(
            any(meet(f, k) for k in kept) for f in found if detect.PRIORITY[f.found_by] == best
        )  # none is lost without a better or a longer one in its place

        people = sorted((f.start, f.end) for f in finds(text, 6))
        spans = detect.sentences(text)
        for (s, e), near in ((p, detect.names_near(text, [p], found)) for p in people):
            lead = detect._LEAD.search(text, max(0, s - detect._LEAD_REACH), s)
            first = lead.start() if lead else s
            touched = [(a, b) for a, b in spans if a < e and first < b]
            assert bool(near) == any(
                touched[0][0] <= o.start < touched[-1][1] or (o.start < e and s < o.end) for o in found
            )
