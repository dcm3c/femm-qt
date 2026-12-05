# SPDX-License-Identifier: BSD-3-Clause AND MIT
# Adapted from SciPy 1.18.1 (scipy/optimize/_zeros_py.py, _optimize.py, and the
# C solvers in scipy/optimize/Zeros/), Copyright (c) 2001-2002 Enthought, Inc.
# 2003, SciPy Developers; see LICENSE.txt in this directory. femm-qt's changes:
# Copyright (C) 2026 David Meeker and contributors, MIT.
#
# scipy.optimize with scipy's signatures, defaults, results and errors. The
# algorithms are scipy's: its Python as written, adapted to the arrays the
# built-in numpy holds, and its C root finders translated line for line.

import math
import numpy as np
from scipy._lib import OptimizeResult, warn, is_array, scalar

_ECONVERGED = 0
_ESIGNERR = -1
_ECONVERR = -2
_EVALUEERR = -3
_EINPROGRESS = 1
flag_map = {_ECONVERGED: 'converged', _ESIGNERR: 'sign error',
            _ECONVERR: 'convergence error', _EVALUEERR: 'value error',
            _EINPROGRESS: 'No error'}
_xtol = 2e-12
_rtol = 4 * np.finfo(float).eps
_iter = 100

_status_message = {
    'success': 'Optimization terminated successfully.',
    'maxfev': 'Maximum number of function evaluations has been exceeded.',
    'maxiter': 'Maximum number of iterations has been exceeded.',
    'pr_loss': 'Desired error not necessarily achieved due to precision loss.',
    'nan': 'NaN result encountered.',
    'out_of_bounds': 'The result is outside of the provided bounds.'}


class OptimizeWarning(Exception):          # scipy: UserWarning, which MicroPython lacks
    pass


class RootResults(OptimizeResult):
    def __init__(self, root, iterations, function_calls, flag, method):
        super().__init__()       # MicroPython: a dict subclass's __init__ must call this
        self['root'] = root
        self['iterations'] = iterations
        self['function_calls'] = function_calls
        self['converged'] = flag == _ECONVERGED
        self['flag'] = flag_map[flag] if flag in flag_map else flag
        self['method'] = method


def _index(n, what):
    if isinstance(n, bool) or not isinstance(n, int):
        if isinstance(n, float) and n == int(n):
            raise TypeError("'float' object cannot be interpreted as an integer")
        raise TypeError("%s must be an integer" % what)
    return n


def _results_select(full_output, r, method):
    x, funcalls, iterations, flag = r
    if full_output:
        return x, RootResults(root=x, iterations=iterations,
                              function_calls=funcalls, flag=flag, method=method)
    return x


def _as_args(args):
    return args if isinstance(args, tuple) else (args,)


def _check_fx(fx, x):
    if fx != fx:
        raise ValueError('The function value at x=%r is NaN; solver cannot continue.' % (x,))
    return fx


def _bracket_c(name, f, a, b, xtol, rtol, maxiter, args, full_output, disp, solver):
    # What the C solvers' Python wrapper (results_c and _zeros.c) does around
    # each bracketing solver.
    args = _as_args(args)
    maxiter = _index(maxiter, "maxiter")
    if xtol <= 0:
        raise ValueError('xtol too small (%g <= 0)' % xtol)
    if rtol < _rtol:
        raise ValueError('rtol too small (%g < %g)' % (rtol, _rtol))
    if maxiter < 0:
        raise ValueError("maxiter should be > 0")
    calls = [0]

    def fx(x):
        calls[0] += 1
        return _check_fx(f(x, *args), x)

    x, iterations, flag = solver(fx, float(a), float(b), xtol, rtol, maxiter)
    if flag == _ESIGNERR:
        raise ValueError("f(a) and f(b) must have different signs")
    if flag == _ECONVERR and disp:
        raise RuntimeError("Failed to converge after %d iterations, value is %s"
                           % (iterations, x))
    if full_output:
        return x, RootResults(root=x, iterations=iterations, function_calls=calls[0],
                              flag=flag, method=name)
    return x


