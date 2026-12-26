/* label: the scan judge's ink components (inkdrill/scanjudge.py components) as one C function, loaded by ctypes.
 *
 * nest.ink_only's ink pass over a 0xFF-ink / 0x00-background mask, in C: maximal runs per row, joined across
 * consecutive rows where they touch under 8-connectivity (union-find), and per component its box, its area and
 * its cycle count -- the run graph's cycle rank, edges - runs + 1, which is what nest reports as its holes. The
 * components come in raster order of their first pixel, nest's region ids. It is inkdrill's own run sweep, not a
 * reader's labeller: drillgroup DESIGN.md D-5 keeps the measure's labeller independent of the reader (L7).
 * tests/test_judge.py holds it equal to nest.ink_only, field for field.
 *
 * out: 6 ints per component (x0, y0, x1, y1 inclusive, area, cycles), at most cap components. Returns the number
 * of components, -1 when memory runs out, -2 when there are more than cap (the caller then uses nest).
 */
#include <stdlib.h>
#include <string.h>

typedef struct { int line, lo, hi; } run_t;

static int find(int *up, int a)
{
    while (up[a] != a) {
        up[a] = up[up[a]];
        a = up[a];
    }
    return a;
}

long label_components(const unsigned char *data, int width, int height, int *out, long cap)
{
    long nruns = 0;
    for (int y = 0; y < height; y++) {              /* count the runs first: one allocation */
        const unsigned char *row = data + (size_t)y * width;
        for (int x = 0; x < width;) {
            const unsigned char *p = memchr(row + x, 0xFF, (size_t)(width - x));
            if (!p)
                break;
            int lo = (int)(p - row), hi = lo;
            while (hi + 1 < width && row[hi + 1])
                hi++;
            nruns++;
            x = hi + 1;
        }
    }
    run_t *runs = malloc(sizeof(run_t) * (size_t)(nruns ? nruns : 1));
    int *up = malloc(sizeof(int) * (size_t)(nruns ? nruns : 1));
    long *edges = calloc((size_t)(nruns ? nruns : 1), sizeof(long));
    long *start = malloc(sizeof(long) * (size_t)(height + 1));
    if (!runs || !up || !edges || !start) {
        free(runs), free(up), free(edges), free(start);
        return -1;
    }
    long r = 0;
    for (int y = 0; y < height; y++) {
        start[y] = r;
        const unsigned char *row = data + (size_t)y * width;
        for (int x = 0; x < width;) {
            const unsigned char *p = memchr(row + x, 0xFF, (size_t)(width - x));
            if (!p)
                break;
            int lo = (int)(p - row), hi = lo;
            while (hi + 1 < width && row[hi + 1])
                hi++;
            runs[r].line = y, runs[r].lo = lo, runs[r].hi = hi;
            up[r] = (int)r;
            r++;
            x = hi + 1;
        }
    }
    start[height] = r;
    long nedges_total = 0;
    for (int y = 1; y < height; y++) {              /* each touching pair of runs on rows y-1, y: one edge */
        long a = start[y - 1], ae = start[y], b = start[y], be = start[y + 1];
        while (a < ae && b < be) {
            if (runs[a].lo <= runs[b].hi + 1 && runs[b].lo <= runs[a].hi + 1) {
                int ra = find(up, (int)a), rb = find(up, (int)b);
                if (ra != rb) {                      /* the lower index stays root: raster order of first runs */
                    if (ra < rb)
                        up[rb] = ra;
                    else
                        up[ra] = rb;
                }
                edges[b]++;                          /* counted on the lower run, summed per component below */
                nedges_total++;
            }
            if (runs[a].hi < runs[b].hi)
                a++;
            else
                b++;
        }
    }
    (void)nedges_total;
    /* per component, by its root (its first run in raster order): box, area, runs, edges */
    long ncomp = 0;
    int *slot = malloc(sizeof(int) * (size_t)(nruns ? nruns : 1));
    long *nv = calloc((size_t)(nruns ? nruns : 1), sizeof(long));
    long *ne = calloc((size_t)(nruns ? nruns : 1), sizeof(long));
    if (!slot || !nv || !ne) {
        free(runs), free(up), free(edges), free(start), free(slot), free(nv), free(ne);
        return -1;
    }
    long status = 0;
    for (long i = 0; i < nruns; i++) {
        int root = find(up, (int)i);
        if (root == i) {                             /* roots appear in raster order of their first run */
            if (ncomp >= cap) {
                status = -2;
                break;
            }
            slot[i] = (int)ncomp;
            int *o = out + 6 * ncomp;
            o[0] = runs[i].lo, o[1] = runs[i].line, o[2] = runs[i].hi, o[3] = runs[i].line, o[4] = 0, o[5] = 0;
            ncomp++;
        }
        int s = slot[root];
        int *o = out + 6 * s;
        if (runs[i].lo < o[0]) o[0] = runs[i].lo;
        if (runs[i].hi > o[2]) o[2] = runs[i].hi;
        if (runs[i].line > o[3]) o[3] = runs[i].line;
        o[4] += runs[i].hi - runs[i].lo + 1;
        nv[s] += 1;
        ne[s] += edges[i];
    }
    if (status == 0)
        for (long s = 0; s < ncomp; s++)
            out[6 * s + 5] = (int)(ne[s] - nv[s] + 1);
    free(runs), free(up), free(edges), free(start), free(slot), free(nv), free(ne);
    return status ? status : ncomp;
}
