"""RESULTS.md is the paper's source of truth, so its generator is tested.

The first version silently emitted an empty plausibility section: the rater
writes a summary object, the parser expected a flat row list, and the failure
mode was a missing table rather than an error. A results file that quietly
omits a section is worse than one that crashes, because nobody notices.
"""

import subprocess
import sys
from pathlib import Path

REPORT = ["python", "scripts/report_all_results.py"]


def _render() -> str:
    r = subprocess.run([sys.executable, "scripts/report_all_results.py"],
                       capture_output=True, text=True, cwd=Path.cwd())
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_every_declared_section_is_present():
    text = _render()
    for heading in ("Opacity ladder", "The cliff", "Minimal pair", "Rule count",
                    "Mechanism test", "Rated plausibility", "Zero-shot control",
                    "Generation rate", "Where the data lives"):
        assert heading in text, f"section '{heading}' missing from RESULTS.md output"


def test_no_section_renders_as_an_empty_table():
    # a heading immediately followed by another heading means the body was dropped
    lines = [l.strip() for l in _render().splitlines() if l.strip()]
    for i, l in enumerate(lines[:-1]):
        if l.startswith("###") and lines[i + 1].startswith(("###", "---", "##")):
            raise AssertionError(f"section rendered with no body: {l}")


def test_key_numbers_survive_regeneration():
    # anchors on results that must not silently change; update deliberately
    text = _render()
    assert "3,874 episodes" in text or "episodes**" in text
    assert "p = 1.45e-11" in text, "minimal-pair grok result changed or vanished"
    assert "ordering held: **False**" in text, "the plausibility control must read as refuted"


def test_marks_derived_vs_graded_provenance():
    text = _render()
    assert "`DERIVED`" in text and "`GRADED`" in text
