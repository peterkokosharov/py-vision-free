#!/usr/bin/env python3
# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-opus-5-5
"""Build the user guide and the API reference as HTML and PDF (standard library only).

Sources: ``docs/USER-GUIDE.md`` and the API pages that ``tools/make_api_docs.py``
generates from the docstrings (they are written to ``docs/api/`` first). Output:

    docs/html/user-guide.html      one self-contained page, plain CSS, no scripts
    docs/html/api-reference.html   every API page on one page, with a contents list
    docs/pdf/user-guide.pdf        printed from the HTML by Edge or Chrome headless
    docs/pdf/api-reference.pdf

The Markdown converter knows the subset the docs use: ATX headings, fenced and
indented code, ``-`` / ``*`` / ``1.`` lists, pipe tables, paragraphs, and inline
code, ``**strong**``, ``*em*``, ``[text](url)`` and ``:role:`name``` (shown as code).
Two PDFs, not one: the guide is a 15-minute read, the reference is looked up.

    python tools/make_docs.py            # write docs/api, docs/html and docs/pdf
    python tools/make_docs.py --no-pdf   # skip the PDFs (no browser needed)
    python tools/make_docs.py --check    # exit 1 when docs/api or docs/html is stale

The browser: ``PY_VISION_FREE_BROWSER`` (a path), else msedge / chrome / chromium on
PATH or in the usual install folders. Without one the PDFs are skipped with a note.
"""

from __future__ import annotations

import html
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_api_docs  # noqa: E402

ROOT = make_api_docs.ROOT
GUIDE = ROOT / "docs" / "USER-GUIDE.md"
HTML_DIR = ROOT / "docs" / "html"
PDF_DIR = ROOT / "docs" / "pdf"

CSS = """
body { font: 15px/1.5 system-ui, "Segoe UI", sans-serif; color: #1d1d1f; background: #fff;
       max-width: 52rem; margin: 2rem auto; padding: 0 16px; }
h1 { font-size: 1.9rem; border-bottom: 2px solid #ccc; padding-bottom: .3rem; }
h2 { font-size: 1.35rem; margin-top: 2rem; border-bottom: 1px solid #e3e3e3; }
h3 { font-size: 1.1rem; margin-top: 1.4rem; }
code { font: .9em Consolas, "DejaVu Sans Mono", monospace; background: #f2f2f4;
       padding: 0 .2em; border-radius: 3px; }
pre { background: #f6f6f8; border: 1px solid #e3e3e3; padding: .6rem .8rem; overflow-x: auto;
      border-radius: 4px; line-height: 1.35; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; margin: .8rem 0; }
th, td { border: 1px solid #d0d0d4; padding: .25rem .6rem; text-align: left; vertical-align: top; }
th { background: #f2f2f4; }
a { color: #0b57d0; }
nav.toc { columns: 2; font-size: .92em; }
nav.toc ul { margin: 0; }
section.module { break-before: page; }
@media print { body { max-width: none; margin: 0; font-size: 11pt; } a { color: inherit; }
               pre { white-space: pre-wrap; } }
@media (prefers-color-scheme: dark) {
  body { background: #1b1b1d; color: #e6e6e6; }
  code, th { background: #2a2a2e; } pre { background: #232326; border-color: #3a3a3e; }
  th, td { border-color: #3a3a3e; } a { color: #8ab4f8; } h1, h2 { border-color: #3a3a3e; } }
"""

_INLINE = re.compile(r"`+([^`]+?)`+|\*\*(.+?)\*\*|(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])"
                     r"|\[([^\]]+)\]\(([^)\s]+)\)|:[a-z]+:`~?([^`]+)`")
_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")


def slug(text: str) -> str:
    """An HTML id from a heading text: lower case, words joined by '-'."""
    return re.sub(r"[^a-z0-9_.]+", "-", text.lower()).strip("-") or "section"


