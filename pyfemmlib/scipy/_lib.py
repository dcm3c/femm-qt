# SPDX-License-Identifier: BSD-3-Clause AND MIT
# Parts adapted from SciPy 1.18.1 (scipy/optimize/_optimize.py OptimizeResult),
# Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy Developers; see
# LICENSE.txt in this directory. femm-qt's changes: Copyright (C) 2026 David
# Meeker and contributors, MIT.
#
# _lib.py -- what the scipy submodules share: the result object, the warning
# scipy prints, and the conversions between scipy's N-D arguments and the 1-D
# and 2-D arrays the built-in numpy (ulab) holds.

import sys
import numpy as np

LinAlgError = np.linalg.LinAlgError


class OptimizeResult(dict):
    # scipy's result object: a dict whose keys are also attributes.
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)

    def __repr__(self):
        if not self:
            return self.__class__.__name__ + "()"
        order = ['message', 'success', 'status', 'fun', 'funl', 'x', 'xl',
                 'col_ind', 'nit', 'lower', 'upper', 'eqlin', 'ineqlin',
                 'converged', 'flag', 'function_calls', 'iterations', 'root']
        keys = [k for k in order if k in self] + \
               sorted([k for k in self.keys() if k not in order])
        m = max([len(k) for k in keys]) + 1
        # padded by hand: the interpreter's str has no rjust (printing a result
        # raised AttributeError until 27 Nov 2026). Values by str(), as scipy's
        # _dict_formatter gives them (message: text, not 'text').
        return "\n".join([" " * (m - len(k)) + k + ": " + str(self[k]).replace("\n", "\n" + " " * (m + 2))
                          for k in keys])

    # print() of a dict subclass prints the dict in the interpreter unless the
    # class gives its own __str__; in CPython it falls through to __repr__
    def __str__(self):
        return self.__repr__()

    def __dir__(self):
        return list(self.keys())


def warn(msg, category="RuntimeWarning"):
    # scipy warns through the warnings module, which prints the category and
    # the message on stderr; the interpreter has no warnings module.
    try:
        sys.stderr.write("%s: %s\n" % (category, msg))
    except Exception:
        print("%s: %s" % (category, msg))


def is_array(a):
    return hasattr(a, "shape") and hasattr(a, "dtype")


def is_complex(a):
    if is_array(a):
        return a.dtype == np.complex
    if isinstance(a, complex):
        return True
    if isinstance(a, (list, tuple)):
        for e in a:
            if is_complex(e):
                return True
    return False


def asfloat(a):
    # An array of floats (or complex): integers and Booleans compute as float,
    # as scipy does.
    if is_array(a):
        if a.dtype == np.float or a.dtype == np.complex:
            return a
        return np.array(a, dtype=np.float)
    if is_complex(a):
        return np.array(a, dtype=np.complex)
    return np.array(a, dtype=np.float)


def ndim(a):
    if is_array(a):
        return len(a.shape)
    if isinstance(a, (list, tuple)):
        return 1 + (ndim(a[0]) if len(a) else 0)
    return 0


def check_rank(a, most, what):
    if len(a.shape) > most:
        raise NotImplementedError("%s: arrays of more than %d dimensions are not supported"
                                  % (what, most))


def rows(y, axis):
    # y (1-D or 2-D) as a 2-D array with `axis` last, and a function that
    # turns a row-wise result (1-D, one value per row) back into scipy's:
    # a scalar for a 1-D y, a 1-D array for a 2-D one.
    nd = len(y.shape)
    check_rank(y, 2, "axis")
    if axis < 0:
        axis += nd
    if axis < 0 or axis >= nd:
        raise ValueError("axis %d is out of bounds for array of dimension %d" % (axis, nd))
    if nd == 1:
        return y.reshape((1, y.shape[0])), (lambda r: r[0])
    if axis == 0:
        return y.transpose(), (lambda r: r)
    return y, (lambda r: r)


def scalar(x):
    # A result scipy returns as a numpy scalar: a Python float (or complex).
    if is_array(x):
        if x.dtype == np.complex:
            return complex(x[0]) if len(x.shape) else complex(x)
        return float(x[0]) if len(x.shape) else float(x)
    return x


def refuse(what, name, value, default):
    if value is not default:
        raise NotImplementedError("%s: %s= is not supported" % (what, name))


def banded_solve(rows, b):
    # Solve A x = b for a banded A given as sparse rows (row i a dict
    # column -> value), by Gaussian elimination with partial pivoting as
    # LAPACK's gbsv does (the first largest pivot in the column); b a list of
    # scalars, real or complex. O(n * band^2), plain Python: fast for the
    # tridiagonal and B-spline systems it is used for.
    n = len(rows)
    kl = 0
    for i, r in enumerate(rows):
        if r:
            kl = max(kl, i - min(r.keys()))
    b = list(b)
    for k in range(n):
        p = k
        best = abs(rows[k].get(k, 0.0))
        for r in range(k + 1, min(n, k + kl + 1)):
            v = abs(rows[r].get(k, 0.0))
            if v > best:
                best, p = v, r
        if best == 0.0:
            raise LinAlgError('singular matrix')
        if p != k:
            rows[k], rows[p] = rows[p], rows[k]
            b[k], b[p] = b[p], b[k]
        rk = rows[k]
        piv = rk[k]
        for r in range(k + 1, min(n, k + kl + 1)):
            rr = rows[r]
            v = rr.get(k)
            if v is None:
                continue
            del rr[k]
            if v == 0:
                continue
            f = v / piv
            for c, a in rk.items():
                if c > k:
                    rr[c] = rr.get(c, 0.0) - f * a
            b[r] = b[r] - f * b[k]
    x = [0.0] * n
    for k in range(n - 1, -1, -1):
        s = b[k]
        for c, a in rows[k].items():
            if c > k:
                s = s - a * x[c]
        x[k] = s / rows[k][k]
    return x
