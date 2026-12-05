# SPDX-License-Identifier: BSD-3-Clause AND MIT AND Minpack
# The wrappers -- curve_fit, leastsq, least_squares, fsolve, root -- are
# adapted from SciPy 1.18.1 (scipy/optimize/_minpack_py.py, _lsq/,
# _root.py), Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy Developers;
# see LICENSE.txt in this directory: their arguments, defaults, finite-
# difference steps, results, messages and covariance. femm-qt's changes:
# Copyright (C) 2026 David Meeker and contributors, MIT.
#
# _lmdif and its helpers (_enorm, _qrfac, _lmpar, _qrsolv) are transcribed
# from MINPACK's Fortran (lmdif, lmder, enorm, qrfac, lmpar, qrsolv; Moré,
# Garbow and Hillstrom, Argonne National Laboratory, 1980), Minpack
# Copyright Notice (1999) University of Chicago. All rights reserved; see
# LICENSE.minpack in this directory. This product includes software
# developed by the University of Chicago, as Operator of Argonne National
# Laboratory. femm-qt's changes: the Fortran in Python, a square written as a
# product, the last Jacobian returned, and lmder's counting with an analytic
# Jacobian.
#
# leastsq, curve_fit and least_squares(method='lm') run _lmdif, as scipy
# runs MINPACK. least_squares with bounds (scipy's trust-region-reflective
# solver) and fsolve (scipy's MINPACK hybrd) use _lm, a simpler
# Levenberg-Marquardt (Marquardt's diagonal scaling, Nielsen's damping
# update, bounds by projection) with MINPACK's convergence tests: it reaches
# the same solutions by other iterates, so those agree to the tolerances,
# not to the last digit.

import math
import numpy as np
from scipy._lib import OptimizeResult, warn, is_array, asfloat, LinAlgError

_EPS = 2.220446049250313e-16
_INF = float('inf')


def _vec(v):
    if is_array(v):
        return asfloat(v).flatten() if len(v.shape) != 1 else asfloat(v)
    if isinstance(v, (list, tuple)):
        return asfloat(v).flatten()
    return np.array([float(v)])


def _norm(v):
    return math.sqrt(float(np.sum(v * v)))


def _lm(F, x0, J, ftol, xtol, gtol, maxfev, lb=None, ub=None):
    # Levenberg-Marquardt on 0.5 ||F(x)||^2. F(x) -> 1-D array; J(x, f) ->
    # (m, n) Jacobian. Returns (x, f, jac, nfev, njev, why) with why one of
    # 'ftol', 'xtol', 'both', 'gtol', 'maxfev', 'zero'.
    x = x0.copy()
    if lb is not None:
        x = np.clip(x, lb, ub)
    f = F(x)
    nfev = [1]
    Jx = J(x, f)
    njev = 1
    n = len(x)
    cost = 0.5 * float(np.sum(f * f))
    A = np.dot(Jx.transpose(), Jx)
    g = np.dot(Jx.transpose(), f)
    D = np.sqrt(np.maximum(np.diag(A), 0.0))
    # Marquardt damping, mu * diag(A): mu is dimensionless, so it starts at
    # 1e-3. It started at 1e-3 * max(diag(A)), Nielsen's start for damping
    # mu * I, which with the diagonal scaling as well damped the first step by
    # a further max(diag(A)) -- 6e8 on NIST's Misra1a -- so a badly scaled
    # problem took one negligible step and stopped on ftol and xtol at its
    # start (FitReferenceTest; 20 of NIST's 54 fits, until 27 Nov 2026).
    mu = 1e-3 if n else 0.0
    if not mu > 0:
        mu = 1e-3
    nu = 2.0
    if cost == 0.0:
        return x, f, Jx, nfev[0], njev, 'zero'
    while True:
        if True:
            fn = math.sqrt(2.0 * cost)
            gmax = 0.0
            for j in range(n):
                if lb is not None and ((float(x[j]) <= float(lb[j]) and float(g[j]) > 0) or
                                       (float(x[j]) >= float(ub[j]) and float(g[j]) < 0)):
                    continue
                cn = math.sqrt(float(A[j, j]))
                if cn != 0.0 and fn != 0.0:
                    gmax = max(gmax, abs(float(g[j])) / (cn * fn))
            if gmax <= gtol:
                return x, f, Jx, nfev[0], njev, 'gtol'
        if nfev[0] >= maxfev:
            return x, f, Jx, nfev[0], njev, 'maxfev'
        Dd = np.maximum(np.diag(A), 1e-300 if n else 0.0)
        free = list(range(n))
        if lb is not None:
            free = [i for i in range(n) if not ((float(x[i]) <= float(lb[i]) and float(g[i]) > 0) or
                                                (float(x[i]) >= float(ub[i]) and float(g[i]) < 0))]
        try:
            if len(free) == n:
                p = np.linalg.solve(A + mu * np.diag(Dd), -g)
            else:
                p = np.zeros(n)
                if free:
                    Mf = np.array([[float(A[i, j]) + (mu * float(Dd[i]) if i == j else 0.0)
                                    for j in free] for i in free])
                    pf = np.linalg.solve(Mf, np.array([-float(g[i]) for i in free]))
                    for k, i in enumerate(free):
                        p[i] = pf[k]
        except Exception:
            mu *= nu
            nu *= 2
            continue
        xnew = x + p
        if lb is not None:
            xnew = np.clip(xnew, lb, ub)
            p = xnew - x
        D = np.maximum(D, np.sqrt(np.maximum(np.diag(A), 0.0)))
        dxn = _norm(D * p)
        xn = _norm(D * x)
        fnew = F(xnew)
        nfev[0] += 1
        costnew = 0.5 * float(np.sum(fnew * fnew))
        pred = 0.5 * float(np.dot(p, mu * Dd * p - g))
        actred = cost - costnew
        rho = actred / pred if pred > 0 else (-1.0 if actred <= 0 else 1.0)
        if rho > 0 and costnew == costnew:
            x = xnew
            f = fnew
            old_cost = cost
            cost = costnew
            Jx = J(x, f)
            njev += 1
            A = np.dot(Jx.transpose(), Jx)
            g = np.dot(Jx.transpose(), f)
            mu *= max(1.0 / 3.0, 1.0 - (2.0 * rho - 1.0) ** 3)
            nu = 2.0
            if cost == 0.0:
                return x, f, Jx, nfev[0], njev, 'zero'
            fconv = actred <= ftol * old_cost and pred <= ftol * old_cost and rho <= 2.0
            xconv = dxn <= xtol * xn or (xn == 0 and dxn <= xtol)
            if fconv and xconv:
                return x, f, Jx, nfev[0], njev, 'both'
            if fconv:
                return x, f, Jx, nfev[0], njev, 'ftol'
            if xconv:
                return x, f, Jx, nfev[0], njev, 'xtol'
        else:
            mu *= nu
            nu *= 2.0
            if dxn <= xtol * xn and xn > 0:
                return x, f, Jx, nfev[0], njev, 'xtol'
            if mu > 1e300:
                return x, f, Jx, nfev[0], njev, 'xtol'