def inline(text: str, link=None) -> str:
    """Escape ``text`` and turn the inline Markdown marks into HTML.
    ``link(url)`` may rewrite link targets (the API page links)."""
    out, pos = [], 0
    for m in _INLINE.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        code, strong, em, label, url, role = m.groups()
        if code is not None or role is not None:
            out.append(f"<code>{html.escape(code if code is not None else role)}</code>")
        elif strong is not None:
            out.append(f"<strong>{inline(strong, link)}</strong>")
        elif em is not None:
            out.append(f"<em>{inline(em, link)}</em>")
        else:
            target = link(url) if link else url
            out.append(f'<a href="{html.escape(target)}">{inline(label, link)}</a>')
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


def _table(rows: list[str], link) -> list[str]:
    """A pipe table: the first row is the header, the second the delimiter."""
    def cells(row: str) -> list[str]:
        return [c.strip() for c in row.strip().strip("|").split("|")]
    out = ["<table>", "<tr>" + "".join(f"<th>{inline(c, link)}</th>" for c in cells(rows[0]))
           + "</tr>"]
    for row in rows[2:]:
        out.append("<tr>" + "".join(f"<td>{inline(c, link)}</td>" for c in cells(row)) + "</tr>")
    return out + ["</table>"]


def _list(lines: list[str], link) -> list[str]:
    """A flat list (continuation lines join the item before them)."""
    ordered = bool(re.match(r"\s*\d", lines[0]))
    items: list[str] = []
    for line in lines:
        m = _LIST.match(line)
        if m:
            items.append(m.group(3))
        else:
            items[-1] += " " + line.strip()
    tag = "ol" if ordered else "ul"
    return [f"<{tag}>", *(f"<li>{inline(i, link)}</li>" for i in items), f"</{tag}>"]


def markdown(text: str, link=None, id_prefix: str = "") -> str:
    """The Markdown subset (see the module docstring) as an HTML fragment."""
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith(("```", "~~~")):
            fence, body = line[:3], []
            i += 1
            while i < len(lines) and not lines[i].startswith(fence):
                body.append(lines[i])
                i += 1
            out.append("<pre><code>" + html.escape("\n".join(body)) + "</code></pre>")
            i += 1
        elif m := re.match(r"^(#{1,6})\s+(.*)$", line):
            level, title = len(m.group(1)), m.group(2).strip()
            out.append(f'<h{level} id="{id_prefix}{slug(title)}">{inline(title, link)}</h{level}>')
            i += 1
        elif line.startswith("    "):
            body = []
            while i < len(lines) and (lines[i].startswith("    ") or not lines[i].strip()):
                body.append(lines[i][4:])
                i += 1
            out.append("<pre><code>" + html.escape("\n".join(body).rstrip("\n")) + "</code></pre>")
        elif line.strip() == "---":
            out.append("<hr>")
            i += 1
        elif line.lstrip().startswith("|") and i + 1 < len(lines) \
                and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            start = i
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                i += 1
            out += _table(lines[start:i], link)
        elif _LIST.match(line):
            start = i
            while i < len(lines) and lines[i].strip() and (
                    _LIST.match(lines[i]) or lines[i].startswith(" ")):
                i += 1
            out += _list(lines[start:i], link)
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not _starts_block(lines[i]):
                para.append(lines[i].strip())
                i += 1
            out.append("<p>" + inline(" ".join(para), link) + "</p>")
    return "\n".join(out)


def _starts_block(line: str) -> bool:
    """True when ``line`` opens a block other than a paragraph."""
    return (line.startswith(("```", "~~~", "#", "    ")) or line.strip() == "---"
            or bool(_LIST.match(line)))


def page(title: str, body: str) -> str:
    """A complete, self-contained HTML document."""
    return ("<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            f"<title>{html.escape(title)}</title>\n<style>{CSS}</style>\n</head>\n"
            f"<body>\n{body}\n</body>\n</html>\n")


