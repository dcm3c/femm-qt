# SPDX-License-Identifier: BSD-3-Clause AND MIT
# Adapted from SciPy 1.18.1 (scipy/optimize/_zeros_py.py and the C solvers
# scipy/optimize/Zeros/brentq.c, brenth.c, ridder.c, translated statement for
# statement), Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy Developers;
# see LICENSE.txt in this directory. femm-qt's changes: Copyright (C) 2026
# David Meeker and contributors, MIT.

import math
from scipy.optimize import (_bracket_c, _ECONVERGED, _ECONVERR, _ESIGNERR, _xtol, _rtol,
                            _iter, bisect, newton, RootResults, _as_args)


def _signbit(v):
    return math.copysign(1.0, v) < 0


def _brent_c(hyperbolic):
    def solve(f, xa, xb, xtol, rtol, it):
        xpre, xcur = xa, xb
        xblk = fblk = spre = scur = 0.0
        fpre = f(xpre)
        fcur = f(xcur)
        if fpre == 0:
            return xpre, 0, _ECONVERGED
        if fcur == 0:
            return xcur, 0, _ECONVERGED
        if _signbit(fpre) == _signbit(fcur):
            return 0.0, 0, _ESIGNERR
        i = 0
        while i < it:
            i += 1
            if fpre != 0 and fcur != 0 and _signbit(fpre) != _signbit(fcur):
                xblk = xpre
                fblk = fpre
                spre = scur = xcur - xpre
            if abs(fblk) < abs(fcur):
                xpre = xcur
                xcur = xblk
                xblk = xpre
                fpre = fcur
                fcur = fblk
                fblk = fpre
            delta = (xtol + rtol * abs(xcur)) / 2
            sbis = (xblk - xcur) / 2
            if fcur == 0 or abs(sbis) < delta:
                return xcur, i, _ECONVERGED
            if abs(spre) > delta and abs(fcur) < abs(fpre):
                if xpre == xblk:
                    stry = -fcur * (xcur - xpre) / (fcur - fpre)          # interpolate
                else:
                    dpre = (fpre - fcur) / (xpre - xcur)                 # extrapolate
                    dblk = (fblk - fcur) / (xblk - xcur)
                    if hyperbolic:
                        stry = -fcur * (fblk - fpre) / (fblk * dpre - fpre * dblk)
                    else:
                        stry = -fcur * (fblk * dblk - fpre * dpre) / (dblk * dpre * (fblk - fpre))
                if 2 * abs(stry) < min(abs(spre), 3 * abs(sbis) - delta):
                    spre = scur                                          # good short step
                    scur = stry
                else:
                    spre = sbis                                          # bisect
                    scur = sbis
            else:
                spre = sbis
                scur = sbis
            xpre = xcur
            fpre = fcur
            if abs(scur) > delta:
                xcur += scur
            else:
                xcur += delta if sbis > 0 else -delta
            fcur = f(xcur)
        return xcur, i, _ECONVERR
    return solve


def _ridder(f, xa, xb, xtol, rtol, it):
    # scipy 1.18.1's Zeros/ridder.c, line for line: the tolerance starts from
    # the bracket, a midpoint on the root returns at once, and the step is
    # Ridders' formula normalised by fa (ratio = fm/fa), which cannot divide by
    # zero -- the older form, sqrt(fm*fm - fa*fb), did when fm was 0, which in
    # C gave inf and here raised ZeroDivisionError (RootProblemsTest,
    # Chandrupatla's fun6). C's MIN(a, b) and SIGN(a) as the macros define
    # them, which differ from min() and copysign() at nan and 0.
    xn = 0.0
    tol = xtol + rtol * (abs(xa) if abs(xa) < abs(xb) else abs(xb))
    fa = f(xa)
    fb = f(xb)
    if fa == 0:
        return xa, 0, _ECONVERGED
    if fb == 0:
        return xb, 0, _ECONVERGED
    if _signbit(fa) == _signbit(fb):
        return 0.0, 0, _ESIGNERR
    i = 0
    while i < it:
        i += 1
        dm = 0.5 * (xb - xa)
        xm = xa + dm
        fm = f(xm)
        if fm == 0.0:
            return xm, i, _ECONVERGED
        ratio = fm / fa
        dn = dm * ratio / math.sqrt(ratio * ratio - fb / fa)
        a, b = abs(dn), abs(dm) - 0.5 * tol
        xn = xm + (1.0 if dn > 0.0 else -1.0) * (a if a < b else b)
        fn = f(xn)
        if _signbit(fn) != _signbit(fm):
            xa = xn
            fa = fn
            xb = xm
            fb = fm
        elif _signbit(fn) != _signbit(fa):
            xb = xn
            fb = fn
        else:
            xa = xn
            fa = fn
        tol = xtol + rtol * xn
        if fn == 0.0 or abs(xb - xa) < tol:
            return xn, i, _ECONVERGED
    return xn, i, _ECONVERR


