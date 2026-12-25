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
import functools
import hashlib
import os
import re
import shutil
import subprocess

from . import kpse
from . import tool

#: the TFM of each face this process made: compile_group copies the ones its preamble names beside lines.tex
TFM: dict = {}
#: the page being judged (judge.judge sets its work folder) and, per page, each tag's face as first made there. One
#: page asks for the same program more than once, with other options (the preamble with the page font's name;
#: judge.own_script and judge.mathtime_italic with none, so another guessed word space). Built in the page's own
#: folder, the first stood for all: the shared folder keeps that, or a later call repoints TFM[tag] to another face
#: (held-out lib:45f88c7592a6 p159, gate of 55f9f79: "word space of ? guessed")
PAGE = None
FIRST: dict = {}
#: NFSS families: the page's own text and typewriter
FAMILY, MONO = "inkown", "inkownmono"
MONO_RE = re.compile(r"mono|courier|cmtt|tt$|txtt|inconsolata", re.I)
WORD = {"": "Regular", "b": "Bold", "i": "Italic", "bi": "BoldItalic"}
#: a producer's obfuscation prefix (judge.PREFIX): "KhnwyxTimes-Roman" is URW Times (board lib:3fe71b4ef018 p328)
OBFUSCATION = re.compile(r"^(?:[A-Z][b-df-hj-np-tv-z]{5})+(?=[A-Z])")
#: the fonts pdflatex itself loads for the judge's families (cm and cm-super, Latin Modern, the URW Nimbus and
#: Palladio fonts psnfss sets, Linux Libertine/Biolinum, DejaVu): a page set in one of them is set in the very font
#: already, with the judge's own care for its faces (OT1_TT, OT1_SL, small capitals, PK bitmaps), and keeps it.
#: Another font of the same family name is not one of them: newpx's TeX Gyre Pagella X against URW Palladio,
#: newtx's t1xtt against cm-super's typewriter (lib:840d3e7b6fef p242), Arial against Nimbus Sans
TEX_LOADED = re.compile(r"^(?:CM[A-Z]{1,6}\d+|SF[A-Z]{2}\d{4}|SFBM[A-Z]{1,2}\d+|HFBR[A-Z]{0,2}\d+|EC[A-Z]{2}\d{4}|LM(?:Roman|Sans|Mono)|NimbusRomNo9L|"
                        r"NimbusSanL|NimbusMonL|URWPalladioL|URWBookmanL|URWChanceryL|CenturySchL|LinLibertineT|"
                        r"LinBiolinumT|DejaVu|Utopia|URWGothic|Times-|Helvetica|Courier(?!Std|New)|Palatino-|Inconsolata)")
_ENC = None


#: a font tool's bound in seconds (fontforge, afm2tfm, tftopl, pltotf), there only so a hang ends: 120 s turned a busy machine into a judge ERROR
#: (eqlists-67, 2026-12-25, dbfcb9d's chain: a page's Calibri merged from 11 subsets timed out at load 26-29, and
#: alone it judged in full, byte-equal to the run before). As judge.PDFLATEX_TIMEOUT
FONTFORGE_TIMEOUT = 600


def enc() -> tuple[str, str]:
    """ec.enc (T1, the judge's text encoding): its path and its encoding name"""
    global _ENC
    if _ENC is None:
        path = kpse.which("ec.enc").strip()
        name = ""
        if path:
            with open(path, encoding="latin-1") as fh:
                m = re.search(r"/(\S+)\s*\[", fh.read())
                name = m[1] if m else ""
        _ENC = (path, name)
    return _ENC


#: the faces built for one page are kept for the next (kpse.DIR's fonts/): each in a folder named by the full key of
#: what made it, so a font, a code or a tool that changed builds anew by itself, and nothing is cleared by hand
_VERSION = None


def version() -> bytes:
    """what every built face rests on besides its own inputs: this module's and the judge's code (`judge.maths_copy`
    writes beside a built TFM), ec.enc, and each tool's program by path, size and mtime"""
    global _VERSION
    if _VERSION is None:
        here = os.path.dirname(os.path.abspath(__file__))
        h = hashlib.sha256()
        for f in (os.path.join(here, "ownfont.py"), os.path.join(here, "judge.py"), enc()[0]):
            try:
                with open(f, "rb") as fh:
                    h.update(f.encode() + b"\0" + fh.read())
            except (OSError, TypeError):
                h.update(b"-")
        for t in ("fontforge", "afm2tfm", "tftopl", "pltotf"):
            w = shutil.which(t) or ""
            st = os.stat(w) if w else None
            h.update(("%s %s %s\n" % (w, st and st.st_size, st and st.st_mtime_ns)).encode())
        _VERSION = h.digest()
    return _VERSION


def shared(wd: str) -> str:
    """the folder faces are built in: the project's shared one, or `wd`'s own where that cannot be made or written
    (slower, the same faces)"""
    d = os.path.join(kpse.DIR, "fonts")
    try:
        os.makedirs(d, exist_ok=True)
        if os.access(d, os.W_OK):
            return d
    except OSError:
        pass
    return os.path.join(wd, "own")


def write_whole(path: str, text: str, encoding: str = "latin-1") -> None:
    """`text` into `path` as a whole file: a reader in another process sees the old one or the new one, never half"""
    part = "%s.p%d" % (path, os.getpid())
    with open(part, "w", encoding=encoding) as fh:
        fh.write(text)
    os.replace(part, path)


def encoding_vector() -> list:
    """the 256 glyph names of ec.enc, by code"""
    with open(enc()[0], encoding="latin-1") as fh:
        body = re.sub(r"%.*", "", fh.read())
    m = re.search(r"\[(.*)\]", body, re.S)
    return re.findall(r"/([^\s/\[\]]+)", m[1]) if m else []


