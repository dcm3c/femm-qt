# SPDX-License-Identifier: BSD-3-Clause AND MIT
# Adapted from SciPy 1.18.1 (scipy/optimize/_optimize.py, _minimize.py,
# _linesearch.py), Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy
# Developers; see LICENSE.txt in this directory. femm-qt's changes:
# Copyright (C) 2026 David Meeker and contributors, MIT.
#
# The scalar minimizers (Brent, bounded, golden) are scipy's as written. BFGS
# and CG are scipy's loops with scipy's line_search_wolfe2; scipy tries its
# MINPACK-2 line search (wolfe1) first, so the iterates can differ in detail
# while the minimum agrees to the tolerance.

import math
import numpy as np
from scipy._lib import OptimizeResult, warn, is_array, asfloat
from scipy.optimize import (_status_message, _minimize_neldermead, _callback_halts,
                            Bounds, _bounds_arrays)

_epsilon = 1.4901161193847656e-08
_INF = float('inf')


class BracketError(RuntimeError):
    pass


class _LineSearchError(RuntimeError):
    pass


def _print_success_message_or_warn(warnflag, message):
    if not warnflag:
        print(message)
    else:
        warn(message, 'OptimizeWarning')


# ------------------------------------------------------------- scalars

def bracket(func, xa=0.0, xb=1.0, args=(), grow_limit=110.0, maxiter=1000):
    _gold = 1.618034
    _verysmall_num = 1e-21
    xa, xb = float(xa), float(xb)
    fa = func(*(xa,) + args)
    fb = func(*(xb,) + args)
    if fa < fb:
        xa, xb = xb, xa
        fa, fb = fb, fa
    xc = xb + _gold * (xb - xa)
    fc = func(*(xc,) + args)
    funcalls = 3
    iter = 0
    while fc < fb:
        tmp1 = (xb - xa) * (fb - fc)
        tmp2 = (xb - xc) * (fb - fa)
        val = tmp2 - tmp1
        if abs(val) < _verysmall_num:
            denom = 2.0 * _verysmall_num
        else:
            denom = 2.0 * val
        w = xb - ((xb - xc) * tmp2 - (xb - xa) * tmp1) / denom
        wlim = xb + grow_limit * (xc - xb)
        if iter > maxiter:
            raise RuntimeError('No valid bracket was found before the iteration limit was '
                               'reached. Consider trying different initial points or '
                               'increasing `maxiter`.')
        iter += 1
        if (w - xc) * (xb - w) > 0.0:
            fw = func(*(w,) + args)
            funcalls += 1
            if fw < fc:
                xa = xb
                xb = w
                fa = fb
                fb = fw
                break
            elif fw > fb:
                xc = w
                fc = fw
                break
            w = xc + _gold * (xc - xb)
            fw = func(*(w,) + args)
            funcalls += 1
        elif (w - wlim) * (wlim - xc) >= 0.0:
            w = wlim
            fw = func(*(w,) + args)
            funcalls += 1
        elif (w - wlim) * (xc - w) > 0.0:
            fw = func(*(w,) + args)
            funcalls += 1
            if fw < fc:
                xb = xc
                xc = w
                w = xc + _gold * (xc - xb)
                fb = fc
                fc = fw
                fw = func(*(w,) + args)
                funcalls += 1
        else:
            w = xc + _gold * (xc - xb)
            fw = func(*(w,) + args)
            funcalls += 1
        xa = xb
        xb = xc
        xc = w
        fa = fb
        fb = fc
        fc = fw
    cond1 = (fb < fc and fb <= fa) or (fb < fa and fb <= fc)
    cond2 = (xa < xb < xc) or (xc < xb < xa)
    cond3 = all([math.isfinite(v) for v in (xa, xb, xc)])
    if not (cond1 and cond2 and cond3):
        e = BracketError('The algorithm terminated without finding a valid bracket. '
                         'Consider trying different initial points.')
        e.data = (xa, xb, xc, fa, fb, fc, funcalls)
        raise e
    return xa, xb, xc, fa, fb, fc, funcalls


def _bracket_info(func, brack, args):
    if brack is None:
        return bracket(func, args=args)
    if len(brack) == 2:
        return bracket(func, xa=brack[0], xb=brack[1], args=args)
    if len(brack) == 3:
        xa, xb, xc = brack
        if xa > xc:
            xc, xa = xa, xc
        if not (xa < xb and xb < xc):
            raise ValueError('Bracketing values (xa, xb, xc) do not fulfill this requirement: '
                             '(xa < xb) and (xb < xc)')
        fa = func(*(xa,) + args)
        fb = func(*(xb,) + args)
        fc = func(*(xc,) + args)
        if not (fb < fa and fb < fc):
            raise ValueError('Bracketing values (xa, xb, xc) do not fulfill this requirement: '
                             '(f(xb) < f(xa)) and (f(xb) < f(xc))')
        return xa, xb, xc, fa, fb, fc, 3
    raise ValueError('Bracketing interval must be length 2 or 3 sequence.')


