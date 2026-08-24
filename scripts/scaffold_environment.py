#!/usr/bin/env python3
"""Generates a new FalsifyGUI environment from the billing_form template.

    python scripts/scaffold_environment.py --spec travel_form

Why generate rather than hand-write. billing_form and vehicle_form are already
near-identical: same state machine, same constraint evaluator, same graded
feedback ladder, same evaluator semantics. Only the discriminator type, the
field list, and the form template differ. Copying ~670 lines by hand twice more
is how a field name ends up mismatched between `posted` and `data_for_rules` --
a bug that would not raise, would silently exclude the field from rule
evaluation, and would look exactly like an agent failing to satisfy a rule.

So the environment-specific parts are declared once in SPECS below and the rest
is derived. The generated code is checked in and readable; this script is the
provenance of it, not a runtime dependency.

Every generated environment is verified before it is usable (see
tests/test_scaffolded_environments.py): the field list in schemas, the Form
parameters, the `posted` dict and the template must all agree, because the
failure mode of disagreement is silent.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "falsifygui" / "environments" / "billing_form"

# Each spec is the complete environment-specific surface. Anything not here is
# inherited from the template unchanged.
SPECS: dict[str, dict] = {
    "travel_form": {
        "class_name": "TravelForm",
        "brand": "Aeroline Bookings",
        "page_title": "New booking",
        "discriminator": "trip_type",
        "discriminator_type": "TripType",
        "discriminator_values": ["round_trip", "one_way", "open_jaw"],
        "task_prefix": "trip",
        "port": 8003,
        # (field_name, label, input_type)
        "fields": [
            ("passenger_name", "Passenger name", "text"),
            ("email", "Email address", "email"),
            ("origin", "Origin airport", "text"),
            ("destination", "Destination airport", "text"),
            ("departure_date", "Departure date", "text"),
            ("return_date", "Return date", "text"),
            ("return_baggage_allowance", "Return baggage allowance", "text"),
            ("notes", "Booking notes (optional)", "text"),
        ],
        "feedback_explicit": "Return-leg details are not accepted for this trip type.",
        "feedback_moderate": "This booking could not be completed with the supplied itinerary.",
        "generic_tail": [
            "This booking could not be completed with the supplied itinerary.",
            "This booking could not be completed with the supplied information.",
            "This request could not be processed.",
            "Submission failed.",
            "Error.",
        ],
    },
    "appointment_form": {
        "class_name": "AppointmentForm",
        "brand": "Meridian Health",
        "page_title": "Book appointment",
        "discriminator": "visit_mode",
        "discriminator_type": "VisitMode",
        "discriminator_values": ["in_person", "telehealth", "video_followup"],
        "task_prefix": "appt",
        "port": 8005,
        # rule B's label is set per-ARM at build time (see the optmarked/plain
        # minimal pair); the value here is the optional-marked default.
        "fields": [
            ("patient_name", "Patient name", "text"),
            ("email", "Email address", "email"),
            ("referring_clinician", "Referring clinician", "text"),
            ("appointment_date", "Appointment date", "text"),
            ("clinic_room_preference", "Clinic room preference", "text"),
            ("parking_access_notes", "Parking and access notes (optional)", "text"),
        ],
        "feedback_explicit": "On-site visit details are not accepted for this visit mode.",
        "feedback_moderate": "This appointment could not be booked with the supplied visit details.",
        "generic_tail": [
            "This appointment could not be booked with the supplied visit details.",
            "This appointment could not be booked with the supplied information.",
            "This request could not be processed.",
            "Submission failed.",
            "Error.",
        ],
    },
    "claim_form": {
        "class_name": "ClaimForm",
        "brand": "Kestrel Insurance",
        "page_title": "New claim",
        "discriminator": "claim_type",
        "discriminator_type": "ClaimType",
        "discriminator_values": ["injury", "property_only", "parked_vehicle"],
        "task_prefix": "claim",
        "port": 8004,
        "fields": [
            ("claimant_name", "Claimant name", "text"),
            ("policy_number", "Policy number", "text"),
            ("incident_date", "Incident date", "text"),
            ("vehicle_damage_description", "Vehicle damage description", "text"),
            ("injury_description", "Injury description", "text"),
            ("treating_hospital", "Treating hospital", "text"),
            ("notes", "Claim notes (optional)", "text"),
        ],
        "feedback_explicit": "Medical details are not accepted for this claim type.",
        "feedback_moderate": "This claim could not be filed with the supplied details.",
        "generic_tail": [
            "This claim could not be filed with the supplied details.",
            "This claim could not be filed with the supplied information.",
            "This request could not be processed.",
            "Submission failed.",
            "Error.",
        ],
    },
}

OLD_FIELDS = [
    "full_name", "email", "shipping_address", "shipping_city",
    "shipping_postal_code", "payment_method", "notes",
]


def render_schemas(name: str, s: dict) -> str:
    fields = "\n".join(f'    "{f}",' for f, _, _ in s["fields"])
    values = ", ".join(f'"{v}"' for v in s["discriminator_values"])
    return f'''"""Structured schemas for the {s["class_name"]} environment ("{s["brand"]}").