# scipy/optimize/Zeros/bisect.c
def _bisect(f, xa, xb, xtol, rtol, it):
    fa = f(xa)
    fb = f(xb)
    if fa * fb > 0:
        return 0.0, 0, _ESIGNERR
    if fa == 0:
        return xa, 0, _ECONVERGED
    if fb == 0:
        return xb, 0, _ECONVERGED
    dm = xb - xa
    i = 0
    while i < it:
        i += 1
        dm *= 0.5
        xm = xa + dm
        fm = f(xm)
        if fm * fa >= 0:
            xa = xm
        if fm == 0 or abs(dm) < xtol + rtol * abs(xm):
            return xm, i, _ECONVERGED
    return xa, i, _ECONVERR


def bisect(f, a, b, args=(), xtol=_xtol, rtol=_rtol, maxiter=_iter,
           full_output=False, disp=True):
    return _bracket_c('bisect', f, a, b, xtol, rtol, maxiter, args,
                      full_output, disp, _bisect)


def newton(func, x0, fprime=None, args=(), tol=1.48e-08, maxiter=50,
           fprime2=None, x1=None, rtol=0.0, full_output=False, disp=True):
    if tol <= 0:
        raise ValueError('tol too small (%g <= 0)' % tol)
    maxiter = _index(maxiter, "maxiter")
    if maxiter < 1:
        raise ValueError('maxiter must be greater than 0')
    args = _as_args(args)
    if np.size(x0) > 1:
        return _array_newton(func, x0, fprime, args, tol, maxiter, fprime2,
                             full_output)
    x0 = scalar(x0) if is_array(x0) else (x0[0] if isinstance(x0, (list, tuple)) else x0)
    x0 = x0 * 1.0
    p0 = x0
    funcalls = 0
    if fprime is not None:
        method = 'newton'
        for itr in range(maxiter):
            fval = func(p0, *args)
            funcalls += 1
            if fval == 0:
                return _results_select(full_output, (p0, funcalls, itr, _ECONVERGED), method)
            fder = fprime(p0, *args)
            funcalls += 1
            if fder == 0:
                msg = 'Derivative was zero.'
                if disp:
                    msg += ' Failed to converge after %d iterations, value is %s.' % (itr + 1, p0)
                    raise RuntimeError(msg)
                warn(msg)
                return _results_select(full_output, (p0, funcalls, itr + 1, _ECONVERR), method)
            newton_step = fval / fder
            if fprime2:
                fder2 = fprime2(p0, *args)
                funcalls += 1
                method = 'halley'
                adj = newton_step * fder2 / fder / 2
                if abs(adj) < 1:
                    newton_step /= 1.0 - adj
            p = p0 - newton_step
            if abs(p - p0) <= tol + rtol * abs(p0):
                return _results_select(full_output, (p, funcalls, itr + 1, _ECONVERGED), method)
            p0 = p
    else:
        method = 'secant'
        if x1 is not None:
            if x1 == x0:
                raise ValueError('x1 and x0 must be different')
            p1 = x1
        else:
            eps = 0.0001
            p1 = x0 * (1 + eps)
            p1 += eps if p1 >= 0 else -eps
        q0 = func(p0, *args)
        funcalls += 1
        q1 = func(p1, *args)
        funcalls += 1
        if abs(q1) < abs(q0):
            p0, p1, q0, q1 = (p1, p0, q1, q0)
        for itr in range(maxiter):
            if q1 == q0:
                if p1 != p0:
                    msg = 'Tolerance of %s reached.' % (p1 - p0)
                    if disp:
                        msg += ' Failed to converge after %d iterations, value is %s.' % (itr + 1, p1)
                        raise RuntimeError(msg)
                    warn(msg)
                p = (p1 + p0) / 2.0
                return _results_select(full_output, (p, funcalls, itr + 1, _ECONVERR), method)
            elif abs(q1) > abs(q0):
                p = (-q0 / q1 * p1 + p0) / (1 - q0 / q1)
            else:
                p = (-q1 / q0 * p0 + p1) / (1 - q1 / q0)
            # np.isclose(p, p1, rtol=rtol, atol=tol)
            if abs(p - p1) <= tol + rtol * abs(p1):
                return _results_select(full_output, (p, funcalls, itr + 1, _ECONVERGED), method)
            p0, q0 = (p1, q1)
            p1 = p
            q1 = func(p1, *args)
            funcalls += 1
    if disp:
        raise RuntimeError('Failed to converge after %d iterations, value is %s.' % (itr + 1, p))
    return _results_select(full_output, (p, funcalls, itr + 1, _ECONVERR), method)


