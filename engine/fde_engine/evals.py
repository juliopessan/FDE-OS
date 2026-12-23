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
import tempfile
import time
from pathlib import Path

from . import db as store
from .llm_client import GEMINI_MODEL, HAIKU_MODEL, OPENROUTER_MODEL
from .pipeline import check_engagement, run_engagement_pipeline

CASES_DIR = Path(__file__).resolve().parents[1] / "evals" / "cases"
RESULTS_DIR = CASES_DIR.parent / "results"

#: Key, model, and USD per million tokens in and out. The prices only size the
#: bill before it is paid; platform/src/lib/token-cost.ts prices real runs.
PROVIDERS = {
    "gemini": ("GEMINI_API_KEY", GEMINI_MODEL, 1.50, 7.50),  # from 2027-01-01; half before
    "deepseek": ("OPENROUTER_API_KEY", OPENROUTER_MODEL, 0.05, 0.48),
    "haiku": ("ANTHROPIC_API_KEY", HAIKU_MODEL, 1.00, 5.00),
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
    return round((prompt * price_in + completion * price_out) / 1e6, 4)


def plan(cases: dict[str, dict], provider: str) -> dict:
    each = _cost(provider, *TYPICAL_RUN)
    return {
        "cases": {n: c["why"] for n, c in cases.items()},
        "model": PROVIDERS[provider][1],
        "estimatedCostUsd": round(each * len(cases), 2),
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


def run_case(name: str, case: dict, provider: str, schema_from: Path) -> dict:
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        conn = _throwaway_db(schema_from, Path(tmp) / "eval.db")
        try:
            fields = {"id": name, **case["engagement"]}
            conn.execute(
                f"INSERT INTO engagements ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})",
                tuple(fields.values()),
            )
            conn.commit()
            try:
                run_engagement_pipeline(conn, name)
            except Exception as err:  # noqa: BLE001 — a failed case is a result
                outcome = {"error": str(err)}
            else:
                run_id = next(
                    r["id"] for r in store.completed_runs(conn, name) if r["agent_key"] == "assessor"
                )
                report = check_engagement(conn, name)
                outcome = {
                    "unexpected": compare(case["expect"], store.get_calculation(conn, run_id)),
                    "findings": [f for c in report["checks"] for f in c["findings"]],
                }
            rows = conn.execute(
                "SELECT model, prompt_tokens p, completion_tokens c FROM phase_runs"
                " UNION ALL SELECT model, prompt_tokens, completion_tokens FROM model_calls"
            ).fetchall()
            corrections = conn.execute(
                "SELECT COUNT(*) FROM model_calls WHERE purpose LIKE '%-correction'"
            ).fetchone()[0]
        finally:
            conn.close()
    return {
        "case": name,
        "passed": not (outcome.get("error") or outcome.get("unexpected") or outcome.get("findings")),
        **outcome,
        "corrections": corrections,
        "costUsd": _cost(provider, sum(r["p"] or 0 for r in rows), sum(r["c"] or 0 for r in rows)),
        "seconds": round(time.monotonic() - started),
    }


def run(cases: dict[str, dict], provider: str, schema_from: Path) -> dict:
    env_key, model, *_ = PROVIDERS[provider]
    if not os.environ.get(env_key, "").strip():
        raise LookupError(f"{env_key} is not set.")
    # One provider only: a silent fallback would score the wrong model.
    for other, *_ in PROVIDERS.values():
        if other != env_key:
            os.environ.pop(other, None)

    results = [run_case(n, c, provider, schema_from) for n, c in cases.items()]
    summary = {
        "model": model,
        "passed": sum(r["passed"] for r in results),
        "of": len(results),
        "costUsd": round(sum(r["costUsd"] for r in results), 3),
        "results": results,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{provider}.json"
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), "utf-8")
    return {**summary, "saved": str(path)}