def ligtable(tfm: str, afm: str | None = None) -> None:
    """T1's f-ligatures written into a TFM whose font has their glyphs: afm2tfm writes none into a raw TFM (neither
    from the AFM nor from the encoding), and pdflatex set f and i apart where the page prints fi. The TFM goes
    through tftopl, gains a LIGTABLE, and back through pltotf"""
    vec = encoding_vector()
    code = {n: i for i, n in enumerate(vec) if n != ".notdef"}
    pl = tool.run(["tftopl", tfm], made=(tfm,), capture_output=True, text=True, timeout=FONTFORGE_TIMEOUT).stdout
    if not pl:
        return
    have = {int(m[1], 8) for m in re.finditer(r"^\(CHARACTER O (\d+)", pl, re.M)}
    have |= {ord(m[1]) for m in re.finditer(r"^\(CHARACTER C (\S)", pl, re.M)}
    blocks = collections.defaultdict(list)
    for first, second, lig in LIGS:
        if all(n in code and code[n] in have for n in (first, second, lig)):
            blocks[first].append("   (LIG O %o O %o)" % (code[second], code[lig]))
    if afm and "(KRN" not in pl:                       # the AFM's kerning (`kerning`): afm2tfm wrote none either
        with open(afm, encoding="latin-1") as fh:
            for a, b, v in re.findall(r"^KPX (\S+) (\S+) (-?[\d.]+)", fh.read(), re.M):
                if a in code and b in code and code[a] in have and code[b] in have:
                    blocks[a].append("   (KRN O %o R %.6f)" % (code[b], float(v) / 1000))
    if not blocks:
        return
    if "(LIGTABLE" not in pl:                          # no kerning: a table of its own
        table = "(LIGTABLE\n" + "".join("   (LABEL O %o)\n%s\n   (STOP)\n" % (code[f], "\n".join(v))
                                        for f, v in blocks.items()) + "   )\n"
        at = pl.find("(CHARACTER")
        pl = pl[:at] + table + pl[at:]
    else:                                              # kerning's table: the ligatures join a letter's own program
        for f, v in blocks.items():
            c = code[f]
            m = re.search(r"^\s*\(LABEL (?:O %o|C %s)\)\n" % (c, re.escape(chr(c)) if 33 <= c < 127 else "\x00"), pl, re.M)
            if m:
                pl = pl[:m.end()] + "\n".join(v) + "\n" + pl[m.end():]
            else:
                at = pl.find("(LIGTABLE") + len("(LIGTABLE\n")
                pl = pl[:at] + "   (LABEL O %o)\n%s\n   (STOP)\n" % (c, "\n".join(v)) + pl[at:]
    plf = tfm[:-4] + ".pl"
    with open(plf, "w", encoding="latin-1") as fh:
        fh.write(pl)
    tool.run(["pltotf", plf, tfm], made=(tfm,), capture_output=True, text=True, timeout=FONTFORGE_TIMEOUT)


#: U+2026 in a face whose program draws an ellipsis is that glyph, not LaTeX's three periods and two kerns (held-out
#: lib:6e29eb223a57 p8: TimesNewRomanPS-BoldMT's "Erik Watts", two ellipses, "is the son of Bill": every glyph after them
#: 2.68 bp left of the page's, 51 glyph findings in ours). T1 has no ellipsis: such a face's encoding is ec.enc with
#: the ellipsis at slot 23, T1's compound word mark, which no reading asks for (a zero-width glyph LaTeX puts between
#: two letters to break a ligature); \\textellipsis takes slot 23 in that face and only there
ELLIPSIS_SLOT = 23


def encoding(tag: str, cache: str) -> tuple[str, str]:
    """the encoding file and name a face was made with: ec.enc, or its own copy with the ellipsis (ELLIPSIS_SLOT)"""
    own = os.path.join(os.path.abspath(cache), tag + ".enc")
    if os.path.exists(own):
        with open(own, encoding="latin-1") as fh:
            m = re.search(r"/(\S+)\s*\[", fh.read())
        return own, m[1] if m else enc()[1]
    return enc()


def available() -> bool:
    return bool(shutil.which("fontforge") and shutil.which("afm2tfm") and enc()[0])


def make(src: str, face: str, mono: bool, cache: str, kern: str | None = None,
         gids: dict | None = None, extra: list | None = None, name: str = "") -> str | None:
    """one program as a T1 text font: its TeX name (also its FontName, which names the face for `style`), or None
    when fontforge or afm2tfm cannot make it"""
    # absolute: board_run's batch names its work folders relative to its own, and afm2tfm runs in the cache folder,
    # where a relative AFM path finds nothing (state 151: no face made, the stand-ins set the page again)
    src, cache = os.path.abspath(src), os.path.abspath(cache)
    with open(src, "rb") as fh:
        body = fh.read() + repr(sorted((gids or {}).items())).encode()
    for xs, xg in extra or []:                       # the face's other subsets: part of what is made
        with open(xs, "rb") as fh:
            body += fh.read() + repr(sorted((xg or {}).items())).encode()
    h = hashlib.sha256(body + b"ellipsis").hexdigest()[:6]   # a cache made before ELLIPSIS is not reused
    # the folder: everything the face is made from (`version`'s code and tools, kern's AFM, the face's options), so
    # pages share a face only where it would be made the same; the tag stays the short one (it is the font's name)
    k = hashlib.sha256(body + version() + repr((face, mono, name, kern)).encode())
    if kern and os.path.exists(kern):
        with open(kern, "rb") as fh:
            k.update(fh.read())
    final = os.path.join(cache, k.hexdigest()[:24])
    # short: a font name in a PDF trace is cut at 31 characters with its subset tag (XXXXXX+), and a cut name finds
    # no program ("Ownb3fa0bf0e0-MonoRegula", held-out lib:840d3e7b6fef p242's typewriter lines)
    tag = "O%s-%s%s" % (h, "Mono" if mono else "", WORD.get(face, "Regular"))
    page = (PAGE or cache, tag)                      # outside a judged page: its folder, as before
    first = FIRST.get(page)
    if first and os.path.exists(first):
        TFM[tag] = first
        return tag
    tfm = os.path.join(final, tag + ".tfm")
    if not os.path.exists(tfm):
        built = _build(src, face, mono, "%s.part%d" % (final, os.getpid()), tag, kern, gids, extra, name)
        if not built:
            return None
        try:
            os.replace(built, final)                 # a whole folder or none: another page never sees half a face
        except OSError:                              # another process put the same face there first
            shutil.rmtree(built, ignore_errors=True)
        if not os.path.exists(tfm):
            return None
    TFM[tag] = FIRST[page] = tfm
    return tag


def _drop(folder: str) -> None:
    shutil.rmtree(folder, ignore_errors=True)


