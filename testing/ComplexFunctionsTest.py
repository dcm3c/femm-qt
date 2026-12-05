# ComplexFunctionsTest.py -- the complex elementary functions against the
# machine's own CPython cmath (CPython; drives femm_headless).
#
# common/complex.cpp had them from textbook identities -- sinh(z) as a
# difference of exponentials, tan as sin/cos, asin through log(abs(...)) --
# which are exact in algebra and not in floating point: sinh(1e-10) was
# 1.0000000827e-10, tan(1000j) was nan, and the inverses were off by up to a
# factor of two near their branch points. They, and log, are now in
# common/complex_cmath.cpp, derived from CPython's cmath module (Kahan's
# algorithms) and carrying its license; log's real part no longer cancels
# near |z| = 1, and sqrt (still in complex.cpp) and log follow the sign of a
# zero on their cuts, as the rest do. They reach a script three ways,
# all checked here: cmath.sinh and friends (which MicroPython's cmath lacked),
# the FEMM-style globals sin, sinh, asin, ... (which take a complex argument),
# and numpy on a complex array.
#
# The grid is every combination of real and imaginary parts from
# 0, 1e-300, 1e-10, 1e-3, 0.5, 1, 1.5, 3, 20 and 700, with both signs --
# zero included, as -0.0 too, since the sign of a zero imaginary part picks
# the side of a branch cut. Each component must agree with CPython to within
# a few units in the last place, and a zero must have CPython's sign.
#
# Infinite and nan components are on the grid too (since 26 Nov 2026, when
# CPython's special-value tables were ported: before that 80 of 454 such
# arguments differed, atanh(inf) was nan + i pi/2), except in the Lua copy,
# whose scripts cannot write them.
#
# Left out: larger arguments, where the platform's own real sin and cos differ
# (MinGW's math.sin against Microsoft's: in the 15th digit at 1e5, the 11th at
# 1e10 -- the reduction of a huge angle, not this code). Where CPython raises
# (a singularity, or an overflow), cmath raises the same class (since 29 Nov
# 2026; it returned inf there), and the FEMM globals still return inf.
#
# ARITHMETIC (26 Nov 2026): CComplex's quotient (Smith's method), powers
# (CPython's complex_pow), abs (hypot), exp and sqrt are now CPython's too, and
# the scripting layer uses them rather than formulas of its own -- MicroPython's
# complex type (patch 12) and ulab's complex arrays (FEMM-MODIFICATIONS.md item
# 16), the array functions in C (_cmap). Checked on a grid from 1e-300 to
# 1e300: a / b as scalars, complex arrays and real-over-complex arrays; z ** n
# for n = 2, 3, -1, -3, 37 and 0.5+0.25j; abs as a scalar and an array; every
# numpy function of a complex array against cmath; and a / b and z ^ n in Lua.
# Where CPython raises because a power over- or underflowed, the engine raises
# the same class (patch 22); where CPython 3.13's quotient has no C11 recovery of an infinity
# (it gives nan+nanj for 1 / inf), femm's true zero is accepted.
#
# Usage:  python3 ComplexFunctionsTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes cft_tmp* scratch files.
# Exits nonzero on any violation.

import cmath, math, os, subprocess, sys

if sys.version_info < (3, 14):
    # the reference is this CPython's complex arithmetic, and the engine
    # follows 3.14's C11 Annex G mixed real/complex rules (MicroPython patch 15)
    print("complex functions SKIP (the reference is CPython >= 3.14; this is %d.%d -- "
          "set FEMM_SUITE_PYTHON)" % sys.version_info[:2])
    sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "cft_tmp").replace("\\", "/")
PORT = 48151

V = [0.0, 1e-300, 1e-10, 1e-3, 0.5, 1.0, 1.5, 3.0, 20.0, 700.0]
V = V + [-v for v in V]
# infinite and nan components too (26 Nov 2026), CPython's special-value tables
NF = [float("inf"), float("-inf"), float("nan")]
Z = [complex(a, b) for a in V + NF for b in V + NF]
FN = ["sin", "cos", "tan", "sinh", "cosh", "tanh", "asin", "acos", "atan", "asinh", "acosh", "atanh",
      "sqrt", "exp", "log", "log10"]
GLOBALS = ["sin", "cos", "tan", "sinh", "cosh", "tanh", "asin", "acos", "atan", "sqrt", "exp", "log", "log10"]
LUAFN = ["sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh", "sqrt", "exp", "log", "log10"]
ULP = 4 * sys.float_info.epsilon      # a few units in the last place

