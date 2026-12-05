# SPDX-License-Identifier: BSD-3-Clause AND MIT
# Adapted from SciPy 1.18.1 (scipy/interpolate/_interpolate.py, _cubic.py,
# _bsplines.py, _rgi.py, and the Cython evaluators _ppoly.pyx and _bspl.pyx,
# translated statement for statement), Copyright (c) 2001-2002 Enthought, Inc.
# 2003, SciPy Developers; see LICENSE.txt in this directory. femm-qt's
# changes: Copyright (C) 2026 David Meeker and contributors, MIT.
#
# scipy.interpolate: interp1d, CubicSpline, PchipInterpolator,
# Akima1DInterpolator, CubicHermiteSpline, PPoly, BSpline,
# make_interp_spline, splrep (s=0) / splev / splint, RegularGridInterpolator
# and interpn on 1-D and 2-D grids, and the pchip_interpolate/
# krogh-free one-shot helpers. y may be 1-D, or 2-D with the interpolation
# axis given by `axis`. The splines are evaluated point by point in the order
# of operations of scipy's Cython.

import math
import numpy as np
from scipy._lib import is_array, asfloat, LinAlgError, banded_solve

_NAN = float('nan')
_INF = float('inf')


# ------------------------------------------------------------ y as columns

def _asvec(a):
    a = asfloat(a)
    if len(a.shape) == 0:
        a = a.reshape((1,))
    return a


def _columns(y, axis):
    # y as a list of 1-D columns along the interpolation axis; and the layout
    # needed to put results back: (ndim of y, axis)
    y = asfloat(y)
    nd = len(y.shape)
    if nd == 0:
        raise ValueError('the y array must have at least one dimension.')
    if nd > 2:
        raise NotImplementedError('interpolate: y of more than 2 dimensions is not supported')
    if axis < 0:
        axis += nd
    if not 0 <= axis < nd:
        raise ValueError('axis %d is out of bounds for array of dimension %d' % (axis, nd))
    if nd == 1:
        return [y], (1, 0), y.dtype == np.complex
    cols = [y[:, j].copy() for j in range(y.shape[1])] if axis == 0 else \
        [y[i, :].copy() for i in range(y.shape[0])]
    return cols, (2, axis), y.dtype == np.complex


def _assemble(results, layout, xshape, cplx):
    # results: one list of values per column, each of len(x points)
    nd, axis = layout
    dt = np.complex if cplx else np.float
    if nd == 1:
        r = results[0]
        if xshape == ():
            return r[0]
        return np.array(r, dtype=dt).reshape(xshape) if len(xshape) != 1 else np.array(r, dtype=dt)
    if xshape == ():
        return np.array([r[0] for r in results], dtype=dt)
    if len(xshape) != 1:
        raise NotImplementedError('interpolate: a 2-D x with a 2-D y needs a 3-D result')
    m = np.array(results, dtype=dt)          # (ncols, npoints)
    return m.transpose() if axis == 0 else m


def _points(x):
    # the evaluation points as a flat list of floats, and their shape
    if is_array(x):
        shape = tuple(x.shape)
        f = x.flatten() if len(shape) > 1 else (x if len(shape) == 1 else x.reshape((1,)))
        return [float(v) for v in f], shape
    if isinstance(x, (list, tuple)):
        a = asfloat(x)
        return _points(a)
    return [float(x)], ()


def _increasing(x, what='`x`'):
    for i in range(len(x) - 1):
        if not x[i + 1] > x[i]:
            raise ValueError('%s must be strictly increasing sequence.' % what)


def _bisect_right(a, v, lo=0, hi=None):
    if hi is None:
        hi = len(a)
    while lo < hi:
        mid = (lo + hi) // 2
        if v < a[mid]:
            hi = mid
        else:
            lo = mid + 1
    return lo


# ---------------------------------------------------- _ppoly, translated

def _find_interval(x, xval, extrapolate):
    # _ppoly.find_interval: x[i] <= xval < x[i+1], the last interval for
    # xval == x[-1], -1 out of bounds (or nan) unless extrapolating
    a = x[0]
    b = x[-1]
    n = len(x)
    if not (a <= xval <= b):
        if xval < a and extrapolate:
            return 0
        if xval > b and extrapolate:
            return n - 2
        return -1
    if xval == b:
        return n - 2
    i = _bisect_right(x, xval) - 1
    return min(max(i, 0), n - 2)


def _evaluate_poly1(s, c, ci, dx):
    # _ppoly.evaluate_poly1: c is a list of coefficient rows, highest power
    # first; dx < 0 integrates
    res = 0.0
    z = 1.0
    K = len(c)
    if dx < 0:
        for kp in range(-dx):
            z *= s / (kp + 1)
    for kp in range(K):
        if dx == 0:
            prefactor = 1.0
        elif dx > 0:
            if kp < dx:
                continue
            prefactor = 1.0
            for k in range(kp, kp - dx, -1):
                prefactor *= k
        else:
            prefactor = 1.0
            for k in range(kp, kp - dx):
                prefactor /= k + 1
        res = res + c[K - kp - 1][ci] * z * prefactor
        if kp < K - 1 and kp >= dx:
            z *= s
    return res


def _rows(c):
    # a coefficient array (K, m) as a list of K lists
    return [[v for v in (c[k].tolist())] for k in range(c.shape[0])]


class PPoly:
    # Piecewise polynomial in the power basis: on [x[i], x[i+1]],
    # S = sum(c[m, i] * (xp - x[i])**(k-m) for m in range(k+1)).
    def __init__(self, c, x, extrapolate=None, axis=0):
        c = asfloat(c)
        if len(c.shape) < 2:
            raise ValueError('Coefficients array must be at least 2-dimensional.')
        if len(c.shape) > 2:
            raise NotImplementedError('PPoly: coefficient arrays of more than 2 dimensions '
                                      'are not supported')
        if axis != 0:
            raise ValueError('axis=%d must be between 0 and 0' % axis)
        x = [float(v) for v in asfloat(x).tolist()]
        if len(x) < 2:
            raise ValueError('at least 2 breakpoints are needed')
        if c.shape[0] == 0:
            raise ValueError('polynomial must be at least of order 0')
        if c.shape[1] != len(x) - 1:
            raise ValueError('number of coefficients != len(x)-1')
        _increasing(x)
        self._init([_rows(c)], x, extrapolate, (1, 0), c.dtype == np.complex)

    def _init(self, cs, x, extrapolate, layout, cplx):
        if extrapolate is None:
            extrapolate = True
        elif extrapolate != 'periodic':
            extrapolate = bool(extrapolate)
        self.extrapolate = extrapolate
        self._cs = cs          # one coefficient table (list of rows) per column of y
        self._x = x
        self._layout = layout
        self._cplx = cplx
        self.axis = layout[1] if layout[0] == 2 else 0
        return self

    @classmethod
    def construct_fast(cls, cs, x, extrapolate, layout, cplx):
        self = object.__new__(cls)
        return PPoly._init(self, cs, x, extrapolate, layout, cplx)

    @property
    def x(self):
        return np.array(self._x)

    @property
    def c(self):
        if len(self._cs) != 1:
            raise NotImplementedError('the coefficients of a spline of 2-D y form a 3-D array, '
                                      'which is not supported')
        return np.array(self._cs[0], dtype=np.complex if self._cplx else np.float)

    def __call__(self, x, nu=0, extrapolate=None):
        if extrapolate is None:
            extrapolate = self.extrapolate
        pts, shape = _points(x)
        xb = self._x
        if extrapolate == 'periodic':
            p = xb[-1] - xb[0]
            pts = [xb[0] + ((v - xb[0]) % p) if v == v else v for v in pts]
            extrapolate = False
        nu = int(nu)
        results = []
        for c in self._cs:
            out = []
            for v in pts:
                i = _find_interval(xb, v, extrapolate)
                if i < 0:
                    out.append(_NAN)
                else:
                    out.append(_evaluate_poly1(v - xb[i], c, i, nu))
            results.append(out)
        return _assemble(results, self._layout, shape, self._cplx)

    def derivative(self, nu=1):
        if nu < 0:
            return self.antiderivative(-nu)
        cs = []
        for c in self._cs:
            c2 = [row[:] for row in (c if nu == 0 else c[:-nu])]
            if len(c2) == 0:
                c2 = [[0.0] * len(c[0])]
            K2 = len(c2)
            for r in range(K2):
                f = 1.0
                a = K2 - r                       # poch(a, nu) = a (a+1) ... (a+nu-1)
                for q in range(nu):
                    f *= a + q
                c2[r] = [v * f for v in c2[r]]
            cs.append(c2)
        return self.construct_fast(cs, self._x, self.extrapolate, self._layout, self._cplx)

    def antiderivative(self, nu=1):
        if nu <= 0:
            return self.derivative(-nu)
        cs = []
        for c in self._cs:
            K = len(c)
            m = len(c[0])
            c2 = [row[:] for row in c] + [[0.0] * m for _ in range(nu)]
            for r in range(K):
                f = 1.0
                a = K - r
                for q in range(nu):
                    f *= a + q
                c2[r] = [v / f for v in c2[r]]
            _fix_continuity(c2, self._x, nu - 1)
            cs.append(c2)
        extrapolate = False if self.extrapolate == 'periodic' else self.extrapolate
        return self.construct_fast(cs, self._x, extrapolate, self._layout, self._cplx)

    def integrate(self, a, b, extrapolate=None):
        if extrapolate is None:
            extrapolate = self.extrapolate
        a = float(a)
        b = float(b)
        sign = 1
        if b < a:
            a, b = b, a
            sign = -1
        vals = []
        for c in self._cs:
            if extrapolate == 'periodic':
                xs, xe = self._x[0], self._x[-1]
                period = xe - xs
                interval = b - a
                n_periods, left = divmod(interval, period)
                r = _integrate(c, self._x, xs, xe, False) * n_periods if n_periods > 0 else 0.0
                a2 = xs + (a - xs) % period
                b2 = a2 + left
                if b2 <= xe:
                    r += _integrate(c, self._x, a2, b2, False)
                else:
                    r += _integrate(c, self._x, a2, xe, False)
                    r += _integrate(c, self._x, xs, xs + left + a2 - xe, False)
            else:
                r = _integrate(c, self._x, a, b, bool(extrapolate))
            vals.append(r * sign)
        if self._layout[0] == 1:
            return vals[0]
        return np.array(vals, dtype=np.complex if self._cplx else np.float)

    def solve(self, y=0.0, discontinuity=True, extrapolate=None):
        if extrapolate is None:
            extrapolate = self.extrapolate
        if self._cplx:
            raise ValueError('Root finding is only for real-valued polynomials')
        y = float(y)
        out = [np.array(_real_roots(c, self._x, y, bool(discontinuity), bool(extrapolate)))
               for c in self._cs]
        if self._layout[0] == 1:
            return out[0]
        return out

    def roots(self, discontinuity=True, extrapolate=None):
        return self.solve(0, discontinuity, extrapolate)


