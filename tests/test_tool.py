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


class ToolCached(unittest.TestCase):
    """tool.cached: a page's calls kept for its other columns, under the key of everything that makes the answer"""

    PDF = os.path.join(os.path.dirname(__file__), "fixtures", "nonembedded-times.pdf")

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="test-tool-cached-", dir=os.environ.get("TMPDIR"))
        self.addCleanup(shutil.rmtree, self.d)
        pdf = os.path.join(self.d, "page.pdf")
        shutil.copy(self.PDF, pdf)
        self.pdf = pdf
        for k, v in (("DIR", os.path.join(self.d, "cache")), ("ON", True), ("SCRATCH", [os.path.join(self.d, "wd")])):
            p = mock.patch.object(tool, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.calls = []
        real = subprocess.run

        def count(a, *x, **k):
            if a[0] != "ldd":
                self.calls.append(list(a))
            return real(a, *x, **k)
        p = mock.patch.object(tool.subprocess, "run", side_effect=count)
        p.start()
        self.addCleanup(p.stop)

    def render(self, dpi, pdf=None):
        pdf = pdf or self.pdf
        return tool.cached(["pdftoppm", "-r", str(dpi), "-gray", "-f", "1", "-l", "1", "-singlefile", pdf], (pdf,),
                           capture_output=True, check=True).stdout

    def test_a_second_call_is_answered_from_the_cache(self):
        a = self.render(20)
        b = self.render(20)
        self.assertEqual(a, b)
        self.assertEqual(len(self.calls), 1, "the second render ran no pdftoppm")
        self.assertTrue(a.startswith(b"P5"))

    def test_only_the_dpi_differs(self):
        # the coordinator: a column with other options must not get a stale image
        a = self.render(20)
        b = self.render(30)
        self.assertEqual(len(self.calls), 2)
        self.assertNotEqual(a, b)
        self.assertEqual(self.render(30), b)
        self.assertEqual(self.render(20), a)
        self.assertEqual(len(self.calls), 2, "each dpi kept under its own key")

    def test_another_pdf_content_is_another_key(self):
        a = self.render(20)
        with open(self.pdf, "ab") as fh:                    # the same path, one more byte: a changed page
            fh.write(b"\n%\n")
        self.render(20)
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(a)

    def test_another_tool_version_is_another_key(self):
        self.render(20)
        k = ("pdftoppm", os.environ.get("PATH"))
        tool._VERSION[k] = [["/usr/bin/pdftoppm", 1, 2, 3]]                 # an updated poppler
        self.addCleanup(tool._VERSION.pop, k, None)
        self.render(20)
        self.assertEqual(len(self.calls), 2)

    def test_the_version_names_the_libraries(self):
        v = tool.version("pdftoppm")
        self.assertTrue(any(x and "libpoppler" in x[0] for x in v), v)

    def test_another_binary_on_path_is_another_key(self):
        self.render(20)
        d = os.path.join(self.d, "bin")
        os.makedirs(d)
        os.symlink(os.path.realpath(shutil.which("pdftoppm")), os.path.join(d, "pdftoppm"))
        shutil.copy(os.path.realpath(shutil.which("pdftoppm")), os.path.join(d, "pdftoppm2"))
        os.remove(os.path.join(d, "pdftoppm"))
        os.rename(os.path.join(d, "pdftoppm2"), os.path.join(d, "pdftoppm"))   # a copy: another file, same program
        with mock.patch.dict(os.environ, PATH=d + os.pathsep + os.environ["PATH"]):
            self.render(20)
        self.assertEqual(len(self.calls), 2, "the binary PATH finds now is part of the key")

    def test_the_memo_keeps_what_was_used_last_and_no_failure(self):
        os.makedirs(os.path.join(self.d, "wd"))
        inner = os.path.join(self.d, "wd", "lines.pdf")
        shutil.copy(self.PDF, inner)
        with mock.patch.object(tool, "_MEMO", tool.collections.OrderedDict()), \
                mock.patch.object(tool, "MEMO_SIZE", 2):
            self.render(20, inner)
            self.render(30, inner)
            self.render(20, inner)                               # a hit: 20 is now the last used
            self.render(40, inner)                               # over the bound: 30 goes, not 20
            n = len(self.calls)
            self.render(20, inner)
            self.assertEqual(len(self.calls), n, "the entry hit last stayed")
            self.render(30, inner)
            self.assertEqual(len(self.calls), n + 1, "the one used longest ago went")
            for _ in range(2):
                r = tool.cached(["pdffonts", "-f", "9", "-l", "9", inner], (inner,), capture_output=True, text=True)
                self.assertNotEqual(r.returncode, 0)
            self.assertEqual(len(self.calls), n + 3, "a failed call is run again, never kept")

    def test_a_font_installed_is_another_key(self):
        fc = os.path.join(self.d, "fontconfig")                  # fc-cache rewrites its cache when fonts change
        os.makedirs(fc)
        with mock.patch.object(tool, "FONTCONFIG", (fc,)):
            k = ("pdftoppm", os.environ.get("PATH"))
            tool._VERSION.pop(k, None)
            self.addCleanup(tool._VERSION.pop, k, None)
            self.render(20)
            with open(os.path.join(fc, "new-cache-4"), "w") as fh:
                fh.write("x")
            os.utime(fc, ns=(1, 1))
            tool._VERSION.pop(k)                                 # a new process
            self.render(20)
        self.assertEqual(len(self.calls), 2)

    def test_the_judge_work_folder_is_never_kept(self):
        os.makedirs(os.path.join(self.d, "wd"))
        inner = os.path.join(self.d, "wd", "lines.pdf")
        shutil.copy(self.PDF, inner)
        with mock.patch.object(tool, "_MEMO", tool.collections.OrderedDict()):
            first = self.render(20, inner)
            self.assertEqual(self.render(20, inner), first)
            self.assertEqual(len(self.calls), 1, "the same call on the same content: once per process (G8)")
            self.assertFalse(os.path.exists(tool.DIR) and os.listdir(tool.DIR), "and never on disk")
            st = os.stat(inner)
            with open(inner, "ab") as fh:                       # rewritten under the same path
                fh.write(b"\n%\n")
            os.utime(inner, ns=(st.st_atime_ns, st.st_mtime_ns))    # even with the same mtime
            self.render(20, inner)
            self.assertEqual(len(self.calls), 2, "another content is another key")
            self.render(30, inner)
            self.assertEqual(len(self.calls), 3, "another dpi is another key")
            for dpi in range(40, 40 + tool.MEMO_SIZE + 1):         # more than MEMO_SIZE calls: the oldest goes
                self.render(dpi, inner)
            self.assertLessEqual(len(tool._MEMO), tool.MEMO_SIZE)
            n = len(self.calls)
            self.render(30, inner)
            self.assertEqual(len(self.calls), n + 1, "the call used longest ago was dropped")
        self.assertFalse(os.path.exists(tool.DIR) and os.listdir(tool.DIR))
        self.render(20)
        self.assertEqual(len(os.listdir(tool.DIR)), 1, "the page's own PDF is kept")

    def test_off_runs_the_tool(self):
        with mock.patch.object(tool, "ON", False):
            self.render(20)
            self.render(20)
        self.assertEqual(len(self.calls), 2)
        self.assertFalse(os.path.exists(tool.DIR))

    def test_a_failed_call_is_not_kept(self):
        for _ in range(2):
            r = tool.cached(["pdffonts", "-f", "9", "-l", "9", self.pdf], (self.pdf,), capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
        self.assertEqual(len(self.calls), 2)
        r = tool.cached(["pdffonts", "-f", "1", "-l", "1", self.pdf], (self.pdf,), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        h = tool.cached(["pdffonts", "-f", "1", "-l", "1", self.pdf], (self.pdf,), capture_output=True, text=True)
        self.assertEqual((h.stdout, h.stderr, h.returncode), (r.stdout, r.stderr, 0))
        self.assertEqual(len(self.calls), 3)

    def test_an_entry_is_kept_compressed(self):
        a = self.render(20)
        (f,) = os.listdir(tool.DIR)
        self.assertLess(os.path.getsize(os.path.join(tool.DIR, f)) * 5, len(a), "a white page compresses")

    def test_a_nested_judge_leaves_the_outer_state(self):
        # judge() reads a peer's reading with a judge() of its own: after it, the page's own work folder is still
        # never kept, and its faces are still its own (a747ce6: 84 dead entries a warm gate)
        wd = os.path.join(self.d, "wd")
        os.makedirs(os.path.join(wd, "peer-read-0"))
        shutil.copy(self.PDF, os.path.join(wd, "lines.pdf"))
        seen = []

        def page(a_pdf, pno, lines_json, w, *a, **k):
            if not w.endswith("peer-read-0"):
                judge.judge(a_pdf, pno, lines_json, os.path.join(w, "peer-read-0"))
                seen.append(ownfont.PAGE)
                self.render(20, os.path.join(w, "lines.pdf"))
            return {}
        with mock.patch.object(tool, "SCRATCH", []), mock.patch.object(judge, "_judge", side_effect=page):
            judge.judge(self.pdf, 1, "x.json", wd)
            self.assertEqual(tool.SCRATCH, [])
        self.assertEqual(seen, [os.path.abspath(wd)])
        self.assertFalse(os.path.exists(tool.DIR) and os.listdir(tool.DIR), "the page's lines.pdf was kept")

    def test_the_cache_is_bounded_oldest_used_out(self):
        a, b, c = self.render(20), self.render(30), self.render(40)
        ents = sorted(os.listdir(tool.DIR), key=lambda f: os.path.getmtime(os.path.join(tool.DIR, f)))
        for i, f in enumerate(ents):                       # written 20, 30, 40 dpi, one second apart
            os.utime(os.path.join(tool.DIR, f), ns=(i * 10**9, i * 10**9))
        self.assertEqual(self.render(20), a)               # a hit: the 20 dpi entry is used now
        self.assertEqual(len(self.calls), 3)
        size = {f: os.path.getsize(os.path.join(tool.DIR, f)) for f in ents}
        limit = int((size[ents[0]] + size[ents[2]]) / 0.9) + 1
        self.assertGreater(tool.trim(limit), 0)
        self.assertEqual(sorted(os.listdir(tool.DIR)), sorted([ents[0], ents[2]]), "30 dpi, used longest ago, went")
        self.assertEqual(self.render(20), a)
        self.assertEqual(self.render(40), c)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.render(30), b)               # gone: run again, same answer
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(tool.trim(10**12), 0, "under the bound nothing goes")

    def test_a_write_trims(self):
        with mock.patch.object(tool, "LIMIT", 1), mock.patch.object(tool, "_WRITES", [0]):
            self.render(20)
            self.assertEqual(os.listdir(tool.DIR), [], "the first write of a process scans the bound")

    def test_a_cut_entry_is_run_again(self):
        a = self.render(20)
        (f,) = os.listdir(tool.DIR)
        with open(os.path.join(tool.DIR, f), "r+b") as fh:
            fh.truncate(100)
        self.assertEqual(self.render(20), a)
        self.assertEqual(len(self.calls), 2)
        self.assertFalse([x for x in os.listdir(tool.DIR) if ".part" in x])
