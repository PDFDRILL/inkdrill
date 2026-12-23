"""`inkcmp-judge --rects RECTS.tsv --work DIR`: one residual per rectangle of a page (T-0158).

Input, one row per rectangle, tab-separated, `#` lines skipped:

    source  doc  page  obj_id  x0  y0  x1  y1  latex  pdf  [packages  [alphabets  [macros  [class  [exclude]]]]]

The box is in PDF points in the page's CropBox frame, y down from the top (MathPix's and the board's frame). `latex`
is the reader's LaTeX for the rectangle. Without math delimiters it is set as display maths (`\\[ ... \\]`), with
them as written. The LaTeX is one line: an exporter writes a tab or a newline in it as a space (no escapes are
decoded: LaTeX is full of `\\t`, `\\to`, `\\theta`).

`packages`, optional: a comma list of the author's maths packages, loaded as `\\usepackage{...}` after the judge's own
preamble (amsmath, amssymb, amsfonts, mathrsfs, the page font's family). Only the packages in PACKAGES are taken, none
that chooses a face: the page's fonts decide the face. A row naming another is status ERROR. A package that changes
the glyphs (bm) is still compared by ink, so a wrong set fails rather than passes (eqlists-37, 2026-12-06: 690 of
1,771 NOT_COMPILED author candidates failed only on an author package).
A row the packages make NOT_COMPILED is judged again without them (retry). Six of them (USED_BY: accents, array,
ifthen, relsize, bigstrut, nicefrac) are loaded only for a formula that uses one of their commands; any other formula
is set as if the column did not name them.

`alphabets`, optional: the author's `\\DeclareMathAlphabet{\\name}{enc}{family}{series}{shape}` lines (letters and
digits in each argument, nothing else), separated by blanks, after the packages (2103.01507's
`\\DeclareMathAlphabet{\\mathstscr}{LS1}{stixscr}{m}{n}`; drillgroup eq_calibrate.author_alphabets writes them so).
Anything else in the column makes the row ERROR. Its glyphs are compared by ink like any other.

`macros`, optional: the author's definitions the LaTeX uses (\\newcommand, \\def, \\DeclareMathOperator, ...), closed
over the macros they call, in source order (eqlists-37 and the coordinator, drillgroup 0356fd0e: 167 rectangles were
NOT_COMPILED on "Undefined control sequence", 5 of a sample of 10 on author macros such as 1503.00301's \\abs with
\\@ifstar). Set after the alphabets inside \\makeatletter ... \\makeatother. The cell is one line, as `latex` is: an
exporter writes a newline as a space, so it holds no % comment (an escaped \\% is kept); and nothing that reads or
writes a file or loads a package (MACRO_REFUSED). Either makes the row ERROR. A row the macros make NOT_COMPILED (a
name the judge's preamble already defines) is judged again without packages, alphabets and macros, as for packages.

`class`, optional: the author's \\documentclass, "amsart" or "[12pt]{revtex4-2}". The reading is set in it (standalone's
class=), since a class sets maths layout no preamble line shows: amsart's \\lineskiplimit=1pt put 2409.02789v2 p6's
\\tiny align* rows 12.79 bp apart against article's 12.29, 44 subscripts out of place (coordinator, 2026-12-08). A class
not in CLASSES (one that loads fonts fights the judge's own: acmart), one TeX Live does not have, or one the
row does not compile in, leaves it in article (with its packages, then without):
`class_used` in rects.out.tsv says which. `letters_unnamed` counts the paired page letters no glyph name confirms:
another letter read for one is held to the looser THRESHOLD (judge.twin_strict). `drawn` there says what of a drawing
was compared (`drawn`): a residual of 0 covers the whole drawing only where its "other" counts are 0/0, or it is
empty. `tex_errors` (last) holds the LaTeX errors of the compile that set the
reading, " | "-joined (`tex_errors`), empty where it compiled clean.

`exclude`, optional: boxes of page glyphs to leave out, "x0,y0,x1,y1;x0,y0,x1,y1;..." in the frame of the rectangle's
own columns: a printed equation number the reading does not hold (eqlists and the coordinator, 2026-12-12). A box may
end in ":paired" (eqlists' mark for a glyph that had paired); it is left out all the same. A page glyph whose centre
lies in a box is in no count and no denominator. The reading's own \\tag is left out with it only where it says the
same as those glyphs; another number stays and is counted. Nothing is left out that no box names. `excluded`
(rects.out.tsv) records it: the number of glyphs left out of the number of boxes, the glyphs' boxes in pt, and
the reading's tag where that went too. Any other text in the cell makes the row ERROR.

Each rectangle is a one-line reading of its page: a lines.json holding one `math` line whose region is the rectangle.
`judge_batch` judges it on the glyph route, the board's judge: the page glyphs whose centre lies in the rectangle
are paired with the rendered LaTeX's glyphs, and `inkcmp glyphs`/`inkcmp rules` (the C core) score each pair and each
rule. A page rule counts when its centre lies in the rectangle; the page's other rules are no line's (`rules_inside`:
alone on its page, the line would otherwise take every rule nearest to it, and one over any glyph of it). All rows that share a preamble are set in one pdflatex run.

The residual is the board's, over one rectangle:

    (glyph findings + unpaired page glyphs + unpaired rendered glyphs + rules missing + rules invented)
      / (page glyphs in the rectangle + page rules in it)

A page glyph is in the rectangle when its centre is (the judge's line ownership). A pair the judge could not score (no
outline on the reading's side) counts as unpaired, as on the board.

A style finding (bold or italic lost, sa != sb) is not in it, as on the board. A glyph in a face TeX cannot set
(unmeasurable) has no shape finding and stays in the denominator (the board's rule as of 2026-11-22, CONTRACT). A rectangle whose LaTeX does not compile
is status NOT_COMPILED with no residual; a rectangle holding no page glyph is NO_TEXT.

Output: <DIR>/rects.out.tsv, the input's first nine columns with the box, then status, residual, the counts, the crop
(a 200-dpi PNG of the page's rectangle, <DIR>/crops/<n>.png) and the row's judge output (<DIR>/r<n>/judge.out).
"""
from __future__ import annotations

