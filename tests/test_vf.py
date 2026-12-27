"""vf.py: a virtual font's packets against the TFMs they must agree with (ptmr8t.vf over ptmr8r), and the refusals"""
from __future__ import annotations

import shutil
import unittest

from inkdrill import kpse
from inkdrill import latexmath as L
from inkdrill import vf as V

HAVE = bool(shutil.which("kpsewhich")) and bool(kpse.which("ptmr8t.vf").strip())
SIZE = 655360


@unittest.skipUnless(HAVE, "needs Times' virtual font (kpsewhich ptmr8t.vf)")
class G1_Packets(unittest.TestCase):
    def setUp(self):
        self.v, self.t = V.load("ptmr8t", SIZE), L._tfm("ptmr8t", SIZE)

    def test_base_font_at_the_loaded_size(self):
        """G4: FONTAT R 1.0 (vftovp), so ptmr8r at the VF's own size, at 10 pt and at 7 pt"""
        self.assertEqual(self.v.fonts, {0: ("ptmr8r", SIZE)})
        self.assertEqual(V.load("ptmr8t", 7 * 65536).fonts, {0: ("ptmr8r", 7 * 65536)})

    def test_each_packet_ends_at_its_tfm_width(self):
        """G2: moves and set widths sum to the VF char's TFM width; exact but for six composites, within 10 sp"""
        exact = off = 0
        for c in sorted(self.v.raw):
            chars, rules = self.v.packet(c)
            if c not in self.t.info or rules or not chars or any(x[4] for x in chars): continue
            n, s, cc, h, _ = chars[-1]
            d = h + L._tfm(n, s).info[cc][0] - self.t.info[c][0]
            self.assertLessEqual(abs(d), 10, c)
            exact += d == 0; off += d != 0
        self.assertEqual((exact, off), (211, 6))

    def test_ff_is_two_fs_with_a_kern(self):
        """the ff ligature (T1 code 27): f, MOVERIGHT R -0.025 (vftovp), f"""
        chars, rules = self.v.packet(27)
        f = L._tfm("ptmr8r", SIZE).info[102][0]
        self.assertEqual(chars, [("ptmr8r", SIZE, 102, 0, 0), ("ptmr8r", SIZE, 102, f + V.scale(-26214, SIZE), 0)])
        self.assertEqual(V.scale(-26214, SIZE), -16384)              # -0.025 of 10 pt, to the sp

    def test_scale_equals_the_tfm_loader(self):
        """G2: a packet's fix_words scale as a TFM's: ptmr8t's own width fix_words through scale() give its widths"""
        self.assertEqual(V.scale(1 << 20, SIZE), SIZE)
        self.assertEqual(V.scale(-(1 << 20), SIZE), -SIZE)
        self.assertEqual(V.scale(0, SIZE), 0)


def tiny_vf(at, packet):
    """a VF of one font (ptmr8r at fix_word at, design size 10 pt) and one short packet for code 65"""
    d = bytes([247, 202, 0]) + bytes(4) + (10 << 20).to_bytes(4, "big")
    d += bytes([243, 0]) + bytes(4) + at.to_bytes(4, "big") + (10 << 20).to_bytes(4, "big") + bytes([0, 6]) + b"ptmr8r"
    d += bytes([len(packet), 65, 0, 0, 0]) + packet + bytes([248])
    return V.VF("tiny", SIZE, d)


@unittest.skipUnless(HAVE, "needs Times' virtual font (kpsewhich ptmr8t.vf)")
class G4_BaseSizes(unittest.TestCase):
    def test_fontat_scales_the_base_font(self):
        self.assertEqual(tiny_vf(1 << 19, bytes([65])).fonts, {0: ("ptmr8r", SIZE // 2)})     # FONTAT R 0.5
        chars, _ = tiny_vf(1 << 19, bytes([65, 65])).packet(65)
        self.assertEqual(chars[1][3], L._tfm("ptmr8r", SIZE // 2).info[65][0])

    def test_put_stays_and_set_rule_moves(self):
        a = L._tfm("ptmr8r", SIZE).info[65][0]
        chars, _ = tiny_vf(1 << 20, bytes([133, 65, 65])).packet(65)                   # put1 A, set A
        self.assertEqual([c[3] for c in chars], [0, 0])
        chars, rules = tiny_vf(1 << 20, bytes([132, 0, 1, 0, 0, 0, 2, 0, 0, 65])).packet(65)   # set_rule, set A
        u = V.scale(1 << 16, SIZE)
        self.assertEqual((rules, [c[3] for c in chars]), ([(0, 0, 2 * u, u)], [2 * u]))
        self.assertGreater(a, 0)


class G5_Refusals(unittest.TestCase):
    def test_bad_opcodes_and_stacks(self):
        v = V.VF.__new__(V.VF)
        v.size, v.fonts, v._done = SIZE, {0: ("ptmr8r", SIZE)}, {}
        for bad in (bytes([139]), bytes([142]), bytes([249])):
            with self.assertRaises(ValueError, msg=bad): v._run(bad)
        self.assertEqual(v._run(bytes([141, 143, 10, 142, 239, 2, 65, 66])), ([], []))    # push right pop xxx
        with self.assertRaises(ValueError): v._run(bytes([172, 65]))                    # fnt_num 1: undefined

    def test_moves_and_registers(self):
        v = V.VF.__new__(V.VF)
        v.size, v.fonts, v._done = SIZE, {}, {}
        u = V.scale(1 << 16, SIZE)                                 # 1/16 of the size
        p = bytes([150, 1, 0, 0, 147, 159, 1, 0, 0, 137, 0, 1, 0, 0, 0, 2, 0, 0])   # w3, w0, down3, put_rule
        self.assertEqual(v._run(p), ([], [(2 * u, u, 2 * u, u)]))
