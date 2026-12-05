# SPDX-License-Identifier: BSD-3-Clause AND MIT
# Adapted from SciPy 1.18.1 (scipy/linalg/_basic.py, _decomp*.py,
# _special_matrices.py), Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy
# Developers; see LICENSE.txt in this directory. expm is Higham's
# scaling-and-squaring Pade algorithm (SIAM J. Matrix Anal. Appl. 26(4), 2005).
# femm-qt's changes: Copyright (C) 2026 David Meeker and contributors, MIT.
#
# scipy.linalg with scipy's signatures and defaults (note cholesky, cho_factor
# and solve_triangular default to the UPPER triangle, as scipy's do), over the
# built-in numpy.linalg, which is LAPACK.

import math
import numpy as np
from scipy._lib import LinAlgError, warn, is_array, is_complex, asfloat, banded_solve

_nl = np.linalg


class LinAlgWarning(Exception):            # scipy: RuntimeWarning, which MicroPython lacks
    pass


def _square(a, what):
    a = asfloat(a)
    if len(a.shape) != 2 or a.shape[0] != a.shape[1]:
        raise ValueError('expected square matrix')
    return a


def _finite(a, check_finite):
    if check_finite and not np.all(np.isfinite(a)):
        raise ValueError('array must not contain infs or NaNs')
    return a


def _eye(n, cplx):
    e = np.eye(n)
    return e * (1 + 0j) if cplx else e


def _conjT(a):
    return a.transpose().conjugate() if a.dtype == np.complex else a.transpose()


def _dot(a, b):
    return np.dot(a, b)


def _copy(a):
    return a.copy()


# ----------------------------------------------------------------- solve

def solve(a, b, lower=False, overwrite_a=False, overwrite_b=False, check_finite=True,
          assume_a=None, transposed=False):
    a = _finite(_square(a, 'solve'), check_finite)
    b = _finite(asfloat(b), check_finite)
    if b.shape[0] != a.shape[0]:
        raise ValueError('Input b has to have same number of rows as input a')
    if assume_a not in (None, 'gen', 'general', 'sym', 'symmetric', 'her', 'hermitian',
                        'pos', 'positive definite', 'diagonal', 'tridiagonal', 'banded',
                        'upper triangular', 'lower triangular'):
        raise ValueError('%s is not a recognized matrix structure' % assume_a)
    if assume_a in ('upper triangular', 'lower triangular'):
        return solve_triangular(a, b, lower=assume_a == 'lower triangular',
                                trans=1 if transposed else 0)
    if assume_a in ('sym', 'symmetric', 'her', 'hermitian', 'pos', 'positive definite'):
        a = _fill_triangle(a, lower, assume_a in ('her', 'hermitian', 'pos', 'positive definite'))
    if transposed:
        if a.dtype == np.complex:
            raise NotImplementedError('scipy.linalg.solve can currently not solve a^T x = b or '
                                      'a^H x = b for complex matrices.')
        a = a.transpose()
    try:
        x = _nl.solve(a, b)
    except LinAlgError:
        raise LinAlgError('Matrix is singular.')
    _rcond_warn(a)
    return x


def _fill_triangle(a, lower, herm):
    # scipy reads only one triangle of a symmetric/Hermitian matrix.
    n = a.shape[0]
    t = np.tril(a) if lower else np.triu(a)
    d = np.diag(np.diag(t))
    other = _conjT(t) if herm else t.transpose()
    return t + other - d


def _rcond_warn(a):
    try:
        s = _nl.svd(a, compute_uv=False)
        if s[0] > 0 and s[-1] / s[0] < 2.220446049250313e-16:
            warn('Ill-conditioned matrix (rcond=%.5g): result may not be accurate.'
                 % (s[-1] / s[0]), 'LinAlgWarning')
    except Exception:
        pass


def inv(a, overwrite_a=False, check_finite=True, *, assume_a=None, lower=False):
    a = _finite(_square(a, 'inv'), check_finite)
    if assume_a in ('sym', 'symmetric', 'her', 'hermitian', 'pos', 'positive definite'):
        a = _fill_triangle(a, lower, assume_a != 'sym' and assume_a != 'symmetric')
    try:
        return _nl.inv(a)
    except LinAlgError:
        raise LinAlgError('singular matrix')