def _fd_jac_minpack(F, epsfcn, counter):
    # MINPACK fdjac2: forward differences, h = sqrt(max(epsfcn, eps)) |x_j|
    eps = math.sqrt(max(epsfcn, _EPS))

    def J(x, f):
        cols = []
        for j in range(len(x)):
            h = eps * abs(float(x[j]))
            if h == 0.0:
                h = eps
            xh = x.copy()
            xh[j] = x[j] + h
            counter[0] += 1
            cols.append(((F(xh) - f) / h).tolist())
        return np.array(cols).transpose() if cols else np.zeros((len(f), 0))
    return J


def _fd_jac_numdiff(F, method, rel_step, lb, ub, counter):
    # scipy's approx_derivative: h = rel_step * sign(x) * max(1, |x|), turned
    # around where it would leave the bounds
    if rel_step is None:
        rel_step = _EPS ** 0.5 if method == '2-point' else _EPS ** (1.0 / 3.0)

    def J(x, f):
        cols = []
        for j in range(len(x)):
            xj = float(x[j])
            sgn = 1.0 if xj >= 0 else -1.0
            h = rel_step * sgn * max(1.0, abs(xj))
            if method == '2-point':
                if ub is not None and xj + h > ub[j]:
                    h = -h
                xh = x.copy()
                xh[j] = xj + h
                h = float(xh[j]) - xj
                counter[0] += 1
                cols.append(((F(xh) - f) / h).tolist())
            else:
                lo, hi = x.copy(), x.copy()
                lo[j] = xj - h
                hi[j] = xj + h
                counter[0] += 2
                cols.append(((F(hi) - F(lo)) / (float(hi[j]) - float(lo[j]))).tolist())
        return np.array(cols).transpose() if cols else np.zeros((len(f), 0))
    return J


def _jac_from(jac, args, kwargs, m, n):
    def J(x, f):
        a = asfloat(jac(x.copy(), *args, **kwargs))
        if len(a.shape) == 1:
            a = a.reshape((m, n))
        return a
    return J


def _cov_from_jac(Jx):
    try:
        u, s, vh = np.linalg.svd(Jx, full_matrices=False)
    except Exception:
        return None
    if len(s) == 0 or float(np.min(s)) == 0.0:
        return None
    v = vh.transpose()
    return np.dot(v / (s * s), vh)


# ------------------------------------------------------------------ leastsq

LEASTSQ_SUCCESS = [1, 2, 3, 4]
LEASTSQ_FAILURE = [5, 6, 7, 8]


# ------------------------------------------------------------ MINPACK lmdif
# Levenberg-Marquardt as scipy's leastsq runs it: MINPACK's lmdif (lmder with
# an analytic Jacobian), transcribed from the Fortran (Moré, Garbow and
# Hillstrom, Argonne 1980) operation by operation: enorm, qrfac with column
# pivoting, lmpar (Moré's Levenberg parameter) and qrsolv, the trust-region
# update with factor and diag, and the info codes 1-8. Plain Python floats,
# each operation one IEEE double as in the Fortran.
#
# It replaced (29 Nov 2026) a simplified LM -- Marquardt damping mu*diag(A)
# on the normal equations -- which was chaotic from hard starts: NIST's
# Eckerle4 from its start 1 converged from 3 of 13 starts nudged by a few
# ulps (FitReferenceTest), where MINPACK converges from every one.

_RDWARF = 3.834e-20
_RGIANT = 1.304e19
_DWARF = 2.2250738585072014e-308


