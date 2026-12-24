"""The report page itself: what the operator typed is text, not markup."""

import pytest

from fde_engine.render import render_consolidated_report


@pytest.mark.parametrize("field", ["customerName", "objective", "industry", "companySize"])
def test_intake_fields_are_escaped(field):
    engagement = {"customerName": "Acme", "objective": "x", field: "R&D <img src=x>"}
    page = render_consolidated_report(
        engagement=engagement, executive_summary="Summary.", phase_reports=[]
    )
    assert "<img" not in page
    assert "R&amp;D &lt;img src=x&gt;" in page
