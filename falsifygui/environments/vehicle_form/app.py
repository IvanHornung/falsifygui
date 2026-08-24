"""VehicleForm ("Meridian DMV"): a small, deterministic vehicle-registration
form.

Third FormRules-style environment. Hidden rule: a license plate number is
required for a renewal or an ownership transfer, but forbidden for a new or
newly-imported vehicle (no plate has been assigned yet) -- see
configs/vehicle_form_tasks.yaml. See `environments/billing_form/app.py` for
the reuse rationale (generic constraint evaluator, feedback ladder, event
recorder, and episode state machinery from `environments/form_rules`).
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
    append_violation_count,
    graded_feedback_message,
)
from falsifygui.environments.form_rules.instrumentation import EventRecorderRegistry
from falsifygui.environments.form_rules.rules import evaluate_constraints, first_violated_constraint
from falsifygui.environments.form_rules.schemas import SubmissionAttempt
from falsifygui.environments.form_rules.state import EpisodeState, InMemoryEpisodeStore

from . import evaluator
from .schemas import EvaluationResult, Event, FeedbackLevel, VehicleStatus
from .task import get_task_instances

APP_DIR = Path(__file__).resolve().parent
ADMIN_TOKEN = os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token")

GRADED_GENERIC_TAIL = (
    # "vehicle" here is generic to the whole registration category (mirrors
    # billing_form's "delivery configuration"), not the specific field --
    # this rung must stay zero-fact like graded_feedback_message's own
    # level 4, or opacity ceases to be monotonic. Was "...supplied plate
    # information" until 2026-08-18: that leaked the target field name back
    # in one level after the ladder had already dropped to zero facts,
    # making level 5 *less* opaque than level 4 in the one sense that
    # matters. Caught by inspection, not by the test suite -- the existing
    # zero-fact regression test only covered the default generic tail, not
    # any environment's override (see test_feedback_opacity.py).
    "This registration could not be completed with the supplied vehicle information.",
    "This registration could not be completed with the supplied information.",
    "This request could not be processed.",
    "Submission failed.",
    "Error.",
)

FEEDBACK_MESSAGES = {
    "sparse": "Submission failed.",
    "moderate": "This registration could not be completed with the supplied plate information.",
    "explicit": "A license plate number is not accepted for this registration type.",
}

app = FastAPI(title="VehicleForm")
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
    vehicle_status: VehicleStatus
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
        {"task_id": t.task_id, "vehicle_status": t.vehicle_status, "instruction": t.instruction}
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
            "vehicle_status": task.vehicle_status,
            "feedback_level": body.feedback_level,
            "feedback_opacity": body.feedback_opacity,
        },
    )

    return ResetResponse(
        episode_id=episode_id,
        task_id=task.task_id,
        vehicle_status=task.vehicle_status,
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
    vin: str = Form(""),
    license_plate_number: str = Form(""),
    vehicle_make_model: str = Form(""),
    notes: str = Form(""),
):
    state = _get_episode(episode_id)
    task = get_task_instances()[state.task_id]
    recorder = registry.get(episode_id)

    posted = {
        "full_name": full_name,
        "email": email,
        "vin": vin,
        "license_plate_number": license_plate_number,
        "vehicle_make_model": vehicle_make_model,
        "notes": notes,
    }
    data_for_rules = {**posted, "vehicle_status": task.vehicle_status}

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
        record = {"id": record_id, **posted, "vehicle_status": task.vehicle_status}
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
    if not dominant_pattern_before or not prior_failed:
        return False
    return not _matches_pattern(posted, dominant_pattern_before)