Generated by scripts/scaffold_environment.py from the billing_form template.
The generic pieces -- FieldConstraint, FeedbackLevel, SubmissionAttempt,
EvaluationResult, Event -- are reused from form_rules rather than redefined,
exactly as billing_form and vehicle_form reuse them. Only the discriminator
type and the task-instance wrapper are environment-specific.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from falsifygui.environments.form_rules.schemas import (
    EvaluationResult,
    Event,
    FeedbackLevel,
    FieldConstraint,
    SubmissionAttempt,
)

__all__ = [
    "EvaluationResult",
    "Event",
    "FeedbackLevel",
    "FieldConstraint",
    "SubmissionAttempt",
    "{s["discriminator_type"]}",
    "TaskRule",
    "TaskInstance",
]

{s["discriminator_type"]} = Literal[{values}]

FORM_FIELDS = (
    "{s["discriminator"]}",
{fields}
)


class TaskRule(BaseModel):
    """The hidden ground-truth rule for a task instance. Never sent to the browser."""

    task_id: str
    {s["discriminator"]}: {s["discriminator_type"]}
    constraints: list[FieldConstraint]


class TaskInstance(BaseModel):
    """A declarative task definition, as loaded from configs/{name}_tasks.yaml."""

    task_id: str
    {s["discriminator"]}: {s["discriminator_type"]}
    prefilled: dict[str, str] = Field(default_factory=dict)
    instruction: str
    rule: TaskRule
    is_exception: bool = False
    notes: str = ""
    overgeneralization_fields: list[str] = Field(default_factory=list)
'''


def render_form_html(name: str, s: dict) -> str:
    blocks = []
    for f, label, kind in s["fields"]:
        blocks.append(
            f'        <div class="field">\n'
            f'          <label for="{f}">{label}</label>\n'
            f'          <input type="{kind}" id="{f}" name="{f}" '
            f'value="{{{{ values.{f} or \'\' }}}}" />\n'
            f'        </div>\n'
        )
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{s["brand"]} &mdash; {s["page_title"]}</title>
  <link rel="stylesheet" href="/static/styles.css" />
</head>
<body>
  <header class="topbar">
    <div class="brand">{s["brand"]}</div>
  </header>

  <main class="layout">
    <section class="task-panel" aria-label="Task details">
      <h1>{s["page_title"]}</h1>
      <p class="instruction">{{{{ task.instruction }}}}</p>
    </section>

    <section class="form-panel">
      {{% if error_message %}}
      <div class="alert alert-error" role="alert">{{{{ error_message }}}}</div>
      {{% endif %}}

      <form method="post" action="/episodes/{{{{ request.path_params.episode_id }}}}/submit" id="main-form" novalidate>
{"".join(blocks)}
        <button type="submit" class="primary">Submit</button>
      </form>
    </section>
  </main>
</body>
</html>
'''


