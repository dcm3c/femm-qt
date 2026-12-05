# SPDX-License-Identifier: BSD-3-Clause AND MIT
# The functions are xsf's, the C++ library scipy.special is built on, compiled
# into libfemm (libfemm/py_special.cpp, third_party/xsf). factorial, comb,
# expit, logit, logsumexp, softmax and the Bessel derivatives (jvp, yvp, ivp,
# kvp) are adapted from SciPy 1.18.1 (scipy/special/_basic.py,
# _logsumexp.py), Copyright (c) 2001-2002 Enthought,
# Inc. 2003, SciPy Developers; see LICENSE.txt in this directory. femm-qt's
# changes: Copyright (C) 2026 David Meeker and contributors, MIT.
#
# scipy.special: each function behaves as scipy's ufunc does -- a scalar gives
# a float (or complex), a list or array gives an array of the broadcast shape;
# integers compute as float; a complex argument gives a complex result where
# scipy has a complex form, and TypeError where it has none.

import math
import numpy as np
from scipy._lib import is_array, asfloat, warn

import __main__
_sp = __main__._sp

_INF = float('inf')
_NAN = float('nan')


def _is_arraylike(x):
    return is_array(x) or isinstance(x, (list, tuple))


def _arg(x):
    a = asfloat(x)
    return a


def _shape(a):
    return tuple(a.shape)


def _broadcast(a, x):
    # Two arrays to one shape, as numpy broadcasts; values untouched (no
    # arithmetic on them, which would turn -0.0 into 0.0 or inf * 0 into nan).
    sa, sx = _shape(a), _shape(x)
    if sa == sx:
        return a, x, sa
    shape = _shape(np.zeros(sa) + np.zeros(sx))
    return _expand(a, shape), _expand(x, shape), shape


def _expand(a, shape):
    if _shape(a) == shape:
        return a
    cplx = a.dtype == np.complex
    out = np.zeros(shape, dtype=np.complex) if cplx else np.zeros(shape)
    if len(a.shape) == 0 or a.size == 1:
        v = a.flatten()[0]
        n = 1
        for d in shape:
            n *= d
        return np.array([v] * n, dtype=out.dtype).reshape(shape)
    if len(shape) == 2 and len(a.shape) == 1:
        rows = [a.tolist()] * shape[0] if a.shape[0] == shape[1] else None
        if rows is None:
            raise ValueError('operands could not be broadcast together with shapes %r %r'
                             % (_shape(a), shape))
        return np.array(rows, dtype=out.dtype)
    if len(shape) == 2 and len(a.shape) == 2:
        if a.shape[0] == 1:
            return np.array([a[0].tolist()] * shape[0], dtype=out.dtype)
        if a.shape[1] == 1:
            return np.array([[a[i, 0]] * shape[1] for i in range(shape[0])], dtype=out.dtype)
    raise ValueError('operands could not be broadcast together with shapes %r %r'
                     % (_shape(a), shape))


def _flat(a):
    return a.flatten() if len(a.shape) != 1 else a


def _out(r, shape, scalar):
    if scalar:
        v = r[0]
        return complex(v) if r.dtype == np.complex else float(v)
    return r.reshape(shape) if len(shape) != 1 else r


def _u(name, x):
    scalar = not _is_arraylike(x)
    a = _arg(x) if not scalar else _arg([x])
    shape = _shape(a)
    return _out(_sp(name, _flat(a)), shape, scalar)


def _b(name, v, x):
    scalar = not _is_arraylike(v) and not _is_arraylike(x)
    a = _arg(v) if _is_arraylike(v) else _arg([v])
    b = _arg(x) if _is_arraylike(x) else _arg([x])
    if not scalar:
        if not _is_arraylike(v):
            a = _expand(a, _shape(b))
        elif not _is_arraylike(x):
            b = _expand(b, _shape(a))
    a, b, shape = _broadcast(a, b)
    return _out(_sp(name, _flat(a), _flat(b)), shape, scalar)


_TRUNCATED = set()