def _fix_continuity(c, x, order):
    # _ppoly.fix_continuity: make derivatives 0..order continuous at the
    # interior breakpoints by adjusting the low coefficients
    K = len(c)
    for ip in range(1, len(x) - 1):
        xval = x[ip]
        for dx in range(order, -1, -1):
            res = _evaluate_poly1(xval - x[ip - 1], c, ip - 1, dx)
            c[K - dx - 1][ip] = res / math.gamma(dx + 1)


def _integrate(c, x, a, b, extrapolate):
    # _ppoly.integrate
    start = _find_interval(x, a, extrapolate)
    end = _find_interval(x, b, extrapolate)
    if start < 0 or end < 0:
        return _NAN
    if start == end:
        return _evaluate_poly1(b - x[start], c, start, -1) - \
            _evaluate_poly1(a - x[start], c, start, -1)
    out = _evaluate_poly1(x[start + 1] - x[start], c, start, -1) - \
        _evaluate_poly1(a - x[start], c, start, -1)
    for interval in range(start + 1, end):
        out += _evaluate_poly1(x[interval + 1] - x[interval], c, interval, -1)
    out += _evaluate_poly1(b - x[end], c, end, -1)
    return out


def _poly_real_roots(coef):
    # real roots of sum(coef[i] * s**(K-1-i)), highest power first
    while len(coef) > 1 and coef[0] == 0:
        coef = coef[1:]
    deg = len(coef) - 1
    if deg <= 0:
        return []
    if deg == 1:
        return [-coef[1] / coef[0]]
    if deg == 2:
        a, b, cc = coef
        d = b * b - 4 * a * cc
        if d < 0:
            return []
        if d == 0:
            return [-b / (2 * a)]
        sq = math.sqrt(d)
        q = -0.5 * (b + (sq if b >= 0 else -sq))
        r = [q / a, cc / q] if q != 0 else [0.0]
        return sorted(r)
    rts = np.roots(np.array(coef))
    out = []
    for z in (rts.tolist() if hasattr(rts, 'tolist') else rts):
        z = complex(z)
        if abs(z.imag) <= 1e-10 * max(1.0, abs(z.real)):
            # polish on the polynomial
            r = z.real
            for _ in range(3):
                p = 0.0
                dp = 0.0
                for cf in coef:
                    dp = dp * r + p
                    p = p * r + cf
                if dp == 0:
                    break
                r -= p / dp
            out.append(r)
    return sorted(out)


def _real_roots(c, x, y, report_discont, extrapolate):
    # _ppoly.real_roots: the roots of S(x) = y, sorted, interval by interval;
    # a polynomial identically equal to y on an interval gives nan there
    K = len(c)
    m = len(x) - 1
    roots = []
    last = None
    for i in range(m):
        coef = [c[k][i] for k in range(K)]
        coef[K - 1] -= y
        lo = x[i]
        hi = x[i + 1]
        if all([v == 0 for v in coef]):
            roots.append(_NAN)
            continue
        if report_discont and i > 0:
            # a sign change across the breakpoint with no root at it
            left = _evaluate_poly1(x[i] - x[i - 1], c, i - 1, 0) - y
            right = coef[K - 1]
            if (left < 0 < right or right < 0 < left) and (not roots or roots[-1] != x[i]):
                roots.append(x[i])
        for s in _poly_real_roots(coef):
            r = lo + s
            if (i == 0 and extrapolate and r < lo) or (i == m - 1 and extrapolate and r > hi) \
                    or (lo <= r <= hi):
                if roots and abs(roots[-1] - r) <= 1e-12 * max(1.0, abs(r)):
                    continue
                roots.append(r)
    return roots


# -------------------------------------------------------------- cubics

def _prepare_input(x, y, axis, dydx=None):
    x = asfloat(x)
    if x.dtype == np.complex:
        raise ValueError('`x` must contain real values.')
    if len(x.shape) != 1:
        raise ValueError('`x` must be 1-dimensional.')
    xs = [float(v) for v in x.tolist()]
    if len(xs) < 2:
        raise ValueError('`x` must contain at least 2 elements.')
    cols, layout, cplx = _columns(y, axis)
    if len(cols[0]) != len(xs):
        raise ValueError("The length of `y` along `axis`=%d doesn't match the length of `x`"
                         % layout[1])
    for v in xs:
        if v != v or v in (_INF, -_INF):
            raise ValueError('`x` must contain only finite values.')
    ycols = [[complex(v) if cplx else float(v) for v in col.tolist()] for col in cols]
    for col in ycols:
        for v in col:
            if v != v or abs(v) == _INF:
                raise ValueError('`y` must contain only finite values.')
    dcols = None
    if dydx is not None:
        dc, dl, dcplx = _columns(dydx, axis)
        if dl != layout or len(dc) != len(cols) or len(dc[0]) != len(xs):
            raise ValueError('The shapes of `y` and `dydx` must be identical.')
        cplx = cplx or dcplx
        dcols = [[complex(v) if cplx else float(v) for v in col.tolist()] for col in dc]
        if cplx:
            ycols = [[complex(v) for v in col] for col in ycols]
    dx = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
    for d in dx:
        if d <= 0:
            raise ValueError('`x` must be strictly increasing sequence.')
    return xs, dx, ycols, layout, cplx, dcols


def _hermite_coeffs(x, dx, y, dydx):
    # CubicHermiteSpline: c = [t/dx, (slope - dydx[:-1])/dx - t, dydx[:-1], y[:-1]]
    n = len(x)
    slope = [(y[i + 1] - y[i]) / dx[i] for i in range(n - 1)]
    t = [(dydx[i] + dydx[i + 1] - 2 * slope[i]) / dx[i] for i in range(n - 1)]
    return [[t[i] / dx[i] for i in range(n - 1)],
            [(slope[i] - dydx[i]) / dx[i] - t[i] for i in range(n - 1)],
            [dydx[i] for i in range(n - 1)],
            [y[i] for i in range(n - 1)]]


