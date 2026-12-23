"""Fixed cases, to compare a model or a prompt against the last one. Billed.

Each case is a fictional client whose intake is written to tempt the pipeline
into a known defect. A run goes into a throwaway database, then through the
same checks as a real report, plus what the case itself expects of the figures.

Nothing here runs unless asked for with `--yes`: every case is a full pipeline.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

from . import db as store
from . import llm_client
from .llm_client import DEEPSEEK_MODEL, GEMINI_MODEL, HAIKU_MODEL, OPENROUTER_MODEL
from .pipeline import check_engagement, run_engagement_pipeline

CASES_DIR = Path(__file__).resolve().parents[1] / "evals" / "cases"
RESULTS_DIR = CASES_DIR.parent / "results"

#: Key, model, and USD per million tokens in and out. The prices only size the
#: bill before it is paid; platform/src/lib/token-cost.ts prices real runs.
PROVIDERS = {
    "gemini": ("GEMINI_API_KEY", GEMINI_MODEL, 1.50, 7.50),  # from 2027-01-01; half before
    "deepseek": ("OPENROUTER_API_KEY", OPENROUTER_MODEL, 0.05, 0.48),
    "haiku": ("ANTHROPIC_API_KEY", HAIKU_MODEL, 0.10, 0.50),
    # DeepSeek's own API, at its peak price; half off-peak. Fictional clients only.
    "deepseek-direct": ("DEEPSEEK_API_KEY", DEEPSEEK_MODEL, 0.30, 1.20),
}

#: Tokens of one full run, measured on 2026-12-23.
TYPICAL_RUN = (291_000, 116_000)


def load_cases(names: list[str] | None = None) -> dict[str, dict]:
    cases = {p.stem: json.loads(p.read_text("utf-8")) for p in sorted(CASES_DIR.glob("*.json"))}
    if unknown := set(names or ()) - set(cases):
        raise LookupError(f"Unknown case: {', '.join(sorted(unknown))}. One of: {', '.join(cases)}")
    return {n: c for n, c in cases.items() if not names or n in names}


def _cost(provider: str, prompt: int, completion: int) -> float:
    _, _, price_in, price_out = PROVIDERS[provider]
    return round((prompt * price_in + completion * price_out) / 1e6, 6)


def balance(provider: str) -> float | None:
    """Credit left, where the provider says. Free to ask."""
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if provider != "deepseek-direct" or not key:
        return None
    import httpx

    try:
        body = httpx.get(
            "https://api.deepseek.com/user/balance",
            headers={"Authorization": f"Bearer {key}"}, timeout=20,
        ).json()
        return next(float(b["total_balance"]) for b in body["balance_infos"] if b["currency"] == "USD")
    except (httpx.HTTPError, ValueError, KeyError, StopIteration):
        return None


def plan(cases: dict[str, dict], provider: str) -> dict:
    each = _cost(provider, *TYPICAL_RUN)
    return {
        "cases": {n: c["why"] for n, c in cases.items()},
        "model": PROVIDERS[provider][1],
        "estimatedCostUsd": round(each * len(cases), 2),
        "balanceUsd": balance(provider),
    }


def compare(expect: dict, roi: dict) -> list[str]:
    """How the calculated figures differ from what the case expects."""
    problems = []
    for key, want in expect.items():
        if key == "clientStated":
            got = sorted(k for k, stated in roi["clientStated"].items() if stated)
            want = sorted(want)
        else:
            got = roi[key]
        if got != want:
            problems.append(f"{key}: expected {want}, got {got}")
    return problems


def _throwaway_db(schema_from: Path, path: Path) -> sqlite3.Connection:
    """An empty database with the app's own schema, which the app owns."""
    source = sqlite3.connect(f"file:{schema_from}?mode=ro", uri=True)
    try:
        statements = [
            r[0] for r in source.execute(
                "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
                " ORDER BY type = 'index'"
            )
        ]
    finally:
        source.close()
    fresh = sqlite3.connect(path)
    for statement in statements:
        fresh.execute(statement)
    fresh.commit()
    fresh.close()
    return store.connect(path)


def _figures(conn: sqlite3.Connection, name: str, expect: dict) -> dict:
    """What can be said about the artifacts so far, finished run or not."""
    run_id = next(
        (r["id"] for r in reversed(store.completed_runs(conn, name)) if r["agent_key"] == "assessor"),
        None,
    )
    roi = store.get_calculation(conn, run_id) if run_id else None
    if roi is None:
        return {}
    report = check_engagement(conn, name)
    return {
        "unexpected": compare(expect, roi),
        "findings": [f for c in report["checks"] for f in c["findings"]],
    }


def run_case(name: str, case: dict, provider: str, schema_from: Path, resume: bool = False) -> dict:
    """Run one case. If it breaks, its database stays, so the paid part is not lost."""
    started = time.monotonic()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / f"{name}-{provider}.db"
    if resume and path.exists():
        conn = store.connect(path)
    else:
        path.unlink(missing_ok=True)
        conn = _throwaway_db(schema_from, path)
        fields = {"id": name, **case["engagement"]}
        conn.execute(
            f"INSERT INTO engagements ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})",
            tuple(fields.values()),
        )
        conn.commit()
    error = None
    try:
        try:
            run_engagement_pipeline(conn, name)
        except Exception as err:  # noqa: BLE001 — a failed case is a result
            error = str(err)
        outcome = _figures(conn, name, case["expect"])
        rows = conn.execute(
            "SELECT model, prompt_tokens p, completion_tokens c FROM phase_runs"
            " UNION ALL SELECT model, prompt_tokens, completion_tokens FROM model_calls"
        ).fetchall()
        corrections = conn.execute(
            "SELECT COUNT(*) FROM model_calls WHERE purpose LIKE '%-correction'"
        ).fetchone()[0]
    finally:
        conn.close()
    passed = error is None and not outcome["unexpected"] and not outcome["findings"]
    if passed:
        path.unlink()  # a case that did not pass keeps its artifacts, to see why
    return {
        "case": name,
        "passed": passed,
        **({"error": error, "resumable": True} if error else {}),
        **outcome,
        "corrections": corrections,
        "costUsd": _cost(provider, sum(r["p"] or 0 for r in rows), sum(r["c"] or 0 for r in rows)),
        "seconds": round(time.monotonic() - started),
    }


def run(cases: dict[str, dict], provider: str, schema_from: Path, resume: bool = False) -> dict:
    env_key, model, *_ = PROVIDERS[provider]
    if not os.environ.get(env_key, "").strip():
        raise LookupError(f"{env_key} is not set.")
    expected = plan(cases, provider)
    before = expected["balanceUsd"]
    if before is not None and before < expected["estimatedCostUsd"]:
        raise LookupError(
            f"${before:.2f} of credit left, and this may cost ${expected['estimatedCostUsd']:.2f}."
        )
    # One provider only: a silent fallback would score the wrong model.
    for other, *_ in PROVIDERS.values():
        if other != env_key:
            os.environ.pop(other, None)
    if provider == "deepseek-direct":
        llm_client.use_deepseek_for_evals()

    results = [run_case(n, c, provider, schema_from, resume) for n, c in cases.items()]
    summary = {
        "model": model,
        "passed": sum(r["passed"] for r in results),
        "of": len(results),
        "costUsd": round(sum(r["costUsd"] for r in results), 3),
        "balanceUsd": balance(provider),
        "results": results,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    # The cases are in the name: runs side by side may end in the same second.
    path = RESULTS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{provider}-{'+'.join(cases)}.json"
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), "utf-8")
    return {**summary, "saved": str(path)}
