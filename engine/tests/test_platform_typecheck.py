"""The platform's type check is a real gate, not a decoration.

`npm run typecheck` must exist, pass on the clean tree, and fail — naming the
file and line — when a genuine type error is introduced. The last part is the
one that matters: a script that always exits 0 would pass the first two checks
and prove nothing.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PLATFORM = Path(__file__).resolve().parents[2] / "platform"
PROBE_FILE = PLATFORM / "src" / "lib" / "token-cost.ts"
PROBE_LINE = 'const __typecheckProbe: number = "not a number";\n'

pytestmark = pytest.mark.skipif(
    shutil.which("npm") is None or not (PLATFORM / "node_modules").is_dir(),
    reason="platform dependencies are not installed",
)


def run_typecheck() -> subprocess.CompletedProcess:
    return subprocess.run(
        ["npm", "run", "typecheck"],
        cwd=PLATFORM,
        capture_output=True,
        text=True,
        timeout=600,
    )


def test_package_json_declares_typecheck_script():
    scripts = json.loads((PLATFORM / "package.json").read_text())["scripts"]
    assert scripts.get("typecheck") == "tsc --noEmit"


def test_typecheck_passes_on_clean_tree():
    result = run_typecheck()
    assert result.returncode == 0, result.stdout + result.stderr


def test_typecheck_fails_on_introduced_type_error_and_names_file_and_line():
    original = PROBE_FILE.read_text()
    probe_line_number = original.count("\n") + 1
    try:
        PROBE_FILE.write_text(original + PROBE_LINE)
        result = run_typecheck()
    finally:
        PROBE_FILE.write_text(original)

    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert f"src/lib/token-cost.ts({probe_line_number},"  in output, output
