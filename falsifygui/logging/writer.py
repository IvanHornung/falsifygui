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


class RunWriters:
    """Bundles the three per-run JSONL writers used by the experiment runner."""

    def __init__(self, output_dir: str | Path) -> None:
        output_dir = Path(output_dir)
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