def _array_newton(func, x0, fprime, args, tol, maxiter, fprime2, full_output):
    p = np.array(x0, dtype=np.complex if (is_array(x0) and x0.dtype == np.complex) else np.float)
    n = p.shape[0]
    failures = np.ones(n, dtype=np.bool)
    nz_der = np.ones(n, dtype=np.bool)
    if fprime is not None:
        for iteration in range(maxiter):
            fval = np.asarray(func(p, *args)) * 1.0
            if not np.any(fval != 0):
                failures = fval != 0
                break
            fder = np.asarray(fprime(p, *args)) * 1.0
            nz_der = fder != 0
            if not np.any(nz_der):
                break
            dp = fval[nz_der] / fder[nz_der]
            if fprime2 is not None:
                fder2 = np.asarray(fprime2(p, *args)) * 1.0
                dp = dp / (1.0 - 0.5 * dp * fder2[nz_der] / fder[nz_der])
            p[nz_der] = p[nz_der] - dp
            failures[nz_der] = np.abs(dp) >= tol
            if not np.any(failures[nz_der]):
                break
    else:
        dx = np.finfo(float).eps ** 0.33
        p1 = p * (1 + dx) + np.where(p >= 0, dx, -dx)
        q0 = np.asarray(func(p, *args)) * 1.0
        q1 = np.asarray(func(p1, *args)) * 1.0
        active = np.ones(n, dtype=np.bool)
        for iteration in range(maxiter):
            nz_der = q1 != q0
            if not np.any(nz_der):
                p = (p1 + p) / 2.0
                break
            dp = (q1 * (p1 - p))[nz_der] / (q1 - q0)[nz_der]
            p[nz_der] = p1[nz_der] - dp
            active_zero_der = np.logical_and(np.logical_not(nz_der), active)
            if np.any(active_zero_der):
                p[active_zero_der] = ((p1 + p) / 2.0)[active_zero_der]
            active = np.logical_and(active, nz_der)
            failures[nz_der] = np.abs(dp) >= tol
            if not np.any(failures[nz_der]):
                break
            p1, p = (p, p1)
            q0 = q1
            q1 = np.asarray(func(p1, *args)) * 1.0
    zero_der = np.logical_and(np.logical_not(nz_der), failures)
    if np.any(zero_der):
        if fprime is None:
            nonzero_dp = p1 != p
            zero_der_nz_dp = np.logical_and(zero_der, nonzero_dp)
            if np.any(zero_der_nz_dp):
                rms = math.sqrt(float(np.sum((p1[zero_der_nz_dp] - p[zero_der_nz_dp]) ** 2)))
                warn('RMS of %g reached' % rms)
        else:
            warn('%s derivatives were zero' % ('all' if np.all(zero_der) else 'some'))
    elif np.any(failures):
        msg = '%s failed to converge after %d iterations' % (
            'all' if np.all(failures) else 'some', maxiter)
        if np.all(failures):
            raise RuntimeError(msg)
        warn(msg)
    if full_output:
        return (p, np.logical_not(failures), zero_der)
    return p


class _MaxFuncCallError(RuntimeError):
    pass


def _wrap_scalar_function_maxfun_validation(function, args, maxfun):
    ncalls = [0]

    def function_wrapper(x, *wrapper_args):
        if ncalls[0] >= maxfun:
            raise _MaxFuncCallError('Too many function calls')
        ncalls[0] += 1
        fx = function(x.copy(), *(wrapper_args + args))
        if is_array(fx) or isinstance(fx, (list, tuple)):
            if np.size(fx) != 1:
                raise ValueError('The user-provided objective function must return a scalar value.')
            fx = scalar(np.asarray(fx).flatten())
        return fx
    return ncalls, function_wrapper


def fmin(func, x0, args=(), xtol=0.0001, ftol=0.0001, maxiter=None, maxfun=None,
         full_output=0, disp=1, retall=0, callback=None, initial_simplex=None):
    res = _minimize_neldermead(func, x0, _as_args(args), callback=callback, xatol=xtol,
                               fatol=ftol, maxiter=maxiter, maxfev=maxfun, disp=disp,
                               return_all=retall, initial_simplex=initial_simplex)
    if full_output:
        retlist = (res['x'], res['fun'], res['nit'], res['nfev'], res['status'])
        if retall:
            retlist += (res['allvecs'],)
        return retlist
    elif retall:
        return (res['x'], res['allvecs'])
    return res['x']