def _enorm(v):
    # MINPACK enorm: the Euclidean norm, summed in three ranges (small,
    # intermediate, large) so that it neither underflows nor overflows
    n = len(v)
    if n == 0:
        return 0.0
    s1 = s2 = s3 = 0.0
    x1max = x3max = 0.0
    agiant = _RGIANT / float(n)
    for xi in v:
        xabs = abs(xi)
        if xabs > _RDWARF and xabs < agiant:
            s2 = s2 + xabs * xabs
        elif xabs <= _RDWARF:
            if xabs > x3max:
                s3 = 1.0 + s3 * ((x3max / xabs) * (x3max / xabs))
                x3max = xabs
            elif xabs != 0.0:
                s3 = s3 + (xabs / x3max) * (xabs / x3max)
        else:
            if xabs > x1max:
                s1 = 1.0 + s1 * ((x1max / xabs) * (x1max / xabs))
                x1max = xabs
            else:
                s1 = s1 + (xabs / x1max) * (xabs / x1max)
    if s1 != 0.0:
        return x1max * math.sqrt(s1 + (s2 / x1max) / x1max)
    if s2 != 0.0:
        if s2 >= x3max:
            return math.sqrt(s2 * (1.0 + (x3max / s2) * (x3max * s3)))
        return math.sqrt(x3max * ((s2 / x3max) + (x3max * s3)))
    return x3max * math.sqrt(s3)


def _qrfac(a, m, n):
    # Householder QR with column pivoting, in place on a (m rows of n).
    # Returns (ipvt, rdiag, acnorm); a holds the Householder vectors below
    # and on the diagonal, R's strict upper triangle above it.
    acnorm = [_enorm([a[i][j] for i in range(m)]) for j in range(n)]
    rdiag = acnorm[:]
    wa = rdiag[:]
    ipvt = list(range(n))
    for j in range(min(m, n)):
        kmax = j
        for k in range(j, n):
            if rdiag[k] > rdiag[kmax]:
                kmax = k
        if kmax != j:
            for i in range(m):
                a[i][j], a[i][kmax] = a[i][kmax], a[i][j]
            rdiag[kmax] = rdiag[j]
            wa[kmax] = wa[j]
            ipvt[j], ipvt[kmax] = ipvt[kmax], ipvt[j]
        ajnorm = _enorm([a[i][j] for i in range(j, m)])
        if ajnorm != 0.0:
            if a[j][j] < 0.0:
                ajnorm = -ajnorm
            for i in range(j, m):
                a[i][j] = a[i][j] / ajnorm
            a[j][j] = a[j][j] + 1.0
            for k in range(j + 1, n):
                s = 0.0
                for i in range(j, m):
                    s = s + a[i][j] * a[i][k]
                temp = s / a[j][j]
                for i in range(j, m):
                    a[i][k] = a[i][k] - temp * a[i][j]
                if rdiag[k] != 0.0:
                    temp = a[j][k] / rdiag[k]
                    rdiag[k] = rdiag[k] * math.sqrt(max(0.0, 1.0 - temp * temp))
                    if 0.05 * ((rdiag[k] / wa[k]) * (rdiag[k] / wa[k])) <= _EPS:
                        rdiag[k] = _enorm([a[i][k] for i in range(j + 1, m)])
                        wa[k] = rdiag[k]
        rdiag[j] = -ajnorm
    return ipvt, rdiag, acnorm


def _qrsolv(r, n, ipvt, diag, qtb, sdiag):
    # MINPACK qrsolv: solve R z = Q^T b with the diagonal D appended, by
    # Givens rotations; the strict lower triangle of r takes S^T. Returns x.
    x = [0.0] * n
    wa = [0.0] * n
    for j in range(n):
        for i in range(j, n):
            r[i][j] = r[j][i]
        x[j] = r[j][j]
        wa[j] = qtb[j]
    for j in range(n):
        l = ipvt[j]
        if diag[l] != 0.0:
            for k in range(j, n):
                sdiag[k] = 0.0
            sdiag[j] = diag[l]
            qtbpj = 0.0
            for k in range(j, n):
                if sdiag[k] == 0.0:
                    continue
                if abs(r[k][k]) < abs(sdiag[k]):
                    cotan = r[k][k] / sdiag[k]
                    sin = 0.5 / math.sqrt(0.25 + 0.25 * cotan * cotan)
                    cos = sin * cotan
                else:
                    tan = sdiag[k] / r[k][k]
                    cos = 0.5 / math.sqrt(0.25 + 0.25 * tan * tan)
                    sin = cos * tan
                r[k][k] = cos * r[k][k] + sin * sdiag[k]
                temp = cos * wa[k] + sin * qtbpj
                qtbpj = -sin * wa[k] + cos * qtbpj
                wa[k] = temp
                for i in range(k + 1, n):
                    temp = cos * r[i][k] + sin * sdiag[i]
                    sdiag[i] = -sin * r[i][k] + cos * sdiag[i]
                    r[i][k] = temp
        sdiag[j] = r[j][j]
        r[j][j] = x[j]
    nsing = n
    for j in range(n):
        if sdiag[j] == 0.0 and nsing == n:
            nsing = j
        if nsing < n:
            wa[j] = 0.0
    for k in range(nsing):
        j = nsing - 1 - k
        s = 0.0
        for i in range(j + 1, nsing):
            s = s + r[i][j] * wa[i]
        wa[j] = (wa[j] - s) / sdiag[j]
    for j in range(n):
        x[ipvt[j]] = wa[j]
    return x


