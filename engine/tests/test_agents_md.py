"""The AGENTS.md at the repository root.

It is the first file a person or an agent reads, so these checks hold it to the
facts: the commands that exist, the rule about where model keys live, and the
split between the Python engine and the TypeScript platform. It points at the
READMEs rather than repeating them, which is why the checks look for pointers
and phrases, not for a copy of their content.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "AGENTS.md"

REQUIRED_COMMANDS = ["uv run pytest", "npm test"]
REQUIRED_REPORT_RULE = ["HTML", "não é fonte de verdade", "markdown", "fase"]
REQUIRED_KEY_RULE = ["platform/.env.local", "único lugar de chave de modelo", "banco", "repositório"]


def _missing(text: str, required: list[str]) -> list[str]:
    return [item for item in required if item not in text]


def _section(text: str, heading: str) -> list[str]:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == heading)
    body = []
    for line in lines[start + 1 :]:
        if line.startswith("#"):
            break
        body.append(line)
    return [line for line in body if line.strip()]


def test_agents_md_exists_with_reasonable_length():
    assert AGENTS.is_file(), "AGENTS.md ausente na raiz"
    lines = AGENTS.read_text(encoding="utf-8").splitlines()
    assert 20 <= len(lines) <= 120, f"AGENTS.md tem {len(lines)} linhas"


def test_commands_are_documented():
    text = AGENTS.read_text(encoding="utf-8")
    assert _missing(text, REQUIRED_COMMANDS) == []


@pytest.mark.parametrize("command", REQUIRED_COMMANDS)
def test_command_check_fails_when_a_command_is_missing(command):
    text = "AGENTS.md\n" + " ".join(c for c in REQUIRED_COMMANDS if c != command)
    assert _missing(text, REQUIRED_COMMANDS) == [command]


def test_report_html_is_not_source_of_truth():
    text = AGENTS.read_text(encoding="utf-8")
    assert _missing(text, REQUIRED_REPORT_RULE) == []


def test_model_key_rule_names_env_file_and_forbidden_places():
    text = AGENTS.read_text(encoding="utf-8")
    assert _missing(text, REQUIRED_KEY_RULE) == []


@pytest.mark.parametrize("phrase", REQUIRED_KEY_RULE)
def test_model_key_check_fails_when_phrase_missing(phrase):
    text = " ".join(p for p in REQUIRED_KEY_RULE if p != phrase)
    assert _missing(text, REQUIRED_KEY_RULE) == [phrase]


def test_engine_and_platform_are_described_in_five_lines_or_less():
    text = AGENTS.read_text(encoding="utf-8")
    body = _section(text, "## Engine e platform")
    assert 0 < len(body) <= 5, f"seção tem {len(body)} linhas"
    joined = "\n".join(body)
    assert "engine/" in joined and "Python" in joined
    assert "platform/" in joined and "TypeScript" in joined
