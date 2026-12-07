"""Find the values to tag before any model call (ARCHITECTURE §3.2 step 1). Detection runs inside KFin only.

Sources, in priority order (a higher-priority find wins an overlap; then the longer span):
1. The shared §4.2 patterns: identifiers and contact details.
2. Contributor and reviewer codes.
3. Colleagues from `users`: full names and email addresses.
4. Client organisations from the company repo's `taxonomy/clients/` (names and aliases).
5. Other person names: Microsoft Presidio with the small spaCy English model, plus two KFin recognisers
   (honorifics such as "Shri" or "Mrs", and a lexicon of common Indian given names and surnames, because the
   small model often labels Indian names as organisations or places). BLD-067.
6. A known given name followed by a known surname in any case, the way a name typed in lower case looks ("ravi
   kumar"); one word alone never counts. BLD-C251, DEC-142.
7. The names of the second tables (`names/*_more.txt`), read as in 5 and 6, where they take nothing from those. BLD-C274.

Not tagged: KFin product and system names (the glossary), public competitor and vendor names, amounts, dates.
"""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from functools import lru_cache
from heapq import heapify, heappop, heappush
from itertools import accumulate, count, groupby
from pathlib import Path
from typing import Any, Protocol

from core.config import get_settings
from core.db import Conn
from okf.frontmatter import parse
from pii.patterns import Span, load_rules, scan, word_char

NAMES_DIR = Path(__file__).parent / "names"

PATTERN_TYPES = {
    "pan": "PAN",
    "aadhaar": "AADHAAR",
    "mobile": "PHONE",
    "email": "EMAIL",
    "bank_account": "ACCOUNT_NUMBER",
    "card": "CARD_NUMBER",
    "folio": "FOLIO_NUMBER",
    "demat_in": "DEMAT_ACCOUNT",
    "demat_16": "DEMAT_ACCOUNT",
    "pran": "PRAN",
    "dob": "DATE_OF_BIRTH",
    "ifsc": "IFSC",
    "arn": "ARN",
    "euin": "EUIN",
}
CLIENT_TYPES = {
    "amc": "CLIENT_AMC",
    "issuer": "CLIENT_ISSUER",
    "fund_manager": "CLIENT_FUND_MANAGER",
    "pension": "CLIENT_PENSION",
    "partner": "CLIENT_PARTNER",
}
CODE_RE = re.compile(r"\b(?:CTR-[0-9a-f]{6,8}|REV-[0-9]{4})\b")
# An address only with the group, as the email pattern in patterns.yaml: each run is read once (BLD-F119).
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})?")
DIRECTORY_TTL_S = 60.0
ROLE_WORDS = frozenset(
    {
        "customer", "investor", "distributor", "client", "nominee", "unitholder", "holder", "agent", "broker",
        "colleague", "manager", "sir", "madam", "mr", "mrs", "ms", "dr", "shri", "smt", "sri",
    }
)  # fmt: skip

# The platform's own IDs are never names, though the NER model sometimes reads one as a PERSON ("CL-0010"
# tagged as a person broke the judge's candidate IDs, BLD-221). Only an exact match is skipped. That includes the
# short refs the gateway hands agents for the items in a payload, which the NER model reads as people at random
# ("M13", "M17", "I15", "I28"): tagged, they break the output's refs, so every group of 13 or more ideas failed
# cluster-summary and switched it off (BLD-160).
PLATFORM_ID = re.compile(
    r"(?:IDEA|SUB)-[0-9]{4}-[0-9]{6}|(?:CL|SOL|REV|WG)-[0-9]{4}|(?:DEC|RND|PRS|APL)-[0-9]{4}-[0-9]{4}"
    r"|CYC-[0-9]{4}-[0-9]{2}(?:-[0-9]+)?|RUN-[0-9]{4}-W[0-9]{2}(?:-[0-9]+)?"
    r"|[MI][0-9]{1,2}|(?:Member|Contributor) [0-9]{1,2}"
)


@dataclass(frozen=True)
class Found:
    start: int
    end: int
    type: str
    value: str
    priority: int
    subject_user_id: str | None = None