def det(a, overwrite_a=False, check_finite=True):
    a = _finite(_square(a, 'det'), check_finite)
    return _nl.det(a)


def lstsq(a, b, cond=None, overwrite_a=False, overwrite_b=False, check_finite=True,
          lapack_driver=None):
    a = _finite(asfloat(a), check_finite)
    b = _finite(asfloat(b), check_finite)
    if len(a.shape) != 2:
        raise ValueError('Input array a should be 2D')
    m, n = a.shape
    if b.shape[0] != m:
        raise ValueError('Shape mismatch: a and b should have the same number of rows (%d != %d).'
                         % (m, b.shape[0]))
    if m == 0 or n == 0:
        raise NotImplementedError('lstsq: empty matrices are not supported')
    rcond = -1 if cond is None else cond
    x, _r, rank, s = _nl.lstsq(a, b, rcond=None if cond is None else rcond)
    if m > n:
        # scipy 1.18: an overdetermined system always has residuals, nan
        # where the matrix is not of full column rank
        r = b - _dot(a, x)
        if len(b.shape) == 1:
            resids = float(np.sum(np.abs(r) ** 2)) if rank == n else float('nan')
        else:
            resids = np.sum(np.abs(r) ** 2, axis=0) if rank == n else \
                np.full((b.shape[1],), float('nan'))
    else:
        resids = np.zeros(0)
    return x, resids, rank, s


def pinv(a, *, atol=None, rtol=None, return_rank=False, check_finite=True):
    a = _finite(asfloat(a), check_finite)
    u, s, vh = _nl.svd(a, full_matrices=False)
    t = u.dtype
    maxS = float(np.max(s)) if len(s) else 0.0
    atol = 0.0 if atol is None else atol
    rtol = max(a.shape) * 2.220446049250313e-16 if rtol is None else rtol
    if atol < 0.0 or rtol < 0.0:
        raise ValueError('atol and rtol values must be positive.')
    val = atol + maxS * rtol
    rank = int(np.sum(s > val))
    u = u[:, :rank]
    u = u / s[:rank]
    B = _conjT(_dot(u, vh[:rank]))
    if return_rank:
        return B, rank
    return B


def norm(a, ord=None, axis=None, keepdims=False, check_finite=True):
    a = _finite(asfloat(a), check_finite)
    return _nl.norm(a, ord=ord, axis=axis, keepdims=keepdims)


# ------------------------------------------------------------- triangles

def solve_triangular(a, b, trans=0, lower=False, unit_diagonal=False, overwrite_b=False,
                     check_finite=True):
    a = _finite(_square(a, 'solve_triangular'), check_finite)
    b = _finite(asfloat(b), check_finite)
    n = a.shape[0]
    if b.shape[0] != n:
        raise ValueError('shapes of a %s and b %s are incompatible' % (a.shape, b.shape))
    if trans in (0, 'N'):
        t = a
    elif trans in (1, 'T'):
        t, lower = a.transpose(), not lower
    elif trans in (2, 'C'):
        t, lower = _conjT(a), not lower
    else:
        raise ValueError('invalid trans')
    cplx = t.dtype == np.complex or b.dtype == np.complex
    t = np.tril(t) if lower else np.triu(t)
    if unit_diagonal:
        t = t - np.diag(np.diag(t)) + np.eye(n)
    if cplx:
        t = t * (1 + 0j)
    vec = len(b.shape) == 1
    x = (b.reshape((n, 1)) if vec else b) * ((1 + 0j) if cplx else 1.0)
    x = x.copy()
    order = range(n) if lower else range(n - 1, -1, -1)
    for i in order:
        d = t[i, i]
        if d == 0:
            raise LinAlgError('singular matrix: resolution failed at diagonal %d' % i)
        if lower and i > 0:
            x[i] = (x[i] - _dot(t[i, :i], x[:i])) / d
        elif not lower and i < n - 1:
            x[i] = (x[i] - _dot(t[i, i + 1:], x[i + 1:])) / d
        else:
            x[i] = x[i] / d
    return x.reshape((n,)) if vec else x