def guide_html() -> str:
    """The user guide page; relative links (written from ``docs/``) still work from
    ``docs/html/``."""
    def link(url: str) -> str:
        if re.match(r"^[a-z]+:|#", url):
            return url
        return posixpath.relpath(posixpath.normpath("docs/" + url), "docs/html")
    return page("py_vision_free user guide", markdown(GUIDE.read_text(encoding="utf-8"), link))


def reference_html(pages: dict[str, str]) -> str:
    """All API pages on one page: a contents list, then one section per module."""
    names = make_api_docs.module_names()

    def link(url: str) -> str:
        return "#" + url.removesuffix(".md") if url.endswith(".md") else url
    toc = "".join(f'<li><a href="#{n}">{n}</a></li>' for n in names)
    parts = ["<h1>py_vision_free API reference</h1>",
             "<p>Generated from the docstrings by <code>tools/make_docs.py</code>. The public "
             "API: every module of <code>py_vision_free</code> "
             "whose dotted name has no part starting with <code>_</code>, and in it every "
             "name without a leading underscore that the module defines.</p>",
             f'<nav class="toc"><ul>{toc}</ul></nav>']
    for name in names:
        text = pages[f"{name}.md"].split("\n---\n")[0]  # drop the "generated" footer
        text = text.split("\n", 1)[1]  # the page's own "# name" becomes the section heading
        parts.append(f'<section class="module" id="{name}"><h1>{name}</h1>\n'
                     f"{markdown(text, link, name + '-')}\n</section>")
    return page("py_vision_free API reference", "\n".join(parts))


def find_browser() -> str | None:
    """Edge or Chrome for headless printing, or None."""
    env = os.environ.get("PY_VISION_FREE_BROWSER")
    if env:
        return env
    for name in ("msedge", "microsoft-edge", "google-chrome", "chrome", "chromium",
                 "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    folders = [os.environ.get(k, "") for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    candidates = [Path(f) / "Microsoft/Edge/Application/msedge.exe" for f in folders if f]
    candidates += [Path(f) / "Google/Chrome/Application/chrome.exe" for f in folders if f]
    candidates += [Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                   Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    return next((str(c) for c in candidates if c.is_file()), None)


def print_pdf(browser: str, source: Path, target: Path) -> None:
    """Print ``source`` (an HTML file) to ``target`` with the browser in headless mode."""
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([browser, "--headless", "--disable-gpu", "--no-first-run",
                        f"--user-data-dir={profile}", "--no-pdf-header-footer",
                        f"--print-to-pdf={target}", source.resolve().as_uri()],
                       check=True, capture_output=True, timeout=300, stdin=subprocess.DEVNULL)
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError(f"the browser wrote no PDF: {target}")


def build() -> dict[str, str]:
    """Both HTML pages as {file name: text}."""
    pages = make_api_docs.build()
    return {"user-guide.html": guide_html(), "api-reference.html": reference_html(pages)}


def main(argv: list[str]) -> int:
    if "--check" in argv:
        status = make_api_docs.main(["--check"])
        stale = [name for name, text in build().items()
                 if not (HTML_DIR / name).is_file()
                 or (HTML_DIR / name).read_text(encoding="utf-8") != text]
        for name in stale:
            print(f"stale or missing: docs/html/{name}")
        if status or stale:
            print("run: python tools/make_docs.py")
            return 1
        print("docs/html: up to date")
        return 0
    make_api_docs.main([])
    HTML_DIR.mkdir(parents=True, exist_ok=True)
    pages = build()
    for name, text in pages.items():
        (HTML_DIR / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"docs/html: wrote {len(pages)} pages")
    if "--no-pdf" in argv:
        return 0
    browser = find_browser()
    if browser is None:
        print("no Edge or Chrome found (set PY_VISION_FREE_BROWSER): PDFs skipped")
        return 0
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    for name in pages:
        target = PDF_DIR / name.replace(".html", ".pdf")
        print_pdf(browser, HTML_DIR / name, target)
        print(f"docs/pdf: wrote {target.name} ({target.stat().st_size // 1024} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
