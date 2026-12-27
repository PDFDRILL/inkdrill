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
MUSKIP = {'\\,': (3, 0, 0), '\\:': (4, 2, 4), '\\>': (4, 2, 4), '\\;': (5, 5, 0), '\\!': (-3, 0, 0)}

SIZES = {10: 655360, 7: 458752, 5: 327680}
_TFM = {}


def _tfm(name: str, size: int) -> TFM:
    if (name, size) not in _TFM:
        path = kpse.which(name + ".tfm").strip()
        if not path: raise Unsupported("no %s.tfm in the TeX tree" % name)
        _TFM[name, size] = TFM(path, size)
    return _TFM[name, size]


def fonts() -> Fonts:
    """LaTeX's families 0-3 at text, script and scriptscript size; script space 0.5 pt, null delimiter 1.2 pt"""
    fams = []
    for n in ("cmr", "cmmi", "cmsy", "cmex"):
        fams.append([(n + str(z), ("cmex10" if z == 10 else "cmex7") if n == "cmex" else n + str(z), SIZES[z])
                     for z in (10, 7, 5)])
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
    if len(lst) == 1 and isinstance(lst[0], Noad) and lst[0].type == ORD and lst[0].sub is None and lst[0].sup is None:
        return lst[0].nuc
    return ('mlist', lst)

def scan_math(ts, k, fam=None):
    """§1151: the field after ^ or _ ; returns (field, next index)"""
    if k >= len(ts): raise Unsupported('script at end')
    t = ts[k]
    if t == '{':
        arg, k2 = group(ts, k); return group_field(parse(arg, fam)), k2
    mc = mathchar(t, fam)
    if mc: return ('char', mc[1], mc[2]), k + 1
    raise Unsupported('script ' + t)

def parse(ts, fam=None):
    """noads for tokens ts; fam: the current \\fam (None: -1, LaTeX's default)"""
    out = []; k = 0
    def noad(cls, field): out.append(Noad(cls, field))
    while k < len(ts):
        t = ts[k]
        if t in ('^', '_'):                               # §1176
            slot = 'sup' if t == '^' else 'sub'
            tail = out[-1] if out else None
            if not isinstance(tail, Noad) or tail.type == FRAC: noad(ORD, None)
            elif getattr(tail, slot) is not None: raise Unsupported('double script')
            f, k = scan_math(ts, k + 1, fam)
            setattr(out[-1], slot, f)
            continue
        if t == "'":                                      # LaTeX's active prime: ^{\prime...} taking a following ^
            n = 1
            while k + n < len(ts) and ts[k + n] == "'": n += 1
            k += n
            primes = [Noad(ORD, ('char', 2, 0x30)) for _ in range(n)]
            if k < len(ts) and ts[k] == '^':
                arg, k = group(ts, k + 1); primes += parse(arg, fam)
            tail = out[-1] if out else None
            if not isinstance(tail, Noad) or tail.type == FRAC: noad(ORD, None)
            elif tail.sup is not None: raise Unsupported('double script')
            out[-1].sup = group_field(primes); continue
        if t == '{':
            arg, k = group(ts, k); out.append(Noad(ORD, group_field(parse(arg, fam)))); continue
        if t == '\\mathrm':                               # fontmath.ltx: {\mathgroup\symoperators #1}, a group
            arg, k = group(ts, k + 1); out.append(Noad(ORD, group_field(parse(arg, 0)))); continue
        if t in ('\\frac', '\\dfrac', '\\tfrac'):
            if t != '\\frac': raise Unsupported(t)
            a, k = group(ts, k + 1); b, k = group(ts, k)
            fr = Noad(FRAC); fr.num = ('mlist', parse(a, fam)); fr.den = ('mlist', parse(b, fam))
            out.append(Noad(ORD, ('mlist', [fr]))); continue
        if t in MUSKIP: out.append(MuGlue(*MUSKIP[t])); k += 1; continue
        if t.startswith('\\') and t[1:] in BIGOP:
            code, lim = BIGOP[t[1:]]; q = Noad(OP, ('char', 3, code)); q.limits = lim; out.append(q); k += 1; continue
        if t.startswith('\\') and (t[1:] in LOGLIKE or t[1:] in LIMLIKE):
            q = Noad(OP, ('mlist', [Kern(0)] + [Noad(ORD, ('char', 0, ord(c))) for c in t[1:]]))   # amsopn's \qopname
            q.limits = 'nolimits' if t[1:] in LOGLIKE else 'normal'; out.append(q); k += 1; continue
        if t in ('\\limits', '\\nolimits'):
            if not out or not isinstance(out[-1], Noad) or out[-1].type != OP: raise Unsupported(t)
            out[-1].limits = t[1:]; k += 1; continue
        mc = mathchar(t, fam)
        if mc: noad(mc[0], ('char', mc[1], mc[2])); k += 1; continue
        raise Unsupported(t)
    return out
