"""tests/fixtures/nonembedded-times.pdf: a page in base-14 fonts it does not embed, for JudgeNonEmbeddedSnap.

Times-Italic "xaxa" 16 times, each origin a quarter pixel (400 dpi) further on in x and y, so every fraction of a pixel
occurs; and Times-Roman body lines, so the page family is Times. Its ink is the viewer's substitute's (poppler: URW's
NimbusRoman-Italic), drawn from the glyph cache at the floor of the device origin. Written by hand, stdlib only:
python3 tools/make_nonembedded_fixture.py tests/fixtures/nonembedded-times.pdf
"""
import sys

Q = 0.25 * 72 / 400                     # a quarter pixel at 400 dpi, pt
ops = []
for i in range(4):
    for j in range(4):
        n = 4 * i + j
        ops.append("BT /F1 10 Tf %.4f %.4f Td (xaxa) Tj ET" % (60 + 120 * i + n * Q, 700 - 30 * j - n * Q))
for k in range(8):
    ops.append("BT /F2 10 Tf 60 %d Td (The body of this page is set in a Times face for the judge) Tj ET" % (500 - 14 * k))
content = "\n".join(ops).encode()
objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >>"
        b" /Contents 6 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Italic /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"]
out, offs = bytearray(b"%PDF-1.4\n"), []
for i, o in enumerate(objs, 1):
    offs.append(len(out))
    out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
x = len(out)
out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
with open(sys.argv[1], "wb") as fh:
    fh.write(out)
