"""Model configuration and client construction.

The single place a "which model, at which endpoint, with which key" decision
is made. Everything else -- agents, runner, sweep scripts -- receives a built
client and has no opinion about where it came from.

The contract this package enforces (see the model-resolution audit in the
merge notes): no silent defaults. A run either names a resolvable model or
fails at startup; it never quietly falls back to an env var or a hardcoded
model string.
"""
from .build import build_client
from .config import ModelConfig, resolve_model

__all__ = ["ModelConfig", "resolve_model", "build_client"]