def _lmpar(r, n, ipvt, diag, qtb, delta, par):
    # MINPACK lmpar: the Levenberg parameter par for which the step x has
    # |D x| within 10% of delta (or par = 0 when the Gauss-Newton step fits)
    sdiag = [0.0] * n
    wa1 = qtb[:]
    nsing = n
    for j in range(n):
        if r[j][j] == 0.0 and nsing == n:
            nsing = j
        if nsing < n:
            wa1[j] = 0.0
    for k in range(nsing):
        j = nsing - 1 - k
        wa1[j] = wa1[j] / r[j][j]
        temp = wa1[j]
        for i in range(j):
            wa1[i] = wa1[i] - r[i][j] * temp
    x = [0.0] * n
    for j in range(n):
        x[ipvt[j]] = wa1[j]
    it = 0
    wa2 = [diag[j] * x[j] for j in range(n)]
    dxnorm = _enorm(wa2)
    fp = dxnorm - delta
    if fp <= 0.1 * delta:
        return 0.0, x, sdiag
    parl = 0.0
    if nsing >= n:
        for j in range(n):
            l = ipvt[j]
            wa1[j] = diag[l] * (wa2[l] / dxnorm)
        for j in range(n):
            s = 0.0
            for i in range(j):
                s = s + r[i][j] * wa1[i]
            wa1[j] = (wa1[j] - s) / r[j][j]
        temp = _enorm(wa1)
        parl = ((fp / delta) / temp) / temp
    for j in range(n):
        s = 0.0
        for i in range(j + 1):
            s = s + r[i][j] * qtb[i]
        wa1[j] = s / diag[ipvt[j]]
    gnorm = _enorm(wa1)
    paru = gnorm / delta
    if paru == 0.0:
        paru = _DWARF / min(delta, 0.1)
    par = max(par, parl)
    par = min(par, paru)
    if par == 0.0:
        par = gnorm / dxnorm
    while True:
        it += 1
        if par == 0.0:
            par = max(_DWARF, 0.001 * paru)
        temp = math.sqrt(par)
        wa1 = [temp * diag[j] for j in range(n)]
        x = _qrsolv(r, n, ipvt, wa1, qtb, sdiag)
        wa2 = [diag[j] * x[j] for j in range(n)]
        dxnorm = _enorm(wa2)
        temp = fp
        fp = dxnorm - delta
        if abs(fp) <= 0.1 * delta or (parl == 0.0 and fp <= temp and temp < 0.0) or it == 10:
            break
        for j in range(n):
            l = ipvt[j]
            wa1[j] = diag[l] * (wa2[l] / dxnorm)
        for j in range(n):
            wa1[j] = wa1[j] / sdiag[j]
            temp = wa1[j]
            for i in range(j + 1, n):
                wa1[i] = wa1[i] - r[i][j] * temp
        temp = _enorm(wa1)
        parc = ((fp / delta) / temp) / temp
        if fp > 0.0:
            parl = max(parl, par)
        if fp < 0.0:
            paru = min(paru, par)
        par = max(parl, par + parc)
    return par, x, sdiag


def _lmdif(F, x0, J, ftol, xtol, gtol, maxfev, factor=100.0, diag=None, fd=True):
    # MINPACK lmdif / lmder. F(x) -> residual vector (an array); J(x, f) ->
    # (m, n) Jacobian. Returns (x, f, Jx, nfev, njev, info): info is
    # MINPACK's, 0 for improper input; Jx the last Jacobian computed, as the
    # fjac scipy's leastsq builds its covariance from.
    x = [float(v) for v in x0]
    n = len(x)
    f = F(np.array(x))
    fvec = [float(v) for v in f]
    m = len(fvec)
    nfev, njev = 1, 0
    mode = 2 if diag is not None else 1
    if (n <= 0 or m < n or ftol < 0.0 or xtol < 0.0 or gtol < 0.0 or maxfev <= 0
            or factor <= 0.0 or (mode == 2 and any(float(d) <= 0.0 for d in diag))):
        return np.array(x), f, None, nfev, njev, 0
    dg = [float(d) for d in diag] if mode == 2 else [0.0] * n
    fnorm = _enorm(fvec)
    par = 0.0
    it = 1
    info = 0
    delta = xnorm = 0.0
    Jx = None
    while True:
        Jx = J(np.array(x), f)
        njev += 1
        if fd:
            nfev += n          # lmdif's fdjac2; lmder counts njev only
        a = [[float(Jx[i, j]) for j in range(n)] for i in range(m)]
        ipvt, rdiag, acnorm = _qrfac(a, m, n)
        if it == 1:
            if mode != 2:
                dg = [acnorm[j] if acnorm[j] != 0.0 else 1.0 for j in range(n)]
            xnorm = _enorm([dg[j] * x[j] for j in range(n)])
            delta = factor * xnorm
            if delta == 0.0:
                delta = factor
        wa4 = fvec[:]
        qtf = [0.0] * n
        for j in range(n):
            if a[j][j] != 0.0:
                s = 0.0
                for i in range(j, m):
                    s = s + a[i][j] * wa4[i]
                temp = -s / a[j][j]
                for i in range(j, m):
                    wa4[i] = wa4[i] + a[i][j] * temp
            a[j][j] = rdiag[j]
            qtf[j] = wa4[j]
        gnorm = 0.0
        if fnorm != 0.0:
            for j in range(n):
                l = ipvt[j]
                if acnorm[l] != 0.0:
                    s = 0.0
                    for i in range(j + 1):
                        s = s + a[i][j] * (qtf[i] / fnorm)
                    gnorm = max(gnorm, abs(s / acnorm[l]))
        if gnorm <= gtol:
            info = 4
        if info != 0:
            break
        if mode != 2:
            dg = [max(dg[j], acnorm[j]) for j in range(n)]
        while True:
            par, step, _sd = _lmpar(a, n, ipvt, dg, qtf, delta, par)
            wa1 = [-v for v in step]
            wa2 = [x[j] + wa1[j] for j in range(n)]
            pnorm = _enorm([dg[j] * wa1[j] for j in range(n)])
            if it == 1:
                delta = min(delta, pnorm)
            fnew = F(np.array(wa2))
            nfev += 1
            wa4 = [float(v) for v in fnew]
            fnorm1 = _enorm(wa4)
            actred = -1.0
            if 0.1 * fnorm1 < fnorm:
                actred = 1.0 - (fnorm1 / fnorm) * (fnorm1 / fnorm)
            wa3 = [0.0] * n
            for j in range(n):
                temp = wa1[ipvt[j]]
                for i in range(j + 1):
                    wa3[i] = wa3[i] + a[i][j] * temp
            temp1 = _enorm(wa3) / fnorm
            temp2 = (math.sqrt(par) * pnorm) / fnorm
            prered = temp1 * temp1 + temp2 * temp2 / 0.5
            dirder = -(temp1 * temp1 + temp2 * temp2)
            ratio = 0.0
            if prered != 0.0:
                ratio = actred / prered
            if ratio <= 0.25:
                if actred >= 0.0:
                    temp = 0.5
                else:
                    temp = 0.5 * dirder / (dirder + 0.5 * actred)
                if 0.1 * fnorm1 >= fnorm or temp < 0.1:
                    temp = 0.1
                delta = temp * min(delta, pnorm / 0.1)
                par = par / temp
            elif par == 0.0 or ratio >= 0.75:
                delta = pnorm / 0.5
                par = 0.5 * par
            if ratio >= 0.0001:
                x = wa2
                xnorm = _enorm([dg[j] * x[j] for j in range(n)])
                fvec = wa4
                f = fnew
                fnorm = fnorm1
                it += 1
            if abs(actred) <= ftol and prered <= ftol and 0.5 * ratio <= 1.0:
                info = 1
            if delta <= xtol * xnorm:
                info = 2
            if abs(actred) <= ftol and prered <= ftol and 0.5 * ratio <= 1.0 and info == 2:
                info = 3
            if info != 0:
                break
            if nfev >= maxfev:
                info = 5
            if abs(actred) <= _EPS and prered <= _EPS and 0.5 * ratio <= 1.0:
                info = 6
            if delta <= _EPS * xnorm:
                info = 7
            if gnorm <= _EPS:
                info = 8
            if info != 0:
                break
            if ratio >= 0.0001:
                break
        if info != 0:
            break
    return np.array(x), f, Jx, nfev, njev, info


