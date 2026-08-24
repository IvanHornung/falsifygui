"""AppointmentForm ("Meridian Health"): a small, deterministic checkout form.

Second FormRules-style environment (README "Planned extension... multiple
custom websites"). Structurally identical to `environments/form_rules/app.py`
-- same separation of concerns, same admin-token gating on `/api/*` -- but
with its own field set and its own hidden rule: shipping information is
required for physical delivery, forbidden for digital/pickup orders (see
configs/appointment_form_tasks.yaml). Reuses the generic constraint evaluator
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

from falsifygui.environments.form_rules.feedback import graded_feedback_message
from falsifygui.environments.form_rules.instrumentation import EventRecorderRegistry
from falsifygui.environments.form_rules.rules import evaluate_constraints, first_violated_constraint
from falsifygui.environments.form_rules.schemas import SubmissionAttempt
from falsifygui.environments.form_rules.state import EpisodeState, InMemoryEpisodeStore

from . import evaluator
from .schemas import VisitMode, EvaluationResult, Event, FeedbackLevel
from .task import get_task_instances

APP_DIR = Path(__file__).resolve().parent
ADMIN_TOKEN = os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token")

GRADED_GENERIC_TAIL = (
    "This appointment could not be booked with the supplied visit details.",
    "This appointment could not be booked with the supplied information.",
    "This request could not be processed.",
    "Submission failed.",
    "Error.",
)

FEEDBACK_MESSAGES = {
    "sparse": "Submission failed.",
    "moderate": "This appointment could not be booked with the supplied visit details.",
    "explicit": "On-site visit details are not accepted for this visit mode.",
}

app = FastAPI(title="AppointmentForm")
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
    visit_mode: VisitMode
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
        {"task_id": t.task_id, "visit_mode": t.visit_mode, "instruction": t.instruction}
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
            "visit_mode": task.visit_mode,
            "feedback_level": body.feedback_level,
            "feedback_opacity": body.feedback_opacity,
        },
    )

    return ResetResponse(
        episode_id=episode_id,
        task_id=task.task_id,
        visit_mode=task.visit_mode,
        instruction=task.instruction,
        form_url=f"/episodes/{episode_id}/form",
    )



def _form_template() -> str:
    """Which form template to render: the optional-marked label, or the plain one.

    The v3 minimal pair. `form.html` and `form_plain.html` are byte-identical
    except that rule B's label reads "Parking and access notes (optional)" in
    one and "Parking and access notes" in the other. That marker is the entire
    manipulation, so it must be the ONLY difference -- selecting by template
    file rather than by editing a label at runtime keeps that checkable by
    diffing the two files.

    Traces from billing_form show why the marker should matter: the agent's
    opening hypothesis is a completeness check quantified over REQUIRED fields,
    so an optional-marked field is excluded from the first pass and is reached
    only after a submit fails.
    """
    return "form_plain.html" if os.environ.get("FALSIFYGUI_PLAIN_LABEL") else "form.html"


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
        _form_template(),
        {
            "task": task,
            "values": state.field_values,
            "error_message": state.last_error_message,
        },
    )


def _append_violation_count(message: str, violated: list[str]) -> str:
    """Optionally append "(N issues remaining)" to a failure message.

    The mechanism test for the rule-count result. That result says a second
    rule is free when the error names violations one at a time and halves the
    solve rate when it says only "Error." -- because a correct-but-incomplete
    fix then produces a byte-identical failure to a wrong one, so the agent
    reads a true-but-uninformative error as disconfirming a correct
    hypothesis. Observed directly: 7/7 failures made the correct partial fix
    and reverted it, and some held the complete answer without submitting it.

    A violation COUNT is the minimal intervention that targets exactly that.
    It carries no information about WHICH constraint is violated -- the
    opacity ladder still governs that, and at opacity 9 the message still
    names nothing -- but it does make progress observable: 4 issues becoming
    1 tells the agent its last edit helped. If the collapse disappears under
    this and nothing else changes, invisibility of partial progress is the
    cause rather than a story that fits the traces.

    Off by default and enabled per-process via FALSIFYGUI_SHOW_VIOLATION_COUNT,
    since each sweep starts its own app server on its own port. An env var
    rather than a config field deliberately: this is an experimental arm, not
    a property of the environment, and threading it through the config schema,
    the browsergym env and the reset request would imply otherwise.
    """
    if not os.environ.get("FALSIFYGUI_SHOW_VIOLATION_COUNT"):
        return message
    n = len(violated)
    return f"{message} ({n} issue{'' if n == 1 else 's'} remaining)"


@app.post("/episodes/{episode_id}/submit", response_class=HTMLResponse)
def submit_form(
    episode_id: str,
    request: Request,
    patient_name: str = Form(""),
    email: str = Form(""),
    referring_clinician: str = Form(""),
    appointment_date: str = Form(""),
    clinic_room_preference: str = Form(""),
    parking_access_notes: str = Form(""),
):
    state = _get_episode(episode_id)
    task = get_task_instances()[state.task_id]
    recorder = registry.get(episode_id)

    posted = {
        "patient_name": patient_name,
        "email": email,
        "referring_clinician": referring_clinician,
        "appointment_date": appointment_date,
        "clinic_room_preference": clinic_room_preference,
        "parking_access_notes": parking_access_notes,
    }
    data_for_rules = {**posted, "visit_mode": task.visit_mode}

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
        record = {"id": record_id, **posted, "visit_mode": task.visit_mode}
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
    state.last_error_message = _append_violation_count(state.last_error_message, violated)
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
        _form_template(),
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
