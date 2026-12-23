"""Provider routing, with every provider replaced by a fake.

What matters here is the order of the chain, which calls get the length
budget, and how an OpenRouter response is read — none of which needs a paid
call to check.
"""

from __future__ import annotations

import httpx
import pytest

from fde_engine import llm_client
from fde_engine.llm_client import (
    FALLBACK_LENGTH_BUDGET,
    FALLBACK_LENGTH_REMINDER,
    GenerateResult,
)


class CallLog(list):
    """(provider, system) per call, plus the set of providers set to fail."""

    def __init__(self):
        super().__init__()
        self.failing: set[str] = set()
        self.prompts: list[tuple[str, str]] = []


@pytest.fixture
def calls(monkeypatch):
    """Fake all three providers; record (provider, system) per call."""
    log = CallLog()
    failing = log.failing

    def fake(name):
        def call(key, *, system, prompt, max_tokens):
            log.append((name, system))
            log.prompts.append((name, prompt))
            if name in failing:
                raise RuntimeError(f"{name} down")
            return GenerateResult(text=f"from {name}", model=name)
        return call

    monkeypatch.setattr(llm_client, "_with_gemini", fake("gemini"))
    monkeypatch.setattr(llm_client, "_with_openrouter", fake("openrouter"))
    monkeypatch.setattr(llm_client, "_with_haiku", fake("haiku"))
    for var in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(var, "k")
    return log


def gen(**kw):
    return llm_client.generate_text(system="SYS", prompt="P", max_tokens=100, **kw)


def test_gemini_answers_first(calls):
    assert gen(artifact=True).model == "gemini"
    assert [c[0] for c in calls] == ["gemini"]


def test_deepseek_is_the_first_fallback_and_haiku_the_last(calls):
    calls.failing.update({"gemini"})
    assert gen().model == "openrouter"
    calls.failing.update({"openrouter"})
    calls.clear()
    assert gen().model == "haiku"
    assert [c[0] for c in calls] == ["gemini", "openrouter", "haiku"]


def test_only_a_fallback_writing_an_artifact_gets_the_length_budget(calls):
    calls.failing.update({"gemini", "openrouter"})
    gen(artifact=True)
    systems = dict(calls)
    assert FALLBACK_LENGTH_BUDGET not in systems["gemini"]
    assert systems["openrouter"].endswith(FALLBACK_LENGTH_BUDGET)
    assert systems["haiku"].endswith(FALLBACK_LENGTH_BUDGET)
    prompts = dict(calls.prompts)
    assert prompts["gemini"] == "P"
    assert prompts["haiku"].endswith(FALLBACK_LENGTH_REMINDER)

    calls.clear()
    gen(artifact=False)  # brief extraction, synthesis: no budget
    assert all(FALLBACK_LENGTH_BUDGET not in s for _, s in calls)