@dataclass
class Directory:
    """Who and what to recognise: colleagues, client organisations and terms that are never people."""

    employee_names: dict[str, str] = field(default_factory=dict)  # normalised full name -> user id
    employee_emails: dict[str, str] = field(default_factory=dict)  # lower-case email -> user id
    clients: dict[str, str] = field(default_factory=dict)  # alias (as written in the repo) -> tag type
    never_person: set[str] = field(default_factory=set)  # lower-case glossary terms and client aliases
    _name_re: re.Pattern[str] | None = None
    _client_res: list[tuple[re.Pattern[str], str]] = field(default_factory=list)

    def compile(self) -> Directory:
        names = sorted(self.employee_names, key=len, reverse=True)
        self._name_re = (
            re.compile(
                r"(?<![\w])(" + "|".join(re.escape(n).replace(r"\ ", r"\s+") for n in names) + r")(?![\w])",
                re.I,
            )
            if names
            else None
        )
        self._client_res = []
        for alias, typ in sorted(self.clients.items(), key=lambda kv: len(kv[0]), reverse=True):
            flags = 0 if (len(alias) <= 4 and alias.isupper()) else re.I  # short acronyms: exact case only
            body = re.escape(alias).replace(r"\ ", r"\s+")
            self._client_res.append((re.compile(r"(?<![\w])" + body + r"(?![\w])", flags), typ))
        return self


def normalise_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def _repo_clients_and_terms(repo: Path) -> tuple[dict[str, str], set[str]]:
    clients: dict[str, str] = {}
    terms: set[str] = set()
    for path in sorted((repo / "taxonomy" / "clients").glob("CLI-*.md")):
        meta = parse(path.read_text(encoding="utf-8")).meta or {}
        k = meta.get("kfin") or {}
        typ = CLIENT_TYPES.get(str(k.get("client_type", "")), "CLIENT_AMC")
        for alias in [meta.get("title"), *(k.get("aliases") or [])]:
            if alias and len(str(alias).strip()) >= 2:
                clients[str(alias).strip()] = typ
                terms.add(str(alias).strip().casefold())
    for path in sorted((repo / "taxonomy" / "glossary").glob("GL-*.md")):
        meta = parse(path.read_text(encoding="utf-8")).meta or {}
        k = meta.get("kfin") or {}
        for t in [meta.get("title"), k.get("term"), *(k.get("aliases") or [])]:
            if t:
                terms.add(str(t).strip().casefold())
    return clients, terms


def build_directory(conn: Conn, repo: Path | None = None) -> Directory:
    repo = repo or get_settings().company_repo_path
    d = Directory()
    for row in conn.execute("SELECT id, name, email FROM users").fetchall():
        if row["name"] and len(row["name"].split()) >= 2:
            d.employee_names[normalise_name(row["name"])] = str(row["id"])
        if row["email"]:
            d.employee_emails[row["email"].lower()] = str(row["id"])
    if repo and repo.exists():
        d.clients, d.never_person = _repo_clients_and_terms(repo)
    return d.compile()


_cache: dict[str, tuple[float, str, Directory]] = {}
_cache_lock = threading.Lock()


def _users_signature(conn: Conn) -> str:
    """Cheap fingerprint of the people table: a colleague added or renamed a moment ago is caught at once
    (Ones review: a stale directory let a new colleague's name through the public-text check)."""
    row = conn.execute(
        "SELECT count(*) AS n, max(updated_at) AS m, max(created_at) AS c FROM users"
    ).fetchone()
    return f"{row['n']}|{row['m']}|{row['c']}" if row else ""


def directory(conn: Conn, repo: Path | None = None) -> Directory:
    """The directory, rebuilt when the people table changes and at least once a minute per database and repo."""
    key = f"{conn.info.dsn}|{repo or get_settings().company_repo_path}"
    sig = _users_signature(conn)
    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit[1] == sig and time.monotonic() - hit[0] < DIRECTORY_TTL_S:
            return hit[2]
    d = build_directory(conn, repo)
    with _cache_lock:
        _cache[key] = (time.monotonic(), sig, d)
    return d


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


# ---- person names: Presidio + KFin recognisers ---------------------------------------------------------------


# Widening what finds a name, here or in the tables under `names/`? Change `RULES` in `hide/backfill.py` too, or the
# texts already stored keep showing the names only the new rules find (BLD-C263).
def _name_table(name: str) -> frozenset[str]:
    lines = (NAMES_DIR / name).read_text(encoding="utf-8").splitlines()
    return frozenset(ln.strip().casefold() for ln in lines if ln.strip())


@lru_cache(maxsize=1)
def _first_lexicon() -> tuple[frozenset[str], frozenset[str]]:
    """The given names and the surnames of the first tables alone (see `_more_people`)."""
    return _name_table("given.txt"), _name_table("surnames.txt")


# No parameter for the first tables here: the cache would keep `_lexicon()` and each way of writing it apart, and a list of
# thousands of names would be looked up in tables read from disk each time (BLD-C274, lane F).
@lru_cache(maxsize=1)
def _lexicon() -> tuple[frozenset[str], frozenset[str]]:
    """The given names and the surnames we know."""
    given, surnames = _first_lexicon()
    return given | _name_table("given_more.txt"), surnames | _name_table("surnames_more.txt")


