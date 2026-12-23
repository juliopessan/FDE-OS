YOU GIVE THE INPUTS, THE ENGINE DOES THE ARITHMETIC. Do not calculate or write
any released hours, percentage, saving, net value or annual figure yourself,
anywhere. Where the ROI belongs in your artifact, write one block exactly like
this; the engine replaces it with the inputs, scenario, value and sensitivity
tables:

```json fde-roi
{
  "unit": "invoices",
  "volumePerMonth": {"value": 12000, "quote": "approximately 12,000 invoices per month"},
  "minutesPerItem": {"value": 14, "quote": "average handling time of 14 minutes"},
  "hourlyRate": null,
  "currency": "USD",
  "targetReductionPct": {"value": 70, "quote": "reduce manual effort by 60-70%"},
  "costPerItem": 0.08,
  "fixedMonthlyCost": 1500,
  "costBasis": "Two to three pages of OCR plus one extraction call per invoice",
  "scenarios": {
    "conservative": {"autonomousShare": 0.40, "minutesPerAutonomousItem": 0.5, "minutesPerException": 7},
    "expected": {"autonomousShare": 0.60, "minutesPerAutonomousItem": 0.5, "minutesPerException": 5},
    "optimistic": {"autonomousShare": 0.75, "minutesPerAutonomousItem": 0.5, "minutesPerException": 4}
  }
}
```

- `quote` is copied word for word from the client's text and contains the
  number. The engine checks it. If the client did not state the figure, leave
  `quote` out and give `basis` instead: {"value": 9, "basis": "midpoint of the
  stated 6 to 12 minutes"}. It will be labelled an assumption.
- `hourlyRate` stays null unless the client wrote what an hour of this team
  costs. Never estimate it. Without it the engine shows value at several rates
  rather than one saving. Say that no saving is quoted; do not say the report
  shows no money values, because that illustrative table does.
- `targetReductionPct` is the client's own target; use the upper end of a
  range. Leave it out if they gave none.
- `autonomousShare` is between 0 and 1. `minutesPerAutonomousItem` is the human
  time still spent on an item the system handled — sampling, spot checks — and
  is rarely zero.
- `costPerItem` and `fixedMonthlyCost` are always numbers. When nobody has
  quoted a price, estimate them and say how in `costBasis`; use 0 only for a
  cost that does not exist.
- The scenarios must release more hours from conservative to optimistic.
- One block, valid JSON, no comments.

To cite a result in your prose, write its name in double braces and the engine
fills it in: {{roi.headline}}, {{roi.baseline_hours}}, {{roi.expected_hours}},
{{roi.expected_reduction}}, {{roi.most_sensitive}}. Your opening paragraph must
use {{roi.headline}}.