import json
import os
import re
import subprocess

from . import judge
from . import tool

COLS = ("source", "doc", "page", "obj_id", "x0", "y0", "x1", "y1", "latex", "pdf")
OPTIONAL = ("packages", "alphabets", "macros", "class", "exclude")
#: the class cell: the author's \\documentclass name with its options, "amsart" or "[12pt]{revtex4-2}"
CLASS = re.compile(r"(?:\[([A-Za-z0-9=.,-]*)\])?\{?([A-Za-z0-9-]+)\}?")
#: the classes a reading is set in: those that set maths layout and load no fonts. acmart loads newtxmath beside the
#: judge's own font preamble ("\\Bbbk already defined", yet a PDF: 2107.03771's row 0.0000 in article, 0.0465 in
#: acmart) and beamer sets its own fonts (2409.02789v2 p6: 0.6861); both compile, so no retry catches them. revtex is
#: set as article with its lengths (judge.CLASS_LAYOUT): the class itself never ends a line box
CLASSES = ("amsart", "amsbook", "amsproc", "revtex4", "revtex4-1", "revtex4-2")
#: the author packages a row may load: maths macros and environments, never a font package
PACKAGES = ("bm", "xspace", "tensor", "graphicx", "xy", "bbm", "physics", "cancel", "mathtools", "slashed", "siunitx",
            "tikz-cd", "breqn", "blkarray", "mathrsfs", "dsfont", "stmaryrd", "xcolor",
            "commath",                                   # \dif \norm \abs \od \pd (1611.03955: 40 rectangles)
            "euscript",                                  # \EuScript (arxiv.2103.01507, eqlists-37)
            "scalerel",                                  # \scalerel* in an operator (arxiv.2012.15581, eqlists-37)
            "accents", "array", "ifthen", "relsize", "bigstrut", "nicefrac")     # only where used: `uses`
