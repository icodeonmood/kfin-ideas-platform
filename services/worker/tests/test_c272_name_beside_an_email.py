"""BLD-C272 (lane A's find on BLD-F119's web address rule): an email right beside a name made the name part of a web address,
because the email ends in ".com", and of a name our tables don't know a word stayed readable. The name model is the real one."""

from __future__ import annotations

import pytest

from pii.detect import Directory, detect
from tests.test_c270_rest_of_a_name import hidden

PEOPLE = Directory().compile()


def tagged(text: str) -> str:
    for f in sorted(detect(text, PEOPLE, kfin_domains=["kfintech.com"]), key=lambda f: -f.start):
        text = f"{text[: f.start]}[{f.value}]{text[f.end :]}"
    return text


@pytest.mark.parametrize(
    ("text", "name", "email"),
    [
        ("Anbuselvan Ponnusamy(asha40@gmail.com)", "Anbuselvan Ponnusamy", "asha40@gmail.com"),
        ("Customer Thangaraj Muthusamy/kr@x.in called twice.", "Thangaraj Muthusamy", "kr@x.in"),
        ("kr@x.in/Thangaraj Muthusamy", "Thangaraj Muthusamy", "kr@x.in"),
    ],
)
def test_bld_c272_a_name_beside_an_email_is_hidden_whole(text: str, name: str, email: str) -> None:
    for out in (hidden(text), tagged(text)):
        outside = "".join(piece.split("]")[-1] for piece in out.split("["))
        assert not any(word in outside for word in name.split()), out
        assert f"[{email}]" in out


@pytest.mark.parametrize(
    "text",
    [
        "https://example.org/?mail=asha40@gmail.com",
        "https://x.in/?e=asha40@gmail.com&n=list",
        "x.in/a?e=asha40@gmail.com",
    ],
)
def test_bld_c272_an_address_with_an_email_in_it_stays_readable_round_the_email(text: str) -> None:
    assert hidden(text) == tagged(text) == text.replace("asha40@gmail.com", "[asha40@gmail.com]")
