"""Yoked ("placebo") binary-progress feedback: the marker without the information.

The binary-progress arm (designs/binary_progress_feedback.md) replaces
`Error.` with `Error. (progress made)` / `Error. (no progress)` and recovery
improves. The claim is that the improvement comes from *truthful progress
information* -- the agent can now tell a correct-but-incomplete fix from a
useless one. But the manipulation changed two things at once:

1. the marker carries a true bit about the agent's own last edit;
2. the failure message stopped being byte-identical every time.

(2) alone is a candidate explanation. A message that visibly changes is more
salient than one that never does, and a varying parenthetical can break a
repeat-the-same-submission loop simply by looking like new evidence, whether
or not it *is* evidence. Everything the progress arm shows about mechanism is
also consistent with "the agent kept exploring because the screen kept
changing".

This module is the control that separates them. It emits markers drawn from
the same two-word vocabulary, at a realistic rate and with realistic runs and
alternations, but **decoupled from the current agent's behaviour**: the
sequence is replayed from a *different* episode of the truthful arm. So (2) is
held identical and (1) is destroyed.

Why yoked replay rather than a coin flip
----------------------------------------
An i.i.d. Bernoulli marker would also be uninformative, but it would not be
matched: real progress sequences are autocorrelated (an agent that fixed the
shipping group tends to hold it fixed, so `(progress made)` clusters), the
per-episode marker count is tied to how many times that agent submitted, and
the marginal rate is whatever the truthful arm happens to produce (77% here,
not 50%). A Bernoulli(0.5) placebo would differ from the truthful arm in
frequency AND in temporal structure, and a null result could then be blamed on
either. Replaying an actual donor sequence keeps both, and leaves the true/shown
coupling as the only difference -- which is the whole point of the control.

The yoking rule
---------------
Donors are the truthful arm's own episodes, grouped by `task_id`, so a pickup
episode is yoked to a pickup episode: task identity drives both difficulty and
how many failures an episode tends to accumulate, and crossing tasks would
reintroduce a mismatch in exactly the structure we are trying to preserve.

Within a task the mapping is a **cyclic shift by one over donors ordered by a
hash of their episode id**. The yoked sweep reuses the truthful arm's run
configs and seeds, so it generates the *same* episode ids; a shift is therefore
a derangement -- a bijection with no fixed point -- which gives two things
independent sampling would not:

* no episode can ever be yoked to itself (the fixed point is the one
  assignment that would smuggle the true signal back in);
* every donor is used exactly once, so the placebo arm's marginal marker
  distribution matches the truthful arm's by construction rather than in
  expectation.

**Hash order, not id order, and this is not cosmetic.** The first version of
this module shifted over donors sorted by episode id, and
`scripts/check_placebo_independence.py` rejected it before the sweep was run:
episode ids sort into contiguous blocks by prompting condition, and progress
outcomes differ sharply between those blocks, so a shift by one paired almost
every episode with a same-condition neighbour whose outcome was correlated with
its own. The "placebo" agreed with the truth 84% of the time against 68%
expected, at Fisher p < 1e-4 -- an association flowing through the run
structure rather than through the agent, but an association all the same, and
enough to make the arm uninterpretable. Ordering by FNV-1a of the id destroys
that adjacency while keeping the assignment deterministic, reproducible and a
bijection. Any future change to this ordering must be re-checked with that
script, not reasoned about.

An episode id absent from the pool (a task whose donors were never collected,
or an ad-hoc run) falls back to picking by the same hash, with an explicit
self-check. That path is a fallback, not the design, and it is logged as such.

Donor exhaustion
----------------
A yoked episode can submit more times than its donor did. The donor sequence
then **wraps** -- index `(ordinal - 2) mod len(markers)` -- rather than
sticking on its last value or falling silent. Sticking would make long
episodes drift toward a constant marker (re-creating the byte-identical
condition this arm exists to avoid), and falling silent would make marker
*presence* correlate with episode length. Wrapping preserves the rate and the
run structure; it is recorded per message (`placebo_wrapped`) so the analysis
can check how often it happened and re-run the headline without those messages
if it happened a lot.

The first failure of an episode is bare `Error.`, exactly as in the truthful
arm -- see `feedback.append_progress_marker` for why that rung carries no
filler token. Donors therefore contribute markers for their failures 2..n, and
a donor that only ever failed once contributes nothing and is dropped from the
pool at build time.

Nothing here reads the current episode's violation set. That is the invariant
the whole control rests on, and `tests/test_placebo_progress_feedback.py`
holds it by signature: the marker functions are not given access to it.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

POOL_ENV = "FALSIFYGUI_PLACEBO_POOL"
ENABLE_ENV = "FALSIFYGUI_SHOW_PLACEBO_PROGRESS"


@dataclass(frozen=True)
class Donor:
    """One replayable marker sequence, from one episode of the truthful arm.

    `markers[i]` is the marker the donor was shown on its failure number
    `i + 2`; the donor's first failure was bare and has no entry. A donor with
    an empty `markers` never reaches the pool.
    """

    episode_id: str
    task_id: str
    markers: tuple[bool, ...]


@dataclass(frozen=True)
class PlaceboDraw:
    """What the yoked arm decided to show, plus everything needed to audit it."""

    marker: bool | None
    donor_episode_id: str | None
    donor_index: int | None
    wrapped: bool
    fallback: bool
    task_mismatch: bool = False

    def text(self, message: str) -> str:
        if self.marker is None:
            return message
        return f"{message} ({'progress made' if self.marker else 'no progress'})"

    def as_log_payload(self) -> dict:
        return {
            "placebo_progress": self.marker,
            "placebo_donor_episode_id": self.donor_episode_id,
            "placebo_donor_index": self.donor_index,
            "placebo_wrapped": self.wrapped,
            "placebo_donor_by_fallback": self.fallback,
            "placebo_donor_task_mismatch": self.task_mismatch,
        }


def _fnv1a(text: str) -> int:
    h = 0xCBF29CE484222325
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


class PlaceboPool:
    """The donor sequences, and the deterministic yoking rule over them."""

    def __init__(self, donors: list[Donor], source: str = "") -> None:
        self.source = source
        self._by_task: dict[str, list[Donor]] = {}
        for donor in donors:
            if not donor.markers:
                raise ValueError(
                    f"donor {donor.episode_id!r} has no markers; donors with a single "
                    "failure carry no replayable signal and must be dropped at build time"
                )
            self._by_task.setdefault(donor.task_id, []).append(donor)
        for task_donors in self._by_task.values():
            # hash order, not id order -- see the module docstring. Sorting by
            # id makes neighbours in the cycle neighbours in the run, and their
            # outcomes are correlated. The id is the tiebreak so the order is
            # total and reproducible even under a hash collision.
            task_donors.sort(key=lambda d: (_fnv1a(d.episode_id), d.episode_id))

    @property
    def tasks(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_task))

    def size(self, task_id: str) -> int:
        return len(self._by_task.get(task_id, ()))

    def donor_for(self, episode_id: str, task_id: str) -> tuple[Donor, bool, bool]:
        """(donor, used_hash_fallback, crossed_task) for one episode.

        Never returns the episode's own donor. Two documented off-design paths,
        both flagged rather than silent:

        * **hash fallback** -- the episode id is not in the pool. Expected for a
          handful of episodes per sweep: the pool only holds donors that failed
          at least twice, and an episode whose truthful counterpart failed once
          or not at all has no entry. Deterministic, still unrelated to this
          episode's trajectory, but sampled with replacement, so it does not
          preserve the bijection.
        * **task crossing** -- the task has no donors at all. This happens on
          the non-exception tasks, which in the truthful arm never failed and so
          contributed nothing. Those episodes are outside the headline analysis
          (`is_exception_task`), so a cross-task donor costs nothing there; what
          it buys is that a surprise failure on a non-exception task degrades to
          a flagged marker instead of a 500 in the middle of an episode. If this
          fires on an exception task, the audit will show it and the cell should
          not be believed.
        """
        candidates = self._by_task.get(task_id)
        crossed = False
        if not candidates:
            candidates = [d for group in self._by_task.values() for d in group]
            candidates.sort(key=lambda d: (_fnv1a(d.episode_id), d.episode_id))
            crossed = True
        if not candidates:
            raise LookupError(
                f"pool {self.source!r} has no donors at all; the yoked arm cannot render "
                "a marker it has nothing to replay. Rebuild it with "
                "scripts/build_placebo_pool.py."
            )
        ids = [d.episode_id for d in candidates]
        if episode_id in ids:
            # the designed path: cyclic shift by one over the donors of this
            # task in HASH order -- a derangement, so no episode is ever yoked
            # to itself, and adjacency in the cycle carries no run structure
            if len(candidates) < 2:
                raise LookupError(
                    f"task {task_id!r} has a single donor and it is this episode "
                    f"({episode_id!r}); a shift would yoke it to itself"
                )
            return candidates[(ids.index(episode_id) + 1) % len(candidates)], False, crossed
        index = _fnv1a(episode_id) % len(candidates)
        if candidates[index].episode_id == episode_id:  # pragma: no cover - unreachable
            index = (index + 1) % len(candidates)
        return candidates[index], True, crossed

    def draw(self, episode_id: str, task_id: str, failure_ordinal: int) -> PlaceboDraw:
        """The marker for the `failure_ordinal`-th failure (1-based) of an episode.

        Ordinal 1 is the episode's first failure and is bare, matching the
        truthful arm. Ordinals past the donor's own length wrap.
        """
        if failure_ordinal <= 1:
            return PlaceboDraw(None, None, None, wrapped=False, fallback=False)
        donor, fallback, crossed = self.donor_for(episode_id, task_id)
        offset = failure_ordinal - 2
        index = offset % len(donor.markers)
        return PlaceboDraw(
            marker=donor.markers[index],
            donor_episode_id=donor.episode_id,
            donor_index=index,
            wrapped=offset >= len(donor.markers),
            fallback=fallback,
            task_mismatch=crossed,
        )

    @classmethod
    def from_file(cls, path: str | Path) -> PlaceboPool:
        raw = json.loads(Path(path).read_text())
        return cls(
            [
                Donor(d["episode_id"], d["task_id"], tuple(bool(m) for m in d["markers"]))
                for d in raw["donors"]
            ],
            source=str(path),
        )


_POOL_CACHE: dict[str, PlaceboPool] = {}


def load_pool(path: str | None = None) -> PlaceboPool:
    """The configured pool, cached per path.

    Cached because the app serves every episode of a sweep from one process and
    the pool is immutable; keyed by path so a test can point at another file
    without poisoning the cache.
    """
    resolved = path or os.environ.get(POOL_ENV)
    if not resolved:
        raise RuntimeError(
            f"{ENABLE_ENV} is set but {POOL_ENV} is not. The yoked arm replays donor "
            "sequences from a file; without one there is nothing to replay. Build it with "
            "scripts/build_placebo_pool.py."
        )
    if resolved not in _POOL_CACHE:
        _POOL_CACHE[resolved] = PlaceboPool.from_file(resolved)
    return _POOL_CACHE[resolved]


def draw_placebo_marker(episode_id: str, task_id: str, failure_ordinal: int) -> PlaceboDraw | None:
    """The yoked draw for one failed submission, or None when the arm is off.

    Deliberately takes no violation set. The control's entire claim is that the
    marker cannot depend on the agent's true progress, and the cheapest way to
    guarantee that is to withhold the input rather than to promise not to use
    it.
    """
    if not os.environ.get(ENABLE_ENV):
        return None
    from .feedback import assert_single_feedback_arm

    assert_single_feedback_arm()
    return load_pool().draw(episode_id, task_id, failure_ordinal)
