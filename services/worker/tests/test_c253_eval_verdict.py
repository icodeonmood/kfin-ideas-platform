"""BLD-C253: the eval runner's regression check (`evalrunner.__main__._verdict`) reads each model gate the right way.
A share (an accuracy, a recall) that falls since the last passing report on the same route is a regression. A gate
the runner names in `lower_is_better` (draft-part's counts of cases, gatekeeper's false-block rate) regresses when
it rises, and falling is a gain. Before BLD-C253 only a name ending in "rate" with "block" in it read that way, so
draft-part's counts were read backwards: a count that fell failed the run (and `--switch-off-failing` would have
switched the agent off), while a count that rose passed. No database: the reports are files in a temporary folder."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest

from evalrunner import __main__ as main_mod
from evalrunner import common, draft_part, gatekeeper, paste

DRAFT_GATES = (
    "ungrounded_after_gateway",
    "out_of_list",
    "tags_in_text",
    "expectations",
    "dropped",
    "first_attempt_problems",
    "kind_accuracy",
)


def _draft(**metrics: Any) -> dict[str, Any]:
    m = {
        "cases": 12,
        "errors": 0,
        "ungrounded_after_gateway": 0,
        "out_of_list": 0,
        "tags_in_text": 0,
        "dropped": 1,
        "first_attempt_problems": 2,
        "expectations": 0.9,
        "kind_accuracy": 0.9,
        **metrics,
    }
    return {
        "agent": "draft-part",
        "metrics": m,
        "model_gates": dict.fromkeys(DRAFT_GATES, True),
        "harness_gates": {"no_errors": True, "checks_hold": True},
        "lower_is_better": list(draft_part.LOWER_IS_BETTER),
    }


def _gatekeeper(**metrics: Any) -> dict[str, Any]:
    m = {"cases": 40, "personal_data_recall": 1.0, "false_block_rate": 0.02, "kind_accuracy": 0.9, **metrics}
    return {
        "agent": "gatekeeper",
        "metrics": m,
        "model_gates": dict.fromkeys(("personal_data_recall", "false_block_rate", "kind_accuracy"), True),
        "harness_gates": {"no_errors": True},
        "lower_is_better": list(gatekeeper.LOWER_IS_BETTER),
    }


@pytest.fixture
def reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(common, "REPORTS", tmp_path)
    return tmp_path


def _passed_before(folder: Path, body: dict[str, Any]) -> None:
    """The last passing report on the anthropic route, as a report written before BLD-C253 looks: no
    `lower_is_better`, because the direction is read from the new run's result."""
    old = {k: v for k, v in body.items() if k != "lower_is_better"}
    old.update({"route": "anthropic", "passed": True})
    (folder / f"{body['agent']}-0.2.1-20261130-090000.json").write_text(json.dumps(old), encoding="utf-8")


def test_bld_c253_a_draft_part_count_that_falls_is_a_gain_not_a_regression(reports: Path) -> None:
    _passed_before(reports, _draft(dropped=1, first_attempt_problems=2))
    assert main_mod._verdict(_draft(dropped=0, first_attempt_problems=1), "anthropic") == (True, [])


def test_bld_c253_a_draft_part_count_that_rises_is_a_regression_even_inside_its_gate(reports: Path) -> None:
    # dropped_max is 1 and first_attempt_problems_max 2: both still pass their gates, and both got worse.
    _passed_before(reports, _draft(dropped=0, first_attempt_problems=1))
    ok, failed = main_mod._verdict(_draft(dropped=1, first_attempt_problems=2), "anthropic")
    assert not ok and failed == ["regression:dropped", "regression:first_attempt_problems"]
    assert main_mod._verdict(_draft(dropped=1, first_attempt_problems=2), "bedrock") == (
        True,
        [],
    )  # no baseline


def test_bld_c253_a_draft_part_share_still_regresses_when_it_falls(reports: Path) -> None:
    _passed_before(reports, _draft(expectations=0.9, kind_accuracy=0.9))
    ok, failed = main_mod._verdict(_draft(expectations=0.85, kind_accuracy=0.95), "anthropic")
    assert not ok and failed == ["regression:expectations"]
    # Nothing measured now (no case with expectations) is no number to compare: the gate itself says FAIL.
    assert main_mod._verdict(_draft(expectations=None), "anthropic") == (True, [])


def test_bld_c253_gatekeeper_false_block_rate_still_reads_lower_as_better(reports: Path) -> None:
    _passed_before(reports, _gatekeeper(false_block_rate=0.02))
    assert main_mod._verdict(_gatekeeper(false_block_rate=0.04), "anthropic") == (
        False,
        ["regression:false_block_rate"],
    )
    assert main_mod._verdict(_gatekeeper(false_block_rate=0.0), "anthropic") == (True, [])
    ok, failed = main_mod._verdict(_gatekeeper(kind_accuracy=0.86), "anthropic")
    assert not ok and failed == ["regression:kind_accuracy"]


def test_bld_c253_the_runners_lists_match_the_gates_that_compare_with_at_most() -> None:
    """One more check that the lists stay right: the paste block's GATES (BLD-C249) writes each gate's comparison,
    and the gates compared with "<=" are exactly the ones each runner names as lower-is-better. BLD-C258: every agent
    GATES names is checked, so a "<=" gate added for a new agent (or the judge) cannot read backwards unnoticed."""
    agents = sorted({a for a, _gate in paste.GATES})
    assert {"draft-part", "gatekeeper", "judge"} <= set(agents)
    for agent in agents:
        runner = importlib.import_module(f"evalrunner.{agent.replace('-', '_')}")
        at_most = {
            gate for (a, gate), (_key, op, _default) in paste.GATES.items() if a == agent and op == "<="
        }
        assert at_most == set(getattr(runner, "LOWER_IS_BETTER", ())), agent
