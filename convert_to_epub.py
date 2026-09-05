#!/usr/bin/env python3
"""Convert typst NVC zine source files to EPUB via structured HTML."""

import re
import os
import subprocess
import sys

BASE = "/Users/estiens/NVC_irrelevant_guide"
SECTIONS_DIR = f"{BASE}/typst/sections"
OUTPUT_HTML = f"{BASE}/nvc_zine.html"
OUTPUT_EPUB = f"{BASE}/nvc_zine.epub"

SECTION_ORDER = [
    "00-front-matter.typ",
    "01-intro.typ",
    "02-feelings-needs.typ",
    "03-speaking.typ",
    "04-self-nvc.typ",
    "05-listening.typ",
    "06-philosophy.typ",
    "07-conclusion.typ",
    "appendix-feelings.typ",
    "appendix-needs.typ",
]


# ── Low-level bracket/string parsers ─────────────────────────────────────────

def find_close(text, pos, open_c, close_c):
    """Find the matching close character, respecting depth and string literals."""
    depth = 0
    i = pos
    n = len(text)
    while i < n:
        c = text[i]
        if c == '"':
            i += 1
            while i < n:
                if text[i] == '"' and (i == 0 or text[i - 1] != "\\"):
                    break
                i += 1
        elif c == open_c:
            depth += 1
        elif c == close_c:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def grab_bracket(text, pos):
    """If text[pos]=='[', return (content, after_pos). Else (None, pos)."""
    if pos < len(text) and text[pos] == "[":
        end = find_close(text, pos, "[", "]")
        if end >= 0:
            return text[pos + 1 : end], end + 1
    return None, pos


def grab_paren(text, pos):
    """If text[pos]=='(', return (content, after_pos). Else (None, pos)."""
    if pos < len(text) and text[pos] == "(":
        end = find_close(text, pos, "(", ")")
        if end >= 0:
            return text[pos + 1 : end], end + 1
    return None, pos


def grab_string(text, pos):
    """If text[pos]=='"', return (string_value, after_pos). Else (None, pos)."""
    if pos < len(text) and text[pos] == '"':
        i = pos + 1
        while i < len(text):
            if text[i] == '"' and text[i - 1] != "\\":
                return text[pos + 1 : i], i + 1
            i += 1
    return None, pos


def skip_ws(text, pos):
    while pos < len(text) and text[pos] in " \t\n\r":
        pos += 1
    return pos


# ── Inline typst → HTML ───────────────────────────────────────────────────────

def inline(text):
    """Convert typst inline markup to HTML. Does NOT handle nested block functions."""
    # Strip typst directives
    text = re.sub(r"#set\s+\w[\w-]*\([^)]*\)\s*\n?", "", text)
    text = re.sub(r"#v\([^)]+\)", "", text)
    text = re.sub(r"#h\([^)]+\)", " ", text)  # thin space
    text = re.sub(r"#pagebreak\([^)]*\)", "", text)
    text = re.sub(r"#pagebreak\b", "", text)

    # Symbols
    text = text.replace("#sym.copyright", "©")
    text = text.replace("#sym.dash.em", "—")
    text = text.replace("#sym.ast.op", "*")

    # #upper[...] (non-nested)
    text = re.sub(r"#upper\[([^\[\]]*)\]", lambda m: m.group(1).upper(), text)

    # #text(...)[content] — extract just content
    text = re.sub(r"#text\([^)]*\)\[([^\[\]]*)\]", r"\1", text)

    # #practice-emphasis[...]
    text = re.sub(
        r"#practice-emphasis\[([^\[\]]*)\]",
        lambda m: f'<strong class="practice-emphasis">{m.group(1).upper()}</strong>',
        text,
    )

    # #appendix-column-header("label")
    text = re.sub(
        r'#appendix-column-header\("([^"]+)"\)',
        lambda m: f'<strong class="col-header">{m.group(1).upper()}</strong>',
        text,
    )

    # _italic_ (not inside a word)
    text = re.sub(r"(?<!\w)_([^_\n]+?)_(?!\w)", r"<em>\1</em>", text)

    # *bold* (not inside a word)
    text = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<strong>\1</strong>", text)

    return text.strip()


