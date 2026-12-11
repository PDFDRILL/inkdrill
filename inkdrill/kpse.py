"""kpse.py -- kpsewhich, asked once per name per process.

The judge asked kpsewhich for the same files again and again (106 calls, 18 s of heldout150's 695 s at 960af68: the
own-font AFMs, the TeX tree's Type 1 programs, the CM candidates per job); the TeX tree does not change while a
judge runs, so each answer is kept."""
from __future__ import annotations

import functools
import subprocess


@functools.lru_cache(maxsize=4096)
def which(*names: str) -> str:
    """kpsewhich's stdout for these names, as the command prints it"""
    return subprocess.run(["kpsewhich", *names], capture_output=True, text=True).stdout
