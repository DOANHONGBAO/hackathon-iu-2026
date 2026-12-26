// one skeleton after the other: pieces pushed against the front (see lanes.py: build)
#include <math.h>
#ifdef _WIN32
__declspec(dllexport)
#endif
void build(int B, int n, int N, int M, float ST, const int *cells, const float *Lp, const float *Xp, const long long *order, const long long *turn, const float *tilt, const float *lam, float *w, float *px, long long *pc) {
#pragma omp parallel for schedule(static)
  for (int b = 0; b < B; b++) {
    float F[256], l[256], r[256]; int ok = 1; for (int i = 0; i < N; i++) { F[i] = tilt[b] * ((i + .5f) / N - .5f); l[i] = 1e6f; r[i] = -1e6f; }
    for (int s = 0; s < n && ok; s++) {
      int e = (int)order[b * n + s], k = e * 4 + (int)turn[b * n + e], m = cells[k]; const float *L = Lp + k * M, *X = Xp + k * M; if (m > N) { ok = 0; break; }
      float bc = 1e30f, bx = 0, sL = 0; int bo = 0; for (int j = 0; j < m; j++) sL += L[j];
      for (int c = 0; c + m <= N; c++) { float x = -1e9f, sF = 0; for (int j = 0; j < m; j++) { float g = F[c + j] - L[j]; x = g > x ? g : x; sF += F[c + j]; }
        float cost = (x * m - sF + sL) * ST + lam[b] * m * ST * x; if (cost < bc) { bc = cost; bx = x; bo = c; } }
      px[b * n + s] = bx; pc[b * n + s] = bo;
      for (int j = 0; j < m; j++) { float a = bx + L[j], z = bx + X[j]; F[bo + j] = z; if (a < l[bo + j]) l[bo + j] = a; if (z > r[bo + j]) r[bo + j] = z; }
    }
    if (!ok) { w[b] = 1e9f; continue; }
    float lo = 1e9f, hi = -1e9f, own = 0; for (int i = 0; i < N; i++) { int q = N - 1 - i; if (l[i] > 9e5f) continue; if (r[i] - l[i] > own) own = r[i] - l[i]; if (l[q] > 9e5f) continue; float a = l[i] + l[q], z = r[i] + r[q]; if (a < lo) lo = a; if (z > hi) hi = z; }
    if (hi < lo) lo = hi = 0; w[b] = hi - lo > own ? hi - lo : own; // rows where the image has nothing: a piece still has to clear its own copy one period further
    for (int s = 0; s < n; s++) px[b * n + s] -= lo / 2;
  }
}