class CubicHermiteSpline(PPoly):
    def __init__(self, x, y, dydx, axis=0, extrapolate=None):
        if extrapolate is None:
            extrapolate = True
        xs, dx, ycols, layout, cplx, dcols = _prepare_input(x, y, axis, dydx)
        cs = [_hermite_coeffs(xs, dx, ycols[j], dcols[j]) for j in range(len(ycols))]
        self._init(cs, xs, extrapolate, layout, cplx)


def _tridiag_rows(A0, A1, A2):
    # scipy's (1, 1) banded storage -- A[0] superdiagonal (A[0][j] = a[j-1, j]),
    # A[1] diagonal, A[2] subdiagonal (A[2][j] = a[j+1, j]) -- as sparse rows
    n = len(A1)
    rows = []
    for i in range(n):
        r = {i: A1[i]}
        if i + 1 < n:
            r[i + 1] = A0[i + 1]
        if i > 0:
            r[i - 1] = A2[i - 1]
        rows.append(r)
    return rows


class CubicSpline(CubicHermiteSpline):
    def __init__(self, x, y, axis=0, bc_type='not-a-knot', extrapolate=None):
        xs, dx, ycols, layout, cplx, _ = _prepare_input(x, y, axis)
        n = len(xs)
        bc, cplx = self._validate_bc(bc_type, ycols, len(ycols), layout, cplx)
        if cplx:
            ycols = [[complex(v) for v in col] for col in ycols]
        if extrapolate is None:
            extrapolate = 'periodic' if bc[0] == 'periodic' else True
        cs = []
        for j, y in enumerate(ycols):
            bcj = [b if isinstance(b, str) else (b[0], b[1][j]) for b in bc]
            s = self._slopes(xs, dx, y, bcj)
            cs.append(_hermite_coeffs(xs, dx, y, s))
        self._init(cs, xs, extrapolate, layout, cplx)

    @staticmethod
    def _slopes(x, dx, y, bc):
        n = len(x)
        dxr = dx
        slope = [(y[i + 1] - y[i]) / dx[i] for i in range(n - 1)]
        if n == 2:
            if bc[0] in ('not-a-knot', 'periodic'):
                bc[0] = (1, slope[0])
            if bc[1] in ('not-a-knot', 'periodic'):
                bc[1] = (1, slope[0])
        if n == 3 and bc[0] == 'not-a-knot' and bc[1] == 'not-a-knot':
            A = np.zeros((3, 3))
            A[0, 0] = 1
            A[0, 1] = 1
            A[1, 0] = dx[1]
            A[1, 1] = 2 * (dx[0] + dx[1])
            A[1, 2] = dx[0]
            A[2, 1] = 1
            A[2, 2] = 1
            b = [2 * slope[0], 3 * (dxr[0] * slope[1] + dxr[1] * slope[0]), 2 * slope[1]]
            if any([isinstance(v, complex) for v in b]):
                s = np.linalg.solve(A * (1 + 0j), np.array(b, dtype=np.complex))
                return [complex(v) for v in s.tolist()]
            s = np.linalg.solve(A, np.array(b))
            return [float(v) for v in s.tolist()]
        if n == 3 and bc[0] == 'periodic':
            t = sum([slope[i] / dxr[i] for i in range(2)]) / sum([1.0 / dxr[i] for i in range(2)])
            return [t, t, t]
        A0 = [0.0] * n
        A1 = [0.0] * n
        A2 = [0.0] * n
        b = [0.0] * n
        for i in range(1, n - 1):
            A1[i] = 2 * (dx[i - 1] + dx[i])
        for i in range(2, n):
            A0[i] = dx[i - 2]
        for i in range(0, n - 2):
            A2[i] = dx[i + 1]
        for i in range(1, n - 1):
            b[i] = 3 * (dxr[i] * slope[i - 1] + dxr[i - 1] * slope[i])
        bc_start, bc_end = bc
        if bc_start == 'periodic':
            # the (n-1) x (n-1) cyclic system, by scipy's two banded solves
            A0 = A0[:-1]
            A1 = A1[:-1]
            A2 = A2[:-1]
            A1[0] = 2 * (dx[-1] + dx[0])
            A0[1] = dx[-1]
            b = b[:-1]
            a_m1_0 = dx[-2]
            a_m1_m2 = dx[-1]
            a_m1_m1 = 2 * (dx[-1] + dx[-2])
            a_m2_m1 = dx[-3]
            a_0_m1 = dx[0]
            b[0] = 3 * (dxr[0] * slope[-1] + dxr[-1] * slope[0])
            b[-1] = 3 * (dxr[-1] * slope[-2] + dxr[-2] * slope[-1])
            Ac0, Ac1, Ac2 = A0[:-1], A1[:-1], A2[:-1]
            b1 = b[:-1]
            b2 = [0.0] * len(b1)
            b2[0] = -a_0_m1
            b2[-1] = -a_m2_m1
            s1 = banded_solve(_tridiag_rows(Ac0, Ac1, Ac2), b1)
            s2 = banded_solve(_tridiag_rows(Ac0, Ac1, Ac2), b2)
            s_m1 = (b[-1] - a_m1_0 * s1[0] - a_m1_m2 * s1[-1]) / \
                (a_m1_m1 + a_m1_0 * s2[0] + a_m1_m2 * s2[-1])
            s = [s1[i] + s_m1 * s2[i] for i in range(n - 2)] + [s_m1, 0.0]
            s[-1] = s[0]
            return s
        if bc_start == 'not-a-knot':
            A1[0] = dx[1]
            A0[1] = x[2] - x[0]
            d = x[2] - x[0]
            b[0] = ((dxr[0] + 2 * d) * dxr[1] * slope[0] + dxr[0] ** 2 * slope[1]) / d
        elif bc_start[0] == 1:
            A1[0] = 1
            A0[1] = 0
            b[0] = bc_start[1]
        elif bc_start[0] == 2:
            A1[0] = 2 * dx[0]
            A0[1] = dx[0]
            b[0] = -0.5 * bc_start[1] * dx[0] ** 2 + 3 * (y[1] - y[0])
        if bc_end == 'not-a-knot':
            A1[-1] = dx[-2]
            A2[-2] = x[-1] - x[-3]
            d = x[-1] - x[-3]
            b[-1] = (dxr[-1] ** 2 * slope[-2] + (2 * d + dxr[-1]) * dxr[-2] * slope[-1]) / d
        elif bc_end[0] == 1:
            A1[-1] = 1
            A2[-2] = 0
            b[-1] = bc_end[1]
        elif bc_end[0] == 2:
            A1[-1] = 2 * dx[-1]
            A2[-2] = dx[-1]
            b[-1] = 0.5 * bc_end[1] * dx[-1] ** 2 + 3 * (y[-1] - y[-2])
        return banded_solve(_tridiag_rows(A0, A1, A2), b)

    @staticmethod
    def _validate_bc(bc_type, ycols, ncols, layout, cplx):
        if isinstance(bc_type, str):
            if bc_type == 'periodic':
                for col in ycols:
                    if abs(col[0] - col[-1]) > 1e-15 + 1e-15 * abs(col[-1]):
                        raise ValueError("The first and last `y` point along axis %d must be "
                                         "identical (within machine precision) when "
                                         "bc_type='periodic'." % layout[1])
            bc_type = (bc_type, bc_type)
        else:
            if len(bc_type) != 2:
                raise ValueError('`bc_type` must contain 2 elements to specify start and end '
                                 'conditions.')
            if 'periodic' in bc_type:
                raise ValueError("'periodic' `bc_type` is defined for both curve ends and "
                                 "cannot be used with other boundary conditions.")
        validated = []
        for bc in bc_type:
            if isinstance(bc, str):
                if bc == 'clamped':
                    validated.append((1, [0.0] * ncols))
                elif bc == 'natural':
                    validated.append((2, [0.0] * ncols))
                elif bc in ('not-a-knot', 'periodic'):
                    validated.append(bc)
                else:
                    raise ValueError('bc_type=%s is not allowed.' % bc)
            else:
                try:
                    order, value = bc
                except Exception:
                    raise ValueError('A specified derivative value must be given in the form '
                                     '(order, value).')
                if order not in (1, 2):
                    raise ValueError('The specified derivative order must be 1 or 2.')
                if is_array(value) or isinstance(value, (list, tuple)):
                    vals = [v for v in asfloat(value).tolist()]
                    if layout[0] == 1 or len(vals) != ncols:
                        raise ValueError('`deriv_value` shape %r is not the expected one %r.'
                                         % ((len(vals),), () if layout[0] == 1 else (ncols,)))
                else:
                    if layout[0] == 2:
                        raise ValueError('`deriv_value` shape () is not the expected one (%d,).'
                                         % ncols)
                    vals = [value]
                vals = [complex(v) if isinstance(v, complex) else float(v) for v in vals]
                if any([isinstance(v, complex) for v in vals]):
                    cplx = True
                validated.append((order, vals))
        return validated, cplx


