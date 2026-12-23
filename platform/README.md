# FDE OS — Platform

![FDE OS landing page](docs/screenshot-landing-page.png)

**▶ [Watch the 1:50 demo film](public/demo/fde-os-demo.mp4)** — the landing page opens it, centred, on a first visit: muted until the visitor asks for sound, since browsers refuse to autoplay audio, and never again once it has been watched or closed (`src/components/DemoTeaser.tsx`).

A solo Forward Deployed Engineer sells and delivers applied Gen AI engagements
alone: qualifying the opportunity, sizing the effort, running discovery,
designing the architecture, writing the guardrails, running QA, and reporting
value back to the sponsor. Every one of those steps produces a document a
client will actually read. Doing that by hand, engagement after engagement,
means the quality of the deliverable tracks how much attention that
particular week allowed — and none of the reasoning behind a fit score, an
architecture decision, or a guardrails verdict survives past the chat session
it was typed in.

This platform turns that sequence into a pipeline instead of a habit. You
give it one engagement brief — or the client's raw discovery document, and it
extracts the brief for you. Nine specialist agents run against it in order,
each reading every report the agents before it produced, and hand back one
consolidated Enterprise Report — the kind of document a business sponsor and
a technical reviewer can both sit down with. The last agent in the pipeline,
Compound Intelligence, exists so the engagement doesn't end at "automation
shipped": it extracts the client's own proprietary know-how surfaced during
delivery, states how governance and cost visibility apply across the stack,
and names what should be promoted into the shared pattern library versus what
must stay inside this client's boundary — the mechanism by which delivery
compounds instead of resetting to zero on the next engagement.

**What it accelerates, and what it does not do.** The pipeline covers the front
of an engagement — assessment, discovery, blueprint. That is the part where the
shape of the document is the same for every client and only the content
changes, which is exactly what an agent is good at. It supports whoever is
running the engagement, a solo FDE or a client-side FDE team, and replaces
neither: every artifact is a draft a human owns and defends. Nothing here
touches the part that actually decides an engagement, which is the conversation
with the sponsor.

## What happens when you use it

1. You paste the client's discovery document, or upload it as `.txt`, `.md`,
   `.pdf`, or `.docx`, and hit "Extract brief" — the fields below it (customer,
   industry, objective, baseline, constraints) fill themselves in. You review
   and correct them before continuing; the agents treat the full document as
   the primary source of truth and the fields as a condensed excerpt of it.
2. You hit "Run agent pipeline." The Qualification and Capacity Planning
   agents score the opportunity and size the effort first — before anything
   else runs, so a bad fit or an unrealistic timeline gets flagged early
   instead of buried in page twelve.
3. Assessment, Context Engineering, Architecture, Guardrails, and QA run in
   sequence. Each one reads the brief plus every prior agent's output, so the
   Architecture agent already knows what the Assessment agent found, and the
   Guardrails agent is reviewing an actual proposed system, not a hypothetical
   one. The dashboard shows each agent's status with a verb suited to what
   it's actually doing — Qualifying, Estimating, Assessing, Ingesting,
   Architecting, Hardening, Validating, Operating, Compounding — not a generic
   "running" spinner.
4. Scale & Value and Compound Intelligence close the pipeline: the first
   projects realized ROI and an operations runbook, the second extracts the
   client's own proprietary know-how surfaced along the way and states what
   should feed back into a shared, reusable pattern library.
5. A Master Orchestrator step reads all nine reports and writes an executive
   summary that cites specific figures from them — the fit score, the
   estimated effort, the ROI projection, the architecture decision, the
   guardrails verdict — instead of restating generic claims.
6. The executive summary and all nine phase reports are assembled into one
   Enterprise Report, styled and print-ready, with every Mermaid diagram
   rendered independently so one malformed diagram degrades to its raw
   source instead of blanking the page. Served at
   `/api/engagements/:id/report` — rendered fresh on every visit rather than
   served from a stored file, so a later fix to the template reaches a report
   generated last week the same as one generated a minute ago.
7. "Export PDF" in the report's header hands the sponsor a PDF. It goes
   through the browser's own print pipeline rather than a headless renderer
   on the server — no extra dependency to install. The print stylesheet
   forces `print-color-adjust: exact`, without which browsers drop
   backgrounds and the dark executive-summary card prints cream-on-white,
   losing the one page a sponsor is guaranteed to read.

