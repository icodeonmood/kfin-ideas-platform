"""BLD-F121: two stored details that overlap hide everything either of them hides (L-HIDE.detect, non-negotiable 4). The
stored-words pass only adds, so a detail r8's rules found can stand beside a longer one today's rules find. Made-up numbers
only."""

from __future__ import annotations

from typing import Any

import pytest

from hide.core import layout

# An account number in Hindi digits typed straight into a phone in English ones: r8's rules found the phone, today's
# find the first sixteen digits as one account number.
JOINED = "९०१७६९१६८०४85887 87154"
ACCOUNT, PHONE = (0, 16), (11, 22)


def row(span: tuple[int, int], masked: str, state: str = "hidden") -> dict[str, Any]:
    return {"id": masked, "span_start": span[0], "span_end": span[1], "masked": masked, "state": state}


def test_bld_f121_a_hidden_detail_that_starts_inside_another_hides_its_rest() -> None:
    rows = [row(PHONE, "Phone ••••54"), row(ACCOUNT, "Account ••••87")]
    masked, segs = layout(f"{JOINED} ka hai", rows)
    assert masked == "Account ••••87Phone ••••54 ka hai"
    (rest,) = [s for s in segs if s.detail is rows[0]]
    assert (rest.o_start, rest.o_end) == (16, 22)


def test_bld_f121_the_rest_hides_beside_a_shown_detail_which_stays_as_typed() -> None:
    masked, _ = layout(JOINED, [row(ACCOUNT, "Account ••••87", "shown"), row(PHONE, "Phone ••••54")])
    assert masked == "९०१७६९१६८०४85887Phone ••••54"


@pytest.mark.parametrize(
    "second",
    [
        row((4, 16), "Folio ••••87"),  # wholly inside the first
        row(PHONE, "Phone ••••54", "shown"),  # shown: never a reason to mask
        row((11, 99), "Phone ••••54"),  # past the end of the text: a stale place
    ],
)
def test_bld_f121_every_other_overlapping_row_is_left_out_as_before(second: dict[str, Any]) -> None:
    assert layout(JOINED, [row(ACCOUNT, "Account ••••87"), second])[0] == "Account ••••87 87154"
