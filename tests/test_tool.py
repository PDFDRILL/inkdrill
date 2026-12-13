"""tool.run: a tool that was killed or never started is no tool with nothing to say (2026-12-13: fontforge could not
load a library for 80 seconds, and eight page-columns were judged STATUS OK without the page's own outlines)"""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest import mock

from inkdrill import judge, ownfont, rects, tool

SH = "/bin/sh"


class ToolRun(unittest.TestCase):
    def sh(self, script, **kw):
        return tool.run([SH, "-c", script], capture_output=True, text=True, **kw)

    def test_G1_a_tool_that_ran_keeps_its_exit_code(self):
        self.assertEqual(self.sh("echo a").stdout, "a\n")
        for code in (1, 2, 125, 255):                        # kpsewhich's "no such file" is an answer
            self.assertEqual(self.sh("exit %d" % code).returncode, code)
        with self.assertRaises(subprocess.CalledProcessError):
            self.sh("exit 1", check=True)

    def test_G2_a_killed_tool_raises(self):
        # KILL and TERM: signals that write no core, so the suite leaves nothing in the machine's crash log
        for script, name in (("kill -KILL $$", "SIGKILL"), ("exit 135", "SIGBUS")):    # a wrapper's 128 + 7
            for check in (False, True):
                with self.assertRaisesRegex(tool.ToolDied, "^sh killed by %s$" % name):
                    self.sh(script, check=check)
        self.assertEqual(tool.cause(-7, ""), "killed by SIGBUS")

    def test_G2_a_tool_that_did_not_start_raises(self):
        line = "fontforge: error while loading shared libraries: libwoff2enc.so.1.0.2: cannot open shared object file"
        with self.assertRaisesRegex(tool.ToolDied, "did not start: fontforge: error while loading"):
            self.sh("echo '%s' >&2; exit 127" % line)
        with self.assertRaisesRegex(tool.ToolDied, "did not start: exit 126"):
            tool.run([SH, "-c", "exit 126"])                 # nothing captured
        with self.assertRaisesRegex(tool.ToolDied, "did not start: no"):
            tool.run([SH, "-c", "echo no >&2; exit 127"], capture_output=True)       # bytes

    def test_G3_a_dead_tool_leaves_no_half_file(self):
        with tempfile.TemporaryDirectory(prefix="test-tool-") as d:
            p = os.path.join(d, "half.pfb")
            with self.assertRaises(tool.ToolDied):
                self.sh("echo half > %s; kill -KILL $$" % p, made=(p, os.path.join(d, "never")))
            self.assertFalse(os.path.exists(p))
            self.sh("echo whole > %s; exit 1" % p, made=(p,))
            self.assertTrue(os.path.exists(p))


