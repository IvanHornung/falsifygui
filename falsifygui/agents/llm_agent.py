"""Optional ReAct-style LLM agent adapter.

Provider-agnostic in the sense that it talks to any OpenAI-compatible chat
completions endpoint (OpenAI itself, Azure OpenAI, or a local/self-hosted
OpenAI-compatible server) by configuring `OPENAI_BASE_URL`. It is entirely
optional: the `openai` package is only imported lazily inside
`OpenAICompatibleClient`, so importing this module -- and everything built
on top of it -- works with no API key and no `openai` package installed.
Tests inject a fake client instead of calling out to a real API.
"""

from __future__ import annotations

import json
import os
import time
from typing import Protocol

from .base import AgentAction, AgentDecision, AgentEpisodeReport, HypothesisRecord, Observation, TaskSpec
from .prompts import get_system_prompt

# Long enough to ride out a sustained provider rate limit during an unattended
# overnight sweep, rather than the SDK default of a couple of quick retries.
#
# Raised from 8 to 12 on 2026-08-21 after a run still died at 8. The cause was
# concurrency, not a transient spike: five sweeps were sharing one deployment,
# so the limit was continuous rather than momentary and ~6.6 min of cumulative
# backoff was not enough to outlast it. 12 attempts gives ~17 min. Note that
# retrying is the wrong lever past a point -- the real fix is fewer concurrent
# consumers of one deployment, since total throughput is capped by the
# deployment and extra processes only queue. This buys robustness for the
# unattended case; it does not make over-subscription free.
_MAX_RETRIES = 12
_RETRY_BASE_DELAY_S = 5.0
_RETRY_MAX_DELAY_S = 120.0


def _retry_after_seconds(exc: Exception) -> float | None:
    """Reads a Retry-After header off an SDK error, if present and numeric."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    try:
        # cap it: a provider occasionally returns a very long window, and a
        # sweep that sleeps 20 minutes on one call is worse than failing it.
        return min(float(raw), _RETRY_MAX_DELAY_S) if raw else None
    except (TypeError, ValueError):
        return None

# Keep the transcript bounded (see README "Known limitations"), but never
# truncate a single task's transcript mid-episode: must stay >= 2 * max_steps + 2
# (2 messages per step, plus the system + task messages) for the configured
# agent.max_steps (currently 14, see configs/*.yaml and
# experiments/config.py::AgentConfig.max_steps). This is a soft coupling
# between two constants in two different files -- TODO: derive one from the
# other (e.g. pass max_steps into the agent) instead of hand-keeping them in
# sync.
MAX_HISTORY_MESSAGES = 32


class LLMClient(Protocol):
    """Minimal interface the agent needs. Swap in a fake for tests."""

    def complete(self, messages: list[dict]) -> str:
        """Returns the raw text content of the model's reply."""
        ...


