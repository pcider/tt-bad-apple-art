// picture-aware detailed placer: simulated annealing on the real rows and sites. cost = weighted HPWL + lambda * logic area
// on black picture + a congestion term (smoothed wire demand over capacity per 8.4 um gcell). Always legal.
// congestion = Lagrangian prices per gcell (wire H, wire V, pins), raised where demand > cap and re-estimated 300 times, so a
// net's cost is an O(1) lookup in integral images.
// usage: sa net.txt start.sites black.f32(81x607) out.sites lambda T0 T1 moves(M) seed wH eta [displacement weight capH capV capP range]
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include <stdint.h>
#define NR 81
#define NS 607
#define X0 3360
#define Y0 3920
#define SW 560
#define RH 3920
#define GX 42
#define GY 39
#define GS 8400
typedef struct { int c, x, y; } Pin;
static int nc, nn, *w, *px, *pr, *pf, *mv, *hx, *hr; static int *ns; static Pin **np; static int **cn, *cnn;
static int occ[NR][NS]; static double P[NR][NS + 1]; static double *nx, *ny, *nw; static float bl[NR][NS];
static int *bx0, *bx1, *by0, *by1; static double dH[GX][GY], dV[GX][GY]; static double capH = 99, capV = 99, wh = 1, lam, dw = 0;
static uint64_t s0 = 88172645463325252ull; static inline uint64_t rn(void) { s0 ^= s0 << 13; s0 ^= s0 >> 7; s0 ^= s0 << 17; return s0; }
/* libm-free log/exp (only + - * / and exact frexp/ldexp), so results are bit-identical on x86 and ARM (compile -ffp-contract=off) */
static double dlog(double x) { int e; double m = frexp(x, &e); if (m < 0.7071067811865476) { m *= 2; e--; } double s = (m - 1) / (m + 1), s2 = s * s, t = s, r = 0;
  for (int k = 1; k < 40; k += 2) { r += t / k; t *= s2; } return e * 0.6931471805599453 + 2 * r; }
static double dexp(double y) { long k = lrint(y / 0.6931471805599453); double r = y - k * 0.6931471805599453, t = 1, s = 1; for (int i = 1; i < 30; i++) { t = t * r / i; s += t; } return ldexp(s, (int)k); }
static inline double ru(void) { return (rn() >> 11) * (1.0 / 9007199254740992.0); } static inline int ri(int n) { return (int)(rn() % (uint64_t)n); }
static inline int pinx(Pin *p) { if (p->c < 0) return p->x; int c = p->c; return X0 + px[c] * SW + (pf[c] ? w[c] * SW - p->x : p->x); }
static inline int piny(Pin *p) { if (p->c < 0) return p->y; int c = p->c; return Y0 + pr[c] * RH + ((pr[c] & 1) ? RH - p->y : p->y); }
static inline void box(int n, int *a, int *b, int *c, int *d) { int x0 = 1 << 30, x1 = -x0, y0 = x0, y1 = -x0; for (int i = 0; i < ns[n]; i++) { int x = pinx(np[n] + i), y = piny(np[n] + i);
  if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; } *a = x0; *b = x1; *c = y0; *d = y1; }
static double capP = 99, eta = 0, range0 = 24; static double dP[GX][GY], qH[GX][GY], qV[GX][GY], qP[GX][GY], IH[GX + 1][GY + 1], IV[GX + 1][GY + 1], bH[GX][GY], bV[GX][GY]; static double *cc;
static inline int gx(int x) { int g = x / GS; return g < 0 ? 0 : g >= GX ? GX - 1 : g; } static inline int gy(int y) { int g = y / GS; return g < 0 ? 0 : g >= GY ? GY - 1 : g; }
static inline double netc(int n, int a, int b, int c, int d) { if (nw[n] == 0) return 0; double W = (b - a) * 1e-3, H = (d - c) * 1e-3; if (eta == 0) return W * wh + H;
  int g0 = gx(a), g1 = gx(b) + 1, h0 = gy(c), h1 = gy(d) + 1; double k = 1.0 / ((g1 - g0) * (h1 - h0));
  return W * (wh + k * (IH[g1][h1] - IH[g0][h1] - IH[g1][h0] + IH[g0][h0])) + H * (1 + k * (IV[g1][h1] - IV[g0][h1] - IV[g1][h0] + IV[g0][h0])); }
