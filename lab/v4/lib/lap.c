// smallest period of a row of pieces with fixed heights and turns: push them round the cylinder lap after lap, the advance per lap settles at the period
#ifdef _WIN32
__declspec(dllexport)
#endif
float lap(int n, int N, int M, int laps, const int *cells, const int *row, const float *Lp, const float *Xp, const int *ord, float *x) {
  float F[256], prev[128]; for (int i = 0; i < N; i++) F[i] = -1e7f; float adv = 0; for (int s = 0; s < n; s++) prev[s] = 0;
  for (int t = 0; t < laps; t++) { adv = 0;
    for (int s = 0; s < n; s++) { int e = ord[s], m = cells[e], c = row[e]; const float *L = Lp + e * M, *X = Xp + e * M; float v = t || s ? -1e8f : 0;
      for (int j = 0; j < m; j++) { float g = F[c + j] - L[j]; if (g > v) v = g; } if (v < -5e6f) v = 0; for (int j = 0; j < m; j++) F[c + j] = v + X[j];
      if (t == laps - 1 && v - prev[e] > adv) adv = v - prev[e]; prev[e] = v; x[e] = v; } }
  return adv;
}