If a run stops partway — a provider timeout at the sixth agent, say — the
button on the engagement page becomes "Resume from <that agent>", and pressing
it picks up there. The five artifacts already produced are reused as context,
not paid for again.

## How it's built

```
Browser (dashboard, new-engagement form)
        │  polls the engagement while it is running
        ▼
Next.js API routes  ──────────────▶  SQLite (platform/local.db)
        │  spawn a subprocess                ▲  engagements, phase_runs, reports
        ▼                                    │
Delivery engine (../engine, Python)  ────────┘
        │  fde_engine/pipeline.py — nine agents in order, each call's
        │  context = brief + every prior agent's output
        │  fde_engine/llm_client.py — Gemini, then DeepSeek (OpenRouter), then Haiku
        ▼
Report renderer (fde_engine/render.py)
        │  synthesis markdown + phase artifacts → styled HTML,
        │  rebuilt on every /report request, no model call
        ▼
Consolidated Enterprise Report
```

Two halves, split along what each is good at. This Next.js app (App Router,
TypeScript) is the interface: the forms, the dashboard, the report route. The
nine agents, the model routing and the report renderer are a Python package in
[`../engine`](../engine), which the routes call as a subprocess — one JSON
object back on stdout, progress on stderr, which shows up in the `npm run dev`
log as it happens. Why a subprocess and not a service is in
[`../engine/README.md`](../engine/README.md).

State lives in a local SQLite file. The app reads it through Drizzle ORM and
the `@libsql/client` driver, and owns the schema; the engine reads and writes
the same tables with the standard library and nothing else, so there is one
schema definition, not two. Both open whatever `DATABASE_URL` names, so
pointing the app at another file takes the engine with it. That is the whole
design, not a development shortcut: FDE OS runs on localhost, and what it
stores is client discovery material — briefs, assessments, architecture,
numbers that went into a business case. Keeping that in a file on the
operator's machine, with no hosted database and no third party in the path, is
the point.

Every agent is a Markdown file in `../engine/fde_engine/prompts/`, listed in
`prompts/roster.json` alongside its phase. The dashboard imports that same
JSON for names, phases and verbs, so renaming an agent cannot leave the two
halves disagreeing; the prompt text itself never reaches the browser. The
roster mirrors the phase structure already defined in
[`../specs/agent-roster.md`](../specs/agent-roster.md) — Qualification,
Assessment, Context Engineering, Engineering, Scale. Phases carry their plain
English names, with no acronym in front of them. The report renderer converts
each agent's Markdown output to HTML and wraps it in the visual language
carried over from the `content-machine` project: Helvetica Neue for display
type, italic Instrument Serif for accents, JetBrains Mono for uppercase
micro-labels, on a cream-paper/ink palette with lime, amber, and rust accents.

Motion is used sparingly and never carries meaning on its own: the idle agent
roster pulses down its nine status dots so the pipeline reads as a sequence
rather than a list, the hero's second line cycles through the artifacts the
pipeline returns, and the empty intake box cycles hints for what belongs in a
discovery document. All three resolve to a static first state under
`prefers-reduced-motion` and never start a timer.

**One run per engagement at a time.** Every engine command that writes to an
engagement first marks it `running` with a single conditional `UPDATE`, and
refuses if another process already holds it — the route answers 409, and the
page simply keeps following the run already in progress. Without it, a second
tab, or a reload followed by another click, started a second full pipeline
beside the first and paid for every agent twice. The mark is refreshed at
every agent start; one left untouched for ten minutes belongs to a process
that was killed, and the next run takes it over instead of locking the
engagement forever.

**Model routing.** `fde_engine/llm_client.py` centralizes every LLM call behind
one `generate_text()` function and a chain of three providers, each tried only
if its key is set: Gemini 3.7 Flash first, then DeepSeek V4.1 Flash through
OpenRouter, then Claude Haiku 5.5. Nine sequential agent calls plus a synthesis
call is enough volume per engagement that a fast/cheap primary model matters;
the fallbacks mean a missing, rate-limited or out-of-credit Gemini key degrades
the pipeline instead of breaking it.