def _minimize_scalar_brent(func, brack=None, args=(), xtol=1.48e-08, maxiter=500, disp=0,
                           **unknown_options):
    tol = xtol
    if tol < 0:
        raise ValueError('tolerance should be >= 0, got %r' % tol)
    xa, xb, xc, fa, fb, fc, funcalls = _bracket_info(func, brack, args)
    _mintol = 1e-11
    _cg = 0.381966
    x = w = v = xb
    fw = fv = fx = fb
    if xa < xc:
        a, b = xa, xc
    else:
        a, b = xc, xa
    deltax = 0.0
    rat = 0.0
    it = 0
    while it < maxiter:
        tol1 = tol * abs(x) + _mintol
        tol2 = 2.0 * tol1
        xmid = 0.5 * (a + b)
        if abs(x - xmid) < tol2 - 0.5 * (b - a):
            break
        if abs(deltax) <= tol1:
            deltax = a - x if x >= xmid else b - x
            rat = _cg * deltax
        else:
            tmp1 = (x - w) * (fx - fv)
            tmp2 = (x - v) * (fx - fw)
            p = (x - v) * tmp2 - (x - w) * tmp1
            tmp2 = 2.0 * (tmp2 - tmp1)
            if tmp2 > 0.0:
                p = -p
            tmp2 = abs(tmp2)
            dx_temp = deltax
            deltax = rat
            if p > tmp2 * (a - x) and p < tmp2 * (b - x) and abs(p) < abs(0.5 * tmp2 * dx_temp):
                rat = p * 1.0 / tmp2
                u = x + rat
                if u - a < tol2 or b - u < tol2:
                    rat = tol1 if xmid - x >= 0 else -tol1
            else:
                deltax = a - x if x >= xmid else b - x
                rat = _cg * deltax
        if abs(rat) < tol1:
            u = x + tol1 if rat >= 0 else x - tol1
        else:
            u = x + rat
        fu = func(*(u,) + args)
        funcalls += 1
        if fu > fx:
            if u < x:
                a = u
            else:
                b = u
            if fu <= fw or w == x:
                v = w
                w = u
                fv = fw
                fw = fu
            elif fu <= fv or v == x or v == w:
                v = u
                fv = fu
        else:
            if u >= x:
                a = x
            else:
                b = x
            v = w
            w = x
            x = u
            fv = fw
            fw = fx
            fx = fu
        it += 1
    success = it < maxiter and not (x != x or fx != fx)
    if success:
        message = ('\nOptimization terminated successfully;\nThe returned value satisfies the '
                   'termination criteria\n(using xtol = %s )' % xtol)
    else:
        message = '\nMaximum number of iterations exceeded'
        if x != x or fx != fx:
            message = _status_message['nan']
    if disp:
        _print_success_message_or_warn(not success, message)
    return OptimizeResult(fun=fx, x=x, nit=it, nfev=funcalls, success=success, message=message)


def _minimize_scalar_golden(func, brack=None, args=(), xtol=_epsilon, maxiter=5000, disp=0,
                            **unknown_options):
    tol = xtol
    xa, xb, xc, fa, fb, fc, funcalls = _bracket_info(func, brack, args)
    _gR = 0.61803399
    _gC = 1.0 - _gR
    x3 = xc
    x0 = xa
    if abs(xc - xb) > abs(xb - xa):
        x1 = xb
        x2 = xb + _gC * (xc - xb)
    else:
        x2 = xb
        x1 = xb - _gC * (xb - xa)
    f1 = func(*(x1,) + args)
    f2 = func(*(x2,) + args)
    funcalls += 2
    nit = 0
    for i in range(maxiter):
        if abs(x3 - x0) <= tol * (abs(x1) + abs(x2)):
            break
        if f2 < f1:
            x0 = x1
            x1 = x2
            x2 = _gR * x1 + _gC * x3
            f1 = f2
            f2 = func(*(x2,) + args)
        else:
            x3 = x2
            x2 = x1
            x1 = _gR * x2 + _gC * x0
            f2 = f1
            f1 = func(*(x1,) + args)
        funcalls += 1
        nit += 1
    if f1 < f2:
        xmin, fval = x1, f1
    else:
        xmin, fval = x2, f2
    success = nit < maxiter and not (fval != fval or xmin != xmin)
    if success:
        message = ('\nOptimization terminated successfully;\nThe returned value satisfies the '
                   'termination criteria\n(using xtol = %s )' % xtol)
    else:
        message = '\nMaximum number of iterations exceeded'
        if xmin != xmin or fval != fval:
            message = _status_message['nan']
    if disp:
        _print_success_message_or_warn(not success, message)
    return OptimizeResult(fun=fval, nfev=funcalls, x=xmin, nit=nit, success=success,
                          message=message)