def _intorder(name, n, x):
    # yn, kn and expn are integer-order: scipy truncates a non-integer order
    # toward zero (kn(2.5, x) is kn(2, x)) and says so with a RuntimeWarning,
    # "floating point number truncated to an integer". The same values here,
    # and the same message on stderr. CPython shows a warning once per calling
    # line; the interpreter cannot see the caller, so this shows it once per
    # function per session.
    if name not in _TRUNCATED:
        vals = _flat(_arg(n)).tolist() if _is_arraylike(n) else [n]
        for v in vals:
            try:
                v = float(v)
            except TypeError:
                continue
            if v == v and v != _INF and v != -_INF and v != int(v):
                _TRUNCATED.add(name)
                warn('floating point number truncated to an integer')
                break
    return _b(name, n, x)


def _multi(name, *args):
    scalar = not any([_is_arraylike(x) for x in args])
    arrs = [_arg(x) if _is_arraylike(x) else _arg([x]) for x in args]
    shape = _shape(arrs[0])
    if len(arrs) == 2:
        a, b = arrs
        if not scalar:
            if not _is_arraylike(args[0]):
                a = _expand(a, _shape(b))
            elif not _is_arraylike(args[1]):
                b = _expand(b, _shape(a))
        a, b, shape = _broadcast(a, b)
        arrs = [a, b]
    rs = _sp(name, *[_flat(a) for a in arrs])
    return tuple([_out(r, shape, scalar) for r in rs])


# ------------------------------------------------------------------ errors

def erf(z):
    return _u('erf', z)


def erfc(x):
    return _u('erfc', x)


def erfcx(x):
    return _u('erfcx', x)


def erfi(z):
    return _u('erfi', z)


def dawsn(x):
    return _u('dawsn', x)


def wofz(z):
    return _u('wofz', z)


def erfinv(y):
    return _u('erfinv', y)


def erfcinv(y):
    return _u('erfcinv', y)


# ------------------------------------------------------------------- gamma

def gamma(z):
    return _u('gamma', z)


def gammaln(x):
    return _u('gammaln', x)


def loggamma(z):
    return _u('loggamma', z)


def rgamma(z):
    return _u('rgamma', z)


def psi(z):
    return _u('psi', z)


digamma = psi


def gammainc(a, x):
    return _b('gammainc', a, x)


def gammaincc(a, x):
    return _b('gammaincc', a, x)


def beta(a, b):
    return _b('beta', a, b)


def betaln(a, b):
    return _b('betaln', a, b)


def binom(n, k):
    return _b('binom', n, k)


def factorial(n, exact=False):
    if exact:
        if _is_arraylike(n):
            return np.array([factorial(int(v), exact=True) for v in asfloat(n).flatten()])
        if n != int(n):
            raise ValueError('`exact=True` only supports integers.')
        n = int(n)
        return 0 if n < 0 else math.factorial(n)
    if _is_arraylike(n):
        a = asfloat(n)
        g = gamma(a + 1)
        return np.where(a >= 0, g, 0.0)
    if n != n:
        return _NAN
    return 0.0 if n < 0 else gamma(n + 1.0)


def comb(N, k, *, exact=False, repetition=False):
    if repetition:
        if exact:
            if k == 0 and int(N) == N and N >= 0:
                return 1
            return comb(N + k - 1, k, exact=True)
        if _is_arraylike(N) or _is_arraylike(k):
            Na, ka = asfloat(N), asfloat(k)
            Na, ka, _ = _broadcast(Na, ka) if (_is_arraylike(N) and _is_arraylike(k)) else                 ((_expand(Na, _shape(ka)), ka, 0) if _is_arraylike(k) else (Na, _expand(ka, _shape(Na)), 0))
            return np.where((ka == 0) & (Na >= 0), 1.0, binom(Na + ka - 1, ka))
        if k == 0 and N >= 0:
            return 1.0
        return binom(N + k - 1, k)
    if exact:
        if _is_arraylike(N) or _is_arraylike(k):
            raise NotImplementedError('comb: exact=True takes integers, not arrays')
        if int(N) != N or int(k) != k:
            raise ValueError('Non-integer `N` and `k` with `exact=True` is not supported.')
        N, k = int(N), int(k)
        if k > N or N < 0 or k < 0:
            return 0
        return math.comb(N, k) if hasattr(math, 'comb') else _icomb(N, k)
    if _is_arraylike(N) or _is_arraylike(k):
        Na, ka = asfloat(N), asfloat(k)
        vals = binom(N, k)
        return np.where((ka <= Na) & (Na >= 0) & (ka >= 0), vals, 0.0)
    if k <= N and N >= 0 and k >= 0:
        return binom(N, k)
    return 0.0


