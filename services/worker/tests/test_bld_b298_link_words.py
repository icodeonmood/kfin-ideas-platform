"""BLD-B298, lane C's review of part 2: the words the review desk selects in a link's address are read decoded, as
the sweep masks them (`hide.desk._link_words`). A range takes whole escapes and drops the spaces around the words;
what is left is refused when it is shorter than three characters or has no letter or digit (BLD-C066); its kind is
read in the decoded address. Pure: no database. Made-up addresses and people only."""

from __future__ import annotations

import pytest

from hide import HideError
from hide.desk import _link_words

PATH = "https://forms.example.org/clients/Kiran%20Rao/form"


def _pick(address: str, words: str) -> tuple[str, str, str]:
    """`words` selected in `address`: what of the address the detail covers, its value and its kind."""
    at = address.index(words)
    start, end, value, kind = _link_words(address, at, at + len(words))
    return address[start:end], value, kind


@pytest.mark.parametrize(
    ("address", "words"),
    [
        ("https://forms.example.org/refunds/form?q=refund+a+note", "+a+"),  # "a"
        ("https://forms.example.org/c/%41/form", "%41"),  # "A"
        ("https://forms.example.org/c/%20%20%20/form", "%20%20%20"),  # nothing but spaces
    ],
)
def test_L_HIDE_rules_7_BLD_B298_words_too_short_once_decoded_are_refused(address: str, words: str) -> None:
    with pytest.raises(HideError) as refused:
        _pick(address, words)
    assert (refused.value.status, str(refused.value)) == (400, "range_invalid")


def test_L_HIDE_rules_7_BLD_B298_a_range_takes_whole_escapes_and_drops_the_spaces_around_the_words() -> None:
    assert _pick(PATH, "Kiran%2") == ("Kiran", "Kiran", "name")  # ends inside "%20": the space is dropped
    assert _pick(PATH, "20Rao")[:2] == ("Rao", "Rao")  # starts inside "%20"
    assert _pick(PATH, "Kiran%20Rao")[:2] == ("Kiran%20Rao", "Kiran Rao")
    assert _pick(PATH, "ran%20R")[:2] == ("ran%20R", "ran R")


def test_L_HIDE_rules_7_BLD_B298_the_kind_is_read_in_the_decoded_address() -> None:
    address = "https://forms.example.org/refunds/form?mail=kiran.rao%40example.org&web=1"
    assert _pick(address, "kiran.rao%40example.org") == (
        "kiran.rao%40example.org",
        "kiran.rao@example.org",
        "email",
    )