def _sign(v):
    return 1.0 if v > 0 else (-1.0 if v < 0 else 0.0)


class PchipInterpolator(CubicHermiteSpline):
    def __init__(self, x, y, axis=0, extrapolate=None):
        xs, dx, ycols, layout, cplx, _ = _prepare_input(x, y, axis)
        if cplx:
            raise ValueError('`PchipInterpolator` only works with real values for `y`. If you are '
                             'trying to use the real components of the passed array, use `np.real` '
                             'on the array before passing to `PchipInterpolator`.')
        if extrapolate is None:
            extrapolate = True
        cs = []
        for y in ycols:
            dk = self._find_derivatives(xs, y)
            cs.append(_hermite_coeffs(xs, dx, y, dk))
        self._init(cs, xs, extrapolate, layout, False)

    @staticmethod
    def _edge_case(h0, h1, m0, m1):
        d = ((2 * h0 + h1) * m0 - h0 * m1) / (h0 + h1)
        mask = _sign(d) != _sign(m0)
        mask2 = (_sign(m0) != _sign(m1)) and (abs(d) > 3.0 * abs(m0))
        if mask:
            return 0.0
        if mask2:
            return 3.0 * m0
        return d

    @staticmethod
    def _find_derivatives(x, y):
        n = len(x)
        hk = [x[i + 1] - x[i] for i in range(n - 1)]
        mk = [(y[i + 1] - y[i]) / hk[i] for i in range(n - 1)]
        if n == 2:
            return [mk[0], mk[0]]
        dk = [0.0] * n
        for i in range(1, n - 1):
            m0, m1 = mk[i - 1], mk[i]
            if _sign(m1) != _sign(m0) or m1 == 0 or m0 == 0:
                dk[i] = 0.0
            else:
                w1 = 2 * hk[i] + hk[i - 1]
                w2 = hk[i] + 2 * hk[i - 1]
                whmean = (w1 / m0 + w2 / m1) / (w1 + w2)
                dk[i] = 1.0 / whmean
        dk[0] = PchipInterpolator._edge_case(hk[0], hk[1], mk[0], mk[1])
        dk[-1] = PchipInterpolator._edge_case(hk[-1], hk[-2], mk[-1], mk[-2])
        return dk


class Akima1DInterpolator(CubicHermiteSpline):
    def __init__(self, x, y, axis=0, *, method='akima', extrapolate=None):
        if method not in ('akima', 'makima'):
            raise NotImplementedError('`method`=%s is unsupported.' % method)
        xs, dx, ycols, layout, cplx, _ = _prepare_input(x, y, axis)
        if cplx:
            raise ValueError('`Akima1DInterpolator` only works with real values for `y`. If you '
                             'are trying to use the real components of the passed array, use '
                             '`np.real` on the array before passing to `Akima1DInterpolator`.')
        extrapolate = False if extrapolate is None else extrapolate
        n = len(xs)
        ts = []
        for y in ycols:
            if n == 2:
                mk = (y[1] - y[0]) / dx[0]
                ts.append([mk, mk])
                continue
            m = [0.0] * (n + 3)
            for i in range(n - 1):
                m[i + 2] = (y[i + 1] - y[i]) / dx[i]
            m[1] = 2.0 * m[2] - m[3]
            m[0] = 2.0 * m[1] - m[2]
            m[-2] = 2.0 * m[-3] - m[-4]
            m[-1] = 2.0 * m[-2] - m[-3]
            t = [0.5 * (m[i + 3] + m[i]) for i in range(n)]
            dm = [abs(m[i + 1] - m[i]) for i in range(n + 2)]
            if method == 'makima':
                pm = [abs(m[i + 1] + m[i]) for i in range(n + 2)]
                f1 = [dm[i + 2] + 0.5 * pm[i + 2] for i in range(n)]
                f2 = [dm[i] + 0.5 * pm[i] for i in range(n)]
            else:
                f1 = [dm[i + 2] for i in range(n)]
                f2 = [dm[i] for i in range(n)]
            ts.append((f1, f2, m, t))
        # scipy's break_mult test is against the largest f1 + f2 over all of y
        mmax = -_INF
        for e in ts:
            if isinstance(e, tuple):
                f1, f2 = e[0], e[1]
                for i in range(n):
                    mmax = max(mmax, f1[i] + f2[i])
        cs = []
        for j, y in enumerate(ycols):
            e = ts[j]
            if isinstance(e, tuple):
                f1, f2, m, t = e
                for i in range(n):
                    f12 = f1[i] + f2[i]
                    if f12 > 1e-09 * mmax:
                        t[i] = m[i + 1] + f2[i] / f12 * (m[i + 2] - m[i + 1])
            else:
                t = e
            cs.append(_hermite_coeffs(xs, dx, y, t))
        self._init(cs, xs, extrapolate, layout, False)


def pchip_interpolate(xi, yi, x, der=0, axis=0):
    P = PchipInterpolator(xi, yi, axis=axis)
    if der == 0:
        return P(x)
    if isinstance(der, (list, tuple)):
        return [P.derivative(nu)(x) for nu in der]
    return P.derivative(der)(x)


# ------------------------------------------------------------- B-splines

def _bspl_find_interval(t, k, xval, prev_l, extrapolate):
    # _bspl.find_interval: t[l] <= xval < t[l+1], k <= l < n
    n = len(t) - k - 1
    tb = t[k]
    te = t[n]
    if xval != xval:
        return -1
    if (xval < tb or xval > te) and not extrapolate:
        return -1
    l = prev_l if k < prev_l < n else k
    while xval < t[l] and l != k:
        l -= 1
    l += 1
    while xval >= t[l] and l != n:
        l += 1
    return l - 1


def _deBoor_D(t, x, k, ell, m):
    # _bspl._deBoor_D: the k+1 non-zero B-splines of degree k at x, or their
    # m-th derivatives, on t[ell] <= x < t[ell+1]
    h = [0.0] * (k + 1)
    hh = [0.0] * (k + 1)
    h[0] = 1.0
    for j in range(1, k - m + 1):
        for q in range(j):
            hh[q] = h[q]
        h[0] = 0.0
        for n in range(1, j + 1):
            ind = ell + n
            xb = t[ind]
            xa = t[ind - j]
            if xb == xa:
                h[n] = 0.0
                continue
            w = hh[n - 1] / (xb - xa)
            h[n - 1] += w * (xb - x)
            h[n] = w * (x - xa)
    for j in range(k - m + 1, k + 1):
        for q in range(j):
            hh[q] = h[q]
        h[0] = 0.0
        for n in range(1, j + 1):
            ind = ell + n
            xb = t[ind]
            xa = t[ind - j]
            if xb == xa:
                h[m] = 0.0
                continue
            w = j * hh[n - 1] / (xb - xa)
            h[n - 1] -= w
            h[n] = w
    return h


