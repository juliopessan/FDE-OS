# Deliverable defects, and what to write instead

Every entry is a defect an FDE OS agent actually produced in an artifact that
reached a rendered Enterprise Report. Read this before diagnosing a new one.

Each entry names the prompt that owns the defect and, where one exists, the
downstream guard that compensates for artifacts already stored — so nobody
"fixes" it a second time in the renderer and concludes the prompt change did
nothing. See [the skill](../SKILL.md) for why both halves are required.

---

## Vantage — who the artifact is addressed to

### A closing section written for the next agent

**Appeared as** a "Handoff" table ending every phase: `Confidence 0.90`,
`Blockers | None`, `Recommended next step | Issue the Phase 1 SOW`.

**Why it fails** the one test. Confidence, blockers and pipeline stages are the
pipeline talking to itself, and the client is the one reading. A numeric
confidence beside a GO verdict is worse than noise: it invites the sponsor to
ask what lives in the other ten percent, on a document they are paying for.

**Write instead** a section addressed to the sponsor — decision reached, what is
still open and who resolves it, the next step and what it needs from the client.
The underlying facts are genuinely useful; only the framing and the addressee
were wrong.

**Owned by** `prompts/_closing_section.md`.

### The same section asked for twice

**Appeared as** a prose "8. Handoff" with three subsections, followed
immediately by a redundant table of the same three facts.

**Why it fails.** Two instructions asked for a closing section — the shared style
guide and a separate block — so the agent satisfied both. When two prompts
overlap, agents do not choose; they comply twice.

**Write instead** one instruction owning one section. When adding a formatting
rule, search `prompts/_report_style.md` for an existing rule on the same surface first.

**Owned by** `prompts/_report_style.md`.

---

## Markdown the renderer cannot parse

### An entire table on one line

**Appeared as** `| Workstream | Hours | Output | |---|---|---|---| | Prompt
tuning | 10.0 | … |` — header, delimiter and every row run together.

**Why it fails.** Markdown needs one row per line. `marked` renders the crammed
form as a paragraph of literal pipes, so the table has no header at all and the
client sees a wall of `|`. It reached a client deliverable this way.

**Write instead** one row per line, always — including the delimiter.

**Owned by** `prompts/_report_style.md`. **Guarded by** `normalize_inline_tables` in
`engine/fde_engine/markdown.py`, which splits the body back into rows by
counting cells against the header.

### A delimiter row with more cells than the table has columns

**Appeared as** three headers over `|---|---|---|---|`.

**Why it fails.** `marked` rejects a table whose delimiter count does not match
its header count, and renders the whole block as a paragraph. This travels with
the crammed-table defect above — the same agent produces both.

**Write instead** one `---` per column. Count them.

**Guarded by** the same normalizer, which rebuilds the delimiter from the header
rather than trusting it.

### LaTeX in business prose

**Appeared as** `$\ge 85\%$`, `$\text{pages}$`, `$\frac{O + 4M + P}{6}$`.

**Why it fails.** Nothing in the report renders maths, so the markup reaches the
reader verbatim. The inverse error is worse: a `$` usually means money, and a
sanitiser that is too eager turns `$18,500` into `18,500` and silently corrupts
the commercials.

**Write instead** plain text: `≥ 85%`, `pages`, `(O + 4M + P) / 6`. Reserve `$`
for actual amounts.

**Owned by** `prompts/_report_style.md`. **Guarded by** `strip_inline_latex`, with the
money cases pinned in `engine/tests/test_markdown.py`.

### `<br/>` inside a Mermaid node label

**Appeared as** `NODE["Lead FDE Track<br/>Cockpit UI"]`, rendering as
`Lead FDE TrackCockpit UI` with the last line spilling out of its box.

**Why it fails.** Mermaid runs at `securityLevel: "strict"`, which strips the tag
*before* laying the node out — so the words fuse and the node is sized for a line
count it no longer has.

**Write instead** a single line of label text and let Mermaid wrap it.

**Guarded by** the mermaid branch of the code renderer in
`engine/fde_engine/markdown.py`, which turns the tag into a space.

### ASCII boxes where the report expects a diagram

**Appeared as** `+------+` box drawings inside fenced code blocks, in the same
report as rendered Mermaid flowcharts.

**Why it fails.** Not a parse error — a consistency one. Two visual languages for
the same job in one document reads as two authors, which is exactly what it is.

**Write instead** Mermaid, or a table. The style guide already says to fall back
to a table when a diagram's syntax is uncertain; ASCII art is not the third
option.

**Owned by** `prompts/_report_style.md`.

---

## Content the client cannot act on

### A truncated artifact stored as complete

**Appeared as** a phase report ending mid-heading, at 7,996 completion tokens
against an 8,000 ceiling — stored, rendered, and shipped with no error raised
anywhere.

**Why it fails.** Gemini 3.x spends part of `maxOutputTokens` on reasoning before
writing anything, so roughly half the ceiling was gone before the artifact
started.

**Write instead** — this one is not the agent's to fix. The budget is 24k and
`generate_text()` returns a `truncated` flag from the provider's own stop reason,
so the pipeline warns instead of persisting half an artifact.

**Owned by** `engine/fde_engine/llm_client.py`.

### A single ROI figure presented as the answer

**Appeared as** one net monthly benefit, derived from one assumed labour rate,
with the assumption flagged but the figure stated flat.

**Why it fails.** The sponsor cannot tell how much of the number is evidence and
how much is the assumption. A figure that moves with an unvalidated input needs
its range shown, not a footnote.

**Write instead** three scenarios — conservative, expected, optimistic —
naming which input moves between them and holding the rest fixed, so the
sponsor can see what the spread is made of. Report released capacity and money
as two separate lines: hours released become a saving only if headcount changes
or the hours are redeployed to work that earns, and which of the two happens is
the client's decision, not the calculation's. Name the single assumption the
case is most sensitive to in the open, not in a footnote.

