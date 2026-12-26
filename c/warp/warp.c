/* warp: the scan judge's line warp (inkdrill/scanjudge.py warp_columns) as one C function, loaded by ctypes.
 *
 * The monotone map of rendered column profiles onto page column profiles by dynamic time warping, each rendered
 * column (row i) limited to page columns [lo[i], hi[i]). It is warp_columns' Python loop operation for operation:
 * the same cell cost, the same transitions in the same order with the same strict comparisons (so ties fall the
 * same way), the same end cell and the same backtrack. The result must be byte-identical to the Python version,
 * which tests/test_judge.py checks over random profiles, and that is why this file is compiled with
 * -ffp-contract=off: a fused multiply-add rounds once where Python rounds twice.
 *
 * Profiles are (ink share, top, bottom) per column, top < 0 for an empty column. Returns 0, or -1 when memory runs
 * out (the caller then uses the Python version).
 */
#include <math.h>
#include <stdlib.h>

int warp_columns(int n, const double *fr, int m, const double *fp, const int *lo, const int *hi, double step,
                 double k, double *map, int *cells, int *ncells)
{
    long *at = malloc(sizeof(long) * (size_t)(n + 1));
    if (!at)
        return -1;
    long total = 0;
    for (int i = 0; i < n; i++) {
        at[i] = total;
        if (hi[i] > lo[i])
            total += hi[i] - lo[i];
    }
    at[n] = total;
    double *D = malloc(sizeof(double) * (size_t)(total ? total : 1));
    unsigned char *how = malloc((size_t)(total ? total : 1));
    long *hsum = calloc((size_t)(n ? n : 1), sizeof(long));
    int *hcnt = calloc((size_t)(n ? n : 1), sizeof(int));
    if (!D || !how || !hsum || !hcnt) {
        free(at), free(D), free(how), free(hsum), free(hcnt);
        return -1;
    }
    const double INF = INFINITY;
    int last = -1;                                   /* the last row with a reached cell */
    for (int i = 0; i < n; i++) {
        int l = lo[i], h = hi[i];
        if (h <= l)
            continue;
        double a0 = fr[3 * i], a1 = fr[3 * i + 1], a2 = fr[3 * i + 2];
        double *row = D + at[i];
        unsigned char *hw = how + at[i];
        const double *prow = i ? D + at[i - 1] : NULL;
        int pl = i ? lo[i - 1] : 0, ph = i ? (hi[i - 1] > lo[i - 1] ? hi[i - 1] : lo[i - 1]) : 0;
        double left = INF;
        int any = 0;
        for (int j = l; j < h; j++) {
            double b0 = fp[3 * j], b1 = fp[3 * j + 1], b2 = fp[3 * j + 2];
            double e = fabs(a0 - b0), c;
            if ((a1 < 0) != (b1 < 0))
                c = e + 0.5;
            else
                c = a1 >= 0 ? e + (fabs(a1 - b1) + fabs(a2 - b2)) : e + 0.0;
            if (i == 0 && j == 0) {
                left = c;
                row[0] = c, hw[0] = 0;
                any = 1;
                continue;
            }
            double best = INF, v;
            unsigned char t = 0;
            if (i && pl <= j - 1 && j - 1 < ph && prow[j - 1 - pl] < INF)
                best = prow[j - 1 - pl], t = 1;      /* diagonal */
            v = (i && pl <= j && j < ph ? prow[j - pl] : INF) + step;
            if (v < best)
                best = v, t = 2;                     /* rendered column advances alone */
            v = left + step;
            if (v < best)
                best = v, t = 3;                     /* page column advances alone */
            left = t ? best + c : INF;
            row[j - l] = left, hw[j - l] = t;
            any |= left < INF;
        }
        if (any)
            last = i;
    }
    int status = 0;
    *ncells = 0;
    if (last < 0) {
        for (int x = 0; x < n; x++)
            map[x] = x * k;
    } else {
        int i = last, l = lo[i], diag = (int)(i * k), j = -1;
        if (diag > m - 1)
            diag = m - 1;
        double bestv = INF;
        for (int jj = l; jj < hi[i]; jj++) {
            double d = D[at[i] + jj - l];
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
            unsigned char t = how[at[i] + j - lo[i]];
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
    free(at), free(D), free(how), free(hsum), free(hcnt);
    return status;
}
