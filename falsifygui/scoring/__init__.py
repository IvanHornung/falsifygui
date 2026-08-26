"""Deterministic rule scoring: compile a submitted rulebook to a predicate and
compare it to ground truth over an enumerated state space.

Pure stdlib. No Flask, no browser, no dependency on either source repo.
"""
from .fields import FieldSchema, FieldSpec, parse_field, state_key
from .grid_scorer import (
    baseline_0_rulebook,
    carveout_regions,
    oracle_rulebook,
    score_rulebook,
)
from .rulebook import RulebookError, compile_rulebook, validate_rulebook
from .spec import CarveOut, RuleSpec, TaskInstance
from .validate import RegionBalanceReport, assert_region_balance, check_region_balance

__all__ = [
    "FieldSchema", "FieldSpec", "parse_field", "state_key",
    "RulebookError", "compile_rulebook", "validate_rulebook",
    "CarveOut", "RuleSpec", "TaskInstance",
    "score_rulebook", "carveout_regions", "baseline_0_rulebook", "oracle_rulebook",
    "RegionBalanceReport", "check_region_balance", "assert_region_balance",
]
