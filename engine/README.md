# FDE OS — Delivery Engine

The nine agents and the Enterprise Report live here. The Next app in
[`../platform`](../platform) owns the interface and calls this over a
subprocess.

## Why it is split

The two halves want different things. The interface is React: components,
themes, a live-polling dashboard — a rewrite in any other stack, and one that
already took real work to get right. The engine is a sequential pipeline that
makes ten model calls and writes SQLite, which is territory Python is better
at: first-class SDKs for both providers, and a road to computing the ROI
scenarios in code rather than asking a model to do arithmetic in its head.

So the split follows the grain: Python owns the work, TypeScript owns the
screen.

They meet at a subprocess rather than an HTTP service. For one operator on one
machine, a service adds a port, a second process to start and a health check,
and buys nothing — a route handler blocks for the length of a pipeline run
either way, and a crashed subprocess is easier to reason about than a hung
socket.

## Setup

```bash
uv sync
```

That is the whole install. The app finds `.venv/bin/fde-engine` on its own, and
falls back to `uv run` if the venv is not there yet.

Model keys are read from `../platform/.env.local` — the same file the app's own
dialog writes, so there is one place to set a key rather than two.

## Commands

```bash
uv run fde-engine roster                      # the nine agents, in pipeline order
uv run fde-engine run <engagement-id>         # the pipeline to the end (under $1, 3–5 min)
uv run fde-engine regenerate-report <id>      # re-synthesize from artifacts already paid for
uv run fde-engine render-report <id>          # rebuild the HTML — free, no model call
uv run fde-engine repair <id> <agent-key>     # re-run one agent and everything after it
uv run fde-engine extract-brief < intake.md   # a discovery document to the six fields
```

`run` starts at the first agent with no completed artifact. On a fresh
engagement that is the whole pipeline; after a failure it is the agent that
failed, and the ones before it are reused rather than paid for again. On a
finished engagement it only re-synthesizes.

Every command that writes holds the engagement while it works — a single
conditional `UPDATE` sets its status to `running` — and a second one for the
same engagement is refused with `"code": "run_in_progress"`. A hold nobody has
refreshed in ten minutes belonged to a killed process and is taken over.

`repair` re-runs the agents downstream of the one you name, not just that one:
a later agent consumed the bad artifact as context, so repairing in isolation
leaves eight artifacts quoting text that no longer exists.

`regenerate-report` and `render-report` split what used to be one step,
because only one of them costs anything. `regenerate-report` makes a model
call — the Master Orchestrator re-reads the phase artifacts and writes a new
executive summary — so it is worth running only when an artifact actually
changed underneath it, as after a `repair`. `render-report` makes none: it
rebuilds the HTML from the executive summary and phase artifacts already on
disk, which is what `platform`'s `/api/engagements/:id/report` route calls on
every view. That split is *why* a template or markdown-sanitiser fix reaches
every report ever generated for free — the HTML was never the source of
truth, and nothing needs re-running to pick the fix up. A report from before
this split has no stored summary to render from; `render-report` says so, and
the app falls back to that report's originally-rendered HTML.

Every command prints one JSON object on stdout. Progress and tracebacks go to
stderr, so the app can stream them into its log without touching the result.

The database is the one the app uses: `FDE_DB_PATH` if set, otherwise the
app's `DATABASE_URL` (relative `file:` paths resolve against `platform/`),
otherwise `platform/local.db`. `--db` overrides all three for one command —
useful for trying something against a copy without touching your own:

```bash
cp ../platform/local.db /tmp/copy.db
uv run fde-engine --db /tmp/copy.db regenerate-report <id>
```

## Layout

| Path | What it is |
|---|---|
| `fde_engine/prompts/*.md` | What each agent is told. Text, not code — editable and diffable without escaping. |
| `fde_engine/prompts/roster.json` | Names, phases and the verbs the UI cycles while a phase runs. |
| `fde_engine/roster.py` | Composes each agent's body with the shared house style and closing section. |
| `fde_engine/llm_client.py` | Gemini 3.7 Flash, falling back to DeepSeek V4.1 Flash (OpenRouter), then Claude Haiku 5.5. |
| `fde_engine/pipeline.py` | The nine agents in order, then the master synthesis. |
| `fde_engine/staffing.py` | Hours by role and week over every scheduled engagement. No model call. |
| `fde_engine/checks.py` | Looks for known defects in a finished report. No model call. |
| `fde_engine/evals.py` | Runs the fixed cases in `evals/cases/` on one model. Billed. |
| `fde_engine/calc.py` | The effort and ROI arithmetic, from inputs the agents supply. |
| `fde_engine/markdown.py` | The sanitisers: LaTeX, crammed tables, Mermaid line breaks. |
| `fde_engine/render.py` | The consolidated report. |
| `fde_engine/assets/` | The report stylesheet and its Mermaid bootstrap, as CSS and JS. |
| `fde_engine/db.py` | The same SQLite file the app reads. |

## Who does the arithmetic

The engine. Capacity Planning and Assessment supply inputs in a fenced JSON
block — three-point hours, automation shares, handling times — and `calc.py`
turns it into tables before the artifact is stored. A figure counts as the
client's only if the agent's quote is really in the intake, and without a labour
rate from the client or the operator the report quotes no saving. Why:
[ADR-0005](../docs/system-architecture/adrs/implemented/architecture/ADR-0005-engine-calculates-report-figures.md).

## Tests

```bash
uv run pytest
```

The sanitiser cases came across from the TypeScript suite by evaluating its
arrays rather than retyping them, which is how the port was held to literally
the same expectations while both existed. That suite is gone now and these are
the only ones, so a rule added to `markdown.py` without a case here is a rule
nothing is holding.

`test_pipeline.py` replaces the model with a fake and checks the bookkeeping
around it: which agents run on a resume, what context they receive, that each
report is a new version, and that a second caller is refused while a run holds
the engagement. None of that depends on what a model says, so none of it
needs a paid call. `npm test` in `platform/` runs the same suite.

## What stayed in TypeScript

The interface, and two things that belong to it. `format-elapsed.ts` formats
durations for the dashboard, and `token-cost.ts` prices a run for the strip
above the phase list — both are things the screen shows, not work the engine
does. `db/queries.ts` reads the tables for those screens; the schema is still
Drizzle's, migrated from the app.

`roster.ts` imports `fde_engine/prompts/roster.json` directly rather than
keeping a copy. What agents are *told* never crosses over — 52k characters of
prompt have no business in a browser bundle — but the names, phases and verbs
the dashboard draws come from the engine's own file, so renaming an agent
cannot leave the two disagreeing.