def _build(src: str, face: str, mono: bool, cache: str, tag: str, kern, gids, extra, name: str) -> str | None:
    """`make`'s face built in the new folder `cache`: the folder, or None (and no folder) where it cannot be made"""
    tfm = os.path.join(cache, tag + ".tfm")
    shutil.rmtree(cache, ignore_errors=True)
    os.makedirs(cache)
    pfb, afm = os.path.join(cache, tag + ".pfb"), os.path.join(cache, tag + ".afm")
    # every glyph by its standard name (a subset from a PDF may say f_i, uniFB01 or g12: the T1 encoding then
    # misses it); then an f where the subset has only its ligatures (`ligatures`), and the f-ligatures written
    # into the TFM (`ligtable`): a PDF's program carries no ligature table, and without one pdflatex set f and i
    # apart where the page prints fi
    # a CID subset (Identity-H) carries no cmap: its glyphs are glyph5, glyph6, and none is in T1's encoding
    # (held-out DE102006022948B4 p1, all of its text). The page's own trace gives each glyph id its Unicode; a
    # glyph that has one (a control character is none: an identity cmap) keeps it
    names = ",".join("%d:%d" % kv for kv in sorted((gids or {}).items()))
    # a face embedded as several subsets (held-out lib:a5bfafbb1e44 p8: eight CharisSIL subsets; s42256 p2's
    # Graphik Medium): each named by its own glyph ids, then merged into the main program, glyphs it lacks only
    more = []
    for k, (xs, xg) in enumerate(extra or []):
        sfd = os.path.join(cache, "%s-x%d.sfd" % (tag, k))
        tool.run(["fontforge", "-quiet", "-lang=py", "-c", NAME_ONLY, os.path.abspath(xs), sfd,
                        ",".join("%d:%d" % kv for kv in sorted((xg or {}).items()))],
                       made=(sfd,), capture_output=True, text=True, timeout=FONTFORGE_TIMEOUT)
        if os.path.exists(sfd):
            more.append(sfd)
    tool.run(["fontforge", "-quiet", "-lang=py", "-c", FONTFORGE, src, pfb, tag, names, ";".join(more)],
                   made=(pfb, afm), capture_output=True, text=True, timeout=FONTFORGE_TIMEOUT)
    if not (os.path.exists(pfb) and os.path.exists(afm)):
        return _drop(cache)
    ligatures(afm)
    if kern:
        kerning(afm, kern)
    space(afm, kern, mono, name)
    with open(afm, encoding="latin-1") as fh:
        has_ellipsis = bool(re.search(r"; N ellipsis ;", fh.read()))
    if has_ellipsis:                             # ELLIPSIS: its own glyph at T1's slot 23
        with open(enc()[0], encoding="latin-1") as fh:
            ev = fh.read()
        head, _, body = ev.partition("[")
        body, n = re.subn(r"/cwm\b", "/ellipsis", body, count=1)
        head = re.sub(r"/\S+(\s*)$", "/InkECEllipsis\\1", head) if n else head
        if n:
            with open(os.path.join(cache, tag + ".enc"), "w", encoding="latin-1") as fh:
                fh.write(head + "[" + body)
    tool.run(["afm2tfm", afm, "-T", encoding(tag, cache)[0], tfm], made=(tfm,), capture_output=True, text=True,
             cwd=cache, timeout=FONTFORGE_TIMEOUT)
    if os.path.exists(tfm):
        ligtable(tfm, afm)
    # a TFM TeX refuses ("Bad metric (TFM) file": held-out DE102006022948B4 p1's ArialUnicodeMS) fails the whole
    # snippet: tftopl reads it first, and a face it refuses keeps the stand-in
    if not os.path.exists(tfm) or tool.run(["tftopl", tfm], made=(tfm,), capture_output=True,
                                             timeout=FONTFORGE_TIMEOUT).returncode:
        if os.path.exists(tfm):
            os.remove(tfm)
        return _drop(cache)
    return cache


#: figure variants, the only suffixed glyphs that stand for their base name where a subset has no base: a CFF subset
#: has no character map, and its digits zero.tnum ... nine.tnum were missing to T1's zero ... nine (held-out
#: fncom-16-1078150 p3, MuseoSans-500: 20 digits dropped by TeX, then set in the stand-in face). Not a.sc and the like:
#: a small cap read as a lower-case letter is a style finding
FIGURES = "tnum lnum pnum onum osf tosf lf tf tlf plf oldstyle"
FONTFORGE = ("import fontforge, sys\n"
             "FIG = set('{FIG}'.split())\n"
             "LIG = {0xFB00: 'ff', 0xFB01: 'fi', 0xFB02: 'fl', 0xFB03: 'ffi', 0xFB04: 'ffl'}\n"
             "f = fontforge.open(sys.argv[1])\n"
             "gid = dict(map(int, kv.split(':')) for kv in sys.argv[4].split(',') if kv) if len(sys.argv) > 4 else {}\n"
             "for g in list(f.glyphs()):\n"
             "    if g.unicode < 32 and g.originalgid in gid:\n"
             "        g.unicode = gid[g.originalgid]\n"
             "for g in list(f.glyphs()):\n"
             "    if g.unicode > 0:\n"
             "        n = LIG.get(g.unicode) or fontforge.nameFromUnicode(g.unicode)\n"
             "        if n and n != g.glyphname and n not in f:\n"
             "            g.glyphname = n\n"
             "for g in list(f.glyphs()):\n"
             "    b, _, x = g.glyphname.partition('.')\n"
             "    if x in FIG and b not in f:\n"
             "        g.glyphname = b\n"
             "for x in (sys.argv[5].split(';') if len(sys.argv) > 5 and sys.argv[5] else []):\n"
             "    f.mergeFonts(x)\n"
             "f.fontname = f.familyname = f.fullname = sys.argv[3]\n"
             "f.generate(sys.argv[2], flags=('afm',))\n")
#: a subset's glyphs named as FONTFORGE names them, saved as SFD (for mergeFonts)
NAME_ONLY = ("import fontforge, sys\n"
             "FIG = set('{FIG}'.split())\n"
             "f = fontforge.open(sys.argv[1])\n"
             "gid = dict(map(int, kv.split(':')) for kv in sys.argv[3].split(',') if kv) if len(sys.argv) > 3 else {}\n"
             "for g in list(f.glyphs()):\n"
             "    if g.unicode < 32 and g.originalgid in gid:\n"
             "        g.unicode = gid[g.originalgid]\n"
             "for g in list(f.glyphs()):\n"
             "    if g.unicode > 0:\n"
             "        n = fontforge.nameFromUnicode(g.unicode)\n"
             "        if n and n != g.glyphname and n not in f:\n"
             "            g.glyphname = n\n"
             "for g in list(f.glyphs()):\n"
             "    b, _, x = g.glyphname.partition('.')\n"
             "    if x in FIG and b not in f:\n"
             "        g.glyphname = b\n"
             "f.save(sys.argv[2])\n")
FONTFORGE, NAME_ONLY = (x.replace("{FIG}", FIGURES) for x in (FONTFORGE, NAME_ONLY))
#: the f-ligatures T1 encodes, as (first, second, ligature)
LIGS = (("f", "i", "fi"), ("f", "l", "fl"), ("f", "f", "ff"), ("ff", "i", "ffi"), ("ff", "l", "ffl"))


