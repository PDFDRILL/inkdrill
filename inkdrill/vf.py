"""vf.py -- a virtual font's packets as base-font chars and rules (ALGORITHM.md "inkdrill/vf.py").

A virtual font (ptmr8t.vf: T1-encoded Times over the raw font ptmr8r) gives each of its codes a short DVI program.
TeX itself sets only the VF's TFM metrics; the driver runs the program. synth.py draws a VF char by running it here.

G1  load(name, size) reads <name>.vf from the TeX tree once per (name, size); size in sp, the size the VF is loaded at
G2  every dimension of a packet is a fix_word of the VF's design size, scaled to size as a TFM's are (§571-572)
G3  VF.packet(code) -> ([(base font name, base size, code, h, v)], [(h, v, w, ht)]): chars at their reference points
    and rules by their lower left corner, v down, both relative to the char's own reference point
G4  a base font's size is fnt_def's scaled size s, a fix_word of the VF's size, scaled like G2 (vftovp's FONTAT R s)
G5  an unknown opcode, a missing font or a down-going stack raises ValueError; specials (xxx) are skipped
"""
from __future__ import annotations

import struct

from . import kpse

_VF = {}


def scale(v, size):
    """store_scaled (§571-572) of a signed fix_word v (units of 2^-20 of the design size) at size sp"""
    z, alpha = size, 16
    while z >= 1 << 23: z //= 2; alpha *= 2
    beta, alpha = 256 // alpha, alpha * z
    a, b, c, d = (v & 0xFFFFFFFF).to_bytes(4, "big")
    sw = (((d * z) // 256 + c * z) // 256 + b * z) // beta
    if a == 0: return sw
    if a == 255: return sw - alpha
    raise ValueError("fix_word out of range: %d" % v)


def _int(d, i, n, signed):
    return int.from_bytes(d[i:i + n], "big", signed=signed)


#: DVI opcodes in a packet with a parameter: base opcode -> (meaning, first opcode, signed)
_RANGES = [("set", 128, False), ("set_rule", 132, None), ("put", 133, False), ("put_rule", 137, None),
           ("right", 143, True), ("w", 147, True), ("x", 152, True), ("down", 157, True), ("y", 161, True),
           ("z", 166, True), ("fnt", 235, False), ("xxx", 239, False)]


def _op(op):
    """(meaning, parameter bytes, signed) for an opcode outside set_char, fnt_num, nop, push and pop"""
    for name, first, signed in _RANGES:
        if name in ("set_rule", "put_rule"):
            if op == first: return name, 0, None
            continue
        has0 = name in ("w", "x", "y", "z")
        if has0 and op == first: return name, 0, signed          # w0 x0 y0 z0: move by the stored value
        lo = first + 1 if has0 else first
        if lo <= op < lo + 4: return name, op - lo + 1, signed
    raise ValueError("opcode %d in a VF packet" % op)


class VF:
    def __init__(self, path, size, data=None):
        """the VF at path (or its bytes, data) loaded at size sp"""
        if data is None:
            with open(path, "rb") as fh: data = fh.read()
        d = data
        if d[0] != 247 or d[1] != 202: raise ValueError("not a VF file: %s" % path)
        i = 3 + d[2]
        self.design = _int(d, i + 4, 4, False); i += 8
        self.size, self.fonts, self.raw = size, {}, {}
        while 243 <= d[i] <= 246:
            k = d[i] - 242
            num = _int(d, i + 1, k, False); i += 1 + k
            s = _int(d, i + 4, 4, False); a, l = d[i + 12], d[i + 13]; i += 14
            self.fonts[num] = (d[i + a:i + a + l].decode("ascii"), scale(s, size)); i += a + l
        while d[i] <= 242:
            if d[i] == 242:
                pl, cc = _int(d, i + 1, 4, False), _int(d, i + 5, 4, False); i += 13
            else:
                pl, cc = d[i], d[i + 1]; i += 5
            self.raw[cc] = d[i:i + pl]; i += pl
        if d[i] != 248: raise ValueError("no postamble in " + path)
        self._done = {}

    def packet(self, code):
        if code not in self._done: self._done[code] = self._run(self.raw[code])
        return self._done[code]

    def _width(self, f, c):
        from . import latexmath as L
        name, size = self.fonts[f]
        return L._tfm(name, size).info[c][0]

    def _run(self, p):
        st = {"h": 0, "v": 0, "w": 0, "x": 0, "y": 0, "z": 0}
        stack, chars, rules, f, i = [], [], [], min(self.fonts) if self.fonts else None, 0
        while i < len(p):
            op = p[i]; i += 1
            if op < 128: c, adv = op, True
            elif 171 <= op <= 234: f = op - 171; continue
            elif op == 138: continue
            elif op == 141: stack.append(dict(st)); continue
            elif op == 142:
                if not stack: raise ValueError("pop of an empty stack in a VF packet")
                st = stack.pop(); continue
            else:
                name, n, signed = _op(op)
                if name in ("set_rule", "put_rule"):
                    a, b = _int(p, i, 4, True), _int(p, i + 4, 4, True); i += 8
                    ht, w = scale(a, self.size), scale(b, self.size)
                    rules.append((st["h"], st["v"], w, ht))
                    if name == "set_rule": st["h"] += w
                    continue
                v = _int(p, i, n, bool(signed)) if n else None; i += n
                if name == "xxx": i += v; continue
                if name == "fnt": f = v; continue
                if name in ("set", "put"): c, adv = v, name == "set"
                else:
                    reg = name if name in ("w", "x", "y", "z") else None
                    if reg and v is not None: st[reg] = scale(v, self.size)
                    amt = st[reg] if reg else scale(v, self.size)
                    st["h" if name in ("right", "w", "x") else "v"] += amt
                    continue
            if f not in self.fonts: raise ValueError("VF packet sets a char in undefined font %r" % f)
            chars.append((self.fonts[f][0], self.fonts[f][1], c, st["h"], st["v"]))
            if adv: st["h"] += self._width(f, c)
        return chars, rules


def load(name, size):
    """the VF <name>.vf at size sp, or None if the TeX tree has no such file"""
    key = (name, size)
    if key not in _VF:
        path = kpse.which(name + ".vf").strip()
        _VF[key] = VF(path, size) if path else None
    return _VF[key]