#: the packages loaded only for a formula that uses one of their commands (eqlists-26, 2026-12-13): array and accents
#: set anew what LaTeX has itself (every array's struts, every \hat), so beside a formula that needs neither they could
#: move it. accents and array have more cases in `uses`
USED_BY = {"accents": r"\\(?:accentset|underaccent|undertilde)(?![A-Za-z])", "array": r"\\bigstrut(?![A-Za-z])",
           "ifthen": r"\\ifthenelse(?![A-Za-z])", "relsize": r"\\(?:math)?(?:larger|smaller)(?![A-Za-z])|\\relsize(?![A-Za-z])",
           "bigstrut": r"\\bigstrut(?![A-Za-z])", "nicefrac": r"\\nicefrac(?![A-Za-z])"}
ACCENT = r"\\(?:hat|widehat|check|widecheck|tilde|widetilde|acute|grave|dot|ddot|breve|bar|vec|mathring)(?![A-Za-z])"
#: what a macros cell may not hold: file access, a shell, a package or a document boundary
MACRO_REFUSED = re.compile(r"\\(?:write|immediate|openout|openin|read|input|include|InputIfFileExists|"
                           r"usepackage|RequirePackage|documentclass|special|pdfobj|pdffile|directlua)(?![A-Za-z])"
                           r"|\\(?:begin|end)\s*\{document\}")
#: one author alphabet declaration, normalised (drillgroup eq_calibrate.ALPHABET's form)
ALPHABET = re.compile(r"\\DeclareMathAlphabet\{\\[A-Za-z]+\}(?:\{[A-Za-z0-9]+\}){4}")
OUT_COLS = ("source", "doc", "page", "obj_id", "x0", "y0", "x1", "y1", "status", "residual", "glyph", "unpaired_A",
            "unpaired_B", "rules_missing", "rules_invented", "a_glyphs", "rules_a", "unmeasurable", "style", "crop",
            "judge_out", "class_used", "letters_unnamed", "drawn", "excluded",
            "strokes_missing", "strokes_invented", "strokes_a", "tex_errors")
DELIMITED = re.compile(r"^\s*(?:\$|\\\[|\\\(|\\begin\{(?:equation|align|gather|multline|eqnarray|displaymath)\*?\})")
CROP_DPI = 200


