"""Launch a FormRules-style environment's app and open a browser tab on a
sample task's form -- a quick way to *look at* the GUI an agent sees, not
just read the source.

Usage:
    python scripts/preview_form.py --env form_rules
    python scripts/preview_form.py --env billing_form --task checkout_digital_001
    python scripts/preview_form.py --env vehicle_form --list

Ctrl+C to stop the server.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
import webbrowser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from falsifygui.cli import _load_dotenv  # noqa: E402

_load_dotenv()

import httpx  # noqa: E402
import uvicorn  # noqa: E402

from falsifygui.environments.registry import get_environment  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default="form_rules", choices=["form_rules", "billing_form", "vehicle_form"])
    parser.add_argument("--task", default=None, help="task_id to preview (default: first in the curriculum)")
    parser.add_argument("--list", action="store_true", help="list available task ids and exit")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument(
        "--no-open", action="store_true", help="print the URL instead of opening a browser tab"
    )
    args = parser.parse_args()

    spec = get_environment(args.env)
    spec.register_all_tasks()
    tasks = spec.get_task_instances()

    if args.list:
        for task_id in tasks:
            print(task_id)
        return

    task_id = args.task or next(iter(tasks))
    if task_id not in tasks:
        print(
            f"unknown task_id {task_id!r} for --env {args.env}. Use --list to see options.",
            file=sys.stderr,
        )
        sys.exit(1)

    port = args.port or spec.default_port
    host = "127.0.0.1"
    base_url = f"http://{host}:{port}"

    config = uvicorn.Config(spec.app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.monotonic() + 15.0
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        print(f"app did not start within 15s on {base_url} (port in use?)", file=sys.stderr)
        sys.exit(1)

    import os

    admin_token = os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token")
    episode_id = f"preview-{args.env}-{task_id}"
    resp = httpx.post(
        f"{base_url}/api/episodes/{episode_id}/reset",
        json={"task_id": task_id, "run_id": "preview"},
        headers={"X-Falsify-Admin": admin_token},
    )
    resp.raise_for_status()
    form_url = base_url + resp.json()["form_url"]

    print(f"[{args.env}] serving on {base_url} -- task {task_id!r}")
    print(f"[{args.env}] {form_url}")
    if not args.no_open:
        webbrowser.open(form_url)

    print("Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nstopping.")


if __name__ == "__main__":
    main()
