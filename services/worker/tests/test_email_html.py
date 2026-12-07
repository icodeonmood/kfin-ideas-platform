"""Branded HTML email (DEC-061, BLD-125): every template, in the sent form (light inline, dark through the style
block) and the dark preview, matches its snapshot; values never become markup; the message is multipart.

Update the snapshots after an intended change with `UPDATE_SNAPSHOTS=1 pytest tests/test_email_html.py`."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from comms import email_html
from comms.templates import _load

REPO = Path(__file__).resolve().parents[3] / "seed" / "company-repo"
SNAPS = Path(__file__).parent / "snapshots" / "email"
BASE = "https://ideas.example"
NAMES = sorted(p.stem for p in (REPO / "comms" / "templates").glob("*.md") if p.stem != "index")


def _links() -> dict[str, str]:
    keys = ("idea", "my_ideas", "wall", "item", "request", "write", "delivery")
    return {k: f"{BASE}/{k.replace('_', '-')}" for k in keys}


SAMPLE: dict[str, Any] = {
    "recipient": {"first_name": "Kavya"},
    "idea": {
        "id": "IDEA-2026-000123",
        "one_line": "Fill the bank name from the IFSC on change-of-bank forms",
        "strength": 4,
        "next_best": ["Say who feels this most", "Add how often it happens"],
    },
    "links": _links(),
    "cluster": {
        "id": "CL-2026-0007",
        "name": "Change of bank, fewer steps",
        "description": "Ideas about shortening the change-of-bank journey",
        "other_count": 4,
        "named": True,
        "unnamed": False,
        "one_other": False,
        "many_others": True,
    },
    # DEC-111 (BLD-A222): the desk signs as a whole, so a message has no reviewer's name to fill in, only the note
    "reviewer": {"note": "A clear problem and a fair estimate."},
    "outcome": {
        "grouped": True,
        "grouped_unnamed": False,
        "linked": False,
        "standalone": False,
        "text": "Grouped",
        "reason": "It fits better with IT.",
    },
    "next_step": {"text": "The committee assesses grouped ideas in the next round."},
    "question": {"text": "How many forms a week does this affect?", "due_date": "18 Nov 2026"},
    "review": {"due_date": "16 Nov 2026"},
    "redirect": {
        "team": "IT helpdesk",
        "url": "https://helpdesk.example/new",
        "message": "This is a laptop fault.",
    },
    "breach": {"days_late": 2, "limit_wd": 5},
    "item": {
        "label": "Review of IDEA-2026-000123",
        "due_date": "16 Nov 2026",
        "owner_name": "Nikhil Rao",
        "unassigned": False,
    },
    "join": {
        "count": 3,
        "one": False,
        "many": True,
        "count_word": "three",
        "names": "Farhan and Lakshmi",
        "names_visible": True,
    },
    # DEC-113 (BLD-A231): the Ones Committee signs as one; the name stays here to show no template reads it
    "member": {"name": "Farhan Qureshi"},
    "code": {"value": "481902", "valid_minutes": 10},
    "reminder": {"share_percent": 60},
    "request": {"context": "We run a similar check at the service centres."},
    "requester": {"lob_name": "Investor servicing"},
    "solution": {"id": "SOL-2026-0003", "title": "IFSC look-up on bank forms"},
    "writeup": {"approved": True, "sent_back": False, "solution_id": "SOL-0007"},
    "one": {
        "number": 17,
        "display": "No. 17, Ananya Rao",
        "swap_until": "13 Jan 2027",
        "tier": 1,
        "tier_name": "Spark",
    },
    "tier": {
        "to": 2,
        "to_name": "Glow",
        "from_name": "Spark",
        "up": True,
        "down": False,
        "committee_message": "You saw a form everyone tolerated and refused to tolerate it.",
    },
    "ones": {
        "count": 3,
        "count_word": "three",
        "list": "No. 17, Ananya Rao; No. 18, Farhan Qureshi; One No. 19",
    },
    "removal": {
        "reason": "Membership lapsed after 12 months without a delivery, mentoring or a new accepted idea."
    },
    "delivery": {
        "label": "IFSC look-up on bank forms",
        "phase_words": "Being built",
        "mark_words": "30 days",
        "outcome_words": "Shipped",
        "milestone": "First AMC live",
        "started": True,
        "building": True,
        "shipped": False,
        "blocked": False,
        "plan_late": False,
        "measured": False,
        "resolved": False,
        "closed": False,
    },
}


def _check_snapshot(name: str, html: str) -> None:
    path = SNAPS / name
    if os.environ.get("UPDATE_SNAPSHOTS") == "1" or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        if os.environ.get("UPDATE_SNAPSHOTS") != "1":
            pytest.fail(f"new snapshot written: {name}; check it and run again")
    assert html == path.read_text(encoding="utf-8"), f"{name} changed; UPDATE_SNAPSHOTS=1 if intended"


# The renderer sets `show_number` only for the One's own induction and tier change (Ember review).
NUMBER_TEMPLATES = ("one-inducted", "one-tier-changed")


def _sample(name: str) -> dict[str, Any]:
    return {**SAMPLE, "one": {**SAMPLE["one"], "show_number": name in NUMBER_TEMPLATES}}


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("theme", ["auto", "dark"])
def test_every_template_matches_its_snapshot(name: str, theme: Any) -> None:
    email = email_html.compose(_load(REPO, name), _sample(name), BASE, theme)
    _check_snapshot(f"{name}.html" if theme == "auto" else f"{name}.dark.html", email.html)


@pytest.mark.parametrize("name", NAMES)
def test_every_template_is_safe_and_complete(name: str) -> None:
    email = email_html.compose(_load(REPO, name), _sample(name), BASE)
    html = email.html
    assert "{{" not in html and "" not in html and "<svg" not in html
    assert html.count(email_html.TAGLINE) == 1 and html.count(email_html.ENDORSEMENT) == 1
    assert f'src="{BASE}/{email_html.MARK_FILE}"' in html
    hrefs = re.findall(r'href="([^"]+)"', html)
    assert all(h.startswith(("https://", "http://")) for h in hrefs), hrefs
    assert 'width="600"' in html and "prefers-color-scheme: dark" in html and "[data-ogsc]" in html
    assert email.text.strip() and "**" not in email.text and "{{" not in email.text


def test_values_never_become_markup() -> None:
    tpl = _load(REPO, "reviewed")
    data = {
        **SAMPLE,
        "idea": {**SAMPLE["idea"], "one_line": '[win](javascript:alert(1)) **bold** <script>x</script> "q"'},
        "recipient": {"first_name": "<b>Nikhil</b>"},
        "reviewer": {"name": "Meera Iyer", "note": "[click](https://evil.example)"},
    }
    html = email_html.compose(tpl, data, BASE).html
    assert "<script>" not in html and 'href="javascript' not in html
    assert "&lt;script&gt;" in html and "&lt;b&gt;Nikhil&lt;/b&gt;" in html  # shown as typed, as text
    assert "Meera" not in html  # DEC-111: signed by the review desk, never the reviewer
    assert 'href="https://evil.example"' not in html  # a value can't make a link
    assert "**bold**" in html  # nor bold


def test_unsafe_link_addresses_are_dropped() -> None:
    tpl = _load(REPO, "one-inducted")
    data = {**SAMPLE, "links": {**SAMPLE["links"], "my_ideas": "javascript:alert(1)"}}
    html = email_html.compose(tpl, data, BASE).html
    assert "javascript:" not in html and "Open your dashboard" in html  # the words stay, the link goes


def test_the_first_link_paragraph_is_the_button_and_the_one_block_shows_the_tier() -> None:
    data = {
        k: v for k, v in _sample("one-inducted").items() if k != "tier"
    }  # an induction has no tier change
    email = email_html.compose(_load(REPO, "one-inducted"), data, BASE)
    assert email.html.count('class="em-btn-cell" bgcolor="#111111"') == 1  # one black button (DEC-101)
    assert "No. 17" in email.html and 'Tier 1<span aria-hidden="true"> ·</span> Spark' in email.html
    assert 'bgcolor="#F5863B"' in email.html
    assert "color:#F5863B" not in email.html  # the tier colour is a fill, never text (DEC-098)
    assert email.text.startswith("Your number: No. 17 (Tier 1, Spark)\n")  # the text part has it too


@pytest.mark.parametrize("name", ["one-removed", "ones-announced", "submitted"])
def test_the_number_block_is_only_for_the_ones_own_news(name: str) -> None:
    """A removal or any other message never shows a number (Ember review; the peer's invitation is retired,
    BLD-E049)."""
    email = email_html.compose(_load(REPO, name), _sample(name), BASE)
    assert "Your number" not in email.html and "Your number" not in email.text


def test_the_render_sets_show_number_only_for_the_recipient() -> None:
    from comms import render

    assert render.YOUR_NUMBER_EVENTS == ("ones.inducted", "ones.tier_changed")


def test_the_idea_card_shows_only_when_the_message_does_not_quote_the_idea() -> None:
    quoted = email_html.compose(_load(REPO, "reviewed"), SAMPLE, BASE)
    assert ">Idea</p>" not in quoted.html  # reviewed.md quotes the idea in its first line
    assert not quoted.text.startswith("Idea: ")
    card = email_html.compose(_load(REPO, "one-inducted"), _sample("one-inducted"), BASE)
    if ">Idea</p>" in card.html:  # and the text part carries the card whenever the HTML does
        assert f"Idea: {SAMPLE['idea']['one_line']}" in card.text


def test_plain_text_part() -> None:
    text = email_html.to_text(
        "Hi **Kavya**,\n\n[See your idea](https://ideas.example/idea)\n\n## Next\nSoon."
    )
    assert text == "Hi Kavya,\n\nSee your idea: https://ideas.example/idea\n\nNext\nSoon.\n"


def test_the_message_is_multipart_with_text_first() -> None:
    from comms.send import build_message

    email = email_html.compose(_load(REPO, "submitted"), SAMPLE, BASE)
    msg = build_message("kavya@kfintech.example", email)
    assert msg.get_content_type() == "multipart/alternative"
    assert [p.get_content_type() for p in msg.iter_parts()] == ["text/plain", "text/html"]


def test_digest_keeps_each_subject_as_a_heading() -> None:
    sections = [(_load(REPO, "submitted"), SAMPLE), (_load(REPO, "reviewed"), SAMPLE)]
    email = email_html.digest(sections, BASE)
    assert email.subject == "Your 1% Club update: 2 new"
    assert email.html.count("<h2") >= 2 and email.html.count(email_html.TAGLINE) == 1


def _luminance(hex_colour: str) -> float:
    rgb = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_text_colours_meet_aa(theme: str) -> None:
    p = email_html.PALETTES[theme]
    for fg in ("text", "muted", "link"):
        assert _contrast(p[fg], p["card"]) >= 4.5, (theme, fg)
        assert _contrast(p[fg], p["page"]) >= 4.5, (theme, fg, "page")  # the header sits on the page
    for fg in ("text", "muted", "link"):  # the idea card
        assert _contrast(p[fg], p["panel"]) >= 4.5, (theme, fg, "panel")
    assert _contrast(p["button_text"], p["button"]) >= 4.5
    for fg in ("text", "muted"):
        assert _contrast(p[fg], p["foot"]) >= 4.5, (theme, fg, "footer")
    # The One's panel is dark in both themes: white number, muted label.
    assert _contrast(email_html.WHITE, email_html.INK) >= 4.5
    assert _contrast(email_html.PANEL_MUTED, email_html.INK) >= 4.5


def test_the_logo_is_on_its_paper_tile_and_on_dark_only_in_dark_mode() -> None:
    """DEC-172 (BLD-D058, BLD-G023): the header is the 1% Club logo, the Balance Mark lock-up, as a hosted PNG: on its
    own paper tile, and the supplied on-dark lock-up only for mail apps in dark mode. Its alt is the name, and nothing
    types the name beside it (one logo per view, 1pc-logo-handoff DELTA.md L9)."""
    auto = email_html.compose(_load(REPO, "reviewed"), SAMPLE, BASE).html
    assert "email-logo-on-paper@2x.png" in auto
    # The on-dark logo is only for mail apps in dark mode, and Outlook desktop never sees it.
    head, dark = auto.split("<!--[if !mso]><!-->", 1)
    assert (
        "email-logo-on-dark@2x.png" not in head
        and "email-logo-on-dark@2x.png" in dark.split("<!--<![endif]-->")[0]
    )
    dark_preview = email_html.compose(_load(REPO, "reviewed"), SAMPLE, BASE, theme="dark").html
    assert "email-logo-on-dark@2x.png" in dark_preview and "email-logo-on-paper@2x.png" not in dark_preview
    for page, count in ((auto, 2), (dark_preview, 1)):
        header = page.split('class="em-card"', 1)[0].split("<body", 1)[1]
        logos = re.findall(r"<img\b[^>]*>", header)
        assert len(logos) == count
        assert all('width="82" height="24" alt="1% Club"' in tag for tag in logos), logos
        assert ">1% Club<" not in header and "email-mark" not in page


def _classes(html: str) -> set[str]:
    return {c for group in re.findall(r'class="([^"]+)"', html) for c in group.split()}


def test_the_dark_style_block_covers_every_class_used() -> None:
    """Every template, the digest and the Ember: each class has a dark rule, and each colour or background class
    has an Outlook.com rule too ([data-ogsc] for words, [data-ogsb] for grounds)."""
    pages = [email_html.compose(_load(REPO, n), _sample(n), BASE).html for n in NAMES]
    pages.append(
        email_html.digest([(_load(REPO, "submitted"), SAMPLE), (_load(REPO, "reviewed"), SAMPLE)], BASE).html
    )
    from ember import render as ember_render
    from tests.test_ember import ISSUE

    pages.append(ember_render.compose(ISSUE, BASE, f"{BASE}/ember/1").html)
    media = email_html._DARK_CSS.split("} }", 1)[0]  # the prefers-color-scheme block
    words = {"em-text", "em-muted", "em-link", "em-btn", "em-mark-light", "em-mark-dark"}
    grounds = {"em-page", "em-card", "em-panel", "em-btn-cell", "em-foot"}
    for html in pages:
        for c in _classes(html):
            assert f".{c} " in media, c
            if c in words:
                assert f"[data-ogsc] .{c} " in email_html._DARK_CSS, c
            if c in grounds:
                assert f"[data-ogsb] .{c} " in email_html._DARK_CSS, c


def test_the_arrow_and_the_middle_dot_are_not_read_aloud() -> None:
    """Display marks the renderer adds are hidden from screen readers; the words are the template's (BLD-A170)."""
    html = email_html.compose(_load(REPO, "one-inducted"), _sample("one-inducted"), BASE).html
    for mark in ("→", "·"):
        for m in re.finditer(mark, html):
            before = html[: m.start()]
            assert before.rfind('<span aria-hidden="true">') > before.rfind("</span>"), mark


def test_the_ember_uses_the_one_black_button() -> None:
    from ember import render as ember_render
    from tests.test_ember import ISSUE

    html = ember_render.compose(ISSUE, BASE, f"{BASE}/ember/1").html
    assert 'class="em-btn-cell" bgcolor="#111111"' in html and "#2B5BFF" not in html


def test_dec113_the_reconsidered_email_signs_as_the_ones_committee() -> None:
    """DEC-113 (BLD-A231): the old route's `idea.reconsidered` email (template 1.3) signs "The Ones Committee, 1% Club",
    never the member who changed the outcome, even when a member's name is in the data."""
    tpl = _load(REPO, "reconsidered")
    raw = (REPO / "comms" / "templates" / "reconsidered.md").read_text(encoding="utf-8")
    assert tpl.version == "1.3" and "signed_as: 'The Ones Committee, 1% Club'" in raw and "member." not in raw
    email = email_html.compose(tpl, _sample("reconsidered"), BASE)
    assert "The Ones Committee, 1% Club" in email.text and "The Ones Committee, 1% Club" in email.html
    for seen in (email.subject, email.text, email.html):
        assert "Farhan" not in seen and "Qureshi" not in seen