def cholesky(a, lower=False, overwrite_a=False, check_finite=True):
    a = _finite(_square(a, 'cholesky'), check_finite)
    try:
        L = _nl.cholesky(a)
    except LinAlgError:
        raise LinAlgError('the leading minor not positive definite')
    return L if lower else _conjT(L)


def cho_factor(a, lower=False, overwrite_a=False, check_finite=True):
    # The other triangle of c is documented as "random data", only the
    # factor's being used; scipy 1.18's C core leaves it zero (1.17 left a's
    # entries there), and so does this.
    a = _finite(_square(a, 'cho_factor'), check_finite)
    return cholesky(a, lower=lower, check_finite=False), bool(lower)


def cho_solve(c_and_lower, b, overwrite_b=False, check_finite=True):
    (c, lower) = c_and_lower
    c = _finite(_square(c, 'cho_solve'), check_finite)
    b = _finite(asfloat(b), check_finite)
    if c.shape[0] != b.shape[0]:
        raise ValueError('The factored matrix c is not compatible with the given right hand side.')
    if lower:
        y = solve_triangular(c, b, lower=True, check_finite=False)
        return solve_triangular(c, y, lower=True, trans=2, check_finite=False)
    y = solve_triangular(c, b, lower=False, trans=2, check_finite=False)
    return solve_triangular(c, y, lower=False, check_finite=False)


# ---------------------------------------------------------------------- LU

def _getrf(a):
    # LU with partial pivoting, as LAPACK's dgetrf: the largest modulus in
    # the column (the first of equals), rows swapped in place.
    m, n = a.shape
    lu = a.copy()
    piv = [0] * min(m, n)
    for k in range(min(m, n)):
        col = np.abs(lu[k:, k])
        p = k + int(np.argmax(col))
        piv[k] = p
        if p != k:
            rk = lu[k].copy()
            lu[k] = lu[p]
            lu[p] = rk
        d = lu[k, k]
        if d == 0:
            warn('Diagonal number %d is exactly zero. Singular matrix.' % (k + 1),
                 'LinAlgWarning')
            continue
        if k + 1 < m:
            lu[k + 1:, k] = lu[k + 1:, k] / d
            if k + 1 < n:
                lu[k + 1:, k + 1:] = lu[k + 1:, k + 1:] - np.outer(lu[k + 1:, k], lu[k, k + 1:])
    return lu, piv


def lu_factor(a, overwrite_a=False, check_finite=True):
    a = _finite(asfloat(a), check_finite)
    if len(a.shape) != 2:
        raise ValueError('expected matrix')
    lu, piv = _getrf(a)
    return lu, np.array(piv, dtype=np.int32)


def lu_solve(lu_and_piv, b, trans=0, overwrite_b=False, check_finite=True):
    (lu, piv) = lu_and_piv
    lu = _finite(asfloat(lu), check_finite)
    b = _finite(asfloat(b), check_finite)
    n = lu.shape[0]
    if b.shape[0] != n:
        raise ValueError('Shapes of lu %s and b %s are incompatible' % (lu.shape, b.shape))
    cplx = lu.dtype == np.complex or b.dtype == np.complex
    x = (b * (1 + 0j) if cplx else b * 1.0).copy()
    piv = [int(p) for p in piv]
    if trans in (0, 'N'):
        for k in range(len(piv)):
            p = piv[k]
            if p != k:
                r = x[k].copy() if len(x.shape) > 1 else x[k]
                x[k] = x[p]
                x[p] = r
        y = solve_triangular(lu, x, lower=True, unit_diagonal=True, check_finite=False)
        return solve_triangular(lu, y, lower=False, check_finite=False)
    t = 1 if trans in (1, 'T') else 2
    y = solve_triangular(lu, x, lower=False, trans=t, check_finite=False)
    y = solve_triangular(lu, y, lower=True, trans=t, unit_diagonal=True, check_finite=False)
    for k in range(len(piv) - 1, -1, -1):
        p = piv[k]
        if p != k:
            r = y[k].copy() if len(y.shape) > 1 else y[k]
            y[k] = y[p]
            y[p] = r
    return y


