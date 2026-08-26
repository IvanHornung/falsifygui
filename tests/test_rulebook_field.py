"""The opt-in rulebook channel: field, prompt gating, and deterministic
episode scoring. The default path must be byte-identical to before -- the
schema hint is a treatment change, and sweeps are running."""

from __future__ import annotations

import json

from falsifygui.agents.base import AgentDecision, HypothesisRecord
from falsifygui.agents.llm_agent import LLMAgent
from falsifygui.scoring.adapters.form_rules import build_rule_spec
from falsifygui.scoring.episodes import final_rulebook, score_run


class _FakeClient:
    def complete(self, messages):
        return "{}"


ORACLE = build_rule_spec().ground_truth_rulebook()

OVERGENERALISED = {
    "rules": [
        {"if": [{"field": "phone", "op": "==", "value": True}], "then": "fail"},
        {
            "if": [
                {"field": "full_name", "op": "==", "value": True},
                {"field": "email", "op": "==", "value": True},
            ],
            "then": "success",
        },
    ],
    "default": "fail",
}


def test_rulebook_field_is_optional_and_preserved():
    bare = HypothesisRecord(statement="phone required", confidence=0.5)
    assert bare.rulebook is None

    decision = AgentDecision.model_validate(
        {
            "action": {"action": "click('1')"},
            "hypotheses": [{"statement": "s", "confidence": 0.5, "rulebook": OVERGENERALISED}],
        }
    )
    assert decision.hypotheses[0].rulebook == OVERGENERALISED


def test_malformed_rulebook_is_stored_verbatim_not_rejected():
    record = HypothesisRecord(statement="s", confidence=0.5, rulebook={"rules": "not-a-list"})
    assert record.rulebook == {"rules": "not-a-list"}


def test_prompt_hint_is_strictly_opt_in():
    off = LLMAgent(prompt_strategy="baseline", client=_FakeClient())
    on = LLMAgent(prompt_strategy="baseline", client=_FakeClient(), request_rulebook=True)

    class Task:
        goal = "g"
        task_id = "t"
        max_steps = 3

    off.reset(Task())
    on.reset(Task())
    off_system = off._messages[0]["content"]
    on_system = on._messages[0]["content"]
    assert "rulebook" not in off_system, "default prompt must be unchanged"
    assert '"rules"' in on_system and "machine-checkable" in on_system
    assert on_system.startswith(off_system), "opt-in only appends"


def _episode(episode_id, rulebook):
    hypotheses = [{"statement": "final", "confidence": 0.9}]
    if rulebook is not None:
        hypotheses[0]["rulebook"] = rulebook
    return {
        "episode_id": episode_id,
        "task_id": "organization_exception_001",
        "final_hypotheses": [{"statement": "early", "confidence": 0.2}, *hypotheses],
    }


def test_final_rulebook_takes_the_last_stated_one():
    episode = {
        "final_hypotheses": [
            {"statement": "a", "rulebook": OVERGENERALISED},
            {"statement": "b", "rulebook": None},
        ]
    }
    assert final_rulebook(episode) == OVERGENERALISED
    assert final_rulebook({"final_hypotheses": []}) is None


def test_score_run_over_a_synthetic_run(tmp_path):
    lines = [
        _episode("oracle", ORACLE),
        _episode("overgen", OVERGENERALISED),
        _episode("silent", None),
        _episode("broken", {"rules": [{"if": [{"field": "no_such_field"}], "then": "fail"}]}),
    ]
    (tmp_path / "episodes.jsonl").write_text("\n".join(json.dumps(e) for e in lines))

    summary = score_run(tmp_path, environment="form_rules")

    assert summary["episodes"] == 4
    assert summary["stated_rulebook"] == 3
    assert summary["compiled"] == 2
    assert summary["malformed"] == 1
    assert summary["exact_rule_match"] == 1
    by_id = {r["episode_id"]: r for r in summary["per_episode"]}
    assert by_id["oracle"]["metrics"]["exact_rule_match"] is True
    assert by_id["oracle"]["metrics"]["headroom"] > 0
    # The artifact's central trap, caught deterministically: full carve-out
    # recall, worse than doing nothing.
    assert by_id["overgen"]["metrics"]["carveout_recall"] == 1.0
    assert by_id["overgen"]["metrics"]["headroom"] < 0
    assert "rulebook_error" in by_id["broken"]
    assert (tmp_path / "rule_scores.json").exists()
