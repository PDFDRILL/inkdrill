"""ownfont.py -- the page's own text font programs as pdflatex text fonts (glyph and render routes).

Why: pdflatex sets a reading in TeX's stand-in for the page's family (Nimbus for Times or Arial, URW Palladio for
newpx's TeX Gyre Pagella X, cm-super's typewriter for newtx's t1xtt), and where the two designs differ the judge
flags the same character in every column: on 114 held-out born pages (state 149) MathPix and ours shared .0097 of
their glyphs as such findings, lib:840d3e7b6fef p242 .189, eiii_2011 p38 .103 (rule-6 experiment, 2026-12-01,
work/run-files/owntex: .1990 -> .0593 and .1108 -> .0137 for MathPix, shared findings 313 -> 81 and 68 -> 4).

How: per text face (regular, bold, italic, bold italic; and the typewriter), the page font that draws most of its
glyphs in that face. Its program is the TeX tree's own copy where TeX has the same font (every character), else the
page's embedded program (Type 1, CFF, TrueType; a Type 3 font has none): fontforge writes it as pfb + afm under a
name `style` still reads the face from, afm2tfm makes a T1 (ec.enc) TFM, a \\pdfmapline and an NFSS family make it
the face. The page's own kind is replaced only (\\rmdefault on a serif page, \\sfdefault on a sans page), so a
reading that asks for the other kind still gets another design and its finding. Maths stays as it was.

The files are derived from the page and stay in the judge's work folder; they are never part of the repository.
"""
from __future__ import annotations

import collections
import hashlib
import os
import re
import shutil
import subprocess

#: the TFM of each face this process made: compile_group copies the ones its preamble names beside lines.tex
TFM: dict = {}
#: NFSS families: the page's own text and typewriter
FAMILY, MONO = "inkown", "inkownmono"
MONO_RE = re.compile(r"mono|courier|cmtt|tt$|txtt|inconsolata", re.I)
WORD = {"": "Regular", "b": "Bold", "i": "Italic", "bi": "BoldItalic"}
#: the fonts pdflatex itself loads for the judge's families (cm and cm-super, Latin Modern, the URW Nimbus and
#: Palladio fonts psnfss sets, Linux Libertine/Biolinum, DejaVu): a page set in one of them is set in the very font
#: already, with the judge's own care for its faces (OT1_TT, OT1_SL, small capitals, PK bitmaps), and keeps it.
#: Another font of the same family name is not one of them: newpx's TeX Gyre Pagella X against URW Palladio,
#: newtx's t1xtt against cm-super's typewriter (lib:840d3e7b6fef p242), Arial against Nimbus Sans
TEX_LOADED = re.compile(r"^(?:CM[A-Z]{1,6}\d+|SF[A-Z]{2}\d{4}|EC[A-Z]{2}\d{4}|LM(?:Roman|Sans|Mono)|NimbusRomNo9L|"
                        r"NimbusSanL|NimbusMonL|URWPalladioL|URWBookmanL|URWChanceryL|CenturySchL|LinLibertineT|"
                        r"LinBiolinumT|DejaVu|Utopia|URWGothic|Times-|Helvetica|Courier|Palatino-)")
_ENC = None


def enc() -> tuple[str, str]:
    """ec.enc (T1, the judge's text encoding): its path and its encoding name"""
    global _ENC
    if _ENC is None:
        path = subprocess.run(["kpsewhich", "ec.enc"], capture_output=True, text=True).stdout.strip()
        name = ""
        if path:
            with open(path, encoding="latin-1") as fh:
                m = re.search(r"/(\S+)\s*\[", fh.read())
                name = m[1] if m else ""
        _ENC = (path, name)
    return _ENC


def available() -> bool:
    return bool(shutil.which("fontforge") and shutil.which("afm2tfm") and enc()[0])


def make(src: str, face: str, mono: bool, cache: str) -> str | None:
    """one program as a T1 text font: its TeX name (also its FontName, which names the face for `style`), or None
    when fontforge or afm2tfm cannot make it"""
    with open(src, "rb") as fh:
        h = hashlib.sha256(fh.read()).hexdigest()[:6]
    # short: a font name in a PDF trace is cut at 31 characters with its subset tag (XXXXXX+), and a cut name finds
    # no program ("Ownb3fa0bf0e0-MonoRegula", held-out lib:840d3e7b6fef p242's typewriter lines)
    tag = "O%s-%s%s" % (h, "Mono" if mono else "", WORD.get(face, "Regular"))
    tfm = os.path.join(cache, tag + ".tfm")
    if not os.path.exists(tfm):
        os.makedirs(cache, exist_ok=True)
        pfb, afm = os.path.join(cache, tag + ".pfb"), os.path.join(cache, tag + ".afm")
        subprocess.run(["fontforge", "-quiet", "-lang=py", "-c",
                        "import fontforge, sys; f = fontforge.open(sys.argv[1]); f.fontname = f.familyname = "
                        "f.fullname = sys.argv[3]; f.generate(sys.argv[2], flags=('afm',))", src, pfb, tag],
                       capture_output=True, text=True, timeout=120)
        if not (os.path.exists(pfb) and os.path.exists(afm)):
            return None
        subprocess.run(["afm2tfm", afm, "-T", enc()[0], tfm], capture_output=True, text=True, cwd=cache, timeout=60)
        if not os.path.exists(tfm):
            return None
    TFM[tag] = tfm
    return tag


