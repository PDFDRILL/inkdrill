"""aarender.py -- polygons to anti-aliased coverage, each pixel's covered area (ALGORITHM.md "c/aa/aa.c").

The synthetic pages' renderer: the image is made from the very outlines the truth is taken from, so the two agree by
construction (pdftoppm moves glyphs by up to half a pixel: work/run-files/synth/exp/premise.py). build/libaa.so does
the work through ctypes; the Python loop below is the same algorithm, the fallback where the library is missing, and
the oracle of tests/test_aarender.py.

G1  coverage(polys, w, h) -> list of w*h floats in [0, 1]: the area of each pixel [i,i+1)x[j,j+1) inside the polygons
    (non-zero winding for nested contours; overlapping polygons saturate at 1, their union)
G2  over polygons that do not overlap, the coverage sums to their area (to float rounding)
G3  C and Python agree to 1e-5 per pixel
"""
from __future__ import annotations

import ctypes
import math
import os

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "libaa.so")
_C = None


def _lib():
    global _C
    if _C is None:
        _C = False
        if os.path.exists(_LIB):
            lib = ctypes.CDLL(_LIB)
            lib.aa_coverage.restype = ctypes.c_int
            lib.aa_coverage.argtypes = [ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_int), ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_float)]
            _C = lib
    return _C


def _line(a, w, h, x0, y0, x1, y1):
    """one segment's signed areas into the accumulation rows (w + 1 cells each)"""
    if y0 == y1:
        return
    d0 = 1.0
    if y0 > y1:
        x0, y0, x1, y1, d0 = x1, y1, x0, y0, -1.0
    dxdy = (x1 - x0) / (y1 - y0)
    for y in range(max(0, int(math.floor(y0))), min(h, int(math.ceil(y1)))):
        top, bot = max(float(y), y0), min(y + 1.0, y1)
        xs, xe = x0 + (top - y0) * dxdy, x0 + (bot - y0) * dxdy
        d = (bot - top) * d0
        lo, hi = min(xs, xe), max(xs, xe)
        lof, hic = math.floor(lo), math.ceil(hi)
        li, hii = int(lof), int(hic)
        r = y * (w + 1)
        if hii <= li + 1:
            xm = 0.5 * (xs + xe) - lof
            a[r + li] += d - d * xm
            a[r + li + 1] += d * xm
            continue
        s = 1.0 / (hi - lo)
        f0 = lo - lof
        a0 = 0.5 * s * (1.0 - f0) * (1.0 - f0)
        f1 = hi - hic + 1.0
        am = 0.5 * s * f1 * f1
        a[r + li] += d * a0
        if hii == li + 2:
            a[r + li + 1] += d * (1.0 - a0 - am)
        else:
            a1 = s * (1.5 - f0)
            a[r + li + 1] += d * (a1 - a0)
            for xi in range(li + 2, hii - 1):
                a[r + xi] += d * s
            a2 = a1 + (hii - li - 3) * s
            a[r + hii - 1] += d * (1.0 - a2 - am)
        a[r + hii] += d * am


def _clamp(v, lo, hi): return lo if v < lo else hi if v > hi else v


def coverage_py(polys, w: int, h: int) -> list:
    """G1 in Python: the oracle"""
    a = [0.0] * ((w + 1) * h + 1)
    for p in polys:
        n = len(p)
        for i in range(n):
            (x0, y0), (x1, y1) = p[i], p[(i + 1) % n]
            _line(a, w, h, _clamp(x0, 0, w - 1e-9), _clamp(y0, 0, h), _clamp(x1, 0, w - 1e-9), _clamp(y1, 0, h))
    out = []
    for y in range(h):
        acc, r = 0.0, y * (w + 1)
        for x in range(w):
            acc += a[r + x]
            out.append(min(1.0, abs(acc)))
    return out


def coverage(polys, w: int, h: int):
    """G1: C where built, Python otherwise. Returns a sequence of w*h floats"""
    lib = _lib()
    if not lib:
        return coverage_py(polys, w, h)
    pts = [c for p in polys for q in p for c in q]
    starts, k = [0], 0
    for p in polys:
        k += len(p)
        starts.append(k)
    xy = (ctypes.c_double * max(1, len(pts)))(*pts)
    st = (ctypes.c_int * len(starts))(*starts)
    out = (ctypes.c_float * (w * h))()
    if lib.aa_coverage(xy, st, len(polys), w, h, out) != 0:
        raise MemoryError("aa_coverage failed")
    return out


#: the one noise model of synth1, version 1: print-scan grey (aa_scan in c/aa/aa.c)
SCAN1 = {"model": "printscan1", "paper": 238.0, "ink": 28.0, "sigma": 0.6, "noise": 9.0, "speckle": 0.00005}
_M64 = (1 << 64) - 1


def _rng(s):
    s ^= s >> 12; s ^= (s << 25) & _M64; s ^= s >> 27
    return s, (s * 2685821657736338717) & _M64


def scan_py(cov, w: int, h: int, seed: int, p: dict) -> bytes:
    """aa_scan in Python, the oracle for small pages (float rounding may differ by one grey level at a .5)"""
    paper, ink, sigma, noise, speckle = p["paper"], p["ink"], p["sigma"], p["noise"], p["speckle"]
    a = [paper - c * (paper - ink) for c in cov]
    r = int(math.ceil(3.0 * sigma))
    k = [math.exp(-0.5 * i * i / (sigma * sigma)) if sigma > 0 else 1.0 for i in range(-r, r + 1)]
    ks = sum(k); k = [v / ks for v in k]
    for dx, dy in ((1, 0), (0, 1)) if r else ():
        b = [0.0] * (w * h)
        for y in range(h):
            for x in range(w):
                acc = 0.0
                for i in range(-r, r + 1):
                    xx = min(max(x + i * dx, 0), w - 1); yy = min(max(y + i * dy, 0), h - 1)
                    acc += k[i + r] * a[yy * w + xx]
                b[y * w + x] = acc
        a = b
    s = seed or 0x9E3779B97F4A7C15
    out = bytearray(w * h)
    for i in range(w * h):
        s, x1 = _rng(s); s, x2 = _rng(s); s, x3 = _rng(s)
        u1, u2, u3 = [((x >> 11) + 0.5) / 9007199254740992.0 for x in (x1, x2, x3)]
        v = a[i] + noise * math.sqrt(-2.0 * math.log(u1)) * math.cos(6.283185307179586 * u2)
        if u3 < speckle: v = ink
        out[i] = 0 if v < 0 else 255 if v > 255 else int(v + 0.5)
    return bytes(out)


def scan(cov, w: int, h: int, seed: int, p: dict = SCAN1) -> bytes:
    """the scanned page: C where built, Python otherwise"""
    lib = _lib()
    if not lib:
        return scan_py(cov, w, h, seed, p)
    if not isinstance(cov, ctypes.Array):
        cov = (ctypes.c_float * (w * h))(*cov)
    lib.aa_scan.restype = ctypes.c_int
    lib.aa_scan.argtypes = [ctypes.POINTER(ctypes.c_float), ctypes.c_int, ctypes.c_int, ctypes.c_ulonglong,
                            ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double,
                            ctypes.POINTER(ctypes.c_ubyte)]
    out = (ctypes.c_ubyte * (w * h))()
    if lib.aa_scan(cov, w, h, seed, p["paper"], p["ink"], p["sigma"], p["noise"], p["speckle"], out) != 0:
        raise MemoryError("aa_scan failed")
    return bytes(out)
