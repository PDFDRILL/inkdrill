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

cached() keeps what a tool wrote to stdout and stderr, for calls whose only output that is (the page's render, stext,
trace, pdffonts, pdfinfo): the columns of one page ask the same of the same PDF. Measured before it was built (42 board
page-columns, 60916db): 12.7 s of 98.4 s of such calls repeated content-identical across columns, 3.6 s within a run.

G4  a call is answered from the cache only under the same key: the exact arguments, each input file by its content
    (sha256), the binary (its real path and stat) and every library ldd names for it (a system update replaced
    libraries under running tools on 2026-12-13), and fontconfig's caches (a font installed changes what poppler and
    mupdf draw for a font the PDF does not hold). Any other dpi, page, option or byte of the PDF is another key
G5  a hit gives the stdout, stderr and exit code the run gave; only an exit 0 is kept, and an entry is written whole or
    not at all (written beside, then renamed)
G6  off unless ON is set (judge() sets it), and never for an input under SCRATCH (the judge's own work folder, whose
    PDFs are made once): any other caller runs as before
G8  a call on a file under SCRATCH is never kept on disk, but within one process the same call on the same content
    is answered once (MEMO, the last MEMO_SIZE calls): a batch asked the same pdffonts of its group PDF for every
    job, and twice per job (a63d236, board batch of 63 jobs: 162 pdffonts calls on 22 group PDFs). The key is the
    content's sha256 taken at each call, so a file rewritten under the same path is another key
G7  DIR stays near LIMIT bytes: a hit marks its entry used (mtime), and when a scan finds more than LIMIT the entries
    used longest ago go first, down to 90% of it. An entry removed under a reader is a miss, never a wrong answer
"""

from __future__ import annotations

import collections
import hashlib
import json
import os
import shutil
import signal
import subprocess
import zlib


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
    if kw.get("text"):                               # a PDF's font name need not be UTF-8 (c494660bfae1 p2: no score, a
        kw.setdefault("errors", "replace")           # UnicodeDecodeError, until 2027-01-01)
    try:
        r = subprocess.run(args, **kw)
    except subprocess.CalledProcessError as e:
        check(args, e.returncode, e.stderr, made)
        raise
    check(args, r.returncode, r.stderr, made)
    return r


#: where cached() keeps its answers: the project's work/cache (as kpse.DIR), never a dot folder, never $HOME
DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "work", "cache", "tool")
#: an entry's layout, in its key: zlib (level 1) of two 12-digit lengths, stdout, stderr. A page's grey render is
#: mostly white: 2.0 GB of renders for the 334 gate columns kept raw at a747ce6, 17.7x less so (40 sampled)
FORMAT = "zlib1"
#: DIR's bound in bytes (coordinator, 2026-12-23: a simple bound, oldest out). The 334 gate columns fill 147 MB
LIMIT = 1 << 30
#: a write scans DIR's size on a process's first and then every EVERY-th write
EVERY = 64
#: cached() answers from DIR only while ON (judge() sets it)
ON = False
#: folders whose files are never cached (judge(): its wd, and an outer judge()'s while it reads a peer)
SCRATCH = []
#: fontconfig's caches: fc-cache rewrites them when a font is installed or removed
FONTCONFIG = ("/var/cache/fontconfig", os.path.expanduser("~/.cache/fontconfig"))

#: G8: how many calls on SCRATCH files one process keeps
MEMO_SIZE = 64

_VERSION = {}
_DIGEST = {}
_MEMO = collections.OrderedDict()
_WRITES = [0]


def _stat(path: str):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [path, st.st_mtime_ns, st.st_size, st.st_ino]


def version(name: str) -> list:
    """the binary `name` resolves to, the libraries ldd names for it, and fontconfig's caches, each by its stat"""
    k = (name, os.environ.get("PATH"))                 # the binary PATH finds now (a test puts a dead one first)
    if k not in _VERSION:
        exe = shutil.which(name)
        real = os.path.realpath(exe) if exe else name
        libs = []
        if exe:
            r = subprocess.run(["ldd", real], capture_output=True, text=True)
            libs = sorted({m.split("=>")[-1].split("(")[0].strip() for m in r.stdout.splitlines() if "/" in m})
        _VERSION[k] = [_stat(real)] + [_stat(os.path.realpath(x)) for x in libs if x] + [_stat(d) for d in FONTCONFIG]
    return _VERSION[k]