ENGINE = r'''
import cmath
import numpy as np
inf = float("inf")                            # the grid's repr writes inf and nan
nan = float("nan")
Z = [complex(a, b) for a, b in %r]          # (re, im) pairs: a zero keeps its sign
for f in %r:
    g = getattr(cmath, f)
    for z in Z:
        try:
            w = g(z)
        except Exception as e:                  # cmath raises where CPython's does
            print("C", f, "EXC", type(e).__name__)
            continue
        print("C", f, repr(w.real), repr(w.imag))
for f in %r:
    g = globals()[f]
    for z in Z:
        w = complex(g(z))
        print("G", f, repr(w.real), repr(w.imag))
# cmath.rect and cmath.phase over the grid: rect(re, im) and phase(z)
for z in Z:
    try:
        w = cmath.rect(z.real, z.imag)
        print("R", repr(w.real), repr(w.imag))
    except Exception as e:
        print("R", "EXC", type(e).__name__)
    print("PH", repr(cmath.phase(z)))
# numpy on a complex array goes through the same functions
a = np.array([complex(0.3, 0.4), complex(1e-10, 0), complex(2.5, -1.0)])
for f in ("sinh", "tanh", "arcsin", "expm1"):
    w = getattr(np, f)(a)
    for k in range(3):
        print("N", f, repr(complex(w[k]).real), repr(complex(w[k]).imag))
# the rest of CPython's cmath
print("X", cmath.isclose(1 + 1j, 1 + 1j + 1e-12), cmath.isclose(1 + 1j, 1.1 + 1j), cmath.isclose(0j, 1e-12, abs_tol=1e-9))
print("X", cmath.isinf(complex(1, float("inf"))), cmath.isnan(complex(float("nan"), 0)), cmath.isfinite(1 + 2j), cmath.isfinite(cmath.infj))
print("X", repr(cmath.tau), repr(cmath.inf), repr(cmath.infj.imag), cmath.nan != cmath.nan)
from cmath import sinh as _s, atanh as _t
print("X", repr(complex(_s(1e-10)).real), repr(complex(_t(0.5)).real))
print("X", repr(abs(complex(1e200, 1e200))), repr(abs(complex(1e-200, 1e-200))), repr(cmath.polar(complex(1e200, 1e200))[0]))
w = cmath.log(8 + 0j, 2)
print("X", repr(w.real), repr(w.imag), repr(cmath.sqrt(-4).real), repr(cmath.sqrt(-4).imag))
# ---- arithmetic: CComplex's quotient, power and abs, reached through
# MicroPython (patch 12, patch 09) and ulab (FEMM-MODIFICATIONS.md item 16)
QA = [(complex(p[0], p[1]), complex(q[0], q[1])) for p, q in %r]
QB = [complex(a, b) for a, b in %r]
for a, b in QA:
    try:
        w = a / b
        print("Q", repr(w.real), repr(w.imag))
    except ZeroDivisionError:
        print("Q zero")
num = np.array([a for a, b in QA], dtype=complex)
den = np.array([b for a, b in QA], dtype=complex)
re = np.array([a.real for a, b in QA])
qa = num / den
qr = re / den
for k in range(len(QA)):
    print("QN", repr(complex(qa[k]).real), repr(complex(qa[k]).imag))
    print("QR", repr(complex(qr[k]).real), repr(complex(qr[k]).imag))
for z in QB:
    print("A", repr(abs(z)))
    for n in (2, 3, -1, -3, 37):
        try:
            w = z ** n
            print("P", n, repr(w.real), repr(w.imag))
        except ZeroDivisionError:
            print("P", n, "zero")
        except OverflowError:
            print("P", n, "overflow")
    try:
        w = z ** complex(0.5, 0.25)
        print("P c", repr(w.real), repr(w.imag))
    except ZeroDivisionError:
        print("P c zero")
    except OverflowError:
        print("P c overflow")
ab = np.abs(np.array(QB, dtype=complex))
for k in range(len(QB)):
    print("AN", repr(float(ab[k])))
# every complex array function that runs in C (_cmap) or in ulab
arr = np.array(Z, dtype=complex)
for f in %r:
    w = getattr(np, f)(arr)
    for k in range(len(Z)):
        print("V", f, repr(complex(w[k]).real), repr(complex(w[k]).imag))
print("DONE")
'''