static void demand(void) { memset(dH, 0, sizeof dH); memset(dV, 0, sizeof dV); memset(dP, 0, sizeof dP);
  for (int n = 0; n < nn; n++) if (ns[n] > 1) { int g0 = gx(bx0[n]), g1 = gx(bx1[n]), h0 = gy(by0[n]), h1 = gy(by1[n]); double k = 1.0 / ((g1 - g0 + 1) * (h1 - h0 + 1)), a = k * (bx1[n] - bx0[n]) / GS, b = k * (by1[n] - by0[n]) / GS;
    for (int g = g0; g <= g1; g++) for (int h = h0; h <= h1; h++) { dH[g][h] += a; dV[g][h] += b; } }
  for (int c = 0; c < nc; c++) if (mv[c]) dP[gx(X0 + px[c] * SW + w[c] * SW / 2)][gy(Y0 + pr[c] * RH + RH / 2)] += cnn[c]; }
// routability model fitted on the DRT violation maps (learn.py): load L = H + 2 V + 2 pins per gcell, 3x3 mean, predicted
// violations = MA * max(0, L - MD)^3. eta < 0 selects it: -eta = um of wirelength one predicted violation is worth
static inline double cube(double x) { return x * x * x; }
static double MA = 7.255e-5, MD = 15, Ls[GX][GY];
static double model(void) { double t = 0; for (int g = 0; g < GX; g++) for (int h = 0; h < GY; h++) { double q = 0; int m = 0; for (int i = -1; i < 2; i++) for (int j = -1; j < 2; j++) { int u = g + i, v = h + j; if (u < 0) u = 0; if (u >= GX) u = GX - 1; if (v < 0) v = 0; if (v >= GY) v = GY - 1; q += dH[u][v] + 2 * dV[u][v] + 2 * dP[u][v]; m++; }
    Ls[g][h] = q / m; t += MA * cube(fmax(0, Ls[g][h] - MD)); } return t; }
static void prices(double e) { demand(); if (e < 0) { model(); for (int g = 0; g < GX; g++) for (int h = 0; h < GY; h++) { double d = 0; for (int i = -1; i < 2; i++) for (int j = -1; j < 2; j++) { int u = g + i, v = h + j; if (u < 0 || u >= GX || v < 0 || v >= GY) continue; double o = fmax(0, Ls[u][v] - MD); d += MA * 3 * o * o / 9; }
      d *= -e; qH[g][h] += 0.15 * (d / 8.4 - qH[g][h]); qV[g][h] += 0.15 * (2 * d / 8.4 - qV[g][h]); qP[g][h] += 0.15 * (2 * d / 4 - qP[g][h]); } }
  else for (int g = 0; g < GX; g++) for (int h = 0; h < GY; h++) {
    #define UP(q, d, c) q[g][h] = fmin(8, fmax(0, q[g][h] + e * fmin(1.5, d[g][h] / c - 1)))
    UP(qH, dH, capH); UP(qV, dV, capV); UP(qP, dP, capP); }
  for (int g = 0; g < GX; g++) for (int h = 0; h < GY; h++) { IH[g + 1][h + 1] = bH[g][h] + qH[g][h] + IH[g][h + 1] + IH[g + 1][h] - IH[g][h]; IV[g + 1][h + 1] = bV[g][h] + qV[g][h] + IV[g][h + 1] + IV[g + 1][h] - IV[g][h]; }
  for (int n = 0; n < nn; n++) cc[n] = netc(n, bx0[n], bx1[n], by0[n], by1[n]); }
