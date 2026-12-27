"""synthtext.py -- the content of the synthetic pages (synth.py): prose lines from this module's own word lists and
formulas from a grammar over what latexmath sets. All of it is written here, so every page's source is this file
under the repository's MIT licence; no library page and no evaluated text goes in.

G1  the same random.Random state gives the same content
G2  every formula is one latexmath parses (the grammar draws only its symbols); a text line holds no character
    texline refuses. synth.py still sets each line and redraws one that does not fit or is refused
"""
from __future__ import annotations

SOURCE = {"file": "inkdrill/synthtext.py", "licence": "MIT (inkdrill, generated)"}

EN = ("the of and a to in is that for it as with be on by this are we which or from an at let then if each there"
      " all its can one two such where these function value number set space group field order point line case"
      " result theorem proof lemma example section equation solution method model system series sequence matrix"
      " vector bound limit integral sum product term form class map operator measure domain region boundary"
      " condition constant variable parameter estimate error rate density energy flow time length angle surface"
      " follows holds shows gives implies yields remains converges satisfies depends defines denotes consider"
      " suppose assume note observe recall define choose obtain prove show find write take given every some any"
      " small large finite infinite positive negative real complex linear smooth continuous bounded compact"
      " open closed unique general simple standard natural first second last next above below now hence thus"
      " also only still since because therefore however moreover finally clearly directly similarly").split()
DE = ("der die das und ist in zu den mit von für auf ein eine sich dem nicht als auch es an werden aus er hat"
      " dass sie nach bei um am sind noch wie einem über einen so zum war haben nur oder aber vor zur bis mehr"
      " durch man dann soll Funktion Wert Zahl Menge Raum Gruppe Körper Ordnung Punkt Gerade Fall Ergebnis Satz"
      " Beweis Beispiel Abschnitt Gleichung Lösung Verfahren Modell Folge Reihe Matrix Vektor Schranke Grenzwert"
      " Integral Summe Produkt Abbildung Maß Gebiet Rand Bedingung Größe Länge Fläche Dichte Fehler Zeit Energie"
      " folgt gilt zeigt liefert konvergiert erfüllt hängt bezeichnet betrachten setzen nehmen wählen erhalten"
      " klein groß endlich unendlich positiv reell komplex linear stetig beschränkt kompakt offen eindeutig"
      " allgemein natürlich erste zweite nächste oben unten also somit daher ferner schließlich offenbar ähnlich"
      " übrig äußere Übergang Öffnung").split()
PUNCT = (",", ",", ";", ":")
LETTERS = "abcdefghknmpqrstuvwxyzABCDEFGHKLMNPQRSTUVWXYZ"
INDEX = "ijklmn"
GREEK = ("\\alpha", "\\beta", "\\gamma", "\\delta", "\\varepsilon", "\\lambda", "\\mu", "\\nu", "\\xi", "\\pi",
         "\\rho", "\\sigma", "\\tau", "\\varphi", "\\psi", "\\omega", "\\theta", "\\eta", "\\zeta", "\\kappa")
BIN = ("+", "-", "\\cdot", "\\times", "\\pm", "\\cap", "\\cup")
REL = ("=", "=", "=", "<", ">", "\\le", "\\ge", "\\approx", "\\equiv", "\\sim", "\\in", "\\subset", "\\to")
BIGOP = ("\\sum", "\\prod", "\\int", "\\bigcup", "\\bigcap")
FUNC = ("\\sin", "\\cos", "\\log", "\\exp", "\\ln", "\\tan", "\\det", "\\max", "\\min", "\\lim")


def atom(r) -> str:
    """a symbol, maybe with a subscript or a superscript"""
    k = r.random()
    if k < 0.04: return "\\mathrm{%s}" % r.choice(("d", "e", "i", "max", "Re", "T", "const"))
    base = r.choice(GREEK) if k < 0.25 else r.choice(LETTERS) if k < 0.85 else str(r.randint(0, 99))
    s = r.random()
    if s < 0.25: return "%s_{%s}" % (base, r.choice(INDEX + "0123"))
    if s < 0.40: return "%s^{%s}" % (base, r.choice("2 3 n k * \\prime".split()))
    if s < 0.50: return "%s_{%s}^{%s}" % (base, r.choice(INDEX), r.choice("2n"))
    if s < 0.55: return base + "'"
    return base