Two things keep the fallbacks honest. OpenRouter is asked to route only to
endpoints that neither collect nor retain the prompt (`data_collection: deny`,
`zdr: true`); if none qualifies, the call fails and moves on to Haiku rather
than going somewhere that keeps client material. And both fallbacks write far
longer than Gemini given the same prompt — with Gemini out of credit, Haiku 4.5
wrote 10–24k tokens per agent, a run took 21 minutes instead of 3–5, and one
artifact hit the ceiling and was cut off — so when a fallback writes a phase
artifact it gets an explicit length budget, sized to what Gemini produces
(~2,800 words on average). Every phase run records which model actually answered, for the audit
trail. Every call has a timeout — without one, a hung request has no way to
fail, and a stalled pipeline looks identical to a slow one. Gemini gets 180
seconds for the whole answer, which its SDK passes to Google as the
operation's deadline; Haiku is streamed, so its 90 seconds measure silence,
not length — a long artifact can take as long as it needs as long as bytes
keep arriving.

**Reasoning tokens are billed against the output budget.** Gemini 3.x spends
part of `max_output_tokens` thinking before it writes anything. Measured on a
real agent prompt: 1,315 reasoning tokens against 1,464 visible ones, so
roughly half the ceiling was gone before the artifact started. On the first
full engagement this clipped the Scale & Value agent at 7,996 completion
tokens against an 8,000 ceiling — its artifact ended mid-heading, was stored
as if complete, and rendered into the report with no error raised anywhere.
The agent budget is now 24k, and `generate_text()` returns a `truncated` flag
(Gemini `finish_reason: MAX_TOKENS`, Anthropic `stop_reason: max_tokens`) so
the pipeline warns instead of persisting a half-written artifact silently. A
budget too tight to fit any answer is also why an empty Gemini response is
worth naming explicitly rather than treating as a generic failure.

**The report is never stored as HTML — only as the material to build one.**
`reports.executive_summary_markdown` holds the Master Orchestrator's output;
the nine phase artifacts already live in `phase_runs`. `GET
/api/engagements/:id/report` calls `fde-engine render-report`, which
assembles fresh HTML from both on every request — templating and regex, no
model call, effectively free. The alternative was a stored document that
calcified the day it was generated: every markdown-sanitiser fix or CSS
change would apply only to reports generated afterward, and a fix that a real
engagement exposed a defect in would still leave that same engagement's
report showing the defect forever. A report from before this existed has no
markdown to render from; the route falls back to that row's
`html_content`, frozen as it was the day `regenerate-report` last wrote it —
running `regenerate-report` once upgrades it to the render-on-read form.

**The figures are calculated, not written.** Capacity Planning and Assessment
hand the engine inputs; `fde_engine/calc.py` does the PERT, buffer, calendar,
ROI and sensitivity arithmetic. The Assumptions panel on the engagement page
sets the three inputs that belong to the operator: the client's loaded cost per
hour, billable hours per week (25 by default) and the effort buffer (20%). Left
empty, the hourly cost is reported as not provided and no saving is quoted,
because an agent asked for one invents a different rate on every run. Changing
an assumption on a finished engagement offers to recalculate the report, which
re-runs eight agents and is billed.

**Staffing adds the estimates up.** `/dashboard/staffing` spreads each scheduled
engagement's buffered hours over its weeks: phases in sequence, one person per
role within a phase, the busiest role setting the length. An engagement counts
once it has a start date, so repeated runs for one client are not added twice.
A role whose capacity is not set shows its demand and is never called short.

**Consumption is priced at the rate that was in effect the day it ran.**
Every phase run already stored the token counts the provider reported;
`src/lib/token-cost.ts` turns them into the input/output/cost strip on the
engagement page. Two things that look like over-engineering and are not: the
rate table carries an expiry (Gemini 3.7 Flash is promotional until
2026-12-31, then doubles), so a run is priced by its own date rather than by
today's — otherwise every past engagement would silently re-price itself on
New Year's Day. And the totals include re-runs and repairs of truncated
phases, because those attempts were billed too. So are the
synthesis, the brief extraction, corrections and Gemini's reasoning tokens,
which runs before 2026-12-23 did not record: their cost reads low. The figure stays on the
internal dashboard and out of the Enterprise Report: the report is a client
deliverable, and an AI cost line beside an investment recommendation argues
against you.