static int *st, stamp = 0; static int al[4096], an;
static int ml[64], mx[64], mr[64], mf[64], mn;  // proposed moves
static int sx[64], sr[64], sf[64];
static double T; static long acc = 0;
static inline double pic(int c) { return P[pr[c]][px[c] + w[c]] - P[pr[c]][px[c]]; }
static inline double pinc(int c) { return eta == 0 ? 0 : 4 * cnn[c] * qP[gx(X0 + px[c] * SW + w[c] * SW / 2)][gy(Y0 + pr[c] * RH + RH / 2)]; }
static int try_move(void) {
  double d = 0; stamp++; an = 0;
  for (int i = 0; i < mn; i++) { int c = ml[i]; for (int j = 0; j < cnn[c]; j++) { int n = cn[c][j]; if (st[n] != stamp) { st[n] = stamp; al[an++] = n; } } }
  if (an > 4000) return 0;
  for (int i = 0; i < mn; i++) { int c = ml[i]; d -= lam * pic(c) + pinc(c); if (dw > 0) d -= dw * (abs(px[c] - hx[c]) * .56 + abs(pr[c] - hr[c]) * 3.92); sx[i] = px[c]; sr[i] = pr[c]; sf[i] = pf[c]; }
  for (int i = 0; i < mn; i++) { int c = ml[i]; px[c] = mx[i]; pr[c] = mr[i]; pf[c] = mf[i]; }
  for (int i = 0; i < mn; i++) { int c = ml[i]; d += lam * pic(c) + pinc(c); if (dw > 0) d += dw * (abs(px[c] - hx[c]) * .56 + abs(pr[c] - hr[c]) * 3.92); }
  static int A[4096], B[4096], C[4096], D[4096]; static double E[4096];
  for (int i = 0; i < an; i++) { int n = al[i]; box(n, A + i, B + i, C + i, D + i); E[i] = netc(n, A[i], B[i], C[i], D[i]); d += E[i] - cc[n]; }
  double thr = T > 0 ? -T * dlog(ru() + 1e-300) : 0;
  if (d <= thr) { for (int i = 0; i < an; i++) { int n = al[i]; bx0[n] = A[i]; bx1[n] = B[i]; by0[n] = C[i]; by1[n] = D[i]; cc[n] = E[i]; }
    for (int i = 0; i < mn; i++) for (int k = 0; k < w[ml[i]]; k++) occ[sr[i]][sx[i] + k] = -1;
    for (int i = 0; i < mn; i++) for (int k = 0; k < w[ml[i]]; k++) occ[mr[i]][mx[i] + k] = ml[i];
    acc++; return 1; }
  for (int i = 0; i < mn; i++) { int c = ml[i]; px[c] = sx[i]; pr[c] = sr[i]; pf[c] = sf[i]; }
  return 0; }
static inline void add(int c, int x, int r, int f) { ml[mn] = c; mx[mn] = x; mr[mn] = r; mf[mn] = f; mn++; }
// insert cell c at (r, x): push the row's cells right/left until the gaps absorb it
static int insert(int c, int r, int x, int f) {
  if (x < 0 || x + w[c] > NS) return 0; mn = 0; add(c, x, r, f);
  int e = x + w[c], i = x;   // everything overlapping [x, e) goes right if its centre is right of the new centre, else left
  int R[40], nr = 0, L[40], nl = 0; int mid = 2 * x + w[c];
  while (i < e) { int o = occ[r][i]; if (o < 0 || o == c) { i++; continue; } if (!mv[o]) return 0; if (2 * px[o] + w[o] >= mid) { if (nr < 1) R[nr++] = o; } else L[nl = 1, 0] = o; i = px[o] + w[o]; }
  if (nr) { int lim = e, q = px[R[0]]; while (q < NS) { int o = occ[r][q]; if (o < 0 || o == c) { q++; if (q >= lim) break; continue; } if (px[o] >= lim) break; if (!mv[o] || mn > 12) return 0; if (lim + w[o] > NS) return 0; add(o, lim, r, pf[o]); lim += w[o]; q = px[o] + w[o]; if (q >= lim) break; } if (lim > NS) return 0;
    for (int k = px[R[0]]; k < lim; k++) { int o = occ[r][k]; if (o >= 0 && o != c) { int in = 0; for (int j = 1; j < mn; j++) in |= ml[j] == o; if (!in) return 0; } } }
  if (nl) { int lim = x, q = px[L[0]] + w[L[0]] - 1, m0 = mn; while (q >= 0) { int o = occ[r][q]; if (o < 0 || o == c) { q--; if (q < lim) break; continue; } if (px[o] + w[o] <= lim) break; if (!mv[o] || mn - m0 > 12) return 0; if (lim - w[o] < 0) return 0; add(o, lim - w[o], r, pf[o]); lim -= w[o]; q = px[o] - 1; if (q < lim) break; } if (lim < 0) return 0;
    for (int k = lim; k < px[L[0]] + w[L[0]]; k++) { int o = occ[r][k]; if (o >= 0 && o != c) { int in = 0; for (int j = 1; j < mn; j++) in |= ml[j] == o; if (!in) return 0; } } }
  return 1; }
