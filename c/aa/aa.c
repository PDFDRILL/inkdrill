/* c/aa/aa.c -- polygons to coverage by signed-area accumulation (ALGORITHM.md "c/aa/aa.c"), loaded by
   inkdrill/aarender.py through ctypes; its Python loop is the fallback and the oracle.

   aa_coverage(xy, starts, ncont, w, h, out): xy holds 2*n doubles (x0 y0 x1 y1 ..) of every contour, contour c running
   from point starts[c] to starts[c+1]-1 (starts has ncont+1 entries) and closed back to its first point. out: w*h
   floats, each pixel's covered area in [0, 1]. Points are clamped into the canvas. Returns 0, or -1 on bad input. */
#include <math.h>
#include <stdlib.h>
#include <string.h>

static void line(float *a, int w, int h, double x0, double y0, double x1, double y1) {
  if (y0 == y1) return;
  double dir = 1.0;
  if (y0 > y1) { double t = x0; x0 = x1; x1 = t; t = y0; y0 = y1; y1 = t; dir = -1.0; }
  double dxdy = (x1 - x0) / (y1 - y0);
  int ylo = (int)floor(y0), yhi = (int)ceil(y1);
  if (yhi > h) yhi = h;
  for (int y = ylo < 0 ? 0 : ylo; y < yhi; y++) {
    double top = y > y0 ? y : y0, bot = y + 1 < y1 ? y + 1 : y1;
    double xs = x0 + (top - y0) * dxdy, xe = x0 + (bot - y0) * dxdy;
    double d = (bot - top) * dir, lo = xs < xe ? xs : xe, hi = xs < xe ? xe : xs;
    double lof = floor(lo), hic = ceil(hi);
    int li = (int)lof, hiI = (int)hic;
    float *row = a + (size_t)y * (size_t)(w + 1);
    if (hiI <= li + 1) {                              /* within one pixel column */
      double xm = 0.5 * (xs + xe) - lof;
      row[li] += (float)(d - d * xm);
      row[li + 1] += (float)(d * xm);
    } else {                                          /* across columns: trapezoid areas per column */
      double s = 1.0 / (hi - lo), f0 = lo - lof, a0 = 0.5 * s * (1.0 - f0) * (1.0 - f0);
      double f1 = hi - hic + 1.0, am = 0.5 * s * f1 * f1;
      row[li] += (float)(d * a0);
      if (hiI == li + 2) {
        row[li + 1] += (float)(d * (1.0 - a0 - am));
      } else {
        double a1 = s * (1.5 - f0);
        row[li + 1] += (float)(d * (a1 - a0));
        for (int xi = li + 2; xi < hiI - 1; xi++) row[xi] += (float)(d * s);
        double a2 = a1 + (hiI - li - 3) * s;
        row[hiI - 1] += (float)(d * (1.0 - a2 - am));
      }
      row[hiI] += (float)(d * am);
    }
  }
}

static double clampd(double v, double lo, double hi) { return v < lo ? lo : v > hi ? hi : v; }

int aa_coverage(const double *xy, const int *starts, int ncont, int w, int h, float *out) {
  if (!xy || !starts || !out || w <= 0 || h <= 0 || ncont < 0) return -1;
  float *a = calloc((size_t)(w + 1) * (size_t)h + 1, sizeof *a);   /* one cell past each row's end */
  if (!a) return -1;
  for (int c = 0; c < ncont; c++) {
    int s = starts[c], e = starts[c + 1];
    for (int i = s; i < e; i++) {
      int j = i + 1 < e ? i + 1 : s;
      line(a, w, h, clampd(xy[2 * i], 0, w - 1e-9), clampd(xy[2 * i + 1], 0, h),
           clampd(xy[2 * j], 0, w - 1e-9), clampd(xy[2 * j + 1], 0, h));
    }
  }
  for (int y = 0; y < h; y++) {                       /* each row's areas sum to zero over its w+1 cells */
    double acc = 0.0;
    const float *row = a + (size_t)y * (size_t)(w + 1);
    for (int x = 0; x < w; x++) {
      acc += row[x];
      double v = fabs(acc);
      out[(size_t)y * (size_t)w + x] = (float)(v > 1.0 ? 1.0 : v);
    }
  }
  free(a);
  return 0;
}

/* aa_scan(cov, w, h, seed, paper, ink, sigma, noise, speckle, out): one print-scan model over a coverage page.
   grey = paper - cov * (paper - ink); a separable Gaussian blur of radius 3 sigma; plus Gaussian noise of sd
   `noise` grey levels (xorshift64* and Box-Muller, seeded); speckle: each pixel turns black with probability
   `speckle`. out: w*h bytes. Same seed, same bytes. Returns 0, or -1 on bad input. */
static unsigned long long rng_next(unsigned long long *s) {
  unsigned long long x = *s;
  x ^= x >> 12; x ^= x << 25; x ^= x >> 27; *s = x;
  return x * 2685821657736338717ULL;
}
static double rng_unit(unsigned long long *s) { return ((rng_next(s) >> 11) + 0.5) * (1.0 / 9007199254740992.0); }