def lu(a, permute_l=False, overwrite_a=False, check_finite=True, p_indices=False):
    a = _finite(asfloat(a), check_finite)
    if len(a.shape) != 2:
        raise ValueError('The input array must be at least two-dimensional.')
    m, n = a.shape
    k = min(m, n)
    f, piv = _getrf(a)
    perm = list(range(m))
    for i in range(len(piv)):
        p = piv[i]
        perm[i], perm[p] = perm[p], perm[i]
    L = np.tril(f[:, :k], -1) + np.eye(m, M=k) * ((1 + 0j) if f.dtype == np.complex else 1.0)
    U = np.triu(f[:k, :])
    # a = P @ L @ U, with P[perm[i], i] = 1
    if permute_l:
        return _rows(L, _inverse(perm)), U          # P @ L
    if p_indices:
        return np.array(perm, dtype=np.int32), L, U
    P = np.zeros((m, m))
    for i in range(m):
        P[perm[i], i] = 1.0
    return P, L, U


def _inverse(perm):
    inv = [0] * len(perm)
    for i, p in enumerate(perm):
        inv[p] = i
    return inv


def _rows(a, order):
    out = a.copy()
    for i, r in enumerate(order):
        out[i] = a[r]
    return out


# --------------------------------------------------------- eigenproblems

def eig(a, b=None, left=False, right=True, overwrite_a=False, overwrite_b=False,
        check_finite=True, homogeneous_eigvals=False):
    a = _finite(_square(a, 'eig'), check_finite)
    if b is not None:
        b = _finite(_square(b, 'eig'), check_finite)
        if b.shape != a.shape:
            raise ValueError('a and b must have the same shape')
        a = solve(b, a, check_finite=False)
    if left:
        raise NotImplementedError('eig: left=True is not supported')
    if homogeneous_eigvals:
        raise NotImplementedError('eig: homogeneous_eigvals=True is not supported')
    w, v = _nl.eig(a)
    w = w * (1 + 0j)
    if not right:
        return w
    return w, v


def eigvals(a, b=None, overwrite_a=False, check_finite=True, homogeneous_eigvals=False):
    return eig(a, b=b, right=False, check_finite=check_finite,
               homogeneous_eigvals=homogeneous_eigvals)


def eigh(a, b=None, *, lower=True, eigvals_only=False, overwrite_a=False, overwrite_b=False,
         type=1, check_finite=True, subset_by_index=None, subset_by_value=None, driver=None):
    a = _finite(_square(a, 'eigh'), check_finite)
    a = _fill_triangle(a, lower, True)
    if b is None:
        w, v = _nl.eigh(a)
    else:
        if type != 1:
            raise NotImplementedError('eigh: only type=1 is supported')
        b = _finite(_square(b, 'eigh'), check_finite)
        b = _fill_triangle(b, lower, True)
        try:
            L = _nl.cholesky(b)
        except LinAlgError:
            raise LinAlgError('The leading minor of order %d of B is not positive definite. '
                              'The factorization of B could not be completed and no '
                              'eigenvalues or eigenvectors were computed.' % b.shape[0])
        Li = solve_triangular(L, _eye(L.shape[0], L.dtype == np.complex), lower=True)
        C = _dot(_dot(Li, a), _conjT(Li))
        C = (C + _conjT(C)) / 2
        w, y = _nl.eigh(C)
        v = _dot(_conjT(Li), y)
    if subset_by_index is not None:
        lo, hi = int(subset_by_index[0]), int(subset_by_index[1])
        n = len(w)
        if not (0 <= lo <= hi < n):
            raise ValueError('Requested eigenvalue indices are not valid. Valid range is '
                             '[0, %d] and start <= end, but start=%d, end=%d is given'
                             % (n - 1, lo, hi))
        w = w[lo:hi + 1]
        v = v[:, lo:hi + 1]
    if subset_by_value is not None:
        lo, hi = float(subset_by_value[0]), float(subset_by_value[1])
        keep = [i for i in range(len(w)) if lo < w[i] <= hi]
        w = np.array([w[i] for i in keep])
        v = v[:, np.array(keep, dtype=np.int32)] if keep else np.zeros((a.shape[0], 0))
    if eigvals_only:
        return w
    return w, v


