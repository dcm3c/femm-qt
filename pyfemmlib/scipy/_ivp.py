# SPDX-License-Identifier: BSD-3-Clause AND MIT
# Adapted from SciPy 1.18.1 (scipy/integrate/_ivp/ivp.py, rk.py, common.py),
# Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy Developers; see
# LICENSE.txt in this directory. The tableaux are scipy's (_rk_tableaux.py,
# generated). femm-qt's changes: Copyright (C) 2026 David Meeker and
# contributors, MIT.
#
# solve_ivp with scipy's explicit Runge-Kutta methods -- RK45 (the default),
# RK23 and DOP853 -- stepping, step-size control, dense output, t_eval and
# events as scipy does them. The implicit methods (Radau, BDF, LSODA) are not
# built in. odeint, which is LSODA in scipy, is DOP853 here at odeint's
# tolerances: the same solution to those tolerances, not LSODA's iterates.

import math
import numpy as np
from scipy._lib import OptimizeResult, is_array, asfloat
import scipy._rk_tableaux as T

_EPS = 2.220446049250313e-16
_INF = float('inf')


def _norm(v):
    return math.sqrt(sum([abs(e) ** 2 for e in v]) / len(v)) if v else 0.0


def _as_list(v, cplx):
    if is_array(v):
        v = v.flatten().tolist() if len(v.shape) != 1 else v.tolist()
    elif not isinstance(v, (list, tuple)):
        v = [v]
    return [complex(e) for e in v] if cplx else [float(e) for e in v]


def _nextafter_gap(t, direction):
    if t == 0.0:
        return 5e-324
    m, e = math.frexp(t)
    return math.ldexp(1.0, e - 53)