static void blur_pass(const float *in, float *out, int w, int h, const float *k, int r, int dx, int dy) {
  for (int y = 0; y < h; y++)
    for (int x = 0; x < w; x++) {
      double acc = 0.0;
      for (int i = -r; i <= r; i++) {
        int xx = x + i * dx, yy = y + i * dy;
        xx = xx < 0 ? 0 : xx >= w ? w - 1 : xx;
        yy = yy < 0 ? 0 : yy >= h ? h - 1 : yy;
        acc += k[i + r] * in[(size_t)yy * (size_t)w + xx];
      }
      out[(size_t)y * (size_t)w + x] = (float)acc;
    }
}

int aa_scan(const float *cov, int w, int h, unsigned long long seed, double paper, double ink, double sigma,
            double noise, double speckle, unsigned char *out) {
  if (!cov || !out || w <= 0 || h <= 0 || sigma < 0) return -1;
  size_t n = (size_t)w * (size_t)h;
  float *a = malloc(n * sizeof *a), *b = malloc(n * sizeof *b);
  int r = (int)ceil(3.0 * sigma);
  float *k = malloc((size_t)(2 * r + 1) * sizeof *k);
  if (!a || !b || !k) { free(a); free(b); free(k); return -1; }
  for (size_t i = 0; i < n; i++) a[i] = (float)(paper - cov[i] * (paper - ink));
  double ks = 0.0;
  for (int i = -r; i <= r; i++) { k[i + r] = (float)(sigma > 0 ? exp(-0.5 * i * i / (sigma * sigma)) : 1.0); ks += k[i + r]; }
  for (int i = 0; i <= 2 * r; i++) k[i] = (float)(k[i] / ks);
  if (r > 0) { blur_pass(a, b, w, h, k, r, 1, 0); blur_pass(b, a, w, h, k, r, 0, 1); }
  unsigned long long s = seed ? seed : 0x9E3779B97F4A7C15ULL;
  for (size_t i = 0; i < n; i++) {
    double u1 = rng_unit(&s), u2 = rng_unit(&s), v = a[i] + noise * sqrt(-2.0 * log(u1)) * cos(6.283185307179586 * u2);
    if (rng_unit(&s) < speckle) v = ink;
    out[i] = (unsigned char)(v < 0 ? 0 : v > 255 ? 255 : (int)(v + 0.5));
  }
  free(a); free(b); free(k);
  return 0;
}

/* aa_jpeg(in, w, h, quality, out): a baseline JPEG's quantisation loss (ALGORITHM.md "aa_jpeg"): 8 x 8 DCT-II,
   the IJG luminance table scaled to `quality`, rounding, the inverse. Returns 0, or -1 on bad input. */
static const int JPEG_LUMA[64] = {
  16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
  14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
  49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99};

int aa_jpeg(const unsigned char *in, int w, int h, int quality, unsigned char *out) {
  if (!in || !out || w <= 0 || h <= 0 || quality < 1 || quality > 100) return -1;
  int scale = quality < 50 ? 5000 / quality : 200 - 2 * quality;
  double q[64], c[8][8];
  for (int i = 0; i < 64; i++) {
    int t = (JPEG_LUMA[i] * scale + 50) / 100;
    q[i] = t < 1 ? 1 : t > 255 ? 255 : t;
  }
  for (int u = 0; u < 8; u++)
    for (int x = 0; x < 8; x++)
      c[u][x] = (u == 0 ? sqrt(0.125) : 0.5) * cos((2 * x + 1) * u * 3.141592653589793 / 16.0);
  for (int by = 0; by < h; by += 8)
    for (int bx = 0; bx < w; bx += 8) {
      double blk[8][8], tmp[8][8], co[8][8];
      for (int y = 0; y < 8; y++)
        for (int x = 0; x < 8; x++) {
          int yy = by + y < h ? by + y : h - 1, xx = bx + x < w ? bx + x : w - 1;
          blk[y][x] = in[(size_t)yy * (size_t)w + xx] - 128.0;
        }
      for (int y = 0; y < 8; y++)                       /* rows, then columns */
        for (int u = 0; u < 8; u++) {
          double s = 0; for (int x = 0; x < 8; x++) s += c[u][x] * blk[y][x]; tmp[y][u] = s;
        }
      for (int v = 0; v < 8; v++)
        for (int u = 0; u < 8; u++) {
          double s = 0; for (int y = 0; y < 8; y++) s += c[v][y] * tmp[y][u];
          co[v][u] = round(s / q[v * 8 + u]) * q[v * 8 + u];
        }
      for (int v = 0; v < 8; v++)
        for (int x = 0; x < 8; x++) {
          double s = 0; for (int u = 0; u < 8; u++) s += c[u][x] * co[v][u]; tmp[v][x] = s;
        }
      for (int y = 0; y < 8 && by + y < h; y++)
        for (int x = 0; x < 8 && bx + x < w; x++) {
          double s = 0; for (int v = 0; v < 8; v++) s += c[v][y] * tmp[v][x];
          double p = s + 128.0;
          out[(size_t)(by + y) * (size_t)w + bx + x] = (unsigned char)(p < 0 ? 0 : p > 255 ? 255 : (int)(p + 0.5));
        }
    }
  return 0;
}
