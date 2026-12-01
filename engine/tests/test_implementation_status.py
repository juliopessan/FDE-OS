"""docs/implementation-status.md stays a checkable map, not prose.

The document separates what runs locally from vision and from unverified
claims. These tests pin its structure and make every evidence path resolve to
a real file, so the map cannot drift from the repository without a failure.
"""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DOC = REPO_ROOT / "docs" / "implementation-status.md"

STATUSES = {"Implemented locally", "Future vision", "Not verified"}
NO_EVIDENCE = "No evidence in repository"
PATH_TOKEN = re.compile(r"^[\w.\[\]/-]+\.(md|ts|tsx|py|json)$")


def _section(title: str) -> str:
    text = DOC.read_text(encoding="utf-8")
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    assert match, f"section '{title}' is missing from {DOC.name}"
    return match.group(1)


def _table_rows(section: str) -> list[list[str]]:
    rows = []
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if set("".join(cells)) <= set("-: "):
            continue  # the separator line
        rows.append(cells)
    return rows[1:]  # drop the header row


def _paths(cell: str) -> list[str]:
    return [t for t in re.findall(r"`([^`]+)`", cell) if PATH_TOKEN.match(t)]


@pytest.fixture(scope="module")
def capabilities() -> list[list[str]]:
    return _table_rows(_section("Capability map"))


def test_the_capability_table_uses_all_three_statuses(capabilities):
    assert {row[1] for row in capabilities} == STATUSES


def test_every_capability_has_a_known_status(capabilities):
    for name, status, _ in capabilities:
        assert status in STATUSES, f"'{name}' has unknown status '{status}'"


def test_every_capability_cites_a_real_file_or_admits_the_gap(capabilities):
    for name, _, evidence in capabilities:
        paths = _paths(evidence)
        assert paths or NO_EVIDENCE in evidence, f"'{name}' has neither evidence nor a gap note"
        for path in paths:
            assert (REPO_ROOT / path).is_file(), f"'{name}' cites missing file {path}"


def test_unverified_capabilities_say_what_is_missing(capabilities):
    unverified = [row for row in capabilities if row[1] == "Not verified"]
    assert unverified
    for name, _, evidence in unverified:
        assert NO_EVIDENCE in evidence, f"'{name}' is unverified but does not say why"


def test_every_backlog_item_has_an_observable_done_condition():
    rows = _table_rows(_section("Next backlog items"))
    assert rows
    for number, item, done_when in rows:
        assert item, f"backlog item {number} has no title"
        assert len(done_when) > 20, f"backlog item {number} has no observable done condition"


def test_auth_rbac_and_multi_tenancy_separate_local_from_future():
    section = _section("Authentication, RBAC and multi-tenancy")
    header = next(line for line in section.splitlines() if line.startswith("|"))
    assert "Local application" in header and "Future architecture" in header
    rows = {row[0]: row for row in _table_rows(section)}
    assert set(rows) == {"Authentication", "RBAC", "Multi-tenancy"}
    for topic, (_, local, future) in rows.items():
        assert local and future, f"{topic} must describe both the local app and the future design"
        assert local.startswith("None"), f"{topic}: the local application has no {topic}"
        for path in _paths(local) + _paths(future):
            assert (REPO_ROOT / path).is_file(), f"{topic} cites missing file {path}"
