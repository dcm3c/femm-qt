// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// dense_linalg.cpp -- femm_linalg (dense_linalg.h) on LAPACK, from numpy's
// lapack_lite (third_party/lapack_lite). Each function calls the routine numpy
// calls for the same thing -- the d routine for a real matrix, the z routine
// for a complex one -- with LAPACK's workspace query for the sizes.
//
// Each operation is written once, as a template over double and CComplex;
// struct Lap<T> below names the routines and absorbs the few places where the
// complex ones take an extra real workspace.
//
// LAPACK is column-major and these interfaces are row-major (ulab's layout),
// so every matrix is transposed on the way in and out: O(n^2) against the
// O(n^3) of the work itself.
//
// The LAPACK routines are declared here rather than through lapack_lite's
// f2c.h, whose abs/min/max macros would break any C++ that included it.
// CComplex has the layout of f2c's doublecomplex (two doubles), and INTEGER
// is int (third_party/lapack_lite/femm/npy_cblas.h).

#include "dense_linalg.h"
#include <algorithm>
#include <new>
#include <vector>
#include <cmath>
#include <cfloat>

extern "C" {
int femm_zgeev_(char *jobvl, char *jobvr, int *n, CComplex *a, int *lda, CComplex *w,
                CComplex *vl, int *ldvl, CComplex *vr, int *ldvr, CComplex *work, int *lwork,
                double *rwork, int *info);
int femm_dgeqrf_(int *m, int *n, double *a, int *lda, double *tau, double *work, int *lwork, int *info);
int femm_zgeqrf_(int *m, int *n, CComplex *a, int *lda, CComplex *tau, CComplex *work, int *lwork, int *info);
int femm_dorgqr_(int *m, int *n, int *k, double *a, int *lda, double *tau, double *work, int *lwork, int *info);
int femm_zungqr_(int *m, int *n, int *k, CComplex *a, int *lda, CComplex *tau, CComplex *work, int *lwork, int *info);
int femm_dgesdd_(char *jobz, int *m, int *n, double *a, int *lda, double *s, double *u, int *ldu,
                 double *vt, int *ldvt, double *work, int *lwork, int *iwork, int *info);
int femm_zgesdd_(char *jobz, int *m, int *n, CComplex *a, int *lda, double *s, CComplex *u, int *ldu,
                 CComplex *vt, int *ldvt, CComplex *work, int *lwork, double *rwork, int *iwork, int *info);
int femm_dgesv_(int *n, int *nrhs, double *a, int *lda, int *ipiv, double *b, int *ldb, int *info);
int femm_zgesv_(int *n, int *nrhs, CComplex *a, int *lda, int *ipiv, CComplex *b, int *ldb, int *info);
int femm_dgetrf_(int *m, int *n, double *a, int *lda, int *ipiv, int *info);
int femm_zgetrf_(int *m, int *n, CComplex *a, int *lda, int *ipiv, int *info);
int femm_dpotrf_(char *uplo, int *n, double *a, int *lda, int *info);
int femm_zpotrf_(char *uplo, int *n, CComplex *a, int *lda, int *info);
int femm_dsyevd_(char *jobz, char *uplo, int *n, double *a, int *lda, double *w, double *work, int *lwork,
                 int *iwork, int *liwork, int *info);
int femm_zheevd_(char *jobz, char *uplo, int *n, CComplex *a, int *lda, double *w, CComplex *work,
                 int *lwork, double *rwork, int *lrwork, int *iwork, int *liwork, int *info);
int femm_dgelsd_(int *m, int *n, int *nrhs, double *a, int *lda, double *b, int *ldb, double *s,
                 double *rcond, int *rank, double *work, int *lwork, int *iwork, int *info);
int femm_zgelsd_(int *m, int *n, int *nrhs, CComplex *a, int *lda, CComplex *b, int *ldb, double *s,
                 double *rcond, int *rank, CComplex *work, int *lwork, double *rwork, int *iwork, int *info);
}