def _minimize_scalar_bounded(func, bounds, args=(), xatol=1e-05, maxiter=500, disp=0,
                             **unknown_options):
    maxfun = maxiter
    if len(bounds) != 2:
        raise ValueError('bounds must have two elements.')
    x1, x2 = bounds
    if not (math.isfinite(x1) and math.isfinite(x2)):
        raise ValueError('Optimization bounds must be finite scalars.')
    if x1 > x2:
        raise ValueError('The lower bound exceeds the upper bound.')
    flag = 0
    sqrt_eps = math.sqrt(2.2e-16)
    golden_mean = 0.5 * (3.0 - math.sqrt(5.0))
    a, b = x1, x2
    fulc = a + golden_mean * (b - a)
    nfc, xf = fulc, fulc
    rat = e = 0.0
    x = xf
    fx = func(x, *args)
    num = 1
    fu = _INF
    ffulc = fnfc = fx
    xm = 0.5 * (a + b)
    tol1 = sqrt_eps * abs(xf) + xatol / 3.0
    tol2 = 2.0 * tol1
    while abs(xf - xm) > tol2 - 0.5 * (b - a):
        golden = 1
        if abs(e) > tol1:
            golden = 0
            r = (xf - nfc) * (fx - ffulc)
            q = (xf - fulc) * (fx - fnfc)
            p = (xf - fulc) * q - (xf - nfc) * r
            q = 2.0 * (q - r)
            if q > 0.0:
                p = -p
            q = abs(q)
            r = e
            e = rat
            if abs(p) < abs(0.5 * q * r) and p > q * (a - xf) and p < q * (b - xf):
                rat = (p + 0.0) / q
                x = xf + rat
                if x - a < tol2 or b - x < tol2:
                    d = xm - xf
                    si = (1.0 if d > 0 else (-1.0 if d < 0 else 0.0)) + (1 if d == 0 else 0)
                    rat = tol1 * si
            else:
                golden = 1
        if golden:
            e = a - xf if xf >= xm else b - xf
            rat = golden_mean * e
        si = (1.0 if rat > 0 else (-1.0 if rat < 0 else 0.0)) + (1 if rat == 0 else 0)
        x = xf + si * max(abs(rat), tol1)
        fu = func(x, *args)
        num += 1
        if fu <= fx:
            if x >= xf:
                a = xf
            else:
                b = xf
            fulc, ffulc = nfc, fnfc
            nfc, fnfc = xf, fx
            xf, fx = x, fu
        else:
            if x < xf:
                a = x
            else:
                b = x
            if fu <= fnfc or nfc == xf:
                fulc, ffulc = nfc, fnfc
                nfc, fnfc = x, fu
            elif fu <= ffulc or fulc == xf or fulc == nfc:
                fulc, ffulc = x, fu
        xm = 0.5 * (a + b)
        tol1 = sqrt_eps * abs(xf) + xatol / 3.0
        tol2 = 2.0 * tol1
        if num >= maxfun:
            flag = 1
            break
    if xf != xf or fx != fx or fu != fu:
        flag = 2
    fval = fx
    if disp > 0:
        if flag == 0:
            if disp > 1:
                print('\nOptimization terminated successfully;\nThe returned value satisfies '
                      'the termination criteria\n(using xtol = ', xatol, ')')
        else:
            _print_success_message_or_warn(flag, '\nMaximum number of function evaluations '
                                           'exceeded --- increase maxfun argument.\n'
                                           if flag == 1 else '\n' + _status_message['nan'])
    msg = {0: 'Solution found.', 1: 'Maximum number of function calls reached.',
           2: _status_message['nan']}.get(flag, '')
    return OptimizeResult(fun=fval, status=flag, success=flag == 0, message=msg, x=xf,
                          nfev=num, nit=num)


def brent(func, args=(), brack=None, tol=1.48e-08, full_output=0, maxiter=500):
    res = _minimize_scalar_brent(func, brack, args, xtol=tol, maxiter=maxiter)
    if full_output:
        return res['x'], res['fun'], res['nit'], res['nfev']
    return res['x']


def golden(func, args=(), brack=None, tol=_epsilon, full_output=0, maxiter=5000):
    res = _minimize_scalar_golden(func, brack, args, xtol=tol, maxiter=maxiter)
    if full_output:
        return res['x'], res['fun'], res['nfev']
    return res['x']


def fminbound(func, x1, x2, args=(), xtol=1e-05, maxfun=500, full_output=0, disp=1):
    if not isinstance(args, tuple):
        args = (args,)
    res = _minimize_scalar_bounded(func, (x1, x2), args, xatol=xtol, maxiter=maxfun, disp=disp)
    if full_output:
        return res['x'], res['fun'], res['status'], res['nfev']
    return res['x']