def same_tex_font(name: str) -> str | None:
    """the TeX tree's own copy of a page font (its FontName is the page font's name), else None"""
    from . import setter, type1
    path = setter.tex_type1(name)
    if not path:
        return None
    try:
        with open(path, "rb") as fh:
            fn = type1.parse(fh.read()).name
    except (OSError, ValueError, type1.FontNotType1):
        return None
    base = name.split("+")[-1]
    return path if fn in (base, re.sub(r"\d+$", "", base)) else None


def preamble(counts: collections.Counter, program, style, mathfont: str, sans: bool, standin: str, cache: str,
             standin_mono: str = "cmtt") -> tuple[str, dict]:
    """the preamble lines that set the page's text in its own programs, and page font name -> the NFSS family
    a line in it is set in. counts: page font name -> its text glyphs; program(name) -> its file or None;
    sans: the page's text family is a sans (its own family then replaces \\sfdefault, else \\rmdefault); standin:
    the NFSS family the judge set the page in before, which keeps drawing a face the page has no program of (a
    reading's \\textbf on a page with no bold is still another face, and still a style finding)"""
    if not available():
        return "", {}
    chosen, seen = {}, set()                         # (mono, face) -> (tag, page font); the faces decided
    for name, n in counts.most_common():
        st = style(name)
        if re.search(mathfont, name) or "x" in st:
            continue
        mono = bool(MONO_RE.search(name.split("+")[-1])) or "m" in st
        face = ("b" if "b" in st else "") + ("i" if "i" in st else "")
        if (mono, face) in seen:                     # a face is the page's most used font of it, or none: a
            continue                                 # minority font (a Utopia running head) never takes it over
        seen.add((mono, face))
        if TEX_LOADED.match(name.split("+")[-1]):
            continue
        # the page's own program first: TeX Live's TeXGyrePagellaX is another version of the page's (lib:840d3e7b6fef
        # p242: 116 findings against 17); the TeX tree's copy where the page's cannot be made
        src = program(name) or same_tex_font(name)
        tag = make(src, face, mono, cache) if src else None
        if tag:
            chosen[(mono, face)] = (tag, name)
    if not any(not mono and face == "" for mono, face in chosen):   # no regular text face of its own: as before
        return "", {}
    path, ename = enc()
    pre = []
    for tag, _ in chosen.values():
        pre.append("\\pdfmapline{+%s %s \" %s ReEncodeFont \" <%s <%s}"
                   % (tag, tag, ename, path, os.path.join(os.path.dirname(TFM[tag]), tag + ".pfb")))
    families = {}
    for fam, mono in ((FAMILY, False), (MONO, True)):
        faces = {face: tag for (m, face), (tag, _) in chosen.items() if m == mono}
        if not faces:
            continue
        pre.append("\\DeclareFontFamily{T1}{%s}{}" % fam)
        for face, tag in faces.items():
            pre.append("\\DeclareFontShape{T1}{%s}{%s}{%s}{<-> %s}{}"
                       % (fam, "b" if "b" in face else "m", "it" if "i" in face else "n", tag))
        for face in ("", "b", "i", "bi"):            # a face the page has no program of: the stand-in's
            if face not in faces:
                pre.append("\\DeclareFontShape{T1}{%s}{%s}{%s}{<-> ssub * %s/%s/%s}{}"
                           % (fam, "b" if "b" in face else "m", "it" if "i" in face else "n",
                              standin_mono if mono else standin, "b" if "b" in face else "m",
                              "it" if "i" in face else "n"))
        for (m, _), (_, name) in chosen.items():
            if m == mono:
                families[name.split("+")[-1]] = fam
    pre.append("\\renewcommand{\\%s}{%s}" % ("sfdefault" if sans else "rmdefault", FAMILY))
    if any(m for m, _ in chosen):
        pre.append("\\renewcommand{\\ttdefault}{%s}" % MONO)
    return "\n".join(pre), families


def place(pre: str, wd: str) -> None:
    """the TFMs a preamble's \\pdfmapline names, copied beside lines.tex (pdflatex finds a TFM in its folder)"""
    for tag in re.findall(r"\\pdfmapline\{\+(O[0-9a-f]{6}-\S+) ", pre):
        src = TFM.get(tag)
        dst = os.path.join(wd, tag + ".tfm")
        if src and not os.path.exists(dst):
            shutil.copyfile(src, dst)
