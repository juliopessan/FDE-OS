import assert from "node:assert/strict";
import { test } from "node:test";
import { budgetError } from "./budget";

// Haiku 5.5 under the long-prompt threshold: $0.10 in, $0.50 out per million.
const call = { model: "claude-haiku-5-5", promptTokens: 0, completionTokens: 2_000_000 };

test("no limit set: nothing is refused", () => {
  assert.equal(budgetError(undefined, [call]), null);
  assert.equal(budgetError("  ", [call]), null);
});

test("under the limit runs, at or over it does not", () => {
  assert.equal(budgetError("1.01", [call]), null);
  assert.match(budgetError("1", [call])!, /\$1\.00.*limit is \$1\.00/);
  assert.match(budgetError("0.5", [call])!, /limit is \$0\.50/);
});

test("a new engagement runs unless the limit is zero", () => {
  assert.equal(budgetError("5", []), null);
  assert.ok(budgetError("0", []));
});

test("a mistyped limit refuses instead of allowing everything", () => {
  for (const bad of ["ten", "-1", "$5", "5,00"]) {
    assert.match(budgetError(bad, [])!, /not an amount/, bad);
  }
});
