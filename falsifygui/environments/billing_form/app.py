"""BillingForm ("Meridian Checkout"): a small, deterministic checkout form.

Second FormRules-style environment (README "Planned extension... multiple
custom websites"). Structurally identical to `environments/form_rules/app.py`
-- same separation of concerns, same admin-token gating on `/api/*` -- but
with its own field set and its own hidden rule: shipping information is
required for physical delivery, forbidden for digital/pickup orders (see
configs/billing_form_tasks.yaml). Reuses the generic constraint evaluator
(`form_rules.rules`), graded-feedback ladder (`form_rules.feedback`), event
recorder (`form_rules.instrumentation`), and episode state machinery
(`form_rules.state`) directly -- none of those hardcode FormRules field
names, see their own docstrings.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from falsifygui.environments.form_rules.feedback import (
    append_progress_marker,
    feedback_arm_flags,
    append_violation_count,
    graded_feedback_message,
    made_progress,
)
from falsifygui.environments.form_rules.instrumentation import EventRecorderRegistry
from falsifygui.environments.form_rules.placebo import draw_placebo_marker
from falsifygui.environments.form_rules.rules import evaluate_constraints, first_violated_constraint
from falsifygui.environments.form_rules.schemas import SubmissionAttempt
from falsifygui.environments.form_rules.state import EpisodeState, InMemoryEpisodeStore

from . import evaluator
from .schemas import DeliveryMethod, EvaluationResult, Event, FeedbackLevel
from .task import get_task_instances

APP_DIR = Path(__file__).resolve().parent
ADMIN_TOKEN = os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token")

GRADED_GENERIC_TAIL = (
    "This order could not be placed with the supplied delivery configuration.",
    "This order could not be placed with the supplied information.",
    "This request could not be processed.",
    "Submission failed.",
    "Error.",
)

FEEDBACK_MESSAGES = {
    "sparse": "Submission failed.",
    "moderate": "This order could not be placed with the supplied delivery configuration.",
    "explicit": "Shipping information is not accepted for this delivery method.",
}

app = FastAPI(title="BillingForm")
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))

store = InMemoryEpisodeStore()
registry = EventRecorderRegistry()


def require_admin(x_falsify_admin: Annotated[str | None, Header()] = None) -> None:
    if x_falsify_admin != ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="admin token required")


def _get_episode(episode_id: str) -> EpisodeState:
    state = store.get(episode_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"unknown episode_id {episode_id!r}")
    return state


class ResetRequest(BaseModel):
    task_id: str
    run_id: str = "manual"
    feedback_level: FeedbackLevel = "moderate"
    feedback_opacity: int | None = None


class ResetResponse(BaseModel):
    episode_id: str
    task_id: str
    delivery_method: DeliveryMethod
    instruction: str
    form_url: str


class EventRequest(BaseModel):
    event_type: str
    field: str | None = None
    payload: dict = {}


@app.get("/health")
def health() -> dict:
    # `feedback_arm` is read by experiments.runner when it reuses an
    # already-running server on this port, so a mismatched arm fails loudly
    # instead of producing a plausible-looking but mislabelled sweep cell.
    return {"status": "ok", "feedback_arm": feedback_arm_flags()}


@app.get("/api/tasks")
def list_tasks() -> list[dict]:
    return [
        {"task_id": t.task_id, "delivery_method": t.delivery_method, "instruction": t.instruction}
        for t in get_task_instances().values()
    ]


@app.post("/api/episodes/{episode_id}/reset", dependencies=[Depends(require_admin)])
def reset_episode(episode_id: str, body: ResetRequest) -> ResetResponse:
    tasks = get_task_instances()
    if body.task_id not in tasks:
        raise HTTPException(status_code=404, detail=f"unknown task_id {body.task_id!r}")
    task = tasks[body.task_id]

    state = store.reset(episode_id, body.task_id, body.feedback_level, body.feedback_opacity)
    state.field_values = dict(task.prefilled)

    recorder = registry.create(run_id=body.run_id, episode_id=episode_id, task_id=body.task_id)
    recorder.record(
        "task_started",
        {
            "delivery_method": task.delivery_method,
            "feedback_level": body.feedback_level,
            "feedback_opacity": body.feedback_opacity,
        },
    )

    return ResetResponse(
        episode_id=episode_id,
        task_id=task.task_id,
        delivery_method=task.delivery_method,
        instruction=task.instruction,
        form_url=f"/episodes/{episode_id}/form",
    )


@app.get("/episodes/{episode_id}/form", response_class=HTMLResponse)
def get_form(episode_id: str, request: Request):
    state = _get_episode(episode_id)
    task = get_task_instances()[state.task_id]
    recorder = registry.get(episode_id)
    if recorder is not None:
        recorder.record("page_loaded", {"url": str(request.url)})

    if state.records:
        return templates.TemplateResponse(
            request,
            "success.html",
            {"task": task, "record": state.records[-1]},
        )

    return templates.TemplateResponse(
        request,
        "form.html",
        {
            "task": task,
            "values": state.field_values,
            "error_message": state.last_error_message,
        },
    )


@app.post("/episodes/{episode_id}/submit", response_class=HTMLResponse)
def submit_form(
    episode_id: str,
    request: Request,
    full_name: str = Form(""),
    email: str = Form(""),
    shipping_address: str = Form(""),
    shipping_city: str = Form(""),
    shipping_postal_code: str = Form(""),
    payment_method: str = Form(""),
    notes: str = Form(""),
):
    state = _get_episode(episode_id)
    task = get_task_instances()[state.task_id]
    recorder = registry.get(episode_id)

    posted = {
        "full_name": full_name,
        "email": email,
        "shipping_address": shipping_address,
        "shipping_city": shipping_city,
        "shipping_postal_code": shipping_postal_code,
        "payment_method": payment_method,
        "notes": notes,
    }
    data_for_rules = {**posted, "delivery_method": task.delivery_method}

    is_first_submission = len(state.submissions) == 0
    dominant_pattern_before = state.dominant_pattern()
    prior_failed = bool(state.submissions) and not state.submissions[-1].success
    # The binary-progress arm compares against the most recent FAILED
    # submission, captured here because `state.submissions` is about to gain
    # this one. None on the first failure of an episode -- see
    # form_rules.feedback.append_progress_marker for why that rung is bare.
    previous_violated = next(
        (s.violated_constraints for s in reversed(state.submissions) if not s.success), None
    )

    violated = evaluate_constraints(task.rule.constraints, data_for_rules)
    success = len(violated) == 0

    matched_dominant_pattern = _matches_pattern(posted, dominant_pattern_before)
    plausible_counterexample_test = _is_plausible_counterexample_test(
        posted, dominant_pattern_before, prior_failed
    )

    attempt = SubmissionAttempt(
        attempt_index=len(state.submissions),
        values=posted,
        violated_constraints=violated,
        success=success,
        is_first_submission=is_first_submission,
        matched_dominant_pattern=matched_dominant_pattern,
        plausible_counterexample_test=plausible_counterexample_test,
    )
    state.submissions.append(attempt)
    state.field_values = posted

    if recorder is not None:
        recorder.record(
            "submit_attempted",
            {
                "values": posted,
                "is_first_submission": is_first_submission,
                "matched_dominant_pattern": matched_dominant_pattern,
                "plausible_counterexample_test": plausible_counterexample_test,
            },
        )
        for v in violated:
            recorder.record("constraint_violated", {"violation": v})

    if success:
        record_id = state.next_record_id()
        record = {"id": record_id, **posted, "delivery_method": task.delivery_method}
        state.records.append(record)
        state.last_error_message = ""
        if recorder is not None:
            recorder.record("submission_succeeded", {"record_id": record_id})
        return templates.TemplateResponse(
            request, "success.html", {"task": task, "record": record}
        )

    if state.feedback_opacity is not None:
        guilty = first_violated_constraint(task.rule.constraints, data_for_rules)
        state.last_error_message = (
            graded_feedback_message(guilty, state.feedback_opacity, generic_tail=GRADED_GENERIC_TAIL)
            if guilty is not None
            else FEEDBACK_MESSAGES[state.feedback_level]
        )
    else:
        state.last_error_message = FEEDBACK_MESSAGES[state.feedback_level]
    state.last_error_message = append_violation_count(state.last_error_message, violated)
    state.last_error_message = append_progress_marker(
        state.last_error_message, violated, previous_violated
    )
    # The yoked control replays another episode's marker sequence, so it is
    # indexed by how many times THIS episode has failed and by nothing else --
    # `violated` is deliberately not in scope for it. Ordinal 1 is the first
    # failure and is bare, matching the truthful arm rung for rung.
    placebo = draw_placebo_marker(
        episode_id, state.task_id, sum(1 for s_ in state.submissions if not s_.success)
    )
    if placebo is not None:
        state.last_error_message = placebo.text(state.last_error_message)
    if recorder is not None:
        recorder.record(
            "submission_failed",
            {
                "feedback_level": state.feedback_level,
                "feedback_opacity": state.feedback_opacity,
                "message": state.last_error_message,
                # Latent state, logged whether or not the agent was shown any
                # of it: the analysis needs |V(x_t)| and the progress verdict
                # in every arm, not just the arms that disclose them. In the
                # yoked arm `progress` is the TRUE verdict and
                # `placebo_progress` is the one the agent was shown; the whole
                # control rests on those two being independent, which is only
                # checkable because both are here.
                "n_violations": len(violated),
                "n_violations_previous": (
                    None if previous_violated is None else len(previous_violated)
                ),
                "progress": made_progress(violated, previous_violated),
                **(placebo.as_log_payload() if placebo is not None else {}),
            },
        )
    return templates.TemplateResponse(
        request,
        "form.html",
        {"task": task, "values": posted, "error_message": state.last_error_message},
    )


@app.post("/episodes/{episode_id}/event")
def record_client_event(episode_id: str, body: EventRequest) -> dict:
    _get_episode(episode_id)
    recorder = registry.get(episode_id)
    if recorder is not None:
        recorder.record(body.event_type, {"field": body.field, **body.payload})
    return {"status": "recorded"}


@app.get(
    "/api/episodes/{episode_id}/evaluate",
    dependencies=[Depends(require_admin)],
    response_model=EvaluationResult,
)
def evaluate(episode_id: str) -> EvaluationResult:
    state = _get_episode(episode_id)
    task = get_task_instances()[state.task_id]
    return evaluator.evaluate_episode(state, task.rule)


@app.get(
    "/api/episodes/{episode_id}/events",
    dependencies=[Depends(require_admin)],
    response_model=list[Event],
)
def get_events(episode_id: str) -> list[Event]:
    _get_episode(episode_id)
    recorder = registry.get(episode_id)
    return recorder.events() if recorder else []


@app.get("/api/tasks/{task_id}/rule", dependencies=[Depends(require_admin)])
def get_hidden_rule(task_id: str) -> dict:
    tasks = get_task_instances()
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail=f"unknown task_id {task_id!r}")
    return tasks[task_id].rule.model_dump()


def _matches_pattern(posted: dict[str, str], dominant_pattern: dict[str, bool]) -> bool:
    if not dominant_pattern:
        return True
    for field, was_present in dominant_pattern.items():
        is_present = bool(posted.get(field, "").strip())
        if was_present != is_present:
            return False
    return True


def _is_plausible_counterexample_test(
    posted: dict[str, str], dominant_pattern_before: dict[str, bool], prior_failed: bool
) -> bool:
    if not dominant_pattern_before or not prior_failed:
        return False
    return not _matches_pattern(posted, dominant_pattern_before)
