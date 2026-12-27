"""texfree.py -- a judge batch group's lines set without TeX: texpage lays each line's page out as the scan judge's group
document ships it, pdfwrite (the clean-room writer) writes the PDF. judge_batch takes it for the jobs it covers and
compile_group (pdflatex) for the rest.

G1  covers(texts, sizes, pre) holds only where texpage is held against TeX: no extra preamble, every line at 10 pt,
    every line accepted by texpage (texline, latexmath). A line it cannot set makes the whole job pdflatex's
G2  compile_group's contract for what it covers: (pdf, [(failed, dropped, first page)]), the fonts' page first, job j's
    line i on page first + i + 1; nothing fails and nothing is dropped, because texpage accepts only what TeX sets
G3  no state between calls but pdfwrite's caches of the TeX tree (kpsewhich, pdftex.map), paid once per process
"""
from __future__ import annotations

import os

from . import pdfwrite as W
from . import texpage as P
from .texmath import Unsupported


def _pages(texts: list) -> list:
    from .judge import latex_text                    # judge imports this module's callers; latex_text is its own
    return [P.page(latex_text(t)) for t in texts]


def covers(texts: list, sizes: list, pre: str) -> bool:
    """G1: the job's lines are all ones texpage sets as TeX does"""
    if pre or not texts or any(s != 10.0 for s in sizes):
        return False
    try:
        _pages(texts)
    except Unsupported:
        return False
    return True


def compile_group(jobs: list, pre: str, wd: str) -> tuple:
    """G2: the jobs' lines in one PDF, as judge.compile_group returns them"""
    from .judge import TexErrors
    if pre:
        raise ValueError("texfree sets no preamble")
    pages, got, first = [], [], 1
    for texts, sizes in jobs:
        pages += _pages(texts)
        got.append((TexErrors(), set(), first))
        first += len(texts)
    log, pdf = os.path.join(wd, "lines.log"), os.path.join(wd, "lines.pdf")
    with open(log, "w", encoding="latin-1") as fh:
        fh.write(P.log_text(pages))
    W.write(W.parse(log), pdf)
    return pdf, got
