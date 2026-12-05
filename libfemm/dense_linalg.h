// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// dense_linalg.h -- the dense linear algebra of the scripting layer's
// numpy.linalg (libfemm/py_clinalg.cpp). Matrices are row-major and
// contiguous, of double or of CComplex (bit-compatible with ulab's float and
// complex ndarray storage). Each function returns 1 on success, 0 on failure.
//
// These are numpy's own algorithms: LAPACK, from numpy's lapack_lite
// (third_party/lapack_lite, FEMM-VENDORED.md), called as numpy calls it -- the
// d routines for real input, the z routines for complex. The solvers do not
// use this; CFullMatrix (common/fullmatrix.h) is still theirs.

#ifndef FEMM_DENSE_LINALG_H
#define FEMM_DENSE_LINALG_H

#include "complex.h"

namespace femm_linalg {

    // True when the last call failed because memory ran out (std::bad_alloc:
    // a matrix of several thousand rows needs hundreds of MB per copy). Every
    // entry point below catches it and returns 0 rather than let a C++
    // exception reach MicroPython's C frames, which cannot pass it on -- the
    // program would terminate. py_clinalg turns it into MemoryError.
    bool out_of_memory();

    // Eigen-decomposition of n x n A (zgeev).  D[n] = eigenvalues; if V !=
    // nullptr, V[n*n] row-major with column j = eigenvector j (numpy's v[:,j]),
    // each of unit 2-norm with its largest component real, as LAPACK gives it.
    // Complex only: a real matrix's eigenvalues may be complex. 0 if the QR
    // iteration did not converge.
    int eig(const CComplex *A, int n, CComplex *D, CComplex *V = nullptr);

    // Eigen-decomposition of a Hermitian (real: symmetric) n x n A, from the
    // triangle named by uplo ('L' or 'U'), by zheevd/dsyevd: W[n] real and
    // ascending; V[n*n] row-major, columns the eigenvectors (nullptr: values
    // only). 0 if it did not converge.
    int eigh(const double *A, int n, char uplo, double *W, double *V);
    int eigh(const CComplex *A, int n, char uplo, double *W, CComplex *V);

    // QR of an m x n A (geqrf, then orgqr/ungqr), k = min(m, n), by numpy's
    // modes, as one character: 'r' R[k*n] only; 'd' (numpy's 'reduced', the
    // default) Q[m*k], R[k*n]; 'c' ('complete') Q[m*m], R[m*n]. Row-major.
    // (Q is ignored for 'r'.)
    int qr(const double *A, int m, int n, char mode, double *Q, double *R);
    int qr(const CComplex *A, int m, int n, char mode, CComplex *Q, CComplex *R);

    // SVD of m x n A (gesdd), k = min(m, n): S[k] real, descending. With uv,
    // U and Vh too: full -- U[m*m], Vh[n*n] (numpy's default); not full --
    // U[m*k], Vh[k*n]. Row-major; Vh is V^H. 0 if it did not converge.
    int svd(const double *A, int m, int n, bool uv, bool full, double *U, double *S, double *Vh);
    int svd(const CComplex *A, int m, int n, bool uv, bool full, CComplex *U, double *S, CComplex *Vh);

    // Solve A X = B (gesv).  A is n x n, B and X are n x nrhs (row-major).
    // 0 if A is singular.
    int solve(const double *A, int n, const double *B, int nrhs, double *X);
    int solve(const CComplex *A, int n, const CComplex *B, int nrhs, CComplex *X);

    // Inverse of n x n A into X[n*n] (gesv against the identity, as numpy
    // computes it). 0 if singular.
    int inv(const double *A, int n, double *X);
    int inv(const CComplex *A, int n, CComplex *X);

    // sign and log|det| of n x n A (getrf): sign is +-1 (real) or of unit
    // modulus (complex), 0 with logabs = -inf for a singular matrix -- numpy's
    // slogdet. det is sign * exp(logabs), as numpy computes it, so that an
    // overflow is an infinity rather than nan.
    int slogdet(const double *A, int n, double *sign, double *logabs);
    int slogdet(const CComplex *A, int n, CComplex *sign, double *logabs);
    int det(const double *A, int n, double *out);
    int det(const CComplex *A, int n, CComplex *out);

    // Cholesky factor of a Hermitian positive-definite n x n A (potrf), from
    // and into the triangle named by uplo: 'L' gives L with A = L L^H, 'U'
    // gives U with A = U^H U; the other triangle of the result is zero. 0 if A
    // is not positive definite.
    int cholesky(const double *A, int n, char uplo, double *L);
    int cholesky(const CComplex *A, int n, char uplo, CComplex *L);

    // Least squares (gelsd): X[n*nrhs] minimises |A X - B| for m x n A and
    // m x nrhs B, singular values below rcond * s_max taken as zero; S[min]
    // the singular values, *rank the effective rank. Row-major.
    int lstsq(const double *A, int m, int n, const double *B, int nrhs, double rcond,
              double *X, double *S, int *rank);
    int lstsq(const CComplex *A, int m, int n, const CComplex *B, int nrhs, double rcond,
              CComplex *X, double *S, int *rank);

    // Moore-Penrose pseudo-inverse of m x n A into X[n*m] (row-major), from the
    // SVD: singular values above rcond * the largest are inverted (numpy's
    // default rcond is 1e-15).
    int pinv(const double *A, int m, int n, double rcond, double *X);
    int pinv(const CComplex *A, int m, int n, double rcond, CComplex *X);

    // Matrix product C = A B.  A is m x k, B is k x n, C is m x n (row-major).
    int dot(const CComplex *A, int m, int k, const CComplex *B, int n, CComplex *C);

    // Frobenius norm of a `count`-element contiguous buffer into *out.
    int norm(const CComplex *A, int count, double *out);

}

#endif // FEMM_DENSE_LINALG_H
