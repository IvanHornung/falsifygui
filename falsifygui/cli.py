"""falsifygui CLI. Usage:

    python -m falsifygui.cli app
    python -m falsifygui.cli run --config configs/experiment_standard.yaml
    python -m falsifygui.cli evaluate --input outputs/form_rules_standard
    python -m falsifygui.cli smoke-test
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_dotenv(path: Path = REPO_ROOT / ".env") -> None:
    """Minimal .env loader (no extra dependency): sets os.environ for any
    KEY=VALUE line not already set in the environment, so `OPENAI_API_KEY`
    etc. in a local .env are picked up by `falsifygui run --set agent.type=llm`
    without the user having to `export` them by hand. Real shell env vars
    always take precedence."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip()


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    parser = argparse.ArgumentParser(prog="falsifygui")
    sub = parser.add_subparsers(dest="command", required=True)

    app_parser = sub.add_parser("app", help="Run the FormRules web app in the foreground.")
    app_parser.add_argument("--host", default=None)
    app_parser.add_argument("--port", type=int, default=None)

    run_parser = sub.add_parser("run", help="Run an experiment from a config file.")
    run_parser.add_argument("--config", required=True)
    run_parser.add_argument(
        "--set", action="append", default=[], dest="overrides", metavar="key=value",
        help="Dotted-path override, e.g. --set agent.max_steps=5 (repeatable).",
    )

    eval_parser = sub.add_parser("evaluate", help="Compute metrics for a completed run.")
    eval_parser.add_argument("--input", required=True)
    eval_parser.add_argument("--confidence-bins", type=int, default=10)

    play_parser = sub.add_parser(
        "play",
        help="Run one HUMAN episode: reset an episode at a chosen opacity, open "
        "the form in a browser, evaluate identically to agent runs.",
    )
    play_parser.add_argument("--env", default="form_rules")
    play_parser.add_argument("--task", required=True)
    play_parser.add_argument(
        "--participant", required=True, help="Stable id for the person playing."
    )
    play_parser.add_argument(
        "--opacity", type=int, default=None, help="feedback_opacity 0-9; omit for feedback_level."
    )
    play_parser.add_argument("--feedback-level", default="moderate")
    play_parser.add_argument("--base-url", default=None)
    play_parser.add_argument("--output-dir", default="outputs/human_baseline")
    play_parser.add_argument(
        "--no-open", action="store_true", help="Print the URL instead of opening a browser."
    )

    score_parser = sub.add_parser(
        "score-rulebooks",
        help="Deterministically score the rulebooks agents stated in a run "
        "(requires the run to have used agent.request_rulebook: true).",
    )
    score_parser.add_argument("--input", required=True, help="Run output directory.")
    score_parser.add_argument("--env", default="form_rules", help="Environment adapter to score against.")

    sub.add_parser("smoke-test", help="Run the end-to-end smoke test.")

    args = parser.parse_args(argv)

    if args.command == "app":
        _cmd_app(args)
    elif args.command == "run":
        _cmd_run(args)
    elif args.command == "evaluate":
        _cmd_evaluate(args)
    elif args.command == "play":
        _cmd_play(args)
    elif args.command == "score-rulebooks":
        _cmd_score_rulebooks(args)
    elif args.command == "smoke-test":
        _cmd_smoke_test()
    return 0


def _cmd_app(args: argparse.Namespace) -> None:
    import uvicorn

    from falsifygui.environments.form_rules.app import app

    host = args.host or os.environ.get("FALSIFYGUI_APP_HOST", "127.0.0.1")
    port = args.port or int(os.environ.get("FALSIFYGUI_APP_PORT", "8000"))
    uvicorn.run(app, host=host, port=port)


def _cmd_run(args: argparse.Namespace) -> None:
    from falsifygui.experiments.config import load_config
    from falsifygui.experiments.replicates import run_replicated
    from falsifygui.experiments.runner import run_experiment

    overrides = dict(o.split("=", 1) for o in args.overrides)
    config = load_config(args.config, overrides=overrides)
    if config.replicates is not None:
        output_dir = run_replicated(config)
    else:
        output_dir = run_experiment(config)
    print(f"Run complete. Outputs written to {output_dir}")


def _cmd_play(args: argparse.Namespace) -> None:
    from falsifygui.experiments.play import play_episode

    play_episode(
        args.env,
        args.task,
        participant=args.participant,
        feedback_opacity=args.opacity,
        feedback_level=args.feedback_level,
        base_url=args.base_url,
        output_dir=args.output_dir,
        admin_token=os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token"),
        open_browser=not args.no_open,
    )


def _cmd_score_rulebooks(args: argparse.Namespace) -> None:
    from falsifygui.scoring.episodes import score_run

    summary = score_run(args.input, environment=args.env)
    concise = {k: v for k, v in summary.items() if k != "per_episode"}
    print(json.dumps(concise, indent=2))
    print(f"Full per-episode detail: {Path(args.input) / 'rule_scores.json'}")


def _cmd_evaluate(args: argparse.Namespace) -> None:
    from falsifygui.metrics.aggregate import compute_and_write_metrics

    summary = compute_and_write_metrics(args.input, confidence_bins=args.confidence_bins)
    print(json.dumps(summary, indent=2, default=str))


def _cmd_smoke_test() -> None:
    from falsifygui.experiments.smoke import SmokeTestFailure, run_smoke_test

    try:
        run_smoke_test()
    except SmokeTestFailure as exc:
        print(f"[smoke-test] FAILED: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    sys.exit(main())
