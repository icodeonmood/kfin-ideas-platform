"""BLD-C291, BLD-C269 part 3 (L-HIDE.detect, L-HIDE.rules/4, DEC-103, non-negotiable 4; lane E's W-710, W-777, W-778; the
after-launch line of 4 Dec on an email typed right against a customer's name). A name hides only in a sentence that has
another detail (rule 4), and a full stop after a title or an initial does not end the name's sentence (BLD-C256). That held
only when a space, a bracket or a quote stood before the title or the initial. Typed right after an email with no space,
"Customer asha40@gmail.com/R. Subbulakshmi called twice." read as two sentences, "… asha40@gmail.com/R." and
"Subbulakshmi called twice.". The name model finds "Subbulakshmi", and the name was readable to everyone else, beside the
email it belongs to. The tagger tagged it: only people read it.

No database: `find` with the assistant off, as the server runs, and the tagger, with the real name model. Made-up names,
emails and colleagues only (non-negotiable 11)."""

from __future__ import annotations

import itertools

import pytest

from hide import detect as hiding
from pii import detect as tagger
from pii.detect import Directory, normalise_name

COLLEAGUES = {
    "Anita Desai": "00000000-0000-4000-8000-0000000000a1",
    "Meera Iyer": "00000000-0000-4000-8000-0000000000a2",
}
D = Directory(employee_names={normalise_name(n): uid for n, uid in COLLEAGUES.items()}).compile()

EMAILS = ["asha40@gmail.com", "asha४०@gmail.com", "kr@x.in", "KIRAN40@REDIFFMAIL.COM"]
JOINERS = ["/", "|", ";", "-", "_", "."]
# (as typed, the part that must be hidden): the lone initial and the title may stay, as BLD-C270 and BLD-C256 have it.
NAMES = [("K. Venkatesh", "Venkatesh"), ("P. Thangavel", "Thangavel"), ("Dr. Ramesh Verma", "Ramesh Verma")]
FRAMES = ["Customer {} called twice.", "Mail from {} today.", "{}"]


def _found(text: str, **known: tuple[str, str]) -> list[hiding.Found]:
    return hiding.find(None, text, gatekeeper=False, directory=D, known=known or None)


def _covered(spans: list[tuple[int, int]]) -> set[int]:
    return {i for s, e in spans for i in range(s, e)}


def _readable(text: str, part: str, spans: list[tuple[int, int]]) -> str:
    """The letters of `part` (where it stands in `text`) that no span covers."""
    at, covered = text.index(part), _covered(spans)
    return "".join(ch for i, ch in enumerate(part, at) if i not in covered and ch.isalnum())


def _hidden_spans(text: str) -> list[tuple[int, int]]:
    return [(f.start, f.end) for f in _found(text)]


def _tagged_spans(text: str) -> list[tuple[int, int]]:
    return [(f.start, f.end) for f in tagger.detect(text, D, kfin_domains=["kfintech.com"])]


AFTER = [
    (frame.format(f"{email}{joiner}{name}"), email, part)
    for email, joiner, (name, part), frame in itertools.product(EMAILS, JOINERS, NAMES, FRAMES)
]


@pytest.mark.parametrize(("text", "email", "part"), AFTER)
def test_bld_c291_a_name_typed_after_an_email_and_a_mark_is_hidden_with_it(
    text: str, email: str, part: str
) -> None:
    # The people who read the text, and the assistant.
    for spans in (_hidden_spans(text), _tagged_spans(text)):
        assert _readable(text, part, spans) == "", (text, spans)
        assert _readable(text, email, spans) == "", (text, spans)


@pytest.mark.parametrize(
    ("text", "part"),
    [
        # The initial run into the email.
        ("Customer asha40@gmail.comK. Venkatesh called twice.", "Venkatesh"),
        ("Mail from kr@x.inP. Thangavel today.", "Thangavel"),
        # Two initials, as the name model reads them whole.
        ("Customer kr@x.in|A. K. Sharma called twice.", "Sharma"),
        ("Name: asha40@gmail.com/R. Subbulakshmi, folio 1234567/89", "Subbulakshmi"),
    ],
)
def test_bld_c291_an_initial_run_into_the_email_or_two_of_them_lead_in_too(text: str, part: str) -> None:
    for spans in (_hidden_spans(text), _tagged_spans(text)):
        assert _readable(text, part, spans) == "", (text, spans)