class _RK:
    def __init__(self, name, fun, t0, y0, t_bound, max_step, rtol, atol, first_step, cplx):
        self.name = name
        self.A = getattr(T, name + '_A')
        self.B = getattr(T, name + '_B')
        self.C = getattr(T, name + '_C')
        self.E = getattr(T, name + '_E', None)
        self.P = getattr(T, name + '_P', None)
        self.order = {'RK23': 3, 'RK45': 5, 'DOP853': 8}[name]
        self.error_estimator_order = {'RK23': 2, 'RK45': 4, 'DOP853': 7}[name]
        self.n_stages = {'RK23': 3, 'RK45': 6, 'DOP853': 12}[name]
        self.cplx = cplx
        self.nfev = 0
        self._fun = fun
        self.t = t0
        self.y = y0
        self.t_bound = t_bound
        self.direction = 1.0 if t_bound >= t0 else -1.0
        self.n = len(y0)
        if max_step <= 0:
            raise ValueError('`max_step` must be positive.')
        self.max_step = max_step
        if rtol < 100 * _EPS:
            rtol = max(rtol, 100 * _EPS)
        self.rtol = rtol
        self.atol = atol
        self.f = self.fun(self.t, self.y)
        if first_step is None:
            self.h_abs = self._select_initial_step()
        else:
            if first_step <= 0:
                raise ValueError('`first_step` must be positive.')
            if first_step > abs(t_bound - t0):
                raise ValueError('`first_step` exceeds bounds.')
            self.h_abs = first_step
        self.K = [None] * (self.n_stages + 1)
        self.error_exponent = -1.0 / (self.error_estimator_order + 1)
        self.h_previous = None
        self.t_old = None
        self.y_old = None
        self.status = 'running'

    def fun(self, t, y):
        self.nfev += 1
        return _as_list(self._fun(t, np.array(y, dtype=np.complex if self.cplx else np.float)),
                        self.cplx)

    def _scale(self, y, y2=None):
        a = self.atol
        if y2 is None:
            return [(a[i] if isinstance(a, list) else a) + abs(y[i]) * self.rtol
                    for i in range(self.n)]
        return [(a[i] if isinstance(a, list) else a) + max(abs(y[i]), abs(y2[i])) * self.rtol
                for i in range(self.n)]

    def _select_initial_step(self):
        if self.n == 0:
            return _INF
        interval_length = abs(self.t_bound - self.t)
        if interval_length == 0.0:
            return 0.0
        y0, f0 = self.y, self.f
        scale = self._scale(y0)
        d0 = _norm([y0[i] / scale[i] for i in range(self.n)])
        d1 = _norm([f0[i] / scale[i] for i in range(self.n)])
        if d0 < 1e-05 or d1 < 1e-05:
            h0 = 1e-06
        else:
            h0 = 0.01 * d0 / d1
        h0 = min(h0, interval_length)
        y1 = [y0[i] + h0 * self.direction * f0[i] for i in range(self.n)]
        f1 = self.fun(self.t + h0 * self.direction, y1)
        d2 = _norm([(f1[i] - f0[i]) / scale[i] for i in range(self.n)]) / h0
        if d1 <= 1e-15 and d2 <= 1e-15:
            h1 = max(1e-06, h0 * 0.001)
        else:
            h1 = (0.01 / max(d1, d2)) ** (1.0 / (self.error_estimator_order + 1))
        return min(100 * h0, h1, interval_length, self.max_step)

    def _rk_step(self, t, y, f, h):
        K = self.K
        K[0] = f
        n = self.n
        for s in range(1, self.n_stages):
            a = self.A[s]
            dy = [sum([K[j][i] * a[j] for j in range(s)]) * h for i in range(n)]
            K[s] = self.fun(t + self.C[s] * h, [y[i] + dy[i] for i in range(n)])
        y_new = [y[i] + h * sum([K[j][i] * self.B[j] for j in range(self.n_stages)])
                 for i in range(n)]
        f_new = self.fun(t + h, y_new)
        K[self.n_stages] = f_new
        return y_new, f_new

    def _error_norm(self, h, scale):
        K = self.K
        n = self.n
        if self.name != 'DOP853':
            E = self.E
            err = [sum([K[j][i] * E[j] for j in range(len(E))]) * h / scale[i] for i in range(n)]
            return _norm(err)
        E5, E3 = T.DOP853_E5, T.DOP853_E3
        err5 = [sum([K[j][i] * E5[j] for j in range(len(E5))]) / scale[i] for i in range(n)]
        err3 = [sum([K[j][i] * E3[j] for j in range(len(E3))]) / scale[i] for i in range(n)]
        e5 = sum([abs(e) ** 2 for e in err5])
        e3 = sum([abs(e) ** 2 for e in err3])
        if e5 == 0 and e3 == 0:
            return 0.0
        denom = e5 + 0.01 * e3
        return abs(h) * e5 / math.sqrt(denom * n)

    def step(self):
        if self.n == 0 or self.t == self.t_bound:
            self.t_old = self.t
            self.t = self.t_bound
            self.status = 'finished'
            return None
        t = self.t
        y = self.y
        min_step = 10 * _nextafter_gap(t, self.direction)
        if self.h_abs > self.max_step:
            h_abs = self.max_step
        elif self.h_abs < min_step:
            h_abs = min_step
        else:
            h_abs = self.h_abs
        step_accepted = False
        step_rejected = False
        while not step_accepted:
            if h_abs < min_step:
                self.status = 'failed'
                return 'Required step size is less than spacing between numbers.'
            h = h_abs * self.direction
            t_new = t + h
            if self.direction * (t_new - self.t_bound) > 0:
                t_new = self.t_bound
            h = t_new - t
            h_abs = abs(h)
            y_new, f_new = self._rk_step(t, y, self.f, h)
            scale = self._scale(y, y_new)
            error_norm = self._error_norm(h, scale)
            if error_norm < 1:
                if error_norm == 0:
                    factor = T.MAX_FACTOR
                else:
                    factor = min(T.MAX_FACTOR, T.SAFETY * error_norm ** self.error_exponent)
                if step_rejected:
                    factor = min(1, factor)
                h_abs *= factor
                step_accepted = True
            else:
                h_abs *= max(T.MIN_FACTOR, T.SAFETY * error_norm ** self.error_exponent)
                step_rejected = True
        self.h_previous = h
        self.y_old = y
        self.t_old = t
        self.t = t_new
        self.y = y_new
        self.h_abs = h_abs
        self.f = f_new
        if self.direction * (self.t - self.t_bound) >= 0:
            self.status = 'finished'
        return None

    def dense_output(self):
        n = self.n
        if self.name != 'DOP853':
            P = self.P
            K = self.K
            Q = [[sum([K[s][i] * P[s][q] for s in range(len(K))]) for q in range(len(P[0]))]
                 for i in range(n)]
            return _RkDense(self.t_old, self.t, self.y_old, Q)
        K = self.K + [None] * (T.DOP853_N_STAGES_EXTENDED - len(self.K))
        h = self.h_previous
        for k, (a, c) in enumerate(zip(T.DOP853_A_EXTRA, T.DOP853_C_EXTRA)):
            s = self.n_stages + 1 + k
            dy = [sum([K[j][i] * a[j] for j in range(s)]) * h for i in range(n)]
            K[s] = self.fun(self.t_old + c * h, [self.y_old[i] + dy[i] for i in range(n)])
        f_old = K[0]
        delta_y = [self.y[i] - self.y_old[i] for i in range(n)]
        F = [delta_y, [h * f_old[i] - delta_y[i] for i in range(n)],
             [2 * delta_y[i] - h * (self.f[i] + f_old[i]) for i in range(n)]]
        for row in T.DOP853_D:
            F.append([h * sum([row[j] * K[j][i] for j in range(len(row))]) for i in range(n)])
        return _Dop853Dense(self.t_old, self.t, self.y_old, F)


