#!/usr/bin/env python3
"""pdfwrite.py -- TeX's shipped page boxes (from a log with \\tracingoutput, or texpage.log_text) to a PDF.

    python3 -m inkdrill.pdfwrite lines.log out.pdf

Written by a clean-room agent to the brief in docs/cleanroom/pdfwrite-brief.md, with its findings in
docs/cleanroom/pdfwrite-notes.md: from pdfTeX's output files only, never from an engine's source or a description of
one. Changes since (inkdrill-c0, 2026-12-27) are structural only, each held by identical output bytes on the five
documents of the brief: the font guessing for logs that named every font \\inkf is removed (resolve_fonts), and
three branch chains became tables (HLIST, VLIST, ITEMS).

G1  for the scan judge's group documents, the pages render as pdfTeX's do: 561 of 561 pages of the brief's five open
    documents identical at 600 dpi (and 551 of 561 in scanjudge.char_boxes); tests/test_pdfwrite.py holds the
    15 pages of tests/fixtures/texpage-shipped.pdf
G2  the PDF depends only on what the listing positions: TeX's own listing of a page and texpage's give the same bytes
G3  one identifier names one font (\\inkf@<tfm>, or OT1/cmr/m/n/10, the font LaTeX's format loads itself); a log in
    which one names several is refused, and leaders are refused
G4  the process-wide caches (kpsewhich, pdftex.map, glyphtounicode.tex) cost about 2 s once; a page set after that
    costs a few ms (0.075 s CPU for a 14-page document)

Standard library only. Fonts (TFM, Type 1, encodings, pdftex.map, glyphtounicode.tex) are read from the
installed TeX tree with kpsewhich at run time.
"""
from __future__ import annotations

import os
import re
import struct
import math
import sys
import zlib

# --------------------------------------------------------------------------------------------------------------
# the TeX tree

_KPSE = {}


def _read(path):
    """a file's bytes, the file closed again"""
    with open(path, 'rb') as fh:
        return fh.read()


def kpse(name, fmt=None):
    """the file kpsewhich names, through inkdrill.kpse (its answers kept on disk across processes)"""
    from . import kpse as K
    if fmt:
        raise ValueError('no format lookups here')
    key = (name, fmt)
    if key not in _KPSE:
        out = K.which(name).strip()
        _KPSE[key] = out.splitlines()[0] if out else None
    return _KPSE[key]


# --------------------------------------------------------------------------------------------------------------
# TFM

