"""BLD-F122 without a database: what the gatekeeper reads of a new file, and a value in a piece of an address (L-HIDE.files).
Made-up values only."""

from __future__ import annotations

from urllib.parse import quote, quote_plus

import pytest

from hide import links
from hide.files import CHUNK_CHARS, asked_of, chunks

NAME = "Sunita Joshi"


def test_bld_f122_the_first_piece_the_gatekeeper_reads_starts_with_the_files_name() -> None:
    long = "The form came back. " * 1000
    asked = asked_of("Sunita Joshi form.pdf", [("page 1", long), ("page 2", ""), ("page 3", "The end.")])
    first, *rest = [piece for _, piece in chunks(asked)]
    assert first.startswith("Sunita Joshi form.pdf\n\nThe form came back.") and len(first) == CHUNK_CHARS
    assert rest and all("form.pdf" not in piece for piece in rest) and rest[-1].endswith("\n\nThe end.")


@pytest.mark.parametrize("pieces", [[], [("page 1", "")], [("page 1", " \n ")]])
def test_bld_f122_a_file_with_no_text_is_not_asked_about(pieces: list[tuple[str, str]]) -> None:
    assert asked_of("Sunita Joshi form.pdf", pieces) == "" and chunks("") == []


@pytest.mark.parametrize(
    "written", [NAME, quote(NAME), quote_plus(NAME), quote(quote(NAME)), "sunita%20joshi"]
)
def test_bld_f122_a_value_is_the_same_one_however_an_address_writes_it(written: str) -> None:
    assert links.same_value(NAME, written)
    assert not links.same_value(NAME, f"{written}a") and not links.same_value("Sunita", written)