namespace {

double re_of(double x) { return x; }
double re_of(const CComplex &z) { return z.re; }
double cj(double x) { return x; }
CComplex cj(const CComplex &z) { return conj(z); }
double mag(double x) { return std::fabs(x); }
double mag(const CComplex &z) { return abs(z); }

// the routines, by element type
template <class T> struct Lap;
template <> struct Lap<double> {
    static void geqrf(int m, int n, double *a, int lda, double *tau, double *w, int lw, int *info) {
        femm_dgeqrf_(&m, &n, a, &lda, tau, w, &lw, info);
    }
    static void orgqr(int m, int n, int k, double *a, int lda, double *tau, double *w, int lw, int *info) {
        femm_dorgqr_(&m, &n, &k, a, &lda, tau, w, &lw, info);
    }
    static void gesdd(char jobz, int m, int n, double *a, int lda, double *s, double *u, int ldu,
                      double *vt, int ldvt, double *w, int lw, double *, int *iw, int *info) {
        femm_dgesdd_(&jobz, &m, &n, a, &lda, s, u, &ldu, vt, &ldvt, w, &lw, iw, info);
    }
    static void gesv(int n, int nrhs, double *a, int lda, int *ipiv, double *b, int ldb, int *info) {
        femm_dgesv_(&n, &nrhs, a, &lda, ipiv, b, &ldb, info);
    }
    static void getrf(int m, int n, double *a, int lda, int *ipiv, int *info) {
        femm_dgetrf_(&m, &n, a, &lda, ipiv, info);
    }
    static void potrf(char uplo, int n, double *a, int lda, int *info) {
        femm_dpotrf_(&uplo, &n, a, &lda, info);
    }
    static void gelsd(int m, int n, int nrhs, double *a, int lda, double *b, int ldb, double *s,
                      double rcond, int *rank, double *w, int lw, double *, int *iw, int *info) {
        femm_dgelsd_(&m, &n, &nrhs, a, &lda, b, &ldb, s, &rcond, rank, w, &lw, iw, info);
    }
};
template <> struct Lap<CComplex> {
    static void geqrf(int m, int n, CComplex *a, int lda, CComplex *tau, CComplex *w, int lw, int *info) {
        femm_zgeqrf_(&m, &n, a, &lda, tau, w, &lw, info);
    }
    static void orgqr(int m, int n, int k, CComplex *a, int lda, CComplex *tau, CComplex *w, int lw, int *info) {
        femm_zungqr_(&m, &n, &k, a, &lda, tau, w, &lw, info);
    }
    static void gesdd(char jobz, int m, int n, CComplex *a, int lda, double *s, CComplex *u, int ldu,
                      CComplex *vt, int ldvt, CComplex *w, int lw, double *rw, int *iw, int *info) {
        femm_zgesdd_(&jobz, &m, &n, a, &lda, s, u, &ldu, vt, &ldvt, w, &lw, rw, iw, info);
    }
    static void gesv(int n, int nrhs, CComplex *a, int lda, int *ipiv, CComplex *b, int ldb, int *info) {
        femm_zgesv_(&n, &nrhs, a, &lda, ipiv, b, &ldb, info);
    }
    static void getrf(int m, int n, CComplex *a, int lda, int *ipiv, int *info) {
        femm_zgetrf_(&m, &n, a, &lda, ipiv, info);
    }
    static void potrf(char uplo, int n, CComplex *a, int lda, int *info) {
        femm_zpotrf_(&uplo, &n, a, &lda, info);
    }
    static void gelsd(int m, int n, int nrhs, CComplex *a, int lda, CComplex *b, int ldb, double *s,
                      double rcond, int *rank, CComplex *w, int lw, double *rw, int *iw, int *info) {
        femm_zgelsd_(&m, &n, &nrhs, a, &lda, b, &ldb, s, &rcond, rank, w, &lw, rw, iw, info);
    }
};

// row-major m x n  ->  column-major with leading dimension ld (>= m), zero-padded
template <class T> std::vector<T> colmajor(const T *A, int m, int n, int ld = 0) {
    if (ld < m) ld = m;
    std::vector<T> F((size_t)ld * n, T(0));
    for (int i = 0; i < m; i++)
        for (int j = 0; j < n; j++) F[(size_t)j * ld + i] = A[(size_t)i * n + j];
    return F;
}

// column-major (leading dimension ld)  ->  row-major m x n
template <class T> void rowmajor(const T *F, int ld, int m, int n, T *A) {
    for (int i = 0; i < m; i++)
        for (int j = 0; j < n; j++) A[(size_t)i * n + j] = F[(size_t)j * ld + i];
}

// the optimal LWORK a workspace query (lwork = -1) reported in work[0]
template <class T> int lwork_of(const T &w, int at_least) {
    int q = (int)re_of(w);
    return q > at_least ? q : at_least;
}

// RWORK for zgesdd, as LAPACK 3.7 states it (3.2.2's documentation understates it)
size_t gesdd_rwork(int m, int n, char jobz) {
    size_t k = (size_t)std::min(m, n), mx = (size_t)std::max(m, n);
    return std::max<size_t>(1, jobz == 'N' ? 7 * k : k * std::max(5 * k + 7, 2 * mx + 2 * k + 1));
}

// RWORK and IWORK for gelsd, from LAPACK's statement of them, with SMLSIZ taken
// generously (ilaenv gives 25)
void gelsd_sizes(int m, int n, int nrhs, size_t *lrwork, size_t *liwork) {
    size_t mn = (size_t)std::max(1, std::min(m, n)), smlsiz = 50;
    size_t nlvl = (size_t)std::max(0, (int)std::floor(std::log2((double)mn / (double)(smlsiz + 1))) + 1);
    *lrwork = 10 * mn + 2 * mn * smlsiz + 8 * mn * nlvl + 3 * smlsiz * (size_t)nrhs
              + (smlsiz + 1) * (smlsiz + 1) + 64;
    *liwork = 3 * mn * nlvl + 11 * mn + 64;
}

bool g_out_of_memory = false;

// Run f; std::bad_alloc becomes a 0 (failure) with the flag set.
template <class F> int guarded(F f) {
    g_out_of_memory = false;
    try {
        return f();
    } catch (const std::bad_alloc &) {
        g_out_of_memory = true;
        return 0;
    }
}

template <class T> int qr_t(const T *A, int m, int n, char mode, T *Q, T *R) {
    if (m <= 0 || n <= 0) return 0;
    int k = std::min(m, n), info = 0, lwork = -1;
    std::vector<T> F = colmajor(A, m, n), tau(k);
    T q;
    Lap<T>::geqrf(m, n, F.data(), m, tau.data(), &q, lwork, &info);
    if (info != 0) return 0;
    lwork = lwork_of(q, n);
    std::vector<T> work(lwork);
    Lap<T>::geqrf(m, n, F.data(), m, tau.data(), work.data(), lwork, &info);
    if (info != 0) return 0;
    // R: the upper triangle (trapezoid) of the factored matrix -- k x n for
    // 'r' and 'reduced', m x n (zero rows below) for 'complete'
    int rr = (mode == 'c') ? m : k;
    for (int i = 0; i < rr; i++)
        for (int j = 0; j < n; j++)
            R[(size_t)i * n + j] = (j >= i && i < k) ? F[(size_t)j * m + i] : T(0);
    if (mode == 'r') return 1;
    // Q from the k reflectors held below the diagonal: m x k, or m x m
    int qc = (mode == 'c') ? m : k;
    std::vector<T> Qf((size_t)m * qc, T(0));
    for (int j = 0; j < k; j++)
        for (int i = 0; i < m; i++) Qf[(size_t)j * m + i] = F[(size_t)j * m + i];
    lwork = -1;
    Lap<T>::orgqr(m, qc, k, Qf.data(), m, tau.data(), &q, lwork, &info);
    if (info != 0) return 0;
    lwork = lwork_of(q, qc);
    work.assign(lwork, T(0));
    Lap<T>::orgqr(m, qc, k, Qf.data(), m, tau.data(), work.data(), lwork, &info);
    if (info != 0) return 0;
    rowmajor(Qf.data(), m, m, qc, Q);
    return 1;
}

template <class T> int svd_t(const T *A, int m, int n, bool uv, bool full, T *U, double *S, T *Vh) {
    if (m <= 0 || n <= 0) return 0;
    int k = std::min(m, n);
    char jobz = !uv ? 'N' : (full ? 'A' : 'S');
    int ucols = full ? m : k, vrows = full ? n : k;
    std::vector<T> F = colmajor(A, m, n);
    std::vector<T> Uf(uv ? (size_t)m * ucols : 1), VTf(uv ? (size_t)vrows * n : 1);
    std::vector<double> rwork(gesdd_rwork(m, n, jobz));
    std::vector<int> iwork((size_t)8 * k);
    int ldu = m, ldvt = uv ? vrows : 1, info = 0, lwork = -1;
    T q;
    Lap<T>::gesdd(jobz, m, n, F.data(), m, S, Uf.data(), ldu, VTf.data(), ldvt, &q, lwork,
                  rwork.data(), iwork.data(), &info);
    if (info != 0) return 0;
    lwork = lwork_of(q, 1);
    std::vector<T> work(lwork);
    Lap<T>::gesdd(jobz, m, n, F.data(), m, S, Uf.data(), ldu, VTf.data(), ldvt, work.data(), lwork,
                  rwork.data(), iwork.data(), &info);
    if (info != 0) return 0;
    if (uv) {
        rowmajor(Uf.data(), m, m, ucols, U);
        rowmajor(VTf.data(), vrows, vrows, n, Vh);
    }
    return 1;
}

template <class T> int solve_t(const T *A, int n, const T *B, int nrhs, T *X) {
    if (n <= 0 || nrhs <= 0) return 0;
    std::vector<T> F = colmajor(A, n, n), Bf = colmajor(B, n, nrhs);
    std::vector<int> ipiv(n);
    int info = 0;
    Lap<T>::gesv(n, nrhs, F.data(), n, ipiv.data(), Bf.data(), n, &info);
    if (info != 0) return 0;                          // > 0: an exactly singular U
    rowmajor(Bf.data(), n, n, nrhs, X);
    return 1;
}

template <class T> int inv_t(const T *A, int n, T *X) {
    if (n <= 0) return 0;
    std::vector<T> eye((size_t)n * n, T(0));          // not 'I' (a macro)
    for (int i = 0; i < n; i++) eye[(size_t)i * n + i] = T(1);
    return solve_t(A, n, eye.data(), n, X);
}

// numpy's slogdet (umath_linalg): after getrf, the sign is the row exchanges'
// parity times the unit phase of each pivot, and logabs the sum of log|pivot|
template <class T> int slogdet_t(const T *A, int n, T *sign, double *logabs) {
    if (n <= 0) return 0;
    std::vector<T> F = colmajor(A, n, n);
    std::vector<int> ipiv(n);
    int info = 0;
    Lap<T>::getrf(n, n, F.data(), n, ipiv.data(), &info);
    if (info < 0) return 0;
    if (info > 0) {                                   // an exactly zero pivot
        *sign = T(0);
        *logabs = -INFINITY;
        return 1;
    }
    int swaps = 0;
    for (int i = 0; i < n; i++) if (ipiv[i] != i + 1) swaps++;
    T s = T(swaps % 2 ? -1.0 : 1.0);
    double l = 0.0;
    for (int i = 0; i < n; i++) {
        T u = F[(size_t)i * n + i];
        double a = mag(u);
        s = s * (u / a);
        l += std::log(a);
    }
    *sign = s;
    *logabs = l;
    return 1;
}

template <class T> int det_t(const T *A, int n, T *out) {
    T s;
    double l;
    if (!slogdet_t(A, n, &s, &l)) return 0;
    *out = s * std::exp(l);                           // sign * exp(logdet), as numpy
    return 1;
}

template <class T> int cholesky_t(const T *A, int n, char uplo, T *L) {
    if (n <= 0) return 0;
    std::vector<T> F = colmajor(A, n, n);
    int info = 0;
    Lap<T>::potrf(uplo, n, F.data(), n, &info);
    if (info != 0) return 0;                          // > 0: not positive definite
    for (int i = 0; i < n; i++)
        for (int j = 0; j < n; j++) {
            bool keep = (uplo == 'L') ? (j <= i) : (j >= i);
            L[(size_t)i * n + j] = keep ? F[(size_t)j * n + i] : T(0);
        }
    return 1;
}

template <class T> int lstsq_t(const T *A, int m, int n, const T *B, int nrhs, double rcond,
                               T *X, double *S, int *rank) {
    if (m <= 0 || n <= 0 || nrhs <= 0) return 0;
    int ldb = std::max(m, n), info = 0, lwork = -1;
    std::vector<T> F = colmajor(A, m, n), Bf = colmajor(B, m, nrhs, ldb);
    size_t lrwork, liwork;
    gelsd_sizes(m, n, nrhs, &lrwork, &liwork);
    std::vector<double> rwork(lrwork);
    std::vector<int> iwork(liwork);
    T q;
    Lap<T>::gelsd(m, n, nrhs, F.data(), m, Bf.data(), ldb, S, rcond, rank, &q, lwork,
                  rwork.data(), iwork.data(), &info);
    if (info != 0) return 0;
    lwork = lwork_of(q, 1);
    std::vector<T> work(lwork);
    Lap<T>::gelsd(m, n, nrhs, F.data(), m, Bf.data(), ldb, S, rcond, rank, work.data(), lwork,
                  rwork.data(), iwork.data(), &info);
    if (info != 0) return 0;                          // > 0: the SVD did not converge
    rowmajor(Bf.data(), ldb, n, nrhs, X);
    return 1;
}

template <class T> int pinv_t(const T *A, int m, int n, double rcond, T *X) {
    if (m <= 0 || n <= 0) return 0;
    int k = std::min(m, n);
    std::vector<T> U((size_t)m * k), Vh((size_t)k * n);
    std::vector<double> S(k);
    if (!svd_t(A, m, n, true, false, U.data(), S.data(), Vh.data())) return 0;
    double cutoff = rcond * S[0];
    // X(n x m) = V diag(1/s) U^H ;  V[i][t] = conj(Vh[t][i]),  U^H[t][j] = conj(U[j][t])
    for (int i = 0; i < n; i++)
        for (int j = 0; j < m; j++) {
            T acc = T(0);
            for (int t = 0; t < k; t++)
                if (S[t] > cutoff)
                    acc = acc + cj(Vh[(size_t)t * n + i]) * T(1.0 / S[t]) * cj(U[(size_t)j * k + t]);
            X[(size_t)i * m + j] = acc;
        }
    return 1;
}

} // namespace

