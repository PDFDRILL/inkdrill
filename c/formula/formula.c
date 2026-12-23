/* inkcmp-formula: a rendered formula against its image, by ink (T-0179, drillgroup contracts/patentme-ink.md).
 *
 *   inkcmp-formula IMAGES READINGS [READINGS ...]
 *
 * IMAGES and each READINGS are concatenated binary PGM streams (P5, maxval 255), as ghostscript's pgmraw device writes a
 * multi-page PDF to one file: the images at their own resolution (300 dpi), the readings at twice it (600 dpi).
 * Page n of IMAGES is compared with page n of each READINGS. One output line per page, a field per READINGS:
 *
 *   <n> <r1> [<r2> ...]   a residual with 4 decimals, or NA where either page has no ink (an empty box: a reading
 *                         that did not compile, or none)
 *
 * The rule (inkdrill/formulaink.py holds the same in Python, the oracle this program is tested equal to):
 *   1. ink is a grey value below 128; both pages are cropped to their ink box;
 *   2. the reading is scaled to the image's ink HEIGHT, its aspect kept (box average, ink where at least half);
 *   3. each pixel column is a set of rows; DTW over the columns of the two, in a band of 25 % of the longer width
 *      plus the difference of the widths; a cell costs the ink of each column that is not within TOL rows of the
 *      other column's ink or its two neighbours';
 *   4. residual = the path's cost / (ink of the image + ink of the scaled reading);
 *   5. plus SCALE_WEIGHT * |ln(s / SCALE)|, s the factor of step 2 and SCALE = 0.5 the resolutions' ratio: a prior on
 *      type size (HEURISTIC), so a one-line formula blown up to a three-storey image's height is not a match.
 * An elastic alignment of columns, as im2latex's image match does (Deng et al. 2017): a producer's spacing costs
 * nothing, a wrong symbol's columns still differ. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { TOL = 2 };
static const double SCALE = 0.5, SCALE_WEIGHT = 0.15;   /* step 5; formulaink.SCALE, formulaink.SCALE_WEIGHT */

typedef struct { int w, h; unsigned char *ink; } Mask;   /* ink[y*w+x] in {0,1} */

static int skip_ws(FILE *f) {
  int c;
  for (;;) {
    c = fgetc(f);
    if (c == '#') { while (c != '\n' && c != EOF) c = fgetc(f); continue; }
    if (c == ' ' || c == '\t' || c == '\n' || c == '\r') continue;
    return c;
  }
}

static int read_int(FILE *f, int *v) {
  int c = skip_ws(f), n = 0, any = 0;
  while (c >= '0' && c <= '9') { n = n * 10 + (c - '0'); any = 1; c = fgetc(f); }
  *v = n;
  return any ? 0 : -1;          /* the one whitespace after the number is consumed with c */
}

/* 1 a page, 0 end of stream, -1 malformed */
static int read_pgm(FILE *f, Mask *m) {
  int c = skip_ws(f);
  if (c == EOF) return 0;
  if (c != 'P' || fgetc(f) != '5') return -1;
  int w, h, mx;
  if (read_int(f, &w) || read_int(f, &h) || read_int(f, &mx) || mx != 255 || w <= 0 || h <= 0) return -1;
  size_t n = (size_t)w * (size_t)h;
  unsigned char *px = malloc(n);
  if (!px || fread(px, 1, n, f) != n) { free(px); return -1; }
  for (size_t i = 0; i < n; i++) px[i] = px[i] < 128;
  m->w = w; m->h = h; m->ink = px;
  return 1;
}

/* the ink box, cropped; 0 when there is no ink */
static int crop(const Mask *m, Mask *o) {
  int x0 = m->w, y0 = m->h, x1 = -1, y1 = -1;
  for (int y = 0; y < m->h; y++)
    for (int x = 0; x < m->w; x++)
      if (m->ink[(size_t)y * m->w + x]) {
        if (x < x0) x0 = x;
        if (x > x1) x1 = x;
        if (y < y0) y0 = y;
        if (y > y1) y1 = y;
      }
  if (x1 < 0) return 0;
  o->w = x1 - x0 + 1; o->h = y1 - y0 + 1;
  o->ink = malloc((size_t)o->w * o->h);
  for (int y = 0; y < o->h; y++) memcpy(o->ink + (size_t)y * o->w, m->ink + (size_t)(y + y0) * m->w + x0, o->w);
  return 1;
}