def _recover_from_bracket_error(solver, fun, brack, args, **options):
    try:
        return solver(fun, brack, args, **options)
    except BracketError as e:
        xa, xb, xc, fa, fb, fc, funcalls = e.data
        xs, fs = [xa, xb, xc], [fa, fb, fc]
        if any([v != v for v in xs + fs]):
            x, f = float('nan'), float('nan')
        else:
            imin = fs.index(min(fs))
            x, f = xs[imin], fs[imin]
        return OptimizeResult(fun=f, nfev=funcalls, x=x, nit=0, success=False, message=str(e))


def minimize_scalar(fun, bracket=None, bounds=None, args=(), method=None, tol=None,
                    options=None):
    if not isinstance(args, tuple):
        args = (args,)
    if callable(method):
        raise NotImplementedError('minimize_scalar: a custom method is not supported')
    meth = ('brent' if bounds is None else 'bounded') if method is None else method.lower()
    options = {} if options is None else dict(options)
    if bounds is not None and meth in ('brent', 'golden'):
        raise ValueError("Use of `bounds` is incompatible with 'method=%s'." % method)
    if tol is not None:
        if meth == 'bounded' and 'xatol' not in options:
            warn("Method 'bounded' does not support relative tolerance in x; defaulting to "
                 "absolute tolerance.")
            options['xatol'] = tol
        else:
            options.setdefault('xtol', tol)
    disp = options.get('disp')
    if isinstance(disp, bool):
        options['disp'] = 2 * int(disp)
    if meth == 'brent':
        res = _recover_from_bracket_error(_minimize_scalar_brent, fun, bracket, args, **options)
    elif meth == 'bounded':
        if bounds is None:
            raise ValueError('The `bounds` parameter is mandatory for method `bounded`.')
        res = _minimize_scalar_bounded(fun, bounds, args, **options)
    elif meth == 'golden':
        res = _recover_from_bracket_error(_minimize_scalar_golden, fun, bracket, args, **options)
    else:
        raise ValueError('Unknown solver %s' % method)
    return res


# --------------------------------------------------- gradients and BFGS

def _fd_grad(f, x, f0, eps):
    # scipy's approx_derivative, '2-point' with an absolute step: the step
    # as represented (x + h) - x
    g = np.zeros(len(x))
    for i in range(len(x)):
        h = eps
        xh = x.copy()
        xh[i] = x[i] + h
        dx = xh[i] - x[i]
        if dx == 0:
            dx = h
            xh[i] = x[i] + dx
        g[i] = (f(xh) - f0) / dx
    return g


class _ScalarFunction:
    def __init__(self, fun, x0, jac, args, eps):
        self.nfev = 0
        self.ngev = 0
        self._fun = fun
        self._args = args
        self._eps = eps
        self._jac = jac
        self._last_x = None
        self._last_f = None
        self._last_g = None

    def _call(self, x):
        self.nfev += 1
        if self._jac is True:
            f, g = self._fun(x.copy(), *self._args)
            self._last_g = asfloat(g).flatten()
        else:
            f = self._fun(x.copy(), *self._args)
        if is_array(f) or isinstance(f, (list, tuple)):
            if np.size(f) != 1:
                raise ValueError('The user-provided objective function must return a scalar value.')
            f = float(asfloat(f).flatten()[0])
        return float(f)

    def fun(self, x):
        if self._last_x is not None and np.array_equal(self._last_x, x):
            return self._last_f
        self._last_g = None
        f = self._call(x)
        self._last_x = x.copy()
        self._last_f = f
        return f

    def grad(self, x):
        f = self.fun(x)
        if self._jac is True:
            self.ngev += 1
            return self._last_g
        if callable(self._jac):
            self.ngev += 1
            return asfloat(self._jac(x.copy(), *self._args)).flatten()
        self.ngev += 1
        g = _fd_grad(self._call, x, f, self._eps)
        return g


def _vecnorm(x, ord=2):
    if ord == _INF:
        return float(np.max(np.abs(x)))
    if ord == -_INF:
        return float(np.min(np.abs(x)))
    return float(np.sum(np.abs(x) ** ord)) ** (1.0 / ord)


def _cubicmin(a, fa, fpa, b, fb, c, fc):
    try:
        C = fpa
        db = b - a
        dc = c - a
        denom = (db * dc) ** 2 * (db - dc)
        A = dc ** 2 * (fb - fa - C * db) - db ** 2 * (fc - fa - C * dc)
        B = -dc ** 3 * (fb - fa - C * db) + db ** 3 * (fc - fa - C * dc)
        A /= denom
        B /= denom
        radical = B * B - 3 * A * C
        if radical < 0:
            return None
        xmin = a + (-B + math.sqrt(radical)) / (3 * A)
    except (ZeroDivisionError, OverflowError, ValueError):
        return None
    if not math.isfinite(xmin):
        return None
    return xmin


