"""Retry behaviour of OpenAICompatibleClient.complete.

An unhandled 429 propagates out of the agent loop and kills the entire CLI
invocation -- every remaining task in that run, not just the failed step.
That is a silent, expensive failure mode for unattended sweeps, so the retry
path is tested rather than trusted.
"""

from unittest.mock import MagicMock, patch

import openai
import pytest

from falsifygui.agents.llm_agent import _MAX_RETRIES, OpenAICompatibleClient


def _rate_limit_error(retry_after: str | None = None):
    response = MagicMock()
    response.headers = {"retry-after": retry_after} if retry_after else {}
    return openai.RateLimitError("rate limited", response=response, body=None)


def _client_with(side_effects):
    client = OpenAICompatibleClient.__new__(OpenAICompatibleClient)
    client.model_name = "test-model"
    client.temperature = 0.0
    inner = MagicMock()
    inner.chat.completions.create.side_effect = side_effects
    client._client = inner
    return client, inner


def _ok(content='{"action": {"action": "click(\'1\')"}}'):
    resp = MagicMock()
    resp.choices = [MagicMock(message=MagicMock(content=content))]
    return resp


def test_retries_then_succeeds_without_raising():
    client, inner = _client_with([_rate_limit_error(), _rate_limit_error(), _ok()])
    with patch("time.sleep") as slept:
        out = client.complete([{"role": "user", "content": "hi"}])
    assert out == '{"action": {"action": "click(\'1\')"}}'
    assert inner.chat.completions.create.call_count == 3
    # backoff must actually grow, or a sustained limit gets hammered
    waits = [c.args[0] for c in slept.call_args_list]
    assert waits == sorted(waits) and len(waits) == 2


def test_honours_retry_after_header_over_local_backoff():
    client, _ = _client_with([_rate_limit_error(retry_after="42"), _ok()])
    with patch("time.sleep") as slept:
        client.complete([{"role": "user", "content": "hi"}])
    assert slept.call_args_list[0].args[0] == 42.0


def test_gives_up_with_a_clear_error_rather_than_looping_forever():
    client, inner = _client_with([_rate_limit_error()] * (_MAX_RETRIES + 12))
    with patch("time.sleep"):
        with pytest.raises(RuntimeError, match=f"failed after {_MAX_RETRIES} attempts"):
            client.complete([{"role": "user", "content": "hi"}])
    assert inner.chat.completions.create.call_count == _MAX_RETRIES


def test_does_not_retry_errors_that_will_not_fix_themselves():
    # a malformed request retried 8 times is 8x the latency and the same failure
    client, inner = _client_with([openai.BadRequestError("bad", response=MagicMock(), body=None)])
    with pytest.raises(openai.BadRequestError):
        client.complete([{"role": "user", "content": "hi"}])
    assert inner.chat.completions.create.call_count == 1