_CAP_RUN = re.compile(r"\b[A-Z][a-z'’]+(?:\s+[A-Z][a-z'’]+){0,3}\b")
_HONORIFIC = re.compile(
    r"\b(?:Mr|Mrs|Ms|Miss|Dr|Shri|Smt|Sri|Kumari|Km|Prof)\.?\s+([A-Z][a-z'’]+(?:\s+[A-Z][a-z'’]+){0,2})"
)


def _lexicon_people(text: str, stop: frozenset[str], *, core: bool = False) -> list[tuple[int, int, float]]:
    given, surnames = _first_lexicon() if core else _lexicon()
    # THROWAWAY for lane A's counts (BLD-C281), never merged. Read on every call. C281_DIR: unset = main; "A" = a word in
    # both tables takes the word before it and the word after it; "B" = the word before it only. C281_CORE: "known" =
    # only when core (KfinNameRecognizer's `known`); "more" = only when not core (`_more_people`); unset = both.
    import os

    direction, which = os.environ.get("C281_DIR", ""), os.environ.get("C281_CORE", "")
    on = direction in ("A", "B") and (which == "" or (which == "known") == core)
    back, forth = on, on and direction == "A"
    out = []
    for run in _CAP_RUN.finditer(text):
        tokens = [
            (m.start() + run.start(), m.end() + run.start(), m.group(0))
            for m in re.finditer(r"\S+", run.group(0))
        ]
        hits = [i for i, (_, _, t) in enumerate(tokens) if t.casefold() in given or t.casefold() in surnames]
        if not hits:
            continue
        first, last = hits[0], hits[-1]
        # "Ramanathan Iyer": a known surname takes the capitalised word before it; "Ravi Ramanathan": a known
        # given name takes the one after it. Common words ("Ask", "The") are never pulled in.
        if tokens[first][2].casefold() in surnames and (back or tokens[first][2].casefold() not in given):
            while first > 0 and tokens[first - 1][2].casefold() not in stop:
                first -= 1
        if tokens[last][2].casefold() in given and (forth or tokens[last][2].casefold() not in surnames):
            while last < len(tokens) - 1 and tokens[last + 1][2].casefold() not in stop:
                last += 1
        both = any(tokens[i][2].casefold() in given for i in hits) and any(
            tokens[i][2].casefold() in surnames for i in hits
        )
        out.append((tokens[first][0], tokens[last][1], 0.85 if both or last > first else 0.6))
    return out


