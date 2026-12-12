// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// py_init_script.cpp - embedded Python init script.
// Run once at the end of init_py().
//
// Notes on the port:
//  - Complex-aware math: top-level sqrt/sin/.../exp dispatch to cmath for a
//    complex argument, else math (matching the old C overloads which used the
//    CComplex transcendentals for complex args and the C library for reals).
//    abs/max/min use Python builtins (abs already returns complex magnitude).
//    atan2 uses the real parts only, matching CComplex::atan2.
//  - I, pi, PI, Complex, Re/Im/re/im, conj, arg are bound at the C level in
//    init_py() (py_state.cpp), not here.
//  - per-physics drawarc/drawline/drawrectangle helpers wrap the bound
//    addnode/addsegment/addarc editor commands.
//  - makeABC (improvised asymptotic boundary conditions) is NOT here: it is
//    native C++ in femm_makeabc.cpp, bound as mi_/ei_/ci_/hi_makeABC in the
//    per-physics editor files and shared with the Lua tree.
//
// Why this is exec'd as a C-string and deliberately NOT frozen as a .mpy:
// The script is run with exec_python() into the SHARED global namespace, so its
// functions and module-scope code see the names bound at the C level in
// init_py() -- e.g. PI at module scope (Pi/pi/uo/Oersted), exp() used by AWG,
// and the draw helpers calling the bound mi_addnode/etc. A frozen module imports
// into its OWN namespace, and the functions it defines capture THAT namespace as
// __globals__, so they would no longer see PI/exp/mi_addnode/... --
// `from _femm_init import *` would fail at import (module-scope PI) and the draw
// helpers would NameError at call time. Freezing would buy a few ms of one-time
// compile and a few KB of GC heap (negligible on desktop; it only matters for
// MCU flash/RAM), in exchange for re-architecting how the C-bound names share a
// namespace with this script, building mpy-cross, and wiring frozen_content.c
// through the embed regen. Not worth it -- exec-into-globals is simple/correct.
//
// The exception is the numpy/scipy proxy, PY_NUMPY_PROXY_SCRIPT at the end of
// this file (29 Nov 2026): it needs none of those names, and its several
// hundred private helpers in the shared namespace were every script's globals,
// so a script defining one of them (_dtname, say) broke numpy for itself. This
// script runs it in a copy of its namespace instead; testing/
// ProxyNamespaceTest.py holds that.
#include "py_init_script.h"

const char *PY_INIT_SCRIPT = R"PYSRC(
# math is bound twice on purpose (import is cached -> same module object, no
# double load): `_math` is the private alias the wrappers below use for the real
# fast-path -- underscored so a user rebinding `math` in the shared global
# namespace can't break sqrt/sin/... -- while public `math`/`cmath` let users
# reach for `math.sqrt(2)` / `cmath.sqrt(-1)` out of Python habit.
import math as _math
import math, cmath

# Make the familiar CPython incantations `import numpy as np` / `import scipy`
# resolve to ulab's numpy/scipy. MicroPython can't do dotted `import ulab.numpy`,
# so we alias the modules into sys.modules; a later `import numpy` then finds
# them already "loaded". Nothing is pre-bound -- you still type the import, it
# just does the right thing. Guarded so a build without ulab still inits.
# The numpy and scipy proxy runs in a namespace of its own (29 Nov 2026). This
# script shares the scripts' global namespace -- deliberately, see the head of
# this file -- so the proxy's private helpers (_dtname, _A, _ipair and about a
# thousand more) used to be every script's globals too, and a script that
# defined one of those names (NumpyAdditionsTest's harness has a _dtname)
# broke numpy for itself. The proxy (PY_NUMPY_PROXY_SCRIPT, below) needs only
# what is bound before this point -- the C kernels init_py() registers, math
# and cmath -- so it runs in a copy of the namespace as it stands here, and
# publishes through sys.modules (numpy, scipy) and the one name taken below.
# init_py() binds its source as _femm_numpy_proxy_src for this exec only.
#
# The proxy runs on first use, not here (5 Dec 2026). It is 300 kB of source,
# 23 ms to parse and compile, and it ran at every start of the engine whether
# or not the script touched numpy -- most of the start-up time. Until it is
# wanted, sys.modules['numpy'] is the stand-in below:
#   * `import numpy` (any form) calls its __lazy_load__ (MicroPython patch 26),
#     which runs the proxy and returns the real numpy, so a script never holds
#     the stand-in;
#   * the C side reaches numpy by attribute, through sys.modules['numpy'] (an
#     array method, a.sum(), on an array from a bulk getter in a script that
#     imported nothing): __getattr__ loads it the same way;
#   * `clinalg`, the back-compat global, is a second stand-in for numpy.linalg.
# While the proxy runs, the stand-in is out of sys.modules, so the proxy sees
# what it always saw there: no numpy yet.
_femm_proxy_ns = dict(globals())
del _femm_proxy_ns['_femm_numpy_proxy_src']
import sys as _lz_sys
class _LazyNumpy:
    def __init__(self, st, sub):
        self._lz_st = st                 # [source, namespace, the numpy stand-in]
        self._lz_sub = sub               # None, or the attribute of numpy to serve
    def __lazy_load__(self):
        st = self._lz_st
        if st[0] is not None:
            src, ns = st[0], st[1]
            st[0] = None
            st[1] = None
            if _lz_sys.modules.get('numpy') is st[2]:
                del _lz_sys.modules['numpy']
            exec(src, ns)
        m = _lz_sys.modules.get('numpy')
        if m is None or m is st[2]:
            raise ImportError("no module named 'numpy'")
        return getattr(m, self._lz_sub) if self._lz_sub else m
    def __getattr__(self, k):
        return getattr(self.__lazy_load__(), k)
try:
    import ulab as _lz_ulab              # no ulab, no numpy: leave `import numpy` to fail
    del _lz_ulab
    _lz_st = [_femm_numpy_proxy_src, _femm_proxy_ns, None]
    _lz_st[2] = _LazyNumpy(_lz_st, None)
    _lz_sys.modules['numpy'] = _lz_st[2]
    clinalg = _LazyNumpy(_lz_st, 'linalg')    # back-compat: clinalg.eig(), etc.
    del _lz_st
except ImportError:
    pass
del _femm_proxy_ns, _femm_numpy_proxy_src

# --- pyfemm drop-in compatibility ------------------------------------------
# Let "import femm; femm.ei_..." scripts (and the pyfemm examples) run unchanged
# in-process. openfemm/closefemm are connection-lifecycle no-ops here -- we ARE
# femm, and closefemm must NOT exit the GUI. The `femm` module is a proxy whose
# attribute lookups resolve to the global FEMM commands (which live in this one
# shared namespace), so femm.ei_drawrectangle / from femm import X / bare
# ei_drawrectangle all work.
def openfemm(*a, **k):  pass
def closefemm(*a, **k): pass
import sys as _fsys
class _FemmProxy:
    def __getattr__(self, k):
        try:
            return globals()[k]
        except KeyError:
            raise AttributeError(k)
_fsys.modules['femm'] = _FemmProxy()
del _fsys

# --- complex-aware elementary functions (override builtins/promoted names) ---
# Each works for real AND complex arguments, matching original FEMM (where every
# number was complex). A real, in-domain argument takes the real fast-path and
# returns a real (so trig coordinates etc. stay float and flow into the bound
# double-typed editor calls). Complex arguments -- and out-of-domain reals like
# sqrt(-1), log(-1), asin(2) -- promote to complex via the CComplex
# transcendentals bound in init_py (_csqrt/_csin/...), the same math OF used.
# The strict, real-only forms remain available as math.* (e.g. math.sqrt raises).
def _cx(realfn, cplxfn, x):
    if isinstance(x, complex):
        return cplxfn(x)
    if realfn is not None:
        try: return realfn(x)
        # out of the real domain, or past the float range -> promote. math
        # raises OverflowError for an overflow since 29 Nov 2026 (MicroPython
        # patch 21, CPython's rule; it was ValueError), and these keep FEMM's
        # convention of answering, as CComplex does (exp(1000) is inf)
        except (ValueError, OverflowError): pass
    r = cplxfn(x)                       # CComplex result for a real argument
    return r.real if r.imag == 0 else r

def sqrt(x): return _cx(_math.sqrt, _csqrt, x)
def log(x):  return _cx(_math.log,  _clog,  x)
def exp(x):  return _cx(_math.exp,  _cexp,  x)
def sin(x):  return _cx(_math.sin,  _csin,  x)
def cos(x):  return _cx(_math.cos,  _ccos,  x)
def tan(x):  return _cx(_math.tan,  _ctan,  x)
def asin(x): return _cx(_math.asin, _casin, x)
def acos(x): return _cx(_math.acos, _cacos, x)
# sinh/cosh/tanh/log10 once went through CComplex for every argument, because
# math had none of them. That cost digits: sinh(1e-10) came back 1.0000000827e-10
# (the exp formula cancels for a small argument) and log10(1000) 2.9999999999999996.
# math has them now (MICROPY_PY_MATH_SPECIAL_FUNCTIONS), so a real argument takes
# the real path like the others, and only a complex one goes through CComplex.
def sinh(x): return _cx(_math.sinh, _csinh, x)
def cosh(x): return _cx(_math.cosh, _ccosh, x)
def tanh(x): return _cx(_math.tanh, _ctanh, x)
def log10(x): return _cx(_math.log10, lambda z: _clog(z) / _math.log(10), x)

def atan2(y, x):
    yr = y.real if isinstance(y, complex) else y
    xr = x.real if isinstance(x, complex) else x
    return _math.atan2(yr, xr)

def atan(x, y=None):
    if y is not None:
        return atan2(x, y)
    return _cx(_math.atan, _catan, x)

def pow(a, b):
    if isinstance(a, complex) or isinstance(b, complex):
        return a ** b
    try:               return _math.pow(a, b)
    except (ValueError, OverflowError):          # pow(-8, 1/3) -> complex; an overflow
        return complex(a) ** b                   # answers too (patch 21 made it OverflowError)

# --- cmath: the rest of CPython's names ---------------------------------------
# MicroPython's cmath has cos, sin, exp, log, log10, sqrt, phase, polar and rect,
# and nothing else; a script written for CPython that calls cmath.sinh or
# cmath.asin failed here. Every function is now served from common/complex.cpp and
# complex_cmath.cpp
# (bound above as _csinh and the rest), MicroPython's own included: its sqrt
# went through the polar form (cmath.sqrt(-4) was 1.2e-16+2j) and its log
# squared the magnitude (cmath.log(1e200+1e200j) was inf). They follow C99 and
# CPython, the sign of a zero on a branch cut included, and always return a
# complex, as CPython's do. And they raise where CPython's do (29 Nov 2026, the
# maintainer's choice; they returned the inf or nan): ValueError "math domain
# error" where C99's Annex G signals divide-by-zero or invalid, OverflowError
# "math range error" where it signals overflow -- each function's own rule,
# from cmathmodule.c (log(0), atanh(1), atan(1j), exp(710), cos(inf), rect(1,
# inf), polar of a magnitude past the largest float, ...). FEMM's own complex
# sqrt, log, exp, ... (the globals above) and the solvers still return values.
import sys as _csys
import cmath as _bcmath
_CINF = float('inf')
_CNAN = float('nan')
def _cm(fn):
    return lambda z: complex(fn(complex(z)))
def _cm_fin(v):
    return v == v and v != _CINF and v != -_CINF
def _cm_inf(v):
    return v == _CINF or v == -_CINF
def _cm_domain():
    raise ValueError("math domain error")
def _cm_hyp(fn, kind, rotate=False):
    # cosh, sinh, exp and tanh with CPython's errors, and cos, sin and tan,
    # which CPython computes as cosh, sinh and tanh of i z (rotate): a
    # nonfinite argument is a ValueError where an infinite imaginary part
    # meets a real part that is not a nan (cosh, sinh), finite or +inf (exp),
    # finite (tanh); a finite one an OverflowError when the result is infinite
    # (all but tanh)
    def f(z):
        z = complex(z)
        w = complex(fn(z))
        x, y = (-z.imag, z.real) if rotate else (z.real, z.imag)
        if not (_cm_fin(x) and _cm_fin(y)):
            if _cm_inf(y) and ((kind == 'ch' and x == x) or (kind == 'exp' and (_cm_fin(x) or x == _CINF))
                               or (kind == 'th' and _cm_fin(x))):
                _cm_domain()
            return w
        if kind != 'th' and (_cm_inf(w.real) or _cm_inf(w.imag)):
            raise OverflowError("math range error")
        return w
    return f
def _cm_atanh(z):
    z = complex(z)
    if _cm_fin(z.real) and abs(z.real) == 1.0 and z.imag == 0.0:
        _cm_domain()                         # atanh(+-1): divide-by-zero
    return complex(_catanh(z))
def _cm_atan(z):
    z = complex(z)
    if _cm_fin(z.imag) and abs(z.imag) == 1.0 and z.real == 0.0:
        _cm_domain()                         # atan(+-1j) = -i atanh(+-1)
    return complex(_catan(z))
def _cm_real(name, v):
    # isclose's tolerances are real numbers, as CPython's (TypeError else)
    if isinstance(v, bool) or isinstance(v, (int, float)):
        return float(v)
    raise TypeError("must be real number, not %s" % type(v).__name__)
def _cm_isinf(z):
    z = complex(z)
    return abs(z.real) == _CINF or abs(z.imag) == _CINF
def _cm_isnan(z):
    z = complex(z)
    return z.real != z.real or z.imag != z.imag
def _cm_isfinite(z):
    return not (_cm_isinf(z) or _cm_isnan(z))
def _cm_isclose(a, b, *, rel_tol=1e-09, abs_tol=0.0):
    rel_tol, abs_tol = _cm_real('rel_tol', rel_tol), _cm_real('abs_tol', abs_tol)
    if rel_tol < 0 or abs_tol < 0:
        raise ValueError("tolerances must be non-negative")
    a, b = complex(a), complex(b)
    if a == b:
        return True
    if _cm_isinf(a) or _cm_isinf(b):
        return False
    d = abs(a - b)
    return d <= rel_tol * abs(b) or d <= rel_tol * abs(a) or d <= abs_tol
_CLN10 = 2.302585092994046
def _cm_log(z, base=None):
    # CPython's: log(0) is a ValueError; with a base, the error is the base's
    # (its own log resets C's errno, so log(0, 2) is -inf + nan i there), and a
    # base whose log is 0 (base 1) a ValueError from the division
    z = complex(z)
    w = complex(_clog(z))
    if base is None:
        if z.real == 0.0 and z.imag == 0.0:
            _cm_domain()
        return w
    b = complex(base)
    wb = complex(_clog(b))
    if (b.real == 0.0 and b.imag == 0.0) or wb == 0:
        _cm_domain()
    return w / wb
def _cm_log10(z):
    z = complex(z)
    if z.real == 0.0 and z.imag == 0.0:
        _cm_domain()
    w = complex(_clog(z))
    return complex(w.real / _CLN10, w.imag / _CLN10)
def _cm_polar(z):
    z = complex(z)
    r = abs(z)
    if _cm_inf(r) and _cm_fin(z.real) and _cm_fin(z.imag):
        raise OverflowError("math range error")
    return r, _math.atan2(z.imag, z.real)
# cmath.rect as CPython's (cmathmodule.c, cmath_rect_impl and rect_special_values,
# 3.13): an infinite r with a finite nonzero phi has its signs from cos and sin;
# the other infinite and nan arguments are the table's. MicroPython's own rect
# (r cos phi + i r sin phi) gave inf+nanj for rect(inf, 0) and nan+nanj for
# rect(0, inf) (CPython: inf+0j, 0j). Where CPython raises (a nonzero r with an
# infinite phi) this raises too (ValueError; it returned the table's nan until
# 29 Nov 2026).
_CM_RECT = None
def _cm_st(d):
    if d != d:
        return 6
    if d in (_CINF, -_CINF):
        return 5 if d > 0 else 0
    if d == 0:
        return 3 if _math.copysign(1.0, d) > 0 else 2
    return 4 if d > 0 else 1
def _cm_rect(r, phi):
    global _CM_RECT
    r, phi = float(r), float(phi)
    fin = lambda v: v == v and v not in (_CINF, -_CINF)
    if not fin(r) or not fin(phi):
        if r in (_CINF, -_CINF) and fin(phi) and phi != 0.0:
            s = 1.0 if r > 0 else -1.0
            return complex(s * _math.copysign(_CINF, _math.cos(phi)), s * _math.copysign(_CINF, _math.sin(phi)))
        if _CM_RECT is None:
            I, N, U = _CINF, _CNAN, _CNAN
            _CM_RECT = [
                [(I, N), (U, U), (-I, 0.0), (-I, -0.0), (U, U), (I, N), (I, N)],
                [(N, N), (U, U), (U, U), (U, U), (U, U), (N, N), (N, N)],
                [(0.0, 0.0), (U, U), (-0.0, 0.0), (-0.0, -0.0), (U, U), (0.0, 0.0), (0.0, 0.0)],
                [(0.0, 0.0), (U, U), (0.0, -0.0), (0.0, 0.0), (U, U), (0.0, 0.0), (0.0, 0.0)],
                [(N, N), (U, U), (U, U), (U, U), (U, U), (N, N), (N, N)],
                [(I, N), (U, U), (I, -0.0), (I, 0.0), (U, U), (I, N), (I, N)],
                [(N, N), (N, N), (N, 0.0), (N, 0.0), (N, N), (N, N), (N, N)]]
        re, im = _CM_RECT[_cm_st(r)][_cm_st(phi)]
        if r != 0.0 and r == r and _cm_inf(phi):
            _cm_domain()                     # CPython: a nonzero r with an infinite phi
        return complex(re, im)
    if phi == 0.0:
        return complex(r, r * phi)            # exact, and the zero signed as r * phi
    return complex(r * _math.cos(phi), r * _math.sin(phi))
class _CmathProxy:
    sqrt  = staticmethod(_cm(_csqrt))
    exp   = staticmethod(_cm_hyp(_cexp, 'exp'))
    log   = staticmethod(_cm_log)
    log10 = staticmethod(_cm_log10)
    sin   = staticmethod(_cm_hyp(_csin, 'ch', True))
    cos   = staticmethod(_cm_hyp(_ccos, 'ch', True))
    tan   = staticmethod(_cm_hyp(_ctan, 'th', True))
    asin  = staticmethod(_cm(_casin))
    acos  = staticmethod(_cm(_cacos))
    atan  = staticmethod(_cm_atan)
    sinh  = staticmethod(_cm_hyp(_csinh, 'ch'))
    cosh  = staticmethod(_cm_hyp(_ccosh, 'ch'))
    tanh  = staticmethod(_cm_hyp(_ctanh, 'th'))
    asinh = staticmethod(_cm(_casinh))
    acosh = staticmethod(_cm(_cacosh))
    atanh = staticmethod(_cm_atanh)
    polar = staticmethod(_cm_polar)
    rect  = staticmethod(_cm_rect)
    isinf    = staticmethod(_cm_isinf)
    isnan    = staticmethod(_cm_isnan)
    isfinite = staticmethod(_cm_isfinite)
    isclose  = staticmethod(_cm_isclose)
    inf  = _CINF
    nan  = _CNAN
    infj = complex(0.0, _CINF)
    nanj = complex(0.0, _CNAN)
    tau  = 2 * _bcmath.pi
    def __getattr__(self, k):
        return getattr(_bcmath, k)
_csys.modules['cmath'] = _CmathProxy()
del _csys

# --- print: CPython's ---
# print() is CPython's (29 Nov 2026): str() of each value, a space between
# them, so print(1.0) is "1.0", print(0.1 + 0.2) "0.30000000000000004" and
# print(3+4j) "(3+4j)". It printed floats with %.14g, a complex without its
# parentheses and a tab between values -- Lua's print, kept from the port --
# so a float looked like an int, two unequal numbers printed alike, and the
# same value printed one way alone and another inside a list.
# It stays a wrapper for what MicroPython's own print lacks: flush=, and a
# file= that is any object with a write() (io.StringIO, pylib's redirects),
# where MicroPython takes only its native streams. With no file it is the
# console's, through MicroPython's print. The TCP wire is not print: it keeps
# its own I* notation (format_complex in py_state.cpp), the IPC contract.
_builtin_print = print
def print(*args, sep=None, end=None, file=None, flush=False):
    if sep is None:
        sep = ' '
    elif not isinstance(sep, str):
        raise TypeError("sep must be None or a string, not %s" % type(sep).__name__)
    if end is None:
        end = '\n'
    elif not isinstance(end, str):
        raise TypeError("end must be None or a string, not %s" % type(end).__name__)
    text = sep.join([str(a) for a in args])
    if file is None:
        _builtin_print(text, end=end)
        return
    file.write(text + end)
    if flush:
        f = getattr(file, 'flush', None)
        if f is not None:
            f()

# --- open() smart wrapper: FEMM document open vs Python file open ---
# One string argument naming a FEMM file opens that document (an input file
# in its editor, a solution file in its postprocessor), as FEMM 4.2's open()
# did; anything else is Python's file open(). To read a solution file as
# text, pass a mode: open("x.ans", "r").
_builtin_open = open
try:
    _femm_open
    _femm_exts = ('.fem', '.fee', '.feh', '.fec', '.ans', '.res', '.anh', '.anc')
    def open(*args, **kwargs):
        if len(args) == 1 and not kwargs and isinstance(args[0], str):
            s = args[0].lower()
            for ext in _femm_exts:
                if s.endswith(ext):
                    return _femm_open(args[0])
        return _builtin_open(*args, **kwargs)
except NameError:
    pass

# --- physical constants ---
Pi  = PI
pi  = PI
uo  = PI * 4.0e-7          # magnetic permeability of free space
muo = uo
eo  = 8.8541878188e-12     # electrical permittivity of free space

# --- unit definitions ---
meter = 1
meters = Meter = Meters = meter

inch = 0.0254
inches = Inch = Inches = inch

cm = 0.01
centimeter = centimeters = Centimeters = Centimeter = cm

mm = 0.001
millimeters = millimeter = Millimeter = Millimeters = milimeter = milimeters = mm

um = 0.000001
micrometer = Micrometer = micrometers = Micrometers = um
micron = Micron = microns = Microns = um

mil = 0.001 * inch
mils = Mils = Mil = mil

Tesla     = 1
mTesla    = 0.001
Gauss     = 0.0001
kGauss    = 0.1
AmpMeter  = 1
kAmpMeter = 1000
Oersted   = 250.0 / PI
kOersted  = 1000.0 * Oersted

# --- AWG wire diameter (mm) ---
def AWG(awg):
    return 8.2514694 * exp(-0.115943 * awg)

# --- per-physics draw helpers ---
def mi_drawarc(x1, y1, x2, y2, tta, dtta):
    mi_addnode(x1, y1); mi_addnode(x2, y2); mi_addarc(x1, y1, x2, y2, tta, dtta)
def mi_drawline(x1, y1, x2, y2):
    mi_addnode(x1, y1); mi_addnode(x2, y2); mi_addsegment(x1, y1, x2, y2)
def mi_drawrectangle(x1, y1, x2, y2):
    mi_drawline(x1, y1, x2, y1); mi_drawline(x2, y1, x2, y2)
    mi_drawline(x2, y2, x1, y2); mi_drawline(x1, y2, x1, y1)

def ei_drawarc(x1, y1, x2, y2, tta, dtta):
    ei_addnode(x1, y1); ei_addnode(x2, y2); ei_addarc(x1, y1, x2, y2, tta, dtta)
def ei_drawline(x1, y1, x2, y2):
    ei_addnode(x1, y1); ei_addnode(x2, y2); ei_addsegment(x1, y1, x2, y2)
def ei_drawrectangle(x1, y1, x2, y2):
    ei_drawline(x1, y1, x2, y1); ei_drawline(x2, y1, x2, y2)
    ei_drawline(x2, y2, x1, y2); ei_drawline(x1, y2, x1, y1)

def ci_drawarc(x1, y1, x2, y2, tta, dtta):
    ci_addnode(x1, y1); ci_addnode(x2, y2); ci_addarc(x1, y1, x2, y2, tta, dtta)
def ci_drawline(x1, y1, x2, y2):
    ci_addnode(x1, y1); ci_addnode(x2, y2); ci_addsegment(x1, y1, x2, y2)
def ci_drawrectangle(x1, y1, x2, y2):
    ci_drawline(x1, y1, x2, y1); ci_drawline(x2, y1, x2, y2)
    ci_drawline(x2, y2, x1, y2); ci_drawline(x1, y2, x1, y1)

def hi_drawarc(x1, y1, x2, y2, tta, dtta):
    hi_addnode(x1, y1); hi_addnode(x2, y2); hi_addarc(x1, y1, x2, y2, tta, dtta)
def hi_drawline(x1, y1, x2, y2):
    hi_addnode(x1, y1); hi_addnode(x2, y2); hi_addsegment(x1, y1, x2, y2)
def hi_drawrectangle(x1, y1, x2, y2):
    hi_drawline(x1, y1, x2, y1); hi_drawline(x2, y1, x2, y2)
    hi_drawline(x2, y2, x1, y2); hi_drawline(x1, y2, x1, y1)
)PYSRC";

// The numpy and scipy proxy: run by PY_INIT_SCRIPT in a namespace of its own
// (see the comment where it is run). Its line numbers in a traceback count
// from the top of this string, file "<string>".
const char *PY_NUMPY_PROXY_SCRIPT = R"PYSRC(
try:
    import sys as _sys
    from ulab import numpy as _unp, scipy as _uscipy

    # Complex linear algebra. ulab's numpy.linalg and numpy.dot reject complex
    # dtype (and ulab's eig is real-symmetric only); the _clinalg_* C kernels
    # (fullmatrix.cpp, registered as globals before this script runs) provide
    # general complex eig/qr/svd/solve/inv/det/dot/pinv/cond/rank/norm. Since
    # ulab's numpy is a read-only module that can't be patched in place, we
    # publish a thin proxy as `numpy`: it forwards everything to ulab but
    # overrides linalg.* and dot with the complex-capable kernels.
    #
    # _asc coerces to a fresh dense complex ndarray (a list/tuple is built
    # first). The conversion is ulab's own, element by element: a complex array
    # is copied as it is, a real one converted value for value. (It multiplied
    # by (1+0j) until 28 Nov 2026, which is not exact: an infinity times 0j is
    # nan, so inf+infj came out nan+nanj and a real inf got a nan imaginary
    # part.)
    def _asc(a):
        m = a if hasattr(a, 'dtype') else _array(a)
        return _unp.array(m, dtype=_unp.complex)

    # numpy.linalg is LAPACK (libfemm/dense_linalg.cpp, numpy's lapack_lite),
    # called as numpy calls it: the d routines for a real matrix, the z
    # routines for a complex one, so that real input gives a real result and
    # complex a complex one, as in numpy. (Until 26 Nov 2026 real input went to
    # ulab's own kernels where it had them and through the complex kernels
    # otherwise; inv([[1,2],[3,4]]) came out exactly -2 where numpy, and now
    # this, gives -1.9999999999999996 -- the point is to agree with numpy.)
    # The signatures and defaults are numpy's: qr's mode='reduced', svd's
    # full_matrices=True, lstsq's and pinv's rcond. An argument that is not
    # implemented is refused, never ignored. A singular matrix, one that is not
    # positive definite, or an iteration that does not converge raises
    # numpy.linalg.LinAlgError, which is a ValueError, as numpy's is.
    #
    # eig/eigvals/roots stay complex for real input: a real matrix can have
    # genuinely complex eigenvalues (numpy narrows to real when every one
    # happens to be real; this does not).
    def _isreal(a):
        if hasattr(a, 'dtype'):
            return int(a.dtype) != int(_unp.complex)
        if isinstance(a, (list, tuple)):
            for e in a:
                if not _isreal(e):
                    return False
            return True
        return not isinstance(a, complex)
    def _re(x):
        if isinstance(x, tuple):
            return tuple(_re(e) for e in x)
        return x.real if hasattr(x, 'real') else x

    # numpy.linalg.LinAlgError, named as numpy names it (a class statement would
    # put the name in every script's namespace, which this one shares)
    _LinAlgError = type("LinAlgError", (ValueError,), {})
    def _la(fn, *args):
        # a _clinalg_* call; its RuntimeError is numpy's LinAlgError
        try:
            return fn(*args)
        except RuntimeError as e:
            raise _LinAlgError(str(e))
    def _arr(a):
        return a if hasattr(a, 'dtype') else _array(a)
    _EPS = 2.220446049250313e-16
    _NOVALUE = object()

    def _eig(a):
        return _la(_clinalg_eig, _asc(a))
    def _eigvals(a):
        return _eig(a)[0]
    def _eigh(a, UPLO='L'):
        return _la(_clinalg_eigh, _arr(a), UPLO, True)
    def _eigvalsh(a, UPLO='L'):
        return _la(_clinalg_eigh, _arr(a), UPLO, False)
    def _qr(a, mode='reduced'):
        if mode == 'raw':
            raise NotImplementedError("qr(): mode='raw' is not supported")
        return _la(_clinalg_qr, _arr(a), mode)
    def _finite_or(a, what):
        # LAPACK's SVD does not converge on an inf or a nan, and numpy says
        # so; the kernel here returned zeros (the full replay, 29 Nov 2026)
        z = _flatc(a) if hasattr(a, 'shape') else a
        for i in range(len(z)):
            v = z[i]
            if v != v or v in (_INF, -_INF) or (isinstance(v, complex) and
                    (v.real in (_INF, -_INF) or v.imag in (_INF, -_INF))):
                raise _LinAlgError(what)
    def _svd(a, full_matrices=True, compute_uv=True, hermitian=False):
        if hermitian:
            raise NotImplementedError("svd(): hermitian=True is not supported")
        a = _arr(a)
        _finite_or(a, "SVD did not converge")
        return _la(_clinalg_svd, a, bool(full_matrices), bool(compute_uv))
    def _svdvals(x):
        return _svd(x, compute_uv=False)
    def _solve(a, b):
        return _la(_clinalg_solve, _arr(a), _arr(b))
    def _inv(a):
        return _la(_clinalg_inv, _arr(a))
    def _det(a):
        return _la(_clinalg_det, _arr(a))
    def _slogdet(a):
        return _la(_clinalg_slogdet, _arr(a))
    def _cholesky(a, upper=False):
        return _la(_clinalg_cholesky, _arr(a), 'U' if upper else 'L')
    def _pinv(a, rcond=None, hermitian=False, rtol=_NOVALUE):
        if hermitian:
            raise NotImplementedError("pinv(): hermitian=True is not supported")
        a = _arr(a)
        _finite_or(a, "SVD did not converge")
        if rcond is not None and rtol is not _NOVALUE:
            raise ValueError("`rtol` and `rcond` can't be both set.")
        if rtol is not _NOVALUE:
            rc = rtol if rtol is not None else max(a.shape) * _EPS
        else:
            rc = rcond if rcond is not None else 1e-15      # numpy's default
        return _la(_clinalg_pinv, a, float(rc))
    def _cond(x, p=None):
        if p not in (None, 2):
            raise NotImplementedError("cond(): only p=None (2-norm) is supported")
        s = _svd(x, compute_uv=False)
        return float(s[0]) / float(s[-1]) if float(s[-1]) != 0 else _INF
    def _rank(A, tol=None, hermitian=False, rtol=None):
        if tol is not None and rtol is not None:
            raise ValueError("`tol` and `rtol` can't be both set.")
        if hermitian:
            raise NotImplementedError("matrix_rank(): hermitian=True is not supported")
        A = _arr(A)
        if len(A.shape) < 2:
            return 0 if bool(_unp.all(A == 0)) else 1
        S = _svd(A, compute_uv=False)
        if tol is None:
            if rtol is None:
                rtol = max(A.shape) * _EPS
            tol = float(_unp.max(S)) * rtol if len(S) else 0.0
        return sum(1 for k in range(len(S)) if float(S[k]) > tol)
    def _norm(a):     return _clinalg_norm(_asc(a))
    def _dot(a, b):
        if _isreal(a) and _isreal(b):
            # lists through numpy's list rules (ints: int32), not ulab's
            return _unp.dot(a if hasattr(a, 'dtype') else _array(a),
                            b if hasattr(b, 'dtype') else _array(b))
        return _clinalg_dot(_asc(a), _asc(b))

    def _lstsq(a, b, rcond=None):
        """numpy's lstsq (gelsd): (solution, residuals, rank, singular values).
        rcond=None is numpy 2's default, eps * max(M, N). The residuals are the
        squared 2-norm of each column of b - a x, and an EMPTY array when the
        rank is below N or M <= N, as numpy gives them."""
        a, b = _arr(a), _arr(b)
        _finite_or(a, "SVD did not converge in Linear Least Squares")
        m, n = a.shape[0], a.shape[1]
        if rcond is None:
            rcond = _EPS * max(m, n)
        x, sv, rk = _la(_clinalg_lstsq, a, b, float(rcond))
        if rk == n and m > n:
            r = b - _dot(a, x)
            if len(r.shape) == 1:
                t = 0.0
                for k in range(len(r)):
                    t += abs(r[k]) ** 2
                res = _unp.array([t])
            else:
                res = _unp.array([sum(abs(r[i][j]) ** 2 for i in range(r.shape[0]))
                                  for j in range(r.shape[1])])
        else:
            res = _unp.zeros(0)
        return (x, res, rk, sv)

    def _polyfit(x, y, deg, rcond=None, full=False, w=None, cov=False):
        """numpy's polyfit: least squares on the Vandermonde matrix (built by
        repeated multiplication, as numpy's vander does), its columns scaled to
        unit norm first, solved by lstsq (gelsd). ulab's own polyfit forms the
        normal equations, which square the condition number and lose half the
        digits of a high-degree fit."""
        order = int(deg) + 1
        if cov:
            if cov != 'unscaled' and len(_flat(_arr(x))) <= order:
                raise ValueError("the number of data points must exceed order to scale the covariance matrix")
            raise NotImplementedError("polyfit(): cov= is not supported")
        if order < 1:
            raise ValueError("expected deg >= 0")
        x = _arr(x) * 1.0
        y = _arr(y) * 1.0
        if len(x.shape) != 1:
            raise TypeError("expected 1D vector for x")
        if len(x) == 0:
            raise TypeError("expected non-empty vector for x")
        if len(y.shape) < 1 or len(y.shape) > 2:
            raise TypeError("expected 1D or 2D array for y")
        if x.shape[0] != y.shape[0]:
            raise TypeError("expected x and y to have same length")
        if rcond is None:
            rcond = len(x) * _EPS
        cols = [x * 0.0 + 1.0]
        for k in range(1, order):
            cols.append(cols[-1] * x)
        cols.reverse()                                   # highest power first
        lhs = _unp.concatenate(tuple(c.reshape((len(x), 1)) for c in cols), axis=1)
        rhs = y
        if w is not None:
            w = _arr(w) * 1.0
            if len(w.shape) != 1:
                raise TypeError("expected a 1-d array for weights")
            if w.shape[0] != y.shape[0]:
                raise TypeError("expected w and y to have the same length")
            lhs = lhs * w.reshape((len(w), 1))
            rhs = rhs * w if len(rhs.shape) == 1 else rhs * w.reshape((len(w), 1))
        if _iscplx(lhs):
            scale = _unp.sqrt(_unp.sum(lhs.real * lhs.real + lhs.imag * lhs.imag, axis=0))
        else:
            scale = _unp.sqrt(_unp.sum(lhs * lhs, axis=0))
        lhs = lhs / scale
        c, resids, rank, s = _lstsq(lhs, rhs, rcond)
        c = c / scale if len(c.shape) == 1 else c / scale.reshape((order, 1))
        if full:
            return c, resids, rank, s, rcond
        return c

    def _roots(p):
        """Roots of a polynomial, coefficients highest power first -- the
        eigenvalues of its companion matrix, which is why this belongs next to
        eig rather than anywhere else. Leading zeros are dropped and trailing
        ones become roots at the origin, as numpy does.

        Returns complex, always. numpy hands back a real array when every root
        happens to be real; this proxy's eig is complex throughout and
        collapsing on a zero imaginary part is the thing femm-qt deliberately
        stopped doing everywhere else."""
        c = [complex(v) for v in (p if isinstance(p, (list, tuple)) else _asc(p))]
        nz = [i for i in range(len(c)) if c[i] != 0]
        if not nz:
            return _unp.zeros(0) * (1 + 0j)
        trailing = len(c) - nz[-1] - 1
        c = c[nz[0]:nz[-1] + 1]
        n = len(c) - 1
        r = []
        if n >= 1:
            A = _unp.zeros((n, n)) * (1 + 0j)
            row = _unp.zeros((n,)) * (1 + 0j)
            for j in range(n):
                row[j] = -c[j + 1] / c[0]
            A[0] = row
            for i in range(1, n):
                row = _unp.zeros((n,)) * (1 + 0j)
                row[i - 1] = 1.0
                A[i] = row
            r = [complex(v) for v in _eig(A)[0]]
        out = _unp.zeros(len(r) + trailing) * (1 + 0j)
        for k in range(len(r)):
            out[k] = r[k]
        return out

    def _branch_dtype(x, y):
        # numpy's result dtype for two operands, a Python scalar weak beside
        # an array (NEP 50): kinds bool < int < float; None when ulab's own
        # answer stands (both arrays of different numeric types)
        def kind(v):
            if hasattr(v, 'dtype'):
                if _isboolarr(v):
                    return 0
                return 1 if _isint(v) else 2
            if isinstance(v, (list, tuple)):
                v = _A(v)
                return kind(v)
            if isinstance(v, bool):
                return 0
            if isinstance(v, int):
                return 1
            return 2
        kx, ky = kind(x), kind(y)
        ax = hasattr(x, 'dtype') or isinstance(x, (list, tuple))
        ay = hasattr(y, 'dtype') or isinstance(y, (list, tuple))
        if kx == 0 and ky == 0:
            return _unp.bool
        if ax and ay:
            return None
        if ax or ay:
            arr, ka, ks = (x, kx, ky) if ax else (y, ky, kx)
            arr = _A(arr)
            sc = y if ax else x
            if ks == 1 and ka == 1 and isinstance(sc, int) and not isinstance(sc, bool):
                _int_fill_check(sc, arr.dtype)
            if ks <= ka:
                return _unp.bool if ka == 0 else arr.dtype
            return _unp.int32 if ks == 1 else _unp.float
        # two Python scalars
        k = max(kx, ky)
        return _unp.int32 if k == 1 else (_unp.float if k == 2 else _unp.bool)
    def _where(*args):
        """numpy's where does two different jobs. With three arguments it
        selects element-wise, which ulab implements; with one it is simply
        nonzero(), which ulab also implements -- but ulab's where demands three,
        so the one-argument form (the more common of the two in real code) was
        raising a TypeError about positional arguments."""
        if len(args) == 1:
            return _unp.nonzero(args[0])
        if len(args) == 3:
            c, x, y = args
            if not (_hascomplex(x) or _hascomplex(y) or
                    (hasattr(x, 'dtype') and int(x.dtype) == int(_unp.complex)) or
                    (hasattr(y, 'dtype') and int(y.dtype) == int(_unp.complex))):
                r = _unp.where(*args)
                dt = _branch_dtype(x, y)
                # numpy's result type for the two branches: ulab's where gave
                # uint8 for two bools and for two Python ints (29 Nov 2026)
                return _N().array(r, dtype=dt) if dt is not None else r
            return _where_complex(c, x, y)
        raise ValueError("where() takes either 1 or 3 arguments, got %d"
                         % len(args))

    def _where_complex(c, x, y):
        """where() with a complex x or y, which ulab's refuses ("not
        implemented for complex dtype"; 28 Nov 2026). Selected with a mask,
        not computed: y broadcast to the result's shape, then x written where
        the condition holds. Arithmetic (c*x + (1-c)*y) would turn an infinity
        into nan."""
        c = c if hasattr(c, 'dtype') else _array(c)
        x = x if hasattr(x, 'dtype') or not isinstance(x, (list, tuple)) else _array(x)
        y = y if hasattr(y, 'dtype') or not isinstance(y, (list, tuple)) else _array(y)
        shape = c.shape
        for v in (x, y):
            if hasattr(v, 'dtype') and v.shape != shape:
                # numpy's broadcasting, found the way numpy finds it
                shape = (_unp.zeros(shape) + _unp.zeros(v.shape)).shape
        def full(v):
            if hasattr(v, 'dtype'):
                v = _unp.array(v, dtype=_unp.complex)              # exact copy/conversion
                if v.shape == shape:
                    return v
                # broadcast by adding to -0.0, the exact identity of addition
                # (-0.0 + x is x for every x; +0.0 would turn -0.0 into +0.0)
                return _unp.full(shape, complex(-0.0, -0.0), dtype=_unp.complex) + v
            return _unp.full(shape, complex(v), dtype=_unp.complex)
        mask = c != 0
        if mask.shape != shape:
            mask = (_unp.zeros(shape) + c) != 0
        out = full(y)
        xs = full(x)
        out[mask] = xs[mask]
        return out

    # np.array on a complex Python list ("[[1+2j, 3], ...]") fails in ulab
    # ("can't convert complex to float"). Patch np.array to fall back to building
    # from real+imag parts, which ulab does accept. Re()/Im() (femm globals)
    # split a scalar whether it's real or complex; _split mirrors list nesting.
    def _split(x):
        if isinstance(x, (list, tuple)):
            r = []; i = []
            for e in x:
                er, ei = _split(e); r.append(er); i.append(ei)
            return r, i
        return Re(x), Im(x)
    _INT_DTYPES = (_unp.int8, _unp.uint8, _unp.int16, _unp.uint16, _unp.int32)

    # dtype= the way numpy takes it. ulab's dtypes are small integer codes
    # (np.complex, np.float, ...), and it refused Python's own types --
    # np.zeros(n, dtype=complex), the commonest spelling there is -- with "can't
    # convert type to int". Python's types and numpy's names map to ulab's
    # codes here. int is int32, ulab's widest integer (numpy 1.x on Windows
    # made it int32 too). A name ulab has no type for -- int64, float32 -- is
    # refused by name rather than quietly given another width.
    _DTYPE_OF = {complex: _unp.complex, float: _unp.float, int: _unp.int32,
                 bool: _unp.bool,
                 'complex': _unp.complex, 'complex128': _unp.complex,
                 'float': _unp.float, 'float64': _unp.float, 'int': _unp.int32,
                 'int32': _unp.int32, 'int16': _unp.int16, 'int8': _unp.int8,
                 'uint16': _unp.uint16, 'uint8': _unp.uint8, 'bool': _unp.bool}
    # numpy's short codes for the same types, byte order marks included
    # ('f8', '<f8', 'd', 'i4', 'c16', '?', ...): require(a, 'f8') and friends
    # raised until 28 Nov 2026. Only codes naming a type the engine HAS: the
    # int64 codes ('i8', 'q', 'int_', 'intp', 'p'; 'l', which is either width
    # by platform) and float32's 'f' stay refused, as 'int64' and 'float32'
    # are -- quietly narrowing them would wrap past 2**31 or change the
    # rounding (NumpyProxyTest holds this).
    for _ks, _v in ((('f8', 'd', 'double', 'float64'), _unp.float),
                    (('c16', 'D', 'cdouble', 'complex128'), _unp.complex),
                    (('i4', 'i', 'int32', 'intc'), _unp.int32),
                    (('i2', 'h', 'int16', 'short'), _unp.int16), (('i1', 'b', 'int8', 'byte'), _unp.int8),
                    (('u2', 'H', 'uint16', 'ushort'), _unp.uint16), (('u1', 'B', 'uint8', 'ubyte'), _unp.uint8),
                    (('?', 'b1', 'bool_'), _unp.bool)):
        for _k in _ks:
            _DTYPE_OF[_k] = _v
            for _m in ('<', '=', '|'):
                _DTYPE_OF[_m + _k] = _v
    del _ks, _v, _k, _m
    def _dt(d):
        if isinstance(d, int) and not isinstance(d, bool):
            return d                                 # already one of ulab's codes
        try:
            return _DTYPE_OF[d]
        except (KeyError, TypeError):
            pass
        raise TypeError("data type %r is not available here (numpy is ulab: "
                        "complex, float, int32, int16, int8, uint16, uint8, bool)" % (d,))
    def _dtkw(args, kw, pos):
        # map dtype= and, where the function takes it there, a positional dtype
        if 'dtype' in kw:
            kw['dtype'] = _dt(kw['dtype'])
        if pos is not None and len(args) > pos:
            args = list(args)
            kw['dtype'] = _dt(args.pop(pos))
        return args, kw
    # ulab's functions that take a dtype, and the place numpy gives it among
    # the positional arguments (None: keyword only)
    _DTYPE_FUNCS = {'zeros': 1, 'ones': 1, 'empty': 1, 'full': 2, 'eye': None,
                    'arange': None, 'linspace': None, 'logspace': None,
                    'asarray': 1, 'frombuffer': 1}
    # These four, asked for a complex result, return WRONG VALUES in ulab:
    # arange(4, dtype=complex) came back [0+1j, 2+3j, 0, 0], the real values
    # written two to an element, and eye(3, dtype=complex) all zeros. (It was
    # reachable before as dtype=np.complex.) They are built real and
    # converted, which is exact.
    _DTYPE_VIA_REAL = ('eye', 'arange', 'linspace', 'logspace')
    _dtwrapped = {}
    def _dtwrap(k):
        w = _dtwrapped.get(k)
        if w is None:
            fn = getattr(_unp, k)
            pos = _DTYPE_FUNCS[k]
            via = k in _DTYPE_VIA_REAL
            def w(*args, **kw):
                if k == 'eye':
                    # numpy's eye(N, M=None, k=0, dtype, order, *, device, like):
                    # ulab takes M and k by name only
                    if len(args) > 1:
                        kw['M'] = args[1]
                    if len(args) > 2:
                        kw['k'] = args[2]
                    if len(args) > 3:
                        kw['dtype'] = args[3]
                    args = tuple(args[:1])
                    for drop in ('order', 'device', 'like'):
                        kw.pop(drop, None)
                    if kw.get('M') is None:
                        kw.pop('M', None)
                if k in ('zeros', 'ones', 'empty', 'full'):
                    order = kw.pop('order', 'C')
                    if order not in ('C', 'F', 'K', 'A'):
                        raise ValueError("order must be one of 'C', 'F', 'A', or 'K' (got %r)" % (order,))
                    dev = kw.pop('device', None)
                    if dev not in (None, 'cpu'):
                        raise ValueError("Device not understood. Only \"cpu\" is allowed, but received: %s" % (dev,))
                    lk = kw.pop('like', None)
                    if lk is not None and not hasattr(lk, 'shape'):
                        raise TypeError("The `like` argument must be an array-like that implements the `__array_function__` protocol.")
                    if 'shape' in kw:
                        args = (kw.pop('shape'),) + tuple(args)
                    if args:
                        sh = args[0]
                        dims = [sh] if isinstance(sh, int) else (list(sh) if isinstance(sh, (list, tuple)) else [])
                        tot = 1
                        for d in dims:
                            if isinstance(d, int):
                                tot *= d
                        if tot * 16 > 2 ** 63 - 1 and tot > 2 ** 31:
                            raise ValueError("array is too big; `arr.size * arr.dtype.itemsize` is larger than the maximum possible size.")
                    if k == 'full' and 'fill_value' in kw:
                        args = tuple(args[:1]) + (kw.pop('fill_value'),) + tuple(args[1:])
                args, kw = _dtkw(args, kw, pos)
                if 'dtype' not in kw:
                    if k == 'full':
                        # numpy: the fill value's own type (np.full(3, True) is
                        # Boolean, np.full(2, 7) integer); ulab made it float
                        fv = args[1] if len(args) > 1 else kw.get('fill_value')
                        if isinstance(fv, bool):
                            kw['dtype'] = _unp.bool
                        elif isinstance(fv, int) and -2147483648 <= fv <= 2147483647:
                            kw['dtype'] = _unp.int32
                    if k == 'asarray' and args and isinstance(args[0], (list, tuple)):
                        # numpy's list rules (all bools: bool; ints: int32 here)
                        return _array(args[0])
                    if k == 'arange' and args and all(isinstance(v, int) and not isinstance(v, bool) for v in args) and \
                            all(-2147483648 <= v <= 2147483647 for v in args):
                        # numpy's integer arange is int64; ulab picked the
                        # smallest type holding the range, so np.arange(4) was
                        # int16 and np.arange(4) * 20000 wrapped. int32 always.
                        kw['dtype'] = _unp.int32
                if k == 'arange' and kw.get('dtype') == _unp.bool:
                    st = args if args else ()
                    lo, hi, stp = (0, st[0], 1) if len(st) == 1 else (st[0], st[1], st[2] if len(st) > 2 else 1)
                    if len(range(int(lo), int(hi), int(stp))) > 2:
                        raise TypeError("arange() is only supported for booleans when the result has at most length 2.")
                if k == 'full' and kw.get('dtype') is not None and len(args) > 1:
                    _int_fill_check(args[1], kw['dtype'])
                if via and kw.get('dtype') == _unp.complex:
                    del kw['dtype']
                    return fn(*args, **kw) * (1 + 0j)
                return fn(*args, **kw)
            _dtwrapped[k] = w
        return w

    def _hascomplex(x):
        if isinstance(x, (list, tuple)):
            for e in x:
                if _hascomplex(e): return True
            return False
        if hasattr(x, 'dtype'):
            # a complex ndarray inside a list: np.array([z1, z2]) stacks them
            # (refused until 28 Nov 2026, as complex values into a float array)
            return int(x.dtype) == int(_unp.complex)
        return isinstance(x, complex)
    def _toint(x):
        if isinstance(x, (list, tuple)):
            return [_toint(e) for e in x]
        if hasattr(x, 'tolist'):
            # an array inside a list: int() of it read its raw bytes as the
            # digits of an integer ("invalid syntax for integer ... \x00\xf0\xbf")
            return _toint(x.tolist())
        return int(x)                                # truncates toward zero, as numpy casts
    # a list of Python bools only (nested too) is a Boolean array, as numpy's
    # (step 3c, 26 Nov 2026: np.array([True, False]) was float here)
    def _allbool(x):
        if isinstance(x, bool):
            return True
        if isinstance(x, (list, tuple)) and len(x) > 0:
            for e in x:
                if not _allbool(e):
                    return False
            return True
        return False
    # a list of Python ints (nested too; bools may sit among them, as numpy
    # allows) is an integer array, as numpy's. numpy makes it int64, which
    # ulab has not: int32 when every value fits, else float64 as before --
    # the nearest type that holds the values. Until 28 Nov 2026 every such
    # list was float64, so np.array([0, 2]) could not index.
    def _allint(x):
        # True: ints that fit int32; False: anything else (a float, a
        # complex, an array, an int past int32, an empty list). A bool counts
        # (only reached when the list is not ALL bools): MicroPython's bool is
        # not an int subclass, so it has to be named.
        if isinstance(x, bool):
            return True
        if isinstance(x, int):
            return -2147483648 <= x <= 2147483647
        if isinstance(x, (list, tuple)) and len(x) > 0:
            for e in x:
                if not _allint(e):
                    return False
            return True
        return False
    _COPY_MSG = ("Unable to avoid copy while creating an array as requested.\n"
                 "If using `np.array(obj, copy=False)` replace it with `np.asarray(obj)` "
                 "to allow a copy when needed (no behavior change in NumPy 1.x).")
    def _array(a, *args, **kw):
        # numpy's copy=, ndmin=, order=, subok= and like= (the full replay,
        # 29 Nov 2026: ulab's array() took none of them). copy=False hands
        # back the same array when no copy is needed and refuses otherwise;
        # copy=None copies only when it must. order is a memory layout, which
        # changes nothing visible here; there are no subclasses to keep.
        copy = kw.pop('copy', True)
        ndmin = kw.pop('ndmin', 0)
        order = kw.pop('order', 'K')
        kw.pop('subok', None)
        if kw.pop('like', None) is not None:
            raise NotImplementedError("array(): like= is not supported")
        if order not in ('K', 'A', 'C', 'F', None):
            raise ValueError("order must be one of 'C', 'F', 'A', or 'K' (got %r)" % (order,))
        if copy is not True and hasattr(a, 'shape') and hasattr(a, 'dtype'):
            args2, kw2 = _dtkw(list(args), dict(kw), 0)
            want = kw2.get('dtype')
            same = want is None or (int(want) == int(a.dtype) and (want == _unp.bool) == _isboolarr(a))
            if same and ndmin <= len(a.shape):
                return a
        if copy is False:
            raise ValueError(_COPY_MSG)
        if isinstance(a, (list, tuple)):
            _a2, _k2 = _dtkw(list(args), dict(kw), 0)
            _d2 = _k2.get('dtype')
            if _d2 is not None and int(_d2) in (int(_unp.int8), int(_unp.uint8), int(_unp.int16),
                                                int(_unp.uint16), int(_unp.int32)) and not _d2 == _unp.bool:
                for v in _nested(a)[1]:
                    if isinstance(v, int) and not isinstance(v, bool):
                        _int_fill_check(v, _d2)
        if isinstance(a, (bool, int, float, complex)):
            a = [a]          # numpy's is 0-d; here, as _A gives it, one element
        r = _array_core(a, *args, **kw)
        if ndmin and hasattr(r, 'shape') and len(r.shape) < ndmin:
            if ndmin > 2:
                raise NotImplementedError("array(): ndmin=%d -- the engine's arrays have at most 2 dimensions" % ndmin)
            r = r.reshape((1,) * (ndmin - len(r.shape)) + tuple(r.shape))
        return r
    def _array_core(a, *args, **kw):
        args, kw = _dtkw(args, kw, 0)
        if not args and 'dtype' not in kw and isinstance(a, (list, tuple)):
            if _allbool(a):
                kw['dtype'] = _unp.bool
            elif _allint(a):
                kw['dtype'] = _unp.int32
            elif a and all(hasattr(e, 'dtype') and hasattr(e, 'shape') for e in a)                     and not any(int(e.dtype) == int(_unp.complex) for e in a):
                # arrays stacked by array(): their common type, as numpy's
                # (two int8 arrays made float64 until 29 Nov 2026)
                if all(_isboolarr(e) for e in a):
                    kw['dtype'] = _unp.bool
                else:
                    dt = a[0].dtype if not _isboolarr(a[0]) else _unp.uint8
                    for e in a[1:]:
                        de = e.dtype if not _isboolarr(e) else _unp.uint8
                        if int(de) != int(dt):
                            dt = (_N().zeros(0, dtype=dt) + _N().zeros(0, dtype=de)).dtype
                    kw['dtype'] = dt
        elif not args and 'dtype' not in kw and hasattr(a, 'shape') and hasattr(a, 'dtype')                 and int(a.dtype) != int(_unp.complex):
            # an array keeps its own type, as numpy's copy does: ulab's
            # array() defaults to float, so until 28 Nov 2026 np.array(x) of an
            # int32, int16, uint8 or Boolean array came back float64
            kw['dtype'] = _unp.bool if _isboolarr(a) else a.dtype
        try:
            return _unp.array(a, *args, **kw)        # real lists/ndarrays, dtype= cases
        except (TypeError, ValueError):
            # ulab raised. Decide WHY before falling back -- the fallback below
            # only knows how to handle complex input, and it used to run for any
            # failure at all, so np.array(floats, dtype=int32) came back COMPLEX
            # (ulab refuses to truncate a float into an integer dtype; the
            # complex branch then swallowed that and returned 16 bytes per
            # element of the wrong type, silently). It also dropped *args/**kw,
            # so a dtype= was discarded even when the fallback was right.
            dtype = kw.get('dtype', args[0] if args else None)
            cplx = (int(a.dtype) == int(_unp.complex)) if hasattr(a, 'dtype') \
                   else _hascomplex(a)
            if dtype in _INT_DTYPES:
                if cplx:
                    raise                            # numpy refuses this too
                # numpy casts float -> int by truncation; ulab will not, so do
                # it here and hand ulab something it accepts.
                return _unp.array(_toint(a.tolist() if hasattr(a, 'dtype') else a),
                                  dtype=dtype)
            if not cplx:
                raise                                # not a complex-input problem
            if dtype is not None and dtype != _unp.complex:
                # complex values into a real dtype: numpy refuses, and the
                # branch below would hand back a COMPLEX array, the dtype
                # asked for silently dropped
                raise TypeError("cannot convert complex values to a real dtype")
            if hasattr(a, 'dtype'):                  # a complex ndarray -> dense copy
                # ulab's own copy, exact: a * (1 + 0j), used until 28 Nov
                # 2026, turned inf+infj into nan+nanj
                return _unp.array(a, dtype=_unp.complex)
            # A list or tuple with complex values in it. ulab builds it
            # itself when told the result is complex -- some 200 times faster
            # than splitting it here (0.07 ms for 1335 values, against 15.7):
            # it only fails to INFER complex from the values.
            try:
                return _unp.array(a, dtype=_unp.complex)
            except (TypeError, ValueError):
                pass
            r, i = _split(a)                         # complex nested list/tuple
            return _unp.array(r) * (1 + 0j) + _unp.array(i) * 1j

    # Linear reductions (sum/mean/trace) reject complex in ulab, but they're
    # separable: f(A) = f(A.real) + f(A.imag)*1j. Try the real op first (fast
    # path for real arrays); fall back to the split for complex.
    def _reduce(fn):
        def w(a, *args, **kw):
            if isinstance(a, (list, tuple)) and _hascomplex(a):
                a = _array(a)                        # the split below needs an array
            try:
                return fn(a, *args, **kw)
            except (TypeError, ValueError, NotImplementedError):
                return fn(a.real, *args, **kw) + fn(a.imag, *args, **kw) * 1j
        return w
    _sum   = _reduce(_unp.sum)
    _mean  = _reduce(_unp.mean)
    _trace = _reduce(_unp.trace)

    # Vectorized transcendentals: ulab's np.sqrt/sin/... reject complex arrays.
    # We have complex-aware SCALAR versions (the _c* C helpers, femm's own
    # complex functions), and apply one to every element. For femm's own
    # functions that happens in C (_cmap, libfemm/py_clinalg.cpp), with the
    # same values as the Python loop it replaced, 2.5 times faster (np.sin of
    # 300,000 values: 14.7 ms against 35.9; the complex sin itself is most of it);
    # any other function still loops here. Real arrays keep ulab's fast path.
    _CMAP_OF = ((_csqrt, 'sqrt'), (_cexp, 'exp'), (_clog, 'log'),
                (_csin, 'sin'), (_ccos, 'cos'), (_ctan, 'tan'),
                (_casin, 'asin'), (_cacos, 'acos'), (_catan, 'atan'),
                (_csinh, 'sinh'), (_ccosh, 'cosh'), (_ctanh, 'tanh'),
                (_casinh, 'asinh'), (_cacosh, 'acosh'), (_catanh, 'atanh'))
    def _elw(z, fn):
        for f, name in _CMAP_OF:
            if f is fn:
                return _cmap(name, z)
        n = 1
        for d in z.shape: n *= d
        return _array([fn(x) for x in z.reshape((n,))]).reshape(z.shape)
    # Complex input never reaches ulab's real function: a complex SCALAR went
    # there first until 26 Nov 2026, and ulab accepted some and answered
    # wrongly (np.log(-1+0j) was array([nan+0j]), numpy's is pi j), and a list
    # holding a complex number raised.
    # dtype= is numpy's ufunc keyword: the input is cast to it and the function
    # computed in it (np.arccos(3, dtype=complex) is complex). ulab ignored it,
    # or raised on it, which sent a real call down the complex path.
    def _vec(real_fn, scalar_fn):
        def w(a, *args, **kw):
            d = kw.pop('dtype', None)
            if d is not None:
                d = _dt(d)
                if d not in (_unp.float, _unp.complex):
                    raise TypeError("this function has no loop for an integer or Boolean dtype")
                if hasattr(a, 'shape') or isinstance(a, (list, tuple)):
                    a = _unp.array(a if hasattr(a, 'shape') else _array(a), dtype=d)
                else:
                    a = complex(a) if d == _unp.complex else float(a)
            if isinstance(a, complex):
                return scalar_fn(a)
            if isinstance(a, (list, tuple)) and not _isreal(a):
                a = _array(a)
            if hasattr(a, 'shape') and _iscplx(a):
                return _elw(a, scalar_fn)
            try:
                return real_fn(a, *args, **kw)
            except (TypeError, ValueError, NotImplementedError):
                return _elw(a, scalar_fn)
        return w
    # numpy.emath (np.emath below): the functions that leave the reals for a
    # real argument outside their domain -- sqrt and the logs of a negative,
    # arccos/arcsin/arctanh beyond +-1 -- give the complex value where numpy's
    # own np.sqrt etc. give nan. numpy.emath's rule: a real input wholly inside
    # the domain gives the real result, one with any element outside is made
    # complex as a whole, and complex input stays complex. It is made complex
    # with +0 imaginary parts (the dtype conversion, not a multiplication by
    # 1+0j, which signs the zero of a negative element and so lands on the
    # other side of a branch cut): emath.arccos(1.5) = -0.962j and
    # emath.arccos(-1.5) = pi - 0.962j, as numpy.emath and CPython's cmath give
    # them. (MATLAB takes the other side of the cut for acos/asin above 1 and
    # atanh below -1; checked against MATLAB R2025b, otherwise equal.)
    def _em_fix(x, outside):
        if isinstance(x, (list, tuple)):
            x = _array(x)
        if hasattr(x, 'shape'):
            if not _iscplx(x) and bool(_unp.any(outside(x))):
                x = _unp.array(x, dtype=_unp.complex)
        elif not isinstance(x, complex) and outside(x):
            x = complex(x)
        return x
    def _em(fn, outside):
        def w(x, *args, **kw):
            return fn(_em_fix(x, outside), *args, **kw)
        return w
    _em_lt0 = lambda a: a < 0
    _em_gt1 = lambda a: abs(a) > 1

    # real/imag: ndarrays expose .real/.imag (work for complex AND real); scalars
    # use the Re()/Im() globals; lists are coerced to complex first.
    def _real(a):
        if hasattr(a, 'shape'):
            try: return a.real
            except AttributeError: return a            # real ndarray: real part is itself
        if isinstance(a, (list, tuple)): return (_array(a) * (1 + 0j)).real
        return Re(a)
    def _imag(a):
        if hasattr(a, 'shape'):
            try: return a.imag
            except AttributeError: return a * 0.0       # real ndarray: imag is zeros
        if isinstance(a, (list, tuple)): return (_array(a) * (1 + 0j)).imag
        return Im(a)
    # power: ulab's elementwise ** rejects complex; fall back to Python's complex
    # scalar ** (real arrays/scalars take ulab's fast path).
    # np.take with a scalar index, as numpy: one element with no axis, else the
    # slice along that axis. ulab's take wants a sequence of indices, and a
    # scalar there was an access violation (FEMM-MODIFICATIONS.md item 21).
    def _take(a, indices, axis=None, out=None, mode='raise'):
        if out is not None:
            raise NotImplementedError("take(): out= is not supported")
        if not hasattr(a, 'shape'):
            a = _array(a)
        if hasattr(indices, 'shape') or isinstance(indices, (list, tuple)):
            return _unp.take(a, indices, axis=axis, mode=mode)
        r = _unp.take(a, [int(indices)], axis=axis, mode=mode)
        if axis is None or len(a.shape) == 1:
            return r[0]
        return r[0] if axis % len(a.shape) == 0 else r[:, 0]

    def _power(a, b):
        # integers: numpy's integer power, in the int32 kernel (which squares
        # and wraps at 32 bits), then cast to numpy's result type, a narrow one
        # wrapping again. The fallback below used to take any integer pair
        # ulab refused (int16 ** int32, a negative exponent) element by element
        # in Python ints, which have no width: 2 ** 2147483647 grew without
        # bound and the engine hung (the ufunc sweep, 29 Nov 2026); and a
        # negative exponent came out a float where numpy refuses it.
        def intlike(v):
            return (hasattr(v, 'shape') and (_isint(v) or _isboolarr(v))) or \
                   (isinstance(v, int)) or (isinstance(v, (list, tuple)) and v and
                                            all(isinstance(t, int) for t in _nested(v)[1]))
        if intlike(a) and intlike(b) and (hasattr(a, 'shape') or hasattr(b, 'shape')):
            A = a if hasattr(a, 'shape') else _A(a)
            B = b if hasattr(b, 'shape') else _A(b)
            bv = _nested(b)[1] if not hasattr(b, 'shape') else list(_flat(B))
            if any(int(t) < 0 for t in bv):
                raise ValueError("Integers to negative integer powers are not allowed.")
            def num(x):
                # a Boolean takes part as int8, as numpy promotes it for power
                return _N().array(x, dtype=_unp.int8) if _isboolarr(x) else x
            if hasattr(a, 'shape') and hasattr(b, 'shape'):
                dt = (_N().zeros(0, dtype=num(A).dtype) + _N().zeros(0, dtype=num(B).dtype)).dtype
            else:
                # a Python int is weak; beside a Boolean array it is numpy's
                # default integer (int32 here)
                src = A if hasattr(a, 'shape') else B
                dt = _unp.int32 if _isboolarr(src) else src.dtype
            r = _N().array(A, dtype=_unp.int32) ** _N().array(B, dtype=_unp.int32)
            return r if int(dt) == int(_unp.int32) else _N().array(r, dtype=dt)
        try:
            return a ** b
        except (TypeError, ValueError, NotImplementedError):
            if hasattr(b, 'shape'):                     # array ** array
                n = 1
                for d in a.shape: n *= d
                af = a.reshape((n,)); bf = b.reshape((n,))
                return _array([af[i] ** bf[i] for i in range(n)]).reshape(a.shape)
            return _elw(a, lambda x: x ** b)            # array ** scalar

    # Arbitrary-length FFT, via Bluestein's algorithm.
    #
    # ulab's FFT takes power-of-two lengths only, which is an implementation
    # limit and not a mathematical one -- MATLAB and CPython numpy transform
    # any length, and a script translated from either should not have to
    # resample its data to suit us. (The case that prompted this: a core-loss
    # script steps a rotor 180 times, and 180 is not a power of two.)
    #
    # Bluestein turns a length-N DFT into a CONVOLUTION, which a power-of-two
    # FFT can do. With w[n] = exp(-i*pi*n^2/N), the identity 2nk = n^2 + k^2 -
    # (k-n)^2 gives
    #
    #     X[k] = w[k] * sum_n (x[n]*w[n]) * conj(w[k-n])
    #
    # i.e. w[k] times the linear convolution of u = x*w with v = conj(w),
    # evaluated cyclically at length M = next power of two >= 2N-1.
    #
    # Powers of two keep ulab's own fast path untouched. Everything else costs
    # one forward and one inverse transform of length M, and M is at least 2N,
    # so the work is 2*(M/N)*(log M / log N) times a same-size transform: about
    # 4.5x where M lands just above 2N, and about 10x for an N just past a power
    # of two, where M overshoots to nearly 4N. Measured on this machine at
    # N=255/256, that is 41 us against 8 us.
    #
    # It really is all transform work and not per-call overhead: cost per
    # butterfly comes out at 0.002-0.003 us on both paths for N >= 256, so the
    # ratio is simply the butterfly count. (Below that a fixed few microseconds
    # per call dominates either way.) Nothing here can be shaved -- a
    # convolution needs two transforms, and ulab offers no length but a power of
    # two to do them at.
    #
    # v and its transform depend only on N, so they are cached: a script doing
    # thousands of equal-length transforms (which is the usual shape) builds
    # them once.
    _bluestein_cache = {}

    def _bluestein_tables(n):
        e = _bluestein_cache.get(n)
        if e is not None:
            return e
        m = 1
        while m < 2 * n - 1:
            m *= 2
        # w[j] = exp(-i*pi*j^2/n). j^2 % (2n) keeps the angle small enough that
        # cos/sin stay accurate for large n -- squaring j directly loses bits.
        wr = [0.0] * n
        wi = [0.0] * n
        for j in range(n):
            ang = -_math.pi * ((j * j) % (2 * n)) / n
            wr[j] = _math.cos(ang)
            wi[j] = _math.sin(ang)
        w = _unp.array(wr) * (1 + 0j) + _unp.array(wi) * 1j
        # v is conj(w) laid out for cyclic convolution: v[j] and v[m-j] both
        # hold conj(w[j]), so the wrap-around picks up the negative lags.
        vr = [0.0] * m
        vi = [0.0] * m
        for j in range(n):
            vr[j] = wr[j]
            vi[j] = -wi[j]
            if j:
                vr[m - j] = wr[j]
                vi[m - j] = -wi[j]
        v = _unp.array(vr) * (1 + 0j) + _unp.array(vi) * 1j
        e = (m, w, _unp.fft.fft(v))
        _bluestein_cache[n] = e
        return e

    def _fft_bluestein(x, n, m, w, vf):
        pad = _unp.zeros(m) * (1 + 0j)
        pad[0:n] = x * w
        c = _unp.fft.ifft(_unp.fft.fft(pad) * vf)
        return w * c[0:n]

    def _as_complex(a):
        z = a if hasattr(a, 'dtype') else _array(a)
        return z * (1 + 0j)

    def _fft_1d(z, n, inv):
        """One transform of a 1-D complex array. The only place the two
        implementations are chosen between."""
        if n and (n & (n - 1)) == 0:
            return _unp.fft.ifft(z) if inv else _unp.fft.fft(z)   # ulab's own
        m, w, vf = _bluestein_tables(n)
        if not inv:
            return _fft_bluestein(z, n, m, w, vf)
        # ifft(x) = conj(fft(conj(x)))/n -- one code path, no second table set.
        r = _fft_bluestein(z.real - z.imag * 1j, n, m, w, vf)
        return (r.real - r.imag * 1j) / n

    def _norm_factor(norm, n, inv):
        """Scale to apply ON TOP of what _fft_1d already produces, which is
        numpy's default 'backward': nothing on the forward transform, 1/n on
        the inverse. 'ortho' is Mathematica's convention, which is the one a
        script ported from there needs."""
        if norm is None or norm == "backward":
            return 1.0
        if norm == "ortho":
            r = _math.sqrt(n)
            return r if inv else (1.0 / r)
        if norm == "forward":
            return float(n) if inv else (1.0 / n)
        raise ValueError("invalid norm %r; expected 'backward', 'ortho' or "
                         "'forward'" % (norm,))

    def _resize_axis(z, n, axis):
        """numpy's n=: zero-pad or truncate along the transform axis, so the
        transform is of length n rather than of the input's length."""
        if not isinstance(n, int) or n < 1:
            raise ValueError("invalid number of FFT data points (%r)" % (n,))
        shp = z.shape
        if len(shp) == 1:
            if n == shp[0]:
                return z
            k = n if n < shp[0] else shp[0]
            out = _unp.zeros((n,)) * (1 + 0j)
            out[0:k] = z[0:k]
            return out
        if axis == 0:
            return _resize_axis(z.transpose(), n, -1).transpose()
        rows, cols = shp
        if n == cols:
            return z
        k = n if n < cols else cols
        out = _unp.zeros((rows, n)) * (1 + 0j)
        for i in range(rows):
            row = _unp.zeros((n,)) * (1 + 0j)
            row[0:k] = z[i][0:k]
            out[i] = row
        return out

    def _fft_along(z, inv, axis):
        """Transform along one axis of a 1- or 2-D complex array, like numpy:
        the shape is preserved and each line is transformed on its own. ulab is
        built with ULAB_MAX_DIMS=2, so there is no third case."""
        shp = z.shape
        if len(shp) == 1:
            if axis not in (0, -1):
                raise ValueError("axis %r is out of bounds for a 1-D array"
                                 % (axis,))
            return _fft_1d(z, shp[0], inv)
        if axis in (0, -2):
            # Columns. ulab has no axis argument anywhere, so borrow the rows
            # case; transpose is cheap next to the transforms themselves.
            return _fft_along(z.transpose(), inv, -1).transpose()
        if axis not in (1, -1):
            raise ValueError("axis %r is out of bounds for a 2-D array"
                             % (axis,))
        rows, cols = shp
        out = _unp.zeros(shp) * (1 + 0j)
        for i in range(rows):
            out[i] = _fft_1d(z[i], cols, inv)
        return out

    # numpy's own default is axis=-1, i.e. ROWS. MATLAB's fft() of a matrix
    # transforms COLUMNS, so a script ported from there wants axis=0 (or a
    # transpose) -- silently the wrong answer otherwise, since both shapes are
    # legal and neither complains.
    def _fft_1axis(a, n, axis, norm, inv):
        z = _as_complex(a)
        if axis == -2 and len(z.shape) == 2:
            axis = 0                      # the columns, counted from the end
        if n is not None:
            z = _resize_axis(z, n, axis)
        # The transform length after any resize, which is what norm scales by.
        shp = z.shape
        ln = shp[0] if (len(shp) == 1 or axis == 0) else shp[1]
        r = _fft_along(z, inv, axis)
        f = _norm_factor(norm, ln, inv)
        return r if f == 1.0 else r * f

    def _fft_points(a, n, axis):
        if n is None:
            x = _A(a) if not hasattr(a, 'shape') else a
            nd = len(x.shape)
            if nd and not -nd <= axis < nd:
                raise _AxisError("axis %d is out of bounds for array of dimension %d" % (axis, nd))
            n = x.shape[axis] if nd else 1
        if n < 1:
            raise ValueError("Invalid number of FFT data points (%d) specified." % n)
    def _fft(a, n=None, axis=-1, norm=None):
        _fft_points(a, n, axis)
        return _fft_1axis(a, n, axis, norm, False)

    def _ifft(a, n=None, axis=-1, norm=None):
        _fft_points(a, n, axis)
        return _fft_1axis(a, n, axis, norm, True)

    def _fft2_impl(a, s, axes, norm, inv, who):
        if axes is not None and tuple(axes) not in ((-2, -1), (0, 1)):
            raise NotImplementedError(who + "(): only the last two axes")
        z = _as_complex(a)
        if len(z.shape) != 2:
            raise ValueError(who + "() needs a 2-D array")
        if s is not None:
            if len(s) != 2:
                raise ValueError(who + "(): s must hold one length per axis")
            z = _resize_axis(_resize_axis(z, s[1], -1), s[0], 0)
        # Both axes carry the same convention, so composing gives numpy's
        # answer: ortho ends up 1/sqrt(rows*cols), forward 1/(rows*cols).
        rows, cols = z.shape
        r = _fft_along(z, inv, -1)
        f = _norm_factor(norm, cols, inv)
        if f != 1.0:
            r = r * f
        r = _fft_along(r, inv, 0)
        f = _norm_factor(norm, rows, inv)
        return r if f == 1.0 else r * f

    def _fft2(a, s=None, axes=None, norm=None):
        return _fft2_impl(a, s, axes, norm, False, "fft2")

    def _ifft2(a, s=None, axes=None, norm=None):
        return _fft2_impl(a, s, axes, norm, True, "ifft2")

    # --- complex coverage gaps -------------------------------------------------
    #
    # Found by sweeping dir(numpy) with complex input (testing/NumpyComplexTest.py).
    # Everything below already works on a REAL array through ulab; these wrappers
    # add only the complex branch, so real arrays keep ulab's fast path.
    #
    # Added only where NUMPY ITSELF supports complex. Deliberately absent, and
    # pinned as absent by the test: floor, ceil, degrees, radians, arctan2.
    # numpy raises TypeError for complex on those too, so ulab's refusal is
    # already correct and "fixing" them would be a divergence, not a fix.
    _LN10 = 2.302585092994046
    _LN2 = 0.6931471805599453
    _INF = float('inf')

    # (The inverse hyperbolics _casinh, _cacosh, _catanh are the C++ library's,
    # bound in py_state.cpp beside _csinh and the rest. They were composed
    # here from log and sqrt, which lost the digits of a small argument.)
    def _clog10(z): return _clog(z) / _LN10
    def _clog2(z):  return _clog(z) / _LN2
    # exp(z) - 1 in components, which cannot cancel: e^x cos y - 1 is
    # expm1(x) cos y - 2 sin^2(y/2). (exp(z) - 1.0 lost the digits of a
    # small z: expm1(1e-10j) had a real part of 0 where it is -5e-21.)
    def _xexp(f, v):
        # f(v) for math.exp or math.expm1, an overflow giving inf as numpy's
        # does: math raises OverflowError for it (MicroPython patch 21)
        try:
            return f(v)
        except OverflowError:
            return _INF
    def _cexpm1(z):
        z = complex(z)
        x, y = z.real, z.imag
        s = _math.sin(y / 2)
        return complex(_xexp(_math.expm1, x) * _math.cos(y) - 2 * s * s, _xexp(_math.exp, x) * _math.sin(y))
    def _csinc(z):
        w = PI * z
        return 1.0 + 0j if w == 0 else _csin(w) / w
    def _cisfinite(z):
        r, i = Re(z), Im(z)
        return r == r and i == i and abs(r) != _INF and abs(i) != _INF
    def _cisinf(z):
        return abs(Re(z)) == _INF or abs(Im(z)) == _INF

    def _iscplx(a):
        if hasattr(a, 'dtype'):
            return int(a.dtype) == int(_unp.complex)
        return isinstance(a, complex)
    def _flatc(z):
        n = 1
        for d in z.shape: n *= d
        return z.reshape((n,))
    def _boolarr(vals, shape):
        return _unp.array([1 if v else 0 for v in vals],
                          dtype=_unp.bool).reshape(shape)

    # numpy ranks complex LEXICOGRAPHICALLY -- real part first, imaginary as the
    # tie-break. Every function here that orders or compares complex values goes
    # through this one key, so they cannot disagree with each other.
    def _ckey(v): return (Re(v), Im(v))

    def _cunary(real_fn, scalar_fn, boolean=False):
        def w(a, *args, **kw):
            if not _iscplx(a):
                return real_fn(a, *args, **kw)
            if not hasattr(a, 'shape'):
                return scalar_fn(a)
            z = _flatc(a)
            vals = [scalar_fn(z[i]) for i in range(len(z))]
            return _boolarr(vals, a.shape) if boolean \
                else _array(vals).reshape(a.shape)
        return w

    def _cbinary(real_fn, scalar_fn, boolean=False):
        def w(x, y, *args, **kw):
            if not (_iscplx(x) or _iscplx(y)):
                return real_fn(x, y, *args, **kw)
            hx, hy = hasattr(x, 'shape'), hasattr(y, 'shape')
            xs = _flatc(x) if hx else None
            ys = _flatc(y) if hy else None
            n = len(xs) if hx else (len(ys) if hy else 1)
            vals = [scalar_fn(xs[i] if hx else x, ys[i] if hy else y)
                    for i in range(n)]
            if not (hx or hy):
                return vals[0]
            shape = x.shape if hx else y.shape
            return _boolarr(vals, shape) if boolean \
                else _array(vals).reshape(shape)
        return w

    def _crank(real_fn, cplx_fn):
        def w(a, *args, **kw):
            return cplx_fn(a) if _iscplx(a) else real_fn(a, *args, **kw)
        return w

    def _cpick(a, lower, want_index):
        # numpy propagates a nan through max and min (a nan in either part,
        # the first one met); the (real, imag) comparison let it lose
        z = _flatc(a)
        for i in range(len(z)):
            if z[i] != z[i]:
                return i if want_index else z[i]
        best, bk = 0, _ckey(z[0])
        for i in range(1, len(z)):
            k = _ckey(z[i])
            if (k < bk) if lower else (k > bk):
                best, bk = i, k
        return best if want_index else z[best]

    def _csorted(a):
        z = _flatc(a)
        # numpy's order, nans included (R+Rj < R+nanj < nan+Rj < nan+nanj)
        return sorted([z[i] for i in range(len(z))], key=_okey)

    def _cmedian(a):
        s = _csorted(a)
        n = len(s)
        return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) * 0.5

    def _cstd(a):
        # numpy's std of a complex array is REAL: sqrt(mean(|x - mean|^2))
        z = _flatc(a)
        n = len(z)
        m = _sum(z) / n
        t = 0.0
        for i in range(n):
            d = z[i] - m
            t += Re(d) * Re(d) + Im(d) * Im(d)
        return _math.sqrt(t / n)

    def _cdiff(a, n=1, **kw):
        z = a
        for _ in range(n):
            z = z[1:] - z[:-1]
        return z

    def _cpolyval(p, x):
        if not (_iscplx(p) or _iscplx(x)):
            return _unp.polyval(p, x)
        cs = [c for c in (_flatc(p) if hasattr(p, 'shape') else p)]
        def ev(t):
            r = 0
            for c in cs: r = r * t + c
            return r
        if hasattr(x, 'shape'):
            z = _flatc(x)
            return _array([ev(z[i]) for i in range(len(z))]).reshape(x.shape)
        return ev(x)

    def _cmaxfn(a, b):
        if a != a:
            return a                       # numpy's maximum propagates a nan
        if b != b:
            return b
        return a if _ckey(a) >= _ckey(b) else b
    def _cminfn(a, b):
        if a != a:
            return a
        if b != b:
            return b
        return a if _ckey(a) <= _ckey(b) else b

    # numpy's conj is conjugate under its short name. ulab has conjugate but
    # not conj, and its conjugate refuses a list, which numpy takes.
    def _conj(a):
        if isinstance(a, (list, tuple)):
            a = _array(a)
        return _unp.conjugate(a)

    # fftshift / ifftshift: zero frequency to the middle of the array, and
    # back. A roll by n//2 along each axis asked for (all of them when none
    # is named), which for an odd length makes the two differ by one place.
    def _shiftaxes(x, axes, back):
        a = x if hasattr(x, 'shape') else _array(x)
        nd = len(a.shape)
        if axes is None:
            ax = list(range(nd))
        elif isinstance(axes, int):
            ax = [axes]
        else:
            ax = list(axes)
        for k in ax:
            if not isinstance(k, int) or k < -nd or k >= nd:
                raise ValueError("axis %r is out of bounds for an array of dimension %d" % (k, nd))
            k %= nd
            n = a.shape[k]
            a = _unp.roll(a, -(n // 2) if back else n // 2, axis=k)
        return a
    def _fftshift(x, axes=None):  return _shiftaxes(x, axes, False)
    def _ifftshift(x, axes=None): return _shiftaxes(x, axes, True)

    # ---- unique, searchsorted, round/around, concatenate, logical_* (26 Nov 2026).
    # Each checked against CPython numpy 2.4.4 by testing/NumpyAdditionsTest.py.
    _sorted = sorted
    def _isarr(a): return hasattr(a, 'shape')
    def _asarr(a): return a if _isarr(a) else _array(a)
    def _size(a):
        n = 1
        for d in a.shape: n *= d
        return n
    def _refuse(who, kw):
        if kw:
            raise TypeError("%s(): %s not supported here" % (who, ", ".join(sorted(kw))))
    # numpy's sort order: complex lexicographically, and NaN after every number
    def _okey(v):
        # numpy's sort order as a key. A nan never appears in the key itself:
        # (True, nan) against (True, nan) compares nan < nan, False both ways,
        # so two nans were neither equal nor ordered and the index tie-break
        # never ran -- argsort scrambled them (29 Nov 2026, the full replay).
        # Complex: R+Rj < R+nanj < nan+Rj < nan+nanj, as numpy documents.
        if isinstance(v, complex):
            rn, inn = v.real != v.real, v.imag != v.imag
            return ((2 if rn else 0) + (1 if inn else 0),
                    0.0 if rn else v.real, 0.0 if inn else v.imag)
        if v != v:
            return (True, 0.0)
        return (False, v)
    def _ival(a, i):
        v = a[i]
        return bool(v) if isinstance(v, bool) else v

    def _unique(ar, return_index=False, return_inverse=False, return_counts=False,
                axis=None, equal_nan=True, sorted=True):
        if axis is not None:
            if isinstance(axis, float) or isinstance(axis, bool) or not isinstance(axis, int):
                raise TypeError("integer argument expected, got %s" % type(axis).__name__)
            nd0 = len(_asarr(ar).shape)
            if not -nd0 <= axis < nd0:
                raise _AxisError("axis %d is out of bounds for array of dimension %d" % (axis, nd0))
            if nd0 != 1:
                raise NotImplementedError("unique(): axis= of a 2-D array is not supported here")
            axis = None                     # a 1-D array has the one axis: the same as None
        a = _asarr(ar)
        z = _flatc(a)
        n = len(z)
        vals = [_ival(z, i) for i in range(n)]
        # (the parameter sorted= hides the builtin here; numpy's result is sorted
        # whatever it says, and so is this one). The index breaks ties:
        # MicroPython's sort is not stable, and return_index is the FIRST
        # occurrence (it gave the last of a repeated value until 28 Nov 2026).
        order = _sorted(range(n), key=lambda i: (_okey(vals[i]), i))
        first, inverse, counts = [], [0] * n, []
        prev = None
        for i in order:
            v = vals[i]
            k = _okey(v)
            # a nan's key equals every nan's (the key holds no nan), so two
            # nans are the same value only when equal_nan says so
            nan = v != v
            same = prev is not None and k == prev and (not nan or equal_nan)
            if not same:
                first.append(i)
                counts.append(0)
            inverse[i] = len(first) - 1
            counts[-1] += 1
            prev = k
        u = z[_unp.array(first, dtype=_unp.int32)] if first else z[0:0]
        if not (return_index or return_inverse or return_counts):
            return u
        out = [u]
        if return_index:
            out.append(_unp.array(first, dtype=_unp.int32))
        if return_inverse:
            out.append(_unp.array(inverse, dtype=_unp.int32).reshape(a.shape)
                       if n else _unp.array([], dtype=_unp.int32))
        if return_counts:
            out.append(_unp.array(counts, dtype=_unp.int32))
        return tuple(out)

    def _searchsorted(a, v, side='left', sorter=None):
        if side not in ('left', 'right'):
            raise ValueError("side must be 'left' or 'right' (got %r)" % (side,))
        a = _asarr(a)
        if len(a.shape) != 1:
            raise ValueError("object too deep for desired array")
        if sorter is not None:
            so = sorter if hasattr(sorter, 'shape') else _A(sorter)
            if (isinstance(sorter, (list, tuple)) and any(isinstance(v, float) for v in sorter)) or \
                    (hasattr(so, 'shape') and _s_size(so) and not (_isint(so) or _isboolarr(so))):
                raise TypeError("sorter must only contain integers")
            if _s_size(so) != len(a):
                raise ValueError("sorter.size must equal a.size")
            a = a[_asarr(sorter)]
        n = len(a)
        right = side == 'right'
        if _iscplx(a) or _iscplx(v) or (isinstance(v, (list, tuple)) and any(isinstance(x, complex) for x in v)):
            # complex: compare by numpy's order (_okey), keyed once
            keys = [_okey(_ival(a, i)) for i in range(n)]
            def one(x):
                k = _okey(x)
                lo, hi = 0, n
                while lo < hi:
                    mid = (lo + hi) // 2
                    if keys[mid] < k or (right and keys[mid] == k):
                        lo = mid + 1
                    else:
                        hi = mid
                return lo
        else:
            # real: a binary search on the elements themselves, O(log n) per
            # value. (This keyed all n elements on every call, which made
            # fem2cells' label placement 700 times slower than numpy's.) A NaN
            # in a fails both comparisons and so counts as larger than any
            # number, which is where numpy sorts it.
            def one(x):
                if x != x:
                    if right:
                        return n
                    # the first NaN: the number of entries that are not NaN
                    lo, hi = 0, n
                    while lo < hi:
                        mid = (lo + hi) // 2
                        y = a[mid]
                        if y == y:
                            lo = mid + 1
                        else:
                            hi = mid
                    return lo
                lo, hi = 0, n
                while lo < hi:
                    mid = (lo + hi) // 2
                    y = a[mid]
                    if y < x or (right and y == x):
                        lo = mid + 1
                    else:
                        hi = mid
                return lo
        if isinstance(v, (list, tuple)):
            v = _array(v)
        if not _isarr(v):
            return one(v)
        z = _flatc(v)
        return _unp.array([one(_ival(z, i)) for i in range(len(z))], dtype=_unp.int32).reshape(v.shape)

    # round: numpy rounds half to EVEN (np.round(2.5) == 2.0), scales by
    # 10**decimals (divides for decimals < 0), keeps an integer dtype, and takes
    # scalars. ulab's around rounds half away from zero, returns float for
    # integers, refuses scalars, and takes decimals only by keyword -- the proxy
    # passed it positionally, so np.around(x, 2) raised.
    def _rint(y):
        r = _unp.floor(y)
        d = y - r
        odd = (r - 2.0 * _unp.floor(r * 0.5)) == 1.0
        up = (d > 0.5) | ((d == 0.5) & odd)
        res = r + _unp.where(up, 1.0, 0.0)
        return _unp.where(res == 0.0, y * 0.0, res)      # keep a negative zero's sign
    def _round1(x, decimals):
        if x != x or x in (_INF, -_INF):
            return x
        if decimals >= 0:
            f = 10.0 ** decimals
            r = round(x * f) / f
        else:
            f = 10.0 ** (-decimals)
            r = round(x / f) * f
        # round() returns the INTEGER 0 for -0.4, and numpy keeps the sign
        return _math.copysign(0.0, x) if r == 0 else float(r)
    def _round(a, decimals=0, out=None):
        if out is not None:
            raise TypeError("round(): out= is not supported here")
        decimals = int(decimals)
        if isinstance(a, (list, tuple)) and _allbool(a):
            a = _unp.array(a, dtype=_unp.bool)
        if hasattr(a, 'shape') and int(a.dtype) == int(_unp.uint8) and repr(a).endswith("dtype=bool)"):
            a = a * 1.0                     # numpy rounds a Boolean array to floats
        if isinstance(a, (list, tuple)):
            a = _array(a)
        if not _isarr(a):
            if isinstance(a, complex):
                return complex(_round1(a.real, decimals), _round1(a.imag, decimals))
            if isinstance(a, int):
                return a if decimals >= 0 else int(_round1(float(a), decimals))
            return float(_round1(float(a), decimals))
        if _iscplx(a):
            z = _flatc(a)
            return _array([complex(_round1(z[i].real, decimals), _round1(z[i].imag, decimals))
                           for i in range(len(z))], dtype=_unp.complex).reshape(a.shape)
        integer = int(a.dtype) != int(_unp.float)
        if integer and decimals >= 0:
            return a.copy()
        y = a * 1.0
        if decimals >= 0:
            f = 10.0 ** decimals
            r = _rint(y * f) / f
        else:
            f = 10.0 ** (-decimals)
            r = _rint(y / f) * f
        if integer:
            return _unp.array(r, dtype=a.dtype)
        return r

    # concatenate: numpy promotes mixed dtypes, takes a list, axis=None, and
    # arrays of length zero; ulab refused all four ("input arrays are not
    # compatible" for any mix of dtypes, a float array and an empty one included).
    _UNSIGNED = {int(_unp.uint8): 1, int(_unp.uint16): 2}
    _SIGNED = {int(_unp.int8): 1, int(_unp.int16): 2, int(_unp.int32): 4}
    _SIGNED_OF = {1: _unp.int8, 2: _unp.int16, 4: _unp.int32}
    _UNSIGNED_OF = {1: _unp.uint8, 2: _unp.uint16}
    # ulab reports a Boolean array's dtype as uint8, so a mask promotes as uint8
    # does: the same as numpy's bool everywhere but bool + int8, which is int16
    # here and int8 there. Arrays of one dtype, masks included, keep it.
    def _dkey(a):
        return int(a.dtype)
    def _promote2(d1, d2):
        # the dtype numpy gives two ulab dtypes
        if d1 == d2: return d1
        C, F = int(_unp.complex), int(_unp.float)
        if C in (d1, d2): return C
        if F in (d1, d2): return F
        u1, u2 = _UNSIGNED.get(d1), _UNSIGNED.get(d2)
        if u1 and u2: return int(_UNSIGNED_OF[max(u1, u2)])
        s1, s2 = _SIGNED.get(d1), _SIGNED.get(d2)
        if s1 and s2: return int(_SIGNED_OF[max(s1, s2)])
        u, s = (u1, s2) if u1 else (u2, s1)
        return int(_SIGNED_OF[s] if s > u else _SIGNED_OF[min(4, 2 * u)])
    def _as_dtype(a, d):
        if _dkey(a) == d:
            return a
        if d == int(_unp.complex):
            return a * (1 + 0j)
        if d == int(_unp.float):
            return a * 1.0
        return _unp.array(a, dtype=d)
    def _concatenate(arrays, axis=0, **kw):
        _refuse("concatenate", kw)
        seq = [_asarr(a) for a in arrays]
        if not seq:
            raise ValueError("need at least one array to concatenate")
        if axis is None:
            seq = [_flatc(a) for a in seq]
            axis = 0
        nd = len(seq[0].shape)
        for k, a in enumerate(seq):
            if len(a.shape) == 0:
                raise ValueError("zero-dimensional arrays cannot be concatenated")
            if len(a.shape) != nd:
                raise ValueError("all the input arrays must have same number of dimensions, but the array at "
                                 "index 0 has %d dimension(s) and the array at index %d has %d dimension(s)"
                                 % (nd, k, len(a.shape)))
        if not -nd <= axis < nd:
            raise ValueError("axis %d is out of bounds for array of dimension %d" % (axis, nd))
        axis %= nd
        for k, a in enumerate(seq):
            for d in range(nd):
                if d != axis and a.shape[d] != seq[0].shape[d]:
                    raise ValueError("all the input array dimensions except for the concatenation axis must "
                                     "match exactly, but along dimension %d, the array at index 0 has size %d "
                                     "and the array at index %d has size %d" % (d, seq[0].shape[d], k, a.shape[d]))
        target = _dkey(seq[0])
        for a in seq[1:]:
            target = _promote2(target, _dkey(a))
        keep = [_as_dtype(a, target) for a in seq if _size(a) > 0]
        if not keep:
            return _as_dtype(seq[0], target)
        if len(keep) == 1:
            return keep[0].copy() if keep[0] is seq[0] else keep[0]
        return _unp.concatenate(tuple(keep), axis=axis)

    # logical_*: absent from ulab. Truth is "nonzero", as in numpy.
    def _truth(x):
        if isinstance(x, (list, tuple)):
            x = _array(x)
        return ~(x == 0) if _isarr(x) else bool(x)
    def _logical(who, fn):
        def w(a, b, **kw):
            _refuse(who, kw)
            ta, tb = _truth(a), _truth(b)
            if not (_isarr(ta) or _isarr(tb)):
                return bool(fn(ta, tb))        # True & False is the int 0 in MicroPython
            if not _isarr(ta): ta = _unp.array([ta], dtype=_unp.bool)
            if not _isarr(tb): tb = _unp.array([tb], dtype=_unp.bool)
            return fn(ta, tb)
        return w
    # angle: numpy's is arctan2(imag, real), and so is this one, in one ulab call
    # over the whole array. It used to apply the scalar arg() to each element in
    # a Python loop -- correct, and 1.5 times slower (300,000 values: 22.0 ms
    # against 14.3).
    def _angle(z, deg=False):
        if isinstance(z, (list, tuple)):
            z = _array(z)
        if _isarr(z):
            if _iscplx(z):
                r = _unp.arctan2(z.imag, z.real)
            else:
                # a real array's imaginary part is +0: angle(-1.0) is pi, not -pi
                r = _unp.arctan2(_unp.zeros(z.shape), z * 1.0)
            return r * (180.0 / _math.pi) if deg else r
        a = arg(z)
        return a * (180.0 / _math.pi) if deg else a
    def _ravel(a, order='C'):
        return _asarr(a).flatten(order=order)
    def _logical_not(x, **kw):
        _refuse("logical_not", kw)
        t = _truth(x)
        return ~t if _isarr(t) else (not t)

    class _FftProxy:
        fft   = staticmethod(_fft)
        ifft  = staticmethod(_ifft)
        fft2  = staticmethod(_fft2)
        ifft2 = staticmethod(_ifft2)
        # (taken from ulab should it ever have them: a class attribute would
        # hide ulab's own for good)
        fftshift  = staticmethod(getattr(_unp.fft, 'fftshift',  _fftshift))
        ifftshift = staticmethod(getattr(_unp.fft, 'ifftshift', _ifftshift))
        def __getattr__(self, k): return getattr(_unp.fft, k)

    class _LinalgProxy:
        eig   = staticmethod(_eig);   qr   = staticmethod(_qr)
        svd   = staticmethod(_svd);   solve = staticmethod(_solve)
        inv   = staticmethod(_inv);   det  = staticmethod(_det)
        pinv  = staticmethod(_pinv);  cond = staticmethod(_cond)
        rank  = staticmethod(_rank);  norm = staticmethod(_norm)
        matrix_rank = staticmethod(_rank)     # numpy's own spelling
        eigvals = staticmethod(_eigvals)
        lstsq   = staticmethod(_lstsq)
        eigh     = staticmethod(_eigh);     eigvalsh = staticmethod(_eigvalsh)
        slogdet  = staticmethod(_slogdet);  cholesky = staticmethod(_cholesky)
        svdvals  = staticmethod(_svdvals)
        LinAlgError = _LinAlgError
        def __getattr__(self, k): return getattr(_unp.linalg, k)
    # ------------------------------------------------------------------------
    # numpy names ulab lacks (26 Nov 2026, numpy gap sweep step 3a). Each is
    # installed after _NumpyProxy is built, and ONLY where neither the proxy nor
    # ulab already has the name (rule 1 of the shims: prefer ulab's own when
    # it exists, and never mask a future one). Arguments a shim does not
    # implement are refused, never ignored (rule 2). Each was compared with
    # CPython's numpy over the sweep's argument templates and in
    # testing/NumpyAdditionsTest.py section 7 (rule 3). They work on numpy's
    # proxy functions (_N()), so complex arrays go where the proxy takes them.
    _NAN = float("nan")
    # numpy.exceptions.AxisError is a ValueError and an IndexError; MicroPython
    # cannot derive from two built-in exception types, so here a ValueError
    _AxisError = type("AxisError", (ValueError,), {})
    def _N():
        return _sys.modules['numpy']
    def _A(x):
        if hasattr(x, 'shape'):
            return x
        if isinstance(x, (int, float, complex, bool)):
            return _N().array([x])          # numpy: a 0-d array; here one element
        return _N().array(x)
    def _s_refuse(name, kw, *allowed):
        for k in kw:
            if k not in allowed:
                raise NotImplementedError("%s(): %s= is not supported" % (name, k))
    _INTCODES = None
    def _isint(a):
        global _INTCODES
        if _INTCODES is None:
            _INTCODES = (int(_unp.uint8), int(_unp.int8), int(_unp.uint16), int(_unp.int16), int(_unp.int32))
        return hasattr(a, 'dtype') and int(a.dtype) in _INTCODES and not _isboolarr(a)
    def _isboolarr(a):
        return hasattr(a, 'dtype') and int(a.dtype) == int(_unp.uint8) and repr(a).endswith("dtype=bool)")
    def _s_size(a):
        n = 1
        for d in a.shape:
            n *= d
        return n
    def _flat(a):
        return a.reshape((_s_size(a),)) if len(a.shape) != 1 else a
    def _emap(fn, x, dtype=None):
        # fn applied to every element of x (an array, list or scalar)
        if not hasattr(x, 'shape') and not isinstance(x, (list, tuple)):
            return fn(x)
        a = _A(x)
        vals = [fn(v) for v in _flat(a)]
        r = _N().array(vals, dtype=dtype) if dtype is not None else _N().array(vals)
        return r.reshape(a.shape) if len(a.shape) > 1 else r
    def _lift(x1, x2):
        # a scalar or list beside an array becomes an array, so that an
        # operator with the scalar on the left (which ulab refuses for %, //,
        # the comparisons and the bitwise ones) is taken by the array
        if hasattr(x1, 'shape') or hasattr(x2, 'shape'):
            if not hasattr(x1, 'shape'):
                x1 = _N().array(x1 if isinstance(x1, (list, tuple)) else [x1],
                                dtype=(x2.dtype if (_isint(x2) and isinstance(x1, int)) else None) or _unp.float) \
                     if not isinstance(x1, complex) else _N().array([x1])
            if not hasattr(x2, 'shape'):
                x2 = _N().array(x2 if isinstance(x2, (list, tuple)) else [x2],
                                dtype=(x1.dtype if (_isint(x1) and isinstance(x2, int)) else None) or _unp.float) \
                     if not isinstance(x2, complex) else _N().array([x2])
        elif isinstance(x1, (list, tuple)) or isinstance(x2, (list, tuple)):
            x1, x2 = _A(x1), _A(x2)
        return x1, x2
    def _uf2(name, op):
        def f(x1, x2, *out, **kw):
            if out:
                raise NotImplementedError("%s(): out is not supported" % name)
            _s_refuse(name, kw)
            if (hasattr(x1, 'shape') and isinstance(x2, (bool, int, float, complex))) or \
                    (hasattr(x2, 'shape') and isinstance(x1, (bool, int, float, complex))):
                # an array and a Python number: the operator itself, so that
                # numpy's rules for the number (it takes the array's type; one
                # the type cannot hold overflows; a Boolean array meets an int
                # as an integer) are the operator's -- _lift made the number an
                # array first, and a Boolean array's int a float (the ufunc
                # sweep, 29 Nov 2026). A number on the left is taken by the
                # array's reflected operator (ulab item 39).
                return op(x1, x2)
            x1, x2 = _lift(x1, x2)
            return op(x1, x2)
        return f
    def _uf1(name, op):
        def f(x, *out, **kw):
            if out:
                raise NotImplementedError("%s(): out is not supported" % name)
            _s_refuse(name, kw)
            return op(_A(x) if isinstance(x, (list, tuple)) else x)
        return f

    def _sign_nobool(a):
        if _isboolarr(a):
            raise TypeError("ufunc 'sign' did not contain a loop with signature matching types")
        return _sign(a)
    def _positive(a):
        if _isboolarr(a) or isinstance(a, bool):
            # numpy has no Boolean positive (nor negative)
            raise TypeError("ufunc 'positive' did not contain a loop with signature matching types")
        return +a
    def _realonly(name, fn):
        # numpy refuses complex for these (TypeError); they took it, or raised
        # NotImplementedError (the ufunc sweep, 29 Nov 2026)
        def f(a):
            if _anycplx(a):
                raise _ufunc_typeerror(name)
            return fn(a)
        return f
    def _expm1(x, *out, **kw):
        # complex too, as numpy's: expm1(x + iy) = expm1(x) cos y - 2 sin^2(y/2)
        # + i e^x sin y, accurate near 0 where exp(z) - 1 cancels; ulab's raised
        # ValueError for complex
        _ufargs('expm1', out, kw)
        x = _unlist(x)
        if not _anycplx(x):
            return _UF_PREV['expm1'](x)
        def one(z):
            z = complex(z)
            a, b = z.real, z.imag
            h = math.sin(b / 2.0)
            return complex(_xexp(math.expm1, a) * math.cos(b) - 2.0 * h * h, _xexp(math.exp, a) * math.sin(b))
        if hasattr(x, 'shape'):
            return _emap(one, x)
        return one(x)
    def _copysign(a, b):
        if _anycplx(a, b):
            raise _ufunc_typeerror('copysign')
        if not (hasattr(a, 'shape') or hasattr(b, 'shape')):
            return math.copysign(a, b)
        # a as floats before abs: abs of an integer array keeps its type, in
        # which int8's -128 has no positive (the ufunc sweep, 29 Nov 2026)
        a = a * 1.0 if hasattr(a, 'shape') else float(a)
        return abs(a) * _N().where(_emap(_signbit1, b * 1.0), -1.0, 1.0)
    def _ufunc_typeerror(name):
        return TypeError("ufunc '%s' not supported for the input types, and the inputs could not be "
                         "safely coerced to any supported types according to the casting rule ''safe''" % name)
    def _anycplx(*xs):
        return any(isinstance(x, complex) or _iscplx(x) for x in xs)
    def _fmod1(a, b):
        try:
            return math.fmod(float(a), float(b))
        except (ValueError, ZeroDivisionError):
            return _NAN
    def _fmod(a, b):
        # C's fmod, element by element: the sign of the dividend (numpy's
        # fmod, unlike %), exact, x for an infinite divisor and -0.0 kept. The
        # formula a - b*trunc(a/b) this replaced lost all three (the ufunc
        # sweep, 29 Nov 2026). Integers stay integers, numpy's type, a zero
        # divisor giving 0 as numpy's.
        a = _A(a) if isinstance(a, (list, tuple)) else a
        b = _A(b) if isinstance(b, (list, tuple)) else b
        if _anycplx(a, b):
            raise _ufunc_typeerror('fmod')
        p = _ipair(a, b, True)
        if p is not None:
            return _emap2(lambda u, v: int(math.fmod(u, v)) if v else 0, p[0], p[1], getattr(_unp, p[2]))
        if hasattr(a, 'shape') or hasattr(b, 'shape'):
            return _emap2(_fmod1, a, b, _unp.float)
        return _fmod1(a, b)
    def _trunc(x):
        if hasattr(x, 'shape'):
            if _isint(x) or _isboolarr(x):
                return _N().array(x)     # an integer is its own trunc (numpy keeps the type)
            return _N().where(x < 0, _unp.ceil(x), _unp.floor(x))
        return float(math.trunc(x)) if x == x and abs(x) != _INF else float(x)
    def _hypot(a, b):
        if _anycplx(a, b):
            raise _ufunc_typeerror('hypot')
        # an integer array as floats first: abs of int32's least value, or of
        # int8's, is itself in the integer type
        a = a * 1.0 if hasattr(a, 'shape') and not _iscplx(a) else a
        b = b * 1.0 if hasattr(b, 'shape') and not _iscplx(b) else b
        a, b = abs(a), abs(b)
        # an infinity beside a nan is infinite, as C's hypot (the ufunc sweep)
        if hasattr(a, 'shape') or hasattr(b, 'shape'):
            isinf = (a == _INF) | (b == _INF)
        elif a == _INF or b == _INF:
            return _INF
        m = _N().maximum(a, b) if (hasattr(a, 'shape') or hasattr(b, 'shape')) else max(a, b)
        n = _N().minimum(a, b) if (hasattr(a, 'shape') or hasattr(b, 'shape')) else min(a, b)
        if hasattr(m, 'shape'):
            safe = _N().where(m == 0, 1.0, m)
            r = m * _N().sqrt(1.0 + (n / safe) * (n / safe))
            return _N().where(isinf, _INF, r)
        if m == 0:
            return 0.0
        if m == _INF:
            return _INF
        return m * math.sqrt(1.0 + (n / m) * (n / m))
    def _cbrt1(x):
        if x == 0 or x != x or abs(x) == _INF:
            return float(x)
        if abs(x) < 2.2250738585072014e-308:
            # a subnormal, scaled up by 2**162 first (its cube root is 2**54):
            # y*y*y in the Newton step below underflows for one
            return _cbrt1(x * 2.0 ** 162) / 2.0 ** 54
        y = math.copysign(abs(x) ** (1.0 / 3.0), x)
        return y - (y * y * y - x) / (3.0 * y * y)        # one Newton step: to the last bit
    def _log1p1(x):
        if isinstance(x, complex):
            return _N().log(1.0 + x) if abs(x) > 1e-8 else x - x * x / 2.0
        u = 1.0 + x
        if u <= 0.0:
            return _NAN if u < 0.0 else -_INF
        if u == 1.0:
            return float(x)
        if u == _INF or x != x:
            return math.log(u) if x == x else x
        return math.log(u) * (x / (u - 1.0))              # Kahan's correction
    def _signbit1(x):
        return math.copysign(1.0, x) < 0
    def _sign(x):
        if isinstance(x, (list, tuple)):
            x = _A(x)
        if _iscplx(x):
            return _emap(lambda z: (0j if z == 0 else z / abs(z)), x)
        def s(v):
            return v if v != v else (1.0 if v > 0 else (-1.0 if v < 0 else 0.0))
        if _isint(x):
            return _emap(lambda v: 1 if v > 0 else (-1 if v < 0 else 0), x, x.dtype)
        return _emap(s, x)
    def _isnan(x):
        if isinstance(x, (list, tuple)):
            x = _A(x)
        if _iscplx(x):
            return (x.real != x.real) | (x.imag != x.imag) if hasattr(x, 'shape') else (x != x)
        if hasattr(x, 'shape') and _isint(x):
            return x != x
        return x != x
    def _isposinf(x):
        x = _A(x) if isinstance(x, (list, tuple)) else x
        if _iscplx(x) or isinstance(x, complex):
            raise TypeError("This operation is not supported for complex128 values because it would be ambiguous.")
        return _N().isinf(x) & (x > 0) if hasattr(x, 'shape') else (x == _INF)
    def _isneginf(x):
        x = _A(x) if isinstance(x, (list, tuple)) else x
        if _iscplx(x) or isinstance(x, complex):
            raise TypeError("This operation is not supported for complex128 values because it would be ambiguous.")
        return _N().isinf(x) & (x < 0) if hasattr(x, 'shape') else (x == -_INF)
    def _nan_to_num(x, copy=True, nan=0.0, posinf=None, neginf=None):
        big = 1.7976931348623157e308
        p = big if posinf is None else posinf
        q = -big if neginf is None else neginf
        def f(v):
            if v != v:
                return nan
            if v == _INF:
                return p
            if v == -_INF:
                return q
            return v
        x = _A(x) if isinstance(x, (list, tuple)) else x
        if _iscplx(x):
            if hasattr(x, 'shape'):
                return _emap(lambda z: complex(f(z.real), f(z.imag)), x)
            return complex(f(x.real), f(x.imag))
        if hasattr(x, 'shape') and _isint(x):
            return x.copy()
        return _emap(f, x)

    # ---- reductions
    def _axis_apply(a, axis, fn, keepdims=False):
        # fn(vector) -> scalar, over a 1-D or 2-D array along axis (None: all)
        a = _A(a)
        nd = len(a.shape)
        # axis is an integer, a tuple of them, or None -- anything else is
        # refused, as numpy refuses it (an array there was taken for an axis)
        if isinstance(axis, tuple):
            axes = set(x % nd for x in axis) if nd else set()
            axis = None if len(axes) >= nd else list(axes)[0]
        elif axis is not None and (isinstance(axis, bool) or not isinstance(axis, int)):
            raise TypeError("'%s' object cannot be interpreted as an integer" % type(axis).__name__)
        if axis is not None and not (-max(nd, 1) <= axis < max(nd, 1)):
            raise _AxisError("axis %d is out of bounds for array of dimension %d" % (axis, nd))
        if axis is None:
            r = fn(_flat(a))
            if keepdims:
                return _N().array([r]).reshape(tuple(1 for _ in a.shape))
            return r
        ax = axis % nd if nd else 0
        if nd == 1:
            r = fn(a)
            return _N().array([r]) if keepdims else r
        if ax == 0:
            vals = [fn(a[:, j]) for j in range(a.shape[1])]
        else:
            vals = [fn(a[i, :]) for i in range(a.shape[0])]
        # integer results (indices, counts, integer products) stay integer, as
        # numpy's are; np.array of Python ints is float here by design
        if vals and all(isinstance(v, bool) for v in vals):
            r = _N().array([1 if v else 0 for v in vals], dtype=_unp.bool)
        elif vals and all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            r = _N().array(vals, dtype=_unp.int32)
        else:
            r = _N().array(vals)
        if keepdims:
            r = r.reshape((1, a.shape[1]) if ax == 0 else (a.shape[0], 1))
        return r
    def _prod1(v):
        p = 1 if _isint(v) else 1.0
        for e in v:
            p = p * e
        return p
    def _prod(a, axis=None, dtype=None, out=None, keepdims=False, initial=None, where=None):
        if dtype is not None or out is not None or initial is not None or where is not None:
            raise NotImplementedError("prod(): dtype=, out=, initial= and where= are not supported")
        return _axis_apply(a, axis, _prod1, keepdims)
    def _cumulate(name, op, a, axis):
        a = _A(a)
        if axis is None:
            a = _flat(a)
            axis = 0
        nd = len(a.shape)
        dt = _unp.int32 if _isint(a) else (_unp.complex if _iscplx(a) else None)
        def run(v):
            out, acc = [], None
            for e in v:
                acc = e if acc is None else op(acc, e)
                out.append(acc)
            return out
        if nd == 1:
            return _N().array(run(a), dtype=dt) if dt is not None else _N().array(run(a))
        ax = axis % nd
        rows = [run(a[i, :]) for i in range(a.shape[0])] if ax == 1 else None
        if ax == 0:
            cols = [run(a[:, j]) for j in range(a.shape[1])]
            rows = [[cols[j][i] for j in range(a.shape[1])] for i in range(a.shape[0])]
        return _N().array(rows, dtype=dt) if dt is not None else _N().array(rows)
    def _cumsum(a, axis=None, dtype=None, out=None):
        if dtype is not None or out is not None:
            raise NotImplementedError("cumsum(): dtype= and out= are not supported")
        return _cumulate("cumsum", lambda x, y: x + y, a, axis)
    def _cumprod(a, axis=None, dtype=None, out=None):
        if dtype is not None or out is not None:
            raise NotImplementedError("cumprod(): dtype= and out= are not supported")
        return _cumulate("cumprod", lambda x, y: x * y, a, axis)
    # numpy's reductions built on the engine's sum and mean, which follow
    # numpy's summation order (ulab item 55): each step below is the step
    # numpy's _methods._var and _nanfunctions_impl take, so the results agree
    # to the last bit. Real input only; complex keeps the per-slice path.
    def _red(fn, x, axis, keepdims):
        if axis is not None:
            return fn(x, axis=_ax(axis, len(x.shape)), keepdims=keepdims)
        r = fn(x)
        if keepdims:
            return _N().full(tuple(1 for _ in x.shape), r)
        return r
    def _count_div(num, cnt):
        # num / cnt, with nan where cnt is 0 or less (numpy's divide, then
        # its copyto of nan into the bad slices)
        if not hasattr(cnt, 'shape'):
            if cnt <= 0:
                return _NAN
            return num / cnt if isinstance(num, complex) else float(num) / cnt
        bad = cnt <= 0
        safe = _N().where(bad, 1, cnt)
        return _N().where(bad, _NAN, num / safe)
    def _count(mask_ok, axis, keepdims):
        return _red(_N().sum, _N().array(mask_ok, dtype=_unp.int32), axis, keepdims)
    def _var_real(x, axis, ddof, keepdims):
        n = _s_size(x) if axis is None else x.shape[_ax(axis, len(x.shape))]
        mu = _red(_N().mean, x, axis, True)
        d = x - mu
        sq = d * d
        r = _red(_N().sum, sq, axis, keepdims)
        cnt = n - ddof
        if cnt <= 0:
            # numpy divides by max(n - ddof, 0): inf, or nan where the sum is 0
            return r * _INF if hasattr(r, 'shape') else (float(r) * _INF)
        return r / cnt if hasattr(r, 'shape') else float(r) / cnt
    def _var(a, axis=None, dtype=None, out=None, ddof=0, keepdims=False, where=None, mean=None, correction=None):
        if dtype is not None or out is not None or where is not None or mean is not None:
            raise NotImplementedError("var(): dtype=, out=, where= and mean= are not supported")
        if correction is not None:
            if ddof != 0:
                raise ValueError("ddof and correction can't be provided simultaneously.")
            ddof = correction
        x = _A(a)
        if not _iscplx(x) and not isinstance(axis, tuple):
            return _var_real(x, axis, ddof, keepdims)
        def v1(v):
            n = len(v)
            if n - ddof <= 0:
                return _NAN
            m = _N().mean(v)
            d = v - m
            s = _N().sum(d.real * d.real + d.imag * d.imag) if _iscplx(d) else _N().sum(d * d)
            return float(s) / (n - ddof)
        return _axis_apply(a, axis, v1, keepdims)
    def _ptp(a, axis=None, out=None, keepdims=False):
        if out is not None:
            raise NotImplementedError("ptp(): out= is not supported")
        return _axis_apply(a, axis, lambda v: _N().max(v) - _N().min(v), keepdims)
    def _average(a, axis=None, weights=None, returned=False, keepdims=False):
        a = _A(a)
        if weights is None:
            r = _N().mean(a, axis=axis) if axis is not None else _N().mean(a)
            n = _s_size(a) // (a.shape[axis % len(a.shape)] if axis is not None else _s_size(a)) if False else None
            if returned:
                cnt = float(_s_size(a)) if axis is None else float(a.shape[axis % len(a.shape)])
                return r, (cnt if axis is None else _N().full(r.shape, cnt))
            return r if not keepdims else _axis_apply(a, axis, _N().mean, True)
        w = _A(weights)
        # numpy: (a * w).sum(axis, keepdims) / w.sum(axis, keepdims), and
        # weights summing to zero are refused
        if axis is None:
            if w.shape != a.shape:
                raise TypeError("Axis must be specified when shapes of a and weights differ.")
            w2, ax = w, None
        else:
            ax = axis % len(a.shape)
            if len(w.shape) == 1 and len(a.shape) == 2:
                w2 = w.reshape((len(w), 1)) if ax == 0 else w.reshape((1, len(w)))
            else:
                w2 = w
            w2 = w2 * (a * 0 + 1)
        sw = _red(_N().sum, w2, ax, keepdims)
        if (not hasattr(sw, 'shape') and sw == 0) or (hasattr(sw, 'shape') and bool(_unp.any(sw == 0))):
            raise ZeroDivisionError("Weights sum to zero, can't be normalized")
        r = _red(_N().sum, a * w2, ax, keepdims) / sw
        return (r, sw) if returned else r
    def _count_nonzero(a, axis=None, keepdims=False):
        a = _A(a)
        nz = (a != 0)
        if axis is None and not keepdims:
            return int(_N().sum(nz))
        return _axis_apply(nz, axis, lambda v: int(_N().sum(v)), keepdims)

    # nan-ignoring reductions
    def _notnan(v):
        return v[v == v] if not _iscplx(v) else v[(v.real == v.real) & (v.imag == v.imag)]
    def _nanprep(name, a, kw, out):
        if out is not None:
            raise NotImplementedError("%s(): out= is not supported" % name)
        if 'correction' in kw:
            c = kw.pop('correction')
            if kw.get('ddof', 0) != 0:
                raise ValueError("ddof and correction can't be provided simultaneously.")
            kw['ddof'] = c
        dt = kw.pop('dtype', None)
        _s_refuse(name, kw, 'ddof')
        x = _A(a)
        if dt is not None:
            dcode = _dt(dt) if not isinstance(dt, int) else dt
            if int(dcode) not in (int(_unp.float), int(_unp.complex)):
                # numpy: a float array's dtype= must be inexact
                if not (_isint(x) or _isboolarr(x)):
                    raise TypeError("If a is inexact, then dtype must be inexact")
            x = _N().array(x, dtype=dcode)
        if _iscplx(x):
            if name in ('nanvar', 'nanstd'):
                return x, None                 # numpy squares with conj: the old path
            z = _flatc(x)
            nanm = _N().array([z[i] != z[i] for i in range(len(z))], dtype=_unp.bool).reshape(x.shape)
            return _N().where(nanm, 0j, x), nanm
        if not (int(x.dtype) == int(_unp.float)):
            return x, None
        nanm = x != x
        return _N().where(nanm, 0.0, x), nanm
    def _nansum(a, axis=None, out=None, keepdims=False, **kw):
        z, m = _nanprep('nansum', a, kw, out)
        if m is None and _iscplx(z):
            return _nanred('nansum', lambda v: _N().sum(v), 0.0)(a, axis=axis, keepdims=keepdims)
        return _red(_N().sum, z, axis, keepdims)
    def _nanmean(a, axis=None, out=None, keepdims=False, **kw):
        z, m = _nanprep('nanmean', a, kw, out)
        if m is None:
            if _iscplx(z):
                return _nanred('nanmean', lambda v: _N().mean(v), _NAN)(a, axis=axis, keepdims=keepdims)
            return _red(_N().mean, z, axis, keepdims)
        tot = _red(_N().sum, z, axis, keepdims)
        cnt = _count(_N().logical_not(m), axis, keepdims)
        return _count_div(tot, cnt)
    def _nanvar(a, axis=None, out=None, keepdims=False, **kw):
        z, m = _nanprep('nanvar', a, kw, out)
        ddof = kw.get('ddof', 0)
        if m is None:
            if _iscplx(z):
                return _nanred('nanvar', lambda v, d: _var(v, ddof=d), _NAN)(a, axis=axis, keepdims=keepdims, ddof=ddof)
            return _var(z, axis=axis, ddof=ddof, keepdims=keepdims)
        ok = _N().logical_not(m)
        cnt = _count(ok, axis, True)
        avg = _count_div(_red(_N().sum, z, axis, True), cnt)
        d = _N().where(m, 0.0, z - avg)
        v = _red(_N().sum, d * d, axis, keepdims)
        dof = _count(ok, axis, keepdims) - ddof
        return _count_div(v, dof)
    def _nanstd(a, axis=None, out=None, keepdims=False, **kw):
        v = _nanvar(a, axis=axis, out=out, keepdims=keepdims, **kw)
        return _N().sqrt(v) if hasattr(v, 'shape') else math.sqrt(v) if v == v else _NAN
    def _nanred(name, fn, empty):
        def f(a, axis=None, out=None, keepdims=False, **kw):
            if out is not None:
                raise NotImplementedError("%s(): out= is not supported" % name)
            _s_refuse(name, kw, 'ddof')
            ddof = kw.get('ddof', 0)
            def one(v):
                v = _notnan(v)
                if len(v) == 0 or (len(v.shape) == 0):
                    return empty
                return fn(v, ddof) if name in ('nanstd', 'nanvar') else fn(v)
            return _axis_apply(a, axis, one, keepdims)
        return f
    def _nanarg(name, best):
        def f(a, axis=None, out=None, keepdims=False):
            if out is not None:
                raise NotImplementedError("%s(): out= is not supported" % name)
            def one(v):
                k, bv = -1, None
                for i in range(len(v)):
                    e = v[i]
                    if e != e:
                        continue
                    if bv is None or best(e, bv):
                        k, bv = i, e
                if k < 0:
                    raise ValueError("All-NaN slice encountered")
                return k
            return _axis_apply(a, axis, one, keepdims)
        return f

    # percentile and quantile: numpy's default method, 'linear'
    def _quant1(v, q):
        s = _N().sort(_A(v))
        n = len(s)
        if n == 0:
            return _NAN
        if n and float(s[n - 1]) != float(s[n - 1]):
            return _NAN                      # numpy: a nan anywhere is the answer
        pos = q * (n - 1)
        lo = int(math.floor(pos))
        hi = min(lo + 1, n - 1)
        t = pos - lo
        a, b = float(s[lo]), float(s[hi])
        # numpy's _lerp: from below for t < 0.5, from above otherwise
        d = b - a
        return b - d * (1 - t) if t >= 0.5 else a + d * t
    _QMETHODS = ('inverted_cdf', 'averaged_inverted_cdf', 'closest_observation',
                 'interpolated_inverted_cdf', 'hazen', 'weibull', 'linear', 'median_unbiased',
                 'normal_unbiased', 'lower', 'higher', 'midpoint', 'nearest')
    def _quantile(a, q, axis=None, out=None, overwrite_input=False, method='linear', keepdims=False, **kw):
        # numpy checks the method and the weights before anything else
        if method not in _QMETHODS:
            raise ValueError("'%s' is not a valid method. Use one of: %s" % (method, list(_QMETHODS)))
        if kw.get('weights') is not None:
            if method != 'inverted_cdf':
                raise ValueError("Only method 'inverted_cdf' supports weights. Got: %s." % method)
            w = _A(kw['weights'])
            if bool(_unp.any(w < 0)):
                raise ValueError("Weights must be non-negative.")
        if out is not None or method != 'linear' or kw:
            raise NotImplementedError("quantile(): only method='linear', without out= or weights=, is supported")
        qs = q
        if hasattr(q, 'shape') or isinstance(q, (list, tuple)):
            qa = _flat(_A(q))
            for e in qa:
                if not (0.0 <= float(e) <= 1.0):
                    raise ValueError("Quantiles must be in the range [0, 1]")
            rs = [_axis_apply(a, axis, lambda v, e=float(e): _quant1(v, e), keepdims) for e in qa]
            if all(not hasattr(r, 'shape') for r in rs):
                return _N().array(rs)
            return _N().array([r.tolist() if hasattr(r, 'tolist') else r for r in rs])
        if not (0.0 <= float(q) <= 1.0):
            raise ValueError("Quantiles must be in the range [0, 1]")
        return _axis_apply(a, axis, lambda v: _quant1(v, float(q)), keepdims)
    def _percentile(a, q, axis=None, out=None, overwrite_input=False, method='linear', keepdims=False, **kw):
        if hasattr(q, 'shape') or isinstance(q, (list, tuple)):
            q = _A(q) / 100.0
        else:
            q = q / 100.0
        return _quantile(a, q, axis, out, overwrite_input, method, keepdims, **kw)

    # comparisons of whole arrays
    def _isclose(a, b, rtol=1e-05, atol=1e-08, equal_nan=False):
        a, b = _lift(a, b)
        # Booleans compare as numbers (numpy computes isclose in float)
        if _isboolarr(a):
            a = a * 1.0
        if _isboolarr(b):
            b = b * 1.0
        if not hasattr(a, 'shape'):
            if a == b:
                return True
            if a != a or b != b:
                return bool(equal_nan and a != a and b != b)
            if abs(a) == _INF or abs(b) == _INF:
                return False
            return abs(a - b) <= atol + rtol * abs(b)
        if _s_size(a) == 0 or _s_size(b) == 0:
            return (a == b)
        d = abs(a - b)
        fin = _N().isfinite(a) & _N().isfinite(b) if not _iscplx(a) and not _iscplx(b) else (abs(a) < _INF) & (abs(b) < _INF)
        close = (d <= atol + rtol * abs(b)) & fin
        same = (a == b)
        r = close | same
        if equal_nan:
            r = r | (_isnan(a) & _isnan(b))
        return r
    def _allclose(a, b, rtol=1e-05, atol=1e-08, equal_nan=False):
        r = _isclose(a, b, rtol, atol, equal_nan)
        return bool(_N().all(r)) if hasattr(r, 'shape') else bool(r)
    def _array_equal(a1, a2, equal_nan=False):
        a1, a2 = _A(a1), _A(a2)
        if tuple(a1.shape) != tuple(a2.shape):
            return False
        if _s_size(a1) == 0:
            return True
        r = (a1 == a2)
        if equal_nan:
            r = r | (_isnan(a1) & _isnan(a2))
        return bool(_N().all(r))
    def _array_equiv(a1, a2):
        a1, a2 = _A(a1), _A(a2)
        try:
            r = (a1 == a2)
        except ValueError:
            return False
        return bool(_N().all(r)) if hasattr(r, 'shape') else bool(r)

    # ---- shape
    def _copy(a, order='K', subok=False):
        return _A(a).copy() if hasattr(a, 'shape') else _N().array(a)
    def _reshape(a, *args, **kw):
        _s_refuse("reshape", kw, 'newshape', 'shape', 'order', 'copy')
        if kw.get('order', 'C') != 'C' or kw.get('copy') is not None:
            raise NotImplementedError("reshape(): only order='C' is supported")
        shape = args[0] if args else kw.get('shape', kw.get('newshape'))
        if len(args) > 1:
            if args[1] != 'C':
                raise NotImplementedError("reshape(): only order='C' is supported")
        if isinstance(shape, int):
            shape = (shape,)
        return _A(a).reshape(tuple(shape))
    def _transpose(a, axes=None):
        a = _A(a)
        if axes is not None and tuple(axes) not in ((1, 0), (0, 1), (0,)):
            raise ValueError("axes don't match array")
        if len(a.shape) < 2 or (axes is not None and tuple(axes) in ((0, 1), (0,))):
            return a.copy() if axes is not None else a
        return a.transpose()
    def _squeeze(a, axis=None):
        a = _A(a)
        sh = tuple(a.shape)
        if axis is not None:
            axes = axis if isinstance(axis, tuple) else (axis,)
            axes = tuple(x % len(sh) for x in axes)
            for x in axes:
                if sh[x] != 1:
                    raise ValueError("cannot select an axis to squeeze out which has size not equal to one")
            keep = tuple(sh[i] for i in range(len(sh)) if i not in axes)
        else:
            keep = tuple(d for d in sh if d != 1)
        if len(keep) == len(sh):
            return a
        if len(keep) == 0:
            return _flat(a)[0]                      # numpy: a 0-d array; here its element
        return a.reshape(keep)
    def _expand_dims(a, axis):
        a = _A(a)
        if len(a.shape) != 1:
            raise ValueError("expand_dims: the result would have more than 2 dimensions (ulab holds 2)")
        ax = axis % 2
        return a.reshape((1, len(a)) if ax == 0 else (len(a), 1))
    def _swapaxes(a, axis1, axis2):
        a = _A(a)
        nd = len(a.shape)
        if axis1 % nd == axis2 % nd or nd < 2:
            return a
        return a.transpose()
    def _moveaxis(a, source, destination):
        return _swapaxes(a, source, destination)
    def _atleast_1d(*arys):
        r = [(_N().array([x]) if not hasattr(x, 'shape') and not isinstance(x, (list, tuple)) else _A(x)) for x in arys]
        return r[0] if len(r) == 1 else r
    def _atleast_2d(*arys):
        out = []
        for x in arys:
            a = _N().array([x]) if not hasattr(x, 'shape') and not isinstance(x, (list, tuple)) else _A(x)
            out.append(a.reshape((1, len(a))) if len(a.shape) == 1 else a)
        return out[0] if len(out) == 1 else out
    def _shape(a):
        if hasattr(a, 'shape'):
            return tuple(a.shape)
        if isinstance(a, (list, tuple)):
            return tuple(_A(a).shape)
        return ()
    def _ndim(a):
        if hasattr(a, 'shape'):
            return len(a.shape)
        if isinstance(a, (list, tuple)):
            return len(_A(a).shape)
        return 0
    def _seq(tup):
        return [tup[i] for i in range(len(tup))] if hasattr(tup, 'shape') else list(tup)
    def _as2d_rows(seq):
        return [(_A(x).reshape((1, len(_A(x)))) if len(_A(x).shape) == 1 else _A(x)) for x in seq]
    def _vstack(tup, dtype=None, casting='same_kind'):
        if dtype is not None:
            raise NotImplementedError("vstack(): dtype= is not supported")
        return _N().concatenate(tuple(_as2d_rows(_seq(tup))), axis=0)
    def _hstack(tup, dtype=None, casting='same_kind'):
        if dtype is not None:
            raise NotImplementedError("hstack(): dtype= is not supported")
        arrs = [(_N().array([x]) if not hasattr(x, 'shape') and not isinstance(x, (list, tuple)) else _A(x)) for x in _seq(tup)]
        if all(len(x.shape) == 1 for x in arrs):
            return _N().concatenate(tuple(arrs), axis=0)
        return _N().concatenate(tuple(arrs), axis=1)
    def _column_stack(tup):
        arrs = [_A(x) for x in _seq(tup)]
        cols = [(x.reshape((len(x), 1)) if len(x.shape) == 1 else x) for x in arrs]
        return _N().concatenate(tuple(cols), axis=1)
    def _stack(arrays, axis=0, out=None, dtype=None, casting='same_kind'):
        if out is not None or dtype is not None:
            raise NotImplementedError("stack(): out= and dtype= are not supported")
        items = _seq(arrays)
        if not items:
            raise ValueError("need at least one array to stack")
        if all(not hasattr(x, 'shape') and not isinstance(x, (list, tuple)) for x in items):
            return _N().array(items)                   # scalars stack into a 1-D array
        arrs = [_A(x) for x in items]
        sh = tuple(arrs[0].shape)
        for x in arrs:
            if tuple(x.shape) != sh:
                raise ValueError("all input arrays must have the same shape")
        if len(sh) != 1:
            raise ValueError("stack: the result would have more than 2 dimensions (ulab holds 2)")
        ax = axis % 2
        if ax == 0:
            return _vstack(arrs)
        return _column_stack(arrs)
    def _append(arr, values, axis=None):
        arr, values = _A(arr), _A(values)
        if axis is None:
            return _N().concatenate((_flat(arr), _flat(values)))
        return _N().concatenate((arr, values), axis=axis)
    def _insert(arr, obj, values, axis=None):
        arr = _A(arr)
        if axis is None:
            arr = _flat(arr)
            axis = 0
        nd = len(arr.shape)
        ax = axis % nd
        n = arr.shape[ax]
        if hasattr(obj, 'shape') and _s_size(obj) and not (_isint(obj) or _isboolarr(obj)):
            raise IndexError("arrays used as indices must be of integer (or boolean) type")
        if isinstance(obj, slice) or hasattr(obj, 'shape') or isinstance(obj, (list, tuple)):
            idx = list(range(n))[obj] if isinstance(obj, slice) else [int(i) for i in (_flat(obj) if hasattr(obj, 'shape') else obj)]
            vals = _flat(_A(values))
            if len(vals) == 1:
                vals = [vals[0]] * len(idx)
            if nd != 1:
                raise NotImplementedError("insert(): a sequence of positions into a 2-D array is not supported")
            idx = [i + n if i < 0 else i for i in idx]
            order = sorted(range(len(idx)), key=lambda k: idx[k])
            out, src, k = [], 0, 0
            res = arr.tolist()
            ins = sorted([(idx[k], k) for k in range(len(idx))])
            for shift, (pos, k) in enumerate(ins):
                res.insert(pos + shift, vals[k])
            return _N().array(res, dtype=arr.dtype)
        i = int(obj)
        if i < 0:
            i += n
        if not (0 <= i <= n):
            raise IndexError("index %d is out of bounds for axis %d with size %d" % (int(obj), ax, n))
        v = _A(values)
        if nd == 1:
            v = _flat(v) if len(v.shape) else v
            return _N().concatenate((arr[:i], (v * 1) if hasattr(v, 'shape') else _N().array([v]), arr[i:]))
        if ax == 0:
            row = v if len(v.shape) == 2 else (v.reshape((1, len(v))) if len(v) == arr.shape[1] else _N().full((1, arr.shape[1]), float(v[0])))
            return _N().concatenate((arr[:i, :], row, arr[i:, :]), axis=0)
        col = v.reshape((len(v), 1)) if len(v.shape) == 1 and len(v) == arr.shape[0] else (v if len(v.shape) == 2 else _N().full((arr.shape[0], 1), float(_flat(v)[0])))
        return _N().concatenate((arr[:, :i], col, arr[:, i:]), axis=1)
    def _split_points(n, ios, equal):
        if isinstance(ios, float):
            ios = int(ios)
        if isinstance(ios, int):
            if equal and n % ios:
                raise ValueError("array split does not result in an equal division")
            q, r = n // ios, n % ios
            pts, at = [], 0
            for k in range(ios - 1):
                at += q + (1 if k < r else 0)
                pts.append(at)
            return pts
        return [int(i) for i in ios]
    def _split_impl(ary, ios, axis, equal):
        if isinstance(ios, int) and not isinstance(ios, bool) and ios <= 0:
            raise ValueError("number sections must be larger than 0.")
        a = _A(ary)
        nd = len(a.shape)
        ax = axis % nd
        n = a.shape[ax]
        pts = [0] + _split_points(n, ios, equal) + [n]
        out = []
        for k in range(len(pts) - 1):
            lo, hi = max(0, min(pts[k], n)), max(0, min(pts[k + 1], n))
            if nd == 1:
                out.append(a[lo:hi])
            elif ax == 0:
                out.append(a[lo:hi, :])
            else:
                out.append(a[:, lo:hi])
        return out
    def _s_split(ary, indices_or_sections, axis=0):
        return _split_impl(ary, indices_or_sections, axis, True)
    def _array_split(ary, indices_or_sections, axis=0):
        return _split_impl(ary, indices_or_sections, axis, False)
    def _hsplit(ary, ios):
        if isinstance(ary, (int, float, complex)):
            raise ValueError("hsplit only works on arrays of 1 or more dimensions")
        a = _A(ary)
        return _split_impl(a, ios, 0 if len(a.shape) == 1 else 1, True)
    def _vsplit(ary, ios):
        a = _A(ary)
        if len(a.shape) < 2:
            raise ValueError("vsplit only works on arrays of 2 or more dimensions")
        return _split_impl(a, ios, 0, True)
    def _tile(A, reps):
        a = _A(A)
        reps = (reps,) if isinstance(reps, int) else tuple(reps)
        if len(reps) > 2 or (len(a.shape) == 2 and len(reps) > 2):
            raise ValueError("tile: the result would have more than 2 dimensions (ulab holds 2)")
        if len(a.shape) == 1:
            if len(reps) == 1:
                return _N().concatenate(tuple(a for _ in range(reps[0]))) if reps[0] else a[0:0]
            a = a.reshape((1, len(a)))
        r0, r1 = (1, reps[0]) if len(reps) == 1 else reps
        row = _N().concatenate(tuple(a for _ in range(r1)), axis=1) if r1 else a[:, 0:0]
        return _N().concatenate(tuple(row for _ in range(r0)), axis=0) if r0 else row[0:0, :]
    def _repeat(a, repeats, axis=None):
        a = _A(a)
        if axis is None:
            a = _flat(a)
            axis = 0
        nd = len(a.shape)
        ax = axis % nd
        n = a.shape[ax]
        if isinstance(repeats, float):
            repeats = int(repeats)
        reps = [repeats] * n if isinstance(repeats, int) else [int(r) for r in (_flat(repeats) if hasattr(repeats, 'shape') else repeats)]
        if len(reps) != n:
            raise ValueError("operands could not be broadcast together")
        idx = []
        for i in range(n):
            idx += [i] * reps[i]
        if nd == 1:
            return a[idx] if idx else a[0:0]
        if ax == 0:
            return a[idx] if idx else a[0:0, :]
        return a.transpose()[idx].transpose() if idx else a[:, 0:0]
    def _rot90(m, k=1, axes=(0, 1)):
        m = _A(m)
        if len(m.shape) != 2:
            raise ValueError("Axes must be different.")
        if tuple(axes) == (1, 0):
            k = -k
        elif tuple(axes) != (0, 1):
            raise ValueError("Axes must be different.")
        k %= 4
        if k == 0:
            return m
        if k == 1:
            return m[:, ::-1].transpose()
        if k == 2:
            return m[::-1, ::-1]
        return m.transpose()[:, ::-1]
    def _fliplr(m):
        m = _A(m)
        if len(m.shape) < 2:
            raise ValueError("Input must be >= 2-d.")
        return m[:, ::-1]
    def _flipud(m):
        m = _A(m)
        return m[::-1]

    # ---- creation
    def _np_dtname(a):
        if _isboolarr(a):
            return 'bool'
        d = int(a.dtype) if hasattr(a, 'dtype') else int(a)
        return {int(_unp.int8): 'int8', int(_unp.uint8): 'uint8', int(_unp.int16): 'int16',
                int(_unp.uint16): 'uint16', int(_unp.int32): 'int32', int(_unp.float): 'float64',
                int(_unp.complex): 'complex128'}.get(d, '?')
    def _int_fill_check(fv, dt):
        if isinstance(fv, int) and not isinstance(fv, bool) and dt is not None:
            lim = {int(_unp.int8): (-128, 127), int(_unp.uint8): (0, 255), int(_unp.int16): (-32768, 32767),
                   int(_unp.uint16): (0, 65535), int(_unp.int32): (-2147483648, 2147483647)}.get(int(dt))
            if lim and not lim[0] <= fv <= lim[1]:
                names = {int(_unp.int8): 'int8', int(_unp.uint8): 'uint8', int(_unp.int16): 'int16',
                         int(_unp.uint16): 'uint16', int(_unp.int32): 'int32'}
                raise OverflowError("Python integer %d out of bounds for %s" % (fv, names[int(dt)]))
    def _like(name):
        def f(a, *args, dtype=None, order='K', subok=True, shape=None, device=None, fill_value=_NOVALUE):
            if device not in (None, 'cpu'):
                raise ValueError('Device not understood. Only "cpu" is allowed, but received: %s' % (device,))
            a = _A(a)
            sh = tuple(a.shape) if shape is None else ((shape,) if isinstance(shape, int) else tuple(shape))
            # a Boolean array's own type is bool (its storage is uint8)
            dt = dtype if dtype is not None else (_unp.bool if _isboolarr(a) else a.dtype)
            if name == 'full_like':
                if fill_value is not _NOVALUE:
                    args = (fill_value,) + tuple(args)
                if not args:
                    raise TypeError("full_like() missing required argument 'fill_value'")
                fv = args[0]
                if not (_isboolarr(a) and dtype is None):
                    _int_fill_check(fv, _dt(dt) if not isinstance(dt, int) else dt)
                if hasattr(fv, 'shape') or isinstance(fv, (list, tuple)):
                    r = _N().zeros(sh) + _A(fv)
                    return _N().array(r, dtype=dt) if not _iscplx(r) else r
                return _N().full(sh, fv, dtype=dt)
            if args:
                raise TypeError("%s() takes 1 positional argument" % name)
            return _N().ones(sh, dtype=dt) if name == 'ones_like' else _N().zeros(sh, dtype=dt)
        return f
    def _identity(n, dtype=None):
        return _N().eye(n, dtype=dtype) if dtype is not None else _N().eye(n)
    def _tri(N, M=None, k=0, dtype=float):
        N = int(N)
        M = N if M is None else int(M)
        rows = [[1.0 if j <= i + k else 0.0 for j in range(M)] for i in range(N)]
        return _N().array(rows, dtype=dtype) if dtype is not float else _N().array(rows)
    def _tril(m, k=0):
        m = _A(m)
        if len(m.shape) == 1:
            m = _N().concatenate(tuple(m.reshape((1, len(m))) for _ in range(len(m))), axis=0)
        mask = _tri(m.shape[0], m.shape[1], k)
        if _iscplx(m):
            return m * mask
        return _N().where(mask > 0.5, m, 0)          # a product would sign the zeros
    def _triu(m, k=0):
        m = _A(m)
        if len(m.shape) == 1:
            m = _N().concatenate(tuple(m.reshape((1, len(m))) for _ in range(len(m))), axis=0)
        mask = 1.0 - _tri(m.shape[0], m.shape[1], k - 1)
        if _iscplx(m):
            return m * mask
        return _N().where(mask > 0.5, m, 0)
    def _vander(x, N=None, increasing=False):
        x = _flat(_A(x))
        N = len(x) if N is None else N
        cols = [[float(v) ** p if not _iscplx(x) else complex(v) ** p for v in x] for p in range(N)]
        if not increasing:
            cols.reverse()
        rows = [[cols[p][i] for p in range(N)] for i in range(len(x))]
        return _N().array(rows)
    def _outer(a, b, out=None):
        if out is not None:
            raise NotImplementedError("outer(): out= is not supported")
        a, b = _flat(_A(a)), _flat(_A(b))
        return a.reshape((len(a), 1)) * b.reshape((1, len(b)))
    def _inner(a, b):
        if isinstance(a, (int, float, complex)) or isinstance(b, (int, float, complex)):
            # numpy converts both with asarray, so a Python int is not weak
            # here: inner(int8 array, 3) is int64 (int32 here), not int8
            if not hasattr(a, 'shape') and not hasattr(b, 'shape'):
                return a * b
            return _N().multiply(_A(a), _A(b))
        a, b = _A(a), _A(b)
        if len(a.shape) == 1 and len(b.shape) == 1:
            return _N().dot(a, b)
        if len(b.shape) == 1:
            return _N().dot(a, b)
        return _N().dot(a, b.transpose())
    def _kron(a, b):
        a, b = _A(a), _A(b)
        if len(a.shape) == 1 and len(b.shape) == 1:
            return _flat(_outer(a, b))
        a = a.reshape((1, len(a))) if len(a.shape) == 1 else a
        b = b.reshape((1, len(b))) if len(b.shape) == 1 else b
        rows = []
        for i in range(a.shape[0]):
            rows.append(_N().concatenate(tuple(a[i, j] * b for j in range(a.shape[1])), axis=1))
        return _N().concatenate(tuple(rows), axis=0)
    def _diagflat(v, k=0):
        return _N().diag(_flat(_A(v)), k=k)
    def _diagonal(a, offset=0, axis1=0, axis2=1):
        a = _A(a)
        if len(a.shape) != 2:
            raise ValueError("diag requires an array of at least two dimensions")
        if (axis1 % 2, axis2 % 2) == (1, 0):
            a = a.transpose()
        n, m = a.shape
        vals = [a[i, i + offset] for i in range(n) if 0 <= i + offset < m]
        return _N().array(vals, dtype=a.dtype) if vals else a[0, 0:0]

    # ---- polynomials (coefficients highest power first, as numpy's poly*)
    def _poly(seq_of_zeros):
        z = _A(seq_of_zeros)
        if len(z.shape) == 2 and z.shape[0] == z.shape[1] and z.shape[0] > 0:
            z = _N().linalg.eigvals(z)
        c = [1.0]
        for r in _flat(z):
            r = complex(r) if isinstance(r, complex) or _iscplx(z) else float(r)
            c = [c[i] - (r * c[i - 1] if i > 0 else 0) for i in range(len(c))] + [-r * c[-1]]
        if all(isinstance(v, complex) for v in c):
            if all(abs(v.imag) <= 1e-14 * max(1.0, abs(v)) for v in c) and _iscplx(z):
                # numpy returns the real coefficients when the roots come in conjugate pairs
                rs = sorted([complex(r) for r in _flat(z) if complex(r).imag > 0], key=lambda q: (q.real, q.imag))
                cs = sorted([complex(r).conjugate() for r in _flat(z) if complex(r).imag < 0], key=lambda q: (q.real, q.imag))
                if rs == cs:
                    c = [v.real for v in c]
        return _N().array(c)
    def _polyder(p, m=1):
        c = [complex(v) if isinstance(v, complex) else float(v) for v in _flat(_A(p))]
        for _ in range(int(m)):
            n = len(c) - 1
            c = [c[i] * (n - i) for i in range(n)] or [0.0]
        return _N().array(c)
    def _polyint(p, m=1, k=None):
        c = [v if isinstance(v, complex) else float(v) for v in _flat(_A(p))]
        m = int(m)
        ks = [0.0] * m if k is None else ([k] * m if not isinstance(k, (list, tuple)) else list(k))
        for j in range(m):
            n = len(c)
            c = [c[i] / (n - i) for i in range(n)] + [ks[j]]
        return _N().array(c)
    def _pad_left(a, b):
        a, b = [v for v in _flat(_A(a))], [v for v in _flat(_A(b))]
        n = max(len(a), len(b))
        return [0.0] * (n - len(a)) + a, [0.0] * (n - len(b)) + b
    def _polyadd(a1, a2):
        a, b = _pad_left(a1, a2)
        return _N().array([x + y for x, y in zip(a, b)])
    def _polysub(a1, a2):
        a, b = _pad_left(a1, a2)
        return _N().array([x - y for x, y in zip(a, b)])
    def _polymul(a1, a2):
        a, b = _flat(_A(a1)), _flat(_A(a2))
        return _N().convolve(a, b)
    def _polydiv(u, v):
        num = lambda x: x if isinstance(x, complex) else float(x)
        u = [num(x) for x in _flat(_A(u))]
        v = [num(x) for x in _flat(_A(v))]
        while v and v[0] == 0:
            v = v[1:]
        if not v:
            raise ZeroDivisionError("polydiv: the divisor is zero")
        n, d = len(u), len(v)
        if n < d:
            return _N().array([0.0]), _N().array(u)
        q = [0.0] * (n - d + 1)
        r = list(u)
        for k in range(n - d + 1):
            q[k] = r[k] / v[0]
            for j in range(d):
                r[k + j] -= q[k] * v[j]
        rem = r[n - d + 1:] if d > 1 else [0.0]
        while len(rem) > 1 and abs(rem[0]) <= 1e-14 * max([abs(x) for x in u] + [1.0]):
            rem = rem[1:]
        return _N().array(q), _N().array(rem)
    # ---- calculus, statistics, signal
    def _qdiv(a, b):
        if b != 0:
            return a / b
        if isinstance(a, complex):
            return complex(_qdiv(a.real, 0.0), _qdiv(a.imag, 0.0))
        return _NAN if a == 0 or a != a else math.copysign(_INF, a)
    def _gradient1(f, h, edge_order):
        n = len(f)
        if n < edge_order + 1:
            raise ValueError("Shape of array too small to calculate a numerical gradient, "
                             "at least (edge_order + 1) elements are required.")
        f = [complex(v) if isinstance(v, complex) else float(v) for v in f]
        if isinstance(h, (int, float, complex)):
            x = None
            dx = [h] * (n - 1)
        else:
            x = list(h)
            if len(x) != n:
                raise ValueError("when 1d, distances must match the length of the corresponding dimension")
            dx = [x[i + 1] - x[i] for i in range(n - 1)]
        g = [0.0] * n
        for i in range(1, n - 1):
            hs, hd = dx[i - 1], dx[i]
            if x is None:
                # uniform spacing: numpy's central difference, (f[i+1] - f[i-1]) / 2h
                g[i] = _qdiv(f[i + 1] - f[i - 1], 2.0 * hs)
            else:
                g[i] = _qdiv(hs * hs * f[i + 1] + (hd * hd - hs * hs) * f[i] - hd * hd * f[i - 1], hs * hd * (hd + hs))
        if edge_order == 1:
            g[0] = _qdiv(f[1] - f[0], dx[0])
            g[-1] = _qdiv(f[-1] - f[-2], dx[-1])
        else:
            h1, h2 = dx[0], dx[1]
            a, b, c = -(2 * h1 + h2) / (h1 * (h1 + h2)), (h1 + h2) / (h1 * h2), -h1 / (h2 * (h1 + h2))
            g[0] = a * f[0] + b * f[1] + c * f[2]
            h1, h2 = dx[-2], dx[-1]
            a, b, c = h2 / (h1 * (h1 + h2)), -(h2 + h1) / (h1 * h2), (2 * h2 + h1) / (h2 * (h1 + h2))
            g[-1] = a * f[-3] + b * f[-2] + c * f[-1]
        return g
    def _gradient(f, *varargs, axis=None, edge_order=1):
        if edge_order not in (1, 2):
            raise ValueError("'edge_order' greater than 2 not supported")
        a = _A(f)
        nd = len(a.shape)
        for ax_ in ([axis] if isinstance(axis, int) else (list(axis) if axis is not None else [])):
            if not -nd <= ax_ < nd:
                raise _AxisError("axis %d is out of bounds for array of dimension %d" % (ax_, nd))
        axes = list(range(nd)) if axis is None else ([axis % nd] if isinstance(axis, int) else [x % nd for x in axis])
        sp = list(varargs)
        if len(sp) == 0:
            sp = [1.0] * len(axes)
        elif len(sp) == 1 and len(axes) > 1 and not isinstance(sp[0], (int, float, complex)):
            raise TypeError("invalid number of arguments")
        elif len(sp) == 1 and len(axes) > 1:
            sp = sp * len(axes)
        if len(sp) != len(axes):
            raise TypeError("invalid number of arguments")
        sp = [s if isinstance(s, (int, float, complex)) else [v for v in _flat(_A(s))] for s in sp]
        outs = []
        for ax, h in zip(axes, sp):
            if nd == 1:
                outs.append(_N().array(_gradient1(a, h, edge_order)))
            elif ax == 0:
                cols = [_gradient1(a[:, j], h, edge_order) for j in range(a.shape[1])]
                outs.append(_N().array([[cols[j][i] for j in range(a.shape[1])] for i in range(a.shape[0])]))
            else:
                outs.append(_N().array([_gradient1(a[i, :], h, edge_order) for i in range(a.shape[0])]))
        return outs[0] if len(outs) == 1 else tuple(outs)
    def _trapezoid(y, x=None, dx=1.0, axis=-1):
        y = _A(y)
        def one(v, xs):
            s = 0.0
            for i in range(len(v) - 1):
                h = (xs[i + 1] - xs[i]) if xs is not None else dx
                s += h * (v[i] + v[i + 1]) / 2.0
            return s
        xa = None if x is None else _A(x)
        if len(y.shape) == 1:
            return one(y, None if xa is None else _flat(xa))
        ax = axis % 2
        two = xa is not None and len(xa.shape) == 2          # x per row (or column), as y
        if ax == 1:
            return _N().array([one(y[i, :], None if xa is None else (xa[i, :] if two else xa)) for i in range(y.shape[0])])
        return _N().array([one(y[:, j], None if xa is None else (xa[:, j] if two else xa)) for j in range(y.shape[1])])
    def _conv_mode(mode):
        # numpy's _mode_from_name: a name, or the code 0, 1, 2
        if isinstance(mode, int) and not isinstance(mode, bool) and mode in (0, 1, 2):
            return ('valid', 'same', 'full')[mode]
        if not isinstance(mode, str):
            raise TypeError("convolve/correlate mode not understood")
        if mode not in ('valid', 'same', 'full'):
            raise ValueError("Use one of 'valid', 'same', or 'full' for convolve/correlate mode")
        return mode
    def _np_convolve(a, v, mode='full'):
        # numpy's convolve: the full convolution (ulab's, complex included),
        # 'same' and 'valid' sliced from it as numpy slices them
        mode = _conv_mode(mode)
        a1, v1 = _flat(_A(a)), _flat(_A(v))
        if len(a1) == 0:
            raise ValueError("a cannot be empty")
        if len(v1) == 0:
            raise ValueError("v cannot be empty")
        full = _ulab_convolve(a1, v1)
        n, m = len(a1), len(v1)
        lo, hi = min(n, m), max(n, m)
        if mode == 'full':
            return full
        if mode == 'same':
            st = (lo - 1) // 2
            return full[st:st + hi]
        return full[lo - 1:lo - 1 + hi - lo + 1]
    def _correlate(a, v, mode='valid'):
        mode = _conv_mode(mode)
        a, v = _flat(_A(a)), _flat(_A(v))
        if len(a) == 0:
            raise ValueError("first array argument cannot be empty")
        if len(v) == 0:
            raise ValueError("second array argument cannot be empty")
        n, m = len(a), len(v)
        vv = _N().conj(v) if _iscplx(v) else v
        # numpy's correlate: c[k] = sum_n a[n + k] * conj(v[n]), k from -(m-1) to n-1
        full = []
        for k in range(-(m - 1), n):
            s = 0
            for j in range(m):
                i = j + k
                if 0 <= i < n:
                    s = s + a[i] * vv[j]
            full.append(s)
        if n < m:
            full = full[::-1] if True else full
            # numpy swaps the roles when v is longer, and conjugates: same values reversed
            fa, fv = v, a
            full = []
            ww = _N().conj(fv) if _iscplx(fv) else fv
            for k in range(-(n - 1), m):
                s = 0
                for j in range(n):
                    i = j + k
                    if 0 <= i < m:
                        s = s + fa[i] * ww[j]
                full.append(s)
            full = full[::-1]
            if _iscplx(a) or _iscplx(v):
                full = [complex(z).conjugate() for z in full]
            n, m = m, n
        L = len(full)
        if mode == 'full':
            r = full
        elif mode == 'same':
            off = (m - 1) // 2 if True else 0
            start = (L - max(n, m)) // 2
            r = full[start:start + max(n, m)]
        else:
            r = full[m - 1:m - 1 + (max(n, m) - min(n, m) + 1)]
        return _N().array(r)
    def _cov(m, y=None, rowvar=True, bias=False, ddof=None, fweights=None, aweights=None, dtype=None):
        if fweights is not None:
            fw = _A(fweights)
            if not all(float(v) == round(float(v)) for v in _flat(fw)):
                raise TypeError("fweights must be integer")
            if len(fw.shape) > 1:
                raise RuntimeError("cannot handle multidimensional fweights")
            if bool(_unp.any(fw < 0)):
                raise ValueError("fweights cannot be negative")
        if aweights is not None:
            aw = _A(aweights)
            if len(aw.shape) > 1:
                raise RuntimeError("cannot handle multidimensional aweights")
            if bool(_unp.any(aw < 0)):
                raise ValueError("aweights cannot be negative")
        if fweights is not None or aweights is not None or dtype is not None:
            raise NotImplementedError("cov(): fweights=, aweights= and dtype= are not supported")
        X = _A(m)
        if len(X.shape) == 1:
            X = X.reshape((1, len(X)))
        if not rowvar and X.shape[0] != 1:
            X = X.transpose()
        if y is not None:
            Y = _A(y)
            Y = Y.reshape((1, len(Y))) if len(Y.shape) == 1 else (Y if rowvar else Y.transpose())
            X = _N().concatenate((X, Y), axis=0)
        if ddof is None:
            ddof = 0 if bias else 1
        n = X.shape[1]
        if n - ddof <= 0:
            k = X.shape[0]
            return _NAN if k == 1 else _N().full((k, k), _NAN)
        rows = [X[i, :] - _N().mean(X[i, :]) for i in range(X.shape[0])]
        k = len(rows)
        C = [[0.0] * k for _ in range(k)]
        for i in range(k):
            for j in range(k):
                r = rows[j]
                if _iscplx(r):
                    r = _N().conj(r)
                C[i][j] = _N().sum(rows[i] * r) / (n - ddof)
        if k == 1:
            return C[0][0]
        return _N().array(C)
    def _corrcoef(x, y=None, rowvar=True, dtype=None):
        if dtype is not None:
            raise NotImplementedError("corrcoef(): dtype= is not supported")
        c = _cov(x, y, rowvar)
        if not hasattr(c, 'shape'):
            return c / c
        k = c.shape[0]
        d = [math.sqrt(abs(float(c[i, i].real if _iscplx(c) else c[i, i]))) for i in range(k)]
        rows = [[c[i, j] / (d[i] * d[j]) for j in range(k)] for i in range(k)]
        r = _N().array(rows)
        return r if _iscplx(r) else _N().clip(r, -1.0, 1.0)
    def _digitize(x, bins, right=False):
        b = [float(v) for v in _flat(_A(bins))]
        inc = len(b) < 2 or b[-1] >= b[0]
        for k in range(len(b) - 1):
            if (b[k + 1] < b[k]) if inc else (b[k + 1] > b[k]):
                raise ValueError("bins must be monotonically increasing or decreasing")
        def one(v):
            v = float(v)
            if inc:
                k = 0
                for e in b:
                    if (v > e) if right else (v >= e):
                        k += 1
                return k
            k = 0
            for e in b:
                if (v <= e) if right else (v < e):
                    k += 1
            return k
        if not hasattr(x, 'shape') and not isinstance(x, (list, tuple)):
            return one(x)
        xa = _A(x)
        r = _N().array([one(v) for v in _flat(xa)], dtype=_unp.int32)
        return r.reshape(xa.shape) if len(xa.shape) > 1 else r
    # Complex input, as numpy bins it: in its lexicographic order (real part,
    # then imaginary), between complex edges from the lexicographic least to
    # greatest value. (Until 28 Nov 2026 this took the real part, as its
    # comment said numpy did; numpy puts 2-2j below the edge 2+0j.)
    def _ckey(v):
        v = complex(v)
        return (v.real, v.imag)
    def _cedges(vals, bins, rng):
        if not isinstance(bins, int):
            return [complex(v) for v in _flat(_A(bins))]
        if rng is not None:
            lo, hi = complex(rng[0]), complex(rng[1])
        elif vals:
            lo = min(vals, key=_ckey)
            hi = max(vals, key=_ckey)
        else:
            lo, hi = 0j, 1 + 0j
        if lo == hi:
            lo, hi = lo - 0.5, hi + 0.5
        edges = [k * ((hi - lo) / bins) + lo for k in _range(bins + 1)]   # numpy's linspace: k*step + start
        edges[-1] = hi
        return edges
    def _cbin(v, edges):
        # the bin of v, or -1 outside; the last bin is closed on the right
        n = len(edges) - 1
        kv = _ckey(v)
        if kv[0] != kv[0] or kv[1] != kv[1] or kv < _ckey(edges[0]) or kv > _ckey(edges[-1]):
            return -1
        if kv == _ckey(edges[-1]):
            return n - 1
        L, R = 0, n
        while R - L > 1:
            m = (L + R) // 2
            if kv >= _ckey(edges[m]):
                L = m
            else:
                R = m
        return L
    def _chistogram(a, bins, range, density, weights):
        vals = [complex(v) for v in _flat(a)]
        w = None if weights is None else [float(v) for v in _flat(_A(weights))]
        if isinstance(bins, str):
            raise NotImplementedError("histogram(): bin estimators ('auto', ...) are not supported")
        edges = _cedges(vals, bins, range)
        nb = len(edges) - 1
        counts = [0.0] * nb
        for i, v in enumerate(vals):
            k = _cbin(v, edges)
            if k >= 0:
                counts[k] += 1.0 if w is None else w[i]
        if density:
            tot = sum(counts)
            hist = _N().array([counts[k] / tot / (edges[k + 1] - edges[k]) for k in _range(nb)])
        elif w is None:
            hist = _N().array([int(c) for c in counts], dtype=_unp.int32)
        else:
            hist = _N().array(counts)
        return hist, _N().array(edges)
    def _histogram(a, bins=10, range=None, density=None, weights=None):
        a = _A(a)
        if _iscplx(a):
            return _chistogram(a, bins, range, density, weights)
        a = [float(v) for v in _flat(a)]
        w = None if weights is None else [float(v) for v in _flat(_A(weights))]
        if isinstance(bins, float):
            raise TypeError("`bins` must be an integer, a string, or an array")
        if range is not None and float(range[0]) > float(range[1]):
            raise ValueError("max must be larger than min in range parameter.")
        if isinstance(bins, int):
            if bins < 1:
                raise ValueError("`bins` must be positive, when an integer")
            if range is not None:
                lo, hi = float(range[0]), float(range[1])
            elif a:
                lo, hi = min(a), max(a)
            else:
                lo, hi = 0.0, 1.0
            if lo == hi:
                lo, hi = lo - 0.5, hi + 0.5
            edges = [k * ((hi - lo) / bins) + lo for k in _range(bins + 1)]   # numpy's linspace: k*step + start
            edges[-1] = hi
        elif isinstance(bins, str):
            raise NotImplementedError("histogram(): bin estimators ('auto', ...) are not supported")
        else:
            given = _A(bins)                 # numpy hands the edges back as given
            edges = [float(v) for v in _flat(given)]
            for k in _range(len(edges) - 1):
                if edges[k + 1] < edges[k]:
                    raise ValueError("`bins` must increase monotonically, when an array")
        nb = len(edges) - 1
        counts = [0.0] * nb
        lo, hi = edges[0], edges[-1]
        for i, v in enumerate(a):
            if v < lo or v > hi or v != v:
                continue
            # the bin by bisection; the last bin is closed on the right
            k = nb - 1 if v == hi else 0
            if v != hi:
                L, R = 0, nb
                while R - L > 1:
                    mid = (L + R) // 2
                    if v >= edges[mid]:
                        L = mid
                    else:
                        R = mid
                k = L
            counts[k] += 1.0 if w is None else w[i]
        if density:
            tot = sum(counts)
            # numpy: n / np.diff(edges) / n.sum() -- the width first
            counts = [counts[k] / (edges[k + 1] - edges[k]) / tot for k in _range(nb)]
            hist = _N().array(counts)
        elif w is None:
            hist = _N().array([int(c) for c in counts], dtype=_unp.int32)
        else:
            hist = _N().array(counts)
        if not isinstance(bins, int):
            # explicit edges come back in their own type: integer edges stay
            # integer, as numpy's np.asarray(bins)
            return hist, _N().array(given)
        return hist, _N().array(edges)
    _range = range
    def _unwrap(p, discont=None, axis=-1, period=6.283185307179586):
        a = _A(p)
        if len(a.shape) != 1:
            ax = axis % 2
            if ax == 1:
                return _N().array([_unwrap(a[i, :], discont, -1, period).tolist() for i in _range(a.shape[0])])
            cols = [_unwrap(a[:, j], discont, -1, period).tolist() for j in _range(a.shape[1])]
            return _N().array([[cols[j][i] for j in _range(a.shape[1])] for i in _range(a.shape[0])])
        half = period / 2.0
        disc = half if discont is None else max(discont, half)
        v = [float(x) for x in a]
        out = list(v)
        corr = 0.0
        for i in _range(1, len(v)):
            d = v[i] - v[i - 1]
            dm = ((d + half) % period) - half
            if dm == -half and d > 0:
                dm = half
            c = dm - d
            if abs(d) < disc:
                c = 0.0
            corr += c
            out[i] = v[i] + corr
        return _N().array(out)
    def _argwhere(a):
        a = _A(a)
        if len(a.shape) == 1:
            idx = [i for i in _range(len(a)) if a[i]]
            return _N().array([[i] for i in idx], dtype=_unp.int32) if idx else _N().zeros((0, 1), dtype=_unp.int32)
        idx = [[i, j] for i in _range(a.shape[0]) for j in _range(a.shape[1]) if a[i, j]]
        return _N().array(idx, dtype=_unp.int32) if idx else _N().zeros((0, 2), dtype=_unp.int32)
    def _flatnonzero(a):
        f = _flat(_A(a))
        return _N().array([i for i in _range(len(f)) if f[i]], dtype=_unp.int32)

    # ---- fft: the real-input transforms and the frequency grids
    def _rfft(a, n=None, axis=-1, norm=None, out=None):
        if norm is not None or out is not None:
            raise NotImplementedError("rfft(): norm= and out= are not supported")
        a = _A(a)
        if len(a.shape) == 2:
            # numpy transforms along the last axis: each row (axis=0, each column)
            if axis % 2 == 1:
                return _N().array([_rfft(a[i, :], n).tolist() for i in range(a.shape[0])])
            cols = [_rfft(a[:, j], n).tolist() for j in range(a.shape[1])]
            return _N().array([[cols[j][i] for j in range(a.shape[1])] for i in range(len(cols[0]))])
        if axis not in (-1, 0):
            raise ValueError("axis out of range")
        if _iscplx(a):
            a = a.real
        N = len(a) if n is None else int(n)
        if N < len(a):
            a = a[:N]
        elif N > len(a):
            a = _N().concatenate((a, _N().zeros(N - len(a))))
        F = _N().fft.fft(a)[:N // 2 + 1]
        # the zero-frequency and (N even) Nyquist terms of a real signal are real
        # exactly; a complex FFT leaves rounding residue in their imaginary parts
        F[0] = complex(F[0]).real
        if N % 2 == 0 and N > 0:
            F[N // 2] = complex(F[N // 2]).real
        return F
    def _irfft(a, n=None, axis=-1, norm=None, out=None):
        if norm is not None or out is not None:
            raise NotImplementedError("irfft(): norm= and out= are not supported")
        a = _A(a)
        if len(a.shape) == 2:
            if axis % 2 == 1:
                return _N().array([_irfft(a[i, :], n).tolist() for i in range(a.shape[0])])
            cols = [_irfft(a[:, j], n).tolist() for j in range(a.shape[1])]
            return _N().array([[cols[j][i] for j in range(a.shape[1])] for i in range(len(cols[0]))])
        if axis not in (-1, 0):
            raise ValueError("axis out of range")
        c = [complex(v) for v in _flat(a)]
        N = 2 * (len(c) - 1) if n is None else int(n)
        m = N // 2 + 1
        c = (c + [0j] * m)[:m]
        full = [0j] * N
        for k in _range(m):
            full[k] = c[k]
        for k in _range(1, N - m + 1):
            full[N - k] = c[k].conjugate()
        full[0] = complex(full[0].real, 0.0)
        if N % 2 == 0 and N > 0:
            full[N // 2] = complex(full[N // 2].real, 0.0)
        r = _N().fft.ifft(_N().array(full))
        return r.real
    def _fftfreq(n, d=1.0, device=None):
        n = int(n)
        v = [(k if k < (n + 1) // 2 else k - n) / (d * n) for k in _range(n)]
        return _N().array(v)
    def _rfftfreq(n, d=1.0, device=None):
        n = int(n)
        return _N().array([k / (d * n) for k in _range(n // 2 + 1)])

    # ---- linalg
    def _matrix_power(a, n):
        a = _A(a)
        if len(a.shape) != 2 or a.shape[0] != a.shape[1]:
            raise _LinAlgError("Last 2 dimensions of the array must be square")
        if not isinstance(n, int):
            raise TypeError("exponent must be an integer")
        if n < 0:
            a = _N().linalg.inv(a)
            n = -n
        r = _N().eye(a.shape[0]) * (1 + 0j) if _iscplx(a) else _N().eye(a.shape[0])
        if _isint(a):
            r = _N().array(r, dtype=a.dtype)
        elif _isboolarr(a):
            r = _N().array(r, dtype=_unp.bool)        # numpy: a Boolean power stays Boolean
        p = a
        while n:
            if n & 1:
                r = _N().dot(r, p)
            p = _N().dot(p, p)
            n >>= 1
        return r
    def _multi_dot(arrays, out=None):
        if out is not None:
            raise NotImplementedError("multi_dot(): out= is not supported")
        arrays = list(arrays)
        if len(arrays) < 2:
            raise ValueError("Expecting at least two arrays.")
        r = arrays[0]
        for b in arrays[1:]:
            r = _N().dot(r, b)
        return r

    # ---- types, constants, predicates
    class _finfo:
        def __init__(self, dtype=float):
            if dtype in (complex, getattr(_unp, 'complex', None)) or (hasattr(dtype, 'dtype') and _iscplx(dtype)) or isinstance(dtype, complex):
                pass
            self.bits = 64
            self.eps = 2.220446049250313e-16
            self.epsneg = 1.1102230246251565e-16
            self.max = 1.7976931348623157e308
            self.min = -1.7976931348623157e308
            self.tiny = 2.2250738585072014e-308
            self.smallest_normal = self.tiny
            self.smallest_subnormal = 5e-324
            self.resolution = 1e-15
            self.precision = 15
            self.machep = -52
            self.negep = -53
            self.maxexp = 1024
            self.minexp = -1022
            self.nmant = 52
            self.nexp = 11
            self.iexp = 11
            self.dtype = _unp.float
        def __repr__(self):
            return "finfo(resolution=1e-15, min=-1.7976931348623157e+308, max=1.7976931348623157e+308, dtype=float64)"
    class _iinfo:
        _LIM = None
        def __init__(self, int_type):
            lim = {int(_unp.uint8): (0, 255, 8), int(_unp.int8): (-128, 127, 8),
                   int(_unp.uint16): (0, 65535, 16), int(_unp.int16): (-32768, 32767, 16),
                   int(_unp.int32): (-2147483648, 2147483647, 32)}
            code = int(int_type.dtype) if hasattr(int_type, 'dtype') else (int(_unp.int32) if int_type is int else int(_dt(int_type)))
            if code not in lim:
                raise ValueError("Invalid integer data type %r." % (int_type,))
            self.min, self.max, self.bits = lim[code]
            self.dtype = code
        def __repr__(self):
            return "iinfo(min=%d, max=%d)" % (self.min, self.max)
    def _isscalar(e):
        return isinstance(e, (int, float, complex, bool, str, bytes))
    def _iscomplexobj(x):
        return _iscplx(x) if hasattr(x, 'dtype') or isinstance(x, complex) else (
            isinstance(x, (list, tuple)) and _iscplx(_A(x)))
    def _isrealobj(x):
        return not _iscomplexobj(x)
    def _iscomplex_el(x):
        x = _A(x) if isinstance(x, (list, tuple)) else x
        if hasattr(x, 'shape'):
            return (x.imag != 0) if _iscplx(x) else (x != x) & (x == x)
        return isinstance(x, complex) and x.imag != 0
    def _isreal_el(x):
        x = _A(x) if isinstance(x, (list, tuple)) else x
        if hasattr(x, 'shape'):
            return (x.imag == 0) if _iscplx(x) else (x == x) | (x != x)
        return not (isinstance(x, complex) and x.imag != 0)

    # numpy name -> shim. Installed by _install_shims() below.
    _SHIMS = {
        'add': _uf2('add', lambda a, b: a + b), 'subtract': _uf2('subtract', lambda a, b: a - b),
        'multiply': _uf2('multiply', lambda a, b: a * b), 'divide': _uf2('divide', lambda a, b: a / b),
        'true_divide': _uf2('true_divide', lambda a, b: a / b),
        'floor_divide': _uf2('floor_divide', lambda a, b: a // b),
        'mod': _uf2('mod', lambda a, b: a % b), 'remainder': _uf2('remainder', lambda a, b: a % b),
        'fmod': _uf2('fmod', _fmod), 'hypot': _uf2('hypot', _hypot),
        'float_power': _uf2('float_power', lambda a, b: (a * 1.0) ** b),
        'greater': _uf2('greater', lambda a, b: a > b), 'greater_equal': _uf2('greater_equal', lambda a, b: a >= b),
        'less': _uf2('less', lambda a, b: a < b), 'less_equal': _uf2('less_equal', lambda a, b: a <= b),
        'copysign': _uf2('copysign', _copysign),
        'negative': _uf1('negative', lambda a: -a), 'positive': _uf1('positive', _positive),
        'absolute': _uf1('absolute', abs), 'fabs': _uf1('fabs', _realonly('fabs', lambda a: abs(a * 1.0))),
        'square': _uf1('square', lambda a: (lambda q: q * q)(_N().array(a, dtype=_unp.int8) if _isboolarr(a) else a)),
        'reciprocal': _uf1('reciprocal', lambda a: 1.0 / a),
        'cbrt': _uf1('cbrt', lambda a: _emap(_cbrt1, a * 1.0 if hasattr(a, 'shape') else float(a))),
        'exp2': _uf1('exp2', lambda a: 2.0 ** a),
        'log1p': _uf1('log1p', lambda a: _emap(_log1p1, a * 1.0 if hasattr(a, 'shape') else (a if isinstance(a, complex) else float(a)))),
        'rint': _uf1('rint', lambda a: _N().round(a * 1.0 if (_isint(a) or _isboolarr(a)) else a)),   # numpy: float
        'trunc': _uf1('trunc', _realonly('trunc', _trunc)), 'fix': _uf1('fix', _realonly('fix', _trunc)),
        'sign': _uf1('sign', _sign_nobool), 'signbit': _uf1('signbit',
            lambda a: _emap(_signbit1, a * 1.0) > 0.5 if hasattr(a, 'shape') else _signbit1(float(a))),
        'isnan': _uf1('isnan', _isnan), 'isposinf': _isposinf, 'isneginf': _isneginf,
        'nan_to_num': _nan_to_num,
        'deg2rad': _uf1('deg2rad', _realonly('deg2rad', lambda a: a * (math.pi / 180.0))),
        'rad2deg': _uf1('rad2deg', _realonly('rad2deg', lambda a: a * (180.0 / math.pi))),
        'prod': _prod, 'cumsum': _cumsum, 'cumprod': _cumprod, 'var': _var, 'ptp': _ptp,
        'average': _average, 'count_nonzero': _count_nonzero,
        'nansum': _nansum,
        'nanprod': _nanred('nanprod', _prod1, 1.0),
        'nanmean': _nanmean,
        'nanmax': _nanred('nanmax', lambda v: _N().max(v), _NAN),
        'nanmin': _nanred('nanmin', lambda v: _N().min(v), _NAN),
        'nanstd': _nanstd,
        'nanvar': _nanvar,
        'nanmedian': _nanred('nanmedian', lambda v: _N().median(v), _NAN),
        'nanargmax': _nanarg('nanargmax', lambda e, b: e > b),
        'nanargmin': _nanarg('nanargmin', lambda e, b: e < b),
        'quantile': _quantile, 'percentile': _percentile,
        'isclose': _isclose, 'allclose': _allclose, 'array_equal': _array_equal, 'array_equiv': _array_equiv,
        'copy': _copy, 'reshape': _reshape, 'transpose': _transpose, 'squeeze': _squeeze,
        'expand_dims': _expand_dims, 'swapaxes': _swapaxes, 'moveaxis': _moveaxis,
        'atleast_1d': _atleast_1d, 'atleast_2d': _atleast_2d, 'shape': _shape, 'ndim': _ndim,
        'vstack': _vstack, 'row_stack': _vstack, 'hstack': _hstack, 'column_stack': _column_stack,
        'stack': _stack, 'append': _append, 'insert': _insert,
        'split': _s_split, 'array_split': _array_split, 'hsplit': _hsplit, 'vsplit': _vsplit,
        'tile': _tile, 'repeat': _repeat, 'rot90': _rot90, 'fliplr': _fliplr, 'flipud': _flipud,
        'zeros_like': _like('zeros_like'), 'ones_like': _like('ones_like'),
        'empty_like': _like('empty_like'), 'full_like': _like('full_like'),
        'identity': _identity, 'tri': _tri, 'tril': _tril, 'triu': _triu, 'vander': _vander,
        'outer': _outer, 'inner': _inner, 'kron': _kron, 'diagflat': _diagflat, 'diagonal': _diagonal,
        'poly': _poly, 'polyder': _polyder, 'polyint': _polyint, 'polyadd': _polyadd,
        'polysub': _polysub, 'polymul': _polymul, 'polydiv': _polydiv,
        'gradient': _gradient, 'trapezoid': _trapezoid, 'correlate': _correlate,
        'cov': _cov, 'corrcoef': _corrcoef, 'digitize': _digitize, 'histogram': _histogram,
        'unwrap': _unwrap, 'argwhere': _argwhere, 'flatnonzero': _flatnonzero,
        'isscalar': _isscalar, 'iscomplexobj': _iscomplexobj, 'isrealobj': _isrealobj,
        'iscomplex': _iscomplex_el, 'isreal': _isreal_el,
        'finfo': _finfo, 'iinfo': _iinfo,
    }
    # a.item() and a.fill() (ulab FEMM-MODIFICATIONS.md item 36 calls these)
    def _ndarray_item(a, *args):
        if len(args) == 0:
            if _s_size(a) != 1:
                raise ValueError("can only convert an array of size 1 to a Python scalar")
            return _flat(a)[0]
        if len(args) == 1 and isinstance(args[0], int):
            n = _s_size(a)
            i = args[0] + n if args[0] < 0 else args[0]
            if not 0 <= i < n:
                raise IndexError("index %d is out of bounds for size %d" % (args[0], n))
            return _flat(a)[i]
        idx = args[0] if len(args) == 1 else args
        return a[tuple(idx)] if len(a.shape) > 1 else a[idx[0]]
    def _ndarray_fill(a, value):
        a[:] = value
        return None
    # argsort: numpy's default axis is -1 (ulab requires one), and a STABLE
    # order -- equal values keep their positions' order, which is what numpy's
    # sort gives in practice and kind='stable' promises. ulab's heapsort is
    # not stable, so each run of equal values has its indices put back in
    # ascending order (exactly a stable sort's result). A nan, which ulab's
    # comparisons cannot place, or a complex array goes by numpy's order key
    # instead (nan last, complex lexicographic).
    _ulab_argsort = _unp.argsort
    def _desc_key(v):
        # numpy's descending order: the largest first, a nan still last
        k = _okey(v)
        if isinstance(v, complex):
            return (k[0], -k[1], -k[2])
        return (k[0], -k[1])
    def _argsort(a, axis=-1, kind=None, order=None, stable=None, descending=False):
        if order is not None:
            raise NotImplementedError("argsort(): order= is not supported")
        a = _A(a)
        if axis is None:
            a = _flat(a)
            axis = 0
        nd = len(a.shape)
        def one(v):
            n = len(v)
            if n == 0:
                return []
            if descending:
                # numpy 2's descending=: ties keep their order (the index
                # breaks them -- MicroPython's sort is not stable)
                ks = [_desc_key(_ival(v, i)) for i in range(n)]
                return sorted(range(n), key=lambda i: (ks[i], i))
            if _iscplx(v) or bool(_unp.any(v != v)):
                ks = [_okey(_ival(v, i)) for i in range(n)]
                # the index breaks ties: MicroPython's sort is not stable
                return sorted(range(n), key=lambda i: (ks[i], i))
            idx = [int(i) for i in _ulab_argsort(v, axis=0)]
            out, i = [], 0
            while i < n:
                j, vi = i + 1, v[idx[i]]
                while j < n and v[idx[j]] == vi:
                    j += 1
                out += sorted(idx[i:j]) if j - i > 1 else [idx[i]]
                i = j
            return out
        if nd == 1:
            return _N().array(one(a), dtype=_unp.int32)
        if axis % nd == 1:
            return _N().array([one(a[i, :]) for i in range(a.shape[0])], dtype=_unp.int32)
        cols = [one(a[:, j]) for j in range(a.shape[1])]
        return _N().array([[cols[j][i] for j in range(a.shape[1])] for i in range(a.shape[0])], dtype=_unp.int32)
    _ulab_clip = _unp.clip
    def _clip(a, a_min=_NOVALUE, a_max=_NOVALUE, out=None, **kw):
        _s_refuse("clip", kw, 'min', 'max')
        # numpy 2: a_min and a_max, or the min=/max= keywords -- not both
        if a_min is not _NOVALUE and a_max is not _NOVALUE and ('min' in kw or 'max' in kw):
            raise ValueError("Passing `min` or `max` keyword argument when `a_min` and `a_max` are provided is forbidden.")
        if a_min is not _NOVALUE and a_max is _NOVALUE and 'max' not in kw and 'min' not in kw:
            raise TypeError("clip() missing 1 required positional argument: 'a_max'")
        a_min = None if a_min is _NOVALUE else a_min
        a_max = None if a_max is _NOVALUE else a_max
        if out is not None:
            raise NotImplementedError("clip(): out= is not supported")
        lo = kw.get('min', a_min)
        hi = kw.get('max', a_max)
        if isinstance(a, (list, tuple)):
            a = _A(a)
        if hasattr(a, 'shape') and not _iscplx(a):
            # a float bound on an integer array makes the result float: the
            # array is converted BEFORE clipping, or -50.5 would clip as -50
            for b in (lo, hi):
                if isinstance(b, float) and (_isint(a) or _isboolarr(a)):
                    a = _N().array(a, dtype=_unp.float)
                    break
        if lo is not None and hi is not None:
            r = _ulab_clip(a, lo, hi)
        elif lo is not None:
            r = _N().maximum(a, lo)
        elif hi is not None:
            r = _N().minimum(a, hi)
        else:
            return a.copy() if hasattr(a, 'shape') else a
        # numpy's type: the array's, unless a Python bound is of a higher
        # kind (an int bound on a Boolean array, a float bound on an integer
        # one); ulab gave int16 for int8 clipped by Python ints, uint8 for a
        # Boolean array clipped by ints
        if hasattr(a, 'shape') and hasattr(r, 'shape'):
            dt = a.dtype if not _isboolarr(a) else _unp.bool
            for b in (lo, hi):
                if b is not None and not hasattr(b, 'shape'):
                    d2 = _branch_dtype(a, b)
                    if d2 is not None and int(d2) != int(dt) and not (int(d2) == int(_unp.bool)):
                        dt = d2
            if int(r.dtype) != int(dt) or _isboolarr(r) != (int(dt) == int(_unp.bool)):
                r = _N().array(r, dtype=dt)
        return r
    def _s_trace(a, offset=0, axis1=0, axis2=1, dtype=None, out=None):
        if dtype is not None or out is not None:
            raise NotImplementedError("trace(): dtype= and out= are not supported")
        d = _diagonal(a, offset, axis1, axis2)
        return _N().sum(d) if len(d) else 0
    # ---- step 3b: numpy's signatures for functions ulab has (26 Nov 2026).
    # Positional arguments where numpy takes them (np.sort(a, -1), np.diff(a,
    # 1, 0)), lists and scalars as array_like, negative axes, and numpy's
    # defaults (sort and diff along the LAST axis; ulab's sort flattened). The
    # complex branches used to drop every argument (_crank): np.median(z,
    # axis=0) of a complex array was the median of everything, silently.
    def _ax(axis, nd):
        if axis is None:
            return None
        if isinstance(axis, bool) or not isinstance(axis, int):
            raise TypeError("'%s' object cannot be interpreted as an integer" % type(axis).__name__)
        n = max(nd, 1)
        if not -n <= axis < n:
            raise _AxisError("axis %d is out of bounds for array of dimension %d" % (axis, nd))
        return axis % n
    def _along(a, ax, fn):
        # fn(1-D) -> 1-D of the same length, applied along axis ax of a 2-D array
        if ax == 1:
            return _N().array([_list(fn(a[i, :])) for i in range(a.shape[0])])
        cols = [_list(fn(a[:, j])) for j in range(a.shape[1])]
        return _N().array([[cols[j][i] for j in range(a.shape[1])] for i in range(len(cols[0]) if cols else 0)])
    def _list(v):
        return v.tolist() if hasattr(v, 'tolist') else list(v)
    def _np_sort(a, axis=-1, kind=None, order=None, stable=None, descending=False):
        if order is not None:
            raise NotImplementedError("sort(): order= is not supported")
        a = _A(a)
        if axis is None:
            a = _flat(a)
            axis = 0
        ax = _ax(axis, len(a.shape))
        if descending:
            return _take_along_axis(a, _argsort(a, ax, descending=True), ax) if len(a.shape) > 1 \
                else a[_argsort(a, 0, descending=True)]
        if _iscplx(a):
            if len(a.shape) == 1:
                return _array(_csorted(a))
            return _along(a, ax, lambda v: _csorted(v))
        if _s_size(a) == 0:
            return a.copy()
        if not _isint(a) and not _isboolarr(a) and bool(_unp.any(a != a)):
            # numpy sorts a nan after every number. ulab's sort compares with
            # <, which is false for a nan either way, and left such an array
            # out of order ([1, nan, 1, 3, nan, 3]) until 28 Nov 2026.
            if len(a.shape) == 1:
                return _sort_nanlast(a)
            return _along(a, ax, lambda v: list(_sort_nanlast(v)))
        return _unp.sort(a, axis=ax)
    def _sort_nanlast(v):
        good = v[v == v]
        nn = len(v) - len(good)
        s = _unp.sort(good) if len(good) else good
        return _N().concatenate((s, _N().full(nn, _NAN))) if nn else s
    def _ndarray_sort(a, axis=-1, kind=None, order=None, stable=None, descending=False):
        a[:] = _np_sort(a, axis, kind, order, stable, descending)
        return None
    def _np_median(a, axis=None, out=None, overwrite_input=False, keepdims=False):
        if out is not None:
            raise NotImplementedError("median(): out= is not supported")
        a = _A(a)
        ax = _ax(axis, len(a.shape)) if not isinstance(axis, tuple) else axis
        hasnan = not _iscplx(a) and not _isint(a) and not _isboolarr(a) and _s_size(a) and bool(_unp.any(a != a))
        if _iscplx(a) or keepdims or isinstance(axis, tuple) or hasnan:
            if _iscplx(a):
                one = _cmedian
            else:
                one = lambda v: _NAN if bool(_unp.any(v != v)) else float(_unp.median(v))
            return _axis_apply(a, ax, one, keepdims)
        return _unp.median(a, axis=ax) if ax is not None else _unp.median(a)
    def _np_std(a, axis=None, dtype=None, out=None, ddof=0, keepdims=False, where=None, mean=None, correction=None):
        if dtype is not None or out is not None or where is not None or mean is not None:
            raise NotImplementedError("std(): dtype=, out=, where= and mean= are not supported")
        if correction is not None:
            if ddof != 0:
                raise ValueError("ddof and correction can't be provided simultaneously.")
            ddof = correction
        a = _A(a)
        if _iscplx(a) or isinstance(axis, tuple) or ddof != int(ddof):
            return _axis_apply(a, axis, lambda v: math.sqrt(_var(v, ddof=ddof)), keepdims)
        ax = _ax(axis, len(a.shape))
        if ax is None and not keepdims:
            return _unp.std(a, ddof=int(ddof))
        if ax is None:
            return _axis_apply(a, None, lambda v: _unp.std(v, ddof=int(ddof)), True)
        return _unp.std(a, axis=ax, ddof=int(ddof), keepdims=keepdims)
    def _np_diff(a, n=1, axis=-1, prepend=None, append=None):
        a = _A(a)
        nd = len(a.shape)
        ax = _ax(axis, nd)
        if n < 0:
            raise ValueError("order must be non-negative but got %d" % n)
        parts = []
        for extra, first in ((prepend, True), (append, False)):
            if extra is None:
                continue
            e = _A(extra)
            if len(e.shape) < nd or (len(e) == 1 and nd == 2):
                fill = _flat(e)[0] if _s_size(e) else 0.0
                shape = (1,) if nd == 1 else ((1, a.shape[1]) if ax == 0 else (a.shape[0], 1))
                e = _N().full(shape, fill)
            parts.append((first, e))
        for first, e in parts:
            a = _N().concatenate((e, a) if first else (a, e), axis=ax)
        for _ in range(n):
            if nd == 1:
                a = a[1:] - a[:-1]
            elif ax == 0:
                a = a[1:, :] - a[:-1, :]
            else:
                a = a[:, 1:] - a[:, :-1]
        return a
    def _np_flip(m, axis=None):
        m = _A(m)
        nd = len(m.shape)
        axes = range(nd) if axis is None else ([_ax(x, nd) for x in axis] if isinstance(axis, tuple) else [_ax(axis, nd)])
        axes = set(axes)
        if nd == 1:
            return m[::-1] if 0 in axes else m
        r = m
        if 0 in axes:
            r = r[::-1, :]
        if 1 in axes:
            r = r[:, ::-1]
        return r
    _ulab_diag = _unp.diag
    def _np_diag(v, k=0):
        return _ulab_diag(_A(v), k=k)
    _ulab_size = _unp.size
    def _np_size(a, axis=None):
        if not hasattr(a, 'shape') and not isinstance(a, (list, tuple)):
            return 1
        if not hasattr(a, 'shape'):
            # a list or tuple: ulab's size builds its array (complex elements too, item 29)
            return _ulab_size(a) if axis is None else _ulab_size(a, axis=axis)
        if axis is None:
            return _s_size(a)
        return a.shape[_ax(axis, len(a.shape))]
    def _np_roll(a, shift, axis=None):
        a = _A(a)
        if axis is None:
            if isinstance(shift, (tuple, list)) or hasattr(shift, 'shape'):
                shift = sum(int(s) for s in _list(shift))
            f = _flat(a)
            n = len(f)
            if n == 0:
                return a.copy()
            k = int(shift) % n
            r = _N().concatenate((f[n - k:], f[:n - k])) if k else f.copy()
            return r.reshape(a.shape) if len(a.shape) > 1 else r
        shifts = _list(shift) if isinstance(shift, (tuple, list)) or hasattr(shift, 'shape') else [shift]
        axes = list(axis) if isinstance(axis, (tuple, list)) else [axis]
        if len(shifts) == 1 and len(axes) > 1:
            shifts = shifts * len(axes)
        if len(axes) == 1 and len(shifts) > 1:
            axes = axes * len(shifts)
        if len(shifts) != len(axes):
            raise ValueError("'shift' and 'axis' should be scalars or 1D sequences")
        r = a
        nd = len(a.shape)
        for s, ax in zip(shifts, axes):
            ax = _ax(ax, nd)
            n = r.shape[ax]
            if n == 0:
                continue
            k = int(s) % n
            if not k:
                continue
            if nd == 1:
                r = _N().concatenate((r[n - k:], r[:n - k]))
            elif ax == 0:
                r = _N().concatenate((r[n - k:, :], r[:n - k, :]), axis=0)
            else:
                r = _N().concatenate((r[:, n - k:], r[:, :n - k]), axis=1)
        return r if r is not a else a.copy()
    def _lists_ok(fn):
        def w(x, *args, **kw):
            if isinstance(x, (list, tuple)):
                x = _A(x)
            return fn(x, *args, **kw)
        return w
    def _np_linspace(start, stop, num=50, endpoint=True, retstep=False, dtype=None, axis=0, device=None):
        if not (hasattr(start, 'shape') or isinstance(start, (list, tuple)) or
                hasattr(stop, 'shape') or isinstance(stop, (list, tuple))):
            if axis != 0:
                raise _AxisError("axis 1 is out of bounds for array of dimension 1")
            kw = {} if dtype is None else {'dtype': dtype}
            if num < 0:
                raise ValueError("Number of samples, %d, must be non-negative." % num)
            if num < 2:
                r = _N().array([float(start)] if num == 1 else [], dtype=dtype if dtype is not None else _unp.float)
                if retstep:
                    div = (num - 1) if endpoint else num
                    return r, ((stop - start) / div if div > 0 else _NAN)
                return r
            r = _prev_linspace(start, stop, num, endpoint=endpoint, **kw)
            if retstep:
                div = (num - 1) if endpoint else num
                return r, ((stop - start) / div if div > 0 else _NAN)
            return r
        s, e = _flat(_A(start) * 1.0), _flat(_A(stop) * 1.0)
        if len(s) == 1 and len(e) > 1:
            s = s * _N().ones(len(e))
        if len(e) == 1 and len(s) > 1:
            e = e * _N().ones(len(s))
        div = (num - 1) if endpoint else num
        t = (_N().array([float(k) for k in range(num)]) / div) if div > 0 else _N().zeros(num)
        r = s.reshape((1, len(s))) + t.reshape((num, 1)) * (e - s).reshape((1, len(s)))
        if endpoint and num > 1:
            r[num - 1] = e
        if axis in (-1, 1):
            r = r.transpose()
        elif axis != 0:
            raise _AxisError("axis %r is out of bounds" % (axis,))
        if dtype is not None:
            r = _N().array(r, dtype=dtype)
        if retstep:
            return r, ((e - s) / div if div > 0 else e * _NAN)
        return r
    def _np_logspace(start, stop, num=50, endpoint=True, base=10.0, dtype=None, axis=0):
        if not (hasattr(start, 'shape') or isinstance(start, (list, tuple)) or
                hasattr(stop, 'shape') or isinstance(stop, (list, tuple)) or
                hasattr(base, 'shape') or isinstance(base, (list, tuple))):
            kw = {} if dtype is None else {'dtype': dtype}
            return _prev_logspace(start, stop, num, endpoint=endpoint, base=base, **kw)
        r = float(base) ** _np_linspace(start, stop, num, endpoint, axis=axis) if not hasattr(base, 'shape') \
            else _N().array(base) ** _np_linspace(start, stop, num, endpoint, axis=axis)
        return _N().array(r, dtype=dtype) if dtype is not None else r
    def _np_meshgrid(*xi, copy=True, sparse=False, indexing='xy'):
        if indexing not in ('xy', 'ij'):
            raise ValueError("Valid values for `indexing` are 'xy' and 'ij'.")
        xs = [_flat(_A(x)) for x in xi]
        if len(xs) == 0:
            return ()
        if len(xs) == 1:
            return (xs[0].copy(),)
        if len(xs) > 2:
            raise ValueError("meshgrid: more than 2 inputs make arrays of more than 2 dimensions (ulab holds 2)")
        x, y = xs
        if indexing == 'ij':
            x, y = y, x
        if sparse:
            X, Y = x.reshape((1, len(x))), y.reshape((len(y), 1))
        else:
            X = _N().ones((len(y), 1)) * x.reshape((1, len(x)))
            Y = y.reshape((len(y), 1)) * _N().ones((1, len(x)))
            if not _iscplx(x) and _isint(xs[0]):
                X = _N().array(X, dtype=xs[0].dtype)
            if not _iscplx(y) and _isint(xs[1]):
                Y = _N().array(Y, dtype=xs[1].dtype)
        if indexing == 'ij':
            return (Y, X)                  # built with the inputs swapped: X varies down axis 0
        return (X, Y)

    # numpy.linalg.norm: vector and matrix norms, ord= and axis= and keepdims=
    def _vnorm(v, o):
        av = abs(v)
        if o is None or o == 2:
            m = float(_N().max(av)) if len(av) else 0.0
            if m == 0.0 or m == _INF or m != m:
                return m if m != _INF else _INF
            s = av / m
            return m * math.sqrt(float(_N().sum(s * s)))
        if o == _INF:
            return float(_N().max(av)) if len(av) else 0.0
        if o == -_INF:
            return float(_N().min(av)) if len(av) else 0.0
        if o == 0:
            return float(_N().sum(av != 0))
        if o == 1:
            return float(_N().sum(av))
        if isinstance(o, str):
            raise ValueError("Invalid norm order '%s' for vectors" % o)
        return float(_N().sum(av ** o)) ** (1.0 / o)
    def _mnorm(M, o):
        aM = abs(M)
        if o is None or o == 'fro':
            return _vnorm(_flat(M), 2)
        if o == 'nuc':
            return float(_N().sum(_N().linalg.svd(M, compute_uv=False)))
        if o in (2, -2):
            sv = _N().linalg.svd(M, compute_uv=False)
            return float(sv[0] if o == 2 else sv[-1])
        if o in (1, -1):
            cs = [float(_N().sum(aM[:, j])) for j in range(M.shape[1])]
            return max(cs) if o == 1 else min(cs)
        if o in (_INF, -_INF):
            rs = [float(_N().sum(aM[i, :])) for i in range(M.shape[0])]
            return max(rs) if o == _INF else min(rs)
        raise ValueError("Invalid norm order for matrices.")
    def _np_norm(x, ord=None, axis=None, keepdims=False):
        x = _A(x)
        if _isint(x) or _isboolarr(x):
            # numpy's first step, x.astype(float): in int32, abs(-2**31)
            # wrapped and its cube overflowed -- norm([-2**31], 3) was 0.0
            x = _N().array(x, dtype=_unp.float)
        nd = len(x.shape)
        if isinstance(axis, int) and not isinstance(axis, bool):
            ax = _ax(axis, nd)
            if nd == 1:
                r = _vnorm(x, ord)
                return _N().array([r]) if keepdims else r
            r = _axis_apply(x, ax, lambda v: _vnorm(v, ord), keepdims)
            return r
        if axis is not None:
            axes = tuple(_ax(a, nd) for a in axis)
            if len(axes) == 1:
                return _np_norm(x, ord, axes[0], keepdims)
            if len(set(axes)) != 2 or nd != 2:
                raise ValueError("Improper number of dimensions to norm.")
            M = x if axes == (0, 1) else x.transpose()
            r = _mnorm(M, ord)
            return _N().array([[r]]) if keepdims else r
        if ord is None:
            r = _vnorm(_flat(x), 2)
            return _N().array([r]).reshape(tuple(1 for _ in x.shape)) if keepdims else r
        if nd == 1:
            r = _vnorm(x, ord)
            return _N().array([r]) if keepdims else r
        if nd == 2:
            r = _mnorm(x, ord)
            return _N().array([[r]]) if keepdims else r
        raise ValueError("Improper number of dimensions to norm.")
    _FFT_SHIMS = {'rfft': _rfft, 'irfft': _irfft, 'fftfreq': _fftfreq, 'rfftfreq': _rfftfreq}
    _LINALG_SHIMS = {'matrix_power': _matrix_power, 'multi_dot': _multi_dot}
    _prev_linspace = None
    _prev_logspace = None
    _CONST_SHIMS = {'newaxis': None, 'euler_gamma': 0.5772156649015329}

    # ---- numpy names, group 1 (28 Nov 2026): aliases and one-liners over what
    # the proxy already has. Elementwise functions that Python's math module
    # has (fmax, gcd, nextafter, log1p, ...: MicroPython patch 18) use it, so an
    # array and a scalar agree. Checked against numpy: NumpyAdditionsTest
    # section 10.
    def _bshape2(s1, s2):
        # numpy's broadcast of two shapes
        if s1 == s2:
            return s1
        n = max(len(s1), len(s2))
        a = (1,) * (n - len(s1)) + tuple(s1)
        b = (1,) * (n - len(s2)) + tuple(s2)
        out = []
        for p, q in zip(a, b):
            if p != q and p != 1 and q != 1:
                raise ValueError("operands could not be broadcast together with shapes %s %s" % (s1, s2))
            out.append(q if p == 1 else p)
        return tuple(out)
    def _bvals(a, shape):
        # a's values broadcast to shape (rank <= 2), as a flat list
        n = 1
        for d in shape:
            n *= d
        if not hasattr(a, 'shape'):
            return [a] * n
        if tuple(a.shape) == tuple(shape):
            return list(_flat(a)) if n else []
        if len(shape) == 1:
            return [a[0]] * n
        r, c = shape
        if len(a.shape) == 1:
            row = list(a)
            return (row * c if len(row) == 1 else row) * r
        ar, ac = a.shape
        return [a[i if ar > 1 else 0, j if ac > 1 else 0] for i in range(r) for j in range(c)]
    def _emap2(fn, x1, x2, dtype=None):
        # fn on every pair of elements of x1 and x2, broadcast as numpy does
        if isinstance(x1, (list, tuple)):
            x1 = _A(x1)
        if isinstance(x2, (list, tuple)):
            x2 = _A(x2)
        if not hasattr(x1, 'shape') and not hasattr(x2, 'shape'):
            return fn(x1, x2)
        shapes = [tuple(x.shape) for x in (x1, x2) if hasattr(x, 'shape')]
        shape = shapes[0] if len(shapes) == 1 else _bshape2(shapes[0], shapes[1])
        vals = [fn(p, q) for p, q in zip(_bvals(x1, shape), _bvals(x2, shape))]
        r = _N().array(vals, dtype=dtype) if dtype is not None else _N().array(vals)
        return r.reshape(shape) if len(shape) > 1 else r
    def _uf2e(name, fn, dtype=None):
        # a two-argument ufunc from a scalar function
        def f(x1, x2, *out, **kw):
            if out:
                raise NotImplementedError("%s(): out is not supported" % name)
            _s_refuse(name, kw)
            return _emap2(fn, x1, x2, dtype)
        return f
    def _intargs(name, *xs):
        # numpy's integer ufuncs (gcd, lcm) refuse floats
        for x in xs:
            if isinstance(x, (list, tuple)):
                x = _A(x)
            if hasattr(x, 'shape') and not (_isint(x) or _isboolarr(x)):
                raise TypeError("ufunc '%s' not supported for the input types" % name)
            if not hasattr(x, 'shape') and not isinstance(x, int):
                raise TypeError("ufunc '%s' not supported for the input types" % name)
    def _scalar_arr(a, rest, kw):
        # a Python number has one axis-less value: numpy's amax(1) is 1, and
        # any axis but None, 0 or -1 is out of bounds
        if isinstance(a, (int, float)):          # bool is an int
            ax = rest[0] if rest else kw.get('axis', None)
            if ax is not None and ax not in (0, -1):
                raise _AxisError("axis %d is out of bounds for array of dimension 0" % ax)
            return _A([a])
        return a
    def _no_out(name, kw):
        # out=None is numpy's default and means nothing; a real out= is refused
        if 'out' in kw:
            if kw['out'] is not None:
                raise NotImplementedError("%s(): out= is not supported" % name)
            kw = dict(kw)
            del kw['out']
        return kw
    def _int_result_dtype(x1, x2):
        # numpy keeps the integer type of its inputs (int16 with int16 is
        # int16); a Python int beside an array takes the array's type
        arrs = [x for x in (x1, x2) if hasattr(x, 'shape')]
        if not arrs:
            return _unp.int32
        if len(arrs) == 1:
            return arrs[0].dtype
        return (_N().zeros(0, dtype=arrs[0].dtype) + _N().zeros(0, dtype=arrs[1].dtype)).dtype
    # ---- integer ufuncs in numpy's types (the ufunc sweep, 29 Nov 2026).
    # ulab's bitwise_and, left_shift, maximum, ... promote as ulab does: a
    # Python int beside an int8 array made it int16 (numpy keeps int8, the int
    # being weak), a Boolean array with a Python int stayed uint8 (numpy: its
    # default integer, int32 here), maximum of two int32 arrays came out
    # float64, and an int the array's type cannot hold was taken where numpy
    # raises OverflowError. _ipair puts both operands in numpy's result type
    # first, so that each kernel sees one type.
    _IRANGE = {'bool': (0, 1), 'uint8': (0, 255), 'int8': (-128, 127), 'uint16': (0, 65535),
               'int16': (-32768, 32767), 'int32': (-2147483648, 2147483647)}
    def _ibits(n):
        return int(n.replace('uint', '').replace('int', ''))
    def _ipromote(n1, n2):
        # numpy's promotion of two integer (or Boolean) types
        if n1 == n2 or n2 == 'bool':
            return n1
        if n1 == 'bool':
            return n2
        u1, u2 = n1[0] == 'u', n2[0] == 'u'
        if u1 == u2:
            return n1 if _ibits(n1) >= _ibits(n2) else n2
        u, s = (n1, n2) if u1 else (n2, n1)
        return s if _ibits(s) > _ibits(u) else 'int%d' % min(2 * _ibits(u), 32)
    def _iname(x):
        # an integer or Boolean array's type name, 'pyint' or 'pybool' for a
        # Python number, None for anything else
        if hasattr(x, 'shape'):
            if _isboolarr(x):
                return 'bool'
            return _np_dtname(x) if _isint(x) else None
        if isinstance(x, bool):
            return 'pybool'
        if isinstance(x, int):
            return 'pyint'
        return None
    def _ipair(x1, x2, nobool=False):
        # (a, b, type name): both operands as arrays of numpy's result type;
        # None unless both are integers (or Booleans) and one is an array.
        # nobool: two Booleans make int8, as numpy's shifts and fmod
        n1, n2 = _iname(x1), _iname(x2)
        if n1 is None or n2 is None or not (hasattr(x1, 'shape') or hasattr(x2, 'shape')):
            return None
        def weak(arr_n, py_n):
            return arr_n if py_n == 'pybool' else ('int32' if arr_n == 'bool' else arr_n)
        if n1 in ('pyint', 'pybool'):
            dt = weak(n2, n1)
        elif n2 in ('pyint', 'pybool'):
            dt = weak(n1, n2)
        else:
            dt = _ipromote(n1, n2)
        if nobool and dt == 'bool':
            dt = 'int8'
        lo, hi = _IRANGE[dt]
        for v in (x1, x2):
            if isinstance(v, int) and not isinstance(v, bool) and not lo <= v <= hi:
                raise OverflowError("Python integer %d out of bounds for %s" % (v, dt))
        def arr(v, n):
            if dt == 'bool':
                return v if hasattr(v, 'shape') else _N().array([bool(v)])
            if hasattr(v, 'shape') and n == dt:
                return v
            return _N().array(v if hasattr(v, 'shape') else [int(v)], dtype=getattr(_unp, dt))
        return arr(x1, n1), arr(x2, n2), dt
    def _iwrap(v, dt):
        lo, hi = _IRANGE[dt]
        return (v - lo) % (hi - lo + 1) + lo
    def _icast(r, dt):
        return r if _np_dtname(r) == dt else _N().array(r, dtype=getattr(_unp, dt))
    def _bcast2(a, b):
        # two integer arrays of one type broadcast to one shape (adding a zero)
        return a + b * 0, b + a * 0
    def _ufargs(name, out, kw):
        if out:
            raise NotImplementedError("%s(): out is not supported" % name)
        _s_refuse(name, kw)
    def _unlist(x):
        return _A(x) if isinstance(x, (list, tuple)) else x
    def _bitwise(name, op):
        def f(x1, x2, *out, **kw):
            _ufargs(name, out, kw)
            x1, x2 = _unlist(x1), _unlist(x2)
            p = _ipair(x1, x2)
            if p is None:
                if _iname(x1) is not None and _iname(x2) is not None:
                    return op(x1, x2)            # two Python ints
                raise _ufunc_typeerror(name)
            return _icast(op(p[0], p[1]), p[2]) if p[2] != 'bool' else op(p[0], p[1])
        return f
    def _shift(name, left):
        # computed in int32, then cast to the result type, which wraps as
        # numpy's shift in that type does; a count past 31 or negative shifts
        # everything out, as numpy defines it (C leaves it undefined)
        def f(x1, x2, *out, **kw):
            _ufargs(name, out, kw)
            x1, x2 = _unlist(x1), _unlist(x2)
            p = _ipair(x1, x2, True)
            if p is None:
                if _iname(x1) is not None and _iname(x2) is not None:
                    return (x1 << x2) if left else (x1 >> x2)
                raise _ufunc_typeerror(name)
            a, b = _N().array(p[0], dtype=_unp.int32), _N().array(p[1], dtype=_unp.int32)
            a, b = _bcast2(a, b)
            z = a * 0
            ok = (b >= 0) & (b < 32)
            bs = _N().where(ok, b, z)
            if left:
                r = _N().where(ok, a << bs, z)
            else:
                r = _N().where(ok, a >> bs, _N().where(a < 0, z - 1, z))
            return _icast(_N().array(r, dtype=_unp.int32), p[2])
        return f
    def _imaxmin(p, want_max):
        a, b, dt = p
        if dt == 'bool':
            return (a | b) if want_max else (a & b)
        a, b = _bcast2(a, b)
        return _icast(_N().where((a >= b) if want_max else (a <= b), a, b), dt)
    def _maxmin(name, want_max):
        def f(x1, x2, *out, **kw):
            _ufargs(name, out, kw)
            x1, x2 = _unlist(x1), _unlist(x2)
            p = _ipair(x1, x2)
            if p is not None:
                return _imaxmin(p, want_max)
            return _UF_PREV[name](x1, x2)        # floats, complex: as before
        return f
    _UF_PREV = {}
    def _arctan2(x1, x2, *out, **kw):
        _ufargs('arctan2', out, kw)
        x1, x2 = _unlist(x1), _unlist(x2)
        if _anycplx(x1, x2):
            raise _ufunc_typeerror('arctan2')
        return _UF_PREV['arctan2'](x1, x2)
    def _rounder(name):
        # ceil and floor of an integer array are the array, in its own type
        # (numpy 2); ulab's made them floats
        def f(x, *out, **kw):
            _ufargs(name, out, kw)
            x = _unlist(x)
            if hasattr(x, 'shape') and (_isint(x) or _isboolarr(x)):
                return _N().array(x)
            if _anycplx(x):
                raise _ufunc_typeerror(name)
            return _UF_PREV[name](x)
        return f
    def _reciprocal(x, *out, **kw):
        # an integer's reciprocal is an integer, as numpy's: 1 and -1 are their
        # own, every other value truncates to 0 (0 itself is numpy's undefined
        # case, given 0 here); a Boolean is taken as int8
        _ufargs('reciprocal', out, kw)
        x = _unlist(x)
        if hasattr(x, 'shape') and (_isint(x) or _isboolarr(x)):
            dt = 'int8' if _isboolarr(x) else _np_dtname(x)
            a = _N().array(x, dtype=_unp.int32)
            z = a * 0
            return _icast(_N().where(a == 1, z + 1, _N().where(a == -1, z - 1, z)), dt)
        return 1.0 / x
    def _gcd(x1, x2, *out, **kw):
        _intargs('gcd', x1, x2)
        x1, x2 = _unlist(x1), _unlist(x2)
        return _gcdlcm('gcd', x1, x2, lambda u, v: math.gcd(u, v), out, kw)
    def _lcm(x1, x2, *out, **kw):
        _intargs('lcm', x1, x2)
        x1, x2 = _unlist(x1), _unlist(x2)
        # numpy's lcm is |a / gcd * b| wrapped to the type: lcm(-127, -2) in
        # int8 is 254, which is -2
        return _gcdlcm('lcm', x1, x2, lambda u, v: (lambda g: 0 if g == 0 else abs(u // g * v))(math.gcd(u, v)),
                       out, kw)
    def _gcdlcm(name, x1, x2, fn, out, kw):
        # numpy's gcd and lcm: in the operands' integer type, wrapping in it
        # (gcd of int8's -128 and 0 is -128); two Booleans are refused
        _ufargs(name, out, kw)
        if _iname(x1) in ('bool', 'pybool') and _iname(x2) in ('bool', 'pybool'):
            raise _ufunc_typeerror(name)
        p = _ipair(x1, x2)
        if p is None:
            return fn(int(x1), int(x2))
        return _emap2(lambda u, v: _iwrap(fn(int(u), int(v)), p[2]), p[0], p[1], getattr(_unp, p[2]))
    def _fmaxmin(name, mfn, afn):
        def f(x1, x2, *out, **kw):
            if out:
                raise NotImplementedError("%s(): out is not supported" % name)
            _s_refuse(name, kw)
            if isinstance(x1, (list, tuple)):
                x1 = _A(x1)
            if isinstance(x2, (list, tuple)):
                x2 = _A(x2)
            p = _ipair(x1, x2)
            if p is not None:
                return _imaxmin(p, mfn is math.fmax)   # integers: no nan to skip, numpy's type
            if _iscplx(x1) or _iscplx(x2) or isinstance(x1, complex) or isinstance(x2, complex):
                return _emap2(lambda a, b: _cfmaxmin(a, b, mfn is math.fmax), x1, x2)
            return _emap2(lambda a, b: mfn(float(a), float(b)), x1, x2)
        return f
    def _cfmaxmin(a, b, want_max):
        # numpy's fmax/fmin of complex values: one with a nan in either part
        # loses to the other (both: the first); else lexicographic order
        a, b = complex(a), complex(b)
        an = a.real != a.real or a.imag != a.imag
        bn = b.real != b.real or b.imag != b.imag
        if an:
            return a if bn else b
        if bn:
            return a
        ka, kb = (a.real, a.imag), (b.real, b.imag)
        if want_max:
            return a if ka >= kb else b
        return a if ka <= kb else b
    def _ldexp1(a, b):
        try:
            return math.ldexp(float(a), int(b))
        except OverflowError:
            return math.copysign(_INF, float(a))
    def _ldexp(x1, x2, *out, **kw):
        # numpy's ldexp takes an integer exponent only, and no complex
        x1, x2 = _unlist(x1), _unlist(x2)
        if _iname(x2) is None or _anycplx(x1):
            raise _ufunc_typeerror('ldexp')
        return _uf2e('ldexp', _ldexp1)(x1, x2, *out, **kw)
    def _heaviside(x1, x2, *out, **kw):
        x1, x2 = _unlist(x1), _unlist(x2)
        if _anycplx(x1, x2):
            raise _ufunc_typeerror('heaviside')
        return _uf2e('heaviside', _heaviside1)(x1, x2, *out, **kw)
    def _heaviside1(a, b):
        a = float(a)
        if a != a:
            return _NAN
        return 0.0 if a < 0 else (float(b) if a == 0 else 1.0)
    def _spacing1(v):
        v = float(v)
        if v != v or abs(v) == _INF:
            return _NAN
        return math.nextafter(v, math.copysign(_INF, v)) - v
    _LOGE2 = 0.693147180559945309417232121458176568
    _LOG2E = 1.442695040888963407359924681001892137
    def _logaddexp1(x, y):
        # numpy's npy_logaddexp
        x, y = float(x), float(y)
        if x == y:
            return x + _LOGE2
        t = x - y
        if t > 0:
            return x + math.log1p(math.exp(-t))
        if t <= 0:
            return y + math.log1p(math.exp(t))
        return t
    def _logaddexp2_1(x, y):
        # numpy's npy_logaddexp2
        x, y = float(x), float(y)
        if x == y:
            return x + 1.0
        t = x - y
        if t > 0:
            return x + _LOG2E * math.log1p(math.exp2(-t))
        if t <= 0:
            return y + _LOG2E * math.log1p(math.exp2(t))
        return t
    def _unary_pair(name, fn, d1=None, d2=None):
        # a ufunc with two outputs (frexp, modf), from a scalar function
        def f(x, *out, **kw):
            if out:
                raise NotImplementedError("%s(): out is not supported" % name)
            _s_refuse(name, kw)
            if not hasattr(x, 'shape') and not isinstance(x, (list, tuple)):
                return fn(float(x))
            a = _A(x)
            pairs = [fn(float(v)) for v in _flat(a)] if _s_size(a) else []
            r1 = _N().array([p[0] for p in pairs], dtype=d1) if d1 is not None else _N().array([p[0] for p in pairs])
            r2 = _N().array([p[1] for p in pairs], dtype=d2) if d2 is not None else _N().array([p[1] for p in pairs])
            if len(a.shape) > 1:
                r1, r2 = r1.reshape(a.shape), r2.reshape(a.shape)
            return r1, r2
        return f
    def _modf1(v):
        # the fraction carries the sign of v, a zero one too, as C's and
        # numpy's: modf(-1.0) is (-0.0, -1.0); MicroPython's gave 0.0
        f, i = math.modf(v)
        return math.copysign(f, v) if f == 0 else f, i
    def _invert(x, *out, **kw):
        if out:
            raise NotImplementedError("invert(): out is not supported")
        _s_refuse('invert', kw)
        if isinstance(x, bool):
            return not x
        if isinstance(x, int):
            return ~x
        if isinstance(x, (list, tuple)):
            x = _A(x)
        if not hasattr(x, 'shape'):
            raise TypeError("ufunc 'invert' not supported for the input types")
        if _isboolarr(x):
            return _N().logical_not(x)
        if not _isint(x):
            raise TypeError("ufunc 'invert' not supported for the input types")
        code = int(x.dtype)
        if code == int(_unp.uint8):
            return _N().array(255 - _N().array(x, dtype=_unp.int32), dtype=_unp.uint8)
        if code == int(_unp.uint16):
            return _N().array(65535 - _N().array(x, dtype=_unp.int32), dtype=_unp.uint16)
        return _N().array(-_N().array(x, dtype=_unp.int32) - 1, dtype=x.dtype)
    def _divmod(x1, x2, *out, **kw):
        if out:
            raise NotImplementedError("divmod(): out is not supported")
        _s_refuse('divmod', kw)
        return _N().floor_divide(x1, x2), _N().mod(x1, x2)
    def _real_if_close(a, tol=100):
        a = _A(a)
        if not _iscplx(a):
            return a
        t = 2.220446049250313e-16 * tol if tol > 1 else tol
        if bool(_N().all(abs(_N().imag(a)) < t)):
            return _N().real(a)
        return a
    def _iterable(y):
        try:
            iter(y)
        except TypeError:
            return False
        return True
    def _asarr_like(name):
        def f(a, dtype=None, like=None):
            if like is not None and not hasattr(like, 'shape'):
                raise TypeError("The `like` argument must be an array-like that implements the `__array_function__` protocol.")
            if isinstance(a, (int, float, complex)):
                a = [a]                      # numpy returns these at least 1-d
            if dtype is None and hasattr(a, 'shape'):
                return a
            return _N().array(a, dtype=dtype) if dtype is not None else _N().array(a)
        return f
    _REQUIRE_FLAGS = {'C': 'C', 'C_CONTIGUOUS': 'C', 'CONTIGUOUS': 'C', 'F': 'F', 'F_CONTIGUOUS': 'F',
                      'FORTRAN': 'F', 'A': 'A', 'ALIGNED': 'A', 'W': 'W', 'WRITEABLE': 'W', 'O': 'O',
                      'OWNDATA': 'O', 'E': 'E', 'ENSUREARRAY': 'E'}
    def _require(a, dtype=None, requirements=None, like=None):
        # numpy's checks on the requirements (an unknown flag is a KeyError,
        # C and F together a ValueError); the flags themselves mean nothing
        # for ulab's arrays, which are always contiguous, aligned and writeable
        if requirements:
            flags = set(_REQUIRE_FLAGS[x.upper()] for x in requirements)
            if 'C' in flags and 'F' in flags:
                raise ValueError('Cannot specify both "C" and "F" order')
        return _asarr_like('require')(a, dtype)
    def _asarray_chkfinite(a, dtype=None, order=None):
        r = _asarr_like('asarray_chkfinite')(a, dtype)
        if not bool(_N().all(_N().isfinite(r))):
            raise ValueError("array must not contain infs or NaNs")
        return r
    def _astype(x, dtype, copy=True, device=None):
        if isinstance(x, (bool, int, float, complex)):
            # a scalar, converted as numpy converts it (a float to an int
            # truncates)
            return _N().array([x], dtype=dtype)[0]
        if not hasattr(x, 'shape'):
            raise TypeError("Input should be a NumPy array or scalar.")
        return _N().array(x, dtype=dtype)
    def _matmul(x1, x2, *out, **kw):
        if out:
            raise NotImplementedError("matmul(): out is not supported")
        _s_refuse('matmul', kw)
        a, b = _A(x1), _A(x2)
        # an integer or Boolean product keeps numpy's type in ulab's dot itself
        # (ulab item 52), which @ shares
        if len(a.shape) == 1 and len(b.shape) == 1:
            if a.shape != b.shape:
                raise ValueError("matmul: mismatch in its core dimension")
            return _N().dot(a, b)
        return a @ b
    def _matrix_transpose(x):
        x = _A(x)
        if len(x.shape) < 2:
            raise ValueError("Input array must be at least 2-dimensional")
        return x.transpose()
    def _cumulative(name, base, init):
        def f(x, axis=None, dtype=None, out=None, include_initial=False):
            if out is not None:
                raise NotImplementedError("%s(): out= is not supported" % name)
            x = _A(x)
            if axis is None and len(x.shape) > 1:
                raise ValueError("axis must be specified for multi-dimensional arrays")
            ax = 0 if axis is None else _ax(axis, len(x.shape))
            r = base(x, axis=None if len(x.shape) == 1 else ax)
            if dtype is not None:
                r = _N().array(r, dtype=dtype)
            if include_initial:
                if len(x.shape) == 1:
                    first = _N().array([init], dtype=r.dtype)
                elif ax == 0:
                    first = _N().full((1, x.shape[1]), init, dtype=r.dtype)
                else:
                    first = _N().full((x.shape[0], 1), init, dtype=r.dtype)
                r = _N().concatenate((first, r), axis=ax)
            return r
        return f
    def _vconj(a):
        return _N().conj(a) if _iscplx(a) else a
    def _vdot(a, b):
        a, b = _flat(_A(a)), _flat(_A(b))
        if len(a) != len(b):
            raise ValueError("vectors have different lengths")
        return _N().dot(_vconj(a), b)          # Boolean and integer: ulab item 52
    def _vecdot(x1, x2, axis=-1):
        a, b = _A(x1), _A(x2)
        if len(a.shape) == 1 and len(b.shape) == 1:
            if a.shape != b.shape:
                raise ValueError("vecdot: mismatch in its core dimension")
            return _N().dot(_vconj(a), b)
        return _N().sum(_vconj(a) * b, axis=axis)
    def _matvec(x1, x2):
        A_, v = _A(x1), _A(x2)
        if len(A_.shape) != 2:
            raise ValueError("matvec: the first argument must be a matrix")
        return A_ @ v if len(v.shape) == 1 else (A_ @ v.transpose()).transpose()
    def _vecmat(x1, x2):
        v, A_ = _A(x1), _A(x2)
        if len(A_.shape) != 2:
            raise ValueError("vecmat: the second argument must be a matrix")
        return _vconj(v) @ A_
    def _np_cross(a, b, axisa=-1, axisb=-1, axisc=-1, axis=None):
        if (axisa, axisb, axisc, axis) != (-1, -1, -1, None):
            raise NotImplementedError("cross(): axisa=, axisb=, axisc= and axis= are not supported")
        return _l_cross(a, b)
    def _l_cross(x1, x2, axis=-1):
        a, b = _A(x1), _A(x2)
        if a.shape[-1] != 3 or b.shape[-1] != 3:
            raise ValueError("Both input arrays must be (arrays of) 3-dimensional vectors, but they are %d and %d dimensional instead." % (a.shape[-1], b.shape[-1]))
        if len(a.shape) == 1 and len(b.shape) == 1:
            return _unp.cross(a, b)          # ulab's: np.cross is this function now
        # a stack of 3-vectors: one cross product per row, broadcast as numpy
        shape = _bshape2(tuple(a.shape), tuple(b.shape))
        A2, B2 = _broadcast_to(a, shape), _broadcast_to(b, shape)
        rows = [list(_unp.cross(A2[i, :], B2[i, :])) for i in range(shape[0])]
        dt = (_N().zeros(0, dtype=a.dtype) + _N().zeros(0, dtype=b.dtype)).dtype
        return _N().array(rows, dtype=dt)
    def _l_outer(x1, x2):
        a, b = _A(x1), _A(x2)
        if len(a.shape) != 1 or len(b.shape) != 1:
            raise ValueError("Input arrays must be one-dimensional")
        return _N().outer(a, b)
    def _vector_norm(x, axis=None, keepdims=False, ord=2):
        x = _A(x)
        if axis is None:
            r = _vnorm(_flat(x), ord)
            return _N().array([r]).reshape(tuple(1 for _ in x.shape)) if keepdims else r
        return _np_norm(x, ord, axis, keepdims)
    def _matrix_norm(x, keepdims=False, ord='fro'):
        x = _A(x)
        if len(x.shape) != 2:
            raise ValueError("Input array must be at least 2-dimensional")
        r = _mnorm(x, ord)
        return _N().array([[r]]) if keepdims else r
    _SHIMS.update({
        'amax': lambda a, *r, **k: _N().max(_scalar_arr(a, r, k), *r, **_no_out('amax', k)),
        'amin': lambda a, *r, **k: _N().min(_scalar_arr(a, r, k), *r, **_no_out('amin', k)),
        'atan2': lambda *a, **k: _N().arctan2(*a, **k), 'pow': lambda *a, **k: _N().power(*a, **k),
        'concat': lambda *a, **k: _N().concatenate(*a, **k),
        'asanyarray': _asarr_like('asanyarray'), 'ascontiguousarray': _asarr_like('ascontiguousarray'),
        'asfortranarray': _asarr_like('asfortranarray'), 'require': _require,
        'asarray_chkfinite': _asarray_chkfinite, 'astype': _astype, 'iterable': _iterable,
        'real_if_close': _real_if_close,
        'cumulative_sum': _cumulative('cumulative_sum', lambda x, axis: _N().cumsum(x, axis=axis), 0),
        'cumulative_prod': _cumulative('cumulative_prod', lambda x, axis: _N().cumprod(x, axis=axis), 1),
        'matmul': _matmul, 'matrix_transpose': _matrix_transpose,
        'permute_dims': lambda a, axes=None: _N().transpose(a, axes),
        'divmod': _divmod,
        'fmax': _fmaxmin('fmax', math.fmax, lambda a, b: _N().maximum(a, b)),
        'fmin': _fmaxmin('fmin', math.fmin, lambda a, b: _N().minimum(a, b)),
        'frexp': _unary_pair('frexp', math.frexp, None, _unp.int32),
        'modf': _unary_pair('modf', _modf1),
        'ldexp': _ldexp,
        'gcd': _gcd, 'lcm': _lcm,
        'nextafter': _uf2e('nextafter', lambda a, b: math.nextafter(float(a), float(b))),
        'spacing': _uf1('spacing', lambda a: _emap(_spacing1, a)),
        'heaviside': _heaviside,
        'logaddexp': _uf2e('logaddexp', _logaddexp1), 'logaddexp2': _uf2e('logaddexp2', _logaddexp2_1),
        'invert': _invert, 'bitwise_not': _invert, 'bitwise_invert': _invert,
        'vdot': _vdot, 'vecdot': _vecdot, 'matvec': _matvec, 'vecmat': _vecmat,
    })
    _LINALG_SHIMS.update({
        'matmul': _matmul, 'matrix_transpose': _matrix_transpose, 'vecdot': _vecdot,
        'cross': _l_cross, 'outer': _l_outer,
        'diagonal': lambda x, offset=0: _N().diagonal(x, offset),
        'trace': lambda x, offset=0, dtype=None: _N().trace(x, offset),
        'vector_norm': _vector_norm, 'matrix_norm': _matrix_norm,
    })
    # ---- numpy names, group 2a (28 Nov 2026): sets, selection and placement
    try:
        from collections import namedtuple as _ntup
    except ImportError:
        _ntup = None
    def _nt(name, fields):
        if _ntup is None:
            return lambda *v: tuple(v)
        T = _ntup(name, fields)
        return lambda *v: T(*v)
    _UniqueAll = _nt('UniqueAllResult', ('values', 'indices', 'inverse_indices', 'counts'))
    _UniqueCounts = _nt('UniqueCountsResult', ('values', 'counts'))
    _UniqueInverse = _nt('UniqueInverseResult', ('values', 'inverse_indices'))
    def _flatA(x):
        return _flat(_A(x))
    def _same_kind_vals(vals, like):
        # an array of python values with like's dtype
        return _N().array(vals, dtype=like.dtype) if len(vals) else _N().zeros(0, dtype=like.dtype)
    def _int_max(a):
        # the largest value a's integer type holds (a Boolean holds 1)
        if _isboolarr(a):
            return 1
        d = int(a.dtype)
        for t, m in ((_unp.int8, 127), (_unp.uint8, 255), (_unp.int16, 32767), (_unp.uint16, 65535)):
            if d == int(t):
                return m
        return 2147483647
    def _isin(element, test_elements, assume_unique=False, invert=False, kind=None):
        if kind not in (None, 'sort', 'table'):
            raise ValueError("Invalid kind: '%s'. Please use None, 'sort' or 'table'." % (kind,))
        if kind == 'table':
            # numpy's table method: integers only, and the range of the test
            # values must fit the test array's own type
            def intlike(x):
                # judged by the values: the engine's np.array makes a list of
                # Python ints float64, numpy makes it int64
                if hasattr(x, 'shape'):
                    return _isint(x) or _isboolarr(x)
                return all(isinstance(v, int) for v in _nested(x)[1])
            if not (intlike(test_elements) and intlike(element)):
                raise ValueError("The 'table' method is only supported for boolean or integer arrays. Please select 'sort' or None for kind.")
            tl = [int(v) for v in _nested(test_elements)[1]]
            if tl:
                rng = max(tl) - min(tl)
                # a list of Python ints is numpy's int64
                lim = _int_max(test_elements) if hasattr(test_elements, 'shape') else 2 ** 63 - 1
                if rng > lim:
                    raise RuntimeError("You have specified kind='table', but the range of values in `ar2` or `ar1` exceed the maximum integer of the datatype. Please set `kind` to None or 'sort'.")
        tv = list(_flatA(test_elements))
        if not hasattr(element, 'shape') and not isinstance(element, (list, tuple)):
            r = element in tv
            return (not r) if invert else r
        e = _A(element)
        vals = [((v in tv) != bool(invert)) for v in _flat(e)]
        r = _N().array(vals, dtype=_unp.bool) if vals else _N().zeros(0, dtype=_unp.bool)
        return r.reshape(e.shape) if len(e.shape) > 1 else r
    def _union1d(ar1, ar2):
        return _N().unique(_N().concatenate((_flatA(ar1), _flatA(ar2))))
    def _intersect1d(ar1, ar2, assume_unique=False, return_indices=False):
        a, b = _flatA(ar1), _flatA(ar2)
        both = _N().unique(_N().concatenate((a, b)))
        la, lb = list(a), list(b)
        keep = [v for v in both if v in la and v in lb]
        r = _same_kind_vals(keep, both)
        if not return_indices:
            return r
        ia = _N().array([la.index(v) for v in keep], dtype=_unp.int32)
        ib = _N().array([lb.index(v) for v in keep], dtype=_unp.int32)
        return r, ia, ib
    def _setdiff1d(ar1, ar2, assume_unique=False):
        a = _flatA(ar1) if assume_unique else _N().unique(_flatA(ar1))
        lb = list(_flatA(ar2))
        return _same_kind_vals([v for v in a if v not in lb], a)
    def _setxor1d(ar1, ar2, assume_unique=False):
        # numpy's: sort both uniques together, keep what differs from both neighbours
        if assume_unique:
            aux = _N().concatenate((_flatA(ar1), _flatA(ar2)))
        else:
            aux = _N().concatenate((_N().unique(_flatA(ar1)), _N().unique(_flatA(ar2))))
        if len(aux) == 0:
            return aux
        aux = _N().sort(aux)
        v = list(aux)
        n = len(v)
        flag = [True] + [v[k + 1] != v[k] for k in range(n - 1)] + [True]
        return _same_kind_vals([v[k] for k in range(n) if flag[k] and flag[k + 1]], aux)
    def _unique_parts(x):
        # numpy's unique with every return, nan kept apart (the unique_* functions)
        x = _A(x)
        return _N().unique(x, return_index=True, return_inverse=True, return_counts=True, equal_nan=False)
    def _unique_values(x):
        return _N().unique(_A(x), equal_nan=False)
    def _unique_counts(x):
        v, i, inv, c = _unique_parts(x)
        return _UniqueCounts(v, c)
    def _unique_inverse(x):
        v, i, inv, c = _unique_parts(x)
        return _UniqueInverse(v, inv)
    def _unique_all(x):
        v, i, inv, c = _unique_parts(x)
        return _UniqueAll(v, i, inv, c)
    def _lexkey(v):
        # numpy sorts nan after every number
        if isinstance(v, complex):
            return (v.real != v.real, v.real, v.imag)
        return (v != v, v)
    def _lexsort(keys, axis=-1):
        if hasattr(keys, 'shape') and len(keys.shape) == 2:
            ks = [keys[i, :] for i in range(keys.shape[0])]
        else:
            ks = [_flatA(k) for k in keys]
        if not ks:
            raise TypeError("need sequence of keys with len > 0 in lexsort")
        if not -1 <= axis <= 0:
            # each key is 1-D here, so its only axis is 0 (or -1)
            raise _AxisError("axis %d is out of bounds for array of dimension 1" % axis)
        n = len(ks[0])
        for k in ks:
            if len(k) != n:
                raise ValueError("all keys need to be the same shape")
        cols = [list(k) for k in ks]
        # the index last: numpy's lexsort is stable, MicroPython's sort is not
        order = sorted(range(n), key=lambda i: tuple(_lexkey(c[i]) for c in reversed(cols)) + (i,))
        return _N().array(order, dtype=_unp.int32)
    def _ediff1d(ary, to_end=None, to_begin=None):
        a = _flatA(ary)
        if _isint(a) or _isboolarr(a):
            # numpy: to_begin/to_end must cast to ary's type by the same_kind
            # rule -- no float into an integer array (a nan stored garbage)
            for nm, v in (('to_begin', to_begin), ('to_end', to_end)):
                if v is None:
                    continue
                if isinstance(v, int) or (isinstance(v, (list, tuple)) and all(isinstance(x, int) for x in v)):
                    continue                 # Python ints (and bools) cast safely
                vv = _A(v) if not hasattr(v, 'shape') else v
                if not (_isint(vv) or _isboolarr(vv)):
                    raise TypeError("dtype of `%s` must be compatible with input `ary` under the `same_kind` rule." % nm)
        d = _N().diff(a) if len(a) > 1 else _N().zeros(0, dtype=a.dtype)
        parts = []
        if to_begin is not None:
            parts.append(_N().array(_flatA(to_begin), dtype=a.dtype))
        parts.append(d)
        if to_end is not None:
            parts.append(_N().array(_flatA(to_end), dtype=a.dtype))
        return _N().concatenate(parts) if len(parts) > 1 else d
    def _trim_zeros(filt, trim='fb', axis=None):
        # numpy's (numpy/lib/_function_base_impl.py): the bounding box of the
        # non-zeros along each axis asked for (every axis when axis=None), and
        # filt itself sliced -- so a list stays a list
        t = trim.lower()
        if t not in ('fb', 'bf', 'f', 'b'):
            raise ValueError("unexpected character(s) in `trim`: %r" % (trim,))
        a = _A(filt)
        nd = len(a.shape)
        axes = tuple(range(nd)) if axis is None else tuple(_ax(x, nd) for x in (axis if isinstance(axis, (list, tuple)) else (axis,)))
        if not axes:
            return filt
        if nd == 1:
            nz = [k for k in range(a.shape[0]) if a[k] != 0]
            start, stop = ([nz[0]], [nz[-1] + 1]) if nz else ([0], [0])
        else:
            rows = [i for i in range(a.shape[0]) if any(a[i, j] != 0 for j in range(a.shape[1]))]
            cols = [j for j in range(a.shape[1]) if any(a[i, j] != 0 for i in range(a.shape[0]))]
            if rows:
                start, stop = [rows[0], cols[0]], [rows[-1] + 1, cols[-1] + 1]
            else:
                start, stop = [0, 0], [0, 0]
        if _trim_found(start, stop) and 'f' not in t:
            start = [None] * nd
        if _trim_found(start, stop) and 'b' not in t:
            stop = [None] * nd
        # slice syntax, not slice(): MicroPython cannot construct a slice
        lo = [start[k] if k in axes else None for k in range(nd)]
        hi = [stop[k] if k in axes else None for k in range(nd)]
        if nd == 1:
            return filt[lo[0]:hi[0]] if isinstance(filt, (list, tuple)) else a[lo[0]:hi[0]]
        return a[lo[0]:hi[0], lo[1]:hi[1]]
    def _trim_found(start, stop):
        # numpy keeps both ends at 0 for an all-zero input, whatever trim says
        return not (all(s == 0 for s in start) and all(s == 0 for s in stop))
    def _extract(condition, arr):
        c = _flatA(condition)
        a = _flatA(arr)
        idx = [k for k in range(min(len(c), len(a))) if c[k]]
        return _same_kind_vals([a[k] for k in idx], a)
    def _flat_index(a, k):
        # an index into a's flattened order, as a's own index
        if len(a.shape) == 1:
            return k
        return (k // a.shape[1], k % a.shape[1])
    def _cycle(v):
        vals = list(_flatA(v))
        if not vals:
            raise ValueError("Cannot insert from an empty array!")
        return vals
    def _place(arr, mask, vals):
        if not hasattr(arr, 'shape'):
            raise TypeError("argument 1 must be numpy.ndarray, not %s" % type(arr).__name__)
        m = list(_flatA(mask))
        targets = [k for k in range(len(m)) if m[k]]
        if not targets:
            return None
        vv = _cycle(vals)
        for j, k in enumerate(targets):
            arr[_flat_index(arr, k)] = vv[j % len(vv)]
        return None
    def _put(a, ind, v, mode='raise'):
        if not hasattr(a, 'shape'):
            raise TypeError("argument 1 must be numpy.ndarray, not %s" % type(a).__name__)
        n = _s_size(a)
        idx = [int(i) for i in _flatA(ind)] if (hasattr(ind, 'shape') or isinstance(ind, (list, tuple))) else [int(ind)]
        if n == 0 and idx:
            raise IndexError("cannot replace elements of an empty array")
        vv = list(_flatA(v)) if (hasattr(v, 'shape') or isinstance(v, (list, tuple))) else [v]
        if not vv:
            return None                    # numpy: nothing to put, nothing done
        for j, i in enumerate(idx):
            if mode == 'wrap':
                i %= n
            elif mode == 'clip':
                i = 0 if i < 0 else (n - 1 if i >= n else i)
            elif not -n <= i < n:
                raise IndexError("index %d is out of bounds for axis 0 with size %d" % (i, n))
            a[_flat_index(a, i % n)] = vv[j % len(vv)]
        return None
    def _putmask(*args, **kw):
        # numpy: putmask(a, /, mask, values) -- a cannot be given by name
        if 'a' in kw or len(args) < 1:
            raise TypeError("putmask() missing required argument 'a' (pos 0)")
        return _putmask_(*args, **kw)
    def _putmask_(a, mask, values):
        if not hasattr(a, 'shape'):
            raise TypeError("argument a of putmask must be a numpy array")
        m = list(_flatA(mask))
        if len(m) != _s_size(a):
            raise ValueError("putmask: mask and data must be the same size")
        vv = list(_flatA(values)) if (hasattr(values, 'shape') or isinstance(values, (list, tuple))) else [values]
        for k in range(len(m)):
            if m[k]:
                a[_flat_index(a, k)] = vv[k % len(vv)]
        return None
    def _copyto(dst, src, casting='same_kind', where=True):
        if not hasattr(dst, 'shape'):
            raise TypeError("copyto() argument 1 must be a numpy.ndarray, not %s" % type(dst).__name__)
        if casting not in ('no', 'equiv', 'safe', 'same_kind', 'unsafe'):
            raise ValueError("casting must be one of 'no', 'equiv', 'safe', 'same_kind', or 'unsafe'")
        if casting in ('no', 'equiv') and not hasattr(src, 'shape') and isinstance(src, (int, float, complex)):
            raise TypeError("cannot cast Python %s to %s under the casting rule '%s'"
                            % (type(src).__name__, _np_dtname(dst), casting))
        s = _A(src) if not hasattr(src, 'shape') else src
        if casting != 'unsafe':
            if _isint(dst) and not (_isint(s) or _isboolarr(s)):
                raise TypeError("Cannot cast array data from %s to %s according to the rule '%s'"
                                % ('float64' if not _iscplx(s) else 'complex128', 'int', casting))
            if not _iscplx(dst) and _iscplx(s):
                raise TypeError("Cannot cast array data from complex128 to float64 according to the rule '%s'" % casting)
        shape = tuple(dst.shape)
        vals = _bvals(s if len(s.shape) > 0 else s, shape) if hasattr(src, 'shape') or isinstance(src, (list, tuple)) else _bvals(src, shape)
        w = _bvals(_A(where), shape) if (hasattr(where, 'shape') or isinstance(where, (list, tuple))) else None
        for k in range(len(vals)):
            if w is None and where is not True and not where:
                break
            if w is None or w[k]:
                dst[_flat_index(dst, k)] = vals[k]
        return None
    def _choose(a, choices, out=None, mode='raise'):
        if out is not None:
            raise NotImplementedError("choose(): out= is not supported")
        ia = _A(a)
        if not (_isint(ia) or _isboolarr(ia)):
            raise TypeError("Cannot cast array data from dtype('float64') to dtype('int64') according to the rule 'safe'")
        cs = [_A(c) if not hasattr(c, 'shape') else c for c in choices]
        n = len(cs)
        shape = tuple(ia.shape)
        for c in cs:
            shape = _bshape2(shape, tuple(c.shape))
        idx = _bvals(ia, shape)
        cv = [_bvals(c, shape) for c in cs]
        out_v = []
        for k, i in enumerate(idx):
            i = int(i)
            if mode == 'wrap':
                i %= n
            elif mode == 'clip':
                i = 0 if i < 0 else (n - 1 if i >= n else i)
            elif not 0 <= i < n:
                raise ValueError("invalid entry in choice array")
            out_v.append(cv[i][k])
        dt = _N().concatenate([_flat(c) for c in cs]).dtype
        r = _N().array(out_v, dtype=dt)
        return r.reshape(shape) if len(shape) > 1 else r
    def _select(condlist, choicelist, default=0):
        if len(condlist) != len(choicelist):
            raise ValueError("list of cases must be same length as list of conditions")
        if len(condlist) == 0:
            raise ValueError("select with an empty condition list is not possible")
        conds = [_A(c) for c in condlist]
        for i, c in enumerate(conds):
            if not _isboolarr(c):
                raise TypeError("invalid entry %d in condlist: should be boolean ndarray" % i)
        r = default
        for cond, choice in reversed(list(zip(conds, choicelist))):
            r = _N().where(cond, choice, r)
        # numpy's result type: that of the choices and the default together,
        # a plain Python number counting only for its kind (int8 choices and
        # a default of 0 stay int8)
        arrs = [_A(c) for c in list(choicelist) + [default] if not isinstance(c, (bool, int, float, complex))]
        dt = _N().concatenate([_flat(a) for a in arrs]).dtype if arrs else None
        kinds = [c for c in list(choicelist) + [default] if isinstance(c, (int, float, complex)) and not isinstance(c, bool)]
        if any(isinstance(c, complex) for c in kinds) and (dt is None or not _iscplx(_N().zeros(1, dtype=dt))):
            dt = _unp.complex
        elif any(isinstance(c, float) for c in kinds) and (dt is None or _isint(_N().zeros(1, dtype=dt))):
            dt = _unp.float
        elif dt is None:
            dt = _unp.int32
        return _N().array(r, dtype=dt) if hasattr(r, 'shape') else r
    def _piecewise(x, condlist, funclist, *args, **kw):
        scalar_x = not hasattr(x, 'shape') and not isinstance(x, (list, tuple))
        x = _A(x)
        # numpy's rule: one condition given bare is promoted to a list of one,
        # unless x is a scalar (then a list of bools is several conditions)
        if hasattr(condlist, 'shape'):
            single = len(condlist.shape) == 1
        else:
            single = (isinstance(condlist, (list, tuple)) and condlist and not isinstance(condlist[0], (list, tuple))
                      and not hasattr(condlist[0], 'shape'))
        if single and not scalar_x:
            condlist = [condlist]
        conds = [_A(c) for c in condlist]
        n = len(conds)
        if len(funclist) == n + 1:
            anyc = conds[0]
            for c in conds[1:]:
                anyc = _N().logical_or(anyc, c)
            conds.append(_N().logical_not(anyc))
        elif len(funclist) != n:
            raise ValueError("with %d condition(s), either %d or %d functions are expected" % (n, n, n + 1))
        y = _N().zeros(x.shape, dtype=x.dtype)
        for c, f in zip(conds, funclist):
            m = list(_flat(c))
            idx = [k for k in range(len(m)) if m[k]]
            if not idx:
                continue
            if callable(f):
                vals = list(_flat(_A(f(_same_kind_vals([_flat(x)[k] for k in idx], x), *args, **kw))))
                if len(vals) == 1 and len(idx) > 1:
                    vals = vals * len(idx)
            else:
                vals = [f] * len(idx)
            for j, k in enumerate(idx):
                y[_flat_index(y, k)] = vals[j]
        return y
    _SHIMS.update({
        'isin': _isin, 'union1d': _union1d, 'intersect1d': _intersect1d,
        'setdiff1d': _setdiff1d, 'setxor1d': _setxor1d,
        'unique_values': _unique_values, 'unique_counts': _unique_counts,
        'unique_inverse': _unique_inverse, 'unique_all': _unique_all,
        'lexsort': _lexsort, 'ediff1d': _ediff1d, 'trim_zeros': _trim_zeros,
        'extract': _extract, 'place': _place, 'put': _put, 'putmask': _putmask, 'copyto': _copyto,
        'choose': _choose, 'select': _select, 'piecewise': _piecewise,
    })

    # ---- numpy names, group 2b (28 Nov 2026): indexing and shape helpers
    def _rank3(name):
        raise NotImplementedError("%s(): the result would have more than 2 dimensions, "
                                  "and arrays here have at most 2" % name)
    def _iarr(vals):
        return _N().array(vals, dtype=_unp.int32) if vals else _N().zeros(0, dtype=_unp.int32)
    def _diag_indices(n, ndim=2):
        return tuple(_iarr(list(range(n))) for _ in range(ndim))
    def _diag_indices_from(arr):
        a = _A(arr)
        if len(a.shape) < 2:
            raise ValueError("input array must be at least 2-d")
        if a.shape[0] != a.shape[1]:
            raise ValueError("All dimensions of input must be of equal length")
        return _diag_indices(a.shape[0], 2)
    def _tri_indices(lower):
        def f(n, k=0, m=None):
            m = n if m is None else m
            rows, cols = [], []
            for i in range(n):
                for j in range(m):
                    if (j - i <= k) if lower else (j - i >= k):
                        rows.append(i)
                        cols.append(j)
            return _iarr(rows), _iarr(cols)
        return f
    def _tri_indices_from(lower):
        def f(arr, k=0):
            a = _A(arr)
            if len(a.shape) != 2:
                raise ValueError("input array must be 2-d")
            return _tri_indices(lower)(a.shape[0], k, a.shape[1])
        return f
    def _mask_indices(n, mask_func, k=0):
        m = _N().ones((n, n))
        a = mask_func(m, k)
        rows, cols = [], []
        for i in range(n):
            for j in range(n):
                if a[i, j] != 0:
                    rows.append(i)
                    cols.append(j)
        return _iarr(rows), _iarr(cols)
    def _indices(dimensions, dtype=int, sparse=False):
        dims = tuple(dimensions)
        dt = _dt(dtype)
        def ar(n):
            return _N().array(list(range(n)), dtype=dt) if n else _N().zeros(0, dtype=dt)
        if len(dims) == 1:
            r = ar(dims[0])
            return (r,) if sparse else r.reshape((1, dims[0]))
        if len(dims) == 2 and sparse:
            r, c = dims
            return (ar(r).reshape((r, 1)), ar(c).reshape((1, c)))
        _rank3('indices')
    def _ix_(*args):
        out = []
        for a in args:
            # numpy: an empty sequence is an (empty) integer index, not float
            a = _iarr([]) if (isinstance(a, (list, tuple)) and len(a) == 0) else _A(a)
            if _isboolarr(a):
                a = _iarr([k for k in range(len(a)) if a[k]])
            if len(a.shape) != 1:
                raise ValueError("Cross index must be 1 dimensional")
            out.append(a)
        if len(out) == 1:
            return (out[0],)
        if len(out) == 2:
            return (out[0].reshape((len(out[0]), 1)), out[1].reshape((1, len(out[1]))))
        _rank3('ix_')
    def _only_int_indices(x):
        # numpy's index functions take integers only ("only int indices
        # permitted"); a float, even 0.0, is refused
        # (a list is judged by its elements: the engine's np.array would make
        # a float array of a list of ints)
        if isinstance(x, (list, tuple)):
            if len(x) == 0:
                raise TypeError("only int indices permitted")    # numpy: [] is float64
            for v in x:
                _only_int_indices(v)
        elif hasattr(x, 'shape'):
            if not (_isint(x) or _isboolarr(x)):
                raise TypeError("only int indices permitted")
        elif not isinstance(x, int):
            raise TypeError("only int indices permitted")
    def _dims_size(dims):
        # numpy refuses no dims, and a product past what an intp holds
        if len(dims) == 0:
            raise ValueError("dims must have at least one value")
        size = 1
        for d in dims:
            if d < 0:
                raise ValueError("dimensions must be non-negative")
            size *= d
        if size > 2 ** 63 - 1:
            raise ValueError("dimensions are too large; arrays and shapes with a total size greater than 'intp' are not supported.")
        return size
    def _unravel_index(indices, shape, order='C'):
        _only_int_indices(indices)
        shape = (shape,) if isinstance(shape, int) else tuple(shape)
        if len(shape) == 0:
            # numpy: a 0-d shape holds one element, at no coordinates
            if hasattr(indices, 'shape') or isinstance(indices, (list, tuple)):
                raise ValueError("multiple indices are not supported for 0d arrays")
            if int(indices) != 0:
                raise ValueError("index %d is out of bounds for array with size 1" % int(indices))
            return ()
        size = _dims_size(shape)
        if order not in ('C', 'F'):
            raise ValueError("only 'C' or 'F' order is permitted")
        def one(i):
            i = int(i)
            if not 0 <= i < size:
                raise ValueError("index %d is out of bounds for array with size %d" % (i, size))
            coords = []
            for d in (reversed(shape) if order == 'C' else shape):
                coords.append(i % d)
                i //= d
            return list(reversed(coords)) if order == 'C' else coords
        if not hasattr(indices, 'shape') and not isinstance(indices, (list, tuple)):
            return tuple(one(indices))
        ishape = _nested(indices)[0]
        ids = [one(i) for i in _nested(indices)[1]]
        # each coordinate array keeps the indices' own shape, as numpy's
        return tuple(_iarr([c[k] for c in ids]).reshape(ishape) if len(ishape) > 1 else _iarr([c[k] for c in ids])
                     for k in range(len(shape)))
    def _ravel_multi_index(multi_index, dims, mode='raise', order='C'):
        for m in multi_index:
            _only_int_indices(m)
        dims = tuple(dims)
        _dims_size(dims)
        if any(d == 0 for d in dims):
            raise ValueError("cannot unravel if shape has zero entries (is empty).")
        oshape = None
        for m in multi_index:
            sh = _nested(m)[0]
            if len(sh) > 1:
                oshape = sh                  # the result keeps a 2-D index's shape
        cols = [(list(_flatA(m)) if (hasattr(m, 'shape') or isinstance(m, (list, tuple))) else [m]) for m in multi_index]
        if len(cols) != len(dims):
            raise ValueError("parameter multi_index must be a sequence of length %d" % len(dims))
        scalar = all(not (hasattr(m, 'shape') or isinstance(m, (list, tuple))) for m in multi_index)
        n = max(len(c) for c in cols)
        # numpy: mode is one name, or one per dimension
        modes = tuple(mode) if isinstance(mode, (list, tuple)) else (mode,) * len(dims)
        if len(modes) != len(dims):
            raise ValueError("mode must have one entry per dimension")
        for m in modes:
            if m not in ('raise', 'wrap', 'clip'):
                raise ValueError("clipmode must be one of 'clip', 'raise', or 'wrap'")
        if order not in ('C', 'F'):
            raise ValueError("only 'C' or 'F' order is permitted")
        seq = list(zip(cols, dims, modes))
        if order == 'F':
            seq = seq[::-1]
        out = []
        for j in range(n):
            flat = 0
            for c, d, md in seq:
                v = int(c[j if len(c) > 1 else 0])
                if md == 'wrap':
                    v %= d
                elif md == 'clip':
                    v = 0 if v < 0 else (d - 1 if v >= d else v)
                elif not 0 <= v < d:
                    raise ValueError("invalid entry in coordinates array")
                flat = flat * d + v
            out.append(flat)
        if scalar:
            return out[0]
        return _iarr(out).reshape(oshape) if oshape is not None else _iarr(out)
    def _along_shape(ashape, ishape, ax):
        # numpy's rule: indices broadcast against arr on every axis but `axis`,
        # where they keep their own length
        out = []
        for k in range(len(ashape)):
            if k == ax:
                out.append(ishape[k])
                continue
            m, n = ashape[k], ishape[k]
            if m != n and m != 1 and n != 1:
                raise ValueError("shape mismatch: indexing arrays could not be broadcast together with shapes %s %s" % (tuple(ashape), tuple(ishape)))
            out.append(n if m == 1 else m)
        return tuple(out)
    def _along_index(k, shape, length):
        # an index read back from a broadcast length-1 dimension is 0; a
        # negative one counts from the end, out of range is refused
        if k < -length or k >= length:
            raise IndexError("index %d is out of bounds for axis with size %d" % (k, length))
        return k + length if k < 0 else k
    def _take_along_axis(arr, indices, axis=-1):
        a, ix = _A(arr), _A(indices)
        if not _isint(ix):
            raise IndexError("`indices` must be an integer array")
        if axis is None:
            if len(ix.shape) != 1:
                raise ValueError("when axis=None, `indices` must have a single dimension.")
            fa = _flat(a)
            n = len(fa)
            return _N().array([fa[_along_index(int(i), None, n)] for i in ix], dtype=a.dtype)
        nd = len(a.shape)
        if len(ix.shape) != nd:
            raise ValueError("`indices` and `arr` must have the same number of dimensions")
        ax = _ax(axis, nd)
        if nd == 1:
            n = a.shape[0]
            return _N().array([a[_along_index(int(i), None, n)] for i in ix], dtype=a.dtype)
        shape = _along_shape(tuple(a.shape), tuple(ix.shape), ax)
        r, c = shape
        ir, ic = ix.shape
        ar, ac = a.shape
        vals = []
        for i in range(r):
            for j in range(c):
                t = int(ix[i if ir > 1 else 0, j if ic > 1 else 0])
                if ax == 0:
                    vals.append(a[_along_index(t, None, ar), j if ac > 1 else 0])
                else:
                    vals.append(a[i if ar > 1 else 0, _along_index(t, None, ac)])
        return _N().array(vals, dtype=a.dtype).reshape(shape)
    def _put_along_axis(arr, indices, values, axis):
        ix = _A(indices)
        if not _isint(ix):
            raise IndexError("`indices` must be an integer array")
        nd = len(arr.shape)
        if axis is None:
            if len(ix.shape) != 1:
                raise ValueError("when axis=None, `indices` must have a single dimension.")
            n = _s_size(arr)
            vv = _bvals(_A(values) if not hasattr(values, 'shape') and isinstance(values, (list, tuple)) else values, (len(_flat(ix)),))
            for k, i in enumerate(_flat(ix)):
                arr[_flat_index(arr, _along_index(int(i), None, n))] = vv[k]
            return None
        if len(ix.shape) != nd:
            raise ValueError("`indices` and `arr` must have the same number of dimensions")
        ax = _ax(axis, nd)
        if nd == 1:
            n = arr.shape[0]
            vv = _bvals(_A(values) if isinstance(values, (list, tuple)) else values, tuple(ix.shape))
            for k, i in enumerate(ix):
                arr[_along_index(int(i), None, n)] = vv[k]
            return None
        # numpy broadcasts indices against arr off the axis; arr itself is
        # never broadcast (it is written into)
        shape = _along_shape(tuple(arr.shape), tuple(ix.shape), ax)
        ar, ac = arr.shape
        if (ax == 0 and shape[1] != ac) or (ax == 1 and shape[0] != ar):
            raise ValueError("shape mismatch: value array could not be broadcast to the indexing result")
        vv = _bvals(_A(values) if isinstance(values, (list, tuple)) else values, shape)
        r, c = shape
        ir, ic = ix.shape
        for i in range(r):
            for j in range(c):
                t = int(ix[i if ir > 1 else 0, j if ic > 1 else 0])
                if ax == 0:
                    arr[_along_index(t, None, ar), j] = vv[i * c + j]
                else:
                    arr[i, _along_index(t, None, ac)] = vv[i * c + j]
        return None
    def _fill_diagonal(a, val, wrap=False):
        if len(a.shape) != 2:
            raise ValueError("array must be at least 2-d")
        r, c = a.shape
        vv = list(_flatA(val)) if (hasattr(val, 'shape') or isinstance(val, (list, tuple))) else [val]
        # numpy: the flat positions 0, c+1, 2(c+1), ... up to the end (wrap)
        # or up to the last full row's diagonal (no wrap)
        end = r * c if wrap else min(r, c) * c
        k, pos = 0, 0
        while pos < end:
            a[pos // c, pos % c] = vv[k % len(vv)]
            k += 1
            pos += c + 1
        return None
    def _broadcast_shapes(*shapes):
        s = ()
        for sh in shapes:
            sh = (sh,) if isinstance(sh, int) else tuple(sh)
            s = _bshape2(s, sh) if s or sh else s
        return s
    def _broadcast_to(array, shape, subok=False):
        shape = (shape,) if isinstance(shape, int) else tuple(shape)
        a = _A(array)
        if _bshape2(tuple(a.shape), shape) != shape:
            raise ValueError("cannot broadcast a non-scalar to a scalar array" if not shape else
                             "operands could not be broadcast together with remapped shapes")
        vals = _bvals(a, shape)
        r = _N().array(vals, dtype=a.dtype) if vals else _N().zeros(shape, dtype=a.dtype)
        return r.reshape(shape) if len(shape) > 1 else r
    def _broadcast_arrays(*args, subok=False):
        arrs = [_A(a) for a in args]
        s = _broadcast_shapes(*[tuple(a.shape) for a in arrs])
        return tuple(_broadcast_to(a, s) for a in arrs)
    def _block(arrays):
        if isinstance(arrays, (list, tuple)) and arrays and isinstance(arrays[0], list):
            rows = []
            for row in arrays:
                parts = [_N().atleast_2d(_A(x)) for x in row]
                rows.append(_N().concatenate(parts, axis=1))
            return _N().concatenate(rows, axis=0)
        if isinstance(arrays, list):
            parts = [_A(x) for x in arrays]
            return _N().concatenate(parts, axis=-1)
        return _A(arrays)
    def _resize(a, new_shape):
        shape = (new_shape,) if isinstance(new_shape, int) else tuple(new_shape)
        src = _flatA(a)
        n = 1
        for d in shape:
            n *= d
        if len(src) == 0 or n == 0:
            return _N().zeros(shape, dtype=src.dtype)
        vals = [src[k % len(src)] for k in range(n)]
        r = _N().array(vals, dtype=src.dtype)
        return r.reshape(shape) if len(shape) > 1 else r
    def _rollaxis(a, axis, start=0):
        a = _A(a)
        nd = len(a.shape)
        ax = _ax(axis, nd)
        if not -nd <= start <= nd:
            raise _AxisError("start arg requires %d <= start < %d, but %d was passed in" % (-nd, nd + 1, start))
        st = start + nd + 1 if start < 0 else start
        if st > ax:                     # numpy's own rule, then compare
            st -= 1
        if nd < 2 or ax == st:
            return a
        return a.transpose()
    def _unstack(x, axis=0):
        a = _A(x)
        nd = len(a.shape)
        ax = _ax(axis, nd)
        if nd == 1:
            return tuple(a[k] for k in range(len(a)))
        if ax == 0:
            return tuple(a[i, :] for i in range(a.shape[0]))
        return tuple(a[:, j] for j in range(a.shape[1]))
    def _kth_check(a, kth, axis):
        # numpy refuses a kth outside the axis being partitioned
        aa = _A(a)
        n = _s_size(aa) if axis is None else aa.shape[_ax(axis, len(aa.shape))]
        ks = list(kth) if isinstance(kth, (list, tuple)) else              (list(_flatA(kth)) if hasattr(kth, 'shape') else [kth])
        for k in ks:
            if isinstance(k, bool) or (isinstance(k, float) and not (hasattr(kth, 'shape') and _isint(kth))):
                raise TypeError("Partition index must be integer")
            k = int(k)
            if not -n <= k < n:
                raise ValueError("kth(=%d) out of bounds (%d)" % (k, n))
    def _partition(a, kth, axis=-1, kind='introselect', order=None):
        # a full sort is a valid partition: every kth element in place, the
        # smaller before it and the larger after
        if kind != 'introselect':
            raise ValueError("select kind must be 'introselect' (got %r)" % (kind,))
        _kth_check(a, kth, axis)
        return _N().sort(a, axis=axis)
    def _argpartition(a, kth, axis=-1, kind='introselect', order=None):
        if kind != 'introselect':
            raise ValueError("select kind must be 'introselect' (got %r)" % (kind,))
        _kth_check(a, kth, axis)
        return _N().argsort(a, axis=axis)
    def _apply_along_axis(func1d, axis, arr, *args, **kwargs):
        a = _A(arr)
        nd = len(a.shape)
        ax = _ax(axis, nd)
        if nd == 1:
            r = func1d(a, *args, **kwargs)
            return r if isinstance(r, (int, float, complex, bool)) else _A(r)
        slices = [a[:, j] for j in range(a.shape[1])] if ax == 0 else [a[i, :] for i in range(a.shape[0])]
        res = [func1d(s, *args, **kwargs) for s in slices]
        if all(isinstance(v, (int, float, complex, bool)) or (hasattr(v, 'shape') and len(v.shape) == 0) for v in res):
            return _N().array(res)
        rows = [list(_flatA(v)) for v in res]
        out = _N().array(rows)
        return out.transpose() if ax == 0 else out
    def _fromfunction(function, shape, dtype=float, **kwargs):
        shape = tuple(shape)
        if len(shape) == 1:
            return function(_N().arange(shape[0], dtype=_unp.float), **kwargs)
        if len(shape) == 2:
            r, c = shape
            gi = _N().array([[float(i)] * c for i in range(r)])
            gj = _N().array([[float(j) for j in range(c)] for _ in range(r)])
            return function(gi, gj, **kwargs)
        _rank3('fromfunction')
    def _fromiter(iter_, dtype, count=-1, like=None):
        vals = []
        for v in iter_:
            if count >= 0 and len(vals) >= count:
                break
            vals.append(v)
        if count >= 0 and len(vals) < count:
            raise ValueError("iterator too short: Expected %d but iterator had only %d items." % (count, len(vals)))
        return _N().array(vals, dtype=dtype) if vals else _N().zeros(0, dtype=dtype)
    _SHIMS.update({
        'diag_indices': _diag_indices, 'diag_indices_from': _diag_indices_from,
        'tril_indices': _tri_indices(True), 'triu_indices': _tri_indices(False),
        'tril_indices_from': _tri_indices_from(True), 'triu_indices_from': _tri_indices_from(False),
        'mask_indices': _mask_indices, 'indices': _indices, 'ix_': _ix_,
        'unravel_index': _unravel_index, 'ravel_multi_index': _ravel_multi_index,
        'take_along_axis': _take_along_axis, 'put_along_axis': _put_along_axis,
        'fill_diagonal': _fill_diagonal,
        'broadcast_shapes': _broadcast_shapes, 'broadcast_to': _broadcast_to,
        'broadcast_arrays': _broadcast_arrays, 'block': _block, 'resize': _resize,
        'rollaxis': _rollaxis, 'unstack': _unstack,
        'partition': _partition, 'argpartition': _argpartition,
        'apply_along_axis': _apply_along_axis, 'fromfunction': _fromfunction, 'fromiter': _fromiter,
    })

    # ---- numpy names, group 2c (28 Nov 2026): windows, i0, integer text,
    # geomspace, the nan variants, histogram helpers. The windows, i0 and
    # geomspace are numpy's own code (numpy/lib/_function_base_impl.py,
    # numpy/_core/function_base.py) line for line; they differ from numpy only
    # where cos, exp and sqrt do (the engine's are openlibm's and the C
    # library's, numpy's its own SIMD code): within an ulp or two.
    _I0A = [-4.4153416464793395e-18, 3.3307945188222384e-17, -2.431279846547955e-16, 1.715391285555133e-15,
            -1.1685332877993451e-14, 7.676185498604936e-14, -4.856446783111929e-13, 2.95505266312964e-12,
            -1.726826291441556e-11, 9.675809035373237e-11, -5.189795601635263e-10, 2.6598237246823866e-09,
            -1.300025009986248e-08, 6.046995022541919e-08, -2.670793853940612e-07, 1.1173875391201037e-06,
            -4.4167383584587505e-06, 1.6448448070728896e-05, -5.754195010082104e-05, 0.00018850288509584165,
            -0.0005763755745385824, 0.0016394756169413357, -0.004324309995050576, 0.010546460394594998,
            -0.02373741480589947, 0.04930528423967071, -0.09490109704804764, 0.17162090152220877,
            -0.3046826723431984, 0.6767952744094761]
    _I0B = [-7.233180487874754e-18, -4.830504485944182e-18, 4.46562142029676e-17, 3.461222867697461e-17,
            -2.8276239805165836e-16, -3.425485619677219e-16, 1.7725601330565263e-15, 3.8116806693526224e-15,
            -9.554846698828307e-15, -4.150569347287222e-14, 1.54008621752141e-14, 3.8527783827421426e-13,
            7.180124451383666e-13, -1.7941785315068062e-12, -1.3215811840447713e-11, -3.1499165279632416e-11,
            1.1889147107846439e-11, 4.94060238822497e-10, 3.3962320257083865e-09, 2.266668990498178e-08,
            2.0489185894690638e-07, 2.8913705208347567e-06, 6.889758346916825e-05, 0.0033691164782556943,
            0.8044904110141088]
    def _chbevl(x, vals):
        b0 = vals[0]
        b1 = 0.0
        b2 = 0.0
        for k in range(1, len(vals)):
            b2 = b1
            b1 = b0
            b0 = x * b1 - b2 + vals[k]
        return 0.5 * (b0 - b2)
    def _i01(x):
        x = abs(float(x))
        if x <= 8.0:
            return math.exp(x) * _chbevl(x / 2.0 - 2, _I0A)
        return _xexp(math.exp, x) * _chbevl(32.0 / x - 2.0, _I0B) / math.sqrt(x)   # i0(800) is inf
    def _i0(x):
        if isinstance(x, complex) or (hasattr(x, 'shape') and _iscplx(x)):
            raise TypeError("i0 not supported for complex values")
        return _emap(_i01, x * 1.0 if hasattr(x, 'shape') else x)
    def _window(name, fn):
        def f(M):
            M = float(M)
            if M < 1:
                return _N().zeros(0)
            if M == 1:
                return _N().ones(1)
            n = []
            v = 1 - M
            while v < M:
                n.append(v)
                v += 2
            return _N().array([fn(t, M) for t in n])
        return f
    def _bartlett1(n, M):
        return 1 + n / (M - 1) if n <= 0 else 1 - n / (M - 1)
    def _blackman1(n, M):
        return 0.42 + 0.5 * math.cos(math.pi * n / (M - 1)) + 0.08 * math.cos(2.0 * math.pi * n / (M - 1))
    def _hamming1(n, M):
        return 0.54 + 0.46 * math.cos(math.pi * n / (M - 1))
    def _hanning1(n, M):
        return 0.5 + 0.5 * math.cos(math.pi * n / (M - 1))
    def _kaiser(M, beta):
        M, beta = float(M), float(beta)
        if M == 1:
            return _N().ones(1)
        alpha = (M - 1) / 2.0
        vals = []
        k = 0.0
        while k < M:
            vals.append(_i01(beta * math.sqrt(1 - ((k - alpha) / alpha) ** 2.0)) / _i01(beta))
            k += 1.0
        return _N().array(vals) if vals else _N().zeros(0)
    _DIGITS36 = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    def _base_repr(number, base=2, padding=0):
        if base > len(_DIGITS36):
            raise ValueError("Bases greater than 36 not handled in base_repr.")
        if base < 2:
            raise ValueError("Bases less than 2 not handled in base_repr.")
        num = abs(int(number))
        res = []
        while num:
            res.append(_DIGITS36[num % base])
            num //= base
        if padding:
            res.append('0' * padding)
        if number < 0:
            res.append('-')
        res = res or ['0']
        return ''.join(reversed(res))
    def _binary_repr(num, width=None):
        if isinstance(num, bool) or not isinstance(num, int):
            raise TypeError("'%s' object cannot be interpreted as an integer" % type(num).__name__)
        def err(width, binwidth):
            if width is not None and width < binwidth:
                raise ValueError("Insufficient bit width=%r provided for binwidth=%r" % (width, binwidth))
        if num == 0:
            return '0' * (width or 1)
        if num > 0:
            binary = '{:b}'.format(num)
            binwidth = len(binary)
            outwidth = binwidth if width is None else max(binwidth, width)
            err(width, binwidth)
            return binary.zfill(outwidth)
        if width is None:
            return '-' + '{:b}'.format(-num)
        poswidth = len('{:b}'.format(-num))
        if 2 ** (poswidth - 1) == -num:
            poswidth -= 1
        twocomp = 2 ** (poswidth + 1) + num
        binary = '{:b}'.format(twocomp)
        binwidth = len(binary)
        outwidth = max(binwidth, width)
        err(width, binwidth)
        return '1' * (outwidth - binwidth) + binary
    def _geomspace_c(start, stop, num, endpoint):
        # numpy 2's algorithm: start is rotated onto the positive real axis by
        # sign(start) = start/|start|, stop with it, the points are
        # 10**linspace(log10(start), log10(stop)) in complex logs, the ends
        # set to the rotated start and stop, and the rotation undone. The sign
        # of a zero imaginary part matters: (1+0j)/(-1+0j) is -1-0j, whose
        # log turns through -pi, so geomspace(-1, 1, 3, dtype=complex) passes
        # through 1j.
        import cmath
        s0, s1 = complex(start), complex(stop)
        if s0 == 0 or s1 == 0:
            raise ValueError("Geometric sequence cannot include zero")
        sign = s0 / abs(s0)
        s0 = s0 / sign
        s1 = s1 / sign
        if num <= 0:
            return []
        # numpy's complex log10 is clog(z) * log10(e), a multiplication
        LOG10E = 0.4342944819032518
        def log10(z):
            l = cmath.log(z)
            return complex(l.real * LOG10E, l.imag * LOG10E)
        ls, le = log10(s0), log10(s1)
        div = (num - 1) if endpoint else num
        step = (le - ls) / div if div else 0j
        ln10 = math.log(10.0)
        def pow10(y):
            # numpy's complex power: a real integer exponent below 100 is
            # repeated multiplication (exact for 10**n), anything else
            # exp(y * log(10))
            if y.imag == 0 and y.real == int(y.real) and -100 < y.real < 100:
                n = int(y.real)
                return complex(10.0 ** n if n >= 0 else 1.0 / 10.0 ** (-n), 0.0)
            return cmath.exp(complex(y.real * ln10, y.imag * ln10))
        vals = []
        for k in range(num):
            y = le if (endpoint and k == num - 1 and num > 1) else k * step + ls
            vals.append(pow10(y))
        vals[0] = s0
        if num > 1 and endpoint:
            vals[-1] = s1
        return [v * sign for v in vals]
    def _geomspace(start, stop, num=50, endpoint=True, dtype=None, axis=0):
        seq = lambda x: hasattr(x, 'shape') or isinstance(x, (list, tuple))
        if seq(start) or seq(stop):
            # array endpoints: one column per pair, numpy's (num, n) result
            if axis not in (0, -2):
                raise NotImplementedError("geomspace(): only axis=0 is supported for array endpoints")
            st = list(_flatA(start)) if seq(start) else None
            sp = list(_flatA(stop)) if seq(stop) else None
            n = len(st) if st is not None else len(sp)
            if st is not None and sp is not None and len(st) != len(sp):
                raise ValueError("start and stop could not be broadcast together")
            st = st if st is not None else [start] * n
            sp = sp if sp is not None else [stop] * n
            cols = [_geomspace(st[j], sp[j], num, endpoint, dtype) for j in range(n)]
            cplx = any(int(c.dtype) == int(_unp.complex) for c in cols)
            rows = [[cols[j][i] for j in range(n)] for i in range(num)]
            dt = _unp.complex if cplx else (dtype if dtype is not None else _unp.float)
            return _N().array(rows, dtype=dt) if num else _N().zeros((0, n))
        if isinstance(start, complex) or isinstance(stop, complex) or dtype in (complex, _unp.complex):
            if dtype is not None and dtype not in (complex, _unp.complex):
                raise TypeError("cannot convert complex values to a real dtype")
            r = _geomspace_c(start, stop, num, endpoint)
            return _N().array(r, dtype=_unp.complex) if r else _N().zeros(0, dtype=_unp.complex)
        start, stop = float(start), float(stop)
        if start == 0 or stop == 0:
            raise ValueError("Geometric sequence cannot include zero")
        out_sign = 1.0 if start > 0 else -1.0
        start = start / out_sign
        stop = stop / out_sign
        if num <= 1:
            # numpy: [start] for one point (endpoint or not), [] for none
            r = _N().array([start * out_sign]) if num == 1 else _N().zeros(0)
            return _N().array(r, dtype=dtype) if dtype is not None else r
        result = _N().logspace(math.log10(start), math.log10(stop) if stop > 0 else _NAN,
                               num=num, endpoint=endpoint, base=10.0)
        if num > 0:
            result[0] = start
            if num > 1 and endpoint:
                result[-1] = stop
        result = result * out_sign
        return _N().array(result, dtype=dtype) if dtype is not None else result
    def _nancum(name, base, fill):
        def f(a, axis=None, dtype=None, out=None):
            if out is not None:
                raise NotImplementedError("%s(): out= is not supported" % name)
            x = _A(a)
            if not _isint(x) and not _isboolarr(x):
                x = _N().where(x != x, fill, x)
            r = base(x, axis=axis)
            return _N().array(r, dtype=dtype) if dtype is not None else r
        return f
    def _nanpq(name, fn, scale):
        def one(v, q):
            g = v[v == v] if not _isint(v) else v
            if len(g) == 0:
                return _NAN
            return fn(g, q)
        def f(a, q, axis=None, out=None, overwrite_input=False, method='linear', keepdims=False, **kw):
            if out is not None or method != 'linear' or keepdims or kw:
                raise NotImplementedError("%s(): only method='linear', without out=, keepdims= or weights=, is supported" % name)
            x = _A(a) * 1.0
            qarr = hasattr(q, 'shape') or isinstance(q, (list, tuple))
            if axis is None:
                v = _flat(x)
                if not qarr:
                    return one(v, q)
                return _N().array([one(v, t) for t in _flatA(q)])
            if len(x.shape) == 1:
                return f(a, q, None)
            ax = _ax(axis, len(x.shape))
            slices = [x[:, j] for j in range(x.shape[1])] if ax == 0 else [x[i, :] for i in range(x.shape[0])]
            if not qarr:
                return _N().array([one(s, q) for s in slices])
            return _N().array([[one(s, t) for s in slices] for t in _flatA(q)])
        return f
    def _histogram_bin_edges(a, bins=10, range=None, weights=None):
        return _histogram(a, bins, range)[1]
    def _histogram2d(x, y, bins=10, range=None, density=None, weights=None):
        xs, ys = _flatA(x), _flatA(y)
        # a complex coordinate is binned as numpy bins it: lexicographically,
        # between complex edges (histogram()'s rule, _chistogram)
        cx, cy = _iscplx(xs), _iscplx(ys)
        if cx or cy:
            # numpy stacks the two into one array: one complex makes both so
            xs = _N().array(xs, dtype=_unp.complex)
            ys = _N().array(ys, dtype=_unp.complex)
            cx = cy = True
        if len(xs) != len(ys):
            raise ValueError("x and y must have the same length")
        if isinstance(bins, (list, tuple)) and len(bins) == 2:
            bx, by = bins
        else:
            bx = by = bins
        rx, ry = (range[0], range[1]) if range is not None else (None, None)
        ex = list(_histogram(xs, bx, rx)[1])
        ey = list(_histogram(ys, by, ry)[1])
        def bin_of(v, e):
            n = len(e) - 1
            if v != v or v < e[0] or v > e[-1]:
                return -1
            if v == e[-1]:
                return n - 1
            L, R = 0, n
            while R - L > 1:
                m = (L + R) // 2
                if v >= e[m]:
                    L = m
                else:
                    R = m
            return L
        nx, ny = len(ex) - 1, len(ey) - 1
        H = [[0.0] * ny for _ in _range(nx)]
        w = list(_flatA(weights)) if weights is not None else None
        for k in _range(len(xs)):
            i = _cbin(xs[k], ex) if cx else bin_of(float(xs[k]), ex)
            j = _cbin(ys[k], ey) if cy else bin_of(float(ys[k]), ey)
            if i >= 0 and j >= 0:
                H[i][j] += 1.0 if w is None else float(w[k])
        if density:
            tot = sum(sum(r) for r in H)
            H = [[H[i][j] / tot / ((ex[i + 1] - ex[i]) * (ey[j + 1] - ey[j])) for j in _range(ny)] for i in _range(nx)]
        return _N().array(H), _N().array(ex), _N().array(ey)
    _SHIMS.update({
        'i0': _i0, 'kaiser': _kaiser,
        'bartlett': _window('bartlett', _bartlett1), 'blackman': _window('blackman', _blackman1),
        'hamming': _window('hamming', _hamming1), 'hanning': _window('hanning', _hanning1),
        'base_repr': _base_repr, 'binary_repr': _binary_repr, 'geomspace': _geomspace,
        'nancumsum': _nancum('nancumsum', lambda x, axis: _N().cumsum(x, axis=axis), 0.0),
        'nancumprod': _nancum('nancumprod', lambda x, axis: _N().cumprod(x, axis=axis), 1.0),
        'nanpercentile': _nanpq('nanpercentile', lambda v, q: _N().percentile(v, q), 100.0),
        'nanquantile': _nanpq('nanquantile', lambda v, q: _N().quantile(v, q), 1.0),
        'histogram_bin_edges': _histogram_bin_edges, 'histogram2d': _histogram2d,
    })

    # ---- numpy names, group 2d (28 Nov 2026): index tricks, pad, poly1d, fft
    def _slice_range(s):
        # a slice of numbers as numpy's index tricks read it: an imaginary step
        # is a count of points, endpoint included (linspace); a real one a step
        start = 0 if s.start is None else s.start
        step = 1 if s.step is None else s.step
        if isinstance(step, complex):
            return _N().linspace(float(start), float(s.stop), int(abs(step)))
        if all(isinstance(v, int) for v in (start, s.stop, step)):
            return _iarr(list(range(start, s.stop, step)))
        return _N().arange(float(start), float(s.stop), float(step))
    def _rpart(k):
        if isinstance(k, slice):
            return _slice_range(k)
        if isinstance(k, str):
            raise NotImplementedError("r_/c_: string directives are not supported here")
        if isinstance(k, int) and not isinstance(k, bool):
            return _iarr([k])               # an int stays an int, as in numpy
        return _A(k)
    class _RClass:
        def __getitem__(self, key):
            items = key if isinstance(key, tuple) else (key,)
            parts = [_rpart(k) for k in items]
            if len(parts) == 1:
                return parts[0]
            return _N().concatenate(parts)
    class _CClass:
        def __getitem__(self, key):
            items = key if isinstance(key, tuple) else (key,)
            cols = []
            for k in items:
                p = _rpart(k)
                cols.append(p.reshape((len(p), 1)) if len(p.shape) == 1 else p)
            return _N().concatenate(cols, axis=1) if len(cols) > 1 else cols[0]
    class _MGrid:
        def __init__(self, sparse):
            self.sparse = sparse
        def __getitem__(self, key):
            if not isinstance(key, tuple):
                return _slice_range(key)
            if len(key) == 1:
                one = _slice_range(key[0])
                return (one,) if self.sparse else one.reshape((1, len(one)))
            if len(key) == 2 and self.sparse:
                a, b = _slice_range(key[0]), _slice_range(key[1])
                return (a.reshape((len(a), 1)), b.reshape((1, len(b))))
            _rank3('mgrid')
    class _IndexExpression:
        def __init__(self, maketuple):
            self.maketuple = maketuple
        def __getitem__(self, item):
            if self.maketuple and not isinstance(item, tuple):
                return (item,)
            return item
    def _isnum(p):
        return isinstance(p, (int, float, complex)) or (hasattr(p, 'shape') and len(p.shape) == 0)
    def _nested(x):
        # (shape, flat values) of a number, an array or nested lists; a ragged
        # nesting is refused, as numpy's array() refuses it
        if hasattr(x, 'shape'):
            return tuple(x.shape), list(_flatA(x))
        if not isinstance(x, (list, tuple)):
            return (), [x]
        parts = [_nested(e) for e in x]
        if parts and any(q[0] != parts[0][0] for q in parts):
            raise ValueError("setting an array element with a sequence. The requested array has an inhomogeneous shape")
        inner = parts[0][0] if parts else ()
        return (len(x),) + inner, [v for q in parts for v in q[1]]
    def _as_pairs(x, nd, as_index=False, integral=False):
        # numpy's _as_pairs: x broadcast to one (before, after) pair per axis
        if x is None:
            if integral:
                raise TypeError("`pad_width` must be of integral type.")
            return [(None, None)] * nd
        shape, vals = _nested(x)
        if integral and (any(not isinstance(v, int) for v in vals) or
                         (hasattr(x, 'shape') and not (_isint(x) or _isboolarr(x)))):
            # numpy: np.asarray(pad_width).dtype.kind must be 'i'
            raise TypeError("`pad_width` must be of integral type.")
        if as_index:
            for v in vals:
                if not isinstance(v, (int, float)):
                    raise TypeError("`pad_width` must be of integral type.")
            vals = [int(round(v)) for v in vals]
        if len(shape) < 3:
            if len(vals) == 1:
                if as_index and vals[0] < 0:
                    raise ValueError("index can't contain negative values")
                return [(vals[0], vals[0])] * nd
            if len(vals) == 2 and shape != (2, 1):
                if as_index and (vals[0] < 0 or vals[1] < 0):
                    raise ValueError("index can't contain negative values")
                return [(vals[0], vals[1])] * nd
        if as_index and vals and min(vals) < 0:
            raise ValueError("index can't contain negative values")
        # np.broadcast_to(x, (nd, 2))
        ok = len(shape) <= 2 and (len(shape) < 1 or shape[-1] in (1, 2)) and              (len(shape) < 2 or shape[0] in (1, nd))
        if not ok:
            raise ValueError("operands could not be broadcast together with remapped shapes [original->remapped]: %s  and requested shape (%d,2)" % (shape, nd))
        if len(shape) == 1:
            # shape (1,) was a single value above; (2,) a pair
            return [(vals[0], vals[-1])] * nd
        r, c = shape
        rows = [vals[i * c:(i + 1) * c] for i in range(r)]
        return [(rows[i if r > 1 else 0][0], rows[i if r > 1 else 0][-1]) for i in range(nd)]
    _PAD_KWARGS = {
        'empty': (), 'edge': (), 'wrap': (),
        'constant': ('constant_values',), 'linear_ramp': ('end_values',),
        'maximum': ('stat_length',), 'mean': ('stat_length',),
        'median': ('stat_length',), 'minimum': ('stat_length',),
        'reflect': ('reflect_type',), 'symmetric': ('reflect_type',),
    }
    def _pad_reflect(v, before, after, include_edge, method):
        # numpy's _set_reflect_both, on one row: the pad is filled a chunk at a
        # time, each chunk the mirror image of what is already there, so a pad
        # longer than the row reflects the reflection. reflect_type='odd'
        # mirrors through the edge value (2*edge - x) instead of copying.
        if method not in ('even', 'odd'):
            raise ValueError("reflect_type must be 'even' or 'odd'")
        n = len(v)
        if n == 1:
            return [v[0]] * before + v + [v[0]] * after   # numpy's legacy rule
        p = [None] * before + list(v) + [None] * after
        total = len(p)
        lp, rp = before, after
        odd = method == 'odd'
        while lp > 0 or rp > 0:
            old = total - rp - lp
            if include_edge:
                old = old // n * n
                off = 1
            else:
                old = (old - 1) // (n - 1) * (n - 1) + 1
                off = 0
                old -= 1
            if lp > 0:
                cl = min(old, lp)
                stop = lp - off
                chunk = [p[k] for k in range(stop + cl, stop, -1)]
                if odd:
                    e = p[lp]
                    chunk = [2 * e - x for x in chunk]
                for k in range(cl):
                    p[lp - cl + k] = chunk[k]
                lp -= cl
            if rp > 0:
                cl = min(old, rp)
                start = total - rp + off - 2
                chunk = [p[k] for k in range(start, start - cl, -1)]
                if odd:
                    e = p[total - rp - 1]
                    chunk = [2 * e - x for x in chunk]
                for k in range(cl):
                    p[total - rp + k] = chunk[k]
                rp -= cl
        return p
    def _pad1(v, before, after, mode, kw):
        # kw holds this axis's (before, after) pair for each value keyword
        n = len(v)
        if mode == 'constant':
            cv = kw.get('constant_values', (0, 0))
            return [cv[0]] * before + v + [cv[1]] * after
        if n == 0:
            if before or after:
                raise ValueError("can't extend empty axis 0 using modes other than 'constant' or 'empty'")
            return v
        if mode == 'edge':
            return [v[0]] * before + v + [v[-1]] * after
        if mode == 'wrap':
            return [v[i % n] for i in range(-before, n + after)]
        if mode in ('reflect', 'symmetric'):
            return _pad_reflect(v, before, after, mode == 'symmetric',
                                kw.get('reflect_type', 'even'))
        if mode == 'linear_ramp':
            ev = kw.get('end_values', (0, 0))
            rz = kw.get('_rz', (False, False))
            def ramp(start, stop, num, zero):
                # numpy's linspace: k*step + start, floored for an integer
                # array (numpy 2 rounds an integer linspace toward -inf). It
                # runs over the whole edge of the axis at once, and when any
                # step along that edge is zero it computes k/num*delta + start
                # instead (gh-5437) -- a different rounding, so the flag is
                # worked out for the whole edge by _pad
                delta = stop - start
                if zero:
                    r = [(k / num) * delta + start for k in range(num)]
                else:
                    step = delta / num
                    r = [k * step + start for k in range(num)]
                return [math.floor(x) for x in r] if kw.get('_int') else r
            left = ramp(ev[0], v[0], before, rz[0]) if before else []
            right = ramp(ev[1], v[-1], after, rz[1])[::-1] if after else []
            return left + v + right
        if mode in ('maximum', 'minimum', 'mean', 'median'):
            sl = kw.get('stat_length', None)
            sp = sl if sl is not None else (n, n)
            def stat(xs):
                if mode == 'maximum':
                    return max(xs)
                if mode == 'minimum':
                    return min(xs)
                if mode == 'mean':
                    r = sum(xs) / len(xs)
                else:
                    r = float(_N().median(_N().array(xs)))
                # numpy rounds a mean or median for an integer array (half to
                # even, as round() does) rather than truncating it
                return round(r) if kw.get('_int') else r
            def stat0(xs):
                # numpy: a stat_length of 0 gives nothing to take the
                # statistic of -- refused for maximum/minimum, nan otherwise
                if xs:
                    return stat(xs)
                if mode in ('maximum', 'minimum'):
                    raise ValueError("stat_length of 0 yields no value for padding")
                return _NAN
            lo = stat0(v[:min(n, sp[0])]) if before else None
            hi = stat0(v[n - min(n, sp[1]):] if sp[1] else []) if after else None
            return [lo] * before + v + [hi] * after
        raise NotImplementedError("pad(): mode '%s' is not supported" % mode)
    def _pad(array, pad_width, mode='constant', **kw):
        a = _A(array)
        nd = len(a.shape)
        # numpy's order: pad_width first, then the mode and its keywords
        widths = _as_pairs(pad_width, nd, as_index=True, integral=True)
        if callable(mode):
            raise NotImplementedError("pad(): a function as the mode is not supported")
        if not isinstance(mode, str) or mode not in _PAD_KWARGS:
            raise ValueError("mode '%s' is not supported" % (mode,))
        extra = [k for k in kw if k not in _PAD_KWARGS[mode]]
        if extra:
            raise ValueError("unsupported keyword arguments for mode '%s': {%s}" % (mode, ", ".join(repr(k) for k in extra)))
        if mode == 'empty':
            # numpy leaves the pad undefined; zeros are one choice of it
            mode, kw = 'constant', {}
        # each value keyword as one (before, after) pair per axis
        axkw = [{} for _ in range(nd)]
        for key in ('constant_values', 'end_values', 'stat_length'):
            if kw.get(key) is not None:
                for ax, p in enumerate(_as_pairs(kw[key], nd, as_index=(key == 'stat_length'))):
                    axkw[ax][key] = p
        if mode in ('maximum', 'minimum'):
            # numpy checks this on every axis, padded or not
            for ax in range(nd):
                sl = axkw[ax].get('stat_length')
                if sl is not None and a.shape[ax] and (sl[0] == 0 or sl[1] == 0):
                    raise ValueError("stat_length of 0 yields no value for padding")
        if _isint(a) or _isboolarr(a):
            for d in axkw:
                d['_int'] = True
        if 'reflect_type' in kw:
            for d in axkw:
                d['reflect_type'] = kw['reflect_type']
        def cast(vals):
            if _isint(a) or _isboolarr(a):
                return [int(x) for x in vals]
            return vals
        def ramp_zero(ax, lefts, rights):
            # numpy's any_step_zero, over one axis's whole edge on each side
            if mode != 'linear_ramp':
                return
            ev = axkw[ax].get('end_values', (0, 0))
            axkw[ax]['_rz'] = (any(x == ev[0] for x in lefts), any(x == ev[1] for x in rights))
        if nd == 1:
            if _s_size(a):
                ramp_zero(0, [a[0]], [a[-1]])
            r = _pad1(list(a), widths[0][0], widths[0][1], mode, axkw[0])
            return _N().array(cast(r), dtype=a.dtype) if r else _N().zeros(0, dtype=a.dtype)
        rows = [list(a[i, :]) for i in range(a.shape[0])]
        # axis 0 first (columns, over the original rows), then axis 1 over every row
        ncol = len(rows[0]) if rows else 0
        cols = [[rows[i][j] for i in range(len(rows))] for j in range(ncol)]
        if cols and cols[0]:
            ramp_zero(0, [c[0] for c in cols], [c[-1] for c in cols])
        cols = [_pad1(c, widths[0][0], widths[0][1], mode, axkw[0]) for c in cols]
        nrow = len(cols[0]) if cols else 0
        rows = [[cols[j][i] for j in range(ncol)] for i in range(nrow)]
        if rows and rows[0]:
            ramp_zero(1, [r[0] for r in rows], [r[-1] for r in rows])
        rows = [cast(_pad1(r, widths[1][0], widths[1][1], mode, axkw[1])) for r in rows]
        return _N().array(rows, dtype=a.dtype)
    class _poly1d:
        # numpy's poly1d: coefficients highest power first, leading zeros trimmed
        def __init__(self, c_or_r, r=False, variable=None):
            if isinstance(c_or_r, _poly1d):
                self._c = c_or_r._c
                self._var = c_or_r._var if variable is None else variable
                return
            if r:
                c = list(_N().poly(c_or_r))
            else:
                c = list(_flatA(c_or_r)) if (hasattr(c_or_r, 'shape') or isinstance(c_or_r, (list, tuple))) else [c_or_r]
            k = 0
            while k < len(c) - 1 and c[k] == 0:
                k += 1
            c = c[k:] if c else [0.0]
            self._c = _N().array(c)
            self._var = 'x' if variable is None else variable
        @property
        def coeffs(self):
            return self._c
        c = coef = coefficients = coeffs
        @property
        def order(self):
            return len(self._c) - 1
        o = order
        @property
        def roots(self):
            return _N().roots(self._c)
        r = roots
        @property
        def variable(self):
            return self._var
        def __len__(self):
            return self.order
        def __call__(self, val):
            if isinstance(val, _poly1d):
                res = _poly1d([0.0])
                for co in self._c:
                    res = res * val + co
                return res
            return _N().polyval(self._c, val)
        def __getitem__(self, k):
            if k > self.order or k < 0:
                return 0
            return self._c[self.order - k]
        def __neg__(self):
            return _poly1d(-self._c)
        def __pos__(self):
            return self
        def _other(self, o):
            return o._c if isinstance(o, _poly1d) else _A(o)
        def __add__(self, o):
            return _poly1d(_N().polyadd(self._c, self._other(o)))
        __radd__ = __add__
        def __sub__(self, o):
            return _poly1d(_N().polysub(self._c, self._other(o)))
        def __rsub__(self, o):
            return _poly1d(_N().polysub(self._other(o), self._c))
        def __mul__(self, o):
            if not isinstance(o, _poly1d) and not hasattr(o, 'shape') and not isinstance(o, (list, tuple)):
                return _poly1d(self._c * o)
            return _poly1d(_N().polymul(self._c, self._other(o)))
        __rmul__ = __mul__
        def __truediv__(self, o):
            if not isinstance(o, _poly1d) and not hasattr(o, 'shape') and not isinstance(o, (list, tuple)):
                return _poly1d(self._c / o)
            q, r = _N().polydiv(self._c, self._other(o))
            return _poly1d(q), _poly1d(r)
        def __pow__(self, n):
            if not isinstance(n, int) or n < 0:
                raise ValueError("Power to non-negative integers only.")
            res = _poly1d([1.0])
            for _ in range(n):
                res = res * self
            return res
        def __eq__(self, o):
            if not isinstance(o, _poly1d):
                return False
            return self._c.shape == o._c.shape and bool(_N().all(self._c == o._c))
        def __ne__(self, o):
            return not self.__eq__(o)
        def deriv(self, m=1):
            return _poly1d(_N().polyder(self._c, m))
        def integ(self, m=1, k=0):
            return _poly1d(_N().polyint(self._c, m, k))
        def __repr__(self):
            vals = repr(self._c)
            inner = vals[vals.index('[') + 1:vals.index(']')] if '[' in vals else vals
            return "poly1d([%s])" % inner
        __str__ = __repr__
    def _rfft2(a, s=None, axes=(-2, -1), norm=None, out=None):
        if norm is not None or out is not None or tuple(axes) != (-2, -1):
            raise NotImplementedError("rfft2(): only the last two axes, without norm= or out=, are supported")
        x = _A(a)
        if len(x.shape) != 2:
            raise ValueError("rfft2(): the input must be 2-D here")
        r, c = (x.shape if s is None else tuple(s))
        rows = [_N().fft.rfft(x[i, :], c) for i in range(min(r, x.shape[0]))]
        while len(rows) < r:
            rows.append(_N().zeros(c // 2 + 1, dtype=_unp.complex))
        m = c // 2 + 1
        cols = [_N().fft.fft(_N().array([rows[i][j] for i in range(r)])) for j in range(m)]
        return _N().array([[cols[j][i] for j in range(m)] for i in range(r)])
    def _irfft2(a, s=None, axes=(-2, -1), norm=None, out=None):
        if norm is not None or out is not None or tuple(axes) != (-2, -1):
            raise NotImplementedError("irfft2(): only the last two axes, without norm= or out=, are supported")
        x = _A(a)
        if len(x.shape) != 2:
            raise ValueError("irfft2(): the input must be 2-D here")
        r = x.shape[0] if s is None else s[0]
        c = 2 * (x.shape[1] - 1) if s is None else s[1]
        m = x.shape[1]
        cols = [_N().fft.ifft(_N().array([x[i, j] for i in range(x.shape[0])]), r) for j in range(m)]
        rows = [_N().fft.irfft(_N().array([cols[j][i] for j in range(m)]), c) for i in range(r)]
        return _N().array([list(row) for row in rows])
    def _hfft(a, n=None, axis=-1, norm=None, out=None):
        if norm is not None or out is not None:
            raise NotImplementedError("hfft(): norm= and out= are not supported")
        # along `axis`, as every other transform here (it was always the
        # first axis's length and the last axis's transform: a 2-D array came
        # back the wrong shape)
        x = _A(a) * (1 + 0j) if not _iscplx(_A(a)) else _A(a)
        m = 2 * (x.shape[axis] - 1) if n is None else n
        return _N().fft.irfft(_N().conj(x), m, axis) * m
    def _ihfft(a, n=None, axis=-1, norm=None, out=None):
        if norm is not None or out is not None:
            raise NotImplementedError("ihfft(): norm= and out= are not supported")
        x = _A(a)
        m = x.shape[axis] if n is None else n
        return _N().conj(_N().fft.rfft(x, m, axis)) / m
    _SHIMS.update({'pad': _pad, 'poly1d': _poly1d})
    _CONST_SHIMS.update({
        'r_': _RClass(), 'c_': _CClass(), 'mgrid': _MGrid(False), 'ogrid': _MGrid(True),
        's_': _IndexExpression(False), 'index_exp': _IndexExpression(True),
    })
    _FFT_SHIMS.update({'rfft2': _rfft2, 'irfft2': _irfft2, 'hfft': _hfft, 'ihfft': _ihfft})

    _CONST_SHIMS.update({
        'True_': True, 'False_': False, 'bool_': _unp.bool,
        'double': _unp.float, 'cdouble': _unp.complex,
        'int_': _unp.int32, 'intp': _unp.int32,     # int is int32 here (see _DTYPE_OF)
    })
    def _np_delete(arr, obj, axis=None):
        # numpy's delete: an int, a slice, a sequence of ints or a Boolean mask
        # along the axis (the flattened array for axis=None). ulab's took
        # neither a slice nor a mask (the full replay, 29 Nov 2026).
        a = _A(arr)
        if axis is None:
            a = _flat(a)
            ax = 0
        else:
            ax = _ax(axis, len(a.shape))
        n = a.shape[ax]
        drop = set()
        if isinstance(obj, slice):
            drop = set(range(*obj.indices(n)))
        else:
            if isinstance(obj, bool):
                raise ValueError("boolean array argument obj to delete must be one dimensional and match the axis length of %d" % n)
            if isinstance(obj, int):
                idx = [obj]
            else:
                if hasattr(obj, 'shape') and not (_isint(obj) or _isboolarr(obj)):
                    raise IndexError("arrays used as indices must be of integer (or boolean) type")
                o = obj if hasattr(obj, 'shape') else (_iarr([]) if isinstance(obj, (list, tuple)) and not obj else _A(obj))
                if _isboolarr(o):
                    if len(o.shape) != 1 or len(o) != n:
                        raise ValueError("boolean array argument obj to delete must be one dimensional and match the axis length of %d" % n)
                    idx = [i for i in range(n) if o[i]]
                else:
                    if _s_size(o) and not _isint(o):
                        raise IndexError("arrays used as indices must be of integer (or boolean) type")
                    idx = [int(v) for v in _flat(o)] if _s_size(o) else []
            for k in idx:
                if not -n <= k < n:
                    raise IndexError("index %d is out of bounds for axis %d with size %d" % (k, ax, n))
                drop.add(k % n)
        keep = [i for i in range(n) if i not in drop]
        if len(a.shape) == 1:
            return a[_iarr(keep)] if keep else a[0:0]
        if not keep:
            return a[0:0, :] if ax == 0 else a[:, 0:0]
        ki = _iarr(keep)
        return a[ki, :] if ax == 0 else a[:, ki]
    def _np_bincount(x, weights=None, minlength=0):
        # numpy's bincount: non-negative integers in, int counts (or float
        # sums of the weights, accumulated in index order) out. ulab's cast
        # only its narrow types, so an int32 array -- every int list since 28
        # Nov 2026 -- raised.
        if isinstance(x, (int, float, bool)):
            raise ValueError("object of too small depth for desired array")
        if isinstance(x, (list, tuple)) and any(isinstance(v, str) for v in _nested(x)[1]):
            raise TypeError("Cannot cast array data from dtype('<U1') to dtype('int64') according to the rule 'safe'")
        xa = _A(x)
        if len(xa.shape) != 1:
            raise ValueError("object too deep for desired array")
        if _s_size(xa) and not (_isint(xa) or _isboolarr(xa)):
            raise TypeError("Cannot cast array data from dtype('float64') to dtype('int64') according to the rule 'safe'")
        if minlength is None or minlength < 0:
            raise ValueError("'minlength' must not be negative")
        vals = [int(v) for v in xa]
        for v in vals:
            if v < 0:
                raise ValueError("'list' argument must have no negative elements")
        n = max((max(vals) + 1) if vals else 0, minlength)
        if weights is None:
            counts = [0] * n
            for v in vals:
                counts[v] += 1
            return _N().array(counts, dtype=_unp.int32)
        w = _A(weights)
        if _s_size(w) != len(vals):
            raise ValueError("The weights and list don't have the same length.")
        wf = [float(t) for t in _flat(w)]
        sums = [0.0] * n
        for v, t in zip(vals, wf):
            sums[v] += t
        return _N().array(sums, dtype=_unp.float)
    _ulab_sum = None
    _ulab_mean = None
    _ulab_argmax = None
    _ulab_argmin = None
    def _allany(name, fn, fill):
        def f(a, axis=None, out=None, keepdims=False, where=None):
            if out is not None:
                raise NotImplementedError("%s(): out= is not supported" % name)
            x = _A(a) if not hasattr(a, 'shape') else a
            if where is not None and where is not True:
                m = _A(where) if not hasattr(where, 'shape') else where
                x = _N().where(m, x, fill)
            return _red(fn, x, axis, keepdims)
        return f
    def _red_prep(a, dtype, where, fill):
        x = _A(a) if not hasattr(a, 'shape') else a
        if dtype is not None:
            x = _N().array(x, dtype=dtype)
        if where is not None and where is not True:
            x = _N().where(_A(where) if not hasattr(where, 'shape') else where, x, fill)
        return x
    def _np_sum(a, axis=None, dtype=None, out=None, keepdims=False, initial=None, where=None):
        # numpy's dtype=, initial= and where= over the engine's sum (which
        # has numpy's order, ulab item 55): where= keeps the masked elements
        # at the identity 0, initial= is the starting value
        if out is not None:
            raise NotImplementedError("sum(): out= is not supported")
        x = _red_prep(a, dtype, where, 0j if _iscplx(_A(a)) else 0)
        r = _red(_ulab_sum, x, axis, keepdims)
        if initial is not None:
            # numpy starts the reduction from initial: initial + P, P the
            # pairwise sum. The engine's sum is 0.0 + P, which differs from P
            # only when P is -0.0 -- an empty or all-negative-zero input
            if not hasattr(r, 'shape') and isinstance(r, float) and r == 0.0:
                z = _flatc(x) if hasattr(x, 'shape') else []
                if all(z[i] == 0 and math.copysign(1.0, float(z[i])) < 0 for i in range(len(z))):
                    r = -0.0
            r = r + initial
        return r
    def _np_mean(a, axis=None, dtype=None, out=None, keepdims=False, where=None):
        if out is not None:
            raise NotImplementedError("mean(): out= is not supported")
        if where is None or where is True:
            x = _red_prep(a, dtype, None, 0)
            return _red(_ulab_mean, x, axis, keepdims)
        # numpy: the sum over the selected elements, over their count
        x = _red_prep(a, dtype, where, 0.0)
        m = _A(where) if not hasattr(where, 'shape') else where
        m = _N().array(m, dtype=_unp.bool) if not _isboolarr(m) else m
        mx = _N().where(m, 1, 0) if m.shape == x.shape else _N().where(m, _N().ones(x.shape, dtype=_unp.int32), 0)
        return _count_div(_red(_ulab_sum, x, axis, keepdims), _red(_ulab_sum, mx, axis, keepdims))
    def _argred(name, fn):
        def f(a, axis=None, out=None, keepdims=False):
            x = _A(a) if not hasattr(a, 'shape') else a
            if keepdims and axis is None:
                r = _N().array([fn(x)], dtype=_unp.int32).reshape(tuple(1 for _ in x.shape))
            elif axis is None:
                r = fn(x)
            else:
                r = fn(x, axis=axis, keepdims=keepdims) if keepdims else fn(x, axis=axis)
            if out is not None:
                # numpy writes the result into out and returns out
                if not hasattr(out, 'shape'):
                    raise TypeError("output must be an array")
                rs = tuple(r.shape) if hasattr(r, 'shape') else ()
                if tuple(out.shape) != rs and not (rs == () and _s_size(out) == 1):
                    raise ValueError("output array does not match result of np.%s." % name)
                _copyto(out, r if hasattr(r, 'shape') else _N().array([r]), casting='unsafe')
                return out
            return r
        return f
    _ulab_loadtxt = None
    def _np_loadtxt(fname, *args, **kw):
        # numpy's argument checks, then ulab's reader; ndmin= (which ulab's
        # has not) applied to the result as numpy applies it
        ndmin = kw.pop('ndmin', 0)
        if ndmin not in (0, 1, 2):
            raise ValueError("Illegal value of ndmin keyword: %s" % (ndmin,))
        for key in ('skiprows', 'max_rows'):
            v = kw.get(key)
            if v is not None and isinstance(v, int) and v < 0:
                raise ValueError("argument must be nonnegative")
        uc = kw.get('usecols')
        if uc is not None:
            for v in (uc if isinstance(uc, (list, tuple)) else [uc]):
                if not isinstance(v, int) or isinstance(v, bool):
                    raise TypeError("usecols must be an int or a sequence of ints but it contains at "
                                    "least one element of type '%s'" % type(v).__name__)
        r = _ulab_loadtxt(fname, *args, **kw)
        if not hasattr(r, 'shape'):
            return r
        # numpy's _ensure_ndmin_ndarray: squeeze a size-1 dimension away when
        # there are more dimensions than ndmin asks for -- one column read is
        # (n,), not (n, 1) as ulab's reader left it -- then lift to ndmin, a
        # 1-D result to a COLUMN for ndmin=2 (atleast_2d(...).T). A single
        # value stays (1,): there are no 0-d arrays here.
        if len(r.shape) > ndmin:
            sh = [d for d in r.shape if d != 1]
            if len(sh) < len(r.shape):
                r = r.reshape(tuple(sh) if sh else (1,))
        if len(r.shape) < ndmin:
            r = r.reshape((len(r), 1)) if ndmin == 2 and len(r.shape) == 1 else r.reshape((1,) * (ndmin - len(r.shape)) + tuple(r.shape))
        return r
    _ulab_interp = None
    _ulab_convolve = None
    def _interp(x, xp, fp, left=None, right=None, period=None):
        scalar = not hasattr(x, 'shape') and not isinstance(x, (list, tuple))
        _xp = xp if hasattr(xp, 'shape') else _A(xp) if isinstance(xp, (list, tuple)) and xp else None
        _fp = fp if hasattr(fp, 'shape') else _A(fp) if isinstance(fp, (list, tuple)) and fp else None
        if (_s_size(_xp) if _xp is not None else 0) != (_s_size(_fp) if _fp is not None else 0):
            raise ValueError("fp and xp are not of the same length.")
        if not scalar and _s_size(_A(x) if not hasattr(x, 'shape') else x) == 0:
            return _N().zeros(0)
        xa = _N().array(_A(x), dtype=_unp.float)
        xpa = _N().array(_A(xp), dtype=_unp.float)
        fpa = _A(fp)
        if period is not None:
            # numpy: everything modulo the period, xp sorted and padded with
            # one wrapped point at each end; left and right are ignored
            if period == 0:
                raise ValueError("period must be a non-zero value")
            if _s_size(xpa) != _s_size(fpa):
                raise ValueError("fp and xp are not of the same length")
            period = abs(period)
            left = right = None
            xa = xa % period
            xpa = xpa % period
            order = _N().argsort(xpa)
            xpa = xpa[order]
            fpa = fpa[order]
            xpa = _N().concatenate((xpa[-1:] - period, xpa, xpa[0:1] + period))
            fpa = _N().concatenate((fpa[-1:], fpa, fpa[0:1]))
        kw = {}
        if left is not None:
            kw['left'] = left
        if right is not None:
            kw['right'] = right
        r = _ulab_interp(xa, xpa, fpa, **kw)
        return r[0] if scalar else r
    def _listfirst(fn):
        def w(a, *args, **kw):
            if isinstance(a, (list, tuple, bool, int, float)):
                a = _A(a)
            return fn(a, *args, **kw)
        return w
    def _install_shims():
        # the method helpers and argsort's numpy default (a wrapper of ulab's own)
        _NumpyProxy._ndarray_item = staticmethod(_ndarray_item)
        _NumpyProxy._ndarray_fill = staticmethod(_ndarray_fill)
        _NumpyProxy.argsort = staticmethod(_argsort)
        _NumpyProxy.clip = staticmethod(_clip)
        global _ulab_interp
        _ulab_interp = _unp.interp
        _NumpyProxy.interp = staticmethod(_interp)
        _NumpyProxy.delete = staticmethod(_np_delete)
        global _ulab_convolve, _ulab_loadtxt
        _ulab_convolve = _unp.convolve
        _ulab_loadtxt = _unp.loadtxt
        _NumpyProxy.loadtxt = staticmethod(_np_loadtxt)
        _NumpyProxy.convolve = staticmethod(_np_convolve)
        _NumpyProxy.cross = staticmethod(_np_cross)
        _NumpyProxy.bincount = staticmethod(_np_bincount)
        _NumpyProxy.trace = staticmethod(_s_trace)
        _prev_dot = _NumpyProxy.dot
        def _dot2(a, b, out=None):
            if out is not None:
                raise NotImplementedError("dot(): out= is not supported")
            if not hasattr(a, 'shape') and not isinstance(a, (list, tuple)):
                return a * (_A(b) if isinstance(b, (list, tuple)) else b)
            if not hasattr(b, 'shape') and not isinstance(b, (list, tuple)):
                return (_A(a) if isinstance(a, (list, tuple)) else a) * b
            return _prev_dot(a, b)
        _NumpyProxy.dot = staticmethod(_dot2)
        # step 3b: numpy's signatures over ulab's own functions
        global _prev_linspace, _prev_logspace
        _prev_linspace = _dtwrap('linspace')
        _prev_logspace = _dtwrap('logspace')
        _NumpyProxy._ndarray_sort = staticmethod(_ndarray_sort)
        _NumpyProxy.sort = staticmethod(_np_sort)
        _NumpyProxy.median = staticmethod(_np_median)
        _NumpyProxy.std = staticmethod(_np_std)
        _NumpyProxy.diff = staticmethod(_np_diff)
        _NumpyProxy.flip = staticmethod(_np_flip)
        _NumpyProxy.diag = staticmethod(_np_diag)
        _NumpyProxy.size = staticmethod(_np_size)
        _NumpyProxy.roll = staticmethod(_np_roll)
        _NumpyProxy.linspace = staticmethod(_np_linspace)
        _NumpyProxy.logspace = staticmethod(_np_logspace)
        _NumpyProxy.meshgrid = staticmethod(_np_meshgrid)
        _NumpyProxy.isinf = staticmethod(_lists_ok(_NumpyProxy.isinf))
        _NumpyProxy.isfinite = staticmethod(_lists_ok(_NumpyProxy.isfinite))
        _NumpyProxy.conjugate = staticmethod(_lists_ok(_NumpyProxy.conj))
        _LinalgProxy.norm = staticmethod(_np_norm)
        # a nested list is an array to these, as to numpy: ulab's own took a
        # 1-D list and raised on np.max([[3, 6], [8, 1]]) (until 28 Nov 2026)
        for _name in ('max', 'min', 'argmax', 'argmin', 'sum', 'mean', 'abs', 'all', 'any'):
            # (all and any are ulab's own, reached through the module, not the class)
            _f = getattr(_NumpyProxy, _name) if _name in _NumpyProxy.__dict__ or hasattr(_NumpyProxy, _name) else getattr(_unp, _name)
            setattr(_NumpyProxy, _name, staticmethod(_listfirst(_f)))
        # numpy's keywords over them (the full replay, 29 Nov 2026)
        global _ulab_sum, _ulab_mean, _ulab_argmax, _ulab_argmin
        _ulab_sum, _ulab_mean = _NumpyProxy.sum, _NumpyProxy.mean
        _ulab_argmax, _ulab_argmin = _NumpyProxy.argmax, _NumpyProxy.argmin
        _NumpyProxy.sum = staticmethod(_np_sum)
        _NumpyProxy.all = staticmethod(_allany('all', _NumpyProxy.all, True))
        _NumpyProxy.any = staticmethod(_allany('any', _NumpyProxy.any, False))
        _NumpyProxy.mean = staticmethod(_np_mean)
        _NumpyProxy.argmax = staticmethod(_argred('argmax', _ulab_argmax))
        _NumpyProxy.argmin = staticmethod(_argred('argmin', _ulab_argmin))
        # numpy's types and refusals over ulab's own functions (the ufunc
        # sweep, 29 Nov 2026): these replace ulab's names
        for name, fn in (('bitwise_and', _bitwise('bitwise_and', lambda a, b: a & b)),
                         ('bitwise_or', _bitwise('bitwise_or', lambda a, b: a | b)),
                         ('bitwise_xor', _bitwise('bitwise_xor', lambda a, b: a ^ b)),
                         ('left_shift', _shift('left_shift', True)),
                         ('right_shift', _shift('right_shift', False)),
                         ('maximum', _maxmin('maximum', True)), ('minimum', _maxmin('minimum', False)),
                         ('arctan2', _arctan2), ('ceil', _rounder('ceil')), ('floor', _rounder('floor')),
                         ('reciprocal', _reciprocal), ('expm1', _expm1),
                         ('degrees', _uf1('degrees', _realonly('degrees', lambda a: _UF_PREV['degrees'](a)))),
                         ('radians', _uf1('radians', _realonly('radians', lambda a: _UF_PREV['radians'](a))))):
            # what the name was (the proxy's own or ulab's) takes what these leave
            _UF_PREV[name] = getattr(_NumpyProxy, name, None) or getattr(_unp, name, None)
            setattr(_NumpyProxy, name, staticmethod(fn))
        # only where neither the proxy class nor ulab has the name (rule 1)
        for name, fn in _SHIMS.items():
            if not hasattr(_NumpyProxy, name) and not hasattr(_unp, name):
                setattr(_NumpyProxy, name, fn if isinstance(fn, type) else staticmethod(fn))
        for name, v in _CONST_SHIMS.items():
            if not hasattr(_NumpyProxy, name) and not hasattr(_unp, name):
                setattr(_NumpyProxy, name, v)
        for name, fn in _FFT_SHIMS.items():
            if not hasattr(_FftProxy, name) and not hasattr(_unp.fft, name):
                setattr(_FftProxy, name, staticmethod(fn))
        for name, fn in _LINALG_SHIMS.items():
            if not hasattr(_LinalgProxy, name) and not hasattr(_unp.linalg, name):
                setattr(_LinalgProxy, name, staticmethod(fn))

    class _NumpyProxy:
        linalg = _LinalgProxy()
        fft    = _FftProxy()
        dot    = staticmethod(_dot)
        array  = staticmethod(_array)
        sum    = staticmethod(_sum)
        mean   = staticmethod(_mean)
        trace  = staticmethod(_trace)
        abs    = staticmethod(abs)            # ulab has no np.abs; builtin abs works
        # complex-array transcendentals (real arrays fall through to ulab)
        sqrt = staticmethod(_vec(_unp.sqrt, _csqrt))
        log  = staticmethod(_vec(_unp.log,  _clog))
        exp  = staticmethod(_vec(_unp.exp,  _cexp))   # was ulab's raw exp: a list holding a complex raised
        sin  = staticmethod(_vec(_unp.sin,  _csin))
        cos  = staticmethod(_vec(_unp.cos,  _ccos))
        tan  = staticmethod(_vec(_unp.tan,  _ctan))
        sinh = staticmethod(_vec(_unp.sinh, _csinh))
        cosh = staticmethod(_vec(_unp.cosh, _ccosh))
        tanh = staticmethod(_vec(_unp.tanh, _ctanh))
        angle  = staticmethod(_angle)         # arctan2(imag, real), vectorised
        ravel  = staticmethod(getattr(_unp, 'ravel', _ravel))
        # The inverse trig and hyperbolic functions, both of numpy's spellings
        # (acos and arccos are one function), as numpy: real input gives a
        # real result, nan outside the domain; complex input a complex one.
        # The complex values for a real argument outside the domain are
        # numpy's np.emath.arccos etc. (below). Until 26 Nov 2026 the arc-
        # spellings always returned complex, the others real, and arccosh/
        # arcsinh/arctanh did not exist.
        acos  = arccos  = staticmethod(_vec(_unp.acos,  _cacos))
        asin  = arcsin  = staticmethod(_vec(_unp.asin,  _casin))
        atan  = arctan  = staticmethod(_vec(_unp.atan,  _catan))
        acosh = arccosh = staticmethod(_vec(_unp.acosh, _cacosh))
        asinh = arcsinh = staticmethod(_vec(_unp.asinh, _casinh))
        atanh = arctanh = staticmethod(_vec(_unp.atanh, _catanh))
        # elementwise, complex branch only
        # (a complex array: log in C, then a real division, which is
        # component-wise for an array as for a scalar -- the same values)
        log10 = staticmethod(lambda a, *r, **k: _cmap('log', a) / _LN10 if (_iscplx(a) and hasattr(a, 'shape'))
                             else _cunary(_unp.log10, _clog10)(a, *r, **k))
        log2  = staticmethod(lambda a, *r, **k: _cmap('log', a) / _LN2 if (_iscplx(a) and hasattr(a, 'shape'))
                             else _cunary(_unp.log2, _clog2)(a, *r, **k))
        expm1 = staticmethod(_cunary(_unp.expm1, _cexpm1))
        sinc  = staticmethod(_cunary(_unp.sinc,  _csinc))
        isfinite = staticmethod(_cunary(_unp.isfinite, _cisfinite, True))
        isinf    = staticmethod(_cunary(_unp.isinf,    _cisinf,    True))
        # numpy's rounding (half to even, decimals, integer dtypes, scalars);
        # ulab's own around differs on all four, so it is not preferred here
        around   = staticmethod(_round)
        round    = staticmethod(_round)
        # ulab's concatenate refuses mixed dtypes and empty arrays; this one
        # promotes as numpy does and ends in ulab's for the joining itself
        concatenate = staticmethod(_concatenate)
        # absent from ulab (taken from it should it ever have them)
        unique       = staticmethod(getattr(_unp, 'unique', _unique))
        searchsorted = staticmethod(getattr(_unp, 'searchsorted', _searchsorted))
        logical_not  = staticmethod(getattr(_unp, 'logical_not', _logical_not))
        logical_and  = staticmethod(getattr(_unp, 'logical_and', _logical("logical_and", lambda p, q: p & q)))
        logical_or   = staticmethod(getattr(_unp, 'logical_or',  _logical("logical_or",  lambda p, q: p | q)))
        logical_xor  = staticmethod(getattr(_unp, 'logical_xor', _logical("logical_xor", lambda p, q: p != q)))
        # ranking and statistics -- lexicographic, as numpy orders complex
        max    = staticmethod(_crank(_unp.max,    lambda a: _cpick(a, False, False)))
        min    = staticmethod(_crank(_unp.min,    lambda a: _cpick(a, True,  False)))
        argmax = staticmethod(_crank(_unp.argmax, lambda a: _cpick(a, False, True)))
        argmin = staticmethod(_crank(_unp.argmin, lambda a: _cpick(a, True,  True)))
        sort   = staticmethod(_crank(_unp.sort,   lambda a: _array(_csorted(a))))
        median = staticmethod(_crank(_unp.median, _cmedian))
        std    = staticmethod(_crank(_unp.std,    _cstd))
        diff   = staticmethod(_crank(_unp.diff,   _cdiff))
        # elementwise comparisons
        equal     = staticmethod(_cbinary(_unp.equal,     lambda a, b: a == b, True))
        not_equal = staticmethod(_cbinary(_unp.not_equal, lambda a, b: a != b, True))
        maximum   = staticmethod(_cbinary(_unp.maximum,   _cmaxfn))
        minimum   = staticmethod(_cbinary(_unp.minimum,   _cminfn))
        polyval   = staticmethod(_cpolyval)
        # numpy's (lstsq on a scaled Vandermonde matrix), not ulab's normal equations
        polyfit   = staticmethod(_polyfit)
        real   = staticmethod(_real)
        imag   = staticmethod(_imag)
        power  = staticmethod(_power)
        take   = staticmethod(_take)
        where  = staticmethod(_where)
        roots  = staticmethod(_roots)
        conj   = staticmethod(getattr(_unp, 'conj', _conj))
        # numpy's names for ulab's two floating types
        float64    = getattr(_unp, 'float64', _unp.float)
        complex128 = getattr(_unp, 'complex128', _unp.complex)
        def __getattr__(self, k):
            if k in _DTYPE_FUNCS:
                return _dtwrap(k)                    # dtype=complex and friends
            return getattr(_unp, k)

    # numpy.emath, numpy's nine functions, on the proxy's own (which take
    # complex input), by the rule at _em_fix above
    class _EmathProxy:
        sqrt    = staticmethod(_em(_NumpyProxy.sqrt,    _em_lt0))
        log     = staticmethod(_em(_NumpyProxy.log,     _em_lt0))
        log10   = staticmethod(_em(_NumpyProxy.log10,   _em_lt0))
        log2    = staticmethod(_em(_NumpyProxy.log2,    _em_lt0))
        arccos  = staticmethod(_em(_NumpyProxy.arccos,  _em_gt1))
        arcsin  = staticmethod(_em(_NumpyProxy.arcsin,  _em_gt1))
        arctanh = staticmethod(_em(_NumpyProxy.arctanh, _em_gt1))
        @staticmethod
        def logn(n, x):
            return _NumpyProxy.log(_em_fix(x, _em_lt0)) / _NumpyProxy.log(_em_fix(n, _em_lt0))
        @staticmethod
        def power(x, p):
            return _NumpyProxy.power(_em_fix(x, _em_lt0), p)
    _NumpyProxy.emath = _EmathProxy()

    _install_shims()
    _sys.modules['numpy'] = _NumpyProxy()
    # scipy is the package in bin/python/scipy (pyfemmlib/scipy): scipy's
    # signatures over ulab's scipy, LAPACK and libfemm's kernels. Only when it
    # is missing (a build that did not stage it) does ulab's scipy stand in.
    try:
        import scipy as _scipy_pkg
        del _scipy_pkg
    except ImportError:
        _sys.modules['scipy'] = _uscipy
    clinalg = _sys.modules['numpy'].linalg   # back-compat: clinalg.eig(), etc.
except ImportError:
    pass
)PYSRC";