class BSpline:
    def __init__(self, t, c, k, extrapolate=True, axis=0):
        self.k = int(k)
        if self.k != k:
            raise TypeError('k must be an integer')
        t = [float(v) for v in asfloat(t).tolist()]
        cols, layout, cplx = _columns(c, axis)
        self._init(t, [[complex(v) if cplx else float(v) for v in col.tolist()] for col in cols],
                   self.k, extrapolate, layout, cplx)
        n = len(t) - self.k - 1
        if self.k < 0:
            raise ValueError('Spline order cannot be negative.')
        if n < self.k + 1:
            raise ValueError('Need at least %d knots for degree %d' % (2 * self.k + 2, self.k))
        for i in range(len(t) - 1):
            if t[i + 1] < t[i]:
                raise ValueError('Knots must be in a non-decreasing order.')
        if len(self._cs[0]) < n:
            raise ValueError('Knots, coefficients and degree are inconsistent.')

    def _init(self, t, cs, k, extrapolate, layout, cplx):
        if extrapolate != 'periodic':
            extrapolate = bool(extrapolate)
        self._t = t
        self._cs = cs
        self.k = k
        self.extrapolate = extrapolate
        self._layout = layout
        self._cplx = cplx
        self.axis = layout[1] if layout[0] == 2 else 0
        return self

    @classmethod
    def construct_fast(cls, t, cs, k, extrapolate, layout, cplx):
        self = object.__new__(cls)
        return BSpline._init(self, t, cs, k, extrapolate, layout, cplx)

    @property
    def t(self):
        return np.array(self._t)

    @property
    def c(self):
        dt = np.complex if self._cplx else np.float
        if self._layout[0] == 1:
            return np.array(self._cs[0], dtype=dt)
        m = np.array(self._cs, dtype=dt)
        return m.transpose() if self._layout[1] == 0 else m

    @property
    def tck(self):
        return self.t, self.c, self.k

    def __call__(self, x, nu=0, extrapolate=None):
        if extrapolate is None:
            extrapolate = self.extrapolate
        pts, shape = _points(x)
        t = self._t
        k = self.k
        if extrapolate == 'periodic':
            n = len(t) - k - 1
            p = t[n] - t[k]
            pts = [t[k] + ((v - t[k]) % p) if v == v else v for v in pts]
            extrapolate = False
        nu = int(nu)
        results = []
        for c in self._cs:
            out = []
            ell = k
            for v in pts:
                ell = _bspl_find_interval(t, k, v, ell, extrapolate)
                if ell < 0:
                    out.append(_NAN)
                    ell = k
                    continue
                if nu > k:
                    out.append(0.0)
                    continue
                h = _deBoor_D(t, v, k, ell, nu)
                s = 0.0
                for a in range(k + 1):
                    s += c[ell + a - k] * h[a]
                out.append(s)
            results.append(out)
        return _assemble(results, self._layout, shape, self._cplx)

    def derivative(self, nu=1):
        t, cs, k = self._t, self._cs, self.k
        for _ in range(nu):
            if k == 0:
                raise ValueError('The order of derivative cannot exceed the degree of the spline')
            n = len(t) - k - 1
            new = []
            for c in cs:
                c = c + [0.0] * max(0, len(t) - len(c))
                d = []
                for i in range(n - 1):
                    dt = t[i + k + 1] - t[i + 1]
                    d.append(k * (c[i + 1] - c[i]) / dt if dt != 0 else 0.0)
                new.append(d)
            cs = new
            t = t[1:-1]
            k -= 1
        return self.construct_fast(t, cs, k, self.extrapolate, self._layout, self._cplx)

    def antiderivative(self, nu=1):
        t, cs, k = self._t, self._cs, self.k
        for _ in range(nu):
            n = len(t) - k - 1
            new = []
            for c in cs:
                d = [0.0]
                acc = 0.0
                for i in range(n):
                    acc += c[i] * (t[i + k + 1] - t[i]) / (k + 1)
                    d.append(acc)
                new.append(d)
            cs = new
            t = [t[0]] + t + [t[-1]]
            k += 1
        extrapolate = False if self.extrapolate == 'periodic' else self.extrapolate
        return self.construct_fast(t, cs, k, extrapolate, self._layout, self._cplx)

    def integrate(self, a, b, extrapolate=None):
        if extrapolate is None:
            extrapolate = self.extrapolate
        if extrapolate == 'periodic':
            raise NotImplementedError("BSpline.integrate: extrapolate='periodic' is not supported")
        sign = 1
        if b < a:
            a, b, sign = b, a, -1
        n = len(self._t) - self.k - 1
        if not extrapolate:
            a = max(a, self._t[self.k])
            b = min(b, self._t[n])
            if b <= a:
                vals = [0.0] * len(self._cs)
                return vals[0] if self._layout[0] == 1 else np.array(vals)
        ia = self.antiderivative()
        r = ia([float(a), float(b)], extrapolate=True)
        if self._layout[0] == 1:
            return sign * (r[1] - r[0])
        return sign * (r[1] - r[0]) if self._layout[1] == 0 else sign * (r[:, 1] - r[:, 0])

    @classmethod
    def basis_element(cls, t, extrapolate=True):
        t = [float(v) for v in asfloat(t).tolist()]
        k = len(t) - 2
        tt = [t[0]] * k + t + [t[-1]] * k
        c = [0.0] * len(tt)
        c[k] = 1.0
        return cls(np.array(tt), np.array(c[:len(tt) - k - 1]), k, extrapolate)


def _not_a_knot(x, k):
    if k % 2 == 1:
        k2 = (k + 1) // 2
        t = list(x)
    else:
        k2 = k // 2
        t = [(x[i + 1] + x[i]) / 2 for i in range(len(x) - 1)]
    t = t[k2:-k2] if k2 > 0 else t
    return [x[0]] * (k + 1) + t + [x[-1]] * (k + 1)


def _augknt(x, k):
    return [x[0]] * k + list(x) + [x[-1]] * k


def make_interp_spline(x, y, k=3, t=None, bc_type=None, axis=0, check_finite=True):
    if bc_type is None or bc_type == 'not-a-knot' or bc_type == 'periodic':
        deriv_l, deriv_r = None, None
    elif isinstance(bc_type, str):
        deriv_l, deriv_r = bc_type, bc_type
    else:
        try:
            deriv_l, deriv_r = bc_type
        except TypeError:
            raise ValueError('Unknown boundary condition: %s' % (bc_type,))
    if bc_type == 'periodic':
        raise NotImplementedError("make_interp_spline: bc_type='periodic' is not supported; "
                                  "CubicSpline(x, y, bc_type='periodic') is")
    xs = [float(v) for v in asfloat(x).tolist()]
    cols, layout, cplx = _columns(y, axis)
    ycols = [[complex(v) if cplx else float(v) for v in col.tolist()] for col in cols]
    if check_finite:
        for v in xs + [w for col in ycols for w in col]:
            if v != v or abs(v) == _INF:
                raise ValueError('array must not contain infs or NaNs')
    if len(xs) != len(ycols[0]):
        raise ValueError('Shapes of x (%d,) and y are incompatible' % len(xs))
    for i in range(len(xs) - 1):
        if xs[i + 1] == xs[i]:
            raise ValueError('Expect x to not have duplicates')
        if xs[i + 1] < xs[i]:
            raise ValueError('Expect x to be a 1D strictly increasing sequence.')
    k = int(k)
    if k == 0:
        if t is not None or deriv_l is not None or deriv_r is not None:
            raise ValueError('Too much info for k=0: t and bc_type can only be None.')
        return BSpline.construct_fast(xs + [xs[-1]], ycols, 0, True, layout, cplx)
    if k == 1 and t is None:
        if not (deriv_l is None and deriv_r is None):
            raise ValueError('Too much info for k=1: bc_type can only be None.')
        return BSpline.construct_fast([xs[0]] + xs + [xs[-1]], ycols, 1, True, layout, cplx)
    if t is None:
        t = _not_a_knot(xs, k) if (deriv_l is None and deriv_r is None) else _augknt(xs, k)
    else:
        t = [float(v) for v in asfloat(t).tolist()]
    if k < 0:
        raise ValueError('Expect non-negative k.')
    for i in range(len(t) - 1):
        if t[i + 1] < t[i]:
            raise ValueError('Expect t to be a 1-D sorted array_like.')
    if len(t) < len(xs) + k + 1:
        raise ValueError('Got %d knots, need at least %d.' % (len(t), len(xs) + k + 1))
    if xs[0] < t[k] or xs[-1] > t[-k]:
        raise ValueError('Out of bounds w/ x = %r.' % (xs,))

    def spec(d):
        if d is None:
            return []
        if isinstance(d, str):
            if d == 'clamped':
                return [(1, None)]
            if d == 'natural':
                return [(2, None)]
            raise ValueError('Unknown boundary condition : %s' % d)
        return list(d)
    dl, dr = spec(deriv_l), spec(deriv_r)
    for o, _ in dl:
        if not 0 <= o <= k:
            raise ValueError('Bad boundary conditions at %r.' % xs[0])
    for o, _ in dr:
        if not 0 <= o <= k:
            raise ValueError('Bad boundary conditions at %r.' % xs[-1])
    n = len(xs)
    nt = len(t) - k - 1
    nleft, nright = len(dl), len(dr)
    if nt - n != nleft + nright:
        raise ValueError('The number of derivatives at boundaries does not match: expected %d, '
                         'got %d+%d' % (nt - n, nleft, nright))

    def row(xv, m):
        ell = _bspl_find_interval(t, k, xv, k, True)
        h = _deBoor_D(t, xv, k, ell, m)
        return dict([(ell - k + a, h[a]) for a in range(k + 1) if h[a] != 0.0])
    rows = []
    for o, _ in dl:
        rows.append(row(xs[0], o))
    for xv in xs:
        rows.append(row(xv, 0))
    for o, _ in dr:
        rows.append(row(xs[-1], o))

    def bval(v, j):
        if v is None:
            return 0.0
        if is_array(v) or isinstance(v, (list, tuple)):
            return asfloat(v).tolist()[j]
        return v
    cs = []
    for j, y in enumerate(ycols):
        rhs = [bval(v, j) for _, v in dl] + list(y) + [bval(v, j) for _, v in dr]
        try:
            cs.append(banded_solve([dict(r) for r in rows], rhs))
        except LinAlgError:
            raise LinAlgError('Colocation matrix is singular.')
    return BSpline.construct_fast(t, cs, k, True, layout, cplx)