# A Latin word, with an apostrophe inside it ("d'souza", "d’souza") or a possessive or closing quote after it
# ("kumar's", "kumar'"), which the lookup leaves out (the review of a94add9f).
_LATIN_WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*['’]?")
_MIDDLE_NAMES_MAX = 2  # "ravi shankar anand kumar"


def _latin_words(text: str) -> list[tuple[int, int, str]]:
    """(start, end, lookup key) per Latin word: the curly apostrophe read as a straight one, and a possessive 's or a
    closing quote left out of both the key and the span."""
    out = []
    for m in _LATIN_WORD.finditer(text):
        start, end, key = m.start(), m.end(), m.group(0).replace("’", "'").casefold()
        if key.endswith("'s") and len(key) > 2:
            key, end = key[:-2], end - 2
        elif key.endswith("'"):
            key, end = key[:-1], end - 1
        out.append((start, end, key))
    return out


def _spaced(text: str, a: tuple[int, int, str], b: tuple[int, int, str]) -> bool:
    """Two words with only spaces between them: never across a comma, a full stop, a new line or an apostrophe."""
    return a[1] < b[0] and text[a[1] : b[0]].strip(" \t\u00a0") == ""


def _name_pairs(text: str, *, core: bool = False) -> list[tuple[int, int]]:
    """BLD-C251 (DEC-142): a name typed in lower case, as in "my client ravi kumar called" or Hinglish in Latin
    script ("devika raghunathan ne bataya"). The capitalised runs above never see it, so a known given name
    followed by one or more known surnames counts in any case, with at most two more given names between them
    ("ravi shankar kumar"). One word alone never counts: "asha", "kiran" and "prakash" are everyday words too. Two
    list words that happen to sit together are tagged even when they mean something else ("kar diya das baje": gave, ten
    o'clock): too much tagged is the safe way to be wrong, and a rule to tell them apart left real names visible."""
    given, surnames = _first_lexicon() if core else _lexicon()
    words = _latin_words(text)
    out: list[tuple[int, int]] = []
    i = 0
    while i < len(words):
        if words[i][2] not in given:
            i += 1
            continue
        j = i + 1
        while (
            j < len(words)
            and j - i <= _MIDDLE_NAMES_MAX
            and words[j][2] in given
            and words[j][2] not in surnames
            and _spaced(text, words[j - 1], words[j])
        ):
            j += 1  # a middle name
        end = j
        while end < len(words) and words[end][2] in surnames and _spaced(text, words[end - 1], words[end]):
            end += 1
        if end > j:
            out.append((words[i][0], words[end - 1][1]))
            i = end
        else:
            i += 1
    return out


# ---- names written in Devanagari (DEC-139 (d), BLD-C247) ------------------------------------------------------------
# A table in the repo (names/devanagari.tsv), no new dependency. Devanagari has no capitals, so a name is a word in the
# table; a given name takes one unknown word after it and a surname one before it ("देविका रघुनाथन"), never a word
# that ends a name in Hindi (the table's `stop` rows: postpositions, "and", the verbs that follow a name, the respectful "जी").
# Other scripts wait for r8.

# Devanagari letters and signs and the joiners; never the danda (U+0964, U+0965) or the digits (U+0966 to U+096F).
_DEVA = "\u0900-\u0963\u0970-\u097f\u200c\u200d"
_DEVA_WORD = re.compile(f"[{_DEVA}]+")
# डॉक्टर is not one: it is an everyday word ("मैं डॉक्टर बनना चाहता था"), and stays a stop word.
_DEVA_HONORIFIC = re.compile(f"(?<![{_DEVA}])(?:श्रीमती|श्रीमान|सुश्री|श्री|कुमारी|डॉ[.\u0970]?)(?=[ \u00a0])")
# Folded out of every lookup key: the nukta (इरफ़ान, typed इरफान), the joiners and the abbreviation sign (डॉ॰). NFC
# composes न, र and ळ with the nukta into one letter each (ऩ, ऱ, ऴ), so those three map back (BLD-C256).
_DEVA_FOLD = str.maketrans("\u0929\u0931\u0934", "\u0928\u0930\u0933", "\u093c\u200c\u200d\u0970")
_JI = "जी"  # joined to a name it is respect, not part of the name: शर्माजी


def _deva_key(word: str) -> str:
    """The form a word is looked up by: NFC, then the nukta, the joiners and the abbreviation sign folded out."""
    return unicodedata.normalize("NFC", word).translate(_DEVA_FOLD)


@lru_cache(maxsize=1)
def _deva_table() -> dict[str, frozenset[str]]:
    """names/devanagari.tsv by kind: `given`, `surname` and `stop` (the words that end a name in Hindi)."""
    kinds: dict[str, set[str]] = {"given": set(), "surname": set(), "stop": set()}
    lines = (NAMES_DIR / "devanagari.tsv").read_text(encoding="utf-8").splitlines()
    for n, line in enumerate(lines, start=1):
        if not line.strip() or line.startswith("#"):
            continue
        cells = line.split("\t")
        if len(cells) != 2 or cells[1].strip() not in kinds or not cells[0].strip():
            raise ValueError(
                f"pii/names/devanagari.tsv line {n}: expected a word, a tab, then given, surname or stop"
            )
        kinds[cells[1].strip()].add(_deva_key(cells[0].strip()))
    return {k: frozenset(v) for k, v in kinds.items()}


def _deva_lexicon() -> tuple[frozenset[str], frozenset[str]]:
    t = _deva_table()
    return t["given"], t["surname"]


def _deva_stop() -> frozenset[str]:
    return _deva_table()["stop"]


def _deva_tokens(text: str) -> list[tuple[int, int, str]]:
    """(start, end, lookup key) per Devanagari word; the spans are the text's own, only the key is folded. A name
    with जी joined to it is looked up without it, and tagged whole."""
    given, surnames = _deva_lexicon()
    names = given | surnames
    out = []
    for m in _DEVA_WORD.finditer(text):
        key = _deva_key(m.group(0))
        if key not in names and key.endswith(_JI) and key[: -len(_JI)] in names:
            key = key[: -len(_JI)]
        out.append((m.start(), m.end(), key))
    return out


def _adjacent(text: str, a: tuple[int, int, str], b: tuple[int, int, str]) -> bool:
    """Two Devanagari words with only spaces between them (no danda, comma or other word)."""
    return a[1] < b[0] and text[a[1] : b[0]].strip(" \u00a0") == ""


def _devanagari_people(text: str) -> list[tuple[int, int, float]]:
    """Person names in Devanagari: (start, end, score), as `_lexicon_people` gives them for Latin script."""
    given, surnames = _deva_lexicon()
    stop = _deva_stop()
    known = given | surnames
    tokens = _deva_tokens(text)
    out: list[tuple[int, int, float]] = []
    i = 0
    while i < len(tokens):
        if tokens[i][2] not in known or tokens[i][2] in stop:
            i += 1
            continue
        first = last = i
        while (
            last + 1 < len(tokens)
            and tokens[last + 1][2] in known
            and _adjacent(text, tokens[last], tokens[last + 1])
        ):
            last += 1
        head, tail = tokens[first][2], tokens[last][2]
        if head in surnames and head not in given and first > 0:
            before = tokens[first - 1]
            if before[2] not in stop and _adjacent(text, before, tokens[first]):
                first -= 1
        if tail in given and tail not in surnames and last + 1 < len(tokens):
            after = tokens[last + 1]
            if after[2] not in stop and _adjacent(text, tokens[last], after):
                last += 1
        names = [t[2] for t in tokens[first : last + 1]]
        both = any(n in given for n in names) and any(n in surnames for n in names)
        out.append((tokens[first][0], tokens[last][1], 0.85 if both or last > first else 0.6))
        i = last + 1
    for m in _DEVA_HONORIFIC.finditer(text):
        following = [t for t in tokens if t[0] >= m.end()][:3]
        taken: list[tuple[int, int, str]] = []
        for t in following:
            if t[2] in stop or (taken and not _adjacent(text, taken[-1], t)):
                break
            if not taken and text[m.end() : t[0]].strip(" \u00a0"):
                break
            taken.append(t)
        if taken:
            out.append((taken[0][0], taken[-1][1], 0.9))
    return _merged(text, out)


def _merged(text: str, spans: list[tuple[int, int, float]]) -> list[tuple[int, int, float]]:
    """One span per name: spans that overlap ("अमित प्रकाश" and "प्रकाश शर्मा", प्रकाश not in the table) or touch
    with only spaces between become one, as the Latin path keeps "Amit Prakash Sharma" whole. Never across a danda
    or a comma."""
    out: list[tuple[int, int, float]] = []
    for s, e, score in sorted(spans):
        if out and (s <= out[-1][1] or text[out[-1][1] : s].strip(" \u00a0") == ""):
            ps, pe, pscore = out[-1]
            out[-1] = (ps, max(pe, e), max(pscore, score))
        else:
            out.append((s, e, score))
    return out


def may_hold_names(text: str) -> bool:
    """Whether the name recognisers have anything to read: a capital letter (Latin script), a word in
    Devanagari, which has no capitals (BLD-C247), or a known given name and surname in lower case (BLD-C251).
    `hide.detect.people_in` asks the same."""
    return any(ch.isupper() for ch in text) or _DEVA_WORD.search(text) is not None or bool(_name_pairs(text))


def _pair_people(text: str, never: set[str]) -> list[Found]:
    return [
        Found(s, e, "PERSON", text[s:e], priority=5)
        for s, e in _name_pairs(text, core=True)
        if text[s:e].casefold() not in never
    ]


def _deva_found(text: str, never: set[str]) -> list[Found]:
    """`_people` for a text with no capital letter: the Devanagari names only, at the same threshold."""
    out = []
    for s, e, score in _devanagari_people(text):
        value = text[s:e]
        if score >= 0.5 and value.casefold() not in never:
            out.append(Found(s, e, "PERSON", value, priority=5))
    return out


@lru_cache(maxsize=1)
def _stop_words() -> frozenset[str]:
    """The common words that are never taken along with a name."""
    from spacy.lang.en.stop_words import STOP_WORDS

    return frozenset(STOP_WORDS) | {"ask", "call", "contact", "email", "tell", "meet", "thanks", "dear", "hi"}


@lru_cache(maxsize=1)
def _analyzer() -> Any:
    from presidio_analyzer import AnalyzerEngine, EntityRecognizer, RecognizerRegistry, RecognizerResult
    from presidio_analyzer.nlp_engine import NlpEngineProvider
    from presidio_analyzer.predefined_recognizers import SpacyRecognizer

    class KfinNameRecognizer(EntityRecognizer):
        def load(self) -> None:
            return None

        def analyze(self, text: str, entities: list[str], nlp_artifacts: Any = None) -> list[Any]:
            known = _lexicon_people(text, _stop_words(), core=True)  # the others: `_more_people`
            results = [RecognizerResult("PERSON", s, e, score) for s, e, score in known]
            results += [RecognizerResult("PERSON", s, e, score) for s, e, score in _devanagari_people(text)]
            results += [
                RecognizerResult("PERSON", m.start(1), m.end(1), 0.9) for m in _HONORIFIC.finditer(text)
            ]
            return results

    import logging

    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)  # its setup warnings carry no signal
    provider = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
        }
    )
    registry = RecognizerRegistry(supported_languages=["en"])
    registry.add_recognizer(SpacyRecognizer(supported_entities=["PERSON"]))
    registry.add_recognizer(KfinNameRecognizer(supported_entities=["PERSON"], name="KfinNameRecognizer"))
    return AnalyzerEngine(nlp_engine=provider.create_engine(), registry=registry, supported_languages=["en"])