def ligatures(afm: str) -> None:
    """the f-ligatures whose glyphs the program has, added to their first letters' AFM entries. A subset that holds
    a ligature but not its first letter (the page printed f only inside fi and ffi) gets that letter as metrics
    with no outline: TeX starts a ligature at f, then sets the ligature's own glyph; an f set alone has no glyph,
    as a character the subset lacks never had (fontforge's mergeFonts and a glyph copy both lost the f)"""
    with open(afm, encoding="latin-1") as fh:
        lines = fh.read().split("\n")
    width = {m[2]: float(m[1]) for m in (re.search(r"\bWX ([-\d.]+) ;.*\bN (\S+) ;", ln) for ln in lines
                                         if ln.startswith("C ")) if m}
    end = next((i for i, ln in enumerate(lines) if ln.startswith("EndCharMetrics")), None)
    added = []
    for first, lig, rest in (("f", "fi", "i"), ("f", "fl", "l"), ("f", "ff", "f"), ("ff", "ffi", "i"),
                             ("ff", "ffl", "l")):
        if first not in width and lig in width and first not in added:
            w = width[lig] - width.get(rest, width[lig] / 2)
            width[first] = w
            added.append(first)
    if added and end is not None:
        lines[end:end] = ["C -1 ; WX %g ; N %s ; B 0 0 0 0 ;" % (width[n], n) for n in added]
        for i, ln in enumerate(lines):
            if ln.startswith("StartCharMetrics"):
                lines[i] = "StartCharMetrics %d" % (int(ln.split()[1]) + len(added))
    names = set(width)
    for i, ln in enumerate(lines):
        m = re.search(r"\bN (\S+) ;", ln) if ln.startswith("C ") else None
        if not m:
            continue
        add = "".join(" L %s %s ;" % (b, lig) for a, b, lig in LIGS if a == m[1] and b in names and lig in names
                      and " L %s " % b not in ln)
        if add:
            lines[i] = ln.rstrip() + add
    with open(afm, "w", encoding="latin-1") as fh:
        fh.write("\n".join(lines))


#: the word space of a proportional face nothing else knows, in 1/1000 em: Times's 250, Helvetica's and Arial's 278,
#: Computer Modern's 333 where a producer's name says it (TeX_CM_Roman, held-out lib:a5bfafbb1e44 p8)
SPACE, SPACE_SANS, SPACE_CM = 250, 278, 333
CM_NAME = re.compile(r"(?:^|[_-])CM(?:[_-]|$)|Computer[_ -]?Modern")


def space(afm: str, source: str | None = None, mono: bool = False, name: str = "") -> None:
    """a glyph `space` in the AFM of a program that has none. A PDF made by TeX embeds no space (its gaps are
    moves), and afm2tfm then takes for the word space whatever the subset has at code 32, else half an em: held-out
    lib:8ca48a6a4709 p130's Termes had ffi there, 0.827 em, so each word of a display's \\text stood 0.577 em too far
    right, a finding in every column. Its width: the TeX tree's AFM of the same font (source), a typewriter's
    common width, else SPACE, SPACE_SANS or SPACE_CM by the page font's `name`. The last three are guesses: the AFM says so in
    a comment, and the judge prints it (`guessed`). A program's own space is kept"""
    with open(afm, encoding="latin-1") as fh:
        text = fh.read()
    metric = re.compile(r"^C\b.*?\bWX ([-\d.]+) ;.*?\bN (\S+) ;", re.M)
    have = [(n, float(w)) for w, n in metric.findall(text)]
    if any(n == "space" and w > 0 for n, w in have) or "\nEndCharMetrics" not in text:
        return
    width = 0.0
    if source:
        with open(source, encoding="latin-1") as fh:
            width = next((float(w) for w, n in metric.findall(fh.read()) if n == "space"), 0.0)
    why = ""
    if width <= 0 and mono and have:
        width, why = collections.Counter(w for _, w in have).most_common(1)[0][0], "its commonest width"
    if width <= 0:
        width, why = ((SPACE_CM, "as Computer Modern's") if CM_NAME.search(name.split("+")[-1]) else
                      (SPACE_SANS, "as Helvetica's") if is_sans(group(name)) else (SPACE, "as Times's"))
    text = re.sub(r"^C\b.*\bN space ;.*\n", "", text, flags=re.M)          # one of no width says nothing
    text = text.replace("\nEndCharMetrics", "\nC 32 ; WX %g ; N space ; B 0 0 0 0 ;\nEndCharMetrics" % width, 1)
    n = len(re.findall(r"^C\b.*\bN \S+ ;", text, re.M))
    text = re.sub(r"^StartCharMetrics \d+", "StartCharMetrics %d" % n, text, flags=re.M)
    if why:
        text = text.replace("\nStartCharMetrics", "\nComment guessed word space %g %s: %s\nStartCharMetrics"
                            % (width, name.split("+")[-1] or "?", why), 1)
    with open(afm, "w", encoding="latin-1") as fh:
        fh.write(text)


def guessed(pre: str) -> list:
    """the page's fonts in a preamble of `preamble` whose word space is a guess (`space`), as text: one line each"""
    out = []
    for pfb in re.findall(r"^\\pdfmapline\{\+.*<(\S+)\.pfb\}$", pre, re.M):
        if os.path.exists(pfb + ".afm"):
            with open(pfb + ".afm", encoding="latin-1") as fh:
                m = re.search(r"^Comment guessed word space (\S+) (\S+): (.*)$", fh.read(), re.M)
            if m:
                out.append("word space of %s guessed: %.3f em, %s" % (m[2], float(m[1]) / 1000, m[3]))
    return sorted(out)


def kerning(afm: str, source: str) -> None:
    """the kerning pairs of the TeX tree's AFM of the same font (source) whose glyphs the program has, as the AFM's
    KPX: a PDF's program carries none, and a kerned pair's neighbour then stood elsewhere in the glyph's window
    (heldout2 dmoi4 p471: Yo, three Y flagged at XOR 107-111)"""
    with open(afm, encoding="latin-1") as fh:
        text = fh.read()
    if "StartKernPairs" in text:
        return
    names = set(re.findall(r"\bN (\S+) ;", text))
    with open(source, encoding="latin-1") as fh:
        pairs = [m for m in re.findall(r"^KPX (\S+) (\S+) (-?[\d.]+)", fh.read(), re.M) if m[0] in names and m[1] in names]
    if not pairs:
        return
    block = "StartKernData\nStartKernPairs %d\n%s\nEndKernPairs\nEndKernData\n" % (
        len(pairs), "\n".join("KPX %s %s %s" % p for p in pairs))
    at = text.rfind("EndFontMetrics")
    text = text[:at] + block + text[at:] if at >= 0 else text + block
    with open(afm, "w", encoding="latin-1") as fh:
        fh.write(text)


def tex_afm(name: str) -> str | None:
    """the TeX tree's AFM of a page font, by its name (TeXGyrePagellaX-Regular.afm), else None"""
    base = OBFUSCATION.sub("", name.split("+")[-1])
    path = kpse.which(base + ".afm").strip()
    gyre = re.match(r"TeXGyre(Termes|Heros|Pagella|Bonum|Schola|Adventor|Cursor|Chorus)-(Regular|Bold|Italic|BoldItalic)$",
                    base)
    # Linotype's Times LT Std has Adobe's Times metrics, kerning included: with none, held-out lib:7fb3308a542d p15's
    # Times LT Std findings sat on A T V W Y f v w y (ours 48 -> 3 with ptmr8a's kerning)
    times = re.match(r"TimesLTStd-(Roman|Italic|Bold|BoldItalic)$", base)
    if not path and times:
        path = kpse.which({"Roman": "ptmr8a", "Italic": "ptmri8a", "Bold": "ptmb8a",
                           "BoldItalic": "ptmbi8a"}[times[1]] + ".afm").strip()
    if not path and gyre:                            # the TeX tree names TeX Gyre's AFMs qtmr.afm, ...: the page's own
        path = kpse.which(GYRE[gyre[1]] + GYRE_FACE[gyre[2]] + ".afm").strip()   # Termes went unkerned (held-out
    return path or None                              # lib:8ca48a6a4709 p130: its f, v, w, W, y flagged in both columns)