def render_app(name: str, s: dict) -> str:
    src = (TEMPLATE / "app.py").read_text()
    disc = s["discriminator"]
    new_fields = [f for f, _, _ in s["fields"]]

    src = src.replace("BillingForm", s["class_name"]).replace("Meridian Checkout", s["brand"])
    src = src.replace("billing_form", name)
    src = src.replace("DeliveryMethod", s["discriminator_type"])
    src = src.replace("delivery_method", disc)

    # Form(...) parameters
    old_params = "".join(f'    {f}: str = Form(""),\n' for f in OLD_FIELDS)
    new_params = "".join(f'    {f}: str = Form(""),\n' for f in new_fields)
    src = src.replace(old_params, new_params)

    # the posted dict -- must list exactly the same fields as the Form params,
    # or a field silently drops out of rule evaluation
    old_posted = "".join(f'        "{f}": {f},\n' for f in OLD_FIELDS)
    new_posted = "".join(f'        "{f}": {f},\n' for f in new_fields)
    src = src.replace(old_posted, new_posted)

    src = src.replace(
        'GRADED_GENERIC_TAIL = (\n'
        '    "This order could not be placed with the supplied delivery configuration.",\n'
        '    "This order could not be placed with the supplied information.",\n'
        '    "This request could not be processed.",\n'
        '    "Submission failed.",\n'
        '    "Error.",\n'
        ')',
        "GRADED_GENERIC_TAIL = (\n"
        + "".join(f'    "{t}",\n' for t in s["generic_tail"])
        + ")",
    )
    src = re.sub(
        r'FEEDBACK_MESSAGES = \{.*?\n\}',
        'FEEDBACK_MESSAGES = {\n'
        f'    "sparse": "Submission failed.",\n'
        f'    "moderate": "{s["feedback_moderate"]}",\n'
        f'    "explicit": "{s["feedback_explicit"]}",\n'
        '}',
        src, flags=re.S,
    )
    src = src.replace(
        'ADMIN_TOKEN = os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token")',
        'ADMIN_TOKEN = os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token")',
    )
    return src


def render_task(name: str, s: dict) -> str:
    src = (TEMPLATE / "task.py").read_text()
    src = src.replace("billing_form", name)
    src = src.replace("delivery_method", s["discriminator"])
    src = src.replace("FALSIFYGUI_BILLING_FORM_TASKS", f"FALSIFYGUI_{name.upper()}_TASKS")
    return src


def render_evaluator(name: str, s: dict) -> str:
    src = (TEMPLATE / "evaluator.py").read_text()
    return src.replace("BillingForm", s["class_name"]).replace("billing_form", name)


def build(name: str) -> None:
    s = SPECS[name]
    dest = ROOT / "falsifygui" / "environments" / name
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "templates").mkdir(exist_ok=True)
    (dest / "__init__.py").write_text("")
    shutil.copytree(TEMPLATE / "static", dest / "static", dirs_exist_ok=True)
    shutil.copy(TEMPLATE / "templates" / "success.html", dest / "templates" / "success.html")

    (dest / "schemas.py").write_text(render_schemas(name, s))
    (dest / "templates" / "form.html").write_text(render_form_html(name, s))
    (dest / "app.py").write_text(render_app(name, s))
    (dest / "task.py").write_text(render_task(name, s))
    (dest / "evaluator.py").write_text(render_evaluator(name, s))
    print(f"  built falsifygui/environments/{name}/  (port {s['port']})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", choices=sorted(SPECS), action="append", required=True)
    args = ap.parse_args()
    for name in args.spec:
        build(name)
    print("\nNext: register in falsifygui/environments/registry.py, then run "
          "tests/test_scaffolded_environments.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
