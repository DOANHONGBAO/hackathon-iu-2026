// Annealing over the large pieces of one fabric end: wall on the left, fixed profile of the pattern on the right. Cost = how far the profile must stay from the wall.
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif
#define MAXN 64
typedef struct { uint64_t s; } Rng;
static inline uint32_t rnd(Rng *r) { r->s ^= r->s << 13; r->s ^= r->s >> 7; r->s ^= r->s << 17; return (uint32_t)(r->s >> 32); }
static inline float uf(Rng *r) { return rnd(r) * 2.3283064e-10f; }
API void table(int V, int M, const int *m, const float *L, const float *X, float gap, float *tab) {
  for (int a = 0; a < V; a++) for (int b = 0; b < V; b++) for (int d = -(M - 1); d < M; d++) {
    float v = -1e9f; int lo = d > 0 ? d : 0, hi = m[b] + d < m[a] ? m[b] + d : m[a]; const float *x = X + a * M, *l = L + b * M - d; for (int r = lo; r < hi; r++) { float g = x[r] - l[r]; if (g > v) v = g; }
    tab[((size_t)a * V + b) * (2 * M - 1) + M - 1 + d] = v > -1e8f ? v + gap : v; }
}
// right[v*N+y]: distance the profile needs from the origin of variant v lying at line y
API void profile(int V, int M, int N, const int *m, const float *X, const float *prof, float gap, float *right) {
  for (int v = 0; v < V; v++) for (int y = 0; y < N; y++) { float g = -1e9f; if (y + m[v] <= N) for (int r = 0; r < m[v]; r++) { float z = X[v * M + r] - prof[y + r]; if (z > g) g = z; } right[v * N + y] = g + gap; }
}
API float length(int n, int N, int V, int M, const float *tab, const float *wall, const float *right, const int *var, const int *y, const int *ord, float *out) {
  int W = 2 * M - 1; float x[MAXN], e = -1e9f;
  for (int s = 0; s < n; s++) { int a = ord[s]; float b = wall[var[a]]; for (int t = 0; t < s; t++) { int c = ord[t], dy = y[a] - y[c]; if (dy > -M && dy < M) { float g = x[t] + tab[((size_t)var[c] * V + var[a]) * W + M - 1 + dy]; if (g > b) b = g; } } x[s] = b; float g = b + right[var[a] * N + y[a]]; if (g > e) e = g; if (out) out[s] = b; }
  return e;
}
API void anneal(int chains, long long steps, int n, int N, int V, int M, const int *m, const float *tab, const float *wall, const float *right, const int *typ, int TL, float t0, float t1, uint64_t seed, const int *init, float *bw, int *bst) {
  for (int c = 0; c < chains; c++) {
    Rng r = { (seed + 1) * 0x9E3779B97F4A7C15ull ^ ((uint64_t)(c + 1) * 0xBF58476D1CE4E5B9ull) }; for (int i = 0; i < 8; i++) rnd(&r);
    int st[3 * MAXN], s2[3 * MAXN]; int *var = st, *y = st + n, *ord = st + 2 * n, *v2 = s2, *y2 = s2 + n, *o2 = s2 + 2 * n;
    if (init) memcpy(st, init, 12 * n); else { for (int i = 0; i < n; i++) { ord[i] = i; do var[i] = (typ[i] * TL + TL / 2) * 4 + (uf(&r) < .3f ? rnd(&r) & 3 : (rnd(&r) & 1) * 2); while (m[var[i]] > N); y[i] = rnd(&r) % (N - m[var[i]] + 1); } for (int i = n - 1; i > 0; i--) { int j = rnd(&r) % (i + 1), t = ord[i]; ord[i] = ord[j]; ord[j] = t; } }
    float w = length(n, N, V, M, tab, wall, right, var, y, ord, 0); bw[c] = w; memcpy(bst + c * 3 * n, st, 12 * n);
    for (long long s = 0; s < steps; s++) {
      float T = t0 * powf(t1 / t0, (float)s / steps); memcpy(s2, st, 12 * n); float u = uf(&r); int i = rnd(&r) % n, j = rnd(&r) % n;
      if (u < .15f) { int a = rnd(&r) % n, b = (a + 1 + rnd(&r) % 3) % n, t = o2[a]; o2[a] = o2[b]; o2[b] = t; }
      else if (u < .25f) { int a = rnd(&r) % n, b = rnd(&r) % n, t = o2[a]; if (b > a) memmove(o2 + a, o2 + a + 1, 4 * (b - a)); else memmove(o2 + b + 1, o2 + b, 4 * (a - b)); o2[b] = t; }
      else if (u < .45f) { if (typ[i] == typ[j]) continue; int a = 0, b = 0; for (int k = 0; k < n; k++) { if (o2[k] == i) a = k; if (o2[k] == j) b = k; } o2[a] = j; o2[b] = i; int ci = 2 * y[i] + m[var[i]], cj = 2 * y[j] + m[var[j]]; v2[i] = (typ[i] * TL + (var[j] >> 2) % TL) * 4 + (var[j] & 3); v2[j] = (typ[j] * TL + (var[i] >> 2) % TL) * 4 + (var[i] & 3); if (m[v2[i]] > N || m[v2[j]] > N) continue; y2[i] = (cj - m[v2[i]]) / 2; y2[j] = (ci - m[v2[j]]) / 2; }
      else if (u < .6f) { int q = uf(&r) < .25f ? (rnd(&r) & 3) : (var[i] & 3) ^ 2; v2[i] = (var[i] & ~3) + q; if (m[v2[i]] > N) continue; y2[i] = (2 * y[i] + m[var[i]] - m[v2[i]]) / 2; }
      else if (u < .68f) { int h = rnd(&r) % TL; v2[i] = (typ[i] * TL + h) * 4 + (var[i] & 3); if (m[v2[i]] > N) continue; y2[i] = (2 * y[i] + m[var[i]] - m[v2[i]]) / 2; }
      else if (u < .78f) y2[i] += (int)(rnd(&r) % 31) - 15;
      else if (u < .95f) { if (i == j) continue; y2[i] = rnd(&r) & 1 ? y[j] + m[var[j]] : y[j] - m[var[i]]; if (y2[i] < 0 || y2[i] + m[v2[i]] > N) continue; }
      else y2[i] = rnd(&r) & 1 ? 0 : N - m[v2[i]];
      for (int e = 0; e < n; e++) { if (y2[e] < 0) y2[e] = 0; if (y2[e] + m[v2[e]] > N) y2[e] = N - m[v2[e]]; }
      float z = length(n, N, V, M, tab, wall, right, v2, y2, o2, 0);
      if (z <= w || uf(&r) < expf((w - z) / T)) { w = z; memcpy(st, s2, 12 * n); if (w < bw[c]) { bw[c] = w; memcpy(bst + c * 3 * n, st, 12 * n); } }
    }
  }
}
