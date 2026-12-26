// Annealing over skeletons of a half-turn symmetric block. State: order, turn and height of the n free pieces; the image pieces follow in reverse order.
// Distances between two pieces come from a table (variant, variant, height difference); the period is the advance per lap when the row is pushed round the cylinder.
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif
#define MAXN 96
typedef struct { uint64_t s; } Rng;
static inline uint32_t rnd(Rng *r) { r->s ^= r->s << 13; r->s ^= r->s >> 7; r->s ^= r->s << 17; return (uint32_t)(r->s >> 32); }
static inline float uf(Rng *r) { return rnd(r) * 2.3283064e-10f; }
// tab: [V][V][2M-1], entry M-1+dy for a piece b that lies dy lines higher than a; -1e9 where they share no line
API void table(int V, int M, const int *m, const float *L, const float *X, float gap, float *tab) {
#pragma omp parallel for schedule(dynamic)
  for (int a = 0; a < V; a++) for (int b = 0; b < V; b++) for (int d = -(M - 1); d < M; d++) {
    float v = -1e9f; int lo = d > 0 ? d : 0, hi = m[b] + d < m[a] ? m[b] + d : m[a]; const float *x = X + a * M, *l = L + b * M - d; for (int r = lo; r < hi; r++) { float g = x[r] - l[r]; if (g > v) v = g; }
    tab[((size_t)a * V + b) * (2 * M - 1) + M - 1 + d] = v > -1e8f ? v + gap : v; }
}
static float period(int n, int N, int V, int M, const int *m, const float *tab, const int *var, const int *y, const int *ord, int laps, float *out) {
  int W = 2 * M - 1, K = 2 * n; int v[2 * MAXN], h[2 * MAXN]; float x[2 * MAXN], p[2 * MAXN]; float adv = 0;
  for (int s = 0; s < n; s++) { int e = ord[s]; v[s] = var[e]; h[s] = y[e]; int q = var[e] ^ 2; v[K - 1 - s] = q; h[K - 1 - s] = N - m[q] - y[e]; }
  static _Thread_local float D[2 * MAXN][2 * MAXN];
  for (int s = 0; s < K; s++) for (int t = 0; t < K; t++) { int dy = h[s] - h[t]; D[s][t] = (dy > -M && dy < M) ? tab[((size_t)v[t] * V + v[s]) * W + M - 1 + dy] : -1e9f; } // t left of s
  for (int s = 0; s < K; s++) x[s] = -1e7f;
  for (int l = 0; l < laps; l++) { memcpy(p, x, sizeof(float) * K); adv = 0;
    for (int s = 0; s < K; s++) { float b = l ? -1e8f : 0; for (int t = 0; t < K; t++) { float g = x[t] + D[s][t]; if (g > b) b = g; } x[s] = b; if (b - p[s] > adv) adv = b - p[s]; } }
  if (out) for (int s = 0; s < K; s++) out[s] = x[s]; return adv;
}
// chains with restarts; best states of all chains come back sorted by chain
API long long anneal(int chains, long long steps, int n, int N, int V, int M, const int *m, const float *tab, const int *typ, const int *alt, int TL, float t0, float t1, uint64_t seed, const int *init, float *bw, int *bvar, int *by, int *bord, float *bx) {
#pragma omp parallel for schedule(dynamic)
  for (int c = 0; c < chains; c++) {
    Rng r = { (seed + 1) * 0x9E3779B97F4A7C15ull ^ ((uint64_t)(c + 1) * 0xBF58476D1CE4E5B9ull) }; for (int i = 0; i < 8; i++) rnd(&r);
    int var[MAXN], y[MAXN], ord[MAXN], v2[MAXN], y2[MAXN], o2[MAXN]; for (int i = 0; i < n; i++) { ord[i] = i; int q = 0; do { q = uf(&r) < (alt[i] ? .3f : .0f) ? (rnd(&r) & 3) : (rnd(&r) & 1) * 2; } while (m[(typ[i] * TL + TL / 2) * 4 + q] > N); var[i] = (typ[i] * TL + TL / 2) * 4 + q; y[i] = rnd(&r) % (N - m[var[i]] + 1); }
    for (int i = n - 1; i > 0; i--) { int j = rnd(&r) % (i + 1), t = ord[i]; ord[i] = ord[j]; ord[j] = t; }
    if (init) { memcpy(var, init, 4 * n); memcpy(y, init + n, 4 * n); memcpy(ord, init + 2 * n, 4 * n); } // start from a given block
    float w = period(n, N, V, M, m, tab, var, y, ord, 4, 0), best = w; memcpy(bvar + c * n, var, 4 * n); memcpy(by + c * n, y, 4 * n); memcpy(bord + c * n, ord, 4 * n);
    for (long long s = 0; s < steps; s++) {
      float T = t0 * powf(t1 / t0, (float)s / steps) * best; memcpy(v2, var, 4 * n); memcpy(y2, y, 4 * n); memcpy(o2, ord, 4 * n); float u = uf(&r); int i = rnd(&r) % n, j = rnd(&r) % n;
      if (u < .15f) { int a = rnd(&r) % n, b = a + 1 + rnd(&r) % 3; if (b >= n) b -= n; int t = o2[a]; o2[a] = o2[b]; o2[b] = t; }
      else if (u < .25f) { int a = rnd(&r) % n, b = rnd(&r) % n, t = o2[a]; if (b > a) memmove(o2 + a, o2 + a + 1, 4 * (b - a)); else memmove(o2 + b + 1, o2 + b, 4 * (a - b)); o2[b] = t; }
      else if (u < .45f) { // two pieces change places, each keeps the middle height and the turn of the place
        if (i == j || typ[i] == typ[j]) continue; int a = 0, b = 0; for (int s2 = 0; s2 < n; s2++) { if (o2[s2] == i) a = s2; if (o2[s2] == j) b = s2; } o2[a] = j; o2[b] = i; int ci = 2 * y2[i] + m[var[i]], cj = 2 * y2[j] + m[var[j]]; v2[i] = (typ[i] * TL + (var[j] >> 2) % TL) * 4 + (var[j] & 3); v2[j] = (typ[j] * TL + (var[i] >> 2) % TL) * 4 + (var[i] & 3); if (m[v2[i]] > N || m[v2[j]] > N) continue; y2[i] = (cj - m[v2[i]]) / 2; y2[j] = (ci - m[v2[j]]) / 2; }
      else if (u < .6f) { int q = alt[i] && uf(&r) < .25f ? (rnd(&r) & 3) : (var[i] & 3) ^ 2; int ci = 2 * y2[i] + m[var[i]]; v2[i] = (var[i] & ~3) + q; if (m[v2[i]] > N) continue; y2[i] = (ci - m[v2[i]]) / 2; }
      else if (TL > 1 && u < .67f) { int g = (var[i] >> 2) % TL, h = g + (rnd(&r) & 1 ? 1 : -1); if (h < 0 || h >= TL) continue; int ci = 2 * y2[i] + m[var[i]]; v2[i] = (typ[i] * TL + h) * 4 + (var[i] & 3); if (m[v2[i]] > N) continue; y2[i] = (ci - m[v2[i]]) / 2; }
      else if (u < .75f) y2[i] += (int)(rnd(&r) % 21) - 10;
      else if (u < .95f) { // right above or below another piece (or its image)
        int vj = var[j], yj = y[j]; if (rnd(&r) & 1) { vj ^= 2; yj = N - m[vj] - yj; } y2[i] = rnd(&r) & 1 ? yj + m[vj] : yj - m[v2[i]]; if (y2[i] < 0 || y2[i] + m[v2[i]] > N) continue; }
      else y2[i] = rnd(&r) & 1 ? 0 : N - m[v2[i]];
      for (int e = 0; e < n; e++) { if (y2[e] < 0) y2[e] = 0; if (y2[e] + m[v2[e]] > N) y2[e] = N - m[v2[e]]; }
      float z = period(n, N, V, M, m, tab, v2, y2, o2, 4, 0);
      if (z <= w || uf(&r) < expf((w - z) / T)) { w = z; memcpy(var, v2, 4 * n); memcpy(y, y2, 4 * n); memcpy(ord, o2, 4 * n); if (w < best) { best = w; memcpy(bvar + c * n, var, 4 * n); memcpy(by + c * n, y, 4 * n); memcpy(bord + c * n, ord, 4 * n); } }
    }
    bw[c] = period(n, N, V, M, m, tab, bvar + c * n, by + c * n, bord + c * n, 12, bx + c * 2 * n);
  }
  return chains * steps;
}
API float lap(int n, int N, int V, int M, const int *m, const float *tab, const int *st, float *x) { return period(n, N, V, M, m, tab, st, st + n, st + 2 * n, 12, x); }
