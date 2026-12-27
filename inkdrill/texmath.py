"""texmath.py -- TeX's maths layout in TeX's own integer arithmetic, without running TeX.

Why: the scan judge sets every reading line with pdflatex, 0.62 CPU s of a board page's 1.45 s, most of it the fixed
cost of one run. A layout that is TeX's own, to the scaled point, is the first half of setting those lines without
it (the second half, writing pdfTeX's PDF, is not in this repository: owner rule on GPL code, coordinator
2026-12-27).

How: tex.web's procedures, section by section (Knuth's tex.web; its licence permits this; no pdfTeX source is
used). The output is TeX's node tree, the tree \\showbox prints, so the test holds it against TeX's own printout
with no PDF anywhere. latexmath.py builds the noads from LaTeX source.

G1  TFM(path, size) scales every width, height, depth, italic correction, kern and parameter as store_scaled does
    (§571-572), exactly: sp equal to TeX's, for any size below 2048 pt
G2  Setter.mlist_to_hlist(noads, style) returns the hlist TeX's mlist_to_hlist (§726-767) returns for the same
    noads in the same fonts: every box's kind, width, height, depth and shift, every char (font, code), kern width,
    glue width and rule, in TeX's order. Penalties are not emitted (they move nothing)
G3  hpack (§649) and vpack (§668) give TeX's dimensions; an exact hpack records its glue set for the caller
G4  nothing is guessed: a char missing from its font or an unsupported construct raises (maths ligatures are
    §753's, `make_ord`)
    Unsupported, never a stand-in
"""
from __future__ import annotations

import os
import struct

class Unsupported(Exception): pass

