/* shape.c: classify.normalise (inkdrill/classify.py) over many component boxes of one page mask, in one call
 * (ALGORITHM.md). Loaded by inkdrill/scanjudge.py through ctypes; Python's normalise stays the fallback and the oracle
 * (tests-c/test_shape.py). */
#include <stdint.h>
#include <string.h>

#define WORDS 3                                 /* 192 bits: grid * grid must fit */

/* whether any byte of row y, columns [x0, x1), is ink */
static int row_inked(const unsigned char *data, long W, long y, long x0, long x1)
{
    const unsigned char *p = data + y * W + x0;
    for (long x = x0; x < x1; x++, p++)
        if (*p)
            return 1;
    return 0;
}

/* one box (bx0, by0) .. (bx0 + w, by0 + h) into out[WORDS], classify.normalise's cells and bit order */
static void box_bits(const unsigned char *data, long W, long bx0, long by0, long w, long h, int grid, uint64_t *out)
{
    memset(out, 0, WORDS * sizeof *out);
    if (w == 0 || h == 0)                       /* else a cell of one pixel would stand outside the box */
        return;
    int bit = 0;
    for (int j = 0; j < grid; j++) {
        long y0 = j * h / grid, y1 = (j + 1) * h / grid;
        if (y1 < y0 + 1)
            y1 = y0 + 1;                        /* never past h: y0 < h, as x0 < w below */
        for (int i = 0; i < grid; i++, bit++) {
            long x0 = i * w / grid, x1 = (i + 1) * w / grid;
            if (x1 < x0 + 1)
                x1 = x0 + 1;
            for (long y = y0; y < y1; y++)
                if (row_inked(data, W, by0 + y, bx0 + x0, bx0 + x1)) {
                    out[bit >> 6] |= (uint64_t)1 << (bit & 63);
                    break;
                }
        }
    }
}

/* boxes[4 k .. 4 k + 3] = x0, y0, x1, y1 (end exclusive) -> out[WORDS k ..]; returns n, or -1 (nothing written) when
 * a box leaves the mask, is inverted, or grid * grid exceeds 64 * WORDS */
long shape_normalise(const unsigned char *data, int W, int H, const int *boxes, long n, int grid, uint64_t *out)
{
    if (grid < 1 || grid * grid > 64 * WORDS || W < 0 || H < 0 || n < 0)
        return -1;
    for (long k = 0; k < n; k++) {
        const int *b = boxes + 4 * k;
        if (b[0] < 0 || b[1] < 0 || b[2] < b[0] || b[3] < b[1] || b[2] > W || b[3] > H)
            return -1;
    }
    for (long k = 0; k < n; k++) {
        const int *b = boxes + 4 * k;
        box_bits(data, W, b[0], b[1], b[2] - b[0], b[3] - b[1], grid, out + WORDS * k);
    }
    return n;
}
