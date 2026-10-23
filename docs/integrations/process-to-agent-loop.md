# Integration — The Process-to-Agent Loop

> **Spec, not implementation.** Describes how FDE OS, MANIFEST, Kanon and
> Agent FinOps close one loop: discover a process, codify it as skills, run an
> agent on it under human approval, and prove the result step by step. Status
> of every piece is stated; nothing here is a measured result yet.

## The thesis in one paragraph

An FDE sits with the owner of one vertical (start: commercial, lead → closed
deal → handoff), maps every touchpoint end to end, decides which steps an agent
can run and which a person must still approve, codifies the process as skills
any model can read, and puts an agent on top. The sales argument is a single
before/after table: *N steps, all human* becomes *M steps, X by the agent, Y
approved or done by a person*, with cycle time and cost on both sides. The
rule that keeps it honest: **an agent only replicates a process that already
works.** A broken process is diagnosed, not automated.

## What already exists

| Loop stage | Component | State today |
|---|---|---|
| 1. Discover | MANIFEST — behavioural capture → `Process` / `ProcessStep`, variants, durations | Working, Postgres-validated |
| 1. Frame | FDE OS Phase 1 — qualifier, assessor, ROI (`templates/roi-calculation.md`), discovery source mapping (`continuous-process-discovery.md`) | Working (platform + agents) |
| 2. Codify | Kanon — canonical, versioned markdown with provenance, served via MCP/git | Spike only; version evidence is the open risk |
| 3. Execute | MANIFEST — `Playbook`, `ApprovalRule` (alçada), durable `ExecutionJob` queue, audit trail | Working |
| 4. Measure cost | Agent FinOps — token cost per agent/run in SQLite | Working, not connected |
| 4. Measure value | FDE OS `11-value-realization.md` equations | Documented, not instrumented |

## The gaps this spec closes

1. **Step ownership.** Nothing records, per step, who executes it after the
   redesign. Add `ProcessStep.owner ∈ {agent, human_approval, human}` plus a
   short `ownerRationale`. This is the column the before/after table is made of.
2. **Readiness gate.** No component refuses to automate a bad process. Add a
   `ProcessReadiness` check computed from data MANIFEST already has:
   - dominant-path share (variants off the main path)
   - rework / loop-back rate
   - duration variance across instances
   - steps with no identifiable system or owner

   Verdict `READY | FIX_FIRST | NOT_OBSERVED`. `FIX_FIRST` lists the steps to
   fix before any skill is generated. Thresholds are set before the first pilot
   and recorded, never tuned after.
3. **Skill export.** A `READY` process exports one markdown skill per
   agent-owned step group (inputs, systems, decision rules, escalation to the
   approval step), with provenance back to the discovered instances. Target
   store: Kanon when it serves; plain git folder until then.
4. **Process Ledger.** One report per process, both sides from data:

   | | Before | After |
   |---|---|---|
   | Steps | count of `ProcessStep` | count after redesign |
   | Done by agent | 0 | `owner = agent` |
   | Human approvals | — | `owner = human_approval` |
   | Human steps | all | `owner = human` |
   | Cycle time | MANIFEST observed | MANIFEST observed after go-live |
   | Run cost | loaded hourly cost × time | Agent FinOps tokens + human time |

   Every cell carries a confidence label from `11-value-realization.md`
   (Observed / Calculated / Estimated / Assumption). "After" stays *Estimated*
   until the redesigned process has run in production — consistent with the
   rule that no agent reports a measurement of a system not yet built.

## Pilot: commercial vertical

Use `digital-twins-sales` / Commercial Twin (HubSpot) as the source system.
Done means: one sales process discovered, gated, codified, running with a
human approving the proposal step, and a Process Ledger whose "after" column
is Observed for at least 2 weeks of runs.

## Out of scope

- Multi-tenant packaging and pricing pages (see `docs/pricing-model.md`).
- White-label token resale — commercial decision, not an engineering one.
- Any claim of market numbers from outside sources until verified.

## Stories (order of dependency)

1. **MANIFEST** — `ProcessStep.owner` + rationale, editable in the process view. *Done.*
2. *Done:* **MANIFEST** — `ProcessReadiness` computation and gate, with a test on a
   deliberately broken process that must return `FIX_FIRST`.
3. **FDE OS** — assessor consumes readiness + ownership instead of estimating. *Done: MANIFEST `GET /api/processes/[id]/evidence` → intake; rule in `engine/fde_engine/prompts/assessor.md`.*
4. **MANIFEST → Kanon/git** — skill export with provenance. *Done: `GET /api/processes/[id]/skills`, `npm run -s skills:export` (git folder; Kanon when it serves). Decision rules are left for the owner to write, never inferred.*
5. **Agent FinOps → MANIFEST** — cost per `PlaybookExecution`. *Done: MANIFEST `ModelUsage` priced with Agent FinOps' table; JSONL export ingested by `agent-finops/store/ingest_external.py`. Finding: Playwright playbook steps use no tokens, so model cost concentrates in steps that need judgment.*
6. **FDE OS** — Process Ledger section in the Enterprise Report. *Done: `engine/fde_engine/process_ledger.py` renders the evidence's `json manifest-ledger` block verbatim, no model call.*
7. **Pilot** — commercial vertical end to end. *Dry run done (synthetic, `npm run -s pilot:dry-run` in MANIFEST; runbook `docs/execution/pilot-commercial.md`). Agent runs report back through MANIFEST `POST /api/agent-runs`; the ledger's "after" becomes Observed at 10 runs over 14 days. Real pilot open: needs a client. Dry-run finding: human hours fall ~4×, cycle time barely moves while the approval waits in a queue — the approval SLA is part of the redesign.*

Stories 1–2 and 5 are independent and can run in parallel.

## After the first loop: measure what happens, ask why (2026-10-22)

Prompted by a competitor read (an "AI interview + company brain" offering):
capture measures *what* people do; it cannot see *why*. The skills exported
in story 4 left "Decision rules" blank for that reason.

8. **MANIFEST** — process-owner interview. *Done:* a model interview grounded
   in the measured process (steps, timings, variants, rework, readiness)
   asks for the criterion behind each agent-owned step and proposes decision
   rules, each with the quote that supports it. Proposals are assertions;
   only rules a person approves (optionally rewritten) enter exported skills.
   Rules key on the step signature, so they survive rediscovery like owners.
9. **MANIFEST** — process coverage. *Done:* share of steps with a decided owner
   and of agent steps with an approved rule, in the Overview ledger and per
   process, with a flag on uncovered agent steps. It answers the question a
   sponsor actually asks before go-live: how much of this process can an agent
   run without a human reviewing every output.

Positioning that follows: *others ask, MANIFEST measures — and then asks why.*