def leastsq(func, x0, args=(), Dfun=None, full_output=False, col_deriv=False, ftol=1.49012e-08,
            xtol=1.49012e-08, gtol=0.0, maxfev=0, epsfcn=None, factor=100, diag=None):
    x0 = _vec(x0)
    n = len(x0)
    if not isinstance(args, tuple):
        args = (args,)
    f0 = _vec(func(x0.copy(), *args))
    m = len(f0)
    if n > m:
        raise TypeError('Improper input: func input vector length N=%d must not exceed func '
                        'output vector length M=%d' % (n, m))
    if epsfcn is None:
        epsfcn = _EPS
    counter = [1]

    def F(x):
        counter[0] += 1
        return _vec(func(x.copy(), *args))
    if Dfun is None:
        if maxfev == 0:
            maxfev = 200 * (n + 1)
        J = _fd_jac_minpack(F, epsfcn, counter)
    else:
        if maxfev == 0:
            maxfev = 100 * (n + 1)
        jj = _jac_from(Dfun, args, {}, m, n)
        J = (lambda x, f: jj(x, f).transpose()) if col_deriv else jj
    # scipy's leastsq is MINPACK's lmdif (lmder with Dfun): so is this
    x, f, Jx, nfev, njev, info = _lmdif(F, x0, J, ftol, xtol, gtol, maxfev, factor, diag,
                                        fd=Dfun is None)
    errors = {
        0: ['Improper input parameters.', TypeError],
        1: ['Both actual and predicted relative reductions in the sum of squares\n  are at most '
            '%f' % ftol, None],
        2: ['The relative error between two consecutive iterates is at most %f' % xtol, None],
        3: ['Both actual and predicted relative reductions in the sum of squares\n  are at most '
            '%f and the relative error between two consecutive iterates is at \n  most %f'
            % (ftol, xtol), None],
        4: ['The cosine of the angle between func(x) and any column of the\n  Jacobian is at '
            'most %f in absolute value' % gtol, None],
        5: ['Number of calls to function has reached maxfev = %d.' % maxfev, ValueError],
        6: ['ftol=%f is too small, no further reduction in the sum of squares\n  is possible.'
            % ftol, ValueError],
        7: ['xtol=%f is too small, no further improvement in the approximate\n  solution is '
            'possible.' % xtol, ValueError],
        8: ['gtol=%f is too small, func(x) is orthogonal to the columns of\n  the Jacobian to '
            'machine precision.' % gtol, ValueError]}
    if full_output:
        cov_x = _cov_from_jac(Jx) if (info in LEASTSQ_SUCCESS and Jx is not None) else None
        infodict = {'nfev': nfev, 'fvec': f}
        if Dfun is not None:
            infodict['njev'] = njev
        return (x, cov_x, infodict, errors[info][0], info)
    if info in LEASTSQ_FAILURE:
        warn(errors[info][0])
    return (x, info)


# ------------------------------------------------------------ least_squares

