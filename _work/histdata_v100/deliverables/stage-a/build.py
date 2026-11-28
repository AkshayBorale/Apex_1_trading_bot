#!/usr/bin/env python3
"""Render the Stage A Markdown source to a print-styled HTML file.

Deliberately dependency-free: the project declares only pytest, and the
deliverable must not add a toolchain. Supports the subset of Markdown used by
the package: ATX headings, paragraphs, fenced code, pipe tables, ordered and
unordered lists, blockquote callouts, horizontal rules, and inline bold/code.
"""

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
OUT = ROOT / "APEX-PD-001-StageA-rev4.3.html"
if not SRC.is_dir() and (ROOT.parent / "B_source_documents").is_dir():
    # The review-package copy builds directly from its synchronized source files.
    SRC = ROOT.parent / "B_source_documents"


def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return text


def is_table_row(line: str) -> bool:
    return line.startswith("|") and line.rstrip().endswith("|")


def split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render_table(rows: list[str]) -> str:
    header = split_row(rows[0])
    body = rows[2:] if len(rows) > 1 else []
    grid = [split_row(r) for r in rows if not re.match(r"^\|[\s:-]+\|$", r)]
    ncols = max((len(r) for r in grid), default=len(header))
    weights = []
    for c in range(ncols):
        longest = max((len(r[c]) for r in grid if len(r) > c), default=8)
        weights.append(min(max(longest, 9), 52))
    total = sum(weights) or 1
    widths = [round(w / total * 100, 1) for w in weights]
    widths[widths.index(max(widths))] += round(100 - sum(widths), 1)
    out = ["<table>", "<colgroup>"]
    out += [f'<col style="width:{w}%">' for w in widths]
    out += ["</colgroup>", "<thead><tr>"]
    out += [f"<th>{inline(c)}</th>" for c in header]
    out.append("</tr></thead><tbody>")
    for row in body:
        cells = split_row(row)
        out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells) + "</tr>")
    out.append("</tbody></table>")
    return "\n".join(out)


def convert(md: str) -> str:
    lines = md.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            i += 1
            block: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            code = html.escape("\n".join(block), quote=False)
            out.append(f'<pre class="code"><code>{code}</code></pre>')
            continue

        if stripped.startswith("|"):
            rows: list[str] = []
            while i < len(lines) and is_table_row(lines[i].strip()):
                rows.append(lines[i].strip())
                i += 1
            out.append(render_table(rows))
            continue

        if stripped == "---":
            out.append('<hr class="rule">')
            i += 1
            continue

        if stripped.startswith(">"):
            block = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                block.append(lines[i].strip().lstrip(">").strip())
                i += 1
            joined = " ".join(
                b for b in block if b and not re.match(r"^\[!\w+\]$", b)
            )
            out.append(f'<blockquote class="callout">{inline(joined)}</blockquote>')
            continue

        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            level = len(m.group(1))
            out.append(f"<h{level}>{inline(m.group(2))}</h{level}>")
            i += 1
            continue

        if re.match(r"^\d+\.\s", stripped):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s", "", lines[i].strip()))
                i += 1
            out.append(
                "<ol>"
                + "".join(f"<li>{inline(x)}</li>" for x in items)
                + "</ol>"
            )
            continue

        if stripped.startswith("- "):
            items = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:])
                i += 1
            out.append(
                "<ul>"
                + "".join(f"<li>{inline(x)}</li>" for x in items)
                + "</ul>"
            )
            continue

        if not stripped:
            i += 1
            continue

        para: list[str] = []
        while i < len(lines):
            s = lines[i].strip()
            if (
                not s
                or s.startswith("#")
                or s.startswith("```")
                or s.startswith("|")
                or s.startswith(">")
                or s == "---"
                or s.startswith("- ")
                or re.match(r"^\d+\.\s", s)
            ):
                break
            para.append(s)
            i += 1
        out.append(f"<p>{'<br>'.join(inline(p) for p in para)}</p>")

    return "\n".join(out)


CSS = """
@page { size: A4; margin: 17mm 14mm 18mm 14mm; }
html { font-size: 10pt; }
body {
  font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
  color: #16181d; line-height: 1.42; margin: 0;
  -webkit-font-smoothing: antialiased;
}
h1 { font-size: 19pt; line-height: 1.2; margin: 0 0 10pt 0; color: #0b0d11;
     border-bottom: 2.5pt solid #0b0d11; padding-bottom: 6pt; }
h2 { font-size: 13pt; margin: 20pt 0 7pt 0; color: #0b0d11;
     border-bottom: 0.6pt solid #b9bdc7; padding-bottom: 3pt; break-after: avoid; }
h3 { font-size: 10.8pt; margin: 13pt 0 5pt 0; color: #1d2430; break-after: avoid; }
h4 { font-size: 10pt; margin: 11pt 0 4pt 0; }
p { margin: 0 0 6.5pt 0; text-align: left; }
strong { font-weight: 650; }
code { font-family: "SF Mono", Menlo, Consolas, monospace; font-size: 0.86em;
       background: #eef0f4; padding: 0 2pt; border-radius: 2pt;
       word-break: break-word; }
pre.code { font-family: "SF Mono", Menlo, Consolas, monospace; font-size: 7.4pt;
           line-height: 1.32; background: #f5f6f9; border: 0.5pt solid #ccd0d9;
           border-left: 2.5pt solid #4a5568; padding: 6pt 8pt; margin: 6pt 0 9pt 0;
           white-space: pre; overflow: hidden; break-inside: avoid; }
pre.code code { background: none; padding: 0; font-size: 1em; }
table { width: 100%; border-collapse: collapse; margin: 5pt 0 10pt 0;
        font-size: 8pt; line-height: 1.3; table-layout: fixed; }
thead { display: table-header-group; }
th { background: #e8eaef; text-align: left; font-weight: 650;
     border: 0.5pt solid #b3b8c4; padding: 3pt 4pt; }
td { border: 0.5pt solid #c7ccd6; padding: 3pt 4pt; vertical-align: top;
     overflow-wrap: break-word; }
tr { break-inside: avoid; }
tbody tr:nth-child(even) td { background: #fafbfc; }
ul, ol { margin: 3pt 0 8pt 0; padding-left: 15pt; }
li { margin: 0 0 2.5pt 0; }
blockquote.callout { margin: 8pt 0 10pt 0; padding: 7pt 9pt; background: #fdf6e3;
  border-left: 3pt solid #b58900; font-size: 9.2pt; break-inside: avoid; }
hr.rule { border: none; border-top: 0.6pt solid #d3d7df; margin: 12pt 0; }
"""


def main() -> int:
    source_paths = sorted(SRC.glob("part*.md"))
    parts = []
    for index, path in enumerate(source_paths):
        source = path.read_text(encoding="utf-8")
        if index:
            # The three source parts repeat the same document identity block for
            # standalone reading. In the combined HTML, retain it once and begin
            # each continuation at its first section heading.
            first_section = re.search(r"(?m)^## ", source)
            if first_section is None:
                raise ValueError(f"No section heading found in continuation source: {path}")
            source = source[first_section.start():]
        parts.append(source)
    md = "\n\n".join(parts)
    body = convert(md)
    title = re.search(r"^#\s+(.*)$", md, re.M)
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>{html.escape(title.group(1) if title else "APEX-PD-001")}</title>
<style>{CSS}</style></head><body>
{body}
</body></html>
"""
    OUT.write_text(doc, encoding="utf-8")
    print(f"wrote {OUT} ({len(doc)} bytes, {md.count(chr(10)) + 1} source lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