def _quadmin(a, fa, fpa, b, fb):
    try:
        D = fa
        C = fpa
        db = b - a * 1.0
        B = (fb - D - C * db) / (db * db)
        xmin = a - C / (2.0 * B)
    except (ZeroDivisionError, OverflowError, ValueError):
        return None
    if not math.isfinite(xmin):
        return None
    return xmin


def _zoom(a_lo, a_hi, phi_lo, phi_hi, derphi_lo, phi, derphi, phi0, derphi0, c1, c2,
          extra_condition):
    maxiter = 10
    i = 0
    delta1 = 0.2
    delta2 = 0.1
    phi_rec = phi0
    a_rec = 0
    a_j = None
    while True:
        dalpha = a_hi - a_lo
        if dalpha < 0:
            a, b = a_hi, a_lo
        else:
            a, b = a_lo, a_hi
        cchk = 0.0
        if i > 0:
            cchk = delta1 * dalpha
            a_j = _cubicmin(a_lo, phi_lo, derphi_lo, a_hi, phi_hi, a_rec, phi_rec)
        if i == 0 or a_j is None or a_j > b - cchk or a_j < a + cchk:
            qchk = delta2 * dalpha
            a_j = _quadmin(a_lo, phi_lo, derphi_lo, a_hi, phi_hi)
            if a_j is None or a_j > b - qchk or a_j < a + qchk:
                a_j = a_lo + 0.5 * dalpha
        phi_aj = phi(a_j)
        if phi_aj > phi0 + c1 * a_j * derphi0 or phi_aj >= phi_lo:
            phi_rec = phi_hi
            a_rec = a_hi
            a_hi = a_j
            phi_hi = phi_aj
        else:
            derphi_aj = derphi(a_j)
            if abs(derphi_aj) <= -c2 * derphi0 and extra_condition(a_j, phi_aj):
                return a_j, phi_aj, derphi_aj
            if derphi_aj * (a_hi - a_lo) >= 0:
                phi_rec = phi_hi
                a_rec = a_hi
                a_hi = a_lo
                phi_hi = phi_lo
            else:
                phi_rec = phi_lo
                a_rec = a_lo
            a_lo = a_j
            phi_lo = phi_aj
            derphi_lo = derphi_aj
        i += 1
        if i > maxiter:
            return None, None, None


def scalar_search_wolfe2(phi, derphi, phi0=None, old_phi0=None, derphi0=None, c1=0.0001,
                         c2=0.9, amax=None, extra_condition=None, maxiter=10):
    if not 0 < c1 < c2 < 1:
        raise ValueError("'c1' and 'c2' do not satisfy'0 < c1 < c2 < 1'.")
    if phi0 is None:
        phi0 = phi(0.0)
    if derphi0 is None:
        derphi0 = derphi(0.0)
    alpha0 = 0
    if old_phi0 is not None and derphi0 != 0:
        alpha1 = min(1.0, 1.01 * 2 * (phi0 - old_phi0) / derphi0)
    else:
        alpha1 = 1.0
    if alpha1 < 0:
        alpha1 = 1.0
    if amax is not None:
        alpha1 = min(alpha1, amax)
    phi_a1 = phi(alpha1)
    phi_a0 = phi0
    derphi_a0 = derphi0
    if extra_condition is None:
        extra_condition = lambda alpha, phi: True
    for i in range(maxiter):
        if alpha1 == 0 or (amax is not None and alpha0 > amax):
            return None, phi0, old_phi0, None
        if phi_a1 > phi0 + c1 * alpha1 * derphi0 or (phi_a1 >= phi_a0 and i > 0):
            alpha_star, phi_star, derphi_star = _zoom(alpha0, alpha1, phi_a0, phi_a1, derphi_a0,
                                                      phi, derphi, phi0, derphi0, c1, c2,
                                                      extra_condition)
            return alpha_star, phi_star, phi0, derphi_star
        derphi_a1 = derphi(alpha1)
        if abs(derphi_a1) <= -c2 * derphi0:
            if extra_condition(alpha1, phi_a1):
                return alpha1, phi_a1, phi0, derphi_a1
        if derphi_a1 >= 0:
            alpha_star, phi_star, derphi_star = _zoom(alpha1, alpha0, phi_a1, phi_a0, derphi_a1,
                                                      phi, derphi, phi0, derphi0, c1, c2,
                                                      extra_condition)
            return alpha_star, phi_star, phi0, derphi_star
        alpha2 = 2 * alpha1
        if amax is not None:
            alpha2 = min(alpha2, amax)
        alpha0 = alpha1
        alpha1 = alpha2
        phi_a0 = phi_a1
        phi_a1 = phi(alpha1)
        derphi_a0 = derphi_a1
    return alpha1, phi_a1, phi0, None