def brentq(f, a, b, args=(), xtol=_xtol, rtol=_rtol, maxiter=_iter, full_output=False,
           disp=True):
    return _bracket_c('brentq', f, a, b, xtol, rtol, maxiter, args, full_output, disp,
                      _brent_c(False))


def brenth(f, a, b, args=(), xtol=_xtol, rtol=_rtol, maxiter=_iter, full_output=False,
           disp=True):
    return _bracket_c('brenth', f, a, b, xtol, rtol, maxiter, args, full_output, disp,
                      _brent_c(True))


def ridder(f, a, b, args=(), xtol=_xtol, rtol=_rtol, maxiter=_iter, full_output=False,
           disp=True):
    return _bracket_c('ridder', f, a, b, xtol, rtol, maxiter, args, full_output, disp, _ridder)


def toms748(f, a, b, args=(), k=1, xtol=_xtol, rtol=_rtol, maxiter=_iter, full_output=False,
            disp=True):
    raise NotImplementedError('toms748 is not built in; brentq solves the same bracketed '
                              'problems')


def root_scalar(f, args=(), method=None, bracket=None, fprime=None, fprime2=None, x0=None,
                x1=None, xtol=None, rtol=None, maxiter=None, options=None):
    if not isinstance(args, tuple):
        args = (args,)
    if options is None:
        options = {}
    is_memoized = False
    if fprime is True or fprime2 is True:
        raise NotImplementedError('root_scalar: fprime=True (f returning its derivatives) '
                                  'is not supported')
    if not method:
        if bracket is not None:
            method = 'brentq'
        elif x0 is not None:
            if fprime:
                method = 'halley' if fprime2 else 'newton'
            elif x1 is not None:
                method = 'secant'
            else:
                method = 'newton'
    if not method:
        raise ValueError('Unable to select a solver as neither bracket nor starting point '
                         'provided.')
    meth = method.lower()
    kw = dict(options)
    if xtol is not None:
        kw['xtol'] = xtol
    if rtol is not None:
        kw['rtol'] = rtol
    if maxiter is not None:
        kw['maxiter'] = maxiter
    if meth in ('bisect', 'brentq', 'brenth', 'ridder'):
        if not isinstance(bracket, (list, tuple)) and not hasattr(bracket, 'shape'):
            raise ValueError('Bracket needed for %s' % method)
        a, b = bracket[:2]
        solver = {'bisect': bisect, 'brentq': brentq, 'brenth': brenth, 'ridder': ridder}[meth]
        try:
            r, sol = solver(f, a, b, args=args, full_output=True, disp=False, **kw)
        except ValueError as e:
            if 'different signs' in str(e):
                raise
            raise
        sol['method'] = meth
        return sol
    if meth in ('secant', 'newton', 'halley'):
        if x0 is None:
            raise ValueError('x0 must not be None for %s' % method)
        if 'xtol' in kw:
            kw['tol'] = kw.pop('xtol')
        if meth == 'secant':
            if x1 is None:
                raise ValueError('x1 must not be None for %s' % method)
            r, sol = newton(f, x0, args=args, fprime=None, fprime2=None, x1=x1,
                            full_output=True, disp=False, **kw)
        elif meth == 'newton':
            if not fprime:
                # scipy: Newton without a derivative uses the secant method
                r, sol = newton(f, x0, args=args, fprime=None, x1=x1, full_output=True,
                                disp=False, **kw)
            else:
                r, sol = newton(f, x0, args=args, fprime=fprime, full_output=True,
                                disp=False, **kw)
        else:
            if not fprime or not fprime2:
                raise ValueError('fprime and fprime2 must be specified for %s' % method)
            r, sol = newton(f, x0, args=args, fprime=fprime, fprime2=fprime2,
                            full_output=True, disp=False, **kw)
        sol['method'] = meth
        return sol
    raise ValueError('Unknown solver %s' % method)