# The arithmetic grid: magnitudes from 1e-300 to 1e300, both signs, zeros
# signed. QPAIRS divides every point of it by a tenth of the points, and a
# tenth of the points by every point.
QV = [0.0, 1e-300, 1e-150, 1e-10, 0.5, 1.0, 3.0, 1e10, 1e150, 1e300]
QV = QV + [-v for v in QV]
QZ = [complex(a, b) for a in QV for b in QV]
QPAIRS = [(a, b) for a in QZ for b in QZ[::10]] + [(a, b) for a in QZ[::10] for b in QZ]
# the array functions, by numpy's names, and the cmath function each must equal
VFN = [("sqrt", "sqrt"), ("exp", "exp"), ("log", "log"), ("log10", "log10"), ("sin", "sin"), ("cos", "cos"),
       ("tan", "tan"), ("sinh", "sinh"), ("cosh", "cosh"), ("tanh", "tanh"), ("arcsin", "asin"),
       ("arccos", "acos"), ("arctan", "atan"), ("asinh", "asinh"), ("acosh", "acosh"), ("atanh", "atanh")]


def same(a, b, signed_zero=True):
    """a agrees with CPython's b: each component within a few ulp, zeros signed alike."""
    for x, y in ((a.real, b.real), (a.imag, b.imag)):
        if math.isnan(y):
            if not math.isnan(x):
                return False
            continue
        if y == 0:
            if x != 0 and abs(x) > ULP * abs(b):
                return False
            if signed_zero and x == 0 and math.copysign(1, x) != math.copysign(1, y):
                return False
            continue
        if math.isinf(y):
            if x != y:
                return False
            continue
        if abs(x - y) > ULP * abs(y):
            return False
    return True


def check_arithmetic(ar, got, fails):
    """The quotients, powers, abs values and array functions the engine printed,
    against CPython's. Returns the number of values compared."""
    counted = 0

    def compare(where, vals, refs, polar=(), strict_overflow=False):
        # polar: the names of values computed in polar form, |w| (cos t + i sin t).
        # Each component is good to a few ulp of |w|, not of itself: where t is
        # beside a quarter turn, cos t is a residue (2.8e-17 for (-1)**(0.5+0.25j))
        # whose own digits follow the platform's cos and exp in the last bit.
        nonlocal counted
        if len(vals) != len(refs):
            fails.append("%s: %d values, want %d" % (where, len(vals), len(refs)))
            return
        bad = []
        for what, a, b in zip([r[0] for r in refs], vals, [r[1] for r in refs]):
            if b is OverflowError and not strict_overflow:
                continue                       # CPython raises; the engine gives inf
            counted += 1
            if b is OverflowError or a is OverflowError:
                # a power (patch 22): OverflowError exactly where CPython's
                if a is not b:
                    bad.append("%s = %r, CPython %s" % (what, a, "raises OverflowError" if b is OverflowError else repr(b)))
                continue
            if b is ZeroDivisionError or a is None:
                if not (a is None and b is ZeroDivisionError):
                    bad.append("%s = %r, CPython %s" % (what, a, "raises" if b is ZeroDivisionError else repr(b)))
                continue
            if isinstance(b, float):
                ok = (a == b) or (abs(a - b) <= ULP * abs(b))
            elif what in polar and math.isfinite(abs(b)):
                ok = abs(a.real - b.real) <= ULP * abs(b) and abs(a.imag - b.imag) <= ULP * abs(b)
            else:
                ok = same(a, b)
            if not ok:
                bad.append("%s = %r, CPython %r" % (what, a, b))
        if bad:
            fails.append("%s differs from CPython at %d of %d points, e.g. %s" % (where, len(bad), len(vals), bad[0]))
            if os.environ.get("CFT_ALL"):
                for x in bad:
                    print("    " + x)

    def ref(fn):
        try:
            return fn()
        except ZeroDivisionError:
            return ZeroDivisionError
        except (OverflowError, ValueError):
            return OverflowError

    nonzero = [(a, b) for a, b in QPAIRS]
    compare("a / b (MicroPython, patch 12)", ar["Q"],
            [("%r/%r" % (a, b), ref(lambda: a / b)) for a, b in nonzero])
    # an array's quotient by zero is C11's infinity (numpy's too), not an error
    qn = [(v, (a, b)) for v, (a, b) in zip(ar["QN"], nonzero) if b != 0]
    compare("complex array / complex array (ulab)", [v for v, _ in qn],
            [("%r/%r" % (a, b), a / b) for _, (a, b) in qn])
    qr = [(v, (a, b)) for v, (a, b) in zip(ar["QR"], nonzero) if b != 0]
    # an array follows CPython 3.14+, element by element: the real dividend is
    # used as it is (C11 Annex G mixed arithmetic, _Py_rc_quot), so
    # 0.0/(1e-300+0j) is -0j, as for a scalar. numpy promotes the real to
    # complex(a, 0) first and gives 0j; this row expected numpy's answer until
    # 28 Nov 2026, when the arrays were made to mirror Python (ulab item 46,
    # testing/MixedComplexTest.py)
    compare("real array / complex array (ulab)", [v for v, _ in qr],
            [("%r/%r" % (a.real, b), a.real / b) for _, (a, b) in qr])
    compare("abs(z) (MicroPython, patch 09)", ar["A"], [("abs(%r)" % z, abs(z)) for z in QZ])
    compare("np.abs(complex array) (ulab)", ar["AN"], [("abs(%r)" % z, abs(z)) for z in QZ])
    # A base whose power under- or overflows raises as CPython's (patch 22,
    # 29 Nov 2026): ZeroDivisionError when z**-n inverts a power that
    # underflowed to 0, OverflowError when a part is infinite. Until then
    # the engine gave a non-finite value, and this accepted one.
    prefs, pvals = [], []
    k = 0
    for z in QZ:
        for e in (2, 3, -1, -3, 37, complex(0.5, 0.25)):
            b = ref(lambda: z ** e)
            a = ar["P"][k] if k < len(ar["P"]) else None
            k += 1
            # 1 / (a power that overflowed to an infinity): CPython before 3.14
            # has no C11 Annex G recovery in its quotient and gives nan+nanj;
            # femm's quotient (cquot) recovers the true answer, which is zero
            if (isinstance(b, complex) and math.isnan(b.real) and math.isnan(b.imag) and z != 0
                    and a is not None and a.real == 0 and a.imag == 0):
                counted += 1
                continue
            prefs.append(("(%r)**%r" % (z, e), b))
            pvals.append(a)
    compare("z ** n (MicroPython, patches 12 and 22)", pvals, prefs,
            polar=set(w for w, _ in prefs if w.endswith("**(0.5+0.25j)")), strict_overflow=True)
    for npname, cname in VFN:
        vals = got.get(("V", npname), [])
        compare("np.%s(complex array)" % npname, vals,
                [("%s(%r)" % (npname, z), ref(lambda: getattr(cmath, cname)(z))) for z in Z])
    return counted


