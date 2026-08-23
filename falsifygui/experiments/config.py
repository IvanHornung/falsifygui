"""Experiment configuration schema, loaded from YAML (configs/*.yaml).

Mirrors the structure in the README's example configs. `--set key=value`
CLI overrides (dotted paths) are applied on top of the loaded YAML before
validation, so `prompt_strategy` or `agent.max_steps` etc. can be tweaked per run
without editing the file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, model_validator


class EnvironmentConfig(BaseModel):
    name: str = "form_rules"
    base_url: str = "http://127.0.0.1:8000"
    feedback_level: Literal["sparse", "moderate", "explicit"] = "moderate"
    # When set (0-9), overrides feedback_level with a graded-opacity message
    # generated from the violated constraint -- see environments/form_rules
    # /feedback.py. 0 = fully explicit, 9 = "Error." None = use feedback_level.
    feedback_opacity: int | None = None
    reset_between_tasks: bool = True


class TasksConfig(BaseModel):
    order: list[str]
    order_mode: Literal["fixed", "seeded_random"] = "fixed"


class AgentConfig(BaseModel):
    type: Literal["scripted", "llm"] = "scripted"
    # Canonical model selection: a preset name from configs/models/ (e.g.
    # "grok-4.3"), or a mapping ({preset: ..., temperature: ...} or a fully
    # inline definition). Resolved by falsifygui.models.resolve_model; no
    # environment fallback, no silent default.
    model: str | dict[str, Any] | None = None
    # Legacy path (model is None): raw request-model string, resolved by the
    # client's historical env-fallback chain. Kept so pre-ModelConfig configs
    # and sweep scripts run unchanged.
    model_name: str | None = None
    max_steps: int = 14
    # Ask the LLM agent to also state each hypothesis as a machine-checkable
    # rulebook (scored deterministically by falsifygui.scoring -- see
    # `falsifygui score-rulebooks`). Off by default: the extra schema text in
    # the system prompt is a treatment change, not just instrumentation.
    request_rulebook: bool = False
    # 0.0 matches every prior experiment in this repo (deterministic decoding).
    # A nonzero value is what makes repeat runs an actual sample instead of a
    # repeat of the same single trajectory -- see the replicate-based reports.
    # None = defer to the model preset's own temperature (new path only).
    temperature: float | None = 0.0


class LoggingConfig(BaseModel):
    output_dir: str
    save_html_snapshots: bool = False
    save_screenshots: bool = False
    save_observations: bool = True


class EvaluationConfig(BaseModel):
    confidence_bins: int = 10
    terminate_on_success: bool = True


LEGACY_STRATEGY_VALUES = {"standard": "baseline", "falsification": "counterexample"}


class ReplicateConfig(BaseModel):
    """The knob whose absence made the first opacity result a step function.

    At temperature 0 with n tasks per cell, the only representable outcomes
    are k/n for k <= n -- with n=2 that is a cliff by construction, before
    any model runs. One deterministic reference run plus N sampled runs is
    the design that turns a cell back into a distribution with error bars.
    """

    # Arms pinned to temperature 0.0: a reference trajectory, not a sample.
    deterministic: int = 1
    # Arms at sampling_temperature: the ones error bars come from.
    sampled: int = 4
    sampling_temperature: float = 0.7


class ExperimentConfig(BaseModel):
    experiment_name: str
    # Canonical name for the manipulated variable. The legacy spelling --
    # `condition: standard | falsification` -- is still accepted (key and
    # values) so every shipped config and sweep script keeps working; it is
    # normalized here so nothing downstream ever sees the old vocabulary.
    prompt_strategy: Literal["baseline", "counterexample"]
    seed: int = 42
    memory_mode: Literal["persistent", "reset_each_task"] = "persistent"
    # Persistent memory across a multi-task curriculum is the transfer
    # manipulation when it is chosen, and silent cross-task contamination
    # when it is inherited. In the replicated schema it must be chosen.
    allow_carryover: bool = False
    # Presence of this block switches `falsifygui run` from one run to the
    # replicated cell design (see experiments/replicates.py).
    replicates: ReplicateConfig | None = None

    environment: EnvironmentConfig = EnvironmentConfig()
    tasks: TasksConfig
    agent: AgentConfig = AgentConfig()
    logging: LoggingConfig
    evaluation: EvaluationConfig = EvaluationConfig()

    @model_validator(mode="before")
    @classmethod
    def _accept_legacy_condition(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if "prompt_strategy" not in data and "condition" in data:
            data["prompt_strategy"] = data.pop("condition")
        data.pop("condition", None)  # both given: canonical wins
        value = data.get("prompt_strategy")
        if isinstance(value, str):
            data["prompt_strategy"] = LEGACY_STRATEGY_VALUES.get(value, value)
        return data

    @model_validator(mode="after")
    def _memory_mode_is_a_choice_not_an_inheritance(self) -> ExperimentConfig:
        multi_task = len(self.tasks.order) > 1
        carryover = self.memory_mode == "persistent" and multi_task
        if self.replicates is not None:
            # New schema: where the paper's numbers get made, the contract is
            # hard. Contamination has to be chosen out loud.
            if "memory_mode" not in self.model_fields_set:
                raise ValueError(
                    "a replicated experiment must set memory_mode explicitly "
                    "(persistent or reset_each_task); the default is not a decision"
                )
            if carryover and not self.allow_carryover:
                raise ValueError(
                    "memory_mode: persistent with more than one task carries agent "
                    "memory across tasks. If that transfer is the manipulation, say "
                    "so with allow_carryover: true; otherwise use reset_each_task."
                )
        elif carryover:
            # Legacy schema: every shipped config does this on purpose or by
            # inheritance, and breaking 40 working configs on migration day is
            # worse than warning on them. The hard error lives above.
            import warnings

            warnings.warn(
                f"{self.experiment_name}: memory_mode is 'persistent' across "
                f"{len(self.tasks.order)} tasks -- task N's agent memory includes "
                "task N-1. Fine if transfer is the point; add replicates: and "
                "allow_carryover: true to make it explicit, or set reset_each_task.",
                UserWarning,
                stacklevel=2,
            )
        return self


def _set_dotted(data: dict, dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    node = data
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def _coerce_scalar(value: str) -> Any:
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        pass
    return value


def load_config(path: str | Path, overrides: dict[str, str] | None = None) -> ExperimentConfig:
    """Loads and validates an experiment config, applying dotted-path overrides.

    `overrides` values are strings (as they arrive from the CLI, e.g.
    `--set agent.max_steps=5`) and are coerced to bool/int/float/str.
    """
    raw = yaml.safe_load(Path(path).read_text())
    for dotted_key, value in (overrides or {}).items():
        _set_dotted(raw, dotted_key, _coerce_scalar(value))
    return ExperimentConfig.model_validate(raw)
