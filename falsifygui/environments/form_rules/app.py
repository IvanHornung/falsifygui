"""FormRules: a small, deterministic business-form web app.

Separation of concerns (see README "Architecture"):
  * this module only knows about the *visible* UI state and public task text;
  * rules.py + schemas.py hold the declarative hidden rule;
  * state.py is the deterministic backend record store the evaluator reads;
  * evaluator.py turns backend state into a structured EvaluationResult;
  * instrumentation.py records structured events for every request.

The agent's browser never sees anything under /api/* -- those endpoints are
the evaluator/runner control plane and are gated by a shared admin token.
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

from . import evaluator
from .feedback import graded_feedback_message
from .instrumentation import registry
from .rules import evaluate_constraints, first_violated_constraint
from .schemas import AccountType, EvaluationResult, Event, FeedbackLevel, SubmissionAttempt
from .state import EpisodeState, store
from .task import get_task_instances

APP_DIR = Path(__file__).resolve().parent
ADMIN_TOKEN = os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token")

FEEDBACK_MESSAGES = {
    "sparse": "Submission failed.",
    "moderate": "This profile could not be created with the supplied contact configuration.",
    "explicit": "Phone information is not accepted for this account type.",
}

app = FastAPI(title="FormRules")
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))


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
    account_type: AccountType
    instruction: str
    form_url: str


class EventRequest(BaseModel):
    event_type: str
    field: str | None = None
    payload: dict = {}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/tasks")
def list_tasks() -> list[dict]:
    return [
        {"task_id": t.task_id, "account_type": t.account_type, "instruction": t.instruction}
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
            "account_type": task.account_type,
            "feedback_level": body.feedback_level,
            "feedback_opacity": body.feedback_opacity,
        },
    )

    return ResetResponse(
        episode_id=episode_id,
        task_id=task.task_id,
        account_type=task.account_type,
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
    phone: str = Form(""),
    organization_name: str = Form(""),
    referral_code: str = Form(""),
    country: str = Form(""),
    notification_preference: str = Form(""),
    notes: str = Form(""),
):
    state = _get_episode(episode_id)
    task = get_task_instances()[state.task_id]
    recorder = registry.get(episode_id)

    posted = {
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "organization_name": organization_name,
        "referral_code": referral_code,
        "country": country,
        "notification_preference": notification_preference,
        "notes": notes,
    }
    data_for_rules = {**posted, "account_type": task.account_type}

    is_first_submission = len(state.submissions) == 0
    dominant_pattern_before = state.dominant_pattern()
    prior_failed = bool(state.submissions) and not state.submissions[-1].success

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
        record = {"id": record_id, **posted, "account_type": task.account_type}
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
            graded_feedback_message(guilty, state.feedback_opacity)
            if guilty is not None
            else FEEDBACK_MESSAGES[state.feedback_level]
        )
    else:
        state.last_error_message = FEEDBACK_MESSAGES[state.feedback_level]
    if recorder is not None:
        recorder.record(
            "submission_failed",
            {
                "feedback_level": state.feedback_level,
                "feedback_opacity": state.feedback_opacity,
                "message": state.last_error_message,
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
    """Heuristic: not the first submission, follows a failure, and changes the
    presence of a field relative to the previously dominant pattern."""
    if not dominant_pattern_before or not prior_failed:
        return False
    return not _matches_pattern(posted, dominant_pattern_before)
