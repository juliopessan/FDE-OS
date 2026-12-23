"""The eval runner and `check`, with the model replaced by a fake: no cost."""

from __future__ import annotations

import sqlite3

import pytest
from test_pipeline import ENGAGEMENT, SCHEMA, conn, model  # noqa: F401 — fixtures

from fde_engine import evals, pipeline


@pytest.fixture
def app_db(tmp_path, monkeypatch):
    monkeypatch.setattr(evals, "RESULTS_DIR", tmp_path / "results")
    path = tmp_path / "app.db"
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO engagements (id, customer_name, objective) VALUES ('real', 'Client', 'x')")
    db.commit()
    db.close()
    return path


def test_check_reads_the_stored_report_and_writes_nothing(conn, model):
    pipeline.run_engagement_pipeline(conn, ENGAGEMENT)
    before = conn.total_changes
    result = pipeline.check_engagement(conn, ENGAGEMENT)

    # The fake's artifacts are one word with no full stop; every other check passes.
    assert {c["key"] for c in result["checks"] if c["findings"]} == {"complete"}
    assert all(c["applies"] for c in result["checks"])
    assert conn.total_changes == before


def test_check_before_there_is_anything_to_check(conn):
    with pytest.raises(LookupError, match="nothing to check"):
        pipeline.check_engagement(conn, ENGAGEMENT)


def test_a_case_runs_in_a_throwaway_database(app_db, model):
    case = {
        "engagement": {"customer_name": "F", "objective": "o", "raw_intake": "Nothing measured."},
        "expect": {"hourlyRate": None, "baselineHours": 100.0, "clientStated": []},
    }
    result = evals.run_case("c", case, "deepseek", app_db)

    assert result["unexpected"] == [] and result["corrections"] == 0
    assert result["costUsd"] >= 0 and "error" not in result
    db = sqlite3.connect(app_db)
    assert db.execute("SELECT id FROM engagements").fetchall() == [("real",)]
    assert db.execute("SELECT COUNT(*) FROM phase_runs").fetchone() == (0,)


def test_a_figure_the_case_did_not_expect_fails_it(app_db, model):
    case = {
        "engagement": {"customer_name": "F", "objective": "o"},
        "expect": {"baselineHours": 1500.0, "clientStated": ["volumePerMonth"]},
    }
    result = evals.run_case("c", case, "deepseek", app_db)
    assert not result["passed"]
    assert result["unexpected"] == [
        "baselineHours: expected 1500.0, got 100.0",
        "clientStated: expected ['volumePerMonth'], got []",
    ]
    assert (evals.RESULTS_DIR / "c-deepseek.db").exists()  # kept, to see why


def test_a_run_that_breaks_is_a_failed_case_and_still_costed(app_db, model):
    model.fail_on = 4
    result = evals.run_case("c", {"engagement": {"customer_name": "F", "objective": "o"}, "expect": {}}, "haiku", app_db)
    assert not result["passed"] and "timed out" in result["error"]
    assert result["costUsd"] > 0


def test_a_broken_case_keeps_what_was_paid_for_and_resumes(app_db, model, monkeypatch):
    monkeypatch.setattr(evals, "check_engagement", lambda *_: {"checks": []})
    case = {"engagement": {"customer_name": "F", "objective": "o"}, "expect": {"baselineHours": 100.0}}
    model.fail_on = 10  # the synthesis, after all nine agents
    first = evals.run_case("c", case, "deepseek", app_db)
    assert first["resumable"] and first["unexpected"] == []  # judged on what exists
    assert (evals.RESULTS_DIR / "c-deepseek.db").exists()

    model.fail_on = None
    second = evals.run_case("c", case, "deepseek", app_db, resume=True)
    assert "error" not in second and len(model.prompts) == 11
    assert not (evals.RESULTS_DIR / "c-deepseek.db").exists()


def test_without_resume_a_case_starts_over(app_db, model):
    case = {"engagement": {"customer_name": "F", "objective": "o"}, "expect": {}}
    model.fail_on = 10
    evals.run_case("c", case, "deepseek", app_db)
    model.fail_on = None
    evals.run_case("c", case, "deepseek", app_db)
    assert len(model.prompts) == 20


def test_the_shipped_cases_are_fictional_and_say_why():
    cases = evals.load_cases()
    assert len(cases) == 3
    for case in cases.values():
        assert "(fictional)" in case["engagement"]["customer_name"]
        assert case["why"] and case["expect"]
    with pytest.raises(LookupError, match="Unknown case"):
        evals.load_cases(["nope"])


def test_only_the_named_provider_may_answer(monkeypatch, app_db, model, tmp_path):
    import os

    for key, *_ in evals.PROVIDERS.values():
        monkeypatch.setenv(key, "test")
    evals.run({}, "deepseek", app_db)
    assert [k for k, *_ in evals.PROVIDERS.values() if os.environ.get(k)] == ["OPENROUTER_API_KEY"]


@pytest.fixture
def direct(monkeypatch):
    from fde_engine import llm_client

    monkeypatch.setattr(llm_client, "_eval_provider", None)
    for key, *_ in evals.PROVIDERS.values():
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    return llm_client


def test_an_engagement_never_reaches_deepseeks_own_api(direct):
    with pytest.raises(direct.NoModelKeyError):
        direct.generate_text(system="s", prompt="p", max_tokens=1)


def test_the_eval_runner_sends_everything_to_deepseeks_own_api(direct, monkeypatch, app_db):
    sent = {}

    def answer(name, url, *args, **kwargs):
        sent.update(name=name, url=url)
        return direct.GenerateResult(text="x", model="deepseek-flash")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "other")
    monkeypatch.setattr(direct, "_chat_completion", answer)
    monkeypatch.setattr(evals, "balance", lambda _: 5.0)
    monkeypatch.setattr(evals, "run_case", lambda *a: {
        "passed": direct.generate_text(system="s", prompt="p", max_tokens=1).text == "x", "costUsd": 0.0})
    result = evals.run({"c": {"why": "w"}}, "deepseek-direct", app_db)
    assert result["passed"] == 1 and result["balanceUsd"] == 5.0
    assert sent["url"] == direct.DEEPSEEK_URL


def test_too_little_credit_stops_before_anything_is_spent(direct, monkeypatch, app_db):
    monkeypatch.setattr(evals, "balance", lambda _: 0.01)
    with pytest.raises(LookupError, match="credit left"):
        evals.run({"c": {"why": "w"}}, "deepseek-direct", app_db)
