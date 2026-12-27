"""latexmath.py -- LaTeX maths source to texmath's noads, as TeX's math mode builds them (tex.web §1151-1194).

The commands are LaTeX's and amsmath's definitions (fontmath.ltx mathcodes, amsopn's \\qopname, amsmath's \\frac),
for the CM maths fonts LaTeX loads at 10 pt. A source using anything else raises texmath.Unsupported; nothing is
approximated, so a caller sets such a line with pdflatex instead.

G1  parse(tokens(src)) yields the noad list TeX builds for src; texmath then gives \\showbox's tree for it
    (tests/test_texmath.py, every table entry included)
G2  a group holding one ord noad without scripts is that noad's nucleus (§1186), in a nucleus or a script field
G3  an unknown command, a script on a script, a group left open: Unsupported
G4  fonts(): LaTeX's maths families at 10/7/5 pt (cmex7 at 5 pt is LaTeX's choice), the TFMs from the TeX tree
"""
from __future__ import annotations

import re

from . import kpse
from .texmath import (BIN, CLOSE, FRAC, INNER, OP, OPEN, ORD, PUNCT, REL, Fonts, Kern, MuGlue, Noad, TFM,
                      Unsupported)

#: (fontmath.ltx) the maths codes this module knows: CHARS by character, the rest by command name
GREEK = dict(zip('alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi chi psi omega varepsilon vartheta varpi varrho varsigma varphi'.split(), range(0x0B, 0x28)))
UGREEK = dict(zip('Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega'.split(), range(11)))
SY = {'times': (BIN, 2), 'cdot': (BIN, 1), 'ast': (BIN, 3), 'pm': (BIN, 6), 'mp': (BIN, 7), 'in': (REL, 0x32), 'geq': (REL, 0x15),
      'leq': (REL, 0x14), 'ge': (REL, 0x15), 'le': (REL, 0x14), 'infty': (ORD, 0x31), 'to': (REL, 0x21), 'rightarrow': (REL, 0x21),
      'leftarrow': (REL, 0x20), 'approx': (REL, 0x19), 'sim': (REL, 0x18), 'equiv': (REL, 0x11), 'subset': (REL, 0x1A),
      'supset': (REL, 0x1B), 'cup': (BIN, 0x5B), 'cap': (BIN, 0x5C), 'prime': (ORD, 0x30), '{': (OPEN, 0x66), '}': (CLOSE, 0x67),
      'mid': (REL, 0x6A), 'forall': (ORD, 0x38), 'exists': (ORD, 0x39), 'nabla': (ORD, 0x72), 'subseteq': (REL, 0x12),
      'supseteq': (REL, 0x13), 'perp': (REL, 0x3F), 'circ': (BIN, 0x0E), 'bullet': (BIN, 0x0F), 'wedge': (BIN, 0x5E), 'vee': (BIN, 0x5F),
      'Rightarrow': (REL, 0x29), 'leftrightarrow': (REL, 0x24), 'langle': (OPEN, 0x68), 'rangle': (CLOSE, 0x69), 'vert': (ORD, 0x6A)}
MI = {'ell': 0x60, 'partial': 0x40, 'imath': 0x7B, 'jmath': 0x7C}
CHARS = {'+': (BIN, 0, 0x2B), '=': (REL, 0, 0x3D), '(': (OPEN, 0, 0x28), ')': (CLOSE, 0, 0x29), '[': (OPEN, 0, 0x5B),
         ']': (CLOSE, 0, 0x5D), ';': (PUNCT, 0, 0x3B), ':': (REL, 0, 0x3A), '!': (CLOSE, 0, 0x21), '?': (CLOSE, 0, 0x3F),
         '/': (ORD, 1, 0x3D), ',': (PUNCT, 1, 0x3B), '.': (ORD, 1, 0x3A), '<': (REL, 1, 0x3C), '>': (REL, 1, 0x3E),
         '-': (BIN, 2, 0), '*': (BIN, 2, 3), '|': (ORD, 2, 0x6A), "'": (ORD, 2, 0x30)}
