"""texline.py -- a line of LaTeX text (with inline maths) set as TeX sets it, in TeX's integer arithmetic.

TeX's horizontal mode from tex.web: the main loop's ligatures and kerns with boundary characters (§1034-1040),
interword glue and the space factor (§1041-1044), inline maths through texmath/latexmath. The LaTeX side is
LaTeX's own tables, read from the installed tree at run time: t1enc.def (T1 codes) and utf8enc.dfu (UTF-8 input).
Anything this module does not know raises texmath.Unsupported, so the caller sets that line with pdflatex.

G1  hlist(src) is the list \\\\showbox prints for \\\\hbox{src} in LaTeX's T1 ecrm at 10 pt: chars (ligatures as their
    char), kerns, glue widths, maths, in TeX's order (tests/test_texline.py, recorded from TeX). Penalties and
    discretionaries move nothing and are not emitted
G2  set_word follows the lig/kern program exactly, the font's right boundary char at a word's end included: a word
    ends at a space, a brace, maths, or a robust command (LaTeX's \\\\protect is \\\\relax while typesetting); a UTF-8
    character or a \\\\chardef command continues it
G3  a character the T1 tables or the font do not hold raises Unsupported, never a stand-in
"""
from __future__ import annotations

import re

from . import kpse
from . import latexmath as L
from . import texmath as X
from .texmath import Char, Glue, Kern, Unsupported

SIZE = 655360

# ---------------------------------------------------------------- LaTeX's T1 and UTF-8 tables (read at run time)
_T1 = None


def _num(s: str) -> int:
    """a TeX number as the .def files write them: 228, "E4, '344, `\\x or `x"""
    s = s.strip()
    if s.startswith('"'): return int(s[1:], 16)
    if s.startswith("'"): return int(s[1:], 8)
    if s.startswith('`'):
        r = s[1:]
        return ord(r[1] if r.startswith('\\') and len(r) > 1 else r[0])
    return int(s)


def t1_tables():
    """(symbols {\\\\cmd: code}, composites {(\\\\acc, base): code}, utf8 {char: code}) from t1enc.def and utf8enc.dfu"""
    global _T1
    if _T1 is None:
        with open(kpse.which("t1enc.def").strip(), encoding="latin-1") as fh: enc = fh.read()
        sym = {m.group(1): _num(m.group(2))
               for m in re.finditer(r"\\DeclareTextSymbol\{(\\[A-Za-z]+)\}\{T1\}\{(`\\.|[^}]*)\}", enc)}
        comp = {(m.group(1), m.group(2)): _num(m.group(3))
                for m in re.finditer(r"\\DeclareTextComposite\{(\\.[A-Za-z]*)\}\{T1\}\{\\?([A-Za-z]+)\}\{([^}]*)\}", enc)}
        with open(kpse.which("utf8enc.dfu").strip(), encoding="latin-1") as fh: dfu = fh.read()
        utf = {}
        for m in re.finditer(r"\\DeclareUnicodeCharacter\{([0-9A-F]{4,5})\}\{(.*)\}\s*$", dfu, re.M):
            body = re.sub(r"^\\@tabacckludge(.)", r"\\\1", m.group(2).strip())   # LaTeX's \\' etc. under tabbing
            mc = re.fullmatch(r"(\\[A-Za-z]+)(?:\{\})?", body)
            ma = re.fullmatch(r"(\\[^A-Za-z]|\\[A-Za-z]+)\s*\{?\\?([A-Za-z]+)\}?", body)
            code = sym.get(mc.group(1)) if mc else comp.get((ma.group(1), ma.group(2))) if ma else None
            if code is not None: utf[chr(int(m.group(1), 16))] = code
        _T1 = (sym, comp, utf)
    return _T1


#: LaTeX's \chardef commands: a character in the word (no \relax)
CHARDEF = {"\\&": 38, "\\%": 37, "\\#": 35, "\\$": 36}
#: robust commands that typeset one T1 char: \protect is \relax while typesetting, so a word ends before them
ROBUST = {"\\_": "\\textunderscore", "\\S": "\\textsection", "\\{": "\\textbraceleft", "\\}": "\\textbraceright",
          "\\ss": "\\ss", "\\textsection": "\\textsection"}
#: latex.ltx's space factor codes: 999 for the capitals A-Z, "80-"9C and "C0-"DF; \nonfrenchspacing; ) ' ] 0
SFCODE = dict([(c, 999) for c in list(range(65, 91)) + list(range(0x80, 0x9D)) + list(range(0xC0, 0xE0))]
              + [(46, 3000), (63, 3000), (33, 3000), (58, 2000), (59, 1500), (44, 1250), (41, 0), (39, 0), (93, 0)])