def paragraphs(text, tag="p", cls=None):
    """Split text into paragraphs, wrap in <tag>. Returns HTML string."""
    text = inline(text)
    attr = f' class="{cls}"' if cls else ""
    parts = []
    for para in re.split(r"\n{2,}", text.strip()):
        para = para.strip()
        if para:
            parts.append(f"<{tag}{attr}>{para}</{tag}>")
    return "\n".join(parts)


# ── Table parser ──────────────────────────────────────────────────────────────

def parse_table(paren_content):
    """Parse data-table(...) arguments into an HTML table."""
    # Extract table.header(...)
    headers = []
    hm = re.search(r"table\.header\(", paren_content)
    rest = paren_content
    if hm:
        ph_start = hm.start() + len("table.header")
        h_content, after = grab_paren(paren_content, ph_start)
        if h_content is not None:
            j = 0
            while j < len(h_content):
                if h_content[j] == "[":
                    cell, j = grab_bracket(h_content, j)
                    headers.append(inline(cell))
                else:
                    j += 1
            rest = paren_content[after:]
    # Remove 'columns: (...),'
    rest = re.sub(r"^\s*columns\s*:\s*\([^)]*\)\s*,?\s*", "", rest)
    # Collect data cells
    cells = []
    j = 0
    while j < len(rest):
        if rest[j] == "[":
            cell, j = grab_bracket(rest, j)
            cells.append(inline(cell))
        else:
            j += 1
    n_cols = len(headers) if headers else 3
    rows = [cells[i : i + n_cols] for i in range(0, len(cells), n_cols)]
    html = ["<table>"]
    if headers:
        html.append("<thead><tr>" + "".join(f"<th>{h}</th>" for h in headers) + "</tr></thead>")
    html.append("<tbody>")
    for row in rows:
        if row:
            html.append("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>")
    html.append("</tbody></table>")
    return "\n".join(html)


# ── Grid parser ───────────────────────────────────────────────────────────────

def parse_grid(paren_content):
    """Parse grid(...) arguments into HTML two-column layout."""
    # Collect top-level [...] cells
    cells = []
    j = 0
    while j < len(paren_content):
        if paren_content[j] == "[":
            cell, j = grab_bracket(paren_content, j)
            cells.append(cell)
        else:
            j += 1
    if len(cells) == 2:
        parts = ['<div class="two-col">']
        for cell in cells:
            cell_html = convert_block(cell)
            parts.append(f'<div class="col">{cell_html}</div>')
        parts.append("</div>")
        return "\n".join(parts)
    else:
        return "\n".join(convert_block(c) for c in cells)


# ── Block converter (recursive) ───────────────────────────────────────────────

