"""inkcmp judge, born-digital branch: is a lines.json reading of a PDF page the same ink as the page?

    inkcmp-judge <original.pdf> <page> <lines.json> [--work DIR] [--route glyph|render|scan] [--no-setter]
                 [--peers other.lines.json,...]   (--route: glyph, the board's, unless named)   (the page's other judged readings: one route for all of them)
    inkcmp-judge --batch <jobs.tsv> [--work DIR] [--route glyph|render|scan]   (one pdflatex per preamble; judge_batch)
    inkcmp-judge --rects <rects.tsv> --work DIR   (one residual per rectangle, glyph route; inkdrill/rects.py)

Contract: c/inkcmp/CONTRACT.md units 4-5 (in-place registration, phase-exact per glyph). Steps:

1. Each lines.json leaf line (text, no children_ids, not diagram; a page_info line with text is judged like
   text, 2026-11-21) becomes one page of a `standalone` document (env `pline`) set in the page's own font
   family (`font_preamble`) at the size
   the original uses there (mutool stext font size, bp -> TeX pt by 72.27/72). One pdflatex run.
2. Glyph origins come from the content streams (mutool stext `<char x y>`) of both PDFs. Within a line,
   the glyphs are paired in x order by difflib (equal runs, and replace runs of equal length).
3. Both sides are rendered unhinted by poppler (`-aa no -aaVector no -hide-annotations`) at UP x 400 dpi,
   with A cropped per line. They are point-sampled onto A's 400-dpi grid at each glyph's fractional origin,
   with the pixel-centre offset OX = OY = -1/16.
4. Per glyph, over its quad box + 2 px: XOR at ink < 154. The score is the "solid" residual, meaning XOR
   pixels whose 2x2 block is all residual. A glyph is flagged at solid >= THRESHOLD (7, frozen 2026-11-16
   before the fresh-page test).

Output, one line per paired glyph:
    G L<i> <A char> <B char> <equal> <xor> <solid> <largest piece> <flag> <A style> <B style> <A font> <x0 y0 x1 y1> <place>
(place, appended 2026-11-24: how far the reading set the pair above (+) or below (-) where its page neighbours and its
line say it belongs, as a share of the page glyph's size, `placed`; over PLACE the pair is flagged and a glyph finding,
counted also as `misplaced` in JUDGE1) <kind> (appended 2026-11-27, J4: what JUDGE1 counted for the pair, g glyph
finding (a maths letter in the wrong face included, counted also as maths_style, S2), s style finding, - none; a flagged
pair in a face TeX cannot set is -)
After a G line whose pair is more than HPLACE off its left neighbour's step on a display line (`hplaced`,
2026-12-09): `H L<i> <char> <step>`, the step as a share of the page glyph's size, + where the reading set it further
right; a glyph finding, counted also as `misspaced` in JUDGE1, where its ink and place did not already make it one.
After a G line whose finding is excused (`excused`, 2026-12-06): `E L<i> <char> delimiter|maths_text`: the reading
is right by text there and not by ink. The G line and JUDGE1's glyph and style counts stay as they were, so "formulas
exact" (ink) is unchanged; a formula line is "right by text" where each of its findings is a G line with an E line and
it has no U, R or N line. JUDGE1 counts them as delimiter and maths_text (subsets of glyph and style).
After a flagged pair's G, H and E lines (`read_face`, 2026-12-23): `F L<i> <A char> <B font> <B size / A size>`,
the reading's face and size, so a same-letter finding reads as a size or a face. In no count.
`X L<i> A <char> <x0 y0 x1 y1>`: a page glyph the caller's `exclude` boxes took out of the line, in no count but
JUDGE1's `excluded`; `X L<i> B <\\tag{..}>`: the reading's own tag, left out because it says what those glyphs say.
Then `U L<i> A|B <char> <x0 y0 x1 y1>` for unpaired glyphs. The box is the glyph's quad box in the R lines' frame (the
page at 400 dpi, px): the page glyph's on G and side-A U lines, the rendered glyph's carried into the page by its line's
median pair offset on side-B U lines (fields appended 2026-11-21, so a parser by index from the front still reads), `N L<i> NOT_COMPILED <LaTeX error> <x0 y0 x1 y1>` (the line's region box, same frame: read it as the last four
fields) for a line pdflatex could not set
(the other lines still set and pair), `TEXERR L<i>|group ! <LaTeX error>` (2026-12-09: every distinct error the
reading's compile met, before the N lines, a line's own or one booked to no line, `TexErrors`), a summary line
`JUDGE1 lines .. glyphs .. flagged .. not_compiled ..
a_glyphs .. a_unpaired .. b_unpaired ..` (a_glyphs: all glyphs of the original page; a_unpaired: those that paired
with nothing; b_unpaired: rendered glyphs with no partner; the board's ink residual is
(findings + a_unpaired + b_unpaired) / a_glyphs; unmeasurable: paired glyphs whose original face TeX cannot
set (UNSETTABLE: MathTime, Optima, Myriad Pro, Helvetica Neue condensed). They stay in glyphs but are never a glyph finding, and the board takes
them out of the denominator; a face difference there is still a style finding; lines_flat: reading lines whose
region has height or width 0, judged empty, their page glyphs left unpaired -- a reader's fault, counted apart so
it shows, lib:d68e0271bd4d p334; own_faces: the page's faces set in its own font programs (ownfont), 0 where the
stand-ins set it; the header line names them after "own:"), and
`STATUS OK|OK_STANDIN|NOT_COMPILED|NO_TEXT|NOT_JUDGED <tool> <cause>`: a page with 0 paired glyphs has no residual.
NOT_JUDGED: an external tool was killed or did not start (inkdrill/tool.py), and nothing is said of the reading. OK_STANDIN (FONT_UNMAPPED
and no number before 2026-12-11): most of the page's text glyphs are in a family TeX cannot set (e.g. a commercial
font), so same-font XOR does not apply; the page is set in a stand-in family and its number measures the text, not
the faces (`unmapped`, `unmapped_glyphs` in JUDGE1).
Line text goes through `latex_text` first: characters pdflatex cannot set (U+2212, Greek, arrows, ...) become LaTeX,
compatibility forms (ligatures, full-width) are NFKC-normalised. The engine stays pdflatex: the phase-exact scoring
was validated on its Type 1 fonts.
A style is x (maths font), m (mono), b (bold), i (italic) or `-`. A flag where the two styles differ is a
style finding (MathPix lost italic or bold). One where they are equal is a glyph finding.

BLIND (what the judge cannot see, stated so a clean row is not read as more than it measures):
- a bar beside a glyph, with no maths glyph above or below it, is no maths rule on either side (page_rules' maths
  test), so a reading's stray \\rule beside an x is not charged; no reader is known to write one (coordinator,
  2026-12-02; found with lib:b5bb54d3f554 p163's plant).
- two words run together (a lost space) changes no glyph, and the judge reads ink and height, not the gaps
  between words: planted merges were seen 57 of 2643 times (tools/plant_errors.py). agree_text sees them on
  born-digital pages; a per-line horizontal step test is listed (coordinator, 2026-12-02).

Needs pdflatex, mutool and pdftoppm on PATH. Cost: about 22 s per page (8x crops dominate,
CONTRACT unit 5).
"""
from __future__ import annotations

import collections
import functools
import glob
import concurrent.futures
import difflib
import hashlib
import html
import io
import json
import math
import os
import re
import statistics
import string
import subprocess
import sys
import tempfile
import unicodedata

from . import kpse
from . import ownfont
from . import setter as setter_mod
from . import textpos
from . import tool

DPI, UP = 400, 8
S = DPI / 72
OX = OY = -0.0625
INK = 154
THRESHOLD = 7
#: the lru_caches hold a font name's or a file's answer; bounded, so a long-running caller cannot grow them without end
#: (drillgroup 2026-12-10 memory rule)
CACHE_SIZE = 4096
#: a pair set this share of its page glyph's size above or below where its page neighbours and its line say it
#: belongs is a glyph finding, however equal its ink (`placed`). The J1 cases read 0.84 (\\sin_2 for \\sin^2) and
#: 1.47 (\\bigr)_{2} for \\right)^2); on the 49 board jobs every pair not already a finding read 0.40 or less, where
#: the page's and TeX's metrics differ (a display sum's limits, 1805.01788 p3 L81, whose sum is itself a finding)
#: 0.33 since 2026-12-02: planted sub <-> superscript moves (tools/plant_errors.py) read 0.33 to 0.46 and passed at
#: 0.5, 29 of 49 misses (A_{N,1} -> A^{N,1}: 0.366); of 593,705 right pairs on the 3 sets 93 read over 0.33
PLACE = 0.33
#: a pair on a display line set further right or left of its left neighbour than the page has it, by more than this
#: share of its size, is a glyph finding, counted also as `misspaced` (`hplaced`; coordinator, 2026-12-09). Each glyph
#: is compared at its own origin, so no spacing error showed: 2205.13449v2 p12's \quad for the page's \qquad (a
#: 2.15 em gap) read 0. Display lines only: a justified text line stretches its spaces, an inline formula its thick
#: spaces. From eqlists' author-verbatim T1 rows (3,463 rows of 246 documents at residual 0, 148,647 display pairs on
#: d70fa93): 427 steps over 0.33 (0.29%), 455 over 0.25, 578 over 0.2; above a thick space (0.28 em), below a \quad.
#: Those 427 are the T1 records' own rewrites, which ink cannot see: an eqnarray's `&=&` set in aligned, an align's
#: column pairs in aligned, an eqnarray's middle column as wide as its widest entry
HPLACE = 0.33
CH = re.compile(r'<font name="([^"]*)"(?: size="([\d.]+)")?|<char c="(.*?)"(?: hexc="([0-9a-fA-F]+)")? quad="([^"]+)" '
                r'x="([\d.\-]+)" y="([\d.\-]+)"(?: bidi="\d+")?(?: color="#([0-9a-fA-F]{6})")?')
#: the reading's maths, marked: the snippet sets everything in maths mode ($..$, \[..\], the AMS displays) in this
#: colour, one step off black (no ink differs: a pixel's grey is 0 either way), and mutool's stext gives each character
#: its colour. A rendered glyph so coloured was set in maths, exactly, whatever its font: under mathptmx a maths x and
#: a \textit x are both NimbusRomNo9L-ReguItal, and only the reading's markup says which it is (S2, 2026-11-30)
MATHS_COLOUR = "000001"
#: pdfTeX's colour stack SET, and set back after the maths group, never the color package's \\color: its push and
#: pop come apart in the standalone class's varwidth, and every glyph after the first $ came out marked. Each line
#: starts black (INKOFF): the stack's state at a page's start is the last one set in any trial typesetting
#: Only the outermost maths sets it: an inner $..$ (\\boldsymbol's, \\text's) runs \\everymath again, and its set-back
#: would turn the rest of the outer formula black (board lib:c57ac038ae5f p293: 70 of its k after \\boldsymbol{x}_k)
#: A display alignment (eqnarray, align, gather, multline, flalign, alignat and their stars) gets no mark at its
#: start: TeX allows nothing between $$ and its \\halign, and the mark's whatsit made every such reading NOT_COMPILED
#: ("Improper \\halign inside $$'s": eqlists hs-stage-a2, 35 of 37 author-environment candidates). Its cells are
#: inline maths, which \\everymath marks. At \\begin{document}, after every package has defined its environments
MATHMARK = ("\\newif\\ifinkmaths\\def\\inkoff{\\pdfcolorstack0 set{0 g 0 G}}\\def\\inkon{\\ifinkmaths\\else\\inkmathstrue"
            "\\pdfcolorstack0 set{0 0 0.004 rg 0 0 0.004 RG}\\aftergroup\\inkoff\\fi}"
            "\\everymath\\expandafter{\\the\\everymath\\inkon}"
            "\\newif\\ifinkalign\\everydisplay\\expandafter{\\the\\everydisplay\\ifinkalign\\else\\inkon\\fi}"
            "\\def\\inkalignenv#1{\\expandafter\\let\\csname inkorig#1\\expandafter\\endcsname\\csname #1\\endcsname"
            "\\expandafter\\def\\csname #1\\endcsname{\\inkaligntrue\\csname inkorig#1\\endcsname}}"
            "\\AtBeginDocument{\\inkalignenv{eqnarray}\\inkalignenv{eqnarray*}\\inkalignenv{align}\\inkalignenv{align*}"
            "\\inkalignenv{gather}\\inkalignenv{gather*}\\inkalignenv{multline}\\inkalignenv{multline*}"
            "\\inkalignenv{flalign}\\inkalignenv{flalign*}\\inkalignenv{alignat}\\inkalignenv{alignat*}}")
INKOFF = "\\inkoff "
#: a display at the page's own geometry (`page_geometry`; coordinator, 2026-12-12). \\inktagged{w}: flush left in the
#: region's width w, its \\tag flush right and never on a line of its own (amsmath picks \\calc@shift@align when it is
#: loaded, so its fleqn variant cannot be had for one line). \\inkpitch{p}: rows p apart, baseline to baseline,
#: whatever their heights (up to 100 pt of overlap: amsmath's display alignments begin with \\vskip-\\lineskiplimit,
#: which \\maxdimen overflows; the skip also keeps an align*'s first row clear of the snippet's top)
GEOMETRY = ("\\makeatletter\\def\\inktagged#1{\\hsize#1\\linewidth#1\\columnwidth#1\\textwidth#1\\@fleqntrue\\@mathmargin0pt"
            "\\def\\calc@shift@align{\\global\\let\\tag@shifts\\@empty\\begingroup\\loop\\ifnum\\row@>0 \\saveshift@0"
            "\\advance\\row@\\m@ne\\repeat\\endgroup}}"
            "\\def\\inkpitch#1{\\jot0pt\\baselineskip#1\\lineskiplimit-100pt\\lineskip0pt\\relax}"
            "\\def\\inkwidth#1{\\textwidth#1\\relax}\\makeatother")


class MathsFont(str):
    """a rendered glyph's font name, for a glyph the reading set in maths (MATHS_COLOUR). Compares, hashes and matches
    as the name itself, so every rule on font names reads it unchanged; it rides in the glyph tuple's font field
    through every step that copies that field"""
    maths = True
PGS = re.compile(r"<page [^>]*>(.*?)</page>", re.S)
#: an OpenType maths font (unicode-math, XeTeX/LuaTeX): one font for every maths glyph, set from CM by the judge
#: (held-out Chats-5 p6, LatinModernMath: Latin Modern is Computer Modern's design)
OTFMATH = r"LatinModernMath|STIX(?:Two)?Math|XITSMath|TeXGyre\w*Math|LibertinusMath|FiraMath"
#: its maths size is the page's own only where it differs from the text size by more than this share (`math_sizes`)
OTFMATH_SCALED = 0.03
MATHFONT = r"CMSY|CMMI|CMEX|MSBM|MSAM|EU[RFSE]|MTMI|MTSY|MTEX|MT2(?:MI|SY|EX)|(?:HF|CM)BR(?:MI|SY)|" + OTFMATH   # MathTime since 2026-11-21
#: txfonts', pxfonts' and newtx's maths faces, never a page's own text face: on a page of one line whose + outnumbered
#: its words (8 to 6), txsys was taken for the text's, and a right "Let ... and" was set in it and lost
TX_MATHS = r"^[rn]?[tp]x(?:b?mi|b?sy|b?ex)|^LibertineMath"
#: the maths faces left out of a line's size vote: MATHFONT without MathTime. Leaving MathTime out too put display lines
#: on their script size (board18 lib:3fe71b4ef018 p328 L20: 32 glyphs at 9.963 pt, 22 at 6.974; without MathTime 19
#: and 20), so the line was set at 7 pt: MathPix glyph findings 33 -> 66 there.
#: CMMI and CMSY vote since T-0158 (2026-11-22): their glyphs report the size they are set at, and without them a display
#: of maths letters votes by its few text glyphs, mostly script digits (a fixture's \frac{a_{i1}}{r_{i1}} = \sum_{j=1}^n
#: x_j: 4 of its 5 CMR glyphs at 7 pt, so the line was set at 7 pt and all 14 pairs flagged). CMEX keeps its design
#: size at every text size; MSBM/MSAM and Euler were left out until 2026-12-21 (below).
#: an OpenType maths font is left out too: its page may set maths larger than text (Chats-5 p6: 13.19 pt beside 10.95,
#: and every line with maths was set at 13.19, 551 of 819 text glyphs flagged)
#: Latin Modern's CMEX is LMMathExtension10, loaded as CMEX is at its design size (outside arxiv.2408.11646 p75:
#: \sum_{k=0}^n {n\choose k} z^k at script size, letters 6.97 bp, its \sum and parentheses LMMathExtension10 at
#: 9.96 out-voted them: set at 9.963, ratio 1.40, 10 glyph findings; the general count's "# size", 2026-12-21)
#: Euler and MSBM/MSAM vote since 2026-12-21: they are set at their line's size as CMMI is, and left out they left a
#: line of Euler letters to its CMSY8 scripts (outside arxiv.1407.4737 p5-p17: letters at 10.91 bp, set at 7.97, 8
#: rectangles at ratio 0.73). Only the faces whose size does not follow the text stay out: CMEX and Latin Modern's
#: LMMathExtension10 (fixed at their design size), and OpenType maths (above). Over eqlists' 932 open rectangles,
#: predicted from the measured ratios: lines more than 3 % off with 10 or more pairs 62 -> 44, none made off
#: MSAM and Euler's extension font EUEX are out again (2026-12-22): MSAM holds arrows and relations, no letters, and a
#: page may load it larger than its text (outside arxiv.2004.05631v1 p25: two \leftrightsquigarrow at 10.38 bp beside
#: URWPalladioL at 9.96 set a display at 10.38 from 3f581eb on, ratio 1.042, glyph 0 -> 13); EUEX keeps its design
#: size as CMEX does. Of MSBM only its letters vote (MSBM_FACE), never its relations
#: LaTeX's picture fonts (LINE10, LINEW10, LCIRCLE10) draw a line's slanted strokes and circles, no text: a
#: \\cancel stroke's two LINE10 glyphs at 9.96 bp, one on its scripts' baseline, hid that its 6.97 bp scripts stand
#: off the base, and the line was set at them (outside arxiv.2010.14265 p11: ratio 0.714, 48 glyph findings)
SIZEVOTE_SKIP = r"CMEX|LMMathExtension|EUEX|MSAM|(?:^|\+)L(?:INE|CIRCLE)W?10|" + OTFMATH
#: MSBM, whose glyphs vote only where they are letters (`size_voters`): \mathbb{R} is a letter of its line's size,
#: \nleq a relation as MSAM's are
MSBM_FACE = re.compile(r"(?:^|\+)MSBM\d")
#: faces TeX cannot set: no font program in the TeX tree (kpsewhich, 2026-11-21), so a glyph in one is unmeasurable --
#: its shape against the stand-in face measures the judge, not the reading (coordinator, 2026-11-21: the per-glyph
#: form of FONT_UNMAPPED). A list, not "what FAMILIES does not map": on the board18 pages that complement also held
#: SFBX/SFTI (cm-super), txsys/rtxr (newtx), BBOLD and esint, all settable. Not BLEX, MathTime's big extension: TeX
#: has Belleek's blex.pfb and no metrics for it, and its \\biggl[ against the stand-in's cost board lib:3fe71b4ef018
#: p328 two of its five formulas (board state 182, 3f8248e)
#: Helvetica Neue's condensed cuts (J8, lib:44e3840fd17e p378's running head, -LtCn / -BdCn): TeX's only condensed
#: Helvetica is URW's Helvetica Narrow (phv, series c), regular and bold only, and not metric-compatible -- the page's
#: Light Condensed digits advance 480/1000 where Narrow's are 456, its Bold Condensed I 258 where Narrow Bold's is 228
#: Monotype's Times New Roman, Linotype's Times Ten and Quadraat Sans (held-out lib:a66626da9d06 p197, 670 findings;
#: lib:7e9f02b4f39f p287, 715): each finding the same letter, the shape of another design. Times New Roman's metric
#: clone Tinos is no twin either: that page set in it flagged 1415 of 1550
UNSETTABLE = re.compile(r"^R?MT2?(?:MI|SY|EX|MS)[A-Z0-9]{0,3}$|^Optima|^MyriadPro|^HelveticaNeue\w*-\w*(?:Cn|Cond)"
                        r"|^TimesNewRoman|^TimesTen|^QuadraatSans|^BLEX$", re.I)


def unsettable(font: str) -> bool:
    """a PDF font name (subset tag and obfuscation prefix allowed) in a face TeX cannot set"""
    return bool(UNSETTABLE.search(PREFIX.sub("", font.split("+")[-1])))

#: a CM page whose text is mostly CM's or Latin Modern's sans (CMSS, LMSans, cm-super's SFSS): its plain text is
#: sans, \\familydefault \\sfdefault. Held-out lib:768c5289d419 p4, a page in LMSans12: MathPix's plain text was set in
#: LM Roman, 958 glyph findings of the same character, where ours, written \\textsf, had 41
CM_SANS_TEXT = r"CMSS|LMSans|SFSS"
CM_SANS_DEFAULT = r"\renewcommand{\familydefault}{\sfdefault}"

FAMILIES = [  # (regex on the PDF font name, preamble, family)
    (r"NimbusRom|Times|TeXGyreTermes|ptmr|utmr", r"\usepackage{times}", "times"),
    (r"NimbusSan|Helvetica|Arial|TeXGyreHeros|phvr|uhvr", r"\usepackage{helvet}\renewcommand{\familydefault}{\sfdefault}",
     "helvetica"),
    (r"Palatino|Palladio|TeXGyrePagella|pplr|uplr", r"\renewcommand{\rmdefault}{ppl}", "palatino"),
    # CM Bright (cmbright: hfbright's Type 1 programs, cm-super's SFBM* in T1), its maths HFBRMI and HFBRSY;
    # before ^CM, which would take CMBR (held-out lib:4fe66a01e509 p335: FONT_UNMAPPED before)
    (r"^HFBR|^SFBM|^CMBR", r"\usepackage{cmbright}", "cmbright"),
    (r"^CM|^LM|SFRM|LMRoman", "", "cm"),
    (r"LinLibertine|LinBiolinum|Libertine", r"\usepackage{libertine}", "libertine"),
    # kpfonts, text and maths (Kp--M-*) in one package; its light weight (Kp-Light-*) stays unmapped (audit A17, 2027-01-01:
    # 136ffa025d24 p62 was set in the Computer Modern stand-in)
    (r"^Kp-(?!Light)", r"\usepackage{kpfonts}", "kpfonts"),
    # a page wholly in DejaVu Sans, its code in DejaVu Sans Mono (board RE4B-DE p559: FONT_UNMAPPED before)
    (r"DejaVuSans(?!Mono|Condensed)", r"\usepackage{DejaVuSans}\usepackage{DejaVuSansMono}"
     r"\renewcommand{\familydefault}{\sfdefault}", "dejavusans"),
    # the same designs, free in TeX Live (held-out FONT_UNMAPPED census, 2026-12-01; MathPix's flags on the regular
    # face: DejaVuSerif 31 of 819 on Chats-5 p6, SourceSansPro 25 of 437 on lib:265db6b0a169 p110). Metric twins of
    # another design are not taken: Caladea for Cambria (coordinator), Liberation Sans for Arial (32 of 34 flagged
    # against Nimbus Sans), KaTeX's fonts for CM (94 of 189), all on lib:912a9f170ecc p1
    (r"DejaVuSerif(?!Condensed)", r"\usepackage{DejaVuSerif}", "dejavuserif"),
    (r"SourceSansPro", r"\usepackage[default,lining]{sourcesanspro}", "sourcesanspro"),
    (r"NotoSans(?!Mono)", r"\usepackage[sfdefault,type1]{noto-sans}", "notosans"),
]
#: eulervm only for Euler's maths letters (EURM). EUFM and EUSM are amsfonts' \mathfrak and \mathscr on a CM page:
#: with them eulervm set every maths letter in Euler (held-out lib:cf848287cc59 p282 EUSM10, held-out2
#: lib:327a74fce1f2 p79 EUFM10: CMMI letters read right in $..$ were rendered in EURM, all flagged)
#: txfonts by its symbol fonts (txsy, txex), not newtxmath: rtxmi and rtxr are both packages' names (newtx's own
#: beside txsys, txexs, ntxsy*: board 1805.01788 p3, Libertine, set in txfonts read glyph 2704 of 5104). Its Times
#: brackets and letters, where newtxmath's differ (held-out lib:1184a1a2e3b8 p290: a right \\[ 1\\leq G(P)\\leq S \\] flagged on ( and ); with txfonts the
#: hybrid reading .0325 -> .0024, ours .0236 -> .0057, MathPix .0276 -> .0032)
#: a MathTime page's maths ( ) where it prints them in Times-Roman: mathptmx's operators font takes CM's (held-out
#: lib:55414ef637fe p63: 40 of MathPix's 53 glyph findings were maths parens; with Times', MathPix .0347 -> .0111,
#: ours .0474 -> .0260). Not where MTMI carries its own ( ), as an older MathTime does (lib:bdac87f1694c p50: 25 in
#: MTMI3, and Times' parens there moved a display's layout, 21 page glyphs unpaired)
MT_PARENS = (r"\DeclareSymbolFont{tparens}{OT1}{ptm}{m}{n}"
             r"\DeclareMathSymbol{(}{\mathopen}{tparens}{40}\DeclareMathSymbol{)}{\mathclose}{tparens}{41}")
#: and [ ], from the same font (outside lib:2ffb2566c9f4 p79, a Times page with Symbol maths: its [ ] and ( ) Times-Roman,
#: mathptmx's CMR10, glyph findings in every column). Not a \left[ ... \right]'s: Times' [ is shorter than CMR's, and
#: TeX took CMEX's next size for it (p79's [J_i, J_j], 2 glyph findings left)
T_BRACKETS = (r"\DeclareSymbolFont{tparens}{OT1}{ptm}{m}{n}"  # its own: a page may print its ( ) in CM and its [ ] in
              # Times (held-out lib:58b03e9a7cdb p263: without it, "Symbol font `tparens' is not defined")
              r"\DeclareMathSymbol{[}{\mathopen}{tparens}{91}\DeclareMathSymbol{]}{\mathclose}{tparens}{93}")
#: the Times faces a page prints its upright parentheses and brackets in
TIMES_UPRIGHT = r"Times-Roman|TimesNewRoman(?:PSMT)?|NimbusRomNo9L-Regu|NimbusRoman-Regular|TeXGyreTermes-Regular"
#: \\boldsymbol's letters under mathptmx, which has no bold maths italic: its bold version fell to Times-Italic
#: (NimbusRomNo9L-ReguItal). newtx's bold maths italic, Times' bold relative, as MathTime's MTMIB is: board
#: lib:c57ac038ae5f p293, \\boldsymbol{p} 69 style findings in every column. Declared here, not through omlntxmi.fd,
#: which needs newtxmath's own macros
BOLD_MATHS_ITALIC = (r"\DeclareFontFamily{OML}{inkbmi}{\skewchar\font=127}"
                     r"\DeclareFontShape{OML}{inkbmi}{b}{it}{<-6.3> ntxbmi5 <6.3-8.6> ntxbmi7 <8.6-> ntxbmi}{}"
                     r"\SetSymbolFont{letters}{bold}{OML}{inkbmi}{b}{it}")
#: the packages a reading may name in its top-level "needs" (pdfdrill, coordinator 2026-12-25: \\mathbbm{1} needs bbm),
#: loaded for that reading's lines.tex. A name not here is not loaded: the reading is untrusted, and the judge loads
#: no package it has not met. mathrsfs is the base preamble's already
NEEDS = {"mathrsfs": "", "bbm": r"\usepackage{bbm}"}


#: a struck term, \\cancel{D} for a printed Dirac slash: without its package TeX stops at it, and the whole display was drawn as
#: verbatim text (0108158_page07: 442 findings on two right displays)
CANCEL_PRE = r"\usepackage{cancel}"
CANCEL = re.compile(r"\\[bx]?cancel(?![A-Za-z])")


def uses_cancel(doc: dict) -> bool:
    """a line of the reading strikes a term"""
    return any(CANCEL.search(str(ln.get("text") or "")) for p in doc.get("pages") or () if isinstance(p, dict)
               for ln in p.get("lines") or () if isinstance(ln, dict))


def needs_preamble(doc: dict) -> str:
    """the preamble lines a reading's top-level "needs" asks for (NEEDS), in its order, each once"""
    names = doc.get("needs") if isinstance(doc, dict) else None
    out = [CANCEL_PRE] if isinstance(doc, dict) and uses_cancel(doc) else []
    if not isinstance(names, list):
        return "\n".join(out)
    for n in names:
        if isinstance(n, str) and NEEDS.get(n) and NEEDS[n] not in out:
            out.append(NEEDS[n])
    return "\n".join(out)


#: Latin Modern: its maths, and its text on a page whose text family has no package of its own (cm)
LMODERN = r"\usepackage{lmodern}"
#: the maths packages that reset \\rmdefault (and \\sfdefault, \\ttdefault): lmodern, mathpazo (ppl), txfonts (txr, txss,
#: txtt), mathptmx (ptm); `font_preamble` loads them before the page's text family where they set another
TEXT_RESETS = {LMODERN: "cm", r"\usepackage{mathpazo}": "palatino", r"\usepackage{txfonts}": "txfonts",
               r"\usepackage{mathptmx}": "times"}   # -> the family it sets the text in (txr: txfonts' own Times)
MATHFAM = [(r"EURM", r"\usepackage{eulervm}"), (r"^tx(?:sy|ex)\d*$", r"\usepackage{txfonts}"),
           (r"NewTXMI|ntxmi|txmi|TXMI", r"\usepackage{newtxmath}"),
           (r"zplm|NewPXMI|pxmi", r"\usepackage{newpxmath}"),
           (r"TeX-math[ab]\d|^math[ab]\d", r"\usepackage{mathabx}"),   # mathabx: its own designs of \in, \geq, ...
           (r"MTMI|MTSY|MTEX", r"\usepackage{mathptmx}"),  # MathTime: no free version; mathptmx is its Times relative
           (r"esint\d*$", r"\usepackage{esint}"),          # its integrals (board lib:6d90e8d27b8b p174), not CMEX's
           (r"BBOLD\d*$", r"\usepackage{bbold}"),
           # fdsymbol's own designs of | \langle \rangle .. (arxiv.2104.05122 p2, p7: kets |i\rangle in FdSymbolF, its
           # | U+2223, set in CMSY: 22 glyph findings in 5 rectangles)
           (r"^FdSymbol[A-F]", r"\usepackage{fdsymbol}"),
           # mathpazo's own maths fonts and MnSymbol's symbols (eqlists 2002.06055: its Palatino page's maths in
           # PazoMath-Italic and MnSymbol10; set in CM, 13 of 43 sampled rectangles read nonzero that read 0 in them)
           (r"PazoMath", r"\usepackage{mathpazo}"),
           (r"^MnSymbol", r"\usepackage{MnSymbol}"),
           (r"^LM(?:Roman|Sans)\d", LMODERN)]     # Latin Modern's own designs, not T1 cm-super's (J6)          # \mathbb from bbold, lowercase included (2103.01507 p118's k)
#: the MATHFAM packages that redeclare CM's own symbols, delimiters included (MnSymbol's ( ) =, fdsymbol's symbols and
#: largesymbols, mathabx.dcl's ( ): each is loaded only where its fonts draw more of the page's symbols than CMSY and
#: CMEX do (`symbol_packages`). Outside 7b2e2096-53 (pdfdrill's t0218 list): MnSymbol10 drew ⟪ ⟫ only, CMSY 32 symbols,
#: and the package set the page's CMR10 ( ) = ] and CMSY10 ∈ in MnSymbol's designs: 96 of its 122 glyph findings
SYMBOL_PACKAGES = {r"\usepackage{MnSymbol}": r"^MnSymbol", r"\usepackage{fdsymbol}": r"^FdSymbol[A-F]",
                   r"\usepackage{mathabx}": r"TeX-math[ab]\d|^math[ab]\d"}
CM_SYMBOL_FONTS = r"^CM(?:SY|EX)\d|^LMMath(?:Symbols|Extension)"
#: where MnSymbol is not loaded, its double angles still come from its own large symbols, as MnSymbol.sty declares
#: them, under a symbol font of the judge's own name: CM's \langle\langle is another glyph
MNSYMBOL_ANGLES = (r"\DeclareFontFamily{OMX}{MnSymbolE}{}\DeclareFontShape{OMX}{MnSymbolE}{m}{n}{<-6> MnSymbolE5 "
                   r"<6-7> MnSymbolE6 <7-8> MnSymbolE7 <8-9> MnSymbolE8 <9-10> MnSymbolE9 <10-12> MnSymbolE10 "
                   r"<12-> MnSymbolE12}{}\DeclareSymbolFont{inkmnlarge}{OMX}{MnSymbolE}{m}{n}"
                   r"\DeclareMathDelimiter{\llangle}{\mathopen}{inkmnlarge}{'164}{inkmnlarge}{'164}"
                   r"\DeclareMathDelimiter{\rrangle}{\mathclose}{inkmnlarge}{'171}{inkmnlarge}{'171}")
#: maths letters in Libertine (LinLibertineI 5 7 from an older newtx, LibertineMathMI from today's): newtxmath with
#: its libertine option. Plain newtxmath sets them in Times-like NewTXMI (board 1805.01788 p3: 20 maths italics
#: flagged with equal styles)
NEWTX_LIBERTINE = r"\usepackage[libertine]{newtxmath}"
#: \mathit in the page's Times italic, where the page has one and no CMTI. times.sty moves the text family only, so the
#: maths alphabets stay Computer Modern and \mathit is CMTI: held-out lib:5ff8fa17ee85 p6, a reading's correct
#: \mathit{oi} subscripts against the page's NimbusRomNo9L-ReguItal were 53 glyph findings at solid 51 to 476
#: (as \mathrm, CMR, the same 53 were style findings); set in ptm italic they pair at solid 0 to 5
MATHIT_PTM = r"\DeclareMathAlphabet{\mathit}{T1}{ptm}{m}{it}"
TIMES_ITALIC = r"^(?:NimbusRom\w*|Times\w*|TeXGyreTermes)-\w*Ital|^[pu]tmri"
#: \hbar as amsfonts sets it, MSBM's planckover2pi ("7E), on a page that prints that glyph: mathptmx (and others)
#: define their own, a macron over h, two glyphs against the page's one (board lib:3fe71b4ef018 p328: 6 page ℏ and 6
#: rendered macrons unpaired in both columns, whose readings wrote \hbar)
MSBM_HBAR = r'\AtBeginDocument{\let\hbar\relax\DeclareMathSymbol{\hbar}{\mathord}{AMSb}{"7E}}'
#: readings are amssymb LaTeX (drillgroup D-17; coordinator 2026-12-24): after a page's maths package, each name its
#: aliases set in ANOTHER name's glyph gets its amssymb shape back, in the package's design where it has one. Found by
#: work/run-files/amsrestore/probe.py: the names amssymb alone sets in two glyphs that the package sets in one, or that
#: it moves to another name's AMS glyph. mathabx.dcl's \leq is its slanted "A4 and \let's \leqslant to it, so a page's
#: \varleq "A8 (amssymb's flat \leq) read \leq paired with nothing (pdfreader-fb, 0d07a4c8-12: 14 glyph findings).
#: eulervm has no italic capitals, varrho or varsigma: those come from CMMI, as text so no maths family is taken
#: (UPGREEK's reason). fdsymbol and MnSymbol alias the vert/var negations to the plain ones; MnSymbol also lets
#: \lneq to \nleq before it redeclares \nleq, so \lneq drew AMS's ≰. Size and design variants these packages merge
#: (\vartriangle, \smallsmile, \varnothing, \smallsetminus, \intercal, \circleddash) keep the package's one glyph
AMS_CMMI = r"\providecommand\inkcmmi[1]{\mathord{\text{\usefont{OML}{cmm}{m}{it}\char#1}}}"
AMS_MSBM = lambda pairs: "".join(r'\let\%s\relax\DeclareMathSymbol{\%s}{\mathrel}{AMSb}{"%02X}' % (n, n, c)
                                 for n, c in pairs)
AMS_VERT = (("lvertneqq", 0x00), ("gvertneqq", 0x01), ("varsubsetneq", 0x20), ("varsupsetneq", 0x21),
            ("varsubsetneqq", 0x26), ("varsupsetneqq", 0x27))
AMS_RESTORE = {
    r"\usepackage{mathabx}": r"\let\leq\varleq\let\le\varleq\let\geq\vargeq\let\ge\vargeq\let\nleq\nvarleq"
                             r"\let\ngeq\nvargeq",
    r"\usepackage{eulervm}": AMS_CMMI + "".join(r"\renewcommand\var%s{\inkcmmi{%d}}" % (g, i) for i, g in enumerate(
        "Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split())) +
             r"\renewcommand\varrho{\inkcmmi{37}}\renewcommand\varsigma{\inkcmmi{38}}",
    r"\usepackage{fdsymbol}": AMS_MSBM(AMS_VERT),
    r"\usepackage{MnSymbol}": AMS_MSBM(AMS_VERT + (("lneq", 0x0C), ("gneq", 0x0D), ("precneqq", 0x16),
                                                   ("succneqq", 0x17)))}



#: a line set in another family than its page's (a plot's labels, a running head): the NFSS family pdflatex sets it
#: in, by the PDF font name of most of the line's text glyphs (board 2312.11532 p7: matplotlib's DejaVuSerif on a Times
#: page; 0864 p4: a Utopia running head). FAMILIES' families by their NFSS names.
LINE_FAMILIES = [(r"DejaVuSerifCondensed", "DejaVuSerifCondensed-TLF"), (r"DejaVuSerif", "DejaVuSerif-TLF"),
                 (r"DejaVuSansCondensed", "DejaVuSansCondensed-TLF"), (r"DejaVuSans(?!Mono)", "DejaVuSans-TLF"),
                 (r"Utopia", "put"),
                 # URW Gothic L is avantgar's own uagk8a (held-out lib:24ebb7777b90 p263: 500 of 508 flagged in Times)
                 (r"URWGothic|AvantGarde", "pag"),
                 (r"LinBiolinum", "LinuxBiolinumT-TLF"), (r"SourceSansPro", "SourceSansPro-LF"),
                 (r"NotoSans(?!Mono)", "NotoSans-LF")]   # libertine's sans: board 1805.01788 p3, an acmart title
#: the sans families among them: on a line set in one, a reading's \\textsf is that family, not the page's \\sfdefault
#: (held-out lib:477e5c4130b0 p407: a NimbusSanL running head on a CM page, written \\textsf{...}, set in CM's sans)
SANS_NFSS = {"phv", "pag", "cmbr", "DejaVuSans-TLF", "DejaVuSansCondensed-TLF", "LinuxBiolinumT-TLF", "SourceSansPro-LF",
             "NotoSans-LF"}
NFSS = {"times": "ptm", "helvetica": "phv", "palatino": "ppl", "cm": "cmr", "libertine": "LinuxLibertineT-TLF",
        "dejavusans": "DejaVuSans-TLF", "dejavuserif": "DejaVuSerif-TLF", "sourcesanspro": "SourceSansPro-LF",
        "notosans": "NotoSans-LF", "cmbright": "cmbr", "kpfonts": "jkp"}
#: \texttt on a page whose typewriter is CMTT: OT1 sets cmtt itself (CMTT8 at 7 pt on the page -> cmtt8), where the
#: judge's T1 sets cm-super's sftt, an outline of the same design whose m and - flag against CMTT
OT1_TT = (r"\DeclareTextFontCommand{\texttt}{\fontencoding{OT1}\ttfamily}"
          # and \_ in it is cmtt's own underscore glyph (OT1 95), as the page prints it, not OT1's drawn rule, which
          # a text face keeps (a monospace face has no interword stretch). Held-out ldow2014_paper_03 p6: every page
          # underscore of \texttt{Barack\_Obama} and the like unpaired, CMTT9's glyph against a rule
          r"\AtBeginDocument{\DeclareTextCommand{\textunderscore}{OT1}{\ifdim\fontdimen3\font=0pt \char95 "
          r"\else\leavevmode\kern.06em\vbox{\hrule width.3em}\fi}}")
#: bold typewriter, which Computer Modern lacks: cmtt's .fd files substitute cmtt/m for bx, so a reading's \textbf inside
#: \texttt set the medium page's ink exactly and no planted text-face error there could show (board
#: lib:d68e0271bd4d p334 ours: 16 of 42 text-face plants, \texttt{(\textbf{solution}*|mc*)}). txfonts' bold typewriter
#: draws it, in both encodings the judge sets \texttt in (OT1_TT). Latin Modern's (lmtk10) was tried first: it is its
#: light mono's bold, about cmtt's own weight, and left the 8 bold letters of that plant at solid 0
#: the page's typewriter in Inconsolata, as \usepackage{inconsolata} sets it (Inconsolatazi4-Regular, -Bold): its zi4,
#: at the package's own scale 1, for \texttt (font_preamble)
INCONSOLATA_FONT = r"Inconsolata(?:zi4|-zi4)"
INCONSOLATA = r"\usepackage{inconsolata}"
#: Courier at 85% width: pdftex names an ExtendFont'ed font <font>-Extend_850. Narrow only in its regular weight
NARROW_COURIER_FONT = r"(?:NimbusMonL-Regu|Courier)-Extend_850$"
NARROW_COURIER = (r"\DeclareFontFamily{OT1}{inkpcrn}{\hyphenchar\font=-1}"
                  r"\DeclareFontShape{OT1}{inkpcrn}{m}{n}{<-> pcrr7tn}{}"
                  r"\DeclareFontFamily{T1}{inkpcrn}{\hyphenchar\font=-1}"
                  r"\DeclareFontShape{T1}{inkpcrn}{m}{n}{<-> pcrr8tn}{}\renewcommand{\ttdefault}{inkpcrn}")
BOLD_TT = r"\DeclareFontShape{T1}{cmtt}{bx}{n}{<-> t1xbtt}{}\DeclareFontShape{OT1}{cmtt}{bx}{n}{<-> txbtt}{}"
#: upgreek's upright Greek (\\upeta, \\Upgamma; coordinator 323dfc80, 2026-12-18: a reading writes a page's upright
#: Greek in upgreek's forms), as upgreek's default sets it, in Euler Roman, at upgreek's code points. Text-mode
#: glyphs, not upgreek's \\DeclareMathSymbol: its symbol font takes one of pdfTeX's 16 maths families on every line
#: whether used or not. \\providecommand, after the page's packages: newtxmath's own \\upalpha (a page set in it) is
#: kept. Euler and upgreek's [Symbol] differ from the outside page's STIX upright Greek alike (lib:a5bfafbb1e44 p9's
#: face, 16 letters at 10 pt, 400 dpi: xor 2952 against 2932 px of ~4800), so the package default
UPGREEK_CODES = dict(zip(
    ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi chi psi "
     "omega varepsilon vartheta varpi").split(), range(0x0B, 0x25)), varphi=0x27,
    **{"U" + n: k for k, n in enumerate("gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split())})
UPGREEK = "".join(
    "\\providecommand\\%s{\\mathord{\\text{\\usefont{U}{eur}{m}{n}\\symbol{%d}}}}"
    % (("Up" + n[1:].lower()) if n.startswith("U") else "up" + n, k) for n, k in UPGREEK_CODES.items()) \
    + "\\providecommand\\upvarrho{\\uprho}\\providecommand\\upvarsigma{\\upsigma}"
#: \textsl on a page whose slanted faces are OT1 Computer Modern (CMSL8 at 6.97 pt -> cmsl8; cmbxsl, cmsltt, and the
#: sans's slant cmssi likewise): the judge's T1 sets cm-super's SFSL0700, the 7 pt design, where the page has the 8 pt
#: one (board lib:d68e0271bd4d p334 L18: a reading's correct \textsl{CMel}, C solid 13, M solid 22)
OT1_SL = r"\DeclareTextFontCommand{\textsl}{\fontencoding{OT1}\slshape}"
CM_SLANTED = r"CM(?:SL|BXSL|SLTT|SSI)\d"
#: \textsf and \textsc on a page whose sans or small caps are OT1 Computer Modern (CMSS, CMSSBX; CMCSC): the judge's
#: T1 sets cm-super's SFSX and SFCC, outlines of the same designs that flag against them. A reading's correct
#: \textsf{\textbf{..}} heading against CMSSBX10 was 21 glyph findings on heldout2 lib:9b9d0d0e9249 p22, hidden
#: as style findings while SFSX's bold went unread (style())
OT1_SF = r"\DeclareTextFontCommand{\textsf}{\fontencoding{OT1}\sffamily}"
CM_SANS = r"CMSS(?:BX|DC|I|Q|QI)?\d"
#: \mathsf on such a page at ot1cmss.fd's own sizes, as the page's LaTeX set it. The judge loads fix-cm, which scales
#: OT1 cmss continuously: a script \mathsf at 7.5 pt was cmss8 at 7.5 pt where the page took the fd's listed size 8
#: (eqlists near misses arxiv.2002.06055 and 2004.05631v1, B 25x31 px on the page, 23x29 in the snippet; 70 \mathsf
#: rows on e48a264: exact 17 -> 38, glyph 111 -> 84, 0 worse, every changed pair CMSS8). Its own family, so \textsf
#: and fix-cm's cmss are untouched
OT1_SF_MATH = (r"\DeclareFontFamily{OT1}{cmssfixed}{\hyphenchar\font45 }"
               r"\DeclareFontShape{OT1}{cmssfixed}{m}{n}{<5><6><7><8>cmss8<9>cmss9<10><10.95>cmss10"
               r"<12><14.4>cmss12<17.28><20.74><24.88>cmss17}{}"
               r"\DeclareFontShape{OT1}{cmssfixed}{bx}{n}{<5><6><7><8><9><10><10.95><12><14.4><17.28>"
               r"<20.74><24.88>cmssbx10}{}"
               r"\DeclareMathAlphabet{\mathsf}{OT1}{cmssfixed}{m}{n}"
               r"\SetMathAlphabet{\mathsf}{bold}{OT1}{cmssfixed}{bx}{n}")
OT1_SC = r"\DeclareTextFontCommand{\textsc}{\fontencoding{OT1}\scshape}"
#: the page's CMEX10 scaled to its maths size, as plain LaTeX does (exscale-less): amsfonts' LaTeX takes cmex7 to cmex9
#: there, other designs (held-out DKT05 p4, a 9 pt page: MathPix's correct \sum flagged at xor 127; lib:75d36b26d9b3
#: p11: a \left( at xor 171 -> 4)
CMEX_SCALED = r"\DeclareFontShape{OMX}{cmex}{m}{n}{<-> cmex10}{}"
#: the page's CMEX10 at its one size, whatever the line's maths size: a page whose text is 9.5 bp Palatino and whose
#: maths is CMMI10 at 10 pt prints its \sum in CMEX10 at 9.5 bp; scaled to the line's 10 pt, a correct display \sum
#: was flagged at solid 395 (arxiv.2202.09464v1 p7, eqlists same-character near misses: 9 rectangles, \sum and
#: \big brackets, on it and arxiv.1906.03304)
CMEX_FIXED = r"\DeclareFontShape{OMX}{cmex}{m}{n}{<-> sfixed * [%s] cmex10}{}"
#: omscmsy.fd's own sizes, which fix-cm (the judge loads it) makes scalable: a newtxmath page whose \mathcal is cmsy
#: has 7.3 pt scripts and prints their \mathcal in CMSY7 at 7, the nearest size the fd lists; set at 7.3, a right
#: \mathcal{A} was flagged (arxiv.2006.07859 p19, eqlists same-character near misses, xor 99)
CMSY_FIXED = (r"\DeclareFontShape{OMS}{cmsy}{m}{n}{<5><6><7><8><9><10>gen*cmsy"
              r"<10.95><12><14.4><17.28><20.74><24.88>cmsy10}{}")
#: an older newtxmath[libertine]'s \ell: rtxmi's, as its comma and period are; today's is LibertineMathMI's
#: (arxiv.2006.07859 p6, p7, p8, p19: a right \ell flagged at xor 107 to 119, solid 18 to 25)
ELL_RTXMI = (r"\DeclareFontFamily{OML}{inkrtxmi}{\skewchar\font127 }"
             r"\DeclareFontShape{OML}{inkrtxmi}{m}{it}{<-6.3>rtxmi5<6.3-8.6>rtxmi7<8.6->rtxmi}{}"
             r"\DeclareMathAlphabet{\inkrtxmi}{OML}{inkrtxmi}{m}{it}"
             r"\AtBeginDocument{\def\ell{{\inkrtxmi{\mathchar29024 }}}}")          # class 7, so the alphabet sets it: "7160
EULERVM = r"\usepackage{eulervm}"
#: a newtxmath page whose maths digits and operator names are Computer Modern's (an older newtxmath[libertine], as
#: acmart loaded it: eqlists 2107.03771, CMR9/7/5 digits and CMR9 \\sin beside LibertineMathMI letters; set in
#: Libertine's, 473 digits flagged on 55 rows): its operators font is OT1 cmr, and its digits the operators font's
#: again (today's [libertine] takes them from `letters`). In ot1cmr.fd's own sizes, which fix-cm makes scalable: the
#: page's scripts are 7.3 and 5.5 pt and its cmr7/cmr5 there 7 and 5 (LaTeX takes the nearest size it lists)
#: and that older newtx had no optical-size symbol metrics: today's ntxsy7 and ntxsy5 give the minus an italic
#: correction of 0.04 em, a kern after every script minus the page does not have (2107.03771 p13, C^i_{i-1} 0.29 pt
#: wide, its \\overbrace one piece longer)
NEWTX_NOOPT = r"\PassOptionsToPackage{nonewtxmathopt}{newtxmath}"
CM_OPERATORS = (r"\DeclareFontFamily{OT1}{cmrfixed}{\hyphenchar\font45 }"
                r"\DeclareFontShape{OT1}{cmrfixed}{m}{n}{<5><6><7><8><9><10><12>gen*cmr<10.95>cmr10<14.4>cmr12"
                r"<17.28><20.74><24.88>cmr17}{}"
                r"\DeclareFontShape{OT1}{cmrfixed}{bx}{n}{<5><6><7><8><9><10><12>gen*cmbx<10.95>cmbx10"
                r"<14.4><17.28><20.74><24.88>cmbx12}{}"
                r"\DeclareSymbolFont{operators}{OT1}{cmrfixed}{m}{n}\SetSymbolFont{operators}{bold}{OT1}{cmrfixed}{bx}{n}"
                + "".join(r"\DeclareMathSymbol{%d}{\mathalpha}{operators}{`%d}" % (d, d) for d in range(10)))
#: the page's maths digits in Euler (EURM draws a digit): eulervm takes them from the text roman unless told
#: (arxiv.1407.4737 p12: its 0 and 1 in EURM10, the reading's in Palladio, 7 style findings)
EULER_DIGITS = r"\PassOptionsToPackage{euler-digits}{eulervm}"
#: the double quotes on a page that prints OT1 Computer Modern (CMR, no cm-super): its TeX set `` and '' from cmr's
#: own glyphs (OT1 92 and 34); the judge's T1 sets them from cm-super's SFRM, another design (cmr10 against sfrm1000:
#: xor 88, solid 21 at 10 pt; board 2103.01507 p118: a reading's correct quotes flagged at solid 58 and 9). The single
#: quotes are the same design in both
#: A raw " in the reading's \\text is that page's TeX's too: OT1 slot 34 is cmr's closing quote, where T1's is a
#: straight one (outside arxiv.2603.05061 p3: \\text{"="} printed as ”=”, the judge's T1 set "=", 2 glyph findings).
#: ot1_text_quotes sets it, in text mode only: a " made active everywhere broke tikzcd's "label"s
#: and \\char"B4 (outside arxiv.2103.01507 p177 and arxiv.math-ph_0212032 p8: NOT_COMPILED)
OT1_QUOTES = (r"\AtBeginDocument{\renewcommand{\textquotedblleft}{{\fontencoding{OT1}\selectfont\char92}}"
              r"\renewcommand{\textquotedblright}{{\fontencoding{OT1}\selectfont\char34}}}")
#: that rewrite only where the page prints its raw " as cmr's: a page whose straight " (CMTT's slot 34, outside
#: arxiv.1301.1702 p7: 16; a CMMI10 ", arxiv.1407.3360 p9: 6) outnumber the ” its CM text faces print keeps T1's
#: straight one (ot1_raw_quote_is_cmr; the rewrite had made those 16 and 6 glyph findings). A no-op definition, a
#: flag in the preamble
OT1_RAW_QUOTES = r"\def\inkrawquotes{}"
OT1_TEXT_GROUP = re.compile(r"\\(?:text|textrm|textup|textnormal|mbox)\s*\{")
OT1_CHAR_HEX = re.compile(r'\\char\s*"')


def ot1_raw_quote_is_cmr(pdf: str, page: int) -> bool:
    """whether the page's raw " is cmr's closing quote: the ” its CM text faces print are at least as many as the
    straight " it prints in any face (CMTT, CMMI: outside arxiv.1301.1702 p7, arxiv.1407.3360 p9)"""
    font, curly, straight = None, 0, 0
    for m in re.finditer(r'<font name="([^"]*)"|<char c="(&quot;|\u201d)"', stext(pdf, str(page))):
        if m[1] is not None:
            font = m[1].split("+")[-1]
        elif m[2] == "&quot;":
            straight += 1
        elif font and re.match(r"CM(?:R|TI|BX|BXTI|SL|SS|SSBX|SSI|CSC|U)\d", font):
            curly += 1
    return curly >= straight


def ot1_text_quotes(s: str) -> str:
    """s with each raw " in text mode set as \\textquotedblright, as an OT1 page's TeX set it: outside maths, and in
    a text group inside it (\\text{...}, \\textrm, \\textup, \\textnormal, \\mbox). One in maths outside such a
    group (tikzcd's "label"), \\char"B4's hex mark and the accent \\" are left alone"""
    out, math, depth, text_at, i = [], False, 0, [], 0
    while i < len(s):
        ch = s[i]
        if ch == "\\":
            m = DISPLAY_ENV.match(s, i) or OT1_CHAR_HEX.match(s, i)
            if m:
                if m.re is DISPLAY_ENV:
                    math = m[1] == "begin"
                out.append(m[0])
                i = m.end()
                continue
            m = OT1_TEXT_GROUP.match(s, i)
            if m and math:
                text_at.append(depth)
                depth += 1
                out.append(m[0])
                i = m.end()
                continue
            nx = s[i + 1:i + 2]
            if nx in ("(", "["):
                math = True
            elif nx in (")", "]"):
                math = False
            out.append(s[i:i + 2])
            i += 2
            continue
        if s.startswith("$$", i):
            math = not math
            out.append("$$")
            i += 2
            continue
        if ch == "$":
            math = not math
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if text_at and text_at[-1] == depth:
                text_at.pop()
        elif ch == '"' and (not math or text_at):
            out.append(r"\textquotedblright{}")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


#: the accented letters on such a page: its TeX built them from the letter and cmr's own accent (\\"u: u and a
#: dieresis, two glyphs); the judge's T1 sets cm-super's precomposed glyph, whose dieresis sits elsewhere
#: (lib:df2a41d5c1f2 p1 and lib:99ced4f13e9a p5: 7 right umlauts flagged at solid 8 to 17)
OT1_ACCENTS = "".join(r"\DeclareUnicodeCharacter{%04X}{{\fontencoding{OT1}\selectfont\%s%s}}" % (ord(c), a, b)
                      for c, a, b in (("ä", '"', "a"), ("ö", '"', "o"), ("ü", '"', "u"), ("Ä", '"', "A"),
                                      ("Ö", '"', "O"), ("Ü", '"', "U"), ("ë", '"', "e"), ("ï", '"', "\\i"),
                                      ("á", "'", "a"), ("é", "'", "e"), ("í", "'", "\\i"), ("ó", "'", "o"),
                                      ("ú", "'", "u"), ("à", "`", "a"), ("è", "`", "e"), ("ò", "`", "o"),
                                      ("ù", "`", "u"), ("â", "^", "a"), ("ê", "^", "e"), ("ô", "^", "o"),
                                      ("û", "^", "u"), ("î", "^", "\\i")))
#: \_ in the text of such a page: OT1 draws it as a rule, where the judge's T1 sets a glyph (held-out ldow2014_paper_03
#: p6: a right \_ in \textit cost 2 rule findings). A typewriter face keeps its glyph (no interword stretch), as OT1_TT
OT1_UNDERSCORE = (r"\AtBeginDocument{\DeclareTextCommand{\textunderscore}{T1}{\ifdim\fontdimen3\font=0pt \char95 "
                  r"\else\leavevmode\kern.06em\vbox{\hrule width.3em}\fi}}")
NOTEXT = MATHFONT + r"|Inconsolata|Courier|CMTT|Mono|Symbol|Dingbat"


#: an OpenType maths font the judge has no copy of: it sets that maths in Computer Modern, another design. Not Latin Modern
#: Math, which is Computer Modern's own
OTFMATH_UNSET = re.compile("|".join(x for x in re.split(r"\|", OTFMATH) if x != "LatinModernMath"))


def no_copy(f: str) -> bool:
    """a page font (its PDF name) the judge sets in another design on a stand-in page: a text face no family sets, or an
    OpenType maths font but Latin Modern's (66ba5e8475d1 p5: 67 right signs in STIXTwoMath charged against CM, 2027-01-02)"""
    bare = PREFIX.sub("", f.split("+")[-1])
    return bool(f) and (_font_family(bare) == (False, None) or bool(OTFMATH_UNSET.search(bare)))


@functools.lru_cache(maxsize=CACHE_SIZE)
def _font_family(f: str) -> tuple:
    """(not text, the NFSS family) of a font name without its subset tag: line_family's per-glyph question, asked
    once per name (21262 lines on heldout150 asked it per glyph: 26 s of 830)"""
    if re.search(NOTEXT, f):
        return True, None
    return False, (next((nf for r, nf in LINE_FAMILIES if re.search(r, f)), None)
                   or next((NFSS[x] for r, _, x in FAMILIES if re.search(r, f)), None))


#: a font ownfont made from a page's program, as pdflatex names it in the snippet (ownfont.make: O<hash>-<face>)
OWN_TAG = re.compile(r"^O[0-9a-f]{6}-")


def trace_gids(trace: str, pno: int) -> dict:
    """page font name -> {glyph id: Unicode} as the page's `mutool trace` pairs them: one character per glyph id,
    a glyph id with two readings dropped (ownfont names a CID subset's glyphs by it)"""
    out, font, page = collections.defaultdict(dict), None, 0
    bad = collections.defaultdict(set)
    for m in re.finditer(r'<page number="(\d+)"|<span font="([^"]*)"|<g unicode="([^"]*)" glyph="(\d+)"', trace):
        if m[1]:
            page = int(m[1])
        elif m[2] is not None:
            font = m[2]
        elif page == pno and font:
            u, g = html.unescape(m[3]), int(m[4])
            if len(u) != 1 or ord(u) < 32:
                continue
            if out[font].get(g, ord(u)) != ord(u):
                bad[font].add(g)
            out[font][g] = ord(u)
    res = {f: {g: u for g, u in d.items() if g not in bad[f]} for f, d in out.items()}
    # the glyph table may name a font without its subset tag; only where one subset has that name: glyph ids are
    # one subset's, and another subset of the face numbers its glyphs otherwise (held-out lib:a5bfafbb1e44 p8, eight
    # CharisSIL subsets: GEAJXH's ids named the glyphs of the largest, QFHAQS, and 47 of its letters came out empty)
    bare = collections.Counter(f.split("+")[-1] for f in res)
    for f in list(res):
        if bare[f.split("+")[-1]] == 1:
            res.setdefault(f.split("+")[-1], res[f])
    return res


def subsets_of(fontdir: str):
    """name -> [(file, full name)]: every subset of that font the page embeds, as textpos writes them
    (font-<obj>-<TAG>+<name>.<ext>), for ownfont to merge. The glyph table names a font without its subset tag, so
    held-out lib:a5bfafbb1e44 p8's eight CharisSIL subsets were one name, and the largest stood for all of them"""
    def subsets(name: str) -> list:
        bare = name.split("+")[-1]
        if not fontdir or not os.path.isdir(fontdir):
            return []
        want = re.escape(re.sub(r"[^A-Za-z0-9+_.-]", "_", bare))
        out = []
        for f in sorted(os.listdir(fontdir)):
            m = re.fullmatch(r"font-\d+-([A-Z]{6}\+" + want + r")\.(?:ttf|otf|cff|pfa|pfb)", f)
            if m:
                out.append((os.path.join(fontdir, f), m[1]))
        return out
    return subsets


#: the FONT_UNMAPPED pages set in their own programs, by PDF SHA-256 and page: written by tools/admit_unmapped.py,
#: which measures each page (all its columns) against three conditions; a page not in it is set in a stand-in (OK_STANDIN)
ADMITTED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unmapped_admitted.json")
#: the measuring tool sets this to judge every unmapped page by the route (the conditions are measured on that run)
ADMIT_ALL = False


@functools.lru_cache(maxsize=CACHE_SIZE)
def _admitted_list(path: str) -> frozenset:
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return frozenset()
    return frozenset((p["sha256"], int(p["page"])) for p in doc.get("pages", []) if p.get("admitted"))


@functools.lru_cache(maxsize=CACHE_SIZE)
def _sha256(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def admitted(a_pdf: str, pno: int) -> bool:
    """a FONT_UNMAPPED page set in its own programs: on ADMITTED's list, or while the tool measures (ADMIT_ALL)"""
    return ADMIT_ALL or (_sha256(a_pdf), int(pno)) in _admitted_list(ADMITTED)


def line_family(fonts, fam: str, letters=None) -> str | None:
    """the NFSS family a line is set in when most of its text glyphs (fonts: their PDF font names) are in a known
    family other than the page's `fam`; None otherwise (the line is set in the page's family, as before). A formula
    line passes its letters' fonts too (`letters`): where any of them is a text face, only they vote. A display's
    CMR digits and brackets outvoted its Times \\text, the line was set in cmr and its \\text with it (eqlists unplaced
    arxiv.2605.30882v1 p8: W^{pred}, 4 letters in SFRM0700 against the page's Nimbus, solid 38 to 92), where a CMR
    operator name is letters and keeps its vote (held-out DKT05 p4: tanh in CMR9)"""
    def count(fs):
        n = collections.Counter()
        for f in fs:
            skip, nf = _font_family(f.split("+")[-1])
            if not skip:
                n[nf] += 1
        return n
    n = count(letters or ())
    if not n:
        n = count(fonts)
    top = n.most_common(1)[0][0] if n else None
    return top if top is not None and top != NFSS.get(fam) else None



def own_line_family(fonts, letters, own_fams: dict, lf: str | None) -> tuple:
    """(the NFSS family a line is set in, the page's own family it is in or None) on a page with its own text
    programs (`own_fams`: page font name -> family, `ownfont.preamble`). Most of the line's text glyphs (fonts: their
    PDF font names) by count decide: in one of the page's own faces, that face's family (None for the page's main one,
    \\rmdefault); else `lf`, `line_family`'s answer. Where the page's main family is its own, `line_family`'s "the
    page's family" is no longer the default: a line of the page's TeX family names it (outside lib:908b2d15d647 p28: a
    CMR8 caption under a figure in CIDFont+F1, the page's largest group, was set in the figure's program, 50 face
    findings). Only the family is taken from the page, never a character or a size"""
    if not own_fams:
        return lf, None
    of = collections.Counter(own_fams.get(f.split("+")[-1]) for f in fonts
                             if not re.search(MATHFONT + r"|Symbol|Dingbat", f.split("+")[-1])).most_common(1)
    if of and of[0][0] is not None:
        return (None if of[0][0] == ownfont.FAMILY else of[0][0]), of[0][0]
    if lf is None and ownfont.FAMILY in own_fams.values():
        lf = line_family(fonts, "", letters)
    return lf, None

#: Computer Modern's text designs by the PDF font's name: CMR12 is cmr at its 12 pt design, CMSS17 cmss at 17.28
CM_DESIGN = re.compile(r"^CM(R|SS|TT|BX|TI|SL|SSBX|SSI|SSDC|BXTI)(5|6|7|8|9|10|12|17)$")
#: their T1 twins (EC, the judge's T1): CMR -> ecrm, CMSSBX -> ecsx
EC_SHAPE = {"R": "rm", "SS": "ss", "TT": "tt", "BX": "bx", "TI": "ti", "SL": "sl", "SSBX": "sx", "SSI": "si",
            "SSDC": "ss", "BXTI": "bi"}
#: the design sizes T1's fd (fix-cm, cm-super) takes a design from: the largest at or under the size
EC_SIZES = (5, 6, 7, 8, 9, 10, 10.95, 12, 14.4, 17.28, 20.74, 24.88, 29.86, 35.83)


def cm_scaled(glyphs: list, pt: float) -> str | None:
    """the EC font (ecrm1200) to set a line in where most of its text glyphs are in one Computer Modern design that
    the page prints at another size than LaTeX takes it at: a figure set in CMR12 and scaled to 7.06 pt (held-out
    lib:5eaca668d00e p12: its labels in CMR12, CMSS17, CMSS12 at 6-8 pt, set in the 7 and 8 pt designs, 114 + 211 glyph
    findings of ours, the same characters). `pt`: the size the line is set at. None where the fd's own choice is the
    page's design, as on a page set at its designs' sizes"""
    n = collections.Counter(PREFIX.sub("", g[7].split("+")[-1]) for g in glyphs
                            if g[0].strip() and not re.search(MATHFONT, g[7]))
    if not n:
        return None
    m = CM_DESIGN.match(n.most_common(1)[0][0])
    if not m:
        return None
    d = 17.28 if m[2] == "17" else float(m[2])
    takes = max((x for x in EC_SIZES if x <= pt + 1e-6), default=EC_SIZES[0])
    if abs(takes - d) < 0.01:
        return None
    return "cm%s%s" % (m[1].lower(), m[2])


#: a scaled family's further shapes, the same design's (`scaled_preamble`): a reading's \\textbf, \\textit, \\textsl,
#: \\textsc in a line set in it. Only m/n was declared, and LaTeX fell back to it: board lib:b21e554b9232 p201's
#: \\textbf{SGA3} in a CMR10 line at 10.95 pt was set regular, 4 style findings in ours from 31c709b on
SCALED_SHAPES = {"R": (("bx", "n", "BX"), ("m", "it", "TI"), ("m", "sl", "SL"), ("bx", "it", "BXTI"), ("m", "sc", "CSC")),
                 "SS": (("bx", "n", "SSBX"), ("m", "it", "SSI"), ("m", "sl", "SSI")),
                 "TT": (("m", "it", "ITT"), ("m", "sl", "SLTT"))}
EC_SHAPE_MORE = {"CSC": "cc", "ITT": "it", "SLTT": "st"}


def scaled_preamble(fonts) -> str:
    """a family `inkscaled<font>` per `cm_scaled` font, every size its design: OT1 the CM font itself, T1 its EC twin
    (a Times page sets its lines' CM in OT1: declared in T1 only, cmss17 fell to cmr8). Its bold, italic, slanted and
    small-caps shapes likewise (SCALED_SHAPES), from the same design where TeX has it, else LaTeX's own shape"""
    out = []
    for f in sorted(fonts):
        m = re.fullmatch(r"cm([a-z]+?)(\d+)", f)
        d = 17.28 if m[2] == "17" else float(m[2])
        ec = "ec%s%04d" % (EC_SHAPE[m[1].upper()], round(d * 100))
        out.append("".join("\\DeclareFontFamily{%s}{inkscaled%s}{}\\DeclareFontShape{%s}{inkscaled%s}{m}{n}{<-> %s}{}"
                           % (e, f, e, f, x) for e, x in (("OT1", f), ("T1", ec))))
        base = {"R": "cmr", "SS": "cmss", "TT": "cmtt"}.get(m[1].upper())
        for ser, shp, design in SCALED_SHAPES.get(m[1].upper(), ()):
            code = EC_SHAPE.get(design) or EC_SHAPE_MORE[design]
            for e, x in (("OT1", "cm%s%s" % (design.lower(), m[2])), ("T1", "ec%s%04d" % (code, round(d * 100)))):
                there = kpse.which(x + ".tfm").strip()
                out.append("\\DeclareFontShape{%s}{inkscaled%s}{%s}{%s}{<-> %s}{}"
                           % (e, f, ser, shp, x if there else "ssub * %s/%s/%s" % (base, ser, shp)))
    return "".join(out)


#: Computer Modern's maths fonts as fix-cm declares them: encoding, family, shape, design sizes with the size each starts at
CM_MATHS = {"CMMI": ("OML", "cmm", "it", ((0, 5), (6, 6), (7, 7), (8, 8), (9, 9), (10, 10), (12, 12))),
            "CMSY": ("OMS", "cmsy", "n", ((0, 5), (6, 6), (7, 7), (8, 8), (9, 9), (10, 10))),
            "CMR": ("OT1", "cmr", "n", ((0, 5), (6, 6), (7, 7), (8, 8), (9, 9), (10, 10), (12, 12), (17, 17)))}
CM_MATHS_FONT = re.compile(r"^(CMMI|CMSY|CMR)(5|6|7|8|9|10|12|17)$")
#: fewest glyphs of a design at a size that say the page scales it, and how near a size (pt) the declaration reaches
SCALED_MATHS_MIN, SCALED_MATHS_NEAR = 3, 0.05


def scaled_maths(glyphs: list) -> str:
    """`cm_scaled` for maths: a size at which the page prints a Computer Modern maths font in another design than LaTeX takes
    there is declared with the page's design. A table shrunk as a whole prints CMMI10 and CMR10 at 7.24 bp with CMR7
    scripts at 5.07; the 7 and 5 pt designs are drawn thicker, and its right letters and digits were charged
    (845e91831319 p10, 2027-01-01). Every other size keeps LaTeX's design, and so does this one
    where the page prints LaTeX's too, next to it (7f1d84fe2659 p5: a figure's CMR10 at 6.95 bp, scripts in CMR7 at 6.97). "" where the page scales none"""
    n: dict = {}
    for g in glyphs:
        m = CM_MATHS_FONT.match(PREFIX.sub("", g[7].split("+")[-1]))
        if m and g[0].strip() and g[8] > 0:
            n.setdefault((m[1], round(g[8] * 72.27 / 72, 1)), []).append((int(m[2]), g[8] * 72.27 / 72))
    own: dict = {}
    for (kind, _), got in sorted(n.items()):
        d, cnt = collections.Counter(x for x, _ in got).most_common(1)[0]
        pt = statistics.median(z for x, z in got if x == d)
        starts = CM_MATHS[kind][3]
        takes = {max((b, x) for b, x in starts if b <= pt + e)[1] for e in (-0.1, 0, 0.1) if pt + e >= 0}
        near = any(x in takes and abs(z - pt) <= 2 * SCALED_MATHS_NEAR for (k, _), more in n.items() if k == kind for x, z in more)
        if cnt >= SCALED_MATHS_MIN and d not in takes and d in [x for _, x in starts] and not near:
            own.setdefault(kind, []).append((pt - SCALED_MATHS_NEAR, pt + SCALED_MATHS_NEAR, d))
    out = []
    for kind, spans in own.items():
        enc, fam, shape, starts = CM_MATHS[kind]
        cuts = sorted({b for b, _ in starts} | {z for a, b, _ in spans for z in (a, b)})
        row = []
        for lo, hi in zip(cuts, cuts[1:] + [None]):
            mid = lo + 0.001
            d = next((d for a, b, d in spans if a <= mid < b), None) or max((b, x) for b, x in starts if b <= mid)[1]
            row.append("<%s-%s>%s%d" % ("%.3f" % lo if lo else "", "%.3f" % hi if hi else "", kind.lower(), d))
        out.append("\\DeclareFontShape{%s}{%s}{m}{%s}{%s}{}" % (enc, fam, shape, "".join(row)))
    return "".join(out)


def line_voters(glyphs, formula: bool) -> tuple:
    """`line_family`'s two arguments for a line's glyphs: every glyph's font, and in a formula line its letters'"""
    return [g[7] for g in glyphs], ([g[7] for g in glyphs if g[0].isalpha()] if formula else None)


#: a producer's obfuscation prefix: capitalised six-letter words without a vowel ("Yvftdh", "Lxcbxs"), before the name
PREFIX = re.compile(r"^(?:[A-Z][b-df-hj-np-tv-z]{5})+(?=[A-Z])")


@functools.lru_cache(maxsize=CACHE_SIZE)
def style(font: str) -> str:
    """the face a font's name says: x maths, m mono, b bold, i italic, c small caps. Read from the name alone: the
    subset tag (ABCDEF+) and an obfuscation prefix are cut first -- "YvftdhLxcbxsTimes-Italic" read bold from "cbxs"."""
    bare = PREFIX.sub("", font.split("+")[-1])
    f = bare.lower()
    lmath = re.search(r"libertinemath(mi|[a-z]*)", f)                  # newtx's LibertineMathMI: maths italic
    if lmath:                                                          # (board 1805.01788 p3 L100's log read "-")
        return "x" + ("i" if lmath.group(1) == "mi" else "")
    # an older newtxmath[libertine]'s maths italic, LinLibertineI with its optical sizes (5, 7: LEGACY_ITALIC, also a
    # MATHLETTER); the text italic is LinLibertineTI. Read as text italic, a right maths M and alpha were "maths_text"
    # (eqlists arxiv.2006.07859 p1, t-ada1732f43f3ec89: residual 0, style 2 on every judge since 7bb9476)
    if re.search(r"(?:^|\+)linlibertinei\d*$", f):
        return "xi"
    lib = re.search(r"lin(?:libertine|biolinum)([a-z0-9]*)$", f)       # LinLibertineTI: T (Type 1), B bold, I italic
    if lib:
        suf = lib.group(1)
        return ("b" if "b" in suf else "") + ("i" if "i" in suf else "")
    # CM Bright by its suffix: cm-super's SFBMR (regular), SFBMO (oblique), SFBMB (bold); hfbright's HFBR, HFBRSL,
    # HFBRBX, HFBRMI, HFBRSY. SFBMO read upright before: MathPix's plain text against the page's oblique was 89 glyph
    # findings rather than style findings (held-out lib:4fe66a01e509 p335)
    br = re.match(r"(?:sfbm|hfbr|cmbr)([a-z]*)\d+$", f)
    if br:
        suf = br.group(1)
        return (("x" if suf in ("mi", "sy") else "") + ("b" if suf in ("b", "bx", "bo", "bxsl") else "")
                + ("i" if suf in ("o", "sl", "bo", "bxsl", "mi") else ""))
    # cm-super and EC by their two-letter shape code: SFBX1000, ECSL1000 and SFCC1000 read plain before, so a page's
    # bold, slanted or small-caps glyph met a reading's \\textbf, \\textsl or \\textsc as a shape, not a face
    ec = re.match(r"(?:sf|ec|tc)([a-z]{2})\d{4}$", f)
    if ec:
        k = ec.group(1)
        return (("m" if k in ("tt", "st", "it", "tc") else "")
                + ("b" if k in ("bx", "bl", "bi", "xc", "oc", "sx", "so", "rb") else "")
                + ("i" if k in ("sl", "ti", "bl", "bi", "sc", "oc", "si", "so", "st", "it", "ui") else "")
                + ("c" if k in ("cc", "sc", "xc", "oc", "tc") else ""))
    if re.fullmatch(r"newtxbmi[57]?", f):                               # newtx's bold maths italic (BOLD_MATHS_ITALIC)
        return "xbi"
    mt = re.match(r"r?mt2?(mi|sy|ex|ms)([a-z0-9]{0,3})$", f)         # MathTime: MTMI, MTMIB, MTSYN, MTEX, MT2MIT
    if mt:
        return "x" + ("b" if re.match(r"[bh]", mt.group(2)) else "") + ("i" if mt.group(1) == "mi" else "")
    # BLEX: MathTime's big extension (\\biggl[, \\big/ in displays: board lib:3fe71b4ef018 p328, 7 style findings, - x)
    return (("x" if re.search(r"eurm|eusm|eufm|euex|cmmi|cmsy|cmex|msbm|msam|lmmath|lm(?:mi|sy|ex)\d|^blex$|^lasyb?\d+$", f) else "")
            # Elsevier's AdvTT<hash> names (pomp_2024 p13): no typewriter in "AdvTT74b11a14", and a face by its .I/.B
            + ("m" if re.search(r"mono|monl|courier|cmtt|inconsolata|typewriter|(?<!adv)tt\d|^t1?xb?tt$|^txb?tt$", f) else "")
            # Bd, Adobe's short bold, by its capital B (a lowercase hash like AdvTT's has none): AdvCaeciliaBdIt read
            # italic only, a bold-italic affiliation line met as an italic one (held-out lib:23273a9ca353 p1)
            + ("b" if re.search(r"bold|medi|bx|black|semibold|demi|^t1?xbtt$|^advtt\w+\.b(?:i)?$", f)
               or re.search(r"Bd(?![a-z])", bare) else "")
            + ("i" if re.search(r"ital|obli|ti\d|(?<!de)mi\d|slant|it$|^cm(?:bx)?sl|^cmss(?:bxo|i)\d|^advtt\w+\.b?i$", f)
               else "")   # Demi3: no mi3; CMSL, CMBXSL, CMSLTT, CMSSI, CMSSBXO slanted
            + ("c" if re.search(r"smallca|small-caps|csc\d", f) else ""))


@functools.lru_cache(maxsize=None)
def found(rx: str, s: str) -> bool:
    """bool(re.search(rx, s)), remembered: the per-glyph tests ask it of a page's few font names, once per glyph
    (board 191, 20 pages: 3.2 million re lookups, 0.16 s a page in re's own cache alone)"""
    return bool(re.search(rx, s))


@functools.lru_cache(maxsize=None)
def glyph_face(glyph: str) -> str:
    """the face a glyph's NAME adds to its font's: a small capital (e.sc, q.sc_u.sc) is c. Libertine keeps its small
    caps in the text font's own program, so the font name reads plain (board 1805.01788 p3: 56 small capitals of an
    acmart definition head, LinLibertineT, read as plain letters and flagged as glyph findings)"""
    return "c" if re.search(r"\.(?:sc|smcp|c2sc)(?:$|[._])", glyph or "") else ""


def name_letters(glyph: str) -> str:
    """the letters a composite glyph's NAME spells, one per part (q.sc_u.sc -> qu, f_f_i -> ffi), or "" when a part
    is not one letter (uni00E9, a.alt is one part)"""
    parts = [p.split(".")[0] for p in (glyph or "").split("_")]
    return "".join(parts) if len(parts) > 1 and all(len(p) == 1 for p in parts) else ""


#: what a glyph named so draws, for a character the PDF has no map for (U+FFFD): the base of a TeX extension font's
#: name, after its size suffix (CMEX, txexs, MTEX, BLEX: parenleftbig, summationdisplay.1, radicalBig, hatwide).
#: Pieces of an extensible delimiter (barex, parenlefttp, bracketleftbt, ...) draw no one character and stay U+FFFD,
#: except the vertical bar's: a stack of vextendsingle is one |, its pieces beyond the paired one are that bar's
#: (`stacked_pieces`; eqlists' verified lines: 116 rendered pieces and 39 page | unpaired on 4 rows, \left|...\right|).
#: MathTime's italic capital Greek (Gamma1, Lambda1) and its vector arrow (arrowrightnosp) are their characters
#: (the same lines: 124 and 88 page glyphs without a map)
GLYPH_NAMED = {
    "vextendsingle": "|", "vextenddouble": "&#x2016;", "arrowrightnosp": "&#x20d7;",
    "Gamma1": "&#x393;", "Delta1": "&#x394;", "Theta1": "&#x398;", "Lambda1": "&#x39b;", "Xi1": "&#x39e;",
    "Pi1": "&#x3a0;", "Sigma1": "&#x3a3;", "Upsilon1": "&#x3a5;", "Phi1": "&#x3a6;", "Psi1": "&#x3a8;",
    "Omega1": "&#x3a9;",
    "parenleft": "(", "parenright": ")", "bracketleft": "[", "bracketright": "]", "braceleft": "{",
    "braceright": "}", "slash": "/", "backslash": "\\", "angbracketleft": "&#x27e8;", "angbracketright": "&#x27e9;",
    "floorleft": "&#x230a;", "floorright": "&#x230b;", "ceilingleft": "&#x2308;", "ceilingright": "&#x2309;",
    "radical": "&#x221a;", "summation": "&#x2211;", "product": "&#x220f;", "coproduct": "&#x2210;",
    "integral": "&#x222b;", "contintegral": "&#x222e;", "union": "&#x22c3;", "intersection": "&#x22c2;",
    "unionmulti": "&#x2a04;", "logicaland": "&#x22c0;", "logicalor": "&#x22c1;", "circleplus": "&#x2a01;",
    "circlemultiply": "&#x2a02;", "circledot": "&#x2a00;", "hat": "&#x2c6;", "tilde": "&#x2dc;",
}
GLYPH_SIZE = re.compile(r"(?:big|Big|bigg|Bigg|text|display|wide|wider|widest)?(?:\.\d+)?$")


def glyph_named(name: str) -> str:
    """the character a TeX extension glyph's name draws, or "" (parenleftBig -> "(", summationdisplay.1 -> U+2211)"""
    return GLYPH_NAMED.get(GLYPH_SIZE.sub("", name or "", count=1), "")


#: TeX maths glyph names Adobe's glyph list does not have, with the character each draws: written from the fonts' own
#: tables (cmsy10, cmmi10, cmex10 in The TeXbook's appendix F; lmsy10's two slanted relations), not from any reading's
#: map. A piece that draws no one character (a hook of \\hookrightarrow, an extensible's pieces, \\vec's and a tie's
#: accents, cmsy's mapsto, which is \\mapsto's bar before its arrow) is left out and stays U+FFFD: as U+21A6 the bar competed
#: as a whole character (held-out lib:2e7715ad935a p202: 2 bars flagged and their arrows' ink worse)
TEX_GLYPH_NAMES = {
    "diamondmath": "&#x22c4;", "circleminus": "&#x2296;", "circledivide": "&#x2298;", "circlecopyrt": "&#x25ef;",
    "equivasymptotic": "&#x224d;", "precedesequal": "&#x2aaf;", "followsequal": "&#x2ab0;", "lessmuch": "&#x226a;",
    "greatermuch": "&#x226b;", "follows": "&#x227b;", "arrownortheast": "&#x2197;", "arrowsoutheast": "&#x2198;",
    "similarequal": "&#x2243;", "arrownorthwest": "&#x2196;", "arrowsouthwest": "&#x2199;", "prime": "&#x2032;",
    "owner": "&#x220b;", "triangle": "&#x25b3;", "triangleinv": "&#x25bd;", "negationslash": "&#x338;",
    "Rfractur": "&#x211c;", "Ifractur": "&#x2111;", "latticetop": "&#x22a4;",
    "turnstileleft": "&#x22a2;", "turnstileright": "&#x22a3;", "bardbl": "&#x2016;", "arrowbothv": "&#x2195;",
    "arrowdblbothv": "&#x21d5;", "wreathproduct": "&#x2240;", "unionsq": "&#x2294;", "intersectionsq": "&#x2293;",
    "subsetsqequal": "&#x2291;", "supersetsqequal": "&#x2292;", "lessorequalslant": "&#x2a7d;",
    "greaterorequalslant": "&#x2a7e;",
    "epsilon1": "&#x3b5;", "pi1": "&#x3d6;", "rho1": "&#x3f1;", "arrowlefttophalf": "&#x21bc;",
    "arrowleftbothalf": "&#x21bd;", "arrowrighttophalf": "&#x21c0;", "arrowrightbothalf": "&#x21c1;",
    "triangleright": "&#x25b7;", "triangleleft": "&#x25c1;", "star": "&#x22c6;", "flat": "&#x266d;",
    "natural": "&#x266e;", "sharp": "&#x266f;", "slurbelow": "&#x2323;", "slurabove": "&#x2322;",
    "lscript": "&#x2113;",
    "unionsqtext": "&#x2a06;", "unionsqdisplay": "&#x2a06;",
    "colonequal": "&#x2254;",                                           # txfonts' and pxfonts' \\coloneqq
}
#: MathTime Pro 2's symbol and extension fonts name each code by its ASCII position (NUL, SOH, ..., SI below 32,
#: "seven" for 55) and lay them out as cmsy and cmex do: SI is cmsy's code 15, the bullet (board lib:3c16fac66fdd p370: 6 list
#: bullets in MT2SYT unpaired; held-out lib:2e7715ad935a p202: MT2EXA's NUL and SOH, cmex's \\bigl( and \\bigr))
CONTROL_NAMES = ("NUL SOH STX ETX EOT ENQ ACK BEL BS HT LF VT FF CR SO SI "
                 "DLE DC1 DC2 DC3 DC4 NAK SYN ETB CAN EM SUB ESC FS GS RS US").split()
MT2_LAYOUT = (("MT2SY", "cmsy10"), ("MT2EX", "cmex10"))


@functools.lru_cache(maxsize=None)
def afm_names(font: str) -> dict:
    """code -> glyph name of a TeX font's AFM in the TeX tree; {} where it has none"""
    path = kpse.which(font + ".afm").strip()
    if not path:
        return {}
    with open(path, encoding="latin-1") as fh:
        return {int(m[1]): m[2] for m in re.finditer(r"^C (\d+) ; WX \S+ ; N (\S+)", fh.read(), re.M)}


def name_drawn(name: str, font: str = "") -> str:
    """the character a glyph with no Unicode draws, by its name, or "": a TeX extension glyph's (`glyph_named`), a TeX
    maths name (`TEX_GLYPH_NAMES`), uniXXXX, else Adobe's glyph list. A MathTime Pro 2 control name is first read as
    the cmsy or cmex glyph at its code (`MT2_LAYOUT`)"""
    name = name or ""
    ref = next((r for p, r in MT2_LAYOUT if font.split("+")[-1].startswith(p)), None)
    if ref:                                          # every name is a code position, "seven" too (code 55)
        u = name_char(name) or ""
        code = CONTROL_NAMES.index(name) if name in CONTROL_NAMES else ord(u) if len(u) == 1 and ord(u) < 128 else None
        name = afm_names(ref).get(code, "") if code is not None else name
        if not name:
            return ""
    elif name in CONTROL_NAMES:
        return ""
    name = re.sub(r"(?<=[a-z])Alt\d*$", "", name)      # a font's alternate form of a named glyph (pxsys emptysetAlt2)
    ch = glyph_named(name) or TEX_GLYPH_NAMES.get(name, "")
    if ch:
        return ch
    u = name_char(name) or ""                        # Adobe's glyph list, uniXXXX; not its private-use pieces
    if len(u) != 1 or not u.strip() or 0xe000 <= ord(u) <= 0xf8ff:
        return ""
    return html.escape(u, quote=True) if 32 < ord(u) < 127 else "&#x%x;" % ord(u)


#: fonts that draw a picture, not characters: Xy-pic's diagram pieces (XYDASH, XYATIP, XYBTIP, ...) and LaTeX's
#: picture-mode lines and circles. A glyph of theirs with no Unicode is drawing, as a Type 3 mark with no usable name
#: is (`picture_glyphs`; held-out arxiv.1102.1889 p37: 20 Xy-pic pieces unpaired a column)
PICTURE_FONT = re.compile(r"^(?:XY[A-Z]+\d+|LINEW?10|LCIRCLEW?10)$")


def picture_glyphs(cs: list, traced: list, type3: set) -> tuple:
    """(characters, the page's U+FFFD glyphs that draw a picture): in a picture font (`PICTURE_FONT`), or in a Type 3
    font (`type3`: its names without the subset prefix; or nameless, "Type3 (201 0 R)") all of whose glyphs on the page
    are U+FFFD under names that say no character (`name_drawn`): a text font's letters name themselves (outside
    arxiv.1507.08039 p11: four nameless Type 3 fonts, 162 marks named "0")"""
    TA = Origins(traced)
    face = lambda c: str(c[7]).split("+")[-1]
    name = lambda c: (TA.get(c[1], c[2], c[0]) or ("", ""))[1]
    # a bare number is a glyph's index, not a digit: mutool reads it as no character (the marks named "0")
    blank = lambda c: c[0] == "&#xfffd;" and (re.fullmatch(r"\d+", name(c)) or not name_drawn(name(c), str(c[7])))
    t3 = collections.defaultdict(list)
    for c in cs:
        if face(c) in type3 or re.fullmatch(r"Type3 \(\d+ \d+ R\)", face(c)):
            t3[face(c)].append(c)
    marks = {f for f, g in t3.items() if all(blank(c) for c in g)}  # every glyph of the font: no text font's
    keep, drawn = [], []
    for c in cs:
        (drawn if c[0] == "&#xfffd;" and (PICTURE_FONT.match(face(c)) or face(c) in marks) else keep).append(c)
    return keep, drawn


#: the extension fonts whose | and ‖ are pieces of an extensible bar (`stacked_pieces`)
EXT_FONT = re.compile(r"CMEX|MTEX|MT2EX|txex|BLEX|esint|LMMathExtension|cmex")
STACKED = ("|", "&#x2016;")
#: the extenders of a built delimiter, each with the pieces of its own delimiter (`stacked_pieces`): Unicode's ⎛⎜⎝
#: ⎞⎟⎠ ⎡⎢⎣ ⎤⎥⎦ ⎧⎨⎩⎪ ⎫⎬⎭⎪ and the integral's ⌠⎮⌡
EXTENDERS = {"\u239c": "\u239b\u239c\u239d", "\u239f": "\u239e\u239f\u23a0", "\u23a2": "\u23a1\u23a2\u23a3",
             "\u23a5": "\u23a4\u23a5\u23a6", "\u23aa": "\u23a7\u23a8\u23a9\u23aa\u23ab\u23ac\u23ad",
             "\u23ae": "\u2320\u23ae\u2321"}


#: an arrow a page draws as a path (Xy-pic, TikZ), not as a glyph: the text of the arrow glyph of each direction, and the
#: shaft pieces TeX joins to a long one (\\relbar: \\longrightarrow is a minus overlapping an arrow)
ARROWS = {"\u2192": (1, ""), "\u27f6": (1, ""), "\u2190": (-1, ""), "\u27f5": (-1, ""),
          "\u21d2": (1, "double"), "\u27f9": (1, "double"), "\u21d0": (-1, "double"), "\u27f8": (-1, "double"),
          "\u21a0": (1, "heads"), "\u219e": (-1, "heads")}                    # (direction, drawn_arrows' kind)
SHAFT = {"": ("-", "\u2212"), "double": ("=",), "heads": ()}
PATH = re.compile(r'<(stroke|fill)_path\b([^>]*)>(.*?)</\1_path>', re.S)
IMAGE = re.compile(r'<fill_image(?:_mask)?\b[^>]*transform="([^"]+)"')
STEP = re.compile(r'<(moveto|lineto|curveto|closepath)\b([^>]*)/>')


def drawn_paths(text: str) -> list:
    """[(kind, dashed, points in pt, curved)] of the paths of one page of `mutool trace`, in their order, and of its
    images' corners: the points the pen goes through, a curve's end and not its controls. A white path's kind is
    "white": it shows nothing itself, but over a thicker black line it leaves two (drawn_arrows)"""
    out = []
    for kind, attr, body in PATH.findall(text):
        m, ink = re.search(r'transform="([^"]+)"', attr), re.search(r' color="([^"]*)"', attr)
        space = re.search(r'colorspace="([^"]*)"', attr)
        if not m:
            continue
        if ink and space and "CMYK" not in space[1] and all(float(v) >= 1 for v in ink[1].split()):
            kind = "white"
        a, b, c, d, e, f = (float(v) for v in m[1].split())
        pts, curved = [], False
        for n, at in STEP.findall(body):
            if n == "closepath":
                continue
            v = dict(re.findall(r'(\w+)="([^"]+)"', at))
            x, y = (float(v["x3"]), float(v["y3"])) if n == "curveto" else (float(v["x"]), float(v["y"]))
            curved = curved or n == "curveto"
            pts.append((x * a + y * c + e, x * b + y * d + f))
        if len(pts) > 1 and max(abs(u - w) for u, w in zip(pts[0], pts[-1])) < 1e-6:
            pts.pop()
        if pts:
            out.append((kind, "dash=" in attr, pts, curved))
    for t in IMAGE.findall(text):                     # dvips and Distiller draw a rule as an image of one pixel
        a, b, c, d, e, f = (float(v) for v in t.split())
        out.append(("image", False, [(e, f), (a + e, b + f), (a + c + e, b + d + f), (c + e, d + f)], False))
    return out


CLIPPED = re.compile(r'<clip_path\b[^>]*transform="([^"]+)"[^>]*>(.*?)</clip_path>|<(clip_(?!path)\w+|begin_mask)\b|<(pop_clip)\b|'
                     r'<(?:stroke|fill)_path\b[^>]*>.*?</(?:stroke|fill)_path>|<fill_image(?:_mask)?\b[^>]*>', re.S)


def visible(text: str) -> str:
    """one page of `mutool trace` without the paths and images that lie wholly outside the clip they are drawn in: a
    figure's parts cut off at its frame (arxiv.1407.4737 p20 has two in a formula below the figure). A clip is taken
    by its box, which shows too much and never too little; one that is no path (text, a mask) cuts nothing"""
    stack, out, last = [(-1e9, -1e9, 1e9, 1e9)], [], 0
    for m in CLIPPED.finditer(text):
        if m[1]:
            a, b, c, d, e, f = (float(v) for v in m[1].split())
            at = [{k: float(v) for k, v in re.findall(r'(\w+)="([^"]+)"', q)} for _, q in STEP.findall(m[2])]
            xy = [(v["x" + n], v["y" + n]) for v in at for n in ("", "1", "2", "3") if "x" + n in v]
            xs, ys = [x * a + y * c + e for x, y in xy], [x * b + y * d + f for x, y in xy]
            o = stack[-1]
            stack.append((max(o[0], min(xs)), max(o[1], min(ys)), min(o[2], max(xs)), min(o[3], max(ys))) if xy
                         else (0.0, 0.0, -1.0, -1.0))
        elif m[3]:
            stack.append(stack[-1])
        elif m[4]:
            if len(stack) > 1:
                stack.pop()
        else:
            o = stack[-1]
            pts = [p for _, _, q, _ in drawn_paths(m[0]) for p in q]
            if pts and (max(p[0] for p in pts) < o[0] - 0.5 or min(p[0] for p in pts) > o[2] + 0.5
                        or max(p[1] for p in pts) < o[1] - 0.5 or min(p[1] for p in pts) > o[3] + 0.5):
                out.append(text[last:m.start()])
                last = m.end()
    return "".join(out) + text[last:]


def drawn_arrows(text: str) -> tuple:
    """(arrows, the boxes of the page's other paths) of one page of `mutool trace`. A horizontal arrow is (direction,
    tail x, tip x, y, kind) in pt: a stroked straight line, and at one end of it a tip, filled or stroked -- two
    corners as far above the line as below it, every other point on the line, the foremost beyond the line's end. The
    page alone decides; no reading is looked at. A tip's design is not compared: 2002.06055 p42 prints a filled one of
    4 corners, and its author's source sets a stroked one of two curves with today's tikz-cd. `kind`: "" a plain arrow,
    else what makes it another one, joined with "+": "dashed"; "double" (a white line over the black one, as TikZ draws
    a \\Rightarrow: held-out lib:45f88c7592a6 p159); "heads" (a second tip behind the first, a \\twoheadrightarrow);
    "both" (a tip at both ends); at the other end "bar" (a straight path: \\mapsto), "hook" or "hook'" (one above or
    below the line), "tail" (any other; its path is among the others too, as one tail is not told from another)"""
    paths = drawn_paths(text)
    white, unread = [(n, p[2]) for n, p in enumerate(paths) if p[0] == "white"], set()
    box = lambda pts: (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
    boxes = [box(p[2]) for p in paths]
    lines = [k for k, (kind, _, pts, curved) in enumerate(paths) if kind == "stroke" and len(pts) == 2 and not curved
             and abs(pts[0][1] - pts[1][1]) <= 0.05 and abs(pts[0][0] - pts[1][0]) > 1]
    out, used = [], set()
    for n in lines:
        x0, x1, y = boxes[n][0], boxes[n][2], paths[n][2][0][1]
        tips, behind, at = [], [], {1: set(), -1: set()}
        for k, (_, _, pts, _) in enumerate(paths):
            bx = boxes[k]
            if (k == n or paths[k][0] == "white" or bx[3] < y - 0.5 or bx[1] > y + 0.5 or bx[3] - bx[1] > 12
                    or bx[2] - bx[0] > 12):
                continue
            for way, end in ((1, x1), (-1, x0)):
                if bx[0] - 1 <= end <= bx[2] + 1:
                    at[way].add(k)
            on = sorted(p[0] for p in pts if abs(p[1] - y) <= 0.1)
            off = [p for p in pts if abs(p[1] - y) > 0.1]
            if (len(off) != 2 or not on or abs(off[0][1] + off[1][1] - 2 * y) > 0.1
                    or abs(off[0][0] - off[1][0]) > 0.1):
                continue
            wing = off[0][0]
            for way, end, apex in ((1, x1, on[-1]), (-1, x0, on[0])):
                if not 0 < (apex - wing) * way <= 8:
                    continue
                # the line ends inside the tip: between its wings and its corner
                if (apex - end) * way >= -0.1 and (end - wing) * way >= -0.1:
                    tips.append((way, apex, k))
                elif 0 < (end - apex) * way <= 6:             # on the line, just behind its end
                    behind.append((way, apex, k))
        if not tips:
            continue
        way = max(t[0] for t in tips)                 # a tip at both ends points right, whichever is drawn first
        apex = max((t[1] for t in tips if t[0] == way), key=lambda v: v * way)
        same = [t for t in tips + behind if t[0] == way]
        heads = {t[2] for t in same}
        back = {t[2] for t in tips if t[0] != way}
        tail = at[-way] - heads - back
        kind = ["dashed"] * paths[n][1] + ["double"] * any(
            m > n and len(p) == 2 and all(abs(u - v) <= 0.1 for a, b in zip(sorted(p), sorted(paths[n][2]))
                                          for u, v in zip(a, b)) for m, p in white)
        # one tip filled and stroked is two paths with one corner
        kind += ["heads"] * any(abs(t[1] - apex) > 0.5 for t in same) + ["both"] * bool(back)
        for k in sorted(tail):
            up, down = y - boxes[k][1], boxes[k][3] - y
            kind.append("bar" if len(paths[k][2]) == 2 and not paths[k][3] else
                        "hook" if up > 4 * max(down, 0.1) else "hook'" if down > 4 * max(up, 0.1) else "tail")
            if kind[-1] == "tail":                    # which one is not told: it stays a path nothing compares
                unread.add(k)
        out.append((way, x0 if way > 0 else x1, apex, y, "+".join(sorted(kind))))
        used |= {n} | heads | back | tail
    return out, [b for k, b in enumerate(boxes) if (k not in used or k in unread) and paths[k][0] != "white"]


def uncompared(others: list, region: tuple, rules: list) -> int:
    """how many of a side's drawn paths (boxes in pt) in a region (px) neither the glyphs, the rules nor the arrows
    compare: every one but the flat ones that lie on a rule (px boxes) of that side: a diagonal, a curve, a frame's
    upright, a line the judge takes for no rule. A region is as tight as its glyphs, and a frame stands outside it
    (arxiv.2006.07859 p1: 2 pt), so a path counts that comes within 4 pt of it: \\fboxsep and the line"""
    n, pad = 0, 4 * S
    for x0, y0, x1, y1 in others:
        x0, y0, x1, y1 = (v * S for v in (x0, y0, x1, y1))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if x1 < region[0] - pad or x0 > region[2] + pad or y1 < region[1] - pad or y0 > region[3] + pad:
            continue
        if y1 - y0 <= 8 and any(r[0] - 2 <= cx <= r[2] + 2 and r[1] - 2 <= cy <= r[3] + 2 for r in rules):
            continue
        n += 1
    return n


STROKE_SIDE, STROKE_END, STROKE_LEAST = 1.3, 2.5, 2.0     # pt: CONTRACT "drawn strokes"
BAR_END = 1.0                                            # a horizontal bar's: it has no tip


def straight_strokes(paths: list, region=None, arrows=(), least: float = 3.0) -> list:
    """the straight strokes (x0, y0, x1, y1 in pt) of drawn paths: a bar however it is drawn, the sides of a stroked
    frame, a bend by its ends. Left out: white paths, unless they lie on a filled area that is not white (slides:
    Uebung12 p2's fraction bars are white on black), filled shapes (an arrow's tip, a highlight), what is under `least` pt, a path that leaves `region` by more than 4 pt (a table's rule, a figure's axis: not the formula's), and the
    shafts and heads of `arrows`, which are compared as arrows"""
    out, grounds = [], []                             # the filled areas drawn so far
    for kind, _, pts, curved in paths:
        if len(pts) < 2:
            continue
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        if kind == "white":
            under = [k for k, q in grounds if q[0] <= x0 and x1 <= q[2] and q[1] <= y0 - 3 and y1 + 3 <= q[3]]
            if not under or under[-1] == "white":
                if min(x1 - x0, y1 - y0) > 6:
                    grounds.append((kind, (x0, y0, x1, y1)))
                continue
        elif kind in ("fill", "image") and min(x1 - x0, y1 - y0) > 6:
            grounds.append((kind, (x0, y0, x1, y1)))
        if region and (x0 < region[0] - 4 or x1 > region[2] + 4 or y0 < region[1] - 4 or y1 > region[3] + 4):
            continue
        if max(x1 - x0, y1 - y0) <= 7 and any(abs((x0 + x1) / 2 - t) <= 3 and abs((y0 + y1) / 2 - a[3]) <= 1.5
                                              for a in arrows for t in a[1:3]):
            continue                                      # its head, or the bar of a \\mapsto
        if min(x1 - x0, y1 - y0) <= 1.5:
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if y1 - y0 <= 1.5 and any(abs(a[3] - cy) <= 0.5 and min(a[1], a[2]) - 1 <= x0 and x1 <= max(a[1], a[2]) + 1
                                      for a in arrows):
                continue
            new = [(cx, y0, cx, y1)] if y1 - y0 > x1 - x0 else [(x0, cy, x1, cy)]
        elif kind != "stroke" or max(x1 - x0, y1 - y0) <= 8:
            continue
        elif curved:
            new = [(*pts[0], *pts[-1])]
        else:
            new = [(*p, *q) for p, q in zip(pts, pts[1:] + (pts[:1] if len(pts) > 2 else []))]
        out += [s if s[:2] <= s[2:] else s[2:] + s[:2] for s in new if math.dist(s[:2], s[2:]) >= least]   # left to right
    return out


def stroke_places(stroke: tuple, pairs: list) -> list:
    """a rendered stroke where the page may have it: moved as the 4 nearest paired glyphs are (their median), as the
    nearest one left of it in its rows, and as the nearest one right of it. Two columns of an array stand up to 1.25 pt
    differently on page and rendering (arxiv.1511.08771 p97), and the bar between them may follow either"""
    x0, y0, x1, y1 = stroke
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    near = sorted(pairs, key=lambda p: abs(p[1][1] - cx) + abs(p[1][2] - cy))
    row = [p for p in near if min(y0, y1) - 2 <= p[1][2] <= max(y0, y1) + 2]
    dy = statistics.median(a[2] - b[2] for a, b in near[:4])
    dxs = [statistics.median(a[1] - b[1] for a, b in near[:4])]
    for side in ([p for p in row if p[1][1] < cx][:1], [p for p in row if p[1][1] >= cx][:1]):
        dxs += [a[1] - b[1] for a, b in side]
    out = [(x0 + dx, y0 + dy, x1 + dx, y1 + dy) for dx in dxs]
    if abs(y0 - y1) < 0.01:                           # a bar is as long as what it covers, in the faces at hand: each
        at = [p for p in near if abs(p[1][2] - cy) <= 15 and x0 - 2 <= (p[1][3] + p[1][5]) / 2 <= x1 + 2]     # end goes
        if at:                                        # with the outermost glyph over or under it (lib:58b03e9a7cdb p263)
            left, right = min(at, key=lambda p: p[1][3]), max(at, key=lambda p: p[1][5])
            q = (x0 + left[0][3] - left[1][3], y0 + dy, x1 + right[0][5] - right[1][5], y1 + dy)
            out += [q] if q[2] - q[0] > 1 else []
        # and as the nearest glyph over it and the nearest one under it are: of the 4 nearest two may be the next row's,
        # and the median between two rows is no place at all (arxiv.2103.01507 p122: 286 px off)
        for side in ([p for p in at if p[1][2] < cy], [p for p in at if p[1][2] >= cy]):
            for a, b in sorted(side, key=lambda p: abs(p[1][2] - cy))[:1]:
                dx, dy = a[1] - b[1], a[2] - b[2]
                out.append((x0 + dx, y0 + dy, x1 + dx, y1 + dy))
    return out


def uncovered(stroke: tuple, others: list, side: float = STROKE_SIDE) -> float:
    """the length (pt) of a stroke that no stroke of `others` runs along within `side`. Covered length and not a
    number of strokes: a bar over six rows is six paths on one side and two on the other. STROKE_END (a quarter of a
    short one) at each end is not asked: an arrow's shaft ends somewhere inside its tip. Of a horizontal bar BAR_END:
    horizontal arrows are not among these strokes, and an \\overline over f for one over fg is 4 pt short"""
    x0, y0, x1, y1 = stroke
    length = math.dist((x0, y0), (x1, y1))
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    end = min(BAR_END if abs(uy) < 0.01 else STROKE_END, length / 4)
    n, bare = max(2, int((length - 2 * end) / 0.5) + 1), 0
    for k in range(n):
        d = end + (length - 2 * end) * k / (n - 1)
        px, py = x0 + ux * d, y0 + uy * d
        for a, b, c, e in others:
            m = math.dist((a, b), (c, e))
            vx, vy = (c - a) / m, (e - b) / m
            if (abs(vx * ux + vy * uy) >= 0.97 and -0.5 <= (px - a) * vx + (py - b) * vy <= m + 0.5
                    and abs((px - a) * vy - (py - b) * vx) <= side):
                break
        else:
            bare += 1
    return (length - 2 * end) * bare / n


FRAME_ROOM = 8.0      # pt: \\fboxsep, \\arraycolsep and the like are the setter's, a frame's place round its formula is not asked


def frames(found: list) -> list:
    """[(box, its four strokes)]: two uprights and two horizontal strokes whose ends meet within 1 pt"""
    flat = [s for s in found if abs(s[1] - s[3]) < 0.01]
    tall = [(s[0], min(s[1], s[3]), s[2], max(s[1], s[3])) for s in found if abs(s[0] - s[2]) < 0.01]
    raw = {(q[0], min(q[1], q[3]), q[2], max(q[1], q[3])): q for q in found}
    out = []
    for u in tall:
        for v in tall:
            if v[0] - u[0] < 3 or abs(u[1] - v[1]) > 1 or abs(u[3] - v[3]) > 1:
                continue
            ends = [[f for f in flat if abs(f[1] - y) <= 1 and abs(f[0] - u[0]) <= 1 and abs(f[2] - v[0]) <= 1]
                    for y in (u[1], u[3])]
            if all(ends) and ends[0][0] is not ends[1][0]:
                out.append(((u[0], u[1], v[0], u[3]), [raw[u], raw[v], ends[0][0], ends[1][0]]))
    return out


def stroke_line(stroke: tuple, own: tuple, boxes: list) -> bool:
    """whether a page stroke (pt) is the line's with the box `own` (px): its middle lies in it, or in no other line's"""
    x, y = (stroke[0] + stroke[2]) / 2 * S, (stroke[1] + stroke[3]) / 2 * S
    inside = lambda q: q[0] <= x <= q[2] and q[1] <= y <= q[3]
    return inside(own) or not any(inside(q) for q in boxes if tuple(q) != tuple(own))


def page_strokes(paths: list, own: tuple, boxes: list, arrows: list, others: list) -> list:
    """the drawn strokes (pt) of the page that are the line's with the box `own` (px): within 4 pt of it, no other line's
    (stroke_line), no rule the raster comparison gave to another line (`others`, pt), and the frame round it, which may
    stand 3 + 5 pt and the line's own thickness away (\\fboxsep, \\arraycolsep: lib:c57ac038ae5f p293)"""
    box = [v / S for v in own]
    out = [q for q in straight_strokes(paths, box, arrows) if stroke_line(q, own, boxes)
           and not (abs(q[1] - q[3]) < 0.01 and any(abs((r[1] + r[3]) / 2 - q[1]) <= 1.5 and r[0] < q[2] and r[2] > q[0]
                                                    for r in others))]
    wide = straight_strokes(paths, [box[0] - 8, box[1] - 8, box[2] + 8, box[3] + 8], arrows)
    for edge, sides in frames(wide):
        if edge[0] <= box[0] + 1 and edge[1] <= box[1] + 1 and edge[2] >= box[2] - 1 and edge[3] >= box[3] - 1:
            out += [q for q in sides if q not in out]
    return out


def level(s: tuple) -> bool:
    return abs(s[1] - s[3]) < 0.01


def lies(s: tuple, q: tuple, pad: float) -> bool:
    """whether the box of a stroke and the box `q` meet within `pad` pt"""
    return (min(s[0], s[2]) <= q[2] + pad and max(s[0], s[2]) >= q[0] - pad
            and min(s[1], s[3]) <= q[3] + pad and max(s[1], s[3]) >= q[1] - pad)


def shared(s: tuple, q: tuple) -> float:
    return min(s[2], q[2]) - max(s[0], q[0])


def off_ink(page: list, on_ink: list) -> list:
    """the page strokes that are no accent's and no bar's ink (`on_ink`, stroke_findings): those are compared as glyphs"""
    return [s for s in page if not any(
        lies(s, q, 2) and (shared(s, q) >= 0.5 * min(s[2] - s[0], q[2] - q[0]) if level(s) else q[3] - q[1] > q[2] - q[0])
        for q in on_ink)]


def strokes_asked(page: list, ruled=(), on_ink=()) -> int:
    """the page strokes stroke_findings asks for that no other count holds (JUDGE1 strokes_a, below the line of the
    residual): without accents and bars on ink, without the bars already in rules_a (`ruled`), a frame as one"""
    page, n = off_ink(page, on_ink), 0
    for _, sides in frames(page):
        n += 1
        page = [s for s in page if not any(s is q for q in sides)]
    return n + sum(not (level(s) and any(abs((q[1] + q[3]) / 2 - s[1]) <= 1.5 and shared(s, q) > 0.5 * (s[2] - s[0]) for q in ruled))
                   for s in page)


def settled(placed: list, page: list) -> tuple:
    """(the reading's strokes, each horizontal one with the one place it has; for each the page strokes that may cover
    it). A bar with several places (stroke_places) could else cover two bars of the page, its own and the next row's
    that the reading lacks. The bars are matched, page to reading, as many as go (augmenting paths), so a right reading
    keeps every bar; a bar that matches none, a piece of one, stands where most of it is covered. What another bar is
    matched to covers it only if the two lie on one line of the rendering, pieces of one bar or one drawn twice"""
    room = lambda s: min(STROKE_LEAST, 0.5 * math.dist(s[:2], s[2:]))
    flat = [k for k, (s, _) in enumerate(placed) if level(s)]
    bars = [j for j, s in enumerate(page) if level(s)]
    edges = {k: [(j, q) for q in placed[k][1] for j in bars
                 if abs(page[j][1] - q[1]) <= STROKE_SIDE and shared(page[j], q) > 0
                 and uncovered(page[j], [q]) < room(page[j]) and uncovered(q, [page[j]]) < room(q)] for k in flat}
    partner = {}                                          # page bar: (reading bar, its place)

    def match(k, tried):
        for j, q in edges[k]:
            if j not in tried:
                tried.add(j)
                if j not in partner or match(partner[j][0], tried):
                    partner[j] = (k, q)
                    return True
        return False
    for k in flat:
        match(k, set())
    at = {k: (j, q) for j, (k, q) in partner.items()}
    beside = lambda a, b: abs(a[1] - b[1]) <= STROKE_SIDE and shared(a, b) >= -1
    out, free = [], []
    for k, (s, places) in enumerate(placed):
        mine = page
        if k in edges:
            mine = [t for j, t in enumerate(page) if j not in partner or partner[j][0] == k
                    or beside(s, placed[partner[j][0]][0])]
            places = [at[k][1]] if k in at else [min(places, key=lambda q: uncovered(q, mine))]
        out.append((s, places))
        free.append(mine)
    return out, free


def adrift(stroke: tuple, k: int, pairs: list, off: int) -> bool:
    """whether a stroke (k 0: the page's, 1: the reading's) has no place to be looked for: more than half of the line's
    paired glyphs (`off` of them) do not match and the 4 nearest, which would place it, contradict each other by more than a stroke's
    tolerance. Either alone is not enough: a right reading has two columns or rows apart, or another face in place"""
    if 2 * off <= len(pairs):
        return False
    cx, cy = (stroke[0] + stroke[2]) / 2, (stroke[1] + stroke[3]) / 2
    near = sorted(pairs, key=lambda p: abs(p[k][1] - cx) + abs(p[k][2] - cy))[:4]
    way = [[a[c] - b[c] for a, b in near] for c in (1, 2)]
    return any(max(w) - min(w) > STROKE_SIDE for w in way)


def stroke_findings(page: list, read: list, pairs: list, ruled: tuple = ((), ()), on_ink=(), told=(), flagged=(),
                    around=(), small: tuple = ((), ()), off: int = 0) -> list:
    """[(word, stroke)] of one formula, pt on the page: its drawn strokes against the reading's, each difference once.
    ruled: the rules the raster comparison took on the page, and in the reading at the place it gave them; on_ink: the
    quads of reading accents and bars paired with the page's ink; told: the boxes it reported; flagged: the quads of
    glyphs with a finding that counts in the residual (not those in a face TeX cannot set: the line could read exact). A frame is one object. A bar both comparisons know is asked for its length alone (\\overline
    over f for one over fg): its place has been judged by its row. Where a bar has a partner of another length or
    height and the glyphs at it are findings already (\\frac for \\tfrac; a root's sign, whose box ends where the bar
    starts: 0.5 pt of room), the bar adds nothing. around: all strokes of
    the page here, other lines' too: they are not missing in this line, and what stands on them is not invented (two
    lines of a reading over one formula: held-out lib:4333fb33b38b p51). small: the strokes of 2 to 3 pt, page's and
    reading's: not asked for, but there where the other side asks (a \\_ is 2.99 pt set and 3.12 on arxiv.2103.01507
    p211, a right reading). off: how many paired glyphs of the line do not match, counted or not (`adrift`)"""
    page, around = off_ink(page, on_ink), off_ink(around, on_ink)
    placed = [(s, stroke_places(s, pairs)) for s in read]
    out = []
    ours, theirs = frames(page), []
    for box, sides in frames(read):                   # a frame moves as a whole, with the glyphs in it
        within = [p for p in pairs if box[0] <= p[1][1] <= box[2] and box[1] <= p[1][2] <= box[3]] or pairs
        dx, dy = (statistics.median(a[k] - b[k] for a, b in within) for k in (1, 2))
        theirs.append(((box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy), sides))
    for mine, other, word in ((ours, theirs, "missing"), (theirs, ours + frames(around), "invented")):
        for box, sides in mine:
            gone = sides
            if not any(max(abs(u - v) for u, v in zip(box, q)) <= FRAME_ROOM for q, _ in other):
                again = word == "invented" and any(w == "missing" and lies(q, box, 0) for w, q in out)    # it stands elsewhere
                if not again and not any(lies(s, q, 1) for s in sides for q in told):
                    out.append((word, (box[0], box[1], box[2], box[3])))
                line = [(box[0], box[1], box[2], box[1]), (box[0], box[3], box[2], box[3]),
                        (box[0], box[1], box[0], box[3]), (box[2], box[1], box[2], box[3])]
                near = lambda s: uncovered(s, line, FRAME_ROOM) < 1      # what is left of it on the other side
                if word == "missing":
                    placed = [x for x in placed if not near(x[1][0])]
                else:
                    page = [s for s in page if not near(s)]
            if word == "missing":
                page = [s for s in page if not any(s is q for q in gone)]
            else:
                placed = [x for x in placed if not any(x[0] is q for q in gone)]
    known = [qs for _, qs in placed]                      # the raster comparison has its own place for each
    placed, free = settled(placed, page + [q for q in around if q not in page])
    every = [q for _, qs in placed for q in qs]
    little = [q for s in small[1] for q in stroke_places(s, pairs)]
    by_raster = [(q[0], (q[1] + q[3]) / 2, q[2], (q[1] + q[3]) / 2) for q in ruled[1]]

    def lone(s, places, others, known, raster, at=()):
        size = math.dist(s[:2], s[2:])
        if min(uncovered(q, others) for q in places) < min(STROKE_LEAST, 0.5 * size):
            return False
        if level(s) and any(abs((q[1] + q[3]) / 2 - t[1]) <= 1.5 and shared(t, q) > 0.5 * size
                            for t in at or places for q in known):
            return min(uncovered(q, others + raster, 4.0) for q in places) >= max(min(STROKE_LEAST, 0.5 * size), 0.05 * size)
        return True
    by_page = [(q[0], (q[1] + q[3]) / 2, q[2], (q[1] + q[3]) / 2) for q in ruled[0]]
    lost = [s for s in page if lone(s, [s], every + little, ruled[0], by_raster)]
    off = off if flagged else 0                           # without a finding that counts the line could read exact
    lost = [s for s in lost if not adrift(s, 0, pairs, off)]
    extra = [qs[0] for (s, qs), mine, at in zip(placed, free, known)
             if lone(s, qs, mine + list(small[0]), ruled[1], by_page, at) and not adrift(s, 1, pairs, off)]
    partner = lambda s, q: level(s) and level(q) and abs(s[1] - q[1]) <= 10 and shared(s, q) >= 0.5 * min(s[2] - s[0], q[2] - q[0])
    for word, some, other in (("missing", lost, every), ("invented", extra, page)):
        for s in some:
            if any(lies(s, q, 4 if level(s) else 1) for q in told):
                continue
            if word == "invented" and any(partner(s, q) for q in lost):
                continue                                  # the same bar as a missing one, elsewhere
            if any(partner(s, q) for q in other) and any(lies((s[0], s[1] - 10, s[2], s[1] + 10), q, 0.5) for q in flagged):
                continue
            out.append((word, s))
    return out


def same_place(pairs: list, x0, x1, y, arrow: tuple, tol: float) -> bool:
    """whether the rendered arrow from x0 to x1 at height y stands where the page draws `arrow`: no paired glyph of its
    row is left of one and right of the other, the nearest on each side are the same, and it is as high over them (tol,
    pt). A glyph is of the row if it comes within 0.4 of its size of the arrow's height on BOTH sides: a subscript whose
    top passes that height by 0.05 pt on one raster only (arxiv.2002.06055 p270) must not be a neighbour there alone,
    and an arrow shifted below the letters (its p23, 2103.01507 p294) touches none. A label on the arrow itself is on
    neither side"""
    _, tail, tip, ya, _ = arrow
    ends = ((min(tail, tip), max(tail, tip), ya), (x0, x1, y))
    near = {1: [], -1: []}
    for pq in pairs:
        way = []
        for g, (a, b, h) in zip(pq, ends):
            mid, pad = (g[3] + g[5]) / 2, 0.4 * (g[8] or 10.0)
            if not g[4] - pad < h < g[6] + pad:
                break
            way.append(-1 if mid < a else 1 if mid > b else 0)
        if len(way) < 2 or 0 in way:
            continue
        if way[0] != way[1]:
            return False
        near[way[0]].append(pq)
    here = []
    for way, row in near.items():
        # the gap to the arrow: the same glyph is the nearest on both sides, or one as near (a sub- and a superscript)
        gap = lambda pq, side: pq[side][3] if way > 0 else -pq[side][5]
        if row:
            # a subscript hangs as deep as its formula's other scripts make it (arxiv.2002.06055 p270: an F 1 pt deeper
            # than the page's): only the row's full-size glyphs say where the arrow stands
            full = max(max(p[0][8] or 10.0 for p in r) for r in near.values() if r)
            row = [p for p in row if (p[0][8] or 10.0) >= 0.85 * full]
        if row:
            first = [min(row, key=lambda pq: gap(pq, side)) for side in (0, 1)]
            if any(abs(gap(first[0], side) - gap(first[1], side)) > 1 for side in (0, 1)):
                return False
            here.append(first[1])
    if not here:
        return False
    if all(abs((ya - p[0][2]) - (y - p[1][2])) <= tol for p in here):
        return True
    # between two lines of a cell, the page's 17.5 pt apart and the reading's 14.5 (arxiv.2103.01507 p34, p127: a
    # reading does not state the pitch): as far between the lines next above and below it, the same on both sides
    big = max(p[0][8] or 10.0 for p in here)
    lines = [p for p in pairs if (p[0][8] or 10.0) >= 0.85 * big and abs(p[0][2] - ya) <= 2 * big]
    over, under = ([p for p in lines if (p[0][2] <= ya) == up and (p[1][2] <= y) == up] for up in (True, False))
    if not over or not under or len(over) + len(under) < len(lines):
        return False
    u, d = max(over, key=lambda p: p[0][2]), min(under, key=lambda p: p[0][2])
    return abs((ya - u[0][2]) - (y - u[1][2]) * (d[0][2] - u[0][2]) / (d[1][2] - u[1][2])) <= tol


def on_drawn(pairs: list, ub: list, drawn: list) -> tuple:
    """(unpaired B without the arrows the page draws, the number of those glyphs, the drawn arrows they took). An unpaired
    arrow glyph of the reading is the page's drawn arrow where it points the same way, is of its kind (ARROWS: plain,
    double, two heads; a drawn hook or \\mapsto is no glyph's) and stands at the same place
    (same_place, within a quarter of its size in height). One drawn arrow answers for one arrow. Its length is not
    compared: a drawn arrow has the length its author gave it. A minus TeX joined to the glyph (\\longrightarrow)
    goes with it"""
    left, gone, took = list(ub), 0, []
    for g in ub:
        way, kind = ARROWS.get(html.unescape(g[0]), (None, ""))
        if way is None:
            continue
        size = g[8] or 10.0
        whole, grown = [g], True
        while grown:
            grown = False
            for q in left:
                # MnSymbol's shaft has no character: a nameless glyph as flat as a line
                if ((html.unescape(q[0]) in SHAFT[kind] or q[0] == "&#xfffd;" and q[6] - q[4] <= 0.1 * size) and not
                        any(q is w for w in whole) and abs(q[2] - g[2]) <= 0.05
                        and any(q[3] < w[5] - 0.1 and q[5] > w[3] + 0.1 for w in whole)):
                    whole.append(q)
                    grown = True
        x0, x1 = min(q[3] for q in whole), max(q[5] for q in whole)
        for k, d in enumerate(drawn):                 # an arrow glyph is centred on TeX's maths axis
            if d[0] == way and d[4] == kind and k not in took and same_place(pairs, x0, x1, g[2] - 0.25 * size, d, 0.25 * size):
                took.append(k)
                left = [q for q in left if not any(q is w for w in whole)]
                gone += len(whole)
                break
    return left, gone, took


def drawn_alike(pairs: list, page: list, reading: list) -> tuple:
    """(the page's drawn arrows no drawn arrow of the reading answers, the reading's that answer none), as indices: one
    answers one, the same way and kind, at the same place, within 1 pt in height (both are drawn: 2002.06055 p42's author
    source lands on the page's own). Before, neither side's drawn arrows were compared with anything, and that line
    read exact with its arrow reversed or gone"""
    took, extra = set(), []
    for n, (way, tail, tip, y, kind) in enumerate(reading):
        k = next((k for k, d in enumerate(page) if k not in took and d[0] == way and d[4] == kind
                  and same_place(pairs, min(tail, tip), max(tail, tip), y, d, 1.0)), None)
        if k is None:
            extra.append(n)
        else:
            took.add(k)
    return [k for k in range(len(page)) if k not in took], extra


def arrow_box(arrow: tuple) -> tuple:
    """a drawn arrow's box in px of the 400 grid, its tip's height left out: where its shaft's ink is"""
    _, tail, tip, y, _ = arrow
    return min(tail, tip) * S, (y - 0.5) * S, max(tail, tip) * S, (y + 0.5) * S


def not_shafts(comps: list, arrows: list) -> list:
    """[(pixels, touch)] without the shafts of drawn arrows, which are compared as arrows and are no rules"""
    boxes = [arrow_box(a) for a in arrows]
    out = []
    for comp, touch in comps:
        x0, y0, x1, y1 = comp_box(comp)
        if not any(x0 >= b[0] - 2 and x1 <= b[2] + 2 and b[1] <= (y0 + y1) / 2 <= b[3] for b in boxes):
            out.append((comp, touch))
    return out


def stacked_pieces(pairs: list, ua: list, ub: list) -> tuple:
    """(unpaired A, unpaired B, (absorbed A, absorbed B)) without the pieces of a paired extensible bar: an unpaired | (or ‖) of an
    extension font stacked on a paired one of its side -- its x span overlapping by half, at most 1 pt above or below
    it, or below or above a piece already taken -- is part of that bar, not a glyph of its own. Its ink stays in the
    rendered window (it is still one of the line's glyphs), so the pair's XOR measures the whole bar against the page's
    (eqlists 22-0483 p44, \\left| against the page's single |: each bar read as one page and two rendered glyphs
    unpaired). So is a built delimiter's extender (EXTENDERS, any font: no other glyph is one) stacked on a paired
    piece of its own delimiter: how many a delimiter takes is its font's and its height's, not the reading's (held-out
    lib:2ffb2566c9f4 p78: the page's Symbol ( of top, two ⎜ and bottom against TeX's of top and bottom, 16 ⎜ ⎟
    unpaired in ours)"""
    kin = lambda c: "|" if c[0] in STACKED else EXTENDERS.get(html.unescape(c[0]), "")
    out, taken = [], [0, 0]
    for side, un in ((0, ua), (1, ub)):
        col = [pq[side] for pq in pairs if pq[side][0] in STACKED or any(
            html.unescape(pq[side][0]) in k for k in EXTENDERS.values())]
        rest, moved = list(un), True
        while col and moved:
            moved = False
            for g in list(rest):
                if g[0] in STACKED:
                    if not EXT_FONT.search(g[7] or ""):
                        continue
                elif html.unescape(g[0]) not in EXTENDERS:
                    continue
                for m in col:
                    if (m[0] not in STACKED) if g[0] in STACKED else (html.unescape(m[0]) not in kin(g)):
                        continue
                    ov = min(g[5], m[5]) - max(g[3], m[3])
                    gap = max(g[4] - m[6], m[4] - g[6])
                    if ov >= 0.5 * min(g[5] - g[3], m[5] - m[3]) and gap <= 1.0:
                        rest.remove(g)
                        col.append(g)
                        taken[side] += 1
                        moved = True
                        break
        out.append(rest)
    return out[0], out[1], tuple(taken)


def identified(cs: list, traced: list) -> list:
    """the characters with each U+FFFD read from its glyph's name where the name says what it draws: a page's "("
    and a rendered \\left( that the PDF gives no map for were two characters to the pairing (T-0158, lib:c57ac038ae5f
    p2: 6 of MathPix's 22 unpaired). Both sides go through it, so a pair is judged by its ink as any other. In a
    MathTime face also where the PDF does give a character: its text layer is not its glyphs' (held-out
    lib:8148fa4df052 p3: RMTMI's Gamma1 is U+0174 there, 5 right \\Gamma undecided in ours), where its name is a Greek
    letter's"""
    named = lambda c: c[0] == "&#xfffd;" or found(MATHTIME, str(c[7]).split("+")[-1])
    if not any(named(c) for c in cs):
        return cs
    TA = Origins(traced)
    out = []
    for c in cs:
        g = TA.get(c[1], c[2], c[0]) if named(c) else None
        ch = (name_drawn(g[1], str(c[7])) if c[0] == "&#xfffd;" else glyph_named(g[1])) if g is not None else ""
        # a character the PDF gives is replaced by a Greek letter only: MathTime's other names are codes as well
        # (held-out lib:a9db7ec66ffd p2: MTSYN's U+2227 named as U+22C0, the n-ary and, 10 pairs undecided)
        if ch and c[0] != "&#xfffd;" and not 0x370 <= ord(html.unescape(ch)[0]) <= 0x3ff:
            ch = ""
        out.append((ch,) + tuple(c[1:]) if ch else c)
    return out


#: glyph names that draw nothing: a space by its name (the drawn glyph's own unicode is a space too, see `inkless`)
INKLESS = {"space", "nbspace", "nonbreakingspace", "uni0020", "uni00A0"}


def no_drawn_text(cs: list, traced: list) -> bool:
    """a page whose characters are all an invisible text layer (render mode 3, OCR over a scan): it has characters
    and fills none of them (`trace` keeps filled text only)"""
    return bool(cs) and not traced


def inkless(cs: list, traced: list) -> list:
    """the characters without those whose drawn glyph is a space: a page can draw its space glyph under an ActualText
    that says otherwise, which mutool's text then reports (lib:88d76967110e p170 L7: code 32 of a CFF Times-Roman,
    no outline, under ActualText U+00AD; side A counted an inkless soft hyphen as an unpaired page glyph in every
    reading). Only where the trace gives the glyph both a space's name and a space's character."""
    TA = Origins(traced)
    out = []
    for c in cs:
        g = TA.get(c[1], c[2], c[0])
        if g is not None and g[1] in INKLESS and not html.unescape(g[0]).strip() and html.unescape(c[0]).strip():
            continue
        out.append(c)
    return out


def spelled(cs: list, traced: list) -> list:
    """the page's characters with each composite glyph's letters, one character per part of its name. mutool gives
    a ligature's later letters from the ToUnicode map, as zero-width characters at the glyph's right edge (f_i: f,
    then i); a map that has only the first letter (Libertine's q.sc_u.sc reads q, board 1805.01788 p3) leaves the
    rest out, and a reading that writes them scored worse than one that drops them. The missing letters are added
    as zero-width characters within the glyph's advance: at its right edge they would sort past, and take the glyph
    of, the next letter, whose origin is there. Each carries its glyph's name as a tenth field, so its face is the
    composite's (q.sc_u.sc's u is a small capital). The letters mutool gives at the right edge are moved inside the
    advance too: 0.02 pt past the next letter's origin, an fi's i sorted after the n of "find" and was unpaired in
    every reading (board35 lib:c57ac038ae5f p293, two). A \\not drawn where its = begins, at the end of the glyph before
    it, is no such letter (arxiv.2211.06384 p3, i \\neq \\ell: moved into the i on one side only)."""
    cs, TA = list(cs), Origins(traced)

    def drawn_mark(q):                          # a combining mark drawn as a glyph of its own (marks_home)
        g = TA.get(q[1], q[2], html.unescape(q[0])) if MARK.fullmatch(html.unescape(q[0])) else None
        return g is not None and g[0] == html.unescape(q[0]) and bool(g[1])
    j = 0
    while j < len(cs):
        c, k = cs[j], j + 1
        while (k < len(cs) and cs[k][3] == cs[k][5] and abs(cs[k][1] - c[5]) < 0.05 and abs(cs[k][2] - c[2]) < 0.05
               and c[5] - c[1] > 0.1 and not drawn_mark(cs[k])):
            k += 1                                       # zero-width letters at this glyph's right edge
        n = k - j - 1
        for m in range(n):
            q = cs[j + 1 + m]
            x = c[1] + (c[5] - c[1]) * (m + 1) / (n + 1)
            cs[j + 1 + m] = (q[0], x, q[2], x, q[4], x, q[6]) + tuple(q[7:])
        j = k
    out = []
    for j, c in enumerate(cs):
        out.append(c)
        g = TA.get(c[1], c[2], c[0])
        word = name_letters(g[1]) if g is not None and g[0] == c[0] else ""
        if not word or word[0] != c[0]:
            continue
        rest, k = word[1:], j + 1
        while rest and k < len(cs) and cs[k][0] == rest[0]:     # the letters the map already gave
            rest, k = rest[1:], k + 1
        for m, ch in enumerate(rest):       # inside the glyph's advance: after it, before the next glyph's origin
            x = c[1] + (c[5] - c[1]) * (m + 1) / (len(rest) + 1)
            out.append((ch, x, c[2], x, c[4], x, c[6], c[7], c[8], g[1]))   # its glyph's name, for glyph_face
    return out


#: fonts whose glyph names do not say what the glyph is: every glyph of esint is an integral sign, whatever its name
#: (board lib:6d90e8d27b8b p174: a custom subset's `acute` and `circumflex` are the text and display integrals, and
#: with no ToUnicode map stext reads them as accents). The outline decides, so they read as U+222B.
NAMELESS = ((re.compile(r"esint\d*$", re.I), "&#x222b;"),)


#: (glyph name, font) -> the letter: a font that draws a Latin letter with a glyph named for another script.
#: Linux Libertine's italic g, as the 2018 libertine package set it, is the single-storey glyph afii10069.ital (shared
#: with Cyrillic italic de, so its ToUnicode says U+0434): the same outline as today's LibertineMathMI g (u1D454: width
#: 499, the same 20 segments). Read as д, a correct g was another character and a glyph finding (board 115 1805.01788
#: p3 L100's log_2)
#: OML's maths italics (CMMI, CMMIB, txfonts' rtxmi/rtxbmi, pxfonts' rpxmi/rpxbmi, Euler's EURM/EURB, Latin Modern's;
#: slots 30 and 39 in their AFMs): phi1 is TeX's \\varphi, U+03C6, and phi its \\phi, U+03D5. Adobe's list says the
#: opposite, and a page with no ToUnicode (dvips + Ghostscript) is read by it: a correct \\varphi was the PHI SYMBOL,
#: unpaired on both sides (glyphdrill3-d0 2026-12-25, lib:1ceafcf2936b p11's rtxmi). A page whose map is pdfTeX's
#: own says this already (glyphtounicode.tex's tfm: entries)
OML_ITALIC = re.compile(r"^(?:CMMIB?\d+|r?[tp]xb?mi|EUR[MB]\d+|LMMathItalic\d*(?:-\w+)?)$")
VARIANT_LETTER = [("afii10069.ital", re.compile(r"^LinLibertine\w*I\d*$"), "g"),
                  ("phi1", OML_ITALIC, "&#x3c6;"), ("phi", OML_ITALIC, "&#x3d5;")]


#: mathb's := and =: (TeX-mathb10 "15 and "16, glyphs named endash and emdash, so the PDF says U+2013 and U+2014):
#: amsmath has no command for them and a reading writes two characters (coordinator 2026-12-25, ruling B's sibling:
#: paired as one unit, as a ligature; open lib:36d21996423d p9, ours' correct := 7 -> 9 findings, the page's one glyph
#: unpaired against the reading's two)
MATHB_FONT = re.compile(r"^(?:TeX-)?mathb\d+$")
#: its = spelled as mathabx's own = reads (matha "10 is named quotedblleft: U+201C), which a page that has mathb sets
#: a reading's = in: ours' correct := on p9 was : and U+201C
MATHB_EQUAL = "&#x201c;"
MATHB_PAIRS = {"\u2013": (":", MATHB_EQUAL), "\u2014": (MATHB_EQUAL, ":")}


def mathb_unit(t: str, fa: str, fb: str) -> bool:
    """whether a pair is half of the page's mathb := or =: (`mathb_pairs`) against a reading's own : or =, drawn in
    other fonts: two designs, one glyph against two, whose ink tells nothing; the characters decide (coordinator
    2026-12-25: paired as one unit, not rendered differently)"""
    return (t in (":", MATHB_EQUAL) and bool(MATHB_FONT.search(fa.split("+")[-1]))
            and not MATHB_FONT.search(fb.split("+")[-1]))


def mathb_pairs(cs: list) -> list:
    """characters with a mathb := or =: glyph spelled as its two characters: the first on the glyph, the second
    zero-width inside its advance, as `spelled` places a ligature's later letters. Both sides: a reading's \\coloneq
    is that glyph in the snippet too"""
    out = []
    for c in cs:
        two = MATHB_PAIRS.get(html.unescape(c[0])) if MATHB_FONT.search(c[7].split("+")[-1]) else None
        if not two:
            out.append(c)
            continue
        x = c[1] + (c[5] - c[1]) / 2
        out.append((two[0],) + tuple(c[1:]))
        out.append((two[1], x, c[2], x, c[4], x) + tuple(c[6:]))
    return out


def variant_letters(cs: list, traced: list) -> list:
    """the page's characters with a glyph in VARIANT_LETTER read as the letter it draws"""
    if not any(n == g[1] for g in traced for n, _, _ in VARIANT_LETTER):
        return cs
    TA = Origins(traced)
    out = []
    for c in cs:
        g = TA.get(c[1], c[2], c[0])
        hit = next((ch for n, r, ch in VARIANT_LETTER if g is not None and g[1] == n and r.search(c[7].split("+")[-1])),
                   None)
        out.append((hit,) + tuple(c[1:]) if hit and c[0] != hit else c)
    return out


def whole_code(ch: str, font: str) -> str:
    """a maths letter whose ToUnicode kept the low 16 bits of its code (U+1D452 written as U+D452, a Hangul syllable) as the
    letter it is, for a font named as OpenType maths (41adcb1e7c23 p12, STIXMath-Italic: 45 right letters were charged)"""
    u = html.unescape(ch)
    if len(u) == 1 and 0xD400 <= ord(u) <= 0xD7FF and re.search(OTFMATH, font.split("+")[-1]):
        k = unicodedata.normalize("NFKC", chr(0x10000 + ord(u)))
        return ch if len(k) != 1 or k == chr(0x10000 + ord(u)) else k if k.isascii() else "&#x%x;" % ord(k)
    return ch


def by_outline(cs: list) -> list:
    """the page's characters with those of a NAMELESS font replaced by what its outlines draw, and the codes of maths
    letters made whole (`whole_code`)"""
    out = []
    for c in cs:
        w = whole_code(c[0], c[7])
        c = c if w == c[0] else (w,) + tuple(c[1:])
        hit = next((ch for r, ch in NAMELESS if r.search(c[7].split("+")[-1])), None)
        out.append(c if hit is None or c[0] == hit else (hit,) + tuple(c[1:]))
    return out


#: Computer Modern and its relatives: on a page set in another text family, a digit in one of these was set as maths
CM_DIGITS = r"^(?:CMR|CMMI|CMBX|CMSL|LMRoman|LMMath|SFRM)\d*"


def maths_digit(t: str, tb: str, fa: str, fb: str, fam: str) -> bool:
    """a digit the page set in maths (Computer Modern on a page whose text family is not CM) and the reading wrote as
    text (set in the page's text family): the same character in another face, so a style finding, not a glyph
    finding (board 0864 p4: "15 cases", "760", typed as $15$; 28 CMR10 digits flagged in all three columns)"""
    na, nb = fa.split("+")[-1], fb.split("+")[-1]
    return (t == tb and len(t) == 1 and t.isdigit() and fam not in ("cm", "unmapped")
            and bool(re.match(CM_DIGITS, na)) and not re.match(CM_DIGITS, nb))


def text_digit(t: str, tb: str, fa: str, fb: str, fam: str) -> bool:
    """`maths_digit` the other way: a digit or point the page set in its text face (Times, DejaVu Serif) and the reading
    wrote in maths, where the judge's TeX draws it in Computer Modern: the same character in another face, a style
    finding (1847ba26c951 p6, a number with a subscript, which a reading can only write in maths; ctandrill-88's list
    of 20 pages, 2027-01-01)"""
    na, nb = fa.split("+")[-1], fb.split("+")[-1]
    return (t == tb and len(t) == 1 and (t.isdigit() or t in ".,") and fam not in ("cm", "unmapped")
            and not re.match(CM_DIGITS, na) and bool(re.match(CM_DIGITS, nb)))


def repair(pairs: list, ua: list, ub: list, ca: list, cb: list, near: float = 0.03) -> tuple:
    """the sequence pairing's leftovers matched again by position: an unpaired page glyph, or one paired with another
    character, takes an unpaired (or wrongly paired) rendered glyph of its own character at the same place along the
    line (its x as a share of the line's extent, within `near`). In two-dimensional maths the x order is not the
    reading order: a fraction's numerator and denominator interleave, and the substitute's widths reorder them (board
    lib:3fe71b4ef018 p328 L1, M^{*2} under alpha_e: the page's * paired with a rendered 2, the rendered * and the
    page's 2 left unpaired). Pairs of equal characters are never touched."""
    wrong = [(pa, pb) for pa, pb in pairs if pa[0] != pb[0]]
    pa_pool = ua + [pa for pa, _ in wrong]
    pb_pool = ub + [pb for _, pb in wrong]
    if not pa_pool or not pb_pool:
        return pairs, ua, ub
    xa0, xa1 = min(c[1] for c in ca), max(c[1] for c in ca)
    xb0, xb1 = min(c[1] for c in cb), max(c[1] for c in cb)
    nx_a = lambda c: (c[1] - xa0) / ((xa1 - xa0) or 1)
    nx_b = lambda c: (c[1] - xb0) / ((xb1 - xb0) or 1)
    # a best matching (most pairs, then the least position difference), not greedy: the nearest pair first could take
    # the partner of a glyph that had no other (audit A17's follow-up). Pools numbered canonically.
    key = lambda c: (c[0], c[1], c[2], c[3], c[4], c[5], c[6])
    oa = sorted(range(len(pa_pool)), key=lambda k: key(pa_pool[k]))
    ob = sorted(range(len(pb_pool)), key=lambda k: key(pb_pool[k]))
    pa_pool, pb_pool = [pa_pool[k] for k in oa], [pb_pool[k] for k in ob]
    edges = {(ia, ib): 1.0 - 0.999 * abs(nx_a(a) - nx_b(b)) / near
             for ia, a in enumerate(pa_pool) for ib, b in enumerate(pb_pool)
             if a[0] == b[0] and abs(nx_a(a) - nx_b(b)) <= near}
    got = best_matching(len(pa_pool), len(pb_pool), edges) if edges else []
    got_a, got_b = {ia for ia, _ in got}, {ib for _, ib in got}
    new = [(pa_pool[ia], pb_pool[ib]) for ia, ib in got]
    if not new:
        return pairs, ua, ub
    used_a = {id(pa_pool[k]) for k in got_a}
    used_b = {id(pb_pool[k]) for k in got_b}
    kept = []
    for pa, pb in pairs:
        if pa[0] == pb[0] or (id(pa) not in used_a and id(pb) not in used_b):
            kept.append((pa, pb))
        else:                                        # a wrong pair broken up: its other member is left over
            if id(pa) not in used_a:
                ua = ua + [pa]
            if id(pb) not in used_b:
                ub = ub + [pb]
    ua = [c for c in ua if id(c) not in used_a]
    ub = [c for c in ub if id(c) not in used_b]
    return kept + new, ua, ub


#: what a maths italic font (style "xi": CMMI, MathTime's MTMI) draws upright: its digits, brackets, punctuation and
#: < > |. Italic there is the font's name, not the glyph's (lib:53c1befd6df2 p231: MTMI185's ( against CMR's, 19 style
#: findings of ours on a right reading). Not \partial and the letters: those it slants
MATHS_UPRIGHT = set("0123456789()[]{},.;:/<>|")


def upright_in_maths(t: str, s: str) -> str:
    """a face `s` without its i where the character t is one a maths italic font draws upright (MATHS_UPRIGHT)"""
    return (s.replace("i", "") or "-") if "x" in s and html.unescape(t) in MATHS_UPRIGHT else s


def face(font: str, glyph: str = "") -> str:
    """a paired glyph's face for the style count: its font's (style) and its glyph name's (glyph_face)"""
    f, g = style(font), glyph_face(glyph)
    return (f + g if g not in f else f) or "-"


_STEXT = {}                                           # per judge() call: font_preamble and chars read one page
#: judge_batch stops before a page while the machine's MemAvailable is under this, and drops what it keeps between
#: pages while its own RSS is over RSS_LIMIT (drillgroup PROTOCOL 2026-12-10: a job that may grow past 4 GB checks
#: MemAvailable and its own RSS before each batch; inkcmp-judge kept about 20 MB a page, eqlists 9edf21c)
MEM_FLOOR = 4 << 30
RSS_LIMIT = 4 << 30


def memory() -> tuple:
    """(MemAvailable, this process's RSS) in bytes, from /proc; None where it cannot be read"""
    def kb(path, key):
        try:
            with open(path, encoding="ascii") as fh:
                for ln in fh:
                    if ln.startswith(key + ":"):
                        return int(ln.split()[1]) * 1024
        except OSError:
            pass
        return None
    return kb("/proc/meminfo", "MemAvailable"), kb("/proc/self/status", "VmRSS")


class MemoryFloor(RuntimeError):
    """the machine's MemAvailable fell under MEM_FLOOR: the batch stops rather than take the rest"""
_MEMO = None                                          # judge_batch: the original's side, kept between its two passes


def memo(key, f, *a):
    if _MEMO is None:
        return f(*a)
    if key not in _MEMO:
        _MEMO[key] = f(*a)
    return _MEMO[key]


def stext(pdf: str, pages: str) -> str:
    key = (os.path.abspath(pdf), pages, os.stat(pdf).st_mtime_ns)
    if key not in _STEXT:
        f, _, l = pages.partition("-")
        _STEXT[key] = uncut(tool.cached(["mutool", "draw", "-F", "stext", "-o", "-", pdf, pages], (pdf,),
                                           capture_output=True, text=True, check=True).stdout,
                            pdf, int(f), int(l) if l and l != "N" else (int(f) if not l else None))
    return _STEXT[key]


#: a variation selector (U+FE00-FE0F, U+E0100-E01EF) draws no ink: it is not a glyph. txexs's ToUnicode writes the
#: display sum as U+2211 U+FE01, and mutool gives the selector as a zero-width character; it stayed unpaired on the
#: reading's side (board 1805.01788 p3: 10 side-B U lines, MathPix and Gemma4)
VARIATION = re.compile(r"&#x(?:fe0[0-9a-f]|e01[0-9a-e][0-9a-f]);", re.I)
MATH_ALPHA = re.compile(r"&#x(1d[4-7][0-9a-f]{2});", re.I)


def math_alpha(c: str) -> str:
    """a Mathematical Alphanumeric Symbol (U+1D400-U+1D7FF) as its letter, in mutool's spelling (ASCII bare, others
    &#x..;): 𝑖 -> i, 𝛼 -> α. The style the code point carries is the face of the font that draws it, and the G line
    already compares faces by font name. The judge sets the reading's ASCII i in LinLibertineI, whose ToUnicode says
    U+1D456; the page (txfonts) says i for the same glyph (board 1805.01788 p3: 20 of 35 unpaired_B were these)"""
    m = MATH_ALPHA.fullmatch(c)
    if not m:
        return c
    f = math_letter(chr(int(m.group(1), 16)))
    if f is None:
        return c                                   # unassigned (U+1D455, a reserved hole: h is U+210E) stays
    return f if " " < f < "\x7f" else f"&#x{ord(f):x};"


def math_letter(u: str) -> str | None:
    """a Mathematical Alphanumeric Symbol's letter: its one <font> decomposition step, not NFKC. NFKC goes on from
    the PHI SYMBOL U+03D5 (TeX's \\phi, U+1D719) to U+03C6 (\\varphi's), and so for the epsilon, theta, kappa, rho
    and pi symbols, and a reading's \\phi against the page's loopy phi was one character, judged by ink alone (held-out
    3197517.3201354 p7 ours L36, xor 75 solid 6). None where the code point has none (a reserved hole)"""
    d = unicodedata.decomposition(u).split()
    if len(d) != 2 or d[0] != "<font>":
        return None
    return chr(int(d[1], 16))


#: Adobe's private-use pieces of built-up delimiters (cmex's glyph names: parenlefttp ...) -> Unicode's own (U+239B ...):
#: pdfTeX's rendering says one, the page's producer the other, for the same piece (held-out lib:daabfbd3281b p32: the
#: page's [ built from U+23A1-23A3, ours from U+F8EE-F8F0; none paired, both sides unpaired in every column)
PIECES = {"&#x%x;" % a: "&#x%x;" % b for a, b in (
    (0xf8eb, 0x239b), (0xf8ec, 0x239c), (0xf8ed, 0x239d), (0xf8ee, 0x23a1), (0xf8ef, 0x23a2), (0xf8f0, 0x23a3),
    (0xf8f1, 0x23a7), (0xf8f2, 0x23a8), (0xf8f3, 0x23a9), (0xf8f4, 0x23aa), (0xf8f5, 0x23ae), (0xf8f6, 0x239e),
    (0xf8f7, 0x239f), (0xf8f8, 0x23a0), (0xf8f9, 0x23a4), (0xf8fa, 0x23a5), (0xf8fb, 0x23a6), (0xf8fc, 0x23ab),
    (0xf8fd, 0x23ac), (0xf8fe, 0x23ad))}


def t1_text() -> dict:
    """T1 code -> its text in mutool's spelling (ASCII bare, else &#x..;), from the TeX tree's own tables:
    cm-super-t1.enc (code -> glyph name) and glyphtounicode.tex (name -> Unicode; fi -> f i)"""
    if not _T1:
        enc = tool.run(["kpsewhich", "cm-super-t1.enc", "glyphtounicode.tex"], capture_output=True, text=True,
                             check=True).stdout.split()
        with open(enc[0], encoding="latin-1") as fh:
            names = re.findall(r"^/([^\s\[]+)\s*$", re.sub(r"%.*", "", fh.read()), re.M)
        with open(enc[1], encoding="latin-1") as fh:
            uni = dict(re.findall(r"\\pdfglyphtounicode\{([^}]+)\}\{([0-9A-F ]+)\}", fh.read()))
        spell = lambda u: html.escape(chr(u), quote=True) if 32 < u < 127 else "&#x%x;" % u
        for code, n in enumerate(names[:256]):
            if n in uni:
                _T1[code] = [spell(int(h, 16)) for h in uni[n].split()]
    return _T1


_T1: dict = {}


#: latexsym's lasy fonts have no ToUnicode map, and a text layer reads their codes as ASCII: \\Box is "2" (held-out
#: lib:14fad4621f70 p178, a right \\Box under a sum paired against "2" twice in ours and MathPix). latexsym.sty's codes
LASY_FONT = re.compile(r"LASYB?\d+$")
LASY_CODES = {"0": "&#x2127;", "1": "&#x2a1d;", "2": "&#x25a1;", "3": "&#x25c7;", ";": "&#x219d;", "<": "&#x228f;",
              "=": "&#x2290;"}                    # its \\lhd ... (codes 1 to 4) come as U+FFFD, named by `identified`


#: a slanted Symbol (Word's SymbolItalic) has no Symbol encoding in its text layer: its Greek comes as the Latin letter
#: of its Symbol code, q for theta, f for phi, V for final sigma (held-out lib:2ffb2566c9f4 p78: 6 right Greek letters
#: glyph findings in ours). Adobe's Symbol encoding, letters only; upright Symbol is read right
SYMBOL_SLANTED = re.compile(r"^Symbol[-,]?(?:Italic|Oblique|Slanted)$")
SYMBOL_CODES = {a: "&#x%x;" % b for a, b in zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
    (0x391, 0x392, 0x3A7, 0x394, 0x395, 0x3A6, 0x393, 0x397, 0x399, 0x3D1, 0x39A, 0x39B, 0x39C, 0x39D, 0x39F, 0x3A0,
     0x398, 0x3A1, 0x3A3, 0x3A4, 0x3A5, 0x3C2, 0x3A9, 0x39E, 0x3A8, 0x396,
     0x3B1, 0x3B2, 0x3C7, 0x3B4, 0x3B5, 0x3C6, 0x3B3, 0x3B7, 0x3B9, 0x3D5, 0x3BA, 0x3BB, 0x3BC, 0x3BD, 0x3BF, 0x3C0,
     0x3B8, 0x3C1, 0x3C3, 0x3C4, 0x3C5, 0x3D6, 0x3C9, 0x3BE, 0x3C8, 0x3B6))}


def line_rendered_size(pairs: list) -> str:
    """"<pairs> <page bp> <rendered bp> <ratio>" for a line: the medians over its pairs of one character with a size on
    both sides, the ratio the median of each pair's own (a script against a script). "" with none. A comment line of
    judge.out ("# size L<i> ..."), no finding and no JUDGE1 count: it says how large the line was set against how the
    page prints it, which no finding states (arxiv.2104.05122 p11: maths_over_text set a 9.96 bp line's maths at 11.36,
    seen only as its glyphs' ink; coordinator, 2026-12-21)"""
    zs = [(a[8], b[8]) for a, b in pairs if a[0] == b[0] and a[8] > 0 and b[8] > 0]
    if not zs:
        return ""
    med = lambda v: sorted(v)[len(v) // 2]
    return "%d %.3f %.3f %.3f" % (len(zs), med([a for a, _ in zs]), med([b for _, b in zs]), med([b / a for a, b in zs]))


def chars(pdf: str, first: int, last: int, codes: dict | None = None, marked: bool = False) -> list[list[tuple]]:
    """per page: (char, origin x, origin y, quad x0, y0, x1, y1, font, size bp); a maths alphanumeric is read as its
    letter (math_alpha), a variation selector is left out (VARIATION). `codes`: the text of a character mutool could
    only give as its code (`hexc`: a font with no ToUnicode, pdfTeX's PK bitmaps), several letters sharing its quad
    in equal parts as mutool splits a mapped ligature. `marked`: the snippet's side, whose maths is coloured
    MATHS_COLOUR; such a glyph's font comes as a MathsFont. Never the page's: its colours are its own"""
    out = []
    for body in PGS.findall(stext(pdf, f"{first}-{last}")):
        cs, font, size = [], "", 0.0
        for fn, fs, c, hx, q, ox, oy, col in CH.findall(body):
            if fn:
                font, size = fn, float(fs or 0)
                continue
            qv = [float(v) for v in q.split()]
            x0, y0, x1, y1 = min(qv[0::2]), min(qv[1::2]), max(qv[0::2]), max(qv[1::2])
            ts = (codes.get(int(hx, 16)) if codes is not None and hx else None) or [c]
            for k, t in enumerate(ts):
                if t.strip() == "" or VARIATION.fullmatch(t):
                    continue
                w = (x1 - x0) / len(ts)
                f = MathsFont(font) if marked and col.lower() == MATHS_COLOUR else font
                if LASY_FONT.match(font.split("+")[-1]):    # its code, not its character (LASY_CODES)
                    t = LASY_CODES.get(t, t)
                elif SYMBOL_SLANTED.search(font.split("+")[-1]):   # Adobe Symbol's code (SYMBOL_CODES)
                    t = SYMBOL_CODES.get(t, t)
                cs.append((PIECES.get(t.lower(), math_alpha(t)), float(ox) + k * w, float(oy), x0 + k * w, y0, x0 + (k + 1) * w, y1, f, size))
        out.append(cs)
    return out


#: the reading's T1/TS1 text fonts set from METAFONT bitmaps, as dvips set a page whose nameless Type 3 fonts are
#: those bitmaps (`font_preamble`): the map pdfTeX reads leaves them out, so it falls back to PK at dvips's own
#: resolution and mode (config.ps: D 600, M ljfour). arxiv.0910.1368 p12's body text is ecrm1095 at 600 dpi: its V is
#: ecrm1095.600pk's to the pixel (63 x 64, offsets -2 61, advance 68); its fi is T1's code 28
PK_MAP = "judge-pk.map"
PK_PRE = "\\pdfmapfile{%s}\\pdfpkresolution=600 \\pdfpkmode{ljfour}" % PK_MAP
#: and in the page's own designs. A page whose bitmaps are T1 (EC: its ligatures at codes 27-31) has a design at each of
#: LaTeX's sizes, t1cmr.fd's (ecrm1095 at 10.95 pt), where fix-cm scales ecrm1000 over 10-12 pt (p12's a: ecrm1095.600pk's
#: 40 px at -4, ecrm1000.657pk's 41 at -3). An OT1 page's cmr10 at 10.95 is cmr10 scaled, as fix-cm's ecrm1000 is.
PK_T1 = "\\makeatletter\\input{t1cmr.fd}\\makeatother"


def t1_bitmaps(pdf: str, names) -> bool:
    """whether a nameless Type 3 font of the page ("Type3 (106 0 R)": mutool names it by its object) is T1-encoded:
    its encoding's Differences use T1's ligature codes 27-31 (ff fi fl ffi ffl) and none of OT1's 11-15"""
    codes = set()
    for n in names:
        m = re.fullmatch(r"Type3 \((\d+) 0 R\)", n)
        if not m:
            continue
        font = tool.run(["mutool", "show", pdf, m[1]], capture_output=True, text=True).stdout
        e = re.search(r"/Encoding\s+(\d+)\s+0\s+R", font)
        enc = tool.run(["mutool", "show", pdf, e[1]], capture_output=True, text=True).stdout if e else font
        d = re.search(r"/Differences\s*\[(.*?)\]", enc, re.S)
        if d:                                       # a code, then names that take it and the codes after it
            k = None
            for tok in re.findall(r"\d+|/[^\s/\[\]]+", d[1]):
                if tok[0] == "/":
                    if k is not None:
                        codes.add(k)
                        k += 1
                else:
                    k = int(tok)
    return bool(codes & set(range(27, 32))) and not codes & set(range(11, 16))
PK_FONTS = re.compile(r"(?:ec|tc)[a-z]+\d+$")


def pk_map() -> str:
    """pdftex.map without the lines of the fonts PK_FONTS names (they are then set from PK)"""
    src = tool.run(["kpsewhich", "pdftex.map"], capture_output=True, text=True, check=True).stdout.strip()
    with open(src, encoding="latin-1") as fh:
        return "".join(ln for ln in fh if not PK_FONTS.match(ln.split(" ", 1)[0]))


#: mutool's name for a Type 3 font with no BaseFont: dvips's bitmap fonts (PK glyphs as images). It names no family,
#: so it does not vote in `font_preamble`; its glyphs are compared against the page's ink like any Type 3 glyph.
#: Counted as an unmapped family it made arxiv.0910.1368 p12 FONT_UNMAPPED (870 body-text glyphs in "Type3 (106 0
#: R)" against CMR10's 124): T-0158 J2, its 6 rectangles NO_TEXT
#: pdfTeX names the PK bitmap fonts it embeds F<n> (held-out lib:6f8e6028000c p2: its text in F28, 731 glyphs paired
#: with 0 flagged when set from the same bitmaps; FONT_UNMAPPED before)
TYPE3_NAMELESS = re.compile(r"Type3 \(\d+ \d+ R\)|F\d+")


def nameless(name: str, t3: set | None = None) -> bool:
    """a nameless Type 3 font, whose stext size is its Tf size times its FontMatrix and so not the drawn size:
    mutool's "Type3 (106 0 R)" always; an F<n> only where the page's font of that bare name is Type 3 (`t3`, its
    `type3_names`; None: every F<n>, as before). A CID TrueType "CIDFont+F1" reads "F1" in stext too, and its sizes
    are the drawn ones (outside lib:908b2d15d647 p28; held-out lib:aab23258d998 p4: 256 size findings at 1.32-1.48)"""
    if not TYPE3_NAMELESS.fullmatch(name):
        return False
    return t3 is None or name.startswith("Type3 (") or name in t3


#: a Times page whose maths is mathptmx's: its letters Times italic, its digits Times, Computer Modern only for symbols
MATHPTMX = r"\usepackage{mathptmx}"
#: \mathcal as CMSY draws it, where the preamble takes mathptmx (whose \mathcal is RSFS, rsfs10) and the page draws its
#: calligraphic capitals in CMSY and has no RSFS: a Times page with CM's maths symbols. Held-out rph8-g15q p8's
#: \mathcal{X}, \mathcal{Y} were 34 glyph findings of the same character in ours and in MathPix (xor 530 against rsfs10)
CM_CAL = r"\DeclareMathAlphabet{\mathcal}{OMS}{cmsy}{m}{n}"

#: CM's lowercase Greek and \\partial under mathptmx: a page whose Latin maths letters are Times italic and whose
#: Greek is CMMI's (eqlists final-clean lib:9d15a1a1b1d3 p278, lib:ca0ee04488eb p74/p86: mathptmx set \\rho, \\epsilon,
#: \\partial in StandardSymL-Slant against the page's CMMI, faces xi against i and the ink another design)
GREEK_OML = (
        ("alpha", 0x0B), ("beta", 0x0C), ("gamma", 0x0D), ("delta", 0x0E), ("epsilon", 0x0F), ("zeta", 0x10),
        ("eta", 0x11), ("theta", 0x12), ("iota", 0x13), ("kappa", 0x14), ("lambda", 0x15), ("mu", 0x16), ("nu", 0x17),
        ("xi", 0x18), ("pi", 0x19), ("rho", 0x1A), ("sigma", 0x1B), ("tau", 0x1C), ("upsilon", 0x1D), ("phi", 0x1E),
        ("chi", 0x1F), ("psi", 0x20), ("omega", 0x21), ("varepsilon", 0x22), ("vartheta", 0x23), ("varpi", 0x24),
        ("varrho", 0x25), ("varsigma", 0x26), ("varphi", 0x27), ("partial", 0x40))


#: \\mathscr as the page prints it (the base preamble's is mathrsfs's upright RSFS): rsfso's slanted RSFS, which pdfTeX
#: names rsfs10-Slant_-400 (held-out2 lib:f0f0b38843de p2: its \\mathscr{A} against upright rsfs10, xor 530), or Euler
#: Script where the page has it and no RSFS (held-out2 1001850 p219: EUSM10 X against rsfs10, xor 575)
SCR_RSFSO = r"\DeclareMathAlphabet{\mathscr}{U}{rsfso}{m}{n}"
SCR_EUS = r"\DeclareMathAlphabet{\mathscr}{U}{eus}{m}{n}"
#: STIX's script capitals (the stix package's \\mathscr, an author's own alphabet such as arxiv.2103.01507's
#: \\mathstscr), which the PDF names STIXMathScript-Regular
SCR_STIX = (r"\ifcsname T@LS1\endcsname\else\DeclareFontEncoding{LS1}{}{}\DeclareFontSubstitution{LS1}{stixscr}{m}{n}\fi"
            r"\DeclareMathAlphabet{\mathscr}{LS1}{stixscr}{m}{n}")     # LS1 as rects.packages declares it


def script_preamble(names, cmsy_letters: bool = True) -> list:
    """[SCR_RSFSO] where the page has rsfso's slanted RSFS, [SCR_EUS] where it has Euler Script and no RSFS, [SCR_STIX]
    where STIX's script is its only script face, else [] (`names`: the page's font names, subset tags cut).
    \\mathcal too is set in that face where it is the page's one script face and the page draws no capital in CMSY
    (`cmsy_letters` False): a reader cannot know which alphabet command the author named, and a page with a single
    script alphabet shows only its shape (coordinator 2026-12-16; arxiv.2103.01507's \\mathstscr{F}, read as
    \\mathcal{F}: T1 0.35 to 0.59 on the F's shape alone; board: EUSM10 under \\mathcal readings, 28 glyph findings on
    4 pages). A page with capitals in CMSY as well prints two alphabets, and its \\mathcal stays CMSY's. Zapf Chancery
    (pzc) is one such face: held-out lib:81173ff3c8a2 p219 draws its \\mathcal{H}, \\mathcal{C} in
    ZapfChancery-MediumItalic, 29 glyph findings of the same character in ours, 28 in MathPix, against CMSY"""
    bare = [PREFIX.sub("", n) for n in names]
    has = lambda r: any(re.search(r, n) for n in bare)
    slanted, upright = has(r"rsfs\d+-Slant"), any(re.search(r"(?i)rsfs\d+$", n) for n in bare)
    eus, stix = has(r"EUS[MB]\d"), has(r"STIX\w*Script")
    chancery = has(r"ZapfChancery|URWChanceryL")    # psnfss's pzc: Zapf Chancery, URW's metric copy in the TeX tree
    faces = [f for f, on in (("rsfso", slanted), ("rsfs", upright and not slanted), ("eus", eus), ("stix", stix),
                             ("pzc", chancery)) if on]
    if slanted:
        out = [SCR_RSFSO]
    elif eus and not upright:
        out = [SCR_EUS]
    elif stix and len(faces) == 1:
        out = [SCR_STIX]
    else:
        out = []
    if len(faces) == 1 and not cmsy_letters:     # (the encoding is declared once, with \\mathscr's)
        out.append({"rsfso": SCR_RSFSO, "rsfs": r"\DeclareMathAlphabet{\mathscr}{U}{rsfs}{m}{n}", "eus": SCR_EUS,
                    "stix": r"\DeclareMathAlphabet{\mathscr}{LS1}{stixscr}{m}{n}",
                    "pzc": r"\DeclareMathAlphabet{\mathscr}{OT1}{pzc}{m}{it}"}[faces[0]].replace(r"{\mathscr}",
                                                                                                r"{\mathcal}"))
    return out


def chancery_scale(cs: list) -> float:
    """the size the page draws its Zapf Chancery letters at, over the size of the text on their baseline (`cs`: J.chars
    tuples); 1.0 where it draws none, or within TeX's own size precision (1%) of the text. Measured per page, never
    fixed: held-out lib:81173ff3c8a2 p219 draws \\mathcal{H} at 12.26 pt in 10.91 pt text, an author's scaled pzc
    (psnfss's ot1pzc.fd scales nothing)"""
    lines = collections.defaultdict(list)
    for c in cs:
        lines[round(c[2])].append(c)
    ratios = []
    for xs in lines.values():
        text = collections.Counter(round(c[8], 2) for c in xs if not re.search(r"ZapfChancery|URWChanceryL", c[7])
                                   and "x" not in style(c[7]))
        if text:
            base = text.most_common(1)[0][0]
            ratios += [c[8] / base for c in xs if re.search(r"ZapfChancery|URWChanceryL", c[7])]
    if not ratios:
        return 1.0
    r = sorted(ratios)[len(ratios) // 2]
    return 1.0 if abs(r - 1) < 0.01 else round(r, 3)


def chancery_preamble(pre: str, cs: list) -> str:
    """\\mathcal from Zapf Chancery scaled as the page draws it (`chancery_scale`), where the preamble takes it from pzc"""
    if r"\DeclareMathAlphabet{\mathcal}{OT1}{pzc}{m}{it}" not in pre:
        return ""
    r = chancery_scale(cs)
    if r == 1.0:
        return ""
    return (r"\DeclareFontFamily{OT1}{inkpzc}{}\DeclareFontShape{OT1}{inkpzc}{m}{it}{<-> s*[%s] pzcmi7t}{}"
            r"\DeclareMathAlphabet{\mathcal}{OT1}{inkpzc}{m}{it}" % r)


#: Symbol's slot of each lowercase Greek letter TeX names (psnfss's U/psy): \\phi is its phi1, \\varphi its phi,
#: \\varepsilon its epsilon; \\epsilon (lunate) Symbol has not, and it stays the maths font's
SYMBOL_GREEK = {"alpha": "a", "beta": "b", "gamma": "g", "delta": "d", "varepsilon": "e", "zeta": "z", "eta": "h",
                "theta": "q", "vartheta": "J", "iota": "i", "kappa": "k", "lambda": "l", "mu": "m", "nu": "n",
                "xi": "x", "pi": "p", "varpi": "v", "rho": "r", "sigma": "s", "varsigma": "V", "tau": "t",
                "upsilon": "u", "phi": "j", "varphi": "f", "chi": "c", "psi": "y", "omega": "w"}
#: a Symbol font as a page names it upright; mathptmx's slanted lowercase is psyro, pdfTeX's "StandardSymL-Slant_167"
SYMBOL_UPRIGHT = r"^(?:Symbol|StandardSymL|SymbolMT|Symbol-Regular)$"


def symbol_greek() -> str:
    """the lowercase Greek letters as upright Symbol's"""
    return "\n".join(["\\DeclareSymbolFont{inkgreekup}{U}{psy}{m}{n}"]
                     + ["\\DeclareMathSymbol{\\%s}{\\mathord}{inkgreekup}{`%s}" % (n, c) for n, c in SYMBOL_GREEK.items()])


#: an operator a page may draw in upright Symbol, and its maths declaration from Symbol (psy): its class, slot, and
#: for a delimiter its big form's slot in CMEX
SYMBOL_OPERATORS = {"+": ("+", "\\mathbin", 0x2B, None), "=": ("=", "\\mathrel", 0x3D, None),
                    "\u2212": ("-", "\\mathbin", 0x2D, None), "(": ("(", "\\mathopen", 0x28, 0x00),
                    ")": (")", "\\mathclose", 0x29, 0x01), "\u00d7": ("\\times", "\\mathbin", 0xB4, None),
                    "\u00b1": ("\\pm", "\\mathbin", 0xB1, None)}


def symbol_operators(ops: dict) -> list:
    """the operators the page draws in upright Symbol more often than in any other font, declared from Symbol (`ops`:
    glyph count per (font, operator)). Word's MathType sets + = − ( ) in Symbol (held-out lib:2ffb2566c9f4 p78 and
    lib:4333fb33b38b p51: 37 and 16 glyph and style findings against CMR's and CMSY's), where LaTeX's are CM's"""
    out = []
    for ch, (name, cls, slot, big) in SYMBOL_OPERATORS.items():
        sym = sum(n for (f, c), n in ops.items() if c == ch and re.match(SYMBOL_UPRIGHT, PREFIX.sub("", f)))
        other = sum(n for (f, c), n in ops.items() if c == ch) - sym
        if sym and sym > other:
            out.append("\\DeclareMathDelimiter{%s}{%s}{inkopsym}{\"%02X}{largesymbols}{\"%02X}" % (name, cls, slot, big)
                       if big is not None else "\\DeclareMathSymbol{%s}{%s}{inkopsym}{\"%02X}" % (name, cls, slot))
    return ["\\DeclareSymbolFont{inkopsym}{U}{psy}{m}{n}\n" + "\n".join(out)] if out else []


def symbol_unslanted(pdf: str, page: int) -> bool:
    """more than half of the page's lowercase Greek in a Symbol font is drawn with no shear: a producer slants Symbol by
    its text matrix (held-out lib:2ffb2566c9f4 p78: Symbol's θ and ς at a shear of 0.22, italic as CMMI's are, beside
    a SymbolItalic) and the name says nothing of it"""
    t = tool.cached(["mutool", "trace", pdf, str(page)], (pdf,), capture_output=True, text=True).stdout
    up = slant = 0
    for blk in re.finditer(r'<fill_text[^>]*transform="([^"]+)"[^>]*>(.*?)</fill_text>', t, re.S):
        a2, b2, c2, d2 = (float(x) for x in blk[1].split()[:4])
        for m in re.finditer(r'<span font="([^"]+)"[^>]*trm="([^"]+)"[^>]*>(.*?)</span>', blk[2], re.S):
            if not re.match(SYMBOL_UPRIGHT, PREFIX.sub("", m[1].split("+")[-1])):
                continue
            a1, b1, c1, d1 = (float(x) for x in m[2].split())
            c, d = c1 * a2 + d1 * c2, c1 * b2 + d1 * d2    # the text matrix, then the page's: either may slant
            n = len(re.findall(r'unicode="[\u03b1-\u03c9\u03d1\u03d5\u03d6]"', m[3]))
            if abs(c) < 0.05 * abs(d):
                up += n
            else:
                slant += n
    return up > slant


def symbol_shear(pdf: str, page: int) -> float | None:
    """the median shear (c/d of the text matrix, then the page's) of the page's lowercase Greek in a slanted Symbol
    font; None where none is slanted"""
    t = tool.cached(["mutool", "trace", pdf, str(page)], (pdf,), capture_output=True, text=True).stdout
    shears = []
    for blk in re.finditer(r'<fill_text[^>]*transform="([^"]+)"[^>]*>(.*?)</fill_text>', t, re.S):
        a2, b2, c2, d2 = (float(x) for x in blk[1].split()[:4])
        for m in re.finditer(r'<span font="([^"]+)"[^>]*trm="([^"]+)"[^>]*>(.*?)</span>', blk[2], re.S):
            if not re.match(SYMBOL_UPRIGHT, PREFIX.sub("", m[1].split("+")[-1])):
                continue
            a1, b1, c1, d1 = (float(x) for x in m[2].split())
            c, d = c1 * a2 + d1 * c2, c1 * b2 + d1 * d2
            if d and abs(c) >= 0.05 * abs(d):
                shears += [abs(c / d)] * len(re.findall(r'unicode="[\u03b1-\u03c9\u03d1\u03d5\u03d6]"', m[3]))
    return sorted(shears)[len(shears) // 2] if shears else None


#: mathptmx's slanted Symbol (psyro) is URW's slanted by .167; a page that slants Symbol by another shear gets URW's at
#: its own, where they differ by more than this (outside lib:2ffb2566c9f4 p79, Word's Symbol at .22: its θ at 11 pt,
#: 400 dpi, 96 px from psyro's and 36 px from URW's at .22, on each of 9)
SYMBOL_SHEAR_STEP = 0.02


def slanted_symbol_greek(shear: float) -> str:
    """the lowercase Greek letters from URW's Symbol slanted by `shear`: psyro's metrics under its own name, which
    ownfont.place copies beside lines.tex, and a \\pdfmapline that slants the font program. It stands where psyro
    stood, so its \\phi and \\varphi are psyro's under mathptmx, f and j (SYMBOL_GREEK's are the other way: outside p77,
    a reading's \\phi for the page's U+03C6 came back U+03D5 and both went unpaired)"""
    tag = "O%06x-SymbolSlant" % round(shear * 1000)
    return "\n".join(["\\pdfmapline{+%s StandardSymL \" %.3f SlantFont \" <usyr.pfb}" % (tag, shear),
                      "\\DeclareFontFamily{U}{inksysl}{}\\DeclareFontShape{U}{inksysl}{m}{n}{<-> %s}{}" % tag,
                      "\\DeclareSymbolFont{inkgreeksl}{U}{inksysl}{m}{n}"]
                     + ["\\DeclareMathSymbol{\\%s}{\\mathord}{inkgreeksl}{`%s}" % (n, c)
                        for n, c in dict(SYMBOL_GREEK, phi="f", varphi="j").items()])


def greek_preamble(kinds: dict, pre: list, unslanted=lambda: True, shear=lambda: None) -> list:
    """[cm_greek(..)] where the preamble takes mathptmx and CMMI draws the page's Greek (`kinds`: glyph count per
    (font, kind), G a Greek letter or \\partial); [symbol_greek()] where upright Symbol draws more than half of the
    page's lowercase Greek (held-out lib:382635c9325b p3: α, δ, θ in StandardSymL beside CMMI10 letters, every one a
    glyph finding against CMMI's italic in every column) and `unslanted()` says the page draws it upright; []
    otherwise"""
    cmmi = {PREFIX.sub("", f) for (f, k), n in kinds.items() if n and re.match(r"CMMI\d", PREFIX.sub("", f))}
    if MATHPTMX in pre and any(n for (f, k), n in kinds.items() if k == "G" and re.match(r"CMMI\d", PREFIX.sub("", f))):
        return [cm_greek(all(re.match(r"CMMI10", f) for f in cmmi))]
    greek = sum(n for (f, k), n in kinds.items() if k == "G")
    up = sum(n for (f, k), n in kinds.items() if k == "G" and re.match(SYMBOL_UPRIGHT, PREFIX.sub("", f)))
    if greek and 2 * up > greek:
        if unslanted():
            return [symbol_greek()]
        sh = shear()                                 # slanted Symbol: at the page's own shear where not psyro's
        if sh is not None and abs(sh - 0.167) > SYMBOL_SHEAR_STEP:
            return [slanted_symbol_greek(sh)]
    return []


def cm_greek(scaled: bool) -> str:
    """CM_GREEK's declarations: from CMMI's designed sizes, or from CMMI10 at every size where the page has no other
    CMMI (eqlists final-clean lib:9d15a1a1b1d3 p278: one font CMMI106 at 9.96, 6.97 and 4.98 bp; CMMI7's design at
    script size was flagged against it)"""
    fam = "cmm"
    pre = ""
    if scaled:
        fam = "inkcmmten"
        pre = ("\\DeclareFontFamily{OML}{inkcmmten}{\\skewchar\\font=127 }"
               "\\DeclareFontShape{OML}{inkcmmten}{m}{it}{<-> cmmi10}{}")
    return pre + "\\DeclareSymbolFont{inkcmgreek}{OML}{%s}{m}{it}" % fam + "".join(
        "\\DeclareMathSymbol{\\%s}{\\mathord}{inkcmgreek}{\"%02X}" % (n, k) for n, k in GREEK_OML)


def mathptmx_page(kinds: dict) -> bool:
    """the page's maths is set by mathptmx: maths fonts on the page (mathptmx takes . , < > from CMMI, + = ( ) from
    CMR, Greek from Symbol, the rest from CMSY/CMEX; CMR is maths on a Times page), but CMMI draws no letter and CMR no digit, and Times italic
    draws letters. `kinds`: glyph count per (font, L letter | D digit | O other). Without it the judge set such a page's
    maths letters in CMMI against the page's Nimbus italic: held-out2 lib:7d0e122ab412 p391, a cases display's 0 and
    + flagged beside them (MathPix 0.0210 -> 0.0041 with mathptmx). Times with CM maths has CMMI letters and CMR
    digits (board 0864 p4: 22 and 136) and keeps CM"""
    has = lambda r, k: any(n for (f, kk), n in kinds.items() if kk == k and re.match(r, f))
    maths = any(re.match(r"CM(?:MI|SY|EX|R)\d|StandardSymL|Symbol", f) for f, _ in kinds)   # a short line: + = only
    return maths and not has(r"CMMI\d", "L") and not has(r"CMR\d", "D") and has(TIMES_ITALIC, "L")


MATHPAZO = r"\usepackage{mathpazo}"
#: maths packages that set a Palatino page's maths letters themselves
PAZO_OTHERS = r"PazoMath|zplm|NewPXMI|pxmi|EURM|CMMI\d|MTMI|LMMathItalic"


def mathpazo_page(kinds: dict) -> bool:
    """a Palatino page's maths is mathpazo's where no PazoMath glyph says so: mathpazo takes Latin maths letters from
    Palladio's own italic, so a formula of Latin letters prints URWPalladioL-Ital beside maths symbols (eqlists
    2002.06055 p104: MnSymbol and Palladio italic only; set in CMMI, its maths letters were flagged against the
    page's Palladio). `kinds` as mathptmx_page: maths fonts on the page, Palladio italic drawing letters, and no
    other maths-letter font drawing one"""
    has = lambda r, k: any(n for (f, kk), n in kinds.items() if kk == k and re.search(r, f))
    maths = any(re.match(r"CM(?:SY|EX)\d|MnSymbol|MSBM|MSAM", f) for f, _ in kinds)
    return maths and has(r"^URWPalladioL-Ital$|^Palatino-Italic$", "L") and not has(PAZO_OTHERS, "L")


#: a page set with unicode-math (an OpenType maths font) takes its operator names, \\ln, \\sin, from its text family
#: at the text size, where its maths is set at the maths font's (board Chats-5 p6: DejaVuSerif's l and n at 10.91 pt in
#: every \\ln, in maths at 13.19, set in Latin Modern: 4 formulas not exact in each column). \\mathrm too, which
#: unicode-math sets in the main font (outside Chats-5 p4: a reading's \\mathrm letters set in Latin Modern against the
#: page's DejaVuSerif, 15 findings)
OPNAMES = ("\\DeclareFontFamily{T1}{inkopnames}{}\\DeclareFontShape{T1}{inkopnames}{m}{n}{<-> s*[%.4f] %s}{}"
           "\\DeclareFontShape{T1}{inkopnames}{b}{n}{<-> s*[%.4f] %s}{}\\makeatletter"
           "\\DeclareSymbolFont{inkopnames}{T1}{inkopnames}{m}{n}\\SetSymbolFont{inkopnames}{bold}{T1}{inkopnames}{b}{n}"
           "\\renewcommand\\operator@font{\\mathgroup\\syminkopnames}"
           "\\SetMathAlphabet\\mathrm{normal}{T1}{inkopnames}{m}{n}\\SetMathAlphabet\\mathrm{bold}{T1}{inkopnames}{b}{n}"
           "\\makeatother")


def fd_shapes(family: str) -> dict:
    """{series: external font name} of a T1 family's upright shapes, m and b, from its .fd ({} where the .fd is not
    found or a shape is a substitution)"""
    path = next((p for p in kpse.which("T1%s.fd" % family, "t1%s.fd" % family).split("\n") if p.strip()), "")
    if not path:
        return {}
    with open(path, encoding="latin-1") as f:
        fd = f.read()
    return {m[1]: m[2] for m in re.finditer(r"\\DeclareFontShape\{T1\}\{[^}]*\}\{(m|b)\}\{n\}\{\s*<->\s*"
                                            r"(?:\\[A-Za-z@]+\s*|s\*\[[^\]]*\]\s*)?([A-Za-z][\w-]*)\s*\}", fd)}


def opnames_preamble(fam: str, sizes) -> str:
    """OPNAMES for the text family, scaled from the maths size to the text size, on a page whose maths is an OpenType
    maths font's (`sizes`: (text, maths) size from `otf_maths`, or None); "" elsewhere, on a CM page and where the
    family's .fd does not give both shapes"""
    if not sizes or fam not in NFSS or fam == "cm":
        return ""
    shapes = fd_shapes(NFSS[fam])
    if "m" not in shapes or "b" not in shapes:
        return ""
    r = sizes[0] / sizes[1]
    return OPNAMES % (r, shapes["m"], r, shapes["b"])


def maths_packages(names) -> list:
    """the maths packages the page's font names call for (MATHFAM), in MATHFAM's order; txfonts alone where its
    symbol fonts are, since its rtxmi matches newtxmath's rule too"""
    pre = [p for r, p in MATHFAM if any(re.search(r, n) for n in names)]
    if r"\usepackage{txfonts}" in pre:
        pre = [x for x in pre if x != r"\usepackage{newtxmath}"]
    return pre


def symbol_packages(pre: list, kinds) -> list:
    """pre without each SYMBOL_PACKAGES package whose fonts draw no more of the page's symbols (kinds' "O") than CMSY
    and CMEX: one embedded glyph of such a font set every symbol and delimiter of the page in its design. MnSymbol's
    double angles stay declared from its own font (MNSYMBOL_ANGLES)"""
    sym = lambda rx: sum(n for (f, k), n in kinds.items() if k == "O" and re.search(rx, f))
    out = []
    for x in pre:
        rx = SYMBOL_PACKAGES.get(x)
        if rx is not None and sym(rx) <= sym(CM_SYMBOL_FONTS):
            if x == r"\usepackage{MnSymbol}":
                out.append(MNSYMBOL_ANGLES)
            continue
        out.append(x)
    return out


def font_preamble(pdf: str, page: int, standin: bool = False) -> tuple[str, str]:
    """the page's text family, chosen by glyph count, plus any maths family it uses; "unmapped" when most text
    glyphs are in fonts no FAMILIES entry sets (the judge then sets the page in a stand-in family, STATUS OK_STANDIN).
    `standin`: that stand-in, the family of the page's mapped glyphs, else cm"""
    glyphs, font, kinds, ops = collections.Counter(), "", collections.Counter(), collections.Counter()
    for fn, c in re.findall(r'<font name="([^"]*)"|<char c="(.*?)"', stext(pdf, str(page))):
        if fn:
            font = fn.split("+")[-1]
        elif c.strip():
            glyphs[font] += 1
            if html.unescape(c) in SYMBOL_OPERATORS:
                ops[(font, html.unescape(c))] += 1
            u = html.unescape(c)                     # a script letter (ℰ, U+1D49C..) is its letter's: kind "S"
            kinds[(font, "L" if re.fullmatch("[A-Za-z]", u) else "D" if u.isdigit()
                   else "S" if len(u) == 1 and re.fullmatch("[A-Za-z]", unicodedata.normalize("NFKC", u))
                   else "G" if re.fullmatch("[\u03b1-\u03c9\u03d1\u03d5\u03d6\u03f1\u03f5\u2202]", html.unescape(c)) else "O")] += 1
    fams, unmapped, nameless = collections.Counter(), 0, 0
    for n, cnt in glyphs.items():
        if re.search(MATHFONT + r"|Inconsolata|Courier|CMTT|Mono|Symbol|Dingbat", n):
            continue
        if TYPE3_NAMELESS.fullmatch(n):              # no name to map: the page's named fonts say the family
            nameless += cnt
            continue
        hit = next((f for r, _, f in FAMILIES if re.search(r, n)), None)
        if hit:
            fams[hit] += cnt
        else:
            unmapped += cnt
    if not standin and (unmapped > sum(fams.values()) or (nameless and not fams)):   # most text glyphs are in a family TeX cannot
        return "unmapped", ""                                           # set, or in fonts with no name: no XOR
    fam = fams.most_common(1)[0][0] if fams else "cm"
    if fam == "cm" and len(fams) > 1:                # CM's digits, brackets and signs are any page's maths: the letters say
        words = collections.Counter()                # which family the text is in (845e91831319 p10: 183 CMR glyphs, no letter
        for (n, k), cnt in kinds.items():            # among them, outvoted 101 of DejaVu Serif)
            if k == "L" and not re.search(MATHFONT + r"|Inconsolata|Courier|CMTT|Mono|Symbol|Dingbat", n):
                words[next((f for r, _, f in FAMILIES if re.search(r, n)), None)] += cnt
        words.pop(None, None)
        if words and words.most_common(1)[0][1] > words["cm"]:
            fam = words.most_common(1)[0][0]
    pre = [next(p for _, p, f in FAMILIES if f == fam)]
    if fam == "cm" and 2 * sum(n for f, n in glyphs.items() if re.search(CM_SANS_TEXT, f)) > fams["cm"]:
        pre.append(CM_SANS_DEFAULT)
    pre += symbol_packages(maths_packages(glyphs), kinds)
    if EULERVM in pre and any(n for (f, k), n in kinds.items() if k == "D" and re.match(r"EUR[MB]\d", f)):
        pre.insert(pre.index(EULERVM), EULER_DIGITS)
    if mathptmx_page(kinds) and MATHPTMX not in pre:
        pre.append(MATHPTMX)
    if fam == "palatino" and mathpazo_page(kinds) and MATHPAZO not in pre:   # in MATHFAM's place: before MnSymbol,
        mn = [j for j, x in enumerate(pre) if x == r"\usepackage{MnSymbol}"]   # whose symbols it would replace
        pre.insert(mn[0] if mn else len(pre), MATHPAZO)
    pre += greek_preamble(kinds, pre, lambda: symbol_unslanted(pdf, page), lambda: symbol_shear(pdf, page))
    pre += symbol_operators(ops)
    cmsy_letters = any(n for (f, k), n in kinds.items() if k in "LS" and re.search(r"CMSY\d", f))
    pre += script_preamble(glyphs, cmsy_letters)
    if MATHPTMX in pre and cmsy_letters and not any(re.search(r"(?i)rsfs\d", n) for n in glyphs):
        pre.append(CM_CAL)
    if any(re.match(r"(?:LinLibertineI|LibertineMathMI)\d*$", n) for n in glyphs):
        pre = [x for x in pre if x != r"\usepackage{newtxmath}"] + [NEWTX_LIBERTINE]
    if (any(re.search(r"newtxmath", x) for x in pre)
            and cm_digits_typeset(pdf, page)):
        pre.append(CM_OPERATORS)
        pre.insert(next(j for j, x in enumerate(pre) if re.search(r"newtxmath", x)), NEWTX_NOOPT)
    if NEWTX_LIBERTINE in pre and any(LEGACY_ITALIC.match(n) for n in glyphs) and any(
            re.fullmatch(r"rtxmi[57]?", n) for n in glyphs):
        pre.append(ELL_RTXMI)
    if any(re.search(r"newtxmath", x) for x in pre) and cmsy_at_design(pdf, page):
        pre.append(CMSY_FIXED)
    if (any(re.search(r"newtxmath", x) for x in pre) and cmsy_letters
            and not any(re.search(r"(?i)rsfs\d", n) for n in glyphs)):
        pre.append(CM_CAL)                            # after newtxmath, which declares its own: an older newtxmath kept
        # CMSY's \mathcal (arxiv.2006.07859 p4, p6, p7: \mathcal{E} in CMSY9 beside LibertineMathMI, set in newtx's
        # own, 8 glyph findings)
    if r"\usepackage{bbold}" in pre and any(re.search(r"newtxmath", x) for x in pre):
        pre = [x for x in pre if x != r"\usepackage{bbold}"] + [r"\usepackage{bbold}"]   # after newtxmath, which
        # takes \mathbb back (arxiv.1910.03262 p4, p5, arxiv.2004.13117 p3: \mathbb{1} in BBOLD10 drawn as msbm's ⊮)
    if any(re.search(TIMES_ITALIC, n) for n in glyphs) and not any(re.match(r"CMTI\d", n) for n in glyphs):
        pre.append(MATHIT_PTM)                        # the page's \mathit is its Times italic, not CMTI
    if any(re.match(r"CMTT\d", n) for n in glyphs):   # the page's typewriter is OT1 Computer Modern: T1's is cm-super,
        pre.append(OT1_TT)                            # whose m and - differ (board lib:d68e0271bd4d p334, 10 glyphs)
    if any(re.match(CM_SLANTED, n) for n in glyphs):   # its slanted faces too (OT1_SL)
        pre.append(OT1_SL)
    # its typewriter in txfonts' own: read as typewriter since txtt/txbtt/t1xtt are (style), a right \\texttt is then
    # compared on shape, and the judge's cm-super typewriter differs from txtt in every glyph (heldout2 p1272-beyer p6:
    # ours' code, 323 glyph findings against the page's txtt)
    if any(re.match(r"txb?tt$", n) for n in glyphs):
        pre.append(r"\DeclareTextFontCommand{\texttt}{\fontencoding{OT1}\fontfamily{txtt}\selectfont}")
    elif any(re.match(r"t1xb?tt$", n) for n in glyphs):
        pre.append(r"\renewcommand{\ttdefault}{txtt}")
    # and in Inconsolata, \usepackage{inconsolata}'s zi4 (INCONSOLATA): the reading's right \texttt was set in
    # cm-super's typewriter and flagged in every glyph (heldout2 2024.emnlp-main.153 p6 ours: 26 of its 72 glyph
    # findings, a URL; eqlists arxiv.2405.07987 p8: \texttt{pos} in maths)
    elif any(re.match(INCONSOLATA_FONT, n) for n in glyphs):
        pre.append(INCONSOLATA)
    # and in narrow Courier, URW's at pdftex's ExtendFont .85 (pslatex's pcrr7tn/pcrr8tn, NARROW_COURIER): set in full
    # Courier, every letter of a right \texttt was too wide (held-out atc24-zhong p4 ours: 55 glyph findings)
    elif any(re.match(NARROW_COURIER_FONT, n) for n in glyphs):
        pre.append(NARROW_COURIER)
    if any(re.match(CM_SANS, n) for n in glyphs):      # its sans (OT1_SF)
        pre.append(OT1_SF)
        pre.append(OT1_SF_MATH)
    if any(re.match(r"CMCSC\d", n) for n in glyphs):   # its small caps
        pre.append(OT1_SC)

    # text in nameless Type 3 (dvips's PK bitmaps) and no cm-super outline on the page: the reading's T1 text is set
    # from the same bitmaps, compared ink against ink (T-0158 J2; against cm-super's outlines 43 of p12's 590 flagged)
    # ... and the bitmaps carry the text: a page of CMR10 outlines with five glyphs in two nameless Type 3 fonts
    # (held-out lib:cf848287cc59 p282: 1734 CM outline text glyphs) had its whole text set from those bitmaps, and its
    # t, h flagged in both columns
    pk_text = sum(c for n, c in glyphs.items() if TYPE3_NAMELESS.fullmatch(n))
    cm_outline = sum(c for n, c in glyphs.items() if re.match(r"CM(?:R|TI|BX|BXTI|SL|SS|SSBX|SSI|CSC|U|B)\d", n))
    if (nameless and fam == "cm" and pk_text >= cm_outline
            and not any(re.match(r"SF[A-Z]{2}\d{4}$", n) for n in glyphs)):
        pre.append(PK_PRE)
        if t1_bitmaps(pdf, [n for n in glyphs if TYPE3_NAMELESS.fullmatch(n)]):
            pre.append(PK_T1)
    # cmr's own `` and '' (board 2103.01507 p118) on a page whose text is OT1 CM; not where it is T1 (EC bitmaps)
    if (fam == "cm" and any(re.match(r"CMR\d", n) for n in glyphs) and PK_T1 not in pre
            and not any(re.match(r"SF[A-Z]{2}\d{4}$", n) for n in glyphs)):
        pre.append(OT1_QUOTES)
    # and in any CM face, with its accented letters, letter and accent (OT1_ACCENTS): lib:99ced4f13e9a p5 prints only
    # CMTI, its italic quotes and umlauts flagged; not where it is T1 (cm-super), nor where the reading is set in the
    # page's own bitmaps (PK_PRE). The CM faces must carry most of its text: Uebung12 p2 sets its text in LM Roman
    # (T1, one glyph per umlaut) and only its maths digits in CMR10, and its umlauts went unpaired (0.0294 -> 0.0548)
    cm_text = sum(c for n, c in glyphs.items() if re.match(r"CM(?:R|TI|BX|BXTI|SL|SS|SSBX|SSI|CSC|U)\d", n))
    t1_text = sum(c for n, c in glyphs.items() if re.match(r"(?:LMRoman|LMSans|EC[A-Z]{2}\d|SF[A-Z]{2}\d{4}$)", n))
    if (fam == "cm" and cm_text > t1_text
            and PK_PRE not in pre and not any(re.match(r"SF[A-Z]{2}\d{4}$", n) for n in glyphs)):
        pre += [x for x in (OT1_QUOTES, OT1_ACCENTS, OT1_UNDERSCORE) if x not in pre]
    if OT1_QUOTES in pre and ot1_raw_quote_is_cmr(pdf, page):
        pre.append(OT1_RAW_QUOTES)
    if r"\usepackage{mathptmx}" in pre:
        tp = times_parens(pdf, page)
        pre += [MT_PARENS] * ("(" in tp) + [T_BRACKETS] * ("[" in tp)
    # and where the page's bold italic is the TEXT face's (Times-BoldItalic, style "bi"): its \\boldsymbol letters
    # printed there, and the judge's fell to Times-Italic, a false bi>i (pdfdrill-85 via the coordinator, 2026-12-21:
    # a held-out display's \\boldsymbol{r}). The declaration sets only the bold maths version's letters
    if MATHPTMX in pre and any(style(n) in ("xbi", "bi") for n in glyphs):
        pre.append(BOLD_MATHS_ITALIC)
    if scaled_cmex(pdf, page):
        one = cmex_sizes(pdf, page)
        pre.append(CMEX_FIXED % one[0] if len(one) == 1 else CMEX_SCALED)
    if EULERVM in pre:
        pre.append(euler_sizes(pdf, page))
    # a maths package that resets the text families (TEXT_RESETS) goes before the text family's package, which then
    # keeps the text: after times, lmodern set a Times body in Latin Modern (open page 2ffb87b2-18, pdfdrill-85
    # 2026-12-25: 822 glyph findings of 1452 on a right reading) and mathpazo in Palatino (open f2-c3024161-33: its
    # \\mathbb in PazoMathBlackboardBold, 1697 of 2700). Not cmbright, which sets its own maths; cm has no text
    # package (""), and LM is its text too
    if pre[0] and fam != "cmbright":
        first = [x for x in pre[1:] if TEXT_RESETS.get(x, fam) != fam]
        pre = first + [x for x in pre if x not in first]
    # each loaded package's overwritten amssymb names restored, after everything that declares them (AMS_RESTORE)
    pre += [AMS_RESTORE[x] for x in list(pre) if x in AMS_RESTORE]
    return fam, "\n".join(x for x in pre if x)


#: 255 - x: a render's grey inverted
NEGATIVE = bytes(range(255, -1, -1))


def dark_half(grey: bytes) -> bool:
    """more than half of a render's pixels darker than INK: most of a page is background, so its ink is light"""
    return 2 * len(grey.translate(None, bytes(range(INK, 256)))) > len(grey)


@functools.lru_cache(maxsize=CACHE_SIZE)
def negative(pdf: str, page: int) -> bool:
    """a page printed light on dark (a slide: white text and a white fraction bar on black, board Uebung12 p2): every
    render of it is inverted (`pgm`), else its background read as ink, its bar was no page rule and the reading's
    right 1/(det A) bar counted invented. Decided once per page on the WHOLE page at 30 dpi: a crop can be mostly
    dark on an ordinary page (a black figure). A pdflatex snippet page is white and never one"""
    out = tool.cached(["pdftoppm", "-cropbox", "-r", "30", "-gray", "-hide-annotations", "-f", str(page), "-l",
                          str(page), "-singlefile", pdf], (pdf,), capture_output=True, check=True).stdout
    m = re.match(rb"P5\s+(\d+)\s+(\d+)\s+255\s", out)
    return dark_half(out[m.end():])


def pgm(pdf: str, page: int, dpi: int, crop: tuple | None = None) -> tuple[int, int, bytes]:
    """poppler (FreeType, unhinted), anti-aliasing off, grey, the CropBox: the frame mutool's stext and trace
    coordinates are in (without -cropbox poppler renders the MediaBox, and a page cropped inside it -- board
    lib_d68e0271bd4d p334, CropBox at 43 87 -- had every glyph compared against ink 43 x 95 pt away)"""
    cmd = ["pdftoppm", "-cropbox", "-r", str(dpi), "-gray", "-aa", "no", "-aaVector", "no", "-hide-annotations",
           "-f", str(page), "-l", str(page)]
    if crop:
        cmd += ["-x", str(crop[0]), "-y", str(crop[1]), "-W", str(crop[2]), "-H", str(crop[3])]
    out = tool.cached(cmd + ["-singlefile", pdf], (pdf,), capture_output=True, check=True).stdout
    m = re.match(rb"P5\s+(\d+)\s+(\d+)\s+255\s", out)
    grey = out[m.end():]
    return int(m[1]), int(m[2]), grey.translate(NEGATIVE) if negative(pdf, page) else grey


def page_size(pdf: str, page: int) -> tuple[float, float]:
    """CropBox width and height in pt (the frame poppler renders and MathPix measures)"""
    x = tool.cached(["pdfinfo", "-box", "-f", str(page), "-l", str(page), pdf], (pdf,), capture_output=True, text=True,
                       check=True).stdout
    m = re.search(rf"Page\s+{page} CropBox:\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)", x)
    return float(m[3]) - float(m[1]), float(m[4]) - float(m[2])


def score(diff: set) -> tuple[int, int, int]:
    """(xor pixels, solid pixels, largest 8-connected piece)"""
    par = {p: p for p in diff}

    def f(p):
        while par[p] != p:
            par[p] = par[par[p]]
            p = par[p]
        return p
    for (x, y) in diff:
        for d in ((1, 0), (0, 1), (1, 1), (-1, 1)):
            q = (x + d[0], y + d[1])
            if q in diff:
                par[f((x, y))] = f(q)
    piece = max(collections.Counter(f(p) for p in diff).values(), default=0)
    solid = sum(1 for (x, y) in diff if (x + 1, y) in diff and (x, y + 1) in diff and (x + 1, y + 1) in diff)
    return len(diff), solid, piece


HOLE_MIN = 3                                    # inkcmp glyphs: a white region is a hole from this many px
# (board, 89131 pairs of one glyph name on the glyph route: at 1 px 77 pairs differ in holes without a flag -- raster
# pinholes where an arm meets a stem; from 3 px none does)
INKCMP = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "build", "inkcmp")
_PROGRAM_OF = {}


class OldProgram(RuntimeError):
    """build/inkcmp was not built from this tree's C sources"""


def own_program() -> None:
    """raises OldProgram unless INKCMP was built from the C sources and the gd3.pin of this tree (the Makefile's
    SOURCES; `inkcmp sources` prints it). Asked once per program and process"""
    if INKCMP not in _PROGRAM_OF:
        root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        h = hashlib.sha256()
        for f in sorted(os.path.relpath(f, root) for f in glob.glob(os.path.join(root, "c", "*", "*.[ch]"))) + ["gd3.pin"]:
            with open(os.path.join(root, f), "rb") as fh:
                h.update(fh.read())
        try:
            p = tool.run([INKCMP, "sources"], capture_output=True, text=True)
            said = p.stdout.strip() if p.returncode == 0 else "none"
        except OSError as e:
            raise OldProgram(f"{INKCMP} cannot be run ({e.strerror}): run make") from e
        _PROGRAM_OF[INKCMP] = (said, h.hexdigest()[:16])
    said, want = _PROGRAM_OF[INKCMP]
    if said != want:
        raise OldProgram(f"{INKCMP} was built from other C sources (it says {said}, this tree is {want}): run make")
TR = re.compile(r'<page number="(\d+)"|<fill_text [^>]*transform="([^"]+)"|<span font="([^"]+)"[^>]*trm="([^"]+)"|'
                r'<g unicode="([^"]*)" glyph="([^"]*)" x="([^"]+)" y="([^"]+)"|</fill_text>|'
                r'<(?:stroke_text|clip_text|clip_stroke_text|ignore_text)\b')


#: LaTeX's own \\baselineskip per size (size10.clo, size11.clo, size12.clo), where 1.2 times the size had stood:
#: array rows and their \\left( \\right) are as tall as the baselineskip makes them, and on an 11 pt page 13.14 pt
#: against the page's 13.6 set every bracket of held-out Uebung_02 p1's matrices a size short (6 glyph findings in
#: MathPix's column, 4 in ours; none with the table)
LATEX_SKIP = ((5, 6), (6, 7), (7, 8), (8, 9.5), (9, 11), (10, 12), (10.95, 13.6), (12, 14.5), (14.4, 18), (17.28, 22),
              (20.74, 25), (24.88, 30))


#: a reading's size switches at its page's class (size11.clo, size12.clo: size, \\baselineskip), where the judge's
#: 10 pt class had stood: on a 12 pt page \\large is 14.4 pt, not 12 (outside arxiv.2309.13736 p6: \\text{\\large 0}
#: at 14.35 bp on the page, set at 12; its {\\small ...} matrix at 9 pt for the class's 10.95). \\normalsize is the
#: judge's own line size, set apart (`page_geometry`). A 9 pt page's are extsizes' size9.clo (outside arxiv.1705.02667
#: p4, sig-alternate: a reading's \\small display, CMMI8 at 7.97 bp on the page, was set at the 10 pt class's 9)
CLASS_SIZES = {9: (("tiny", 5, 6), ("scriptsize", 6, 7), ("footnotesize", 7, 8), ("small", 8, 9), ("large", 10, 12),
                   ("Large", 11, 13), ("LARGE", 12, 14), ("huge", 14, 18), ("Huge", 17, 22)),
               10.95: (("tiny", 6, 7), ("scriptsize", 8, 9.5), ("footnotesize", 9, 11), ("small", 10, 12),
                       ("large", 12, 14), ("Large", 14.4, 18), ("LARGE", 17.28, 22), ("huge", 20.74, 25),
                       ("Huge", 24.88, 30)),
               12: (("tiny", 6, 7), ("scriptsize", 8, 9.5), ("footnotesize", 10, 12), ("small", 10.95, 13.6),
                    ("large", 14.4, 18), ("Large", 17.28, 22), ("LARGE", 20.74, 25), ("huge", 24.88, 30),
                    ("Huge", 24.88, 30))}


def class_sizes(ac: list) -> str:
    """the size switches of the page's class where its body text is 9, 11 or 12 pt (CLASS_SIZES), else "": the body
    size is the commonest size of the page's letters, as `line_spread` reads it"""
    body = collections.Counter(round(c[8], 3) for c in ac if c[8] > 0 and c[0].isalpha())
    if not body:
        return ""
    pt = set_size(body.most_common(1)[0][0])
    sizes = next((v for k, v in CLASS_SIZES.items() if abs(pt / k - 1) < 0.005), None)
    if not sizes:
        return ""
    return ("\\makeatletter" + "".join("\\DeclareRobustCommand\\%s{\\@setfontsize\\%s{%g}{%g}}" % (n, n, z, b)
                                      for n, z, b in sizes) + "\\makeatother")


#: how far a page's line pitch may differ from LaTeX's for its size before it is the page's own (\\linespread)
SPREAD_MIN = 0.03
#: the body-size text letters a baseline holds to count as a text line in `line_spread`
SPREAD_LINE = 15


def line_spread(ac: list) -> str:
    """\\linespread{f} where the page's body lines are f times LaTeX's \\baselineskip for their size apart, else "".
    An array's or a matrix's rows are spaced by a strut of the \\baselineskip, and \\left[ picks its size step
    from their height: eqlists 2004.05631v1 (tufte-book: 10 pt on 14 pt) set its 2x2 bmatrix rows 14.0 pt apart, the
    judge's at 12 pt 12.8, and its \\left[ came out one step smaller (23.9 pt against 29.9), flagged on 34 brackets.
    The pitch is the commonest distance, 1 to 2 body sizes, between neighbouring text lines (SPREAD_LINE letters of
    a text face at the body size): a maths page's displays and scripts (1407.4737 p12) do not vote"""
    body = collections.Counter(round(c[8], 3) for c in ac if c[8] > 0 and c[0].isalpha())
    if not body:
        return ""
    T = body.most_common(1)[0][0]
    per = collections.Counter(round(c[2], 1) for c in ac if c[0].isalpha() and abs(c[8] / T - 1) < 0.01
                              and not re.search(MATHFONT + "|" + MATHLETTER, c[7].split("+")[-1]))
    ys = sorted(y for y, n in per.items() if n >= SPREAD_LINE)     # text lines, not a display's baselines
    gaps = collections.Counter(round(b - a, 1) for a, b in zip(ys, ys[1:]) if T <= b - a <= 2 * T)
    if not gaps or gaps.most_common(1)[0][1] < 5:
        return ""
    pitch = gaps.most_common(1)[0][0] * 72.27 / 72
    pt = set_size(T)
    f = pitch / latex_skip(pt)
    return "\\linespread{%.4f}" % f if abs(f - 1) > SPREAD_MIN else ""


def latex_skip(pt: float) -> float:
    """the \\baselineskip LaTeX sets a size at; 1.2 times a size it has no entry for"""
    near = min(LATEX_SKIP, key=lambda x: abs(x[0] - pt))
    return near[1] if abs(near[0] - pt) < .06 else pt * 1.2


_BOXES = {}


def letter_boxes(path: str) -> dict:
    """some letters' outline boxes (x0, x1, font units) in a font program, by fontforge"""
    if path not in _BOXES:
        code = ("import fontforge, sys\nf = fontforge.open(sys.argv[1])\n"
                "print(' '.join('%s:%d,%d' % (g, f[g].boundingBox()[0], f[g].boundingBox()[2]) "
                "for g in 'CDrmxBEn' if g in f and f[g].isWorthOutputting()))")
        out = tool.run(["fontforge", "-lang=py", "-c", code, path], capture_output=True, text=True,
                             timeout=ownfont.FONTFORGE_TIMEOUT).stdout.split()
        _BOXES[path] = {w.split(":")[0]: tuple(int(v) for v in w.split(":")[1].split(",")) for w in out if ":" in w}
    return _BOXES[path]


def urw_italic(src: str) -> bool:
    """the page's Times-Italic program is URW's (NimbusRomNo9L-ReguItal, utmri8a), letter for letter: its outline
    boxes equal URW's within 2 units. lib:bdac87f1694c, lib:a38c1f512260 and lib:55414ef637fe embed it under the name
    Times-Italic; set from their own program the letters gained nothing and a long display re-paired worse"""
    ref = kpse.which("utmri8a.pfb").strip()
    if not ref:
        return False
    a, b = letter_boxes(src), letter_boxes(ref)
    common = [g for g in a if g in b]
    return len(common) >= 2 and all(abs(a[g][0] - b[g][0]) <= 2 and abs(a[g][1] - b[g][1]) <= 2 for g in common)


def maths_copy(tag: str) -> str | None:
    """a built text TFM as a maths letter font: the same glyphs (the same pfb, by its FontName) with no LIGTABLE. TeX
    kerns and ligates consecutive letters of one font in maths too, and mathptmx's letters (zptmcmrm) carry neither:
    with the page's text kerning lib:bdac87f1694c p50's long display drifted, an m paired with its neighbour's
    partner (place -4.5) and letters went unpaired"""
    mtag = tag.replace("-Italic", "-MathItalic", 1) if "-Italic" in tag else tag + "-Math"
    src = ownfont.TFM.get(tag)
    if not src:
        return None
    dst = os.path.join(os.path.dirname(src), mtag + ".tfm")
    if not os.path.exists(dst):                      # beside the built face, which pages share: written whole, renamed
        pl = tool.run(["tftopl", src], capture_output=True, text=True, timeout=ownfont.FONTFORGE_TIMEOUT).stdout
        pl = re.sub(r"\(LIGTABLE\n(?:   .*\n)*   \)\n", "", pl)
        pl = re.sub(r"\(BOUNDARYCHAR [^)]*\)\n", "", pl)
        plf, part = "%s.p%d.pl" % (dst[:-4], os.getpid()), "%s.p%d.tfm" % (dst[:-4], os.getpid())
        with open(plf, "w") as fh:
            fh.write(pl)
        if tool.run(["pltotf", plf, part], capture_output=True, text=True, timeout=ownfont.FONTFORGE_TIMEOUT).returncode:
            return None
        os.replace(part, dst)
    ownfont.TFM[mtag] = dst
    return mtag


#: the symbol font that draws a formula's digits or parentheses in the page's own text face (`own_maths`)
OWN_OPS = "inkownops"
#: what `own_maths` may take from the page's own face: each kind is decided on its own, by the line's characters of it.
#: A punctuation mark is a kind of its own: fncom p3 prints a formula's commas in MinionPro and its dots in MathTime's
#: italic (\\ldots, which no \\mathcode reaches), and one kind for both took neither
OWN_KINDS = (("digits", "0123456789"), ("parens", "()"), ("brackets", "[]")) + tuple(
    (ownfont.OPERATORS[c], c) for c in ",.;:!?/") + (("greek", ownfont.GREEK_CHARS), ("letters", ownfont.LETTERS),
                                                     ("upright", ownfont.LETTERS))
#: the maths alphabet \mathrm takes on a line whose upright letters are the own face's (`own_maths`' "upright")
OWN_RM = "inkownrm"
#: the symbol font of the maths letters from the page's own italic (`own_maths`' "letters")
OWN_LETTERS = "inkownlet"
#: the maths class plain TeX gives each of them (\mathcode), kept so the spacing stays TeX's: opening, closing,
#: punctuation, relation, ordinary
OWN_CLASS = {**{c: 7 for c in "0123456789"}, "(": 4, ")": 5, "[": 4, "]": 5, ",": 6, ";": 6, ":": 3, "!": 5, "?": 5,
             ".": 0, "/": 0}


def own_maths(cs: list, own_fams: dict) -> tuple:
    """(family, characters): the own NFSS family (ownfont.preamble's) whose upright regular face draws the digits on this
    line of the page, and which of OWN_KINDS ("digits", "parens", "brackets", "comma", ...) it draws, else (None, ()). Asked of the page's line alone
    (cs, its glyphs), so every reading gets the same: never of one paired character, whose wrong partner would choose its
    own face, nor of the page, which may print some formulas with Computer Modern's digits. The face that has more than
    half of the line's digits (or parentheses) decides, its regular and bold faces together (the reading's markup
    chooses the weight); an italic one changes nothing, and neither does a tie. One
    digit in a font that is none of the page's own faces (CMR7 in "In 1998, x_1") and the line keeps its maths fonts:
    the text's digits are more, and not the formula's. An extension font's large parentheses say nothing.
    (Held-out fncom-16-1078150 p3: digits of formulas in MinionPro, drawn in newtxmath's: 70 findings of ours and of
    MathPix; lib:a5bfafbb1e44 p8 in Charis. Brackets and punctuation alike, 2026-12-15: there [ ] were 20 glyph findings
    and maths commas, cmmi's, 34 style findings in each column). The maths letters from the own face's italic where
    more than half of the line's italic letters are in it, and none of the line's letters is in a font not the page's
    own (2026-12-15: fncom p3's MinionPro-It against CMMI, 114 style findings in ours; lib:a5bfafbb1e44 p8 CharisSIL)"""
    got = {}
    for what, chars in OWN_KINDS:
        faces = collections.Counter(c[7].split("+")[-1] for c in cs if c[0] and html.unescape(c[0]) in chars)   # Greek
        # comes as a character reference (&#x393;)
        faces = {f: n for f, n in faces.items() if not re.search(r"EX\d*(?:$|-)|^TeX_CM_Maths_Extension", f)}
        if what in ("parens", "brackets") and any(own_fams.get(f) is not None for f in faces):
            # a MathTime maths italic's pair beside the own face's is a \left( ... \right): its delimiter code, which
            # a \mathcode leaves alone, where a plain ( is never the maths italic's (outside fncom-16-1078150 p4: f(x) in
            # MinionPro, \left([x]_I\right) in RMTMI, and both pairs stayed CMR's). Not CM's or another maths font's:
            # those are plain pairs too (held-out lib:a5bfafbb1e44 p8, lib:265db6b0a169 p110: 13 more glyph findings)
            faces = {f: n for f, n in faces.items() if not re.search(r"MTMI", f) or own_fams.get(f) is not None}
        if not faces or any(own_fams.get(f) is None for f in faces):
            continue
        shape = "i" if what == "letters" else ""            # maths letters are italic: among the italic ones
        if shape or what == "upright":                      # \mathrm's among the upright ones
            faces = {f: n for f, n in faces.items() if ("i" in style(f)) == bool(shape)}
            if not faces:
                continue
        # a face counts for its family whatever its weight: the reading's \boldsymbol, \mathbf or \boldmath takes
        # the family's bold (fncom p3 \boldsymbol{F} in MinionPro-BoldIt beside x in MinionPro-It, a tie that kept
        # CMMI; lib:265db6b0a169 p110, displays set in SourceSansPro-Semibold and -SemiboldIt)
        fams = collections.Counter()
        for f, n in faces.items():
            if style(f).replace("b", "") == shape:
                fams[own_fams[f]] += n
        fam = max(sorted(fams), key=fams.get) if fams else None
        if fam is not None and 2 * fams[fam] > sum(faces.values()) and fam != ownfont.MONO:
            got[what] = fam
    fam = next((got[w] for w, _ in OWN_KINDS if w in got), None)
    return (fam, tuple(w for w, _ in OWN_KINDS if got.get(w) == fam)) if fam else (None, ())


def own_maths_tex(fam: str, what: tuple) -> str:
    """the macros of `own_maths_pre` that set a group's maths digits and plain ( and ) from `fam`"""
    k = "abcdefgh"[int(re.sub(r"\D", "", fam) or 1) - 1]
    return "".join("\\ink%s%s " % (w, k) for w in what)


def own_maths_pre(fams, pre: str) -> str:
    """per own family in use its symbol font and one macro per kind of OWN_KINDS: digits of class 7, so \\mathbf and
    \\mathit still reach them, the others of plain TeX's class (OWN_CLASS); a \\left( or \\left[ takes its size from the
    maths extension font, as before. A character the page's program lacks stays the maths font's (`ownfont.drawn`; pre:
    the preamble that declares the families), and a pair only both or neither"""
    out = []
    for fam in sorted(fams):
        k, have = "abcdefgh"[int(re.sub(r"\D", "", fam) or 1) - 1], ownfont.drawn(pre, fam)
        lets = ownfont.drawn(pre, fam, "it")
        code = lambda c, kind, sym=OWN_OPS: "\\mathcode`%s=\\numexpr\"%d000+\\sym%s%s*256+%d\\relax" % (c, kind, sym, k, ord(c))
        # the bold maths version (\\boldsymbol, \\bm, \\boldmath) takes the family's bold: a symbol font declared once
        # is one face in every version (fncom p3: MinionPro-BoldIt e, F, R lost their bold, 13 glyph findings in ours)
        out.append("\\DeclareSymbolFont{%s%s}{T1}{%s}{m}{n}" % (OWN_OPS, k, fam))
        out.append("\\SetSymbolFont{%s%s}{bold}{T1}{%s}{b}{n}" % (OWN_OPS, k, fam))
        if lets:
            out.append("\\DeclareSymbolFont{%s%s}{T1}{%s}{m}{it}" % (OWN_LETTERS, k, fam))
            out.append("\\SetSymbolFont{%s%s}{bold}{T1}{%s}{b}{it}" % (OWN_LETTERS, k, fam))
            out.append("\\newcommand\\inkletters%s{%s}" % (k, "".join(code(c, 7, OWN_LETTERS) for c in lets
                                                                       if c in ownfont.LETTERS)))
        else:
            out.append("\\newcommand\\inkletters%s{}" % k)
        # the Greek from the regular face's own program (`ownfont.greek_face`; held-out lib:265db6b0a169 p110: its
        # formulas' α and Γ in SourceSansPro-Regular, drawn in CMMI and CMR, 15 glyph findings in each column)
        gk = ownfont.greek_face(pre, fam)
        if gk:
            out.append(gk[1])
            out.append("\\DeclareFontFamily{U}{%sgk}{}\\DeclareFontShape{U}{%sgk}{m}{n}{<-> %s}{}" % (fam, fam, gk[0]))
            out.append("\\DeclareSymbolFont{inkowngk%s}{U}{%sgk}{m}{n}" % (k, fam))
            out += ["\\DeclareMathSymbol{\\inkowngk%s%s}{%s}{inkowngk%s}{%d}"
                    % (n, k, "\\mathalpha" if n[0].isupper() else "\\mathord", k, slot) for n, slot in gk[2].items()]
        out.append("\\newcommand\\inkgreek%s{%s}" % (k, "".join("\\let\\%s\\inkowngk%s%s" % (n, n, k)
                                                                 for n in (gk[2] if gk else ()))))
        # \mathrm from the regular face (outside lib:a5bfafbb1e44 p7: 370 \mathrm{~W} / \mathrm{m}^{2} in CharisSIL,
        # drawn in CMR beside the own digits and slash)
        out.append("\\DeclareMathAlphabet{\\%s%s}{T1}{%s}{m}{n}" % (OWN_RM, k, fam))
        out.append("\\SetMathAlphabet{\\%s%s}{bold}{T1}{%s}{b}{n}" % (OWN_RM, k, fam))
        out.append("\\newcommand\\inkupright%s{\\let\\mathrm\\%s%s}" % (k, OWN_RM, k))
        for what, chars in (k for k in OWN_KINDS if k[0] not in ("letters", "greek", "upright")):
            got = [c for c in chars if c in have]
            got = got if what not in ("parens", "brackets") or len(got) == 2 else []
            out.append("\\newcommand\\ink%s%s{%s}" % (what, k, "".join(code(c, OWN_CLASS[c]) for c in got)))
    return "\n".join(out)


def mathtime_italic(ac: list, program, cache: str) -> str:
    """on a MathTime page, the maths letters a-z A-Z from the page's own Times-Italic program (the own-font route's
    make), declared as \\mathalpha symbols. MathTime sets its Latin letters in Times-Italic, and mathptmx, standing
    in, takes URW's italic, which is not the close clone its roman is (C at x 66-689 against Adobe's 32-653): held-out
    lib:d01eda628d3e p110, 37 italic letter findings in each column, MathPix .0256 -> .0087, ours .0240 -> .0158.
    Not on a page with no MathTime: its Times-Italic letters beside Symbol (lib:4333fb33b38b p51, lib:2ffb2566c9f4 p78)
    gained 3 to 8 findings of 40 (out/mathown, coordinator's kill line). Text and \\mathrm stay as they are"""
    names = collections.Counter(c[7] for c in ac)
    if not any(re.search(MATHTIME, n.split("+")[-1]) for n in names) or not ownfont.available():
        return ""
    itn = next((n for n, _ in names.most_common() if re.search(TIMES_ITALIC, n.split("+")[-1])
                or re.search(r"Times\w*-Italic\d*$", n.split("+")[-1])), None)
    src = program(itn) if itn else None
    if not src or urw_italic(src):
        return ""                                    # URW's own italic: mathptmx sets these very outlines
    tag = ownfont.make(src, "i", False, cache, ownfont.tex_afm(itn))
    if not tag:
        return ""
    mtag = maths_copy(tag)
    if not mtag:
        return ""
    path, ename = ownfont.enc()
    pfb = os.path.join(os.path.dirname(ownfont.TFM[tag]), tag + ".pfb")
    return "\n".join(["\\pdfmapline{+%s %s \" %s ReEncodeFont \" <%s <%s}" % (mtag, tag, ename, path, pfb),
                      "\\DeclareFontFamily{T1}{ownmit}{}", "\\DeclareFontShape{T1}{ownmit}{m}{it}{<-> %s}{}" % mtag,
                      "\\DeclareSymbolFont{ownletters}{T1}{ownmit}{m}{it}"]
                     + ["\\DeclareMathSymbol{%s}{\\mathalpha}{ownletters}{`%s}" % (ch, ch)
                        for ch in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"])


#: a script face by its name: a page's \\mathscr (or \\mathcal) letters in a face TeX has no program of
SCRIPT_FACE = r"(?i)script|callig"


def own_script(ac: list, program, cache: str) -> str:
    """\\mathscr from the page's own program where the page draws its script capitals in a face TeX has no copy of:
    held-out lib:45f88c7592a6 p159's Harman-Script D and O,
    a glyph finding against RSFS in every column, MathPix's right \\mathscr{D} as much as ours' wrong plain D. The
    face that draws most of the page's capitals among the script faces; "" where it is TeX's or cannot be made.
    \\mathcal is set in it too where the page draws no capital in CMSY: one script alphabet on the page, and a reader
    cannot know which command the author named (coordinator 2026-12-16, `script_preamble`)"""
    caps = collections.Counter(c[7] for c in ac if c[0] and c[0] in string.ascii_uppercase and c[7]
                               and re.search(SCRIPT_FACE, PREFIX.sub("", c[7].split("+")[-1])))
    if not caps or not ownfont.available():
        return ""
    name = caps.most_common(1)[0][0]
    bare = ownfont.OBFUSCATION.sub("", name.split("+")[-1])
    if ownfont.TEX_LOADED.match(bare) or ownfont.same_tex_font(name):
        return ""
    src = program(name)
    tag = ownfont.make(src, "", False, cache, ownfont.tex_afm(name)) if src else None
    mtag = maths_copy(tag) if tag else None
    if not mtag:
        return ""
    # its scale as the document loads it: the face's commonest size over the body size (lib:45f88c7592a6 p159:
    # Harman-Script at 7.97 pt in 9.96 pt text, 5.58 in scripts, 0.8 of each)
    body = collections.Counter(round(c[8], 2) for c in ac if c[8] > 0).most_common(1)[0][0]
    z = collections.Counter(round(c[8], 2) for c in ac if c[7] == name and c[8] > 0).most_common(1)
    r = z[0][0] / body if z and body else 1.0
    scale = "s*[%.4f] " % r if abs(r - 1) > SIZE_MIN else ""
    path, ename = ownfont.enc()
    pfb = os.path.join(os.path.dirname(ownfont.TFM[tag]), tag + ".pfb")
    out = ["\\pdfmapline{+%s %s \" %s ReEncodeFont \" <%s <%s}" % (mtag, tag, ename, path, pfb),
           "\\DeclareFontFamily{T1}{ownscr}{}", "\\DeclareFontShape{T1}{ownscr}{m}{n}{<-> %s%s}{}" % (scale, mtag),
           "\\DeclareMathAlphabet{\\mathscr}{T1}{ownscr}{m}{n}"]
    if not any(c[0] in string.ascii_uppercase and re.search(r"CMSY\d", c[7] or "") for c in ac):
        out.append("\\DeclareMathAlphabet{\\mathcal}{T1}{ownscr}{m}{n}")   # its one script alphabet (`script_preamble`)
    return "\n".join(out)


def times_parens(pdf: str, page: int) -> set:
    """which of "(" and "[" a mathptmx-set page prints in Times (MT_PARENS, T_BRACKETS): a MathTime page its ( where
    no MathTime font prints one; any other page each of the two it prints in a Times face (TIMES_UPRIGHT) and never in
    a TeX font (CM, AMS, LM), which a page set with mathptmx itself does (lib:58b03e9a7cdb p263: its maths ( ) CMR's)"""
    st = stext(pdf, str(page))
    mtp = any(re.search(MATHTIME, n.split("+")[-1]) for n in re.findall(r'<font name="([^"]*)"', st))
    font, seen = None, collections.Counter()
    for m in re.finditer(r'<font name="([^"]*)"|<char c="([(\[])"', st):
        if m[1] is not None:
            font = m[1].split("+")[-1]
        elif font:
            seen[m[2], "mt" if re.search(MATHTIME, font) else "times" if re.fullmatch(TIMES_UPRIGHT, font)
                 else "tex" if re.match(r"CM|MSAM|MSBM|LM|EU|EC[A-Z]{2}\d", font) else "other"] += 1
    if mtp:
        return {"("} if sum(v for k, v in seen.items() if k[0] == "(") and not seen["(", "mt"] else set()
    return {c for c in "([" if seen[c, "times"] and not seen[c, "tex"]}


def scaled_cmex(pdf: str, page: int) -> bool:
    """the page prints CMEX10 at a size other than 10 pt (stext's sizes are bp)"""
    return any(n.split("+")[-1] == "CMEX10" and abs(float(z) * 72.27 / 72 - 10) > .3
               for n, z in re.findall(r'<font name="([^"]*)" size="([^"]*)"', stext(pdf, str(page))))


#: CM's text sizes (cmr5 ... cmr17): a CMR name's design size, read from the front of its digits where a producer
#: appended more (CMR10323)
CM_DESIGN_SIZES = (5, 6, 7, 8, 9, 10, 12, 17)
#: a CM font drawn within these factors of its design size was set at that size; one drawn far from it was scaled
#: with a picture (outside lib:aba2be33c0a6 p14: CMR17 digits at 4.4 pt in a figure, ratio 0.26)
TYPESET_RATIO = (0.6, 1.6)


def cm_digits_typeset(pdf: str, page: int) -> int:
    """the page's digits in a CMR font drawn within TYPESET_RATIO of its design size: the evidence for CM_OPERATORS.
    A figure's CMR digits, scaled with the picture, are not the page's maths digits (outside lib:aba2be33c0a6 p14: 23
    CMR17 digits at 4.4 pt in a figure made every maths digit of a Libertine page CMR's, 17 glyph findings; eqlists
    2107.03771's CMR9/7/5 scripts are drawn at 9/7.3/5.5 pt and still count)"""
    n, font, ok = 0, "", False
    for fn, z, c in re.findall(r'<font name="([^"]*)" size="([^"]*)"|<char c="(.*?)"', stext(pdf, str(page))):
        if fn:
            m = re.fullmatch(r"CMR(\d+)", fn.split("+")[-1])
            ok = False
            if m:
                d = next((int(m[1][:k]) for k in (len(m[1]), 2, 1) if int(m[1][:k]) in CM_DESIGN_SIZES), None)
                ok = d is None or TYPESET_RATIO[0] <= float(z) * 72.27 / 72 / d <= TYPESET_RATIO[1]
        elif ok and html.unescape(c).isdigit():
            n += 1
    return n


def cmsy_at_design(pdf: str, page: int) -> bool:
    """whether the page prints CMSY, and each of its designs at its design size only (within 0.02 bp): the fd's listed
    sizes, not cmsy scaled to the page's maths sizes"""
    at = [(int(m[1]), float(m[2])) for m in re.finditer(r'<font name="(?:[A-Z]{6}\+)?CMSY(\d+)" size="([^"]*)"',
                                                        stext(pdf, str(page)))]
    return bool(at) and all(abs(z - n * 72 / 72.27) < 0.02 for n, z in at)


def cmex_sizes(pdf: str, page: int) -> list:
    """the sizes, in pt to the thousandth, at which the page prints CMEX, any design: a page that also prints CMEX9 in
    its 9 pt lines scales its CMEX with them (held-out sigma26-090 p28: its footnote's \\big( in CMEX9, set in CMEX10
    fixed at the body's size, flagged)"""
    return sorted({"%.3f" % (float(z) * 72.27 / 72)
                   for n, z in re.findall(r'<font name="([^"]*)" size="([^"]*)"', stext(pdf, str(page)))
                   if re.fullmatch(r"CMEX\d+", n.split("+")[-1])}, key=float)


def euler_sizes(pdf: str, page: int) -> str:
    """eulervm's zeur redeclared with the page's own size boundaries, where the page prints EURM10 below eulervm's
    9 pt (amsfonts' ueur.fd takes eurm10 from 8 pt, eurm7 from 6: arxiv.1407.4737 p12, an 11 pt page, its scripts in
    EURM10 at 7.97 bp, its second scripts in EURM7 at 5.98 bp; eulervm set those scripts in EURM7 and its k, n flagged
    at solid 116 to 142); "" where eulervm's map is the page's. A boundary is the smallest size, in pt to the half
    point, at which the page prints that design"""
    least = {}
    for n, z in re.findall(r'<font name="([^"]*)" size="([^"]*)"', stext(pdf, str(page))):
        m = re.fullmatch(r"EUR([MB])(5|7|10)", n.split("+")[-1])
        if m:
            pt = round(float(z) * 72.27 / 72 * 2) / 2
            least[m[2]] = min(least.get(m[2], pt), pt)
    if "10" not in least or least["10"] >= 9:
        return ""
    b10 = least["10"]
    b7 = min(least.get("7", 6.0), b10)

    def shape(w: str) -> str:
        middle = "<%g-%g> zeur%s7 " % (b7, b10, w) if b7 < b10 else ""
        return "\\DeclareFontShape{U}{zeur}{%s}{n}{<-%g> zeur%s5 %s<%g-> zeur%s10}{}" % (
            {"m": "m", "b": "b"}[w], b7, w, middle, b10, w)
    return ("\\DeclareFontFamily{U}{zeur}{\\skewchar\\font=127 }" + shape("m") + shape("b")
            + "\\DeclareFontShape{U}{zeur}{bx}{n}{<->ssub * zeur/b/n}{}")


def trace_text(pdf: str, first: int, last) -> str:
    return uncut(tool.cached(["mutool", "trace", pdf, f"{first}-{'N' if last is None else last}"], (pdf,),
                                capture_output=True, text=True, check=True).stdout, pdf, first, last)


#: mutool keeps a font's name in 32 bytes: a longer one comes out cut to 31 characters, subset tag included
MUTOOL_NAME = 31
_FULL = {}


def full_names(pdf: str, first: int, last) -> dict:
    """the pages' cut font names -> their full BaseFonts: a name of MUTOOL_NAME characters that begins exactly one
    longer BaseFont of those pages (pdffonts), as trace writes it (subset tag kept), and the same cut without its tag,
    as stext writes it, where that too names one font only. Two such fonts leave the name as it is. Board lib:a38c1f512260 p149:
    an obfuscation prefix of 24 letters after the subset tag left no family (…Times-Roman) and no maths font (…MTMI)
    to read, and the page was FONT_UNMAPPED"""
    key = (os.path.abspath(pdf), first, last)
    if key not in _FULL:
        args = ["pdffonts", "-f", str(first)] + (["-l", str(last)] if last is not None else [])
        lines = tool.cached(args + [pdf], (pdf,), capture_output=True, text=True).stdout.splitlines()[2:]
        # a Type 0 font's BaseFont ends in its CMap, which no glyph's face is read from: SourceSansPro-SemiboldIt-
        # Identity-H, read in full, lost its italic (held-out lib:265db6b0a169 p110: three style findings became
        # glyph findings)
        names = {re.sub(r"-Identity-[HV]$", "", ln.split()[0]) for ln in lines if ln.split()}
        bases = {n.split("+")[-1] for n in names}
        out, untagged = {}, collections.defaultdict(set)
        for n in names:
            if len(n) > MUTOOL_NAME:
                cut = n[:MUTOOL_NAME]
                full = {m for m in names if m.startswith(cut) and m != cut}
                if len(full) == 1 and cut not in names:
                    out[cut] = n                              # trace: the tag kept, the name cut after it
                untagged[cut.split("+")[-1]].add(n.split("+")[-1])
        for cut, full in untagged.items():                    # stext: the tag dropped after the cut
            if len(full) == 1 and cut not in bases:
                out[cut] = next(iter(full))
        _FULL[key] = out
    return _FULL[key]


def uncut(text: str, pdf: str, first: int, last) -> str:
    """mutool's XML (stext, trace) with each cut font name given in full (full_names)"""
    full = full_names(pdf, first, last)
    if not full:
        return text
    return re.sub(r'((?:name|font)=")([^"]+)(")', lambda m: m[1] + full.get(m[2], m[2]) + m[3], text)


def trace(pdf: str, first: int, last, text: str | None = None) -> dict:
    """page -> [(char, glyph name, origin x pt, origin y pt, font, (a, b, c, d) pt per em)] of the filled text,
    from `mutool trace` (or its output, `text`): the glyph names and matrices stext does not give"""
    x = text if text is not None else trace_text(pdf, first, last)
    out, cur, M, T, font, live = {}, None, None, None, None, False
    for m in TR.finditer(x):
        if m[1]:
            cur = out.setdefault(int(m[1]), [])
        elif m[2]:
            M, live = [float(v) for v in m[2].split()], True
        elif m[3]:
            font, T = m[3], [float(v) for v in m[4].split()]
        elif m[6] is not None and m[7] and live and cur is not None:
            gx, gy = float(m[7]), float(m[8])
            A = (T[0] * M[0] + T[1] * M[2], T[0] * M[1] + T[1] * M[3], T[2] * M[0] + T[3] * M[2], T[2] * M[1] + T[3] * M[3])
            cur.append((html.unescape(m[5]), m[6], gx * M[0] + gy * M[2] + M[4], gx * M[1] + gy * M[3] + M[5], font, A))
        else:
            live = False
    return out


#: a combining mark's text (U+0300-036F, U+20D0-20FF: TeX's \\vec is U+20D7)
MARK = re.compile("[\u0300-\u036f\u20d0-\u20ff]")


def marks_home(cs: list, traced: list, adv: dict) -> list:
    """a page's characters with each combining mark at the origin the page draws it at. mutool's stext puts a mark, with
    no width, at the end of the glyph drawn before it: at a line's start that is the end of the line before, so a
    \\vec opening a display stood in another line on one side and was unpaired on both (held-out 1411.5002 p52: 7 of 42
    arrows a side). stext and trace give a page's glyphs in one order, so the k-th mark of a character and font is the
    k-th traced one; where the two do not count the same, those marks stay. So does a mark with no advance, whose ink
    stands left of its origin (STIX Two's U+0303), but for TeX's \\not (U+0338), which draws to the right. `adv`: (font, glyph) -> advance in em"""
    at, want = collections.defaultdict(list), collections.defaultdict(list)
    for i, c in enumerate(cs):
        u = html.unescape(c[0])
        if MARK.fullmatch(u):                         # with its width or none: a page's first glyph keeps it
            at[(u, c[7].split("+")[-1])].append(i)
    if not at:
        return cs
    for g in traced:
        if MARK.fullmatch(g[0]):
            want[(g[0], g[4].split("+")[-1])].append(g)
    out = list(cs)
    for key, ids in at.items():
        if len(want[key]) != len(ids):
            continue
        for i, g in zip(ids, want[key]):
            c, w = cs[i], adv.get((g[4], g[1]), 0.0)
            if not w and key[0] != "\u0338":          # an OpenType mark: its ink stands left of its origin
                continue
            dy = g[3] - c[2]
            xs = (g[2], g[2] + w * g[5][0])
            out[i] = (c[0], g[2], g[3], min(xs), c[4] + dy, max(xs), c[6] + dy) + tuple(c[7:])
    return out


class Origins:
    """the traced glyph at a stext origin: nearest within 0.02 pt, the same character first"""
    def __init__(self, glyphs):
        self.ligatures = {}                           # (font, glyph id) -> the ligature that number draws
        self.memo = {}                                # (x, y, char) -> glyph: 3.5 million asks on heldout150
        self.b = collections.defaultdict(list)
        for g in glyphs:
            self.b[(int(g[2] // 1), int(g[3] // 1))].append(g)

    def get(self, x, y, ch):
        key = (x, y, ch)
        if key in self.memo:
            return self.memo[key]
        best = None
        cx, cy = int(x // 1), int(y // 1)
        for i in (-1, 0, 1):
            if not (x - 0.02 < cx + i + 1 and x + 0.02 >= cx + i):   # no point within 0.02 in that column
                continue
            for j in (-1, 0, 1):
                if not (y - 0.02 < cy + j + 1 and y + 0.02 >= cy + j):
                    continue
                for g in self.b.get((cx + i, cy + j), ()):
                    d = abs(g[2] - x) + abs(g[3] - y)
                    if d <= 0.02 and (best is None or (g[0] != ch, d) < best[0]):
                        best = ((g[0] != ch, d), g)
        self.memo[key] = best[1] if best else None
        return self.memo[key]


def font_name(path: str) -> str:
    """the name a font program gives itself: a CFF's first Name INDEX entry, a Type 1 program's /FontName"""
    with open(path, "rb") as fh:
        raw = fh.read(65536)
    if path.endswith(".cff") and len(raw) > 4:
        hs = raw[2]
        n, osz = int.from_bytes(raw[hs:hs + 2], "big"), raw[hs + 2] if len(raw) > hs + 2 else 0
        if n and 1 <= osz <= 4:
            o = [int.from_bytes(raw[hs + 3 + k * osz:hs + 3 + (k + 1) * osz], "big") for k in range(2)]
            base = hs + 3 + (n + 1) * osz - 1
            return raw[base + o[0]:base + o[1]].decode("latin-1")
        return ""
    m = re.search(rb"/FontName\s*/([^\s/{}\[\]()<>]+)", raw)
    return m[1].decode("latin-1") if m else ""


def pgm_write(path: str, w: int, h: int, data: bytes) -> None:
    with open(path, "wb") as fh:
        fh.write(b"P5\n%d %d\n255\n" % (w, h) + data)


def pgms(pdf: str, pages: list, dpi: int, wd: str, tag: str = "b") -> dict:
    """page -> (w, h, grey, file) for several pages, one poppler call over their range. `tag` prefixes the files:
    two calls that run at once in one `wd` need two tags, or one lists and reads the other's half-written page
    (glyph_scores' snippet renders in a thread beside its reading pages: JudgeNamelessType3 failed 2 of 3 runs
    under load, a None header match)"""
    out, pages = {}, sorted(set(pages))
    for lo, hi in [(pages[0], pages[-1])] if pages else []:   # one call over the range: poppler's start-up costs
        want = set(pages)                                     # more than the small snippet pages between
        pre = os.path.join(wd, f"{tag}{lo}")
        tool.run(["pdftoppm", "-cropbox", "-r", str(dpi), "-gray", "-aa", "no", "-aaVector", "no",
                        "-hide-annotations", "-f", str(lo), "-l", str(hi), pdf, pre], capture_output=True, check=True)
        for f in os.listdir(wd):
            m = re.fullmatch(rf"{tag}{lo}-0*(\d+)\.pgm", f)
            if m and int(m[1]) in want:
                with open(os.path.join(wd, f), "rb") as fh:
                    raw = fh.read()
                h = re.match(rb"P5\s+(\d+)\s+(\d+)\s+255\s", raw)
                out[int(m[1])] = (int(h[1]), int(h[2]), raw[h.end():], os.path.join(wd, f))
    return out


class PageInk:
    """the original's 400-dpi render, made once and only when something reads it (a formula line's rules, an A
    side with no outline, an accent the page drew as a rule): 0.15-0.27 CPU s, and some pages need none"""
    def __init__(self, a_pdf: str, pno: int, wd: str):
        self.a_pdf, self.pno, self.wd, self.v = a_pdf, pno, wd, None

    def get(self) -> tuple:
        if self.v is None:
            aw, ah, ab = pgm(self.a_pdf, self.pno, DPI)
            a400 = os.path.join(self.wd, "a400.pgm")
            pgm_write(a400, aw, ah, ab)
            self.v = (aw, ah, ab, a400)
        return self.v


def glyph_side_a(a_pdf: str, pno: int, wd: str, spec: "Spec", render: bool) -> tuple:
    """what the glyph route needs of the original alone (it runs while pdflatex sets the reading): its font programs,
    its traced glyphs (at the specification's origins), and -- when a formula line will read it -- its 400-dpi
    render"""
    FA = Fonts(a_pdf, spec.fontdir, 0, extract=False, truetype=True)
    TA = Origins(spec.traced(pno, trace(a_pdf, pno, pno, spec.trace_text).get(pno, [])))
    TA.ligatures = setter_mod.id_ligatures(spec.trace_text)
    ink = PageInk(a_pdf, pno, wd)
    if render:
        ink.get()
    return FA, TA, ink


def turn(m) -> tuple | None:
    """a glyph matrix's direction of writing as a unit vector (x right, y down), or None when it writes left to right
    upright: a rotated label (a plot's tick, rotatebox; board 0864 p4: dir="0 -1") is compared with the reading's
    glyph turned the same way, and its line paired along that direction"""
    a, b = m[0], m[1]
    n = math.hypot(a, b)
    if n == 0 or (b == 0 and a > 0):
        return None
    return a / n, b / n


def turned(v, u) -> tuple:
    """the vector (x, y) (x right, y down) turned from left-to-right writing into the direction u"""
    return v[0] * u[0] - v[1] * u[1], v[0] * u[1] + v[1] * u[0]


def along(cs, TA) -> tuple | None:
    """a line's direction of writing: the one most of its glyphs' matrices write in (`turn`), None for left to right"""
    us = collections.Counter()
    for c in cs:
        g = TA.get(c[1], c[2], html.unescape(c[0]))
        if g is not None:
            u = turn(g[5])
            us[None if u is None else (round(u[0], 3), round(u[1], 3))] += 1
    return us.most_common(1)[0][0] if us else None


def type3_names(pdf: str, page: int | None) -> set:
    """the page's Type 3 fonts by name without the subset prefix (a name some other font of the page also carries
    is left out): poppler draws their glyphs from its glyph cache at the floor of the device origin. page None: the
    whole document's"""
    rng = [] if page is None else ["-f", str(page), "-l", str(page)]
    out = tool.cached(["pdffonts"] + rng + [pdf], (pdf,), capture_output=True, text=True).stdout
    kinds = collections.defaultdict(set)
    for ln in out.splitlines()[2:]:
        m = re.match(r"(\S+)\s+(Type 3|Type 1C|Type 1|TrueType|CID \S+(?: \S+)?)\s", ln)
        if m:
            kinds[m[1].split("+")[-1]].add(m[2])
    return {n for n, k in kinds.items() if k == {"Type 3"}}


def snap(side, adds, X: float, Y: float):
    """B (and its neighbours) moved to where poppler draws a glyph with no outline the judge reads (a Type 3's, a
    non-embedded font's substitute) whose origin is (X, Y): the cached glyph
    at floor of the device origin, X - OX (board 2312.11532 p7, matplotlib's rotated DejaVuSerif labels: B 0.4-1.25
    px off the page's ink, by the origin's fraction, upright and rotated alike)"""
    dx, dy = math.floor(X - OX) + OX - X, math.floor(Y - OY) + OY - Y
    side = side if side == "none" else side[:3] + (side[3] + dx, side[4] + dy)
    return side, [a if a[0] != "B" else a[:4] + (a[4] + dx, a[5] + dy) for a in adds]


#: OWN_INK (2026-12-10): a pair whose glyphs are both drawn from outlines is scored on its own ink. Its neighbours sat in
#: its window at their own places, so a neighbour set 1-2 px off (far under PLACE and HPLACE) or in another design
#: flagged the glyph beside it: eqlists' near misses arxiv.2004.05631v1, Palladio v against a bar 1-2 px nearer in
#: the reading (TeX's program is the page's, outlines equal), and lib:091ad0a64004 p129's digits flagged for the
#: en dash beside them. On 367 eqlists glyph near misses 5 -> 56 exact; the 157 sets: 95 of 290 page-columns
#: moved, 80 down and 1 up. Where the page side is ink (a font with no outline the judge reads, a Type 3), the
#: window holds the page's neighbours, and the reading's are drawn there too
OWN_INK = True
#: OWN_WINDOW (2026-12-11): such a pair's window holds the reading glyph's quad as well as the page glyph's. The window
#: was the page glyph's quad alone, so a wider reading glyph was scored on the part over the page's: a reading m at the
#: page's n laid two arches on the n and its third outside, xor 44 solid 1, residual 0 (eqlists fp-letter,
#: arxiv.2309.13736 p15: \mathcal{M}_{m\times r} where the page prints n). With no neighbours in it (`OWN_INK`) the
#: wider window holds the two glyphs' ink only. Two CHARACTERS only: for one character the reading's quad can hold a
#: ligature it drew for the letter, whose second letter is the page's next glyph, not drawn here (held-out
#: lib:1ad7028d4990 p312: MinionPro-Cn f_h for f, xor 11 -> 296 at b063d9f; tests/test_judge_corpus.py)
OWN_WINDOW = True
OWN_WINDOW_ONE = False                  # widen for one character too, as b063d9f did (tests only)


#: the largest horizontal font expansion (microtype, pdfTeX's \\pdfadjustspacing) a page glyph's matrix may carry
EXPANSION = 0.03


def expanded(ma, mb):
    """the rendered glyph's matrix mb with the page glyph's horizontal expansion: where ma is upright and its x scale
    differs from its y scale by at most EXPANSION, mb's x components take the same ratio. Only the ratio, never the
    size: a reading at the wrong size still differs. pdfTeX expands a justified line's glyphs by up to 2-3 % (board
    lib:c9daf79960c3 p68: LMRoman12 at x 11.716-12.194 against y 11.955; 11 of ours' 14 glyph findings were such
    a's, i and b at the right place, the judge setting them unexpanded)"""
    if not ma or not mb or abs(ma[3]) < 1e-9 or abs(ma[1]) > 1e-6 * abs(ma[0]) or abs(ma[2]) > 1e-6 * abs(ma[3]):
        return mb
    r = abs(ma[0]) / abs(ma[3])
    if not 1e-4 < abs(r - 1) <= EXPANSION:
        return mb
    return (mb[0] * r, mb[1], mb[2] * r, mb[3])


#: a text line's size step the reading has no way to state: a page glyph within this share of its line's size (and
#: beyond SIZE_MIN, past pdflatex's snap) is compared with its partner set at the page glyph's own size. A script or
#: a faked small capital (0.6-0.85 of the size) is outside it, and stays the reading's to state
SIZE_STEP = 0.10
SIZE_MIN = 0.02
#: and in a face TeX cannot set, whose stand-in's sizes are not the page's: the spread of the gate pages' text pairs
#: (43 pages, ours, 2026-12-15) has no glyph finding at 0.5-1 % and one at 1-2 % beside 3481 right pairs of its page
#: in a stand-in (lib:1d64dbbf9e45 p4, TimesNewRoman,Bold H at 9.86 pt set 9.96); in a face TeX has (CMR12 at 7.06
#: pt, lib:5eaca668d00e p12) a 1.3 % step is the reading's design size and stays
SIZE_MIN_STANDIN = 0.005
#: a whole word the page prints larger than its line may be this many times larger (`whole_words`): a table row's
#: numbers at 20.2 pt beside words at 15 (lib:a66626da9d06 p197)
SIZE_UP = 1.5


def whole_words(cs: list) -> set:
    """ids of the page glyphs `cs` whose word is of one size on one baseline. A word ends at a gap of 0.2 em of the
    smaller neighbour (the space may be of either size). Faked small capitals are none (a large T, small HE), nor is a
    word with its script"""
    out, word = set(), []

    def close():
        if word and max(c[8] for c in word) <= 1.005 * min(c[8] for c in word) \
                and max(c[2] for c in word) - min(c[2] for c in word) <= 0.02 * word[0][8]:
            out.update(id(c) for c in word)
        word.clear()
    for c in sorted((c for c in cs if c[8] > 0 and html.unescape(c[0]).strip()), key=lambda c: c[3]):
        if word and c[3] - max(q[5] for q in word) > 0.2 * min(c[8], word[-1][8]):
            close()
        word.append(c)
    close()
    return out


def resized(za: float, zb: float, body: float, word: bool = False, standin: bool = False) -> bool:
    """whether a pair on a TEXT line is compared at the page glyph's size `za`: the rendered glyph is at the size the
    judge set its line at (`body`, the commonest rendered size: the reading stated no other), and the page glyph a
    size step from it, as no reading line can say (lib:69bc5c71b881 p16 L90: the folio "16" at 8.5 pt in a footer at
    8 pt, its 6 a glyph finding at solid 119 in the page's own CircularStd-Bold). Never the size alone: a pair at a
    script's size still differs. `word`: the page glyph's whole word is of its size, on one baseline: then it may be
    up to SIZE_UP times larger, never smaller by more than a step (small capitals the reading lost). `standin`: the page
    glyph's face is one TeX cannot set, and a step from SIZE_MIN_STANDIN counts"""
    if not za or not zb or abs(zb / body - 1) > 0.005:
        return False
    lo = SIZE_MIN_STANDIN if standin else SIZE_MIN
    return lo < abs(za / zb - 1) <= SIZE_STEP or (word and 1 + lo < za / zb <= SIZE_UP)


def glyph_flag(solid: int, holes: tuple | None, t: str, tb: str, strict: bool = False, piece: int = 0) -> bool:
    """a pair is flagged at solid >= THRESHOLD, or when its two glyphs have another number of holes: then it is another
    glyph, however thin the stroke that makes the difference (e -> c: the crossbar, solid 4 at 10 pt). Holes tell two
    LETTERS apart only: two of one letter are told apart by their ink alone, since a stroke under a pixel wide can
    close an eye on one side and leave it open on the other (board 113 lib:3fe71b4ef018 p328 L20: the subscript e of
    alpha_e at 7 pt, xor 1 px on its own, its eye open on the page and closed in Nimbus)"""
    return (solid >= (TWIN_THRESHOLD if strict else THRESHOLD)
            or (holes is not None and holes[0] != holes[1] and t != tb)
            or (strict and frozenset((html.unescape(t), html.unescape(tb))) in THIN_TWINS and piece >= THIN_PIECE))


#: two characters told apart by one stroke about a pixel wide, where solid (2x2 blocks) reads 0: a comma's tail, a
#: semicolon's. Where the page's character is trusted (`strict`), a piece of the residual that long is the stroke
#: (arxiv.1808.09800v2 p2: a display's final comma read as a period, xor 15 in one piece, solid 0, both candidates
#: residual 0). Same-character punctuation pairs reach piece 19 at p99 on the 157 sets, which is why this holds only
#: for a pair of two characters the page's glyph name tells apart
#: \hbar's bar likewise (xor 17 to 20, piece 12, solid 0 against an h)
THIN_TWINS = {frozenset(",."), frozenset(";:"), frozenset("\u210fh"), frozenset("\u0127h")}
THIN_PIECE = 4


#: the solid count a pair of two DIFFERENT characters is flagged at, where the page's character is trusted
#: (`twin_strict`): the stroke that tells them apart may be thin. Planted errors (tools/plant_errors.py, dff4249):
#: a - read as + was missed 64 of 70 times at 7 pt (the + 's stem: xor 19, solid 4), e -> c 164 of 1906, l -> 1,
#: 0 -> O likewise; the THRESHOLD was set for two glyphs of ONE character
TWIN_THRESHOLD = 2
#: characters that are one character in two spellings: no stricter test between them
SPELLINGS = [set("-\u2010\u2011\u2012\u2013\u2014\u2212"), set("'\u2019\u2018`\u00b4\u2032"),
         set('"\u201c\u201d\u2033'), set("|\u2223"), set("~\u223c\u02dc"), set("*\u2217"),
         set("\u00b7\u22c5\u2219"), set("\u2225\u2016"),
             set("\u00b5\u03bc"), set("\u2126\u03a9"), set("\u0394\u2206")]
_NAME_CHAR = None


#: TeX's own fonts, whose glyph names are their characters (the page's ToUnicode can be wrong about them)
TEX_NAMED = re.compile(r"(?:CM[A-Z]{1,6}\d|LM[A-Z]|EU[FSRB]\w*\d|MSAM\d|MSBM\d|rsfs\d)")


def page_character(t: str, ga: str, fa: str) -> str:
    """the page glyph's character as a G line writes it: the ToUnicode's (`t`), or, in a TeX font whose glyph name
    gives another LETTER (Greek or Latin), the name's, where the ToUnicode says a letter or \\partial (lib:8fb4's
    "delta" read as U+2202). Other characters stay the ToUnicode's: a punctuation name is no evidence against a
    page's own spelling"""
    if not ga or not TEX_NAMED.match(PREFIX.sub("", fa.split("+")[-1])):
        return t
    c = name_char(ga)
    u = html.unescape(t)
    # one plain letter only: a ligature's name ("ff", "fi", "fl") gives U+FB00-FB04, alphabetic too, and the judge
    # splits the ligature into its letters, so the page's f became ﬀ against the reading's f (board 159: 12 MathPix
    # columns up, lib:a1fc36f4ab01 p19, lib:8fb4c29480b2 p4; 8ee1b3a went out without a gate)
    if c and len(c) == 1 and c.isalpha() and unicodedata.normalize("NFKC", c) == c and len(u) == 1 \
            and (u.isalpha() or u == "\u2202") and c != u:
        return "&#x%x;" % ord(c)
    return t


def name_char(name: str) -> str | None:
    """a glyph name's character: Adobe's glyph list, uniXXXX/uXXXX[XX], a one-letter name; else None"""
    global _NAME_CHAR
    if _NAME_CHAR is None:
        _NAME_CHAR = setter_mod.agl_names()
    n = (name or "").split(".")[0]
    m = re.fullmatch(r"uni([0-9A-F]{4})|u([0-9A-F]{4,6})", n)
    if m:
        return chr(int(m[1] or m[2], 16))
    if len(n) == 1:
        return n
    return _NAME_CHAR.get(n)


#: (a TeX maths font's glyph name, the page's character) -> the letter. Adobe's list lacks these names or means another
#: letter by them (phi1: its PHI SYMBOL, TeX's \varphi), so each counts only with a page character that agrees;
#: U+01EB is what many producers' maps write for CMMI's epsilon1
TEX_LETTERS = {("lscript", "\u2113"): "\u2113", ("epsilon1", "\u03f5"): "\u03f5", ("epsilon1", "\u01eb"): "\u03f5",
               ("phi1", "\u03c6"): "\u03c6", ("rho1", "\u03f1"): "\u03f1", ("pi1", "\u03d6"): "\u03d6",
               ("kappa1", "\u03f0"): "\u03f0", ("planckover2pi1", "\u210f"): "\u210f",
               ("planckover2pi", "\u210f"): "\u210f", ("Rfractur", "\u211c"): "\u211c",
               ("Ifractur", "\u2111"): "\u2111"}


def named_character(t: str, ga: str) -> tuple:
    """(the page's character, the one its glyph's name gives or None). A maths font's u1D456 (LibertineMathMI's i, the
    MATHEMATICAL ITALIC SMALL I) is the letter i, and a page whose map keeps 16 bits of it, U+D456, means that too"""
    a, named = html.unescape(t), name_char(ga)
    if (ga, a) in TEX_LETTERS:
        return (TEX_LETTERS[ga, a],) * 2
    if named and len(named) == 1 and ord(named) > 0xffff:
        letter = math_letter(named)
        if letter and len(a) == 1 and ord(a) == ord(named) & 0xffff:
            a = letter
        named = letter
    return a, named


def letter_unnamed(t: str, ga: str) -> bool:
    """whether the page's character is a letter its glyph's name does not confirm: another letter read for it is held
    to THRESHOLD only (twin_strict), so a reading exact by ink is not exact beyond doubt there"""
    a, named = named_character(t, ga)
    # U+02C6, a \widehat's, is alphabetic to Python (a modifier letter, Lm): an accent, not a letter
    return len(a) == 1 and a.isalpha() and unicodedata.category(a) != "Lm" and named != a


def twin_strict(t: str, tb: str, ga: str) -> bool:
    """a pair whose characters differ, outside TWINS, where the page's glyph NAME gives the page's character: then
    the reading's other character is a reading error however thin its difference in ink, and TWIN_THRESHOLD applies
    (SPELLINGS: one character's spellings, never strict).
    Where the name says otherwise or nothing (a page whose text layer reads ! for its arrow, D for =, numbered glyphs),
    the page's character is not trusted and THRESHOLD stays"""
    (a, named), b = named_character(t, ga), html.unescape(tb)
    return two_characters(a, b) and named == a


def two_characters(a: str, b: str) -> bool:
    """whether a and b are two characters, not one in two SPELLINGS (dashes of other lengths are two)"""
    if a == b or len(a) != 1 or len(b) != 1:
        return False
    return not (any(a in s and b in s for s in SPELLINGS) and not (
        a in DASHES_SPELLED and b in DASHES_SPELLED and DASH_LENGTH.get(a, a) != DASH_LENGTH.get(b, b)))


#: (page's character, rendered one) -> the macro: mathptmx draws \\epsilon and \\varepsilon with Symbol's one epsilon,
#: \\rho and \\varrho with its one rho
ONE_SYMBOL = {("\u03f5", "\u03b5"): "epsilon", ("\u03f1", "\u03c1"): "varrho"}


def one_symbol(t: str, tb: str, fb: str, text: str) -> bool:
    """whether the rendered character differs only because mathptmx has no other glyph for the macro the reading holds:
    the page's \u03f5 (MathTime's epsilon1) against the \u03b5 that \\epsilon gives in Symbol is the right letter in another
    design, so THRESHOLD applies (held-out164 lib:a30b60dd1ebb p16, rph8-g15q p8: \\epsilon flagged on the right reading).
    A reading's \\varepsilon there is flagged, unless its line holds an \\epsilon as well: the glyph does not tell them apart"""
    macro = ONE_SYMBOL.get((html.unescape(t), html.unescape(tb)))
    return bool(macro and "StandardSym" in fb and re.search(r"\\%s(?![A-Za-z])" % macro, text))


#: the dashes of SPELLINGS by length: a hyphen's three spellings are one, an en dash, an em dash, a figure dash and a
#: minus are other characters. The alignment keeps them one key, the ink tells them apart, and a thin dash's extra
#: length is under THRESHOLD's solid count: a planted en dash for the page's hyphen passed (held-out
#: lib:382635c9325b p3, ours L66 equality-constrained, xor 22 solid 6; HEAD alike)
DASH_LENGTH = {"-": "-", "\u2010": "-", "\u2011": "-"}
DASHES_SPELLED = SPELLINGS[0]


def glyph_scores(side_a: tuple, side_b, spec_b, bpdf: str, ac: list, work: list, wd: str, res, bo: int = 0) -> tuple:
    """the glyph-raster route (CONTRACT unit 5): every pair's (xor, solid, piece) from both glyphs' own font programs,
    rasterised by `inkcmp glyphs` at A's origin; an A side without an outline (no font program, a Type 3 or TrueType
    font, an accent the page drew as a rule) is the page's own ink from one 400-dpi render. Also returns that render
    and the 400-dpi renders of the snippet pages the formula lines' rule comparison reads."""
    FA, TA, ink = side_a
    FB, tb = side_b
    need = [bo + i + 1 for i, ln, b, ca, cb, pairs, _ in work if is_formula(ln) and pairs]
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    bjob = pool.submit(pgms, bpdf, need, DPI, wd) if need else None    # poppler renders while inkcmp rasterises
    # every glyph of the original as a placement, bucketed by its quad (+4 px): a pair whose page side is ink (no
    # outline the judge reads) needs its neighbours' ink on the reading's side, as the rendered crops of the
    # reference route do (`OWN_INK`)
    G = 64
    aplace, abox, abuck = {}, {}, collections.defaultdict(list)
    aligs, bligs = set(), None      # the page glyphs drawn as a ligature by number; the reading's such numbers
    for c in ac:
        g = TA.get(c[1], c[2], html.unescape(c[0]))
        if g is None:
            continue
        aplace[id(c)] = (FA.find(g[4]), g[1], tuple(v * S for v in g[5]), c[1] * S + OX, c[2] * S + OY)
        if (g[4], g[1]) in TA.ligatures:
            aligs.add(id(c))
        q = (c[3] * S - 4, c[4] * S - 4, c[5] * S + 4, c[6] * S + 4)
        abox[id(c)] = q
        for gx in range(int(q[0] // G), int(q[2] // G) + 1):
            for gy in range(int(q[1] // G), int(q[3] // G) + 1):
                abuck[(gx, gy)].append(c)
    hit = lambda q, w: q[0] < w[2] and q[2] > w[0] and q[1] < w[3] and q[3] > w[1]
    jobs, keys, origin = [], [], []                 # origin: per job A's (X, Y) and font name
    cands, FC = collections.defaultdict(list), None     # per wildcard pair: (character, job) of each candidate
    cand_jobs = set()                               # their jobs: read for their shape only
    stand = {}                                      # (line, pair) -> the job of the stand-in's page character
    names = {}                                      # (line, pair) -> the glyph names (A, B), for glyph_face
    fname = lambda f: f.split("+")[-1]
    t3c = []

    def t3():                                       # the page's Type 3 names, read once and only when needed
        if not t3c:
            t3c.append(type3_names(ink.a_pdf, ink.pno))
        return t3c[0]
    # the reading's own Type 3 fonts: the PK bitmaps it is set in on a bitmap page (PK_PRE); such a rendered glyph is
    # its page's ink, drawn as poppler draws the page's: from its glyph cache at the floor of the device origin
    full_adds = {}                                  # job -> its neighbours, for a pair redone on the page's ink
    t3b = type3_names(bpdf, None) if PK_MAP in os.listdir(os.path.dirname(bpdf) or ".") else set()
    inkb = {}                                       # reading page -> its index in the C job's `pageb` lines
    tt_ink = {}                                     # job -> its ink_side, should its TrueType outline fail

    def ink_side(page, dx, dy):
        """a B side that is the reading's rendered ink, (dx, dy) from the page glyph"""
        return f"={inkb.setdefault(page, len(inkb))}", "-", (0.0, 0.0, 0.0, 0.0), dx, dy
    for i, ln, b, ca, cb, pairs, _ in work:
        TB = Origins(spec_b.traced(bo + i + 1, tb.get(bo + i + 1, [])))
        formula = is_formula(ln)
        zs = collections.Counter(round(q[8], 4) for q in cb if q[8])
        body = zs.most_common(1)[0][0] if zs else 0.0   # the size the judge set the line at
        bg = [(q, TB.get(q[1], q[2], html.unescape(q[0]))) for q in cb]
        words = set() if ln.get("type") in ("math", "equation") else whole_words(ca)
        for k, (pa, pbb) in enumerate(pairs):
            X, Y = pa[1] * S + OX, pa[2] * S + OY
            win = (int(pa[3] * S) - 2, int(pa[4] * S) - 2, int(pa[5] * S) + 3, int(pa[6] * S) + 3)
            sa = aplace.get(id(pa))
            gb = TB.get(pbb[1], pbb[2], html.unescape(pbb[0]))
            # a character with no glyph of its own (a ligature's second letter, a combining slash): its ink is its
            # neighbours', which the window collects
            u = turn(sa[2]) if sa is not None else None     # A written rotated: B is turned to A's direction
            mb = None
            if gb:
                mb = tuple(v * S for v in gb[5])
                if u:
                    mb = turned(mb[:2], u) + turned(mb[2:], u)
            mb = expanded(sa[2], mb) if sa is not None and not u else mb   # the page line's font expansion
            word = id(pa) in words and not re.search(MATHFONT, pbb[7])     # of a text line with maths, its text only
            if mb and (word or not formula) and body and resized(pa[8], pbb[8], body, word, unsettable(pa[7])):
                r = pa[8] / pbb[8]                  # a text size step inside the line: set at the page glyph's
                mb = tuple(v * r for v in mb)
                res["resized"] += 1
            sb = (FB.find(gb[4]), gb[1], mb, X, Y) if gb else "none"
            ink_b = fname(gb[4] if gb else pbb[7]) in t3b     # a ligature's second letter too: its ink is there
            # the setter's TrueType program (the page's own, set by glyph id) whose outlines cannot be told (two
            # programs of one name): its rendered ink, as the page's own glyphs of such a font are (held-out
            # lib:f3fa5addf076 p10, CharisSIL). By the glyph, not the name: a TeX-tree Type 1 of the same name may
            # stand in for a letter the subset lacks (Lato-Regular twice in one snippet), and its own glyphs keep
            # their outlines
            tt_b = (gb[4] if gb and gb[1].isdigit() else pbb[7] if gb is None else "")
            tt_b = tt_b if tt_b and FB.truetype(tt_b) else ""
            ink_b = ink_b or bool(tt_b and FB.tt_id(tt_b) is None)
            drawn_b = (bo + i + 1, math.floor(pbb[1] * S) - math.floor(pa[1] * S),
                       math.floor(pbb[2] * S) - math.floor(pa[2] * S))
            if tt_b and not ink_b:
                tt_ink[len(jobs)] = drawn_b
            if ink_b:
                sb = ink_side(*drawn_b)
            names[(i, k)] = (sa[1] if sa is not None else pa[9] if len(pa) > 9 else "",   # an added letter of a
                             gb[1] if gb else pbb[9] if len(pbb) > 9 else "")              # composite: its name
            if gb is None:
                res["b_no_glyph"] += 1
            if sa is None:
                res["a_page_ink"] += 1
            adds = []
            if sa is not None:
                seen = {id(pa)}
                for gx in range(win[0] // G, win[2] // G + 1):
                    for gy in range(win[1] // G, win[3] // G + 1):
                        for c in abuck.get((gx, gy), ()):
                            if id(c) not in seen and hit(abox[id(c)], win):
                                seen.add(id(c))
                                adds.append(("A",) + aplace[id(c)])
            dx, dy = X - pbb[1] * S, Y - pbb[2] * S             # B's frame -> A's window, by this pair's origins
            for q, g in bg:
                if q is pbb or g is None or ink_b:     # an ink side holds its neighbours already
                    continue
                if u:                                    # its offset from the pair's origin, turned like the pair
                    cs = [turned(((x - pbb[1]) * S, (y - pbb[2]) * S), u) for x in (q[3], q[5]) for y in (q[4], q[6])]
                    o = turned(((q[1] - pbb[1]) * S, (q[2] - pbb[2]) * S), u)
                    if hit((X + min(c[0] for c in cs) - 4, Y + min(c[1] for c in cs) - 4,
                            X + max(c[0] for c in cs) + 4, Y + max(c[1] for c in cs) + 4), win):
                        m = tuple(v * S for v in g[5])
                        adds.append(("B", FB.find(g[4]), g[1], turned(m[:2], u) + turned(m[2:], u), X + o[0], Y + o[1]))
                    continue
                if hit((q[3] * S + dx - 4, q[4] * S + dy - 4, q[5] * S + dx + 4, q[6] * S + dy + 4), win):
                    m = tuple(v * S for v in g[5])
                    adds.append(("B", FB.find(g[4]), g[1], expanded(sa[2], m) if sa is not None else m,
                                 q[1] * S + dx, q[2] * S + dy))
            full_adds[len(jobs)] = adds
            apart = False             # the page draws fi as one numbered glyph, the reading sets f and i: with the
            if id(pa) in aligs and gb:       # neighbours, the i is there twice or not at all (lib:a5bfafbb1e44 p8:
                if bligs is None:            # 19 right f's of CharisSIL at solid 85)
                    bligs = setter_mod.id_ligatures(spec_b.trace_text)
                apart = not (setter_mod.lig_of(gb[1]) or (gb[4], gb[1]) in bligs)
            if OWN_INK and sa is not None and gb and not ink_b and not apart:     # both sides outlines: the glyph alone
                adds = []
                if OWN_WINDOW and not u and (OWN_WINDOW_ONE or html.unescape(pa[0]) != html.unescape(pbb[0])):
                    # the window holds the reading's glyph too
                    win = (min(win[0], int(pbb[3] * S + dx) - 2), min(win[1], int(pbb[4] * S + dy) - 2),
                           max(win[2], int(pbb[5] * S + dx) + 3), max(win[3], int(pbb[6] * S + dy) + 3))
            if sa is None and fname(pa[7]) in t3() and not ink_b:     # the page's ink from the start, drawn snapped
                sb, adds = snap(sb, adds, X, Y)
            jobs.append((sa, sb, win, adds))
            origin.append((X, Y, fname(pa[7])))
            keys.append(((i, k), len(jobs) - 1))
            if sa is not None and wild(pa[7]):          # a MathTime Pro 2 glyph: the candidates at its origin
                if FC is None:
                    FC = CandidateFonts(1 + max(list(FA.ids()) + list(FB.ids()) + [-1]))
                e = max(abs(v) for v in sa[2]) or 1.0     # its em, px
                cw = (min(win[0], int(X - 0.6 * e)), min(win[1], int(Y - 1.6 * e)),
                      max(win[2], int(X + 2.4 * e)), max(win[3], int(Y + 3.2 * e)))   # cmex hangs below the baseline
                for f, n, ch in CANDIDATES:
                    if f in FC.by:
                        jobs.append((sa, ([FC.by[f]], n, sa[2], X, Y), cw, []))
                        origin.append((X, Y, fname(pa[7])))
                        cands[(i, k)].append((ch, len(jobs) - 1))
                        cand_jobs.add(len(jobs) - 1)
            # a face TeX cannot set, two characters, the page's not confirmed by its glyph name: the stand-in's own
            # glyph of the PAGE's character at the same place, read for its shape (`stand_in_tells`)
            ca, cbb = html.unescape(pa[0]), html.unescape(pbb[0])
            if (isinstance(sb, tuple) and not ink_b and ca != cbb and len(ca) == 1 and unsettable(pa[7])
                    and not wild(pa[7]) and setter_mod.agl().get(ca)):
                if FC is None:
                    FC = CandidateFonts(1 + max(list(FA.ids()) + list(FB.ids()) + [-1]))
                full = setter_mod.tex_type1(fname(pbb[7]))   # the reading's subset may lack the page's character
                ids = ([FC.add(full)] if full else []) + list(sb[0])
                jobs.append((sa, (ids, setter_mod.agl()[ca], sb[2], X, Y), win, adds))
                origin.append((X, Y, fname(pa[7])))
                stand[(i, k)] = len(jobs) - 1
    need = any(j[0] is None for j in jobs)        # an A side that is the page's ink from the start

    def reading_pages():                             # the reading's pages its ink sides read, at 400 dpi
        got = pgms(bpdf, list(inkb), DPI, wd, "r") if inkb else {}   # its own tag: the snippet job may be rendering
        return [(k, got[p][3]) for p, k in inkb.items()]
    pagebs = reading_pages()
    r, _ = glyph_job([FA, FB] + ([FC] if FC else []), jobs, ink.get()[3] if need else None, pagebs, cand_jobs)
    lost = [j for j in tt_ink if isinstance(r[j], str)]    # "A ..." hides a B side that fails too
    if lost:                                         # a TrueType glyph whose outline is not read: its rendered ink
        for j in lost:
            jobs[j] = (jobs[j][0], ink_side(*tt_ink[j]), jobs[j][2], [a for a in full_adds[j] if a[0] == "A"])
        pagebs = reading_pages()
        r2, _ = glyph_job([FA, FB] + ([FC] if FC else []), [jobs[j] for j in lost], ink.get()[3], pagebs, set())
        for j, v in zip(lost, r2):
            r[j] = v
    redo = [j for j, v in enumerate(r) if isinstance(v, str) and v.startswith("A")]
    if redo:                                         # the page's ink where A's own program has no outline
        # poppler draws a Type 3 glyph from its glyph cache at the floor of the device origin (`snap`). A font's
        # glyph it draws with no outline the judge reads (a font the page does not embed, drawn in its substitute; a
        # CID CFF) lands at the floor on some pages and at the exact origin on others (the 157 sets: snapped alone,
        # lib:81173ff3c8a2 p219's non-embedded Times rose 49 -> 62 while arxiv.1306.1660v1 p3's fell to 0), so B is
        # scored at both and the nearer counts. Under a pixel apart: another glyph differs at either (eqlists unplaced
        # arxiv.1306.1660v1 p3: Times-Italic x and a flagged at solid 7 to 12 by phase, one letter at xor 21 and 140)
        again, back = [], []
        for j in redo:
            sb, adds = jobs[j][1], [a for a in full_adds.get(j, jobs[j][3]) if a[0] == "B"]
            drawn = not (isinstance(sb, tuple) and isinstance(sb[0], str))
            if drawn and origin[j][2] in t3():
                sb, adds = snap(sb, adds, origin[j][0], origin[j][1])
            elif drawn:
                ss, sadds = snap(sb, adds, origin[j][0], origin[j][1])
                back.append((j, len(again)))
                again.append((None, ss, jobs[j][2], sadds))
            back.append((j, len(again)))
            again.append((None, sb, jobs[j][2], adds))
        cj = {n for n, (j, _) in enumerate(back) if j in cand_jobs}
        r2, _ = glyph_job([FA, FB] + ([FC] if FC else []), again, ink.get()[3], pagebs, cj)
        best = {}
        for j, n in back:
            v = r2[n]
            if j not in best or (not isinstance(v, str) and (isinstance(best[j], str) or v[1:2] + v[:1] < best[j][1:2] + best[j][:1])):
                best[j] = v
        for j in redo:
            r[j] = best[j]
        res["a_page_ink"] += len(redo)
    scores = {}
    for key, j in keys:
        scores[key] = r[j]
    near = {key: [(ch, r[j][5]) for ch, j in v if not isinstance(r[j], str) and len(r[j]) >= 6 and r[j][5] >= 0]
            for key, v in cands.items()}
    for key, j in stand.items():                    # read as a pair is, by its solid: (character, solid)
        if not isinstance(r[j], str):
            near.setdefault(key, []).append(("stand", r[j][1]))
    bp = bjob.result() if bjob else {}
    pool.shutdown()
    return scores, ink, {p - 1 - bo: v for p, v in bp.items()}, names, near


class Spec:
    """mutool origin -> the specification's origin (inkdrill.textpos), looked up within 0.002 pt; pages it could
    not place keep mutool's origins"""
    def __init__(self, pdf: str, first: int, last, wd: str, fontdir: str | None = None):
        os.makedirs(wd, exist_ok=True)
        self.trace_text = trace_text(pdf, first, last)        # one `mutool trace`, shared with the glyph route
        self.fontdir = fontdir                                 # where its `mutool run` wrote the font programs (a
        # batch keeps one Spec per page across jobs: read them there, not in each job's own folder)
        self.pages = textpos.origins(pdf, first, last, wd, self.trace_text, fontdir)
        self.memo = {}                                # (page, x, y) -> origin: 3.1 million asks on heldout150
        self.b = collections.defaultdict(dict)
        for n, rec in self.pages.items():
            for (x, y), v in rec["map"].items():
                self.b[n].setdefault((int(x // 1), int(y // 1)), []).append((x, y, v))

    def get(self, page: int, x: float, y: float):
        cells = self.b.get(page)
        if not cells:
            return x, y
        key = (page, x, y)
        hit = self.memo.get(key)
        if hit is not None:
            return hit
        best = None
        cx, cy = int(x // 1), int(y // 1)
        for i in (-1, 0, 1):
            if not (x - 0.002 < cx + i + 1 and x + 0.002 >= cx + i):  # no point within 0.002 in that column
                continue
            for j in (-1, 0, 1):
                if not (y - 0.002 < cy + j + 1 and y + 0.002 >= cy + j):
                    continue
                for X, Y, v in cells.get((cx + i, cy + j), ()):
                    d = abs(X - x) + abs(Y - y)
                    if d <= 0.002 and (best is None or d < best[0]):
                        best = (d, v)
        self.memo[key] = best[1] if best else (x, y)
        return self.memo[key]

    def chars(self, page: int, cs: list) -> list:
        """stext characters moved to their specification origins, quads with them"""
        out = []
        for c in cs:
            sx, sy = self.get(page, c[1], c[2])
            dx, dy = sx - c[1], sy - c[2]
            out.append((c[0], sx, sy, c[3] + dx, c[4] + dy, c[5] + dx, c[6] + dy, c[7], c[8]))
        return out

    def traced(self, page: int, gl: list) -> list:
        return [(g[0], g[1]) + self.get(page, g[2], g[3]) + (g[4], g[5]) for g in gl]


class Fonts:
    """the font programs a PDF embeds (`mutool extract`), loaded once by `inkcmp glyphs`; a traced font name finds
    its file by full name, by name without the subset prefix, or by that name without trailing digits (mutool
    numbers a second instance of a name), among the files that hold the glyph"""
    def __init__(self, pdf: str, wd: str, base: int = 0, extract: bool = True, truetype: bool = False):
        os.makedirs(wd, exist_ok=True)
        if extract:                                   # else Spec's `mutool run` wrote them
            tool.run(["mutool", "extract", os.path.abspath(pdf)], cwd=wd, capture_output=True)
        self.files = sorted(os.path.join(wd, f) for f in os.listdir(wd) if f.endswith((".pfa", ".pfb", ".cff")))
        self.base = base
        self.names = {base + i: font_name(f) for i, f in enumerate(self.files)}
        self.wd = wd
        # `truetype` (the glyph route): the TrueType programs too, each by its full name and only where one program
        # carries it. The trace names such a glyph by its number in its own subset ("68"), another glyph in another's
        self.tt = {}
        if truetype:
            by = collections.defaultdict(list)
            for f in sorted(os.listdir(wd)):
                if f.endswith(".ttf"):
                    by[re.sub(r"^font-\d+-", "", f[:-4])].append(f)
            for name, fs in sorted(by.items()):
                if len(fs) == 1:
                    self.tt[name] = base + len(self.files)
                    self.files.append(os.path.join(wd, fs[0]))

    def truetype(self, font: str) -> str | None:
        """the page's own TrueType program of a traced font (textpos writes it as font-<obj>-<BaseFont>.ttf), by its
        full name only: a glyph id means a glyph in one subset, and another subset of the same face numbers its
        glyphs otherwise; for the setter only"""
        if not os.path.isdir(self.wd):
            return None
        want = re.sub(r"[^A-Za-z0-9+_.-]", "_", font)
        hit = sorted(f for f in os.listdir(self.wd) if f.endswith(".ttf") and re.sub(r"^font-\d+-", "", f[:-4]) == want)
        return os.path.join(self.wd, hit[0]) if hit else None

    def truetype_face(self, font: str) -> str | None:
        """a TrueType program of a font by its name without the subset tag, the largest subset where there are
        several: for ownfont, which reads the program's own glyph names, not the page's glyph ids"""
        if not os.path.isdir(self.wd):
            return None
        base = re.sub(r"[^A-Za-z0-9+_.-]", "_", font.split("+")[-1])
        hit = [os.path.join(self.wd, f) for f in os.listdir(self.wd)
               if f.endswith(".ttf") and re.sub(r"^font-\d+-", "", f[:-4]).split("+")[-1] == base]
        return max(hit, key=os.path.getsize) if hit else None

    def ids(self):
        return {self.base + i: f for i, f in enumerate(self.files)}

    def find(self, font: str):
        """candidate ids, best first"""
        if not hasattr(self, "_found"):
            self._found = {}
        if font not in self._found:
            self._found[font] = self._find(font)
        return self._found[font]

    def _find(self, font: str):
        if not hasattr(self, "_by"):
            self._by = collections.defaultdict(list)
            for i, nm in self.names.items():
                self._by[nm].append(i)
                self._by[nm.split("+")[-1]].append(i)
        out = list(self._by.get(font, ()))
        b = font.split("+")[-1]
        out += [i for i in self._by.get(b, ()) if i not in out]
        b2 = re.sub(r"\d+$", "", b)
        out += [i for i in self._by.get(b2, ()) if i not in out]
        return out + ([self.tt_id(font)] if self.tt_id(font) is not None else [])

    def tt_id(self, font: str):
        """the id of a traced font's TrueType program, None where it has none or several of its name"""
        return self.tt.get(re.sub(r"[^A-Za-z0-9+_.-]", "_", font))


def glyph_job(fonts: list, pairs: list, page_pgm: str | None, pagebs: list = (), shape_only=frozenset()) -> tuple[list, dict]:
    """one `inkcmp glyphs` run. pairs: (A side, B side, window[, adds]); a side is (font ids, glyph name, matrix, X, Y)
    or None (A: the page's ink); adds: ("A"|"B", font ids, glyph name, matrix, X, Y), neighbours' ink in the window. Font candidates are tried in order: the first whose program holds the glyph.
    Returns per pair (xor, solid, piece, holes A, holes B, shape) or the reason there is no outline, and the fonts'
    names."""
    job, names = ["INKGLYPHS1"], {}
    for fs in fonts:
        job += [f"font {i} {f}" for i, f in fs.ids().items()]
    if page_pgm:
        job.append(f"page {page_pgm} {INK}")
    job += [f"pageb {k} {f} {INK}" for k, f in pagebs]   # the reading's pages, for B sides "=k"
    if HOLE_MIN != 1:                              # (the C default is 1)
        job.append(f"holes {HOLE_MIN}")
    def place(s):
        if s == "none":
            return "none - 0 0 0 0 0 0"
        ids, g, m, X, Y = s
        ids = ids if isinstance(ids, str) else ",".join(map(str, ids)) if ids else -2       # "=k": B's ink
        return f"{ids} {g} {m[0]!r} {m[1]!r} {m[2]!r} {m[3]!r} {X!r} {Y!r}"
    for n, (a, b, w, *more) in enumerate(pairs):
        sides = ["-1 - 0 0 0 0 0 0" if s is None else place(s) for s in (a, b)]
        kind = "cand" if n in shape_only else "pair"    # shape_only: the caller reads no hole counts (candidates)
        job.append(f"{kind} {sides[0]} {sides[1]} {w[0]} {w[1]} {w[2]} {w[3]}")
        for ad in (more[0] if more else ()):
            job.append(f"add {ad[0]} {place(ad[1:])}")
    job.append("end")
    own_program()
    p = tool.run([INKCMP, "glyphs"], input="\n".join(job) + "\n", capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("inkcmp glyphs: " + p.stderr.strip())
    res = []
    for ln in p.stdout.splitlines():
        f = ln.split(" ", 3)
        if f[0] == "font":
            if f[2] == "ok":
                names[int(f[1])] = f[3]
        elif f[0] == "P":
            v = f[3].split()
            res.append((int(f[1]), int(f[2]), int(v[0])) + tuple(int(x) for x in v[1:4]))   # + holes A, B, shape
        elif f[0] == "O":
            res.append(f[1] + " " + (f[2] if len(f) > 2 else "") + (" " + f[3] if len(f) > 3 else ""))
    return res, names


def cover_map(quads, x0: int, y0: int, w: int, h: int) -> bytearray:
    """1 where a pixel centre (x + 0.5, y + 0.5) lies in one of the float quads, edges included (rule_ink's
    `covered`), over the w x h pixels from (x0, y0)"""
    m = bytearray(w * h)
    for q in quads:
        a, b = max(math.ceil(q[0] - 0.5), x0), min(math.floor(q[2] - 0.5), x0 + w - 1)
        c, d = max(math.ceil(q[1] - 0.5), y0), min(math.floor(q[3] - 0.5), y0 + h - 1)
        if a > b:
            continue
        for y in range(c, d + 1):
            k = (y - y0) * w
            m[k + a - x0:k + b - x0 + 1] = b"\x01" * (b - a + 1)
    return m


INKTAB = bytes(1 if v < INK else 0 for v in range(256))


def ink_xs(row: bytes):
    """indices of ink samples in a row of grey values"""
    t = row.translate(INKTAB)
    i = t.find(1)
    while i >= 0:
        yield i
        i = t.find(1, i + 1)


TAG = re.compile(r"\\tag(\*?)\s*\{((?:[^{}]|\{[^{}]*\})*)\}")
TAG_FACE = re.compile(r"\\(?:text(?:rm|bf|it|normal|up)?|math(?:rm|bf|it)|rm|bf|it|normalfont|[,;:! ])(?![A-Za-z])|[\s{}$~]")


def same_tag(m, cs: list) -> bool:
    """a reading's \\tag (a TAG match) says what the page glyphs `cs` say, read from left to right"""
    plain = lambda u: re.sub("[\\u2010-\\u2015\\u2212]", "-", unicodedata.normalize("NFKC", u))
    said = TAG_FACE.sub("", m[2])
    return plain(said if m[1] else "(%s)" % said) == plain("".join(html.unescape(c[0]) for c in sorted(cs, key=lambda c: c[1])))


def leaves(page: dict, placed: bool = True) -> list[dict]:
    """the judged lines: text, no children, not a diagram. page_info is judged like text (65f1cf4). With
    `placed`, a line with no region box is left out, whatever its type: Gemma4 writes page_info lines with
    region None (board18g 1805.01788 p3, lib:5a5c76391c9c p4), which 65f1cf4 let through to box()."""
    return [ln for ln in page["lines"]
            if ln.get("text") and not ln.get("children_ids") and ln["type"] != "diagram"
            and (not placed or isinstance(ln.get("region"), dict))]

#: characters pdflatex (utf8, OT1/T1) cannot set, as LaTeX: (in text mode, in maths mode). Found in the 30 board
#: readings (2026-11-17): U+2212 alone dropped whole pages. Compatibility forms (ligatures, full-width) go through
#: NFKC instead; scripts pdflatex has no fonts for (Cyrillic, Thai, CJK, ...) are left alone and fail per line.
UNI_TEX = {
    "\u2212": ("$-$", "-"), "\u00d7": ("$\\times$", "\\times"), "\u2192": ("$\\rightarrow$", "\\rightarrow"),
    "\u2190": ("$\\leftarrow$", "\\leftarrow"), "\u2264": ("$\\leq$", "\\leq"), "\u2265": ("$\\geq$", "\\geq"),
    "\u2260": ("$\\neq$", "\\neq"), "\u00b1": ("$\\pm$", "\\pm"), "\u2248": ("$\\approx$", "\\approx"),
    "\u221e": ("$\\infty$", "\\infty"), "\u2208": ("$\\in$", "\\in"), "\u2211": ("$\\sum$", "\\sum"),
    "\u2202": ("$\\partial$", "\\partial"), "\u00b7": ("$\\cdot$", "\\cdot"), "\u2026": ("\\dots{}", "\\dots"),
    "\u2022": ("\\textbullet{}", "\\bullet"), "\u20ac": ("\\texteuro{}", "\\text{\\texteuro}"),
    "\u2122": ("\\texttrademark{}", "\\text{\\texttrademark}"), "\u00ae": ("\\textregistered{}", "\\text{\\textregistered}"),
    "\u00a7": ("\\S{}", "\\S"), "\u02c6": ("\\^{}", "\\hat{}"),
    # dropped on board pages until 2026-11-18 (1511.08771 p2709: U+2283, U+2295, U+2032): the page's glyphs stayed
    # unpaired in every reading. The prime is the raised script prime the page draws (^\prime), not \prime.
    "\u2283": ("$\\supset$", "\\supset"), "\u2295": ("$\\oplus$", "\\oplus"), "\u2261": ("$\\equiv$", "\\equiv"),
    "\u2200": ("$\\forall$", "\\forall"), "\u2217": ("$\\ast$", "\\ast"), "\u2032": ("$'$", "'"),
    # U+2223 DIVIDES, a bar a reader writes for | (inkdrill's own readings, alex1 p21, BH1 p113, BH3 p91): the T1 text
    # fonts have no glyph, so the line was dropped as unsettable and its ink left out of the scan residual
    "\u2223": ("$\\mid$", "\\mid"),
}
GREEK = {"alpha": "\u03b1", "beta": "\u03b2", "gamma": "\u03b3", "delta": "\u03b4", "epsilon": "\u03b5",
         "zeta": "\u03b6", "eta": "\u03b7", "theta": "\u03b8", "iota": "\u03b9", "kappa": "\u03ba", "lambda": "\u03bb",
         "mu": "\u03bc", "nu": "\u03bd", "xi": "\u03be", "pi": "\u03c0", "rho": "\u03c1", "sigma": "\u03c3",
         "tau": "\u03c4", "upsilon": "\u03c5", "phi": "\u03c6", "chi": "\u03c7", "psi": "\u03c8", "omega": "\u03c9",
         "Gamma": "\u0393", "Delta": "\u0394", "Theta": "\u0398", "Lambda": "\u039b", "Xi": "\u039e", "Pi": "\u03a0",
         "Sigma": "\u03a3", "Phi": "\u03a6", "Psi": "\u03a8", "Omega": "\u03a9"}
for _n, _c in GREEK.items():
    UNI_TEX[_c] = ("$\\%s$" % _n, "\\%s" % _n)
UNI_TEX["\u03bf"] = ("o", "o")                       # omicron has no command: it is an o


UNMAPPABLE = {"\ufffd"}             # always dropped: a reader's "glyph I cannot name" (pdfdrill 660ea83c)


def display_style(s: str) -> str:
    """\\displaystyle after every opening inline maths delimiter ($, \\(); \\[...\\], $$...$$ and an escaped \\$
    unchanged"""
    out, i = [], 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            out.append(s[i:i + 2])
            if s[i + 1] == "(":
                out.append("\\displaystyle ")
            i += 2
            continue
        if s.startswith("$$", i):
            out.append("$$")
            i += 2
            continue
        if s[i] == "$":
            out.append("$")
            j = s.find("$", i + 1)                   # the closing $ of this inline maths
            if j < 0:
                i += 1
                continue
            out.append("\\displaystyle " + s[i + 1:j] + "$")
            i = j + 1
            continue
        out.append(s[i])
        i += 1
    return "".join(out)


CODE_SPECIAL = set("\\{}$&#^_%~")


#: the commands a code line may carry as its face rather than as its text (open library pages, MathPix: 75 code lines
#: in 5 documents are face markup only, \\texttt prompts and \\textbf keywords, against 1,708 listing lines in 63;
#: pdfdrill marks its code-typed table rows with \\texttt)
CODE_FACE = frozenset(("texttt", "textbf", "textit", "textsf", "textrm", "textup", "emph", "textbackslash", "nocorr"))


def code_markup(t: str) -> bool:
    """whether a code line's text is LaTeX markup over its characters: outside its $...$ it has a command, and every
    such command is a face (CODE_FACE). Any other line is its characters, as printed (coordinator 2026-12-24: a code
    line is verbatim text; pdfreader's correct reading of a printed "\\cmidrule(r){1-1}..." was set as LaTeX and drew
    table rules). A line whose commands are all in $...$ is a listing too: pgfplots' xticklabels = {$-\\frac{1}{2}$,
    TikZ's ($(0,0)!\\i!...$), 31 such lines on open pages"""
    out = re.findall(r"\\([A-Za-z]+)", re.sub(r"\$[^$]*\$", "", t))
    return bool(out) and all(c in CODE_FACE for c in out)


def code_tex(t: str) -> str:
    """a code line's characters as pdflatex input (board RE4B-DE p559: C++ names, @TModule@ValidWindow$qp14..., did
    not compile at their $ in either column). A line typed code is taken as its characters, TeX's specials by \\char,
    in the line's own face, unless it is markup (`code_markup`): pdfdrill types table rows code and writes LaTeX in
    them (\\texttt{idt} 130 RT, $\\langle$: board lib:d68e0271bd4d p334, some of them roman on the page). A line that
    is one \\texttt{...} with no command inside is that, inside its own \\texttt (OT1_TT applies); other markup is
    LaTeX, unchanged."""
    esc = lambda x: "".join("\\char%d{}" % ord(c) if c in CODE_SPECIAL else c for c in x)
    m = re.fullmatch(r"\\texttt\{([^{}]*)\}", t.strip(), re.S)
    if m and not re.search(r"\\[A-Za-z]", m[1]):
        return "\\texttt{" + esc(re.sub(r"\\([\\{}$&#^_%~])", r"\1", m[1])) + "}"
    if code_markup(t):
        return t
    return esc(t)


def tt_line(fonts) -> bool:
    """whether most of a line's glyphs (fonts: their PDF font names) are Computer Modern's typewriter, CMTT or
    cm-super's SFTT. line_family counts neither as a text face, so a code line in it was set in the page's roman at
    its design size (made-up page tt-source, pdfreader-fb: at 10 pt every character flagged against CMTT10), and
    at another size in cm-super's sftt (cm_scaled), whose - flags against CMTT10 (7 hyphens). As \\texttt it is set
    in cmtt itself (OT1_TT)"""
    n = sum(1 for f in fonts if re.match(r"(?:CMTT|SFTT)\d", f.split("+")[-1]))
    return 2 * n > len(fonts) > 0


def line_tex(ln: dict) -> str:
    """a reading's line as the judge sets it. A line typed math or equation is a DISPLAY (the lines.json schema)
    and is set in display style whatever its delimiters, for every column alike: ours writes displays as $...$, and
    in text style every \\frac came out at script size (board lib:3fe71b4ef018 p328). A text line is unchanged."""
    if ln.get("type") == "code":
        return code_tex(ln["text"])
    return display_style(ln["text"]) if ln.get("type") in ("math", "equation") else ln["text"]


LIG_NEXT = "fil"                                   # f, then one of these: an f ligature in TeX's text fonts
_NOLIG_ARG = re.compile(r"\\(?:begin|end|label|ref|eqref|pageref|cite[a-z]*|url|href|includegraphics|input|"
                        r"fontfamily|usepackage)\*?\s*(?:\[[^\]]*\]\s*)?\{[^{}]*\}")


def f_pairs(cs: list) -> list:
    """a page line's f pairs in reading order: for each f followed by f, i or l, True where the page drew the two
    as one ligature glyph (the second letter zero-width inside the f's advance, as spelled() places it), False where
    as two glyphs (J7: lib:3c16fac66fdd p370 sets Auf|lage, German's no ligature across a word joint). `cs` in page
    order: a ligature's zero-width letter sits at the next letter's origin, and an x sort put that letter first"""
    cs = [c for c in cs if c[0].strip()]
    out = []
    for p, q in zip(cs, cs[1:]):
        if p[0] == "f" and q[0] in LIG_NEXT:
            out.append(q[3] == q[5])
    return out


def unligature(t: str, pairs: list) -> str:
    """a reading's text line with an f ligature broken (f{}l) where the page line drew the pair as two glyphs (J7).
    The reading's f pairs in text mode (not maths, not a command name, not a label or a URL) are matched to the
    page's in order; with no page ligature in the line, every one is broken; where the counts differ and the page
    has both, the line is left as it is"""
    if not pairs or all(pairs):
        return t
    skip = [False] * len(t)
    for m in _NOLIG_ARG.finditer(t):
        for k in range(m.start(), m.end()):
            skip[k] = True
    pos, math, i = [], False, 0
    while i < len(t):
        ch = t[i]
        if ch == "\\" and i + 1 < len(t):
            nx = t[i + 1]
            if nx in "([":
                math = True
            elif nx in ")]":
                math = False
            i += 2
            if nx.isalpha():
                while i < len(t) and t[i].isalpha():
                    i += 1                               # a command name: \\flat, \\fi
            continue
        if ch == "$":
            math = not math
        elif not math and not skip[i] and ch == "f" and i + 1 < len(t) and t[i + 1] in LIG_NEXT:
            pos.append(i)
        i += 1
    if not pos:
        return t
    if any(pairs):
        if len(pos) != len(pairs):
            return t
        cut = [p for p, lig in zip(pos, pairs) if not lig]
    else:
        cut = pos
    for p in reversed(cut):
        t = t[:p + 1] + "{}" + t[p + 1:]
    return t


#: the display environments a reading may write at its top level, maths inside (latex_text). Inner ones (aligned,
#: array, cases) stand inside one of these or inside \\[ \\]
DISPLAY_ENV = re.compile(r"\\(begin|end)\s*\{(?:equation|eqnarray|align|gather|multline|flalign|alignat|displaymath)"
                         r"\*?\}")


def latex_text(s: str, drop: frozenset = frozenset()) -> str:
    """A reading's line as pdflatex input: raw % and # (and &, _ and ^ outside maths) escaped, mapped characters (maths mode
    tracked through $, \\( \\), \\[ \\] and the display environments, DISPLAY_ENV), compatibility forms through NFKC, characters in UNMAPPABLE or `drop`
    (those pdflatex reported it cannot set) removed, everything else unchanged."""
    # not a character UNI_TEX maps: U+2026's compatibility form is three periods, and the ellipsis a page draws
    # became them before UNI_TEX's \\dots could set it (held-out lib:6e29eb223a57 p8, ownfont.ELLIPSIS)
    s = "".join(unicodedata.normalize("NFKC", ch)              # compatibility forms first, so a full-width ％
                if ord(ch) > 126 and ch not in UNI_TEX
                and unicodedata.decomposition(ch).startswith(("<compat>", "<wide>", "<narrow>"))
                else ch for ch in s)                           # is escaped like any %
    s = "".join(ch for ch in s if ch not in UNMAPPABLE and ch not in drop)
    # a line's own \\begin{document} or \\end{document} would end the snippet's document inside its pline: pdflatex
    # then spun at full CPU and never returned (found 2026-11-21 testing the scan route with "...}\\end{document}")
    s = re.sub(r"\\(?:begin|end)\s*\{document\}", "", s)
    out, outer, dollar, i = [], False, False, 0      # outer: \\[, \\( or a display environment; dollar: a $
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 == len(s):           # a trailing backslash would eat the snippet's own \end{pline}
            out.append("\\textbackslash{}")         # (MathPix "(solution*\\"): the group ended inside it
            i += 1
            continue
        if ch == "\\" and i + 1 < len(s):
            nx = s[i + 1]
            if nx in "([":
                outer = True
            elif nx in ")]":
                outer = False
            m = DISPLAY_ENV.match(s, i)
            if m:                                    # an eqnarray*'s & is its alignment's, not text to escape
                outer = m[1] == "begin"
                out.append(m[0])
                i = m.end()
                continue
            out.append(s[i:i + 2])
            i += 2
            continue
        math = outer or dollar
        if ch == "$":                                # a $ inside a display (\\resizebox{..}{!}{$..$}) opens maths
            dollar = not dollar                      # again: its & are the array's, not text to escape
            out.append(ch)                           # (outside arxiv.1910.05241 p26: a 10-column array
                                                     # set as 2, rendered 5.5 times the page's size)
        elif ch in "%#" or (ch == "&" and not math):     # plain-text readers write these raw (MathPix escapes):
            out.append("\\" + ch)                       # a raw % comments out the line's \end{pline}
        elif ch == "_" and not math:                 # a prose underscore, raw as MathPix writes it (URLs, Al_Gore:
            out.append("\\_")                         # 21,196 lines of the open library's MathPix readings): it
        elif ch == "^" and not math:                 # refused the line, "Missing $ inserted" (coordinator 2026-12-25)
            out.append("\\^{}")                     # TeX's own: OT1's \\textasciicircum is this accent
        elif ch in UNI_TEX:
            out.append(UNI_TEX[ch][1] + " " if math else UNI_TEX[ch][0])
        else:
            out.append(ch)
        i += 1
    return "".join(out)


ACCENTS = set("\u00af\u02c6\u02dc\u00b4\u0060\u02d9\u00a8\u02c7\u02d8\u02da\u02c9\u02ca\u02cb\u2192\u20d7\u007e\u005e")


#: the spacing accents a page draws over a base letter as a glyph of their own, as combining marks (`composed`)
ABOVE = {"\u00a8": "\u0308", "\u00b4": "\u0301", "\u02ca": "\u0301", "`": "\u0300", "\u02cb": "\u0300",
         "\u02c6": "\u0302", "^": "\u0302", "\u02dc": "\u0303", "~": "\u0303", "\u02c7": "\u030c",
         "\u02d8": "\u0306", "\u00af": "\u0304", "\u02c9": "\u0304", "\u02d9": "\u0307", "\u02da": "\u030a"}


def composed(ca: list, cb: list) -> list:
    """a line's page glyphs with each accent the page drew as a glyph of its own folded into the base letter under
    it, where the two make one precomposed character the reading's glyphs of the line hold (TeX's \\"u: u and a
    dieresis on the page, one u-dieresis glyph in the reading, both left unpaired; lib:99ced4f13e9a p5, 25 of them).
    The base is the letter whose quad holds the accent's centre in x, on its baseline (within its size), the nearest
    in x. The folded glyph keeps the base's origin and takes the two quads' union; it is a new tuple, so the glyph
    route judges it on the page's own ink, the accent's included. An accent the reading also sets as a glyph of its
    own (\\ddot{a} in maths) is left as it is."""
    want = {html.unescape(c[0]): c[0] for c in cb}
    if not any(html.unescape(c[0]) in ABOVE for c in ca) or not any(len(k) == 1 and ord(k) > 0x7f for k in want):
        return ca
    out, gone = list(ca), set()
    for acc in ca:
        mark = ABOVE.get(html.unescape(acc[0]))
        if mark is None:
            continue
        x = (acc[3] + acc[5]) / 2
        base = [k for k, c in enumerate(out) if id(c) not in gone and c is not acc and not is_accent(c[0])
                and c[3] <= x <= c[5] and abs(c[2] - acc[2]) <= max(c[8], 1.0)]
        if not base:
            continue
        k = min(base, key=lambda k: abs((out[k][3] + out[k][5]) / 2 - x))
        c = out[k]
        nfc = unicodedata.normalize("NFC", html.unescape(c[0]) + mark)
        if len(nfc) != 1 or nfc not in want:
            continue
        out[k] = (want[nfc],) + tuple(c[1:3]) + (min(c[3], acc[3]), min(c[4], acc[4]), max(c[5], acc[5]),
                                                  max(c[6], acc[6])) + tuple(c[7:])
        gone.add(id(acc))
    return [c for c in out if id(c) not in gone]


def is_accent(c: str) -> bool:
    """a spacing or combining accent glyph as mutool reports it (entity-encoded or not)"""
    c = html.unescape(c)
    return len(c) == 1 and (c in ACCENTS or 0x0300 <= ord(c) <= 0x036f)


#: the command at the end of a context line of TeX's log: "l.12 ...$ x\foo", "\author@macro #1->\foo"
LAST_COMMAND = re.compile(r"(\\(?:[A-Za-z@]+|[^A-Za-z@\s]))\s*$")
LOGERR = re.compile(r"^! (.*)$")
LOGLINE = re.compile(r"^l\.(\d+)")
INPUTLINE = re.compile(r"on input line (\d+)")
#: "Incomplete \\if; all text was ignored after line 18": a line of the generated lines.tex, which moves with the
#: judge's own preamble (judge.HOLD_FIRST: 18 -> 19, held-out lib:bd92b1f3ff42 p196), never the reading's
AFTERLINE = re.compile(r"after line \d+")


UNICODE_ERR = re.compile(r"Unicode character .* \(U\+([0-9A-Fa-f]{4,6})\)")


#: LaTeX's own sizes (pt). A line within SNAP of one is set at it: microtype's font expansion draws a 12 pt design
#: at 11.88 and 12.12 pt (board lib:c9daf79960c3 p68), and fix-cm would take the 10 pt design for 11.88. Any other
#: size is kept, and fix-cm chooses its design by range, as the page did (p174: 9.63 pt -> SFRM0900, scripts CMR6)
STANDARD_PT = (5, 6, 7, 8, 9, 10, 10.95, 12, 14.4, 17.28, 20.74, 24.88)
SNAP = 0.015
SNAP_MIN = 0.001


#: maths italic letters, whose sizes on a page are its text, script and scriptscript sizes
MATHLETTER = r"CMMI|MTMI|MT2MI|EURM|rtxmi|ntxmi|NewTXMI|zplm|pxmi|LinLibertineI\d*$|LibertineMathMI"


#: MathTime's fonts: it sets a formula's letters and digits in Times, so a script there is any glyph beside one of these
#: BLEX: MathTime's big extension (\\biggl[, \\big/ in displays: board lib:3fe71b4ef018 p328, held-out lib:a38c1f512260
#: p149), a design the judge has none of like MTEX's
MATHTIME = r"MTMI|MT2MI|MTSY|MTEX|MT2SY|MT2EX|BLEX"
#: MathTime Pro 2: its text layer is the glyph's code as a letter (D for =, . for (, ; for ,), and so are its programs'
#: glyph names, so the page does not say which symbol it drew. Its glyphs are wildcards for identity (`wildcards`):
#: paired with the reading's glyph at their place and judged by their shape alone (`count`, `wild_shape`)
WILD = r"MT2(?:MI|SY|EX|MS)"


#: MathTime Pro 2's codes: (font kind, the glyph's name in its program, which is its code's name) -> the symbol. Each entry
#: is proven twice, by the glyph's shape and by a formula it stands in (held-out lib:2e7715ad935a p202; the arrow and the
#: bullet on board lib:3c16fac66fdd p370), and where a comment says so by TeX's own encoding, which has the symbol at that
#: code. Read by eye in nine more books with these fonts as well (2026-12-14): every code in one of them at least, most in
#: five or more, none otherwise. A code without both proofs is not here and stays undecided: Scaron is a congruence sign there, read as ~ over =
MT2_CODES = {
    ("SY", "NUL"): "\u2212",        # q - 1; cmsy10 code 0
    ("SY", "SOH"): "\u22c5",        # alpha . (s + 1); cmsy10 code 1
    ("SY", "ETX"): "\u2217",        # F_q^*; cmsy10 code 3
    ("SY", "SI"): "\u2022",         # a list's bullet; cmsy10 code 15
    ("SY", "exclam"): "\u2192",     # an arrow before a word, and after a bar (F_s |-> F_{alpha s}); cmsy10 code 33
    ("SY", "C"): "+",               # q + 1
    ("SY", "D"): "=",               # q = 5
    ("MI", "ogonek"): "\u03b1",     # alpha = 5
    ("MI", "period"): "(",          # f(S_g)
    ("MI", "slash"): ")",           # f(S_g)
    ("MI", "colon"): ".",           # a sentence's end; cmmi10 code 58
    ("MI", "semicolon"): ",",       # (q, 2gq, q); cmmi10 code 59
    ("MI", "equal"): "/",           # S_g / Z_q; cmmi10 code 61
    ("EX", "NUL"): "(",             # a binomial's; cmex10 code 0
    ("EX", "SOH"): ")",             # a binomial's; cmex10 code 1
    ("EX", "e"): "\u02dc",          # a wide tilde over S; cmex10 code 101
}


def mt2_symbol(font: str, name: str) -> str:
    """the symbol a MathTime Pro 2 glyph draws, by MT2_CODES, as a G line writes it; "" where the table does not say"""
    # the fonts by their whole names: MT2SYAT is another symbol font, MT2EXE a larger extension font, MT2BSYT a bold one
    m = re.fullmatch(r"R?MT2(?:(SY|MI)[TSF]|(EX)A)", PREFIX.sub("", font.split("+")[-1]))
    c = MT2_CODES.get((m[1] or m[2], name), "") if m else ""
    return c if c.isascii() else "&#x%x;" % ord(c)


def known_code(name: str, font: str, sa: str, sb: str) -> tuple:
    """(the symbol of a MathTime Pro 2 glyph or "", the two faces' styles to compare). MathTime keeps ( ) . , and / in its
    italic, and a sign has no slant to lose; a letter keeps its own"""
    c = mt2_symbol(font, name)
    if c and not html.unescape(c).isalpha():
        sa, sb = (v.replace("i", "") or "-" for v in (sa, sb))
    return c, sa, sb


@functools.lru_cache(maxsize=None)
def wild(font: str) -> bool:
    """a PDF font name in MathTime Pro 2 (WILD)"""
    return bool(re.search(WILD, font.split("+")[-1]))


#: the judge's own symbols a MathTime Pro 2 glyph is told by (`glyph_scores`, `wild_shape`): (TeX font, glyph name, character as the
#: reading's glyphs carry it), from Computer Modern's Type 1 programs in the TeX tree. Each is drawn at the page
#: glyph's own size and compared by shape (inkcmp glyphs' shape: each glyph scaled to its own ink box), so the design
#: of Computer Modern against MathTime's drops out as it does for the reading's glyph
CANDIDATES = (
    [("cmr10", n, c) for n, c in (("parenleft", "("), ("parenright", ")"), ("bracketleft", "["), ("bracketright", "]"),
                                  ("plus", "+"), ("equal", "="), ("comma", ","), ("period", "."), ("semicolon", ";"),
                                  ("colon", ":"), ("slash", "/"), ("exclam", "!"), ("question", "?"))]
    + [("cmr10", n, str(d)) for d, n in enumerate("zero one two three four five six seven eight nine".split())]
    + [("cmmi10", c, c) for c in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"]
    + [("cmmi10", n, c) for n, c in (("alpha", "α"), ("beta", "β"), ("gamma", "γ"), ("delta", "δ"),
                                     ("epsilon", "ϵ"), ("epsilon1", "ε"), ("zeta", "ζ"), ("eta", "η"),
                                     ("theta", "θ"), ("iota", "ι"), ("kappa", "κ"), ("lambda", "λ"),
                                     ("mu", "μ"), ("nu", "ν"), ("xi", "ξ"), ("pi", "π"),
                                     ("rho", "ρ"), ("sigma", "σ"), ("tau", "τ"), ("upsilon", "υ"),
                                     ("phi", "ϕ"), ("phi1", "φ"), ("chi", "χ"), ("psi", "ψ"),
                                     ("omega", "ω"), ("less", "<"), ("greater", ">"), ("partialdiff", "∂"),
                                     ("star", "⋆"))]
    + [("cmsy10", n, c) for n, c in (("minus", "−"), ("periodcentered", "·"), ("multiply", "×"),
                                     ("asteriskmath", "∗"), ("arrowright", "→"), ("arrowleft", "←"),
                                     ("braceleft", "{"), ("braceright", "}"), ("angbracketleft", "⟨"),
                                     ("angbracketright", "⟩"), ("lessequal", "≤"), ("greaterequal", "≥"),
                                     ("infinity", "∞"), ("bar", "|"), ("element", "∈"), ("similar", "∼"),
                                     ("plusminus", "±"), ("union", "∪"), ("intersection", "∩"),
                                     ("propersubset", "⊂"), ("reflexsubset", "⊆"), ("prime", "′"),
                                     ("equivalence", "≡"), ("mapsto", "↦"), ("negationslash", "/"))]
    + [("cmex10", n + z, c) for n, c in (("parenleft", "("), ("parenright", ")"), ("bracketleft", "["),
                                         ("bracketright", "]"), ("braceleft", "{"), ("braceright", "}"))
       for z in ("big", "Big", "bigg")]
    + [("cmex10", "summationtext", "∑"), ("cmex10", "integraltext", "∫"), ("cmex10", "producttext", "∏")])
#: a wildcard pair is another symbol where a candidate of another character is nearer the page glyph's shape than its
#: partner and every candidate of the partner's character, by this much (per mille). lib:2e7715ad935a p202, the old
#: reading against its plants (= -> +, + -> =, ( ) -> [ ]): the 54 planted pairs from 247 (most over 600); the right
#: pairs at most 114 (the script-size alpha nearer Computer Modern's a by 49 to 70, an MT2 = nearer the centred dot by
#: 87). An absolute distance cannot tell: there the right MT2 glyphs read up to 500 against their mathptmx partners
#: (MT2's italic g, s, f) and planted [ for ( from 24 (grids of 24, 32 and 48 cells, XOR or one cell's tolerance)
MARGIN = 150
#: characters drawn alike but for their size, which the shape (each glyph scaled to its own box) cannot tell: one
#: identity to it (p202: the script s nearer Computer Modern's S by up to 107)
TWINS = [set("cC"), set("oO0"), set("sS"), set("uU"), set("vV"), set("wW"), set("xX"), set("zZ")]


def alike(a: str, b: str) -> bool:
    """one character to the shape: the same, or TWINS"""
    return a == b or any(a in t and b in t for t in TWINS)


def wild_shape(r: tuple, near, tb: str) -> int:
    """how much nearer (per mille) the page glyph of a wildcard pair is to a candidate of another character than to
    its partner (r: the pair's glyph-job result, shape at 5) or a candidate of the partner's character tb (`alike`);
    0 where there is nothing to compare"""
    right = ([r[5]] if len(r) >= 6 and r[5] >= 0 else []) + [d for ch, d in near if alike(ch, tb)]
    wrong = [d for ch, d in near if not alike(ch, tb)]
    return max(0, min(right) - min(wrong)) if right and wrong else 0


def wild_word(r: tuple, near, t: str, tb: str) -> str:
    """what the shape says of a wildcard pair of two characters below MARGIN, where the page's text layer is the second
    witness: "glyph" where the candidate nearest to the page glyph, nearer than the partner, is the page's own character
    (lib:2e7715ad935a p202: a planted 8 for the page's 5, 528 from it against the 5's 405, MARGIN 150 not reached, was no
    finding); "undecided" where it is a third character; "" where the partner is nearest (the layer's D over a =)"""
    if one_drawing(t, tb) or not near:
        return ""
    own = [d for ch, d in near if alike(ch, aligned(t))]
    if not wild_shape(r, near, tb):              # the partner is nearest: by MARGIN over the page's own character, or not
        mine = [d for ch, d in near if alike(ch, aligned(tb))] + ([r[5]] if len(r) >= 6 and r[5] >= 0 else [])
        # a partner with neither a character nor a shape of its own (the foot of TeX's \\mapsto): no witness at all
        # (lib:2e7715ad935a p202: two such feet passed as right)
        return "undecided" if not mine or own and min(own) - min(mine) < MARGIN else ""
    return "glyph" if own and min(own) == min(d for _, d in near) else "undecided"


def stand_in_tells(r: tuple, near, t: str, tb: str, fa: str) -> int:
    """in a face TeX cannot set, a pair of two characters whose page character its glyph name does not confirm: the
    stand-in's glyph of the PAGE's character, drawn where the reading's was (("stand", its solid) in `near`), against
    the reading's, both on the page's ink. 1 where it meets the ink with at most half the reading glyph's solid, and
    THRESHOLD fewer: the page's character is the page's and the reading's another (lib_1d64dbbf9e45 p4: a planted
    1422 -> l422 in TimesNewRomanPSMT, solid 166, counted as nothing: the stand-in's ink says nothing by itself, its
    same-character pairs reach solid 291 at p99 on the 157 sets, but its 1 against its l does). -1 the other way round:
    the reading's glyph is the page's and the page's text layer is wrong (lib:2e7715ad935a p202 says D for its =). 0: the
    shape does not tell"""
    a, b = html.unescape(t), html.unescape(tb)
    if a == b or not unsettable(fa) or same_letter(t, tb, "", ""):
        return 0
    alt = min((d for ch, d in near if ch == "stand"), default=None)
    clear = lambda x, y: x * 2 <= y and y - x >= THRESHOLD
    return 0 if alt is None else 1 if clear(alt, r[1]) else -1 if clear(r[1], alt) else 0


class CandidateFonts:
    """the TeX tree's Type 1 programs of CANDIDATES, as font ids after `base` for `inkcmp glyphs`"""
    def __init__(self, base: int):
        names = sorted({f for f, _, _ in CANDIDATES})
        paths = kpse.which(*[n + ".pfb" for n in names]).split()
        self.by = {os.path.basename(pth)[:-4]: base + i for i, pth in enumerate(paths)}
        self.base = base
        self.files = {base + i: pth for i, pth in enumerate(paths)}

    def ids(self):
        return dict(self.files)

    def add(self, path: str) -> int:
        """the id of a further Type 1 program (`stand_in_tells`: the full TeX-tree program of the reading's font,
        whose subset may lack the page's character), added once"""
        if path not in self.by:
            self.by[path] = max(list(self.files) + [self.base - 1]) + 1
            self.files[self.by[path]] = path
        return self.by[path]


def mathtime_scripts(ac: list, T: float) -> list:
    """on a MathTime page, the glyphs at 0.35 to 0.95 of the body size T that lie within T/2 of a MathTime glyph: its
    formulas' scripts, which MathTime sets in Times as often as in MTMI (board 113 lib:3fe71b4ef018 p328: the
    superscript 2s and the subscript e of alpha_e in Times at 6.974 bp, beside MTMI rho and alpha), and not the
    page's running head or footnotes at 8.468 bp, which no MathTime glyph is near"""
    mt = [c for c in ac if re.search(MATHTIME, c[7])]
    if not mt:
        return []
    h = T / 2
    grid = collections.defaultdict(list)
    for c in mt:
        for gy in range(int((c[4] - h) // T), int((c[6] + h) // T) + 1):
            grid[gy].append(c)
    out = []
    for c in ac:
        if not 0.35 * T <= c[8] < 0.95 * T or re.search(MATHTIME, c[7]):
            continue
        if any(m[3] - h <= c[5] and c[3] <= m[5] + h and m[4] - h <= c[6] and c[4] <= m[6] + h
               for m in grid.get(int(c[4] // T), ())):
            out.append(c)
    return out


def otf_designs(t: float, s1: float, s2: float) -> str:
    """the maths fonts of an OpenType maths page (OTFMATH), as it draws them: Latin Modern, which is Computer Modern's
    design, in three designs each scaled to the page's size for its style -- the text style the 10 pt design, the script
    style (ssty 1) the 7 pt, the scriptscript style (ssty 2) the 5 pt, for its letters, digits and symbols; its
    punctuation the 10 pt in every style -- where CM's optical sizes pick another design for each size (held-out Chats-5 p6: its 32 script n's at 9.2 pt, LatinModernMath's script alternate, against CMMI9;
    with unicode-math's faces read (`math_italic`), MathPix .1114 -> .0759 on that page)"""
    c1, c2 = round((s2 + s1) / 2, 2), round((s1 + t) / 2, 2)
    sh = lambda f5, f7, f10: "<-%s> %s <%s-%s> %s <%s-> %s" % (c1, f5, c1, c2, f7, c2, f10)
    # its punctuation has no script designs, its digits do: = + ( ) [ ] / : ; ! ? are the 10 pt scaled in every style
    # (outside Chats-5 p7: \sum_{k=1}'s = and a \frac's ( ) at 9.2 pt drawn in LMRoman7, glyph findings in every
    # column; at 400 dpi script = and + are 1 px from LMRoman10 scaled and 116 and 47 px from LMRoman7; its script
    # digits drawn in LMRoman10 were 32 glyph findings)
    punct = "".join("\\mathcode`%s=\\numexpr\"%d000+\\syminkotfpunct*256+%d\\relax" % (c, k, ord(c))
                    for c, k in (("=", 3), ("+", 2), ("(", 4), (")", 5), ("[", 4), ("]", 5), ("/", 0), (":", 3),
                                 (";", 6), ("!", 5), ("?", 5)))
    return (r"\DeclareFontFamily{OT1}{lmfr}{}\DeclareFontShape{OT1}{lmfr}{m}{n}{%s}{}" % sh("rm-lmr5", "rm-lmr7", "rm-lmr10")
            + r"\DeclareFontFamily{OT1}{lmfrten}{}\DeclareFontShape{OT1}{lmfrten}{m}{n}{<-> rm-lmr10}{}"
            + r"\DeclareSymbolFont{inkotfpunct}{OT1}{lmfrten}{m}{n}" + punct
            + r"\DeclareFontFamily{OML}{lmfm}{\skewchar\font127 }\DeclareFontShape{OML}{lmfm}{m}{it}{%s}{}"
            % sh("lmmi5", "lmmi7", "lmmi10")
            + r"\DeclareFontFamily{OMS}{lmfs}{\skewchar\font48 }\DeclareFontShape{OMS}{lmfs}{m}{n}{%s}{}"
            % sh("lmsy5", "lmsy7", "lmsy10")
            + r"\DeclareFontFamily{OMX}{lmfx}{}\DeclareFontShape{OMX}{lmfx}{m}{n}{<-> lmex10}{}"
            + r"\DeclareSymbolFont{operators}{OT1}{lmfr}{m}{n}\DeclareSymbolFont{letters}{OML}{lmfm}{m}{it}"
            + r"\DeclareSymbolFont{symbols}{OMS}{lmfs}{m}{n}\DeclareSymbolFont{largesymbols}{OMX}{lmfx}{m}{n}")


#: LaTeX's own \\DeclareMathSizes (fontmath.ltx): body, script, scriptscript, pt
LATEX_MATH_SIZES = [(5, 5, 5), (6, 5, 5), (7, 5, 5), (8, 6, 5), (9, 6, 5), (10, 7, 5), (10.95, 8, 6), (12, 8, 6),
                    (14.4, 10, 7), (17.28, 12, 10), (20.74, 14.4, 12), (24.88, 20.74, 14.4)]
#: newtxmath's own \DeclareMathSizes (newtxmath.sty), script -> scriptscript, pt: a version's 9 pt took its 10 pt
#: row (arxiv.1911.08378 p3 and 2006.07859 p3, 9 pt newtx-Libertine: scripts 7.27 bp and scriptscripts 5.48), and
#: an undeclared size takes its \defaultscriptscriptratio, .55
NEWTX_SCRIPTSCRIPT = {5.5: 5.5, 6: 5.5, 6.6: 5.5, 7.3: 5.5, 8: 6.1, 8.8: 6.6, 10.5: 7.9, 12.5: 9.4, 16.1: 11.4,
                      18.2: 13.7}
#: newtxmath's maths letters: Times-like NewTXMI, its libertine option's LinLibertineI 5 7 (older) and LibertineMathMI
NEWTX_LETTERS = r"(?:LinLibertineI|LibertineMathMI)\d*$|NewTXMI|ntxmi"


def legacy_sizes(ac: list, declared: str) -> str:
    """an older newtxmath[libertine] page (LEGACY_ITALIC): its maths sizes as its designs state them, declared for the
    size of its maths lines, those of its body italic LinLibertineI. The script size is the size of its 7 pt design's
    glyphs, the scriptscript its 5's (else 0.75 of the script: the older package's 9/7.3/5.5). Today's newtxmath sets
    9 pt scripts at 6.6 pt, and `math_sizes` declares the page's own for its commonest size only, from five letters:
    eqlists T1 t-ada1732f43f3ec89 arxiv.2006.07859 p1, t-1a0af95c2d7b04e0 1705.09391 p14 (2 LinLibertineI7 at 7.273 bp
    in 8.966 bp maths, nothing declared) and t-117207698ab22a31 1709.03544 p3 (declared for its 8 pt text only): the
    script letters set in LibertineMathMI7 at 6.58 bp, glyph findings once 7ae9fde read them as maths. A size
    `declared` already names is kept"""
    by = collections.defaultdict(collections.Counter)
    for c in ac:
        m = re.fullmatch(r"LinLibertineI(\d*)", c[7].split("+")[-1])
        if m and c[8] > 0:
            by[m.group(1)][round(c[8], 3)] += 1
    if not by[""] or not by["7"]:
        return ""
    body = by[""].most_common(1)[0][0]
    s1 = by["7"].most_common(1)[0][0]
    s2 = by["5"].most_common(1)[0][0] if by["5"] else 0.75 * s1
    if not 0.62 * body <= s1 < 0.95 * body or not s2 < s1:
        return ""
    pt = lambda z: round(z * 72.27 / 72, 2)
    names = sorted({"%.4f" % set_size(round(c[8], 4)) for c in ac
                    if re.fullmatch(r"LinLibertineI", c[7].split("+")[-1]) and round(c[8], 3) == body})
    return "".join("\\DeclareMathSizes{%s}{%s}{%g}{%g}" % (z, z, pt(s1), pt(s2)) for z in names
                   if "\\DeclareMathSizes{%s}" % z not in declared)
#: a font that names its design size (CMMI10, CMSY6, EURM7): Computer Modern's, the AMS's and Euler's
DESIGN = re.compile(r"^(?:CM[A-Z]{1,6}|EU[A-Z]{2,3}|MSAM|MSBM)(\d{1,2})$")


def scaled_design(font: str, size: float) -> bool:
    """a glyph of a design-size font set well below its design (under 0.85 of it): a body font scaled down for a small
    block, not a script font. eqlists unplaced arxiv.2103.01507 p288: 33 maths letters in CMMI10 at 7.47 bp
    outvoted the 25 real scripts in CMMI7 at 6.97, 7.5 pt scripts were declared, and every superscript n and 1 of
    X^{n-1} was flagged. Euler's own size map (amsfonts' ueur.fd) takes eurm10 from 8 pt: there EURM10 at 8 pt is a
    script design, not a scaled body (arxiv.1407.4737 p18: 40 EURM10 scripts at 7.97 bp were left out beside 34 EURM7
    at 6.97, 7 pt scripts were declared, and its b^0 .. b^4 digits flagged), so Euler's limit is 0.78"""
    name = (font or "").split("+")[-1]
    m = DESIGN.match(name)
    return bool(m) and size < (0.78 if name.startswith("EU") else 0.85) * int(m[1])


#: faces whose maths digits a package draws scaled, not at the script size: mathpazo's Palatino (`math_sizes`)
DIGIT_SCALED = r"Palladio|Palatino|pplr"


#: each control sequence in turn, so that the second backslash of a \\ starts none: "\\end{aligned}" closes nothing
ROW_ENV = re.compile(r"\\(?:(begin|end)\{([A-Za-z]+\*?)\}|.)", re.S)
ROWS_INNER, ROWS_DISPLAY = ("aligned", "gathered", "split"), ("align", "align*", "gather", "gather*")
#: the signs a display's rows are aligned at: one stands on every row's own baseline, not on a fraction's
RELATION = set("=<>\u2264\u2265\u2248\u2261\u223c\u2243\u2245\u2192\u2208\u2282\u2286\u21d2\u21d4\u2260\u226a\u226b\u221d")


def display_rows(t: str):
    """(the environment, where its body starts and ends, its rows' \\\\ as (start, end, their [skip] in pt or None))
    of a reading whose one row environment holds no other; None elsewhere. A nested one is left as it is: an array's
    rows have \\baselineskip 0, and \\inkpitch's \\lineskiplimit would print them over each other"""
    ms = [m for m in ROW_ENV.finditer(t) if m[1]]
    if len(ms) != 2 or ms[0][1] != "begin" or ms[1][1] != "end" or ms[0][2] != ms[1][2]:
        return None
    if ms[0][2] not in ROWS_INNER + ROWS_DISPLAY or re.search(r"\\(?:intertext|shortintertext|hline|substack)\b", t):
        return None
    cuts, depth, i, end = [], 0, ms[0].end(), ms[1].start()
    while i < end:
        if t.startswith("\\\\", i):
            m = re.compile(r"\\\\\*?(?:\s*\[\s*(-?[\d.]+)\s*([a-z]+)\s*\])?").match(t, i, end)
            if depth == 0:
                cuts.append((i, m.end()))
            i = m.end()
        else:
            depth += {"{": 1, "}": -1}.get(t[i], 0)
            i += 2 if t[i] == "\\" else 1
    if cuts and not t[cuts[-1][1]:end].strip():      # a last row's \\ starts no row
        cuts.pop()
    return (ms[0][2], ms[0].start(), ms[1].end(), cuts) if cuts else None


def row_baselines(cs: list, n: int, size: float):
    """the page's n row baselines (bp, top to bottom) under a display's glyphs `cs`, or None where they cannot be told:
    the baselines of its full-size relation signs, else of all its full-size glyphs, where there are exactly n. A
    display fraction's numerator and denominator have baselines of their own, so the signs are asked first"""
    full = [c for c in cs if c[8] >= 0.95 * size]
    for pool in ([c for c in full if html.unescape(c[0]) in RELATION], full):
        ys = []
        for y in sorted(c[2] for c in pool):
            if not ys or y - ys[-1][-1] > 0.15 * size:
                ys.append([y])
            else:
                ys[-1].append(y)
        if len(ys) == n:
            ys = [statistics.median(y) for y in ys]
            if all(0.8 * size <= q - p <= 8 * size for p, q in zip(ys, ys[1:])):
                return ys
    return None


def tag_on_page(cs: list) -> bool:
    """whether a display's glyphs on the page end in its number: the rightmost is a ), and the glyphs back to its ( on
    that baseline stand 0.8 em or more clear of the formula there. A region that leaves the number out gives no width
    to set it at"""
    if not cs:
        return False
    last = max(cs, key=lambda c: c[5])
    if html.unescape(last[0]) != ")":
        return False
    row = sorted((c for c in cs if abs(c[2] - last[2]) < 0.15 * last[8]), key=lambda c: c[1], reverse=True)
    k = next((k for k, c in enumerate(row) if html.unescape(c[0]) == "("), None)
    if k is None:
        return False
    return all(row[k][3] - c[5] >= 0.8 * last[8] for c in row[k + 1:])


#: a reading's \textwidth is the page's (`page_text_width`): the snippet's is the judge's own, and a
#: \resizebox{\textwidth}{!}{...} was set to it (outside arxiv.1910.05241 p26: 7 rectangles rendered at 5.5 times the
#: page's size). \linewidth and \columnwidth are a column's and are left alone
TEXTWIDTH = re.compile(r"\\textwidth(?![A-Za-z])")
#: a reading's own scaled box: its glyphs print at the box's scale, not at the line's size
SCALED_BOX = re.compile(r"\\(?:resizebox|scalebox)\*?\s*\{")


def letter_size(ac: list, default: float, t3: set | None = None) -> float:
    """the page's text size, bp: its letters' commonest size, `default` with none. Not every glyph's: a page of
    scaled boxes prints most of its glyphs at their scale (outside arxiv.1910.05241 p26: seven \\resizebox matrices
    of digits, 3035 glyphs at 5.54 bp, its 252 letters at 10.91; a line set at 5.54 was scaled once more, to 3.1)"""
    got = collections.Counter(round(c[8], 4) for c in ac if c[8] > 0 and c[0].isalpha()
                              and not nameless(c[7], t3))
    return got.most_common(1)[0][0] if got else default


def page_text_width(ac: list) -> float:
    """the page's text width, bp: from the 1st percentile of its glyphs' left edges to the 99th of their right edges,
    so that a page number or a stray mark in the margin does not widen it; 0.0 for a page with no glyphs"""
    if not ac:
        return 0.0
    x0, x1 = sorted(c[3] for c in ac), sorted(c[5] for c in ac)
    return x1[min(len(x1) - 1, int(0.99 * len(x1)))] - x0[int(0.01 * len(x0))]


def page_geometry(t: str, cs: list, size: float, width: float) -> str:
    """a display's text set at the page's own geometry: its rows at the page's pitch, its \\tag at the region's right
    edge (`width`, bp). TeX's own pitch and the snippet's 60 cm are the judge's, not the reading's: a right \\tag at
    x 5769 stretched the line's extent threefold and left six of the formula's glyphs unpaired (board
    lib:3fe71b4ef018 p328, its two rows joined in an align*), and rows 15.1 pt apart for the page's 18.3 misplaced a
    right 4 (held-out lib:b5bb54d3f554 p163). `cs`: the page's glyphs in the region; `size`: the line's, bp"""
    pt = lambda z: "%.3fpt" % (z * 72.27 / 72)
    got = display_rows(t)
    ys = row_baselines(cs, len(got[3]) + 1, size) if got else None
    if ys:
        env, start, end, cuts = got
        steps = [q - p for p, q in zip(ys, ys[1:])]
        least = min(steps)
        body, at = "", start
        for (i, j), d in zip(cuts, steps):
            body += t[at:i] + "\\\\" + ("[%s]" % pt(d - least) if d - least > 0.005 else "[0pt]")
            at = j
        body += t[at:end]
        body = "{\\inkpitch{%s}%s}" % (pt(least), body)   # in a group of its own: $$ appends its box before its own
        t = t[:start] + body + t[end:]
    if "\\tag" in t and tag_on_page(cs):
        t = "{\\inktagged{%s}%s}" % (pt(width), t)
    return t


#: the fewest glyphs of the page's maths fonts other than CMMI (CMSY, CMEX, ...) at the raised size that make maths above
#: the text (`maths_over_text`): the least such page measured held 4 (arxiv.1906.03304 p7), a figure's letters 0
MATHS_OVER_OTHERS = 3


def maths_over_text(ac: list):
    """(the text size, bp as printed; the maths size) on a page whose CM maths letters stand 2 to 15% above its text,
    as \\DeclareMathSizes{9.5}{10}{7}{5} sets them (arxiv.2202.09464v1, arxiv.1906.03304: Palladio text at 9.5 bp,
    CMMI10 at 9.963; its \\textbf{S} in maths, set with its line at 10 pt, flagged at xor 170); None elsewhere"""
    body = collections.Counter(round(c[8], 3) for c in ac if c[8] > 0)
    if not body:
        return None
    T = body.most_common(1)[0][0]
    cm = [round(c[8], 3) for c in ac if re.match(r"CMMI\d", c[7].split("+")[-1])]
    hi = collections.Counter(z for z in cm if 1.02 * T < z <= 1.15 * T)
    at = sum(1 for z in cm if abs(z / T - 1) <= 0.02)
    if sum(hi.values()) < 20 or sum(hi.values()) <= 2 * at:
        return None
    # ... and the page's other maths fonts with them: raised letters alone are a figure's (outside arxiv.2104.05122 p11:
    # a card picture's A, K, Q, J in CMMI12 at 11.36 bp beside CMR12 and Dingbats, no CMSY there; its 9.96 bp lines
    # were set at 11.36, ratio 1.14). Of 468 outside pages it fired on 8: the 6 raised ones held 16 to 72 such glyphs,
    # the reference pages arxiv.1906.03304 4 to 34
    H = hi.most_common(1)[0][0]
    if sum(1 for c in ac if round(c[8], 3) == H and re.search(MATHFONT, c[7])
           and not re.match(r"CMMI\d", c[7].split("+")[-1])) < MATHS_OVER_OTHERS:
        return None
    exact = collections.Counter(c[8] for c in ac if round(c[8], 3) == T)
    return exact.most_common(1)[0][0], hi.most_common(1)[0][0]


#: a word processor's superscript is smaller than TeX's: 9.0 bp under 15 (held-out lib:a66626da9d06 p197, Times New Roman,
#: its footnote marks 20, 21, 22). LaTeX set them at 10.5, and drawn by the page's own program each was a glyph finding.
#: Only there: in another face the size decides nothing (the digits are unmeasurable), and 0.5 is a mark's, no script's
OWN_LEAST = 0.55


def otf_maths(ac: list):
    """(text size, maths size) as the line is set, on a page whose formulas are an OpenType maths font's (the maths
    size the text size where the two are within OTFMATH_SCALED); None on any other page"""
    # the text size from the text's glyphs: a page of displays has more maths glyphs at one size than text glyphs at
    # any one of its sizes (outside Chats-5 p7: 292 LatinModernMath at 13.14 bp over DejaVuSerif's 255 at 10.8 and
    # 252 at 10.91; the maths size read as the text size, set in CM's optical sizes, k flagged 28 of 28)
    body = collections.Counter(round(c[8], 3) for c in ac if c[8] > 0 and not found(OTFMATH, c[7]))
    if not body:
        return None
    T = body.most_common(1)[0][0]
    t = set_size(collections.Counter(c[8] for c in ac if round(c[8], 3) == T).most_common(1)[0][0])
    # the ratio over the text's median size near the commonest: DejaVuSerif's glyphs read 10.8 to 11.02 bp under one
    # 10.95 pt (p7: 13.32 pt over the commonest 10.8 where the page sets 13.14)
    near = sorted(z for z, n in body.items() for _ in range(n) if abs(z / T - 1) < 0.03)
    T = near[len(near) // 2]
    otf = collections.Counter(round(c[8], 3) for c in ac if c[8] > 0 and found(OTFMATH, c[7]))
    classic = sum(1 for c in ac if found(MATHLETTER, c[7].split("+")[-1]))
    if not otf or sum(otf.values()) < 5 or sum(otf.values()) <= classic:
        return None
    M = otf.most_common(1)[0][0]
    return (t, round(t * M / T, 2) if abs(M / T - 1) > OTFMATH_SCALED else t)   # the page's ratio over the set size


#: the fewest raised or lowered glyphs of one size that make a line size's own script size (`line_math_sizes`): on
#: eqlists' S kind (400 rectangles, 2 per document, 90 with 12 or more scripts), the commonest of 3 votes agreed with
#: the commonest of all within 1 % in 0.953 of draws, of 5 in 0.969, of 10 in 0.987
LINE_SCRIPT_VOTES = 5

#: a script's baseline stands off its base's by at least TeX's least subscript drop, 0.15 of the size (cmsy's and
#: mathptmx's sub1: 1.494 bp under a 9.96 bp x); a smaller glyph beside the line stands on it. Half way between is 0.1
#: (0.15 itself missed mathptmx's subscripts by 0.0004)
SCRIPT_SHIFT = 0.1
#: and by less than TeX's largest shift of a smaller glyph, a fraction's numerator (num1, 0.677): a smaller text
#: line below that the line's region takes in stands a line, 1.2, off (lib:f5aefb01ab08 p1's 9 pt hint under 11 pt)
SCRIPT_SHIFT_MAX = 0.7

#: the script sizes over their sizes that LaTeX's own table (6 pt and up: 8 at 12 pt is the least, 5 at 6 pt the
#: most) and the maths packages' default ratios (mathptmx .74, newtxmath .73, mathpazo .76) give: a vote outside them
#: is no script size (BH1 p113: 10.73 at 12.30, raised digits of a text size; lib:025faeafae2f p153: 6.51 at 11.32)
SCRIPT_RATIO_RANGE = (8 / 12, 5 / 6)
#: the least of them on a page that declares no maths sizes, a page TeX did not set (Word's MathType: its default
#: script size is 58 % of the text's; heldout lib:2ffb2566c9f4 p78, scripts at 0.58 set at mathptmx's 0.74)
UNDECLARED_SCRIPT_MIN = 0.58


#: the scriptscript size over the script size each maths package sets where nothing declares it (its
#: \\defaultscriptscriptratio over its \\defaultscriptratio): mathptmx .6/.74, newtxmath .55/.73, mathpazo .6/.76,
#: LaTeX .5/.7
SCRIPTSCRIPT_OVER_SCRIPT = (("mathptmx", 0.6 / 0.74), ("newtxmath", 0.55 / 0.73), ("mathpazo", 0.6 / 0.76))

#: the script size over its size each maths package sets where nothing declares it (\\defaultscriptratio)
SCRIPT_RATIO = (("mathptmx", 0.74), ("newtxmath", 0.73), ("mathpazo", 0.76))

#: the script and scriptscript sizes TeX sets at each size of its table: LaTeX's (fontmath.ltx), mathptmx's and
#: mathpazo's own (newtxmath's rows change the text size too and are left to its ratio)
SIZE_TABLES = (
    ("mathptmx", {5: (5, 5), 6: (5, 5), 7: (5, 5), 8: (6, 5), 9: (7, 5), 10: (7.4, 6), 10.95: (8, 6), 12: (9, 7),
                  14.4: (10.95, 8), 17.28: (12, 10), 20.74: (14.4, 12), 24.88: (17.28, 14.4)}),
    ("mathpazo", {5: (5, 5), 6: (5, 5), 7: (5, 5), 8: (6, 5), 9: (7, 5), 10: (7.6, 6), 10.95: (8, 6), 12: (9, 7),
                  14.4: (10, 8), 17.28: (12, 10), 20.74: (14.4, 12), 24.88: (20.74, 14.4)}),
    ("", {5: (5, 5), 6: (5, 5), 7: (5, 5), 8: (6, 5), 9: (6, 5), 10: (7, 5), 10.95: (8, 6), 12: (8, 6), 14.4: (10, 7),
          17.28: (12, 10), 20.74: (14.4, 12), 24.88: (20.74, 17.28)}))


def tex_script_sizes(z: float, pre: str) -> tuple:
    """the script and scriptscript sizes TeX sets at size `z` (pt) under the page's preamble `pre`: its table's row
    where `z` is one of the table's sizes (within SNAP), else its default ratios"""
    pk = next((k for k, _ in SIZE_TABLES if k and k in (pre or "")), "")
    near = min(STANDARD_PT, key=lambda t: abs(z / t - 1))
    if abs(z / near - 1) <= SNAP and not ("newtxmath" in (pre or "") and not pk):
        return dict(SIZE_TABLES)[pk][near]
    r1 = next((r for k, r in SCRIPT_RATIO if k in (pre or "")), 0.7)
    r2 = next((r * r1 for k, r in SCRIPTSCRIPT_OVER_SCRIPT if k in (pre or "")), 0.5)
    return z * r1, z * r2


#: a font name that carries its design size (CMSS8, MnSymbol6, LMRoman7-Regular): a family of discrete sizes
DESIGN_SIZE = re.compile(r"[A-Za-z](\d{1,2})(?:-[A-Za-z]+)?$")


def at_design_size(c: tuple) -> bool:
    """a glyph set at the design size its font's name carries: TeX takes the nearest such font for a size no font has,
    so the glyph's size says which fonts exist, not which size was asked for (arxiv.2002.06055 p77: mathpazo's 7.6 pt
    scripts, Palladio's X at 7.572 bp, beside \\mathsf's cmss at 8 pt, CMSS8 at 7.97 bp, which outvoted them 8 to 2)"""
    m = DESIGN_SIZE.search(PREFIX.sub("", (c[7] or "").split("+")[-1]))
    return bool(m) and abs(c[8] * 72.27 / 72 / int(m[1]) - 1) < 0.01


#: a script of a script set at the script size itself: the page's scriptscript size is its script size (held-out
#: lib:b5bb54d3f554 p163, MathTime: \\tfrac{1}{k^2}'s 2 at 5.98 bp beside its k at 5.98 in 9 pt rows, no glyph under
#: 6 on the page; set at LaTeX's 5, 3 glyph findings and their fraction rules). From this many on a line size
NESTED_AT_SCRIPT = 3


def nested_at_script(cs: list, s1: float) -> int:
    """script glyphs at the script size `s1` that stand right of another such glyph, by under a size, with their
    baseline a script's shift off it: k^2 in a fraction's denominator. Not x_i^2, whose two scripts share one place"""
    at = [c for c in cs if abs(c[8] / s1 - 1) < 0.03]
    n = 0
    for c in at:
        if any(0.3 * d[8] < c[1] - d[1] < 1.2 * d[8] and SCRIPT_SHIFT * d[8] < abs(c[2] - d[2]) < SCRIPT_SHIFT_MAX * d[8]
               for d in at if d is not c):
            n += 1
    return n


#: on a page set in its own programs (`line_math_sizes`' tex_table False): how far a line size's script ratio may lie
#: from the page's own declared one
OWN_RATIO_TOL = 0.02


def line_sizes_table(fam: str, own_fams: dict, declared: str):
    """how `line_math_sizes` is asked on a page: True with LaTeX's table on a page a family sets; False on a page set in
    its own programs (FONT_UNMAPPED, admitted: own_fams) whose maths sizes are declared, its own ratio the measure
    (outside fncom-16-1078150 p5, 2026-12-20); None not at all, a stand-in page's or one with no own sizes"""
    if fam != "unmapped":
        return True
    return False if own_fams and declared else None


def line_math_sizes(lines: list, glyphs: list, sizes: list, declared: str, pre: str = "", tex_table: bool = True) -> str:
    """\\DeclareMathSizes for each formula line size neither the page's own (`declared`, `math_sizes`) nor LaTeX's
    table (STANDARD_PT, within SNAP) names -- or any size, where the page declares none (1b: a page TeX did not set,
    or whose maths sizes nothing votes for; heldout lib:4333fb33b38b p51 scripts at 0.70 under mathptmx's 0.74,
    lib:2ffb2566c9f4 p78 at MathType's 0.58) -- from
    the scripts of that size's lines on the page: glyphs at 0.4 to 0.92 of the line size whose baseline stands more
    than SCRIPT_SHIFT of it off the nearest glyph of the line size within 2 of it (a script, not a smaller text
    beside it).
    The commonest such size is the script size where it has LINE_SCRIPT_VOTES; the commonest below 0.9 of it, from 3,
    the scriptscript size, else the page's own scriptscript share of its script size (`declared`), else its maths
    package's (`pre`, SCRIPTSCRIPT_OVER_SCRIPT; LaTeX's 5/7 set a MathTime page's k^2 at 0.71 of its 1/k, 0.81 on
    the page: lib:b5bb54d3f554 p163, its 2 a new finding). A display the author scaled (\\scalebox{.88}: an 11 pt page's
    scripts at 0.731 of a display at 9.6 bp, set at LaTeX's 0.70; eqlists' S kind arxiv.2010.00989 p5) and a table
    set smaller keep their own sizes' scripts; a line size that took LaTeX's or its package's sizes before, with too
    few scripts to tell, still does. The page-wide ratio was tried and failed: a scaled table's scripts are not
    at its page's body ratio (2024.emnlp-main.153 p6, 15 more findings), nor every size at a page's 0.637
    (lib:cf848287cc59 p282, 28 more). `tex_table` False: a page set in its own programs, which LaTeX did not set, and
    whose sizes LaTeX's table does not name (outside fncom-16-1078150 p5: an 8 pt display's scripts at 6.77 bp, 0.85 as
    under its 9 pt body, set at LaTeX's 6)"""
    named = set(re.findall(r"\\DeclareMathSizes\{([\d.]+)\}", declared or ""))
    named_any = bool(named)
    votes = collections.defaultdict(collections.Counter)
    for ln, cs, sz in zip(lines, glyphs, sizes):
        if not cs or not sz or not is_formula(ln):
            continue
        z = "%.4f" % set_size(sz)
        if z in named or tex_table and named_any and min(abs(float(z) / t - 1) for t in STANDARD_PT) <= SNAP:
            continue                               # a size LaTeX's table names keeps its row (0864 p4's 9 pt), on
                                                   # a page whose own sizes are declared (`math_sizes`)
        body = [c for c in cs if abs(c[8] / sz - 1) < 0.03]
        rows = collections.Counter(round(c[2] / (0.05 * sz)) for c in body)
        if 2 * sum(1 for c in body if rows[round(c[2] / (0.05 * sz))] == 1) >= len(body):
            continue                               # its base glyphs share no baseline: a turned line (0864 p4)
        for c in cs:
            if not 0.4 < c[8] / sz < 0.92 or at_design_size(c):
                continue
            near = [d for d in body if abs(d[1] - c[1]) < 2 * sz]
            off = abs(min(near, key=lambda d: abs(d[1] - c[1]))[2] - c[2]) if near else 0
            if SCRIPT_SHIFT * sz < off < SCRIPT_SHIFT_MAX * sz:
                votes[z][round(c[8], 2)] += 1
    pt = lambda v: round(v * 72.27 / 72, 2)
    own = re.search(r"\\DeclareMathSizes\{[\d.]+\}\{[\d.]+\}\{([\d.]+)\}\{([\d.]+)\}", declared or "")
    out = []
    for z, v in sorted(votes.items()):
        s1, n1 = v.most_common(1)[0]
        t1, t2 = tex_script_sizes(float(z), pre)
        lo, hi = SCRIPT_RATIO_RANGE if named_any else (UNDECLARED_SCRIPT_MIN, SCRIPT_RATIO_RANGE[1])
        if not tex_table and own:                    # no LaTeX ratio: the page's own (fncom's 0.85 under 9 pt and 8)
            r = float(own[1]) / float(re.search(r"\\DeclareMathSizes\{([\d.]+)\}", declared)[1])
            lo, hi = r - OWN_RATIO_TOL, r + OWN_RATIO_TOL
        if n1 < LINE_SCRIPT_VOTES or not lo - 0.005 <= pt(s1) / float(z) <= hi + 0.005 \
                or abs(pt(s1) / t1 - 1) < 0.01:   # what TeX sets anyway (`tex_script_sizes`): a declaration only
            continue                              # moves the group's other lines (lib:5eaca668d00e p12)
        if abs(pt(s1) / t2 - 1) < 0.01:           # TeX's own scriptscript size is no script size: nested scripts
            continue                              # (eqlists-26's T1 records of arxiv.2002.06055 under mathpazo:
                                                  # \phi_{\mathsf{cod}_{F_1}}'s 6 pt outvoted 7.6, or voted alone
                                                  # under tikz-cd's \mathsf{dom}_G, and was declared as 10's script
                                                  # size; 9 of 15 records inexact on 5fd1714)
        share = float(own[2]) / float(own[1]) if own else t2 / t1
        low = collections.Counter({s: n for s, n in v.items() if s < 0.9 * s1}).most_common(1)
        s2 = low[0][0] if low and low[0][1] >= 3 else s1 * share
        out.append("\\DeclareMathSizes{%s}{%s}{%g}{%g}" % (z, z, pt(s1), pt(s2)))
    return "".join(out)


def math_sizes(ac: list, least: float = 0.62) -> str:
    """the page's own maths sizes, as \\DeclareMathSizes for its body size: the commonest maths-letter size between 0.62
    and 0.95 of the body size is its script size, the one below 0.9 of that its scriptscript size (or half the body
    size where the page has none: 5.5 pt under 9 pt is 0.61 of it). A package's sizes change between versions: newtxmath sets 9 pt scripts at 6.6 pt
    today and set them at 7.3 pt in 2018 (board 1805.01788 p3: 25 maths italics in LibertineMathMI7 at 6.575 bp
    against the page's LinLibertineI7 at 7.273, flagged as glyph findings). On a MathTime page (which mathptmx stands
    in for, always at 7.4 and 6 pt under 10) the script glyphs beside its maths fonts vote too (`mathtime_scripts`).
    "" when the page has too few to tell. `least`: the smallest script the digits' vote takes, as a share of the body
    size (OWN_LEAST on a page set in its own programs).

    The size is written as `compile_lines` writes a line's (%.4f): LaTeX finds a \\DeclareMathSizes by the size's
    name, and `{10}` is not the size of a line set at `\\fontsize{10.0004}` (every 10 pt page whose size does not snap:
    the declaration was there and was never used, board 113 p328's superscripts at mathptmx's 7.4 pt against the
    page's 7)."""
    body = collections.Counter(round(c[8], 3) for c in ac if c[8] > 0)
    if not body:
        return ""
    T = body.most_common(1)[0][0]
    pt = lambda z: round(z * 72.27 / 72, 2)
    exact = collections.Counter(c[8] for c in ac if round(c[8], 3) == T)       # a line is set from its glyphs' own
    t = set_size(exact.most_common(1)[0][0])                                    # size, not from its rounding
    # an OpenType maths font's page may set maths larger than its text (held-out Chats-5 p6, unicode-math:
    # LatinModernMath at 13.19 pt beside DejaVuSerif at 11.02): set at the text size, 433 of its 445 maths glyphs
    # flagged; at the page's own maths size 119 (MathPix 0.2646 -> 0.0795). Its commonest size is the maths size, its
    # scripts at CM's 0.7 and 0.5 of it
    # A page whose formulas are classic TeX maths (CMMI, ...) and whose OpenType maths glyphs are a figure's is not
    # such a page (eqlists 2112.06360 p7: a TikZ figure's TeXGyreBonumMath at 12.3 bp, scaled 3.08; the page's
    # CMMI10 formulas were set in Latin Modern at 12.38 pt, all 62 glyphs flagged, residual 1.0484)
    classic = sum(1 for c in ac if re.search(MATHLETTER, c[7].split("+")[-1]))
    tm = otf_maths(ac)
    if tm and tm[1] != tm[0]:
        m = tm[1]
        # declared for the text size `otf_maths` reads from the text's glyphs, not this function's body size, which
        # is the maths size on a page of displays (outside Chats-5 p7: declared for 13.1867, its 18 text lines at
        # 10.95 set their maths at 10.95 in lmmi10 against the page's 13.14 bp; = 19, 1 15, k 11 findings)
        return ("\\DeclareMathSizes{%.4f}{%g}{%g}{%g}" % (tm[0], m, round(0.7 * m, 2), round(0.5 * m, 2))
                + otf_designs(m, round(0.7 * m, 2), round(0.5 * m, 2)))
    letters = [c for c in ac if re.search(MATHLETTER, c[7].split("+")[-1])]
    scripts = mathtime_scripts(ac, T)
    # a size whose text letters outnumber its maths letters is a footnote's or a small block's, and its maths is
    # set at that block's own text size, not as scripts: held-out 1411.5002 p52's 15 CMMI8 at 7.97 in an 8 pt
    # footnote (357 CMR glyphs at that size) declared 8 pt scripts, and its 23 CMR7 subscripts were set in CMR8
    # (not MathTime's scripts, which it sets in Times beside its maths: lib:55414ef637fe p63's vote went to mathptmx's
    # 7.4 pt when they counted as text, 14 more glyph findings)
    sid = {id(c) for c in scripts}
    # 0.62: an 11 pt page's 7 pt scripts are 0.637 of it (held-out lib:cf848287cc59 p282: below 0.65 nothing was
    # declared, LaTeX's 8 pt set its subscript N, and its top serifs were read as 2 invented rules)
    # a body font scaled down (`scaled_design`) votes only on a page with no script designs of its own: a page
    # reduced as a whole sets its scripts in scaled CMMI12 (held-out lib:5eaca668d00e p12: CMMI12 at 8.24 and 6.94
    # bp, its only scripts; without them 21 more glyph findings)
    own = any(DESIGN.match(c[7].split("+")[-1]) and not scaled_design(c[7], c[8]) and 0.35 * T <= c[8] < 0.95 * T
              for c in letters)
    # a digit is a script's where it sits off the baseline of a larger glyph just before it (s_1, x^2, and a
    # scriptscript digit after its script): a table's digits share their neighbour's size and baseline, and outvoted
    # everything (held-out lib:4035298a0439 p6: 70 Times digits at 9.33 bp declared 9.37 pt scripts; lib:4333fb33b38b
    # p51: 207 Optima at 8.0). A script's run carries it on: the 1 of x^{-1} follows its minus (1705.09391 p8).
    # On a page whose formulas are classic TeX maths, an OpenType maths face's digits are a figure's, as its letters
    # are above (eqlists 2112.06360 p7: 5 raised TeXGyreBonumMath digits at 8.01 bp in a TikZ figure declared 8.05 pt
    # scripts; the page's CMR7 subscripts, 6.97 bp, were set at 8 and flagged, 3 rows 0 -> 0.10-0.15)
    # Each raised glyph keeps its level: 1 off a glyph on its own baseline, 2 off a level-1 script; a run keeps its
    # first glyph's. A digit votes on the size of its level only: a footnote mark at 5.16 bp straight off 9.57 bp text
    # is no scriptscript, nor is e_{12} in a table at 8.1 bp (eqlists 1306.1660 p3: 24 such digits at 5.67 declared
    # 5.69 pt scriptscripts over the page's 4.79, its \theta_{a,b} limits set large, 3 rows 0 -> 0.04-0.09); a script's
    # own scripts are (heldout157 lib:58b03e9a7cdb p263: Times digits at 5.98 bp on 7.37 bp scripts, 6 pt)
    raised, base, seq = {}, {}, [c for c in ac if c[0].strip()]
    for p, c in zip(seq, seq[1:]):
        if not 0 < c[1] - p[1] < 1.5 * p[8]:      # just right of it: the next line's first glyph is not its script
            continue
        near = abs(c[8] / p[8] - 1) < 0.05        # one size: a script only after a script (9.240 bp is 1.052 times
        if near and id(p) not in raised:          # 8.780, which is 4.98 % under it: lib:025faeafae2f p153)
            continue
        if (p[8] > 1.05 * c[8] and 0.1 * p[8] < abs(c[2] - p[2]) < 0.6 * p[8]) or \
                (near and abs(c[2] - p[2]) < 0.1 * c[8]):
            raised[id(c)] = raised[id(p)] if near else raised.get(id(p), 0) + 1
            base[id(c)] = base[id(p)] if near else p     # the glyph it is a script of
    # (a raised glyph is a script, not a block's text: held-out lib:5eaca668d00e p12's E^{Cliff}_{min}, 21 Times letters
    # at 6.97 bp, counted as text and vetoed its 5 Times script digits; mathptmx's 7.4 pt set them, 21 more findings)
    text = collections.Counter(round(c[8], 3) for c in ac if id(c) not in sid and id(c) not in raised
                               and c[0].isalpha() and not re.search(MATHFONT + "|" + MATHLETTER, c[7].split("+")[-1]))
    # a maths letter raised as a script (off a larger glyph just before it, as a digit is) votes first: a small
    # block's base letters are not scripts (arxiv.1911.08378 p3, 9 pt newtx-Libertine: an 8 pt algorithm's 182
    # LinLibertineI7 letters at 7.97 bp declared 8 pt scripts and its LinLibertineI5 scripts at 6.18 the
    # scriptscripts, where the text's 27 raised letters were 7.27 and 5.48). Its size is vetoed by the text only where
    # all its letters are fewer than the text's. Where too few are raised, the unraised letters vote as well: a limit
    # (holim_{i \in I}, \sum_{cls'}) has nothing larger just before it (eqlists T1 arxiv.2210.07763 p5: none of 12
    # LibertineMathMI7 letters raised, nothing declared; 2103.01507 p76: 13 of 40 CMMI7 at 6.97 raised, vetoed by a
    # 7 pt running header's 22 capitals, 6.3 pt declared). Not a scaled body font's, nor a letter with a script of
    # its own: a scaled diagram's (2002.06055 p182, p385: 9 CMMI10 at 7.89 bp, 7 at 9.34 carrying scripts, declared
    # 7.92 and 9.38 pt scripts). A raised letter joins them only where it is raised off the body's size: a smaller
    # block's scripts are its own (eqlists T1 arxiv.1404.2443 p1, 11 pt: a 10 pt abstract's \lfloor n_7 \rfloor, 2
    # CMMI7 raised off CMEX10 at 9.96, and min(n,m)'s 3 CMMI7 declared 7 pt scripts; the body's P^\circ is CMSY8)
    keep = lambda c: not (own and scaled_design(c[7], c[8]))
    bases = {id(b) for b in base.values()}
    allms = collections.Counter(round(c[8], 3) for c in letters if keep(c) and (
        base[id(c)][8] >= 0.95 * T if id(c) in raised else not scaled_design(c[7], c[8]) and id(c) not in bases))
    allms.update(round(c[8], 3) for c in scripts)
    ms = collections.Counter(round(c[8], 3) for c in letters if keep(c) and raised.get(id(c)) == 1)
    ms.update(round(c[8], 3) for c in scripts)
    # (a text face's raised letters are no digits: \textsuperscript's, \text's and an operator name's are raised as
    # well as a script's. They join the digits' vote below only where they agree with it)
    digit = [(raised[id(c)], round(c[8], 3)) for c in ac if c[8] < 0.95 * T and c[0].isdigit()
                                 and id(c) in raised and id(c) not in sid
                                 and not re.search(r"\d$|" + DIGIT_SCALED, c[7].split("+")[-1])
                                 and not re.search(MATHLETTER, c[7].split("+")[-1])
                                 and not (classic and re.search(OTFMATH, c[7]))]
    digits = collections.Counter(z for lv, z in digit if lv == 1)            # the script size's
    digits2 = collections.Counter(z for lv, z in digit if lv > 1)            # the scriptscript size's
    s1 = [(n, z) for z, n in ms.items() if 0.62 * T <= z < 0.95 * T and allms[z] > text[z]]
    if not s1 or max(s1)[0] < 5:
        # and the text vetoes them at a near size: a 9 pt block's text in Times prints at 9.0 and 9.06 bp, its CMMI9
        # at 8.966 (eqlists T1 arxiv.2110.03469 p21: 12 such letters declared 9 pt scripts, by the digits' vote below
        # as well; n_0's CMR7 0 was set at 9). Vetoed here, they stay out of that vote
        near = lambda z: sum(n for y, n in text.items() if abs(y / z - 1) < 0.015)
        # nor does a size none of whose letters is raised and off whose letters scripts are raised: a smaller block's
        # base size (outside arxiv.2109.04432 p5: a \small display's 16 CMMI9 letters at 8.97 bp, CMMI6 and CMSY6
        # raised off them, declared 9 pt scripts under 10 pt, and a 10 pt display's labels were set at 9: ratio 1.286,
        # 90 glyph findings; the page's 23 raised CMMI7 stay vetoed by its 144 label letters at 6.97)
        # A big operator's limit is a script though nothing raises it, and a prime raised off it does not make its
        # size a base size (eqlists T1 arxiv.2210.07763 p5: \sum_{cls' \in CLS} under txexs, 12 LibertineMathMI7 at
        # 7.27 bp, its prime txsys at 5.48; nothing was declared, today's 6.6 pt set them, 11 glyph findings)
        lids = {id(c) for c in letters}
        limit = {round(c[8], 3) for p, c in zip(seq, seq[1:])
                 if id(c) in lids and EXT_FONT.search(p[7]) and c[8] < 0.95 * p[8]}
        carried = {round(b[8], 3) for b in base.values()} - {round(c[8], 3) for c in letters if id(c) in raised} - limit
        ms = collections.Counter({z: n for z, n in allms.items() if n > near(z) and z not in carried})
        s1 = [(n, z) for z, n in ms.items() if 0.62 * T <= z < 0.95 * T]
    if not s1 or max(s1)[0] < 5:
        # too few maths letters: digits below the body size vote, in whatever face sets them. A newtx-Libertine page's
        # are its text face's (eqlists 2001.04170 p4: s_1, s_2 in LinLibertineT at 7.27 bp; nothing was declared,
        # today's 6.6 pt set them, 21 flagged). Only where the letters cannot tell: a table's small digits outvoted
        # 1705.09391 p9's 7.3 pt script letters. Only a scalable face's: a size design (CMR7, a name ending in its
        # size) sits at its own size under the script size (2107.03771: CMR7 at 7 under 7.3), and mathpazo draws
        # Palatino's maths digits scaled (2002.06055: Palladio at 7.57 under 7 pt scripts). A footnote's stay out by
        # its letters (text)
        # A text face's raised letters (Times maths italics, \textsuperscript) vote with the digits on the size the
        # digits vote for, five or more at one size: lib:5eaca668d00e p12's E^{Cliff}_{min}, 21 raised Times letters
        # and 5 digits at 6.97 bp, against 18 unraised Times letters there (mathptmx's 7.4 pt set them, 21 more
        # findings). Not at another size, nor fewer (Helvetica's raised \inf, 3 at 6.74 and 3 at 7.19 bp beside 2
        # digits at each, on eqlists T1 arxiv.2002.05993 p6 declared 7.22 pt scripts); and where they sit at two sizes, or at another size than the digits' vote, the
        # page sets its scripts at two sizes and its package's own are right for both: nothing is declared (T1
        # 1801.06136 p4, p5, Times maths italics at both 6.97 and 7.37 bp, mathptmx's 7.4 pt: 7 or 7.4 pt declared,
        # 3 rows 0 -> 0.05-0.19)
        face = collections.Counter(round(c[8], 3) for c in ac if raised.get(id(c)) == 1 and c[0].isalpha()
                                   and not re.search(MATHFONT + "|" + MATHLETTER, c[7].split("+")[-1]))
        top = face.most_common(2)
        if len(top) > 1 and top[1][1] >= 5 and 2 * top[1][1] >= top[0][1]:
            return ""
        own_face = collections.Counter({z: n for z, n in face.items() if digits[z] and n >= 5})
        s1 = [(n, z) for z, n in (ms + digits + own_face).items() if least * T <= z < 0.95 * T and n > text[z]]
        if s1 and max(s1)[0] >= 5 and top and top[0][1] >= 5 and top[0][0] != max(s1)[1]:
            return ""
    if not s1 or max(s1)[0] < 5:
        return ""
    s1 = max(s1)[1]
    # the scriptscript size, which a page's maths letters rarely reach, is voted by its digits as well (1705.09391 p8:
    # 4.5 pt from 3 letters against 5.48 from its digits; at 5.5, 3 rows to residual 0)
    # and on the scriptscript size as a script's script: off a glyph of the script size (a limit's N of N_{out} under
    # \sum has nothing larger just before it, so a level alone counts its out as a script: 1911.08378 p3)
    ms2 = collections.Counter(round(c[8], 3) for c in letters if keep(c) and id(c) in base
                              and (raised[id(c)] > 1 or abs(base[id(c)][8] / s1 - 1) < 0.05))
    s2 = [(n, z) for z, n in (ms2 + digits2).items() if 0.35 * T <= z < 0.9 * s1]
    if not s2 or max(s2)[0] < 3:
        # a text face's letters of the second level vote where the maths letters and digits are too few: a page whose
        # maths is set in its text face has no others (held-out fncom-16-1078150 p3, MinionPro: the 1 of a_1, the r of
        # a_r and the n of 2^n, each in a script, at 5.98 bp; half of 9 pt set them and the fractions of its exponents at 4.5). A
        # MathTime page's digits are among its scripts, not in the digits' vote
        face2 = collections.Counter(round(c[8], 3) for c in ac if raised.get(id(c), 0) > 1
                                    and (c[0].isalpha() or c[0].isdigit() and id(c) in sid)
                                    and not re.search(MATHFONT + "|" + MATHLETTER, c[7].split("+")[-1]))
        s2 = [(n, z) for z, n in (ms2 + digits2 + face2).items() if 0.35 * T <= z < 0.9 * s1]
    if s2 and max(s2)[0] >= 3:
        s2 = max(s2)[1]
    elif nested_at_script([c for c in ac if c[0].strip()], s1) >= NESTED_AT_SCRIPT \
            and not any(0.35 * T <= c[8] < 0.9 * s1 for c in ac if c[0].strip()):
        s2 = s1                                  # scripts of scripts at the script size, and none smaller on the
                                                 # page (NESTED_AT_SCRIPT; held-out lib:58cb38b964dd p265's CMR5
                                                 # digits, too few to vote, were set at its 7 pt scripts: 25 findings)
    else:
        # too few to vote: LaTeX's own table where the page's scripts are its size's (an 11 pt page's 8 pt scripts
        # over 6 pt, not half of 10.95: eqlists unplaced arxiv.1511.00652 p31's D_infty in CMSY6 at 5.98 was set in
        # CMSY5 at 5.45 and flagged, one of 2 glyphs that cannot vote; arxiv.0806.1585 p22 likewise), else half
        std = next((ss for b, sc, ss in LATEX_MATH_SIZES if abs(pt(T) - b) < 0.1 and abs(pt(s1) - sc) < 0.1), None)
        # on a newtxmath page, its own table, else its ratio (arxiv.2006.07859 p3: the 2 of \iint_{M^2}, 5.48 bp,
        # the page's one scriptscript glyph, was set at half the body, 4.54, and flagged)
        if any(re.search(NEWTX_LETTERS, c[7].split("+")[-1]) for c in letters):
            std = next((ss for sc, ss in NEWTX_SCRIPTSCRIPT.items() if abs(pt(s1) - sc) < 0.1), None)
            s2 = std * 72 / 72.27 if std else 0.55 * T
        else:
            s2 = std * 72 / 72.27 if std else 0.5 * T
    # named as a line's size is: vote_size takes a line's size rounded to 4 places, and a declaration named from the
    # unrounded size was never found (held-out lib:8fb4c29480b2 p4: 11.95593 bp declared as 12.0008, its lines set at
    # 12.0007 from 11.9559, their CMMI8/CMR8 scripts at 8.37 bp against the page's 7.97, 25 glyph findings on the
    # right characters). Every exact size of the body bucket, so each line's own finds it
    mo = maths_over_text(ac)                  # maths above the text: the text size's maths at the maths size
    return "".join("\\DeclareMathSizes{%s}{%s}{%g}{%g}" % (z, "%.4f" % set_size(mo[1]) if mo else z, pt(s1), pt(s2))
                   for z in sorted({"%.4f" % set_size(round(e, 4)) for e in exact}))


#: fonts mathpazo's virtual fonts draw at 1.042 (zplmr7t/m/y: cmr10, cmmi10, cmsy10 FONTAT 1.042): on its page they
#: stand 4% above the line's size (eqlists 2004.05631v1: CMSY10 and CMR10 at 10.38 bp beside Palladio at 9.96; the
#: lines were set at 10.38, every letter and symbol 4% large and flagged)
PAZO_SCALED = r"(?:^|\+)CM(?:R|MI|SY)\d"
#: mathpazo's big operators: its OMX font (zplmr7v) draws the display \sum, \prod and \coprod from PazoMath (fplmr)
#: at FONTAT 1.4, so on its page they stand 1.4 times their line's size as CMEX stands at its design size (outside
#: arxiv.2004.05631v1 p85: two display \sum at 13.95 bp beside Palladio at 9.96; the line was set at 13.95, ratio
#: 1.40, 251 glyph findings)
PAZO_BIG = re.compile(r"(?:^|\+)PazoMath")
PAZO_BIG_CHARS = frozenset("\u2211\u220f\u2210")
#: mathptmx's big operators: its OMX font (zpsycmrv) draws the display \sum, \prod and \coprod from Symbol (psyr)
#: at 1.44 times the line's size (outside arxiv.1206.0238 p2 and arxiv.1801.06136 p5: two display \sum in
#: StandardSymL at 14.35 bp beside Times at 9.96; the lines were set at 14.35, ratio 1.44, 18 glyph findings each).
#: Symbol's text \sum stands at its line's size and is one glyph: it need not vote either


def size_voters(ac: list, pazo: bool = False, t3: set | None = None) -> tuple:
    """which page glyphs vote on their line's size (`vote_size`), and the page's size for a line none of whose glyphs
    votes: its commonest size among named fonts (10.0 with none). A nameless Type 3 font's size is the Tf size times
    its FontMatrix (dvips's bitmaps through Ghostscript 9.22: 0.12 for 10.95 pt CM, the glyph procedures 100 units to
    the em); the PDF defines no em for it, so it does not vote (T-0158 J2, arxiv.0910.1368 p12: its lines were set
    at 0.12 pt, and 545 of 590 bitmap glyphs flagged). `t3`: the page's Type 3 names (`nameless`)"""
    voters = [not found(SIZEVOTE_SKIP, c[7]) and not nameless(c[7], t3)
              and not (MSBM_FACE.search(c[7]) and not html.unescape(c[0]).isalpha())
              and not (found(SYMBOL_UPRIGHT, c[7].split("+")[-1]) and html.unescape(c[0]) in PAZO_BIG_CHARS)
              and not (pazo and (re.search(PAZO_SCALED, c[7])
                                 or PAZO_BIG.search(c[7]) and html.unescape(c[0]) in PAZO_BIG_CHARS)) for c in ac]
    named = collections.Counter(round(c[8], 4) for c in ac if c[8] > 0 and not nameless(c[7], t3))
    return voters, (named.most_common(1)[0][0] if named else 10.0)


#: a maths base that holds its line's size alone, its scripts beside it (`vote_size`)
#: Euler's letters and MSBM as well (outside arxiv.1407.4737 p9: \bigcap_{i=1}^s \mathcal{H}_i^+, one EUSM10 base at
#: 10.91 bp beside six 7.97 scripts)
MATHBASE = r"(?:^|\+)(?:CMMI|CMSY|EU[RFS]M|MSBM)\d"


def vote_size(cs: list, formula: bool, default: float = 10.0, bases: tuple = ()) -> float:
    """a line's size from its glyphs' (bp): the commonest; on a formula line its TEXT size, since its scripts can
    outnumber its base (board 1805.01788 p3 L4, a_{i1}/r_{i1}: 12 glyphs at the script size, 11 at the text size; set
    at the script size, its letters and scripts were all too small). The text size is the largest size two glyphs
    hold whose scripts are there: glyphs at 0.35 to 0.95 of it, the range math_sizes reads a page's script sizes in
    (LaTeX's 10/7/5, newtxmath-Libertine's 8.966/7.273 = 0.81). A quarter of the glyphs was the rule until CMMI and CMSY
    voted (T-0158): a \\tfrac numerator of 23 script letters then outvoted the base's 5. A size one glyph holds counts
    when that glyph is a CMMI or CMSY base (`bases`, the sizes of the line's glyphs in MATHBASE): held-out
    lib:2023a78eb00d p262's labels \\(\\mathcal{M}_{1\\times4}\\) and \\(B_{\\{1,3\\}}\\), one 10 pt base and three
    or more 7 pt script glyphs, were set at 7 pt with their scripts at 5 (0.0241 -> 0.0453)."""
    if not cs:                  # no glyph votes (a line wholly in nameless Type 3): the page's size, `default`
        return default
    c = collections.Counter(round(x, 4) for x in cs)
    mode = c.most_common(1)[0][0]
    if formula:                 # a base above its scripts; never a second family at the same size (board35 0864 p4
        lone = {round(x, 4) for x in bases}                                    # L41: Nimbus 8.903 and CMR9 8.966)
        held = [z for z, n in c.items() if (n >= 2 or z in lone) and any(0.35 * z <= y < 0.95 * z for y in c)]
        big = max(held) if held else mode
        return big if big >= 1.15 * mode else mode
    return mode


#: the size PSNFSS's faked small capitals are drawn at, of the line's (ptmrc8t, phvrc8t: ptmr8r, phvr8r at FONTAT 0.8)
SMALL_CAPS = 0.8
#: a word space inside a run of small capitals, at most, in em of the line's size (Times' is 0.25, stretched)
SC_WORD_SPACE = 0.6


def fake_small_caps(cs: list) -> set:
    """the glyphs of `cs` (one line's) that are faked small capitals: a capital drawn at SMALL_CAPS of the size of a
    capital of the same font directly before it in its word (\\textsc{Diamanti}: D, then IAMANTI from the same font
    at 0.8), or of the size of such a small capital before it. They are not the line's size (held-out
    lib:8dc6142e3c71 p10, a bibliography in Times whose author names are \\textsc: its lines set at 6.4 pt, the small
    capitals' size, for the page's 8, and 226 glyph findings on the right characters). The run goes on across a word
    space, in the same font, size and baseline: \\textsc{Minimal rational curve} draws R, C as small capitals too, with
    no full capital in their words (open page 2ffb87b2-18, pdfdrill-85 2026-12-25: a heading's 23 small capitals at
    9.56 bp, 6 of them found, the line set at 9.56 for the page's 11.96, 17 glyph findings). A run of small capitals
    with no full capital before it in its word or its run (\\footnotesize ABC) is not one"""
    order = sorted((i for i, c in enumerate(cs) if c[0] and c[8] > 0), key=lambda i: cs[i][3])
    out = set()
    for p, i in zip(order, order[1:]):
        a, b = cs[p], cs[i]
        if not (b[0].isupper() and a[7] == b[7] and abs(a[2] - b[2]) < 0.1 * a[8]):
            continue
        gap = b[3] - a[5]
        if gap < 0.12 * a[8] and (a[0].isupper() and p not in out and abs(SMALL_CAPS * a[8] / b[8] - 1) < 0.01
                                  or p in out and abs(a[8] / b[8] - 1) < 0.001):
            out.add(i)
        elif p in out and gap < SC_WORD_SPACE * a[8] / SMALL_CAPS and abs(a[8] / b[8] - 1) < 0.001:
            out.add(i)                                   # the run's next word
    return out


#: a reading's own switch to a larger size: the glyphs it sets are larger by the reading's word, not a base above its
#: scripts (`line_size`; outside arxiv.2309.13736 p6 and p22: two \text{\large 0} at 14.35 bp in a matrix of 11.96 bp
#: digits held the line's size, set at 14.4: ratio 0.75, 44 and 43 glyph findings)
LARGER = re.compile(r"\\(?:large|Large|LARGE|huge|Huge)(?![A-Za-z])")


def line_size(cs: list, votes: list, formula: bool, default: float, bases: tuple = (), larger: bool = False) -> float:
    """`vote_size` of a line's glyphs `cs` (`votes`: which of them vote), but the page's size `default` where the voted
    size is the line's scripts': its base letters are in a nameless Type 3 font, which states no size (arxiv.2002.06055
    p124: bbm's C^{a_{ij}} \\to C^{a'_{ij}}, its row set at its scripts' 7.57 bp, each script 24% small and flagged).
    So: no glyph smaller than the page's text stands on a nameless glyph's baseline, and one directly follows such a
    glyph, raised or lowered as a script is. A formula small as a whole has small letters on the baseline.
    `larger`: the line's own TeX switches to a larger size (LARGER), so its larger glyphs are no base above its
    scripts, and the line is set at its commonest size"""
    sc = fake_small_caps(cs)
    votes = [v and i not in sc for i, v in enumerate(votes)]
    size = vote_size([c[8] for c, v in zip(cs, votes) if v], formula and not larger, default, bases)
    if formula and size >= 1.15 * vote_size([c[8] for c, v in zip(cs, votes) if v], False, default):
        # the smaller glyphs are its scripts only where one stands off its baseline, a script's 0.15 em or more: on it
        # they are words of another size (lib:a66626da9d06 p197: a row's numbers at 20.2 pt beside words at 15, 1.5 pt
        # lower, and the row was set at 20.2)
        big = [c[2] for c, v in zip(cs, votes) if v and abs(c[8] / size - 1) < 0.001]
        if not any(0.35 * size <= c[8] < 0.95 * size and min(abs(c[2] - y) for y in big) > 0.1 * size
                   for c, v in zip(cs, votes) if v):
            size = vote_size([c[8] for c, v in zip(cs, votes) if v], False, default)
    if not formula or not 0.35 * default <= size < 0.95 * default:
        return size
    t3 = [c for c in cs if TYPE3_NAMELESS.fullmatch(c[7])]
    of = [c for c, v in zip(cs, votes) if v and c[8] < 0.95 * default]
    if any(abs(c[2] - b[2]) <= 0.1 * default for b in t3 for c in of):
        return size
    script = any(-0.1 * default <= c[3] - b[5] <= 0.35 * default and abs(c[2] - b[2]) <= 0.7 * default
                 for b in t3 for c in of)
    return default if script else size


#: a formula whose TeX opens with \\scriptstyle: the page's glyphs show it at its text size's script size already
SCRIPTSTYLE_FIRST = re.compile(r"^\s*(?:\\\[|\\\(|\$\$?)?\s*\\scriptstyle(?![A-Za-z])")


def reading_line_size(cs: list, votes: list, ln: dict, default: float) -> float:
    """the size a reading's line `ln` is set at, from the page's glyphs `cs` in its box (`votes`: which of them vote):
    `line_size`, its bases the voting glyphs of a maths base font (MATHBASE), `larger` from the line's own TeX
    (LARGER). The judged reading and each peer reading the setter sets take it alike (coordinator 2026-12-22: the
    peer's call site had no test of its own). A formula that opens with \\scriptstyle (SCRIPTSTYLE_FIRST), measured
    at the script size LaTeX sets under the page's size `default`, is set at `default`: set at its own measured size,
    its \\scriptstyle shrank it a second time (outside arxiv.1704.03940 p5, 11 pt: a \\scriptstyle display at 7.97
    bp was set at 8 pt and its \\scriptstyle took it to 6, ratio 0.75, 36 glyph findings)"""
    size = line_size(cs, votes, is_formula(ln), default,
                     tuple(c[8] for c, v in zip(cs, votes) if v and found(MATHBASE, c[7])),
                     bool(LARGER.search(line_tex(ln))))
    if is_formula(ln) and SCRIPTSTYLE_FIRST.search(ln.get("text", "")):
        pt = lambda z: z * 72.27 / 72
        row = next((sc for b, sc, _ in LATEX_MATH_SIZES if abs(set_size(default) / b - 1) < 0.005), None)
        if row and abs(pt(size) / row - 1) < 0.01:
            return default
    return size


#: a line's \\texttt at another size than its text, in the line's group (`tt_size`): the macro in the preamble, since
#: a line's own text has its # escaped
#: latexsym's binary triangles, where the page sets them in lasy: amsfonts draws \\lhd, \\rhd, \\unlhd and \\unrhd
#: from msam, another shape (held-out lib:5ff8fa17ee85 p6: 41 \\rhd in LASY7 against msam's, glyph findings once
#: lasy counted as a maths face). latexsym.sty's own declarations, after amssymb
LASY_PRE = (r"\makeatletter\ifx\symlasy\undefined\DeclareSymbolFont{lasy}{U}{lasy}{m}{n}"
            r"\SetSymbolFont{lasy}{bold}{U}{lasy}{b}{n}\fi"
            r"\let\lhd\@undefined\let\unlhd\@undefined\let\rhd\@undefined\let\unrhd\@undefined"
            r'\DeclareMathSymbol\lhd{\mathbin}{lasy}{"01}\DeclareMathSymbol\unlhd{\mathbin}{lasy}{"02}'
            r'\DeclareMathSymbol\rhd{\mathbin}{lasy}{"03}\DeclareMathSymbol\unrhd{\mathbin}{lasy}{"04}\makeatother')


TT_AT_PRE = (r"\newcommand{\inkttat}[2]{\let\inkttold\texttt"
             r"\renewcommand{\texttt}[1]{{\fontsize{#1}{#2}\selectfont\inkttold{##1}}}}")
TT_AT = r"\inkttat{%.4f}{%.4f}"


def tt_size(cs: list, sz: float) -> float | None:
    """the size (pt, as `set_size`) a line's typewriter glyphs are drawn at, where it is not the line's text size `sz`
    (bp): an inline \\texttt the author set smaller, measured on the line, never a fixed ratio (830_paper p7: 8.97 bp
    in 9.96 bp text, 31 typewriter findings; its code block at 7.97 bp is a line of its own, at its own size). None
    where the line draws no typewriter beside its text, or draws it within TeX's own size precision (1%) of the text:
    of the 7 pages with typewriter findings, 5 draw it at the text size (p1521-yahya p1 on 34 of its 58 lines)"""
    mono = sorted(c[8] for c in cs if "m" in style(c[7]) and "x" not in style(c[7]))
    if not mono:
        return None
    m = mono[len(mono) // 2]
    return None if abs(m / sz - 1) < 0.01 else set_size(m)


#: a line's \\textbf in the page's own bold face, the line set in another family (`own_bold`); in the preamble, as
#: TT_AT_PRE
#: in maths the one-shot falls back to LaTeX's \\textbf: \\selectfont there sets a maths letter, not the bold face
#: (eqlists arxiv.2310.03024v2 p5, t-4fd0c73a8f33df7d: \\textbf{x}^* drawn not bold, 6 T1 records inexact on 62d559f)
OWN_BF_PRE = (r"\newcommand{\inkownbf}[1]{\let\inkbfold\textbf"
              r"\renewcommand{\textbf}[1]{\ifmmode\inkbfold{##1}\else{\fontfamily{#1}\fontseries{b}\selectfont ##1}\fi"
              r"\global\let\textbf\inkbfold}}")             # global: $..$ is a group, and the shot is spent there
OWN_BF = r"\inkownbf{%s}"


def own_bold(cs: list, own_fams: dict) -> str | None:
    """the page's own family (`ownfont`) a line's first \\textbf is drawn in, where the line itself is set in another:
    an exercise number in a sans semibold at the head of a CM line (held-out lib:5fd87021b5be p166, \\textbf{6.7.} in
    LinotypeAperto-SemiBold, set in CMBX: 26 glyph findings in ours). The first only (OWN_BF), and only where the
    line's first bold glyph is the own face's: p166's \\textbf{U}(8) after \\textbf{6.10.} is CMBX10. None where the
    line has no bold in an own face. (A line set in that family already sets its \\textbf there anyway.)"""
    bold = [c for c in cs if "b" in style(c[7]) and "x" not in style(c[7]) and not re.search(MATHFONT, c[7])]
    n = collections.Counter(own_fams.get(c[7].split("+")[-1]) for c in bold if own_fams.get(c[7].split("+")[-1]))
    if not n or 2 * sum(n.values()) <= len(bold):   # most of its bold: p166's table head \\textbf{6.6. a 1 2 3 4 5 6}
        return None                                    # is 4 Aperto glyphs and 7 CMBX9, and stays in CMBX
    if not own_fams.get(min(bold, key=lambda c: c[3])[7].split("+")[-1]):
        return None
    f = n.most_common(1)[0][0]
    return f


def set_size(sz: float) -> float:
    """a line's size (bp, as mutool reports it) as the size the judge sets it at (pt)"""
    pt = sz * 72.27 / 72
    near = min(STANDARD_PT, key=lambda s: abs(pt / s - 1))
    d = abs(pt / near - 1)
    if d <= SNAP_MIN:            # rounding: kept as it was (p328's 10.0004), but never below the size it rounds to,
        return max(pt, near)     # fix-cm takes 7.9999 pt for the 7 pt designs (heldout2 lib:9b9d0d0e9249 p22: 8 pt
    return near if d <= SNAP else pt   # set as 7.9999, SFRM0700 and CMMI7 against the page's CMR8 and CMMI8)


#: pdfTeX writes ONE font object per TFM, whatever sizes use it, with /Widths from the size the document first set it
#: at (one decimal, so 527.7 at 10 pt and 527.6 at 10.4 pt): a group's snippets moved with the other jobs set before
#: them, and poppler draws by those widths (board batch, reversed order: 10 of 49 judge.out 1 px apart). Each pass
#: logs its fonts (tracefnt) and the next sets one glyph of every TFM at its design size on a first page.
#: the fonts' first page in the same run (it took a second pdflatex pass until 2026-12-22, one of 1.5 s of a pass's
#: ~2.2): TeX notes each TFM as NFSS loads it (\extract@font, where tracefnt logs it), holds every page in a box at
#: shipout, with its own page size, and at the end ships one glyph of each TFM at its design size (`prologue`'s page,
#: in load order), then the pages. pdfTeX takes a font's /Widths at shipout, not when a glyph is boxed
#: (JudgeFontPrologue). LaTeX's first page is still a page of its own (`HOLD_FIRST`), whose box the fonts' page
#: replaces: a class's first-page style (amsart's folio, in SFRM0700) stays off the lines (RectsClass). One line:
#: the generated preamble's line count maps TeX's errors to lines
HOLD = (r"\makeatletter\def\inktfms{}\let\ink@extract\extract@font\def\ink@strip#1 #2\@nil{#1}"
        r"\def\ink@note#1{\@ifundefined{ink@t@#1}{\global\@namedef{ink@t@#1}{}\g@addto@macro\inktfms{\inkpro{#1}}}{}}"
        r"\def\extract@font{\ink@extract\edef\ink@n{\external@font\space}\edef\ink@n{\expandafter\ink@strip\ink@n\@nil}"
        r"\expandafter\ink@note\expandafter{\ink@n}}\newcount\ink@pages"
        r"\AddToHook{shipout/before}{\global\advance\ink@pages by 1 "
        r"\expandafter\newbox\csname ink@box\the\ink@pages\endcsname"
        r"\global\expandafter\setbox\csname ink@box\the\ink@pages\endcsname\box\ShipoutBox"
        r"\expandafter\xdef\csname ink@dim\the\ink@pages\endcsname{\global\pdfpagewidth=\the\pdfpagewidth\relax"
        r"\global\pdfpageheight=\the\pdfpageheight\relax}\DiscardShipoutBox}"
        r"\def\inkpro#1{\font\inkf=#1 \inkfirst\inkf}"
        r"\ExplSyntaxOn\cs_new:Npn\ink_ship_all:{\tl_if_empty:NTF\inktfms{\use:c{ink@dim1}\tex_shipout:D\box"
        r"\use:c{ink@box1}}{\tex_shipout:D\hbox{\inktfms}}"
        r"\int_step_inline:nnn{2}{\ink@pages}{\use:c{ink@dim##1}\tex_shipout:D\box\use:c{ink@box##1}}}"
        r"\AddToHook{enddocument/afterlastpage}{\ink_ship_all:}\ExplSyntaxOff\makeatother")
#: LaTeX's first page, in the fonts' page's place (HOLD)
HOLD_FIRST = "\\begin{pline}\\mbox{}\\end{pline}"
FONTLOG = re.compile(r"External font `(\S+?)(?: at ?[\d.]+pt| scaled \d+)?' loaded as")
FIRSTCHAR = ("\\makeatletter\\def\\inkfirst#1{\\begingroup\\count@=0 \\loop\\ifnum\\count@<256 \\iffontchar#1\\count@"
             " #1\\char\\count@\\count@=256 \\fi\\advance\\count@ by 1 \\repeat\\endgroup}\\makeatother")


def prologue(tfms) -> str:
    """the first page: one glyph of each TFM, at its design size, in a fixed order"""
    return "\\begin{pline}" + "".join("\\font\\inkf=%s \\inkfirst\\inkf" % t for t in sorted(tfms)) + "\\end{pline}"


def compile_lines(texts: list, sizes: list, pre: str, wd: str, passes: int = 12) -> tuple[str, dict, set]:
    """All lines in one pdflatex run (one page per line). A character pdflatex reports it cannot set ("Unicode
    character ... (U+XXXX) not set up") is dropped from every line and the run is repeated; a line whose source raises
    any other LaTeX error is set aside (an empty page keeps the numbering) and the run is repeated.
    Returns (pdf path, {line index: error}, dropped characters). A group of one (`compile_group`)."""
    pdf, got = compile_group([(texts, sizes)], pre, wd, passes)
    return pdf, got[0][0], got[0][1]


#: seconds one pdflatex run of a group may take: a batch group of fifty pages takes well under a minute
PDFLATEX_TIMEOUT = 600
#: runs of a pass whose pdflatex stopped before its end (its log has none of TeX's end lines)
PDFLATEX_RETRIES = 2


def page_texts(pdf: str) -> list[str]:
    """each page's text (pdftotext), in page order"""
    p = tool.run(["pdftotext", "-enc", "UTF-8", pdf, "-"], capture_output=True, text=True, errors="replace")
    return p.stdout.split("\f")


def in_step(texts: list, pages: list, first: int, failed=(), reach: int = 3) -> bool:
    """whether a job's lines sit on their own pages of a group's PDF: line i on page first + i + 1. Each line's
    letters (its source without its commands) against each page's letters, as the share of the line's letters the page
    holds; the job is out of step where the pages `reach` or fewer pages off hold its lines better than its own, by
    more than half a line. A line that did not compile (`failed`: set as an empty box) is not counted.
    The group's page count alone cannot tell: a line that set on no page and another that set on two leave the count
    right and every job between them on another job's pages (board-hybrid lib:1b0220837bfd p310 at b866b9a: its L3
    took a formula of another page, L4 an equation number, residual 1.73 for .0424 alone)"""
    def letters(t):
        return collections.Counter(c for c in re.sub(r"\\[A-Za-z]+", "", t) if c.isalpha())

    src = [collections.Counter() if i in failed else letters(t) for i, t in enumerate(texts)]
    if sum(sum(c.values()) for c in src) < 20:      # too few letters to tell
        return True
    got = [letters(t) for t in pages]

    def score(d):
        total = 0.0
        for i, c in enumerate(src):
            k = first + i + d
            n = sum(c.values())
            if n and 0 <= k < len(got):
                total += sum((c & got[k]).values()) / n
        return total
    own = score(0)
    return all(score(d) <= own + 0.5 for d in range(-reach, reach + 1) if d)


#: pdflatex's error where a run has used all 16 maths families
ALPHABETS_FULL = "Too many math alphabets used"
#: and where a preamble declares more symbol fonts than there are families
SYMBOLS_FULL = "Too many symbol fonts declared"


#: the author's document class, as rects.py writes it first in a row's extra preamble: a comment, so the preamble's
#: line count (and every line's page) stays as it was. standalone sets the lines in it (`class=`), passing the
#: class options on: amsart's \\lineskiplimit=1pt set 2409.02789v2 p6's \\tiny align* rows 12.79 bp apart, article's
#: 0pt 12.29, and 44 subscripts drifted out of place (eqlists fix-nearglyph, the CMR5 class)
CLASS_MARK = re.compile(r"^%class (\[[A-Za-z0-9=.,-]*\])?\{([A-Za-z0-9-]+)\}$", re.M)


#: classes whose maths layout is set in article, by the lengths they change, since the class itself cannot hold a
#: line box: revtex's output routine under standalone shipped 56,000 empty pages and never ended (eqlists hs-stage-a2,
#: 0802.3344). Its \\arraycolsep is 3pt to article's 5pt, every array column 0.4 em narrower: 27 rows of 0802.3344
#: read 0.4 em steps in each column of their \\left(\\begin{array}. \\tabcolsep likewise, 2pt to 6pt
CLASS_LAYOUT = dict.fromkeys(("revtex4", "revtex4-1", "revtex4-2"),
                             "\\setlength\\arraycolsep{3pt}\\setlength\\tabcolsep{2pt}")


def class_layout(pre: str) -> str:
    """the lengths CLASS_LAYOUT sets for the class a preamble's CLASS_MARK names, else \"\" """
    m = CLASS_MARK.search(pre or "")
    return CLASS_LAYOUT.get(m[2], "") if m else ""


def doc_class(pre: str) -> str:
    """standalone's options for the class a preamble's CLASS_MARK names ("class=amsart,12pt,"), else \"\" (article,
    also for one in CLASS_LAYOUT)"""
    m = CLASS_MARK.search(pre or "")
    if not m or m[2] in CLASS_LAYOUT:
        return ""
    return "class=%s,%s" % (m[2], m[1][1:-1] + "," if m[1] and m[1] != "[]" else "")


class TexErrors(dict):
    """a job's set-aside lines ({line index: error}, as a dict) and `log`: every distinct LaTeX error ("! ..." lines,
    "Package ... Error" among them) its runs met, in order, each as `L<i> ! ...` for its own line's, `group ! ...` for
    one booked to no line (the preamble's, \\end{document}'s), which every live job of the group gets. A reading can
    be set through an error booked to no line, and the set-aside lines' first errors alone did not show it (eqlists
    2002.06055 p230: a 0 no kept file could explain)"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.log = []

    def note(self, e: str):
        if e not in self.log:
            self.log.append(e)


#: TeX's error for a definition whose brace never closes (\\def\\endbox{\\egroup in a line of TeX source): it reads every
#: later line into the definition and stops at the file's end with no PDF and no line named (open page
#: lib:98f45db50a83 p396, scan route: the whole page NO_INK)
RUNAWAY = "! File ended while scanning"


def open_braces(src: str) -> int:
    """a line's { less its } as TeX groups them: \\{ \\} and the escaped backslash \\\\ are none"""
    t = re.sub(r"\\[\\{}]", "", src)
    return t.count("{") - t.count("}")


#: the failures of a whole compile, no line's own (compile_group, _judge): their lines are not charged (refused_chars)
GROUP_FAILURES = ("pdflatex timed out", "pdflatex stopped before its end", "no snippet page")


def refused_total(lv: list, failed: dict) -> int:
    """the characters of the lines refused for their own LaTeX (failed: line -> its error); a group's failure
    (GROUP_FAILURES) is the judge's and charges nothing"""
    return sum(refused_chars(lv[i].get("text", "")) for i, e in failed.items()
               if i < len(lv) and not str(e).startswith(GROUP_FAILURES))


def refused_chars(t: str) -> int:
    """the glyphs a refused line's text would set, counted from the text: every character but white space, a
    command's name and backslash, an escape's backslash, braces, $, _ and ^, and the maths delimiters \\( \\) \\[ \\]"""
    return len(re.sub(r"\\[A-Za-z]+\*?|\\[()\[\]]|\\(?=[^A-Za-z])|[{}$_^\s]", "", t))


def compile_group(jobs: list, pre: str, wd: str, passes: int = 12) -> tuple[str, list]:
    """Several pages' lines, all set in one preamble, in one pdflatex run per pass (`inkcmp-judge --batch`: pdflatex's
    start-up is most of its time). Each job keeps its own rules: its own dropped characters (a character is dropped
    from the job's lines whose line raised it), its own set-aside lines, its own pass count -- a job that has
    settled, or used its passes, no longer changes. jobs: [(texts, sizes)]. Returns (pdf path, [(failed, dropped,
    first page)]); job j's line i is page first + i + 1."""
    failed = [TexErrors() for _ in jobs]
    drop = [set() for _ in jobs]
    used = [0] * len(jobs)
    live = [True] * len(jobs)
    setas = [(dict(), set()) for _ in jobs]          # what each job's lines are set with: a job stopped by its pass
    tfms, more = set(), True                          # the TFMs of the fonts' first page (HOLD), from the last run
    while any(live) or more:                          # limit keeps its last set lines (as a run of its own would)
        body, starts, owner_of, srcs = [HOLD_FIRST], [], [], {}
        pre_run = pre
        n = 5 + pre_run.count("\n") + 1 + 1               # fix-cm, documentclass, usepackage, pre, begin{document},
        #                                                   HOLD_FIRST
        for j, (texts, sizes) in enumerate(jobs):
            for i, (t, sz) in enumerate(zip(texts, sizes)):
                src = "\\mbox{}" if i in setas[j][0] else latex_text(t, frozenset(setas[j][1]))
                if OT1_RAW_QUOTES in pre_run:
                    src = ot1_text_quotes(src)
                pt = set_size(sz)
                line = "\\begin{pline}%s\\fontsize{%.4f}{%.4f}\\selectfont %s\\end{pline}" % (INKOFF, pt, latex_skip(pt), src)
                starts.append(n)
                owner_of.append((j, i))
                srcs[j, i] = src
                n += line.count("\n") + 1
                body.append(line)
        ownfont.place(pre_run, wd)                   # the page's own faces' TFMs beside lines.tex
        with open(os.path.join(wd, "lines.tex"), "w", encoding="utf-8") as fh:
            fh.write("\\RequirePackage{fix-cm}\n"     # designs by size range, as the page's own (p174)
                     + "\\documentclass[" + doc_class(pre_run) + "multi=pline,border=2pt,varwidth=60cm]{standalone}"
                     + class_layout(pre_run) + "\n"
                     "\\usepackage[loading]{tracefnt}" + HOLD + "\\usepackage[T1]{fontenc}\\usepackage{amsmath,amssymb,amsfonts}"
                     + BOLD_TT +
                     # \mathscr: RSFS, as a page that prints it sets it (board lib:b21e554b9232's rsfs10); it only
                     # declares the alphabet, a line without it is set as before (glyphdrill3-e4, 2026-11-26)
                     "\\usepackage{mathrsfs}" + FIRSTCHAR + MATHMARK + GEOMETRY + "\n" + pre_run + UPGREEK   # on pre_run's line: a line
                     # more here moved every error to the next line (`starts`)
                     + "\n\\begin{document}\n" + "\n".join(body)
                     + "\n\\end{document}\n")
        env = None
        if PK_PRE in pre_run:                        # its map beside lines.tex; METAFONT's bitmaps in the job's folder
            with open(os.path.join(wd, PK_MAP), "w", encoding="latin-1") as fh:
                fh.write(pk_map())
            env = dict(os.environ, VARTEXFONTS=os.path.join(os.path.abspath(wd), "pk"))
        # a pass that stops before its end (a signal under load: board147 lib:fe56cd934435 p56 wrote 4 log lines)
        # left the previous pass's lines.pdf to be read as this one's, a page short when this pass added the fonts'
        # page: every line one page off. The PDF goes before each run, and a run whose log has no end is run again
        pdf, stopped = os.path.join(wd, "lines.pdf"), None
        for _ in range(1 + PDFLATEX_RETRIES):
            if os.path.exists(pdf):
                os.remove(pdf)
            try:
                r = subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "lines.tex"], cwd=wd,
                                   capture_output=True, timeout=PDFLATEX_TIMEOUT, env=env)
            except subprocess.TimeoutExpired:       # whatever made it loop: no line of the group is trusted
                stopped = "pdflatex timed out"
                break
            try:
                with open(os.path.join(wd, "lines.log"), encoding="utf-8", errors="replace") as fh:
                    log = fh.read().splitlines()
            except OSError:
                log = []
            # TeX's own end: its memory statistics, written at every end TeX reaches, a fatal error's included
            # (heldout147 lib:bd92b1f3ff42 p196: 100 errors, no PDF, the line at fault set aside on the next pass)
            if any(ln.startswith(("Output written on ", "No pages of output.", "Here is how much of TeX's memory"))
                   for ln in log):
                stopped = None
                break
            stopped = "pdflatex stopped before its end (exit %s)" % r.returncode
        if stopped and stopped != "pdflatex timed out":
            tool.check(["pdflatex"], r.returncode, r.stdout, (pdf,))      # killed each time: no line of it is at fault
        if stopped:
            for j, (texts, _) in enumerate(jobs):
                failed[j].update({i: stopped for i in range(len(texts))})
                failed[j].note("group " + stopped)
            if os.path.exists(pdf):
                os.remove(pdf)
            break
        new = [dict() for _ in jobs]
        newdrop = [set() for _ in jobs]
        msg, uni, said = None, None, None

        def unbooked():                              # an error with no line of its own: the group's
            if msg is not None or uni is not None:
                for j in range(len(jobs)):
                    if live[j]:
                        failed[j].note("group " + said)
        for k, ln in enumerate(log):
            m = LOGERR.match(ln)
            if m:
                unbooked()
                msg, uni = m.group(1), None
                if msg.startswith("Undefined control sequence") and k + 1 < len(log):
                    c = LAST_COMMAND.search(log[k + 1])       # TeX breaks its context line after the command it met
                    msg += " " + c[1] if c else ""
                said = "! " + AFTERLINE.sub("after its line", INPUTLINE.sub("on its input line", msg))
                u = UNICODE_ERR.search(msg)
                if u:                                # a character, not the line: drop it from the job's lines
                    uni, msg = chr(int(u.group(1), 16)), None
                    if len(jobs) == 1:               # one job: no need to wait for the line it came from (which
                        newdrop[0].add(uni)          # books it to TexErrors' log all the same, as in a batch)
                continue
            m = LOGLINE.match(ln)
            if m and (msg is not None or uni is not None):
                tl = int(m.group(1))
                src = INPUTLINE.search(msg) if msg is not None else None   # "\begin{pline} on input line 220 ..."
                if src:
                    tl = int(src.group(1))
                # an error reported at \end{document} (after every line) is no line's own: a line left open earlier
                # is what reached it, and the line that happened to come last in the group was booked for it (board
                # 49-job batch: lib:4859edad9294 p1287). Unbooked, the group's PDF comes out short and is set again
                idx = None if tl >= n else max((k for k, st in enumerate(starts) if st <= tl), default=None)
                if idx is None:
                    unbooked()
                if idx is not None:
                    j, i = owner_of[idx]
                    failed[j].note("L%d %s" % (i, said))
                    if uni is not None:
                        newdrop[j].add(uni)
                    elif i not in failed[j]:          # the group's line number is no part of the line's error
                        new[j].setdefault(i, AFTERLINE.sub("after its line", INPUTLINE.sub("on its input line", msg)))
                msg, uni = None, None
        unbooked()
        if any(ln.startswith(RUNAWAY) for ln in log) and not any(new):
            for (j, i), src in srcs.items():          # a definition left open reads to the file's end: its line,
                if live[j] and i not in failed[j] and open_braces(src) > 0:   # which TeX does not name (`RUNAWAY`)
                    failed[j].note("L%d ! File ended while scanning: an open brace of its own" % i)
                    new[j][i] = "File ended while scanning: an open brace of its own"
        got_t = {m[1] for m in FONTLOG.finditer("\n".join(log))}
        more, tfms = False, got_t                    # the fonts' page is this run's own (HOLD)
        for j in range(len(jobs)):
            if not live[j]:
                continue
            used[j] += 1
            if newdrop[j] - drop[j]:                # characters first: their lines may compile once they are gone
                drop[j] |= newdrop[j]
            elif new[j]:
                failed[j].update(new[j])
            else:
                live[j] = False
            if used[j] >= passes:
                live[j] = False
            if live[j]:
                setas[j] = (dict(failed[j]), set(drop[j]))
    first, out = 1, []                                # the fonts' page comes first (HOLD), or LaTeX's own first
    for j, (texts, _) in enumerate(jobs):
        out.append((failed[j], drop[j], first))
        first += len(texts)
    return os.path.join(wd, "lines.pdf"), out


def is_formula(ln: dict) -> bool:
    """a line the rule-ink comparison applies to: maths by type, or inline maths in its text"""
    return ln.get("type") in ("math", "equation") or bool(re.search(r"\$|\\\(|\\\[", ln.get("text", "")))


#: the reading's text-mode boxes in maths that take the surrounding text's shape, as LaTeX sets them: amsmath's \\text
#: and \\mbox, and \\textrm, which sets the family and keeps the shape (eqlists 2026-12-21: 13 rectangles, 51 letters
#: of a theorem body's \\textrm; \\textnormal and \\mathrm are upright in any context)
TEXT_IN_MATHS = re.compile(r"\\(text|textrm|mbox|hbox)\s*\{")
MATHS_SPAN = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]|\$\$.*?\$\$|\$.*?\$|\\begin\{(\w+\*?)\}.*?\\end\{\1\}", re.S)


def italic_share(cs: list) -> tuple:
    """(italic, all): the page's letters in a text face (no maths, mono or small-caps face) among `cs`"""
    n = it = 0
    for c in cs:
        if not (len(c[0]) == 1 and c[0].isalpha()):
            continue
        st = style(c[7] or "")
        if "x" in st or "m" in st or "c" in st:
            continue
        n += 1
        it += "i" in st
    return it, n


#: a rectangle judged alone (rects.py: a reading of one line) has no text line above it in the reading: its context is
#: then the page's own text in a band this many line sizes high above it (six lines at 1.2 sizes a line)
ALONE_CONTEXT_SIZES = 7.2


#: a word of a formula's \text, \mbox or \hbox (letters only)
TEXT_WORD = re.compile(r"\\(?:text|textrm|mbox|hbox)\s*\{([^{}]*)\}")


def text_words_shape(t: str, cs: list) -> tuple:
    """(italic, all): the letters of the page's line `cs` that spell a word of the reading's \text in `t` (two
    letters or more, in a text face, left to right): the page's own shape of that \text"""
    words = {w for m in TEXT_WORD.finditer(t) for w in re.findall(r"[A-Za-z]{2,}", m[1])}
    seq = sorted((c for c in cs if len(c[0]) == 1 and c[0].isalpha() and not re.search(r"[xmc]", style(c[7] or ""))),
                 key=lambda c: c[3])
    s = "".join(c[0] for c in seq)
    it = n = 0
    for w in words:
        for m in re.finditer(re.escape(w), s):
            for c in seq[m.start():m.end()]:
                n += 1
                it += "i" in style(c[7] or "")
    return it, n


def italic_context(i: int, lv: list, lglyphs: list, above: list | None = None, t: str = "") -> bool:
    """whether formula line `i` stands in an italic text context, as a theorem body: its \\text and \\mbox are then
    set italic, as LaTeX sets them there (eqlists-26 and the coordinator 2026-12-16: 65 T1 rectangles, 486 letters
    of a theorem body's \\text set upright; arxiv.1502.02973 p13, CMTI8). The page decides, never the reading:
    the line's own text-face letters are mostly italic, and for a display the nearest text line above it is too. A
    heading, caption or other kind of line above it ends the search, so an italic heading over an upright display
    sets nothing (and that display's own upright letters would refuse it first).
    `above`: for a reading of this one line alone (a rectangle, rects.py), the page's glyphs above it
    (ALONE_CONTEXT_SIZES), which stand for the text line above: eqlists-26's 65 T1 rectangles had none, and the rule
    could not fire on one of them.
    `t`: the line's reading. Where the page draws its \\text words in the line upright, it is no italic context
    (eqlists-26's T1 records on 3cf4cdc: \\text{and} upright in URWPalladioL-Roma in a mathpazo display, whose maths italic is a
    text face, so the line's letters read italic and an italic band above set it italic: 3 records exact -> inexact)"""
    it, n = text_words_shape(t, lglyphs[i])
    if n >= 2:                                      # the page's shape of the line's \text words decides it (drawn
        if 2 * it <= n:                             # italic, the context still decides: an upright reading of
            return False                            # \textit stays one), not the line's other letters: a \mathrm,
    else:                                           # \operatorname or \mathsf beside them is upright in any context
        it, n = italic_share(lglyphs[i])            # (eqlists 2026-12-21: arxiv.2110.11150 p7, 3 of 6 italic)
        if n < 3 or 2 * it <= n:
            return False
    if lv[i].get("type") not in ("math", "equation"):
        return True                                 # inline: its own prose is the context
    for j in range(i - 1, -1, -1):
        if lv[j].get("type") in ("math", "equation"):
            continue
        if lv[j].get("type") != "text":
            return False
        it, n = italic_share(lglyphs[j])
        if n >= 10:
            return 2 * it > n
    if above is not None and len(lv) == 1:
        return italic_line_above(above)
    return False


#: the fewest text-face letters a page line above a rectangle needs to speak for its context (`italic_line_above`)
ABOVE_LINE_LETTERS = 5


def italic_line_above(above: list) -> bool:
    """whether the nearest page text line in `above` (`page_above`'s band) with ABOVE_LINE_LETTERS text-face letters
    or more is mostly italic. The band's majority was the context before: where a theorem begins a line or two above,
    the upright paragraph before it and the heading outvote it (eqlists 2026-12-21: arxiv.1407.4737 p3, the band 30
    of 177 italic)"""
    rows = []
    for c in sorted(above, key=lambda c: -c[2]):        # baselines, nearest first
        if rows and abs(rows[-1][0] - c[2]) <= 0.4 * max(c[8], 1.0):
            rows[-1][1].append(c)
        else:
            rows.append([c[2], [c]])
    for _, cs in rows:
        it, n = italic_share(cs)
        if n >= ABOVE_LINE_LETTERS:
            return 2 * it > n
    return False


def page_above(ac: list, b: tuple, sz: float) -> list:
    """the page's glyphs over the width of box `b` (400 dpi px) in a band ALONE_CONTEXT_SIZES line sizes `sz` (pt)
    high above it, by their centres"""
    top, x0, x1 = b[1] / S, b[0] / S, b[2] / S
    return [c for c in ac if x0 <= (c[3] + c[5]) / 2 <= x1 and top - ALONE_CONTEXT_SIZES * sz <= (c[4] + c[6]) / 2 < top]


def italic_text_in_maths(t: str) -> str:
    """the line's \\text and \\mbox inside its maths set in the italic shape (`italic_context`)"""
    sub = lambda m: TEXT_IN_MATHS.sub(lambda a: "\\%s{\\itshape{}" % a[1], m[0])   # {}: its leading space stays
    return MATHS_SPAN.sub(sub, t)


def components(px: set) -> list:
    """8-connected components of a pixel set"""
    seen, out = set(), []
    for p in px:
        if p in seen:
            continue
        stack, comp = [p], []
        seen.add(p)
        while stack:
            x, y = stack.pop()
            comp.append((x, y))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    q = (x + dx, y + dy)
                    if q in px and q not in seen:
                        seen.add(q)
                        stack.append(q)
        out.append(comp)
    return out


def rule_like(comp: list) -> bool:
    """a horizontal rule -- fraction bar, overline, radical vinculum, underline: >= 8 px long, >= 3x as long as thick,
    at most 6 px thick (400-dpi grid). Vertical pieces are left out: in formulas they are almost always the edges of
    tall glyphs (parentheses, brackets) whose quads differ between the two fonts' metrics."""
    xs, ys = [p[0] for p in comp], [p[1] for p in comp]
    w, h = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    return w >= 8 and w >= 3 * h and h <= 6


def runs01(t: bytes) -> list:
    """(first, last) of each run of 1 in a row of 0/1 bytes"""
    out, i = [], t.find(1)
    while i >= 0:
        j = t.find(0, i)
        if j < 0:
            j = len(t)
        out.append((i, j - 1))
        i = t.find(1, j)
    return out


def and_not(t: bytes, c) -> bytes:
    """t AND NOT c, bytewise, for rows of 0/1 bytes of one length"""
    return (int.from_bytes(t, "big") & ~int.from_bytes(c, "big")).to_bytes(len(t), "big")


def comp_box(comp) -> tuple:
    """a component's box (x0, y0, x1, y1), the far ends exclusive"""
    xs, ys = [p[0] for p in comp], [p[1] for p in comp]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def same_stroke(a, b) -> bool:
    """two boxes are one stroke set a part of a pixel apart: each end and the middle height within 2 px (rule_ink's
    tol), the thickness within 1 (a 6.4 px stroke inks 6 rows or 7). Not a shorter or a thicker one, nor the next row's"""
    return (abs(a[0] - b[0]) <= 2 and abs(a[2] - b[2]) <= 2 and abs(a[1] + a[3] - b[1] - b[3]) <= 4
            and abs((a[3] - a[1]) - (b[3] - b[1])) <= 1)


def rule_components(rows: list) -> list:
    """the 8-connected components of row runs [(y, [(x0, x1), ...]), ...] (y increasing) that are horizontal strokes,
    as pixel lists in the order of their first run: those that are rule_like, or would be one set a part of a pixel
    higher or wider (>= 6 px long, >= 2x as long as thick, at most 8 px thick). The second kind is never a rule by
    itself, only what the other side's rule may turn out to be (rule_ink)"""
    runs, par = [], []

    def f(k):
        while par[k] != k:
            par[k] = par[par[k]]
            k = par[k]
        return k
    prev, prev_y = [], None
    for y, rr in rows:
        cur = []
        for x0, x1 in rr:
            k = len(runs)
            runs.append((y, x0, x1))
            par.append(k)
            cur.append(k)
        if prev_y == y - 1:
            j = 0
            for k in cur:
                _, x0, x1 = runs[k]
                while j < len(prev) and runs[prev[j]][2] < x0 - 1:
                    j += 1
                t = j
                while t < len(prev) and runs[prev[t]][1] <= x1 + 1:
                    ra, rb = f(k), f(prev[t])
                    if ra != rb:
                        par[max(ra, rb)] = min(ra, rb)
                    t += 1
        prev, prev_y = cur, y
    box = {}                                          # root -> [x0, y0, x1, y1], one pass
    for k, (y, x0, x1) in enumerate(runs):
        r = f(k)
        b = box.get(r)
        if b is None:
            box[r] = [x0, y, x1, y]
        else:
            if x0 < b[0]:
                b[0] = x0
            if x1 > b[2]:
                b[2] = x1
            b[3] = y                                  # runs come in increasing y
    keep = {r for r, b in box.items() if (b[2] - b[0] + 1) >= 6 and (b[2] - b[0] + 1) >= 2 * (b[3] - b[1] + 1)
            and b[3] - b[1] + 1 <= 8}
    groups, members = {}, {}
    for k, (y, x0, x1) in enumerate(runs):
        r = f(k)
        members.setdefault(r, []).append(k)
        if r in keep:
            groups.setdefault(r, []).extend((x, y) for x in range(x0, x1 + 1))
    out = []
    for r in sorted(members):                         # in the order of the first run; a frame as its two edges
        if r in keep:
            out.append(groups[r])
            continue
        for y0, y1 in frame_edges(box[r], [runs[k] for k in members[r]]):
            out.append([(x, y) for k in members[r] for y, x0, x1 in (runs[k],) if y0 <= y <= y1 for x in range(x0, x1 + 1)])
    return out


def frame_edges(b, rr) -> list:
    """a closed frame (a \\boxed display, \\fbox) as its top and bottom edges [(y0, y1), (y0, y1)], else []: its top and
    bottom bands each 1..6 rows of >= 90 % of its width, its left and right columns (within 6 px of its edges) inked on
    >= 90 % of its rows. A rendered frame is one connected rectangle that rule_like drops whole, where the page often
    draws four rules (J5: c57a p293's (13.9), 2 rules missing on a faithful \\boxed reading). C: inkcmp rules, the same"""
    w, h = b[2] - b[0] + 1, b[3] - b[1] + 1
    if w < 40 or h < 30:                          # a frame encloses at least a character (5a5c p4: a 16 px glyph remnant)
        return []
    rw, lh, rh = collections.Counter(), set(), set()
    for y, x0, x1 in rr:
        rw[y] += x1 - x0 + 1
        if x0 <= b[0] + 6: lh.add(y)
        if x1 >= b[2] - 6: rh.add(y)
    top, bot = b[1], b[3]
    while top <= b[3] and 10 * rw[top] >= 9 * w: top += 1
    while bot >= b[1] and 10 * rw[bot] >= 9 * w: bot -= 1
    tb, bb = top - b[1], b[3] - bot
    if 1 <= tb <= 6 and 1 <= bb <= 6 and top <= bot and 10 * len(lh & rh) >= 9 * h:
        return [(b[1], top - 1), (bot + 1, b[3])]
    return []


def rule_pixels(acrop, bpage, up, acov, bcov, region) -> tuple:
    """rule_ink's pixel stage in Python, the reference for `inkcmp rules`: per side the strokes (rule_components) of the
    ink no quad covers (A: in the region; B: the whole snippet page), each with its touch count -- the pixels with a
    4-neighbour of covered ink. A rule stands free when touch <= 0.3 of its pixels: a glyph's edge outside its quad
    (TeX's CM under a page's Times) borders glyph ink along its length, a vinculum touches its radical sign only at
    one end."""
    aw, ah, ab, cx0, cy0 = acrop
    pw, ph, pb = bpage
    xa, ya, xb, yb = region
    AW = xb - xa + 1
    am = cover_map(acov, xa, ya, AW, yb - ya + 1)
    lo, hi = max(xa, -(-(cx0 - up // 2) // up)), min(xb, (aw - 1 - up // 2 + cx0) // up)
    a_rows = []
    for y in range(ya, yb + 1):
        ty = y * up + up // 2 - cy0
        if not 0 <= ty < ah or lo > hi:
            continue
        at = ty * aw + lo * up + up // 2 - cx0
        k = (y - ya) * AW + lo - xa
        a_rows.append((y, [(lo + x0, lo + x1) for x0, x1 in
                           runs01(and_not(ab[at:at + (hi - lo) * up + 1:up].translate(INKTAB), am[k:k + hi - lo + 1]))]))

    def a_cov(x, y):
        ty = y * up + up // 2 - cy0
        return (ya <= y <= yb and lo <= x <= hi and 0 <= ty < ah and am[(y - ya) * AW + x - xa] == 1
                and ab[ty * aw + x * up + up // 2 - cx0] < INK)
    PW, PH = pw // up, ph // up
    bm = cover_map(bcov, 0, 0, PW, PH)
    b_rows = []
    for y in range(PH):
        at = (y * up + up // 2) * pw + up // 2
        b_rows.append((y, runs01(and_not(pb[at:at + (PW - 1) * up + 1:up].translate(INKTAB), bm[y * PW:(y + 1) * PW]))))

    def b_cov(x, y):
        return 0 <= x < PW and 0 <= y < PH and bm[y * PW + x] == 1 and pb[(y * up + up // 2) * pw + x * up + up // 2] < INK

    def touch(comp, cov):
        return sum(1 for x, y in comp if any(cov(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))))
    return ([(c, touch(c, a_cov)) for c in rule_components(a_rows)],
            [(c, touch(c, b_cov)) for c in rule_components(b_rows)])


def rules_job(requests: list, wd: str) -> list:
    """`inkcmp rules` for many (page pgm, ink, up, cx0, cy0, quads, region) requests at once ->
    per request [(pixels, touch)]"""
    job, last = ["INKRULES1"], None
    for pg, quads, reg in requests:
        if pg != last:
            job.append("page %s %d %d %d %d" % pg)
            last = pg
        job.append("job %d %d %d %d" % reg)
        job += ["quad %r %r %r %r" % tuple(q) for q in quads]
    job.append("end")
    own_program()
    p = tool.run([INKCMP, "rules"], input="\n".join(job) + "\n", capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("inkcmp rules: " + p.stderr.strip())
    out, cur, comp = [], None, None
    for ln in p.stdout.splitlines():
        f = ln.split()
        if f[0] == "job":
            cur = []
            out.append(cur)
        elif f[0] == "comp":
            comp = []
            cur.append((comp, int(f[2])))
        elif f[0] == "run":
            y, x0, x1 = int(f[1]), int(f[2]), int(f[3])
            comp.extend((x, y) for x in range(x0, x1 + 1))
    return out


def mathpix_tables(paths, pno: int, pw_pt: float):
    """MathPix's table regions on page pno (400 grid), from whichever of these readings is MathPix's own (a lines.json
    with no top-level "source", its pages carrying an image_id); None when none is. The judge's page side uses them
    for one thing only: whether a pair of equal long page rules is a table's (table_rules)"""
    for path in paths:
        try:
            with open(path, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        pages = d.get("pages") or []
        if "source" in d or not pages or not all("image_id" in q for q in pages):
            continue
        pg = next((q for q in pages if q.get("page") == pno), None) or (pages[pno - 1] if len(pages) >= pno else None)
        if pg is None or not pg.get("page_width"):
            return []
        k = pw_pt * S / pg["page_width"]
        out, todo = [], list(pg.get("lines", []))
        while todo:
            ln = todo.pop()
            todo += ln.get("children", []) if isinstance(ln.get("children"), list) else []
            r = ln.get("region")
            if ln.get("type") == "table" and isinstance(r, dict):
                out.append((r["top_left_x"] * k, r["top_left_y"] * k, (r["top_left_x"] + r["width"]) * k,
                            (r["top_left_y"] + r["height"]) * k))
        return out
    return None


def in_tables(tables, x, y, pad=20) -> bool:
    """(x, y) inside one of the boxes (x0, y0, x1, y1), each widened by `pad` px"""
    return any(t[0] - pad <= x <= t[2] + pad and t[1] - pad <= y <= t[3] + pad for t in tables)


def comp_centre(comp) -> tuple:
    xs, ys = [p[0] for p in comp], [p[1] for p in comp]
    return (min(xs) + max(xs) + 1) / 2, (min(ys) + max(ys) + 1) / 2


def rule_owner(comp, boxes, glyphs, inside_only=False):
    """the reading line (index into `boxes`) a page rule belongs to: the smallest box holding its centre; else the line
    of the glyph under it (an overline); else the nearest box it overlaps in x. None: no line (`inside_only`: outside
    every box)"""
    xs, ys = [p[0] for p in comp], [p[1] for p in comp]
    mnx, mxx, mxy = min(xs), max(xs), max(ys)
    cx, cy = (mnx + mxx + 1) / 2, (min(ys) + mxy + 1) / 2
    inside = [((q[2] - q[0]) * (q[3] - q[1]), li) for li, q in enumerate(boxes)
              if q[0] <= cx <= q[2] and q[1] <= cy <= q[3]]
    if inside:
        return min(inside)[1]
    if inside_only:             # one rectangle judged alone (rects.py): a rule outside it is no line's, neither the
        return None             # nearest line's nor that of a glyph below it (2103.01507 p118: a rule of the text
    below = []                  # line above, 58 px over the rectangle, went to its "(")                                         # an overline/vinculum: the line of the glyph under it
    for (c, li) in glyphs or []:
        gx0, gy0, gx1, gy1 = c[3] * S, c[4] * S, c[5] * S, c[6] * S
        if gx1 <= mnx or gx0 >= mxx + 1:
            continue
        gap = gy0 - (mxy + 1)
        if -2 <= gap <= 1.5 * max(gy1 - gy0, 4.0):
            below.append((gap, li))
    if below:
        return min(below)[1]
    best = None
    for li, q in enumerate(boxes):
        if q[2] <= mnx or q[0] >= mxx + 1:
            continue
        d = max(q[1] - cy, 0, cy - q[3])
        key = (d, (q[2] - q[0]) * (q[3] - q[1]))
        if best is None or key < best[0]:
            best = (key, li)
    return best[1] if best else None


def table_rules(rules: list, page, pair_table=None) -> set:
    """indices of rules that rule a table: long (>= 300 px) rules sharing their x span (within 3 px) with two or more
    long rules, or with one unless the two are a frame's top and bottom edges (its left and right sides inked on >= 90 % of the rows
    between them: J5's \\boxed). A table rule sits next to maths cells and passed page_rules' maths test (board
    lib:d68e0271bd4d p334: 8 booktabs rules, 2312.11532 p7: 4).

    `pair_table(a, b)`: whether two such rules (pixel lists) are a table's, from MathPix's own table regions of the
    page (`mathpix_tables`), the same for every column (coordinator, 2026-12-02). Held-out lib:a9647f8e368f p267 prints
    one formula twice, 1334 px apart: its four \\frac bars were dropped as two 2-rule tables, so every reading's correct
    bars were invented; nothing drawn from the ink alone told them from a table (four attempts, out/rules3). None (no
    MathPix reading): the rule above, unchanged"""
    aw, ah, ab = page
    ext = []
    for k, comp in enumerate(rules):
        xs, ys = [p[0] for p in comp], [p[1] for p in comp]
        if max(xs) - min(xs) + 1 >= 300:            # 1511.08771 p2709: two equal 225 px overlines are no table
            ext.append((k, min(xs), max(xs), min(ys), max(ys)))

    def inked(x, y0, y1):
        n = sum(1 for y in range(y0, y1 + 1) if any(0 <= x + d < aw and 0 <= y < ah and ab[y * aw + x + d] < INK
                                                    for d in range(-3, 4)))
        return n >= 0.9 * (y1 - y0 + 1)
    out = set()
    for a in ext:
        same = [b for b in ext if b[0] != a[0] and abs(a[1] - b[1]) <= 3 and abs(a[2] - b[2]) <= 3]
        if len(same) > 1:                            # three or more: a table, ruled or not (a frame has two edges;
            out.add(a[0])                            # a ruled table's verticals ink every pair's sides: d68e p334)
        elif same and pair_table is not None and not pair_table(rules[a[0]], rules[same[0][0]]):
            pass                                     # MathPix reads no table there
        elif same:
            b = same[0]
            top, bot = (a, b) if a[3] < b[3] else (b, a)
            if not (inked(min(a[1], b[1]), top[4] + 1, bot[3] - 1) and inked(max(a[2], b[2]), top[4] + 1, bot[3] - 1)):
                out.add(a[0])
    return out


def not_page_glyphs(comps: list, ac: list) -> list:
    """the page's rule-like components [(pixels, touch)] without a page glyph's own ink beyond its quad: joined to
    covered ink (touch > 0) and inside one glyph quad widened by OWN_PAD_A, as `glyph_piece` is on the rendered side.
    A rule stands free of glyph ink"""
    own = [(c[3] * S, c[4] * S, c[5] * S, c[6] * S) for c in ac]
    return [(comp, touch) for comp, touch in comps if not (touch > 0 and inside_quads(comp, own, OWN_PAD_A))]


#: how far a letter's ink may reach over or under its box where the page does not embed its font, in em
SUBSTITUTE_PAD = 0.15


def not_embedded(pdf: str, page: int) -> set:
    """the page's fonts whose program the PDF does not hold, by name without the subset prefix (a name some other font
    of the page also carries is left out). mutool and poppler each draw such a font in a substitute of their own, so a
    letter's box (mutool's) is not the box of its ink (poppler's)"""
    out = tool.cached(["pdffonts", "-f", str(page), "-l", str(page), pdf], (pdf,), capture_output=True, text=True).stdout
    emb = collections.defaultdict(set)
    for ln in out.splitlines()[2:]:
        m = re.match(r"(\S.*?)\s+(?:Type|TrueType|CID)\b.*\s(yes|no)\s+(?:yes|no)\s+(?:yes|no)\s+\d+\s+\d+\s*$", ln)
        if m:
            emb[m[1].split("+")[-1]].add(m[2])
    return {n for n, e in emb.items() if e == {"no"}}


def ink_commands(text: str):
    """the boxes (x0, y0, x1, y1), 400 grid, where a drawing command of one page of `mutool trace` may leave ink: a
    fill's, part by part; a stroke's, segment by segment, half its width wider; an image's. Not a fill or stroke too
    light to be ink at INK (the grey ground of a box). A command that is not read counts as everywhere, and so does a
    shading or a pattern, whose place the trace does not give: None then, and where there is no page at all"""
    if "<page" not in text or re.search(r"<(?:fill_shade|tile|begin_tile)\b", text):
        return None
    out = []
    try:
        for kind, attr, body in PATH.findall(text):
            a, b, c, d, e, f = (float(v) for v in re.search(r'transform="([^"]+)"', attr)[1].split())
            space, ink = re.search(r'colorspace="([^"]*)"', attr), re.search(r' color="([^"]*)"', attr)
            if space and ink and space[1] in ("DeviceGray", "DeviceRGB") and 255 * min(map(float, ink[1].split())) >= INK + 1:
                continue
            w = re.search(r'linewidth="([^"]+)"', attr)
            pad = float(w[1]) / 2 * max(math.hypot(a, b), math.hypot(c, d)) if w else 0.0
            parts = []                                       # per subpath its steps, each the points it goes by
            for n, at in STEP.findall(body):
                v = {k: float(q) for k, q in re.findall(r'(\w+)="([^"]+)"', at)}
                pts = [(v["x" + k] * a + v["y" + k] * c + e, v["x" + k] * b + v["y" + k] * d + f)
                       for k in ("", "1", "2", "3") if "x" + k in v]
                if n == "moveto" or not parts:
                    parts.append([])
                if n == "closepath":
                    pts = [parts[-1][0][0]]
                parts[-1].append(pts)
            for steps in parts:
                if kind == "fill" or len(steps) == 1:
                    groups = [[q for pts in steps for q in pts]]
                else:
                    groups = [[p[-1]] + q for p, q in zip(steps, steps[1:])]
                for q in groups:
                    xs, ys = [x for x, _ in q], [y for _, y in q]
                    out.append(tuple(v * S for v in (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)))
        for t in IMAGE.findall(text):
            a, b, c, d, e, f = (float(v) for v in t.split())
            xs, ys = [e, a + e, a + c + e, c + e], [f, b + f, b + d + f, d + f]
            out.append(tuple(v * S for v in (min(xs), min(ys), max(xs), max(ys))))
    except (TypeError, ValueError, KeyError, IndexError):
        return None
    return out


def letter_ink(comps: list, ac: list, fonts: set, drawn) -> tuple:
    """(the page's rule-like components [(pixels, touch)] that are no letter's own ink, Counter of font -> those that
    are). A letter's own ink, all three: it is joined to covered ink; every column of it lies over letters in `fonts`
    (not_embedded) whose box it leaves by SUBSTITUTE_PAD em at most, up or down; no drawing command is there (`drawn`,
    ink_commands; None: not known, so each stays a bar). Held-out lib:482886358b85 p1, whose 6 fonts are not embedded:
    the tops of 559 small letters, 5 to 7.4 px over their boxes, were 559 missing bars in every column"""
    took = collections.Counter()
    if not fonts or drawn is None:
        return comps, took
    own = [(c[3] * S, c[4] * S, c[5] * S, c[6] * S, SUBSTITUTE_PAD * c[8] * S, c[7].split("+")[-1]) for c in ac
           if c[7].split("+")[-1] in fonts]
    out = []
    for comp, touch in comps:
        x0, y0, x1, y1 = comp_box(comp)
        over = [q for q in own if q[0] - OWN_PAD_A < x1 and q[2] + OWN_PAD_A > x0 and q[1] - q[4] <= y0 and y1 <= q[3] + q[4]]
        if (touch > 0 and over
                and all(any(q[0] - OWN_PAD_A <= x and x + 1 <= q[2] + OWN_PAD_A for q in over) for x in range(x0, x1))
                and not any(q[0] - 2 < x1 and q[2] + 2 > x0 and q[1] - 2 < y1 and q[3] + 2 > y0 for q in drawn)):
            took[max(over, key=lambda q: min(q[2], x1) - max(q[0], x0))[5]] += 1
        else:
            out.append((comp, touch))
    return out, took


def page_rules(comps: list, ac: list, page=None, pair_table=None) -> list:
    """the page's rules, from the page alone (J9): of the rule-like components of the ink no page glyph quad covers
    ([(pixels, touch)] over the whole page), those free of glyph ink (touch <= 30 %) that are maths -- a maths-font glyph
    overlaps them in x within 1.5 of its heights above or below (a fraction bar, an overline, a vinculum, a frame's
    edge), or glyphs of any face lie within 1.5 heights above and below (a fraction of text digits, Libertine's maths),
    or glyphs within half their height span >= 80 % of it (an overline over text italic). Before, a page rule was
    looked for only in the reading's own formula lines and boxes, so a reading that typed a formula as text was not
    charged for its rules (2103.01507 p118: MathPix rules_a 0, ours 26)"""
    mf = MATHFONT + r"|MSBM|MSAM|EUF|EUS"
    gl = [(c[3] * S, c[4] * S, c[5] * S, c[6] * S, bool(re.search(mf, c[7]))) for c in ac if c[5] > c[3]]
    out = []
    for comp, touch in comps:
        if touch > 0.3 * len(comp):
            continue
        xs, ys = [p[0] for p in comp], [p[1] for p in comp]
        x0, x1, y0, y1 = min(xs), max(xs) + 1, min(ys), max(ys) + 1
        maths, above, below, tight = False, [], [], []
        # "tight" is half the TALLEST glyph over the component: an underline sits at a fixed depth under the baseline,
        # so an x-height letter is further from it in its own heights than a tall one (lib:c9daf79960c3 p68 L17: under
        # \\underline{Map} the a, 18.5 px over a 30 px glyph, was not tight, and M and p covered 74 % of the bar)
        tall = max((g[3] - g[1] for g in gl if g[2] > x0 and g[0] < x1), default=4.0)
        for gx0, gy0, gx1, gy1, m in gl:
            if gx1 <= x0 or gx0 >= x1:
                continue
            gh = max(gy1 - gy0, 4.0)
            gap = max(gy0 - y1, y0 - gy1)
            if m and gap <= 1.5 * gh:
                maths = True
                break
            if gap <= 1.5 * gh:                       # 1805.01788 p3: a Libertine \\frac's denominator 25 px under
                (above if gy1 <= (y0 + y1) / 2 else below).append((max(gx0, x0), min(gx1, x1)))   # its bar, 22 px tall
            if gap <= 0.5 * max(gh, tall):
                tight.append((max(gx0, x0), min(gx1, x1)))

        def cover(spans):
            n, end = 0.0, x0
            for a, b in sorted(spans):
                if b > end:
                    n += b - max(a, end)
                    end = b
            return n
        # a fraction's numerator or denominator spans most of its bar; a running head's rule has the page number over
        # it and the first line under it, 5 % of its width (RE4B-DE p559)
        # an overline or underline over text letters: a glyph within half its height of it, spanning >= 80 % of it
        # (lib:3fe71b4ef018 p328: Times-Italic Q-bars, 8 px over a 47 px Q, 40 of 47 px)
        if (maths or (above and below and max(cover(above), cover(below)) >= 0.5 * (x1 - x0))
                or cover(tight) >= 0.8 * (x1 - x0)):
            out.append(comp)
    if page is not None:
        drop = table_rules(out, page, pair_table)
        out = [c for k, c in enumerate(out) if k not in drop]
    return out


#: how far a rendered glyph's own ink may poke out of its quad (px, 400 grid) and still be that glyph's on the J10 path:
#: measured 1.25 (0864 p4 L168, small-caps R and E set upright for a rotated label) and 1.11 (its minus); at 1 px they
#: were invented rules in two columns (board102); 2.1 to 3.5 (held-out lib:b5bb54d3f554 p163: the stand-in's sigma and
#: asterisk, mathptmx's for MathTime's, stroke past their own advance boxes, read as 7 invented rules in our column). A
#: free bar beside a glyph (touch 0) is a rule at any pad: only ink joined to the glyph's is its own
OWN_PAD = 4
#: the same for a PAGE glyph, whose quad comes from the PDF's advance box: measured 3.6 and 4.4 (0864 p4 L168 and L169,
#: the rotated italic F of F^_0 reaches past its quad's top, a 9 x 3 piece joined to it read as a page rule, missing in
#: every column)
OWN_PAD_A = 5


def inside_quads(comp, quads, pad) -> bool:
    """a component's pixels all inside one quad (x0, y0, x1, y1), each widened by `pad` px"""
    xs, ys = [p[0] for p in comp], [p[1] for p in comp]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs) + 1, max(ys) + 1
    return any(q[0] - pad <= x0 and x1 <= q[2] + pad and q[1] - pad <= y0 and y1 <= q[3] + pad for q in quads)



def bar_on_ink(page, g) -> bool:
    """a vertical bar's place on the page holds a drawn stroke of its height, as a rule pairs with a rule: within 6 px
    of the bar's centre a column of ink at most 6 px wide inked on >= 80 % of the bar's rows (400 grid). A drawn
    evaluation bar is thicker and longer than CMSY's | and would never pair on ink (lib:2ffb2566c9f4 p78: XOR 257)"""
    aw, ah, ab, _ = page
    x0, y0, x1, y1 = g[3] * S, g[4] * S, g[5] * S, g[6] * S
    cx, rows = int((x0 + x1) / 2), range(max(0, int(y0)), min(ah, int(y1) + 1))
    best = 0
    for x in range(max(0, cx - 6), min(aw - 6, cx + 6)):
        n = 0
        for y in rows:
            run = [ab[y * aw + xx] < INK for xx in range(x - 1, x + 7) if 0 <= xx < aw]
            n += any(run[1:-1]) and not (run[0] and run[-1])      # ink here, and no wider than 6 px
        best = max(best, n)
    return len(rows) > 0 and best >= 0.8 * len(rows)

def accent_on_ink(page, g, xor: int) -> bool:
    """an accent's place on the page holds ink: its quad (+1 px, 400 grid) has at least half as many inked pixels as
    the pair's XOR. The XOR of a thin accent against blank paper is a stroke 2 px thick, under THRESHOLD's solid
    count, so an accent the reading added over a bare letter paired with nothing and passed (eqlists 2103.01507 p118:
    the page's `X|Z`, read `\\hat X|\\hat Z` with five hats, residual 0, xor 29 solid 2 each, 0 px of page ink). Against
    the XOR, not the quad's area: a 9 pt hat that matches the page (board 0864 p4 L41: xor 4 and 10) inks under a
    tenth of its quad, and a vector arrow's quad is 1 px wide (heldout2 0210081 p11)"""
    aw, ah, ab, _ = page
    x0, y0 = max(0, int(g[3] * S) - 1), max(0, int(g[4] * S) - 1)
    x1, y1 = min(aw - 1, int(g[5] * S) + 1), min(ah - 1, int(g[6] * S) + 1)
    if x1 < x0 or y1 < y0:
        return xor <= 0
    n = sum(1 for y in range(y0, y1 + 1) for v in ab[y * aw + x0: y * aw + x1 + 1] if v < INK)
    return n >= 0.5 * xor

#: characters whose whole glyph is a vertical bar: paired on the page's ink where it has no glyph (`bars_on_ink`)
BARS = frozenset("|\u2223\u2225\u2016") | {"&#x2223;", "&#x2225;", "&#x2016;"}
#: characters whose whole glyph is a horizontal bar: on the rendered side, ink inside one's own quad is the glyph (J10)
DASHES = frozenset("-\u2010\u2011\u2012\u2013\u2014\u2212_") | {"&#x2010;", "&#x2013;", "&#x2014;", "&#x2212;"}


#: glyphs whose origin is no baseline: an extension font hangs them from where they are cut (cmex's fences, radicals and
#: big operators), and a pairing can give one fence another's place. By character too: STIX, MathTime and KaTeX keep
#: theirs in fonts of other names
HUNG = frozenset("()[]{}|/\\\u2016\u2223\u2225\u27e6\u27e7\u27e8\u27e9\u2329\u232a\u2308\u2309\u230a\u230b\u221a\u2210\u220f"
                 "\u2211\u222b\u222c\u222d\u222e\u222f\u2230\u22c0\u22c1\u22c2\u22c3\u2a00\u2a01\u2a02\u2a04\u2a06"
                 + "".join(map(chr, range(0x239b, 0x23b4))))                     # 239B..23B3: the pieces of tall ones


def hung(g) -> bool:
    """g's origin says nothing of the row it stands in (HUNG)"""
    return html.unescape(g[0]) in HUNG or bool(EXT_FONT.search(g[7] or ""))


#: how far a fraction's numerator and denominator stand from its bar, at most: 1.3 em of 10 pt, in px of the 400 grid
FRACTION_GAP = 72


def snippet_rows(boxes: list, bars: list) -> tuple:
    """(row of each box, row of each bar) of a rendered formula: the rows of a display stand apart, so boxes that share
    a height are one row. boxes (x0, y0, x1, y1), bars (x0, x1, y), px. A numerator or denominator shares none with the
    rest: what stands over or under the bars of one height alone, within FRACTION_GAP, is theirs. Any other bar goes
    with the nearest box it stands over or under: an overline with its letters, not with the row above"""
    spans = []                                           # [top, bottom, {boxes}, {bars}]
    for k in sorted(range(len(boxes)), key=lambda k: boxes[k][1]):
        if spans and boxes[k][1] <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], boxes[k][3])
            spans[-1][2].add(k)
        else:
            spans.append([boxes[k][1], boxes[k][3], {k}, set()])
    root = list(range(len(spans)))

    def find(n):
        while root[n] != n:
            n = root[n]
        return n
    at = {}
    for j, (x0, x1, y) in enumerate(bars):
        level = [q for q in bars if abs(q[2] - y) <= 3]
        theirs = lambda n: all(any(boxes[k][0] < q[1] and boxes[k][2] > q[0] for q in level) for k in spans[n][2])
        through = [n for n, v in enumerate(spans) if v[0] <= y <= v[1]]
        up = [n for n, v in enumerate(spans) if v[1] < y and y - v[1] <= FRACTION_GAP][-1:]
        down = [n for n, v in enumerate(spans) if v[0] > y and v[0] - y <= FRACTION_GAP][:1]
        join = through + [n for n in up + down if theirs(n)]
        if not through and len(join) < 2:                # no fraction: an overline or underline
            over = [k for k, q in enumerate(boxes) if q[0] < x1 and q[2] > x0] or range(len(boxes))
            near = min(over, key=lambda k: max(boxes[k][1] - y, y - boxes[k][3], 0))
            join = [n for n, v in enumerate(spans) if near in v[2]]
        for n in join[1:]:
            root[find(n)] = find(join[0])
        at[j] = join[0]
    of = {k: find(n) for n, v in enumerate(spans) for k in v[2]}
    return [of[k] for k in range(len(boxes))], [find(at[j]) for j in range(len(bars))]


def level_row(rows: list, yb: float) -> list:
    """the row of paired glyphs (lists of (page glyph, reading glyph)) a top-level bar at the height `yb` (px, rendered)
    goes with. A fraction bar stands on the maths axis, a quarter of an em over its row's baseline: the longest row that
    lies so, be it an = alone, but no script (a * of 6 pt beside 9 pt: held-out fncom p3). Else the commonest (an
    overline's superscript neighbours are not its row: 2103.01507). A row of fences alone counts only where nothing
    else does (hung): the two brackets of a matrix outvoted the = of its line, and a right 1/4 stood 17 px high
    (arxiv.2004.05631v1 p89, eqlists 2026-12-13)"""
    rows = [r for r in rows if not all(hung(pb) for _, pb in r)] or rows
    em = lambda r: statistics.median(pb[8] for _, pb in r) * S
    full = 0.9 * max(map(em, rows))
    axis = [r for r in rows if em(r) >= full
            and abs(statistics.median(pb[2] * S for _, pb in r) - yb - 0.25 * em(r)) <= 0.06 * em(r)]
    return max(axis or rows, key=len)


#: a rendered fraction bar this many px (400 dpi) off its own numerator and denominator is a finding (`bar_shift`)
#: From the authors' own TeX against the print, set before any reading was looked at (2026-12-14): 660 T1 records drawn at
#: random, 1121 bars with a numerator and a denominator, the largest 0.89 off, p99 0.74. Either raster rounds a bar's
#: middle by half a pixel, so a right pair is at most 1 off and one 3 px off at least 2
BAR_SHIFT = 1.5
#: how far apart (px) two bars may be and still be the same bar to bar_shift
BAR_NEAR = 6


def bar_shift(ya: float, box: tuple, real: list, ours: bool = True) -> float | None:
    """how far (px, + is lower on the rendered side) a rendered fraction bar `box` sits off the page's bar, whose middle
    is at ya, measured against the fraction's own numerator and denominator: the paired glyphs (page, rendered) over and
    under it in x, the row nearest the bar on either side, each carried to the page by its own offset. The smaller of
    the two where both say the same direction, else 0: a numerator set higher than the page's moves one side only, and
    a line set higher moves none. 0 without glyphs on both sides (a root's bar, an overline), or where the nearest row on
    a side starts two glyph heights or more from the bar (an underline, the next line under it). None: a fraction whose
    height cannot be checked, as either row has no glyph in one font on page and rendering, or the line has one in a
    face TeX lacks (not `ours`): another maths font has its own numerator, denominator and axis heights (board
    lib:3fe71b4ef018 p328, MathTime set with CM's: both rows up to 2.9 px off, three right bars findings)"""
    bare = lambda c: PREFIX.sub("", c[7].split("+")[-1]).upper()    # a subset's prefix stands without its + too
    same = lambda pa, pb: bare(pa) == bare(pb)
    yb, off = (box[1] + box[3]) / 2, []
    # (baseline, page offset, one font, gap from the bar to the glyph's near edge, its height), px from the bar's middle
    inside = [(pb[2] * S - yb, (pa[2] - pb[2]) * S, same(pa, pb),
               yb - max(pb[2], pb[6]) * S if pb[2] * S <= yb else pb[4] * S - yb, (max(pb[2], pb[6]) - pb[4]) * S)
              for pa, pb in real if box[0] <= (pb[3] + pb[5]) / 2 * S <= box[2]]
    over, under = [x for x in inside if x[0] <= 0], [x for x in inside if x[0] > 0]
    if not over or not under:
        return 0.0
    rows = []
    for side, nearest in ((over, max), (under, min)):
        at = nearest(x[0] for x in side)
        rows.append([x for x in side if abs(x[0] - at) < 2])
    # a fraction's numerator and denominator stand at the bar (a display denominator's x 0.6 of its height under it); a
    # row further than two glyphs of the smaller side is another line's (T1 arxiv.0903.2087 p12: \underline under a
    # subscript c 20 px tall, the gather*'s next line, a \big) 79 px tall, 148 px under it)
    if max(min(x[3] for x in row) for row in rows) > 2 * min(max(x[4] for x in row) for row in rows):
        return 0.0
    for row in rows:
        if not ours or not any(x[2] for x in row):
            return None
        off.append(yb + statistics.median(x[1] for x in row) - ya)
    return 0.0 if off[0] * off[1] <= 0 else min(off, key=abs)


def rule_ink(i, b, ca, cb, pairs, acrop, bpage, res, out, pad=1, tol=2, boxes=None, glyphs=None, display=False,
             up=UP, stage=None, inside_only=False, a_page=None, a_owner=None, tables=None, a_seen=None,
             shafts=(), kept_boxes=None, known=None):
    """Non-glyph ink of a formula line (rules, fraction bars, radical vincula), page against rendering.
    - page rules: the page's ink in the line box (+4 px) that none of the page's own glyph quads covers;
    - rendered rules: the snippet page's ink that no glyph covers, where a paired glyph's cover is its PARTNER's page
      quad mapped back by that pair's own offset (TeX's quads differ: its M reaches up over an \\overline) and an
      unpaired rendered glyph's cover is its own quad;
    - each rendered rule moves into the page's frame by the offset of the paired glyph nearest it in x (displayed
      maths is spaced differently, so one offset for the line misplaces its parts);
    - a page rule less than half explained by rendered rule ink within `tol` px is MISSING, a rendered rule with no
      page partner INVENTED;
    - neither is said where the other side has that very stroke (`same_stroke`: its ends, height and thickness) and only
      did not take it for a rule (rule_like's limits, page_rules' maths and table tests): each side is classified on its
      own raster, and a limit falls on either side of a part of a pixel. `a_seen`: the boxes of the page's strokes free
      of glyph ink, found once from the page. Rules are horizontal (`rule_like`). 400-dpi grid. A page rule over an accent already
      measured on ink (\\bar over a drawn \\overline) is that accent's partner and is skipped."""
    aw, ah, ab, cx0, cy0 = acrop
    pw, ph, pb = bpage
    ids_a = {(c[0], c[1]) for c in ca}
    real = [(pa, pbb) for pa, pbb in pairs if (pa[0], pa[1]) in ids_a]
    if not real:
        return
    offs = sorted(((pbb[3] + pbb[5]) / 2 * S, pa[1] * S - pbb[1] * S, pa[2] * S - pbb[2] * S) for pa, pbb in real)
    # a rendered rule moves by the x offset of the paired glyph nearest in x, and by the y offset of the glyphs on the
    # line's baseline (the page's commonest origin y): a fraction bar sits on the maths axis, while its nearest glyph
    # is its own numerator or denominator, which a reading of the wrong style moves (board34 lib:6d90e8d27b8b p174
    # L14: the page's \tfrac read as \frac, its four bars set 17 px above or 14 px below the page's single axis)
    split = {}

    def own_row(bar, bars):
        """(the paired glyphs, the bars) of the display row a rendered bar stands in. `bar` may be a stroke that is no
        rule (same_stroke's): it is in no list of bars, and gets its row beside them"""
        if not bars or bar is None:
            return real, bars
        every = bars if any(q is bar for q in bars) else [*bars, bar]
        key = None if every is bars else bar
        if key not in split:
            split[key] = snippet_rows([tuple(v * S for v in pb[3:7]) for _, pb in real], every)
        of, at = split[key]
        n = at[next(k for k, q in enumerate(every) if q is bar)]
        return [x for x, m in zip(real, of) if m == n] or real, [q for q, m in zip(every, at) if m == n]

    def baseline_dy(bar, bars):
        """the y offset of the row a rendered bar sits over: the glyphs under no other bar than the ones enclosing
        it, grouped by page origin y, and of their rows (two glyphs at least, where any has two) the one nearest the
        bar on the rendered side when it is nested, its commonest row when it is not. A numerator or denominator
        is never a top-level bar's baseline (board
        lib:3fe71b4ef018 p328 L20: its big numerator is the commonest row, and its offset put the main bar 14 px
        low), and a fraction nested in a numerator takes the numerator's row (the same line's 1/4).

        All of it within the bar's own row of the display (snippet_rows): the page may set the rows closer than the
        reading does. Told by x alone, a bar of one row enclosed another row's, and an overline took the offset of the
        row with the most glyphs (board 1511.08771 p2709: 8 false findings, 16 px)."""
        x0, x1, yb = bar
        real, bars = own_row(bar, bars)
        inside = lambda pb, q: pb[3] * S < q[1] and pb[5] * S > q[0]
        # wider than it by more than a pixel or two: TeX sets a nested fraction 1.2 pt in at each end, and two bars of
        # one width are a numerator's and a denominator's, each taken for the other's frame before. No glyph was left
        # beside them then, and the nearest row of the line stood in (held-out lib:7e9f02b4f39f p287: the brackets of
        # tan^2(a/2) for the row of "1 -", the bar 4 px low, a formula lost in ours and in MathPix)
        enclosing = [q for q in bars if q is not bar and q[0] <= x0 and q[1] >= x1 and q[1] - q[0] > x1 - x0 + 4]
        others = [q for q in bars if q is not bar and q not in enclosing]
        free = [(pa, pb) for pa, pb in real if not inside(pb, bar) and not any(inside(pb, q) for q in others)
                and all(inside(pb, q) for q in enclosing)] or real
        rows = collections.defaultdict(list)
        for pa, pb in free:
            rows[round(pa[2], 1)].append((pa, pb))
        if enclosing:                                # nested: the enclosing numerator's (or denominator's) row
            beside = [pb for _, pb in free if all((pb[2] * S > q[2]) == (yb > q[2]) for q in enclosing)]
            if all(hung(pb) for pb in beside):       # fences alone are no row, and the pairing may have given one
                rows = collections.defaultdict(list)     # another's place (held-out lib:f0f0b38843de p2: the inner
                for pa, pb in [x for x in real if not any(inside(x[1], q) for q in bars)] or real:   # bars 48 px low)
                    rows[round(pa[2], 1)].append((pa, pb))
            big = [r for r in rows.values() if len(r) >= 2] or list(rows.values())
            row = min(big, key=lambda r: abs(statistics.median(pb[2] * S for _, pb in r) - yb))
        else:
            row = level_row(list(rows.values()), yb)
        return statistics.median(pa[2] * S - pb[2] * S for pa, pb in row)

    def offset_at(xb, bar=None, bars=()):
        return min(offs, key=lambda o: abs(o[0] - xb))[1], baseline_dy(bar, bars)
    covered = lambda q, x, y: any(r[0] <= x + 0.5 <= r[2] and r[1] <= y + 0.5 <= r[3] for r in q)
    acov = [(c[3] * S - pad, c[4] * S - pad, c[5] * S + pad, c[6] * S + pad) for c in ca]
    accq = []
    for pa, _ in pairs:
        if (pa[0], pa[1]) in ids_a:
            continue
        gh = max((pa[6] - pa[4]) * S, 4.0)
        acov.append((pa[3] * S - pad, pa[4] * S - pad, pa[5] * S + pad, pa[6] * S + pad))
        accq.append((pa[3] * S - tol, pa[4] * S - 1.5 * gh, pa[5] * S + tol, pa[6] * S + 1.5 * gh))
    used_b = {id(pbb) for _, pbb in pairs}
    bcov = []
    for pa, pbb in pairs:                                 # the partner's quad, in B's frame
        ox, oy = pa[1] * S - pbb[1] * S, pa[2] * S - pbb[2] * S
        bcov.append((pa[3] * S - ox - pad, pa[4] * S - oy - pad, pa[5] * S - ox + pad, pa[6] * S - oy + pad))
    bcov += [(c[3] * S - pad, c[4] * S - pad, c[5] * S + pad, c[6] * S + pad) for c in cb if id(c) not in used_b]
    # the page's ink in the line box (+4 px, + ext rows), and the whole snippet page, sampled at the 400 grid's
    # pixel centres of a render `up` times finer: the ink no glyph quad covers, as rule-like components with the
    # count of their pixels that border covered ink. `stage` (side, quads, region) -> [(pixels, touch)] does this
    # elsewhere (`inkcmp rules`); without it, here.
    ext = max(4, int(0.6 * (b[3] - b[1])))     # an overline over a tight box lies above it; owner() keeps the
    ya, yb, xa, xb = int(b[1]) - ext, int(b[3]) + ext, int(b[0]) - 4, int(b[2]) + 4   # neighbours' rules out
    PW, PH = pw // up, ph // up
    if stage is not None:
        a_comps = stage("A", acov, (xa, ya, xb, yb)) if a_page is None else []
        b_comps = stage("B", bcov, (0, 0, PW - 1, PH - 1))
    else:
        a_comps, b_comps = rule_pixels(acrop, bpage, up, acov, bcov, (xa, ya, xb, yb))
    b_comps = not_shafts(b_comps, shafts)           # the reading's drawn arrows are compared as arrows
    b_strokes = b_comps
    if a_seen is None:
        a_seen = [comp_box(comp) for comp, touch in a_comps if touch <= 0.3 * len(comp)]
    a_comps, b_comps = ([(c, t) for c, t in comps if rule_like(c)] for comps in (a_comps, b_comps))
    # inline maths: only rules over the maths -- overlapping a maths-font glyph in x (a footnote rule above a
    # "^3" line is not part of a formula); in display lines every rule counts
    # The page decides what is maths: a rendered glyph whose page partner is a maths glyph is maths too, whatever its
    # own face (MathTime is set by mathptmx in Times italic and Symbol: board18 lib:c57ac038ae5f p293 L5 and L27 read
    # their \frac bars missing)
    mf = MATHFONT + r"|MSBM|MSAM|EUF|EUS"
    mx_a = [(c[3] * S, c[5] * S) for c in ca if re.search(mf, c[7])]
    mx_b = ([(c[3] * S, c[5] * S) for c in cb if re.search(mf, c[7])]
            + [(pbb[3] * S, pbb[5] * S) for pa, pbb in pairs if re.search(mf, pa[7])])
    over_maths = lambda comp, mx: display or any(r[0] < max(p[0] for p in comp) + 1 and r[1] > min(p[0] for p in comp)
                                                for r in mx)
    # a piece of a rendered glyph's own ink that its partner's quad leaves out: inside the glyph's own quad and joined
    # to covered ink (p293: StandardSymL's alpha reaches 4 px above MathTime's, a 14 x 3 cap touching on 7 px). A rule
    # stands free of glyph ink (an overline under TeX's tall M quad: touch 0) or leaves the quad (a fraction bar).
    op = OWN_PAD if a_page is not None else pad       # J10 path: OWN_PAD; the render route keeps its pad
    own_b = [(c[3] * S, c[4] * S, c[5] * S, c[6] * S) for c in cb]
    glyph_piece = lambda comp, touch: touch > 0 and inside_quads(comp, own_b, op)
    b_rules, in_dash = [], lambda comp: False
    if a_page is None:
        kept = [comp for comp, touch in b_comps
                if touch <= 0.3 * len(comp) and over_maths(comp, mx_b) and not glyph_piece(comp, touch)]
    else:                                   # J10: the page side's own rule (page_rules) on the rendered side, with the
        partner = {id(pbb): pa for pa, pbb in pairs}       # reading's glyphs; one whose page partner is maths-font is
        gb = [c if not (id(c) in partner and re.search(mf, partner[id(c)][7]))   # maths, as before. Bars over text
              else c[:7] + (partner[id(c)][7],) + c[8:] for c in cb]              # digits paired with nothing
        dash_b = [(c[3] * S, c[4] * S, c[5] * S, c[6] * S) for c in cb if c[0] in DASHES]
        in_dash = lambda comp: inside_quads(comp, dash_b, op)    # a misplaced hyphen's own ink (c9da p68 MathPix L23)
        # a pair on one snippet is a table's where MathPix reads a table at this line's place on the page (tables:
        # MathPix's table regions, 400 grid; None: no MathPix reading, as before)
        lt = (None if tables is None else
              (lambda ra, rb, t=in_tables(tables, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2): t))
        kept = page_rules([(comp, touch) for comp, touch in b_comps if not glyph_piece(comp, touch)
                           and not in_dash(comp)], gb,
                          (pw, ph, pb) if up == 1 else None, lt)   # (1511.08771 p2709's 8 overlines: 8 missing)
    if kept_boxes is not None:
        kept_boxes += [comp_box(c) for c in kept]
    bars = [(min(p[0] for p in c), max(p[0] for p in c) + 1, (min(p[1] for p in c) + max(p[1] for p in c) + 1) / 2)
            for c in kept]

    def on_page(comp, bar):
        xs = [p[0] for p in comp]
        dx, dy = offset_at((min(xs) + max(xs)) / 2, bar, bars)
        return [(round(x + dx), round(y + dy)) for x, y in comp]
    b_rules = [on_page(comp, bar) for comp, bar in zip(kept, bars)]
    b_seen = None                                      # the rendered strokes that are no rules, on the page's frame
    b_map = {p for comp in b_rules for p in comp}
    near = lambda pts, x, y: any((x + ddx, y + ddy) in pts for ddx in range(-tol, tol + 1) for ddy in range(-tol, tol + 1))
    a_rules = ([c for c, touch in a_comps if touch <= 0.3 * len(c) and over_maths(c, mx_a)] if a_page is None
               else a_page)                          # a_page: the page's rules, found once from the page (J9)
    a_map = {p for comp in a_rules for p in comp}
    if known is not None:                         # for the drawn strokes: the rules of both sides, on the page
        for k, c in enumerate(a_rules):                  # this line's, and the other lines'
            mine = boxes is None or (rule_owner(c, boxes or [b], glyphs, inside_only) if a_owner is None else a_owner[k]) == i
            known[0 if mine else 3].append(comp_box(c))
        known[1].extend(comp_box(c) for c in b_rules)
    said = set()                                       # the rules that are a finding already
    owner = lambda comp: rule_owner(comp, boxes or [b], glyphs, inside_only)
    for k, comp in enumerate(a_rules):
        if boxes is not None and (owner(comp) if a_owner is None else a_owner[k]) != i:
            continue                                       # another line's rule (a_owner: once per page, J9)
        if any(covered(accq, x, y) for x, y in comp):
            if a_page is not None:
                res["rules_a"] += 1                        # a page rule all the same: explained, not missing
            continue                                       # the partner of an accent measured on ink
        res["rules_a"] += 1
        if sum(1 for x, y in comp if near(b_map, x, y)) < 0.5 * len(comp):
            if b_seen is None:                         # a rendered rule is no witness: it has had its place above, and
                ruled = {comp_box(c) for c in kept}    # one bar of the reading never answers for two of the page
                b_seen = [comp_box(on_page(c, (x0, x1, (y0 + y1) / 2))) for c, touch in b_strokes
                          if touch <= 0.3 * len(c) and not glyph_piece(c, touch) and not in_dash(c)
                          for x0, y0, x1, y1 in (comp_box(c),) if (x0, y0, x1, y1) not in ruled]
            if any(same_stroke(comp_box(comp), q) for q in b_seen):
                continue
            res["rules_missing"] += 1
            said.add(id(comp))
            xs, ys = [p[0] for p in comp], [p[1] for p in comp]
            print(f"R L{i} missing {min(xs)} {min(ys)} {max(xs) + 1} {max(ys) + 1} {len(comp)}", file=out)
            if known is not None:
                known[2].append(comp_box(comp))
    for comp in b_rules:
        if (sum(1 for x, y in comp if near(a_map, x, y)) < 0.5 * len(comp)
                and not any(same_stroke(comp_box(comp), q) for q in a_seen)):
            res["rules_invented"] += 1
            xs, ys = [p[0] for p in comp], [p[1] for p in comp]
            said.add(id(comp))
            print(f"R L{i} invented {min(xs)} {min(ys)} {max(xs) + 1} {max(ys) + 1} {len(comp)}", file=out)
            if known is not None:
                known[2].append(comp_box(comp))
    # two bars that explain each other may still be 3 px apart in height: half of a bar 2 to 3 px thick lies within tol
    # (not on a line with a glyph in a face TeX lacks: its maths font has heights of its own, whatever the digits' font).
    # A line with a fraction whose bar is not checked so counts in lines_bar_unchecked, or its "exact" would read as
    # "bar checked"
    ours = not any(unsettable(pa[7]) for pa, _ in real)
    unchecked = False
    for comp, own in zip(b_rules, kept):
        q = comp_box(comp)
        mate = next((c for c in a_rules if id(c) not in said and abs(comp_box(c)[1] + comp_box(c)[3] - q[1] - q[3]) <= 2 * BAR_NEAR
                     and min(comp_box(c)[2], q[2]) - max(comp_box(c)[0], q[0])
                     >= 0.7 * max(comp_box(c)[2] - comp_box(c)[0], q[2] - q[0])), None)
        if id(comp) in said or mate is None:
            continue
        p = comp_box(mate)
        off = bar_shift((p[1] + p[3]) / 2, comp_box(own), real, ours)
        unchecked = unchecked or off is None
        # further off than a partner is looked for, the page's bar is another one (its line's offset led here): the check
        # above has said what is missing
        if off is not None and BAR_SHIFT <= abs(off) <= BAR_NEAR:
            for word, r, c in (("missing", p, mate), ("invented", q, comp)):
                res["rules_" + word] += 1
                print(f"R L{i} {word} {r[0]} {r[1]} {r[2]} {r[3]} {len(c)}", file=out)
                if known is not None:
                    known[2].append(r)
    if unchecked:
        res["lines_bar_unchecked"] += 1


def same_letter(t: str, tb: str, sa: str, sb: str) -> bool:
    """two characters the faces can tell apart only by style: one unknown (U+FFFD, a glyph without a character map: the
    faces decide, as before), or one letter in two cases where a side is small caps (the page's small capital t and a
    reading's T: small caps lost, board 1805.01788 p3, Gemma4, 11 such t)"""
    if "&#xfffd;" in (t, tb):
        return True
    return "c" in sa + sb and len(t) == len(tb) == 1 and t.lower() == tb.lower()


def finding(t: str, tb: str, sa: str, sb: str, um: int, trusted: bool = False, right: bool = False) -> str:
    """what a flagged pair counts as: "glyph", "style", "undecided" or nothing. Another character is a glyph finding whatever the two
    faces (T-0158 gate: a reading's b for the page's a, the page in LinLibertineI and the snippet in LibertineMathMI,
    read as style and left the residual 0); the same character in another face is style (bold or italic lost); the
    same character in the same face is a glyph finding unless the face cannot be set (unmeasurable).
    In such a face the ink is the stand-in's. Another character there is a glyph finding where the page's glyph name
    confirms the page's (`trusted`: planted e -> c in MyriadPro, Optima, TimesNewRomanPSMT were counted as nothing), and
    nothing where it is the same drawing spelled otherwise (`one_drawing`) or the shape says the reading is `right`
    (`stand_in_tells`). Else nobody can tell a misreading from a wrong text layer: "undecided", neither right nor wrong
    (coordinator, 2026-12-14: a planted 8 for the 5 of lib:2e7715ad935a p202, MathTime Pro, counted as nothing)"""
    if um and not trusted and t != tb and ("&#xfffd;" in (t, tb) and sa == sb or not same_letter(t, tb, sa, sb)):
        return "" if right or one_drawing(t, tb) else "undecided"
    if t != tb and not same_letter(t, tb, sa, sb):
        return "glyph"
    # in a face TeX cannot set, the stand-in's fonts are not named as maths (mathptmx's Nimbus italic and
    # StandardSymL for MathTime's MTMI and MTSY), so x alone is the judge's, not the reading's: held-out
    # lib:a30b60dd1ebb p16, 145 MTMI letters xi against i and 49 MTSY symbols x against -, in both columns
    bare = lambda f: f.replace("x", "").replace("-", "")
    if sa != sb and not (um and bare(sa) == bare(sb)):
        return "style"
    return "" if um else "glyph"


def in_order(to: list, A: list, B: list, cand) -> list:
    """the matching `to` (index pairs into the page's A and the rendered B, one character) with no two pairs crossed
    along a row, as far as the pairs `twins` allows (cand) have it: of two page glyphs on one baseline (0.1 em) whose
    partners stand on one baseline too, the left one takes the left partner. `))` is two glyphs 0.35 em apart, one column to `twins`; where the line has drifted by
    more than that, both pairings are equally long and the last thousandth of a point in y chose (held-out
    lib:8ca48a6a4709 p130, MathPix's \\left( ... \\right): a step of 0.399 em at `)` and 0.600 at the stop, both false)"""
    to = list(to)
    row = lambda p, q: abs(p[2] - q[2]) <= 0.1 * max(min(p[8], q[8]), 1.0)
    swapped = True
    while swapped:                                   # each swap raises the sum of x times partner's x: it ends
        swapped = False
        for m in range(len(to)):
            for n in range(m + 1, len(to)):
                (i, j), (k, o) = to[m], to[n]
                if row(A[i], A[k]) and row(B[j], B[o]) and (A[i][1] - A[k][1]) * (B[j][1] - B[o][1]) < 0 \
                        and (i, o) in cand and (k, j) in cand:
                    to[m], to[n] = (i, o), (k, j)
                    swapped = True
    return to


def twins(pairs: list, ua: list, ub: list) -> tuple:
    """pairs of one character re-paired by place. The sequence pairing reads a line in x order, so the same character
    in two rows at one x (a fraction's numerator and denominator, a sum's upper and lower limit, a matrix's rows)
    pairs in whichever order the x sort left it, and each takes the other's partner (board 1805.01788 p3 L19: the l of
    both limits; lib:4859edad9294 p1287 L19: the commas of three rows); and a page glyph of the row above, inside the
    region, can take a rendered glyph whose own page partner is left unpaired (p1287 L25: u, b, r of "number" 14.4 pt
    above it). Per character, over its paired and unpaired glyphs, the nearest page and rendered glyphs pair first,
    the rendered ones carried into the page by the line's median offset, as many pairs as the character had, each
    rendered glyph only with a page glyph in its partner's column (half the glyph's size in x); kept only where that
    shortens the character's total distance. Glyphs it leaves out are unpaired. Two of one row on both sides keep
    their order (`in_order`)."""
    if not pairs:
        return pairs, ua, ub
    dx, dy = (statistics.median(a[1] - b[1] for a, b in pairs), statistics.median(a[2] - b[2] for a, b in pairs))
    dist = lambda a, b: math.hypot(a[1] - b[1] - dx, a[2] - b[2] - dy)
    by = collections.defaultdict(list)
    for k, (a, b) in enumerate(pairs):
        if a[0] == b[0]:
            by[a[0]].append(k)
    spare_a, spare_b = collections.defaultdict(list), collections.defaultdict(list)
    for c in ua:
        spare_a[c[0]].append(c)
    for c in ub:
        spare_b[c[0]].append(c)
    out, ua, ub = list(pairs), list(ua), list(ub)
    for t, ks in by.items():
        if len(ks) + len(spare_a[t]) + len(spare_b[t]) < 2:      # one pair and no spare: nothing to choose
            continue
        A = [pairs[k][0] for k in ks] + spare_a[t]
        B = [pairs[k][1] for k in ks] + spare_b[t]
        # only page glyphs stacked at one x trade partners: a rendered glyph keeps to the column of its partner (a
        # spare one, of where the offset carries it); along a line the x order is right, and the offset drifts
        # where the reading's words differ (board 0864 p4 Gemma4 L45: v, a, e taken from their own words)
        col = [pairs[k][0][1] for k in ks] + [b[1] + dx for b in spare_b[t]]
        # the least total distance over as many pairs as the character had: a best matching of that size, not the
        # nearest pair first (audit A17's follow-up: greedy was longer in 2,787 of 20,000 random stacks)
        cand = {(i, j): dist(a, b) for i, a in enumerate(A) for j, b in enumerate(B)
                if abs(a[1] - col[j]) <= 0.5 * max(a[8], 1.0)}
        top = max(cand.values(), default=0.0) + 1.0
        to = best_matching(len(A), len(B), {e: 1.0 - d / top for e, d in cand.items()}, limit=len(ks))
        to = in_order(to, A, B, cand)
        if len(to) < len(ks) or sum(dist(A[i], B[j]) for i, j in to) >= sum(dist(pairs[k][0], pairs[k][1]) for k in ks) - 1e-6:
            continue
        for k, (i, j) in zip(ks, to):
            out[k] = (A[i], B[j])
        ids_a = {id(A[i]) for i, _ in to}
        ids_b = {id(B[j]) for _, j in to}
        ua = [c for c in ua if id(c) not in ids_a] + [c for c in A if id(c) not in ids_a and c[0] == t and
                                                      not any(c is s for s in spare_a[t])]
        ub = [c for c in ub if id(c) not in ids_b] + [c for c in B if id(c) not in ids_b and c[0] == t and
                                                      not any(c is s for s in spare_b[t])]
    return out, ua, ub


def placed(pairs: list, near: int = 4, window: int = 24) -> list:
    """per pair, how far the reading set it above or below where the page says it belongs, as a share of the page
    glyph's size. A pair's vertical origin offset (page minus rendered, pt) is compared with two references: the
    median offset of its `near` nearest pairs on the page (centre distance, among the `window` pairs either side in
    page x order), and the median offset of the whole line; the share is the smaller of the two differences, signed.
    Each pair is compared lying on its own origin, so without this a script on the wrong side of its base reads as
    equal ink (T-0158 J1, arxiv.1710.04811: \\bigr)_{2} for the page's \\right)^2 scored 0). Both references,
    because either alone blames the wrong glyph: a sum whose limits moved is off from its neighbours (the limits) but
    not from the line (board 1805.01788 p3 L18); a region's second row set at another leading is off from the line
    but not from its neighbours. A line of fewer than 3 pairs has no neighbours to say so: all 0."""
    if len(pairs) < 3:
        return [0.0] * len(pairs)
    cens = [((a[3] + a[5]) / 2, (a[4] + a[6]) / 2) for a, _ in pairs]   # once: 28 million lambda calls before
    order = sorted(range(len(pairs)), key=lambda k: cens[k][0])
    rank = {k: r for r, k in enumerate(order)}
    off = [a[2] - b[2] for a, b in pairs]
    whole = statistics.median(off)
    out = []
    for k, (a, _) in enumerate(pairs):
        x, y = cens[k]
        r = rank[k]
        cand = [j for j in order[max(0, r - window):r + window + 1] if j != k]
        cand.sort(key=lambda j: (cens[j][0] - x) ** 2 + (cens[j][1] - y) ** 2)
        local = statistics.median(off[j] for j in cand[:near])
        d = min(off[k] - local, off[k] - whole, key=abs)
        out.append(d / max(a[8], 1.0))
    return out


#: the widest gap past a neighbour's quad a spacing command makes, in em: \\qquad is 2. Wider is an alignment's column
#: gap (align* spreads its columns to the line width; 1411.5002's γ^μ = ...,  γ^μγ_ν: 11 em on the page, 44 em in
#: an align* line box: steps of -7 to +44 em demoted 39 of eqlists' hs-a-4d2 author records)
HGAP = 2.5


def hplaced(pairs: list, skip: set = frozenset(), ca: list = (), cb: list = ()) -> list:
    """per pair, how far the reading set it right (+) or left (-) of where its left neighbour on the page says it
    belongs, as a share of the page glyph's size: its neighbour's x origin offset (page minus rendered) less its own.
    The neighbour is the nearest pair to its left in page x whose baseline is within half an em of its own (the same
    visual row: a script's is; a quad is no guide, mupdf's are ink-tight and a comma's barely meets its digit's), and
    so in the reading, left of it there too. A spacing error is one step: every glyph after a \\quad set for a
    \\qquad moves together, so the step is charged to the first glyph after it, once. 0 where no neighbour (or
    `skip`), and where the gap holds more than the space: a neighbour whose page and reading glyphs differ in width
    (a stand-in's metrics: MathTime brackets against CMEX's), a glyph pdftotext could not name (U+FFFD, an
    extensible piece whose metrics nothing here knows), a glyph of the page's line (`ca`) on any row between
    the two (the gap then spans a fraction's or a matrix's width, which its faces set), or a reading glyph (`cb`)
    paired with nothing between them on its row (a glyph finding already), or a gap past the neighbour wider than
    HGAP on either side (an alignment's column gap, which its environment and line width set). On the 47 heldout157 pages the 4da2158
    check put up, 7 of 20 steps at 0.33-0.37 em and 5 of 20 at 0.37-0.5 were widths, 10 of 20 over 1.1 em had a
    glyph between; with widths and unpaired glyphs guarded, 3 of 20 at 0.33-0.37 still spanned a fraction or a
    matrix column (gaps of 0.65-4.2 em)"""
    paired = {id(x) for x, _ in pairs} | {id(y) for _, y in pairs}
    lb = [c for c in cb if id(c) not in paired]
    out = []
    for k, (a, b) in enumerate(pairs):
        if id(a) in skip:
            out.append(0.0)
            continue
        cx = (a[3] + a[5]) / 2
        best = None
        for j, (p, q) in enumerate(pairs):
            if j == k or id(p) in skip:
                continue
            px = (p[3] + p[5]) / 2
            if px >= cx:
                continue
            if abs(a[2] - p[2]) >= 0.5 * max(a[8], p[8], 1.0):   # its baseline within half an em: scripts in,
                continue                                         # a fraction's other half out
            if abs((a[2] - b[2]) - (p[2] - q[2])) >= 0.5 * max(a[8], 1.0) or q[1] >= b[1]:   # and so in the
                continue      # reading, in the same order: a pair whose partner sits on another row, or across its
                              # neighbour's (two equal glyphs paired crosswise read 0 by ink), says nothing of the gap
            if best is None or px > best[0]:
                best = (px, j)
        if best is None:
            out.append(0.0)
            continue
        p, q = pairs[best[1]]
        z = max(a[8], 1.0)
        if abs((p[5] - p[3]) - (q[5] - q[3])) > 0.02 * z or "&#xfffd;" in a[0] + b[0] + p[0] + q[0] or \
                max(a[1] - p[5], b[1] - q[5]) > HGAP * z or \
                any(p[1] < c[1] < a[1] for c in ca) or \
                any(q[1] < c[1] < b[1] and abs(c[2] - b[2]) < 0.5 * z for c in lb):
            out.append(0.0)
            continue
        out.append(((p[1] - q[1]) - (a[1] - b[1])) / z)   # + where the reading's gap is wider
    return out


def excused(t: str, tb: str, sa: str, sb: str, fa: str, kind: str) -> str | None:
    """a finding on a reading right by text, not by ink (coordinator, 2026-12-06): the formula stays non-exact, and
    is counted "right by text" where every finding on it is excused. Of one character only (another character is
    the reading's), a glyph or style finding (g, s):
      delimiter   a non-letter whose faces differ only by the maths mark or italic (bold alike), or any non-letter
                  of a MathTime page font, which the judge has none of: a parenthesis's face is the font set's or the
                  page's, never a reading's choice (eqlists final-clean: 280 of 402 style findings, 113 MathTime's)
      maths_text  a letter whose faces differ only by the maths mark: maths italic where the page has text italic
                  (Palladio italic against PazoMath, CMSSI against CMMI: 105 of the 402)
    None otherwise"""
    if kind not in ("g", "s") or t != tb:
        return None
    c = html.unescape(t)
    if len(c) != 1:
        return None
    bold = lambda f: "b" in f
    if not c.isalpha():
        if re.search(MATHTIME, fa.split("+")[-1]):
            return "delimiter"
        if kind == "s" and bold(sa) == bold(sb):
            return "delimiter"
        return None
    if kind == "s" and sa.replace("x", "") == sb.replace("x", ""):
        return "maths_text"
    return None


#: the maths italic of an older newtxmath[libertine]: the page's maths letters in LinLibertineI (5, 7), a design TeX
#: no longer ships; today's LibertineMathMI is another (eqlists 2006.07859, 1909.00741, 1911.08378: v, i, n, j, x, l,
#: y, u flagged on right readings; Libertine's T1 italic is further still, 2006.07859 p18: 8 to 13 letters flagged
#: per rectangle against 0 to 3)
LEGACY_ITALIC = re.compile(r"^LinLibertineI\d*$")
LEGACY_SIZE = 0.1


def read_face(i: int, t: str, fb: str, za, zb) -> str:
    """`F L<i> <A char> <B font> <B size / A size>` after a flagged pair's G line and its H and E lines (2026-12-23,
    coordinator): the reading's own face and size, which the G line does not carry, so a same letter and style whose ink
    differs reads as a size (a script level, ratio far from 1) or a face (ratio near 1, another font). A line of its own,
    not fields on G: eqlists and the board read G's kind as its last field. The ratio is of the two stext font sizes,
    `-` where either side has none"""
    ratio = f"{zb / za:.3f}" if za and zb else "-"
    return f"F L{i} {t} {fb or '-'} {ratio}"


def legacy_italic(t: str, tb: str, sa: str, sb: str, fa: str, za: float, zb: float) -> bool:
    """a pair whose ink cannot say whether the reading is right: one letter on both sides, faces that differ only by
    the maths mark, the page's in LEGACY_ITALIC, both at one size (within LEGACY_SIZE: a script read as a base letter
    is still a finding). A wrong letter in that face is not one (coordinator, 2026-12-08)"""
    c = html.unescape(t)
    return (t == tb and len(c) == 1 and c.isalpha() and "x" in sa + sb and sa.replace("x", "") == sb.replace("x", "")
            and bool(LEGACY_ITALIC.match(PREFIX.sub("", fa.split("+")[-1])))
            and za > 0 and zb > 0 and abs(za / zb - 1) <= LEGACY_SIZE)


def maths_face(t: str, sa: str, sb: str, fa: str, fb: str) -> bool:
    """a pair's other face is a maths letter's face error: one letter (Latin or Greek), set by the page in a
    maths-letter font (MATHLETTER, lmodern's LMMathItalic) or by the reading in maths (its glyph marked, MathsFont).
    Digits and punctuation are not: upright in text and maths alike, their face is the text faces' question
    (1511.08771 p2709: 1626 bold table digits and parens, CMBX10, counted as maths by a reading-span rule, 0.0004 ->
    0.65). Nor is a letter the reading set in maths in the page's face but for x, the maths fonts' own mark: that is
    the judge's stand-in, not the reading's error (MathTime's MTMI x against mathptmx's Nimbus italic x, board
    lib:3fe71b4ef018 p328: 17 of ours' 40). Nor any letter of a MathTime page (MATHTIME): the judge has no font that
    draws its faces, and mathptmx, its stand-in, has no bold maths italic, so a right \\boldsymbol{x} reads xbi against
    i (board lib:c57ac038ae5f p293: 92 such, 6/6 formulas -> 0/6)"""
    c = html.unescape(t)
    if not (len(c) == 1 and c.isalpha()) or re.search(MATHTIME, fa):
        return False
    marked = getattr(fb, "maths", False)
    if marked and sa.replace("x", "") == sb.replace("x", ""):
        return False
    return bool(marked or re.search(MATHLETTER + "|LMMathItalic", fa.split("+")[-1]))


#: one design in several programs: the judge sets a reading in the program TeX has, the page prints another (cm-super's
#: SFRM for CMR under T1, URW's clones for Times and Helvetica). A same-character pair's ink then measures the two
#: programs, not the reading (2026-12-23, coordinator: 249 of 1884 "face" findings on states 188/189q, four columns,
#: e.g. CMR10 -> SFRM1000, Times-Italic -> NimbusRomNo9L-ReguItal). (regex, design); a face's weight and slant are
#: part of its key, so bold read as regular stays a finding. NOT here: CMSS -> SFRM (sans against roman) and Times
#: against CM, which are two designs
DESIGNS = [(r"^(?:CMR|SFRM)$", "cm-r"), (r"^(?:CMBX|SFBX)$", "cm-bx"), (r"^(?:CMTI|SFTI)$", "cm-ti"),
           (r"^(?:CMBXTI|SFBI)$", "cm-bxti"), (r"^(?:CMSL|SFSL)$", "cm-sl"), (r"^(?:CMTT|SFTT)$", "cm-tt"),
           (r"^(?:CMSS|SFSS)$", "cm-ss"), (r"^(?:CMSSBX|SFSX)$", "cm-ssbx"), (r"^(?:CMSSI|SFSI)$", "cm-ssi"),
           (r"^(?:Times-Roman|TimesNewRoman(?:PSMT)?|NimbusRomNo9L-Regu|NimbusRoman-Regular|AdvTimes)$", "times-r"),
           (r"^(?:Times-Italic|TimesNewRoman(?:PS)?-ItalicMT|NimbusRomNo9L-ReguItal|NimbusRoman-Italic|AdvTimes-i)$",
            "times-i"),
           (r"^(?:Times-Bold|TimesNewRoman(?:PS)?-BoldMT|NimbusRomNo9L-Medi|NimbusRoman-Bold|AdvTimes-b)$", "times-b"),
           (r"^(?:Times-BoldItalic|TimesNewRoman(?:PS)?-BoldItalicMT|NimbusRomNo9L-MediItal|NimbusRoman-BoldItalic)$",
            "times-bi"),
           (r"^(?:Helvetica|Arial(?:MT)?|NimbusSanL-Regu|NimbusSans-Regular)$", "helv-r"),
           (r"^(?:Helvetica-Bold|Arial-Bold(?:MT)?|NimbusSanL-Bold|NimbusSans-Bold)$", "helv-b"),
           (r"^(?:Symbol|StandardSymL)$", "symbol"), (r"^LinLibertine[OT]$", "libertine-r"),
           (r"^LinLibertine[OT]I$", "libertine-i"), (r"^LinLibertine[OT]B$", "libertine-b")]
#: two font sizes are one where their ratio is within this of 1 (the F line's size test; a script level is 0.7)
SAME_SIZE = 0.1
#: a subset tag glued to the name, without its "+" (PygvssCMSY9, KhnwyxTimes-Roman)
GLUED_TAG = re.compile(r"^[A-Z][a-z]{5}(?=[A-Z])")


def same_design(fa: str, fb: str, za: float = 0.0, zb: float = 0.0) -> bool:
    """the page's font and the font the reading was set in are two programs of one design (DESIGNS), and not one
    program: a pair in one program is measured as before (its ink says the reading's glyph is another). `za`, `zb`:
    the two font sizes (stext, bp), given: they must agree within SAME_SIZE, so a reading's wrong size stays its finding
    ({\\Large glyph} in SFRM against the page's CMR10)"""
    if (za or zb) and not (za and zb and abs(zb / za - 1) <= SAME_SIZE):
        return False
    def names(f):
        f = re.sub(r"\d+$", "", f.split("+")[-1])
        return (f, GLUED_TAG.sub("", f))
    def key(f):
        for g in names(f):
            for r, d in DESIGNS:
                if re.match(r, g):
                    return d
        return None
    if set(names(fa)) & set(names(fb)):
        return False
    ka = key(fa)
    return ka is not None and ka == key(fb)


def count(res, t: str, tb: str, sa: str, sb: str, fa: str, flag: bool, pl: float, stand: bool = False,
          maths: bool = False, shape: int | None = None, trusted: bool = False, own: bool = False,
          hpl: float = 0.0, unmapped: bool = False, right: bool = False, word: str = "", scanned: bool = False,
          peer: bool = False, design: bool = False) -> str:
    """one judged pair into the page's counts: flagged by its ink, a glyph or style finding by `finding`; a pair
    whose ink agrees but which sits more than PLACE of its size off its place (`placed`) is a glyph finding and
    `misplaced`, in an unmeasurable face too: its place is read from the page's text, not from a font program; one
    more than HPLACE off its left neighbour's step (`hplaced`, `hpl`) likewise, and `misspaced`.
    A style finding on a maths letter (`maths`, maths_face) is a glyph finding, counted also as `maths_style`: a
    maths letter in the wrong face is ink the reading got wrong, as a wrong letter is (S2, 2026-11-30: nine pages
    whose \\mathrm x against the page's italic x read better than the plain x, the face being free). Text faces stay
    style findings.
    A MathTime Pro 2 page glyph (`shape` given: `wild_shape`, WILD) is judged by its shape alone, whatever the two
    characters and faces: from MARGIN on it is another symbol, a glyph finding (counted also as `wildcard_flagged`
    among the page's `wildcard` pairs); it is measured, not unmeasurable. Below it two different characters are still
    a finding, or undecided, where the shape and the page's text layer say so (`word`: `wild_word`).
    `unmapped`: a stand-in page's glyph in a face no family sets (STATUS OK_STANDIN): counted as `unmapped`, judged
    as an unmeasurable face's (a wrong character only where trusted, no shape; its place as any glyph's); it stays
    in the residual's denominator (coordinator, 2026-12-11)
    `own`: the face is set in the page's own program (ownfont), so it is measured even where TeX has no copy of it
    (held-out lib:434944130896 p5: Times New Roman's own program set every line, and 70 of 227 planted wrong
    letters went uncharged as "unmeasurable").
    `right`: the shape says the reading is right and the page's text layer wrong (`stand_in_tells`).
    `scanned`: the page draws no text of its own, only an image under an invisible text layer (`no_drawn_text`). A glyph
    finding there with the page's character is "undecided by ink" (`undecided_ink`, kind u, out of the residual): the
    ink is a scan's, set against a re-render in another design, so it cannot tell a right reading from a wrong one
    (coordinator, 2026-12-16: 20,091 such findings on 9 board pages, three readings alike; page-own templates and
    label-free clustering both missed the gate, geo/scan)
    `peer`: another reading of the page (`peer_reads`) has this pair's reading character at this page glyph. On a
    scanned page a glyph finding of another character is then undecided by ink too: two readings agree against the
    text layer, which is an OCR's (coordinator, 2026-12-16: by eye, BH3 p91 MathPix 41 of 41 and BH1-9add65ca p113
    59 of 61 such findings were the layer's error). Two readings that share one error become undecided, not right
    `design`: the page's font and the reading's are two programs of one design (same_design). A glyph finding there
    with the same character and style is undecided (kind u, `undecided`, out of the residual): its ink measures the two
    programs (2026-12-23, coordinator: "a stand-in face is not the reader's face error"). Only a flagged pair: an
    unflagged one was measured and agreed, and stays in the denominator
    Returns what was counted for the pair, the G line's last field: g (glyph finding), s (style finding), u (undecided:
    `finding`; JUDGE1 carries its count where there is one), - (none; so a flagged pair of one character in a face TeX
    cannot set, J4)"""
    res["glyphs"] += 1
    if shape is not None:
        res["wildcard"] += 1
        if word == "undecided" and shape < MARGIN:
            res["flagged"] += 1
            res["undecided"] += 1
            return "u"
        if shape >= MARGIN or word:
            res["flagged"] += 1
            res["wildcard_flagged"] += 1
            res["glyph"] += 1
            return "g"
        flag, stand = False, False
        fa = ""                                 # measured: its place below, as any measured glyph's
    um = (unsettable(fa) and not own) or stand  # stand: the setter's glyph from another design (setter.stand_in)
    if stand:
        res["stand_in"] += 1
    res["unmeasurable"] += um
    if unmapped:                                # (only a stand-in page's JUDGE1 carries the field)
        res["unmapped"] += 1
    if flag:
        res["flagged"] += 1
        kind = finding(t, tb, sa, sb, um or unmapped, trusted, right)
        if kind == "style" and maths:
            res["maths_style"] += 1
            kind = "glyph"
        if scanned and kind == "glyph" and (html.unescape(t) == html.unescape(tb) or peer):
            res["undecided_ink"] += 1
            return "u"
        if design and kind == "glyph" and sa == sb and html.unescape(t) == html.unescape(tb):
            res["undecided"] += 1
            return "u"
        if kind:
            res[kind] += 1
        return {"glyph": "g", "style": "s", "undecided": "u"}.get(kind, "-")
    if abs(pl) > PLACE:
        res["flagged"] += 1
        res["misplaced"] += 1
        res["glyph"] += 1
        return "g"
    if abs(hpl) > HPLACE:
        res["flagged"] += 1
        res["misspaced"] += 1
        res["glyph"] += 1
        return "g"
    return "-"


def peer_reads(a_pdf: str, pno: int, peers: list, wd: str, route: str, setter: bool) -> list:
    """each peer reading's character at each page glyph it pairs, {(x0, y0, x1, y1, page character): its
    character}, from the G lines of its own judgement (its own work dir under `wd`, its own pdflatex run)"""
    maps = []
    for n, pth in enumerate(peers):
        buf = io.StringIO()
        judge(a_pdf, pno, pth, os.path.join(wd, "peer-read-%d" % n), out=buf, route=route, setter=setter)
        maps.append({tuple(g[12:16]) + (g[2],): g[3] for g in (ln.split() for ln in buf.getvalue().splitlines())
                     if g and g[0] == "G" and len(g) >= 18})
    return maps


def pbox(c, dx: float = 0.0, dy: float = 0.0) -> str:
    """a glyph's quad box (pt, shifted by dx dy) as "x0 y0 x1 y1" in the R lines' frame: the page at 400 dpi, whole
    pixels, outward"""
    return (f"{math.floor((c[3] + dx) * S)} {math.floor((c[4] + dy) * S)} "
            f"{math.ceil((c[5] + dx) * S)} {math.ceil((c[6] + dy) * S)}")

#: an accent on ink whose quad overlaps a page accent's by more than this (IoU) lands on that accent, not on glyphless
#: ink. Only accents are asked: an accent stands close over its base letter, whose quad may meet it
ACCENT_ON_GLYPH = 0.3


def iou_quads(a, b, dx: float = 0.0, dy: float = 0.0) -> float:
    """intersection over union of two glyphs' quads, b's carried by (dx, dy) (pt)"""
    x0, y0, x1, y1 = b[3] + dx, b[4] + dy, b[5] + dx, b[6] + dy
    iw = min(a[5], x1) - max(a[3], x0)
    ih = min(a[6], y1) - max(a[4], y0)
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw * ih
    union = (a[5] - a[3]) * (a[6] - a[4]) + (x1 - x0) * (y1 - y0) - inter
    return inter / union if union > 0 else 0.0


def best_matching(na: int, nb: int, edges: dict, limit: int | None = None) -> list:
    """a bipartite matching of most pairs and, among those, the largest total weight; edges {(i, j): w}, 0 < w <= 1.
    Successive shortest paths (Bellman-Ford, the graph is a line's leftovers: a few nodes) on costs -(BIG + w): each
    augmentation adds a pair, so the count is maximal before any weight counts. Deterministic for a given numbering;
    the caller numbers the nodes canonically, so the input order cannot change the answer (audit A17). `limit`: stop
    at that many pairs; successive shortest paths leave the best matching of each size, so it is the best of that size"""
    BIG = 1000.0
    mate_a, mate_b = [-1] * na, [-1] * nb
    adj = [[] for _ in range(na)]
    for (i, j), w in sorted(edges.items()):
        adj[i].append((j, -(BIG + w)))
    while True:
        # Bellman-Ford from a virtual source to every free a; residual: a->b on a non-matched edge, b->a on a matched one
        INF = float("inf")
        da, db = [INF] * na, [INF] * nb
        pa, pb = [-1] * na, [-1] * nb                 # predecessor of a (a b), of b (an a)
        for i in range(na):
            if mate_a[i] < 0:
                da[i] = 0.0
        for _ in range(na + nb + 1):
            changed = False
            for i in range(na):
                if da[i] == INF:
                    continue
                for j, c in adj[i]:
                    if mate_a[i] == j:
                        continue
                    if da[i] + c < db[j] - 1e-12:
                        db[j], pb[j], changed = da[i] + c, i, True
            for j in range(nb):
                i = mate_b[j]
                if i >= 0 and db[j] != INF:
                    c = next(c for jj, c in adj[i] if jj == j)
                    if db[j] - c < da[i] - 1e-12:
                        da[i], pa[i], changed = db[j] - c, j, True
            if not changed:
                break
        free = [j for j in range(nb) if mate_b[j] < 0 and db[j] < INF]
        if not free or (limit is not None and sum(m >= 0 for m in mate_a) >= limit):
            break
        j = min(free, key=lambda j: (db[j], j))
        if db[j] >= 0:
            break
        while j >= 0:                                 # flip the path
            i = pb[j]
            nj = mate_a[i]
            mate_a[i], mate_b[j] = j, i
            j = pa[i] if nj >= 0 else -1
            if nj >= 0:
                mate_b[nj] = -1 if mate_b[nj] == i else mate_b[nj]
    return [(i, mate_a[i]) for i in range(na) if mate_a[i] >= 0]


def uncrossed(pairs, ca, cb) -> list:
    """wildcard pairs (`wild`) of one column taken crosswise, swapped: two page glyphs one over the other within half
    the smaller's width in x, whose partners, carried into the page by the line's offset (b_to_a), sit nearer in y the
    other way round. In x order a stack pairs as its x sort left it (\\binom{q}{2}'s q and 2, 1 px apart in x on
    lib:2e7715ad935a p202 L35, each paired with the other's partner), and a wildcard's character cannot say which"""
    if len(pairs) < 2:
        return pairs
    dx, dy = b_to_a(pairs, ca, cb)
    out = list(pairs)
    cy = lambda c, d=0.0: (c[4] + c[6]) / 2 + d
    cx = lambda c: (c[3] + c[5]) / 2
    for k in range(len(out)):
        for j in range(k + 1, len(out)):
            (a1, b1), (a2, b2) = out[k], out[j]
            if not (wild(a1[7]) and wild(a2[7])) or abs(cx(a1) - cx(a2)) > 0.5 * min(a1[5] - a1[3], a2[5] - a2[3]):
                continue
            now = abs(cy(a1) - cy(b1, dy)) + abs(cy(a2) - cy(b2, dy))
            if abs(cy(a1) - cy(b2, dy)) + abs(cy(a2) - cy(b1, dy)) < now:
                out[k], out[j] = (a1, b2), (a2, b1)
    return out


def wildcards(pairs, ua, ub, ca, cb, near: int = 4) -> tuple:
    """a line's MathTime Pro 2 page glyphs (`wild`) placed: crossed pairs of one column swapped (`uncrossed`), a
    wildcard's partner of another character exchanged for an unpaired rendered glyph at under half the distance, and
    the wildcards the pairings left unpaired paired with the still unpaired rendered glyphs at their place (their
    character is their code: D for =). A rendered glyph is carried into the page by the offset of the `near` pairs by character nearest the page glyph along the line (the
    line's median offset where there are none): a reading that sets a line wider than the page (\\binom for the page's
    small parentheses, lib:2e7715ad935a p202 L35) drifts along it. A page glyph and a rendered one pair where either
    one's quad holds the other's centre; the pairs are a best matching (most pairs, then the largest total IoU). A
    wildcard nothing rendered sits on stays unpaired: the reading lost a symbol"""
    if not any(wild(c[7]) for c in ca):
        return pairs, ua, ub
    pairs = list(uncrossed(pairs, ca, cb))
    sure = [(a, b) for a, b in pairs if not wild(a[7]) or a[0] == b[0]]
    whole = b_to_a(pairs, ca, cb)

    def offset(a):                                  # the rendered line carried onto the page near a
        ax = (a[3] + a[5]) / 2
        loc = sorted(sure, key=lambda p: abs((p[0][3] + p[0][5]) / 2 - ax))[:near]
        return ((statistics.median(p[0][1] - p[1][1] for p in loc), statistics.median(p[0][2] - p[1][2] for p in loc))
                if loc else whole)
    gap = lambda a, b, d: math.hypot((a[3] + a[5] - b[3] - b[5]) / 2 - d[0], (a[4] + a[6] - b[4] - b[6]) / 2 - d[1])
    # a wildcard's partner by order gives way to an unpaired rendered glyph at under half its distance: order alone
    # cannot choose between two rendered glyphs a wildcard pairs with alike (the last of "(q,2)" against "(q,2)+")
    for k, (a, b) in enumerate(pairs):
        if wild(a[7]) and a[0] != b[0] and ub:
            d = offset(a)
            u = min(ub, key=lambda c: gap(a, c, d))
            if gap(a, u, d) < 0.5 * gap(a, b, d):
                pairs[k] = (a, u)
                ub = [c for c in ub if c is not u] + [b]
    W = [c for c in ua if wild(c[7])]
    if not W or not ub:
        return pairs, ua, ub
    key = lambda c: (c[0], c[3], c[4], c[5], c[6], c[1], c[2])
    A, B = sorted(W, key=key), sorted(ub, key=key)
    inside = lambda q, x, y: q[3] <= x <= q[5] and q[4] <= y <= q[6]
    edges = {}
    for i, a in enumerate(A):
        ax, ay = (a[3] + a[5]) / 2, (a[4] + a[6]) / 2
        dx, dy = offset(a)
        for j, b in enumerate(B):
            bx, by = (b[3] + b[5]) / 2 + dx, (b[4] + b[6]) / 2 + dy
            bq = (None, None, None, b[3] + dx, b[4] + dy, b[5] + dx, b[6] + dy)
            if inside(a, bx, by) or inside(bq, ax, ay):
                edges[(i, j)] = max(iou_quads(a, b, dx, dy), 1e-6)
    if not edges:
        return pairs, ua, ub
    got = best_matching(len(A), len(B), edges)
    ia, ib = {id(A[i]) for i, _ in got}, {id(B[j]) for _, j in got}
    return (list(pairs) + [(A[i], B[j]) for i, j in got], [c for c in ua if id(c) not in ia],
            [c for c in ub if id(c) not in ib])


def coincident(pairs, ua, ub, ca, cb) -> tuple:
    """the last pass over a line's leftovers (J11): a page glyph and a rendered one of the same character whose quads,
    the rendered one carried into the page by the line's offset (b_to_a), overlap by at least half their union are a
    pair. The order-based pairings can leave such a pair behind when the reading orders a formula's parts otherwise
    (lib:3fe71b4ef018 p328 L20: its 2s paired crosswise, and the page's 2 and the reading's, 1 px apart, both unpaired).
    The pairs are a best matching (most pairs, then the largest total IoU), not a greedy choice: audit A17's 2x2 case,
    IoU A1-B1 .667, A1-B2 .538, A2-B1 .667, A2-B2 .176, has two pairs where greedy found one"""
    if not ua or not ub:
        return pairs, ua, ub
    dx, dy = b_to_a(pairs, ca, cb)
    key = lambda c: (c[0], c[3], c[4], c[5], c[6], c[1], c[2])
    A, B = sorted(ua, key=key), sorted(ub, key=key)          # canonical numbering: the input order does not matter
    edges = {}
    for i, a in enumerate(A):
        for j, b in enumerate(B):
            if a[0] == b[0]:
                w = iou_quads(a, b, dx, dy)
                if w >= 0.5:
                    edges[(i, j)] = w
    if not edges:
        return pairs, ua, ub
    got = best_matching(len(A), len(B), edges)
    ia, ib = {id(A[i]) for i, _ in got}, {id(B[j]) for _, j in got}
    return (list(pairs) + [(A[i], B[j]) for i, j in got], [c for c in ua if id(c) not in ia],
            [c for c in ub if id(c) not in ib])


def b_to_a(pairs, ca, cb) -> tuple:
    """the reading's frame -> the page's (pt) for one line: the median origin offset of its pairs; with no pair, the
    offset that lays the rendered glyphs' extent's top left on the page glyphs'"""
    if pairs:
        return (statistics.median(a[1] - b[1] for a, b in pairs), statistics.median(a[2] - b[2] for a, b in pairs))
    return (min(c[3] for c in ca) - min(c[3] for c in cb), min(c[4] for c in ca) - min(c[4] for c in cb))

def bands(cs: list) -> list:
    """a line's glyphs cut into horizontal bands: glyphs whose quads overlap in y chain into one band (scripts join
    their base); the bands top to bottom, each its glyphs in x order"""
    # a glyph more than twice the line's median height (a matrix's parentheses, a big operator) chains nothing: it
    # spanned every row of eqlists final-clean lib:c40541b7c020 p151's 8x8 matrix into one band; it joins the band
    # its centre falls in
    if not cs:
        return []
    out = []
    for c in sorted(cs, key=lambda c: c[4]):
        if out and c[4] < out[-1][1]:
            out[-1][1] = max(out[-1][1], c[6])
            out[-1][2].append(c)
        else:
            out.append([c[4], c[6], [c]])
    if len(out) > 1:                                 # rows of their own: as before
        return [sorted(b[2], key=lambda c: c[1]) for b in flat_bands_joined(out, cs)]
    med = statistics.median(c[6] - c[4] for c in cs)
    tall = [c for c in cs if c[6] - c[4] > 2 * med]
    out = []
    for c in sorted((c for c in cs if c[6] - c[4] <= 2 * med), key=lambda c: c[4]):
        if out and c[4] < out[-1][1]:
            out[-1][1] = max(out[-1][1], c[6])
            out[-1][2].append(c)
        else:
            out.append([c[4], c[6], [c]])
    for c in tall:
        y = (c[4] + c[6]) / 2
        b = min(out, key=lambda b: 0 if b[0] <= y <= b[1] else min(abs(y - b[0]), abs(y - b[1]))) if out else None
        if b is None:
            out.append([c[4], c[6], [c]])
        else:
            b[2].append(c)
    return [sorted(b[2], key=lambda c: c[1]) for b in out]


def flat_bands_joined(out: list, cs: list) -> list:
    """bands ([top, bottom, glyphs], top to bottom) with every band of flat glyphs only (an overbar, a macron, a lone
    minus: under FLAT of the line's median glyph height) joined to its nearest band, the one below on a tie. A bar
    over a letter does not overlap the letter in y, so it was a row of its own: held-out eqlists lib:ca0ee04488eb
    p86 L9, a 5-row aligned display, read 7 bands on the page (two lone overbars) against the reading's 5, so the
    row order was not offered and the rows interleaved in x order, mu against times, 40 glyphs unpaired"""
    med = statistics.median(c[6] - c[4] for c in cs)
    flat = [all(c[6] - c[4] < FLAT * med for c in b[2]) for b in out]
    if not any(flat):                                # the median glyph is not flat, so its band stays: keep is never empty
        return out
    keep = [b for b, f in zip(out, flat) if not f]
    for b, f in zip(out, flat):
        if f:
            k = min(keep, key=lambda r: (max(r[0] - b[1], b[0] - r[1], 0), r[0] < b[0]))
            k[0], k[1] = min(k[0], b[0]), max(k[1], b[1])
            k[2].extend(b[2])
    return keep


#: a glyph under this fraction of its line's median glyph height is flat: a bar, an accent, a rule-like minus
FLAT = 0.3


def wild_align(ca: list, cb: list) -> tuple:
    """the sequence pairing of a line that holds MathTime Pro 2 glyphs (`wild`): an alignment of the two glyph orders
    at least cost: a pair of one character costs 0, a wildcard with another character 3, any other pair 4, and a
    glyph left unpaired 4 (difflib's pairing needs equal characters to anchor, and a wildcard's character is its code:
    D for =). A wildcard pairs with any character for less than leaving two glyphs unpaired, and a pair of one
    character is preferred, so the reading's own characters anchor the alignment: with every wildcard pair free, an
    alignment shifted by one glyph cost as little, and at 1 a chain of four shifted pairs (p202 L5's figure labels,
    3 3 F 0 2 against 3 F 0 2 3) cost less than one 3 left unpaired on each side. Ties keep pairs. Returns (pairs,
    unpaired A, unpaired B)"""
    n, m, GAP = len(ca), len(cb), 4
    # one key per spelling (`aligned`), as sequence_pairs: CM's \\mu is U+00B5 against the page's U+03BC (eqlists
    # final-clean lib:ca0ee04488eb p86 under CM_GREEK: 8 and 8 unpaired, and the line's minus signs after them)
    cost = lambda a, b: 0 if aligned(a[0]) == aligned(b[0]) else 3 if wild(a[7]) else 4
    D = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        D[i][0] = GAP * i
    for j in range(m + 1):
        D[0][j] = GAP * j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i][j] = min(D[i - 1][j - 1] + cost(ca[i - 1], cb[j - 1]), D[i - 1][j] + GAP, D[i][j - 1] + GAP)
    pairs, ua, ub = [], [], []
    i, j = n, m
    while i or j:
        if i and j and D[i][j] == D[i - 1][j - 1] + cost(ca[i - 1], cb[j - 1]):
            pairs.append((ca[i - 1], cb[j - 1])); i -= 1; j -= 1
        elif i and D[i][j] == D[i - 1][j] + GAP:
            ua.append(ca[i - 1]); i -= 1
        else:
            ub.append(cb[j - 1]); j -= 1
    return pairs[::-1], ua[::-1], ub[::-1]


#: characters that are one character to the alignment: SPELLINGS, and the micro sign beside the Greek mu. The page
#: and the judge's rendering spell some differently (the page's U+22C5 dot operator, pdflatex's U+00B7 for \\cdot;
#: Symbol's U+03BC, the rendering's U+00B5): as different keys, a run with one of them fell out of the pairing
#: unpaired on both sides (held-out lib:4333fb33b38b p51: 3 page and 3 rendered dots in ours, 1 and 1 in MathPix).
#: The pair keeps both characters; finding() judges them as before
ALIGNED = {c: min(s) for s in SPELLINGS for c in s}


#: one letter's two forms that the TEXT test takes as one (AGL's phi1 is U+03D5, unicode-math's \varphi U+03C6; the
#: same for epsilon1), and the alignment and the ink never do: \phi against \varphi is a reader's choice the ink
#: must still flag (coordinator, 2026-12-06; lib:477e5c4130b0 p407)
TEXT_VARIANTS = [set("φϕ"), set("εϵ")]
#: characters a page's font map and a reading write for one drawing, which SPELLINGS does not hold: the degree sign and
#: \\circ, and the Cyrillic letters some producers' maps give for the Latin ones of the same shape (heldout164
#: 1001850 p219). Only for a pair whose ink cannot decide (`finding`, a face TeX cannot set): one list, a test per pair
SAME_DRAWING = [{"\u00b0", "\u2218", "\u25e6"}] + [set(p) for p in ("a\u0430", "c\u0441", "e\u0435", "o\u043e", "p\u0440", "x\u0445",
                                                                    "y\u0443")]
TEXT_KEY = {c: min(s) for s in TEXT_VARIANTS for c in s}


def one_character(t: str, tb: str) -> bool:
    """two characters (as G lines write them) that are one character: equal, or two spellings of it (SPELLINGS: the
    micro sign and mu, OHM SIGN and Omega, INCREMENT and Delta, the dot operators, the asterisks, the quotes and the
    prime). What "the text agrees" means wherever it is counted (tools/rank_regions.py, tools/admit_unmapped.py, and
    board_run's text-agreeing set): a line with U+2126 against U+03A9 is not another formula (glyphdrill3-66's C-column
    census, 2026-12-06: Omega, Delta, mu, cdot, ast, prime pairs took whole lines out)"""
    a, b = aligned(t), aligned(tb)
    return TEXT_KEY.get(a, a) == TEXT_KEY.get(b, b)


def one_drawing(t: str, tb: str) -> bool:
    """two characters (as G lines write them) no ink could tell apart: SPELLINGS' of one character, but not its dashes of
    two lengths nor the letter variants of `one_character` (\\phi and \\varphi are two drawings), and SAME_DRAWING's"""
    a, b = aligned(t), aligned(tb)
    if a == b:
        da, db = html.unescape(t), html.unescape(tb)
        return not (da in DASHES_SPELLED and db in DASHES_SPELLED) or DASH_LENGTH.get(da, da) == DASH_LENGTH.get(db, db)
    return any(a in s and b in s for s in SAME_DRAWING)


def line_verdicts(text: str) -> dict:
    """a judge output's lines that carry a finding, by line number: "text" where every finding on it is a G line
    (kind g or s) with an E line right after it and it has no U, R, K or N line (right by text, not by ink), "ink" for
    any other finding. A line not in the dict has no finding: ink-exact. The one reading of the E lines that
    board_run's formulas_text and eqlists' T1 match classes share (2026-12-06)"""
    out = {}
    rows = text.splitlines()
    for k, ln in enumerate(rows):
        p = ln.split()
        if len(p) < 2 or not p[1].startswith("L") or p[0] not in ("G", "U", "R", "K", "N"):
            continue
        i = int(p[1][1:])
        if p[0] in ("U", "R", "K", "N"):
            out[i] = "ink"
        elif p[-1] in ("g", "s"):
            nxt = rows[k + 1].split() if k + 1 < len(rows) else []
            if nxt[:2] == ["E", p[1]]:
                out.setdefault(i, "text")
            else:
                out[i] = "ink"
    return out


def aligned(t: str) -> str:
    u = html.unescape(t)
    # a Mathematical Alphanumeric Symbol (U+1D400-1D7FF: 𝑚 for m, 𝐻 for H) is its letter; its style is the font's
    # question, judged apart (glyphdrill3-66: lib:a9647f8e368f p267's page layer, m 34, d 24, H 8 against ASCII)
    if len(u) == 1 and 0x1D400 <= ord(u) <= 0x1D7FF:
        u = math_letter(u) or u
    return ALIGNED.get(u, u) if len(u) == 1 else u


def sequence_pairs(ca: list, cb: list) -> tuple:
    """the sequence pairing of two glyph orders: equal runs pair, and a replaced run of equal length pairs glyph for
    glyph (a different character is a finding); the rest is unpaired. A line with MathTime Pro 2 glyphs is aligned
    by `wild_align`. Returns (pairs, unpaired A, unpaired B)"""
    if any(wild(c[7]) for c in ca):
        return wild_align(ca, cb)
    pairs, ua, ub = [], [], []
    sm = difflib.SequenceMatcher(a=[aligned(c[0]) for c in ca], b=[aligned(c[0]) for c in cb], autojunk=False)
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal" or (op == "replace" and a1 - a0 == b1 - b0):
            pairs += list(zip(ca[a0:a1], cb[b0:b1]))
        else:
            ua += ca[a0:a1]
            ub += cb[b0:b1]
    return pairs, ua, ub


def row_placed(pairs: list, ca: list, cb: list, places: list) -> list:
    """`places` with each pair that joins a page glyph and a rendered glyph of different printed rows measured as a
    row's glyph: its vertical offset against the median offset of the pairs that keep their rows, as a share of the
    page glyph's size. Both sides cut into the same number (>= 2) of bands (`bands`); otherwise `places` unchanged.
    The x order pairs a block the reading set on another row, x unchanged, with its twins there, and `placed` compares
    each pair with its nearest pairs, which moved with it: place 0. On 31c709b 10 of 110 such wrong readings of 40
    exact aligned displays (eqlists' judged records: a row's left side set on the next row, or two rows swapped)
    read exact; ours on sigma26-090 p28 L30 raised F_{Gamma,b}(x) into a \\binom's top row, 0.7-0.9 of its size"""
    ra, rb = bands(ca), bands(cb)
    if len(ra) < 2 or len(ra) != len(rb):
        return places
    ia = {id(c): k for k, r in enumerate(ra) for c in r}
    ib = {id(c): k for k, r in enumerate(rb) for c in r}
    cross = [id(a) in ia and id(b) in ib and ia[id(a)] != ib[id(b)] for a, b in pairs]
    if not any(cross):
        return places
    dy = statistics.median([a[2] - b[2] for (a, b), x in zip(pairs, cross) if not x] or [0.0])
    return [(a[2] - b[2] - dy) / max(a[8], 1.0) if x else p for (a, b), x, p in zip(pairs, cross, places)]


def choose_order(ca: list, cb: list, rows_allowed: bool = True) -> tuple:
    """the x order's sequence pairing, or the printed rows' (`printed_rows`) where that pairs more glyphs; ties keep
    the x order. Returns (ca, cb, pairs, unpaired A, unpaired B, by_row)"""
    pairs, ua, ub = sequence_pairs(ca, cb)
    rows = printed_rows(ca, cb) if rows_allowed else None
    if rows:
        p2, a2, b2 = sequence_pairs(*rows)
        # as many pairs both ways: the order whose pairs lie at one vertical offset. A matrix's identical entries
        # pair across its rows in x order (eqlists final-clean lib:c40541b7c020 p151: 30 zeros and ones paired up
        # to six rows off, on a reading right by text); the row order keeps each in its row
        if len(p2) > len(pairs) or (len(p2) == len(pairs) and p2 and spread(p2) < 0.5 * spread(pairs)):
            return rows[0], rows[1], p2, a2, b2, 1
    return ca, cb, pairs, ua, ub, 0


def spread(pairs: list) -> float:
    """the pairs' summed vertical distance from their median offset (page minus rendered origin)"""
    if not pairs:
        return 0.0
    dy = statistics.median(a[2] - b[2] for a, b in pairs)
    return sum(abs(a[2] - b[2] - dy) for a, b in pairs)


def bands_at(rows: list, cs: list, other: list) -> list:
    """the glyphs `other`, whose quads chain into one band, cut into bands where the other side's `rows` (the bands of
    its glyphs `cs`) are: halfway between one row's lowest baseline and the next one's highest, carried over by the
    vertical offset most of their equal characters share. Rows set at the page's own tight pitch (`page_geometry`)
    chain on one side only, where two fonts' quads differ in height (held-out DKT05 p4 MathPix: 5 rows 9.96 bp apart,
    cut on the page, one band in the reading: 22 / 22 unpaired in x order, 0 / 0 in row order)"""
    ys = collections.defaultdict(list)
    for c in other:
        ys[c[0]].append(c[2])
    votes = collections.Counter(round(c[2] - y, 1) for c in cs for y in ys.get(c[0], ()))
    if not votes:
        return []
    dy = min(votes, key=lambda d: (-votes[d], abs(d), d))
    cuts = [(max(c[2] for c in p) + min(c[2] for c in q)) / 2 for p, q in zip(rows, rows[1:])]
    out = [[] for _ in rows]
    for c in other:
        out[sum(c[2] + dy > y for y in cuts)].append(c)
    return [sorted(b, key=lambda c: c[1]) for b in out] if all(out) else []


def printed_rows(ca: list, cb: list) -> tuple | None:
    """both sides in row order when the line is several printed rows: the same number of bands (>= 2) on both sides,
    band for band of similar size (glyph counts within 30 %, or 2). Sorted by x alone, rows interleave, and a print
    that packs one row tighter than another (or than the judge sets it) interleaves them otherwise than the rendered
    line, so the sequence pairing leaves glyphs of every row unpaired on both sides (1511.08771 p2709 Table 560, an
    aligned cell of 4 rows: 77 / 77 unpaired). Bands that differ between the sides (a script chaining on one side
    only) keep the x order. The caller keeps the row order only where it pairs more glyphs than the x order (board
    lib:1a36bfe66b9c p154 Gemma4 L3: a prime in the main band on the page and above it in the reading left the page's
    phi and the reading's, equal ink, unpaired)."""
    ra, rb = bands(ca), bands(cb)
    if len(ra) > 1 and len(rb) == 1:
        rb = bands_at(ra, ca, cb)
    elif len(rb) > 1 and len(ra) == 1:
        ra = bands_at(rb, cb, ca)
    if len(ra) < 2 or len(ra) != len(rb):
        return None
    if any(abs(len(x) - len(y)) > max(2, 0.3 * max(len(x), len(y))) for x, y in zip(ra, rb)):
        return None
    return [c for r in ra for c in r], [c for r in rb for c in r]


def centre_in(c: tuple, b: tuple) -> bool:
    """whether the glyph's centre is in the box (px)"""
    return b[0] <= (c[3] + c[5]) / 2 * S < b[2] and b[1] <= (c[4] + c[6]) / 2 * S < b[3]


def mark_bases(ac: list, ci: int) -> list:
    """the glyphs ac[ci], an accent or a \\not, may be drawn for, by their baselines: TeX sets an accent on its base's
    baseline or raises it by less than 0.7 em, and a \\not (U+0338) on the baseline of the sign it strikes, which begins
    where the stroke does"""
    c, out = ac[ci], []
    em, slash = max(c[8], 1.0), html.unescape(c[0]) == "\u0338"
    for bi, d in enumerate(ac):
        if bi == ci or is_accent(d[0]):
            continue
        if slash:
            if abs(d[2] - c[2]) <= 0.1 * em and -0.1 * em <= d[3] - c[1] <= 0.5 * em:
                out.append(bi)
        elif d[5] > c[3] and d[3] < c[5] and -0.1 * em <= d[2] - c[2] <= 0.7 * em:
            out.append(bi)
    return out


def line_owners(ac: list, boxes: list, k: float) -> dict:
    """{glyph of the page: the line it belongs to}. boxes: the lines' regions, px; k: one pixel of the reading, px"""
    # each original glyph belongs to ONE line: the smallest box that holds its centre. Where a reading's boxes
    # overlap, a glyph was paired once per box (board 2312.11532 p7: 3396 pairs of 3325 glyphs)
    owner = {}
    cell = 256                                      # boxes by grid cell of the 400 grid, in line order
    grid = collections.defaultdict(list)
    for li, b in enumerate(boxes):
        for gx in range(int(b[0] // cell), int(b[2] // cell) + 1):
            for gy in range(int(b[1] // cell), int(b[3] // cell) + 1):
                grid[(gx, gy)].append(li)
    for ci, c in enumerate(ac):
        best = None
        for li in grid.get((int((c[3] + c[5]) / 2 * S // cell), int((c[4] + c[6]) / 2 * S // cell)), ()):
            b = boxes[li]
            if centre_in(c, b):
                a = (b[2] - b[0]) * (b[3] - b[1])
                if best is None or a < best[0]:
                    best = (a, li)
        if best is not None:
            owner[ci] = best[1]
    # a box that ends at the baseline leaves out what hangs below it: a comma's centre lies under the box its origin
    # is in (board37 1805.01788 p3 L54: ours' box to y 520, the commas' centres at 521; 38 commas unpaired in ours
    # where MathPix's deeper boxes paired them). Such a glyph belongs to the smallest box holding its origin, to
    # within one of the reading's pixels (its integer coordinates: L5's box ends 0.8 px above the comma's origin).
    for ci, c in enumerate(ac):
        if ci in owner:
            continue
        cx, oy = (c[3] + c[5]) / 2 * S, c[2] * S
        best = None
        for li in grid.get((int(cx // cell), int(oy // cell)), ()):
            b = boxes[li]
            if b[0] <= cx < b[2] and b[1] - k <= oy < b[3] + k:     # k: one reading pixel, its coordinates' rounding
                a = (b[2] - b[0]) * (b[3] - b[1])
                if best is None or a < best[0]:
                    best = (a, li)
        if best is not None:
            owner[ci] = best[1]
    # a mark goes where its base goes. One of a text line beside the box may reach into it (arxiv.2409.02789v2 p3: the
    # stroke of "For i \\neq j", 30 px over a display, was taken for an accent of the display's C)
    for ci, c in enumerate(ac):
        if not is_accent(c[0]):
            continue
        bases = mark_bases(ac, ci)
        if bases and html.unescape(c[0]) == "\u0338":
            b = min(bases, key=lambda q: abs(ac[q][3] - c[1]))
            if b in owner:
                owner[ci] = owner[b]
            else:
                owner.pop(ci, None)
            continue
        if ci in owner:                             # a hung one (\\widehat's, in an extension font) says no baseline
            if bases and not any(q in owner for q in bases) and not EXT_FONT.search(c[7] or ""):
                del owner[ci]
            continue
        if html.unescape(c[0]) == "\u0338":
            continue
        # an accent above its base often lies above a tight line box (\\bar{M}: the macron at 201-202 px, the box from
        # 203): it belongs to the line of the nearest glyph directly below it, within one glyph height
        cx0, cy1, h = c[3], c[6], max(c[6] - c[4], 1.0)
        best = None
        for bi, d in enumerate(ac):
            if bi == ci or d[5] <= cx0 or d[3] >= c[5] or is_accent(d[0]) and bi not in owner:
                continue                            # base glyphs overlapping the accent in x
            gap = d[4] - cy1                        # base top below accent bottom (pt, y down)
            dh = max(d[6] - d[4], 1.0)
            if -0.5 * h <= gap <= dh and (best is None or gap < best[0]):
                best = (gap, bi)
        if best is not None and best[1] in owner:
            owner[ci] = owner[best[1]]
    return owner


def judge(a_pdf: str, pno: int, lines_json: str, wd: str, *a, **k) -> collections.Counter:
    """`_judge` with the page's process-wide state set for its run and put back after it: judge() reads a peer's
    reading with a judge() of its own (`peer-read-<n>`), and the page went on after it under the peer's state, its
    own lines.pdf kept in tool's cache (84 dead entries a warm 334-column gate, a747ce6) and its faces under the
    peer's folder (ownfont.PAGE)"""
    prev = ownfont.PAGE
    ownfont.PAGE = os.path.abspath(wd)               # its faces: the first made of each tag stands (ownfont.FIRST)
    tool.ON = True                                   # the page's own calls kept for its other columns (tool.cached)
    tool.SCRATCH.append(os.path.abspath(wd))         # but never its own work folder's
    try:
        return _judge(a_pdf, pno, lines_json, wd, *a, **k)
    finally:
        tool.SCRATCH.pop()
        ownfont.PAGE = prev


def _judge(a_pdf: str, pno: int, lines_json: str, wd: str, out=sys.stdout, route: str = "render",
           compiler=None, setter: bool = True, peers: list | None = None,
           rules_inside: bool = False, extra_pre: str = "", snippet: str | None = None) -> collections.Counter:
    """one page. snippet: (scan route) the reading's lines already set, one page per line (inkdrill/reference.py: a
    compiled reference's own ink), instead of compiling them. compiler(texts, sizes, preamble, wd) -> (snippet pdf, failed, dropped, first page) sets the
    reading's lines; by default one pdflatex run of this page's lines alone (`judge_batch` sets many pages' lines
    in one run and hands each page its part). extra_pre: preamble lines after the judge's own (rects.py's author
    packages)"""
    if route == "scan":                              # a page without a glyph layer (inkdrill/scanjudge.py)
        from . import scanjudge
        return collections.Counter(scanjudge.judge_scan(a_pdf, pno, lines_json, wd, out=out, snippet=snippet,
                                                             compiler=compiler))
    if _MEMO is None:
        _STEXT.clear()
    with open(lines_json, encoding="utf-8") as fh:
        doc = json.load(fh)
    pg = next((p for p in doc["pages"] if p.get("page") == pno), None) or doc["pages"][pno - 1]
    pw_pt, _ = memo(("size", a_pdf, pno), page_size, a_pdf, pno)
    k = pw_pt * S / pg["page_width"]                  # lines.json px -> 400-dpi px
    lv = leaves(pg)
    fam, pre = memo(("pre", a_pdf, pno), font_preamble, a_pdf, pno)
    need = needs_preamble(doc)                       # the packages the reading names (NEEDS), for its own lines
    if need:
        pre = (pre + "\n" if pre else "") + need
    spec_a = memo(("spec", a_pdf, pno), Spec, a_pdf, pno, pno, os.path.join(wd, "specA"), os.path.join(wd, "fontsA"))
    ac = marks_home(memo(("chars", a_pdf, pno), chars, a_pdf, pno, pno)[0],
                    trace(a_pdf, pno, pno, spec_a.trace_text).get(pno, []), setter_mod.advances(spec_a.trace_text))
    ac = spec_a.chars(pno, ac)                       # origins as the PDF places
    tr_a = spec_a.traced(pno, trace(a_pdf, pno, pno, spec_a.trace_text).get(pno, []))
    ac = mathb_pairs(spelled(variant_letters(identified(inkless(ac, tr_a), tr_a), tr_a), tr_a))
    ac, pictures = picture_glyphs(ac, tr_a, type3_names(a_pdf, pno))   # drawing, not characters
    scanned = no_drawn_text(ac, tr_a)
    read_by = peer_reads(a_pdf, pno, [p for p in peers or [] if os.path.abspath(p) != os.path.abspath(lines_json)],
                         wd, route, setter) if scanned else []
    peer_has = lambda q, t, tb: any(m.get(tuple(pbox(q).split()) + (t,)) == tb for m in read_by)
    ac = by_outline(ac)
    drawn, other_a = drawn_arrows(spec_a.trace_text)
    drawn_taken, drawn_b, other_b, arrow_lines = set(), {}, {}, {}
    flagged, counted = set(), set()                # (line, pair) of each pair that does not match; that is a finding
    seen_a, seen_b = [], {}                         # the visible drawn paths: the page's (read once), each line's
    ms = math_sizes(ac)                              # the page's maths sizes, after its packages' own
    ms += legacy_sizes(ac, ms)                       # an older newtxmath[libertine]'s, by its designs
    if ms and fam != "unmapped":
        pre = pre + "\n" + ms if pre else ms
    ops = opnames_preamble(fam, otf_maths(ac))       # its operator names in its text face, at the text size
    if ops:
        pre = pre + "\n" + ops if pre else ops
    zc = chancery_preamble(pre or "", ac)            # an author's scaled \\mathcal in Zapf Chancery
    if zc and fam != "unmapped":
        pre = pre + "\n" + zc
    cz = class_sizes(ac)                             # the reading's \\small, \\large at the page's class
    if cz and fam != "unmapped":
        pre = pre + "\n" + cz if pre else cz
    ls = line_spread(ac)                             # the page's own line spacing, which arrays and matrices take
    if ls and fam != "unmapped":
        pre = pre + "\n" + ls if pre else ls
    hbar = MSBM_HBAR if any(g[1] in ("planckover2pi", "planckover2pi1") and "MSBM" in g[4] for g in
                            trace(a_pdf, pno, pno, spec_a.trace_text).get(pno, [])) else ""
    if hbar and fam != "unmapped":
        pre = pre + "\n" + hbar if pre else hbar
    # the page's own text programs as its text faces (inkdrill/ownfont.py): the stand-in family's designs were
    # findings of the same character in every column (held-out lib:840d3e7b6fef p242, eiii_2011 p38)
    own_fams = {}
    # a page no TeX family sets is set in its own programs only where it is admitted (`admitted`): measured to see
    # planted errors and to make no more false findings than a mapped page; elsewhere in a stand-in family (OK_STANDIN)
    own_route = fam != "unmapped" or admitted(a_pdf, pno)
    if own_route and route != "scan":
        FO = Fonts(a_pdf, spec_a.fontdir, 0, extract=False)

        def program(name):
            ids = FO.find(name)
            return FO.ids()[ids[0]] if ids else (FO.truetype(name) or FO.truetype_face(name))
        counts = collections.Counter(c[7] for c in ac if c[7] and not re.search(MATHFONT + r"|Symbol|Dingbat|" + TX_MATHS,
                                                                                c[7].split("+")[-1]))
        own_pre, own_fams = memo(("own", a_pdf, pno), ownfont.preamble, counts, program, style, MATHFONT,
                                 NFSS.get(fam) in SANS_NFSS, NFSS.get(fam, "cmr"), ownfont.shared(wd),
                                 "cmtt", trace_gids(spec_a.trace_text, pno).get, subsets_of(FO.wd))
        if own_pre:
            pre = pre + "\n" + own_pre if pre else own_pre
        if own_fams and fam == "unmapped" and ms:    # set after all: at the page's own maths sizes (held-out
            # fncom-16-1078150 p3, MinionPro: subscripts at 7.6 pt, drawn at LaTeX's 6 under 9). Not its line spacing:
            # `cases` there has rows 12.5 pt apart, its text's distance, and LaTeX's 1.2 of that takes a larger brace
            pre += "\n" + ms
        small = math_sizes(ac, OWN_LEAST) if own_fams and not ms else ""
        if small:
            pre += "\n" + small
        # a font TeX also has by name, with the page's outlines where they differ (`ownfont.same_name_maps`)
        same = memo(("same", a_pdf, pno), ownfont.same_name_maps,
                    tuple(sorted({PREFIX.sub("", c[7].split("+")[-1]) for c in ac if c[7]})), program,
                    ownfont.shared(wd))
        if same:
            pre = pre + "\n" + same if pre else same
        mit = mathtime_italic(ac, program, ownfont.shared(wd))
        if mit:
            pre = pre + "\n" + mit if pre else mit
        scr = own_script(ac, program, ownfont.shared(wd))
        if scr:
            pre = pre + "\n" + scr if pre else scr
    if extra_pre:
        pre = pre + "\n" + extra_pre if pre else extra_pre

    def own(texts, sizes, pre, wd):                 # one page alone: a group of one, the fonts' page included
        pdf, got = compile_group([(texts, sizes)], pre, wd)
        return pdf, got[0][0], got[0][1], got[0][2]
    comp = compiler or own                           # (origins as the PDF places them)

    def box(ln):
        r = ln["region"]
        return (r["top_left_x"] * k, r["top_left_y"] * k, (r["top_left_x"] + r["width"]) * k,
                (r["top_left_y"] + r["height"]) * k)

    inside = centre_in

    def shut_out(c, ln):
        """whether the glyph stands in a box the line's `exclude` names (its centre does): [[x0, y0, x1, y1], ...] in
        the region's pixels, given by the caller for this one line (rects.py's cell: a printed equation number the
        reading leaves out, eqlists and the coordinator 2026-12-12). The judge never draws such a box itself"""
        x, y = (c[3] + c[5]) / 2 * S, (c[4] + c[6]) / 2 * S
        return any(q[0] * k <= x < q[2] * k and q[1] * k <= y < q[3] * k for q in ln.get("exclude") or ())

    no_tag = {}                                    # line -> the reading's \\tag left out with the page's
    for i, ln in enumerate(lv):
        m = TAG.search(ln["text"]) if ln.get("exclude") else None
        if m and same_tag(m, [c for c in ac if inside(c, box(ln)) and shut_out(c, ln)]):
            no_tag[i] = m[0]                       # only the same number: another one is the reading's error, and stays
            lv[i] = dict(ln, text=ln["text"][:m.start()] + ln["text"][m.end():])

    lglyphs = []                                                   # per line: the page's glyphs in its region
    sizes, lfams, lpairs, lletters = [], [], [], []              # per line: its size, its glyphs' font names, its f pairs
    cgrid = collections.defaultdict(list)          # glyphs by the cell of their centre, in page order
    for ci, c in enumerate(ac):
        cgrid[(int((c[3] + c[5]) / 2 * S // 256), int((c[4] + c[6]) / 2 * S // 256))].append(ci)
    t3_page = type3_names(a_pdf, pno)               # an F<n> votes unless it is Type 3 (`nameless`)
    nomath, page_size_pt = size_voters(ac, MATHPAZO in (pre or ""), t3_page)
    mo = maths_over_text(ac) if ms else None
    for ln in lv:
        b = box(ln)
        near = sorted(ci for gx in range(int(b[0] // 256), int(b[2] // 256) + 1)
                      for gy in range(int(b[1] // 256), int(b[3] // 256) + 1) for ci in cgrid.get((gx, gy), ()))
        on = [ci for ci in near if inside(ac[ci], b)]
        sizes.append(reading_line_size([ac[ci] for ci in on], [nomath[ci] for ci in on], ln, page_size_pt))
        if mo and abs(sizes[-1] / mo[1] - 1) < 0.005:   # a line at the maths size above the text's is set at the text
            sizes[-1] = round(mo[0], 4)                 # size, its maths at the maths size (`maths_over_text`)
        lglyphs.append([ac[ci] for ci in near if inside(ac[ci], b)])
        fs, fl = line_voters(lglyphs[-1], is_formula(ln))
        lfams.append(fs)
        lletters.append(fl)
        lpairs.append(f_pairs([ac[ci] for ci in near if inside(ac[ci], b) and not re.search(MATHFONT, ac[ci][7])]))
    boxed = [li for li, ln in enumerate(lv) if SCALED_BOX.search(line_tex(ln))]
    if boxed:                                        # a line the reading scales itself (\\resizebox, \\scalebox) is
        for li in boxed:                             # set at the page's text size (`letter_size`): the size its
            sizes[li] = letter_size(ac, page_size_pt, t3_page)   # glyphs print at is the box's, which scaled it once more
    set_by = "pdflatex"
    own_group = {v: ownfont.group(k) for k, v in own_fams.items()}    # inkown2 -> FormataOTF
    texts, ops, plain, scaled = [], set(), {}, set()
    tt_any = own_bf = False
    page_tw = page_text_width(ac)
    for li, (ln, fs, fp, fl, cs, sz) in enumerate(zip(lv, lfams, lpairs, lletters, lglyphs, sizes)):
        t, lf = line_tex(ln), line_family(fs, fam, fl)
        if ln.get("type") == "code" and not code_markup(ln["text"]) and tt_line(fs):
            t = "\\texttt{%s}" % t                     # a listing printed in CMTT is set in it (`tt_line`)
        if is_formula(ln) and TEXT_IN_MATHS.search(t) and italic_context(li, lv, lglyphs, page_above(ac, box(ln), sz), t):
            t = italic_text_in_maths(t)              # a theorem body's \\text, italic as LaTeX sets it
        if ln.get("type") in ("math", "equation"):
            t = page_geometry(t, cs, sz, ln["region"]["width"] * k / S)
        if TEXTWIDTH.search(t) and page_tw > 0:
            t = "{\\inkwidth{%.3fpt}%s}" % (page_tw * 72.27 / 72, t)
        lf, of = own_line_family(fs, fl, own_fams, lf)
        if of is not None:                           # a character the face cannot draw, TeX would drop: it is set
            miss = ownfont.lacks(pre, of, t)         # in the page's TeX face (`ownfont.lacks`)
            t = ownfont.stand_in(t, miss) if miss else t
        t = t if ln.get("type") in ("math", "equation", "code") else unligature(t, fp)
        ob = own_bold(cs, own_fams) if own_fams and "\\textbf" in t else None
        if ob:                                       # its \\textbf in the page's own bold (`own_bold`)
            t = OWN_BF % ob + t
            own_bf = True
        tt = tt_size(cs, sz) if "\\texttt" in t and not is_formula(ln) else None
        if tt:                                       # the line's typewriter at the page's own size (`tt_size`)
            t = TT_AT % (tt, latex_skip(tt)) + t
            tt_any = True
        # a line with inline maths too: its text is in the scaled design (held-out lib:5eaca668d00e p12's figure label
        # \\textsf{GW with} $\\mathcal{I} = 10^{0}$, CMSS12 at 6.2 pt, set in cmss8: 20 glyph findings in ours)
        # Only a sans design, which maths does not draw: a formula line's roman and bold glyphs may be its maths' (board
        # 1511.08771 p2709: \\mathbf digits in CMBX10 made the line's text bold, 121 style findings), and a typewriter
        # line keeps OT1 cmtt's own hyphen (JudgeSetter's CMTT page; held-out ldow2014 p6 MathPix: 2 CMTT8 hyphens)
        sc = (cm_scaled(cs, set_size(sz)) if lf in (None, "cmr", "cmss", "cmtt")
              and ln.get("type") not in ("math", "equation") else None)
        sc = sc if sc is None or not is_formula(ln) or re.match(r"cmss\d", sc) else None
        if sc:                                       # a design LaTeX would not take at this size (`cm_scaled`)
            scaled.add(sc)
            lf = "inkscaled" + sc
        # a further own family (inkown2, ...) stands for the default of its kind, \\sfdefault for a sans: a reading's
        # \\textsf on an Arial line stays in Arial (DE102006022948B4 p1: bold headings in \\textsf fell to
        # ArialUnicodeMS, which has no bold, and so to the stand-in's), and a \\textrm there still meets the stand-in
        own2 = lf is not None and lf.startswith(ownfont.FAMILY) and lf != ownfont.MONO
        dflt = ("sfdefault" if ownfont.is_sans(own_group.get(lf, "")) else "rmdefault") if own2 else "sfdefault"
        if sc:                                       # its \\textsf (\\textrm, \\texttt) stays in the scaled design
            own2, dflt = True, {"s": "sfdefault", "t": "ttdefault"}.get(sc[2], "rmdefault")   # cm[s]s17, cm[t]t12
        texts.append(t if lf is None else "{%s\\fontfamily{%s}\\selectfont %s}"
                     % ("\\renewcommand{\\%s}{%s}" % (dflt, lf) if lf in SANS_NFSS or own2 else "", lf, t))
        ofam, what = own_maths(cs, own_fams) if own_fams and is_formula(ln) else (None, ())
        if ofam:                                     # the page's digits and parentheses of this line's formulas
            ops.add(ofam)
            plain[len(texts) - 1] = texts[-1]
            texts[-1] = "{%s%s}" % (own_maths_tex(ofam, what), texts[-1])
    if scaled:
        pre = (pre + "\n" if pre else "") + scaled_preamble(scaled)
    sm = scaled_maths(ac)
    if sm:                                           # maths the page prints scaled, in its own designs (`scaled_maths`)
        pre = (pre + "\n" if pre else "") + sm
    if tt_any:
        pre = (pre + "\n" if pre else "") + TT_AT_PRE
    if any(re.search(r"^LASYB?\d+$", str(c[7]).split("+")[-1]) for c in ac):
        pre = (pre + "\n" if pre else "") + LASY_PRE
    if own_bf:
        pre = (pre + "\n" if pre else "") + OWN_BF_PRE
    table = line_sizes_table(fam, own_fams, ms)
    lms = line_math_sizes(lv, lglyphs, sizes, ms, pre, tex_table=table) if table is not None else ""
    if lms:                                          # a line size's own scripts (`line_math_sizes`)
        pre = (pre + "\n" if pre else "") + lms
    pre_plain = pre
    if ops:
        pre = (pre + "\n" if pre else "") + own_maths_pre(ops, pre or "")

    def reading_of(path):
        """a peer reading of this page: its leaf lines, their boxes (400 grid) and sizes, as for the own reading"""
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        p2 = next((q for q in d.get("pages", []) if q.get("page") == pno), None) or (
            d["pages"][pno - 1] if len(d.get("pages", [])) >= pno else None)   # as the judge picks its own page
        if p2 is None or not p2.get("page_width"):
            return None
        l2 = leaves(p2)
        if not l2 or not all(isinstance(x.get("region"), dict)
                             for x in leaves(p2, placed=False) if x["type"] != "page_info"):
            return None                              # not judged (no geometry): it chooses nothing
        k2 = pw_pt * S / p2["page_width"]
        b2 = [(x["region"]["top_left_x"] * k2, x["region"]["top_left_y"] * k2,
               (x["region"]["top_left_x"] + x["region"]["width"]) * k2,
               (x["region"]["top_left_y"] + x["region"]["height"]) * k2) for x in l2]
        s2 = []
        for x, b in zip(l2, b2):
            on = [(c, v) for c, v in zip(ac, nomath) if inside(c, b)]
            s2.append(reading_line_size([c for c, _ in on], [v for _, v in on], x, page_size_pt))
        return l2, b2, s2

    def try_set(l2, b2, s2, d2):
        """the reading set in the page's own font program, or None (inkdrill/setter.py)"""
        sst = collections.Counter()
        traced = trace(a_pdf, pno, pno, spec_a.trace_text).get(pno, [])
        traced_spec = spec_a.traced(pno, traced)
        idl = setter_mod.id_ligatures(spec_a.trace_text) if fam == "unmapped" else {}   # a TrueType font's ligatures
        line_fonts = []                               # per line box: the page font most of its glyphs are in
        line_ligs, line_gaps, line_tcs = [], [], []  # per line box: the page's ligature glyphs, word gap and
        adv_em = setter_mod.advances(spec_a.trace_text)   # letter spacing (em)
        for b in b2:
            # 8 px of slack in x as in y: a glyph's origin is the left edge of its ink, and a reading's box drawn
            # tight to the ink starts a fraction later (lib:69bc5c71b881 p16 L34: f_i at 340.0, the box at 340.8, so
            # the line's own ligature was not seen and the setter set f and i apart, J11)
            inl = sorted((g for g in traced_spec if b[0] - 8 <= g[2] * S < b[2] + 8 and b[1] - 8 <= g[3] * S < b[3] + 8
                          and g[0].strip()), key=lambda g: g[2])     # a drawn space glyph is part of the gap
            line_ligs.append({setter_mod.lig_of(g[1]) or idl.get((g[4], g[1])) for g in inl
                              if setter_mod.lig_of(g[1]) or idl.get((g[4], g[1]))})
            fc = collections.Counter(g[4] for g in inl if not re.search(MATHFONT, g[4]))
            line_fonts.append(fc.most_common(1)[0][0] if fc else None)
            gaps, small = [], []
            for p, q in zip(inl, inl[1:]):
                em = abs(p[5][0]) or abs(p[5][1]) or 1.0
                gap = (q[2] - p[2]) / em - adv_em.get((p[4], p[1]), 0.5)
                if 0.15 < gap < 1.0:
                    gaps.append(gap)
                elif -0.15 < gap <= 0.15:
                    small.append(gap)
            tc = sorted(small)[len(small) // 2] if small else 0.0    # letter spacing (a line justified by Tc)
            line_tcs.append(tc)
            line_gaps.append((sorted(gaps)[len(gaps) // 2] if gaps else 0.25) - tc)
        os.makedirs(d2, exist_ok=True)
        # each line in its own font's family on every page, not only an unmapped one: a helvetica page whose most traced
        # regular font was URW Bookman set every right Helvetica line in Bookman (held-out, MathPix: 699 glyph findings
        # NimbusSanL-Regu -> URWBookmanL-Ligh; SetterLineFonts, constructed, 2026-12-23)
        return setter_mod.build(spec_a.trace_text, traced, Fonts(a_pdf, spec_a.fontdir, 0, extract=False),
                                [x["text"] for x in l2], s2, d2, style, MATHFONT, sst, line_ligs, line_gaps, line_tcs,
                                line_fonts, truetype=fam == "unmapped")

    # the route is the page's, not the reading's: every judged reading of this page (this one and its peers) must be
    # free of formula lines and settable, or pdflatex sets them all (coordinator, 2026-11-17: one instrument per page)
    # the setter sets every line in the page's one regular font: a page with text in a second family it cannot set
    # (judged by the page's own glyphs, so every reading of it takes the same route) goes to pdflatex, which sets
    # each line in its own family (line_family)
    # A page no TeX family sets (FONT_UNMAPPED otherwise) goes to the setter with a second family too: each line is
    # set in its own family's program (held-out DH2017 p433: Cambria, its headings Arial). A mapped page keeps its
    # route, so no page measured before changes instrument
    # A face of the page's own (`own_fams`) beside its main family is a second family as well: pdflatex sets its lines
    # in that program (own_line_family), the setter would set them in the page's one regular font (open page f1
    # 8c0d36c0-3, pdfreader-f2 2026-12-25: Times with IBMPlexSans headings, one line retyped as code took the page
    # from pdflatex to the setter, 98 IBMPlexSans glyphs found on shape, residual 4 -> 104)
    second = fam != "unmapped" and any(
        line_family([f], fam) or (own_fams.get(f.split("+")[-1]) not in (None, ownfont.FAMILY)
                                  and not re.search(MATHFONT + r"|Symbol|Dingbat", f.split("+")[-1]))
        for f in {c[7] for c in ac})
    if setter and lv and not second:
        mine = (lv, [box(ln) for ln in lv], sizes)
        others = [r for r in (memo(("reading", a_pdf, pno, os.path.abspath(pth)), reading_of, pth) for pth in (peers or []))
                  if r is not None]
        if not any(is_formula(x) and not (x.get("type") not in ("math", "equation") and setter_mod.text_line(x["text"]))
                   for r in [mine] + others for x in r[0]):    # a footnote marker's maths is text to the setter
            ok = all(try_set(*r, os.path.join(wd, "peer-%d" % n)) is not None for n, r in enumerate(others))
            sp = try_set(*mine, wd) if ok else None
            if sp is not None:
                comp, set_by = (lambda texts, sz, pre, w: (sp, {}, set(), 0)), "setter"
    # a family TeX cannot set: only the setter, from the page's own font programs, can (board lib:69bc5c71b881 p16,
    # CircularStd); where it cannot either, the page is not judged
    # where it cannot either, the page is set in a stand-in family (coordinator, 2026-12-11; FONT_UNMAPPED before, no
    # number for 5 board pages): its mapped glyphs' family, else cm. Every glyph pairs and counts unpaired, and a wrong
    # character counts where the page's glyph name confirms it; a pair in a face no family sets is not judged on its
    # shape (`unmapped`), which measures the stand-in, not the reading. STATUS OK_STANDIN: the number measures the
    # text, not the faces (the board keeps it apart)
    standin = fam == "unmapped" and set_by != "setter" and ownfont.FAMILY not in own_fams.values()
    unmapped_face = lambda f: standin and no_copy(f)
    if standin:
        fam, pre = memo(("pre-standin", a_pdf, pno), font_preamble, a_pdf, pno, True)
        for x in (ms, ls, hbar, extra_pre):         # the reading's own packages too (eqlists 2026-12-12: physics'
            if x:                                   # \expval undefined on arxiv.2107.03771 p17, \bm on 2306.02572)
                pre = pre + "\n" + x if pre else x
    side_a = None
    if route == "glyph":                            # the original's side runs while pdflatex sets the reading
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(comp, texts, sizes, pre, wd)
            side_a = memo(("side_a", a_pdf, pno), glyph_side_a, a_pdf, pno, wd, spec_a,   # once per batch page
                          any(is_formula(ln) for ln in lv))
            bpdf, failed, dropped, bo = fut.result()
    else:
        bpdf, failed, dropped, bo = comp(texts, sizes, pre, wd)
    # the page's own maths faces take a symbol font each, and with the author's packages TeX's 16 maths families can
    # run out: the page is set as before them, never left uncompiled for them (T1 arxiv.1901.05797 p5, bm: 3 records
    # exact -> NOT_COMPILED). JUDGE1 says so in own_faces_off
    faces_off = bool(ops) and not standin and any(ALPHABETS_FULL in e or SYMBOLS_FULL in e
                                                  for e in list(failed.values()) + getattr(failed, "log", []))
    if faces_off:
        texts = [plain.get(n, t) for n, t in enumerate(texts)]
        pre = pre_plain
        os.makedirs(os.path.join(wd, "faces-off"), exist_ok=True)
        bpdf, failed, dropped, bo = own(texts, sizes, pre, os.path.join(wd, "faces-off"))
    gone = UNMAPPABLE | dropped
    side_b, fut_b = None, None
    if os.path.exists(bpdf):                        # the reading's trace, origins (and fonts) while its stext is read
        pool_b = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        fut_b = pool_b.submit(Spec, bpdf, bo + 1, bo + len(lv), os.path.join(wd, "specB"),
                              os.path.join(wd, "fontsB") if route == "glyph" else None)
        pool_b.shutdown(wait=False)
    # the reading set in PK bitmaps (PK_PRE) has no ToUnicode: its T1 codes are read from the TeX tree's tables
    pk = os.path.exists(os.path.join(os.path.dirname(bpdf) or ".", PK_MAP))
    bc = chars(bpdf, bo + 1, bo + len(lv), t1_text() if pk else None, marked=True) if os.path.exists(bpdf) else []
    spec_b = fut_b.result() if fut_b is not None else None
    if not bc:
        spec_b = None
    if route == "glyph" and spec_b is not None:
        side_b = (Fonts(bpdf, os.path.join(wd, "fontsB"), len(side_a[0].files), extract=False, truetype=True),
                  trace(bpdf, bo + 1, bo + len(lv), spec_b.trace_text))
    if spec_b:
        tr_b = side_b[1] if side_b else trace(bpdf, bo + 1, bo + len(lv), spec_b.trace_text)
        adv_b = setter_mod.advances(spec_b.trace_text)
        bc = [marks_home(cs, tr_b.get(bo + n + 1, []), adv_b) for n, cs in enumerate(bc)]
        for m in re.finditer(r'<page number="(\d+)".*?</page>', spec_b.trace_text, re.S):
            drawn_b[int(m[1]) - bo - 1], other_b[int(m[1]) - bo - 1] = drawn_arrows(m[0])
            seen_b[int(m[1]) - bo - 1] = drawn_paths(visible(m[0]))
        # the rendering's picture glyphs leave pairing as the page's do (`picture_glyphs`): a reading that draws the
        # page's picture sets the same fonts, and its copies came back unpaired (eqlists T1 arxiv.2004.05631v1 p70,
        # t-d64c8fcb58f61e65: 6 "U B U+FFFD", residual 0 -> 0.0659 under d402747)
        t3b = type3_names(bpdf, None) if bc else set()     # the snippet's Type 3 fonts, every line's
        bc = [picture_glyphs(by_outline(mathb_pairs(spelled(identified(spec_b.chars(bo + n + 1, cs), t), t))), t,
                             t3b)[0]
              for n, cs in enumerate(bc) for t in (spec_b.traced(bo + n + 1, tr_b.get(bo + n + 1, [])),)]
    res = collections.Counter(lines=0, glyphs=0, flagged=0, style=0, glyph=0, not_compiled=0, unpaired_A=0,
                              unpaired_B=0, arrows_drawn=0, arrows_a=0, arrows_b=0, drawn_other_a=0, drawn_other_b=0, picture_glyphs_a=len(pictures), accents_on_ink=0, bars_on_ink=0, accents_folded=0, lines_flat=0, misplaced=0, misspaced=0, maths_style=0, wildcard=0, wildcard_flagged=0, unmappable=0, unmeasurable=0, letters_unnamed=0, rules_a=0,
                              rules_missing=0, rules_invented=0, strokes_a=0, strokes_missing=0, strokes_invented=0, own_faces=len(own_fams), delimiter=0, maths_text=0)
    if faces_off:
        res["own_faces_off"] = 1
    b_total = 0                                     # rendered glyphs of the lines that typeset
    # the faces set in the page's own programs: the header read the same whether the own-font route acted or not
    # (state 151: lib:840d3e7b6fef p242 "family palatino" with no own face, and nothing showed it)
    own_note = (", own: " + ", ".join(sorted(own_fams))) if own_fams else ""
    print(f"# page {pno}: family {fam}, {len(lv)} lines, A chars {len(ac)}, snippet pages {len(bc)}, set by {set_by}"
          f"{own_note}", file=out)
    for guess in ownfont.guessed(pre or "") if own_fams else ():
        print("# " + guess, file=out)
    if set_by == "setter":
        res["setter"] = 1
    for e in getattr(failed, "log", ()):            # every LaTeX error the reading's compile met (TexErrors)
        print("TEXERR " + e, file=out)
    if len(bc) != len(lv):            # the document itself did not come out page for page: no line is trusted
        failed = {i: failed.get(i, "no snippet page (document failed)") for i in range(len(lv))}
        bc = []
    for i, e in sorted(failed.items()):              # the line's region box last (the error text has spaces)
        q = box(lv[i])
        print(f"N L{i} NOT_COMPILED {e} {math.floor(q[0])} {math.floor(q[1])} {math.ceil(q[2])} {math.ceil(q[3])}",
              file=out)
    res["not_compiled"] = len(failed)
    # a line refused for its own LaTeX is unread and its characters unplaced: its page ink stays missing (a_unpaired)
    # and its characters count as rendered glyphs with no partner (b_unpaired), so broken LaTeX never pays less than
    # the same text compiled (coordinator 2026-12-25: pdfreader-fb's ital 007 p2, a 27k-character doubled line,
    # residual 0.018 refused against 0.469 compiled). A group's failure (a timeout, no document) is the judge's: free
    res["refused_chars"] = refused_total(lv, failed)
    # characters dropped from the snippets (U+FFFD, and any pdflatex said it cannot set): the page's glyphs there
    # stay unpaired original ink, counted once
    res["unmappable"] = sum(1 for i, ln in enumerate(lv) if i not in failed for ch in ln["text"] if ch in gone)
    for ch in sorted(dropped):
        print(f"D U+{ord(ch):04X} dropped (pdflatex cannot set it)", file=out)
    boxes = [box(ln) for ln in lv]
    owner = line_owners(ac, boxes, k)
    for ci, li in sorted(owner.items()):             # what the caller's boxes take out of a line, one X line each
        if lv[li].get("exclude") and shut_out(ac[ci], lv[li]):
            del owner[ci]
            res["excluded"] += 1
            c = ac[ci]
            print("X L%d A %s %d %d %d %d" % (li, c[0], math.floor(c[3] * S), math.floor(c[4] * S),
                                              math.ceil(c[5] * S), math.ceil(c[6] * S)), file=out)
    for li, t in sorted(no_tag.items()):
        print("X L%d B %s" % (li, t), file=out)
    of_line = collections.defaultdict(list)          # the page's glyphs per line, in page order
    for ci, c in enumerate(ac):
        if ci in owner:
            of_line[owner[ci]].append(c)
    work, places, hplaces, bar_pairs, accent_pairs = [], {}, {}, set(), set()                    # per judged line: (i, ln, b, ca, cb, pairs, U lines)
    for i, ln in enumerate(lv[:len(bc)]):
        if i in failed:
            continue
        b_total += len(bc[i])
        b = boxes[i]
        ca = sorted(of_line.get(i, ()), key=lambda c: c[1])
        u = along(ca, side_a[1]) if side_a is not None else None
        if u:                                       # a rotated line: its glyphs in the order they are written
            ca = sorted(ca, key=lambda c: c[1] * u[0] + c[2] * u[1])
        cb = sorted(bc[i], key=lambda c: c[1])
        if not u:                                   # the page's u + dieresis against the reading's u-dieresis
            n = len(ca)
            ca = composed(ca, cb)
            res["accents_folded"] += n - len(ca)
        if not ca or not cb:
            res["lines_empty"] += 1
            if b[3] <= b[1] or b[2] <= b[0]:        # a region of height or width 0 holds no page glyph: a reader's
                res["lines_flat"] += 1              # fault, counted apart (lib:d68e0271bd4d p334: 9 lone en dashes)
            continue
        ca, cb, pairs, ua, ub, by_row = choose_order(ca, cb, rows_allowed=not u)
        res["lines_by_row"] += by_row
        ulines = []
        if is_formula(ln):                           # maths only: in prose the x order is the reading order
            pairs, ua, ub = repair(pairs, ua, ub, ca, cb)
            pairs, ua, ub = twins(pairs, ua, ub)
        pairs, ua, ub = coincident(pairs, ua, ub, ca, cb)
        pairs, ua, ub = wildcards(pairs, ua, ub, ca, cb)   # MathTime Pro 2's leftovers, by place (WILD)
        ua, ub, taken = stacked_pieces(pairs, ua, ub)
        res["bar_pieces_a"] += taken[0]
        res["bar_pieces_b"] += taken[1]
        here = [k for k, (_, p, q, y, _) in enumerate(drawn) if k not in drawn_taken
                and b[0] <= (p + q) / 2 * S <= b[2] and b[1] <= y * S <= b[3]]
        there = drawn_b.get(i, []) if not u else []
        if is_formula(ln) and not u and (here or there):
            ub, n, took = on_drawn(pairs, ub, [drawn[k] for k in here])
            res["arrows_drawn"] += n
            res["arrows_a"] += len(here)
            res["arrows_b"] += len(there) + len(took)
            drawn_taken.update(here)
            rest = [drawn[k] for n, k in enumerate(here) if n not in took]
            lost, extra = drawn_alike(pairs, rest, there)
            res["rules_a"] += len(here)              # drawn ink, counted as a rule is: one each in the denominator
            res["rules_missing"] += len(lost)
            res["rules_invented"] += len(extra)
            adx, ady = b_to_a(pairs, ca, cb)
            arrow_lines[i] = ["R L%d %s %d %d %d %d arrow" % ((i, what) + tuple(round(v) for v in box)) for what, box in
                              [("missing", arrow_box(rest[k])) for k in lost]
                              + [("invented", arrow_box((w, p + adx, q + adx, y + ady, kd)))
                                 for w, p, q, y, kd in (there[k] for k in extra)]]
        res["unpaired_A"] += len(ua)
        res["unpaired_B"] += len(ub)
        # positions in the R lines' frame (the page at 400 dpi, px): the page glyph's quad box; a rendered glyph's
        # quad box carried into the page by the line's median pair offset (by its glyphs' extents when none paired)
        dx, dy = b_to_a(pairs, ca, cb)
        ulines += [f"U L{i} A {c[0]} {pbox(c)}" for c in ua]
        ulines += [f"U L{i} B {c[0]} {pbox(c, dx, dy)}" for c in ub]
        # a rendered accent the page has as ink but not as a glyph (\overline drawn as a rule where the reading
        # wrote \bar, board 2103.01507 p118): placed relative to its base's partner and XORed against the page's
        # ink there, like any glyph. A reading that drops the accent still leaves the page's ink unpaired.
        used_b = {id(q) for _, q in pairs}
        for acc in cb:
            if id(acc) in used_b or not is_accent(acc[0]):
                continue
            base = None
            for pa, pbb in pairs:
                if pbb[5] <= acc[3] or pbb[3] >= acc[5]:
                    continue
                gap = pbb[4] - acc[6]
                if -0.5 * max(acc[6] - acc[4], 1.0) <= gap <= max(pbb[6] - pbb[4], 1.0) and (base is None or gap < base[0]):
                    base = (gap, pa, pbb)
            if base is None:
                continue
            _, pa, pbb = base
            dx, dy = pa[1] - pbb[1], pa[2] - pbb[2]          # B frame -> A frame (pt)
            pseudo = (acc[0], acc[1] + dx, acc[2] + dy, acc[3] + dx, acc[4] + dy, acc[5] + dx, acc[6] + dy, acc[7], acc[8])
            # ink the page has as a glyph is that glyph's: a second accent landing on the page's one accent is not
            # on ink the page lacks a glyph for (eqlists 1908.11682 p4: \bar{\bar 0} against \bar 0, the inner bar
            # placed on the page macron its outer bar had paired, XOR 16 solid 0, read exact). It stays unpaired
            if any(is_accent(c[0]) and iou_quads(c, pseudo) > ACCENT_ON_GLYPH for c in ca):
                continue
            pairs.append((pseudo, acc))
            accent_pairs.add(id(pseudo))
            res["unpaired_B"] -= 1
            res["accents_on_ink"] += 1
        # a rendered vertical bar the page has as ink but not as a glyph (a drawn evaluation bar where the reading
        # wrote |: held-out lib:2ffb2566c9f4 p78, the C reading's two |, a 3 px page stroke beside each, unpaired):
        # placed by the offset of the nearest pair in x and XORed against the page's ink there, as an accent on ink
        # is. Where the page has no such ink, the XOR flags it: a glyph finding instead of an unpaired one
        free_b = {id(q) for q in ub}                 # a bar's own pieces (stacked_pieces) are not free: paired twice
        for bar in cb:                              # they read b_unpaired -6 (heldout Chats-5 p6)
            if (id(bar) in used_b or id(bar) not in free_b or bar[0] not in BARS or not pairs
                    or any(q is bar for _, q in pairs)):
                continue
            cx = (bar[3] + bar[5]) / 2
            pa, pbb = min(pairs, key=lambda pq: abs((pq[1][3] + pq[1][5]) / 2 - cx))
            dx, dy = pa[1] - pbb[1], pa[2] - pbb[2]
            pseudo = (bar[0], bar[1] + dx, bar[2] + dy, bar[3] + dx, bar[4] + dy, bar[5] + dx, bar[6] + dy, bar[7], bar[8])
            pairs.append((pseudo, bar))
            bar_pairs.add(id(pseudo))
            res["unpaired_B"] -= 1
            res["bars_on_ink"] += 1
            gone = next((k for k, x in enumerate(ulines) if x.startswith(f"U L{i} B {bar[0]} ")), None)
            if gone is not None:
                del ulines[gone]
        res["lines"] += 1
        places[i] = [0.0] * len(pairs) if u else placed(pairs)   # a rotated line: not measured
        if not u and is_formula(ln):                 # a block on another row (`row_placed`)
            places[i] = row_placed(pairs, ca, cb, places[i])
        hplaces[i] = (hplaced(pairs, accent_pairs | bar_pairs, ca, cb)    # display lines only (HPLACE)
                      if not u and ln.get("type") in ("math", "equation") else [0.0] * len(pairs))
        work.append((i, ln, b, ca, cb, pairs, ulines))
    scores, page400, bpages, near = {}, None, {}, {}
    glyph_owners = [(c, owner[ci]) for ci, c in enumerate(ac) if ci in owner]
    if route == "glyph" and work:
        scores, page400, bpages, gnames, near = glyph_scores(side_a, side_b, spec_b, bpdf, ac, work, wd, res, bo)
    stages, mt = {}, None
    if route == "glyph" and work:                   # rule_ink's pixel stage for every formula line in one C call:
        aw, ah, ab, a400 = page400.get()
        # a first pass collects the requests, the second reads them; the page's own rules are one request (J9)
        reqs, where = [((a400, INK, 1, 0, 0), [(c[3] * S - 1, c[4] * S - 1, c[5] * S + 1, c[6] * S + 1) for c in ac],
                        (0, 0, aw - 1, ah - 1))], {}

        def collect(i):
            def st(side, quads, reg):
                f = a400 if side == "A" else bpages[i][3]
                where[(i, side)] = len(reqs)
                reqs.append(((f, INK, 1, 0, 0), quads, reg))
                return []
            return st
        for i, ln, b, ca, cb, pairs, _ in work:
            if is_formula(ln) and pairs:
                rule_ink(i, b, ca, cb, pairs, (aw, ah, ab, 0, 0), bpages[i][:3], collections.Counter(), io.StringIO(),
                         boxes=boxes, glyphs=[], display=ln.get("type") in ("math", "equation"), up=1,
                         stage=collect(i), inside_only=rules_inside, a_page=[], a_seen=[])
        got = rules_job(reqs, wd)
        mt = mathpix_tables([lines_json] + list(peers or []), pno, pw_pt)
        strokes = not_shafts(not_page_glyphs(got[0], ac), drawn)
        if any(rule_like(comp) for comp, _ in strokes):
            strokes, took = letter_ink(strokes, ac, memo(("not_embedded", a_pdf, pno), not_embedded, a_pdf, pno),
                                       memo(("ink_commands", a_pdf, pno), ink_commands, spec_a.trace_text))
            for font, n in sorted(took.items()):
                print(f"# letter ink, no bar: {n} marks over letters in {font}, which the page does not embed", file=out)
        a_seen = [comp_box(comp) for comp, touch in strokes if touch <= 0.3 * len(comp)]
        a_page = page_rules([(c, t) for c, t in strokes if rule_like(c)], ac, (aw, ah, ab),
                            None if mt is None else (lambda ra, rb: in_tables(mt, *comp_centre(ra))
                                                     and in_tables(mt, *comp_centre(rb))))
        for i, *_ in work:
            stages[i] = (lambda i: lambda side, quads, reg: got[where[(i, side)]])(i)
        a_owner = [rule_owner(c, boxes, glyph_owners, rules_inside) for c in a_page]
    for i, ln, b, ca, cb, pairs, ulines in work:
        for u in ulines + arrow_lines.get(i, []):
            print(u, file=out)
        sized = line_rendered_size(pairs)
        if sized:
            print(f"# size L{i} {sized}", file=out)
        if route == "glyph":
            for k, ((t, ax, ay, qx0, qy0, qx1, qy1, fa, *_), (tb, bx, by, _, _, _, _, fb, *_)) in enumerate(pairs):
                r = scores[(i, k)]
                if isinstance(r, str):                  # no outline on the reading's side: not judged
                    res["no_outline"] += 1
                    print(f"O L{i} {t} {tb} {r}", file=out)
                    continue
                xo, so, pc = r[:3]
                holes = r[3:5] if len(r) >= 5 and min(r[3:5]) >= 0 else None
                shape = wild_shape(r, near.get((i, k), ()), html.unescape(tb)) if wild(fa) else None
                ga, gb = gnames.get((i, k), ("", ""))
                # a TeX font's glyph names its character; where the page's ToUnicode says another letter, the name
                # is the page's character (coordinator, 2026-12-06; wkolbe-81: lib:8fb4c29480b2 p4's CMMI12 code 18
                # is "theta" in the program and cmmi12.afm, its ToUnicode says omega; code 14 "delta", ToUnicode d)
                t = page_character(t, ga, fa)
                coded = mt2_symbol(fa, ga)          # a MathTime Pro 2 code the table knows: the page's character is
                if coded:                           # certain, and its shape against another design no longer asked
                    t, shape = coded, None
                # under \\textsc a lowercase letter IS the small capital: a case-only difference on such a line is the
                # page's faked small caps (held-out lib:2e7715ad935a p202, FIGURE: a full F, smaller IGURE), not a
                # reading error; MathPix's plain lowercase Figure stays strict
                trusted = twin_strict(t, tb, ga) and not (
                    "\\textsc" in ln.get("text", "") and html.unescape(t) == html.unescape(tb).upper()) and not (
                    one_symbol(t, tb, fb, ln.get("text", "")))
                trusted = trusted or bool(coded) and not one_drawing(t, tb)
                # an OpenType maths font's own code says its sign: another one is the reading's error, as before `no_copy`
                trusted = trusted or (standin and bool(OTFMATH_UNSET.search(fa.split("+")[-1])) and t != tb
                                      and two_characters(html.unescape(t), html.unescape(tb)) and not one_drawing(t, tb))
                told = 0 if trusted or shape is not None else stand_in_tells(r, near.get((i, k), ()), t, tb, fa)
                trusted = trusted or told > 0
                res["letters_unnamed"] += not coded and letter_unnamed(t, ga)
                flag = glyph_flag(so, holes, t, tb, trusted, pc) if shape is None else shape >= MARGIN
                # measured where the page's own program drew BOTH sides: a face in own_fams that the reading set in
                # maths (\\mathrm{K}: TeX's maths roman, not the page's Times Ten) is two designs again (held-out
                # lib:7e9f02b4f39f p287 at 7055e8b, MathPix 3/4 -> 2/4 formulas exact on \\mathrm{K}_5, \\mathrm{A}_1)
                own = fa.split("+")[-1] in own_fams and bool(OWN_TAG.match(fb.split("+")[-1]))
                # both sides one program: one character draws the same up to rasterising (solid 0 on 2898 of 2945 such
                # pairs of ours on fncom p3, 3051 of 3095 on lib:a5bfafbb1e44 p8), so two characters are told apart
                # as a trusted pair's, by TWIN_THRESHOLD, though a CID font names no glyph (planted b -> o at 5 pt
                # there, solid 5: passed once its letters were set in the page's own italic). A text layer that
                # names the glyph wrongly costs nothing: the right reading draws the page's own glyph again, solid 0
                if own and shape is None and not trusted and two_characters(html.unescape(t), html.unescape(tb)):
                    flag = glyph_flag(so, holes, t, tb, True, pc)
                if trusted and unsettable(fa) and not own:  # the stand-in's ink says nothing there; the character does
                    flag = True
                if id(pairs[k][0]) in bar_pairs:    # a bar against a drawn stroke pairs as rules do (bar_on_ink)
                    flag = not bar_on_ink(page400.get(), pairs[k][0])
                if id(pairs[k][0]) in accent_pairs:  # an accent on ink where the page has none is the reading's own
                    flag = flag or not accent_on_ink(page400.get(), pairs[k][0], xo)
                sa, sb = upright_in_maths(t, face(fa, ga)), upright_in_maths(tb, face(fb, gb))
                if coded:
                    _, sa, sb = known_code(ga, fa, sa, sb)
                if maths_digit(t, tb, fa, fb, fam) and "x" not in sa:
                    sa = "x" if sa == "-" else sa + "x"  # a digit the page set as maths, the reading as text
                if text_digit(t, tb, fa, fb, fam) and "x" not in sb:
                    sb = "x" if sb == "-" else sb + "x"  # and the other way round
                if flag and legacy_italic(t, tb, sa, sb, fa, pairs[k][0][8], pairs[k][1][8]):
                    flag = False                    # the page's maths letter in a design TeX no longer ships
                    res["legacy_italic"] += 1
                if flag and t == tb and mathb_unit(t, fa, fb):
                    flag = False                    # mathb's := against the reading's : and =, one unit by character
                pl, hpl = places[i][k], hplaces[i][k]
                stand = set_by == "setter" and setter_mod.stand_in(fa, fb)
                kind = count(res, t, tb, sa, sb, fa, flag, pl, stand, maths_face(t, sa, sb, fa, fb), shape, trusted,
                             own, hpl=hpl, unmapped=unmapped_face(fa), right=told < 0,
                             word=wild_word(r, near.get((i, k), ()), t, tb) if shape is not None else "",
                             scanned=scanned, peer=peer_has((t, ax, ay, qx0, qy0, qx1, qy1), t, tb),
                             design=same_design(fa, fb, pairs[k][0][8], pairs[k][1][8]))
                if flag or abs(pl) > PLACE or abs(hpl) > HPLACE:
                    flagged.add((i, k))
                if kind == "g":
                    counted.add((i, k))
                print(f"G L{i} {t} {tb} {int(t == tb)} {xo} {so} {pc} "
                      f"{int(flag or abs(pl) > PLACE or abs(hpl) > HPLACE)} {sa} {sb} {fa} "
                      f"{pbox((t, ax, ay, qx0, qy0, qx1, qy1))} {round(pl, 3) + 0.0:.3f} {kind}", file=out)
                if abs(hpl) > HPLACE:
                    print(f"H L{i} {t} {round(hpl, 3) + 0.0:.3f}", file=out)
                why = excused(t, tb, sa, sb, fa, kind)
                if why:                                  # E: right by text, not by ink (board: "right by text")
                    res[why] += 1
                    print(f"E L{i} {t} {why}", file=out)
                if flag or abs(pl) > PLACE or abs(hpl) > HPLACE:
                    print(read_face(i, t, fb, pairs[k][0][8], pairs[k][1][8]), file=out)
            if is_formula(ln) and pairs:
                aw, ah, ab, _ = page400.get()
                kept_b, known = [], ([], [], [], [])
                rule_ink(i, b, ca, cb, pairs, (aw, ah, ab, 0, 0), bpages[i][:3], res, out, boxes=boxes,
                         glyphs=glyph_owners, display=ln.get("type") in ("math", "equation"), up=1, stage=stages[i],
                         inside_only=rules_inside, a_page=a_page, a_owner=a_owner, tables=mt, a_seen=a_seen,
                         shafts=drawn_b.get(i, []), kept_boxes=kept_b, known=known)
                if ln.get("type") in ("math", "equation"):
                    if not seen_a:
                        seen_a.append(drawn_paths(visible(spec_a.trace_text)))
                    pt = lambda qs: [tuple(v / S for v in q) for q in qs]
                    held = page_strokes(seen_a[0], b, boxes, drawn, pt(known[3]))
                    marks = accent_pairs | bar_pairs
                    on_ink = [p[0][3:7] for p in pairs if id(p[0]) in marks]
                    res["strokes_a"] += strokes_asked(held, pt(known[0]), on_ink)
                    found = stroke_findings(
                        held,
                        straight_strokes(seen_b.get(i, []), None, drawn_b.get(i, [])),
                        [p for p in pairs if id(p[0]) not in marks] or pairs, (pt(known[0]), pt(known[1])),
                        on_ink, pt(known[2] + [tuple(map(float, q.split()[3:7])) for q in arrow_lines.get(i, [])]),
                        [p[0][3:7] for k, p in enumerate(pairs) if (i, k) in counted],
                        straight_strokes(seen_a[0], [v / S for v in b], drawn),
                        tuple([s for s in straight_strokes(*q, least=2.0) if math.dist(s[:2], s[2:]) < 3] for q in
                              ((seen_a[0], [v / S for v in b], drawn), (seen_b.get(i, []), None, drawn_b.get(i, [])))),
                        sum((i, k) in flagged for k in range(len(pairs))))
                    for word, q in found:
                        res["strokes_" + word] += 1
                        print(f"K L{i} {word} " + " ".join(f"{v * S:.0f}" for v in q), file=out)
                res["drawn_other_a"] += uncompared(other_a, b, [comp_box(c) for c in a_page])
                res["drawn_other_b"] += uncompared(other_b.get(i, []), (0, 0) + bpages[i][:2], kept_b)
            continue
        pw, ph, pb = pgm(bpdf, bo + i + 1, DPI * UP)
        mg = 240                                              # 30 px at 400 dpi: ink above a tight box (accents)
        cx0, cy0 = max(0, int(b[0]) * UP - mg), max(0, int(b[1]) * UP - mg)
        aw, ah, ab = pgm(a_pdf, pno, DPI * UP, (cx0, cy0, int(b[2] - b[0]) * UP + 2 * mg, int(b[3] - b[1]) * UP + 2 * mg))
        for k, ((t, ax, ay, qx0, qy0, qx1, qy1, fa, *_), (tb, bx, by, _, _, _, _, fb, *_)) in enumerate(pairs):
            X, Y = ax * S + OX, ay * S + OY             # A's origin on the 400 grid
            u, v = bx * S * UP, by * S * UP             # B's origin on the UP x 400 grid
            diff = set()
            for y in range(int(qy0 * S) - 2, int(qy1 * S) + 3):
                ty = y * UP + UP // 2 - cy0
                sy = int(v + (y * UP + UP // 2 - Y * UP))
                for x in range(int(qx0 * S) - 2, int(qx1 * S) + 3):
                    tx = x * UP + UP // 2 - cx0
                    a_ink = 0 <= ty < ah and 0 <= tx < aw and ab[ty * aw + tx] < INK
                    sx = int(u + (x * UP + UP // 2 - X * UP))
                    b_ink = 0 <= sx < pw and 0 <= sy < ph and pb[sy * pw + sx] < INK
                    if a_ink != b_ink:
                        diff.add((x, y))
            xo, so, pc = score(diff)
            flag = so >= THRESHOLD
            sa, sb = style(fa) or "-", style(fb) or "-"
            pl, hpl = places[i][k], hplaces[i][k]
            kind = count(res, t, tb, sa, sb, fa, flag, pl, maths=maths_face(t, sa, sb, fa, fb), hpl=hpl,
                         design=same_design(fa, fb, pairs[k][0][8], pairs[k][1][8]),
                         unmapped=unmapped_face(fa), scanned=scanned,
                         peer=peer_has((t, ax, ay, qx0, qy0, qx1, qy1), t, tb))
            print(f"G L{i} {t} {tb} {int(t == tb)} {xo} {so} {pc} {int(flag or abs(pl) > PLACE or abs(hpl) > HPLACE)} "
                  f"{sa} {sb} {fa} {pbox((t, ax, ay, qx0, qy0, qx1, qy1))} {round(pl, 3) + 0.0:.3f} {kind}", file=out)
            if abs(hpl) > HPLACE:
                print(f"H L{i} {t} {round(hpl, 3) + 0.0:.3f}", file=out)
            why = excused(t, tb, sa, sb, fa, kind)
            if why:
                res[why] += 1
                print(f"E L{i} {t} {why}", file=out)
            if flag or abs(pl) > PLACE or abs(hpl) > HPLACE:
                print(read_face(i, t, fb, pairs[k][0][8], pairs[k][1][8]), file=out)
        if is_formula(ln) and pairs:
            rule_ink(i, b, ca, cb, pairs, (aw, ah, ab, cx0, cy0), (pw, ph, pb), res, out, boxes=boxes,
                     glyphs=glyph_owners,
                     display=ln.get("type") in ("math", "equation"), inside_only=rules_inside)
    if route == "glyph" and work:                   # a page rule no formula line of the reading judged: missing (J9)
        judged = {i for i, ln, b, ca, cb, pairs, _ in work if is_formula(ln) and pairs}
        for comp, li in zip(a_page, a_owner):
            if li in judged or (li is None and rules_inside):
                continue
            res["rules_a"] += 1
            res["rules_missing"] += 1
            xs, ys = [p[0] for p in comp], [p[1] for p in comp]
            print(f"R L{'-' if li is None else li} missing {min(xs)} {min(ys)} {max(xs) + 1} {max(ys) + 1} {len(comp)}",
                  file=out)
    # page-wide counts for the board's ink residual (coordinator, 2026-11-17): every original glyph that paired
    # with nothing (outside any line, in an empty or uncompiled line, or skipped by the alignment) and every
    # rendered glyph with no partner
    res["a_glyphs"] = len(ac)
    # accents and bars on ink pair no A glyph (their A side is the page's ink: held-out lib:2ffb2566c9f4 p78 read
    # a_unpaired 14 where its lines left 16 page glyphs unpaired); an accent folded into its base letter (`composed`)
    # is paired with it; a bar's own pieces (`stacked_pieces`) are that bar
    res["a_unpaired"] = (len(ac) - (res["glyphs"] - res["accents_on_ink"] - res["bars_on_ink"] + res["accents_folded"])
                         - res["bar_pieces_a"])
    res["b_unpaired"] = b_total - res["glyphs"] - res["bar_pieces_b"] - res["arrows_drawn"]   # a bar's pieces are the bar (stacked_pieces)
    res["b_unpaired"] += res["refused_chars"]        # a refused line's characters (above)
    if standin:                                     # the page's glyphs in faces no family sets: JUDGE1 is integers
        res["unmapped_glyphs"] = sum(1 for c in ac if unmapped_face(c[7]))   # (rects, board_run read int)
        res["unmapped"] += 0
        print("# unmapped share %.4f (%d of %d page glyphs in faces no family sets; set in %s as a stand-in)"
              % (res["unmapped_glyphs"] / len(ac) if ac else 0.0, res["unmapped_glyphs"], len(ac), fam), file=out)
    if route == "glyph" and _MEMO is None:         # the page renders were intermediate (about 15 MB a page); a
        for f in os.listdir(wd):                    # batch shares one page's render between jobs: removed at its end
            if re.fullmatch(r"a400\.pgm|[br]\d+-\d+\.pgm", f):
                os.remove(os.path.join(wd, f))
    print("JUDGE1 " + " ".join(f"{k} {v}" for k, v in sorted(res.items())), file=out)
    status = "OK" if res["glyphs"] else ("NOT_COMPILED" if res["not_compiled"] else "NO_TEXT")
    if standin and status == "OK":
        status = "OK_STANDIN"
    print(f"STATUS {status}", file=out)          # a page with 0 pairs has no residual
    return res


def not_judged(e: tool.ToolDied) -> str:
    """the whole judge.out of a page a tool died on: no JUDGE1, so no residual, and never STATUS OK"""
    return "ERROR %s\nSTATUS NOT_JUDGED %s\n" % (e, e)


class _Need(Exception):
    """judge_batch's first pass: the page's lines are known, stop before setting them"""


def judge_batch(jobs: list, route: str = "render", bwd: str | None = None, setter: bool = True,
                rules_inside: bool = False) -> dict:
    """Many pages in one process (`inkcmp-judge --batch`): the reading's lines of all pages that share a preamble are
    set in ONE pdflatex run (compile_group); its start-up was most of the 0.40 s it cost per page. jobs:
    [(original pdf, page, lines.json, work dir[, peers[, extra preamble]])]; each job's judge output goes to <work dir>/judge.out, as one
    `inkcmp-judge ... --work <work dir>` would print it. A group whose PDF does not come out page for page is set again
    page by page. Returns counts."""
    global _MEMO
    _MEMO = {}
    stats = collections.Counter(jobs=len(jobs))
    bwd = bwd or tempfile.mkdtemp(prefix="inkcmp-judge-batch-")
    os.makedirs(bwd, exist_ok=True)

    pending = set(range(len(jobs)))
    given = {}

    def release(j):
        """job j is judged: what the batch kept for its page and its snippets goes, unless a job still to come reads
        it (the columns of one page share the page's side)"""
        pending.discard(j)
        pages = {(jobs[k][0], jobs[k][1]) for k in pending}
        pdfs = {os.path.abspath(jobs[k][0]) for k in pending} | {os.path.abspath(given[k][0]) for k in pending
                                                                   if k in given}
        readings = {os.path.abspath(jobs[k][2]) for k in pending}
        for key in [k for k in _MEMO if (k[1], k[2]) not in pages and not (k[0] == "scan-snip" and k[1] in pdfs)
                    and not (k[0] == "scan-lines" and k[1] in readings)]:
            del _MEMO[key]
        for key in [k for k in _STEXT if k[0] not in pdfs]:
            del _STEXT[key]

    def guard():
        """the memory rule, before each page: stop under MEM_FLOOR; over RSS_LIMIT drop what is kept between pages"""
        avail, rss = memory()
        if avail is not None and avail < MEM_FLOOR:
            raise MemoryFloor("MemAvailable %d MB, under %d MB: the batch stops with %d of %d pages judged"
                              % (avail >> 20, MEM_FLOOR >> 20, len(jobs) - len(pending), len(jobs)))
        if rss is not None and rss > RSS_LIMIT:
            _MEMO.clear()
            _STEXT.clear()
            stats["memory_released"] += 1

    def finish(j, compiler):
        guard()
        a, p, lj, wd = jobs[j][:4]
        pe = jobs[j][4] if len(jobs[j]) > 4 else None
        xp = jobs[j][5] if len(jobs[j]) > 5 else ""
        buf = io.StringIO()
        err = ""
        try:
            judge(a, p, lj, wd, out=buf, route=route, compiler=compiler, setter=setter, peers=pe,
                  rules_inside=rules_inside, extra_pre=xp)
        except _Need:
            raise
        except tool.ToolDied as e:                   # what was printed before it died is no judgement of this page
            buf = io.StringIO(not_judged(e))
            stats["not_judged"] += 1
        except Exception:
            import traceback
            err = traceback.format_exc()
            stats["errors"] += 1
        with open(os.path.join(wd, "judge.out"), "w", encoding="utf-8") as fh:
            fh.write(buf.getvalue())
            if err:
                fh.write("\n--- stderr ---\n" + err)
        release(j)
    # the groups' PDFs are made once, in bwd and not in a job's wd: kept out of tool's cache (a warm board batch wrote
    # 184 entries no run asks again, 30e9190)
    tool.SCRATCH.append(os.path.abspath(bwd))
    try:
        reqs = {}
        for j, job in enumerate(jobs):
            os.makedirs(job[3], exist_ok=True)

            def collect(texts, sizes, pre, w, j=j):
                reqs[j] = (texts, sizes, pre)
                raise _Need()
            try:
                finish(j, collect)                   # pages that need no snippet (family unmapped) finish here
            except _Need:
                pass
        groups = collections.defaultdict(list)
        for j, (texts, sizes, pre) in reqs.items():
            if texts:
                groups[pre].append(j)
        for g, (pre, js) in enumerate(groups.items()):
            gwd = os.path.join(bwd, "group-%d" % g)
            os.makedirs(gwd, exist_ok=True)
            try:
                pdf, got = compile_group([reqs[j][:2] for j in js], pre, gwd)
            except tool.ToolDied:                    # page by page: a tool that is still dead names itself there
                stats["groups_tool_died"] += 1
                continue
            want = sum(len(reqs[j][0]) for j in js) + (got[0][2] if got else 0)   # + the fonts' page
            info = tool.run(["pdfinfo", pdf], capture_output=True, text=True).stdout if os.path.exists(pdf) else ""
            m = re.search(r"Pages:\s+(\d+)", info)
            if not m or int(m[1]) != want:           # one page's fatal error took the group down: page by page
                stats["groups_set_again"] += 1
                continue
            texts = page_texts(pdf)
            if not all(in_step(reqs[j][0], texts, first, set(failed)) for j, (failed, _, first) in zip(js, got)):
                stats["groups_out_of_step"] += 1     # a job given another job's pages: page by page
                continue
            stats["groups"] += 1
            for j, (failed, dropped, first) in zip(js, got):
                # TeX's 16 maths families are the group's, not the line's: alphabets other jobs used filled them, and
                # the line, set alone, compiles (eqlists 2002.06055, MnSymbol and mathpazo: 10 of 181 rows)
                if any(ALPHABETS_FULL in e for e in failed.values()):
                    stats["alphabets_alone"] += 1
                    continue
                given[j] = (pdf, failed, dropped, first)
        for j in reqs:
            finish(j, (lambda *a, v=given[j]: v) if j in given else None)
            stats["batched" if j in given else "alone"] += 1
    finally:
        _MEMO = None
        tool.SCRATCH.remove(os.path.abspath(bwd))
        for job in jobs:                            # the page renders the jobs shared (glyph route)
            if os.path.isdir(job[3]):
                for f in os.listdir(job[3]):
                    if re.fullmatch(r"a400\.pgm|[br]\d+-\d+\.pgm", f):
                        os.remove(os.path.join(job[3], f))
    return stats


#: the CLI's options that take a value, and their defaults
#: the command's route default is the board's instrument (board_run.py JUDGE_ROUTE): a call without --route took
#: render, and two re-judges measured another instrument than the board's without knowing it (pdfdrill-51's peer
#: test, this session's S2 gate legs, 2026-12-01)
OPTIONS = {"--peers": "", "--rects": None, "--batch": None, "--work": None, "--route": "glyph"}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    opt = dict(OPTIONS)
    for name in OPTIONS:
        if name in argv:
            j = argv.index(name)
            if j + 1 == len(argv):
                print(f"inkcmp-judge: {name} needs a value", file=sys.stderr)
                return 2
            opt[name] = argv[j + 1]
            del argv[j:j + 2]
    use_setter = "--no-setter" not in argv
    argv = [a for a in argv if a != "--no-setter"]
    wd, route, batch = opt["--work"], opt["--route"], opt["--batch"]
    peers = [x for x in opt["--peers"].split(",") if x]
    if route not in ("glyph", "render", "scan"):
        print("inkcmp-judge: --route glyph|render|scan", file=sys.stderr)
        return 2
    try:
        own_program()
    except OldProgram as e:                     # before any page: no number comes from another tree's program
        print(f"inkcmp-judge: {e}", file=sys.stderr)
        return 4
    if opt["--rects"] is not None:              # one residual per rectangle (T-0158, inkdrill/rects.py)
        if argv or not wd:
            print("inkcmp-judge --rects RECTS.tsv --work DIR: one row per rectangle, source doc page obj_id x0 y0 x1 y1"
                  " latex pdf [packages] (box in pt, CropBox frame, y down)", file=sys.stderr)
            return 2
        from . import rects
        out = rects.judge_rects(opt["--rects"], wd)
        st = collections.Counter(o["status"] for o in out)
        print("RECTS1 rows %d " % len(out) + " ".join(f"{k} {v}" for k, v in sorted(st.items()))
              + " out " + os.path.join(wd, "rects.out.tsv"))
        return 0
    if batch is not None:
        if argv:
            print("inkcmp-judge --batch JOBS.tsv [--route glyph|render] [--work DIR]: one job per line,"
                  " pdf<TAB>page<TAB>lines.json<TAB>work dir", file=sys.stderr)
            return 2
        with open(batch, encoding="utf-8") as fh:
            jobs = [(f[0], int(f[1]), f[2], f[3]) + ((f[4].split(","),) if len(f) > 4 and f[4] else ())
                    for f in (l.rstrip("\n").split("\t") for l in fh) if len(f) >= 4 and not f[0].startswith("#")]
        st = judge_batch(jobs, route=route, bwd=wd, setter=use_setter)
        print("BATCH1 " + " ".join(f"{k} {v}" for k, v in sorted(st.items())))
        return 0
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    a_pdf, pno, lj = argv[0], int(argv[1]), argv[2]
    buf = io.StringIO()
    try:
        if wd:
            os.makedirs(wd, exist_ok=True)
            judge(a_pdf, pno, lj, wd, out=buf, route=route, setter=use_setter, peers=peers)
        else:
            with tempfile.TemporaryDirectory(prefix="inkcmp-judge-") as d:
                judge(a_pdf, pno, lj, d, out=buf, route=route, setter=use_setter, peers=peers)
    except tool.ToolDied as e:
        print(not_judged(e), end="")
        return 3
    except BaseException:                           # any other error: what was printed before it, as ever
        print(buf.getvalue(), end="")
        raise
    print(buf.getvalue(), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
