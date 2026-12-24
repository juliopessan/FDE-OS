"""Markdown the agents write, turned into HTML the client can read.

Ported from platform/src/lib/report/markdown.ts. The sanitisers here are the
reason that file exists: agents slip into LaTeX, cram tables onto one line, and
put HTML line breaks inside Mermaid labels, and every one of those reaches the
reader verbatim if nothing catches it. The cases each rule was written against
are pinned in tests/test_markdown.py.
"""

from __future__ import annotations

import html as html_lib
import re

from markdown_it import MarkdownIt
from markdown_it.rules_inline import StateInline
from mdit_py_plugins.tasklists import tasklists_plugin

# ---------------------------------------------------------------------------
# LaTeX
# ---------------------------------------------------------------------------

#: LaTeX commands the agents reach for most often, mapped to plain Unicode.
LATEX_COMMANDS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\\rightarrow|\\to\b"), "→"),
    (re.compile(r"\\leftarrow"), "←"),
    (re.compile(r"\\Rightarrow"), "⇒"),
    (re.compile(r"\\geq?\b"), "≥"),
    (re.compile(r"\\leq?\b"), "≤"),
    (re.compile(r"\\neq?\b"), "≠"),
    (re.compile(r"\\sum\b"), "Σ"),
    (re.compile(r"\\approx\b"), "≈"),
    (re.compile(r"\\pm\b"), "±"),
    (re.compile(r"\\times\b"), "×"),
    (re.compile(r"\\cdot\b"), "·"),
    (re.compile(r"\\div\b"), "÷"),
    (re.compile(r"\\infty\b"), "∞"),
    (re.compile(r"\\sim\b"), "≈"),
    (re.compile(r"\\text\{([^}]*)\}"), r"\1"),
    (re.compile(r"\\mathrm\{([^}]*)\}"), r"\1"),
    (re.compile(r"\\mathbf\{([^}]*)\}"), r"\1"),
    (re.compile(r"\\%"), "%"),
    (re.compile(r"\\_"), "_"),
    (re.compile(r"\\&"), "&"),
]

# Private Use Area code points: they cannot occur in agent prose, and distinct
# open/close markers mean two adjacent placeholders share no character — so
# restoring the first cannot consume the second's boundary.
LITERAL_DOLLAR = "\ue000"
AMOUNT_OPEN = "\ue001"
AMOUNT_CLOSE = "\ue002"

_FRACTION = re.compile(r"\\d?frac\{([^{}]*)\}\{([^{}]*)\}")
_APPROX_TILDE = re.compile(r"(?<!~)~(?=\s?[\d$])")
_DISPLAY_MATH = re.compile(r"\$\$([\s\S]{1,300}?)\$\$")
_INLINE_MATH = re.compile(r"\$([^$\n]{0,80}?)\$")
_AMOUNT = re.compile(r"\$\d[\d,.]*\s?[kKmMbB]?")
_STASHED_AMOUNT = re.compile(f"{AMOUNT_OPEN}(\\d+){AMOUNT_CLOSE}")


def _linearize_fractions(text: str) -> str:
    """A fraction has to go linear: "\\frac{O + 4M + P}{6}" -> "(O + 4M + P) / 6"."""

    def parenthesize_if_compound(term: str) -> str:
        term = term.strip()
        return f"({term})" if re.search(r"[+\-×÷/\s]", term) else term

    return _FRACTION.sub(
        lambda m: f"{parenthesize_if_compound(m.group(1))} / {parenthesize_if_compound(m.group(2))}",
        text,
    )


def _approximation_tildes_to_symbol(text: str) -> str:
    """Agents write "~12,000 invoices" for an approximate figure.

    GitHub-flavoured Markdown pairs up loose tildes into strikethrough, so two
    approximations in one paragraph render everything between them as struck-out
    text — which in a client report reads as "withdrawn". Since the intent is
    always "approximately", promote it to the symbol that says so. A doubled
    tilde is deliberate strikethrough and is left alone.
    """
    return _APPROX_TILDE.sub("≈", text)


def _keep_or_unwrap(match: re.Match[str]) -> str:
    """Drop the delimiters and keep the value, unless the span carries markup
    we could not translate."""
    inner = match.group(1)
    return match.group(0) if "\\" in inner or not inner.strip() else inner.strip()


