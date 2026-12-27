<!-- The clean-room agent's NOTES.md, verbatim below this comment (2026-12-27). One later change: inkdrill/pdfwrite.py no
longer guesses the font of an ambiguous \inkf identifier; the regenerated inputs name every font (\inkf@<tfm>), so the
font-guessing sections describe code that was removed. -->

# pdfwrite.py: notes

`pdfwrite.py` reads the shipped page boxes in a TeX log (`\tracingoutput`) and writes a PDF from them.
It uses only the standard library. It reads TFM, `.pfb`, `.enc`, `pdftex.map` and `glyphtounicode.tex`
from the installed TeX tree through `kpsewhich`.

    python3 pdfwrite.py lines.log out.pdf
    # or: import pdfwrite; pdfwrite.write(pdfwrite.parse('lines.log'), 'out.pdf')

Every convention below was found from outputs only:

- the five reference PDFs, decompressed with `mutool clean -d` (copies in `ref/`);
- their logs;
- PDFs I made with pdflatex from sources of my own (`exp/`: `mk.py` writes `NAME.tex` from the inputs'
  preamble and decompresses the result to `NAMEd.pdf`).

I read no engine source code and no description of how an engine writes PDF.

## Result (check.py, run on the acceptance outputs in `acceptance/`)

| document     | pages | renders identical | char boxes identical |
|--------------|------:|------------------:|---------------------:|
| 35c21409e365 |    25 |                25 |                   24 |
| 36672d1cefbc |    44 |                44 |                   44 |
| 4a2bfd2696f9 |   129 |               129 |                  129 |
| 6ae3b9a1c24f |   319 |               319 |                  310 |
| c484dac91447 |    44 |                44 |                   44 |

A stricter check than check.py also ran: the content stream as tokens, with font resources mapped to the
BaseFont name, compared with the reference's.

- It is identical on 551 of 561 pages: all of 36672, 4a2b and c484; 24 of 25 for 35c2; 310 of 319 for 6ae3.
- It is identical on 154 of 155 of my experiment pages (e5, e6, e7).

`evalt.py` holds this check (scratch, not a deliverable).

## Conventions

### Reading the listing and laying out the page

1. **Layout follows TeX's own ship-out rules.**
   - In an hlist, positions advance by character width, rule, glue, kern and math width.
   - In a set box, glue uses TeX's cumulative rounding: `cur_g = round(glue_set * total stretch so far)`.
   - A glue ratio is recomputed as a double from the box width and its natural width when it agrees with
     the five printed digits.
   - In a vlist, a child box's baseline is placed at `cur_v + height`, and a shifted box moves by its
     shift.
   - The page origin is the top-left corner.

   *Evidence:* every box in all five logs gets back its printed w/h/d when recomputed from TFM widths, with
   0 boxes left over. In maths this needs `\scriptspace` (0.5pt) and an italic correction kept inside a
   one-character box. Every Td of the references agrees to within 1 sp (see 9).
2. **Fonts.**
   - `\inkf@<tfm>` means that TFM at its design size.
   - `\OT1/cmr/m/n/<s>` means cmr at `<s>`.
   - Other identifiers come from the log's `External font ... loaded as` lines.
   - TFM scaling is TeX's fix_word algorithm, exact to the sp.
3. **Page size** comes from the box's `\special{papersize=W,H}`.
   - MediaBox is `[0 0 W H]` in bp, rounded to 3 decimals.
   - The first page holds the first character of each font and carries no papersize. It takes the papersize
     of the *last* page that has one.

   *Evidence:* the references' MediaBoxes.

### Content stream (from `mutool clean -d` of the references)

4. **Colour.**
   - `\pdfcolorstack 0 set {..}` is written verbatim on a line of its own, also inside BT.
   - After a colour line, the next character writes `Tf` again.
