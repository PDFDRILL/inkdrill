"""Shared helper of the tests of the C libraries the scan judge loads by ctypes (build/liblabel.so, build/libwarp.so).
Under `make test-c-asan` the libraries are built with AddressSanitizer, which must be the first library of the
process: a test then runs itself again with libasan preloaded, so its cases run under the sanitizer too."""
import ctypes
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    """build/<name> as a ctypes library; re-executes the calling test under libasan where the library needs it"""
    path = ROOT / 'build' / name
    if b'__asan_init' in path.read_bytes() and 'libasan' not in os.environ.get('LD_PRELOAD', ''):
        asan = subprocess.run([os.environ.get('CC', 'cc'), '-print-file-name=libasan.so'], capture_output=True,
                              text=True, check=True).stdout.strip()
        env = dict(os.environ, LD_PRELOAD=asan, ASAN_OPTIONS='detect_leaks=0')   # the interpreter's own, not ours
        os.execve(sys.executable, [sys.executable] + sys.argv, env)
    return ctypes.CDLL(str(path))
