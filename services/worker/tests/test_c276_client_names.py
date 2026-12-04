"""BLD-C276 (lane A's find): a client whose short name is also a last name ("Sundaram", "Bajaj") does not make a customer with
that last name the client. The customer's name is hidden, and tagged for the assistant, as with no client list."""

from __future__ import annotations

import pytest

from hide import detect as hide_detect
from pii import detect as tagger
from pii.detect import Directory, detect


def listed(*clients: str) -> Directory:
    return Directory(
        clients=dict.fromkeys(clients, "CLIENT_AMC"), never_person={c.casefold() for c in clients}
    ).compile()


SHORT = listed("Sundaram", "Birla", "Bajaj", "Shriram", "Kotak")
FULL = listed("Sundaram Mutual Fund", "Aditya Birla Sun Life", "Bajaj Finserv", "Kotak Mahindra")


def read(text: str, d: Directory) -> str:
    """The text as others read it, each detail as [its words]."""
    for f in reversed(hide_detect.find(None, text, gatekeeper=False, directory=d)):
        text = f"{text[: f.start]}[{f.value}]{text[f.end :]}"
    return text


def tagged(text: str, d: Directory) -> str:
    """The text as the assistant gets it."""
    for f in reversed(detect(text, d, kfin_domains=[])):
        text = f"{text[: f.start]}<{f.type}>{text[f.end :]}"
    return text


@pytest.mark.parametrize(
    ("text", "others", "model"),
    [
        (
            "Meena Sundaram 9876543210 called.",
            "[Meena Sundaram] [9876543210] called.",
            "<PERSON> <PHONE> called.",
        ),
        (
            "Folio 1234567/89 belongs to Meena Sundaram.",
            "Folio [1234567/89] belongs to [Meena Sundaram].",
            "Folio <FOLIO_NUMBER> belongs to <PERSON>.",
        ),
        (
            "Customer Rahul Bajaj, folio 1234567/89, called twice.",
            "Customer [Rahul Bajaj], folio [1234567/89], called twice.",
            "Customer <PERSON>, folio <FOLIO_NUMBER>, called twice.",
        ),
        ("we told rahul bajaj on 9876543210", "we told [rahul bajaj] on [9876543210]", "we told <PERSON> on <PHONE>"),
        # The name model also reads "Birla 9876543210" as a name, and what is left of that is the client's.
        (
            "Suresh Birla 9876543210 called.",
            "[Suresh Birla] [9876543210] called.",
            "<PERSON> <PHONE> called.",
        ),
        (
            "Anita Birla and Ravi Kumar 9876543210",
            "[Anita Birla] and [Ravi Kumar] [9876543210]",
            "<PERSON> and <PERSON> <PHONE>",
        ),
    ],
)  # fmt: skip
def test_bld_c276_a_customer_with_a_clients_short_name_is_a_customer(
    text: str, others: str, model: str
) -> None:
    for d in (listed(), SHORT, FULL):
        assert read(text, d) == others
        assert tagged(text, d) == model


@pytest.mark.parametrize(
    ("text", "d", "others", "model"),
    [
        ("Sundaram 9876543210 wait.", SHORT, "Sundaram [9876543210] wait.", "<CLIENT_AMC> <PHONE> wait."),
        (
            "Bajaj Finserv folio 1234567/89 is late.",
            FULL,
            "Bajaj Finserv folio [1234567/89] is late.",
            "<CLIENT_AMC> folio <FOLIO_NUMBER> is late.",
        ),
        (
            "Aditya Birla Sun Life folio 1234567/89 for Aditya Birla.",
            FULL,
            "Aditya Birla Sun Life folio [1234567/89] for [Aditya Birla].",
            "<CLIENT_AMC> folio <FOLIO_NUMBER> for <PERSON>.",
        ),
    ],
)
def test_bld_c276_a_clients_name_by_itself_is_still_the_client(
    text: str, d: Directory, others: str, model: str
) -> None:
    assert read(text, d) == others
    assert tagged(text, d) == model


