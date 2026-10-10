"""Every model call the pipeline makes goes through here.

Ported from platform/src/lib/agents/llm-client.ts. Gemini 3.7 Flash first —
fast and cheap, and the roster runs ten sequential calls per engagement —
falling back to Claude Haiku 4.5 when Gemini errors or no key is configured.
Callers never need to know which model answered; the returned `model` records
it for the audit trail, persisted per phase run.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

log = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-3.7-flash"
HAIKU_MODEL = "claude-haiku-4-5-20251001"

#: Without a timeout a hung request has no way to fail, and a stalled pipeline
#: looks identical to a slow one. The two providers need different numbers
#: because the timeout means different things to each.
#:
#: Haiku is streamed, so this is how long the stream may go silent — 90
#: seconds without a byte is a hung connection, however long the answer.
CALL_TIMEOUT_SECONDS = 90.0

#: Gemini's SDK forwards the timeout to Google as the deadline for the whole
#: operation, and the server enforces it with a 504 DEADLINE_EXCEEDED. Agents
#: usually finish in 15–40 seconds; at 90 a slow afternoon at the provider
#: pushed long artifacts over the line and into the fallback. 180 leaves room
#: for that while keeping one agent's worst case — this, then a Haiku stream
#: and its one retry — well inside the ten minutes after which a run's claim
#: on its engagement is presumed dead (db.CLAIM_STALE_AFTER).
GEMINI_TIMEOUT_SECONDS = 180.0


@dataclass(frozen=True)
class GenerateResult:
    text: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    #: True when the model hit the output ceiling and the text is cut off
    #: mid-thought.
    truncated: bool = False


class NoModelKeyError(RuntimeError):
    """Neither provider is configured."""


def generate_text(*, system: str, prompt: str, max_tokens: int) -> GenerateResult:
    """Primary/fallback routing for the agent pipeline."""
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        try:
            return _with_gemini(
                gemini_key, system=system, prompt=prompt, max_tokens=max_tokens
            )
        except Exception as err:  # noqa: BLE001 — any Gemini failure falls back
            log.warning("Gemini call failed, falling back to Haiku: %s", err)

    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    if not anthropic_key:
        raise NoModelKeyError(
            "Neither GEMINI_API_KEY nor ANTHROPIC_API_KEY is set. "
            "Add at least one to platform/.env.local."
        )

    return _with_haiku(
        anthropic_key, system=system, prompt=prompt, max_tokens=max_tokens
    )


def _with_gemini(
    api_key: str, *, system: str, prompt: str, max_tokens: int
) -> GenerateResult:
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options={"timeout": int(GEMINI_TIMEOUT_SECONDS * 1000)},
    )
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=max_tokens,
        ),
    )

    text = response.text or ""
    if not text.strip():
        # Gemini 3.x spends part of max_output_tokens on internal reasoning
        # ("thoughts"). A tight budget can be consumed entirely by thinking,
        # leaving no visible answer at all.
        raise RuntimeError(
            f"Gemini returned an empty response (max_tokens={max_tokens} "
            "may have been consumed by reasoning tokens)."
        )

    usage = response.usage_metadata
    candidates = response.candidates or []
    finish = getattr(candidates[0], "finish_reason", None) if candidates else None

    return GenerateResult(
        text=text,
        model=GEMINI_MODEL,
        prompt_tokens=getattr(usage, "prompt_token_count", None),
        completion_tokens=getattr(usage, "candidates_token_count", None),
        truncated=str(finish).endswith("MAX_TOKENS"),
    )


def _with_haiku(
    api_key: str, *, system: str, prompt: str, max_tokens: int
) -> GenerateResult:
    import anthropic

    # Streamed, so the timeout means "no bytes for 90 seconds" rather than
    # "the whole answer within 90 seconds". A late-pipeline artifact runs to
    # ~8k output tokens, which Haiku cannot write inside 90 seconds; as one
    # blocking request every long artifact timed out, the SDK retried it twice,
    # and the fallback spent four and a half minutes failing on exactly the
    # calls it exists to rescue. One retry, not two: the run is resumable, so
    # a dead provider is better reported than waited on.
    client = anthropic.Anthropic(
        api_key=api_key, timeout=CALL_TIMEOUT_SECONDS, max_retries=1
    )
    with client.messages.stream(
        model=HAIKU_MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        message = stream.get_final_message()

    text = next((b.text for b in message.content if b.type == "text"), "")

    return GenerateResult(
        text=text,
        model=HAIKU_MODEL,
        prompt_tokens=message.usage.input_tokens,
        completion_tokens=message.usage.output_tokens,
        truncated=message.stop_reason == "max_tokens",
    )