class TFM(object):
    """a TFM file scaled to `size` sp, with TeX's own fix_word scaling (exact to the sp)"""

    def __init__(self, name, size=None):
        path = kpse(name + '.tfm')
        if path is None:
            raise IOError('no TFM for ' + name)
        d = _read(path)
        h = [int.from_bytes(d[i:i + 2], 'big') for i in range(0, 24, 2)]
        lf, lh, bc, ec, nw, nh, nd, ni, nl, nk, ne, np_ = h
        self.name = name
        self.bc, self.ec = bc, ec
        p = 24
        header = d[p:p + 4 * lh]
        self.checksum = int.from_bytes(header[0:4], 'big')
        self.designsize = int.from_bytes(header[4:8], 'big') >> 4     # fix_word -> sp (design size in pt * 2^16)
        p += 4 * lh
        ci = d[p:p + 4 * (ec - bc + 1)]
        p += 4 * (ec - bc + 1)

        def words(n):
            nonlocal p
            out = [d[p + 4 * i:p + 4 * i + 4] for i in range(n)]
            p += 4 * n
            return out
        wd, ht, dp, it = words(nw), words(nh), words(nd), words(ni)
        lk, kn, _ext, prm = words(nl), words(nk), words(ne), words(np_)
        self.size = size if size is not None else self.designsize
        sc = self._scaler(self.size)
        self.wd = [sc(x) for x in wd]
        self.ht = [sc(x) for x in ht]
        self.dp = [sc(x) for x in dp]
        self.it = [sc(x) for x in it]
        self.fix_wd = [self._fix(x) for x in wd]
        self.chars = {}
        for c in range(bc, ec + 1):
            b = ci[4 * (c - bc):4 * (c - bc) + 4]
            if b[0] == 0:
                continue
            self.chars[c] = (b[0], b[1] >> 4, b[1] & 15, b[2] >> 2, b[2] & 3, b[3])
        self.lk = [tuple(x) for x in lk]
        self.kn = [sc(x) for x in kn]
        self.params = [self._fix(x) for x in prm]

    @staticmethod
    def _fix(b):
        v = int.from_bytes(b, 'big', signed=True)
        return v

    @staticmethod
    def _scaler(z):
        alpha = 16
        while z >= 0o40000000:
            z //= 2
            alpha += alpha
        beta = 256 // alpha
        alpha *= z

        def sc(b):
            a, b1, c, d = b[0], b[1], b[2], b[3]
            sw = (((d * z) // 256 + c * z) // 256 + b1 * z) // beta
            if a == 0:
                return sw
            if a == 255:
                return sw - alpha
            raise ValueError('bad fix_word')
        return sc

    def has(self, c):
        return c in self.chars

    def width(self, c):
        return self.wd[self.chars[c][0]]

    def height(self, c):
        return self.ht[self.chars[c][1]]

    def depth(self, c):
        return self.dp[self.chars[c][2]]

    def italic(self, c):
        return self.it[self.chars[c][3]]

    def _lk_start(self, c):
        ch = self.chars.get(c)
        if ch is None or ch[4] != 1:
            return None
        i = ch[5]
        s = self.lk[i]
        if s[0] > 128:
            i = 256 * s[2] + s[3]
        return i

    def kern(self, a, b):
        """the font kern between a and b, or None"""
        i = self._lk_start(a)
        while i is not None:
            s = self.lk[i]
            if s[1] == b and s[0] <= 128:
                if s[2] >= 128:
                    return self.kn[256 * (s[2] - 128) + s[3]]
                return None
            if s[0] >= 128:
                break
            i += s[0] + 1
        return None

    def lig(self, a, b):
        i = self._lk_start(a)
        while i is not None:
            s = self.lk[i]
            if s[1] == b and s[0] <= 128:
                if s[2] < 128:
                    return s[3]
                return None
            if s[0] >= 128:
                break
            i += s[0] + 1
        return None


# --------------------------------------------------------------------------------------------------------------
# dimensions as TeX prints them

def sp(text):
    """a dimension TeX printed in pt -> its exact sp (TeX prints so that reading back is exact): TeX's own
    round_decimals + rounding, as used when it reads a decimal constant"""
    text = text.strip()
    neg = text.startswith('-')
    if neg:
        text = text[1:]
    if '.' in text:
        ip, fp = text.split('.')
    else:
        ip, fp = text, ''
    ip = int(ip or 0)
    digs = [int(ch) for ch in fp[:17]]
    a = 0
    for dg in reversed(digs):
        a = (a + dg * 131072) // 10
    f = (a + 1) // 2
    v = ip * 65536 + f
    return -v if neg else v


def pt(v):
    """sp -> TeX's printed decimal (print_scaled)"""
    s = '-' if v < 0 else ''
    v = abs(v)
    s += str(v // 65536) + '.'
    v = 10 * (v % 65536) + 5
    delta = 10
    while True:
        if delta > 65536:
            v = v + 0o100000 - 50000
        s += chr(ord('0') + v // 65536)
        v = 10 * (v % 65536)
        delta *= 10
        if v <= delta:
            break
    return s


# --------------------------------------------------------------------------------------------------------------
# the log

class Node(object):
    __slots__ = ('kind', 'w', 'h', 'd', 'shift', 'glue_set', 'glue_order', 'glue_sign', 'children', 'font', 'code',
                 'text', 'stretch', 'stretch_order', 'shrink', 'shrink_order', 'lig', 'sub', 'replace', 'line',
                 'resolved', 'running')

    def __init__(self, kind):
        self.kind = kind
        self.children = []
        self.w = self.h = self.d = self.shift = 0
        self.glue_set = 0.0
        self.glue_sign = 0
        self.glue_order = 0
        self.font = None
        self.code = None
        self.text = None
        self.lig = None
        self.sub = None
        self.replace = 0
        self.resolved = None
        self.running = None

    def __repr__(self):
        if self.kind == 'char':
            return '<char %s %r>' % (self.font, self.code)
        return '<%s w=%s h=%s d=%s>' % (self.kind, pt(self.w), pt(self.h), pt(self.d))


ORDERS = {'': 0, 'fil': 1, 'fill': 2, 'filll': 3}
DIM = r'-?\d+\.\d+'
BOX_RE = re.compile(r'\\([hv])box\((' + DIM + r')\+(' + DIM + r')\)x(' + DIM + r')(.*)$')
RULE_RE = re.compile(r'\\rule\((\*|' + DIM + r')\+(\*|' + DIM + r')\)x(\*|' + DIM + r')$')
GLUE_RE = re.compile(r'\\glue(?:\(\\(\w+)\))?(?: (' + DIM + r'))?(?: plus (' + DIM + r')(fil{0,3})?)?'
                     r'(?: minus (' + DIM + r')(fil{0,3})?)?$')
LEADERS_RE = re.compile(r'\\[cx]?leaders ')


def parse_char(rest):
    """the character after a font identifier, as TeX's print_ASCII wrote it, and an optional ligature note"""
    lig = None
    m = re.match(r'^(.*?) \(ligature (.*)\)$', rest)
    if m and m.group(1):
        rest, lig = m.group(1), m.group(2)
    if rest.startswith('^^') and len(rest) == 4 and all(ch in '0123456789abcdef' for ch in rest[2:]):
        return int(rest[2:], 16), lig
    if rest.startswith('^^') and len(rest) == 3:
        o = ord(rest[2])
        return (o + 64 if o < 64 else o - 64), lig
    if len(rest) == 1:
        return ord(rest), lig
    raise ValueError('cannot read character %r' % rest)


def parse_box_tree(lines, start):
    """lines[start] is the top box of a shipped page; returns (root, next index).  An item's depth is the length of
    its prefix of dots (and a discretionary's '|' for its post-break list); its parent is the last item one level up.
    A discretionary's own lists are kept as its children and never output."""
    root = None
    last = {}
    i = start
    while i < len(lines):
        raw = lines[i]
        if raw.strip() == '':
            break
        m = re.match(r'^([.|]*)(.*)$', raw)
        depth = len(m.group(1))
        if root is not None and depth == 0:
            break
        node = parse_item(m.group(2))
        node.line = i
        if root is None:
            root = node
        else:
            last[depth - 1].children.append(node)
        last[depth] = node
        i += 1
    return root, i


def _p_box(body):
    m = BOX_RE.match(body)
    n = Node(m.group(1) + 'box')
    n.h, n.d, n.w = sp(m.group(2)), sp(m.group(3)), sp(m.group(4))
    rest = m.group(5)
    gm = re.search(r', glue set (- )?(\d+\.\d+)(fil{0,3})', rest)
    if gm:
        n.glue_sign = -1 if gm.group(1) else 1
        n.glue_set = float(gm.group(2))
        n.glue_order = ORDERS[gm.group(3)]
    sm = re.search(r', shifted (' + DIM + ')', rest)
    if sm:
        n.shift = sp(sm.group(1))
    return n


def _p_rule(body):
    m = RULE_RE.match(body)
    n = Node('rule')
    n.running = tuple(g == '*' for g in m.groups())
    n.h = 0 if m.group(1) == '*' else sp(m.group(1))
    n.d = 0 if m.group(2) == '*' else sp(m.group(2))
    n.w = 0 if m.group(3) == '*' else sp(m.group(3))
    return n


def _p_glue(body):
    m = GLUE_RE.match(body)
    if not m:
        raise ValueError('glue? ' + body)
    n = Node('glue')
    n.text = m.group(1)
    n.w = sp(m.group(2)) if m.group(2) else 0
    n.stretch = sp(m.group(3)) if m.group(3) else 0
    n.stretch_order = ORDERS[m.group(4) or '']
    n.shrink = sp(m.group(5)) if m.group(5) else 0
    n.shrink_order = ORDERS[m.group(6) or '']
    return n


def _p_leaders(body):
    raise ValueError('leaders not handled: ' + body)


def _p_kern(body):
    n = Node('kern')
    rest = body[5:]
    n.text = 'font' if not rest.startswith(' ') else 'explicit'
    rest = rest.strip()
    if rest.startswith('('):     # \kern(for accent)
        n.text = 'accent'
        rest = rest[rest.index(')') + 1:].strip()
    n.w = sp(rest)
    return n


def _p_math(body):
    n = Node('math')
    n.text = 'on' if body.startswith('\\mathon') else 'off'
    sm = re.search(r'surrounded (' + DIM + ')', body)
    n.w = sp(sm.group(1)) if sm else 0
    return n


def _p_colorstack(body):
    n = Node('colorstack')
    m = re.match(r'\\pdfcolorstack (\d+) (set|push|pop|current)(?: \{(.*)\})?$', body)
    n.text = (int(m.group(1)), m.group(2), m.group(3))
    return n


def _p_special(body):
    n = Node('special')
    n.text = body[len('\\special{'):-1]
    return n


def _p_disc(body):
    n = Node('disc')
    m = re.search(r'replacing (\d+)', body)
    n.replace = int(m.group(1)) if m else 0
    return n


def _p_ignore(body):
    n = Node('ignore')
    n.text = body
    return n


def _p_char(body):
    m = re.match(r'^\\(\S+) (.*)$', body)
    if not m:
        raise ValueError('cannot read log item: ' + body)
    n = Node('char')
    n.font = m.group(1)
    n.code, n.lig = parse_char(m.group(2))
    return n


def _starts(*prefixes):
    return lambda body: body.startswith(prefixes)


#: a listing's item kinds, tried in order; the first whose test holds reads the item. A character is the rest
ITEMS = ((lambda body: BOX_RE.match(body), _p_box), (lambda body: RULE_RE.match(body), _p_rule),
         (_starts('\\glue'), _p_glue), (lambda body: LEADERS_RE.match(body), _p_leaders),
         (_starts('\\kern'), _p_kern), (_starts('\\penalty'), lambda body: Node('penalty')),
         (_starts('\\mathon', '\\mathoff'), _p_math), (_starts('\\pdfcolorstack'), _p_colorstack),
         (_starts('\\special'), _p_special), (_starts('\\discretionary'), _p_disc),
         (_starts('\\mark', '\\write', '\\insert', '\\vadjust', '\\openout', '\\closeout'), _p_ignore))


def parse_item(body):
    for test, read in ITEMS:
        if test(body):
            return read(body)
    return _p_char(body)


def read_log(path):
    """-> (fonts, pages): fonts maps a font identifier to [(tfm name, size sp)] -- more than one where TeX gave
    several fonts the same identifier --, pages a list of (root box, page width sp, page height sp)"""
    text = _read(path).decode('latin-1')
    lines = text.split('\n')
    loaded = []         # (identifier, tfm name, size) in order of loading
    for i, l in enumerate(lines):
        m = re.match(r"LaTeX Font Info:\s+External font `(\S+?)(?: at ?(" + DIM + r")pt| scaled (\d+))?' loaded as",
                     l)
        if m:
            nm = re.match(r'\(Font\)\s+(\S+)\s+on input line', lines[i + 1])
            size = sp(m.group(2)) if m.group(2) else None
            loaded.append((nm.group(1) if nm else None, m.group(1), size))
    roots = []
    i = 0
    while i < len(lines):
        if lines[i].startswith('Completed box being shipped out'):
            root, i = parse_box_tree(lines, i + 1)
            roots.append(root)
        else:
            i += 1
    return loaded, roots


# --------------------------------------------------------------------------------------------------------------
# which font a character was set in
#
# TeX names a font in the log by the control sequence that last loaded it.  The scan judge's documents give each
# TFM its own name (\inkf@<tfm>), and texpage's printer does the same, so an identifier names one font.  A log in
# which one identifier names several fonts is refused (resolve_fonts): this module does not guess.

class FontRef(object):
    """one loaded font: TFM name and size in sp"""
    _cache = {}

    def __init__(self, name, size):
        self.name, self.size = name, size
        self.tfm = TFM(name, size)
        self.cls = font_class(name)
        self.pt = int(round(size / 65536.0))

    @classmethod
    def get(cls, name, size):
        k = (name, size)
        if k not in cls._cache:
            cls._cache[k] = FontRef(name, size)
        return cls._cache[k]

    def __repr__(self):
        return '%s@%s' % (self.name, pt(self.size))


def font_class(name):
    for pre, c in (('cmmi', 'mi'), ('cmsy', 'sy'), ('cmex', 'ex'), ('msam', 'ams'), ('msbm', 'ams'),
                   ('rsfs', 'ams'), ('eu', 'ams'), ('cmr', 'rm'), ('cmbx', 'rm'), ('ec', 'text'), ('tc', 'text')):
        if name.startswith(pre):
            return c
    return 'text'


def font_table(loaded):
    """identifier -> [FontRef]: the fonts TeX printed under that identifier"""
    table = {}
    names = []
    for ident, name, size in loaded:
        if name not in names:
            names.append(name)
    inkf = []
    for name in names:
        t = TFM(name)
        inkf.append(FontRef.get(name, t.designsize))
    table['inkf'] = inkf
    for ident, name, size in loaded:
        if ident is None:
            continue
        t = TFM(name)
        sz = size if size is not None else t.designsize
        table[ident] = [FontRef.get(name, sz)]
    return table


def preloaded(ident):
    """a font the format loaded (no `External font' line): OT1/cmr/m/n/<size> is cmr<size>"""
    m = re.match(r'^inkf@([A-Za-z0-9_-]+)$', ident)       # \font\inkf@<name>=<name>: at its design size
    if m:
        t = TFM(m.group(1))
        return [FontRef.get(m.group(1), t.designsize)]
    m = re.match(r'^OT1/cmr/m/n/(\d+)$', ident)
    if m:
        nm = 'cmr' + m.group(1)
        t = TFM(nm)
        return [FontRef.get(nm, t.designsize)]
    raise ValueError('unknown font identifier \\' + ident)


def resolve_fonts(root, table):
    """give every character node its FontRef (node.resolved): the one font its identifier names"""
    todo = [root]
    while todo:
        n = todo.pop()
        if n.kind in ('hbox', 'vbox'):
            todo.extend(n.children)
        elif n.kind == 'char':
            fl = table.get(n.font)
            if fl is None:
                fl = table[n.font] = preloaded(n.font)
            if len(fl) != 1:
                raise ValueError('\\%s names %d fonts in this log: no font is guessed' % (n.font, len(fl)))
            if not fl[0].tfm.has(n.code):
                raise ValueError('%s has no character %d' % (fl[0], n.code))
            n.resolved = fl[0]


def glue_width(g, box):
    """a glue's width in a set box (TeX's hlist_out/vlist_out: the stretch or shrink of the box's order times its
    glue set ratio, rounded)"""
    w = g.w
    if box.glue_sign > 0 and g.stretch_order == box.glue_order:
        w += int(round(box.glue_set * g.stretch))
    elif box.glue_sign < 0 and g.shrink_order == box.glue_order:
        w -= int(round(box.glue_set * g.shrink))
    return w


def layout(root):
    """-> list of ops in output order: ('char', FontRef, code, h, v), ('rule', h, v_bottom, width, height),
    ('color', stack, op, text)"""
    ops = []
    if root.kind == 'hbox':
        _hlist(root, 0, root.h, ops)
    else:
        _vlist(root, 0, 0, ops)
    return ops


def _glue_set_out(box):
    """TeX's hlist_out accumulates the glue stretched so far and rounds the running total (cur_g), so that
    rounding errors do not add up"""
    return [0.0, 0]     # cur_glue, cur_g


def _gw(g, box, acc):
    w = g.w
    if box.glue_sign > 0:
        if g.stretch_order == box.glue_order:
            acc[0] += g.stretch
            new = _tex_round(box.glue_set * acc[0])
            w += new - acc[1]
            acc[1] = new
    elif box.glue_sign < 0:
        if g.shrink_order == box.glue_order:
            acc[0] -= g.shrink
            new = _tex_round(box.glue_set * acc[0])
            w += new - acc[1]
            acc[1] = new
    return w


def _f32(r):
    return struct.unpack('f', struct.pack('f', r))[0]


GLUE_RATIO = float


def _tex_round(x):
    return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))


def exact_glue_set(box):
    """the glue set ratio TeX computed (hpack), from the box's width and its contents' natural width; the printed
    ratio has five decimals only"""
    if not box.glue_sign:
        return
    nat, tot = 0, 0
    for n in box.children:
        k = n.kind
        if k == 'char':
            nat += n.resolved.tfm.width(n.code)
        elif k in ('hbox', 'vbox', 'rule', 'kern', 'math'):
            nat += n.w
        elif k == 'glue':
            nat += n.w
            if box.glue_sign > 0 and n.stretch_order == box.glue_order:
                tot += n.stretch
            elif box.glue_sign < 0 and n.shrink_order == box.glue_order:
                tot += n.shrink
    if tot:
        r = (box.w - nat) / float(tot) if box.glue_sign > 0 else (nat - box.w) / float(tot)
        if box.glue_sign < 0 and box.glue_order == 0 and r > 1.0:
            r = 1.0
        if abs(r - box.glue_set) < 0.0001 + 1e-5 * abs(r):
            box.glue_set = GLUE_RATIO(r)


class _Pen(object):
    """where a list is being set: the reference point, the box's glue set state, the operations so far"""
    __slots__ = ('h', 'v', 'box', 'acc', 'ops')

    def __init__(self, h, v, box, ops):
        self.h, self.v, self.box, self.acc, self.ops = h, v, box, _glue_set_out(box), ops


def _h_char(n, p):
    p.ops.append(('char', n.resolved, n.code, p.h, p.v))
    p.h += n.resolved.tfm.width(n.code)


def _h_hbox(n, p):
    if n.children:
        _hlist(n, p.h, p.v + n.shift, p.ops)
    p.h += n.w


def _h_vbox(n, p):
    if n.children:
        _vlist(n, p.h, p.v + n.shift - n.h, p.ops)
    p.h += n.w


def _h_rule(n, p):
    rh = p.box.h if n.running[0] else n.h
    rd = p.box.d if n.running[1] else n.d
    if n.w > 0 and rh + rd > 0:
        p.ops.append(('rule', p.h, p.v + rd, n.w, rh + rd))
    p.h += n.w


def _h_glue(n, p): p.h += _gw(n, p.box, p.acc)
def _h_move(n, p): p.h += n.w
def _color(n, p): p.ops.append(('color',) + n.text)
def _skip(n, p): pass


def _v_hbox(n, p):
    p.v += n.h
    if n.children:
        _hlist(n, p.h + n.shift, p.v, p.ops)
    p.v += n.d


def _v_vbox(n, p):
    if n.children:
        _vlist(n, p.h + n.shift, p.v, p.ops)
    p.v += n.h + n.d


def _v_rule(n, p):
    rw = p.box.w if n.running[2] else n.w
    p.v += n.h + n.d
    if rw > 0 and n.h + n.d > 0:
        p.ops.append(('rule', p.h, p.v, rw, n.h + n.d))


def _v_glue(n, p): p.v += _gw(n, p.box, p.acc)
def _v_kern(n, p): p.v += n.w


HLIST = {'char': _h_char, 'hbox': _h_hbox, 'vbox': _h_vbox, 'rule': _h_rule, 'glue': _h_glue, 'kern': _h_move,
         'math': _h_move, 'colorstack': _color, 'penalty': _skip, 'disc': _skip, 'special': _skip, 'ignore': _skip}
VLIST = {'hbox': _v_hbox, 'vbox': _v_vbox, 'rule': _v_rule, 'glue': _v_glue, 'kern': _v_kern, 'colorstack': _color,
         'penalty': _skip, 'special': _skip, 'ignore': _skip}


def _set_list(box, pen, table):
    for n in box.children:
        f = table.get(n.kind)
        if f is None:
            raise ValueError(n.kind)
        f(n, pen)


def _hlist(box, h, v, ops):
    exact_glue_set(box)
    _set_list(box, _Pen(h, v, box, ops), HLIST)


def _vlist(box, h, top, ops):
    _set_list(box, _Pen(h, top, box, ops), VLIST)


def page_size(root, roots):
    """the page's size in sp: the papersize special in its box (the probe page, which has none, takes the last
    page's, as \\pdfpagewidth/height were left by then)"""
    def find(n):
        if n.kind == 'special' and n.text.startswith('papersize='):
            return n.text
        for c in n.children:
            r = find(c)
            if r:
                return r
        return None
    s = find(root)
    if s is None:
        for r in reversed(roots):
            s = find(r)
            if s:
                break
    w, h = s[len('papersize='):].split(',')
    return sp(w.replace('pt', '')), sp(h.replace('pt', ''))


# --------------------------------------------------------------------------------------------------------------
# fonts for the PDF: pdftex.map, encodings, Type 1 programs, glyph names -> Unicode

_MAP = {}
_MAPTEXT = None


def map_entry(tfm):
    """pdftex.map's first line for this TFM -> (PostScript name, encoding file or None, font file), or None.
    Only the lines of the fonts a document uses are read: the map has ~46000 (0.25 s to read every one)"""
    global _MAPTEXT
    if tfm not in _MAP:
        if _MAPTEXT is None:
            _MAPTEXT = _read(kpse('pdftex.map')).decode('latin-1')
        m = re.search(r'^[ \t]*' + re.escape(tfm) + r'(?=[ \t]|$)(.*)$', _MAPTEXT, re.M)
        _MAP[tfm] = _map_line(tfm, m.group(1)) if m else None
    return _MAP[tfm]


def _map_line(tfm, rest):
    toks = re.findall(r'"[^"]*"|<<?\[?\S+|\S+', rest)
    ps = None
    enc = ff = None
    for t in toks:
        if t.startswith('"'):
            continue
        if t.startswith('<'):
            nm = t.lstrip('<[')
            if nm.endswith('.enc'):
                enc = nm
            else:
                ff = nm
        elif ps is None:
            ps = t
    return (ps or tfm, enc, ff)


def read_enc(name):
    text = _read(kpse(name)).decode('latin-1')
    text = re.sub(r'%[^\n]*', '', text)
    body = text[text.index('[') + 1:text.rindex(']')]
    names = re.findall(r'/([^\s/\[\]]+)', body)
    return names[:256]


class Type1(object):
    """a .pfb: its three segments, built-in encoding, FontBBox and a few Private/FontInfo values"""

    def __init__(self, path):
        d = _read(path)
        segs = []
        i = 0
        while i < len(d) and d[i] == 0x80 and d[i + 1] in (1, 2):
            n = int.from_bytes(d[i + 2:i + 6], 'little')
            segs.append((d[i + 1], d[i + 6:i + 6 + n]))
            i += 6 + n
        clear = b''.join(s for t, s in segs if t == 1)
        k = clear.find(b'eexec')
        self.part1 = clear[:k + 5] + b'\r' if k >= 0 else clear
        rest = clear[k + 5:].lstrip(b'\r\n') if k >= 0 else b''
        self.part2 = b''.join(s for t, s in segs if t == 2)
        # what follows the binary segment: the 512 zeros and cleartomark
        tail = b''
        seen2 = False
        for t, s in segs:
            if t == 2:
                seen2 = True
            elif seen2:
                tail += s
        self.part3 = tail
        txt = self.part1.decode('latin-1')
        m = re.search(r'/FontBBox\s*[\[{]\s*([-\d.\s]+)[\]}]', txt)
        self.bbox = [int(round(float(x))) for x in m.group(1).split()] if m else [0, 0, 1000, 1000]
        self.encoding = {}
        if '/Encoding StandardEncoding' not in txt:
            for m in re.finditer(r'dup\s+(\d+)\s*/(\S+)\s+put', txt):
                self.encoding[int(m.group(1))] = m.group(2)
        m = re.search(r'/ItalicAngle\s+(-?[\d.]+)', txt)
        self.italic = float(m.group(1)) if m else 0.0
        m = re.search(r'/FontName\s*/(\S+)', txt)
        self.fontname = m.group(1) if m else None
        self.stemv = None
        try:
            priv = decrypt_eexec(self.part2)
            m = re.search(rb'/StdVW\s*\[\s*([\d.]+)', priv)
            if m:
                self.stemv = int(round(float(m.group(1))))
        except Exception:
            pass


def decrypt_eexec(data, r=55665):
    out = bytearray()
    for c in data:
        out.append(c ^ (r >> 8))
        r = ((c + r) * 52845 + 22719) & 0xFFFF
    return bytes(out[4:])


_G2U = None


def glyph_unicode(name, tfm=None):
    global _G2U
    if _G2U is None:
        _G2U = {}
        p = kpse('glyphtounicode.tex')
        if p:
            for m in re.finditer(r'\\pdfglyphtounicode\{([^}]*)\}\{([^}]*)\}',
                                 _read(p).decode('latin-1')):
                _G2U[m.group(1)] = m.group(2).split()
    if tfm and 'tfm:%s/%s' % (tfm, name) in _G2U:
        return _G2U['tfm:%s/%s' % (tfm, name)]
    if name in _G2U:
        return _G2U[name]
    if '.' in name.strip('.'):
        return glyph_unicode(name.split('.')[0], tfm)
    m = re.match(r'^uni((?:[0-9A-F]{4})+)$', name)
    if m:
        h = m.group(1)
        return [h[i:i + 4] for i in range(0, len(h), 4)]
    m = re.match(r'^u([0-9A-F]{4,6})$', name)
    if m:
        return [m.group(1)]
    return None


# --------------------------------------------------------------------------------------------------------------
# numbers as the reference writes them

def fmt(v, digits=3):
    """a decimal with at most `digits` places, trailing zeros and point dropped (`v` an exact value)"""
    from fractions import Fraction
    q = Fraction(v) * 10 ** digits
    n = int(q.numerator * 2 + q.denominator) // (2 * q.denominator) if q >= 0 else \
        -(int(-q.numerator * 2 + q.denominator) // (2 * q.denominator))
    s = '-' if n < 0 else ''
    n = abs(n)
    ip, fp = divmod(n, 10 ** digits)
    fs = str(fp).rjust(digits, '0').rstrip('0')
    return s + str(ip) + ('.' + fs if fs else '')


def pdf_string(codes):
    out = []
    for c in codes:
        if 33 <= c <= 126 and c not in (40, 41, 92):
            out.append(chr(c))
        else:
            out.append('\\%03o' % c)
    return '(' + ''.join(out) + ')'


# --------------------------------------------------------------------------------------------------------------
# page content

from fractions import Fraction

BP_PER_SP = Fraction(7200, 7227) / 65536
SP_PER_BP = 1 / BP_PER_SP
# fitted on every /Widths entry of the five reference PDFs (1479 of 1479 within (65781.8157, 65781.8302));
# the exact 7227/7200*65536 = 65781.76 gets 1472
WIDTH_SP_PER_BP = Fraction('65781.823')


def _ceil(q):
    return -((-q.numerator) // q.denominator)


def _floor(q):
    return q.numerator // q.denominator


# every vertical position (text and rules) is 2 sp higher than page height - v: fitted (NOTES.md, 'Td'), not
# explained
Y_OFF = 2


def bp_milli(v_sp):
    """sp -> bp in thousandths, rounded (the 3 decimal digits the reference writes)"""
    q = v_sp * BP_PER_SP * 1000
    return int((q * 2 + 1) // 2)


class PdfFont(object):
    """one font resource of the PDF: a TFM at a size"""

    def __init__(self, ref, num):
        self.ref = ref
        self.num = num
        self.name = 'F%d' % num
        ps, enc, ff = map_entry(ref.name) or (ref.name.upper(), None, None)
        self.ps, self.enc, self.ff = ps, enc, ff
        # size in bp, 4 decimals, as Tf gets it
        self.size_tf = fmt(Fraction(ref.size) * BP_PER_SP, 4)
        self.size_bp = Fraction(self.size_tf)
        self.used = set()
        self.widths = {}
        # /Widths: the TFM width over the Tf size, with sp -> bp at WIDTH_SP_PER_BP (NOTES.md, 'Widths')
        for c in ref.tfm.chars:
            self.widths[c] = Fraction(fmt(Fraction(ref.tfm.width(c) * 1000) / (self.size_bp * WIDTH_SP_PER_BP), 1))
        self.unit = self.size_bp * WIDTH_SP_PER_BP / 1000
        self.adv = {}
        for c, w in self.widths.items():
            tw = ref.tfm.width(c)
            self.adv[c] = tw + int(w * self.unit - tw)


class Tracker(object):
    """where the reference's writer believes the viewer's text position is, in sp, and the TJ number it writes
    before the next character (NOTES.md, 'Text positioning'):

    - at a Td the position is the new line origin, the printed value in whole sp rounded up;
    - a character advances it by its TeX width plus its PDF width error, (/Widths x Tf size, in sp at
      WIDTH_SP_PER_BP) - TeX width, truncated toward zero to whole sp;
    - before a character at TeX position h, n = round((position - h) / u) with u = Tf size / 1000 in sp at
      WIDTH_SP_PER_BP; if n is not 0 it is written and the position becomes h + trunc(position - h - n u)."""

    def __init__(self):
        self.pos = None

    def start(self, x_sp):
        self.pos = x_sp

    def adjust(self, f, h):
        u = f.unit
        q = (self.pos - h) / u
        k = int((2 * q.numerator + q.denominator) // (2 * q.denominator))      # round half up
        if k:
            self.pos = h + int(self.pos - h - k * u)
        return k

    def advance(self, f, code):
        self.pos += f.adv[code]


def page_content(ops, height, fonts, fontnum, tracker=Tracker):
    """the content stream of one page"""
    out = []
    buf = []                    # the text operators of the current output line
    tj = None                   # the open TJ array: list of int (adjustment) or list of codes (a string)
    state = dict(text=False, font=None, lx=0, ly=0, ox=0, v=None)
    tr = tracker()

    def close_tj():
        nonlocal tj
        if tj is not None:
            parts = []
            for it in tj:
                parts.append(str(it) if isinstance(it, int) else pdf_string(it))
            buf.append(' [' + ''.join(parts) + ']TJ')
            tj = None

    def flush():
        nonlocal buf
        close_tj()
        if buf:
            out.append(''.join(buf).lstrip())
            buf = []

    for op in ops:
        kind = op[0]
        if kind == 'color':
            flush()
            if op[2] == 'set':
                out.append(op[3])
            state['font'] = None
        elif kind == 'rule':
            flush()
            if state['text']:
                out.append('ET')
                state['text'] = False
            _, h, vb, w, ht = op
            out.append(rule_ops(h, vb - Y_OFF, w, ht, height))
        elif kind == 'char':
            _, ref, code, h, v = op
            f = fonts.get(ref)
            if f is None:
                f = fonts[ref] = PdfFont(ref, fontnum(ref))
            f.used.add(code)
            if not state['text']:
                flush()
                out.append('BT')
                state.update(text=True, font=None, lx=0, ly=0, ox=0, v=None)
            if f is not state['font']:
                close_tj()
                buf.append('/%s %s Tf' % (f.name, f.size_tf))
                state['font'] = f
            if v != state['v']:
                close_tj()
                # x: relative to the line origin as the writer keeps it, the printed value in whole sp rounded up;
                # y: the absolute position rounded, minus the absolute position of the last line (NOTES.md, 'Td')
                dx = bp_milli(h - state['ox'])
                dy = bp_milli(height - v + Y_OFF) - state['ly']
                buf.append(' %s %s Td' % (fmt(Fraction(dx, 1000)), fmt(Fraction(dy, 1000))))
                state['lx'] += dx
                state['ly'] += dy
                state.update(ox=_ceil(Fraction(state['lx'], 1000) * SP_PER_BP), v=v)
                tr.start(state['ox'])
                k = 0
            else:
                k = tr.adjust(f, h)
            if tj is None:
                tj = []
            if k:
                tj.append(k)
            if not tj or isinstance(tj[-1], int):
                tj.append([])
            tj[-1].append(code)
            tr.advance(f, code)
    flush()
    if state['text']:
        out.append('ET')
    return '\n'.join(out) + '\n'


def rule_ops(h, vb, w, ht, height):
    """a rule as the reference draws it: a stroked line along its longer middle (see NOTES.md, 'Rules')"""
    x = Fraction(bp_milli(h), 1000)
    y = Fraction(bp_milli(height - vb), 1000)
    wb = Fraction(bp_milli(w), 1000)
    hb = Fraction(bp_milli(ht), 1000)
    if wb >= hb:
        return 'q\n1 0 0 1 %s %s cm\n[]0 d 0 J %s w 0 0 m %s 0 l S\nQ' % (
            fmt(x), fmt(y + hb / 2), fmt(hb), fmt(wb))
    return 'q\n1 0 0 1 %s %s cm\n[]0 d 0 J %s w 0 0 m 0 %s l S\nQ' % (
        fmt(x + wb / 2), fmt(y), fmt(wb), fmt(hb))


# --------------------------------------------------------------------------------------------------------------
# the file

class Page(object):
    def __init__(self, root, width, height):
        self.root, self.width, self.height = root, width, height
        self.ops = layout(root)


def parse(log_path):
    """the log's shipped pages, fonts resolved and laid out: the `pages` write() takes"""
    loaded, roots = read_log(log_path)
    table = font_table(loaded)
    pages = []
    for root in roots:
        resolve_fonts(root, table)
        w, h = page_size(root, roots)
        pages.append(Page(root, w, h))
    return pages


def to_unicode_cmap(tfm, encname, names):
    """the ToUnicode CMap the reference writes for a font: every code of the encoding whose glyph name has a
    Unicode value, consecutive codes with consecutive single code points as bfrange (NOTES.md, 'ToUnicode')"""
    m = {}
    for c in range(256):
        nm = names.get(c)
        if nm and nm != '.notdef':
            u = glyph_unicode(nm, tfm)
            if u:
                m[c] = u
    ranges, chars = [], []
    codes = sorted(m)
    i = 0
    while i < len(codes):
        j = i
        if len(m[codes[i]]) == 1:
            while (j + 1 < len(codes) and codes[j + 1] == codes[j] + 1 and len(m[codes[j + 1]]) == 1
                   and int(m[codes[j + 1]][0], 16) == int(m[codes[j]][0], 16) + 1):
                j += 1
        if j > i:
            ranges.append('<%02X> <%02X> <%s>' % (codes[i], codes[j], m[codes[i]][0]))
        else:
            chars.append('<%02X> <%s>' % (codes[i], ''.join(m[codes[i]])))
        i = j + 1
    tag = 'TeX-%s-%s-0' % (tfm, encname)
    lines = ['%!PS-Adobe-3.0 Resource-CMap', '%%DocumentNeededResources: ProcSet (CIDInit)',
             '%%IncludeResource: ProcSet (CIDInit)', '%%%%BeginResource: CMap (%s)' % tag,
             '%%%%Title: (%s TeX %s-%s 0)' % (tag, tfm, encname), '%%Version: 1.000',
             '%%EndComments', '/CIDInit /ProcSet findresource begin', '12 dict begin', 'begincmap',
             '/CIDSystemInfo', '<< /Registry (TeX)', '/Ordering (%s-%s)' % (tfm, encname), '/Supplement 0', '>> def',
             '/CMapName /%s def' % tag, '/CMapType 2 def', '1 begincodespacerange', '<00> <FF>',
             'endcodespacerange']
    for kind, items in (('bfrange', ranges), ('bfchar', chars)):
        for k in range(0, len(items), 100):
            chunk = items[k:k + 100]
            lines.append('%d begin%s' % (len(chunk), kind))
            lines.extend(chunk)
            lines.append('end%s' % kind)
    lines += ['endcmap', 'CMapName currentdict /CMap defineresource pop', 'end', 'end', '%%EndResource', '%%EOF']
    return ('\n'.join(lines) + '\n').encode('latin-1')


def differences(codes, names):
    """an /Encoding /Differences array for the codes used: runs of consecutive codes share one number"""
    out = []
    prev = None
    for c in sorted(codes):
        if prev is None or c != prev + 1:
            out.append(str(c))
        out.append('/' + names.get(c, '.notdef'))
        prev = c
    return ' '.join(out)


class Writer(object):
    def __init__(self):
        self.objs = [None]

    def reserve(self):
        self.objs.append(None)
        return len(self.objs) - 1

    def put(self, num, data):
        self.objs[num] = data if isinstance(data, bytes) else data.encode('latin-1')

    def add(self, data):
        n = self.reserve()
        self.put(n, data)
        return n

    def stream(self, dict_body, data, compress=True, num=None):
        if compress:
            data = zlib.compress(data, 9)
            dict_body += ' /Filter /FlateDecode'
        body = ('<< %s /Length %d >>\nstream\n' % (dict_body, len(data))).encode('latin-1') + data + b'\nendstream'
        if num is None:
            return self.add(body)
        self.put(num, body)
        return num

    def output(self, path, root):
        out = bytearray(b'%PDF-1.5\n%\xd0\xd4\xc5\xd8\n')
        offs = [0] * len(self.objs)
        for i in range(1, len(self.objs)):
            offs[i] = len(out)
            out += b'%d 0 obj\n' % i + self.objs[i] + b'\nendobj\n'
        x = len(out)
        out += b'xref\n0 %d\n0000000000 65535 f \n' % len(self.objs)
        for i in range(1, len(self.objs)):
            out += b'%010d 00000 n \n' % offs[i]
        out += b'trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(self.objs), root, x)
        with open(path, 'wb') as fh:
            fh.write(out)


def write(pages, path):
    """write `pages` (from parse()) as a PDF at `path`"""
    W = Writer()
    fonts = {}
    nums = {}

    def fontnum(ref):
        nums.setdefault(ref, len(nums) + 1)
        return nums[ref]

    pages_num = W.reserve()
    page_objs = []
    for pg in pages:
        content = page_content(pg.ops, pg.height, fonts, fontnum)
        used = sorted(set(op[1] for op in pg.ops if op[0] == 'char'), key=lambda r: fonts[r].num)
        cnum = W.stream('', content.encode('latin-1'))
        page_objs.append((W.reserve(), cnum, pg, used))
    order = sorted(fonts.values(), key=lambda f: f.num)
    font_obj = dict((f.ref, W.reserve()) for f in order)
    # one FontDescriptor and one font program per Type 1 file, shared by every TFM mapped to it
    by_file = {}
    for f in order:
        by_file.setdefault(f.ff, []).append(f)
    desc = {}
    for ff, group in by_file.items():
        t1 = Type1(kpse(ff))
        ffnum = W.stream('/Length1 %d /Length2 %d /Length3 %d' % (len(t1.part1), len(t1.part2), len(t1.part3)),
                         t1.part1 + t1.part2 + t1.part3)
        last = group[-1].ref.tfm
        tfm = TFM(last.name)                      # at its design size

        def per_mille(v):
            q = Fraction(v * 1000, tfm.designsize)
            return int((2 * q.numerator + q.denominator) // (2 * q.denominator)) if q >= 0 else \
                -int((-2 * q.numerator + q.denominator) // (2 * q.denominator))
        asc = per_mille(tfm.height(104)) if tfm.has(104) else 0
        cap = per_mille(tfm.height(72)) if tfm.has(72) else 0
        dsc = -per_mille(tfm.depth(121)) if tfm.has(121) else 0
        xh = per_mille(tfm.params[4] * tfm.designsize // (1 << 20)) if len(tfm.params) > 4 else 0
        glyphs = set()
        for f in group:
            nm = dict(enumerate(read_enc(f.enc))) if f.enc else t1.encoding
            f.names = nm
            glyphs.update(nm.get(c, '.notdef') for c in f.used)
        charset = ''.join('/' + g for g in sorted(glyphs))
        desc[ff] = (t1, W.add('<< /Type /FontDescriptor /FontName /%s /Flags 4 /FontBBox [%s] /Ascent %d /CapHeight %d '
                              '/Descent %d /ItalicAngle %d /StemV %d /XHeight %d /CharSet (%s) /FontFile %d 0 R >>'
                              % (group[0].ps, ' '.join(str(b) for b in t1.bbox), asc, cap, dsc,
                                 int(round(t1.italic)), t1.stemv or 0, xh, charset, ffnum)))
    for f in order:
        t1, fd = desc[f.ff]
        first, last = min(f.used), max(f.used)
        widths = ' '.join(fmt(f.widths.get(c, 0), 1) for c in range(first, last + 1))
        wnum = W.add('[%s]' % widths)
        encname = f.enc[:-4] if f.enc else 'builtin'
        tu = W.stream('', to_unicode_cmap(f.ref.name, encname, f.names))
        extra = ''
        if f.enc:
            extra = ' /Encoding %d 0 R' % W.add('<< /Type /Encoding /Differences [%s] >>' % differences(f.used, f.names))
        W.put(font_obj[f.ref], '<< /Type /Font /Subtype /Type1 /BaseFont /%s /FontDescriptor %d 0 R /FirstChar %d '
                               '/LastChar %d /Widths %d 0 R%s /ToUnicode %d 0 R >>'
              % (f.ps, fd, first, last, wnum, extra, tu))
    kids = []
    for pnum, cnum, pg, used in page_objs:
        res = ' '.join('/%s %d 0 R' % (fonts[r].name, font_obj[r]) for r in used)
        W.put(pnum, '<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] /Contents %d 0 R '
                    '/Resources << /Font << %s >> /ProcSet [/PDF /Text] >> >>'
              % (pages_num, fmt(Fraction(bp_milli(pg.width), 1000)), fmt(Fraction(bp_milli(pg.height), 1000)),
                 cnum, res))
        kids.append('%d 0 R' % pnum)
    W.put(pages_num, '<< /Type /Pages /Count %d /Kids [%s] >>' % (len(kids), ' '.join(kids)))
    root = W.add('<< /Type /Catalog /Pages %d 0 R >>' % pages_num)
    W.output(path, root)


def main(argv):
    if len(argv) != 3:
        sys.stderr.write('usage: pdfwrite.py lines.log out.pdf\n')
        return 2
    pages = parse(argv[1])
    write(pages, argv[2])
    nchar = sum(1 for p in pages for op in p.ops if op[0] == 'char')
    print('pages %d, characters %d, written %s' % (len(pages), nchar, argv[2]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
