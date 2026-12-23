"""Documents that are never read: dropped by FOLDER NAME before anything inside them is opened.

Which ones is not in the repository: a local file, work/private-ids.txt (git-ignored) or the one INKDRILL_PRIVATE_IDS
names, has one entry a line: a folder name, or its id as drillgroup makes them (board_draw.doc_id): "lib:" +
sha256(folder name)[:12]. A name is also looked for inside longer names. "none" alone says there are none; # starts a
comment. Without the file, or with no entry in it, every function here raises ListMissing: a walk must not go on
unprotected.

The id is of the NAME, never of the file: a key made from a hash of the PDF's bytes can match nothing in the list, and
computing it reads the file.

Every walk over the library, or over a tree of per-document folders named as the library's (marks, caches), goes
through `library_dirs` or `library_glob`, which never stat, list or open such a folder.
"""
from __future__ import annotations

import functools
import hashlib
import os
import pathlib
import re

LIST = pathlib.Path(__file__).resolve().parent.parent / "work" / "private-ids.txt"


class ListMissing(RuntimeError):
    """no usable list of the documents that are never read"""


def listed() -> frozenset:
    """the entries of the list; read again when the file has changed. ListMissing without one"""
    path = os.environ.get("INKDRILL_PRIVATE_IDS") or str(LIST)
    try:
        st = os.stat(path)
        return _read(path, st.st_mtime_ns, st.st_size)
    except OSError as e:
        raise ListMissing("%s: %s. It lists the documents that are never read, one folder name or lib:<id> a line; "
                          "write the single line none if there are none" % (path, e.strerror)) from None


@functools.lru_cache(maxsize=4)
def _read(path: str, mtime: int, size: int) -> frozenset:
    with open(path, encoding="utf-8", errors="surrogateescape") as fh:
        got = [t for t in (l.strip() for l in fh) if t and not t.startswith("#")]
    bad = [t for t in got if t.startswith("lib") and not re.fullmatch(r"lib:[0-9a-f]{12}", t)]
    if not got or bad or ("none" in got and len(got) > 1):
        raise ListMissing("%s: %s" % (path, "no entry; write the single line none if there are no such documents"
                                      if not got else "%d lines are no entry" % len(bad) if bad else "none beside entries"))
    return frozenset(t for t in got if t != "none")


def doc_id(name: str) -> str:
    """lib: and the first 12 hex digits of sha256 of the folder NAME, for EVERY name (coordinator, 2026-12-23).

    board_draw.doc_id gives a short, plain name with a digit as itself, and an id made that way put a folder name in
    clear text into a commit (d084739). An id from here never names the folder; a caller matching ids someone else
    made (board files, eqlists rows) compares the bare name as well."""
    return "lib:" + hashlib.sha256(name.encode("utf-8", "surrogateescape")).hexdigest()[:12]


def holds_private(text: str) -> bool:
    """whether `text` (a name, a path, a key) holds a listed name or a listed id's digits anywhere"""
    return any((p[4:] if p.startswith("lib:") else p) in text for p in listed())


def is_private(name: str) -> bool:
    """a folder (or a set entry such as lib_<sha12>-p0003) of a listed document, by its name alone"""
    base = re.sub(r"-p\d+(?:-[a-z0-9]+)?$", "", name)
    ids = {"lib:" + hashlib.sha256(n.encode("utf-8", "surrogateescape")).hexdigest()[:12] for n in (name, base)}
    return bool(ids & listed()) or holds_private(name)


def library_names(root) -> list[str]:
    """the folder names under root that are not listed, sorted; only root itself is listed"""
    listed()                                              # stops here, also when root is empty
    return sorted(n for n in os.listdir(root) if not is_private(n))


def library_dirs(root) -> list[pathlib.Path]:
    """root's folders that are not listed, sorted; a private one is dropped by name before it is stat'ed"""
    root = pathlib.Path(root)
    return [root / n for n in library_names(root) if (root / n).is_dir()]


def library_glob(root, pattern: str) -> list[pathlib.Path]:
    """root.glob("*/" + pattern) without the private folders, sorted"""
    return sorted(p for d in library_dirs(root) for p in d.glob(pattern))