SPECIAL = set("#&%^_\\{}~$")
#: the scan judge's maths colour switches (judge.MATHMARK), as \\showbox prints them
INKON = "\\pdfcolorstack 0 set {0 0 0.004 rg 0 0 0.004 RG}"
INKOFF = "\\pdfcolorstack 0 set {0 g 0 G}"


# ---------------------------------------------------------------- the main loop, §1034-1040
class _Word:
    """one word through tex.web's main loop. Each method is one of its labels and returns the next label's name.
    lig_stack is `stack`, top first: ("c", code, None) an input char, ("i", code, ptr) a lig item (ptr: the input char
    it replaced, or None). `pend` is the list after cur_q (the nodes a ligature replaces)."""

    def __init__(self, f, tag, codes):
        self.f, self.tag, self.rest = f, tag, list(codes)[::-1]
        self.out, self.pend = [], []
        self.bchar, self.lig, self.k = f.bchar, False, None
        self.cur_l = self.rest.pop(); self.cur_r = None
        self.stack = [("c", self.cur_l, None)]

    def char(self, c):
        if c not in self.f.info: raise Unsupported("char %d not in %s" % (c, self.tag))
        return Char(self.f, self.tag, c)

    def wrapup(self):                                                     # §1035 wrapup, and cur_q:=tail
        if self.cur_l is not None and self.lig: self.pend = [self.char(self.cur_l)]; self.lig = False
        self.out.extend(self.pend); self.pend = []

    def lookahead(self):                                                  # §1038
        if self.rest: c = self.rest.pop(); self.stack[:] = [("c", c, None)]; self.cur_r = c
        else: self.stack[:] = []; self.cur_r = self.bchar
        return "lig"

    def start(self):                                  # §1034: the left boundary (ecrm has none: unreached there)
        if self.f.bchar_label is None: return "move2"
        self.cur_r, self.cur_l, self.k = self.cur_l, None, self.f.bchar_label
        return "lig1"

    def move(self):                                                       # §1036
        if not self.stack: return None
        self.cur_l = self.stack[0][1]
        return self.move1()

    def move1(self): return "movelig" if self.stack[0][0] == "i" else "move2"

    def move2(self):
        self.pend.append(self.char(self.cur_l))
        return self.lookahead()

    def movelig(self):                                                    # §1037
        _, _, ptr = self.stack.pop(0)
        if ptr is not None: self.pend.append(self.char(ptr))
        self.lig = True
        if self.stack: self.cur_r = self.stack[0][1]; return "lig"
        if ptr is not None: return self.lookahead()
        self.cur_r = self.bchar
        return "lig"

    def lig_start(self):                                                  # §1039, main_lig_loop
        info = self.f.info.get(self.cur_l)
        if info is None or info[4] != 1 or self.cur_r is None: return "wrap"
        k = info[5]
        if self.f.lig[k][0] > 128: k = 256 * self.f.lig[k][2] + self.f.lig[k][3]
        self.k = k
        return "lig1"

    def lig1(self):                                                       # §1039, main_lig_loop+1
        while True:
            skip, nxt, op, rem = self.f.lig[self.k]
            if nxt == self.cur_r and skip <= 128: return self.command(op, rem)
            if skip >= 128: return "wrap"
            self.k += skip + 1

    def command(self, op, rem):                                           # §1040
        if op >= 128:
            self.wrapup(); self.out.append(Kern(self.f.kern[256 * (op - 128) + rem])); return "move"
        if op == 0:                                                       # =:
            self.cur_l = rem; self.lig = True
            return "wrap" if not self.stack else self.move1()
        if op in (7, 11): self.wrapup(); self.cur_l = rem; self.lig = True  # |=:|> and |=:|>>
        elif op in (1, 5): self.cur_l = rem; self.lig = True             # =:| and =:|>
        else: self.right(op, rem)                                         # |=:, |=:>, |=:|
        if op > 4 and op != 7: return "wrap"
        if self.cur_l is not None: return "lig"
        self.k = self.f.bchar_label
        return "lig1" if self.k is not None else "wrap"

    def right(self, op, rem):
        """ops 2, 6 replace the right char; op 3 puts a new one before it"""
        self.cur_r = rem
        if op == 3: self.stack.insert(0, ("i", rem, None))
        elif not self.stack: self.stack.append(("i", rem, None)); self.bchar = None
        elif self.stack[0][0] == "c": self.stack[0] = ("i", rem, self.stack[0][1])
        else: self.stack[0] = ("i", rem, self.stack[0][2])

    def wrap(self): self.wrapup(); return "move"