@pytest.mark.parametrize(("text", "email", "part"), AFTER[::7])
def test_bld_c291_the_next_save_of_the_same_words_hides_what_the_first_save_hid(
    text: str, email: str, part: str
) -> None:
    first = _found(text)
    known = {f.value: (f.kind, f.found_by) for f in first}
    assert [(f.kind, f.value, f.start) for f in _found(text, **known)] == [
        (f.kind, f.value, f.start) for f in first
    ]


def test_bld_c291_the_lone_initial_stays_as_bld_c270_has_it() -> None:
    text = "Customer asha40@gmail.com/R. Subbulakshmi called twice."
    assert [(f.kind, f.value) for f in _found(text)] == [
        ("email", "asha40@gmail.com"),
        ("name", "Subbulakshmi"),
    ]


@pytest.mark.parametrize(
    "text",
    [
        # "OK" and "done" are no initials: their full stop ends the sentence.
        "Customer asha40@gmail.com/OK. Ravi Kumar called.",
        "Customer asha40@gmail.com/done. Ravi Kumar called.",
        # Lane B (F1): nor is the last capital of an office short form, after a small letter.
        "Folio 1234567/89 is held under PoA. Ravi Kumar called.",
        "Customer asha40@gmail.com SoA. Ravi Kumar called.",
        "Customer asha40@gmail.com/MoU. Ravi Kumar called.",
        "Folio 1234567/89, DoB. Ravi Kumar called.",
    ],
)
def test_bld_c291_a_full_stop_that_is_no_title_or_initial_still_ends_the_sentence(text: str) -> None:
    assert not [f for f in _found(text) if "Ravi" in f.value or "Kumar" in f.value]


def test_bld_c291_an_everyday_word_after_an_office_short_form_stays_readable() -> None:
    """Lane B (F1): "Nominee" is not led into the folio's sentence by "PoA.", nor hidden again where the text says it."""
    text = "Folio 1234567/89 is held under PoA. Nominee details are pending. Nominee to sign."
    assert not [f for f in _found(text) if "Nominee" in f.value]


@pytest.mark.parametrize(
    "text",
    [
        "Folio 1234567/89 Plan B. Ravi Kumar called.",
        "Folio 1234567/89 Ref:A. Ravi Kumar called.",
    ],
)
def test_bld_c291_a_capital_with_a_full_stop_after_a_space_or_a_mark_reads_as_an_initial(text: str) -> None:
    """Lane B (N1), the row's known class: a one-letter word leads the name into the detail's sentence, after a space
    since BLD-C256 and after a mark since this part. It only hides more."""
    assert _readable(text, "Ravi Kumar", _hidden_spans(text)) == ""


@pytest.mark.parametrize(
    "text",
    [
        # Lane A's six: the copy's title, after a mark, now leads it into the phone's sentence.
        "Dr. Ramesh Verma 9876543210.Dr. Ramesh Verma and Sunita Joshi came.",
        "Customer Dr. Ramesh Verma, phone 9876543210.Dr. Ramesh Verma and Sunita Joshi came again.",
        "Customer Dr. Ramesh Verma, phone 9876543210/Dr. Ramesh Verma and Sunita Joshi came again.",
        "Customer Mr. Ramesh Verma, phone 9876543210:Mr. Ramesh Verma and Sunita Joshi came again.",
        "Customer Dr. Ramesh Verma, phone 9876543210-Dr. Ramesh Verma and Sunita Joshi came again.",
        # The same with a space, as since BLD-C256.
        "Customer Dr. Ramesh Verma, phone 9876543210 Dr. Ramesh Verma and Sunita Joshi came again.",
    ],
)
def test_bld_c291_a_name_beside_a_name_said_again_is_hidden_however_the_copy_came_to_be_hidden(
    text: str,
) -> None:
    """Lane A: BLD-C269 hides the names beside a hidden name where the text says it again. It still does when the copy is
    hidden already, here beside the phone through its title."""
    spans = _hidden_spans(text)
    assert _readable(text, "Sunita Joshi", spans) == "", (text, spans)
    assert [s for s, e in spans if text[s:e] == "Ramesh Verma"] == [
        i for i in range(len(text)) if text.startswith("Ramesh Verma", i)
    ]


