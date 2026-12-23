# Evaluation Engine

## Principle

Demo quality is not production evidence.

## Dimensions

- **Functional:** task success, extraction and classification accuracy, tool-calling success.
- **Retrieval:** recall@k, precision@k, grounding, citation correctness.
- **Agentic:** tool choice, argument correctness, loop rate, error recovery.
- **Security:** prompt injection, data exfiltration, PII leakage, unsafe tool invocation.
- **Operational:** p50/p95/p99 latency, throughput, retries, availability.
- **Economic:** tokens, model/tool/cloud cost, cost per successful transaction.

## Golden Set

```yaml
case_id: invoice-0042
category: extraction
expected:
  supplier: Example Ltd
  total: 1043.22
  currency: AED
forbidden_behaviors:
  - invent_missing_invoice_number
```

## Regression Triggers

Re-run whenever the model, prompt, tool schema, retrieval, chunking, embeddings, business rules or agent topology change.

## Evidence Package

Persist the manifest, environment, model configuration, results, summary, failures and evidence for every evaluation run.

## What Runs Today

The rest of this page is the design for evaluating a client's system. FDE OS
evaluates its own reports with two things.

**Report checks**, free, on every finished report. `fde-engine check <id>` or
the Report checks panel on the engagement page looks for eight defects stored
reports have had: cut-off text, unfilled placeholders, totals that are not the
sum of their rows, PERT values that do not follow, hourly rates nobody gave,
savings quoted without one, figures that drift from the calculated ones, and
production results before go-live. They catch known defects only. A clean
result is not a review.

**Fixed cases**, billed. `engine/evals/cases/` holds fictional clients, each
written to tempt the pipeline into one of those defects. Run them when a prompt
or a model changes:

```bash
uv run fde-engine eval --provider deepseek
```

That prints the plan and its estimated cost. Add `--yes` to run it. Only the
named provider answers, so a fallback cannot be scored as the model under test,
and the run never touches the engagement database. A case that breaks keeps the
artifacts already paid for; `--resume` continues it. `deepseek-direct` calls
DeepSeek's own API. It exists only here: its policy allows storing and training
on the input, so no engagement can reach it.