def eigvalsh(a, b=None, *, lower=True, overwrite_a=False, overwrite_b=False, type=1,
             check_finite=True, subset_by_index=None, subset_by_value=None, driver=None):
    return eigh(a, b=b, lower=lower, eigvals_only=True, type=type, check_finite=check_finite,
                subset_by_index=subset_by_index, subset_by_value=subset_by_value)


# --------------------------------------------------------- decompositions

def svd(a, full_matrices=True, compute_uv=True, overwrite_a=False, check_finite=True,
        lapack_driver='gesdd'):
    a = _finite(asfloat(a), check_finite)
    if len(a.shape) != 2:
        raise ValueError('expected matrix')
    if lapack_driver not in ('gesdd', 'gesvd'):
        raise ValueError('lapack_driver must be "gesdd" or "gesvd", not "%s"' % lapack_driver)
    return _nl.svd(a, full_matrices=full_matrices, compute_uv=compute_uv)


def svdvals(a, overwrite_a=False, check_finite=True):
    return svd(a, compute_uv=False, check_finite=check_finite)


def qr(a, overwrite_a=False, lwork=None, mode='full', pivoting=False, check_finite=True):
    a = _finite(asfloat(a), check_finite)
    if mode not in ('full', 'r', 'economic', 'raw'):
        raise ValueError("Mode argument should be one of ['full', 'r', 'economic', 'raw']")
    if pivoting:
        raise NotImplementedError('qr: pivoting=True is not supported')
    if mode == 'raw':
        raise NotImplementedError("qr: mode='raw' is not supported")
    if len(a.shape) != 2:
        raise ValueError('expected a 2-D array')
    if mode == 'r':
        return (_nl.qr(a, mode='complete')[1] if a.shape[0] > a.shape[1] else _nl.qr(a, mode='r'),)
    if mode == 'economic':
        return _nl.qr(a, mode='reduced')
    return _nl.qr(a, mode='complete')


def null_space(A, rcond=None, *, overwrite_a=False, check_finite=True, lapack_driver='gesdd'):
    A = _finite(asfloat(A), check_finite)
    u, s, vh = _nl.svd(A, full_matrices=True)
    M, N = u.shape[0], vh.shape[1]
    if rcond is None:
        rcond = 2.220446049250313e-16 * max(M, N)
    tol = (float(np.max(s)) if len(s) else 0.0) * rcond
    num = int(np.sum(s > tol))
    Q = _conjT(vh[num:, :])
    return Q


def orth(A, rcond=None):
    A = asfloat(A)
    u, s, vh = _nl.svd(A, full_matrices=False)
    M, N = u.shape[0], vh.shape[1]
    if rcond is None:
        rcond = 2.220446049250313e-16 * max(M, N)
    tol = (float(np.max(s)) if len(s) else 0.0) * rcond
    num = int(np.sum(s > tol))
    return u[:, :num]


def solve_banded(l_and_u, ab, b, overwrite_ab=False, overwrite_b=False, check_finite=True):
    (nlower, nupper) = l_and_u
    ab = _finite(asfloat(ab), check_finite)
    b = _finite(asfloat(b), check_finite)
    if ab.shape[0] != nlower + nupper + 1:
        raise ValueError('invalid values for the number of lower and upper diagonals: l+u+1 (%d) '
                         'does not equal ab.shape[0] (%d)' % (nlower + nupper + 1, ab.shape[0]))
    n = ab.shape[1]
    if b.shape[0] != n:
        raise ValueError('shapes of ab %s and b %s are incompatible' % (ab.shape, b.shape))
    abl = ab.tolist()
    cplx = ab.dtype == np.complex or b.dtype == np.complex

    def rows():
        out = []
        for i in range(n):
            r = {}
            for j in range(max(0, i - nlower), min(n, i + nupper + 1)):
                r[j] = abl[nupper + i - j][j]
            out.append(r)
        return out
    vec = len(b.shape) == 1
    cols = [b.tolist()] if vec else [[row[j] for row in b.tolist()] for j in range(b.shape[1])]
    try:
        xs = [banded_solve(rows(), c) for c in cols]
    except LinAlgError:
        raise LinAlgError('singular matrix')
    dt = np.complex if cplx else np.float
    if vec:
        return np.array(xs[0], dtype=dt)
    return np.array(xs, dtype=dt).transpose()