**Mermaid diagrams are a known sharp edge.** Early testing produced diagrams
that silently failed to render — unquoted node labels containing a literal
`\n`, and Gantt task names containing a colon (Mermaid's own delimiter
character). The house style every agent is given,
`fde_engine/prompts/_report_style.md`, carries an explicit, strict Mermaid
syntax checklist (quote every label, use `<br/>` not `\n`, never a bare colon
in label or task text, keep diagrams under ~12 nodes), and the report's
bootstrap script, `fde_engine/assets/report.js`, renders each diagram
independently via `mermaid.render()` in a try/catch — a syntax error in one
diagram falls back to a labeled code block showing its source instead of
leaving the whole report blank past that point. Every diagram is also capped
to the same max-width/max-height in CSS, so a 20-node architecture diagram and
a 4-node flowchart read at a consistent size instead of whatever mermaid
happened to lay out.

**LaTeX gets the same belt-and-braces treatment.** Agents reach for it when
writing thresholds and units, and nothing here renders maths, so the markup
arrives verbatim — one engagement produced 144 spans of it, including
"Processing $\ge 65\%$" in a table meant for a business sponsor. The house
style guide discourages it and `strip_inline_latex()` in
`fde_engine/markdown.py` translates what still slips through into plain
Unicode (≥, ≤, →, ±, Σ, ≠, linearized fractions).

The delicate half is the inverse mistake: a dollar sign usually means money,
and turning "$18,500" into "18,500" would quietly corrupt the commercials in
a client deliverable. Amounts are therefore lifted out *before* any delimiter
pairing — pairing first mis-associates the signs on a line that mixes both
("costs $18,500 at $\ge 85\%$ accuracy") and strands a delimiter in the
output. `engine/tests/test_markdown.py` pins the behaviour with 28 cases
covering maths, money, both on one line, adjacent amounts, and the PERT and
reconciliation formulae the estimation and QA agents actually emit.

## One honest limitation

The pipeline still runs inside a single API request: the route holds the
connection open for the three to five minutes the engine takes. Closing the
tab does not stop the run — the engine is its own process and the database is
the source of truth, so reopening the page picks the progress back up — but a
much larger roster would want a job queue rather than a long request. There is
also no auth or multi-tenant isolation — one shared database, which matches
the "solo FDE" scope this implements first, not the multi-FDE platform
sketched in
[`../docs/system-architecture/15-roadmap.md`](../docs/system-architecture/15-roadmap.md).

## Stack