_STEP = {"start": _Word.start, "move": _Word.move, "move2": _Word.move2, "movelig": _Word.movelig,
         "lig": _Word.lig_start, "lig1": _Word.lig1, "wrap": _Word.wrap}


def set_word(f, tag: str, codes: list) -> list:
    """§1034-1040 for one word of font f (no hyphenation: a line that fits needs none)"""
    w = _Word(f, tag, codes)
    step = "start"
    while step is not None: step = _STEP[step](w)
    return w.out


# ---------------------------------------------------------------- a line of text
#: single characters that are not text: a tie (normal space) and braces (word breaks)
SIMPLE = {"~": ("nb", None), "{": ("brk", None), "}": ("brk", None)}


def _control(src: str, i: int, sym: dict):
    """the token of the control sequence at src[i], and the index after it (and after a control word's spaces)"""
    cmd = re.match(r"\\([A-Za-z]+|.)", src[i:], re.S).group(0); i += len(cmd)
    if cmd[1:].isalpha() or cmd == "\\ ":                               # §354: blanks skipped after both
        while i < len(src) and src[i].isspace(): i += 1
    if cmd == "\\ ": return ("nb", None), i
    if cmd in CHARDEF: return ("c", CHARDEF[cmd]), i
    if cmd in ROBUST and ROBUST[cmd] in sym: return ("r", sym[ROBUST[cmd]]), i
    raise Unsupported(cmd)


def _char(c: str, utf: dict):
    if c in SPECIAL: raise Unsupported(c)
    if 32 < ord(c) < 127: return ("c", ord(c))
    if c in utf: return ("c", utf[c])
    raise Unsupported("char U+%04X" % ord(c))


def tokens(src: str) -> list:
    """[(kind, value)]: ('c', code) a char continuing a word, ('r', code) a char after a word break, ('sp', None) a
    space, ('nb', None) a normal space (~ or \\ ), ('brk', None) a brace, ('math', source)"""
    sym, comp, utf = t1_tables()
    depth = 0
    for m in re.finditer(r"\\.|[{}]", src, re.S):                        # TeX would stop at an unbalanced brace
        depth += {"{": 1, "}": -1}.get(m.group(0), 0)
        if depth < 0: raise Unsupported("unbalanced }")
    if depth: raise Unsupported("unbalanced {")
    out = []; i = 0; groups = []
    while i < len(src):
        c = src[i]
        fm = FACE_OPEN.match(src, i)
        if fm:                                         # \\textbf{ \\textit{ \\emph{: a font group (ltfntcmd)
            out.append(("face", fm.group(1))); groups.append(True); i = fm.end(); continue
        if c == "{": groups.append(False)
        if c == "}" and groups.pop():
            out.append(("end", None)); i += 1; continue
        if src.startswith("\\(", i) or c == "$":
            close = "\\)" if c == "\\" else "$"
            j = src.find(close, i + len(close))
            if j < 0: raise Unsupported("open maths")
            out.append(("math", src[i + len(close):j])); i = j + len(close); continue
        if c.isspace():
            while i < len(src) and src[i].isspace(): i += 1
            out.append(("sp", None)); continue
        if c in SIMPLE: out.append(SIMPLE[c]); i += 1; continue
        if c == "\\": tok, i = _control(src, i, sym); out.append(tok); continue
        out.append(_char(c, utf)); i += 1
    return out


#: the T1 text fonts at 10 pt: EC (cm-super) and Times (\\usepackage{times}: ptmr8t, virtual over ptmr8r)
TEXT = ("ecrm1000", "ptmr8t")
#: a text font's faces, (bold, italic) -> font: T1/cmr/{m,bx}/{n,it} and T1/ptm/{m,b}/{n,it}
FACES = {"ecrm1000": {(0, 0): "ecrm1000", (1, 0): "ecbx1000", (0, 1): "ecti1000", (1, 1): "ecbi1000"},
         "ptmr8t": {(0, 0): "ptmr8t", (1, 0): "ptmb8t", (0, 1): "ptmri8t", (1, 1): "ptmbi8t"}}
