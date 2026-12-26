/* warp: the scan judge's line warp (inkdrill/scanjudge.py warp_columns) as one C function, loaded by ctypes.
 *
 * The monotone map of rendered column profiles onto page column profiles by dynamic time warping, each rendered
 * column (row i) limited to page columns [lo[i], hi[i]). It is warp_columns' Python loop operation for operation:
 * the same cell cost, the same transitions in the same order with the same strict comparisons (so ties fall the
 * same way), the same end cell and the same backtrack. The result must be byte-identical to the Python version,
 * which tests/test_judge.py checks over random profiles, and that is why this file is compiled with
 * -ffp-contract=off: a fused multiply-add rounds once where Python rounds twice. ALGORITHM.md has its five lines.
 *
 * Profiles are (ink share, top, bottom) per column, top < 0 for an empty column. Returns 0, -1 when memory runs
 * out, -2 when a window leaves [0, m) (the caller then uses the Python version).
 */
#include <math.h>
#include <stdlib.h>

typedef struct {
    double *D;                                       /* the cheapest path's cost per window cell, inf if unreached */
    unsigned char *how;                              /* its last move: 0 start or none, 1 diagonal, 2 up, 3 left */
    long *at;                                        /* at[i]: row i's first cell */
} table_t;

/* a rendered column a against a page column b: ink share, plus top and bottom where both have ink, plus 0.5 where
 * only one has */
static double cell_cost(const double *a, const double *b)
{
    double e = fabs(a[0] - b[0]);
    if ((a[1] < 0) != (b[1] < 0))
        return e + 0.5;
    return a[1] >= 0 ? e + (fabs(a[1] - b[1]) + fabs(a[2] - b[2])) : e + 0.0;
}

/* row i of the table from row i - 1; whether any of its cells is reached */
static int fill_row(const table_t *T, int i, const double *fr, const double *fp, const int *lo, const int *hi,
                    double step)
{
    const double INF = INFINITY;
    int l = lo[i], h = hi[i];
    double *row = T->D + T->at[i];
    unsigned char *hw = T->how + T->at[i];
    const double *prow = i ? T->D + T->at[i - 1] : NULL;
    int pl = i ? lo[i - 1] : 0, ph = i ? (hi[i - 1] > lo[i - 1] ? hi[i - 1] : lo[i - 1]) : 0;
    double left = INF;
    int any = 0;
    for (int j = l; j < h; j++) {
        double c = cell_cost(fr + 3 * i, fp + 3 * j);
        if (i == 0 && j == 0) {
            left = c;
            row[0] = c, hw[0] = 0;
            any = 1;
            continue;
        }
        double best = INF, v;
        unsigned char t = 0;
        if (i && pl <= j - 1 && j - 1 < ph && prow[j - 1 - pl] < INF)
            best = prow[j - 1 - pl], t = 1;          /* diagonal */
        v = (i && pl <= j && j < ph ? prow[j - pl] : INF) + step;
        if (v < best)
            best = v, t = 2;                         /* rendered column advances alone */
        v = left + step;
        if (v < best)
            best = v, t = 3;                         /* page column advances alone */
        left = t ? best + c : INF;
        row[j - l] = left, hw[j - l] = t;
        any |= left < INF;
    }
    return any;
}

/* from the last reached row's best end cell (nearest the diagonal on equal cost) back to (0,0): the map is the mean
 * page column of each row's path cells, the diagonal for a row the path does not cross */
static void backtrack(const table_t *T, int last, int n, int m, const int *lo, const int *hi, double step, double k,
                      long *hsum, int *hcnt, double *map, int *cells, int *ncells)
{
    const double INF = INFINITY;
    int i = last, l = lo[i], diag = (int)(i * k), j = -1;
    if (diag > m - 1)
        diag = m - 1;
    double bestv = INF;
    for (int jj = l; jj < hi[i]; jj++) {
        double d = T->D[T->at[i] + jj - l];
        if (!(d < INF))
            continue;
        double v = d + step * abs(jj - diag);
        if (j < 0 || v < bestv)
            bestv = v, j = jj;
    }
    for (;;) {
        hsum[i] += j, hcnt[i] += 1;
        if (cells) {
            cells[2 * *ncells] = i, cells[2 * *ncells + 1] = j;
            *ncells += 1;
        }
        unsigned char t = T->how[T->at[i] + j - lo[i]];
        if (i == 0 && j == 0)
            break;
        if (t == 1)
            i -= 1, j -= 1;
        else if (t == 2)
            i -= 1;
        else
            j -= 1;
    }
    for (int x = 0; x < n; x++)
        map[x] = hcnt[x] ? (double)hsum[x] / hcnt[x] : x * k;
}

int warp_columns(int n, const double *fr, int m, const double *fp, const int *lo, const int *hi, double step,
                 double k, double *map, int *cells, int *ncells)
{
    *ncells = 0;
    table_t T = {0};
    T.at = malloc(sizeof(long) * ((size_t)n + 1));
    if (!T.at)
        return -1;
    long total = 0;
    for (int i = 0; i < n; i++) {
        if (hi[i] > lo[i] && (lo[i] < 0 || hi[i] > m)) {
            free(T.at);
            return -2;                               /* a window off the page line: refused, never read */
        }
        T.at[i] = total;
        if (hi[i] > lo[i])
            total += hi[i] - lo[i];
    }
    T.at[n] = total;
    T.D = malloc(sizeof(double) * (size_t)(total ? total : 1));
    T.how = malloc((size_t)(total ? total : 1));
    long *hsum = calloc((size_t)(n ? n : 1), sizeof(long));
    int *hcnt = calloc((size_t)(n ? n : 1), sizeof(int));
    int status = -1;
    if (T.D && T.how && hsum && hcnt) {
        int last = -1;                               /* the last row with a reached cell */
        for (int i = 0; i < n; i++)
            if (hi[i] > lo[i] && fill_row(&T, i, fr, fp, lo, hi, step))
                last = i;
        if (last < 0)
            for (int x = 0; x < n; x++)
                map[x] = x * k;
        else
            backtrack(&T, last, n, m, lo, hi, step, k, hsum, hcnt, map, cells, ncells);
        status = 0;
    }
    free(T.at), free(T.D), free(T.how), free(hsum), free(hcnt);
    return status;
}