def read_rows(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            f = line.split("\t")
            if f[0] == "source" and f[3] == "obj_id":
                continue                                   # a header row
            if not len(COLS) <= len(f) <= len(COLS) + len(OPTIONAL):
                raise ValueError(f"{path}:{n}: {len(f)} columns, want {len(COLS)} ({' '.join(COLS)}) "
                                 f"or {len(COLS) + len(OPTIONAL)} (+ {' '.join(OPTIONAL)})")
            rows.append(dict(dict.fromkeys(OPTIONAL, ""), **dict(zip(COLS + OPTIONAL, f))))
    return rows


def exclusions(r: dict) -> list:
    """the row's exclude cell as boxes in pt; ValueError for anything else"""
    out = []
    for part in filter(None, (p.strip() for p in r.get("exclude", "").split(";"))):
        try:
            x0, y0, x1, y1 = (float(v) for v in re.sub(r":paired$", "", part).split(","))
        except ValueError:
            raise ValueError("exclude: not a box x0,y0,x1,y1: %s" % part) from None
        if not (0 <= x0 < x1 < 1e5 and 0 <= y0 < y1 < 1e5):
            raise ValueError("exclude: an empty box or one off the page: %s" % part)
        out.append((x0, y0, x1, y1))
    return out


def excluded(judge_out: str, boxes: list) -> str:
    """what the exclude cell took out, from judge.out's X lines: "4 of 4 x0,y0,x1,y1;... \\tag{22}"; "" for no cell"""
    if not boxes:
        return ""
    a, b = [], []
    with open(judge_out, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            f = ln.split()
            if ln.startswith("X ") and f[2] == "A":
                a.append(",".join("%.2f" % (int(v) / judge.S) for v in f[-4:]))
            elif ln.startswith("X ") and f[2] == "B":
                b.append(" " + " ".join(f[3:]))
    return "%d of %d %s%s" % (len(a), len(boxes), ";".join(a), "".join(b))


def reading(r: dict) -> dict:
    """the one-line lines.json of a rectangle: its page at 400 dpi, the rectangle as the line's region"""
    pno = int(r["page"])
    w, h = judge.page_size(r["pdf"], pno)
    s = judge.S
    x0, y0, x1, y1 = (float(r[k]) for k in ("x0", "y0", "x1", "y1"))
    tex = r["latex"].strip()
    text = tex if DELIMITED.match(tex) else "\\[\n" + tex + "\n\\]"
    line = {"type": "math", "id": r["obj_id"], "text": text,
            "region": {"top_left_x": x0 * s, "top_left_y": y0 * s, "width": (x1 - x0) * s, "height": (y1 - y0) * s}}
    if r.get("exclude", "").strip():
        line["exclude"] = [[v * s for v in q] for q in exclusions(r)]
    return {"pages": [{"page": pno, "page_width": round(w * s), "page_height": round(h * s), "lines": [line]}]}


def group(t: str, i: int) -> str:
    """what the brace group opening at t[i] holds; "" where none opens there or none closes it"""
    depth = 0
    for m in re.compile(r"\\.|[{}]", re.S).finditer(t, i):
        if depth == 0 and (m.start() != i or m[0] != "{"):
            return ""
        depth += {"{": 1, "}": -1}.get(m[0], 0)
        if depth == 0:
            return t[i + 1:m.start()]
    return ""


def uses(name: str, t: str) -> bool:
    """whether the formula `t` (with its macros) uses a command of the package `name`, one of USED_BY"""
    if re.search(USED_BY[name], t):
        return True
    if name == "accents":       # LaTeX's own accent over \smash or a phantom with a second accent in it
        return any(re.search(r"\\(?:smash|[hv]?phantom)(?![A-Za-z])", g) and re.search(ACCENT, g)
                   for g in (group(t, m.end()) for m in re.finditer(ACCENT + r"\s*", t)))
    if name == "array":         # a column specification only array.sty reads
        return any(re.search(r"[><!mb]\s*\{", group(t, m.end()))
                   for m in re.finditer(r"\\begin\s*\{(?:array|tabular)\}\s*(?:\[[^\]]*\]\s*)?", t))
    return False


def packages(r: dict) -> str:
    """the row's author packages, alphabets and macros as preamble lines, in its order, each once; ValueError for a
    package not in PACKAGES, an alphabet column that is not ALPHABET lines, or a macros cell with a comment or a
    refused command"""
    names = list(dict.fromkeys(p.strip() for p in r.get("packages", "").split(",") if p.strip()))
    bad = [p for p in names if p not in PACKAGES]
    if bad:
        raise ValueError("package %s not in rects.PACKAGES" % ",".join(bad))
    t = r.get("latex", "") + " " + r.get("macros", "")
    names = [p for p in names if p not in USED_BY or uses(p, t)]
    alpha = r.get("alphabets", "").split()
    bad = [a for a in alpha if not ALPHABET.fullmatch(a)]
    if bad:
        raise ValueError("alphabets: not a \\DeclareMathAlphabet line: %s" % " ".join(bad))
    mac = r.get("macros", "").strip()
    if re.search(r"(?<!\\)(?:\\\\)*%", mac):
        raise ValueError("macros: a % comment, which would swallow the rest of the one-line cell")
    if MACRO_REFUSED.search(mac):
        raise ValueError("macros: %s is not allowed" % MACRO_REFUSED.search(mac)[0])
    mac = MUSKIP_SET.sub(r"\\\1=\2\\relax ", mac)
    return (doc_class(r) + "".join("\\usepackage{%s}" % p for p in names) + "".join(alphabet(a) for a in dict.fromkeys(alpha))
            + ("\\makeatletter " + mac + "\\makeatother " if mac else ""))


#: \setlength of a maths skip in mu, as eqlists writes the author's layout settings into `macros` (e2e29c5: 2303.13542v1
#: 3/4/5mu, 2410.10147 with plus and minus): set by assignment, since calc's \setlength (physics, mathtools pages)
#: refuses mu ("`m' invalid at this point") and the rest of the preamble fails with it
MUSKIP_SET = re.compile(r"\\setlength\s*\{?\\((?:thin|med|thick)muskip)\}?\s*\{([^{}]*)\}")


def doc_class(r: dict) -> str:
    """the row's class cell as judge.CLASS_MARK's line, first in the extra preamble; "" for none, for one not in
    CLASSES, for one TeX Live does not have, or for a cell it cannot read (the reading is then set in article, and
    class_used says so)"""
    cell = r.get("class", "").strip()
    if not cell:
        return ""
    # LaTeX ignores spaces around an option's comma ("[11pt, reqno, a4paper]{amsart}": eqlists 2602.14075v1). A cell
    # this does not read is set in article like any class not applied, and never fails its row: only an AMS class's
    # options reach TeX, and the author's may hold anything ("[1p,sort&compress]{elsarticle}": 1411.5002, 21 rows)
    m = CLASS.fullmatch(re.sub(r"\s*([,\[\]{}])\s*", r"\1", cell))
    if not m or m[2] not in CLASSES or not tool.run(["kpsewhich", m[2] + ".cls"], capture_output=True,
                                                   text=True).stdout.strip():
        return ""
    return "%%class [%s]{%s}\n" % (m[1] or "", m[2])


def drawn(c: dict) -> str:
    """what of the rectangle's drawing was compared: "arrows P/R other P/R", page and reading: its horizontal arrows,
    which are compared, and its other paths, which are not (`judge.uncompared`). "" where neither side draws"""
    n = [c.get(k, 0) for k in ("arrows_a", "arrows_b", "drawn_other_a", "drawn_other_b")]
    return "arrows %d/%d other %d/%d" % tuple(n) if any(n) else ""


def tex_errors(judge_out: str) -> str:
    """the LaTeX errors of the compile that set the row's reading (judge.out's TEXERR lines, `judge.TexErrors`), joined
    with " | "; "" where it compiled clean or never ran. A row set through an error booked to no line reads OK with
    them, and a re-run cannot say afterwards what that compile met (eqlists 2002.06055 p230)"""
    try:
        with open(judge_out, encoding="utf-8", errors="replace") as fh:
            got = [ln[7:].rstrip("\n").replace("\t", " ") for ln in fh if ln.startswith("TEXERR ")]
    except OSError:
        return ""
    return " | ".join(got)


def class_used(extra: str) -> str:
    """the class a judgement was set in: the one its extra preamble names, else article"""
    m = judge.CLASS_MARK.search(extra or "")
    return m[2] if m else "article"


def alphabet(line: str) -> str:
    """an ALPHABET line, its encoding declared first where LaTeX does not know it (2103.01507 declares LS1 itself:
    \\DeclareFontEncoding{LS1}{}{} \\DeclareFontSubstitution{LS1}{stix}{m}{n})"""
    enc, fam, ser, shp = re.findall(r"\{([A-Za-z0-9]+)\}", line)
    return ("\\ifcsname T@%s\\endcsname\\else\\DeclareFontEncoding{%s}{}{}\\DeclareFontSubstitution{%s}{%s}{%s}{%s}\\fi"
            % (enc, enc, enc, fam, ser, shp)) + line


def counts(out: str) -> dict:
    """JUDGE1's counts and STATUS from one row's judge.out"""
    c, status = {}, ""
    for l in out.splitlines():
        if l.startswith("JUDGE1 "):
            p = l.split()[1:]
            c = {p[i]: int(p[i + 1]) for i in range(0, len(p) - 1, 2)}
        elif l.startswith("STATUS "):
            status = l.split()[1]
    return c, status


def rect_glyphs(c: dict) -> int:
    """the page glyphs in the rectangle: those of its one line, paired (judged or without an outline on the reading's
    side) or not. JUDGE1's a_glyphs is the whole page's."""
    return c.get("glyphs", 0) + c.get("no_outline", 0) + c.get("unpaired_A", 0)


def residual(c: dict, status: str) -> tuple[str, str]:
    """(status, residual) by the board's definition (module docstring)"""
    if not c:
        return "ERROR", ""
    if c.get("not_compiled"):
        return "NOT_COMPILED", ""
    page = rect_glyphs(c)
    den = page + c.get("rules_a", 0) + c.get("strokes_a", 0)               # unmeasurable glyphs stay: their presence is measured
    if not page or den <= 0:
        return "NO_TEXT", ""
    num = (c.get("glyph", 0) + page - c.get("glyphs", 0) + c.get("unpaired_B", 0)
           + c.get("rules_missing", 0) + c.get("rules_invented", 0)
           + c.get("strokes_missing", 0) + c.get("strokes_invented", 0))
    return status or "OK", "%.4f" % (num / den)


def crop(r: dict, path: str) -> None:
    x0, y0, x1, y1 = (float(r[k]) for k in ("x0", "y0", "x1", "y1"))
    k = CROP_DPI / 72
    X, Y = int(x0 * k), int(y0 * k)
    tool.run(["pdftoppm", "-png", "-singlefile", "-r", str(CROP_DPI), "-f", r["page"], "-l", r["page"],
                    "-x", str(X), "-y", str(Y), "-W", str(max(1, int(x1 * k + 1) - X)),
                    "-H", str(max(1, int(y1 * k + 1) - Y)), r["pdf"], path[:-4]], check=True, capture_output=True)


def retry(jobs: list, wd: str) -> dict:
    """The author's packages add to the judge's setup and never take from it: a row they make NOT_COMPILED is judged
    again without them, and that judgement stands where it compiles. Its judge.out names the packages' error, and the
    first judgement stays beside it as judge.packages.out. (eqlists 1901.06950 p6: mathtools v1.31 stops
    `&\\operatorname*{..}` at the start of an aligned cell with "Missing control sequence inserted"; 8 rows ink-exact
    without the column were NOT_COMPILED with it.) The author's class goes first, alone: a row it makes NOT_COMPILED
    is judged in article with its packages; then its packages are dropped with the class kept; then both. Returns each
    work dir's extra preamble as judged."""
    used = {j[3]: j[5] for j in jobs}
    strip = lambda x: judge.CLASS_MARK.sub("", x).lstrip("\n")
    keep = lambda x: (lambda m: m[0] + "\n" if m else "")(judge.CLASS_MARK.search(x))
    # the packages go with the class kept: a row its packages break is no reason to lose the class (eqlists
    # 1407.4737 p19: mathtools stopped an aligned's \Leftrightarrow cell, and the row came back in article); then
    # both, where the class alone was not the fault
    for tag, cut in (("class", lambda x: strip(x) if judge.CLASS_MARK.search(x) else None),
                     ("packages", lambda x: keep(x) if strip(x) else None),
                     ("class-and-packages", lambda x: "" if keep(x) and strip(x) else None)):
        again = []
        for j in jobs:
            jo, x = os.path.join(j[3], "judge.out"), used[j[3]]
            if cut(x) is not None and os.path.exists(jo) and \
                    counts(open(jo, encoding="utf-8", errors="replace").read())[0].get("not_compiled"):
                os.replace(jo, os.path.join(j[3], "judge.%s.out" % tag))
                again.append(j[:5] + (cut(x),))
        if not again:
            continue
        judge.judge_batch(again, route="glyph", bwd=os.path.join(wd, "batch-no-" + tag), rules_inside=True)
        for j in again:
            jo, jp = os.path.join(j[3], "judge.out"), os.path.join(j[3], "judge.%s.out" % tag)
            first = open(jp, encoding="utf-8", errors="replace").read()
            bare = open(jo, encoding="utf-8", errors="replace").read() if os.path.exists(jo) else ""
            if not counts(bare)[0] or counts(bare)[0].get("not_compiled"):
                os.replace(jp, jo)                 # no better without them: the first judgement stands
                continue
            used[j[3]] = j[5]
            err = next((l.split(None, 3)[3] for l in first.splitlines() if l.startswith("N ") and " NOT_COMPILED " in l
                        and len(l.split(None, 3)) > 3), "")
            with open(jo, "w", encoding="utf-8") as fh:
                fh.write("# judged without the author's %s, which made it NOT_COMPILED: %s\n" % (tag, err) + bare)
    return used


def judge_rects(rects: str, wd: str) -> list[dict]:
    rows = read_rows(rects)
    os.makedirs(os.path.join(wd, "crops"), exist_ok=True)
    jobs, bad = [], {}
    for n, r in enumerate(rows):
        rw = os.path.join(wd, "r%d" % n)
        os.makedirs(rw, exist_ok=True)
        lj = os.path.join(rw, "reading.lines.json")
        try:
            doc, extra = reading(r), packages(r)
        except (OSError, ValueError, subprocess.CalledProcessError, TypeError, tool.ToolDied) as e:   # its page cannot be read: this
            bad[n] = "%s: %s" % (type(e).__name__, e)                                   # row fails, the others run
            continue
        with open(lj, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False)
        jobs.append((r["pdf"], int(r["page"]), lj, rw, None, extra))
    if jobs:
        judge.judge_batch(jobs, route="glyph", bwd=os.path.join(wd, "batch"), rules_inside=True)
        used = retry(jobs, wd)
    else:
        used = {}
    out = []
    for n, r in enumerate(rows):
        jo = os.path.join(wd, "r%d" % n, "judge.out")
        if n in bad:
            with open(jo, "w", encoding="utf-8") as fh:
                fh.write("ERROR " + bad[n] + "\n")
        c, status = counts(open(jo, encoding="utf-8", errors="replace").read() if os.path.exists(jo) else "")
        st, res = residual(c, status)
        cp = os.path.join(wd, "crops", "%d.png" % n)
        try:
            crop(r, cp)
        except (OSError, subprocess.CalledProcessError, tool.ToolDied):
            cp = ""
        out.append(dict({k: r[k] for k in COLS[:8]}, status=st, residual=res, glyph=c.get("glyph", ""),
                        unpaired_A=c.get("unpaired_A", ""), unpaired_B=c.get("unpaired_B", ""),
                        rules_missing=c.get("rules_missing", ""), rules_invented=c.get("rules_invented", ""),
                        a_glyphs=rect_glyphs(c) if c else "", rules_a=c.get("rules_a", ""),
                        unmeasurable=c.get("unmeasurable", ""), style=c.get("style", ""), crop=cp, judge_out=jo,
                        class_used=class_used(used.get(os.path.join(wd, "r%d" % n), "")),
                        letters_unnamed=c.get("letters_unnamed", ""), drawn=drawn(c) if c else "",
                        **{k: c.get(k, "") for k in ("strokes_missing", "strokes_invented", "strokes_a")},
                        tex_errors=tex_errors(jo),
                        excluded="" if n in bad or not os.path.exists(jo) else excluded(jo, exclusions(r))))
    with open(os.path.join(wd, "rects.out.tsv"), "w", encoding="utf-8") as fh:
        fh.write("\t".join(OUT_COLS) + "\n")
        for o in out:
            fh.write("\t".join(str(o[k]) for k in OUT_COLS) + "\n")
    return out
