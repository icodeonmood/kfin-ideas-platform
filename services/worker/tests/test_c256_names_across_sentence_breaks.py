"""L-HIDE.detect, names (lane C, BLD-C256, T48): the full stop after a title or an initial ("Dr.", "डॉ.", "A. K.")
no longer cuts a name off from the detail in its sentence, and न, र and ळ written with the nukta (ऩ, ऱ, ऴ) are looked
up like the letters without it. Both only ever hide more: a name with no other detail in its sentence still shows.
Pure unit tests, no database. Every name and number here is made up for the test (synthetic data only)."""

from __future__ import annotations

import pytest

from hide import detect
from hide.detect import Found
from pii import detect as pii_detect

FOLIO, PHONE = "1234567/89", "9876543210"


def _names(text: str) -> list[str]:
    return [f.value for f in detect.find(None, text, gatekeeper=False) if f.kind == "name"]


def _at(text: str, words: str) -> tuple[int, int]:
    s = text.index(words)
    return s, s + len(words)


def _detail(text: str, value: str) -> Found:
    s, e = _at(text, value)
    return Found(s, e, "folio", value)


def _before_c256(text: str, people: list[tuple[int, int]], others: list[Found]) -> list[Found]:
    """The rule up to BLD-C256: only the sentence that holds the name's first letter."""
    spans = detect.sentences(text)
    out = []
    for s, e in people:
        a, b = next(((a, b) for a, b in spans if a <= s < b), (0, len(text)))
        if any(a <= o.start < b for o in others):
            out.append(Found(s, e, "name", text[s:e], "patterns"))
    return out


# (text, the name's span as the recogniser may draw it, the other detail, hides?)
CASES = [
    # A title just before the name, the detail before the title.
    (f"Folio {FOLIO} belongs to Dr. Ramesh Verma who called twice.", "Ramesh Verma", FOLIO, True),
    (f"Folio {FOLIO} is with Mr. A. K. Sharma now.", "Sharma", FOLIO, True),
    (f"Folio {FOLIO} is with Mr. A.K. Sharma now.", "Sharma", FOLIO, True),
    (f"फ़ोन {PHONE} डॉ. रमेश वर्मा का है।", "रमेश वर्मा", PHONE, True),
    (f"फ़ोन {PHONE} श्री ए. के. शर्मा का है।", "शर्मा", PHONE, True),
    (f"फ़ोन {PHONE} एम. एस. शर्मा का है।", "शर्मा", PHONE, True),
    (f"फ़ोन {PHONE} रा. कु. शर्मा का है।", "शर्मा", PHONE, True),
    # A span that starts on an initial: every sentence the span touches counts.
    (f"A. K. Sharma sent folio {FOLIO} by post.", "A. K. Sharma", FOLIO, True),
    (f"Dr. Ramesh Verma sent folio {FOLIO} by post.", "Dr. Ramesh Verma", FOLIO, True),
    # Negative: no other detail in any sentence the name touches or reaches back to. The name shows.
    (f"Dr. Ramesh Verma called the branch. Folio {FOLIO} came by post.", "Ramesh Verma", FOLIO, False),
    (f"Dr. Ramesh Verma called the branch. Folio {FOLIO} came by post.", "Dr. Ramesh Verma", FOLIO, False),
    (f"Folio {FOLIO} came by post. Dr. Ramesh Verma called later.", "Ramesh Verma", FOLIO, False),
    (f"डॉ. रमेश वर्मा ने बात की। उनका फ़ोन {PHONE} है।", "रमेश वर्मा", PHONE, False),
    (f"फ़ोन {PHONE} पर बात हुई। डॉ. रमेश वर्मा बाद में आए।", "रमेश वर्मा", PHONE, False),
    # The full stop after an ordinary word still ends the sentence.
    (f"Folio {FOLIO} came from Jaipur. Ramesh Verma called later.", "Ramesh Verma", FOLIO, False),
]


@pytest.mark.parametrize(("text", "name", "value", "hides"), CASES)
def test_bld_c256_l_hide_detect_a_name_reaches_back_over_titles_and_initials(
    text: str, name: str, value: str, hides: bool
) -> None:
    found = detect.names_near(text, [_at(text, name)], [_detail(text, value)])
    assert [f.value for f in found] == ([name] if hides else [])


@pytest.mark.parametrize(("text", "name", "value", "hides"), CASES)
def test_bld_c256_l_hide_detect_only_ever_hides_more_than_before(
    text: str, name: str, value: str, hides: bool
) -> None:
    people, others = [_at(text, name)], [_detail(text, value)]
    before = {(f.start, f.end) for f in _before_c256(text, people, others)}
    now = {(f.start, f.end) for f in detect.names_near(text, people, others)}
    assert before <= now


def test_bld_c256_l_hide_detect_through_the_recognisers() -> None:
    """The same cases end to end, whatever span edges the recognisers draw."""
    assert any(
        "Ramesh Verma" in n for n in _names(f"Folio {FOLIO} belongs to Dr. Ramesh Verma who called twice.")
    )
    assert any("Sharma" in n for n in _names(f"A. K. Sharma sent folio {FOLIO} by post."))
    assert any("Sharma" in n for n in _names(f"Folio {FOLIO} is with Mr. A. K. Sharma now."))
    assert "रमेश वर्मा" in _names(f"फ़ोन {PHONE} डॉ. रमेश वर्मा का है।")
    assert "शर्मा" in _names(f"फ़ोन {PHONE} रा. कु. शर्मा का है।")
    # Negative: the name shows.
    assert _names(f"Dr. Ramesh Verma called the branch. Folio {FOLIO} came by post.") == []
    assert _names(f"डॉ. रमेश वर्मा ने बात की। उनका फ़ोन {PHONE} है।") == []


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("अर्जु\u0929 ने बताया", "अर्जु\u0929"),  # ऩ, one letter (U+0929)
        ("अर्जुन\u093c ने बताया", "अर्जुन\u093c"),  # न then the nukta: NFC makes it U+0929
        ("अ\u0931ुण ने कहा", "अ\u0931ुण"),  # ऱ (U+0931)
    ],
)
def test_bld_c256_names_with_a_nukta_on_na_ra_and_lla_are_found(text: str, name: str) -> None:
    assert [text[s:e] for s, e, _ in pii_detect._devanagari_people(text)] == [name]


def test_bld_c256_the_three_composed_letters_fold_like_the_others() -> None:
    for composed, plain in (("\u0929", "\u0928"), ("\u0931", "\u0930"), ("\u0934", "\u0933")):
        assert pii_detect._deva_key(composed) == plain
        assert pii_detect._deva_key(plain + "\u093c") == plain
    # Unchanged: फ with the nukta, which NFC keeps as two, folds as before.
    assert pii_detect._deva_key("इरफ़ान") == pii_detect._deva_key("इरफान")