class _RkDense:
    def __init__(self, t_old, t, y_old, Q):
        self.t_old = t_old
        self.t = t
        self.h = t - t_old
        self.Q = Q
        self.order = len(Q[0]) - 1
        self.y_old = y_old

    def at(self, t):
        x = (t - self.t_old) / self.h
        p = []
        acc = 1.0
        for _ in range(self.order + 1):
            acc *= x
            p.append(acc)
        return [self.h * sum([self.Q[i][q] * p[q] for q in range(len(p))]) + self.y_old[i]
                for i in range(len(self.y_old))]


class _Dop853Dense:
    def __init__(self, t_old, t, y_old, F):
        self.t_old = t_old
        self.t = t
        self.h = t - t_old
        self.F = F
        self.y_old = y_old

    def at(self, t):
        x = (t - self.t_old) / self.h
        y = [0.0] * len(self.y_old)
        for i, f in enumerate(reversed(self.F)):
            y = [y[k] + f[k] for k in range(len(y))]
            m = x if i % 2 == 0 else 1 - x
            y = [v * m for v in y]
        return [y[k] + self.y_old[k] for k in range(len(y))]


class OdeSolution:
    # The dense output of a whole solve: interpolants by interval.
    def __init__(self, ts, interpolants, cplx):
        self.ts = ts
        self.interpolants = interpolants
        self.t_min = min(ts[0], ts[-1])
        self.t_max = max(ts[0], ts[-1])
        self._cplx = cplx
        self._asc = ts[-1] >= ts[0]

    def _one(self, t):
        ts = self.ts
        n = len(self.interpolants)
        if self._asc:
            i = 0
            while i < n - 1 and t > ts[i + 1]:
                i += 1
        else:
            i = 0
            while i < n - 1 and t < ts[i + 1]:
                i += 1
        return self.interpolants[i].at(t)

    def __call__(self, t):
        dt = np.complex if self._cplx else np.float
        if is_array(t) or isinstance(t, (list, tuple)):
            cols = [self._one(float(v)) for v in asfloat(t).tolist()]
            return np.array(cols, dtype=dt).transpose()
        return np.array(self._one(float(t)), dtype=dt)


def _find_root(g, sol_at, t_lo, t_hi):
    from scipy._zeros import brentq
    return brentq(lambda t: g(t, sol_at(t)), t_lo, t_hi, xtol=4 * _EPS, rtol=4 * _EPS)


class OdeResult(OptimizeResult):
    pass


_MESSAGES = {0: 'The solver successfully reached the end of the integration interval.',
             1: 'A termination event occurred.'}


