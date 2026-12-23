# ADR-0005 — The engine calculates the report's figures

**Status:** Implemented

## Context

Agents wrote the effort estimate and the ROI themselves: inputs, arithmetic and
tables. The report's most checked numbers were therefore its least reliable.

## Decision

An agent supplies inputs in a fenced `json fde-estimate` or `json fde-roi`
block. `engine/fde_engine/calc.py` validates them, calculates, and replaces the
block with the finished tables before the artifact is stored. Agents cite
results by name (`{{roi.headline}}`), so prose and table cannot disagree.

A figure is attributed to the client only when the agent quotes them and the
engine finds that quote, with that number, in the intake. Otherwise it is
printed as an assumption. A labour rate is used only if the operator set it or
the client stated it; without one the report quotes no saving and shows value
at several illustrative rates.

## Alternatives Considered

- **Provider tool calling.** Three providers with three dialects, and a model
  can still ignore the tool's answer in its prose. A text block works the same
  on all three.
- **Checking the model's arithmetic afterwards.** Finds the error once it is
  written, and does nothing about invented inputs.
- **pandas.** Three scenarios need no dataframe; it would be the engine's
  largest dependency.

## Evidence

Nine stored engagements, recalculated on 2026-12-23. Twelve tasks had a wrong
PERT value and one phase total was 13 h above the sum of its rows. The same
client, who never gave a labour rate, was assessed at $30 to $35 an hour, and
net annual benefit ranged from $659,520 to $1,028,160 between runs.

## Consequences

- Inputs and results are kept in `calculations`, so estimates can be summed
  across engagements.
- A block that cannot be calculated gets one correction call. If that fails the
  phase fails, and the run resumes there.
- Changing an assumption after a run means re-running from Capacity Planning,
  because eight later artifacts quote the figures.

## Risks

Automation shares and handling times are still the model's judgement. They are
labelled as such, and the sensitivity table shows which one carries the case.