# FITPACK's interpolating spline (s=0) is the not-a-knot B-spline, so splrep
# with s=0 is make_interp_spline; smoothing (s > 0) needs FITPACK's knot
# placement, which is not here.
def splrep(x, y, w=None, xb=None, xe=None, k=3, task=0, s=None, t=None, full_output=0,
           per=0, quiet=1):
    if w is not None:
        raise NotImplementedError('splrep: weights are not supported')
    if s not in (None, 0, 0.0):
        raise NotImplementedError('splrep: smoothing (s > 0) is not supported; only the '
                                  'interpolating spline, s=0. make_smoothing_spline smooths, '
                                  'with its smoothing chosen by generalized cross-validation')
    if per or xb is not None or xe is not None or task != 0:
        raise NotImplementedError('splrep: per=, xb=, xe= and task= are not supported')
    b = make_interp_spline(x, y, k=k, t=None if t is None else
                           ([float(x[0])] * (k + 1) + list(t) + [float(x[-1])] * (k + 1)))
    tck = (b.t, np.array(b._cs[0] + [0.0] * (k + 1)), k)
    return (tck, 0.0, 0, '') if full_output else tck


def _tck_spline(tck):
    if isinstance(tck, BSpline):
        return tck
    t, c, k = tck
    t = asfloat(t)
    n = len(t) - int(k) - 1
    return BSpline(t, asfloat(c)[:n], int(k))


def splev(x, tck, der=0, ext=0):
    b = _tck_spline(tck)
    if ext not in (0, 1, 2, 3):
        raise ValueError('ext = %r not in (0, 1, 2, 3) ' % ext)
    r = b(x, nu=der, extrapolate=True)
    if ext == 0:
        return r
    pts, shape = _points(x)
    lo, hi = b._t[b.k], b._t[len(b._t) - b.k - 1]
    out = []
    vals = [r] if shape == () else (r.tolist() if hasattr(r, 'tolist') else list(r))
    for v, f in zip(pts, vals):
        if v < lo or v > hi:
            if ext == 2:
                raise ValueError('Error code returned by splev: 1')
            if ext == 1:
                f = 0.0
            else:
                f = b(lo if v < lo else hi, nu=der)
        out.append(f)
    return out[0] if shape == () else np.array(out)


def splint(a, b, tck, full_output=0):
    s = _tck_spline(tck)
    r = s.integrate(a, b, extrapolate=False)
    return (r, None) if full_output else r          # scipy 1.18: None, not the coefficients


def splder(tck, n=1):
    b = _tck_spline(tck).derivative(n)
    if isinstance(tck, BSpline):
        return b
    return (b.t, np.array(b._cs[0] + [0.0] * (b.k + 1)), b.k)


def splantider(tck, n=1):
    b = _tck_spline(tck).antiderivative(n)
    if isinstance(tck, BSpline):
        return b
    return (b.t, np.array(b._cs[0] + [0.0] * (b.k + 1)), b.k)


# --------------------------------------------------------- smoothing spline
# make_smoothing_spline, from scipy/interpolate/_bsplines.py (SciPy 1.18.1):
# the cubic smoothing spline (Woltring's GCVSPL, as Eilers' penalized
# regression), with lam chosen by generalized cross-validation when not given.
# The same steps in the same arithmetic order; numpy's vectorised indexing is
# written out as loops, and the design matrix's band is computed from the
# B-spline basis at each point (scipy builds the sparse matrix first).

def _coeff_of_divided_diff(x):
    n = len(x)
    res = []
    for i in range(n):
        pp = 1.0
        for k in range(n):
            if k != i:
                pp *= (x[i] - x[k])
        res.append(1.0 / pp)
    return res


def _xt_w_y(X, w, Y, n):
    # compute_banded_symmetric_XT_W_Y: X^T W Y for 5-band X and Y, as a
    # symmetric 4-row upper band
    W = [list(r) for r in Y]
    W[2] = [W[2][c] * w[c] for c in range(n)]
    for i in range(2):
        for c in range(2 - i, n):
            W[i][c] *= w[c - (2 - i)]
        for c in range(0, n - 1 - i):
            W[3 + i][c] *= w[c + 1 + i]
    res = [[0.0] * n for _ in range(4)]
    for i in range(n):
        for j in range(min(n - i, 4)):
            s = 0
            for r in range(5 - j):
                s = s + X[j + r][i] * W[r][i + j]
            res[3 - j][i + j] = s
    return res


def _b_inv(A, n):
    # compute_b_inv: the band of the inverse of A that the trace needs
    from scipy.linalg import cholesky_banded
    U = [list(r) for r in cholesky_banded(np.array(A)).tolist()]
    for i in range(2, 5):
        for c in range(i - 1, n):
            U[4 - i][c] /= U[3][c - (i - 1)]
    D = [1.0 / (u ** 2) for u in U[3]]
    U[3] = [u / u for u in U[3]]
    B = [[0.0] * n for _ in range(4)]
    for i in range(n - 1, -1, -1):
        for j in range(min(3, n - i - 1), -1, -1):
            rng = min(3, n - i - 1)
            s = 0.0
            if j == 0:
                for k in range(1, rng + 1):
                    s -= U[3 - k][i + k] * B[3 - k][i + k]
                s += D[i]
                B[3][i] = s
            else:
                for k in range(1, rng + 1):
                    diag = abs(k - j)
                    ind = i + min(k, j)
                    s -= U[3 - k][i + k] * B[3 - diag][ind + diag]
                B[3 - j][i + j] = s
    B[0] = [0.0] * n
    return B


def _gcv(lam, X, XtWX, wE, XtE, y, n):
    from scipy.linalg import solve_banded
    from scipy._lib import LinAlgError as _LAE
    M = np.array([[X[r][c] + lam * wE[r][c] for c in range(n)] for r in range(5)])
    c = solve_banded((2, 2), M, np.array(y)).tolist()
    res = [0.0] * n
    tmp = [[wE[r][k] * c[k] for k in range(n)] for r in range(5)]
    for i in range(n):
        for j in range(max(0, i - n + 3), min(5, i + 3)):
            res[i] += tmp[j][i + 2 - j]
    numer = math.sqrt(sum([(lam * v) * (lam * v) for v in res])) ** 2 / n
    lhs = [[XtWX[r][k] + lam * XtE[r][k] for k in range(n)] for r in range(4)]
    try:
        bb = _b_inv(lhs, n)
    except _LAE:
        raise ValueError('Seems like the problem is ill-posed')
    tr = [[bb[r][k] * XtWX[r][k] for k in range(n)] for r in range(4)]
    for r in range(3):
        tr[r] = [v * 2 for v in tr[r]]
    cols = [0] * n                         # sum(tr): column sums, row by row
    for r in range(4):
        cols = [cols[k] + tr[r][k] for k in range(n)]
    total = 0
    for v in cols:
        total = total + v
    denom = (1 - total / n) ** 2
    return numer / denom