GYRE = {"Termes": "qtm", "Heros": "qhv", "Pagella": "qpl", "Bonum": "qbk", "Schola": "qcs", "Adventor": "qag",
        "Cursor": "qcr", "Chorus": "qzc"}
GYRE_FACE = {"Regular": "r", "Bold": "b", "Italic": "ri", "BoldItalic": "bi"}


@functools.lru_cache(maxsize=None)
def same_tex_font(name: str) -> str | None:
    """the TeX tree's own copy of a page font (its FontName is the page font's name), else None"""
    from . import setter, type1
    path = setter.tex_type1(name)
    if not path:
        return None
    base = name.split("+")[-1]
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        # the name alone first: a whole parse decrypts every charstring, and most copies are another font (board
        # batch of 63 jobs at 105b602: 139 parses here, 7.6 s profiled). Where the name agrees, the whole parse
        # still decides, so a broken copy is refused as before
        if type1.font_name(raw) not in (base, re.sub(r"\d+$", "", base)):
            return None
        fn = type1.parse(raw).name
    except (OSError, ValueError, type1.FontNotType1):
        return None
    return path if fn in (base, re.sub(r"\d+$", "", base)) else None


def preamble(counts: collections.Counter, program, style, mathfont: str, sans: bool, standin: str, cache: str,
             standin_mono: str = "cmtt", gids=None, subsets=None) -> tuple[str, dict]:
    """the preamble lines that set the page's text in its own programs, and page font name -> the NFSS family
    a line in it is set in. counts: page font name -> its text glyphs; program(name) -> its file or None;
    sans: the page's text family is a sans (its own family then replaces \\sfdefault, else \\rmdefault); standin:
    the NFSS family the judge set the page in before, which keeps drawing a face the page has no program of (a
    reading's \\textbf on a page with no bold is still another face, and still a style finding)"""
    if not available():
        return "", {}
    cache = os.path.abspath(cache)                   # the \\pdfmapline names its pfb from here (make)
    chosen, seen = {}, set()                         # (group, mono, face) -> (tag, page font); the faces decided
    size, regular = collections.Counter(), set()
    for name, n in counts.most_common():
        size[group(name)] += n
    for name, n in counts.most_common():
        st = style(name)
        if re.search(mathfont, name) or "x" in st:
            continue
        mono = bool(MONO_RE.search(name.split("+")[-1])) or "m" in st
        face = ("b" if "b" in st else "") + ("i" if "i" in st else "")
        g = "" if mono else group(name)
        if not mono and face == "":
            regular.add(g)
        if (g, mono, face) in seen:                  # a face is the page's most used font of it, or none: a
            continue                                 # minority font (a Utopia running head) never takes it over
        seen.add((g, mono, face))
        if TEX_LOADED.match(OBFUSCATION.sub("", name.split("+")[-1])):
            continue
        # the page's own program first: TeX Live's TeXGyrePagellaX is another version of the page's (lib:840d3e7b6fef
        # p242: 116 findings against 17); the TeX tree's copy where the page's cannot be made
        src = program(name) or same_tex_font(name)
        # the face's subsets (held-out lib:a5bfafbb1e44 p8: eight CharisSIL subsets, one name in the glyph table):
        # each file with its own full name's glyph ids; the main program is the one program() gave
        subs = subsets(name) if subsets else []
        full = next((fn for path, fn in subs if path == src), name)
        extra = [(path, gids(fn) if gids else None) for path, fn in subs if path != src]
        tag = make(src, face, mono, cache, tex_afm(name), gids(full) if gids else None, extra,
                   name) if src else None
        if tag:
            chosen[(g, mono, face)] = (tag, name)
    # the page's family: its largest group with a regular face on the page (DE102006022948B4 p1's bold Arial
    # headings have none: the text is ArialUnicodeMS). Where that face is TeX's own or cannot be made, nothing of
    # the page's own is set, as before: a CM page's esint10 is no text family (JudgeEsintIntegrals)
    main = next((g for g, _ in size.most_common() if g and g in regular), None)
    if main is None or (main, False, "") not in chosen:
        # the typewriter alone where it is a design TeX has not: held-out lib:53c1befd6df2 p231, Times (TeX's own)
        # with Adobe's Courier Std, set in URW's Nimbus Mono, 60 glyph findings of the same character in ours
        # and a named face TeX has no copy of beside it (those with a copy go below): held-out lib:5fd87021b5be p166's
        # LinotypeAperto headings on a CM page, lib:2ffb2566c9f4 p78's OfficinaSans-Bold on a Times page, set in the
        # page's family before. Not a nameless one (CIDFont+F1: a figure's text, its subset short of the reading's
        # characters; atc24-zhong p4, 90 more reading glyphs drawn as nothing)
        chosen = {k: v for k, v in chosen.items() if k[1] or not re.fullmatch(r"F\d+", v[1].split("+")[-1])}
        if not chosen:
            return "", {}
        main = None
    # a further family only where TeX has no copy: the TeX tree's maths and symbol fonts (Rpxmi, txsys, zplx: no
    # name says maths) became families of their own, and maths lines were set in them (held-out lib:8ca48a6a4709
    # p130, lib:840d3e7b6fef p242 at a76b10c); the families this is for are Formata, Arial, Times LT Std, Aperto
    for key in [k for k, (_, name) in chosen.items() if k[0] not in ("", main) and same_tex_font(name)]:
        del chosen[key]
    pre = []
    for tag, _ in chosen.values():
        path, ename = encoding(tag, os.path.dirname(TFM[tag]))
        pre.append("\\pdfmapline{+%s %s \" %s ReEncodeFont \" <%s <%s}"
                   % (tag, tag, ename, path, os.path.join(os.path.dirname(TFM[tag]), tag + ".pfb")))
    families = {}
    others = sorted({g for g, m, _ in chosen if not m and g != main}, key=lambda g: -size[g])
    fams = [(FAMILY, main, False)] + [("%s%d" % (FAMILY, k + 2), g, False) for k, g in enumerate(others)] + [(MONO, "", True)]
    for fam, grp, mono in fams:
        faces = {face: tag for (g, m, face), (tag, _) in chosen.items() if m == mono and g == grp}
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
        for (g, m, _), (_, name) in chosen.items():
            if m == mono and g == grp:
                families[name.split("+")[-1]] = fam
    ell = [(fam, face) for fam, grp, mono in fams for (g, m, face), (tag, _) in chosen.items()
           if m == mono and g == grp and encoding(tag, os.path.dirname(TFM[tag]))[0] != enc()[0]]
    if ell:                                          # ELLIPSIS: by family, series and shape, as NFSS chose them
        pre.append("\\expandafter\\let\\expandafter\\inkellold\\csname ?\\string\\textellipsis\\endcsname")
        pre.append("\\DeclareTextCommand{\\textellipsis}{T1}{\\ifcsname inkell@\\csname f@family\\endcsname/"
                   "\\csname f@series\\endcsname/\\csname f@shape\\endcsname\\endcsname\\char%d \\else\\inkellold\\fi}"
                   % ELLIPSIS_SLOT)
        for fam, face in ell:
            for series in (("b", "bx") if "b" in face else ("m",)):
                pre.append("\\expandafter\\def\\csname inkell@%s/%s/%s\\endcsname{}"
                           % (fam, series, "it" if "i" in face else "n"))
    if main is not None:
        pre.append("\\renewcommand{\\%s}{%s}" % ("sfdefault" if sans else "rmdefault", FAMILY))
    if any(m for _, m, _ in chosen):
        pre.append("\\renewcommand{\\ttdefault}{%s}" % MONO)
    return "\n".join(pre), families