def warm_up() -> None:
    """Load the NER model at worker start rather than on the first submission."""
    _analyzer().analyze(text="Warm up", language="en")


def _name_in(text: str, start: int, end: int) -> tuple[int, str]:
    """Where the name in this span starts, and the name as it stands there. "Customer Aditya Khan": the role word stays in
    the text. Never looked up in the text again: with two spaces or a line break inside it the name was not found, or the
    same name further on was (BLD-C265)."""
    edges = " .,;:'’\""
    span = text[start:end]
    name = span.strip(edges)
    start += len(span) - len(span.lstrip(edges))
    while len(words := name.split(None, 1)) > 1 and words[0].casefold() in ROLE_WORDS:
        start += len(name) - len(words[1])
        name = words[1].rstrip()
    return start, name


def _people(text: str, never: set[str]) -> list[Found]:
    found = _analyzer().analyze(text=text, language="en", entities=["PERSON"], score_threshold=0.5)
    return _names_at(text, [(r.start, r.end) for r in found], never)


def _names_at(text: str, places: Iterable[Span], never: set[str]) -> list[Found]:
    out = []
    for s, e in places:
        start, value = _name_in(text, s, e)
        if not value or value.casefold() in never or not any(ch.isalpha() for ch in value):
            continue
        if PLATFORM_ID.fullmatch(value):
            continue
        out.append(Found(start, start + len(value), "PERSON", value, priority=5))
    return out


