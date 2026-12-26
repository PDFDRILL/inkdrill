/* label: the scan judge's ink components (inkdrill/scanjudge.py components) as one C function, loaded by ctypes.
 *
 * nest.ink_only's ink pass over a 0xFF-ink / 0x00-background mask, in C: maximal runs per row, joined across
 * consecutive rows where they touch under 8-connectivity (union-find), and per component its box, its area and
 * its cycle count -- the run graph's cycle rank, edges - runs + 1, which is what nest reports as its holes. The
 * components come in raster order of their first pixel, nest's region ids. It is inkdrill's own run sweep, not a
 * reader's labeller: drillgroup DESIGN.md D-5 keeps the measure's labeller independent of the reader (L7).
 * tests/test_judge.py holds it equal to nest.ink_only, field for field. ALGORITHM.md has its five lines.
 *
 * out: 6 ints per component (x0, y0, x1, y1 inclusive, area, cycles), at most cap components. Returns the number
 * of components, -1 when memory runs out or the runs outgrow an int, -2 when there are more than cap (the caller
 * then gives more room, or uses nest). Nothing is ever cut.
 */
#include <limits.h>
#include <stdlib.h>
#include <string.h>

enum { RUNS_FIRST = 1024 };                         /* the run array's first capacity; it doubles from there */

typedef struct { int line, lo, hi; } run_t;

typedef struct {
    run_t *run;
    long n, cap;
    long *start;                                     /* start[y]: row y's first run; start[height] = n */
} runs_t;

static int find(int *up, int a)
{
    while (up[a] != a) {
        up[a] = up[up[a]];
        a = up[a];
    }
    return a;
}

/* one scan of the pixels: every row's maximal runs, in raster order. 0, or -1 when memory runs out */
static int runs_collect(const unsigned char *data, int width, int height, long first, runs_t *R)
{
    R->n = 0, R->cap = first;
    R->run = malloc(sizeof(run_t) * (size_t)R->cap);
    R->start = malloc(sizeof(long) * ((size_t)height + 1));
    if (!R->run || !R->start)
        return -1;
    for (int y = 0; y < height; y++) {
        R->start[y] = R->n;
        const unsigned char *row = data + (size_t)y * width;
        for (int x = 0; x < width;) {
            const unsigned char *p = memchr(row + x, 0xFF, (size_t)(width - x));
            if (!p)
                break;
            int lo = (int)(p - row), hi = lo;
            while (hi + 1 < width && row[hi + 1])
                hi++;
            if (R->n == R->cap) {                    /* grow: the index n is kept, no pointer crosses this */
                if (R->cap > INT_MAX / 2)
                    return -1;                       /* union-find indexes runs by int */
                run_t *g = realloc(R->run, sizeof(run_t) * (size_t)(2 * R->cap));
                if (!g)
                    return -1;
                R->run = g, R->cap *= 2;
            }
            R->run[R->n].line = y, R->run[R->n].lo = lo, R->run[R->n].hi = hi;
            R->n++;
            x = hi + 1;
        }
    }
    R->start[height] = R->n;
    return 0;
}

/* each pair of consecutive rows merged as two sorted lists: every touching pair of runs is one edge, counted on the
 * lower run, and joins the two in union-find with the lower index as root */
static void rows_join(const runs_t *R, int height, int *up, long *edges)
{
    const run_t *run = R->run;
    for (long i = 0; i < R->n; i++)
        up[i] = (int)i, edges[i] = 0;
    for (int y = 1; y < height; y++) {
        long a = R->start[y - 1], ae = R->start[y], b = R->start[y], be = R->start[y + 1];
        while (a < ae && b < be) {
            if (run[a].lo <= run[b].hi + 1 && run[b].lo <= run[a].hi + 1) {
                int ra = find(up, (int)a), rb = find(up, (int)b);
                if (ra < rb)
                    up[rb] = ra;
                else if (rb < ra)
                    up[ra] = rb;
                edges[b]++;
            }
            if (run[a].hi < run[b].hi)               /* the run that ends first can touch nothing further on */
                a++;
            else
                b++;
        }
    }
}

/* per component, in order of its root (its first run in raster order): box, area, runs - edges. The count, or -2
 * when there are more than cap */
static long components_sum(const runs_t *R, int *up, const long *edges, int *slot, long *nv, long *ne, int *out,
                           long cap)
{
    long ncomp = 0;
    for (long i = 0; i < R->n; i++) {
        const run_t *r = &R->run[i];
        int root = find(up, (int)i);
        if (root == i) {
            if (ncomp >= cap)
                return -2;
            slot[i] = (int)ncomp;
            int *o = out + 6 * ncomp;
            o[0] = r->lo, o[1] = r->line, o[2] = r->hi, o[3] = r->line, o[4] = 0, o[5] = 0;
            nv[ncomp] = 0, ne[ncomp] = 0;
            ncomp++;
        }
        int s = slot[root];
        int *o = out + 6 * s;
        if (r->lo < o[0]) o[0] = r->lo;
        if (r->hi > o[2]) o[2] = r->hi;
        o[3] = r->line;                              /* runs come in raster order: the last is the lowest */
        o[4] += r->hi - r->lo + 1;
        nv[s] += 1, ne[s] += edges[i];
    }
    for (long s = 0; s < ncomp; s++)
        out[6 * s + 5] = (int)(ne[s] - nv[s] + 1);
    return ncomp;
}

/* label_components with the run array's first capacity given: the tests grow it on an exact run */
long label_components_from(const unsigned char *data, int width, int height, int *out, long cap, long first)
{
    runs_t R = {0};
    long status = -1;
    if (first < 1 || runs_collect(data, width, height, first, &R) < 0) {
        free(R.run), free(R.start);
        return -1;
    }
    size_t n = (size_t)(R.n ? R.n : 1);
    int *up = malloc(sizeof(int) * n), *slot = malloc(sizeof(int) * n);
    long *edges = malloc(sizeof(long) * n), *nv = malloc(sizeof(long) * n), *ne = malloc(sizeof(long) * n);
    if (up && slot && edges && nv && ne) {
        rows_join(&R, height, up, edges);
        status = components_sum(&R, up, edges, slot, nv, ne, out, cap);
    }
    free(R.run), free(R.start), free(up), free(slot), free(edges), free(nv), free(ne);
    return status;
}

long label_components(const unsigned char *data, int width, int height, int *out, long cap)
{
    return label_components_from(data, width, height, out, cap, RUNS_FIRST);
}