class OpenAICompatibleClient:
    """Thin wrapper around the `openai` SDK, requesting a JSON-object reply."""

    def __init__(self, model_name: str | None = None, temperature: float = 0.0) -> None:
        try:
            import openai
        except ImportError as exc:  # pragma: no cover - exercised only without the optional dep
            raise RuntimeError(
                "The LLM agent requires the optional 'openai' dependency. "
                "Install it with: pip install 'falsifygui[llm]'"
            ) from exc

        base_url = os.environ.get("OPENAI_BASE_URL")
        # Detect Azure OpenAI (api type or openai.azure.com in base_url)
        api_type = os.environ.get("OPENAI_API_TYPE")
        api_version = os.environ.get("OPENAI_API_VERSION")
        is_azure = api_type == "azure" or (base_url and "openai.azure.com" in base_url)

        # GEMINI_API_KEY and OPENAI_API_KEY can both be set at once (one per
        # provider this repo has used), so the choice must follow which
        # provider is actually active rather than a fixed preference order --
        # sending the Gemini key to Azure (or vice versa) is a silent
        # AuthenticationError, not an obviously-wrong-key error. Azure always
        # needs its own subscription key; only the non-Azure (OpenAI-
        # compatible, e.g. Gemini) path falls back across both.
        api_key = (
            os.environ.get("OPENAI_API_KEY")
            if is_azure
            else (os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY"))
        )
        if not api_key:
            raise RuntimeError(
                "No LLM API key set. Set GEMINI_API_KEY or OPENAI_API_KEY if you want to use the LLM agent."
            )

        if is_azure:
            # AzureOpenAI wants the bare resource endpoint (it appends its
            # own /openai/deployments/<model>/... path); a base_url copied
            # from Azure AI Studio commonly includes a trailing /openai/v1,
            # which turns a real "no such deployment" error into an opaque
            # generic 404 instead of the actionable DeploymentNotFound.
            azure_endpoint = base_url.split("/openai/")[0] if base_url else base_url
            self._client = openai.AzureOpenAI(
                api_key=api_key,
                api_version=api_version or "2023-05-15",
                azure_endpoint=azure_endpoint,
            )
        else:
            # Use standard OpenAI for other providers
            self._client = openai.OpenAI(api_key=api_key, base_url=base_url)
        # Default to Gemini model unless overridden
        self.model_name = model_name or os.environ.get("MODEL_NAME", "gemini-3.6-flash")
        self.temperature = temperature

    def complete(self, messages: list[dict]) -> str:
        # `messages` is intentionally loosely typed (list[dict]) so LLMClient
        # stays provider-agnostic; that's looser than openai's precise
        # per-role TypedDicts, hence the ignore rather than tying this
        # protocol to one SDK's types.
        #
        # Retry on 429 is not optional for the sweep scripts: a provider rate
        # limit is transient, but an unhandled one propagates out of the agent
        # loop and kills the whole CLI invocation -- losing every remaining
        # task in that run, not just the one step. Observed 2026-08-20: an
        # isolation-2 billing_form sweep died at run 2/20 this way. The
        # environments whose tasks resolve in few steps are the ones most
        # exposed, since they issue requests far faster than a slow
        # 14-step-per-episode run does, so the sweeps least likely to be
        # watched are the ones most likely to need this.
        import openai

        delay = _RETRY_BASE_DELAY_S
        last_exc: Exception | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = self._client.chat.completions.create(
                    model=self.model_name,
                    messages=messages,  # type: ignore[call-overload]
                    response_format={"type": "json_object"},
                    temperature=self.temperature,
                )
                return response.choices[0].message.content or "{}"
            except (openai.RateLimitError, openai.APITimeoutError, openai.APIConnectionError) as exc:
                last_exc = exc
                if attempt == _MAX_RETRIES - 1:
                    break
                # Honour Retry-After when the provider sends one; it knows the
                # actual window better than any local backoff schedule does.
                wait = _retry_after_seconds(exc) or delay
                print(
                    f"[llm] {type(exc).__name__}, retrying in {wait:.0f}s "
                    f"(attempt {attempt + 1}/{_MAX_RETRIES})",
                    flush=True,
                )
                time.sleep(wait)
                delay = min(delay * 2, _RETRY_MAX_DELAY_S)
        raise RuntimeError(
            f"LLM request failed after {_MAX_RETRIES} attempts: {last_exc}"
        ) from last_exc


_DECISION_SCHEMA_HINT = """\
Respond with a single JSON object (no other text) matching this shape:
{
  "action": {"action": "<one browser action, e.g. click('23') or fill('12', 'text')>"},
  "hypotheses": [
    {
      "statement": "<a provisional rule you believe governs this interface>",
      "confidence": <float 0.0-1.0>,
      "evidence_for": ["..."],
      "evidence_against": ["..."],
      "scope_conditions": ["..."],
      "proposed_test": "<a low-cost diagnostic action, or null>"
    }
  ],
  "expected_outcome": "<what you expect this action to change>",
  "is_counterexample_test": <true/false>,
  "rationale_summary": "<one or two sentences>"
}

The bid in brackets before each element, e.g. [45], must be passed as a
QUOTED STRING even though it looks like a number: click('45'), not
click(45) -- the latter is a runtime error, not just a style issue.

If "Last action error" is non-empty, your previous action did not succeed.
Do not repeat the exact same action -- diagnose what went wrong (wrong bid,
wrong syntax, wrong element) and try something different.

An action can also fail silently: it executes with no error, but the page
does not change (e.g. clearing a field that was already empty). That is not
progress. If you already made a correction on a prior step, the next step
should test it -- normally by submitting the form again -- not repeat the
same edit.
"""

_STUCK_NUDGE = (
    "\nNote: the page is identical to your previous turn and your last "
    "action produced no error. Repeating it again will not help -- you "
    "already made that change. If you were correcting a field, submit the "
    "form now to test the fix. Otherwise, take a genuinely different "
    "action than your last one."
)

# Escalating follow-up once the model has gone several turns without
# clicking submit at all -- not just repeating one identical action, but
# editing a *cycle* of different fields (e.g. address -> city -> postal ->
# address -> ...) without ever testing any of it. That cycling case defeats
# exact-text page comparison (each single step's page text is legitimately
# different from the one right before it -- only every Nth step, at the top
# of the cycle, repeats), so this is driven by a cycle-length-agnostic
# signal instead: how many consecutive actions were NOT a submit attempt.
# Observed directly (opacity=2 replicate experiment, 2026-08-12, and again
# verifying the first fix attempt): both the exact-repeat and the
# multi-field-cycle variants happen in practice, and only tracking exact
# repeats misses the second one entirely.
_NO_SUBMIT_NUDGE = (
    "\nYou have taken {count} actions in a row without clicking submit. "
    "Editing fields is not itself progress -- the only way to find out "
    "whether an edit fixed anything is to submit and read the result. "
    "Submit the form on this turn."
)

# Convention shared with runner.py::_attach_heuristic_counterexample_flags:
# in this environment, click(...) is only ever used on the submit button
# (all other fields use fill/select_option), so "did the last action start
# with click(" is a safe, cheap proxy for "was that a submit attempt."
def _is_submit_action(action: str) -> bool:
    return action.startswith("click(")


# After this many consecutive non-submit turns (soft nudge once the page
# stops changing, then escalating no-submit nudges), stop calling the model
# entirely and give up -- burning the rest of the step budget on a pattern
# that has never once self-corrected in testing wastes real API calls for
# no additional signal.
STUCK_GIVE_UP_THRESHOLD = 6

# Sibling pattern to the no-submit streak: the model resubmits every 1-2
# turns (so _turns_since_submit keeps resetting to 0 and never trips the
# threshold above) but only ever edits one field between submits, cycling
# cosmetic variations of the same value (e.g. reformatting a phone number
# five different ways) without ever considering a structurally different
# hypothesis. Observed directly (opacity_3 replicate, organization_exception_001,
# falsifygui/agents/llm_agent.py -- see episodes.jsonl): all 30 steps
# alternated fill(same bid) / click(submit), every hypothesis about "format".
REPEATED_RESUBMIT_GIVE_UP_THRESHOLD = 3

# All three nudges above, and both give-up thresholds, are HARNESS
# INTERVENTIONS: text the runtime injects into the agent's context that no
# condition in the experiment asked for. They are on by default because they
# were added to stop real, observed pathologies burning real API calls -- but
# they are not free, and two properties make them a measurement hazard rather
# than a mere implementation detail:
#
#   1. They are condition-blind. _RESUBMIT_LOOP_NUDGE in particular tells the
#      agent to "consider structurally different hypotheses" after a category
#      of fix has failed -- which is a paraphrase of the paragraph that
#      DISTINGUISHES the falsification system prompt from the standard one
#      (both were added in the same commit, 16ad1f7). So the harness
#      administers part of the treatment to the control arm.
#   2. They fire almost exclusively in the zero-fact opacity cells: replayed
#      over the 2,666 logged exception episodes, _RESUBMIT_LOOP_NUDGE fired in
#      0/766 episodes at opacity 0-2 and ~15% of every cell at opacity 4-9 --
#      i.e. exactly the cells every headline result is computed from. It also
#      fired MORE often in `standard` (175/1360) than in `falsification`
#      (129/1306), p=0.017, which would attenuate any real prompting effect
#      toward the null by construction.
#
# FALSIFYGUI_DISABLE_NUDGES=1 turns all of it off -- no nudge text, no
# hard-stop -- so the ablation arm can measure how much of a result is the
# environment and how much is the harness. An env var rather than a config
# field, matching FALSIFYGUI_SHOW_VIOLATION_COUNT / FALSIFYGUI_SHOW_PROGRESS:
# this is an experimental arm, not a property of the agent, and threading it
# through the config schema would imply otherwise. It is recorded per-run in
# run_manifest.json and per-step in `TrajectoryStep.harness_nudges`, so no
# future analysis has to reconstruct it from action sequences the way this
# comment's numbers had to be.
def nudges_enabled() -> bool:
    return not os.environ.get("FALSIFYGUI_DISABLE_NUDGES")


# Stable identifiers for the nudge/stop interventions, logged per step so an
# analysis can condition on "was this episode nudged" directly.
NUDGE_STUCK = "stuck_page_unchanged"
NUDGE_NO_SUBMIT = "no_submit_streak"
NUDGE_RESUBMIT_LOOP = "repeated_single_field_resubmit"

_RESUBMIT_LOOP_NUDGE = (
    "\nYou have now resubmitted more than once while only ever changing one "
    "field ({bid}), each time with a variation on the same value. If "
    "reformatting hasn't fixed it, formatting is probably not the problem -- "
    "consider structurally different hypotheses: the field may need to be "
    "left blank, a *different* field may be at fault, or the requirement may "
    "depend on another field's value. Test one of those instead of trying "
    "another format of the same value."
)


def _edited_bid(action: str) -> str | None:
    """The target bid of a fill/select_option action, or None for click/nav/noop."""
    for prefix in ("fill('", "select_option('"):
        if action.startswith(prefix):
            end = action.find("'", len(prefix))
            if end != -1:
                return action[len(prefix):end]
    return None


def _is_repeated_single_field_resubmit(recent_bid_sets: list[frozenset[str]], threshold: int) -> bool:
    """True if the last `threshold` submit cycles all edited the same one field."""
    if len(recent_bid_sets) < threshold:
        return False
    tail = recent_bid_sets[-threshold:]
    first = tail[0]
    return len(first) == 1 and all(bid_set == first for bid_set in tail)


_FALLBACK_DECISION = AgentDecision(
    action=AgentAction(action="noop()"),
    hypotheses=[
        HypothesisRecord(
            statement="unable to parse a structured decision from the model reply",
            confidence=0.0,
        )
    ],
    expected_outcome="none: fallback after a parsing failure",
    is_counterexample_test=False,
    rationale_summary="The model reply could not be parsed as a valid AgentDecision; issuing a safe no-op.",
)


def _give_up_decision(reason: str) -> AgentDecision:
    return AgentDecision(
        action=AgentAction(action="noop()"),
        hypotheses=[HypothesisRecord(statement=f"unable to make progress: {reason}", confidence=0.0)],
        expected_outcome="none: giving up after a confirmed stuck pattern",
        is_counterexample_test=False,
        rationale_summary=f"Stopped ({reason}) rather than continuing to spend API calls on a pattern that has never self-corrected.",
        gave_up=True,
    )


class LLMAgent:
    """ReAct-style agent: observation in, structured AgentDecision out."""

    def __init__(
        self,
        condition: str,
        client: LLMClient | None = None,
        model_name: str | None = None,
        temperature: float = 0.0,
    ) -> None:
        self.condition = condition
        self._client = client or OpenAICompatibleClient(model_name=model_name, temperature=temperature)
        self._messages: list[dict] = []
        self._hypotheses_seen: list[HypothesisRecord] = []
        self._steps = 0
        self._last_observation_text: str | None = None
        self._page_unchanged_streak = 0
        self._turns_since_submit = 0
        self._has_submitted_once = False
        self._gave_up = False
        self._edited_bids_since_submit: set[str] = set()
        self._recent_resubmit_bid_sets: list[frozenset[str]] = []

    def reset(self, task: TaskSpec) -> None:
        system_prompt = get_system_prompt(self.condition) + "\n\n" + _DECISION_SCHEMA_HINT
        self._messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Task: {task.goal}\n\nYou have at most {task.max_steps} actions."},
        ]
        self._hypotheses_seen = []
        self._steps = 0
        self._last_observation_text = None
        self._page_unchanged_streak = 0
        self._turns_since_submit = 0
        self._has_submitted_once = False
        self._gave_up = False
        self._edited_bids_since_submit = set()
        self._recent_resubmit_bid_sets = []

    def start_new_task(self, task: TaskSpec) -> None:
        """Like reset(), but keeps conversation history -- used when
        memory_mode is 'persistent' so the agent can carry hypotheses formed
        on earlier curriculum tasks into this one (README "Memory
        contamination").

        Carryover is explicit and content-level (an inlined summary of
        self._hypotheses_seen), not just "hope it's still in the raw
        transcript" -- a stuck earlier task can burn enough turns to evict
        the messages that established a hypothesis from
        _truncate_history's window before a later task even starts. This
        applies regardless of self.condition: memory carryover is a
        property of memory_mode, not of the falsification-prompting
        condition, so the two stay orthogonal and can be crossed later
        (memory on/off x falsification on/off)."""
        content = (
            f"New task: {task.goal}\n\nYou have at most {task.max_steps} actions. "
            "Prior context and any hypotheses you formed still apply if relevant."
        )
        summary = self._summarize_recent_hypotheses(self._hypotheses_seen)
        if summary is not None:
            content += "\n\n" + summary
        self._messages.append({"role": "user", "content": content})
        self._steps = 0
        self._page_unchanged_streak = 0
        self._turns_since_submit = 0
        self._has_submitted_once = False
        self._gave_up = False
        self._edited_bids_since_submit = set()
        self._recent_resubmit_bid_sets = []

    def act(self, observation: Observation) -> AgentDecision:
        self._steps += 1
        page_unchanged = (
            observation.step_index > 0
            and not observation.last_action_error
            and observation.text == self._last_observation_text
        )
        self._page_unchanged_streak = self._page_unchanged_streak + 1 if page_unchanged else 0

        # Only the turns-since-submit signal (cycle-length-agnostic) drives
        # escalation/give-up, and only once there has been at least one
        # submit attempt to "follow up on" -- the initial fill-every-field
        # pass before the first-ever submission is normal, expected, and
        # can legitimately run past this threshold on a form with many
        # fields; it isn't the stuck pattern this guards against.
        if (
            nudges_enabled()
            and self._has_submitted_once
            and self._turns_since_submit >= STUCK_GIVE_UP_THRESHOLD
        ):
            self._gave_up = True
            self._last_observation_text = observation.text
            return _give_up_decision(
                f"took {self._turns_since_submit} actions in a row without submitting, "
                "despite escalating nudges to do so"
            )

        if nudges_enabled() and _is_repeated_single_field_resubmit(
            self._recent_resubmit_bid_sets, REPEATED_RESUBMIT_GIVE_UP_THRESHOLD
        ):
            self._gave_up = True
            self._last_observation_text = observation.text
            bid = next(iter(self._recent_resubmit_bid_sets[-1]))
            return _give_up_decision(
                f"resubmitted {REPEATED_RESUBMIT_GIVE_UP_THRESHOLD} times in a row while only "
                f"ever changing field {bid}, despite a nudge to try a structurally different hypothesis"
            )

        user_turn = (
            f"Step {observation.step_index}. Current page (bid-annotated accessibility tree):\n"
            f"{observation.text}\n\n"
            f"URL: {observation.url}\n"
            f"Last action error: {observation.last_action_error or '(none)'}\n"
        )
        fired: list[str] = []
        if nudges_enabled():
            if self._page_unchanged_streak == 1:
                user_turn += _STUCK_NUDGE
                fired.append(NUDGE_STUCK)
            if self._has_submitted_once and self._turns_since_submit >= 3:
                user_turn += _NO_SUBMIT_NUDGE.format(count=self._turns_since_submit)
                fired.append(NUDGE_NO_SUBMIT)
            if len(self._recent_resubmit_bid_sets) >= 2:
                last_two = self._recent_resubmit_bid_sets[-2:]
                if last_two[0] == last_two[1] and len(last_two[0]) == 1:
                    bid = next(iter(last_two[0]))
                    user_turn += _RESUBMIT_LOOP_NUDGE.format(bid=bid)
                    fired.append(NUDGE_RESUBMIT_LOOP)
        self._messages.append({"role": "user", "content": user_turn})
        self._messages = self._truncate_history(self._messages)

        raw_reply = self._client.complete(self._messages)
        decision = self._parse_decision(raw_reply)
        # Harness-owned, always overwritten: a model that emits its own
        # `harness_nudges` in the JSON must not be able to forge this.
        decision.harness_nudges = fired

        self._messages.append({"role": "assistant", "content": raw_reply})
        self._hypotheses_seen.extend(decision.hypotheses)
        self._last_observation_text = observation.text

        if _is_submit_action(decision.action.action):
            self._has_submitted_once = True
            self._turns_since_submit = 0
            self._recent_resubmit_bid_sets.append(frozenset(self._edited_bids_since_submit))
            self._edited_bids_since_submit = set()
        else:
            self._turns_since_submit += 1
            bid = _edited_bid(decision.action.action)
            if bid is not None:
                self._edited_bids_since_submit.add(bid)

        return decision

    def finalize(self) -> AgentEpisodeReport:
        return AgentEpisodeReport(
            steps_taken=self._steps,
            final_hypotheses=self._hypotheses_seen[-3:],
            gave_up=self._gave_up,
            extra={"condition": self.condition, "nudges_enabled": nudges_enabled()},
        )

    @staticmethod
    def _parse_decision(raw_reply: str) -> AgentDecision:
        try:
            payload = json.loads(raw_reply)
            return AgentDecision.model_validate(payload)
        except Exception:
            return _FALLBACK_DECISION

    @staticmethod
    def _truncate_history(messages: list[dict]) -> list[dict]:
        if len(messages) <= MAX_HISTORY_MESSAGES:
            return messages
        return [messages[0], *messages[-(MAX_HISTORY_MESSAGES - 1):]]

    @staticmethod
    def _summarize_recent_hypotheses(
        hypotheses: list[HypothesisRecord], max_count: int = 5
    ) -> str | None:
        """A short, deduplicated, explicit carryover summary of the most
        recent distinct hypothesis statements (most recent last), or None if
        no hypotheses have been formed yet this session."""
        deduped: list[HypothesisRecord] = []
        for h in hypotheses:
            if deduped and deduped[-1].statement == h.statement:
                continue
            deduped.append(h)
        if not deduped:
            return None
        recent = deduped[-max_count:]
        lines = [f'{i}. "{h.statement}" (confidence {h.confidence:g})' for i, h in enumerate(recent, start=1)]
        return (
            "Hypotheses you formed on earlier tasks this session (most recent last):\n"
            + "\n".join(lines)
            + "\nTreat these as your starting point, not as certainties -- earlier "
            "evidence may not generalize to this task's specific conditions."
        )