#: the characters of a formula the judge may set in the page's text face, by glyph name (`drawn`)
OPERATORS = dict(zip("0123456789()[],.;:!?/", ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
                                               "nine", "parenleft", "parenright", "bracketleft", "bracketright", "comma",
                                               "period", "semicolon", "colon", "exclam", "question", "slash")))


#: what `drawn` may be asked for besides OPERATORS: the Latin letters, whose glyph names are themselves
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


#: the glyph name of each printable ASCII character a text line may hold (Adobe's standard names)
ASCII_NAMES = {**OPERATORS, **{c: c for c in LETTERS}, " ": "space", "=": "equal", "<": "less", ">": "greater",
               "+": "plus", "-": "hyphen", "*": "asterisk", "|": "bar", "@": "at", "&": "ampersand", "\"": "quotedbl",
               "'": "quoteright", "`": "quoteleft", "<": "less", "'": "quoteright"}


def glyph_names(pre: str, fam: str, shape: str = "n") -> set | None:
    """the glyph names the face (fam, m, shape) of `preamble`'s lines `pre` has, or None where it is not one of them"""
    m = re.search(r"\\DeclareFontShape\{T1\}\{%s\}\{m\}\{%s\}\{<-> ([^\s}]+)\}" % (re.escape(fam), shape), pre)
    path = m and re.search(r"\\pdfmapline\{\+%s .*<(\S+)\.pfb\}" % re.escape(m[1]), pre)
    if not path or not os.path.exists(path[1] + ".afm"):
        return None
    with open(path[1] + ".afm", encoding="latin-1") as fh:
        return set(re.findall(r"^C\b.*?\bN (\S+) ;", fh.read(), re.M))


def lacks(pre: str, fam: str, text: str) -> str:
    """the characters of a line's plain text (outside maths and commands) that the regular face of `fam` has no
    glyph for: TeX sets nothing for them ("Missing character"), and the reading's character is gone from the render
    (held-out lib:53c1befd6df2 p231: the = between two \\texttt in a line of Courier Std, a subset without one, the
    page's = then unpaired in every column); "" where the face is not one of `pre`'s"""
    have = glyph_names(pre, fam)
    if have is None:
        return ""
    plain = re.sub(KEEP, " ", text, flags=re.S)
    return "".join(sorted({c for c in plain if c in ASCII_NAMES and c != " " and ASCII_NAMES[c] not in have}))


#: what `lacks` and `stand_in` leave alone in a line's TeX: maths, commands with their arguments (\\fontsize{4.5}{5}
#: is no text; a \\texttt{...} is in another face), braces
KEEP = r"\$\$.*?\$\$|\$.*?\$|\\\[.*?\\\]|\\\(.*?\\\)|\\[A-Za-z]+\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})*|\\.|[{}]"


def stand_in(text: str, chars: str) -> str:
    """the line's TeX with each of `chars` in its plain text set in \\rmfamily, the page's TeX face, where the line's
    own face has none (`lacks`)"""
    parts = re.split("(%s)" % KEEP, text, flags=re.S)
    return "".join(p if k % 2 else "".join("{\\rmfamily %s}" % c if c in chars else c for c in p)
                   for k, p in enumerate(parts))


def drawn(pre: str, fam: str, shape: str = "n") -> str:
    """those of OPERATORS that the regular face of `fam`, a family of `preamble`'s lines `pre`, has a glyph for. A PDF
    embeds what its page prints: a page whose 3 is bold only has no upright 3, and TeX sets nothing for a character its
    font lacks ("Missing character"), so the reading's 3 was gone from the render. `shape` "it": the letters of LETTERS
    that the italic face has (and its OPERATORS)"""
    m = re.search(r"\\DeclareFontShape\{T1\}\{%s\}\{m\}\{%s\}\{<-> ([^\s}]+)\}" % (re.escape(fam), shape), pre)
    path = m and re.search(r"\\pdfmapline\{\+%s .*<(\S+)\.pfb\}" % re.escape(m[1]), pre)
    if not path or not os.path.exists(path[1] + ".afm"):
        return ""
    with open(path[1] + ".afm", encoding="latin-1") as fh:
        have = set(re.findall(r"^C\b.*?\bN (\S+) ;", fh.read(), re.M))
    names = {**OPERATORS, **({c: c for c in LETTERS} if shape == "it" else {})}
    return "".join(c for c, n in names.items() if n in have)


def group(name: str) -> str:
    """a text font's family: its name without subset tag, obfuscation prefix, face suffix and MT/PS (ArialMT and
    Arial-BoldMT, TimesNewRomanPSMT and TimesNewRomanPS-BoldMT are one family)"""
    n = OBFUSCATION.sub("", name.split("+")[-1])
    n = re.split(r"[-,]", n)[0]
    n = re.sub(r"(?:PS)?MT$|PS$", "", n)
    # a face glued on without a hyphen (FormataOTFMdIt, FormataOTFMd beside FormataOTF-Reg: held-out
    # lib:a9db7ec66ffd p2's italic was a family of its own, so \\textit on a Formata line met the stand-in's).
    # Not Cond (another width, its own design) and not Roman (TimesNewRoman would lose its name)
    return re.sub(r"(?<=[a-z0-9A-Z])(?:Md|Medium|Medi|Bd|Bold|It|Ital|Italic|Reg|Regular|Lt|Light|Bk|Book|Sb|"
                  r"Semibold|SemiBold|Obl|Oblique)+$", "", n) or n