def digest(path: str) -> str:
    st = os.stat(path)
    k = (os.path.abspath(path), st.st_mtime_ns, st.st_size, st.st_ino)
    if k not in _DIGEST:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for b in iter(lambda: fh.read(1 << 20), b""):
                h.update(b)
        _DIGEST[k] = h.hexdigest()
    return _DIGEST[k]


def _scratch(path: str) -> bool:
    p = os.path.abspath(path)
    return any(p.startswith(os.path.abspath(d).rstrip(os.sep) + os.sep) for d in SCRATCH)


def cached(args: list, inputs: tuple, **kw) -> subprocess.CompletedProcess:
    """run(args, **kw) for a call whose only output is stdout and stderr, answered from DIR where the same key ran
    before (G4-G6). `inputs`: the files of `args` it reads"""
    args = [str(a) for a in args]
    if not ON or not kw.get("capture_output") or set(kw) - {"capture_output", "text", "check"}:
        return run(args, **kw)
    if any(_scratch(f) for f in inputs):
        return _memo(args, inputs, **kw)
    files = {os.path.abspath(f) for f in inputs}
    key = json.dumps([FORMAT, version(args[0]), ["sha256:" + digest(a) if os.path.abspath(a) in files else a for a in args],
                      sorted(files - {os.path.abspath(a) for a in args})], sort_keys=True)
    path = os.path.join(DIR, hashlib.sha256(key.encode()).hexdigest()[:32])
    text = kw.get("text", False)
    try:
        with open(path, "rb") as fh:
            raw = zlib.decompress(fh.read())
        n, m = int(raw[:12]), int(raw[12:24])
        out, err = raw[24:24 + n], raw[24 + n:24 + n + m]
        if len(raw) == 24 + n + m:                    # a cut entry is no answer (G5)
            try:
                os.utime(path)                           # used now: the last to go (G7)
            except OSError:
                pass
            return subprocess.CompletedProcess(args, 0, out.decode() if text else out, err.decode() if text else err)
    except (OSError, ValueError, zlib.error):
        pass
    r = run(args, **{**kw, "capture_output": True})
    if r.returncode == 0:
        out = r.stdout.encode() if text else r.stdout
        err = r.stderr.encode() if text else r.stderr
        try:
            os.makedirs(DIR, exist_ok=True)
            part = "%s.part%d" % (path, os.getpid())
            with open(part, "wb") as fh:
                fh.write(zlib.compress(b"%012d%012d" % (len(out), len(err)) + out + err, 1))
            os.replace(part, path)
            if _WRITES[0] % EVERY == 0:
                trim()
            _WRITES[0] += 1
        except OSError:
            pass
    return r


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _memo(args: list, inputs: tuple, **kw) -> subprocess.CompletedProcess:
    """G8: a call on SCRATCH files, answered from this process's MEMO where the same call met the same content"""
    files = {os.path.abspath(f) for f in inputs}
    key = (tuple("sha256:" + _sha(a) if os.path.abspath(a) in files else a for a in args),
           tuple(sorted(_sha(f) for f in files - {os.path.abspath(a) for a in args})), bool(kw.get("text")))
    if key in _MEMO:
        _MEMO.move_to_end(key)
        out, err = _MEMO[key]
        return subprocess.CompletedProcess(args, 0, out, err)
    r = run(args, **kw)
    if r.returncode == 0:
        _MEMO[key] = (r.stdout, r.stderr)
        while len(_MEMO) > MEMO_SIZE:
            _MEMO.popitem(last=False)
    return r


def trim(limit: int | None = None) -> int:
    """remove DIR's entries used longest ago while it holds more than `limit` (LIMIT) bytes, down to 90% of it;
    returns the bytes removed (G7)"""
    limit = LIMIT if limit is None else limit
    ents = []
    try:
        with os.scandir(DIR) as it:
            for e in it:
                try:
                    st = e.stat()
                except OSError:
                    continue
                if ".part" not in e.name:
                    ents.append((st.st_mtime_ns, st.st_size, e.path))
    except OSError:
        return 0
    total = sum(x[1] for x in ents)
    if total <= limit:
        return 0
    gone = 0
    for _, size, path in sorted(ents):
        if total - gone <= limit * 0.9:
            break
        try:
            os.remove(path)
            gone += size
        except OSError:
            pass
    return gone