BIGOP = {'sum': (0x50, 'normal'), 'prod': (0x51, 'normal'), 'int': (0x52, 'nolimits'), 'oint': (0x48, 'nolimits'),
         'bigcup': (0x5B, 'normal'), 'bigcap': (0x5C, 'normal'), 'coprod': (0x60, 'normal')}
LOGLIKE = 'log ln exp sin cos tan sinh cosh tanh arg deg dim ker hom'.split()
LIMLIKE = 'lim max min sup inf det gcd Pr'.split()
MUSKIP = {'\\,': ('2', 1), '\\:': ('3', 1), '\\>': ('3', 1), '\\;': ('4', 1), '\\!': ('2', -1)}   # register, sign

SIZES = {10: 655360, 7: 458752, 5: 327680}
_TFM = {}


def _tfm(name: str, size: int) -> TFM:
    if (name, size) not in _TFM:
        path = kpse.which(name + ".tfm").strip()
        if not path: raise Unsupported("no %s.tfm in the TeX tree" % name)
        _TFM[name, size] = TFM(path, size)
    return _TFM[name, size]


#: mathptmx.sty's four symbol fonts (operators, letters, symbols, largesymbols): one virtual font at every size;
#: its \\DeclareMathSizes{10}{10}{7.4}{6} (7.4pt as TeX scans it: 484966 sp) and its muskips: \\thinmuskip 2mu,
#: \\medmuskip 2.5mu plus 1mu minus 1mu, \\thickmuskip 4mu plus 1.5mu minus 1mu, as (w, stretch, shrink) in mu sp
MATHPTMX = ("zptmcm7t", "zptmcm7m", "zptmcm7y", "zptmcm7v")
MATHPTMX_SIZES = ((10, 655360), (7, 484966), (6, 393216))
#: \\mathbf and \\mathit: OT1 bold extended and text italic (fontmath.ltx; mathptmx: \\SetMathAlphabet to ptm b n and m
#: it). OT1cmr.fd sets cmti at 5 pt from cmti7 (there is no cmti5); the tag keeps the size, as \\showbox names it
ALPHABETS_CM = ("cmbx", "cmti")
ALPHABETS_MATHPTMX = ("ptmb7t", "ptmri7t")
ALPHABET_TFM = {"cmti5": "cmti7"}
MATHPTMX_MUSKIP = {'2': (2 * 65536, 0, 0), '3': (163840, 65536, 65536), '4': (4 * 65536, 98304, 65536)}


def fonts(family: str = "cm") -> Fonts:
    """LaTeX's families 0-3 and the alphabets' 4-5 at text, script and scriptscript size; script space 0.5 pt, null delimiter 1.2 pt.
    family: cm (amsmath's CM sizes) or mathptmx (Times maths, its .fd's <-> one font scaled)"""
    fams = []
    if family == "mathptmx":
        for n in MATHPTMX + ALPHABETS_MATHPTMX: fams.append([(n + str(z), n, sp) for z, sp in MATHPTMX_SIZES])
        return Fonts(fams, _tfm, 32768, 78643, MATHPTMX_MUSKIP)
    if family != "cm": raise Unsupported("maths family " + family)
    for n in ("cmr", "cmmi", "cmsy", "cmex"):
        fams.append([(n + str(z), ("cmex10" if z == 10 else "cmex7") if n == "cmex" else n + str(z), SIZES[z])
                     for z in (10, 7, 5)])
    for n in ALPHABETS_CM:                               # families 4 and 5: \\mathbf, \\mathit (ALPHABET)
        fams.append([(n + str(z), ALPHABET_TFM.get(n + str(z), n + str(z)), SIZES[z]) for z in (10, 7, 5)])
    return Fonts(fams, _tfm, 32768, 78643)


def tokens(s: str) -> list:
    """TeX's tokens for a maths source: control words (spaces after them dropped), control symbols, characters"""
    i, out = 0, []
    while i < len(s):
        c = s[i]
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+|.)", s[i:], re.S)
            if not m: raise Unsupported("lone backslash")
            out.append("\\" + m.group(1)); i += len(m.group(0))
            while i < len(s) and s[i] in " \n" and m.group(1).isalpha(): i += 1
        elif c in " \n": i += 1
        else: out.append(c); i += 1
    return out


