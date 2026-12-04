"""BLD-C265 (L-HIDE.detect, non-negotiable 2): a name after a role word ("Customer Sunita Joshi") is read at its own place.

The role word stays and only the name is hidden or tagged. The rest of the words were joined with single spaces and looked up
in the text again. With two spaces or a line break inside the name that failed, and the save with it, or it marked the same
name further on and left this one readable. Carried names are read in sentences with no other detail, so many more texts come
this way (lane B's finding).

Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

import pytest

from hide import detect as hide_detect
from pii import detect
from pii.detect import Directory

NAME = "Sunita Joshi"
PEOPLE = Directory().compile()
GAPS = pytest.mark.parametrize("gap", ["  ", "\n", " \n ", "\t", " "], ids=["two spaces", "line", "line and spaces", "tab", "nbsp"])  # fmt: skip


def _people(text: str) -> list[str]:
    """What the gateway would tag as a person, read from the text at each place."""
    found = [f for f in detect.detect(text, PEOPLE, kfin_domains=[]) if f.type == "PERSON"]
    assert all(text[f.start : f.end] == f.value for f in found)
    return [f.value for f in found]


def _hidden(text: str, **kw: object) -> list[str]:
    found = hide_detect.find(None, text, gatekeeper=False, directory=PEOPLE, **kw)  # type: ignore[arg-type]
    return [text[f.start : f.end] for f in found if f.kind == "name"]


@GAPS
@pytest.mark.parametrize("role", ["Customer", "Broker", "Ms", "Customer Ms"])
def test_bld_c265_a_name_with_a_gap_in_it_after_a_role_word_is_tagged(role: str, gap: str) -> None:
    name = f"Aditya{gap}Khan"
    assert _people(f"{role} {name} called from 9876543210.") == [name]


@GAPS
def test_bld_c265_the_first_place_is_tagged_too_when_the_name_comes_again(gap: str) -> None:
    name = f"Sunita{gap}Joshi"
    text = f"Customer {name} called from 9876543210. We told {NAME} to wait."
    assert _people(text) == [name, NAME]
    assert _hidden(text)[0] == name


@GAPS
def test_bld_c265_a_carried_name_with_a_gap_in_it_after_a_role_word_is_hidden(gap: str) -> None:
    name = f"Sunita{gap}Joshi"
    text = f"Customer {name} called about the refund."
    assert _hidden(text, carried={NAME: ("name", "patterns")}) == [name]


@GAPS
def test_bld_c265_the_same_in_an_english_copy_stored_masked(gap: str) -> None:
    name = f"Sunita{gap}Joshi"
    assert _hidden(f"Folio ••••89 belongs to Customer {name}.", masked=True) == [name]


@pytest.mark.parametrize(
    "text",
    [
        "Customer Aditya Khan called from 9876543210.",
        "Mr Aditya Khan called from 9876543210.",
        "Aditya Khan called from 9876543210.",
    ],
)
def test_bld_c265_one_space_reads_as_before(text: str) -> None:
    assert _people(text) == ["Aditya Khan"]
