"""One way to run an external tool, so that a dead one is never read as a tool with nothing to say.

The judge asks mutool, poppler, fontforge, TeX's font tools and its own inkcmp for facts. Many of them may fail with
an exit code that is an answer: kpsewhich exits 1 for a file TeX does not have, tftopl refuses a bad TFM. A tool that
was killed, or that never started, has answered nothing, and its empty output must not be read as "no fonts", "no
ligatures" or "the same outlines".

Seen 2026-12-13: a system update replaced libraries under running programs. 51 fontforge calls could not load
libwoff2enc, the judge set eight page-columns without the page's own outlines and wrote STATUS OK.

G1  run() is subprocess.run, with the same arguments and the same result, for every tool that ran to its end, whatever
    exit code it chose (with check=True: the same CalledProcessError)
G2  a tool killed by a signal, or not started, raises ToolDied, naming the tool and the cause
G3  then no file of `made` is left behind: half a font in a cache would be taken for a whole one by the next page

Non-guarantee: a tool that ends with exit 0 and wrong output is not seen here.
"""

from __future__ import annotations

import os
import signal
import subprocess


class ToolDied(RuntimeError):
    """an external tool was killed or did not start: what it was asked is not known"""


def cause(code: int, stderr) -> str | None:
    """why a tool gave no answer, or None where its exit code is one. A shell or a wrapper reports signal n as
    128 + n; 126 and 127 are the loader's and the shell's "cannot run this"."""
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", "replace")
    n = -code if code < 0 else code - 128 if code > 128 else 0
    if n and (code < 0 or n in {s.value for s in signal.Signals}):
        try:
            return "killed by " + signal.Signals(n).name
        except ValueError:
            return "killed by signal %d" % n
    if code in (126, 127):
        return "did not start: " + ((stderr or "").strip().splitlines() or ["exit %d" % code])[0][:160]
    return None


def check(args: list, code: int, stderr=None, made: tuple = ()) -> None:
    """raise ToolDied where `code` is no answer"""
    why = cause(code, stderr)
    if why is None:
        return
    for path in made:
        if os.path.exists(path):
            os.remove(path)
    raise ToolDied("%s %s" % (os.path.basename(str(args[0])), why))


def run(args: list, made: tuple = (), **kw) -> subprocess.CompletedProcess:
    try:
        r = subprocess.run(args, **kw)
    except subprocess.CalledProcessError as e:
        check(args, e.returncode, e.stderr, made)
        raise
    check(args, r.returncode, r.stderr, made)
    return r