def solve_ivp(fun, t_span, y0, method='RK45', t_eval=None, dense_output=False, events=None,
              vectorized=False, args=None, **options):
    if method not in ('RK45', 'RK23', 'DOP853'):
        if method in ('Radau', 'BDF', 'LSODA'):
            raise NotImplementedError("solve_ivp: method '%s' (implicit, for stiff problems) is "
                                      "not built in; RK45, RK23 and DOP853 are" % method)
        raise ValueError('`method` must be one of RK45, RK23, DOP853, Radau, BDF, LSODA or '
                         'OdeSolver class.')
    t0, tf = map(float, t_span)
    if args is not None:
        if not isinstance(args, tuple):
            raise TypeError('args should be a tuple')
        f0 = fun
        fun = lambda t, x, f0=f0: f0(t, x, *args)
    cplx = (is_array(y0) and y0.dtype == np.complex) or \
        (isinstance(y0, (list, tuple)) and any([isinstance(e, complex) for e in y0])) or \
        isinstance(y0, complex)
    y0l = _as_list(y0, cplx)
    unknown = [k for k in options if k not in ('rtol', 'atol', 'max_step', 'first_step')]
    if unknown:
        from scipy._lib import warn
        warn('The following arguments have no effect for a chosen solver: %s.'
             % ', '.join(['`%s`' % k for k in unknown]))
    atol = options.get('atol', 1e-6)
    if is_array(atol) or isinstance(atol, (list, tuple)):
        atol = [float(v) for v in asfloat(atol).flatten().tolist()]
    solver = _RK(method, fun, t0, y0l, tf, options.get('max_step', _INF),
                 options.get('rtol', 1e-3), atol, options.get('first_step'), cplx)
    if t_eval is not None:
        t_eval = [float(v) for v in asfloat(t_eval).flatten().tolist()]
        lo, hi = min(t0, tf), max(t0, tf)
        for v in t_eval:
            if v < lo or v > hi:
                raise ValueError('Values in `t_eval` are not within `t_span`.')
        d = [t_eval[i + 1] - t_eval[i] for i in range(len(t_eval) - 1)]
        if (tf > t0 and any([x <= 0 for x in d])) or (tf < t0 and any([x >= 0 for x in d])):
            raise ValueError('Values in `t_eval` are not properly sorted.')
        t_eval_i = 0
    if events is not None:
        if callable(events):
            events = (events,)
        evs = []
        for ev in events:
            terminal = getattr(ev, 'terminal', False)
            evs.append((ev, int(terminal) if not isinstance(terminal, bool) else
                        (1 if terminal else 0), getattr(ev, 'direction', 0)))
        g_old = [ev(t0, np.array(y0l)) if args is None else ev(t0, np.array(y0l), *args)
                 for ev, _, _ in evs]
        t_events = [[] for _ in evs]
        y_events = [[] for _ in evs]
        counts = [0] * len(evs)
    ts = []
    ys = []
    interpolants = []
    if t_eval is None:
        ts.append(t0)
        ys.append(y0l)
    status = None
    while status is None:
        message = solver.step()
        if solver.status == 'finished':
            status = 0
        elif solver.status == 'failed':
            status = -1
            break
        t_old, t, y = solver.t_old, solver.t, solver.y
        sol = None
        if dense_output or t_eval is not None or events is not None:
            sol = solver.dense_output()
            interpolants.append(sol)
        if events is not None:
            g_new = [ev(t, np.array(y)) if args is None else ev(t, np.array(y), *args)
                     for ev, _, _ in evs]
            found = []
            for k, (ev, term, direction) in enumerate(evs):
                a, b = g_old[k], g_new[k]
                up = a <= 0 <= b and a != b
                down = a >= 0 >= b and a != b
                if (direction > 0 and up) or (direction < 0 and down) or (direction == 0 and (up or down)):
                    gk = ev if args is None else (lambda tt, yy, ev=ev: ev(tt, yy, *args))
                    root = _find_root(lambda tt, yy: gk(tt, np.array(yy)), sol.at, t_old, t)
                    found.append((root, k))
            found.sort(key=lambda e: e[0] * solver.direction)
            terminate = False
            for root, k in found:
                ev, term, direction = evs[k]
                t_events[k].append(root)
                y_events[k].append(sol.at(root))
                counts[k] += 1
                if term and counts[k] >= term:
                    terminate = True
                    t = root
                    y = sol.at(root)
                    break
            g_old = g_new
            if terminate:
                status = 1
        if t_eval is None:
            ts.append(t)
            ys.append(y)
        else:
            if solver.direction > 0:
                j = t_eval_i
                while j < len(t_eval) and t_eval[j] <= t:
                    j += 1
            else:
                j = t_eval_i
                while j < len(t_eval) and t_eval[j] >= t:
                    j += 1
            for v in t_eval[t_eval_i:j]:
                ts.append(v)
                ys.append(sol.at(v))
            t_eval_i = j
    message = _MESSAGES.get(status, 'Required step size is less than spacing between numbers.')
    dt = np.complex if cplx else np.float
    Y = np.array(ys, dtype=dt).transpose() if ys else np.zeros((len(y0l), 0))
    res = OdeResult(t=np.array(ts), y=Y,
                         sol=OdeSolution([interpolants[0].t_old] + [s.t for s in interpolants],
                                         interpolants, cplx) if dense_output and interpolants
                         else None,
                         t_events=[np.array(e) for e in t_events] if events is not None else None,
                         y_events=[np.array(e, dtype=dt) for e in y_events] if events is not None
                         else None,
                         nfev=solver.nfev, njev=0, nlu=0, status=status, message=message,
                         success=status >= 0)
    return res


def odeint(func, y0, t, args=(), Dfun=None, col_deriv=0, full_output=0, ml=None, mu=None,
           rtol=None, atol=None, tcrit=None, h0=0.0, hmax=0.0, hmin=0.0, ixpr=0, mxstep=0,
           mxhnil=0, mxordn=12, mxords=5, printmessg=0, tfirst=False):
    t = [float(v) for v in asfloat(t).flatten().tolist()]
    if not isinstance(args, tuple):
        args = (args,)
    if tfirst:
        f = lambda tt, y: func(tt, y, *args)
    else:
        f = lambda tt, y: func(y, tt, *args)
    rtol = 1.49012e-8 if rtol is None else rtol
    atol = 1.49012e-8 if atol is None else atol
    opts = {'rtol': rtol, 'atol': atol}
    if hmax:
        opts['max_step'] = hmax
    if len(t) == 1 or t[-1] == t[0]:
        y = np.array([_as_list(y0, False)] * len(t))
        return (y, {'message': 'Integration successful.'}) if full_output else y
    r = solve_ivp(f, (t[0], t[-1]), y0, method='DOP853', t_eval=t, **opts)
    y = r.y.transpose()
    if full_output:
        return y, {'nfe': r.nfev, 'message': 'Integration successful.' if r.success else
                   r.message}
    return y