/* box average onto W x H, ink where at least half: formulaink.resample */
static void resample(const Mask *m, int W, int H, Mask *o) {
  double sx = (double)m->w / W, sy = (double)m->h / H;
  o->w = W; o->h = H; o->ink = malloc((size_t)W * H);
  for (int Y = 0; Y < H; Y++) {
    int y0 = (int)(Y * sy), y1 = (int)((Y + 1) * sy);
    if (y1 < y0 + 1) y1 = y0 + 1;
    if (y1 > m->h) y1 = m->h;
    for (int X = 0; X < W; X++) {
      int x0 = (int)(X * sx), x1 = (int)((X + 1) * sx);
      if (x1 < x0 + 1) x1 = x0 + 1;
      if (x1 > m->w) x1 = m->w;
      long n = 0, s = 0;
      for (int y = y0; y < y1; y++)
        for (int x = x0; x < x1; x++) { n++; s += m->ink[(size_t)y * m->w + x]; }
      o->ink[(size_t)Y * W + X] = n > 0 && 2 * s >= n;
    }
  }
}

/* columns as bit sets of rows, nw 64-bit words each */
static uint64_t *columns(const Mask *m, int nw) {
  uint64_t *c = calloc((size_t)m->w * nw, sizeof *c);
  for (int y = 0; y < m->h; y++)
    for (int x = 0; x < m->w; x++)
      if (m->ink[(size_t)y * m->w + x]) c[(size_t)x * nw + y / 64] |= (uint64_t)1 << (y % 64);
  return c;
}

/* each column dilated by TOL rows, then joined with its two neighbours (from the row-dilated columns) */
static uint64_t *dilated(const uint64_t *c, int w, int h, int nw) {
  uint64_t *v = calloc((size_t)w * nw, sizeof *v), *o = calloc((size_t)w * nw, sizeof *o);
  for (int x = 0; x < w; x++) {
    const uint64_t *s = c + (size_t)x * nw;
    uint64_t *d = v + (size_t)x * nw;
    for (int i = 0; i < nw; i++) d[i] = s[i];
    for (int k = 1; k <= TOL; k++)
      for (int i = 0; i < nw; i++) {
        uint64_t up = s[i] << k | (i > 0 ? s[i - 1] >> (64 - k) : 0);      /* row y -> y+k */
        uint64_t dn = s[i] >> k | (i + 1 < nw ? s[i + 1] << (64 - k) : 0); /* row y -> y-k */
        d[i] |= up | dn;
      }
    if (h % 64) d[nw - 1] &= ((uint64_t)1 << (h % 64)) - 1;
  }
  for (int x = 0; x < w; x++)
    for (int i = 0; i < nw; i++)
      o[(size_t)x * nw + i] = v[(size_t)x * nw + i] | (x > 0 ? v[(size_t)(x - 1) * nw + i] : 0)
                              | (x + 1 < w ? v[(size_t)(x + 1) * nw + i] : 0);
  free(v);
  return o;
}

/* the DTW of step 3 over a precomputed image side. No early stop: each pair is compared once and its residual is the
 * output, so a bound against a best-so-far has nothing to reject (audit-numerical-efficiency section 3 considered) */
/* the image side of one page, computed once and shared by every reading (audit-numerical-efficiency section 9) */
typedef struct Side { Mask c; int nw; uint64_t *a, *da; int64_t ink; } Side;

static void side_free(Side *s) { free(s->c.ink); free(s->a); free(s->da); }