static double total(double *h, double *v, double *pp, double *cg) { double a = 0, b = 0, p = 0; for (int n = 0; n < nn; n++) if (ns[n] > 1) { a += bx1[n] - bx0[n]; b += by1[n] - by0[n]; } for (int c = 0; c < nc; c++) p += mv[c] ? pic(c) : 0;
  demand(); double g = model(); *h = a * 1e-3; *v = b * 1e-3; *pp = p; *cg = g; return 1e-3 * (wh * a + b) + lam * p; }
int main(int ac, char **av) {
  FILE *f = fopen(av[1], "r"); if (fscanf(f, "%d %d", &nc, &nn) != 2) return 1;
  #define I(n) calloc(n, sizeof(int))
  w = I(nc); px = I(nc); pr = I(nc); pf = I(nc); mv = I(nc); hx = I(nc); hr = I(nc); cnn = I(nc); ns = I(nn); st = I(nn); bx0 = I(nn); bx1 = I(nn); by0 = I(nn); by1 = I(nn); nw = calloc(nn, 8); np = calloc(nn, sizeof(Pin *)); cn = calloc(nc, sizeof(int *));
  for (int i = 0; i < nc; i++) if (fscanf(f, "%d %d %d %d %d", w + i, px + i, pr + i, pf + i, mv + i) != 5) return 1;
  for (int n = 0; n < nn; n++) { if (fscanf(f, "%d", ns + n) != 1) return 1; np[n] = calloc(ns[n] + 1, sizeof(Pin)); nw[n] = ns[n] > 1 ? 1 : 0; for (int j = 0; j < ns[n]; j++) { Pin *p = np[n] + j; if (fscanf(f, "%d %d %d", &p->c, &p->x, &p->y) != 3) return 1; if (p->c >= 0) cnn[p->c]++; } } fclose(f);
  for (int i = 0; i < nc; i++) { cn[i] = calloc(cnn[i] + 1, sizeof(int)); cnn[i] = 0; } for (int n = 0; n < nn; n++) for (int j = 0; j < ns[n]; j++) if (np[n][j].c >= 0) cn[np[n][j].c][cnn[np[n][j].c]++] = n;
  if (strcmp(av[2], "-")) { f = fopen(av[2], "r"); for (int i = 0; i < nc; i++) if (fscanf(f, "%d %d %d", px + i, pr + i, pf + i) != 3) return 1; fclose(f); }
  f = fopen(av[3], "rb"); if (fread(bl, 4, NR * NS, f) != NR * NS) return 1; fclose(f);
  lam = atof(av[5]); double T0 = atof(av[6]), T1 = atof(av[7]); long M = (long)(atof(av[8]) * 1e6); s0 ^= (uint64_t)atoi(av[9]) * 0x9E3779B97F4A7C15ull; wh = atof(av[10]); eta = atof(av[11]); if (ac > 12) dw = atof(av[12]); if (ac > 14) { capH = atof(av[13]); capV = atof(av[14]); } if (ac > 15) capP = atof(av[15]); if (ac > 16) range0 = atof(av[16]); cc = calloc(nn, 8);
  if (getenv("PF") && (f = fopen(getenv("PF"), "r"))) { int g, h; double a, b; while (fscanf(f, "%d %d %lf %lf", &g, &h, &a, &b) == 4) if (g >= 0 && g < GX && h >= 0 && h < GY) { bH[g][h] = a; bV[g][h] = b; } fclose(f); }  // extra prices from the last GRT overflow
  memset(occ, -1, sizeof occ); for (int i = 0; i < nc; i++) { hx[i] = px[i]; hr[i] = pr[i]; for (int k = 0; k < w[i]; k++) { if (occ[pr[i]][px[i] + k] >= 0) { printf("OVERLAP %d\n", i); return 2; } occ[pr[i]][px[i] + k] = i; } }
  for (int r = 0; r < NR; r++) for (int s = 0; s < NS; s++) P[r][s + 1] = P[r][s] + bl[r][s];
  for (int n = 0; n < nn; n++) if (ns[n]) { box(n, bx0 + n, bx1 + n, by0 + n, by1 + n);}
  prices(0); double h, v, p, g, c0 = total(&h, &v, &p, &g); printf("start cost %.0f hpwl %.0f (%.0f %.0f) black_sites %.0f viol %.0f\n", c0, h + v, h, v, p, g);
  int *ms = I(nc), mm = 0; for (int i = 0; i < nc; i++) if (mv[i]) ms[mm++] = i;
  for (long it = 0; it < M; it++) {
    if ((it & 4095) == 0) { double u = (double)it / M; T = T0 * dexp(u * dlog(T1 / T0)); if (u > 0.97) T = 0; }
    if (eta != 0 && it % (M / 300) == 0) prices(eta);
    double u = (double)it / M; int c = ms[ri(mm)]; double q = ru(); mn = 0;
    if (q < 0.08) { add(c, px[c], pr[c], !pf[c]); try_move(); continue; }
    if (q < 0.25) { int x = px[c] + ri(13) - 6; if (insert(c, pr[c], x, pf[c])) try_move(); continue; }
    int r, x;
    if (q < 0.6 && cnn[c]) { int n = cn[c][ri(cnn[c])]; if (ns[n] < 2) continue; Pin *pp = np[n] + ri(ns[n]); if (pp->c == c) continue; x = (pinx(pp) - X0) / SW - w[c] / 2 + ri(31) - 15; r = (piny(pp) - Y0) / RH + ri(7) - 3; }
    else { double R = 1 + (1 - u) * (1 - u) * range0; r = pr[c] + (int)lrint((ru() * 2 - 1) * R); x = px[c] + (int)lrint((ru() * 2 - 1) * R * 7); }
    if (r < 0 || r >= NR) continue; if (x < 0) x = 0; if (x + w[c] > NS) x = NS - w[c];
    int o = occ[r][x + w[c] / 2];
    if (o >= 0 && o != c && mv[o] && ru() < 0.6) {   // swap c and o
      if (w[o] == w[c]) { add(c, px[o], r, pf[c]); add(o, px[c], pr[c], pf[o]); try_move(); continue; }
      int a = w[o] > w[c] ? o : c, b = a == o ? c : o;   // a wider: needs the space around b
      int l = px[b], e = px[b] + w[b]; while (l > 0 && e - l < w[a] && (occ[pr[b]][l - 1] < 0)) l--; while (e < NS && e - l < w[a] && occ[pr[b]][e] < 0) e++;
      if (e - l < w[a] || (pr[a] == pr[b] && abs(px[a] - px[b]) < w[a] + w[b])) continue;
      int xb = px[a] + ri(w[a] - w[b] + 1); add(a, l, pr[b], pf[a]); add(b, xb, pr[a], pf[b]); try_move(); continue; }
    if (insert(c, r, x, pf[c])) try_move();
  }
  static int oc2[NR][NS]; memset(oc2, -1, sizeof oc2); for (int i = 0; i < nc; i++) for (int k = 0; k < w[i]; k++) { if (px[i] < 0 || px[i] + k >= NS || oc2[pr[i]][px[i] + k] >= 0) { printf("ILLEGAL %d\n", i); return 3; } oc2[pr[i]][px[i] + k] = i; }
  double c1 = total(&h, &v, &p, &g); int nm = 0; for (int i = 0; i < nc; i++) nm += px[i] != hx[i] || pr[i] != hr[i];
  printf("end cost %.0f hpwl %.0f (%.0f %.0f) black_sites %.0f viol %.0f accepted %ld moved %d\n", c1, h + v, h, v, p, g, acc, nm);
  f = fopen(av[4], "w"); for (int i = 0; i < nc; i++) fprintf(f, "%d %d %d\n", px[i], pr[i], pf[i]); fclose(f); return 0; }