def strip_inline_latex(markdown: str) -> str:
    """Remove LaTeX markup without touching money.

    The agents are told to write plain business prose, but they still slip into
    LaTeX for comparisons and units ("$\\ge 85\\%$", "$\\text{pages}$"). Nothing
    in this report renders maths, so the markup would reach the reader verbatim.

    The delicate half is the inverse mistake: a dollar sign usually means money,
    and turning "$18,500" into "18,500" would quietly corrupt the commercials in
    a client deliverable. So amounts are set aside before any delimiter pairing
    happens, and only what remains is treated as maths.
    """
    # 1. An escaped `\$` is a literal dollar sign, not a delimiter.
    out = _approximation_tildes_to_symbol(
        _linearize_fractions(markdown.replace(r"\$", LITERAL_DOLLAR))
    )

    # 2. Translate the commands, leaving plain text plus bare delimiters.
    for pattern, replacement in LATEX_COMMANDS:
        out = pattern.sub(replacement, out)

    # 3. Display math ($$…$$) has to go before inline, or the inline pass reads
    #    the doubled delimiters as an empty span and leaves both pairs behind.
    out = _DISPLAY_MATH.sub(_keep_or_unwrap, out)

    # 4. Set real amounts aside. Doing this before pairing is what makes a line
    #    like "costs $18,500 at $≥ 85%$ accuracy" resolve correctly — otherwise
    #    the amount's sign pairs with the formula's opening one and strands the
    #    closing delimiter in the output.
    amounts: list[str] = []

    def stash(match: re.Match[str]) -> str:
        amount = match.group(0)
        # "$99.9%" is a percentage wearing delimiters, not an amount — leave it
        # for the pairing step below.
        if re.match(r"\s*%", match.string[match.end() :]):
            return amount
        amounts.append(amount)
        return f"{AMOUNT_OPEN}{len(amounts) - 1}{AMOUNT_CLOSE}"

    out = _AMOUNT.sub(stash, out)

    # 5. Every `$` still standing opens or closes a formula.
    out = _INLINE_MATH.sub(_keep_or_unwrap, out)

    # 6. Put the amounts and literal signs back.
    out = _STASHED_AMOUNT.sub(lambda m: amounts[int(m.group(1))], out)
    return out.replace(LITERAL_DOLLAR, "$")


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------

#: A run of `|---|---|` cells, which is what marks a line as a table.
DELIMITER_RUN = re.compile(r"\|(?:\s*:?-{3,}:?\s*\|)+")

_FENCE = re.compile(r"^\s*```")


def _split_row(row: str) -> list[str]:
    """Cells of one row, with the outer pipes stripped."""
    return [c.strip() for c in re.sub(r"^\||\|$", "", row.strip()).split("|")]


def normalize_inline_tables(markdown: str) -> str:
    """Split a table the agent crammed onto one line back into rows.

    Agents sometimes emit a whole table as `| a | b | | c | d |`. Markdown needs
    one row per line, so the renderer produces a paragraph of literal pipes: the
    header never appears, and the reader gets a wall of `|` in a client
    deliverable. It happened to the retainer table on a real engagement.

    The header tells us how many columns there are, so the body can be split
    back into rows by counting cells. The blank fragment left between rows by
    the `| |` boundary is skipped rather than counted as a cell.

    The agent that crams a table onto one line also tends to miscount the
    delimiter — three headers over four dashes — which the parser rejects on its
    own, so the delimiter is rebuilt from the header rather than trusted.
    """
    in_fence = False
    out: list[str] = []

    for line in markdown.split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            continue

        match = DELIMITER_RUN.search(line)
        # A delimiter at the start of its own line is a well-formed table.
        if not match or match.start() == 0:
            out.append(line)
            continue

        header = _split_row(line[: match.start()])
        if len(header) < 2:
            out.append(line)
            continue

        fragments = line[match.end() :].split("|")
        # Text before the first pipe and after the last belongs to no cell.
        if fragments and not fragments[0].strip():
            fragments.pop(0)
        if fragments and not fragments[-1].strip():
            fragments.pop()

        rows: list[list[str]] = []
        i = 0
        while i < len(fragments):
            row = [c.strip() for c in fragments[i : i + len(header)]]
            if not row:
                break
            rows.append(row)
            i += len(header)
            # The `| |` seam between two rows leaves one empty fragment behind.
            if i < len(fragments) and not fragments[i].strip():
                i += 1

        out.append(
            "\n".join(
                [
                    "| " + " | ".join(header) + " |",
                    "|" + "|".join("---" for _ in header) + "|",
                    *["| " + " | ".join(r) + " |" for r in rows],
                ]
            )
        )

    return "\n".join(out)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

