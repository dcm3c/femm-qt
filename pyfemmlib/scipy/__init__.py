# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# scipy for femm-qt's built-in Python: scipy's names, signatures, defaults,
# results and errors, so that scipy code pasted into a femm script runs and
# gives scipy's answer. Parts are adapted from SciPy 1.18.1 (BSD-3-Clause,
# LICENSE.txt in this directory); each file says which. Underneath are the
# built-in numpy (ulab, plus femm-qt's LAPACK) and C kernels in libfemm.
#
# The submodules load when first used, as scipy's do: `import scipy` costs
# nothing, and `scipy.optimize`, `from scipy import optimize` and
# `import scipy.optimize` all work.

__version__ = '1.18.1'   # the scipy whose API this follows

_submodules = ('constants', 'fft', 'integrate', 'interpolate', 'linalg', 'optimize',
               'signal', 'special')


def __getattr__(name):
    if name in _submodules:
        m = __import__('scipy.' + name, None, None, (name,))
        globals()[name] = m
        return m
    raise AttributeError("module 'scipy' has no attribute '%s'" % name)


def __dir__():
    return list(_submodules) + ['__version__']