_LSQ_MESSAGES = {
    -1: 'Improper input parameters status returned from `leastsq`',
    0: 'The maximum number of function evaluations is exceeded.',
    1: '`gtol` termination condition is satisfied.',
    2: '`ftol` termination condition is satisfied.',
    3: '`xtol` termination condition is satisfied.',
    4: 'Both `ftol` and `xtol` termination conditions are satisfied.'}


def _prepare_bounds(bounds, n):
    if hasattr(bounds, 'lb') and hasattr(bounds, 'ub'):
        lb, ub = bounds.lb, bounds.ub
    else:
        if len(bounds) != 2:
            raise ValueError('`bounds` must contain 2 elements.')
        lb, ub = bounds

    def full(v):
        if is_array(v) or isinstance(v, (list, tuple)):
            a = asfloat(v).flatten()
            if len(a) != n:
                raise ValueError('Inconsistent shapes between bounds and `x0`.')
            return a
        return np.full((n,), float(v))
    return full(lb), full(ub)


def least_squares(fun, x0, jac='2-point', bounds=(-_INF, _INF), method='trf', ftol=1e-08,
                  xtol=1e-08, gtol=1e-08, x_scale=None, loss='linear', f_scale=1.0,
                  diff_step=None, tr_solver=None, tr_options=None, jac_sparsity=None,
                  max_nfev=None, verbose=0, args=(), kwargs=None, callback=None,
                  workers=None):
    if kwargs is None:
        kwargs = {}
    if method not in ('trf', 'dogbox', 'lm'):
        raise ValueError("`method` must be 'trf', 'dogbox' or 'lm'.")
    if loss != 'linear':
        raise NotImplementedError("least_squares: loss=%r is not supported; only 'linear'" % loss)
    if jac not in ('2-point', '3-point') and not callable(jac):
        if jac == 'cs':
            raise NotImplementedError("least_squares: jac='cs' is not supported")
        raise ValueError("`jac` must be '2-point', '3-point', 'cs' or callable.")
    x0 = _vec(x0)
    n = len(x0)
    lb, ub = _prepare_bounds(bounds, n)
    if np.any(lb >= ub):
        raise ValueError('Each lower bound must be strictly less than each upper bound.')
    if np.any(x0 < lb) or np.any(x0 > ub):
        raise ValueError('`x0` is infeasible.')
    bounded = bool(np.any(lb > -_INF) or np.any(ub < _INF))
    if method == 'lm' and bounded:
        raise ValueError("Method 'lm' doesn't support bounds.")
    for t, name in ((ftol, 'ftol'), (xtol, 'xtol'), (gtol, 'gtol')):
        if t is not None and t < _EPS and not (ftol or xtol or gtol):
            raise ValueError('At least one of the tolerances must be higher than machine epsilon.')
    ftol = ftol or 0.0
    xtol = xtol or 0.0
    gtol = gtol or 0.0
    nf = [0]

    def F(x):
        nf[0] += 1
        return _vec(fun(x.copy(), *args, **kwargs))
    f0 = F(x0)
    m = len(f0)
    if method == 'lm' and m < n:
        raise ValueError("Method 'lm' doesn't work when the number of residuals is less than "
                         "the number of variables.")
    if callable(jac):
        J = _jac_from(jac, args, kwargs, m, n)
    else:
        J = _fd_jac_numdiff(F, jac, diff_step, lb if bounded else None, ub if bounded else None,
                            [0])
    if max_nfev is None:
        max_nfev = 100 * n          # scipy 1.18's default for every method, lm included
    if method == 'lm':
        # scipy's method='lm' is MINPACK's lmder over the Jacobian function
        # (callable, or the finite differences): diag from x_scale (none for
        # 'jac' or None), factor 100, nfev lmder's own count; the Jacobian
        # reported is the one at the solution (scipy's jac(x))
        diag = None
        if x_scale is not None and not (isinstance(x_scale, str) and x_scale == 'jac'):
            xs = _vec(x_scale)
            diag = [1.0 / float(xs[i if len(xs) > 1 else 0]) for i in range(n)]
        x, f, _J, nfev_lm, njev, info = _lmdif(lambda x: F(x), x0, J, ftol, xtol, gtol, max_nfev,
                                               100.0, diag, fd=False)
        Jx = J(x, f)
        status = {0: -1, 1: 2, 2: 3, 3: 4, 4: 1, 5: 0, 6: 2, 7: 3, 8: 1}[info]
        nf[0] = nfev_lm
    else:
        x, f, Jx, nfev, njev, why = _lm(lambda x: F(x), x0, J, ftol, xtol, gtol, max_nfev,
                                        lb if bounded else None, ub if bounded else None)
        status = {'gtol': 1, 'ftol': 2, 'xtol': 3, 'both': 4, 'maxfev': 0, 'zero': 2}[why]
    g = np.dot(Jx.transpose(), f)
    active = np.zeros(n, dtype=np.int32)
    if bounded:
        for i in range(n):
            if float(x[i]) <= float(lb[i]):
                active[i] = -1
            elif float(x[i]) >= float(ub[i]):
                active[i] = 1
        gp = np.array([0.0 if (active[i] == -1 and float(g[i]) > 0) or
                       (active[i] == 1 and float(g[i]) < 0) else float(g[i]) for i in range(n)])
        optimality = float(np.max(np.abs(gp))) if n else 0.0
    else:
        optimality = float(np.max(np.abs(g))) if n else 0.0
    return OptimizeResult(x=x, cost=0.5 * float(np.sum(f * f)), fun=f, jac=Jx, grad=g,
                          optimality=optimality, active_mask=active, nfev=nf[0],
                          njev=njev if callable(jac) else None, status=status,
                          message=_LSQ_MESSAGES[status], success=status > 0)


