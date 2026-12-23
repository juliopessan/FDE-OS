"""Each check, on the defect it exists for and on the text it must leave alone."""

from __future__ import annotations

import pytest

from fde_engine import checks

CLIENT = "We process 12,000 invoices a month at 14 minutes each. Target: 60–70% less effort."
ROI = {
    "baselineHours": 2800.0,
    "operatingCostMonthly": 2460.0,
    "hourlyRate": None,
    "scenarios": {
        "conservative": {"hoursReleased": 1320.0, "reductionPct": 47.1},
        "expected": {"hoursReleased": 2020.0, "reductionPct": 72.1},
        "optimistic": {"hoursReleased": 2425.0, "reductionPct": 86.6},
    },
}


def found(text: str, *, client: str = CLIENT, **kwargs) -> list[str]:
    return [f.check for f in checks.check_report({"S": text}, client_text=client, **kwargs)]


def table(header: str, *rows: str) -> str:
    return "\n".join([header, "|" + "---|" * (header.count("|") - 1), *rows])


@pytest.mark.parametrize("text", ["We need the invoice sample and the SAP", "Done.\n\n```mermaid\nA-->B"])
def test_cut_off_text(text):
    assert found(text) == ["complete"]


@pytest.mark.parametrize("text", ["All done.", "| a | b |", "- **Next step** — *confirmed*", "```\nx\n```"])
def test_finished_text(text):
    assert found(text) == []


def test_unfilled_figure():
    assert found("We expect {{roi.headline}}.") == ["placeholders"]
    assert found("Email template: Dear {{customer_name}}.") == []


def test_total_that_is_not_the_sum():
    rows = ("| P1 | 52.67 |", "| P2 | 69.00 |", "| P3 | 129.33 |", "| P4 | 64.00 |")
    assert found(table("| Phase | Hours |", *rows, "| **Total** | 328.0 |")) == ["totals"]
    assert found(table("| Phase | Hours |", *rows, "| **Total** | 315.0 |")) == []


def test_columns_that_do_not_add_up_by_nature():
    text = table(
        "| Phase | Std dev (h) | Reinforced weeks | Cost |",
        "| P1 | 3.0 | 2.0 | $10 |", "| P2 | 4.0 | 3.0 | 5 hours |", "| Total | 5.0 | 3.5 | $99 |",
    )
    assert found(text) == []


def test_pert():
    header = "| Task | Optimistic (h) | Most likely (h) | Pessimistic (h) | PERT (h) |"
    assert found(table(header, "| UAT | 24 | 40 | 64 | 40.7 |")) == ["pert"]
    assert found(table(header, "| UAT | 24 | 40 | 64 | 41.3 |")) == []


def test_invented_rate_is_reported_once_per_rate():
    assert found("At $35.00/hour. Again $35/h. Then $40 per hour.") == ["hourly-rate"]  # 40 is illustrative


def test_rates_that_have_a_source():
    assert found("At USD 42.5 per hour.", hourly_rate=42.5) == []
    assert found("At $35/hour.", client=CLIENT + " An analyst costs $35 per hour.") == []
    assert found("Covered from USD 1.22 per hour upwards.", roi=ROI) == []
    assert found("Alert when hourly spend exceeds $150.00/hour.") == []


def test_a_number_the_client_used_for_something_else_is_not_a_rate():
    assert found("At $14/hour.") == ["hourly-rate"]


def test_saving_without_an_hourly_cost():
    line = "Net annual benefit of $777,600."
    assert found(line) == ["savings"]
    assert found(line, hourly_rate=35) == []
    assert found("No annual savings are quoted; USD 98,540 is illustrative.") == []


def test_figures_that_drift_from_the_calculation():
    assert found("2,020.0 hours released, a 72.1% reduction.", roi=ROI) == []
    # The client's own 70% target, in hours.
    assert found("Hold at 1,960.0 hours released.", roi=ROI) == []
    assert found("2,494.0 hours released, an 89.1% reduction.", roi=ROI) == ["figures", "figures"]
    assert found("2,494.0 hours released.") == []


def test_production_results_before_go_live():
    header = "| Metric | Realized value |"
    assert found(table(header, "| Volume | 12,450 invoices |")) == ["measurements"]
    assert found(table(header, "| Volume | Measured after go-live |")) == []


def test_payload_lists_every_check_and_does_not_claim_what_it_could_not_compare():
    payload = checks.as_payload([], has_roi=False)
    assert [c["key"] for c in payload["checks"]] == list(checks.CHECKS)
    assert [c["key"] for c in payload["checks"] if not c["applies"]] == ["figures"]


def test_excerpts_are_shown_without_their_markdown():
    text = table("| Item | Rate |", "| **Analyst rate** | $35.00 / hour |")
    findings = checks.check_report({"S": text}, client_text=CLIENT)
    shown = [f for c in checks.as_payload(findings, has_roi=False)["checks"] for f in c["findings"]]
    assert "Analyst rate · $35.00 / hour" in shown[0]["excerpt"]
    assert not set("|*") & set(shown[0]["excerpt"])


def test_running_cost_next_to_net_value_is_not_a_saving():
    line = "| Monthly operating cost USD 2,460. Net value once Finance confirms the rate |"
    assert found(line, roi=ROI) == []
    assert found(line.replace("rate |", "rate, about USD 98,540 |"), roi=ROI) == ["savings"]