def make_smoothing_spline(x, y, w=None, lam=None, *, axis=0):
    from scipy.linalg import solve_banded
    xa = asfloat(x)
    ya = asfloat(y)
    xs = [float(v) for v in xa.flatten().tolist()]
    if any([xs[i + 1] - xs[i] <= 0 for i in range(len(xs) - 1)]):
        raise ValueError('``x`` should be an ascending array')
    yshape = tuple(ya.shape)
    if axis < 0:
        axis += len(yshape)
    if len(xa.shape) != 1 or len(yshape) == 0 or not 0 <= axis < len(yshape) \
            or xa.shape[0] != yshape[axis]:
        raise ValueError('``x`` should be 1D and x.shape = %r == y.shape = %r'
                         % (tuple(xa.shape), yshape))
    if len(yshape) > 2:
        raise NotImplementedError('make_smoothing_spline: y of more than two dimensions')
    n = len(xs)
    if w is None:
        ws = [1.0] * n
    else:
        ws = [float(v) for v in asfloat(w).flatten().tolist()]
        if any([v <= 0 for v in ws]):
            raise ValueError('Invalid vector of weights')
    t = [xs[0]] * 3 + xs + [xs[-1]] * 3
    if n <= 4:
        raise ValueError('``x`` and ``y`` length must be at least 5')
    # y as columns along the interpolation axis
    yl = ya.tolist()
    if len(yshape) == 1:
        ycols = [yl]
    elif axis == 0:
        ycols = [[row[k] for row in yl] for k in range(yshape[1])]
    else:
        ycols = [list(r) for r in yl]

    # the band of the design matrix B[i, j] = B_j(x_i), j = 0 .. n+1
    basis = []
    prev = 3
    for xi in xs:
        l = _bspl_find_interval(t, 3, xi, prev, False)
        if l < 0:
            raise ValueError('Out of bounds w/ x = %r' % xi)
        prev = l
        basis.append((l - 3, _deBoor_D(t, xi, 3, l, 0)))

    def Bv(i, j):
        j0, h = basis[i]
        return h[j - j0] if 0 <= j - j0 < 4 else 0.0

    X = [[0.0] * n for _ in range(5)]
    for i in range(1, 4):
        for kk in range(n - 4):
            X[i][2 + kk] = Bv(i + kk, 3 + kk)
    X[1][1] = Bv(0, 0)
    X[2][0] = (xs[2] + xs[1] - 2 * xs[0]) * Bv(0, 0)
    X[2][1] = Bv(1, 1) + Bv(1, 2)
    X[3][0] = (xs[2] - xs[0]) * Bv(1, 1)
    X[3][1] = Bv(2, 2)
    X[1][n - 2] = Bv(n - 3, n - 1)
    X[1][n - 1] = (xs[-1] - xs[-3]) * Bv(n - 2, n)
    X[2][n - 2] = Bv(n - 2, n - 1) + Bv(n - 2, n)
    X[2][n - 1] = (2 * xs[-1] - xs[-2] - xs[-3]) * Bv(n - 1, n + 1)
    X[3][n - 2] = Bv(n - 1, n + 1)

    # the penalty's band, with the weights
    wE = [[0.0] * n for _ in range(5)]
    cdd = _coeff_of_divided_diff(xs[:3])
    for r in range(3):
        wE[2 + r][0] = cdd[r] / ws[r]
    cdd = _coeff_of_divided_diff(xs[:4])
    for r in range(4):
        wE[1 + r][1] = cdd[r] / ws[r]
    for j in range(2, n - 2):
        cdd = _coeff_of_divided_diff(xs[j - 2:j + 3])
        for r in range(5):
            wE[r][j] = (xs[j + 2] - xs[j - 2]) * cdd[r] / ws[j - 2 + r]
    cdd = _coeff_of_divided_diff(xs[-4:])
    for r in range(4):
        wE[r][n - 2] = -cdd[r] / ws[n - 4 + r]
    cdd = _coeff_of_divided_diff(xs[-3:])
    for r in range(3):
        wE[r][n - 1] = cdd[r] / ws[n - 3 + r]
    wE = [[v * 6 for v in row] for row in wE]

    if lam is None:
        from scipy.optimize import minimize_scalar
        XtWX = _xt_w_y(X, ws, X, n)
        XtE = _xt_w_y(X, ws, wE, n)
        lams = []
        for yc in ycols:
            est = minimize_scalar(_gcv, bounds=(0, n), method='Bounded',
                                  args=(X, XtWX, wE, XtE, yc, n))
            if not est.success:
                raise ValueError('Unable to find minimum of the GCV function: %s' % est.message)
            lams.append(float(est.x))
    else:
        if is_array(lam) or isinstance(lam, (list, tuple)):
            lams = [float(v) for v in asfloat(lam).flatten().tolist()]
            if len(lams) != len(ycols):
                raise ValueError('lam should have one value for each column of y')
        else:
            lams = [float(lam)] * len(ycols)
        if any([v < 0.0 for v in lams]):
            raise ValueError('Regularization parameter should be non-negative')

    cs = []
    for yc, lm in zip(ycols, lams):
        M = np.array([[X[r][k] + lm * wE[r][k] for k in range(n)] for r in range(5)])
        c = solve_banded((2, 2), M, np.array(yc)).tolist()
        c0, c1, cm0, cm1 = c[0], c[1], c[-1], c[-2]
        cs.append([c0 * (t[5] + t[4] - 2 * t[3]) + c1, c0 * (t[5] - t[3]) + c1] + c[1:-1] +
                  [cm0 * (t[-4] - t[-6]) + cm1, cm0 * (2 * t[-4] - t[-5] - t[-6]) + cm1])
    if len(yshape) == 1:
        return BSpline(t, np.array(cs[0]), 3)
    C = np.array(cs).transpose()          # (n + 2, columns), the interpolation axis first
    return BSpline(t, C, 3, axis=0) if axis == 0 else BSpline(t, C.transpose(), 3, axis=1)


# --------------------------------------------------------------- interp1d

def _do_extrapolate(fill_value):
    return isinstance(fill_value, str) and fill_value == 'extrapolate'


def _nextafter(x, direction):
    if x == 0.0:
        return 5e-324 if direction > 0 else -5e-324
    m, e = math.frexp(x)
    ulp = math.ldexp(1.0, e - 53)
    if (direction > 0) == (x > 0):
        return x + ulp
    if abs(m) == 0.5:
        ulp = math.ldexp(1.0, e - 54)
    return x - ulp


def _searchsorted(a, v, side='left'):
    lo, hi = 0, len(a)
    if v != v:
        return hi
    while lo < hi:
        mid = (lo + hi) // 2
        if (a[mid] < v) if side == 'left' else (a[mid] <= v):
            lo = mid + 1
        else:
            hi = mid
    return lo


