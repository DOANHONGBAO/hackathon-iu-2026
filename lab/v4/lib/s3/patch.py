s=open('../s2/skel.c',encoding='utf-8').read()
a="float t0, float t1, uint64_t seed, float *bw"; assert s.count(a)==1
s=s.replace(a,"float t0, float t1, uint64_t seed, const int *init, float *bw")
b="    float w = period(n, N, V, M, m, tab, var, y, ord, 4, 0), best = w;"; assert s.count(b)==1
s=s.replace(b,"    if (init) { memcpy(var, init, 4 * n); memcpy(y, init + n, 4 * n); memcpy(ord, init + 2 * n, 4 * n); } // start from a given block\n"+b)
s+="API float lap(int n, int N, int V, int M, const int *m, const float *tab, const int *st, float *x) { return period(n, N, V, M, m, tab, st, st + n, st + 2 * n, 12, x); }\n"
open('skel.c','w',encoding='utf-8').write(s)
