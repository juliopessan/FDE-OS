"""Every model call the pipeline makes goes through here.

Three providers, tried in order, each only when its key is configured:

1. Gemini 3.7 Flash — the primary. Fast, cheap, and the model every report
   so far was calibrated against.
2. DeepSeek V4.1 Flash through OpenRouter — the first fallback. The cheapest of
   the three, and routed only to endpoints that neither store nor train on
   the prompt (see _with_openrouter).
3. Claude Haiku 5.5 — the last resort.

A provider that errors hands the call to the next one. Callers never need to
know which model answered; the returned `model` records it for the audit
trail, persisted per phase run.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-3.7-flash"
#: Pinned rather than an `~…-latest` alias, so a report can be traced to the
#: model that wrote it and does not change character between runs.
OPENROUTER_MODEL = "deepseek/deepseek-v4.1-flash"
HAIKU_MODEL = "claude-haiku-5-5"  # already a pinned id: it has no dated form

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

#: DeepSeek's own API. For the fixed eval cases only, whose clients are
#: fictional: its policy allows storage in China, training on the input, and
#: retention for the life of the account. No client's material goes there, so
#: it is not in _providers() and its key alone does not start a pipeline.
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODEL = "deepseek-flash"

#: Without a timeout a hung request has no way to fail, and a stalled pipeline
#: looks identical to a slow one. The providers need different numbers
#: because the timeout means different things to each.
#:
#: Haiku is streamed, so this is how long the stream may go silent — 90
#: seconds without a byte is a hung connection, however long the answer.
CALL_TIMEOUT_SECONDS = 90.0

#: And the longest the whole answer may take. A stream kept open by keep-alives
#: never goes silent: one call that usually takes a minute sat for eleven.
HAIKU_DEADLINE_SECONDS = 240.0

#: Gemini's SDK forwards the timeout to Google as the deadline for the whole
#: operation, and the server enforces it with a 504 DEADLINE_EXCEEDED. Agents
#: usually finish in 15–40 seconds; at 90 a slow afternoon at the provider
#: pushed long artifacts over the line and into the fallback. 180 leaves room
#: for that while keeping one agent's worst case well inside the ten minutes
#: after which a run's claim on its engagement is presumed dead
#: (db.CLAIM_STALE_AFTER). OpenRouter gets the same whole-answer budget.
GEMINI_TIMEOUT_SECONDS = 180.0
OPENROUTER_TIMEOUT_SECONDS = 180.0

#: DeepSeek and Haiku 5.5 reason by default, inside the same max_tokens as the
#: answer. On DeepSeek one
#: QA artifact spent about 17k of its 24k thinking and was cut off in its last
#: sentence. The request adds this on top of what the caller asks for the text.
REASONING_HEADROOM = 12_000

#: The fallbacks write far longer than Gemini given the same prompt. Gemini
#: averages ~2,800 words per artifact (~4,600 tokens, max 7.7k across 87
#: runs). With Gemini out, Haiku 4.5 wrote 10–24k tokens per agent: a run took 21
#: minutes instead of 3–5, cost twice as much, and one artifact hit the 24k
#: ceiling and was cut off mid-section. So when a fallback writes an artifact,
#: it is told the size the reports were calibrated at.
FALLBACK_LENGTH_BUDGET = """

LENGTH BUDGET — this matters as much as the content:
- Keep this artifact to about 2,500–3,500 words, and never beyond 4,500.
- Spend the words on findings, figures and decisions. Do not restate the brief
  or earlier phases at length; cite them in a phrase.
- One table per idea. Do not repeat a table's content in prose next to it.
- If you are running long, cut repetition and narration first, never a
  constraint, a figure or a decision.
"""

#: The same budget, restated at the end of the request.
FALLBACK_LENGTH_REMINDER = (
    "\n\nReminder: about 2,500–3,500 words, never beyond 4,500. "
    "Cut repetition before facts."
)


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
    """No provider is configured."""


@dataclass(frozen=True)
class _Provider:
    name: str
    env_key: str
    call: Callable[..., GenerateResult]
    #: Writes long unless told otherwise; gets FALLBACK_LENGTH_BUDGET on
    #: artifact-length calls.
    verbose: bool


def _providers() -> tuple[_Provider, ...]:
    return (
        _Provider("Gemini", "GEMINI_API_KEY", _with_gemini, verbose=False),
        _Provider("DeepSeek (OpenRouter)", "OPENROUTER_API_KEY", _with_openrouter, verbose=True),
        _Provider("Haiku", "ANTHROPIC_API_KEY", _with_haiku, verbose=True),
    )


#: Set by the eval runner alone, to send every call to one provider.
_eval_provider: _Provider | None = None


def use_deepseek_for_evals() -> None:
    """Send every later call in this process to DeepSeek's own API."""
    global _eval_provider
    _eval_provider = _Provider("DeepSeek", "DEEPSEEK_API_KEY", _with_deepseek, verbose=True)