def group(ts: list, k: int):
    """the argument at ts[k]: the tokens of a {...} group or the one token; and the index after it"""
    if k >= len(ts): raise Unsupported("missing argument")
    if ts[k] != "{": return [ts[k]], k + 1
    depth = 0
    for j in range(k, len(ts)):
        if ts[j] == "{": depth += 1
        elif ts[j] == "}":
            depth -= 1
            if depth == 0: return ts[k + 1:j], j + 1
    raise Unsupported("open group")


class Leaf:
    """what a math char was written as: the token ("x", "\\alpha", "\\sin") and the font command around it
    ("\\mathrm" or None). One object per written symbol, so every glyph set from it (\\sin: three) shares it, and
    texmath.Char.src carries it to the page (synth.py's truth)"""
    __slots__ = ('tok', 'cmd')
    def __init__(self, tok, cmd=None): self.tok, self.cmd = tok, cmd


#: a maths alphabet's family -> its command (fontmath.ltx's \\mathrm is family 0; \\mathbf and \\mathit are given
#: the next free families, 4 and 5 here: the number is never visible in a setting)
ALPHABET = {0: '\\mathrm', 4: '\\mathbf', 5: '\\mathit'}


def _leaf(t, fam): return Leaf(t, ALPHABET.get(fam))


def mathchar(t: str, fam=None):
    """a token's math char: (class, fam, code), or None if it is not a plain math character. fam: the \\fam a
    variable-family code takes (\\mathrm sets 0); letters, digits and upright capitals are the variable ones"""
    if len(t) == 1 and t.isalpha() and t.isascii(): return ORD, 1 if fam is None else fam, ord(t)
    if len(t) == 1 and t.isdigit() and t.isascii(): return ORD, 0 if fam is None else fam, ord(t)
    if t in CHARS: return CHARS[t]
    n = t[1:]
    if t.startswith('\\'):
        if n in GREEK: return ORD, 1, GREEK[n]
        if n in UGREEK: return ORD, 0 if fam is None else fam, UGREEK[n]
        if n in MI: return ORD, 1, MI[n]
        if n in SY: c, code = SY[n]; return c, 2, code
    return None

def group_field(lst):
    """§1186: a group holding one ord noad without scripts is that noad's nucleus"""
    if (len(lst) == 1 and isinstance(lst[0], Noad) and lst[0].type == ORD and lst[0].sub is None and lst[0].sup is None
            and lst[0].accent is None):                                    # an accent noad is not an ord noad
        return lst[0].nuc
    return ('mlist', lst)

def scan_math(ts, k, fam=None):
    """§1151: the field after ^ or _ ; returns (field, next index)"""
    if k >= len(ts): raise Unsupported('script at end')
    t = ts[k]
    if t == '{':
        arg, k2 = group(ts, k); return group_field(parse(arg, fam)), k2
    mc = mathchar(t, fam)
    if mc: return ('char', mc[1], mc[2], _leaf(t, fam)), k + 1
    raise Unsupported('script ' + t)

def _tail_for(out, slot):
    """§1176: the noad a script attaches to; a new empty one unless the tail is a noad with that field free"""
    tail = out[-1] if out else None
    if not isinstance(tail, Noad) or tail.type == FRAC: out.append(Noad(ORD, None))
    elif getattr(tail, slot) is not None: raise Unsupported('double script')
    return out[-1]


def _script(ts, k, out, fam):
    slot = 'sup' if ts[k] == '^' else 'sub'
    q = _tail_for(out, slot)
    f, k = scan_math(ts, k + 1, fam)
    setattr(q, slot, f)
    return k


def _prime(ts, k, out, fam):
    """LaTeX's active prime: ^{\\prime...}, taking a following ^'s argument into the same superscript"""
    n = 1
    while k + n < len(ts) and ts[k + n] == "'": n += 1
    k += n
    primes = [Noad(ORD, ('char', 2, 0x30, Leaf('\\prime'))) for _ in range(n)]
    if k < len(ts) and ts[k] == '^':
        arg, k = group(ts, k + 1); primes += parse(arg, fam)
    _tail_for(out, 'sup').sup = group_field(primes)
    return k


