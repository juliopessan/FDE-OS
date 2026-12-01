"""Gemini first, Claude Haiku when Gemini fails.

The provider SDKs are replaced with fakes injected into sys.modules, so no
request leaves the machine. What is checked is the routing: which SDK was
called, in what order, and which model the caller is told answered — that
name is what the audit trail stores per phase.
"""

from __future__ import annotations

import sys
import types
from dataclasses import dataclass, field

import pytest

from fde_engine import llm_client

CALLS: list[str] = []


@dataclass
class FakeGemini:
    """Stands in for google.genai: its generate_content always raises."""

    fail: bool = True
    reply: str = "gemini answer"
    _log: list[str] = field(default_factory=lambda: CALLS)

    def __call__(self, api_key: str, http_options: dict | None = None):  # genai.Client
        outer = self

        class _Models:
            def generate_content(self, *, model, contents, config):
                outer._log.append(f"gemini:{model}")
                if outer.fail:
                    raise RuntimeError("503 UNAVAILABLE from primary")
                return types.SimpleNamespace(
                    text=outer.reply,
                    usage_metadata=types.SimpleNamespace(
                        prompt_token_count=11, candidates_token_count=7
                    ),
                    candidates=[types.SimpleNamespace(finish_reason="STOP")],
                )

        return types.SimpleNamespace(models=_Models())


class FakeAnthropic:
    """Stands in for anthropic.Anthropic, streaming a single text block."""

    def __init__(self, api_key: str, timeout: float, max_retries: int):
        self.api_key = api_key

    @property
    def messages(self):
        outer = self

        class _Stream:
            def __init__(self, model: str):
                self.model = model

            def __enter__(self):
                CALLS.append(f"haiku:{self.model}")
                return self

            def __exit__(self, *exc):
                return False

            def get_final_message(self):
                return types.SimpleNamespace(
                    content=[types.SimpleNamespace(type="text", text="haiku answer")],
                    usage=types.SimpleNamespace(input_tokens=5, output_tokens=3),
                    stop_reason="end_turn",
                )

        class _Messages:
            def stream(self, *, model, max_tokens, system, messages):
                return _Stream(model)

        return _Messages()


@pytest.fixture
def providers(monkeypatch: pytest.MonkeyPatch):
    """Install both fake SDKs under the names llm_client imports them by."""
    CALLS.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anthropic-test-key")

    genai_mod = types.ModuleType("google.genai")
    genai_mod.Client = FakeGemini(fail=True)
    types_mod = types.ModuleType("google.genai.types")
    types_mod.GenerateContentConfig = lambda **kw: kw
    genai_mod.types = types_mod
    google_pkg = types.ModuleType("google")
    google_pkg.genai = genai_mod
    monkeypatch.setitem(sys.modules, "google", google_pkg)
    monkeypatch.setitem(sys.modules, "google.genai", genai_mod)
    monkeypatch.setitem(sys.modules, "google.genai.types", types_mod)

    anthropic_mod = types.ModuleType("anthropic")
    anthropic_mod.Anthropic = FakeAnthropic
    monkeypatch.setitem(sys.modules, "anthropic", anthropic_mod)

    return genai_mod


def test_a_gemini_failure_falls_back_to_haiku_and_records_haiku(providers):
    providers.Client = FakeGemini(fail=True)

    result = llm_client.generate_text(system="s", prompt="p", max_tokens=100)

    # The primary was tried and failed; the secondary answered.
    assert CALLS == [f"gemini:{llm_client.GEMINI_MODEL}", f"haiku:{llm_client.HAIKU_MODEL}"]
    assert result.text == "haiku answer"
    assert result.model == llm_client.HAIKU_MODEL
    assert result.model != llm_client.GEMINI_MODEL


def test_a_gemini_answer_is_recorded_as_gemini_with_no_fallback(providers):
    providers.Client = FakeGemini(fail=False)

    result = llm_client.generate_text(system="s", prompt="p", max_tokens=100)

    assert CALLS == [f"gemini:{llm_client.GEMINI_MODEL}"]
    assert result.model == llm_client.GEMINI_MODEL
    assert result.text == "gemini answer"
