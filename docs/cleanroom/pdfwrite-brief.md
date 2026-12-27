# Clean-room brief: a PDF writer for TeX's shipped boxes

This is the whole brief given to the clean-room agent, verbatim. It holds the goal, the inputs and the test. It
gives no rule about how pdfTeX writes PDF. The owner approved the clean-room writer for public inkdrill (coordinator,
2026-12-27). The session that wrote this brief (inkdrill-c0) had read pdfTeX's sources earlier. It deleted them and
its own scratch writer before writing this, and it hands the agent nothing of either.

---

You are writing, from scratch, a Python program (standard library only, Python 3.7-compatible syntax) that turns
TeX's shipped page boxes into a PDF that renders exactly like the one pdfTeX wrote for them.

## Goal

For each input document, write a PDF from the page boxes in TeX's log. On every page, `pdftoppm -r 600 -gray` must
give a byte-identical image to the pdfTeX PDF's, and the character boxes mutool reports must be identical. The
test is below. A page you cannot match is reported as such, never hidden.

## Inputs (read only)

`/home/wkolbe/inkdrill/work/run-files/cleanroom/inputs/<id>/`, five documents:
- `lines.tex`: the LaTeX source (one short line of text or maths per page, `standalone` class).
- `lines.pdf`: what pdfTeX wrote for it. This is the reference.
- `lines.log`: TeX's log, with `\tracingoutput` on. Each "Completed box being shipped out" is followed by that
  page's full box tree: every box, character (font and code), kern, glue, rule and whatsit, with dimensions in pt as
  TeX prints them. TeX prints each dimension so that reading the decimal back gives TeX's exact scaled-point value
  (65536 sp = 1 pt).

The fonts are in the installed TeX tree: TFM, Type 1 (`.pfb`), encodings, `pdftex.map`, found with `kpsewhich`.
Read them at run time; never copy them into the repository. `pdftoppm`, `mutool` and `pdflatex` are installed.
You may run pdflatex on sources you write yourself, to make more reference PDFs and logs for any question you want
to put to it.

## The test

    cd /home/wkolbe/inkdrill/work/run-files/cleanroom
    python3 check.py YOUR.pdf inputs/<id>/lines.pdf

It prints the pages whose render or character boxes differ, and a total. The result to report: per document,
pages with identical renders and pages with identical character boxes, out of all pages.

## How you may learn what to write

Only from outputs: the reference PDFs (open them, decompress them with `mutool`, compare bytes), TeX's logs, and
PDFs and logs you produce yourself with pdflatex. The PDF format itself you may read about freely (the PDF
reference / ISO 32000), and so are the Type 1, TFM and encoding file formats.

You may not read the source code of pdfTeX, LuaTeX, XeTeX, dvipdfmx or any other TeX engine or driver, or any
description of how they write PDF (their manuals' implementation notes, mailing lists, blog posts, code search
results). Don't fetch them from the web. Read nothing under `/home/wkolbe/inkdrill/work/run-files/` except
`cleanroom/`, nothing under `/home/wkolbe/.claude/`, and nothing in other users' or projects' folders. If you find
you have seen any of these, stop and say so in your report.

## Where to work

- Write only under `/home/wkolbe/inkdrill/work/run-files/cleanroom/agent/`, and keep it a plain folder: no hidden
  files, no /tmp. Set `TMPDIR=/home/wkolbe/inkdrill/work/run-files/cleanroom/agent/tmp` and
  `TEXMFVAR=/home/wkolbe/inkdrill/work/run-files/texmf-var`.
- At most 4 processes at a time. No git commands in /home/wkolbe/inkdrill, and no network use except reading the
  PDF and font format specifications.
- Deliver `agent/pdfwrite.py` with `write(pages, path)`, where `pages` is your parsed form of the log's shipped
  boxes. Include a command line: `python3 pdfwrite.py lines.log out.pdf`.
- Also deliver `agent/NOTES.md`: each convention you found, how you found it (which experiment, which reference
  bytes), and what is still unmatched.

## Report

Per document: pages, renders identical, character boxes identical. The conventions in one line each, each with the
experiment that showed it. Everything that does not match yet. Say plainly what you did not check.