5. **Text operators.**
   - `BT` opens text.
   - `/Fn <size> Tf` is written when the font changes. The size is the TeX size in bp, rounded to 4
     decimals: 10pt → 9.9626, 7pt → 6.9738, 5pt → 4.9813.
   - `x y Td` is written when the baseline v changes. Every other character continues the same
     `[(..)n(..)]TJ`, also across a font change. A TJ is closed before Tf, Td, a colour line and a rule.
   - Strings: bytes 33–126 are written as themselves, except `(`, `)` and `\`. Everything else is written as
     `\ooo` (seen: `\000`, `\034`, `\040`, `\050`, `\051`, `\134`, `\344` ...).
   - Numbers have at most 3 decimals, with trailing zeros dropped.
6. **Rules** are stroked lines, written outside BT (`ET` before, a new `BT` at the next character):
   `q 1 0 0 1 x y cm []0 d 0 J <ht> w 0 0 m <wd> 0 l S Q`. The line runs along the rule's vertical middle.
   *Evidence:* every rule in the five references.

### Positions

7. **sp → bp** for Td and rules uses the exact factor 7200/7227/65536, rounded half up to 3 decimals.
   *Evidence:* a grid over the factor (`tdcheck6.py`). 65781.7, 65781.8, 65781.9 and 65782 sp/bp all do
   worse than 65781.76.
8. **Widths.** `/Widths` entry = TFM width (sp at the font size) × 1000 / (Tf size as written × F), rounded
   to 1 decimal, where F = 65781.823 sp per bp.
   - With the exact 65781.76, 1472 of 1479 width entries in the references match. The 7 misses are all at
     x.x5 (cmr7 569.4475 is written 569.5, while cmex10 1044.4469 is written 1044.4).
   - Any F in (65781.8157, 65781.8302) matches all 1479 (`wgrid.py`). I take 65781.823, because the TJ
     experiments in 10 narrow it to (65781.820, 65781.826).
   - The constant is fitted, not derived.
9. **Td.**
   - **x:** relative to the line origin as the writer keeps it. That origin is the absolute x printed so far,
     converted back to sp and **rounded up** to a whole sp. So dx = round3((h − ceil(printed_x·K))/K).
   - **y:** the absolute y rounded, minus the absolute y printed so far, with y = page height − v **+ 2 sp**.
   - Rules use the same +2 sp. One reference rule (6ae3 p102, 7.919) needs it.
   - *Evidence:* the 1286 non-initial Td's in the references (`tdcheck*.py`):
     - x: 5 misses with ceil. Floor, round, exact and absolute rounding give 6–12.
     - y: 1 miss with +2 sp and absolute rounding, against 9 with no offset.
   - The 2 sp is fitted, not explained. Each remaining miss sits within about 1.5 sp of a 0.0005 bp
     boundary.
10. **TJ numbers.** The writer tracks where it thinks the viewer's pen is, in sp (`Tracker`):
    - **at a Td:** the pen is at the new origin, `ceil(printed x · K)`;
    - **each character** advances it by `tw + trunc(W · u − tw)`, where:
      - tw is the TeX width;
      - W is the `/Widths` value;
      - u = Tf size (4 decimals) × 65781.823 / 1000, so 655.3567 sp at 10pt;
      - the per-character error is truncated toward zero to whole sp;
    - **before a character at TeX position h:** n = round((pen − h)/u). If n ≠ 0, n is written and the pen
      becomes `h + trunc(pen − h − n·u)`. The residual is truncated toward zero.

    How it was found: lines of one glyph repeated 1200–1500 times, so that the drift kerns show the rule.
    - e5: i a W x q k at ecrm1000, cmr10, ecrm0700, cmr7 and ecrm0500.
    - e6: a–z, A–Z, 0–9 at ecrm1000.
    - e7: the same at cmr10.

    What each part rests on:
    - **Per-glyph advance.** It was measured from the period of the ±1 kerns on 116 lines. The advance is an
      integer number of sp, and `tw + trunc(W·u − tw)` gives all 116.
      - round, floor and ceil, with any F, give 45–70 wrong.
      - Narrowing F: 65781.823 gives 0 wrong, 65781.820 gives 1 and 65781.826 gives 12.
    - **Residual after a kern.** Truncating it toward zero matches all e6/e7 lines and 30 of 31 e5 lines.
      - Keeping the exact residual, or `pen −= n·u` exactly, gets only 1–3 of each set.
      - `pen −= trunc(n·u)` breaks the interword kerns in the documents (−333 against −334).
    - **Start.** ceil, against round, exact or trunc, decides the first kern of every e-line.
11. **Font resources.** There is one font object per TFM and size, named from `pdftex.map`, for example
    `ecrm1000 → SFRM1000` with `cm-super-t1.enc` and `sfrm1000.pfb`.
    - `/FirstChar`/`/LastChar` are the first and last code used.
    - `/Widths` covers the whole range, with 0 for codes the TFM lacks.
    - A re-encoded font gets `/Encoding << /Differences [...] >>`, listing only the codes used. Runs of
      consecutive codes share one number: `[ 0 /Grave 169 /copyright 178 /twosuperior ]`.
12. **FontDescriptor.** One per Type 1 file, shared by every TFM mapped to it.
    - Flags 4.
    - FontBBox from the `.pfb`.
    - Ascent = TFM height of `h`, CapHeight = height of `H`, Descent = −depth of `y`, XHeight = TFM param 5.
      Each is in 1/1000 of the design size, rounded. A missing character gives 0.
    - ItalicAngle is the `.pfb` value rounded to an integer.
    - StemV is the `.pfb` Private `/StdVW`.
    - CharSet is the union of the glyph names used.
    - *Evidence:* all 27 PostScript fonts in the references.
    - When two TFMs share a file (c484: ecrm1000 and tcrm1000 → SFRM1000), the metrics come from the
      later-numbered TFM: tcrm1000 has no h/H/y, so all three are 0. This rests on one case only.
13. **ToUnicode.** Every font gets a CMap named `TeX-<tfm>-<enc>-0`, where enc is the `.enc` file name or
    `builtin`, with the header lines exactly as the references have them.
    - It maps every code of the encoding whose glyph name has a Unicode value. Used codes alone are not
      enough.
    - A glyph name is looked up in this order:
      1. `tfm:<tfm>/<glyph>`;
      2. `<glyph>`;
      3. the name before the first `.` (`hyphen.alt`, `quotesinglbase.ts1`);
      4. `uniXXXX` / `uXXXX`.

      The values come from `glyphtounicode.tex`.
    - Runs of consecutive codes mapping to consecutive single code points become `bfrange`. Everything
      else is `bfchar`, at most 100 to a block.
    - *Evidence:* all CMaps of three references compared entry by entry (`tucheck.py`), 0 differences. The
      `tfm:` overrides are what turned the cmmi phi/phi1 and cmsy heart/diamond char boxes identical.

## Not matched yet

- **10 pages: char boxes differ (renders identical).**
  - 6 are a Td x off by 0.001 (35c2 p5; 6ae3 p14, 17, 23, 38, 57). They are all at a rounding boundary,
    within about 1.5 sp. No single origin rule or offset fixes them, and the needed correction has both
    signs, so either the origin rule above is incomplete or some TeX positions in maths differ by 1 sp from
    mine.
  - 4 are a TJ drift kern (6ae3 p127, 273, 313, 316). In each, the reference's |pen − h| is 1 sp larger
    than mine at a ±0.5-unit boundary, after an interword or font kern. Rounding the residual away from
    zero would fix these 4, but it breaks the e-lines.
  - One experiment line (e5 p16, cmr7 W) also drifts.
- **The file is not byte-identical.**
  - Fonts are embedded whole, not subset, so there are no `XXXXXX+` tags. The check strips tags, and
    renders are identical.
  - The writer uses a plain xref table, not object streams. There are no `/Info` or `/ID`, and the object
    order differs.
- **Constants with no derivation:** F = 65781.823 (8, 10) and the +2 sp vertical offset (9).
- **Not handled:** leaders (`\leaders`, `\cleaders`, `\xleaders` raise an error). Images, links and
  specials other than papersize and `\pdfcolorstack` are not handled either, because none occur in the
  inputs.
- **Not checked:**
  - Fonts outside these documents' set, including TFMs without a `.pfb` in `pdftex.map`. These would write
    a font with no program.
  - A doubly re-encoded file shared by more than two TFMs.
  - Pages with `\pdfcolorstack` push/pop. Only `set` occurs.