**Root cause** was drift between layers, not a missing idea. The method has
required a range since it was written — `.claude/skills/roi-calculator/SKILL.md`
says "always report a range (optimistic/conservative) — never a single number" —
and the platform prompt that implements it asked for "an estimated ROI". When a
platform prompt and its skill disagree, fix the prompt to match the method, and
check whether the method is also missing something: the capacity-versus-cash
rule was absent from both and now lives in the skill.

**Owned by** `prompts/assessor.md` and `roi-calculator/SKILL.md`.

### Two phases contradicting each other on the same constraint

**Appeared as** one artifact anchoring the architecture in Azure UAE North for
data residency while another referenced West Europe.

**Why it fails.** Each artifact is internally consistent, and no agent reads for
contradiction *across* phases. The client reads all nine and finds it.

**Write instead** — the QA agent now produces a cross-artifact consistency
table: every constraint that appears in more than one artifact, where it was
established, where it is restated, and whether the restatements agree. A
disagreement is a Fail on that row, quoting both statements.

**Why it lands there.** QA is the only agent that reads all nine artifacts, so
it is the only one that *can* see a contradiction between two of them. A
constraint established in an earlier phase — a region, a system of record, a
tolerance, a prohibition — is a fact later phases inherit, not a choice they
may re-make.

**Owned by** `prompts/qa.md`.

### Measurements reported for a system that has not been built

**Appeared as** a "realized value" table whose Current column was labeled
Observed and cited its sources — 12,240 invoices "(SAP Ingestion Log)", a 61.5%
straight-through rate "(Audit Database)", $1,015.92 "(Actual Azure
Consumption)" — closing on "the platform has achieved stable production
operations". Two sections earlier, the same report held go-live under a
security veto. The next agent then cited those figures as fact.

**Why it fails** worse than any formatting defect: an invented measurement
reads as evidence. The pipeline runs at the start of an engagement, before
anything is built, so every figure in it is an estimate, a target or an
assumption. A sponsor who takes the table at face value is deceived; a
reviewer who spots it stops trusting every other number in the report.

**Write instead** the report as a template: Baseline from the intake, Target
from the Assessment's Expected scenario labeled Estimated, and Realized left
as "Measured after go-live" with the data source that will fill it. Size the
retainer from the operational surface the earlier phases specified, to be
confirmed against realized value — not justified by value already "observed".

**Root cause** was the prompt, not the model. It asked for "baseline vs.
current", a retainer "justified by the observed value" and use cases
"uncovered during operation", at a point where there is no operation. Asked
for a current value that does not exist, the model supplied one. No prompt
said the engagement had not been built yet, so none could stop it; that now
lives in the shared style guide, because the agent after this one inherited
the invented numbers. The QA agent cannot catch this one: it runs before both
agents that produce it.

**Owned by** `prompts/scale_ops.md` and `prompts/_report_style.md`.

### An opening summary that disagrees with its own table

**Appeared as** an Assessment whose first paragraph promised 1,770 released
hours a month (a 63.2% reduction) above a scenario table whose Expected case
released 2,555 hours (91.3%). The executive summary quoted the table.

**Why it fails.** The summary is the only paragraph most readers take in, and
the table is the only thing a skeptical one checks. When they disagree, the
reader cannot tell which figure the recommendation rests on. The model writes
the summary first, before it has done the arithmetic the body then does.

**Write instead** the summary after the body, carrying the body's figures
unchanged; for the Assessment, the Expected scenario from its own table.

**Why QA missed it.** Its prompt asserted that every artifact is internally
consistent and that contradictions live between them, so it was told not to
look inside one. It now compares each artifact's headline with its own body.

**Owned by** `prompts/_report_style.md`, `prompts/assessor.md` and
`prompts/qa.md`.

### Emoji as status markers

**Appeared as** `✅ GO`, `⚠️ CONDITIONAL`, `🛑 FAIL` in verdict columns, and a
raised hand `✋` in front of each decision asked of the sponsor.

**Why it fails.** An enterprise deliverable that reads like a chat transcript
loses the room before the content is judged. The status was always also
written in words, so the pictograph added nothing a sponsor needs.

**Write instead** the status as a bold word: **GO**, **CONDITIONAL**,
**BLOCKED**.

**Owned by** `prompts/_report_style.md`. **Guarded by** `strip_emoji` in
`engine/fde_engine/markdown.py`, which removes pictographs and keeps the
typographic marks a report legitimately uses (✓ ✗ → ≥ ± and amounts).

---

## Print layout

### Tables pushed whole to the next page, and words split down the first column

**Appeared as** a printed report where nearly every table started at the top
of a fresh page with half a page of white above it, a heading such as
"Solo Feasibility:" stranded at the foot of the page before, and row labels
split mid-word — "Recommendatio / n", "classificatio / n" — 237 times in one
report.

**Why it fails.** Two stylesheet rules, each reasonable alone. Tables were
`break-inside: avoid`, so any table that did not fit the rest of a page moved
whole; and cells were `overflow-wrap: anywhere`, which lowers every cell's
minimum width to one character, so auto layout squeezed the label column and
gave its width to short numeric columns.

**Fix**, not the agent's: tables break between rows (rows never split, the
header repeats); headings, h4 and bold one-line labels keep with what follows;
cells use `overflow-wrap: break-word`, and long identifiers in tables get
break points after `_ / .` so the two tables in 105 that carried one still fit
the printed page. Measured on the same report at A4 width: 0 tables past the
margin, 0 words split.

**Owned by** `engine/fde_engine/assets/report.css` and `_break_long_tokens`
in `engine/fde_engine/markdown.py`.