def _furthest(places: Iterable[Span]) -> Callable[[int], int]:
    """For a place in the text: the furthest end of those of `places` that start at it or before it."""
    at = sorted(places)
    starts = [s for s, _ in at]
    ends = [0, *accumulate((e for _, e in at), max)]
    return lambda place: ends[bisect_right(starts, place)]


def _more_people(text: str, never: set[str], known: list[Found]) -> list[Found]:
    """What all our name tables find beside `known`, which is what the name model and the first tables found (BLD-C274).
    Nothing of `known` is given up for it. A name that goes beyond every one it meets comes in their place: "Murugan Selvam"
    for "Murugan". Any other gets only what they leave. "Abhilash Customer" is longer than the name model's "R. Abhilash", and
    would let its "R." be read. "Akram Bijaya Venkataramana Verghese" goes when the last two are a colleague, and "Akram
    Bijaya" must not go with it."""
    places = {(s, e) for s, e, _ in _lexicon_people(text, _stop_words())} | set(_name_pairs(text))
    reach = _furthest((f.start, f.end) for f in known)
    return [
        f if all(reach(edge - 1) <= edge for edge in (f.start, f.end)) else replace(f, priority=6)
        for f in _names_at(text, sorted(places), never)
    ]


# ---- detection ---------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _ordinary() -> tuple[re.Pattern[str], frozenset[str]]:
    """(a word with its marks, the words people say beside a number: `names/ordinary.txt`, the roles and the rules' own
    words)."""
    word = re.compile(rf"[^\W_](?:(?!_){word_char()})*")
    said = (NAMES_DIR / "ordinary.txt").read_text(encoding="utf-8").split()
    said += [w for p in load_rules().patterns for w in p.words if word.fullmatch(w)]
    return word, ROLE_WORDS | {w.casefold() for w in said}


def _gaps(start: int, end: int, over: Iterable[Span]) -> Iterator[Span]:
    """What no place in `over` covers from `start` to `end`. One place may lie in another: a PAN in its web address."""
    for s, e in sorted(over):
        if start < min(s, end):
            yield start, min(s, end)
        start = max(start, e)
    if start < end:
        yield start, end


def left_over(at: int, value: str, over: Iterable[Span]) -> list[tuple[int, int, str]]:
    """What a find at `at` still holds outside `over`, the better finds it runs into: (start, end, the piece), whole words.
    Words only said beside a number are left out at its ends, and a piece with nothing else, or a lone letter ("a/c"), is no
    piece: a hidden value is hidden again all over the idea, and the "folio" of "folio 4125557/89" with it (BLD-F119)."""
    word, ordinary = _ordinary()
    out: list[tuple[int, int, str]] = []
    for start, end in _gaps(at, at + len(value), over):
        said = [
            w for w in word.finditer(value, start - at, end - at) if w.group(0).casefold() not in ordinary
        ]
        if any(len(w.group(0)) > 1 or w.group(0).isdigit() for w in said):
            a, b = said[0].start(), said[-1].end()
            out.append((at + a, at + b, value[a:b]))
    return out