def test_a_provider_without_a_key_is_skipped(calls, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    calls.failing.add("gemini")
    assert gen().model == "haiku"
    assert [c[0] for c in calls] == ["gemini", "haiku"]


def test_when_every_provider_fails_the_last_error_surfaces(calls):
    calls.failing.update({"gemini", "openrouter", "haiku"})
    with pytest.raises(RuntimeError, match="haiku down"):
        gen()


def test_no_key_at_all_says_which_to_set(monkeypatch):
    for var in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(llm_client.NoModelKeyError, match="OPENROUTER_API_KEY"):
        gen()


# --- reading an OpenRouter response --------------------------------------


def openrouter_returns(monkeypatch, status, body):
    sent = {}

    def post(url, *, headers, json, timeout):
        sent.update(json)
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    return sent


def call_openrouter():
    return llm_client._with_openrouter("k", system="S", prompt="P", max_tokens=10)


def test_openrouter_success_and_the_privacy_routing_it_sends(monkeypatch):
    sent = openrouter_returns(monkeypatch, 200, {
        "model": "deepseek/deepseek-v4.1-flash",
        "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3},
    })
    r = call_openrouter()
    assert (r.text, r.prompt_tokens, r.completion_tokens, r.truncated) == ("hello", 7, 3, False)
    # Client material must only reach endpoints that keep and train on nothing.
    assert sent["provider"] == {"data_collection": "deny", "zdr": True}
    assert sent["model"] == llm_client.OPENROUTER_MODEL
    # Reasoning comes out of max_tokens, so the text needs room besides it.
    assert sent["max_tokens"] == 10 + llm_client.REASONING_HEADROOM


def test_openrouter_length_stop_is_truncation(monkeypatch):
    openrouter_returns(monkeypatch, 200, {
        "choices": [{"message": {"content": "cut"}, "finish_reason": "length"}],
    })
    assert call_openrouter().truncated is True


@pytest.mark.parametrize("status,body", [
    (402, {"error": {"message": "Insufficient credits"}}),
    (200, {"error": {"message": "No endpoints found matching your data policy"}}),
    (200, {"choices": [{"message": {"content": ""}, "finish_reason": "error"}]}),
    (200, {"choices": [{"message": {"content": "  "}, "finish_reason": "stop"}]}),
])
def test_openrouter_failures_raise_so_the_chain_moves_on(monkeypatch, status, body):
    openrouter_returns(monkeypatch, status, body)
    with pytest.raises(RuntimeError):
        call_openrouter()


class _Block:
    def __init__(self, type, text=""):
        self.type, self.text = type, text


def _haiku_answers(monkeypatch, *blocks, stop_reason="end_turn"):
    """Replace the Anthropic client with one that streams a fixed message."""
    from types import SimpleNamespace

    import anthropic

    sent = {}
    message = SimpleNamespace(
        content=list(blocks), stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=5, output_tokens=7),
    )

    class Stream:
        def __enter__(self):
            return SimpleNamespace(get_final_message=lambda: message)

        def __exit__(self, *exc):
            return False

    def stream(**kwargs):
        sent.update(kwargs)
        return Stream()

    monkeypatch.setattr(
        anthropic, "Anthropic", lambda **_: SimpleNamespace(messages=SimpleNamespace(stream=stream))
    )
    return sent


def test_haiku_leaves_room_for_thinking_and_skips_its_blocks(monkeypatch):
    sent = _haiku_answers(monkeypatch, _Block("thinking"), _Block("text", "a"), _Block("text", "b"))
    result = llm_client._with_haiku("k", system="s", prompt="p", max_tokens=10)
    assert result.text == "ab" and result.completion_tokens == 7
    assert sent["max_tokens"] == 10 + llm_client.REASONING_HEADROOM
    # Rejected or advised against by Haiku 5.5.
    assert not {"temperature", "top_p", "top_k", "thinking"} & set(sent)


@pytest.mark.parametrize("stop, blocks", [("refusal", [_Block("text", "x")]), ("max_tokens", [_Block("thinking")])])
def test_haiku_without_an_answer_is_a_failure(monkeypatch, stop, blocks):
    _haiku_answers(monkeypatch, *blocks, stop_reason=stop)
    with pytest.raises(RuntimeError, match="Haiku"):
        llm_client._with_haiku("k", system="s", prompt="p", max_tokens=10)


def test_haiku_that_never_finishes_is_cut_at_the_deadline(monkeypatch):
    import threading
    from types import SimpleNamespace

    import anthropic

    closed = threading.Event()

    class Stream:
        def __enter__(self):
            # Ends quietly once closed, with half an answer.
            return SimpleNamespace(close=closed.set, get_final_message=lambda: closed.wait(5))

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(llm_client, "HAIKU_DEADLINE_SECONDS", 0.05)
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: SimpleNamespace(
        messages=SimpleNamespace(stream=lambda **_: Stream())))
    with pytest.raises(TimeoutError, match="did not finish"):
        llm_client._with_haiku("k", system="s", prompt="p", max_tokens=10)
