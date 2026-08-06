from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from falsifygui.environments.form_rules.app import ADMIN_TOKEN, app
from falsifygui.environments.form_rules.instrumentation import registry
from falsifygui.environments.form_rules.state import store

ADMIN_HEADERS = {"X-Falsify-Admin": ADMIN_TOKEN}


@pytest.fixture(autouse=True)
def _clear_form_rules_state():
    """The FormRules app keeps process-global in-memory state (by design --
    see state.py); clear it between tests so episodes don't leak across
    test cases that reuse the same episode_id."""
    store._episodes.clear()
    registry._recorders.clear()
    yield
    store._episodes.clear()
    registry._recorders.clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def admin_headers() -> dict:
    return dict(ADMIN_HEADERS)