def _icomb(N, k):
    k = min(k, N - k)
    r = 1
    for i in range(k):
        r = r * (N - i) // (i + 1)
    return r


# ----------------------------------------------------------------- Bessel

def j0(x):
    return _u('j0', x)


def j1(x):
    return _u('j1', x)


def y0(x):
    return _u('y0', x)


def y1(x):
    return _u('y1', x)


def i0(x):
    return _u('i0', x)


def i0e(x):
    return _u('i0e', x)


def i1(x):
    return _u('i1', x)


def i1e(x):
    return _u('i1e', x)


def k0(x):
    return _u('k0', x)


def k0e(x):
    return _u('k0e', x)


def k1(x):
    return _u('k1', x)


def k1e(x):
    return _u('k1e', x)


def jv(v, z):
    return _b('jv', v, z)


jn = jv


def yv(v, z):
    return _b('yv', v, z)


def iv(v, z):
    return _b('iv', v, z)


def kv(v, z):
    return _b('kv', v, z)


def jve(v, z):
    return _b('jve', v, z)


def yve(v, z):
    return _b('yve', v, z)


def ive(v, z):
    return _b('ive', v, z)


def kve(v, z):
    return _b('kve', v, z)


def hankel1(v, z):
    return _b('hankel1', v, z)


def hankel2(v, z):
    return _b('hankel2', v, z)


def hankel1e(v, z):
    return _b('hankel1e', v, z)


def hankel2e(v, z):
    return _b('hankel2e', v, z)


def yn(n, x):
    return _intorder('yn', n, x)


def kn(n, x):
    return _intorder('kn', n, x)


def struve(v, x):
    return _b('struve', v, x)


def modstruve(v, x):
    return _b('modstruve', v, x)


# Derivatives of the Bessel functions: scipy's _basic.py, as it computes them
# (AMS 55, 9.1.31 and 9.6.29: a binomial sum of the function at orders v - n,
# v - n + 2, ..., v + n, over 2**n).
def _deriv_order(n):
    # scipy's _nonneg_int_or_fail(n, 'n'): an integer (True counts as 1), not
    # negative; a float is refused even when whole
    if isinstance(n, bool):
        return int(n)
    if not isinstance(n, int):
        raise TypeError('n must be a non-negative integer')
    if n < 0:
        raise ValueError('n must be a non-negative integer')
    return n


def _bessel_diff_formula(v, z, n, L, phase):
    # numpy multiplies a float into a complex array by promoting the float to
    # complex, so (-2.0)(-inf+0j) is inf+nanj; ulab multiplies the parts, which
    # gives inf-0j. With a complex result, the float coefficients are made
    # complex here, so the arithmetic is numpy's (yvp at z = 0j).
    if isinstance(v, (list, tuple)):
        v = np.array(v)
    p = 1.0
    s = L(v - n, z)
    cx = _any_complex(s)
    for i in range(1, n + 1):
        p = phase * (p * (n - i + 1)) / i   # = choose(k, i)
        s = s + (complex(p, 0.0) if cx else p) * L(v - n + i * 2, z)
    return s / (complex(2.0 ** n, 0.0) if cx else 2.0 ** n)


def jvp(v, z, n=1):
    n = _deriv_order(n)
    return jv(v, z) if n == 0 else _bessel_diff_formula(v, z, n, jv, -1)


def yvp(v, z, n=1):
    n = _deriv_order(n)
    return yv(v, z) if n == 0 else _bessel_diff_formula(v, z, n, yv, -1)


