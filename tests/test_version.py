"""inkdrill/version.py G6: only the repository whose root holds the package counts; an export reads the commit
`git archive` wrote into inkdrill/VERSION; an enclosing repository's .git is never read (eqlists ran facescore
from an export inside its own checkout and the header named an eqlists commit)."""
import pathlib
import subprocess
import tempfile
import unittest

import inkdrill.version as V

A = "a" * 40
B = "b" * 40


def repo(path, sha):
    g = path / ".git"
    g.mkdir(parents=True)
    (g / "HEAD").write_text(sha + "\n", encoding="ascii")          # a detached HEAD


class ResolveAt(unittest.TestCase):
    def test_an_enclosing_checkout_is_not_read(self):
        with tempfile.TemporaryDirectory() as d:
            outer = pathlib.Path(d)
            repo(outer, A)
            root = outer / "export"
            (root / "inkdrill").mkdir(parents=True)
            vf = root / "inkdrill" / "VERSION"
            vf.write_text("$Format:%H$\n", encoding="ascii")        # unsubstituted
            self.assertEqual(V._resolve_at(root, vf), V.UNKNOWN)
            vf.write_text(B + "\n", encoding="ascii")               # what git archive writes
            self.assertEqual(V._resolve_at(root, vf), B[:12])
            vf.unlink()
            self.assertEqual(V._resolve_at(root, vf), V.UNKNOWN)

    def test_the_own_checkout_wins_over_the_version_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            repo(root, A)
            vf = root / "VERSION"
            vf.write_text(B + "\n", encoding="ascii")
            self.assertEqual(V._resolve_at(root, vf), A[:12])

    def test_a_worktree_file_at_the_root_is_followed(self):
        with tempfile.TemporaryDirectory() as d:
            base = pathlib.Path(d)
            repo(base / "real", A)
            root = base / "wt"
            root.mkdir()
            (root / ".git").write_text("gitdir: %s\n" % (base / "real" / ".git"), encoding="utf-8")
            self.assertEqual(V._resolve_at(root, root / "VERSION"), A[:12])

    def test_a_version_file_that_is_not_a_commit_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            for text in ("abc\n", A[:39] + "\n", A.upper() + "\n", A + "x\n"):
                (root / "VERSION").write_text(text, encoding="ascii")
                self.assertEqual(V._resolve_at(root, root / "VERSION"), V.UNKNOWN, text)


class Export(unittest.TestCase):
    def test_git_archive_substitutes_the_commit(self):
        """.gitattributes export-subst, checked against git itself; needs a checkout with the attribute committed"""
        root = pathlib.Path(V.__file__).resolve().parents[1]
        if not (root / ".git").exists():
            self.skipTest("not a git checkout")
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
        attr = subprocess.run(["git", "show", "HEAD:.gitattributes"], cwd=root, capture_output=True, text=True)
        if head.returncode or "inkdrill/VERSION export-subst" not in attr.stdout:
            self.skipTest("git unavailable or the attribute is not committed at HEAD")
        tar = subprocess.run(["git", "archive", "--format=tar", "HEAD", "inkdrill/VERSION"], cwd=root,
                             capture_output=True)
        import io
        import tarfile
        with tarfile.open(fileobj=io.BytesIO(tar.stdout)) as t:
            got = t.extractfile("inkdrill/VERSION").read().decode("ascii").strip()
        self.assertEqual(got, head.stdout.strip())


if __name__ == "__main__":
    unittest.main()