# ---------------------------------------------------------------- curve_fit

def _initialize_feasible(lb, ub):
    p0 = np.ones(len(lb))
    for i in range(len(lb)):
        lf = math.isfinite(float(lb[i]))
        uf = math.isfinite(float(ub[i]))
        if lf and uf:
            p0[i] = 0.5 * (lb[i] + ub[i])
        elif lf:
            p0[i] = lb[i] + 1
        elif uf:
            p0[i] = ub[i] - 1
    return p0


def _nparams(f, xdata):
    # scipy reads the parameter count from f's signature; MicroPython
    # functions carry none, but a call with xdata alone says how many
    # arguments f takes ("f() takes 4 positional arguments but 1 were given").
    # A parameter with a default counts here only if MicroPython's message
    # counts it -- it counts the required ones.
    try:
        f(xdata)
    except TypeError as e:
        words = str(e).split()
        if 'takes' in words and 'given' in words[-1:]:
            try:
                takes = int(words[words.index('takes') + 1])
                given = int(words[words.index('but') + 1])
                return takes - given
            except (ValueError, IndexError):
                pass
        raise ValueError('Unable to determine number of fit parameters.')
    raise ValueError('Unable to determine number of fit parameters.')


def curve_fit(f, xdata, ydata, p0=None, sigma=None, absolute_sigma=False, check_finite=None,
              bounds=(-_INF, _INF), method=None, jac=None, *, full_output=False,
              nan_policy=None, **kwargs):
    if p0 is None:
        n = _nparams(f, xdata)
        if n < 1:
            raise ValueError('Unable to determine number of fit parameters.')
    else:
        p0 = _vec(p0)
        n = len(p0)
    lb, ub = _prepare_bounds(bounds, n)
    if p0 is None:
        p0 = _initialize_feasible(lb, ub)
    bounded_problem = bool(np.any(lb > -_INF) or np.any(ub < _INF))
    if method is None:
        method = 'trf' if bounded_problem else 'lm'
    if method == 'lm' and bounded_problem:
        raise ValueError("Method 'lm' only works for unconstrained problems. Use 'trf' or "
                         "'dogbox' instead.")
    if nan_policy is not None:
        raise NotImplementedError('curve_fit: nan_policy= is not supported')
    if check_finite is None:
        check_finite = True
    ydata = asfloat(ydata).flatten() if is_array(ydata) or isinstance(ydata, (list, tuple)) \
        else np.array([float(ydata)])
    if is_array(xdata) or isinstance(xdata, (list, tuple)):
        xdata = asfloat(xdata)
        if check_finite and not np.all(np.isfinite(xdata)):
            raise ValueError('array must not contain infs or NaNs')
    if check_finite and not np.all(np.isfinite(ydata)):
        raise ValueError('array must not contain infs or NaNs')
    if len(ydata) == 0:
        raise ValueError('`ydata` must not be empty!')
    transform = None
    if sigma is not None:
        sigma = asfloat(sigma)
        if np.size(sigma) == 1 or tuple(sigma.shape) == (len(ydata),):
            transform = 1.0 / sigma
        elif tuple(sigma.shape) == (len(ydata), len(ydata)):
            from scipy.linalg import cholesky
            try:
                transform = cholesky(sigma, lower=True)
            except LinAlgError:
                raise ValueError('`sigma` must be positive definite.')
        else:
            raise ValueError('`sigma` has incorrect shape.')
    full_t = transform is not None and len(transform.shape) == 2

    def residual(params):
        r = asfloat(f(xdata, *[float(v) for v in params])).flatten() - ydata
        if transform is None:
            return r
        if full_t:
            from scipy.linalg import solve_triangular
            return solve_triangular(transform, r, lower=True)
        return transform * r
    jfun = None
    if callable(jac):
        def jfun(params):
            a = asfloat(jac(xdata, *[float(v) for v in params]))
            if transform is None:
                return a
            if full_t:
                from scipy.linalg import solve_triangular
                return solve_triangular(transform, a, lower=True)
            t = transform if np.size(transform) > 1 else np.full((len(ydata),), float(transform.flatten()[0]))
            return np.array([(a[i] * t[i]).tolist() for i in range(a.shape[0])])
    elif jac is None and method != 'lm':
        jac = '2-point'
    if 'args' in kwargs:
        raise ValueError("'args' is not a supported keyword argument.")
    if method == 'lm':
        if len(ydata) != 1 and n > len(ydata):
            raise TypeError('The number of func parameters=%d must not exceed the number of data '
                            'points=%d' % (n, len(ydata)))
        res = leastsq(residual, p0, Dfun=(lambda p: jfun(p)) if jfun else None, full_output=1,
                      **kwargs)
        popt, pcov, infodict, errmsg, ier = res
        ysize = len(infodict['fvec'])
        cost = float(np.sum(infodict['fvec'] ** 2))
        if ier not in (1, 2, 3, 4):
            raise RuntimeError('Optimal parameters not found: ' + errmsg)
    else:
        if 'max_nfev' not in kwargs:
            kwargs['max_nfev'] = kwargs.pop('maxfev', None)
        res = least_squares(residual, p0, jac=(lambda p: jfun(p)) if jfun else jac,
                            bounds=(lb, ub), method=method, **kwargs)
        if not res.success:
            raise RuntimeError('Optimal parameters not found: ' + res.message)
        infodict = dict(nfev=res.nfev, fvec=res.fun)
        ier = res.status
        errmsg = res.message
        ysize = len(res.fun)
        cost = 2 * res.cost
        popt = res.x
        _, s, VT = np.linalg.svd(res.jac, full_matrices=False)
        threshold = _EPS * max(res.jac.shape) * float(s[0])
        keep = [i for i in range(len(s)) if float(s[i]) > threshold]
        s = np.array([float(s[i]) for i in keep])
        VT = np.array([VT[i].tolist() for i in keep]) if keep else np.zeros((0, n))
        pcov = np.dot(VT.transpose() / (s * s), VT) if keep else np.zeros((n, n))
    warn_cov = False
    if pcov is None or np.any(np.isnan(pcov)):
        pcov = np.full((len(popt), len(popt)), _INF)
        warn_cov = True
    elif not absolute_sigma:
        if ysize > len(p0):
            pcov = pcov * (cost / (ysize - len(p0)))
        else:
            pcov = np.full((len(popt), len(popt)), _INF)
            warn_cov = True
    if warn_cov:
        warn('Covariance of the parameters could not be estimated', 'OptimizeWarning')
    if full_output:
        return popt, pcov, infodict, errmsg, ier
    return popt, pcov