_LINE_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TABLE = re.compile(r"<table>.*?</table>", re.DOTALL)
_TH = re.compile(r"<th[^>]*>(.*?)</th>", re.DOTALL)
_TD = re.compile(r"<td([^>]*)>")
_TAG = re.compile(r"<[^>]+>")

#: Where a table stops being scannable as stacked rows and starts reading as a
#: list. Four labelled rows still scan; five do not — and a wide table exists so
#: the reader can compare across columns, which stacking destroys.
_WIDE_TABLE_COLUMNS = 5

# "gfm-like" is the preset closest to the `marked` configuration the TypeScript
# renderer used: CommonMark plus tables, strikethrough and autolinking.
# Task lists are not in the preset, but the guardrails agent writes its
# pre-production checklist as "- [ ] item" and marked renders those as
# checkboxes. Without the plugin they arrive as literal brackets.
#
# Raw HTML is off, though the preset turns it on. The agents read documents the
# client sent, so a document can talk one into writing a <script>, and the
# report opens on the same origin as the API that reads every engagement.
_md = MarkdownIt("gfm-like", {"html": False}).use(tasklists_plugin)



def _line_break(state: StateInline, silent: bool) -> bool:
    """<br> is the one tag the agents do write: markdown has no other way to
    break a line inside a table cell. It becomes a break token, not raw HTML."""
    match = _LINE_BREAK.match(state.src, state.pos)
    if not match:
        return False
    if not silent:
        state.push("hardbreak", "br", 0)
    state.pos = match.end()
    return True


_md.inline.ruler.before("html_inline", "line_break", _line_break)