def _minimize_neldermead(func, x0, args=(), callback=None, maxiter=None, maxfev=None,
                         disp=False, return_all=False, initial_simplex=None,
                         xatol=0.0001, fatol=0.0001, adaptive=False, bounds=None,
                         **unknown_options):
    if unknown_options:
        warn('Unknown solver options: %s' % ', '.join(sorted(unknown_options.keys())),
             'OptimizeWarning')
    maxfun = maxfev
    retall = return_all
    x0 = np.array(x0, dtype=np.float).flatten() if (is_array(x0) or isinstance(x0, (list, tuple))) \
        else np.array([x0], dtype=np.float)
    if adaptive:
        dim = float(len(x0))
        rho = 1
        chi = 1 + 2 / dim
        psi = 0.75 - 1 / (2 * dim)
        sigma = 1 - 1 / dim
    else:
        rho = 1
        chi = 2
        psi = 0.5
        sigma = 0.5
    nonzdelt = 0.05
    zdelt = 0.00025
    if bounds is not None:
        lower_bound, upper_bound = _bounds_arrays(bounds, len(x0))
        if np.any(lower_bound > upper_bound):
            raise ValueError('Nelder Mead - one of the lower bounds is greater than an upper bound.')
        if np.any(lower_bound > x0) or np.any(x0 > upper_bound):
            warn('Initial guess is not within the specified bounds', 'OptimizeWarning')
        x0 = np.clip(x0, lower_bound, upper_bound)
    if initial_simplex is None:
        N = len(x0)
        sim = np.zeros((N + 1, N))
        sim[0] = x0
        for k in range(N):
            y = x0.copy()
            if y[k] != 0:
                y[k] = (1 + nonzdelt) * y[k]
            else:
                y[k] = zdelt
            sim[k + 1] = y
    else:
        sim = np.array(initial_simplex, dtype=np.float)
        if len(sim.shape) != 2 or sim.shape[0] != sim.shape[1] + 1:
            raise ValueError('`initial_simplex` should be an array of shape (N+1,N)')
        if len(x0) != sim.shape[1]:
            raise ValueError('Size of `initial_simplex` is not consistent with `x0`')
        N = sim.shape[1]
    if retall:
        allvecs = [sim[0].copy()]
    inf = float('inf')
    if maxiter is None and maxfun is None:
        maxiter = N * 200
        maxfun = N * 200
    elif maxiter is None:
        maxiter = N * 200 if maxfun == inf else inf
    elif maxfun is None:
        maxfun = N * 200 if maxiter == inf else inf
    if bounds is not None:
        for j in range(N + 1):
            row = sim[j]
            sim[j] = np.clip(np.where(row > upper_bound, 2 * upper_bound - row, row),
                             lower_bound, upper_bound)
    one2np1 = list(range(1, N + 1))
    fsim = np.full((N + 1,), inf)
    fcalls, func = _wrap_scalar_function_maxfun_validation(func, args, maxfun)
    try:
        for k in range(N + 1):
            fsim[k] = func(sim[k])
    except _MaxFuncCallError:
        pass
    ind = np.argsort(fsim)
    sim = sim[ind]
    fsim = fsim[ind]
    iterations = 1
    while fcalls[0] < maxfun and iterations < maxiter:
        try:
            if np.max(np.abs(sim[1:] - sim[0])) <= xatol and \
                    np.max(np.abs(fsim[0] - fsim[1:])) <= fatol:
                break
            xbar = np.sum(sim[:-1], axis=0) / N
            xr = (1 + rho) * xbar - rho * sim[-1]
            if bounds is not None:
                xr = np.clip(xr, lower_bound, upper_bound)
            fxr = func(xr)
            doshrink = 0
            if fxr < fsim[0]:
                xe = (1 + rho * chi) * xbar - rho * chi * sim[-1]
                if bounds is not None:
                    xe = np.clip(xe, lower_bound, upper_bound)
                fxe = func(xe)
                if fxe < fxr:
                    sim[-1] = xe
                    fsim[-1] = fxe
                else:
                    sim[-1] = xr
                    fsim[-1] = fxr
            elif fxr < fsim[-2]:
                sim[-1] = xr
                fsim[-1] = fxr
            else:
                if fxr < fsim[-1]:
                    xc = (1 + psi * rho) * xbar - psi * rho * sim[-1]
                    if bounds is not None:
                        xc = np.clip(xc, lower_bound, upper_bound)
                    fxc = func(xc)
                    if fxc <= fxr:
                        sim[-1] = xc
                        fsim[-1] = fxc
                    else:
                        doshrink = 1
                else:
                    xcc = (1 - psi) * xbar + psi * sim[-1]
                    if bounds is not None:
                        xcc = np.clip(xcc, lower_bound, upper_bound)
                    fxcc = func(xcc)
                    if fxcc < fsim[-1]:
                        sim[-1] = xcc
                        fsim[-1] = fxcc
                    else:
                        doshrink = 1
                if doshrink:
                    for j in one2np1:
                        sim[j] = sim[0] + sigma * (sim[j] - sim[0])
                        if bounds is not None:
                            sim[j] = np.clip(sim[j], lower_bound, upper_bound)
                        fsim[j] = func(sim[j])
            iterations += 1
        except _MaxFuncCallError:
            pass
        ind = np.argsort(fsim)
        sim = sim[ind]
        fsim = fsim[ind]
        if retall:
            allvecs.append(sim[0].copy())
        if callback is not None:
            if _callback_halts(callback, OptimizeResult(x=sim[0].copy(), fun=float(fsim[0]))):
                break
    x = sim[0].copy()
    fval = float(np.min(fsim))
    warnflag = 0
    if fcalls[0] >= maxfun:
        warnflag = 1
        msg = _status_message['maxfev']
        if disp:
            warn(msg)
    elif iterations >= maxiter:
        warnflag = 2
        msg = _status_message['maxiter']
        if disp:
            warn(msg)
    else:
        msg = _status_message['success']
        if disp:
            print(msg)
            print('         Current function value: %f' % fval)
            print('         Iterations: %d' % iterations)
            print('         Function evaluations: %d' % fcalls[0])
    result = OptimizeResult(fun=fval, nit=iterations, nfev=fcalls[0], status=warnflag,
                            success=warnflag == 0, message=msg, x=x,
                            final_simplex=(sim, fsim))
    if retall:
        result['allvecs'] = allvecs
    return result


