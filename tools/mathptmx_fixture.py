"""mathptmx_fixture.py -- texmath_fixture's sources recorded under \\usepackage{mathptmx} (Times maths), the fixture
tests/test_texmath.py's mathptmx class reads. Same sources, same format, another preamble and file.

    python3 tools/mathptmx_fixture.py
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import texmath_fixture as T  # noqa: E402

#: the font definition files load at the first maths and log between a fragment's marker and its box; warm them up
T.PREAMBLE = (T.PREAMBLE + r"\usepackage{mathptmx}"
              + r"\AtBeginDocument{\setbox0\hbox{$x\sum\scriptstyle x\scriptscriptstyle x$ x}}")
T.OUT = os.path.join(ROOT, "tests", "fixtures", "mathptmx-showbox.txt")
#: mathptmx refuses these three ("not available with this package"); sources using them are left out
REFUSED = ("\\jmath", "\\amalg", "\\coprod")
T.CASES = [c for c in T.CASES if not any(x in c[1] for x in REFUSED)]
_symbols = T._symbols
T._symbols = lambda: [c for c in _symbols() if not any(x in c[1] for x in REFUSED)]

if __name__ == "__main__":
    raise SystemExit(T.main())