def line_search(f, myfprime, xk, pk, gfk=None, old_fval=None, old_old_fval=None, args=(),
                c1=0.0001, c2=0.9, amax=None, extra_condition=None, maxiter=10):
    fc = [0]
    gc = [0]
    gval = [None]
    gval_alpha = [None]
    xk = asfloat(xk)
    pk = asfloat(pk)

    def phi(alpha):
        fc[0] += 1
        return f(xk + alpha * pk, *args)

    def derphi(alpha):
        gc[0] += 1
        gval[0] = asfloat(myfprime(xk + alpha * pk, *args))
        gval_alpha[0] = alpha
        return float(np.dot(gval[0], pk))
    if gfk is None:
        gfk = myfprime(xk, *args)
    derphi0 = float(np.dot(asfloat(gfk), pk))
    if extra_condition is not None:
        def extra_condition2(alpha, ph):
            if gval_alpha[0] != alpha:
                derphi(alpha)
            return extra_condition(alpha, xk + alpha * pk, ph, gval[0])
    else:
        extra_condition2 = None
    alpha_star, phi_star, old_fval, derphi_star = scalar_search_wolfe2(
        phi, derphi, old_fval, old_old_fval, derphi0, c1, c2, amax, extra_condition2,
        maxiter=maxiter)
    if derphi_star is None:
        warn('The line search algorithm did not converge', 'LineSearchWarning')
    else:
        derphi_star = gval[0]
    return alpha_star, fc[0], gc[0], phi_star, old_fval, derphi_star


line_search_wolfe2 = line_search


def _line_search_wolfe12(f, fprime, xk, pk, gfk, old_fval, old_old_fval, c1=0.0001, c2=0.9,
                         amax=1e100, extra_condition=None):
    ret = line_search(f, fprime, xk, pk, gfk, old_fval, old_old_fval, c1=c1, c2=c2,
                      amax=amax, extra_condition=extra_condition)
    if ret[0] is None:
        raise _LineSearchError()
    return ret


def _minimize_bfgs(fun, x0, args=(), jac=None, callback=None, gtol=1e-05, norm=_INF,
                   eps=_epsilon, maxiter=None, disp=False, return_all=False,
                   finite_diff_rel_step=None, xrtol=0, c1=0.0001, c2=0.9, hess_inv0=None,
                   **unknown_options):
    x0 = asfloat(x0).flatten() if (is_array(x0) or isinstance(x0, (list, tuple))) else \
        np.array([float(x0)])
    if maxiter is None:
        maxiter = len(x0) * 200
    sf = _ScalarFunction(fun, x0, jac, args, eps)
    f = sf.fun
    myfprime = sf.grad
    old_fval = f(x0)
    gfk = myfprime(x0)
    k = 0
    N = len(x0)
    I = np.eye(N)
    Hk = I if hess_inv0 is None else asfloat(hess_inv0)
    old_old_fval = old_fval + float(np.linalg.norm(gfk)) / 2
    xk = x0
    allvecs = [x0] if return_all else None
    warnflag = 0
    gnorm = _vecnorm(gfk, ord=norm)
    while gnorm > gtol and k < maxiter:
        pk = -np.dot(Hk, gfk)
        try:
            alpha_k, fc, gc, old_fval, old_old_fval, gfkp1 = _line_search_wolfe12(
                f, myfprime, xk, pk, gfk, old_fval, old_old_fval, c1=c1, c2=c2)
        except _LineSearchError:
            warnflag = 2
            break
        sk = alpha_k * pk
        xkp1 = xk + sk
        if return_all:
            allvecs.append(xkp1)
        xk = xkp1
        if gfkp1 is None:
            gfkp1 = myfprime(xkp1)
        yk = gfkp1 - gfk
        gfk = gfkp1
        k += 1
        if callback is not None and _callback_halts(callback, OptimizeResult(x=xk, fun=old_fval)):
            break
        gnorm = _vecnorm(gfk, ord=norm)
        if gnorm <= gtol:
            break
        if alpha_k * _vecnorm(pk) <= xrtol * (xrtol + _vecnorm(xk)):
            break
        if not math.isfinite(old_fval):
            warnflag = 2
            break
        rhok_inv = float(np.dot(yk, sk))
        if rhok_inv == 0.0:
            rhok = 1000.0
            if disp:
                _print_success_message_or_warn(True, 'Divide-by-zero encountered: rhok assumed large')
        else:
            rhok = 1.0 / rhok_inv
        A1 = I - np.outer(sk, yk) * rhok
        A2 = I - np.outer(yk, sk) * rhok
        Hk = np.dot(A1, np.dot(Hk, A2)) + rhok * np.outer(sk, sk)
    fval = old_fval
    if warnflag == 2:
        msg = _status_message['pr_loss']
    elif k >= maxiter:
        warnflag = 1
        msg = _status_message['maxiter']
    elif gnorm != gnorm or fval != fval or np.any(np.isnan(xk)):
        warnflag = 3
        msg = _status_message['nan']
    else:
        msg = _status_message['success']
    if disp:
        _print_success_message_or_warn(warnflag, msg)
        print('         Current function value: %f' % fval)
        print('         Iterations: %d' % k)
        print('         Function evaluations: %d' % sf.nfev)
        print('         Gradient evaluations: %d' % sf.ngev)
    result = OptimizeResult(fun=fval, jac=gfk, hess_inv=Hk, nfev=sf.nfev, njev=sf.ngev,
                            status=warnflag, success=warnflag == 0, message=msg, x=xk, nit=k)
    if return_all:
        result['allvecs'] = allvecs
    return result