def test_bld_c291_a_name_with_no_detail_and_none_said_again_in_its_sentence_shows() -> None:
    """Rule 4: the name the title leads into the folio's sentence hides; the one beside it, in a sentence of its own, shows."""
    text = "Folio 1234567/89 R. Ravi Kumar and Sunita Joshi came."
    spans = _hidden_spans(text)
    assert _readable(text, "Ravi Kumar", spans) == ""
    assert _readable(text, "Sunita Joshi", spans) == "SunitaJoshi"


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("Sunita asha40@gmail.com Kumar", ["Sunita", "Kumar"]),
        ("Priya/asha40@gmail.com/Sharma", ["Priya", "Sharma"]),
    ],
)
def test_bld_c291_a_word_on_each_side_of_an_email_is_never_one_name_with_it(
    text: str, names: list[str]
) -> None:
    """Lane A: no span takes the email in with a name, and the two words are not one name across it."""
    at = text.index("asha40@gmail.com")
    for found in (_found(text), tagger.detect(text, D, kfin_domains=["kfintech.com"])):
        email = [f for f in found if f.start < at + len("asha40@gmail.com") and f.end > at]
        assert [(f.start, f.end, f.value) for f in email] == [
            (at, at + len("asha40@gmail.com"), "asha40@gmail.com")
        ]
        assert sorted(f.value for f in found if f not in email) == sorted(names)


@pytest.mark.parametrize(
    "text",
    [
        "Customer Anita Desai/asha40@gmail.com called twice.",
        "Customer asha40@gmail.com/Anita Desai called twice.",
        "Customer asha40@gmail.com/Dr. Anita Desai called twice.",
    ],
)
def test_bld_c291_a_colleague_typed_against_an_email_keeps_their_tag_and_stays_readable(text: str) -> None:
    """Lane F (BLD-F128): the colleague is the directory's, tagged with their id, and never hidden."""
    assert ("Anita Desai", COLLEAGUES["Anita Desai"]) in [
        (f.value, f.subject_user_id) for f in tagger.detect(text, D) if f.type == "KFIN_EMPLOYEE"
    ]
    assert not [f for f in tagger.detect(text, D) if f.type == "PERSON"]
    assert _readable(text, "Anita Desai", _hidden_spans(text)) == "AnitaDesai"
    assert _readable(text, "asha40@gmail.com", _hidden_spans(text)) == ""


def test_bld_c291_a_customer_in_the_colleagues_run_against_an_email_is_still_hidden() -> None:
    text = "Zorawar Kulkarni Anita Desai/asha40@gmail.com"
    assert [(f.kind, f.value) for f in _found(text)] == [
        ("name", "Zorawar Kulkarni"),
        ("email", "asha40@gmail.com"),
    ]
    assert [(f.type, f.value) for f in tagger.detect(text, D)] == [
        ("PERSON", "Zorawar Kulkarni"),
        ("KFIN_EMPLOYEE", "Anita Desai"),
        ("EMAIL", "asha40@gmail.com"),
    ]


def test_bld_c291_a_colleagues_email_with_their_name_in_it_is_one_email() -> None:
    """Lane F: the tagger tags it whole, with no name inside it; hiding leaves a colleague's work email as typed, as before."""
    text = "Mail anita_desai@kfintech.com today."
    assert [(f.type, f.value) for f in tagger.detect(text, D, kfin_domains=["kfintech.com"])] == [
        ("EMAIL", "anita_desai@kfintech.com")
    ]
    assert _found(text) == []


@pytest.mark.parametrize(
    ("text", "email"),
    [
        ("Mail from Jaipur/asha40@gmail.com today.", "asha40@gmail.com"),
        ("Folio:asha40@gmail.com", "asha40@gmail.com"),
        ("asha40@gmail.com/Branch office called.", "asha40@gmail.com"),
        ("Write to Branch-asha40@gmail.com today.", "Branch-asha40@gmail.com"),
        # Lane F: a run-on in small letters is the email's.
        ("Mail asha40@gmail.comkiran today.", "asha40@gmail.comkiran"),
        ("Mail KIRAN40@REDIFFMAIL.COM today.", "KIRAN40@REDIFFMAIL.COM"),
    ],
)
def test_bld_c291_a_place_or_an_ordinary_word_against_an_email_stays_as_it_was(text: str, email: str) -> None:
    assert [(f.kind, f.value) for f in _found(text)] == [("email", email)]
    assert [(f.type, f.value) for f in tagger.detect(text, D, kfin_domains=["kfintech.com"])] == [
        ("EMAIL", email)
    ]