def kvp(v, z, n=1):
    n = _deriv_order(n)
    if n == 0:
        return kv(v, z)
    s = _bessel_diff_formula(v, z, n, kv, 1)
    return (complex((-1) ** n, 0.0) if _any_complex(s) else (-1) ** n) * s


def ivp(v, z, n=1):
    n = _deriv_order(n)
    return iv(v, z) if n == 0 else _bessel_diff_formula(v, z, n, iv, 1)


# Spherical Bessel functions (xsf's sph_bessel.h), or with derivative=True
# their derivatives. The order is an integer (a float order is truncated, as
# scipy's cast does); a negative real argument is reflected as scipy reflects
# it (DLMF 10.47(v)); see py_special.cpp.
def spherical_jn(n, z, derivative=False):
    return _b('spherical_jn_d' if derivative else 'spherical_jn', n, z)


def spherical_yn(n, z, derivative=False):
    return _b('spherical_yn_d' if derivative else 'spherical_yn', n, z)


def spherical_in(n, z, derivative=False):
    return _b('spherical_in_d' if derivative else 'spherical_in', n, z)


def spherical_kn(n, z, derivative=False):
    return _b('spherical_kn_d' if derivative else 'spherical_kn', n, z)


# --------------------------------------------------------------- Legendre

def _all_int(n):
    if isinstance(n, (bool, int)):
        return True
    if isinstance(n, (list, tuple)):
        return all([_all_int(v) for v in n])
    if is_array(n):
        return n.dtype not in (np.float, np.complex)
    return False


def _any_complex(x):
    if isinstance(x, complex):
        return True
    if isinstance(x, (list, tuple)):
        return any([_any_complex(v) for v in x])
    if is_array(x):
        return x.dtype == np.complex
    return False


def eval_legendre(n, x):
    # scipy's loops: an integer degree with a real argument by the recurrence
    # (orthogonal_eval.pxd, eval_legendre_l); a float degree, or a complex
    # argument, through hyp2f1. The two can differ in the last digit, so the
    # choice follows the type of n as scipy's does: 3 and 3.0 are different.
    if _all_int(n) and not _any_complex(x):
        return _b('eval_legendre_l', n, x)
    return _b('eval_legendre_d', n, x)


def _t3(name, a, b, c):
    args = (a, b, c)
    scalar = not any([_is_arraylike(x) for x in args])
    arrs = [_arg(x) if _is_arraylike(x) else _arg([x]) for x in args]
    p, q, shape = _broadcast(arrs[0], arrs[1])
    p, r, shape = _broadcast(p, arrs[2])
    q, r, shape = _broadcast(q, r)
    return _out(_sp(name, _flat(p), _flat(q), _flat(r)), shape, scalar)


def lpmv(m, v, x):
    # the associated Legendre function P_v^m(x) (specfun's lpmv, through
    # xsf::pmv): m a whole number (otherwise nan), v any real degree
    return _t3('lpmv', m, v, x)


# ----------------------------------------------------------------- Kelvin

def ber(x):
    return _u('ber', x)


def bei(x):
    return _u('bei', x)


def ker(x):
    return _u('ker', x)


def kei(x):
    return _u('kei', x)


def berp(x):
    return _u('berp', x)


def beip(x):
    return _u('beip', x)


def kerp(x):
    return _u('kerp', x)


def keip(x):
    return _u('keip', x)


def kelvin(x):
    # (Be, Ke, Bep, Kep): Be = ber + i bei, Ke = ker + i kei, and their
    # derivatives
    return _multi('kelvin', x)


# --------------------------------------------------------------- elliptic

def ellipk(m):
    return _u('ellipk', m)


def ellipkm1(p):
    return _u('ellipkm1', p)


def ellipe(m):
    return _u('ellipe', m)


def ellipkinc(phi, m):
    return _b('ellipkinc', phi, m)


def ellipeinc(phi, m):
    return _b('ellipeinc', phi, m)


def ellipj(u, m):
    return _multi('ellipj', u, m)


# -------------------------------------------------- exponential integrals

def exp1(z):
    return _u('exp1', z)