def _minimize_cg(fun, x0, args=(), jac=None, callback=None, gtol=1e-05, norm=_INF, eps=_epsilon,
                 maxiter=None, disp=False, return_all=False, finite_diff_rel_step=None, c1=0.0001,
                 c2=0.4, **unknown_options):
    x0 = asfloat(x0).flatten() if (is_array(x0) or isinstance(x0, (list, tuple))) else \
        np.array([float(x0)])
    if maxiter is None:
        maxiter = len(x0) * 200
    sf = _ScalarFunction(fun, x0, jac, args, eps)
    f = sf.fun
    myfprime = sf.grad
    old_fval = f(x0)
    gfk = myfprime(x0)
    k = 0
    xk = x0
    old_old_fval = old_fval + float(np.linalg.norm(gfk)) / 2
    allvecs = [xk] if return_all else None
    warnflag = 0
    pk = -gfk
    gnorm = _vecnorm(gfk, ord=norm)
    sigma_3 = 0.01
    while gnorm > gtol and k < maxiter:
        deltak = float(np.dot(gfk, gfk))
        cached_step = [None]
        state = (xk, pk, gfk)

        def polak_ribiere_powell_step(alpha, gfkp1=None, state=state):
            xk_, pk_, gfk_ = state
            xkp1 = xk_ + alpha * pk_
            if gfkp1 is None:
                gfkp1 = myfprime(xkp1)
            yk = gfkp1 - gfk_
            beta_k = max(0, float(np.dot(yk, gfkp1)) / deltak)
            pkp1 = -gfkp1 + beta_k * pk_
            return [alpha, xkp1, pkp1, gfkp1, _vecnorm(gfkp1, ord=norm)]

        def descent_condition(alpha, xkp1, fp1, gfkp1):
            cached_step[:] = polak_ribiere_powell_step(alpha, gfkp1)
            alpha, xk_, pk_, gfk_, gnorm_ = cached_step
            if gnorm_ <= gtol:
                return True
            return float(np.dot(pk_, gfk_)) <= -sigma_3 * float(np.dot(gfk_, gfk_))
        try:
            alpha_k, fc, gc, old_fval, old_old_fval, gfkp1 = _line_search_wolfe12(
                f, myfprime, xk, pk, gfk, old_fval, old_old_fval, c1=c1, c2=c2,
                extra_condition=descent_condition)
        except _LineSearchError:
            warnflag = 2
            break
        if cached_step[0] is not None and alpha_k == cached_step[0]:
            alpha_k, xk, pk, gfk, gnorm = cached_step
        else:
            alpha_k, xk, pk, gfk, gnorm = polak_ribiere_powell_step(alpha_k, gfkp1)
        if return_all:
            allvecs.append(xk)
        k += 1
        if callback is not None and _callback_halts(callback, OptimizeResult(x=xk, fun=old_fval)):
            break
    fval = old_fval
    if warnflag == 2:
        msg = _status_message['pr_loss']
    elif k >= maxiter:
        warnflag = 1
        msg = _status_message['maxiter']
    elif gnorm != gnorm or fval != fval or np.any(np.isnan(xk)):
        warnflag = 3
        msg = _status_message['nan']
    else:
        msg = _status_message['success']
    if disp:
        _print_success_message_or_warn(warnflag, msg)
        print('         Current function value: %f' % fval)
        print('         Iterations: %d' % k)
        print('         Function evaluations: %d' % sf.nfev)
        print('         Gradient evaluations: %d' % sf.ngev)
    result = OptimizeResult(fun=fval, jac=gfk, nfev=sf.nfev, njev=sf.ngev, status=warnflag,
                            success=warnflag == 0, message=msg, x=xk, nit=k)
    if return_all:
        result['allvecs'] = allvecs
    return result


