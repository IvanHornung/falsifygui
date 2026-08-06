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


def main(argv: list[str] | None = None) -> int:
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

    sub.add_parser("smoke-test", help="Run the end-to-end smoke test.")

    args = parser.parse_args(argv)

    if args.command == "app":
        _cmd_app(args)
    elif args.command == "run":
        _cmd_run(args)
    elif args.command == "evaluate":
        _cmd_evaluate(args)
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
    from falsifygui.experiments.runner import run_experiment

    overrides = dict(o.split("=", 1) for o in args.overrides)
    config = load_config(args.config, overrides=overrides)
    output_dir = run_experiment(config)
    print(f"Run complete. Outputs written to {output_dir}")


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