@pytest.mark.parametrize(
    ("text", "clients", "read_as_people", "tags"),
    [
        # The name model ends a name inside a client's: what is left outside it is a person's.
        (
            "Rahul Bajaj Finserv 9876543210",
            ["Bajaj Finserv"],
            ["Rahul Bajaj"],
            [("PERSON", "Rahul"), ("CLIENT_AMC", "Bajaj Finserv"), ("PHONE", "9876543210")],
        ),
        (
            "Canara Robeco Bajaj Finserv 9876543210",
            ["Canara Robeco", "Bajaj Finserv"],
            ["Canara Robeco Bajaj"],
            [("CLIENT_AMC", "Canara Robeco"), ("CLIENT_AMC", "Bajaj Finserv"), ("PHONE", "9876543210")],
        ),
        # The same words, read as a name with the number: the client, as with no number.
        (
            "Bajaj Finserv 9876543210",
            ["Bajaj", "Bajaj Finserv"],
            ["Bajaj Finserv 9876543210"],
            [("CLIENT_AMC", "Bajaj Finserv"), ("PHONE", "9876543210")],
        ),
        # A client's name inside a longer one of a client's, and nobody's name round it.
        ("Bajaj Finserv wrote", ["Bajaj", "Bajaj Finserv"], ["Bajaj Finserv"], [("CLIENT_AMC", "Bajaj Finserv")]),
        # Nothing is left of the longer name, so the client's is tagged: lane F's find, a web address read whole as a name.
        (
            "See https://example.org/Axis/lookup?pan=ABCPK1234F today",
            ["Axis"],
            ["https://example.org/Axis/lookup?pan=ABCPK1234F"],
            [("CLIENT_AMC", "Axis"), ("PAN", "ABCPK1234F")],
        ),
        # A name with a code in it is nobody's.
        (
            "Axis REV-0001 wrote",
            ["Axis"],
            ["Axis REV-0001"],
            [("CLIENT_AMC", "Axis"), ("REVIEWER", "REV-0001")],
        ),
    ],
)  # fmt: skip
def test_bld_c276_a_name_that_runs_into_a_clients(
    monkeypatch: pytest.MonkeyPatch,
    text: str,
    clients: list[str],
    read_as_people: list[str],
    tags: list[tuple[str, str]],
) -> None:
    people = [tagger.Found(text.index(v), text.index(v) + len(v), "PERSON", v, 5) for v in read_as_people]
    monkeypatch.setattr(tagger, "_people", lambda *_a: people)
    assert [(f.type, f.value) for f in detect(text, listed(*clients), kfin_domains=[])] == tags


def test_bld_c276_a_client_beside_a_colleague_in_one_name_is_still_tagged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    text, d = "Priya Verma Axis wrote", listed("Axis")
    d.employee_names["priya verma"] = "u1"
    monkeypatch.setattr(tagger, "_people", lambda *_a: [tagger.Found(0, 16, "PERSON", "Priya Verma Axis", 5)])
    found = detect(text, d.compile(), kfin_domains=[])
    assert [(f.type, f.value) for f in found] == [("KFIN_EMPLOYEE", "Priya Verma"), ("CLIENT_AMC", "Axis")]


def test_bld_c276_a_client_in_a_web_address_is_tagged_whatever_the_name_model_reads() -> None:
    """The name model reads such an address whole as a name for one PAN in seven."""
    d = listed("Axis")
    for i in range(40):
        pan = f"{chr(65 + i % 26)}BCPK{1234 + 211 * i}{chr(65 + i * 7 % 26)}"
        text = f"See https://example.org/Axis/lookup?pan={pan} today"
        found = detect(text, d, kfin_domains=[])
        assert any(f.start <= text.index("Axis") < f.end for f in found), pan
