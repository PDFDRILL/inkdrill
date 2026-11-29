"""tools/gd3-commit.sh: the GLYPHDRILL3 commit `make repin` writes into gd3.pin is the pinned tree's own.

git is asked only at a checkout's own top level: a git-archive export inside another repository (inkdrill's
work/run-files) took inkdrill's commit into the pin on 2026-11-29. An export is named by GD3_SHA, and its pinned files
must equal that commit's in GD3_REPO; each refusal is tested beside the case it lets through."""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "tools", "gd3-commit.sh")
FILE = "inkcmp/page.c"


def git(d, *a):
    return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                          capture_output=True, text=True, check=True).stdout


def commit_of(d, sha="", repo="-", files=(FILE,)):
    return subprocess.run([SCRIPT, d, sha, repo, *files], capture_output=True, text=True)


@unittest.skipUnless(shutil.which("git"), "needs git")
class Gd3Commit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="test-gd3-commit-")
        t = self.tmp.name
        self.gd3 = os.path.join(t, "gd3")                      # a GLYPHDRILL3 stand-in: its own repository
        os.makedirs(os.path.join(self.gd3, "inkcmp"))
        open(os.path.join(self.gd3, FILE), "w").write("v1\n")
        git(self.gd3, "init", "-q")
        git(self.gd3, "add", ".")
        git(self.gd3, "commit", "-qm", "gd3 v1")
        self.sha = git(self.gd3, "rev-parse", "HEAD").strip()
        self.outer = os.path.join(t, "outer")                  # inkdrill's stand-in, an export of v1 inside it
        self.export = os.path.join(self.outer, "export")
        os.makedirs(os.path.join(self.export, "inkcmp"))
        open(os.path.join(self.export, FILE), "w").write("v1\n")
        git(self.outer, "init", "-q")
        git(self.outer, "add", ".")
        git(self.outer, "commit", "-qm", "the enclosing repository")

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_checkout_top_level_names_its_own_commit(self):
        r = commit_of(self.gd3)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split()[0], self.sha)
        self.assertIn('"gd3 v1"', r.stdout)

    def test_a_checkout_with_uncommitted_pinned_files_is_refused(self):
        open(os.path.join(self.gd3, FILE), "w").write("changed\n")
        r = commit_of(self.gd3)
        self.assertEqual(r.returncode, 1)
        self.assertIn("uncommitted", r.stderr)

    def test_an_export_without_a_sha_does_not_take_the_enclosing_commit(self):
        r = commit_of(self.export)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("GD3_SHA", r.stderr)

    def test_an_export_with_its_sha_names_that_commit(self):
        r = commit_of(self.export, self.sha[:7], self.gd3)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split()[0], self.sha)
        self.assertIn('"gd3 v1"', r.stdout)

    def test_an_export_that_is_not_the_named_commit_is_refused(self):
        open(os.path.join(self.export, FILE), "w").write("v2\n")
        r = commit_of(self.export, self.sha, self.gd3)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("is not", r.stderr)

    def test_an_unknown_sha_is_refused(self):
        r = commit_of(self.export, "f" * 40, self.gd3)
        self.assertEqual((r.returncode, r.stdout), (1, ""))


if __name__ == "__main__":
    unittest.main()