class Placed(Protocol):
    @property
    def start(self) -> int: ...
    @property
    def end(self) -> int: ...


def meeting[F: Placed](finds: Iterable[F]) -> Callable[[int, int], list[F]]:
    """For a place in the text: those of `finds` that run into it, in the order they were given. Ready once and then looked up:
    a sheet has thousands of both, and going through all the finds for each place took minutes (BLD-C275)."""
    order = sorted(enumerate(finds), key=lambda nf: nf[1].start)
    starts = [f.start for _, f in order]
    furthest = list(accumulate((f.end for _, f in order), max))  # the end of any up to this one

    def at(start: int, end: int) -> list[F]:
        i = bisect_left(starts, end)
        out = []
        while i > 0 and furthest[i - 1] > start:
            i -= 1
            if order[i][1].end > start:
                out.append(order[i])
        return [f for _, f in sorted(out, key=lambda nf: nf[0])]

    return at


def settle[F: Placed](
    found: Iterable[F], rank: Callable[[F], int], parts: Callable[[F, list[F]], list[F]]
) -> list[F]:
    """The finds to keep, none overlapping another, in text order: the lowest `rank` first, then the longest. One that runs
    into those kept is not dropped whole: its `parts` outside them go back and compete by their own length (BLD-F119)."""
    order = count()
    queue = [(rank(f), f.start - f.end, f.start, next(order), f) for f in found if f.end > f.start]
    heapify(queue)
    chosen: list[F] = []  # in text order, and none meets another: so the ends are in order too (BLD-C275)
    while queue:
        f = heappop(queue)[-1]
        first = bisect_right(chosen, f.start, key=lambda c: c.end)
        last = bisect_left(chosen, f.end, lo=first, key=lambda c: c.start)
        if first == last:
            chosen.insert(first, f)
            continue
        for part in parts(f, chosen[first:last]):
            heappush(queue, (rank(part), part.start - part.end, part.start, next(order), part))
    return chosen


_WEB = re.compile(
    r"://|^www\.|\.(?:com|org|net|in|io|co|gov|edu|info|biz|app|dev|ai|me|us|uk|gl|gle|ly)(?![\w-])",
    re.IGNORECASE,
)


def web_addresses(text: str) -> list[tuple[int, int]]:
    """The places of the web addresses in `text`, each up to the spaces round it: "https://…", "www.…", "example.org/…"."""
    return [m.span() for m in re.finditer(r"\S+", text) if _WEB.search(m.group(0))]


def known_names(text: str) -> list[Span]:
    """The places of the names our tables know in `text`, a run of them as one; a single word only with its capital."""
    out = []
    for known, run in groupby(_latin_words(text), key=lambda w: any(w[2] in names for names in _lexicon())):
        words = list(run)
        if known and (len(words) > 1 or text[words[0][0]].isupper()):
            out.append((words[0][0], words[-1][1]))
    return out


def name_left_over(at: int, value: str, over: Iterable[Span]) -> list[tuple[int, int, str]]:
    """`left_over` for what was read as a person's name. The English name model reads some web addresses with a number in
    them whole as one ("https://example.org/lookup?pan=…", for one PAN in seven), and what is left of it would hide the
    address from everyone else (BLD-F119). So an address is no piece. The names our tables know in one are ("Sunita%20Joshi",
    "Sunita"), and a single word only with its capital. An email beside a name makes it no address: ".com" is the email's."""
    better = list(over)
    plain = "".join("x" if any(s <= i < e for s, e in better) else ch for i, ch in enumerate(value, at))
    webs = [(at + s, at + e) for s, e in web_addresses(plain)]
    out = left_over(at, value, [*better, *webs])
    for a, b in webs:
        # Between the numbers in it: a name that ran over one would be cut again for good.
        for start, end in _gaps(a, b, better):
            piece = value[start - at : end - at]
            out += [(start + s, start + e, piece[s:e]) for s, e in known_names(piece)]
    return out