def main():
    with open(BASE + ".py", "w") as f:
        f.write(ENGINE % ([(z.real, z.imag) for z in Z], FN, GLOBALS,
                          [((a.real, a.imag), (b.real, b.imag)) for a, b in QPAIRS],
                          [(z.real, z.imag) for z in QZ], [v for v, _ in VFN]))
    r = subprocess.run([BIN, "--port", str(PORT), "-run", BASE + ".py"], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
    try:
        os.remove(BASE + ".py")
    except OSError:
        pass
    fails = []
    if "DONE" not in r.stdout:
        fails.append("the engine script did not finish (exit %d)\n%s%s" % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
    else:
        got = {}
        xs = []
        ar = {"Q": [], "QN": [], "QR": [], "A": [], "AN": [], "P": []}
        for ln in r.stdout.splitlines():
            w = ln.split()
            if w[:1] in (["C"], ["G"], ["N"], ["V"]):
                got.setdefault((w[0], w[1]), []).append(w[3] if w[2] == "EXC" else complex(float(w[2]), float(w[3])))
            elif w[:1] == ["X"]:
                xs.append(w[1:])
            elif w[:1] == ["R"]:
                got.setdefault(("R", "rect"), []).append(w[2] if w[1] == "EXC" else complex(float(w[1]), float(w[2])))
            elif w[:1] == ["PH"]:
                got.setdefault(("PH", "phase"), []).append(float(w[1]))
            elif w[:1] in (["Q"], ["QN"], ["QR"]):
                ar[w[0]].append(None if w[1] == "zero" else complex(float(w[1]), float(w[2])))
            elif w[:1] in (["A"], ["AN"]):
                ar[w[0]].append(float(w[1]))
            elif w[:1] == ["P"]:
                ar["P"].append(None if w[2] == "zero" else OverflowError if w[2] == "overflow"
                               else complex(float(w[2]), float(w[3])))
        counted = check_arithmetic(ar, got, fails)
        for kind, names in (("C", FN), ("G", GLOBALS)):
            for f in names:
                vals = got.get((kind, f), [])
                if len(vals) != len(Z):
                    fails.append("%s %s: %d values, want %d" % (kind, f, len(vals), len(Z)))
                    continue
                bad = []
                for z, a in zip(Z, vals):
                    try:
                        b = getattr(cmath, f)(z)
                    except (ValueError, OverflowError) as e:
                        # cmath raises CPython's class there (29 Nov 2026, the
                        # maintainer's choice); the FEMM globals still answer
                        if kind == "C":
                            counted += 1
                            if a != type(e).__name__:
                                bad.append("%s(%r) = %r, CPython raises %s" % (f, z, a, type(e).__name__))
                        continue
                    counted += 1
                    if isinstance(a, str):
                        bad.append("%s(%r) raises %s, CPython %r" % (f, z, a, b))
                        continue
                    if not same(a, b):
                        bad.append("%s(%r) = %r, CPython %r" % (f, z, a, b))
                where = "cmath.%s" % f if kind == "C" else "global %s" % f
                if bad:
                    fails.append("%s differs from CPython at %d points, e.g. %s" % (where, len(bad), bad[0]))
        # rect (femm's, CPython's algorithm and special values) and phase
        for key, ref in ((("R", "rect"), lambda z: cmath.rect(z.real, z.imag)), (("PH", "phase"), cmath.phase)):
            vals = got.get(key, [])
            if len(vals) != len(Z):
                fails.append("cmath.%s: %d values, want %d" % (key[1], len(vals), len(Z)))
                continue
            bad = []
            for z, a in zip(Z, vals):
                try:
                    b = ref(z)
                except (ValueError, OverflowError) as e:
                    counted += 1                # CPython raises; so must femm's (29 Nov 2026)
                    if key[1] == "rect" and a != type(e).__name__:
                        bad.append("%s(%r) = %r, CPython raises %s" % (key[1], z, a, type(e).__name__))
                    continue
                counted += 1
                if isinstance(a, str):
                    bad.append("%s(%r) raises %s, CPython %r" % (key[1], z, a, b))
                    continue
                ok = same(a, b) if isinstance(b, complex) else same(complex(a), complex(b))
                if not ok:
                    bad.append("%s(%r) = %r, CPython %r" % (key[1], z, a, b))
            if bad:
                fails.append("cmath.%s differs from CPython at %d points, e.g. %s" % (key[1], len(bad), bad[0]))
        A = [complex(0.3, 0.4), complex(1e-10, 0), complex(2.5, -1.0)]
        def expm1(z):
            # the reference: exp(z) - 1 written so that it cannot cancel
            s = math.sin(z.imag / 2)
            return complex(math.expm1(z.real) * math.cos(z.imag) - 2 * s * s, math.exp(z.real) * math.sin(z.imag))
        for f, ref in (("sinh", cmath.sinh), ("tanh", cmath.tanh), ("arcsin", cmath.asin), ("expm1", expm1)):
            vals = got.get(("N", f), [])
            for z, a in zip(A, vals):
                if not same(a, ref(z)):
                    fails.append("np.%s(%r) = %r, CPython %r" % (f, z, a, ref(z)))
        # The Lua 4 interpreter has its own copy of complex.cpp (it prints with
        # display precision); its math library is the same functions, in
        # radians. A negative zero cannot be written in Lua (-0 is +0), so the
        # signed-zero points are left out, and so is the sign of a zero result.
        lua = os.path.join(os.path.dirname(BIN), "lua4" + (".exe" if os.name == "nt" else ""))
        if os.path.exists(lua):
            # nor can it write inf or nan: the Lua copy is checked on finite points
            LZ = [z for z in Z if math.isfinite(z.real) and math.isfinite(z.imag)]
            LZ = [z for z in LZ if math.copysign(1, z.real) > 0 or z.real != 0]
            LZ = [z for z in LZ if math.copysign(1, z.imag) > 0 or z.imag != 0]
            lines = []
            for f in LUAFN:
                for z in LZ:
                    lines.append('w = %s(%r + %r*I)\nprint(format("L %s %%.17g %%.17g", re(w), im(w)))'
                                 % (f, z.real, z.imag, f))
            # the arithmetic of the Lua copy: quotients and integral powers
            # (CComplex's cquot and cpow), on the grid without signed zeros or
            # zero divisors
            LQ = [(a, b) for a, b in QPAIRS
                  if all(v != 0 or math.copysign(1, v) > 0 for v in (a.real, a.imag, b.real, b.imag)) and b != 0]
            LQ = LQ[::8]
            for a, b in LQ:
                lines.append('w = (%r + %r*I) / (%r + %r*I)\nprint(format("LQ %%.17g %%.17g", re(w), im(w)))'
                             % (a.real, a.imag, b.real, b.imag))
            LP = [z for z in QZ if z != 0 and all(v != 0 or math.copysign(1, v) > 0 for v in (z.real, z.imag))]
            for z in LP:
                for n in (2, 3, -1, 37):
                    lines.append('w = (%r + %r*I)^%d\nprint(format("LP %%.17g %%.17g", re(w), im(w)))'
                                 % (z.real, z.imag, n))
            with open(BASE + ".lua", "w") as fl:
                fl.write("\n".join(lines) + '\nprint("LDONE")\n')
            rl = subprocess.run([lua, BASE + ".lua"], capture_output=True, text=True, timeout=600)
            try:
                os.remove(BASE + ".lua")
            except OSError:
                pass
            if "LDONE" not in rl.stdout:
                fails.append("lua4 did not finish: %s%s" % (rl.stdout[-800:], rl.stderr[-400:]))
            else:
                lgot = {}
                lq, lp = [], []
                for ln in rl.stdout.splitlines():
                    w = ln.split()
                    if w[:1] == ["L"]:
                        lgot.setdefault(w[1], []).append(complex(float(w[2]), float(w[3])))
                    elif w[:1] == ["LQ"]:
                        lq.append(complex(float(w[1]), float(w[2])))
                    elif w[:1] == ["LP"]:
                        lp.append(complex(float(w[1]), float(w[2])))
                def lref(fn):
                    try:
                        return fn()
                    except (ZeroDivisionError, OverflowError):
                        return None
                for where, vals, refs in (
                        ("lua4 a/b", lq, [("%r/%r" % (a, b), lref(lambda: a / b)) for a, b in LQ]),
                        ("lua4 z^n", lp, [("(%r)^%d" % (z, n), lref(lambda: z ** n)) for z in LP for n in (2, 3, -1, 37)])):
                    if len(vals) != len(refs):
                        fails.append("%s: %d values, want %d" % (where, len(vals), len(refs)))
                        continue
                    bad = []
                    for (what, b), a in zip(refs, vals):
                        if b is None:
                            continue           # CPython raises on an overflow; Lua gives inf
                        counted += 1
                        if not same(a, b, signed_zero=False):
                            bad.append("%s = %r, CPython %r" % (what, a, b))
                    if bad:
                        fails.append("%s differs from CPython at %d of %d points, e.g. %s" % (where, len(bad), len(vals), bad[0]))
                for f in LUAFN:
                    bad = []
                    for z, a in zip(LZ, lgot.get(f, [])):
                        try:
                            b = getattr(cmath, f)(z)
                        except (ValueError, OverflowError):
                            continue
                        counted += 1
                        if not same(a, b, signed_zero=False):
                            bad.append("%s(%r) = %r, CPython %r" % (f, z, a, b))
                    if len(lgot.get(f, [])) != len(LZ):
                        fails.append("lua4 %s: %d values, want %d" % (f, len(lgot.get(f, [])), len(LZ)))
                    elif bad:
                        fails.append("lua4 %s differs from CPython at %d points, e.g. %s" % (f, len(bad), bad[0]))
        else:
            print("  (no lua4 beside the engine: the Lua copy was not checked)")
        want = [["True", "False", "True"], ["True", "True", "True", "False"],
                [repr(2 * math.pi), "inf", "inf", "True"], ["1e-10", repr(cmath.atanh(0.5).real)],
                [repr(abs(complex(1e200, 1e200))), repr(abs(complex(1e-200, 1e-200))), repr(abs(complex(1e200, 1e200)))],
                [repr(cmath.log(8 + 0j, 2).real), repr(cmath.log(8 + 0j, 2).imag), "0.0", "2.0"]]
        if xs != want:
            fails.append("cmath extras: got %r, want %r" % (xs, want))
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("COMPLEX FUNCTIONS CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("complex functions: %d values of 16 functions (trig, hyperbolic, their inverses, sqrt, exp, log, log10) agree with this machine's CPython cmath to a few ulp, "
          "signed zeros and branch-cut sides included, through cmath, the globals, numpy and the lua4 "
          "interpreter; cmath's isclose, "
          "isinf, isnan, isfinite and constants behave; abs() and polar() do not overflow; complex expm1 does not cancel; quotients, powers and abs agree, scalar and array, from 1e-300 to 1e300" % counted)


if __name__ == "__main__":
    main()
