"""A run that dies before writing its manifest must not contaminate its retry.

Sweep idempotency keys on run_manifest.json, which is written last, so a
killed run is not skipped on resume -- and the writers are append-mode. Without
the stale-partial guard the retry's episodes land on top of the dead run's and
every downstream metric reads the union as real data.
"""

import json

from falsifygui.logging.writer import RunWriters


def _episode_count(d):
    return len((d / "episodes.jsonl").read_text().strip().splitlines())


def test_partial_run_without_manifest_is_cleared_on_retry(tmp_path):
    (tmp_path / "episodes.jsonl").write_text('{"episode_id": "dead-1"}\n{"episode_id": "dead-2"}\n')
    (tmp_path / "events.jsonl").write_text('{"e": 1}\n')
    with RunWriters(tmp_path):
        pass
    assert _episode_count(tmp_path) == 0
    assert (tmp_path / "events.jsonl").read_text() == ""


def test_completed_run_with_manifest_is_left_alone(tmp_path):
    # a manifest means the run finished; silently erasing it would destroy
    # real results rather than clean up after a crash
    (tmp_path / "episodes.jsonl").write_text('{"episode_id": "real-1"}\n')
    (tmp_path / "run_manifest.json").write_text(json.dumps({"run_id": "r"}))
    with RunWriters(tmp_path):
        pass
    assert _episode_count(tmp_path) == 1


def test_fresh_directory_is_untouched(tmp_path):
    with RunWriters(tmp_path / "new"):
        pass
    assert _episode_count(tmp_path / "new") == 0