class interp1d:
    def __init__(self, x, y, kind='linear', axis=-1, copy=True, bounds_error=None,
                 fill_value=_NAN, assume_sorted=False):
        self.bounds_error = bounds_error
        self.copy = copy
        if kind in ('zero', 'slinear', 'quadratic', 'cubic'):
            order = {'zero': 0, 'slinear': 1, 'quadratic': 2, 'cubic': 3}[kind]
            kind = 'spline'
        elif isinstance(kind, int):
            order = kind
            kind = 'spline'
        elif kind not in ('linear', 'nearest', 'nearest-up', 'previous', 'next'):
            raise NotImplementedError('%s is unsupported: Use fitpack routines for other types.'
                                      % kind)
        xa = asfloat(x)
        if len(xa.shape) != 1:
            raise ValueError('the x array must have exactly one dimension.')
        xs = [float(v) for v in xa.tolist()]
        cols, layout, cplx = _columns(y, axis)
        ycols = [[complex(v) if cplx else float(v) for v in col.tolist()] for col in cols]
        if len(ycols[0]) != len(xs):
            raise ValueError('x and y arrays must be equal in length along interpolation axis.')
        if not assume_sorted:
            order_ = sorted(range(len(xs)), key=lambda i: xs[i])
            xs = [xs[i] for i in order_]
            ycols = [[col[i] for i in order_] for col in ycols]
        self._xs = xs
        self._ycols = ycols
        self._layout = layout
        self._cplx = cplx
        self.axis = layout[1]
        self._kind = kind
        self.x = np.array(xs)
        self.y = asfloat(y)
        if kind != 'spline':
            minval = 1
            if kind in ('nearest', 'nearest-up'):
                self._side = 'left' if kind == 'nearest' else 'right'
                half = [v / 2.0 for v in xs]
                self._x_bds = [half[i + 1] + half[i] for i in range(len(xs) - 1)]
            elif kind == 'previous':
                self._side = 'left'
                self._ind = 0
                self._x_shift = [_nextafter(v, -1) for v in xs]
                if _do_extrapolate(fill_value):
                    self._check_and_update_bounds_error_for_extrapolation()
                    fill_value = (_NAN, [col[-1] for col in ycols])
            elif kind == 'next':
                self._side = 'right'
                self._ind = 1
                self._x_shift = [_nextafter(v, 1) for v in xs]
                if _do_extrapolate(fill_value):
                    self._check_and_update_bounds_error_for_extrapolation()
                    fill_value = ([col[0] for col in ycols], _NAN)
        else:
            minval = order + 1
            if len(xs) >= minval:
                self._spline = make_interp_spline(np.array(xs), np.array(ycols[0]) if layout[0] == 1
                                                  else np.array(ycols).transpose(), k=order,
                                                  axis=0, check_finite=False)
        if len(xs) < minval:
            raise ValueError('x and y arrays must have at least %d entries' % minval)
        self.fill_value = fill_value

    def _check_and_update_bounds_error_for_extrapolation(self):
        if self.bounds_error:
            raise ValueError('Cannot extrapolate and raise at the same time.')
        self.bounds_error = False

    @property
    def fill_value(self):
        return self._fill_value_orig

    @fill_value.setter
    def fill_value(self, fill_value):
        ncols = len(self._ycols)
        if _do_extrapolate(fill_value):
            self._check_and_update_bounds_error_for_extrapolation()
            self._extrapolate = True
        else:
            def per_col(v):
                if is_array(v) or isinstance(v, (list, tuple)):
                    vals = asfloat(v).flatten().tolist() if is_array(v) or \
                        not all([isinstance(e, (int, float, complex)) for e in v]) else list(v)
                    if len(vals) == 1:
                        return vals * ncols
                    if len(vals) != ncols:
                        raise ValueError('fill_value must be broadcastable to (%d,)' % ncols)
                    return vals
                return [v] * ncols
            if isinstance(fill_value, tuple) and len(fill_value) == 2:
                self._below = per_col(fill_value[0])
                self._above = per_col(fill_value[1])
            else:
                self._below = self._above = per_col(fill_value)
            self._extrapolate = False
            if self.bounds_error is None:
                self.bounds_error = True
        self._fill_value_orig = fill_value

    def __call__(self, x):
        pts, shape = _points(x)
        xs = self._xs
        if not self._extrapolate:
            for v in pts:
                if self.bounds_error and v < xs[0]:
                    raise ValueError("A value (%r) in x_new is below the interpolation range's "
                                     "minimum value (%r)." % (v, xs[0]))
            for v in pts:
                if self.bounds_error and v > xs[-1]:
                    raise ValueError("A value (%r) in x_new is above the interpolation range's "
                                     "maximum value (%r)." % (v, xs[-1]))
        if self._kind == 'spline':
            r = self._spline(np.array(pts))
            sp = r.tolist() if hasattr(r, 'tolist') else [r]
            if self._layout[0] == 1:
                results = [sp]
            else:
                results = [[row[j] for row in sp] for j in range(len(self._ycols))]
        else:
            results = []
            n = len(xs)
            for col in self._ycols:
                out = []
                for v in pts:
                    if self._kind == 'linear':
                        i = _searchsorted(xs, v)
                        i = min(max(i, 1), n - 1)
                        lo, hi = i - 1, i
                        slope = (col[hi] - col[lo]) / (xs[hi] - xs[lo])
                        out.append(slope * (v - xs[lo]) + col[lo])
                    elif self._kind in ('nearest', 'nearest-up'):
                        i = _searchsorted(self._x_bds, v, self._side)
                        out.append(col[min(max(i, 0), n - 1)])
                    else:
                        i = _searchsorted(self._x_shift, v, self._side)
                        i = min(max(i, 1 - self._ind), n - self._ind)
                        out.append(col[i + self._ind - 1])
                results.append(out)
        if not self._extrapolate:
            for j, out in enumerate(results):
                for q, v in enumerate(pts):
                    if v < xs[0]:
                        out[q] = self._below[j]
                    elif v > xs[-1]:
                        out[q] = self._above[j]
        nd, axis = self._layout
        return _assemble(results, (nd, 0 if axis == 0 else 1), shape, self._cplx)


# ----------------------------------------------------- regular grids

class RegularGridInterpolator:
    def __init__(self, points, values, method='linear', bounds_error=True, fill_value=_NAN,
                 *, solver=None, solver_args=None):
        if method not in ('linear', 'nearest'):
            raise NotImplementedError("RegularGridInterpolator: method %r is not supported; "
                                      "'linear' and 'nearest' are" % method)
        self.method = method
        self.bounds_error = bounds_error
        self.fill_value = fill_value
        pts = [[float(v) for v in asfloat(p).tolist()] for p in points]
        values = asfloat(values)
        if len(pts) > 2:
            raise NotImplementedError('RegularGridInterpolator: grids of more than 2 dimensions '
                                      'are not supported')
        if len(pts) != len(values.shape):
            raise ValueError('There are %d point arrays, but values has %d dimensions'
                             % (len(pts), len(values.shape)))
        for i, p in enumerate(pts):
            for a, b in zip(p[:-1], p[1:]):
                if not b > a:
                    raise ValueError('The points in dimension %d must be strictly ascending or '
                                     'descending' % i)
            if len(p) != values.shape[i]:
                raise ValueError('There are %d points and %d values in dimension %d'
                                 % (len(p), values.shape[i], i))
        self.grid = tuple([np.array(p) for p in pts])
        self._pts = pts
        self._cplx = values.dtype == np.complex
        self.values = values
        self._v = values.tolist()

    def __call__(self, xi, method=None):
        method = self.method if method is None else method
        xi = asfloat(xi)
        nd = len(self._pts)
        if nd == 1 and len(xi.shape) <= 1:
            xi = xi.reshape((-1, 1)) if len(xi.shape) == 1 else xi.reshape((1, 1))
            shape = (xi.shape[0],)
        elif len(xi.shape) == 1:
            if xi.shape[0] != nd:
                raise ValueError('The requested sample points xi have dimension %d but this '
                                 'RegularGridInterpolator has dimension %d' % (xi.shape[0], nd))
            xi = xi.reshape((1, nd))
            shape = ()
        else:
            if xi.shape[1] != nd:
                raise ValueError('The requested sample points xi have dimension %d but this '
                                 'RegularGridInterpolator has dimension %d' % (xi.shape[1], nd))
            shape = (xi.shape[0],)
        rows = xi.tolist()
        out = []
        for r in rows:
            out.append(self._one([float(v) for v in r], method))
        if shape == ():
            return out[0]
        return np.array(out, dtype=np.complex if self._cplx else np.float)

    def _one(self, p, method):
        idx = []
        for d, v in enumerate(p):
            g = self._pts[d]
            if v != v:
                return _NAN
            if v < g[0] or v > g[-1]:
                if self.bounds_error:
                    raise ValueError('One of the requested xi is out of bounds in dimension %d' % d)
                if self.fill_value is not None:
                    return self.fill_value
            i = _searchsorted(g, v) - 1
            i = min(max(i, 0), len(g) - 2) if len(g) > 1 else 0
            idx.append(i)
        if method == 'nearest':
            sel = []
            for d, v in enumerate(p):
                g = self._pts[d]
                i = idx[d]
                if len(g) > 1 and v - g[i] > g[i + 1] - v:
                    i += 1
                sel.append(i)
            return self._at(sel)
        if len(self._pts) == 1:
            g = self._pts[0]
            i = idx[0]
            if len(g) == 1:
                return self._at([0])
            w = (p[0] - g[i]) / (g[i + 1] - g[i])
            return self._at([i]) * (1 - w) + self._at([i + 1]) * w
        gx, gy = self._pts
        i, j = idx
        wx = (p[0] - gx[i]) / (gx[i + 1] - gx[i]) if len(gx) > 1 else 0.0
        wy = (p[1] - gy[j]) / (gy[j + 1] - gy[j]) if len(gy) > 1 else 0.0
        i1 = i + 1 if len(gx) > 1 else i
        j1 = j + 1 if len(gy) > 1 else j
        return (self._at([i, j]) * (1 - wx) * (1 - wy) + self._at([i1, j]) * wx * (1 - wy) +
                self._at([i, j1]) * (1 - wx) * wy + self._at([i1, j1]) * wx * wy)

    def _at(self, sel):
        v = self._v
        for i in sel:
            v = v[i]
        return v


def interpn(points, values, xi, method='linear', bounds_error=True, fill_value=_NAN):
    return RegularGridInterpolator(points, values, method=method, bounds_error=bounds_error,
                                   fill_value=fill_value)(xi)


def interp2d(*args, **kwargs):
    raise NotImplementedError('interp2d has been removed from scipy; use '
                              'RegularGridInterpolator')