def expi(x):
    return _u('expi', x)


def expn(n, x):
    return _intorder('expn', n, x)


def sici(x):
    return _multi('sici', x)


def shichi(x):
    return _multi('shichi', x)


def fresnel(z):
    return _multi('fresnel', z)


# ------------------------------------------------------------- logistic

def expit(x):
    if _is_arraylike(x):
        a = asfloat(x)
        return np.where(a >= 0, 1.0 / (1.0 + np.exp(-np.abs(a))),
                        np.exp(-np.abs(a)) / (1.0 + np.exp(-np.abs(a))))
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def logit(x):
    if _is_arraylike(x):
        a = asfloat(x)
        return np.log(a / (1.0 - a))
    if x == 0:
        return -_INF
    if x == 1:
        return _INF
    if x < 0 or x > 1 or x != x:
        return _NAN
    return math.log(x / (1.0 - x))


def logsumexp(a, axis=None, b=None, keepdims=False, return_sign=False):
    if b is not None:
        raise NotImplementedError('logsumexp: b= is not supported')
    if return_sign:
        raise NotImplementedError('logsumexp: return_sign= is not supported')
    a = asfloat(a)
    amax = np.max(a, axis=axis, keepdims=True) if axis is not None else np.max(a)
    if axis is None:
        if amax == -_INF or amax != amax or amax == _INF:
            m = 0.0 if amax == -_INF else amax
            out = math.log(float(np.sum(np.exp(a - m)))) + m
            return out
        out = math.log(float(np.sum(np.exp(a - amax)))) + amax
        return out
    s = np.sum(np.exp(a - amax), axis=axis, keepdims=True)
    out = np.log(s) + amax
    if not keepdims:
        out = np.squeeze(out, axis=axis)
    return out


def softmax(x, axis=None):
    x = asfloat(x)
    if axis is None:
        e = np.exp(x - np.max(x))
        return e / np.sum(e)
    e = np.exp(x - np.max(x, axis=axis, keepdims=True))
    return e / np.sum(e, axis=axis, keepdims=True)


# ------------------------------------------------------------ quadrature

def roots_legendre(n, mu=False):
    # Gauss-Legendre nodes and weights: Golub-Welsch, then each node polished
    # by Newton on the three-term recurrence (as scipy refines its nodes)
    m = int(n)
    if n < 1 or n != m:
        raise ValueError('n must be a positive integer.')
    J = np.zeros((m, m))
    for k in range(1, m):
        b = k / math.sqrt(4.0 * k * k - 1.0)
        J[k - 1, k] = b
        J[k, k - 1] = b
    x = sorted([float(v) for v in np.linalg.eigvalsh(J).tolist()])
    xs, ws = [], []
    for x0 in x:
        for _ in range(3):
            p0, p1 = 1.0, x0
            for k in range(2, m + 1):
                p0, p1 = p1, ((2 * k - 1) * x0 * p1 - (k - 1) * p0) / k
            if m == 1:
                p0, p1 = 1.0, x0
            dp = m * (x0 * p1 - p0) / (x0 * x0 - 1.0)
            x0 = x0 - p1 / dp
        p0, p1 = 1.0, x0
        for k in range(2, m + 1):
            p0, p1 = p1, ((2 * k - 1) * x0 * p1 - (k - 1) * p0) / k
        if m == 1:
            p0, p1 = 1.0, x0
        dp = m * (x0 * p1 - p0) / (x0 * x0 - 1.0)
        xs.append(x0)
        ws.append(2.0 / ((1.0 - x0 * x0) * dp * dp))
    # symmetric, as the exact nodes are
    for i in range(m // 2):
        a = 0.5 * (xs[m - 1 - i] - xs[i])
        xs[i], xs[m - 1 - i] = -a, a
        w = 0.5 * (ws[i] + ws[m - 1 - i])
        ws[i] = ws[m - 1 - i] = w
    if m % 2:
        xs[m // 2] = 0.0
    if mu:
        return np.array(xs), np.array(ws), 2.0
    return np.array(xs), np.array(ws)