def cholesky_banded(ab, overwrite_ab=False, lower=False, check_finite=True):
    # LAPACK's dpbtrf for a real symmetric positive definite band matrix in
    # scipy's band storage (upper: ab[u + i - j, j] = a[i, j] for i <= j;
    # lower: ab[i - j, j] = a[i, j] for i >= j). For bands this narrow dpbtrf
    # calls its unblocked dpbtf2, which this follows: the pivot's square root,
    # its row (column) scaled by 1/pivot, and the rank-1 update (dsyr) of the
    # trailing block. The factor comes back in the same storage.
    a = _finite(asfloat(ab), check_finite)
    if len(a.shape) != 2:
        raise ValueError('expected a 2-D band matrix')
    if a.dtype == np.complex:
        raise NotImplementedError('cholesky_banded: complex band matrices are not supported')
    kd = a.shape[0] - 1
    n = a.shape[1]
    b = [list(r) for r in a.tolist()]
    for j in range(n):
        ajj = b[kd][j] if not lower else b[0][j]
        if not ajj > 0.0:
            raise LinAlgError('%d-th leading minor not positive definite' % (j + 1))
        ajj = math.sqrt(ajj)
        kn = min(kd, n - 1 - j)
        r = 1.0 / ajj
        if not lower:
            b[kd][j] = ajj
            for l in range(1, kn + 1):
                b[kd - l][j + l] *= r
            x = [0.0] + [b[kd - l][j + l] for l in range(1, kn + 1)]
            for q in range(1, kn + 1):
                for p in range(1, q + 1):
                    b[kd + p - q][j + q] -= x[p] * x[q]
        else:
            b[0][j] = ajj
            for l in range(1, kn + 1):
                b[l][j] *= r
            x = [0.0] + [b[l][j] for l in range(1, kn + 1)]
            for q in range(1, kn + 1):
                for p in range(q, kn + 1):
                    b[p - q][j + q] -= x[p] * x[q]
    return np.array(b)


def cho_solve_banded(cb_and_lower, b, overwrite_b=False, check_finite=True):
    # LAPACK's dpbtrs: with A = U^T U (or L L^T) from cholesky_banded, solve
    # the triangular systems in turn
    cb, lower = cb_and_lower
    c = _finite(asfloat(cb), check_finite)
    rhs = _finite(asfloat(b), check_finite)
    kd = c.shape[0] - 1
    n = c.shape[1]
    if rhs.shape[0] != n:
        raise ValueError('shapes of cb and b are not compatible.')
    cl = c.tolist()

    def U(i, j):                     # the upper factor, i <= j <= i + kd
        return cl[kd + i - j][j] if not lower else cl[j - i][i]
    vec = len(rhs.shape) == 1
    cols = [rhs.tolist()] if vec else [[row[k] for row in rhs.tolist()] for k in range(rhs.shape[1])]
    out = []
    for y in cols:
        y = list(y)
        for i in range(n):                         # U^T z = b
            s = y[i]
            for k in range(max(0, i - kd), i):
                s -= U(k, i) * y[k]
            y[i] = s / U(i, i)
        for i in range(n - 1, -1, -1):             # U x = z
            s = y[i]
            for k in range(i + 1, min(n, i + kd + 1)):
                s -= U(i, k) * y[k]
            y[i] = s / U(i, i)
        out.append(y)
    if vec:
        return np.array(out[0])
    return np.array(out).transpose()


# ------------------------------------------------------------ functions

_PADE = {
    3: (120., 60., 12., 1.),
    5: (30240., 15120., 3360., 420., 30., 1.),
    7: (17297280., 8648640., 1995840., 277200., 25200., 1512., 56., 1.),
    9: (17643225600., 8821612800., 2075673600., 302702400., 30270240., 2162160., 110880.,
        3960., 90., 1.),
    13: (64764752532480000., 32382376266240000., 7771770303897600., 1187353796428800.,
         129060195264000., 10559470521600., 670442572800., 33522128640., 1323241920.,
         40840800., 960960., 16380., 182., 1.)}
_THETA = ((3, 1.495585217958292e-2), (5, 2.539398330063230e-1),
          (7, 9.504178996162932e-1), (9, 2.097847961257068e0))