#: sans families by name, for a family TeX's maps do not know (FormataOTF, ArialUnicodeMS, OfficinaSans)
SANS = re.compile(r"Sans|Arial|Helvetica|Formata|Officina|Aperto|Myriad|Frutiger|Univers|Gill|Futura|Verdana|Tahoma|"
                  r"Calibri|Segoe|Grotesk|Grotesque|Avenir|Optima|DIN|Heros|Biolinum", re.I)


def is_sans(group_name: str) -> bool:
    return bool(SANS.search(group_name))


_MAP = None


def tex_map(ps: str) -> list:
    """pdfTeX's own map entries for a PostScript font name: [(tfm, the entry without its font file)]"""
    global _MAP
    if _MAP is None:
        _MAP = collections.defaultdict(list)
        path = kpse.which("pdftex.map").strip()
        if path:
            with open(path, encoding="latin-1") as fh:
                for ln in fh:
                    f = ln.split()
                    if len(f) >= 3 and not ln.startswith(("%", "#")) and re.search(r"<\S+\.(?:pfb|pfa)\s*$", ln):
                        _MAP[f[1]].append((f[0], re.sub(r"\s*<\S+\.(?:pfb|pfa)\s*$", "", ln.strip())))
    return _MAP.get(ps, [])


#: TeX's program with the page's outline pasted in for each glyph both have by name whose outline differs (on-curve
#: and control points, in TeX's em, more than SAME_TOL apart, or another number of points or contours). TeX's
#: encoding and every glyph the page's subset lacks stay TeX's. Prints DIFF <names> or NONE; MISSING <n> for the
#: page's glyphs TeX has no glyph of that name for. Only a PostScript program (Type 1, CFF) in TeX's units (the
#: median height ratio of the shared glyphs within 5 %): else QUADRATIC or UNITS, and no map
SAME_TOL = 4
SAME_NAME = """import fontforge, sys
f, t = fontforge.open(sys.argv[1]), fontforge.open(sys.argv[2])
if f.layers[1].is_quadratic:   # TrueType: its outlines through a cubic pen lose parts (Chats-5 p6's DejaVu)
    print('QUADRATIC'); sys.exit(0)
if f.em > 0 and t.em > 0 and f.em != t.em:   # a CFF program may read em 0 (FontMatrix 10.0E-4, 0864 p4): kept as is,
    f.em = t.em                               # and the units are checked below
r = sorted((b[3] - b[1]) / (c[3] - c[1]) for b, c in ((f[n].boundingBox(), t[n].boundingBox()) for n in f
           if n != '.notdef' and n in t and len(f[n].foreground) and len(t[n].foreground)) if c[3] > c[1])
if not r or abs(r[len(r) // 2] - 1) > 0.05:
    print('UNITS', r[len(r) // 2] if r else None); sys.exit(0)
def lay(g):
    return g.foreground
def same(a, b):
    ca, cb = list(lay(a)), list(lay(b))
    if len(ca) != len(cb):
        return False
    for x, y in zip(ca, cb):
        if len(x) != len(y):
            return False
        for p, q in zip(x, y):
            if abs(p.x - q.x) > %d or abs(p.y - q.y) > %d:
                return False
    return True
diff, missing = [], 0
for name in f:
    g = f[name]
    if name == '.notdef' or not len(lay(g)):
        continue
    if name not in t:
        missing += 1
        continue
    if not same(g, t[name]):
        diff.append(name)
print('MISSING', missing)
if not diff:
    print('NONE'); sys.exit(0)
for name in diff:
    w = t[name].width
    t[name].clear()
    pen = t[name].glyphPen()
    f[name].draw(pen)
    pen = None
    t[name].width = w
    if not len(t[name].foreground):
        print('EMPTY', name); sys.exit(0)
t.generate(sys.argv[3])
print('DIFF', ' '.join(diff))
""" % (SAME_TOL, SAME_TOL)


#: SAME_NAME for several fonts in one fontforge: each job in a namespace of its own, its exit and its error its own,
#: what it printed kept in its log. A fontforge started once a font cost 0.74 s a page (board 191, 20 born pages, 18
#: starts a page)
SAME_NAME_MANY = """import io, sys, traceback, contextlib
code = compile(io.open(sys.argv[2], encoding='utf-8').read(), 'SAME_NAME', 'exec')   # (open is fontforge's here)
for line in io.open(sys.argv[1], encoding='utf-8'):
    src, mine, part, log = line.rstrip('\\n').split('\\t')
    sys.argv = ['SAME_NAME', src, mine, part]
    buf, ns = io.StringIO(), {'__name__': '__main__'}
    with contextlib.redirect_stdout(buf):
        try:
            exec(code, ns)
        except SystemExit:
            pass
        except Exception:
            traceback.print_exc(file=buf)
    for k in ('f', 't'):
        try:
            ns[k].close()
        except Exception:
            pass
    with io.open(log, 'w', encoding='utf-8') as fh:
        fh.write(buf.getvalue())
"""


def same_name_fonts(jobs: list, cache: str) -> None:
    """SAME_NAME on each (page program, TeX's program, pfb) of `jobs`, in one fontforge: the pfb where it made one, else
    pfb.none holding what it printed. A fontforge that dies leaves no verdict on any of them (tool.check)"""
    os.makedirs(cache, exist_ok=True)
    tag = "%s.p%d" % (os.path.join(cache, "many"), os.getpid())
    parts = ["%s.p%d.pfb" % (pfb[:-4], os.getpid()) for _, _, pfb in jobs]   # written whole, then renamed: pages
    logs = [p + ".log" for p in parts]                                       # share this folder
    with open(tag + ".jobs", "w", encoding="utf-8") as fh:
        fh.writelines("%s\t%s\t%s\t%s\n" % (src, mine, part, log) for (src, mine, _), part, log in zip(jobs, parts, logs))
    with open(tag + ".py", "w", encoding="utf-8") as fh:
        fh.write(SAME_NAME)
    try:
        r = tool.run(["fontforge", "-quiet", "-lang=py", "-c", SAME_NAME_MANY, tag + ".jobs", tag + ".py"],
                     made=tuple(parts), capture_output=True, text=True, timeout=FONTFORGE_TIMEOUT * len(jobs))
        for (_, _, pfb), part, log in zip(jobs, parts, logs):
            if os.path.exists(part):
                os.replace(part, pfb)
            elif os.path.exists(log):
                with open(log, encoding="utf-8") as fh:
                    write_whole(pfb + ".none", fh.read() + r.stderr, "utf-8")
    finally:
        # fontforge writes the metrics beside each program it generates (<part>.afm); the map reads TeX's own, so
        # they went unread, one more file in the shared folder for each font pasted
        for f in logs + [p[:-4] + ".afm" for p in parts] + [tag + ".jobs", tag + ".py"]:
            if os.path.exists(f):
                os.remove(f)


