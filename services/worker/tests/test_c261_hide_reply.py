"""L-HIDE.rules/6 and /7 (lane C, BLD-C261, W-764): only "Show it" and "Hide it" reply with the draft's number
(`as_of`); the review desk's "Hide this" replies as before, and a refused press reads no number. Pure unit tests, no
database; the number itself is pinned by the DB test in test_c261_worker_db.py. Synthetic values only."""

from __future__ import annotations

import contextlib
import json
from typing import Any

import pytest
from fastapi.responses import JSONResponse

from hide import api, core, desk

DETAIL = {"id": "h-1", "kind": "folio", "masked": "Folio ••••89", "state": "hidden"}


def _json(r: JSONResponse) -> Any:
    return json.loads(bytes(r.body))


class _Conn:
    def transaction(self) -> contextlib.AbstractContextManager[None]:
        return contextlib.nullcontext()


@pytest.fixture
def numbered(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The ideas whose reply read the number."""
    calls: list[str] = []
    monkeypatch.setattr(api, "connect", lambda **_k: contextlib.nullcontext(_Conn()))

    def with_number(_conn: Any, idea_uuid: str, body: dict[str, Any]) -> dict[str, Any]:
        calls.append(idea_uuid)
        return {**body, "as_of": 7}

    monkeypatch.setattr(api, "_with_number", with_number)
    return calls


def test_bld_c261_the_desks_hide_this_replies_without_a_number(
    numbered: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desk, "desk_hide", lambda *_a, **_k: dict(DETAIL))
    out = api.desk_hide(
        "IDEA-1", {"source": {"kind": "message", "id": "m-1"}, "start": 0, "end": 4, "by": "u-9"}
    )
    assert out.status_code == 200
    assert _json(out) == DETAIL
    assert numbered == []


def test_bld_c261_show_it_and_hide_it_reply_with_the_number(
    numbered: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desk, "show", lambda *_a, **_k: {**DETAIL, "state": "shown"})
    monkeypatch.setattr(desk, "hide_again", lambda *_a, **_k: dict(DETAIL))
    shown = api.show("IDEA-1", "h-1", {"reason": "made_up_example", "by": "u-1"})
    hidden = api.hide_again("IDEA-1", "h-1", {"by": "u-1"})
    assert _json(shown) == {**DETAIL, "state": "shown", "as_of": 7}
    assert _json(hidden) == {**DETAIL, "as_of": 7}
    assert numbered == ["IDEA-1", "IDEA-1"]


def test_bld_c261_a_refused_show_it_reads_no_number(
    numbered: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise core.HideError(403, "forbidden")

    monkeypatch.setattr(desk, "show", refuse)
    out = api.show("IDEA-1", "h-1", {"reason": "made_up_example", "by": "u-1"})
    assert out.status_code == 403
    assert _json(out)["error"]["code"] == "forbidden"
    assert numbered == []
