"""Append-only JSONL writers for run outputs.

Three separate files per run (README "Output artifacts"): episodes.jsonl,
events.jsonl, hypotheses.jsonl. Each writer takes a pydantic BaseModel and
appends one compact JSON line -- no in-memory buffering, so a crashed run
still leaves a readable partial log.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel


class JSONLWriter:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("a", encoding="utf-8")

    def write(self, record: BaseModel) -> None:
        self._fh.write(record.model_dump_json())
        self._fh.write("\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> JSONLWriter:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


_RUN_FILES = ("episodes.jsonl", "events.jsonl", "hypotheses.jsonl")


def _clear_stale_partial_run(output_dir: Path) -> bool:
    """Truncates logs left by a run that died before writing its manifest.

    Append mode is right *within* a run (a crash still leaves a readable
    partial log), but wrong *across* runs: the sweep scripts skip a cell only
    when run_manifest.json exists, and the manifest is written at the end. So
    a run killed partway -- by a rate limit, a Ctrl-C, an OOM -- leaves logs
    but no manifest, is therefore NOT skipped on resume, and the retry
    appends its episodes onto the dead run's. The result is a silently
    over-long episodes.jsonl mixing two attempts, which every downstream
    metric then treats as real data.

    Observed 2026-08-20: an isolation-2 billing cell held 8 episodes for a
    5-task curriculum -- 3 from a rate-limited attempt, 5 from the good one.
    A manifest present means the run finished; leave those files alone so a
    genuine re-run into a completed directory still errors loudly elsewhere
    rather than being quietly erased here.
    """
    if (output_dir / "run_manifest.json").exists():
        return False
    stale = [output_dir / name for name in _RUN_FILES if (output_dir / name).exists()]
    if not stale:
        return False
    for path in stale:
        path.write_text("")
    return True


class RunWriters:
    """Bundles the three per-run JSONL writers used by the experiment runner."""

    def __init__(self, output_dir: str | Path) -> None:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        if _clear_stale_partial_run(output_dir):
            print(
                f"[logging] cleared logs from an unfinished earlier run in {output_dir}",
                flush=True,
            )
        self.episodes = JSONLWriter(output_dir / "episodes.jsonl")
        self.events = JSONLWriter(output_dir / "events.jsonl")
        self.hypotheses = JSONLWriter(output_dir / "hypotheses.jsonl")

    def close(self) -> None:
        self.episodes.close()
        self.events.close()
        self.hypotheses.close()

    def __enter__(self) -> RunWriters:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