def _callback_halts(callback, intermediate_result):
    # scipy's _call_callback_maybe_halt: a callback taking the result object
    # (one parameter named intermediate_result) or the bare x; StopIteration
    # from it ends the minimization.
    try:
        try:
            callback(intermediate_result=intermediate_result)
        except TypeError:
            callback(intermediate_result['x'])
    except StopIteration:
        return True
    return False


class Bounds:
    def __init__(self, lb=-float('inf'), ub=float('inf'), keep_feasible=False):
        self.lb = lb
        self.ub = ub
        self.keep_feasible = keep_feasible

    def __repr__(self):
        return "Bounds(%r, %r)" % (self.lb, self.ub)


def _bounds_arrays(bounds, n):
    inf = float('inf')
    if isinstance(bounds, Bounds):
        lb, ub = bounds.lb, bounds.ub
        lb = np.full((n,), float(lb)) if not (is_array(lb) or isinstance(lb, (list, tuple))) else np.array(lb, dtype=np.float)
        ub = np.full((n,), float(ub)) if not (is_array(ub) or isinstance(ub, (list, tuple))) else np.array(ub, dtype=np.float)
        return lb, ub
    if len(bounds) != n:
        raise ValueError('The number of bounds is not compatible with the length of `x0`.')
    lb = np.array([-inf if b[0] is None else float(b[0]) for b in bounds])
    ub = np.array([inf if b[1] is None else float(b[1]) for b in bounds])
    return lb, ub


# The rest of scipy.optimize, in their own files (each imports from this one)
from scipy._zeros import brentq, brenth, ridder, toms748, root_scalar
from scipy._minimize import (minimize, minimize_scalar, bracket, brent, golden, fminbound,
                             fmin_bfgs, fmin_cg, approx_fprime, check_grad, line_search,
                             line_search_wolfe2, scalar_search_wolfe2, BracketError)
from scipy._lsq import curve_fit, leastsq, least_squares, fsolve, root