def _render_fence(self, tokens, idx, options, env):  # noqa: ANN001, ARG001
    token = tokens[idx]
    if token.info.strip() == "mermaid":
        # The agents write node labels with <br/> in them. Mermaid runs with
        # securityLevel "strict", which sanitizes the tag out of the label
        # before laying the node out — so "Lead FDE Track<br/>Cockpit UI"
        # arrives as "Lead FDE TrackCockpit UI", two words fused, and the node
        # is sized for the line count it no longer has, leaving the last line
        # spilling out of its box. Turning the break into a space lets mermaid
        # wrap and measure the label itself.
        #
        # Unescaped first so a label holding "&amp;" is not escaped twice; the
        # browser hands mermaid the same text either way.
        source = html_lib.unescape(_LINE_BREAK.sub(" ", token.content))
        return f'<pre class="mermaid">{html_lib.escape(source, quote=False)}</pre>'
    escaped = (
        token.content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    return f'<pre class="code-block"><code>{escaped}</code></pre>'


_md.add_render_rule("fence", _render_fence)


def _label_cells(html: str) -> str:
    """Carry each column's header onto its cells as a data-label.

    A table is a grid because the header sits above the column. Take the grid
    away — which is what a phone does — and every cell loses the one thing that
    said what it was. The stylesheet stacks narrow tables into labelled rows
    below 640px and reads the label from here; on any wider screen, and in
    print, the attribute is inert.
    """

    def relabel(match: re.Match[str]) -> str:
        table = match.group(0)
        headers = [_TAG.sub("", h).strip() for h in _TH.findall(table)]
        if not headers:
            return table

        column = 0

        def stamp(cell: re.Match[str]) -> str:
            nonlocal column
            label = headers[column % len(headers)]
            column += 1
            escaped = label.replace("&", "&amp;").replace('"', "&quot;")
            return f'<td{cell.group(1)} data-label="{escaped}">'

        # Cells are numbered straight through the body: a row always has as
        # many as the header does, so position modulo width gives the column
        # without parsing rows.
        return _TD.sub(stamp, table)

    return _TABLE.sub(relabel, html)


def _wrap_tables(html: str) -> str:
    """Give every table a scroll container, tagged with how wide it is.

    The column count decides two things — whether the table stacks on a phone
    and whether it advertises horizontal scrolling — and the stylesheet cannot
    ask for it: selecting a container by a property of its child needs :has(),
    and the test itself needs a nested :has(), which CSS forbids. So the count
    is settled here, where it is just arithmetic, and the class carries it.
    """

    def wrap(match: re.Match[str]) -> str:
        table = _break_long_tokens(match.group(0))
        wide = len(_TH.findall(table)) >= _WIDE_TABLE_COLUMNS
        cls = "table-scroll wide" if wide else "table-scroll"
        return f'<div class="{cls}">{table}</div>'

    return _TABLE.sub(wrap, html)


_TAG_SPLIT = re.compile(r"(<[^>]+>)")
#: A run of 18+ characters with no space — an identifier, a path, a list of
#: verbs glued with slashes. Ordinary English words are shorter.
_LONG_TOKEN = re.compile(r"[^\s<>]{18,}")
_NATURAL_BREAK = re.compile(r"(?<=[_/.])(?=[^\s])")


def _break_long_tokens(table_html: str) -> str:
    """Let identifiers in a table break at _ / . and nowhere else.

    Table cells keep whole words when computing column widths (the stylesheet's
    overflow-wrap: break-word), which is what stops "Recommendation" splitting
    mid-word down a narrow first column. The cost is that a token with no space
    — broker_push_with_approval_gate(), SELECT/UPDATE/DELETE — now counts as
    one unbreakable word too, and on a printed page, where a table cannot
    scroll, two of 105 tables ran past the margin because of one. A <wbr>
    after each underscore, slash and dot gives those tokens the break points a
    reader would choose, without making ordinary words breakable again.
    """
    parts = _TAG_SPLIT.split(table_html)
    for i, part in enumerate(parts):
        if part.startswith("<"):
            continue
        parts[i] = _LONG_TOKEN.sub(
            lambda m: _NATURAL_BREAK.sub("<wbr>", m.group(0)), part
        )
    return "".join(parts)


#: Pictographs: the emoji blocks, the miscellaneous symbols and dingbats they
#: grew out of, plus the joiners and variation selectors that build emoji
#: sequences. Agents reach for them as status markers — a check mark beside
#: GO, a warning sign beside CONDITIONAL, a raised hand beside a decision —
#: and in an enterprise deliverable they read as a chat transcript.
#: Plain typographic marks a printed report legitimately uses survive: the
#: check and cross U+2713/U+2717, arrows, ≥ ≤ ± and the rest.
_EMOJI = re.compile(
    "(?:"
    "[\U0001F000-\U0001FAFF]"   # emoji, pictographs, flags, symbols & pictographs ext.
    "|[\u2600-\u2712\u2714-\u2716\u2718-\u27BF]"  # misc symbols, dingbats (not ✓ ✗)
    "|[\u2B00-\u2BFF]"          # ⭐ ⬛ and kin
    "|[\u231A\u231B\u23E9-\u23FA]"  # ⌚ ⌛ ⏩–⏺
    "|[\uFE0E\uFE0F\u200D\u20E3]"  # variation selectors, ZWJ, keycap
    ")+ ?"
)


def strip_emoji(markdown: str) -> str:
    """Remove emoji, and the space that followed one, from an artifact.

    The status they decorated is always also written in words ("GO",
    "BLOCKED"), so nothing is lost but the decoration.
    """
    return _EMOJI.sub("", markdown)


def markdown_to_html(markdown: str) -> str:
    """Render an agent artifact, with every sanitiser applied first."""
    html = _md.render(
        normalize_inline_tables(strip_inline_latex(strip_emoji(markdown)))
    )

    # Give every table its own scroll container. Below roughly 860px the agents'
    # wider tables — 7 columns of PERT estimates, a connector matrix — were
    # compressed until "12.67" broke across two lines and a header column read
    # one letter per row. Scrolling one table sideways costs the reader far less
    # than that, and the prose around it keeps reflowing normally.
    return _wrap_tables(_label_cells(html))