namespace femm_linalg {

bool out_of_memory() { return g_out_of_memory; }

int eig(const CComplex *A, int n, CComplex *D, CComplex *V) {
    return guarded([&]() -> int {
        if (n <= 0) return 0;
        std::vector<CComplex> F = colmajor(A, n, n), VR((size_t)n * n), vl(1);
        std::vector<double> rwork((size_t)2 * n);
        char jobvl = 'N', jobvr = V ? 'V' : 'N';
        int one = 1, ldvr = n, info = 0, lwork = -1;
        CComplex q;
        femm_zgeev_(&jobvl, &jobvr, &n, F.data(), &n, D, vl.data(), &one, VR.data(), &ldvr, &q, &lwork,
                    rwork.data(), &info);
        if (info != 0) return 0;
        lwork = lwork_of(q, 2 * n);
        std::vector<CComplex> work(lwork);
        femm_zgeev_(&jobvl, &jobvr, &n, F.data(), &n, D, vl.data(), &one, VR.data(), &ldvr, work.data(),
                    &lwork, rwork.data(), &info);
        if (info != 0) return 0;
        if (V) rowmajor(VR.data(), n, n, n, V);
        return 1;
    });
}

int eigh(const double *A, int n, char uplo, double *W, double *V) {
    return guarded([&]() -> int {
        if (n <= 0) return 0;
        std::vector<double> F = colmajor(A, n, n);
        char jobz = V ? 'V' : 'N';
        int info = 0, lwork = -1, liwork = -1, iq = 0;
        double q = 0;
        femm_dsyevd_(&jobz, &uplo, &n, F.data(), &n, W, &q, &lwork, &iq, &liwork, &info);
        if (info != 0) return 0;
        lwork = std::max(1, (int)q);
        liwork = std::max(1, iq);
        std::vector<double> work(lwork);
        std::vector<int> iwork(liwork);
        femm_dsyevd_(&jobz, &uplo, &n, F.data(), &n, W, work.data(), &lwork, iwork.data(), &liwork, &info);
        if (info != 0) return 0;
        if (V) rowmajor(F.data(), n, n, n, V);
        return 1;
    });
}

int eigh(const CComplex *A, int n, char uplo, double *W, CComplex *V) {
    return guarded([&]() -> int {
        if (n <= 0) return 0;
        std::vector<CComplex> F = colmajor(A, n, n);
        char jobz = V ? 'V' : 'N';
        int info = 0, lwork = -1, lrwork = -1, liwork = -1, iq = 0;
        CComplex q;
        double rq = 0;
        femm_zheevd_(&jobz, &uplo, &n, F.data(), &n, W, &q, &lwork, &rq, &lrwork, &iq, &liwork, &info);
        if (info != 0) return 0;
        lwork = std::max(1, (int)q.re);
        lrwork = std::max(1, (int)rq);
        liwork = std::max(1, iq);
        std::vector<CComplex> work(lwork);
        std::vector<double> rwork(lrwork);
        std::vector<int> iwork(liwork);
        femm_zheevd_(&jobz, &uplo, &n, F.data(), &n, W, work.data(), &lwork, rwork.data(), &lrwork,
                     iwork.data(), &liwork, &info);
        if (info != 0) return 0;
        if (V) rowmajor(F.data(), n, n, n, V);
        return 1;
    });
}

int qr(const double *A, int m, int n, char mode, double *Q, double *R) {
    return guarded([&]() { return qr_t(A, m, n, mode, Q, R); });
}
int qr(const CComplex *A, int m, int n, char mode, CComplex *Q, CComplex *R) {
    return guarded([&]() { return qr_t(A, m, n, mode, Q, R); });
}
int svd(const double *A, int m, int n, bool uv, bool full, double *U, double *S, double *Vh) {
    return guarded([&]() { return svd_t(A, m, n, uv, full, U, S, Vh); });
}
int svd(const CComplex *A, int m, int n, bool uv, bool full, CComplex *U, double *S, CComplex *Vh) {
    return guarded([&]() { return svd_t(A, m, n, uv, full, U, S, Vh); });
}
int solve(const double *A, int n, const double *B, int nrhs, double *X) {
    return guarded([&]() { return solve_t(A, n, B, nrhs, X); });
}
int solve(const CComplex *A, int n, const CComplex *B, int nrhs, CComplex *X) {
    return guarded([&]() { return solve_t(A, n, B, nrhs, X); });
}
int inv(const double *A, int n, double *X) {
    return guarded([&]() { return inv_t(A, n, X); });
}
int inv(const CComplex *A, int n, CComplex *X) {
    return guarded([&]() { return inv_t(A, n, X); });
}
int slogdet(const double *A, int n, double *sign, double *logabs) {
    return guarded([&]() { return slogdet_t(A, n, sign, logabs); });
}
int slogdet(const CComplex *A, int n, CComplex *sign, double *logabs) {
    return guarded([&]() { return slogdet_t(A, n, sign, logabs); });
}
int det(const double *A, int n, double *out) {
    return guarded([&]() { return det_t(A, n, out); });
}
int det(const CComplex *A, int n, CComplex *out) {
    return guarded([&]() { return det_t(A, n, out); });
}
int cholesky(const double *A, int n, char uplo, double *L) {
    return guarded([&]() { return cholesky_t(A, n, uplo, L); });
}
int cholesky(const CComplex *A, int n, char uplo, CComplex *L) {
    return guarded([&]() { return cholesky_t(A, n, uplo, L); });
}
int lstsq(const double *A, int m, int n, const double *B, int nrhs, double rcond, double *X, double *S, int *rank) {
    return guarded([&]() { return lstsq_t(A, m, n, B, nrhs, rcond, X, S, rank); });
}
int lstsq(const CComplex *A, int m, int n, const CComplex *B, int nrhs, double rcond, CComplex *X, double *S, int *rank) {
    return guarded([&]() { return lstsq_t(A, m, n, B, nrhs, rcond, X, S, rank); });
}
int pinv(const double *A, int m, int n, double rcond, double *X) {
    return guarded([&]() { return pinv_t(A, m, n, rcond, X); });
}
int pinv(const CComplex *A, int m, int n, double rcond, CComplex *X) {
    return guarded([&]() { return pinv_t(A, m, n, rcond, X); });
}

int dot(const CComplex *A, int m, int k, const CComplex *B, int n, CComplex *C) {
    return guarded([&]() -> int {
        if (m <= 0 || k <= 0 || n <= 0) return 0;
        // the triple loop common/fullmatrix.cpp had, in the same order
        for (int i = 0; i < m; i++)
            for (int j = 0; j < n; j++) {
                CComplex s(0, 0);
                for (int t = 0; t < k; t++) s = s + A[(size_t)i * k + t] * B[(size_t)t * n + j];
                C[(size_t)i * n + j] = s;
            }
        return 1;
    });
}

int norm(const CComplex *A, int count, double *out) {
    double s = 0;
    for (int i = 0; i < count; i++) s += absq(A[i]);
    *out = std::sqrt(s);
    return 1;
}

} // namespace femm_linalg