#: \\showbox's name for a face font at 10 pt (tests/_showbox.py's FONT plus the size)
TAG = {"ecrm1000": "ecrm10", "ecbx1000": "ecbx10", "ecti1000": "ecti10", "ecbi1000": "ecbi10", "ptmr8t": "ptmr8t10",
       "ptmb8t": "ptmb8t10", "ptmri8t": "ptmri8t10", "ptmbi8t": "ptmbi8t10"}
FACE_OPEN = re.compile(r"\\(textbf|textit|emph)\s*\{")
#: LaTeX's \\nocorrlist: no italic correction after a slanted group before these (\\check@icr)
NOCORR = (44, 46)


def font(name="ecrm1000"):
    if name not in TAG: raise Unsupported("text font " + name)
    return L._tfm(name, SIZE)


def _face_of(state, cmd):
    """the (bold, italic) a font command sets inside its group: \\emph toggles the shape (\\em)"""
    b, it = state
    return {"textbf": (1, it), "textit": (b, 1), "emph": (b, 1 - it)}[cmd]


def sw_slant(out):
    """LaTeX's \\sw@slant: a skip at the tail is taken off, \\/ appended (§1113: if the tail is a char, a kern of
    its italic correction in its own font, 0 included; the space factor is not touched), the skip put back"""
    skip = out.pop() if out and isinstance(out[-1], Glue) else None
    if out and isinstance(out[-1], Char): out.append(Kern(out[-1].font.info[out[-1].c][3]))
    if skip is not None: out.append(skip)


def maybe_ic(f, nxt) -> bool:
    """LaTeX's \\maybe@ic: an upright current font f (fontdimen 1 = 0) and a next token not in \\nocorrlist"""
    return f.param[1] <= 0 and not (nxt and nxt[0] in ("c", "r") and nxt[1] in NOCORR)


def space_glue(f, sf: int) -> Glue:
    """§1043-1044: the interword glue after a space factor sf: extra_space added from 2000 on, stretch scaled by
    sf/1000 and shrink by 1000/sf (xn_over_d, §107; at 1000 both are the font's own)"""
    space, st, sh, extra = f.param[2], f.param[3], f.param[4], f.param[7]
    return Glue(space + (extra if sf >= 2000 else 0), st * sf // 1000, 0, sh * 1000 // sf, 0)


def hlist(src: str, on_formula=None, text="ecrm1000", math="cm") -> list:
    """the hlist TeX makes of src in horizontal mode, in a T1 text font at 10 pt (TEXT). on_formula(latex, mlist), if
    given, sees each inline formula's noads before they are set (synth.py builds its mexpr tree from them)"""
    if text not in FACES: raise Unsupported("body text font " + text)
    faces = FACES[text]; state = (0, 0); stack = []
    f = font(text); out = []; word = []; sf = 1000
    mfonts = None
    tag = TAG[text]                                    # family + size, as \\showbox names it

    def flush():
        if word: out.extend(set_word(f, tag, word)); word.clear()

    toks = tokens(src)
    for n_, (kind, v) in enumerate(toks):
        if kind in ("face", "end"):                    # a font change ends the word's ligature and kern run
            flush()
            if kind == "face": stack.append(state); state = _face_of(state, v)
            else: state = stack.pop()
            name = faces[state]; f, tag = font(name), TAG[name]
            # \\check@icl after the switch, \\check@icr (\\aftergroup) after the group: \\maybe@ic in the font now current,
            # looking at the next token (the argument's first, or the one after the group)
            if maybe_ic(f, toks[n_ + 1] if n_ + 1 < len(toks) else None): sw_slant(out)
            continue
        if kind in ("c", "r"):
            if kind == "r": flush()
            word.append(v)
            code = SFCODE.get(v, 1000)
            if code == 1000: sf = 1000
            elif code < 1000:
                if code > 0: sf = code
            else: sf = 1000 if sf < 1000 else code
            continue
        flush()
        if kind == "sp": out.append(space_glue(f, sf))
        elif kind == "nb": out.append(space_glue(f, 1000))                # "~": \penalty10000\ , §1061
        elif kind == "math":                          # judge.MATHMARK: \\everymath colours the maths, \\aftergroup resets
            mfonts = mfonts or L.fonts(math)
            out += [X.Whatsit("\\mathon"), X.Whatsit(INKON)]
            ml = L.parse(L.tokens(v))
            if on_formula: on_formula(v, ml)
            out.extend(X.Setter(mfonts).mlist_to_hlist(ml, X.T, True)); sf = 1000
            out += [X.Whatsit("\\mathoff"), X.Whatsit(INKOFF)]
    flush()
    return out
