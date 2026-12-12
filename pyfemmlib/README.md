# pyfemmlib — femm-qt's own Python modules

Pure-Python modules written for femm-qt itself, staged into `bin/python/`
(which `init_py()` puts on `sys.path`) by the `femm_pyfemmlib` CMake target
(`libfemm/CMakeLists.txt`). Every installer ships `bin/python/` whole, so a
module here needs no packaging change, only a line in that target.

This is not `pylib/`: that directory is for standard-library modules the
interpreter lacks (CPython's names, CPython's behaviour), part of them vendored
from micropython-lib and checked by `pylib/tests/license_audit.py`. Nothing
here is vendored; everything is MIT, femm-qt's own, except `scipy/`, which is
adapted from SciPy and says so (below).

Modules here are written for the built-in interpreter (and, where they can be,
for CPython alike):
plain classes, lists, dicts and `%`-formatting; no `dataclasses`, `typing` or
`enum`, no `NotImplemented`, no format specs that depend on `__format__`
(`pylib/README.md` lists what MicroPython lacks).

## scipy

What `import scipy` gives a script: scipy's names, signatures, defaults,
results and errors over the built-in numpy, so that scipy code pasted into a
script runs and gives scipy's answer. Submodules load on first use, as
scipy's do: `constants`, `fft`, `integrate`, `interpolate`, `linalg`,
`optimize`, `signal`, `special`. (`fft` is scipy's names, signatures and
`norm=` over `numpy.fft`'s fourteen functions, checked case by case against
scipy in `testing/ScipyFftTest.py`; and the cosine and sine transforms `dct`,
`idct`, `dst`, `idst`, types 1 to 4, with `dctn` and its kin, each worked out
there from one FFT and held to scipy, to FFTW's and MATLAB's reference
results and to scipy's own property tests in `testing/ScipyDctTest.py`.)

Unlike the rest of this directory, much of it is SciPy's code (BSD 3-clause,
`scipy/LICENSE.txt`): its Python adapted to the arrays the built-in numpy
holds, and its compiled parts (QUADPACK, the C root finders, the spline and
filter loops) translated statement for statement. Each file's header says
which parts, under `SPDX-License-Identifier: BSD-3-Clause AND MIT`.
`constants.py` and `_rk_tableaux.py` are generated from CPython's scipy (the
generators are named in their headers). `special` is computed in C++ by xsf,
the library scipy.special is built on (`third_party/xsf`, `libfemm/
py_special.cpp`).

MINPACK's Levenberg-Marquardt is here, transcribed from the Fortran
(`_lsq.py`, `_lmdif`): leastsq, curve_fit and least_squares(method='lm') run
it as scipy runs them, and on NIST's StRD problems they succeed and fail
exactly where scipy does (`testing/FitReferenceTest.py`).

Where scipy calls other code that is not here -- L-BFGS-B, SLSQP, MINPACK's
hybrd, the implicit ODE solvers, FITPACK's smoothing splines, elliptic filter
design -- the built-in version either solves the same problem by another
route and says so in the file (least_squares with bounds and fsolve use a
simpler Levenberg-Marquardt; odeint is DOP853 at odeint's tolerances), or
refuses with NotImplementedError naming what is built in. It never silently
answers a different question.

Checked against CPython's scipy 1.18.1 by `testing/ScipyTest.py`.
