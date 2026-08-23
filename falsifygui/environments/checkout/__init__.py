"""The checkout (hidden transaction rule) environment -- Karthik's pilot,
ported from Counterexample-Directed-World-Model-Pilot @ carveout/510c367.

What changed in the port, and nothing else:

* `benchmark/fields.py`, `rulebook.py` and `grid_scorer.py` are not copied --
  they and `falsifygui.scoring` are the same engine (the scoring package was
  extracted from them), so imports point at the one shared copy.
* All other modules (`environment`, `legacy`, `task_loader`, `evaluator`,
  `goals`, `app`, `browsergym_task`) are the originals with imports repointed.
* The Flask app gains a `/health` endpoint for parity with the form
  environments' liveness checks.

Deliberately NOT registered in `environments/registry.py` yet: the experiment
runner's episode contract is form-shaped (backend-record evaluation,
`is_exception` / `overgeneralization_fields` metadata, feedback-opacity
kwargs), while checkout episodes evaluate by scoring a submitted rulebook via
`browsergym_task.CarveOutTransactionTask.validate`. Wiring the two together is
a design decision to make with the interface layer's owner, not a port detail
-- register here once the runner grows a rulebook-evaluation path.

Human baseline: `python -m falsifygui.environments.checkout.app` serves the
console for manual play at the same experiment budget agents get.
"""
