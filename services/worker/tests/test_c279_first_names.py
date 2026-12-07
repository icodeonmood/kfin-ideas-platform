"""BLD-C279 part 2, with no database: `pii.detect.detect`'s `more` (lane F's conditions, 6 Dec) and `hide.detect.first_names`,
which reads the old words a save replaces as r8 read names. Made-up names and numbers only (non-negotiable 11)."""

from __future__ import annotations

import pytest

from hide.detect import first_names
from pii.detect import Directory, Found, detect

TEXTS = [
    "Call Kolluri on 9876543210 today.",  # "Kolluri" is in the second tables only
    "Kolluri Thimqa folio 1234567/89 is late.",
    "Nitin smita Syiemlieh Salma 8789483110",
    "Abhay Dsouza folio 7461692/23 Mukesh ilqamba sudhanshu Pegu Raxqzv",
    "We told Sahil to wait.",
]


@pytest.fixture(scope="module")
def d() -> Directory:
    return Directory().compile()


def _read(found: list[Found]) -> list[tuple[int, int, str, int]]:
    return [(f.start, f.end, f.type, f.priority) for f in found]


@pytest.mark.parametrize("text", TEXTS)
def test_bld_c279_detect_reads_as_before_unless_more_is_turned_off(d: Directory, text: str) -> None:
    assert _read(detect(text, d)) == _read(detect(text, d, more=True))
    assert not [f for f in detect(text, d, more=False) if f.priority == 6]


def test_bld_c279_without_more_a_name_only_the_second_tables_know_is_not_read(d: Directory) -> None:
    text = TEXTS[0]

    def people(found: list[Found]) -> list[str]:
        return [text[f.start : f.end] for f in found if f.type == "PERSON"]

    assert people(detect(text, d, births=False)) == ["Kolluri"]
    assert people(detect(text, d, births=False, more=False)) == []


@pytest.mark.parametrize(
    ("old", "name"),
    [
        ("Nitin smita Syiemlieh Salma 8789483110", "Nitin"),
        (
            "Khedkar Nilesh Natwarlal Vikas Elumalai maity anurag Chopra Vikram Pervin Agarwal Ahmed 6923621659",
            "Ahmed",
        ),
        ("Abhay Dsouza folio 7461692/23 Mukesh ilqamba sudhanshu Pegu Raxqzv", "Pegu Raxqzv"),
    ],
)
def test_bld_c279_first_names_reads_each_name_as_found_not_joined_to_the_one_beside_it(
    old: str, name: str
) -> None:
    assert name in [old[s:e] for s, e in first_names(None, old)]


def test_bld_c279_first_names_reads_nothing_where_no_name_can_be() -> None:
    assert first_names(None, "folio 1234567/89 is late.") == []
