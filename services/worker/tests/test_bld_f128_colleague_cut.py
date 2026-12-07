"""BLD-F128 (lane E's W-682; lands only on the product lead's answer to P29): a customer's name in the same capitalised run
as a colleague's is cut at the colleague, and the customer's part is tagged and hidden (L-HIDE.detect, non-negotiables 2
and 4). The name model and the tables often read "Zorawar Kulkarni Anita Desai" as one name. The colleague's own find wins
it, and the name was then dropped whole, so "Zorawar Kulkarni" went to the model untagged and showed beside a folio. Now
the rest of the name is kept, as BLD-F119 keeps what a number leaves and BLD-C276 what a client leaves. The colleague keeps
their own tag and is never hidden. Made-up names, numbers and colleagues only (non-negotiable 11).
"""

from __future__ import annotations

import random
from typing import Any

import pytest

from hide import detect as hiding
from pii import detect as tagger
from pii.detect import Directory, Found, normalise_name

COLLEAGUES = {
    "Anita Desai": "00000000-0000-4000-8000-0000000000a1",
    "Meera Iyer": "00000000-0000-4000-8000-0000000000a2",
}
D = Directory(employee_names={normalise_name(n): uid for n, uid in COLLEAGUES.items()}).compile()

# (text, the customer, the colleague): each read as one name with the colleague in it, and dropped whole before BLD-F128.
# "Vabbureni" and "Jamburika" are made up from syllables, so no table holds them; "Ramaswamy" is in both tables.
BESIDE = [
    ("Zorawar Kulkarni Anita Desai 9876543210", "Zorawar Kulkarni", "Anita Desai"),
    ("Anita Desai Zorawar Kulkarni PAN ABCPK1234L", "Zorawar Kulkarni", "Anita Desai"),
    ("Customer Jamburika Qureshi Meera Iyer folio 1234567/89.", "Jamburika Qureshi", "Meera Iyer"),
    ("Meera Iyer Pooja Vabbureni 9876543210", "Pooja Vabbureni", "Meera Iyer"),
    ("Anita Desai Vaidehi Ramaswamy 9876543210", "Vaidehi Ramaswamy", "Anita Desai"),
    ("Meera Iyer Zorawar 9876543210", "Zorawar", "Meera Iyer"),
]


def _tags(text: str) -> list[tuple[str, str, str | None]]:
    return [(f.type, f.value, f.subject_user_id) for f in tagger.detect(text, D)]


def _hidden(text: str) -> list[str]:
    return [f.value for f in hiding.find(None, text, gatekeeper=False, directory=D)]


@pytest.mark.parametrize(("text", "customer", "colleague"), BESIDE)
def test_bld_f128_the_customer_beside_a_colleague_is_tagged_and_the_colleague_keeps_their_tag(
    text: str, customer: str, colleague: str
) -> None:
    tags = _tags(text)
    assert ("PERSON", customer, None) in tags
    assert ("KFIN_EMPLOYEE", colleague, COLLEAGUES[colleague]) in tags


@pytest.mark.parametrize(("text", "customer", "colleague"), BESIDE)
def test_bld_f128_the_customer_beside_a_colleague_is_hidden_and_the_colleague_never_is(
    text: str, customer: str, colleague: str
) -> None:
    hidden = _hidden(text)
    assert customer in hidden
    at = text.index(colleague)
    found = hiding.find(None, text, gatekeeper=False, directory=D)
    assert not [
        f.value for f in found if f.start < at + len(colleague) and f.end > at
    ]  # not a letter of theirs


def _as_before(parts: Any) -> Any:
    """`pii.detect._parts` as it read before BLD-F128: a name with a colleague in it was dropped whole."""

    def before(f: Found, over: list[Found], d: Directory) -> list[Found]:
        if f.type == "PERSON" and any(c.priority == 3 for c in over):
            return []
        return list(parts(f, over, d))

    return before


def test_bld_f128_nothing_hidden_or_tagged_before_shows_now_and_only_customers_gain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Made-up texts: a customer's name of every table and of unknown words beside a colleague, and a detail. Every letter
    that was tagged or hidden before still is, and every letter newly tagged or hidden is in the customer's name."""
    rnd = random.Random(128)
    tables = [sorted(t) for t in (*tagger._first_lexicon(), *tagger._lexicon())]
    unknown = ["vabbureni", "jamburika", "lakkemadu", "tinkolesh"]
    colleagues = [f"{rnd.choice(tables[2])} {rnd.choice(tables[3])}".title() for _ in range(12)]
    d = Directory(employee_names={normalise_name(c): f"E{i}" for i, c in enumerate(colleagues)}).compile()

    texts: list[tuple[str, tuple[int, int]]] = []
    for _ in range(300):
        customer = " ".join(
            rnd.choice(rnd.choice([*tables, unknown])) for _ in range(rnd.choice([1, 2, 2, 3]))
        ).title()
        colleague = rnd.choice(colleagues)
        if normalise_name(customer) in d.employee_names:
            continue
        detail = rnd.choice(["9876543210", "folio 1234567/89", "PAN ABCPK1234L"])
        lead = rnd.choice(["", "", "Customer "])
        first = rnd.random() < 0.5
        text = lead + (f"{customer} {colleague}" if first else f"{colleague} {customer}") + f" {detail}."
        at = text.index(customer) if first else text.index(customer, len(lead) + len(colleague))
        texts.append((text, (at, at + len(customer))))

    def letters(text: str, found: list[Any]) -> set[int]:
        return {i for f in found for i in range(f.start, f.end) if text[i].isalnum()}

    def read(text: str) -> tuple[set[int], set[int]]:
        return (
            letters(text, hiding.find(None, text, gatekeeper=False, directory=d)),
            letters(text, [f for f in tagger.detect(text, d) if f.type != "KFIN_EMPLOYEE"]),
        )

    now = [read(t) for t, _ in texts]
    monkeypatch.setattr(tagger, "_parts", _as_before(tagger._parts))
    before = [read(t) for t, _ in texts]

    lost = [t for (t, _), a, b in zip(texts, before, now, strict=True) if a[0] - b[0] or a[1] - b[1]]
    assert lost == []
    outside = [
        t
        for (t, (s, e)), a, b in zip(texts, before, now, strict=True)
        if any(not s <= i < e for i in (b[0] - a[0]) | (b[1] - a[1]))
    ]
    assert outside == []
    gained = sum(b[1] > a[1] for a, b in zip(before, now, strict=True))
    assert gained > 30  # the customers' names that showed beside a colleague are tagged now