def _parts(f: Found, over: list[Found], d: Directory) -> list[Found]:
    """What is left to tag of a name that runs into a number or an address ("Asha ९७६२६७१६११", read as one name). With no space
    before the number a colleague or a client has no find of their own, and gets their own tag here. What is never a person
    stays as it is, and so does a name with a colleague or a code in it. Outside a client's name the rest is a person's:
    "Rahul" of "Rahul Bajaj" beside "Bajaj Finserv" (BLD-C276). A part of a colleague's or a client's name ranks with the
    people's, and so does a client's whole name: it must not push a whole one out ("Suresh Birla", "Birla 9876543210")."""
    never = (2, 3) if f.type == "PERSON" else (2, 3, 4)
    if f.priority not in (3, 4, 5, 6) or any(c.priority in never for c in over):
        return []
    out: list[Found] = []
    for start, end, value in name_left_over(f.start, f.value, [(c.start, c.end) for c in over]):
        name = normalise_name(value)
        client = next((typ for alias, typ in d.clients.items() if normalise_name(alias) == name), None)
        if name in d.employee_names:
            out.append(Found(start, end, "KFIN_EMPLOYEE", value, 3, d.employee_names[name]))
        elif client:
            out.append(Found(start, end, client, value, 5))
        elif f.type != "PERSON":
            out.append(Found(start, end, f.type, value, 5))
        elif (
            name not in d.never_person
            and not PLATFORM_ID.fullmatch(value)
            and (
                any(ch.isalpha() for ch in value)
                or sum(ch.isdigit() for ch in value) >= 4  # a name or a date
            )
        ):
            out.append(Found(start, end, "PERSON", value, 5))
    return out


def _people_first(found: list[Found]) -> list[Found]:
    """`found`, with a client inside a longer name of a person ranked with the people's: "Sundaram" of "Meena Sundaram" is a
    customer's last name, also where a client is listed by it (BLD-C276). The longer name wins. Where nothing is left of it
    round the client's, the client is still tagged: a web address read as a name, or a name with a colleague's in it."""
    clients = {(f.start, f.end) for f in found if f.priority == 4}
    people = {(f.start, f.end) for f in found if f.type == "PERSON"} - clients
    reach = _furthest(people)
    return [replace(f, priority=5) if f.priority == 4 and f.end <= reach(f.start) else f for f in found]


def detect(
    text: str,
    d: Directory,
    *,
    kfin_domains: list[str] | None = None,
    people: bool = True,
    births: bool = True,
    more: bool = True,
) -> list[Found]:
    """Every value to tag in `text`, non-overlapping, in text order. `births`: False for hiding, which has no such kind: a
    date of birth read as part of a name stays in it, and hides with it (BLD-F119). `more`: False leaves out what only the
    second tables find (`_more_people`), to read old words as r8 read names (BLD-C279). A web address read as a name is
    still cut with all the tables."""
    domains = kfin_domains if kfin_domains is not None else get_settings().kfin_domains
    found: list[Found] = []
    for pm in scan(text, kfin_domains=domains):
        if pm.pattern_id == "dob" and not births:
            continue
        value = text[pm.start : pm.end]
        subject = d.employee_emails.get(value.lower()) if pm.pattern_id == "email" else None
        found.append(
            Found(pm.start, pm.end, PATTERN_TYPES.get(pm.pattern_id, "IDENTIFIER"), value, 1, subject)
        )
    for m in EMAIL_RE.finditer(text):  # any address, even one the pattern rules let through
        if m.group(1) is None:
            continue
        found.append(
            Found(m.start(), m.end(), "EMAIL", m.group(0), 1, d.employee_emails.get(m.group(0).lower()))
        )
    for m in CODE_RE.finditer(text):
        found.append(
            Found(
                m.start(),
                m.end(),
                "CONTRIBUTOR" if m.group(0).startswith("CTR") else "REVIEWER",
                m.group(0),
                2,
            )
        )
    if d._name_re is not None:
        for m in d._name_re.finditer(text):
            uid = d.employee_names.get(normalise_name(m.group(0)))
            found.append(Found(m.start(), m.end(), "KFIN_EMPLOYEE", m.group(0), 3, uid))
    for rx, typ in d._client_res:
        for m in rx.finditer(text):
            found.append(Found(m.start(), m.end(), typ, m.group(0), 4))
    if people:
        names = _pair_people(
            text, d.never_person
        )  # BLD-C251 (DEC-142): in lower case, whatever else the text holds
        if any(ch.isupper() for ch in text):
            names += _people(text, d.never_person)
        elif may_hold_names(text):
            # Hindi in Devanagari has no capital letters, so the gate above never opens for it (the review of BLD-C247):
            # the table alone, without the English NER model, which reads nothing in this script but noise.
            names += _deva_found(text, d.never_person)
        found += names + (_more_people(text, d.never_person, names) if more else [])

    return settle(_people_first(found), lambda f: f.priority, lambda f, over: _parts(f, over, d))