TOOLS = ("pdflatex", "mutool", "pdftoppm", "pdffonts", "pdfinfo", "pdftotext", "fontforge")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and os.path.exists(judge.INKCMP), "needs " + ", ".join(TOOLS))
class JudgeDeadTool(unittest.TestCase):
    """a page a tool dies on is NOT_JUDGED, with the tool's name; the batch's other pages are judged"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test-judge-dead-")
        d = cls.tmp.name
        with open(os.path.join(d, "page.tex"), "w") as fh:
            fh.write("\\documentclass{article}\\pagestyle{empty}\\begin{document}\\noindent Let $a+b$ be so.\\end{document}")
        subprocess.run(["pdflatex", "-no-shell-escape", "-interaction=nonstopmode", "page.tex"], cwd=d, check=True,
                       capture_output=True)
        cls.pdf = os.path.join(d, "page.pdf")
        w, h = judge.page_size(cls.pdf, 1)
        cs = judge.chars(cls.pdf, 1, 1)[0]
        k = 200 / 72
        box = [min(c[3] for c in cs) * k - 2, min(c[4] for c in cs) * k - 2,
               max(c[5] for c in cs) * k + 2, max(c[6] for c in cs) * k + 2]
        cls.lj = os.path.join(d, "r.lines.json")
        with open(cls.lj, "w") as fh:
            json.dump({"pages": [{"page": 1, "page_width": round(w * k), "page_height": round(h * k), "lines": [
                {"type": "text", "text": "Let \\(a+b\\) be so.", "region": {
                    "top_left_x": int(box[0]), "top_left_y": int(box[1]), "width": int(box[2] - box[0]),
                    "height": int(box[3] - box[1])}}]}]}, fh)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def shim(self, name, body):
        """a folder first in PATH whose `name` is this script"""
        d = tempfile.mkdtemp(prefix="shim-", dir=self.tmp.name)
        with open(os.path.join(d, name), "w") as fh:
            fh.write("#!/bin/sh\n" + body.replace("REAL", shutil.which(name)) + "\n")
        os.chmod(os.path.join(d, name), stat.S_IRWXU)
        return mock.patch.dict(os.environ, PATH=d + os.pathsep + os.environ["PATH"])

    def batch(self, n=1):
        d = tempfile.mkdtemp(prefix="b-", dir=self.tmp.name)
        judge._STEXT.clear()
        st = judge.judge_batch([(self.pdf, 1, self.lj, os.path.join(d, "w%d" % i)) for i in range(n)], route="glyph",
                               bwd=os.path.join(d, "batch"))
        outs = []
        for i in range(n):
            with open(os.path.join(d, "w%d" % i, "judge.out")) as fh:
                outs.append(fh.read())
        return st, outs

    def test_the_page_is_judged_with_live_tools(self):
        st, (out,) = self.batch()
        self.assertIn("JUDGE1 ", out)
        self.assertIn("STATUS OK", out)
        self.assertEqual(st["not_judged"], 0)

    def test_each_dead_tool_gives_the_page_its_name(self):
        for name, body, why in (("pdffonts", "kill -KILL $$", "killed by SIGKILL"),
                                ("mutool", "echo 'x: cannot open shared object file' >&2; exit 127", "did not start"),
                                ("pdflatex", "kill -TERM $$", "killed by SIGTERM")):
            with self.subTest(tool=name), self.shim(name, body):
                st, (out,) = self.batch()
                self.assertRegex(out.splitlines()[-1], "^STATUS NOT_JUDGED %s %s" % (name, why))
                self.assertNotIn("JUDGE1", out)
                self.assertEqual(st["not_judged"], 1)
                self.assertEqual(rects.residual(*rects.counts(out)), ("ERROR", ""))     # eqlists judges it again

    def test_a_tool_that_dies_once_costs_one_page(self):
        flag = os.path.join(self.tmp.name, "died")
        with self.shim("pdfinfo", "[ -e %s ] && exec REAL \"$@\"\n: > %s\nkill -KILL $$" % (flag, flag)):
            st, outs = self.batch(2)
        self.assertEqual(sorted("STATUS OK" in o for o in outs), [False, True], outs)
        self.assertEqual(st["not_judged"], 1)

    def test_a_dead_fontforge_leaves_no_verdict_on_the_font(self):
        # ownfont.same_name_maps kept "fontforge made no file" as <font>.pfb.none, and the next page believed it
        src = subprocess.run(["kpsewhich", "cmr10.pfb"], capture_output=True, text=True).stdout.strip()
        if not src:
            self.skipTest("needs cmr10.pfb")
        cache = tempfile.mkdtemp(prefix="own-", dir=self.tmp.name)
        with self.shim("fontforge", "exit 127"), self.assertRaises(tool.ToolDied):
            ownfont.same_name_maps(["CMR10"], lambda ps: src, cache)
        self.assertEqual(os.listdir(cache), [])
        ownfont.same_name_maps(["CMR10"], lambda ps: src, cache)
        self.assertEqual([f[-9:] for f in os.listdir(cache)], [".pfb.none"])            # TeX's own: the same outlines


if __name__ == "__main__":
    unittest.main()
