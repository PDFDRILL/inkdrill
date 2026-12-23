"""kpse.py -- kpsewhich, asked once per name per TeX tree, not once per process.

The judge asked kpsewhich for the same files again and again (106 calls, 18 s of heldout150's 695 s at 960af68: the
own-font AFMs, the TeX tree's Type 1 programs, the CM candidates per job); the TeX tree does not change while a
judge runs, so each answer is kept. Kept per process only, the board's born pages (board 188, 42 page-columns,
each judge in its own process) still spent 2.6 s a page in kpsewhich, 87 of its 109 s on names an earlier page had
asked: each call is the program's start-up (one name 0.22 s, fifteen in one call 0.20 s).

So the answers are also kept on disk, in the project's work/cache/ (gitignored), and read back by the next process.

G1  which(*names) is kpsewhich's stdout for these names, as the command prints it, cache or none
G2  a changed TeX tree misses by itself: the cache is valid only while every file kpsewhich reads to find a name
    (each database's ls-R, every texmf.cnf, TEXMFHOME, the kpsewhich program) has the size and mtime it had, and
    the environment's TeX variables are the ones it was made under. Nothing is cleared by hand.
G3  an answer naming a file that is gone is asked again
G4  no cache directory, an unreadable or a half-written cache file: the answers are asked of kpsewhich (slower,
    the same). A write is a whole file replacing the old one (os.replace), so a reader never sees half of one;
    two processes writing at once lose at most each other's newest answers.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shutil

from . import tool

#: where the answers are kept: the project's work/, never a dot folder, never $HOME (owner, 2026-10-30)
DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "work", "cache")
#: the environment variables kpsewhich's answers depend on
ENV = re.compile(r"^(?:TEX|KPATHSEA|SELFAUTO|HOME$|[A-Z0-9]*(?:FONTS|INPUTS)$)")

_STORE = None                       # (path, watch, answers) once loaded


def _ask(names: tuple) -> str:
    return tool.run(["kpsewhich", *names], capture_output=True, text=True).stdout


def _stat(path: str):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_mtime_ns, st.st_size]


def _watched() -> dict:
    """path -> [mtime_ns, size] (None: absent) of every file a kpsewhich answer rests on"""
    out = _ask(("-var-value", "TEXMFDBS", "-var-value", "TEXMFHOME")).split("\n")
    dbs = [d.strip("!/") and d.lstrip("!") for d in re.split(r"[{},:]", out[0]) if d.strip("!/")]
    paths = [os.path.join(d, "ls-R") for d in dbs] + _ask(("-all", "texmf.cnf")).split()
    paths += [out[1].strip()] if len(out) > 1 and out[1].strip() else []
    paths.append(shutil.which("kpsewhich") or "kpsewhich")
    return {p: _stat(p) for p in paths}


def _load():
    global _STORE
    if _STORE is not None:
        return _STORE
    env = sorted((k, v) for k, v in os.environ.items() if ENV.match(k))
    env.append(("kpsewhich", shutil.which("kpsewhich") or ""))
    path = os.path.join(DIR, "kpse-%s.json" % hashlib.sha256(json.dumps(env).encode()).hexdigest()[:16])
    watch, answers = None, {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if all(_stat(p) == s for p, s in data["watch"].items()):
            watch, answers = data["watch"], data["answers"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    _STORE = (path, watch, answers)
    return _STORE


def _save(path: str, watch: dict, answers: dict) -> None:
    if not os.path.isdir(DIR):
        try:
            os.makedirs(DIR, exist_ok=True)
        except OSError:
            return
    part = "%s.%d.part" % (path, os.getpid())
    try:
        with open(part, "w", encoding="utf-8") as fh:
            json.dump({"watch": watch, "answers": answers}, fh, sort_keys=True)
        os.replace(part, path)
    except OSError:
        if os.path.exists(part):
            os.remove(part)


@functools.lru_cache(maxsize=4096)
def which(*names: str) -> str:
    """kpsewhich's stdout for these names, as the command prints it"""
    global _STORE
    path, watch, answers = _load()
    key = "\0".join(names)
    hit = answers.get(key)
    if hit is not None and all(os.path.exists(p) for p in hit.split("\n") if p):
        return hit
    got = _ask(names)
    if watch is None:                                   # first miss under this tree: note what the answers rest on
        watch, answers = _watched(), {}
    answers[key] = got
    _STORE = (path, watch, answers)
    _save(path, watch, answers)
    return got