def term(r, depth: int = 0) -> str:
    """an atom, a function of one, a fraction or a bracketed sum"""
    k = r.random()
    if depth < 2 and k < 0.12: return "\\frac{%s}{%s}" % (expr(r, depth + 1, 2), expr(r, depth + 1, 2))
    if k < 0.22: return "%s %s" % (r.choice(FUNC[:6]), atom(r))
    if depth < 2 and k < 0.30: return "(%s)" % expr(r, depth + 1, 3)
    if k < 0.36: return "%s(%s)" % (r.choice("fghFG"), atom(r))
    return atom(r)


def expr(r, depth: int = 0, n: int = 3) -> str:
    """terms joined by binary operators"""
    out = [term(r, depth)]
    for _ in range(r.randint(0, n - 1)):
        out += [r.choice(BIN), term(r, depth)]
    return " ".join(out)


def relation(r, n: int = 3) -> str:
    return "%s %s %s" % (expr(r, 0, 2), r.choice(REL), expr(r, 0, n))


def display(r) -> str:
    """a displayed formula: a relation, often with a big operator or a fraction"""
    k = r.random()
    if k < 0.35:
        i = r.choice(INDEX)
        op = r.choice(BIGOP)
        lim = "_{%s=1}^{n}" % i if op != "\\int" else "_{0}^{1}"
        return "%s %s%s %s %s" % (atom(r), r.choice(REL[:6]), op, lim, expr(r, 1, 2))
    if k < 0.55:
        return "%s = \\frac{%s}{%s}" % (atom(r), expr(r, 1, 3), expr(r, 1, 2))
    if k < 0.65:
        return "\\lim_{%s \\to \\infty} %s = %s" % (r.choice(INDEX), term(r, 1), atom(r))
    return relation(r, 4)


def inline(r) -> str:
    k = r.random()
    return atom(r) if k < 0.45 else relation(r, 2) if k < 0.8 else expr(r, 1, 2)


def words(r, lang: str, n: int) -> list:
    pool = EN if lang == "en" else DE
    return [r.choice(pool) for _ in range(n)]


def tokens(r, lang: str, n: int, start: bool = False) -> list:
    """n words with inline formulas among them, capitalised at a start and after a full stop; synth.py sets the
    largest prefix that fits a line"""
    out, cap = [], start
    for w in words(r, lang, n):
        if cap: w = w[:1].upper() + w[1:]
        cap = False
        k = r.random()
        if k < 0.10: out.append("\\(%s\\)" % inline(r))
        elif k < 0.16: w += r.choice(PUNCT)
        elif k < 0.21: w += "."; cap = True
        out.append(w)
    return out


def _rhs(r) -> str:
    """a right-hand side worth a display row: often a fraction or a big operator"""
    k = r.random()
    if k < 0.3: return "\\frac{%s}{%s} %s %s" % (expr(r, 1, 3), expr(r, 1, 2), r.choice(BIN), term(r, 1))
    if k < 0.5:
        i = r.choice(INDEX)
        return "%s_{%s=1}^{n} %s" % (r.choice(BIGOP[:2] + BIGOP[3:]), i, expr(r, 1, 3))
    return expr(r, 0, 4)


def aligned(r) -> list:
    """2-3 rows aligned at the relation: [(left cell, right cell)], the left empty after the first row"""
    rel = r.choice(REL[:6])
    rows = [(expr(r, 1, 2), "%s %s" % (rel, _rhs(r)))]
    for _ in range(r.randint(1, 2)):
        rows.append(("", "%s %s" % (r.choice(("=", "=", "\\le", "\\approx")), _rhs(r))))
    return rows


def cases(r) -> tuple:
    """amsmath cases: the left side ('f(x) =') and 2-3 rows (value, condition); a last 'otherwise' 30 %"""
    v = r.choice("xytn")
    lhs = "%s(%s) =" % (r.choice("fghuFGH"), v)
    rows = [(expr(r, 1, 3), "%s %s %s" % (v, r.choice(("<", ">", "\\le", "\\ge", "=", "\\in")), atom(r)))
            for _ in range(r.randint(2, 3))]
    if r.random() < 0.3: rows[-1] = (rows[-1][0], "\\mathrm{otherwise}")
    return lhs, rows


def multline(r) -> list:
    """a display continued on a second row: the relation on the first, the rest after a binary operator"""
    first = "%s %s %s" % (atom(r), r.choice(REL[:6]), _rhs(r))
    return [first, "%s %s" % (r.choice(("+", "-", "\\cdot")), _rhs(r))]