def fmin_bfgs(f, x0, fprime=None, args=(), gtol=1e-05, norm=_INF, epsilon=_epsilon,
              maxiter=None, full_output=0, disp=1, retall=0, callback=None, xrtol=0,
              c1=0.0001, c2=0.9, hess_inv0=None):
    res = _minimize_bfgs(f, x0, args, fprime, callback=callback, gtol=gtol, norm=norm,
                         eps=epsilon, maxiter=maxiter, disp=disp, return_all=retall,
                         xrtol=xrtol, c1=c1, c2=c2, hess_inv0=hess_inv0)
    if full_output:
        out = (res['x'], res['fun'], res['jac'], res['hess_inv'], res['nfev'], res['njev'],
               res['status'])
        return out + (res['allvecs'],) if retall else out
    return (res['x'], res['allvecs']) if retall else res['x']


def fmin_cg(f, x0, fprime=None, args=(), gtol=1e-05, norm=_INF, epsilon=_epsilon, maxiter=None,
            full_output=0, disp=1, retall=0, callback=None, c1=0.0001, c2=0.4):
    res = _minimize_cg(f, x0, args, fprime, callback=callback, gtol=gtol, norm=norm,
                       eps=epsilon, maxiter=maxiter, disp=disp, return_all=retall, c1=c1, c2=c2)
    if full_output:
        out = (res['x'], res['fun'], res['nfev'], res['njev'], res['status'])
        return out + (res['allvecs'],) if retall else out
    return (res['x'], res['allvecs']) if retall else res['x']


_NOT_BUILT_IN = ('powell', 'newton-cg', 'l-bfgs-b', 'tnc', 'cobyla', 'cobyqa', 'slsqp',
                 'trust-constr', 'dogleg', 'trust-ncg', 'trust-exact', 'trust-krylov')


def minimize(fun, x0, args=(), method=None, jac=None, hess=None, hessp=None, bounds=None,
             constraints=(), tol=None, callback=None, options=None):
    if not isinstance(args, tuple):
        args = (args,)
    if method is None:
        if constraints:
            method = 'SLSQP'
        elif bounds is not None:
            method = 'L-BFGS-B'
        else:
            method = 'BFGS'
    if callable(method):
        raise NotImplementedError('minimize: a custom method is not supported')
    meth = method.lower()
    if meth in _NOT_BUILT_IN:
        raise NotImplementedError(
            "minimize: method '%s' is not built in (it is %s in scipy); the built-in methods "
            "are 'Nelder-Mead' (which takes bounds), 'BFGS' and 'CG'; for the others, use "
            "scipy through pybridge" % (method, 'the default with bounds' if meth == 'l-bfgs-b'
                                        else ('the default with constraints'
                                              if meth == 'slsqp' else 'compiled')))
    if constraints:
        raise NotImplementedError('minimize: constraints are not supported by the built-in '
                                  'methods')
    options = {} if options is None else dict(options)
    if tol is not None:
        if meth == 'nelder-mead':
            options.setdefault('xatol', tol)
            options.setdefault('fatol', tol)
        elif meth in ('bfgs', 'cg'):
            options.setdefault('gtol', tol)
    if meth == 'nelder-mead':
        if jac is not None or hess is not None:
            warn('Method Nelder-Mead does not use gradient information (jac).')
        f = fun
        if jac is True:
            f = lambda x, *a: fun(x, *a)[0]
        b = None
        if bounds is not None:
            b = Bounds(*_bounds_arrays(bounds, np.size(x0))) if not isinstance(bounds, Bounds) \
                else bounds
        return _minimize_neldermead(f, x0, args, callback, bounds=b, **options)
    if bounds is not None:
        raise ValueError("Method %s cannot handle constraints nor bounds." % method)
    if meth == 'bfgs':
        return _minimize_bfgs(fun, x0, args, jac, callback, **options)
    if meth == 'cg':
        return _minimize_cg(fun, x0, args, jac, callback, **options)
    raise ValueError('Unknown solver %s' % method)


def approx_fprime(xk, f, epsilon=_epsilon, *args):
    xk = asfloat(xk).flatten() if (is_array(xk) or isinstance(xk, (list, tuple))) else \
        np.array([float(xk)])
    f0 = f(xk, *args)
    if is_array(f0) and np.size(f0) > 1:
        f0 = asfloat(f0)
        cols = []
        for i in range(len(xk)):
            xh = xk.copy()
            xh[i] = xk[i] + epsilon
            cols.append(((asfloat(f(xh, *args)) - f0) / (xh[i] - xk[i])).tolist())
        return np.array(cols).transpose()
    return _fd_grad(lambda x: f(x, *args), xk, f0, epsilon)


def check_grad(func, grad, x0, *args, epsilon=_epsilon, direction='all', seed=None):
    if direction != 'all':
        raise NotImplementedError("check_grad: direction='random' is not supported")
    x0 = asfloat(x0)
    g = asfloat(grad(x0, *args))
    a = approx_fprime(x0, func, epsilon, *args)
    return math.sqrt(float(np.sum((g - a) ** 2)))