static double elastic(const Side *S, const Mask *R) {
  int nw = S->nw, n = S->c.w, m = R->w;
  const uint64_t *a = S->a, *da = S->da;
  uint64_t *b = columns(R, nw), *db = dilated(b, m, R->h, nw);
  int band = (int)(0.25 * (n > m ? n : m)) + abs(n - m);
  const int64_t INF = INT64_MAX / 4;
  int64_t *prev = malloc((size_t)(m + 1) * sizeof *prev), *cur = malloc((size_t)(m + 1) * sizeof *cur);
  for (int j = 0; j <= m; j++) prev[j] = INF;
  prev[0] = 0;
  for (int i = 1; i <= n; i++) {
    for (int j = 0; j <= m; j++) cur[j] = INF;
    int mid = (int)((double)((int64_t)i * m) / n);
    int lo = mid - band < 1 ? 1 : mid - band, hi = mid + band > m ? m : mid + band;
    const uint64_t *ai = a + (size_t)(i - 1) * nw, *dai = da + (size_t)(i - 1) * nw;
    for (int j = lo; j <= hi; j++) {
      const uint64_t *bj = b + (size_t)(j - 1) * nw, *dbj = db + (size_t)(j - 1) * nw;
      int64_t c = 0;
      for (int k = 0; k < nw; k++) c += __builtin_popcountll(ai[k] & ~dbj[k]) + __builtin_popcountll(bj[k] & ~dai[k]);
      int64_t best = prev[j - 1];
      if (prev[j] < best) best = prev[j];
      if (cur[j - 1] < best) best = cur[j - 1];
      cur[j] = best + c;
    }
    int64_t *t = prev; prev = cur; cur = t;
  }
  int64_t ink = S->ink;
  for (size_t k = 0; k < (size_t)m * nw; k++) ink += __builtin_popcountll(b[k]);
  double r = (double)prev[m] / (double)(ink > 1 ? ink : 1);
  free(b); free(db); free(prev); free(cur);
  return r;
}

/* step 5: SCALE_WEIGHT * |ln(s / SCALE)|, s = image ink height / reading ink height (formulaink.scale_term) */
static double scale_term(int h_image, int h_reading) {
  return SCALE_WEIGHT * fabs(log((double)h_image / h_reading / SCALE));
}

int main(int argc, char **argv) {
  if (argc < 3) { fputs("usage: inkcmp-formula IMAGES.pgm READINGS.pgm [READINGS.pgm ...]\n", stderr); return 2; }
  int nr = argc - 2;
  FILE *fi = fopen(argv[1], "rb"), **fr = calloc((size_t)nr, sizeof *fr);
  if (!fi) { fprintf(stderr, "inkcmp-formula: cannot open %s\n", argv[1]); return 2; }
  for (int k = 0; k < nr; k++)
    if (!(fr[k] = fopen(argv[2 + k], "rb"))) { fprintf(stderr, "inkcmp-formula: cannot open %s\n", argv[2 + k]); return 2; }
  static char obuf[1 << 16]; setvbuf(stdout, obuf, _IOFBF, sizeof obuf);
  for (int page = 1;; page++) {
    Mask I;
    int ri = read_pgm(fi, &I);
    if (ri < 0) { fprintf(stderr, "inkcmp-formula: page %d of %s: malformed PGM\n", page, argv[1]); return 3; }
    Side S = {0};
    int has = ri == 1 && crop(&I, &S.c);
    if (has) {
      S.nw = (S.c.h + 63) / 64;
      S.a = columns(&S.c, S.nw);
      S.da = dilated(S.a, S.c.w, S.c.h, S.nw);
      for (size_t k = 0; k < (size_t)S.c.w * S.nw; k++) S.ink += __builtin_popcountll(S.a[k]);
    }
    int ended = 0;
    for (int k = 0; k < nr; k++) {
      Mask R, Rc, Rs;
      int rr = read_pgm(fr[k], &R);
      if (rr < 0) { fprintf(stderr, "inkcmp-formula: page %d of %s: malformed PGM\n", page, argv[2 + k]); return 3; }
      if ((rr == 0) != (ri == 0)) { fprintf(stderr, "inkcmp-formula: %s and %s differ in pages\n", argv[1], argv[2 + k]); return 3; }
      if (rr == 0) { ended = 1; continue; }
      fputs(k ? " " : "", stdout);
      if (k == 0) printf("%d ", page);
      if (has && crop(&R, &Rc)) {
        int W = (int)nearbyint((double)Rc.w * S.c.h / Rc.h);   /* half to even, as Python's round() */
        if (W < 1) W = 1;
        resample(&Rc, W, S.c.h, &Rs);
        printf("%.4f", elastic(&S, &Rs) + scale_term(S.c.h, Rc.h));
        free(Rs.ink); free(Rc.ink);
      } else {
        fputs("NA", stdout);
      }
      free(R.ink);
    }
    if (ended) break;
    putchar('\n');
    free(I.ink); side_free(&S);
  }
  if (fflush(stdout) || ferror(stdout)) { fputs("inkcmp-formula: write error\n", stderr); return 3; }
  return 0;
}