def generate_text(
    *, system: str, prompt: str, max_tokens: int, artifact: bool = False
) -> GenerateResult:
    """Route one call down the provider chain.

    `artifact` marks a full phase artifact — the calls where a verbose
    fallback needs the length budget. Short structured calls (the brief
    extraction, the synthesis) leave it off.
    """
    chain = (_eval_provider,) if _eval_provider else _providers()
    configured = [p for p in chain if os.environ.get(p.env_key, "").strip()]
    if not configured:
        raise NoModelKeyError(
            "No model key is set. Add GEMINI_API_KEY, OPENROUTER_API_KEY or "
            "ANTHROPIC_API_KEY to platform/.env.local."
        )

    last_error: Exception | None = None
    for i, provider in enumerate(configured):
        budgeted = artifact and provider.verbose
        try:
            return provider.call(
                os.environ[provider.env_key].strip(),
                # In the system prompt alone, Haiku cut its length in half but
                # still ran past the cap (~6k words where Gemini writes ~2.8k).
                # Restated as the last thing it reads, it holds.
                system=system + FALLBACK_LENGTH_BUDGET if budgeted else system,
                prompt=prompt + FALLBACK_LENGTH_REMINDER if budgeted else prompt,
                max_tokens=max_tokens,
            )
        except Exception as err:  # noqa: BLE001 — any provider failure falls through
            last_error = err
            nxt = configured[i + 1].name if i + 1 < len(configured) else None
            if nxt:
                log.warning("%s call failed, falling back to %s: %s", provider.name, nxt, err)

    assert last_error is not None
    raise last_error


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

    # Reasoning is reported beside the visible answer, not inside it, and is
    # billed at the output rate. Leaving it out understated every cost shown.
    visible = getattr(usage, "candidates_token_count", None)
    thoughts = getattr(usage, "thoughts_token_count", None)

    return GenerateResult(
        text=text,
        model=GEMINI_MODEL,
        prompt_tokens=getattr(usage, "prompt_token_count", None),
        completion_tokens=None if visible is None else visible + (thoughts or 0),
        truncated=str(finish).endswith("MAX_TOKENS"),
    )


def _with_openrouter(
    api_key: str, *, system: str, prompt: str, max_tokens: int
) -> GenerateResult:
    return _chat_completion(
        "OpenRouter",
        OPENROUTER_URL,
        api_key,
        OPENROUTER_MODEL,
        system=system,
        prompt=prompt,
        max_tokens=max_tokens,
        extra={
            # Client discovery material. OpenRouter picks among the providers
            # hosting the model; this restricts it to endpoints that neither
            # collect the data nor keep it (zero data retention). When no
            # endpoint qualifies the call fails, and the chain moves on to
            # Haiku — failing closed, never routing somewhere that keeps it.
            "provider": {"data_collection": "deny", "zdr": True},
        },
    )


def _with_deepseek(
    api_key: str, *, system: str, prompt: str, max_tokens: int
) -> GenerateResult:
    """Fixed eval cases only. See DEEPSEEK_URL."""
    return _chat_completion(
        "DeepSeek", DEEPSEEK_URL, api_key, DEEPSEEK_MODEL,
        system=system, prompt=prompt, max_tokens=max_tokens, extra={},
    )


def _chat_completion(
    name: str, url: str, api_key: str, model: str,
    *, system: str, prompt: str, max_tokens: int, extra: dict,
) -> GenerateResult:
    import httpx

    response = httpx.post(
        url,
        headers={"Authorization": f"Bearer {api_key}", "X-Title": "FDE OS"},
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens + REASONING_HEADROOM,
            **extra,
        },
        timeout=OPENROUTER_TIMEOUT_SECONDS,
    )
    body = response.json() if response.content else {}

    # OpenRouter reports some failures in the body rather than the status.
    if response.status_code >= 400 or "error" in body:
        err = body.get("error", {})
        raise RuntimeError(
            f"{name} {response.status_code}: "
            f"{err.get('message', response.text[:200]) if isinstance(err, dict) else err}"
        )

    choice = (body.get("choices") or [{}])[0]
    if choice.get("finish_reason") == "error":
        raise RuntimeError(f"{name}: the provider ended the generation with an error.")
    text = (choice.get("message") or {}).get("content") or ""
    if not text.strip():
        raise RuntimeError(f"{name} returned an empty response.")

    usage = body.get("usage") or {}
    return GenerateResult(
        text=text,
        model=body.get("model") or model,
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        truncated=choice.get("finish_reason") == "length",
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
        max_tokens=max_tokens + REASONING_HEADROOM,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        expired = threading.Event()

        def expire() -> None:
            expired.set()
            stream.close()

        timer = threading.Timer(HAIKU_DEADLINE_SECONDS, expire)
        timer.daemon = True
        timer.start()
        try:
            message = stream.get_final_message()
        except Exception:
            if not expired.is_set():
                raise
        finally:
            timer.cancel()
        # Closing may also end the stream quietly, with half an answer.
        if expired.is_set():
            raise TimeoutError(f"Haiku did not finish within {HAIKU_DEADLINE_SECONDS:.0f} seconds.")

    # A refusal is a normal response with its own stop reason, not an API error.
    if message.stop_reason == "refusal":
        raise RuntimeError("Haiku declined this request.")
    text = "".join(b.text for b in message.content if b.type == "text")
    if not text.strip():
        raise RuntimeError("Haiku returned an empty response.")

    return GenerateResult(
        text=text,
        model=HAIKU_MODEL,
        prompt_tokens=message.usage.input_tokens,
        completion_tokens=message.usage.output_tokens,
        truncated=message.stop_reason == "max_tokens",
    )