- **Next.js 15** (App Router, TypeScript) — the interface and its API routes.
- **SQLite (local file) via `@libsql/client` + Drizzle ORM** — see above.
- **Python 3.11+ delivery engine** in [`../engine`](../engine), installed with
  [uv](https://docs.astral.sh/uv/): the agents, model routing and report
  renderer.
- **Gemini 3.7 Flash primary; DeepSeek V4.1 Flash via OpenRouter, then Claude
  Haiku 5.5, as fallbacks** (`google-genai`, `httpx`, `anthropic`, all in the
  engine) — powers every agent in the roster.
- **`markdown-it-py`** with GFM tables, autolinks and task lists — the
  engine's Markdown renderer.
- **`pdf-parse` + `mammoth`** — server-side text extraction for uploaded
  `.pdf` and `.docx` discovery documents.
- **Tailwind CSS** — the `content-machine`-derived visual language described
  above.
- **Framer Motion** — the three motion treatments above, and nothing else.
  shadcn is deliberately not installed: its components ship their own tokens
  (`bg-primary`, `text-muted-foreground`, `font-display`), which would put a
  second, conflicting palette next to the one this project already has.

## Local development

```bash
cp .env.example .env.local
# fill in GEMINI_API_KEY and/or ANTHROPIC_API_KEY; leave DATABASE_URL as
# file:./local.db
npm install
(cd ../engine && uv sync)   # the delivery engine
npm run db:migrate          # creates local.db with the schema
npm run dev
```

Open http://localhost:3000, create an engagement at `/dashboard/new`, then
run its pipeline from the engagement detail page. The consolidated report is
served at `/api/engagements/:id/report`.

```bash
npm run build   # type-check and production build
npm test        # the engine's test suite (pytest, through uv)
```

Keep the checkout outside any cloud-synced folder (iCloud Drive's Desktop &
Documents, Dropbox, OneDrive). The sync daemon intercepts file access, and on
a tree with `node_modules` and `.git` in it that shows up as `next dev`
hanging with zero CPU, renames silently reverting, and stray "folder 2"
copies appearing — symptoms that look like disk corruption and are not.

### Working on an engagement that already ran

From `../engine`:

- `uv run fde-engine regenerate-report <engagementId>` re-synthesizes the
  executive summary from the already-stored phase outputs — one model call,
  not the full billed pipeline. Use it after editing a stored phase artifact,
  since the synthesis quotes them. `POST
  /api/engagements/:id/regenerate-report` does the same thing over HTTP. A
  template or CSS fix needs neither — the report route already rebuilds the
  HTML on every view.
- `uv run fde-engine repair <engagementId> <agentKey>` re-runs one agent and
  everything downstream of it, rebuilding the context chain exactly as the
  pipeline would. For when a single artifact is bad — truncated, say — and the
  agents after it consumed that bad text as context. It does not re-render the
  report, so the repair can be read before `regenerate-report` publishes it.
- `uv run fde-engine run <engagementId>` is what the Run button calls. It
  resumes at the first agent with no completed artifact, so on a finished
  engagement it only re-synthesizes.

The full command list is in [`../engine/README.md`](../engine/README.md).

## Configuring the model key

On first run the dashboard shows a setup dialog when neither provider is
configured. It verifies the key against the provider before saving anything —
both checks list models rather than generating text, so they cost no tokens and
still fail on a typo — then writes it to `.env.local` and applies it to the
running process, so no restart is needed. The engine reads the same file.

Three deliberate choices sit behind it:

- **The key goes to `.env.local`, not the database.** One credential store
  instead of two, already gitignored, already the file the docs describe — and
  a `local.db` that gets copied or backed up does not quietly carry an API key
  with it. The file is chmod-ed to `600` on write.
- **The key never comes back.** `GET /api/credentials` answers with two
  booleans; there is no endpoint that returns a stored key, and nothing is kept
  in `localStorage`, where a credential would outlive the tab and travel with a
  profile sync.
- **Writes are loopback-only.** `next dev -H 0.0.0.0` puts this app on the
  local network, and without that guard the route would let anyone on that
  network write a key into the operator's `.env.local`.

## Running it

FDE OS is meant to run on the operator's own machine:

```bash
npm run db:migrate   # once, creates local.db
npm run dev          # http://localhost:3000
```

`local.db` is gitignored, like `harness/engagements/` in the parent
repository — client material never reaches the repository, and never leaves
the machine that produced it.

Two consequences worth being explicit about, since they are trade-offs and
not oversights:

- **No hosted demo link.** Anyone evaluating this clones it and runs it. The
  [demo film](public/demo/fde-os-demo.mp4) and the longer
  [walkthrough](https://youtu.be/ZCILaPLkYBU) exist for people who want to see
  it working without that.
- **One machine, one operator.** There is no auth and no multi-tenant
  isolation because there is no shared instance to protect. Adding either
  belongs to the multi-FDE platform in
  [`../docs/system-architecture/15-roadmap.md`](../docs/system-architecture/15-roadmap.md),
  not here.

### On a server you control

When one operator wants the same instance from more than one machine, the
repository root carries a `Dockerfile` and two compose files for a server
already running Traefik with Let's Encrypt:

```bash
# on the server, in a clone of the repository
cp platform/.env.example app.env && nano app.env               # keys, not in shell history
openssl passwd -apr1                                               # hash a password
printf "FDE_DOMAIN=fde.example.com\nFDE_BASIC_AUTH='you:<hash>'\n" > .env
chmod 600 app.env .env
docker compose -f compose.yaml -f compose.traefik.yaml up -d --build
```

The image holds the app and the engine together, because the app runs the
engine as a subprocess. Engagements live on the `fde-data` volume.

This changes the promise above, and it should be a decision, not a default:

- **The data now lives on that server.** Client material sits wherever the
  volume is, readable by anyone with root on that host. On a shared server
  that is everyone who administers the other things running there.
- **The password is the only door.** There are still no accounts. The
  Traefik basic-auth middleware in `compose.traefik.yaml` is required, not
  optional: without it, anyone who finds the address can read every
  engagement and run pipelines billed to your model keys.
- **Keys come from `app.env`, not the browser.** The key dialog refuses to
  write from anywhere but localhost, on purpose, so it stays inert on a
  server.