_THETA13 = 5.371920351148152e0


def expm(A):
    A = asfloat(A)
    if len(A.shape) == 0 or (len(A.shape) == 1):
        raise ValueError('The input array must be at least two-dimensional')
    if A.shape[0] != A.shape[1]:
        raise ValueError('expected a square matrix')
    n = A.shape[0]
    if n == 0:
        return A.copy()
    cplx = A.dtype == np.complex
    if n == 1:
        v = A[0, 0]
        r = np.zeros((1, 1)) * ((1 + 0j) if cplx else 1.0)
        r[0, 0] = (np.exp(v * (1 + 0j)) if cplx else math.exp(v))
        return r
    I = _eye(n, cplx)
    nrm = float(np.max(np.sum(np.abs(A), axis=0)))
    for m, theta in _THETA:
        if nrm <= theta:
            b = _PADE[m]
            A2 = _dot(A, A)
            P = I * b[1]
            Q = I * b[0]
            Ak = I
            for k in range(1, m // 2 + 1):
                Ak = _dot(Ak, A2)
                P = P + Ak * b[2 * k + 1]
                Q = Q + Ak * b[2 * k]
            U = _dot(A, P)
            return _nl.solve(Q - U, Q + U)
    s = max(0, int(math.ceil(math.log(nrm / _THETA13, 2))))
    A = A / (2.0 ** s)
    b = _PADE[13]
    A2 = _dot(A, A)
    A4 = _dot(A2, A2)
    A6 = _dot(A2, A4)
    U = _dot(A, _dot(A6, b[13] * A6 + b[11] * A4 + b[9] * A2) +
             b[7] * A6 + b[5] * A4 + b[3] * A2 + b[1] * I)
    V = _dot(A6, b[12] * A6 + b[10] * A4 + b[8] * A2) + b[6] * A6 + b[4] * A4 + \
        b[2] * A2 + b[0] * I
    R = _nl.solve(V - U, V + U)
    for k in range(s):
        R = _dot(R, R)
    return R


# ------------------------------------------------------ special matrices

def block_diag(*arrs):
    if arrs == ():
        arrs = ([],)
    mats = []
    for a in arrs:
        a = asfloat(a) if not (isinstance(a, list) and len(a) == 0) else np.zeros((1, 0))
        if len(a.shape) == 0:
            a = a.reshape((1, 1))
        elif len(a.shape) == 1:
            a = a.reshape((1, a.shape[0]))
        mats.append(a)
    cplx = any([m.dtype == np.complex for m in mats])
    r = sum([m.shape[0] for m in mats])
    c = sum([m.shape[1] for m in mats])
    out = np.zeros((r, c)) * ((1 + 0j) if cplx else 1.0)
    i = j = 0
    for m in mats:
        for p in range(m.shape[0]):
            for q in range(m.shape[1]):
                out[i + p, j + q] = m[p, q]
        i += m.shape[0]
        j += m.shape[1]
    return out


def toeplitz(c, r=None):
    c = asfloat(c).flatten()
    if r is None:
        r = c.conjugate() if c.dtype == np.complex else c
    else:
        r = asfloat(r).flatten()
    m, n = len(c), len(r)
    cplx = c.dtype == np.complex or r.dtype == np.complex
    out = np.zeros((m, n)) * ((1 + 0j) if cplx else 1.0)
    for i in range(m):
        for j in range(n):
            out[i, j] = c[i - j] if i >= j else r[j - i]
    return out


def hankel(c, r=None):
    c = asfloat(c).flatten()
    r = np.zeros(len(c)) if r is None else asfloat(r).flatten()
    m, n = len(c), len(r)
    cplx = c.dtype == np.complex or r.dtype == np.complex
    out = np.zeros((m, n)) * ((1 + 0j) if cplx else 1.0)
    for i in range(m):
        for j in range(n):
            out[i, j] = c[i + j] if i + j < m else r[i + j - m + 1]
    return out


def circulant(c):
    c = asfloat(c).flatten()
    n = len(c)
    out = np.zeros((n, n)) * ((1 + 0j) if c.dtype == np.complex else 1.0)
    for i in range(n):
        for j in range(n):
            out[i, j] = c[(i - j) % n]
    return out