def same_name_maps(names, program, cache: str) -> str:
    """\\pdfmapline entries that set each page font TeX also has by name (`tex_map`, `same_tex_font`) with the page's
    own outlines where they differ from TeX's: TeX's program, its metrics and encoding, with the page's outline pasted
    in for each glyph of the page's subset that TeX has under the same name and draws otherwise. Baker12PhD p74 prints
    CMSY10 /version 1.0, TeX has 003.002, and the calligraphic T was redrawn between them: a right \\mathcal{T}
    flagged 25 times. A wrong character is still drawn from TeX's glyph, which the page never printed. Third attempt
    (c6cdfab regenerated the page's subset under TeX's name: its built-in encoding and its missing glyphs set RE4B-DE
    p559 at glyph 1971; reverted in efcbc7c)"""
    cache = os.path.abspath(cache)
    jobs = []                                       # (ps, entries, src, mine, pfb)
    for ps in sorted(set(names)):
        entries = tex_map(ps)
        mine = same_tex_font(ps) if entries else None
        src = program(ps) if mine else None
        if not src:
            continue
        with open(src, "rb") as fh, open(mine, "rb") as fm:
            h = hashlib.sha256(fh.read() + fm.read() + ps.encode() + SAME_NAME.encode() + version()).hexdigest()[:10]
        jobs.append((ps, entries, src, mine, os.path.join(cache, "S%s-%s.pfb" % (h, re.sub(r"[^A-Za-z0-9-]", "_", ps)))))
    todo = [j for j in jobs if not os.path.exists(j[4]) and not os.path.exists(j[4] + ".none")]
    if todo:
        same_name_fonts([(os.path.abspath(src), mine, pfb) for _, _, src, mine, pfb in todo], cache)
    out = []
    for ps, entries, src, mine, pfb in jobs:
        if os.path.exists(pfb):
            out += ["\\pdfmapline{=%s <%s}" % (entry, pfb) for _, entry in entries]
    return "\n".join(out)


#: the Greek a page may print in its own text face, by TeX's name: OML's slot (the encoding of `greek_face`), its
#: Unicode, and the glyph names a program may give it. \\phi and \\varphi as mathptmx draws them (phi, then phi1): a
#: reading writes \\phi for the page's U+03C6 (outside lib:2ffb2566c9f4 p77); \\epsilon and \\varepsilon both the
#: text face's epsilon, as there
GREEK = {n: (k, u, g) for k, (n, u, g) in enumerate(
    [(n, chr(u), (n, "uni%04X" % u)) for n, u in zip(
        "Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split(),
        (0x393, 0x394, 0x398, 0x39B, 0x39E, 0x3A0, 0x3A3, 0x3A5, 0x3A6, 0x3A8, 0x3A9))]
    + [(n, chr(u), (n, "uni%04X" % u)) for n, u in zip(
        "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon".split(),
        (0x3B1, 0x3B2, 0x3B3, 0x3B4, 0x3B5, 0x3B6, 0x3B7, 0x3B8, 0x3B9, 0x3BA, 0x3BB, 0x3BC, 0x3BD, 0x3BE, 0x3C0,
         0x3C1, 0x3C3, 0x3C4, 0x3C5))]
    + [("phi", "\u03c6", ("phi", "uni03C6")), ("chi", "\u03c7", ("chi", "uni03C7")), ("psi", "\u03c8", ("psi", "uni03C8")),
       ("omega", "\u03c9", ("omega", "uni03C9")), ("varepsilon", "\u03b5", ("epsilon", "uni03B5")),
       ("vartheta", "\u03d1", ("theta1", "uni03D1")), ("varpi", "\u03d6", ("omega1", "uni03D6")),
       ("varrho", "\u03f1", ("uni03F1",)), ("varsigma", "\u03c2", ("sigma1", "uni03C2")),
       ("varphi", "\u03d5", ("phi1", "uni03D5"))])}
#: the characters `GREEK` covers, for `judge.own_maths`
GREEK_CHARS = "".join(u for _, u, _ in GREEK.values())


def greek_face(pre: str, fam: str) -> tuple | None:
    """(TeX font name, map line, {TeX name: slot}) of the Greek of the regular face of `fam` (a family of `preamble`'s
    `pre`): its own program under an encoding of OML's Greek slots, the names it has a glyph for only; None where it
    has none or afm2tfm cannot make it. The TFM is registered for `place`"""
    m = re.search(r"\\DeclareFontShape\{T1\}\{%s\}\{m\}\{n\}\{<-> ([^\s}]+)\}" % re.escape(fam), pre)
    path = m and re.search(r"\\pdfmapline\{\+%s (\S+) .*<(\S+)\.pfb\}" % re.escape(m[1]), pre)
    if not path or not os.path.exists(path[2] + ".afm"):
        return None
    with open(path[2] + ".afm", encoding="latin-1") as fh:
        have = set(re.findall(r"^C\b.*?\bN (\S+) ;", fh.read(), re.M))
    slots, vec = {}, [".notdef"] * 256
    for n, (k, _, names) in GREEK.items():
        g = next((x for x in names if x in have), None)
        if g:
            slots[n], vec[k] = k, g
    if not slots:
        return None
    cache, tag = os.path.dirname(path[2]), m[1] + "G"
    enc_path = os.path.join(cache, tag + ".enc")
    text = "/InkGreek [\n" + "\n".join("/" + g for g in vec) + "\n] def\n"
    if not os.path.exists(enc_path):                 # the same text for the same face: its folder's key says so
        write_whole(enc_path, text)
    tfm = os.path.join(cache, tag + ".tfm")
    if not os.path.exists(tfm):
        part = "%s.p%d.tfm" % (tfm[:-4], os.getpid())
        tool.run(["afm2tfm", path[2] + ".afm", "-T", enc_path, part], made=(part,), capture_output=True, text=True,
                 cwd=cache, timeout=FONTFORGE_TIMEOUT)
        if os.path.exists(part):
            os.replace(part, tfm)
    if not os.path.exists(tfm):
        return None
    TFM[tag] = tfm
    return tag, "\\pdfmapline{+%s %s \" InkGreek ReEncodeFont \" <%s <%s.pfb}" % (tag, path[1], enc_path, path[2]), slots


def _psyro() -> str | None:
    """mathptmx's slanted Symbol's TFM: its metrics serve URW's Symbol at any slant"""
    return kpse.which("psyro.tfm").strip() or None


def place(pre: str, wd: str) -> None:
    """the TFMs a preamble's \\pdfmapline names, copied beside lines.tex (pdflatex finds a TFM in its folder)"""
    for tag in re.findall(r"\\pdfmapline\{\+(O[0-9a-f]{6}-\S+) ", pre):
        src = TFM.get(tag) or (_psyro() if tag.endswith("-SymbolSlant") else None)   # judge.slanted_symbol_greek's
        dst = os.path.join(wd, tag + ".tfm")
        if src and not os.path.exists(dst):
            shutil.copyfile(src, dst)