def _group(ts, k, out, fam):
    arg, k = group(ts, k); out.append(Noad(ORD, group_field(parse(arg, fam)))); return k


def _mathrm(ts, k, out, fam):
    """fontmath.ltx: {\\mathgroup\\symoperators #1}, a group in family 0; \\mathbf and \\mathit
    (\\DeclareMathAlphabet) are the same group in their own family"""
    alpha = FAMILY_OF_ALPHABET[ts[k]]
    arg, k = group(ts, k + 1); out.append(Noad(ORD, group_field(parse(arg, alpha)))); return k


FAMILY_OF_ALPHABET = {cmd: f for f, cmd in ALPHABET.items()}


def _frac(ts, k, out, fam):
    """amsmath: {\\begingroup#1\\endgroup\\over#2}, an ord holding the fraction noad"""
    a, k = group(ts, k + 1); b, k = group(ts, k)
    fr = Noad(FRAC); fr.num = ('mlist', parse(a, fam)); fr.den = ('mlist', parse(b, fam))
    out.append(Noad(ORD, ('mlist', [fr]))); return k


def _limits(ts, k, out, fam):
    if not out or not isinstance(out[-1], Noad) or out[-1].type != OP: raise Unsupported(ts[k])
    out[-1].limits = ts[k][1:]; return k + 1


#: fontmath.ltx's \\mathaccent codes: (family, char); class 7 (variable) except \\vec
ACCENTS = {'\\tilde': (0, 0x7E), '\\bar': (0, 0x16), '\\hat': (0, 0x5E), '\\dot': (0, 0x5F), '\\ddot': (0, 0x7F),
           '\\check': (0, 0x14), '\\breve': (0, 0x15), '\\acute': (0, 0x13), '\\grave': (0, 0x12), '\\vec': (1, 0x7E)}


def _accent(ts, k, out, fam):
    """§1165: \\mathaccent: the next field is the nucleus. A variable-family accent would take \\fam, but the only
    family set here is \\mathrm's 0, which is the accents' own"""
    a_fam, code = ACCENTS[ts[k]]
    leaf = Leaf(ts[k])
    f, k2 = scan_math(ts, k + 1, fam)
    q = Noad(ORD, f); q.accent = ('char', a_fam, code, leaf)
    out.append(q); return k2


HANDLERS = {'^': _script, '_': _script, "'": _prime, '{': _group, '\\mathrm': _mathrm, '\\mathbf': _mathrm,
            '\\mathit': _mathrm, '\\frac': _frac,
            '\\limits': _limits, '\\nolimits': _limits}
HANDLERS.update({a: _accent for a in ACCENTS})


def _command(t: str):
    """a command that is one item: mu glue, a big operator, an operator word; None otherwise"""
    n = t[1:] if t.startswith('\\') else None
    if t in MUSKIP: return MuGlue(*MUSKIP[t])
    if n in BIGOP:
        q = Noad(OP, ('char', 3, BIGOP[n][0], Leaf(t))); q.limits = BIGOP[n][1]; return q
    if n in LOGLIKE or n in LIMLIKE:
        lf = Leaf(t)                                    # one symbol, its letters' glyphs share it
        q = Noad(OP, ('mlist', [Kern(0)] + [Noad(ORD, ('char', 0, ord(c), lf)) for c in n]))   # amsopn's \\qopname
        q.limits = 'nolimits' if n in LOGLIKE else 'normal'; return q
    return None


def parse(ts, fam=None):
    """noads for tokens ts; fam: the current \\fam (None: -1, LaTeX's default)"""
    out = []; k = 0
    while k < len(ts):
        t = ts[k]
        h = HANDLERS.get(t)
        if h: k = h(ts, k, out, fam); continue
        item = _command(t)
        if item is None:
            mc = mathchar(t, fam)
            if mc is None: raise Unsupported(t)
            item = Noad(mc[0], ('char', mc[1], mc[2], _leaf(t, fam)))
        out.append(item); k += 1
    return out
