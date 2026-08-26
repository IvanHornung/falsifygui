"""Environment-specific bridges into the scorer.

The modules under `falsifygui.scoring` proper are stdlib-only and know nothing
about any particular environment -- that is what makes the scorer portable
between this repo and the checkout benchmark. An adapter is the deliberate
exception: it imports one environment's real task definitions and derives a
`RuleSpec` from them.

Nothing here is imported by `falsifygui.scoring.__init__`, so the core stays
dependency-free for anyone who only wants to score a rulebook.
"""