def convert_block(text):
    """Convert typst block content (may contain nested function calls) to HTML."""
    # Strip comments
    text = re.sub(r"//[^\n]*", "", text)
    # Strip top-level set/import directives
    text = re.sub(r"#import\s+\"[^\"]+\"[^\n]*\n", "", text)
    text = re.sub(r"#set\s+\w[\w-]*\([^)]*\)\s*\n?", "", text)

    out = []
    prose = []

    def flush():
        block = "".join(prose).strip()
        if block:
            out.append(paragraphs(block))
        prose.clear()

    i = 0
    n = len(text)

    def try_match_function(name):
        """Return true if text[i:] starts with #name."""
        return text[i:].startswith(f"#{name}")

    while i < n:
        if text[i] != "#":
            prose.append(text[i])
            i += 1
            continue

        # ── section-heading("num", "title") ──────────────────────────────
        m = re.match(r'#section-heading\("([^"]+)",\s*"([^"]+)"\)', text[i:])
        if m:
            flush()
            num, title = m.group(1), m.group(2)
            out.append(f'<h1 class="section-heading"><span class="sec-num">{num}</span> — {title}</h1>')
            i += len(m.group(0))
            continue

        # ── appendix-heading("title") ─────────────────────────────────────
        m = re.match(r'#appendix-heading\("([^"]+)"\)', text[i:])
        if m:
            flush()
            out.append(f'<h1 class="appendix-heading">Appendix: {m.group(1)}</h1>')
            i += len(m.group(0))
            continue

        # ── pagebreak ─────────────────────────────────────────────────────
        m = re.match(r"#pagebreak\([^)]*\)", text[i:])
        if m:
            i += len(m.group(0))
            continue
        if text[i:].startswith("#pagebreak"):
            i += len("#pagebreak")
            continue

        # ── standalone ornaments (no args) ────────────────────────────────
        ORNAMENTS = {
            "asterism-break": "⁂",
            "fleuron-break": "❦",
            "triple-star": "✦ ✦ ✦",
            "chevron-break": "❯ ❯ ❯",
            "cross-break": "✠",
            "dingbat-line": "❋ ❋ ❋",
            "typewriter-rule": "— — —",
            "pilcrow-break": "¶",
        }
        matched = False
        for name, glyph in ORNAMENTS.items():
            if text[i:].startswith(f"#{name}"):
                end = i + 1 + len(name)
                if end >= n or text[end] not in "([":
                    flush()
                    out.append(f'<div class="ornament">{glyph}</div>')
                    i = end
                    matched = True
                    break
        if matched:
            continue

        if text[i:].startswith("#divider"):
            end = i + len("#divider")
            if end >= n or text[end] not in "([":
                flush()
                out.append('<hr class="divider">')
                i = end
                continue

        # ── dropcap("X")[rest] ────────────────────────────────────────────
        m = re.match(r'#dropcap\("([^"]+)"\)', text[i:])
        if m:
            after = i + len(m.group(0))
            j = skip_ws(text, after)
            content, j = grab_bracket(text, j)
            if content is not None:
                flush()
                letter = m.group(1)
                out.append(f"<p>{letter}{inline(content)}</p>")
                i = j
            else:
                i = after
            continue

        # ── section-opener[...] ───────────────────────────────────────────
        if text[i:].startswith("#section-opener"):
            after = i + len("#section-opener")
            j = skip_ws(text, after)
            content, j = grab_bracket(text, j)
            if content is not None:
                flush()
                out.append(f'<p class="opener">{inline(content)}</p>')
                i = j
            else:
                i = after
            continue

        # ── pullquote-display[...] (must be before pullquote) ─────────────
        if text[i:].startswith("#pullquote-display"):
            after = i + len("#pullquote-display")
            j = skip_ws(text, after)
            content, j = grab_bracket(text, j)
            if content is not None:
                flush()
                out.append(f'<blockquote class="pullquote">{inline(content)}</blockquote>')
                i = j
            else:
                i = after
            continue

        # ── pullquote[...] ────────────────────────────────────────────────
        if text[i:].startswith("#pullquote"):
            after = i + len("#pullquote")
            j = skip_ws(text, after)
            if j < n and text[j] == "[":
                content, j = grab_bracket(text, j)
                if content is not None:
                    flush()
                    out.append(f'<blockquote class="pullquote">{inline(content)}</blockquote>')
                    i = j
                    continue
            i = after
            continue

        # ── callout-bar("label", body) ────────────────────────────────────
        if text[i:].startswith("#callout-bar"):
            after = i + len("#callout-bar")
            j = skip_ws(text, after)
            p_content, j = grab_paren(text, j)
            if p_content is not None:
                lm = re.match(r'"([^"]+)",\s*(.*)', p_content, re.DOTALL)
                if lm:
                    flush()
                    label = lm.group(1)
                    body = inline(lm.group(2).strip())
                    out.append(
                        f'<aside class="callout-bar">'
                        f'<p class="callout-label">{label.upper()}</p>'
                        f"<p>{body}</p></aside>"
                    )
                    i = j
                    continue
            # Fallback: try [content]
            j2 = skip_ws(text, after)
            content, j2 = grab_bracket(text, j2)
            if content is not None:
                flush()
                out.append(f'<aside class="callout-bar">{inline(content)}</aside>')
                i = j2
            else:
                i = after
            continue

        # ── callout[...] ──────────────────────────────────────────────────
        if text[i:].startswith("#callout"):
            after = i + len("#callout")
            j = skip_ws(text, after)
            if j < n and text[j] == "[":
                content, j = grab_bracket(text, j)
                if content is not None:
                    flush()
                    out.append(f'<aside class="callout">{inline(content)}</aside>')
                    i = j
                    continue
            i = after
            continue

        # ── blockquote[...] ───────────────────────────────────────────────
        if text[i:].startswith("#blockquote"):
            after = i + len("#blockquote")
            j = skip_ws(text, after)
            content, j = grab_bracket(text, j)
            if content is not None:
                flush()
                out.append(f"<blockquote>{inline(content)}</blockquote>")
                i = j
            else:
                i = after
            continue

        # ── ref-block[...] ────────────────────────────────────────────────
        if text[i:].startswith("#ref-block"):
            after = i + len("#ref-block")
            j = skip_ws(text, after)
            content, j = grab_bracket(text, j)
            if content is not None:
                flush()
                inner = convert_block(content)
                out.append(f'<div class="ref-block">{inner}</div>')
                i = j
            else:
                i = after
            continue

        # ── practice-box[...] ─────────────────────────────────────────────
        if text[i:].startswith("#practice-box"):
            after = i + len("#practice-box")
            j = skip_ws(text, after)
            content, j = grab_bracket(text, j)
            if content is not None:
                flush()
                inner = convert_block(content)
                out.append(f'<div class="practice">{inner}</div>')
                i = j
            else:
                i = after
            continue

        # ── appendix-intro[...] ───────────────────────────────────────────
        if text[i:].startswith("#appendix-intro"):
            after = i + len("#appendix-intro")
            j = skip_ws(text, after)
            content, j = grab_bracket(text, j)
            if content is not None:
                flush()
                out.append(f'<p class="note">{inline(content)}</p>')
                i = j
            else:
                i = after
            continue

        # ── data-table(...) ───────────────────────────────────────────────
        if text[i:].startswith("#data-table"):
            after = i + len("#data-table")
            j = skip_ws(text, after)
            p_content, j = grab_paren(text, j)
            if p_content is not None:
                flush()
                out.append(parse_table(p_content))
                i = j
            else:
                i = after
            continue

        # ── grid(...) ─────────────────────────────────────────────────────
        if text[i:].startswith("#grid"):
            after = i + len("#grid")
            j = skip_ws(text, after)
            p_content, j = grab_paren(text, j)
            if p_content is not None:
                flush()
                out.append(parse_grid(p_content))
                i = j
            else:
                i = after
            continue

        # ── block(...)[...] — transparent wrapper ─────────────────────────
        if text[i:].startswith("#block"):
            after = i + len("#block")
            j = skip_ws(text, after)
            if j < n and text[j] == "(":
                _, j = grab_paren(text, j)
            j = skip_ws(text, j)
            content, j2 = grab_bracket(text, j)
            if content is not None:
                # Recurse on content — it may contain data-table etc.
                flush()
                inner = convert_block(content)
                out.append(inner)
                i = j2
            else:
                i = after
            continue

        # ── align(...)[...] — strip alignment, keep content ───────────────
        if text[i:].startswith("#align"):
            after = i + len("#align")
            j = skip_ws(text, after)
            if j < n and text[j] == "(":
                _, j = grab_paren(text, j)
            j = skip_ws(text, j)
            content, j2 = grab_bracket(text, j)
            if content is not None:
                prose.append(content)
                i = j2
            else:
                i = after
            continue

        # ── box(...)[...] or box[...] — transparent wrapper ───────────────
        if re.match(r"#box\b", text[i:]):
            after = i + len("#box")
            j = skip_ws(text, after)
            if j < n and text[j] == "(":
                _, j = grab_paren(text, j)
            j = skip_ws(text, j)
            content, j2 = grab_bracket(text, j)
            if content is not None:
                prose.append(content)
                i = j2
            else:
                i = after
            continue

        # ── #line(...) — visual rule, ignore ──────────────────────────────
        if text[i:].startswith("#line"):
            m2 = re.match(r"#line\([^)]*\)", text[i:])
            if m2:
                i += len(m2.group(0))
                continue

        # ── #text(...)[...] inline ────────────────────────────────────────
        if text[i:].startswith("#text"):
            after = i + len("#text")
            j = skip_ws(text, after)
            if j < n and text[j] == "(":
                _, j = grab_paren(text, j)
            j = skip_ws(text, j)
            content, j2 = grab_bracket(text, j)
            if content is not None:
                prose.append(content)
                i = j2
            else:
                i = after
            continue

        # ── skip directives: #set, #let, #show, #include, #import ─────────
        m = re.match(r"#(set|let|show|include|import)\b", text[i:])
        if m:
            # Skip to end of statement (handles multiline with braces)
            j = i + len(m.group(0))
            while j < n and text[j] in " \t":
                j += 1
            # Skip to end of line, handling nested parens/brackets
            depth = 0
            while j < n:
                c = text[j]
                if c in "([{":
                    depth += 1
                elif c in ")]}":
                    depth -= 1
                elif c == "\n" and depth == 0:
                    break
                j += 1
            i = j
            continue

        # ── unknown # — emit as-is (may be inline like #upper, handled later) ─
        prose.append(text[i])
        i += 1

    flush()
    return "\n".join(out)