# ------------------------------------------------------------- fsolve, root

_HYBR_MESSAGES = {
    1: 'The solution converged.',
    3: 'xtol=%f is too small, no further improvement in the approximate\n  solution is '
       'possible.',
    5: 'The iteration is not making good progress, as measured by the \n  improvement from the '
       'last ten iterations.'}


def _root_hybr(func, x0, args=(), jac=None, col_deriv=0, xtol=1.49012e-08, maxfev=0, band=None,
               eps=None, factor=100, diag=None, **unknown_options):
    if band is not None:
        raise NotImplementedError('fsolve: band= is not supported')
    x0 = _vec(x0)
    n = len(x0)
    if not isinstance(args, tuple):
        args = (args,)
    calls = [0]

    def F(x):
        calls[0] += 1
        return _vec(func(x.copy(), *args))
    f0 = F(x0)
    if len(f0) != n:
        raise TypeError("fsolve: there is a mismatch between the input and output shape of the "
                        "'func' argument '%s'.Shape should be (%d,) but it is (%d,)."
                        % (getattr(func, '__name__', 'func'), n, len(f0)))
    if eps is None:
        eps = _EPS
    if jac is None:
        if maxfev == 0:
            maxfev = 200 * (n + 1)
        J = _fd_jac_minpack(F, eps, [0])
    else:
        if maxfev == 0:
            maxfev = 100 * (n + 1)
        jj = _jac_from(jac, args, {}, n, n)
        J = (lambda x, f: jj(x, f).transpose()) if col_deriv else jj
    x, f, Jx, _nf, njev, why = _lm(F, x0, J, 0.0, xtol, 0.0, maxfev)
    fnorm = _norm(f)
    # a root, not just a minimum of |F|: hybrd's convergence is the step test,
    # which near a root is the same thing; at a minimum of |F| that is not a
    # root it reports no progress, as does this.
    if why == 'maxfev':
        status = 2
        msg = 'The number of calls to function has reached maxfev = %d.' % maxfev
    elif why == 'zero' or fnorm <= math.sqrt(_EPS) * max(1.0, _norm(f0)):
        status = 1
        msg = _HYBR_MESSAGES[1]
    else:
        status = 5
        msg = _HYBR_MESSAGES[5]
    res = OptimizeResult(x=x, fun=f, status=status, success=status == 1, message=msg,
                         nfev=calls[0], fjac=Jx)
    if jac is not None:
        res['njev'] = njev
    return res


def fsolve(func, x0, args=(), fprime=None, full_output=0, col_deriv=0, xtol=1.49012e-08,
           maxfev=0, band=None, epsfcn=None, factor=100, diag=None):
    res = _root_hybr(func, x0, args, jac=fprime, col_deriv=col_deriv, xtol=xtol, maxfev=maxfev,
                     band=band, eps=epsfcn, factor=factor, diag=diag)
    if full_output:
        info = {'nfev': res['nfev'], 'fvec': res['fun']}
        if 'njev' in res:
            info['njev'] = res['njev']
        return res['x'], info, res['status'], res['message']
    status = res['status']
    if status == 0:
        raise TypeError(res['message'])
    elif status in (2, 3, 4, 5):
        warn(res['message'])
    return res['x']


def root(fun, x0, args=(), method='hybr', jac=None, tol=None, callback=None, options=None):
    if not isinstance(args, tuple):
        args = (args,)
    meth = method.lower() if isinstance(method, str) else method
    options = {} if options is None else dict(options)
    if callback is not None:
        raise NotImplementedError('root: callback= is not supported by hybr and lm')
    f = fun
    if jac is True:
        f = lambda x, *a: fun(x, *a)[0]
        jac = lambda x, *a: fun(x, *a)[1]
    if meth == 'hybr':
        if tol is not None:
            options.setdefault('xtol', tol)
        return _root_hybr(f, x0, args, jac=jac, **options)
    if meth == 'lm':
        if tol is not None:
            options.setdefault('xtol', tol)
            options.setdefault('ftol', tol)
        x, cov_x, info, msg, ier = leastsq(f, x0, args=args, Dfun=jac, full_output=True,
                                           **options)
        return OptimizeResult(x=x, message=msg, status=ier, success=ier in (1, 2, 3, 4),
                              cov_x=cov_x, fun=info.pop('fvec'), nfev=info['nfev'])
    raise NotImplementedError("root: method %r is not built in; 'hybr' and 'lm' are" % method)