# ---------------------------------------------------------------- TFM, tex.web part 30 (§539-582)
class TFM:
    """a TFM file loaded at a size: every dimension scaled as store_scaled does (§571-572)"""
    def __init__(self, path, size):
        with open(path, 'rb') as fh: d = fh.read()
        lf, lh, bc, ec, nw, nh, nd, ni, nl, nk, ne, np = struct.unpack('>12H', d[:24])
        self.size, self.bc, self.ec = size, bc, ec
        self.name = os.path.basename(path)[:-4]   # the TFM's file name, as \\font names it
        z = size; alpha = 16
        while z >= 1 << 23: z //= 2; alpha *= 2
        beta = 256 // alpha; alpha *= z
        word = lambda i: d[4 * i:4 * i + 4]
        def sc(i):
            a, b, c, dd = word(i)
            sw = (((dd * z) // 256 + c * z) // 256 + b * z) // beta
            if a == 0: return sw
            if a == 255: return sw - alpha
            raise ValueError('bad fix_word')
        ci = 6 + lh; wi = ci + ec - bc + 1; hi = wi + nw; di = hi + nh; ii = di + nd; li = ii + ni; ki = li + nl
        ei = ki + nk; pi = ei + ne
        self.info = {}                            # code -> (w, h, d, italic, tag, remainder)
        for c in range(bc, ec + 1):
            b = word(ci + c - bc)
            if b[0]: self.info[c] = (sc(wi + b[0]), sc(hi + (b[1] >> 4)), sc(di + (b[1] & 15)), sc(ii + (b[2] >> 2)),
                                     b[2] & 3, b[3])
        self.lig = [tuple(word(li + k)) for k in range(nl)]
        self.kern = [sc(ki + k) for k in range(nk)]
        self.exten = [tuple(word(ei + k)) for k in range(ne)]
        # param[1], slant: §575 keeps it unscaled, a fix_word (2^-20); LaTeX's \\maybe@ic tests its sign (texline)
        slant = int.from_bytes(bytes(word(pi)), "big", signed=True) if np else 0
        self.param = [0, slant] + [sc(pi + k) for k in range(1, np)]
        self.bchar = self.bchar_label = None                       # §573: the boundary char and its program
        if nl and self.lig[0][0] == 255: self.bchar = self.lig[0][1]
        if nl and self.lig[-1][0] == 255: self.bchar_label = 256 * self.lig[-1][2] + self.lig[-1][3]
        self.param += [0] * (23 - len(self.param))

    def lig_kern(self, c):
        """the char's lig/kern program as [(next char, ('kern', sp) | ('lig', op, char))] (§545, §557)"""
        info = self.info.get(c)
        if not info or info[4] != 1: return []
        a = info[5]
        skip, nxt, op, rem = self.lig[a]
        if skip > 128: a = 256 * op + rem
        out = []
        while True:
            skip, nxt, op, rem = self.lig[a]
            if skip <= 128:
                out.append((nxt, ('kern', self.kern[256 * (op - 128) + rem]) if op >= 128 else ('lig', op, rem)))
            if skip >= 128: return out
            a += skip + 1

# ---------------------------------------------------------------- nodes (tex.web part 10)
class Char:
    __slots__ = ('font', 'tag', 'c', 'src')                 # src: what set it (latexmath.Leaf), or None
    def __init__(self, font, tag, c, src=None): self.font, self.tag, self.c, self.src = font, tag, c, src
    w = property(lambda s: s.font.info[s.c][0]); h = property(lambda s: s.font.info[s.c][1])
    d = property(lambda s: s.font.info[s.c][2])
class Box:
    __slots__ = ('kind', 'w', 'h', 'd', 'shift', 'list', 'glue')
    def __init__(self, kind, w=0, h=0, d=0, lst=None):
        self.kind, self.w, self.h, self.d, self.shift, self.list, self.glue = kind, w, h, d, 0, lst or [], None
class Kern:
    __slots__ = ('w',)
    def __init__(self, w): self.w = w
class Glue:
    __slots__ = ('w', 'st', 'sto', 'sh', 'sho')
    def __init__(self, w, st=0, sto=0, sh=0, sho=0): self.w, self.st, self.sto, self.sh, self.sho = w, st, sto, sh, sho
class Rule:
    __slots__ = ('w', 'h', 'd', 'src')                      # src: the fraction noad whose bar it is, or None
    def __init__(self, w, h, d, src=None): self.w, self.h, self.d, self.src = w, h, d, src
RUNNING = None
class Whatsit:
    """a node that moves nothing and is kept for the page: a \\pdfcolorstack or \\special (its printed text),
    a penalty, \\mathon/\\mathoff (math surround is 0 here)"""
    __slots__ = ('text',)
    def __init__(self, text): self.text = text
class MuGlue:
    """\\mskip of a muskip register: ref '2' thin, '3' med, '4' thick (Fonts.muskip), sign -1 for \\! (LaTeX's \\, \\: \\;
    \\! are \\mskip\\thinmuskip etc., so they follow a package's muskips)"""
    __slots__ = ('ref', 'sign')
    def __init__(self, ref, sign=1): self.ref, self.sign = ref, sign

def hpack(lst, w=None):
    """§649: natural width, or set to w with fil glue (the only glue an exact hpack here meets)"""
    x = h = d = 0; st = [0, 0, 0, 0]; sh = [0, 0, 0, 0]
    for n in lst:
        if isinstance(n, Char): x += n.w; h = max(h, n.h); d = max(d, n.d)
        elif isinstance(n, Box): x += n.w; h = max(h, n.h - n.shift); d = max(d, n.d + n.shift)
        elif isinstance(n, Rule): x += n.w; h = max(h, n.h); d = max(d, n.d)
        elif isinstance(n, Kern): x += n.w
        elif isinstance(n, Glue): x += n.w; st[n.sto] += n.st; sh[n.sho] += n.sh
    b = Box('h', x, h, d, lst)
    if w is not None and w != x:
        o = max(i for i in range(4) if st[i] or i == 0) if w > x else max(i for i in range(4) if sh[i] or i == 0)
        tot = st[o] if w > x else sh[o]
        b.glue = (1 if w > x else -1, o, (w - x) / tot if tot else 0.0)
        b.w = w
    return b

def vpack(lst):
    """§668 at natural height, box_max_depth unbounded"""
    w = x = d = 0
    for n in lst:
        if isinstance(n, (Box, Rule)):
            x += d + n.h; d = n.d
            s = n.shift if isinstance(n, Box) else 0
            if n.w is not RUNNING and n.w + s > w: w = n.w + s
        elif isinstance(n, (Kern, Glue)): x += d + n.w; d = 0
    return Box('v', w, x, d, lst)

def half(x): return (x + 1) // 2 if x % 2 else x // 2          # §100; x+1 is even, so floor division is exact

# ---------------------------------------------------------------- noads (tex.web part 34)
ORD, OP, BIN, REL, OPEN, CLOSE, PUNCT, INNER, FRAC = range(9)
class Noad:
    """nucleus/sub/sup: None (empty) | ('char', fam, code) | ('mlist', [..]) | ('box', Box)"""
    __slots__ = ('type', 'nuc', 'sub', 'sup', 'limits', 'hl', 'num', 'den', 'thick', 'accent')
    def __init__(self, type, nuc=None):
        self.type, self.nuc, self.sub, self.sup, self.limits, self.hl = type, nuc, None, None, 'normal', None
        self.num = self.den = self.thick = None
        self.accent = None                       # an ORD with an accent is TeX's accent noad: ('char', fam, code, src)

#: LaTeX's \\skewchar: cmmi '177, cmsy '60 (fontmath.ltx); a font without one has no skew
SKEW = {"cmmi": 0x7F, "cmsy": 0x30, "zptmcm7m": 0x7F, "zptmcm7y": 0x30}     # and mathptmx's .fd files

D, T, S, SS = 0, 2, 4, 6                                           # +1 = cramped (§688)
def sub_style(c): return 2 * (c // 4) + 4 + 1                      # §702
def sup_style(c): return 2 * (c // 4) + 4 + c % 2
def num_style(c): return c + 2 - 2 * (c // 6)
def denom_style(c): return 2 * (c // 2) + 1 + 2 - 2 * (c // 6)

class Fonts:
    """the four families at three sizes, and the dimension parameters (§700-702); tfm(name, size) loads a TFM"""
    def __init__(self, fams, tfm, script_space, null_delim, muskip=None):
        self.f = [[(tag, tfm(name, size)) for (tag, name, size) in fam] for fam in fams]   # f[fam][size index]
        self.script_space, self.null_delim = script_space, null_delim
        self.muskip = muskip or MUSKIP                       # thin, med, thick (plain TeX's unless a package sets them)
    def size(self, style): return 0 if style < S else (style - T) // 2
    def sy(self, style, k): return self.f[2][self.size(style)][1].param[k]
    def ex(self, style, k): return self.f[3][self.size(style)][1].param[k]
    def mu(self, style): return self.sy(style, 6) // 18            # x_over_n(math_quad, 18), quad > 0 (§717)

def mu_mult(cur_mu, w):
    """§716 for a positive cur_mu: nx_plus_y(n, w, xn_over_d(w, f, 2^16))"""
    n, f = divmod(cur_mu, 65536)
    neg = w < 0; w = abs(w)
    v = n * w + (w * f) // 65536
    return -v if neg else v

SPACING = ['02340001', '22*40001', '33**3**3', '44*04004', '00*00000', '02340001', '11*11111', '12341011']   # §764
MUSKIP = {'2': (3 * 65536, 0, 0), '3': (4 * 65536, 2 * 65536, 4 * 65536), '4': (5 * 65536, 5 * 65536, 0)}

class Setter:
    def __init__(self, fonts): self.F = fonts

    def fetch(self, a, style):
        """§722: the font and char of a math_char field"""
        tag, f = self.F.f[a[1]][self.F.size(style)]
        if a[2] not in f.info: raise Unsupported('char %d missing in %s' % (a[2], tag))
        return tag, f, a[2]

    def clean_box(self, p, style):
        """§720-721"""
        if p is None: return Box('h')
        if p[0] == 'box': q = [p[1]]
        else:
            q = self.mlist_to_hlist([Noad(ORD, p)] if p[0] == 'char' else p[1], style, False)
        if len(q) == 1 and isinstance(q[0], Box) and q[0].shift == 0: x = q[0]
        else: x = hpack(q)
        lst = x.list
        if len(lst) == 2 and isinstance(lst[0], Char) and isinstance(lst[1], Kern): x.list = lst[:1]
        return x

    def rebox(self, b, w):
        """§715"""
        if b.w == w or not b.list: b.w = w; return b
        if b.kind == 'v': b = hpack([b])
        p = b.list
        if len(p) == 1 and isinstance(p[0], Char) and p[0].w != b.w: p = p + [Kern(b.w - p[0].w)]
        return hpack([Glue(0, 65536, 1, 65536, 1)] + p + [Glue(0, 65536, 1, 65536, 1)], w)

    def make_fraction(self, q, style):
        """§743-748"""
        F = self.F
        th = F.ex(style, 8) if q.thick is None else q.thick
        x = self.clean_box(q.num, num_style(style)); z = self.clean_box(q.den, denom_style(style))
        if x.w < z.w: x = self.rebox(x, z.w)
        else: z = self.rebox(z, x.w)
        if style < T: up, down = F.sy(style, 8), F.sy(style, 11)
        else: down = F.sy(style, 12); up = F.sy(style, 9) if th else F.sy(style, 10)
        ax = F.sy(style, 22)
        if th == 0:
            clr = 7 * F.ex(style, 8) if style < T else 3 * F.ex(style, 8)
            delta = half(clr - ((up - x.d) - (z.h - down)))
            if delta > 0: up += delta; down += delta
            v = Box('v', x.w, up + x.h, z.d + down, [x, Kern((up - x.d) - (z.h - down)), z])
        else:
            clr = 3 * th if style < T else th
            delta = half(th)
            d1 = clr - ((up - x.d) - (ax + delta)); d2 = clr - ((ax - delta) - (z.h - down))
            if d1 > 0: up += d1
            if d2 > 0: down += d2
            v = Box('v', x.w, up + x.h, z.d + down,
                    [x, Kern((up - x.d) - (ax + delta)), Rule(RUNNING, th, 0, q), Kern((ax - delta) - (z.h - down)), z])
        l = self.null_delimiter(style); r = self.null_delimiter(style)
        q.hl = [hpack([l, v, r])]

    def null_delimiter(self, style):
        """§706 for a null delimiter: an empty box of null_delimiter_space, centred on the axis"""
        b = Box('h', self.F.null_delim)
        b.shift = half(b.h - b.d) - self.F.sy(style, 22)
        return b

    def char_box(self, f, tag, c, src=None):
        """§709: a char in an hbox of its width plus italic correction"""
        w, h, d, ic = f.info[c][:4]
        return Box('h', w + ic, h, d, [Char(f, tag, c, src)])

    def var_delimiter(self, dl, style, v, src=None):
        """§706-714: the delimiter dl = (small fam, small char, large fam, large char) grown to cover v, centred on
        the axis; (0, 0, 0, 0) is the null delimiter. Chars carry src (synth's provenance)"""
        F, best, w = self.F, None, 0
        for z, x in ((dl[0], dl[1]), (dl[2], dl[3])):
            if z == 0 and x == 0: continue
            for size in range(F.size(style), -1, -1):              # §707: this size, then the larger fonts
                tag, g = F.f[z][size]
                y = x
                while y in g.info:
                    q = g.info[y]
                    if q[4] == 3: best = (g, tag, y); break       # ext_tag
                    if q[1] + q[2] > w:
                        best, w = (g, tag, y), q[1] + q[2]
                        if w >= v: break
                    if q[4] != 2: break                            # list_tag: the successor
                    y = q[5]
                if best and (best[0].info[best[2]][4] == 3 or w >= v): break
            if best and (best[0].info[best[2]][4] == 3 or w >= v): break
        if best is None:
            b = Box('h', F.null_delim)
        elif best[0].info[best[2]][4] == 3:
            b = self._extensible(best, v, src)
        else:
            b = self.char_box(best[0], best[1], best[2], src)
        b.shift = half(b.h - b.d) - F.sy(style, 22)
        return b

    def _extensible(self, best, v, src):
        """§713: bottom, repeaters, middle, repeaters, top, stacked so the total reaches v"""
        f, tag, c = best
        top, mid, bot, rep = f.exten[f.info[c][5]]
        hd = lambda ch: f.info[ch][1] + f.info[ch][2]
        u, w = hd(rep), 0
        for ch in (bot, mid, top):
            if ch: w += hd(ch)
        n = 0
        if u > 0:
            while w < v:
                w += u; n += 1
                if mid: w += u
        order = ([bot] if bot else []) + [rep] * n + ([mid] + [rep] * n if mid else []) + ([top] if top else [])
        lst = []
        for ch in order: lst.insert(0, self.char_box(f, tag, ch, src))       # stack_into_box prepends
        b = Box('v', f.info[rep][0] + f.info[rep][3], lst[0].h, w - lst[0].h, lst)
        return b

    def left_right(self, inner_h, inner_d, style):
        """§762: the size a \\left ... \\right pair must reach around an inner list (LaTeX: \\delimiterfactor 901,
        \\delimitershortfall 5pt)"""
        ax = self.F.sy(style, 22)
        d2 = inner_d + ax; d1 = inner_h + inner_d - d2
        if d2 > d1: d1 = d2
        return max((d1 // 500) * 901, d1 + d1 - 5 * 65536)

    def _skew(self, q, style):
        """§741: the kern between the nucleus char and its font's skewchar"""
        if not q.nuc or q.nuc[0] != 'char': return 0
        _, g, b = self.fetch(q.nuc, style)
        sk = SKEW.get(g.name.rstrip('0123456789'))
        for nxt, act in (g.lig_kern(b) if sk is not None else []):
            if nxt == sk: return act[1] if act[0] == 'kern' else 0
        return 0

    def make_accent(self, q, style):
        """§738-742 for a char accent: the widest successor no wider than the nucleus, lowered by min(h, x-height),
        shifted by the skew; scripts on a char nucleus move inside it first"""
        tag, f, c = self.fetch(q.accent, style)
        s = self._skew(q, style)
        x = self.clean_box(q.nuc, 2 * (style // 2) + 1)
        w, h = x.w, x.h
        while f.info[c][4] == 2 and f.info[c][5] in f.info and f.info[f.info[c][5]][0] <= w: c = f.info[c][5]
        delta = h if h < f.param[5] else f.param[5]
        if (q.sup is not None or q.sub is not None) and q.nuc and q.nuc[0] == 'char':
            inner = Noad(ORD, q.nuc); inner.sup, inner.sub = q.sup, q.sub; q.sup = q.sub = None
            q.nuc = ('mlist', [inner])
            x = self.clean_box(q.nuc, style); delta += x.h - h; h = x.h
        y = self.char_box(f, tag, c, q.accent[3] if len(q.accent) > 3 else None)
        y.shift = s + half(w - y.w); y.w = 0
        v = vpack([y, Kern(-delta), x]); v.w = x.w
        if v.h < h: v.list.insert(0, Kern(h - v.h)); v.h = h
        q.nuc = ('box', v)

    def make_ord(self, mlist, i, style):
        """§752-753: a kern or a ligature between two chars of one family; returns the kern node or None. A ligature
        changes mlist in place, as §753 relinks the noads, and the scan restarts on q for the types that ask it"""
        q = mlist[i]
        while True:                                            # §752 restart
            if q.sub is not None or q.sup is not None or not q.nuc or q.nuc[0] != 'char': return None
            if i + 1 >= len(mlist): return None
            p = mlist[i + 1]
            if not isinstance(p, Noad) or not (ORD <= p.type <= PUNCT) or not p.nuc or p.nuc[0] != 'char': return None
            if p.accent is not None: return None              # an accent noad is not ord..punct (§752)
            if p.nuc[1] != q.nuc[1]: return None
            q.nuc = ('text',) + tuple(q.nuc[1:])               # the source (q.nuc[3:]) goes with it
            tag, f, c = self.fetch(q.nuc, style)
            act = next((a for nxt, a in f.lig_kern(c) if nxt == p.nuc[2]), None)
            if act is None: return None
            if act[0] == 'kern': return Kern(act[1])
            if self.ligature(mlist, i, act[1], act[2]): return None

    @staticmethod
    def ligature(mlist, i, op, rem):
        """§753 for q = mlist[i], p = mlist[i + 1]: True if make_ord is done (op > 3), False to restart on q. A
        ligature char keeps q's source; the char it absorbed (=:) has no glyph of its own"""
        q, p = mlist[i], mlist[i + 1]
        fam = q.nuc[1]
        if op in (1, 5): q.nuc = ('char', fam, rem) + tuple(q.nuc[3:])          # =:| =:|>
        elif op in (2, 6): p.nuc = ('char', fam, rem) + tuple(p.nuc[3:])        # |=: |=:>
        elif op in (3, 7, 11):                                                   # |=:| |=:|> |=:|>>
            r = Noad(ORD, (('char' if op < 11 else 'text'), fam, rem) + tuple(q.nuc[3:]))
            mlist.insert(i + 1, r)
        else:                                                                    # =:
            q.nuc = ('char', fam, rem) + tuple(q.nuc[3:]); q.sub, q.sup = p.sub, p.sup
            del mlist[i + 1]
        if op > 3: return True
        q.nuc = ('char',) + tuple(q.nuc[1:])
        return False

    def make_scripts(self, q, delta, style):
        """§756-759"""
        F = self.F
        p = q.hl
        if p and isinstance(p[0], Char): up = down = 0
        else:
            z = hpack(list(p or [])); t = S if style < S else SS
            up = z.h - F.sy(t, 18); down = z.d + F.sy(t, 19)
        xh = F.sy(style, 5)
        if q.sup is None:
            x = self.clean_box(q.sub, sub_style(style)); x.w += F.script_space
            down = max(down, F.sy(style, 16)); down = max(down, x.h - abs(xh * 4) // 5)
            x.shift = down
        else:
            x = self.clean_box(q.sup, sup_style(style)); x.w += F.script_space
            clr = F.sy(style, 15) if style % 2 else F.sy(style, 13) if style < T else F.sy(style, 14)
            up = max(up, clr); up = max(up, x.d + abs(xh) // 4)
            if q.sub is None: x.shift = -up
            else:
                y = self.clean_box(q.sub, sub_style(style)); y.w += F.script_space
                down = max(down, F.sy(style, 17))
                clr = 4 * F.ex(style, 8) - ((up - x.d) - (y.h - down))
                if clr > 0:
                    down += clr
                    clr = abs(xh * 4) // 5 - (up - x.d)
                    if clr > 0: up += clr; down -= clr
                x.shift = delta
                x = vpack([x, Kern((up - x.d) - (y.h - down)), y]); x.shift = down
        q.hl = (q.hl or []) + [x]

    def make_op(self, q, style):
        """§749-751; returns delta"""
        F = self.F
        if q.limits == 'normal' and style < T: q.limits = 'limits'
        delta = 0
        if q.nuc and q.nuc[0] == 'char':
            tag, f, c = self.fetch(q.nuc, style)
            if style < T and f.info[c][4] == 2 and f.info[c][5] in f.info: c = f.info[c][5]; q.nuc = ('char', q.nuc[1], c) + tuple(q.nuc[3:])
            delta = f.info[c][3]
            x = self.clean_box(q.nuc, style)
            if q.sub is not None and q.limits != 'limits': x.w -= delta
            x.shift = half(x.h - x.d) - F.sy(style, 22)
            q.nuc = ('box', x)
        if q.limits == 'limits':
            x = self.clean_box(q.sup, sup_style(style)); y = self.clean_box(q.nuc, style)
            z = self.clean_box(q.sub, sub_style(style))
            w = max(y.w, x.w, z.w)
            x = self.rebox(x, w); y = self.rebox(y, w); z = self.rebox(z, w)
            x.shift = half(delta); z.shift = -x.shift
            lst = [y]; h, d = y.h, y.d
            if q.sup is not None:
                up = max(F.ex(style, 11) - x.d, F.ex(style, 9))
                lst = [Kern(F.ex(style, 13)), x, Kern(up)] + lst
                h += F.ex(style, 13) + x.h + x.d + up
            if q.sub is not None:
                down = max(F.ex(style, 12) - z.h, F.ex(style, 10))
                lst = lst + [Kern(down), z, Kern(F.ex(style, 13))]
                d += F.ex(style, 13) + z.h + z.d + down
            q.hl = [Box('v', w, h, d, lst)]
        return delta

    def nucleus(self, q, style):
        """§754-755: the nucleus as an hlist, and delta (the italic correction left for the scripts)"""
        a = q.nuc; delta = 0
        if a is None: return None, 0
        if a[0] in ('char', 'text'):
            tag, f, c = self.fetch(a, style)
            delta = f.info[c][3]; p = [Char(f, tag, c, a[3] if len(a) > 3 else None)]
            if a[0] == 'text' and f.param[2] != 0: delta = 0
            if q.sub is None and delta: p.append(Kern(delta)); delta = 0
            return p, delta
        if a[0] == 'box': return [a[1]], 0
        return [hpack(self.mlist_to_hlist(a[1], style, False))], 0

    def mlist_to_hlist(self, mlist, style, penalties):
        """§726-767 (penalties are not emitted: they move nothing)"""
        mlist = list(mlist); F = self.F
        r = None; r_type = OP; i = 0
        while i < len(mlist):
            q = mlist[i]
            if isinstance(q, MuGlue):                     # §732: math_glue
                cm = F.mu(style); w, st, sh = (q.sign * x for x in F.muskip[q.ref])
                mlist[i] = Glue(mu_mult(cm, w), mu_mult(cm, st), 0, mu_mult(cm, sh), 0)
            if not isinstance(q, Noad): i += 1; continue
            if q.type == BIN and r_type in (BIN, OP, REL, OPEN, PUNCT): q.type = ORD
            if q.type in (REL, CLOSE, PUNCT) and r_type == BIN: r.type = ORD
            delta = 0; done = False
            if q.type == FRAC: self.make_fraction(q, style); done = True
            elif q.type == OP:
                delta = self.make_op(q, style); done = q.limits == 'limits'
            elif q.type == ORD and q.accent is not None: self.make_accent(q, style)
            elif q.type == ORD:
                k = self.make_ord(mlist, i, style)
                if k is not None: mlist.insert(i + 1, k)
            if not done:
                p, d0 = self.nucleus(q, style)            # a box nucleus (make_op's) yields 0: delta stays
                q.hl = p; delta = delta or d0
                if q.sub is not None or q.sup is not None: self.make_scripts(q, delta, style)
            r = q; r_type = q.type; i += 1
        if r_type == BIN: r.type = ORD
        out = []; r_type = None; cur_mu = F.mu(style)
        for q in mlist:
            if not isinstance(q, Noad): out.append(q); continue
            t = INNER if q.type == FRAC else q.type
            if r_type is not None:
                x = SPACING[r_type][t]
                if x == '*': raise Unsupported('spacing *')
                if x in '134' and style >= S: x = '0'
                if x == '1': x = '2'
                if x != '0':
                    w, st, sh = F.muskip[x]
                    out.append(Glue(mu_mult(cur_mu, w), mu_mult(cur_mu, st), 0, mu_mult(cur_mu, sh), 0))
            out += q.hl or []
            r_type = t
        return out