# ── Front matter ──────────────────────────────────────────────────────────────

FRONT_MATTER_HTML = """
<div id="title-page">
  <h1 class="title">Small Clearings</h1>
  <p class="subtitle">Language for Clearer Rooms</p>
  <p class="tagline">A Field Guide to Nonviolent Communication</p>
  <p class="for">for skeptics, cynics, and the emotionally exhausted</p>
</div>

<div id="copyright-page">
  <p>© 2026</p>
  <p>This work is licensed under a <strong>Creative Commons Attribution 4.0 International</strong> license (CC BY 4.0). You are free to share, copy, redistribute, adapt, remix, transform, and build upon this material — for any purpose, including commercially — as long as you give appropriate credit to the original author and indicate if changes were made.</p>
  <p><em>creativecommons.org/licenses/by/4.0</em></p>
  <p><strong>CC BY 4.0</strong></p>
</div>
""".strip()


# ── CSS ───────────────────────────────────────────────────────────────────────

CSS = """
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 1em;
  line-height: 1.6;
  margin: 0 auto;
  max-width: 40em;
  padding: 1em 1.5em;
  color: #111;
}

/* Title page */
#title-page {
  text-align: center;
  margin: 3em 0;
}
.title {
  font-size: 2.4em;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  margin-bottom: 0.2em;
}
.subtitle {
  font-size: 1.1em;
  letter-spacing: 0.12em;
  color: #555;
  text-transform: uppercase;
}
.tagline {
  font-style: italic;
  margin-top: 1em;
}
.for {
  font-size: 0.85em;
  color: #777;
  margin-top: 1.5em;
}

/* Copyright page */
#copyright-page {
  margin: 2em 0;
  font-size: 0.8em;
  color: #444;
}

/* Section headings */
h1.section-heading {
  font-size: 1.2em;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  border-top: 2px solid #111;
  border-bottom: 1px solid #aaa;
  padding: 0.5em 0;
  margin-top: 2em;
  margin-bottom: 1.2em;
}
.sec-num {
  font-size: 1.6em;
  font-weight: bold;
  margin-right: 0.4em;
}

h1.appendix-heading {
  font-size: 1.1em;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  border-top: 2px solid #111;
  border-bottom: 1px solid #aaa;
  padding: 0.5em 0;
  margin-top: 2em;
  margin-bottom: 1.2em;
}

/* Section opener */
p.opener {
  font-size: 1.1em;
  line-height: 1.7;
  margin-bottom: 1.2em;
}

/* Dividers */
hr.divider {
  border: none;
  border-top: 0.4px solid #bbb;
  margin: 1.4em 0;
}
div.ornament {
  text-align: center;
  font-size: 1.1em;
  color: #888;
  margin: 1.4em 0;
  letter-spacing: 0.5em;
}

/* Callouts */
aside.callout {
  border-left: 2.5px solid #555;
  background: #f9f9f9;
  padding: 0.6em 1em;
  margin: 1em 0;
  font-size: 0.95em;
}
aside.callout-bar {
  margin: 1.2em 0;
  padding: 0;
}
aside.callout-bar .callout-label {
  font-size: 0.75em;
  letter-spacing: 0.28em;
  color: #555;
  margin-bottom: 0.2em;
  text-transform: uppercase;
}

/* Pull quotes */
blockquote.pullquote {
  border-left: 2.5px solid #888;
  font-style: italic;
  font-size: 1.12em;
  color: #444;
  padding: 0.4em 1.2em;
  margin: 1.6em 0;
  line-height: 1.7;
}

/* Block quotes (prose citations) */
blockquote {
  border-left: 2px solid #ccc;
  font-style: italic;
  font-size: 0.95em;
  padding: 0.5em 1.2em;
  margin: 1em 0;
  color: #333;
}

/* Ref blocks */
div.ref-block {
  background: #f8f8f8;
  border-radius: 2px;
  padding: 1em 1.2em;
  margin: 0.8em 0;
  font-size: 0.97em;
}

/* Practice box */
div.practice {
  background: #f5f5f5;
  border: 0.6px solid #bbb;
  border-radius: 3px;
  padding: 1.2em 1.6em;
  margin: 1.2em auto;
  text-align: center;
  max-width: 90%;
}
div.practice::before {
  content: "PRACTICE";
  display: block;
  font-size: 0.7em;
  letter-spacing: 0.28em;
  color: #aaa;
  margin-bottom: 0.6em;
}

/* Two-column layout */
div.two-col {
  display: flex;
  gap: 1.2em;
  margin: 1em 0;
}
div.two-col .col {
  flex: 1;
  min-width: 0;
}

/* Appendix note */
p.note {
  font-style: italic;
  font-size: 0.92em;
  color: #555;
  margin-bottom: 1em;
}

/* Column headers */
strong.col-header {
  display: block;
  font-size: 0.8em;
  letter-spacing: 0.18em;
  color: #666;
  margin-bottom: 0.5em;
  text-transform: uppercase;
}

/* Tables */
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.92em;
  margin: 1em 0;
}
th {
  background: #eee;
  text-align: left;
  padding: 0.45em 0.7em;
  border: 0.4px solid #ccc;
}
td {
  padding: 0.4em 0.7em;
  border: 0.4px solid #ccc;
  vertical-align: top;
}
tr:nth-child(even) td {
  background: #f9f9f9;
}

/* Responsive */
@media (max-width: 600px) {
  div.two-col { flex-direction: column; }
}
"""


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    sections_html = []

    # Front matter is hard-coded (purely visual in typst)
    sections_html.append(FRONT_MATTER_HTML)

    # Skip 00-front-matter.typ (handled above); process the rest
    for filename in SECTION_ORDER[1:]:
        path = os.path.join(SECTIONS_DIR, filename)
        if not os.path.exists(path):
            print(f"WARNING: {path} not found", file=sys.stderr)
            continue
        with open(path) as f:
            source = f.read()
        # Strip comments
        source = re.sub(r"//[^\n]*", "", source)
        html = convert_block(source)
        sections_html.append(html)

    full_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Small Clearings: Language That Transforms</title>
  <style>
{CSS}
  </style>
</head>
<body>
{"".join(sections_html)}
</body>
</html>"""

    with open(OUTPUT_HTML, "w") as f:
        f.write(full_html)
    print(f"HTML written to {OUTPUT_HTML}")

    # Convert to EPUB with pandoc
    cmd = [
        "pandoc",
        OUTPUT_HTML,
        "-o", OUTPUT_EPUB,
        "--epub-cover-image=",  # no cover
        "--metadata", "title=Small Clearings: Language That Transforms",
        "--metadata", "author=Small Clearings",
        "--metadata", "lang=en",
        "--toc",
        "--toc-depth=1",
        "--css", "/dev/stdin",  # will pipe nothing, use embedded CSS
    ]
    # Simpler pandoc call — use the embedded CSS in the HTML
    cmd = [
        "pandoc",
        OUTPUT_HTML,
        "-o", OUTPUT_EPUB,
        "--metadata", "title=Small Clearings: Language That Transforms",
        "--metadata", "author=",
        "--metadata", "lang=en-US",
        "--toc",
        "--toc-depth=1",
        "--epub-chapter-level=1",
        "--standalone",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"pandoc stderr:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)
    print(f"EPUB written to {OUTPUT_EPUB}")


if __name__ == "__main__":
    main()
