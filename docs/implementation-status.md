# Implementation Status

This document maps what FDE OS does **today** against what is only **vision**, and flags the claims nobody has checked yet. It turns the roadmap in [`system-architecture/15-roadmap.md`](system-architecture/15-roadmap.md) into a verifiable backlog.

It is a status map. It does not implement anything, and it does not change the application.

## How to read the status

| Status | Meaning |
| --- | --- |
| **Implemented locally** | Code or documents exist in this repository and run on the operator's machine (solo FDE, localhost). The Evidence column names the files. |
| **Future vision** | Described in the architecture documents or the roadmap only. A search of `platform/` and `engine/` found no implementation. |
| **Not verified** | The repository claims it, or implies it, but nothing in the repository proves it. The Evidence column says what is missing. |

Paths in the Evidence column are relative to the repository root. A row that says `No evidence in repository` has no file to point at.

## Capability map

| Capability | Status | Evidence |
| --- | --- | --- |
| Nine-agent sequential pipeline with a master synthesis | Implemented locally | `engine/fde_engine/pipeline.py`, `engine/fde_engine/prompts/roster.json`, `engine/tests/test_pipeline.py` |
| Model routing: Gemini first, Claude Haiku fallback | Implemented locally | `engine/fde_engine/llm_client.py` |
| Local SQLite state for engagements, phase runs and reports | Implemented locally | `platform/src/lib/db/schema.ts`, `engine/fde_engine/db.py`, `engine/tests/test_db.py` |
| Resume after failure and one run per engagement at a time | Implemented locally | `engine/fde_engine/db.py`, `engine/tests/test_pipeline.py` |
| Brief extraction from pasted text or uploaded `.txt`, `.md`, `.pdf`, `.docx` | Implemented locally | `platform/src/app/api/extract-brief/route.ts`, `platform/src/app/api/parse-document/route.ts` |
| Enterprise Report rendered on every view, with PDF export through the browser print dialog | Implemented locally | `engine/fde_engine/render.py`, `platform/src/app/api/engagements/[id]/report/route.ts` |
| Markdown and LaTeX sanitising for the report | Implemented locally | `engine/fde_engine/markdown.py`, `engine/tests/test_markdown.py` |
| Token and cost display per engagement (display only, no budget enforcement) | Implemented locally | `platform/src/lib/token-cost.ts` |
| Model key set-up from the dashboard, writes accepted from loopback only | Implemented locally | `platform/src/app/api/credentials/route.ts`, `platform/src/lib/credentials.ts` |
| Methodology, templates, checklists, Claude Code agents, skills and harness | Implemented locally | `PLAYBOOK.md`, `.claude/agents/fde-master.md`, `.claude/skills/fit-score/SKILL.md`, `specs/agent-roster.md`, `harness/README.md` |
| Authentication, RBAC and multi-tenancy in the application | Future vision | `docs/system-architecture/15-roadmap.md`, `docs/system-architecture/18-multi-tenant-isolation.md` (see the section below) |
| Persisted Engagement Brain with the typed state machine from the architecture | Future vision | `docs/system-architecture/04-engagement-brain.md`, `docs/system-architecture/schemas/engagement-state.schema.json` (schema only, no code uses it) |
| Pattern Library with promotion and sanitisation checks | Future vision | `docs/system-architecture/05-pattern-library.md`, `docs/system-architecture/schemas/pattern-manifest.schema.json` |
| Golden-set runner and evaluation engine | Future vision | `docs/system-architecture/06-evaluation-engine.md` (the golden-set method exists as a skill, `.claude/skills/golden-set-builder/SKILL.md`, not as a runner) |
| Production control plane: policy engine, tool gateway, approval tokens, release manifests | Future vision | `docs/system-architecture/07-production-control-plane.md`, `docs/system-architecture/08-security-and-governance.md`, `docs/system-architecture/schemas/release-manifest.schema.json` |
| Observability (OpenTelemetry), budget controls and incident agent | Future vision | `docs/system-architecture/09-observability-and-finops.md`, `docs/system-architecture/10-incident-operations.md` |
| Job queue for runs longer than one API request | Future vision | `platform/README.md` (section "One honest limitation") |
| Measured run cost and duration (about 200k tokens, under $1, 3-5 minutes, six engagements) | Not verified | `README.md` states the figures; the measurements behind them are not in the repository. No evidence in repository |
| Claims shown in the demo video | Not verified | `README.md` links the video. No evidence in repository: the video is external and not versioned here |
| Continuous integration and secret scanning | Not verified | The roadmap lists both as unchecked (`docs/system-architecture/15-roadmap.md`) and there is no workflow folder. No evidence in repository |
| Claude Code agents running end to end on a real engagement | Not verified | Agent and harness files exist (`.claude/agents/fde-master.md`, `harness/README.md`), but engagement folders are gitignored, so no run is on record. No evidence in repository |

## Authentication, RBAC and multi-tenancy

These three are easy to read as present because the architecture documents describe them in detail. They are not in the application.

| Topic | Local application (what runs today) | Future architecture (vision only) |
| --- | --- | --- |
| Authentication | None. One operator on localhost. The only guard is that `POST /api/credentials` accepts loopback requests only (`platform/src/app/api/credentials/route.ts`). | Identity for several FDEs, listed under Phase 5 in `docs/system-architecture/15-roadmap.md`. |
| RBAC | None. Every request has the same access. No role is defined in `platform/src/lib/db/schema.ts`. | Roles and team workspaces, Phase 5 in `docs/system-architecture/15-roadmap.md`. |
| Multi-tenancy | None. One shared SQLite file (`platform/local.db`, named by `DATABASE_URL`) holds every engagement. Isolation comes from one machine, one operator. | A namespace per engagement with separate storage, retrieval scope, credentials and telemetry, as specified in `docs/system-architecture/18-multi-tenant-isolation.md`. |

Related statements: `README.md` ("Maturity and boundaries") and `platform/README.md` ("One honest limitation" and "Running it") say the same thing.

## Next backlog items

Each item is done only when its observable condition holds.

| # | Item | Done when |
| --- | --- | --- |
| 1 | Keep this map true | A test in `engine/tests/test_implementation_status.py` fails if a row loses its status, if an evidence path stops existing, or if a backlog item has no done condition. `npm run test` in `platform/` passes. |
| 2 | Resolve the "Not verified" measurement claim | Either the per-engagement token and time figures are committed under `docs/`, and `README.md` links them, or `README.md` marks the figures as an estimate. The row moves out of "Not verified". |
| 3 | Add continuous integration | A workflow file in the repository runs `cd platform && npm run test` on every pull request, and a pull request with a failing test shows a failing check. |
| 4 | Decide on authentication for the first shared deployment | An ADR in `docs/system-architecture/adrs/proposed/` states the identity approach, and links to the roadmap Phase 5 entry. No application code changes with it. |
| 5 | Specify RBAC roles | A document lists each role and the routes it may call in `platform/src/app/api/`, and a reviewer can check every route against it. |
| 6 | Prototype the golden-set runner | A command in `engine/` runs a golden set file against a stored engagement and prints recall as a number, and a test in `engine/tests/` covers it. |
| 7 | Record a real engagement run | One run of the Claude Code agents is described in a committed, anonymised document. The "Claude Code agents running end to end" row then points at it. |

## How to update this document

1. Change a status only with a file that supports it. If no file can, write `No evidence in repository` in the Evidence column.
2. When a Future vision row gets code, move it to Implemented locally and add the code and test paths.
3. Run `cd platform && npm run test`. The status test checks the table structure and that every evidence path exists.
