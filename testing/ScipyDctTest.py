# ScipyDctTest.py -- scipy.fft's cosine and sine transforms as scripts see
# them: against CPython's scipy, and against scipy's own tests (CPython;
# drives femm_headless; needs numpy and scipy >= 1.18).
#
# pyfemmlib/scipy/fft.py works out dct, idct, dst, idst (types 1 to 4) and
# dctn, idctn, dstn, idstn itself, each from one FFT. Three kinds of check:
#
#  A. AGAINST CPYTHON'S SCIPY, expression by expression on the same data:
#     every function and type, even and odd lengths, real and complex data,
#     the three norms, orthogonalize given and not, n=, axis=, s=, axes=, and
#     what scipy refuses. Kind, shape and values (1e-11 of the largest), or
#     the exception's type.
#
#  B. SCIPY'S OWN TESTS, with the reference data they carry, which is
#     independent of scipy (read from the reference Python's
#     scipy/fftpack/tests):
#       * FFTW's results for dct and dst, types 1 to 4, at fourteen sizes
#         from 2 to 1024 (scipy's test_definition; scipy asks 1e-14 of the
#         largest value), and the inverses taking FFTW's results back;
#       * MATLAB's results for the orthonormal dct of type 2, eight vectors
#         up to length 256 (test_definition_matlab: decimal=14, i.e. an
#         absolute 1.5e-14, which is the bound used here; values reach 20.6,
#         where 1e-14 is three units in the last place: the engine on an
#         Apple M1 gives 1.06e-14 on the length-17 vector).
#
#  C. SCIPY'S PROPERTY TESTS (scipy/fft/tests/test_real_transforms.py), run
#     in the engine, each a difference that must be nothing:
#       * the inverse undoes the transform, for every type, norm and
#         orthogonalize, one axis and two (test_identity_1d, _nd);
#       * orthogonalize is the default with norm="ortho" and not otherwise;
#         it does nothing for dct 4, dst 1 and dst 4; and for dct 1, 2, 3 and
#         dst 2, 3 it is the weighting of the end terms by sqrt(2) that scipy's
#         tests spell out;
#       * each type against its definition summed term by term (scipy's
#         naive_dct1, naive_dst1, naive_dct4, naive_dst4, and the same for
#         types 2 and 3).
#
# KNOWN: scipy 1.18.1 ignores an orthogonalize= given for COMPLEX data and
# uses the norm's default -- its answer for a complex array is then not the
# sum of its answers for the real and imaginary parts. The engine honours
# the argument for complex data as for real. Those cases are generated as
# KNOWN and must differ from scipy; one that came to agree would fail as
# stale.
#
# Usage:  python3 ScipyDctTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes sdct_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

try:
    import numpy as np
    import scipy
    import scipy.fft as sf
except ImportError:
    print("ScipyDct SKIP (needs numpy and scipy in the Python that runs the suite)")
    sys.exit(0)
if tuple(int(v) for v in scipy.__version__.split(".")[:2]) < (1, 18):
    print("ScipyDct SKIP (the reference is scipy >= 1.18; this Python has %s -- set FEMM_SUITE_PYTHON)" % scipy.__version__)
    sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "sdct_tmp").replace("\\", "/")
PORT = 48198

REFDIR = os.path.join(os.path.dirname(scipy.__file__), "fftpack", "tests")
try:
    FFTW = np.load(os.path.join(REFDIR, "fftw_double_ref.npz"))
    MATLAB = np.load(os.path.join(REFDIR, "test.npz"))
except OSError:
    print("ScipyDct SKIP (this scipy was installed without its tests: no %s)" % REFDIR)
    sys.exit(0)
SIZES = [int(s) for s in FFTW["sizes"]]
MX = [[float(v) for v in np.array(MATLAB["x%d" % i], dtype=float).ravel()] for i in range(8)]
MY = [np.array(MATLAB["y%d" % i], dtype=float).ravel() for i in range(8)]

# The same in both interpreters: plain Python and the few numpy calls both have.
SETUP = '''
import math
def _lcg(n, seed):
    out = []
    s = seed
    for _ in range(n):
        s = (s * 1103515245 + 12345) % 2147483648
        out.append(s / 2147483648.0 - 0.5)
    return out
def lin(n):
    return np.array([float(i) for i in range(n)])
x6 = np.array(_lcg(6, 1))
x7 = np.array(_lcg(7, 2))
z6 = np.array(_lcg(6, 3)) + 1j * np.array(_lcg(6, 4))
z7 = np.array(_lcg(7, 5)) + 1j * np.array(_lcg(7, 6))
x100 = np.array(_lcg(100, 7))
M = np.array([_lcg(5, 8), _lcg(5, 9), _lcg(5, 10)])
Mz = M + 1j * np.array([_lcg(5, 11), _lcg(5, 12), _lcg(5, 13)])
'''

FUNCS = ("dct", "idct", "dst", "idst")
CASES, KNOWN = [], {}
# where orthogonalize changes anything
AFFECTED = {("dct", 1), ("dct", 2), ("dct", 3), ("idct", 1), ("idct", 2), ("idct", 3),
            ("dst", 2), ("dst", 3), ("idst", 2), ("idst", 3)}
for f in FUNCS:
    for t in (1, 2, 3, 4):
        for a in ("x6", "x7", "z6", "z7"):
            for nm in (None, "ortho", "forward"):
                for orth in (None, True, False):
                    kw = "" if nm is None else ", norm='%s'" % nm
                    kw += "" if orth is None else ", orthogonalize=%s" % orth
                    expr = "sf.%s(%s, %d%s)" % (f, a, t, kw)
                    CASES.append(expr)
                    if a[0] == "z" and orth is not None and orth != (nm == "ortho") and (f, t) in AFFECTED:
                        KNOWN[expr] = "scipy ignores orthogonalize= for complex data"
        CASES += ["sf.%s(x7, type=%d)" % (f, t), "sf.%s([1, 2, 3, 4], %d)" % (f, t), "sf.%s(x7, %d, 9)" % (f, t),
                  "sf.%s(x7, %d, n=4)" % (f, t), "sf.%s(M, %d)" % (f, t), "sf.%s(M, %d, axis=0)" % (f, t),
                  "sf.%s(Mz, %d, axis=-2, norm='ortho')" % (f, t), "sf.%s(M, %d, 7, 1)" % (f, t), "sf.%s(Mz, %d, n=2, axis=0)" % (f, t),
                  "sf.%s(M, %d, n=8, axis=0, norm='forward')" % (f, t)]
    CASES += ["sf.%s(x7)" % f, "sf.%s(x7, 5)" % f, "sf.%s(x7, 0)" % f, "sf.%s(x7, norm='unitary')" % f, "sf.%s(x7, axis=1)" % f,
              "sf.%s(x7, workers=2)" % f, "sf.%s(x7, workers=0)" % f, "sf.%s(x7 * 1.0, overwrite_x=True)" % f, "sf.%s(x7, n=0)" % f]
CASES += ["sf.dct(np.array([2.5]), 1)", "sf.dct(np.array([2.5]), 2)", "sf.dst(np.array([2.5]), 1)", "sf.dct(np.array([1.0, 3.0]), 1)"]
for f in ("dctn", "idctn", "dstn", "idstn"):
    for t in (1, 2, 3, 4):
        CASES += ["sf.%s(M, %d)" % (f, t), "sf.%s(Mz, %d, norm='ortho')" % (f, t), "sf.%s(M, %d, s=(4, 6))" % (f, t),
                  "sf.%s(M, %d, axes=0)" % (f, t), "sf.%s(M, %d, axes=(1,))" % (f, t), "sf.%s(M, %d, s=(2,), axes=(0,))" % (f, t),
                  "sf.%s(M, %d, s=4)" % (f, t), "sf.%s(M, %d, axes=(1, 0), norm='forward')" % (f, t), "sf.%s(x7, %d)" % (f, t)]
    CASES += ["sf.%s(M)" % f, "sf.%s(x7, s=(4, 6))" % f, "sf.%s(x7, axes=(1,))" % f, "sf.%s(M, s=(2, 3), axes=(0,))" % f]

# B. scipy's own reference data: expression -> (expected values, tolerance, relative to the largest?)
REF = []
for size in SIZES:
    for t in (1, 2, 3, 4):
        for nm in ("dct", "dst"):
            y = np.array(FFTW["%s_%d_%d" % (nm, t, size)], dtype=float)
            REF.append(("sf.%s(lin(%d), %d)" % (nm, size, t), y, 1e-14, True))
# the inverses, taking FFTW's results back (the results given to the engine as written)
INV = []
for size in [s for s in SIZES if s <= 64]:
    for t in (1, 2, 3, 4):
        for nm in ("dct", "dst"):
            y = [float(v) for v in FFTW["%s_%d_%d" % (nm, t, size)]]
            INV.append(("sf.i%s(np.array(%r), %d)" % (nm, y, t), np.array([float(i) for i in range(size)]), 1e-14, True))
MAT = [("sf.dct(np.array(%r), norm='ortho', type=2)" % (MX[i],), MY[i], 1.5e-14, False) for i in range(8)]
REFS = REF + INV + MAT

# C. scipy's property tests, each an expression that must be nothing
ZERO = []
for fwd, bwd in (("dct", "idct"), ("dst", "idst")):
    for t in (1, 2, 3, 4):
        for nm in ("backward", "ortho", "forward"):
            for orth in (False, True):
                for n in (2, 3, 4, 5, 10, 16):
                    ZERO.append("rel(sf.%s(sf.%s(x100[0:%d], %d, norm='%s', orthogonalize=%s), %d, norm='%s', orthogonalize=%s), x100[0:%d])"
                                % (bwd, fwd, n, t, nm, orth, t, nm, orth, n))
                ZERO.append("rel(sf.%sn(sf.%sn(M, %d, norm='%s', orthogonalize=%s), %d, norm='%s', orthogonalize=%s), M)"
                            % (bwd, fwd, t, nm, orth, t, nm, orth))
                ZERO.append("rel(sf.%s(sf.%s(M, %d, axis=0, norm='%s', orthogonalize=%s), %d, axis=0, norm='%s', orthogonalize=%s), M)"
                            % (bwd, fwd, t, nm, orth, t, nm, orth))
for f in ("dct", "dst", "dctn", "dstn"):
    for t in (1, 2, 3, 4):
        for nm, orth in (("forward", False), ("backward", False), ("ortho", True)):
            ZERO.append("rel(sf.%s(x100, type=%d, norm='%s', orthogonalize=%s), sf.%s(x100, type=%d, norm='%s'))" % (f, t, nm, orth, f, t, nm))
for nm in ("backward", "ortho", "forward"):
    for f, t in (("dct", 4), ("dst", 1), ("dst", 4)):
        ZERO.append("rel(sf.%s(x100, type=%d, norm='%s', orthogonalize=True), sf.%s(x100, type=%d, norm='%s', orthogonalize=False))" % (f, t, nm, f, t, nm))
    ZERO.append("rel(sf.dct(x100, type=1, norm='%s', orthogonalize=True), ends(sf.dct(ends(x100, 1, 1, R2), type=1, norm='%s', orthogonalize=False), 1, 1, 1 / R2))" % (nm, nm))
    ZERO.append("rel(sf.dct(x100, type=2, norm='%s', orthogonalize=True), ends(sf.dct(x100, type=2, norm='%s', orthogonalize=False), 1, 0, 1 / R2))" % (nm, nm))
    ZERO.append("rel(sf.dst(x100, type=2, norm='%s', orthogonalize=True), ends(sf.dst(x100, type=2, norm='%s', orthogonalize=False), 0, 1, 1 / R2))" % (nm, nm))
    ZERO.append("rel(sf.dct(x100, type=3, norm='%s', orthogonalize=True), sf.dct(ends(x100, 1, 0, R2), type=3, norm='%s', orthogonalize=False))" % (nm, nm))
    ZERO.append("rel(sf.dst(x100, type=3, norm='%s', orthogonalize=True), sf.dst(ends(x100, 0, 1, R2), type=3, norm='%s', orthogonalize=False))" % (nm, nm))
for t in (1, 2, 3, 4):
    for a in ("x6", "x7", "x100[0:33]"):
        ZERO.append("rel(sf.dct(%s, %d), naive_dct(%s, %d))" % (a, t, a, t))
        ZERO.append("rel(sf.dst(%s, %d), naive_dst(%s, %d))" % (a, t, a, t))

ENGINE = r'''
import numpy as np
import scipy.fft as sf
@SETUP@
R2 = math.sqrt(2.0)
def ser(v):
    if hasattr(v, "shape"):
        out = ["A", "x".join(str(d) for d in v.shape) or "s"]
        for e in v.flatten():
            c = complex(e)
            out.append(repr(c.real)); out.append(repr(c.imag))
        return " ".join(out)
    c = complex(v)
    return "S " + repr(c.real) + " " + repr(c.imag)
def rel(a, b):
    # the largest difference, as a part of the largest value
    if a.shape != b.shape:
        return 1e300
    big = max(abs(complex(e)) for e in b.flatten())
    return max(abs(complex(p) - complex(q)) for p, q in zip(a.flatten(), b.flatten())) / (big if big > 0 else 1.0)
def ends(x, first, last, f):
    # a copy with its first and/or last element multiplied by f
    y = x * 1.0
    if first:
        y[0] = y[0] * f
    if last:
        y[len(y) - 1] = y[len(y) - 1] * f
    return y
def naive_dct(x, t):
    # the definitions, term by term (scipy's docstrings)
    N = len(x)
    y = []
    for k in range(N):
        if t == 1:
            s = x[0] + (-1) ** k * x[N - 1] + 2 * sum(x[n] * math.cos(math.pi * k * n / (N - 1)) for n in range(1, N - 1))
        elif t == 2:
            s = 2 * sum(x[n] * math.cos(math.pi * k * (2 * n + 1) / (2 * N)) for n in range(N))
        elif t == 3:
            s = x[0] + 2 * sum(x[n] * math.cos(math.pi * n * (2 * k + 1) / (2 * N)) for n in range(1, N))
        else:
            s = 2 * sum(x[n] * math.cos(math.pi * (2 * k + 1) * (2 * n + 1) / (4 * N)) for n in range(N))
        y.append(s)
    return np.array(y)
def naive_dst(x, t):
    N = len(x)
    y = []
    for k in range(N):
        if t == 1:
            s = 2 * sum(x[n] * math.sin(math.pi * (k + 1) * (n + 1) / (N + 1)) for n in range(N))
        elif t == 2:
            s = 2 * sum(x[n] * math.sin(math.pi * (k + 1) * (2 * n + 1) / (2 * N)) for n in range(N))
        elif t == 3:
            s = (-1) ** k * x[N - 1] + 2 * sum(x[n] * math.sin(math.pi * (2 * k + 1) * (n + 1) / (2 * N)) for n in range(N - 1))
        else:
            s = 2 * sum(x[n] * math.sin(math.pi * (2 * k + 1) * (2 * n + 1) / (4 * N)) for n in range(N))
        y.append(s)
    return np.array(y)
for tag, exprs in (("C", @CASES@), ("R", @REFS@), ("Z", @ZERO@)):
    for k, expr in enumerate(exprs):
        try:
            print(tag, k, ser(eval(expr)))
        except Exception as e:
            print(tag, k, "E", type(e).__name__, "|", str(e).replace("\n", " ")[:120])
print("DONE")
'''


def ser(v):
    if hasattr(v, "shape") and v.shape != ():
        return ("A", "x".join(str(d) for d in v.shape), [complex(e) for e in np.asarray(v).flatten()])
    return ("S", "", [complex(v)])


def values(e):
    vals = e[2:] if e[0] == "A" else e[1:]
    return [complex(float(vals[2 * i]), float(vals[2 * i + 1])) for i in range(len(vals) // 2)]


def main():
    eng = (ENGINE.replace("@SETUP@", SETUP).replace("@CASES@", repr(CASES))
           .replace("@REFS@", repr([r[0] for r in REFS])).replace("@ZERO@", repr(ZERO)))
    sp = BASE + "_run.py"
    with open(sp, "w") as f:
        f.write(eng)
    try:
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=1800)
    finally:
        for fn in os.listdir(HERE):
            if fn.startswith("sdct_tmp"):
                try:
                    os.remove(os.path.join(HERE, fn))
                except OSError:
                    pass
    out = r.stdout
    if "DONE" not in out:
        print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, out[-2500:], r.stderr[-1500:]))
        sys.exit(1)
    got = {"C": {}, "R": {}, "Z": {}}
    for l in out.splitlines():
        w = l.split()
        if len(w) >= 3 and w[0] in got:
            got[w[0]][int(w[1])] = w[2:]
    ns = {"np": np, "sf": sf}
    exec(SETUP, ns)
    fails = []

    # A. against scipy
    worstA, agree, known = 0.0, 0, 0
    for k, expr in enumerate(CASES):
        e = got["C"].get(k)
        if e is None:
            fails.append("%s: the engine gave no answer" % expr)
            continue
        try:
            want = ser(eval(expr, ns))
        except Exception as ex:
            want = ("E", type(ex).__name__, [])
        verdict = None
        if want[0] == "E":
            if e[0] != "E":
                verdict = "scipy raises %s, the engine answers" % want[1]
            elif e[1] != want[1]:
                verdict = "scipy raises %s, the engine %s (%s)" % (want[1], e[1], " ".join(e[3:])[:70])
        elif e[0] == "E":
            verdict = "the engine raises %s (%s), scipy answers" % (e[1], " ".join(e[3:])[:70])
        elif e[0] != want[0] or (e[0] == "A" and e[1] != want[1]):
            verdict = "the engine gives %s %s, scipy %s %s" % (e[0], e[1], want[0], want[1])
        else:
            mine = values(e)
            scale = max([abs(c) for c in want[2]] + [1e-300])
            err = max([abs(a - b) for a, b in zip(mine, want[2])] + [0.0]) / scale
            if not err < 1e-11:
                verdict = "values differ by %.2g of the largest" % err
            elif expr not in KNOWN:
                worstA = max(worstA, err)
        if expr in KNOWN:
            if verdict is None:
                fails.append("%s: listed as KNOWN (%s) but agrees with scipy: stale" % (expr, KNOWN[expr]))
            else:
                known += 1
        elif verdict is not None:
            fails.append("%s: %s" % (expr, verdict))
        else:
            agree += 1

    # B. scipy's own reference data
    worstB = {"FFTW": 0.0, "FFTW, inverse": 0.0, "MATLAB": 0.0}
    for k, (expr, want, tol, relative) in enumerate(REFS):
        which = "FFTW" if k < len(REF) else ("FFTW, inverse" if k < len(REF) + len(INV) else "MATLAB")
        e = got["R"].get(k)
        if e is None or e[0] != "A":
            fails.append("%s reference, %s: %s" % (which, expr[:60], "no answer" if e is None else " ".join(e)[:100]))
            continue
        mine = [c.real for c in values(e)]
        if len(mine) != len(want):
            fails.append("%s reference, %s: %d values, want %d" % (which, expr[:60], len(mine), len(want)))
            continue
        scale = float(np.max(np.abs(want))) if relative else 1.0
        err = max(abs(a - b) for a, b in zip(mine, want)) / (scale if scale > 0 else 1.0)
        worstB[which] = max(worstB[which], err)
        if not err < tol:
            fails.append("%s reference, %s: off by %.2g" % (which, expr[:60], err))

    # C. the properties
    worstC = 0.0
    for k, expr in enumerate(ZERO):
        e = got["Z"].get(k)
        if e is None or e[0] != "S":
            fails.append("property %s: %s" % (expr[:90], "no answer" if e is None else " ".join(e)[:100]))
            continue
        v = float(e[1])
        worstC = max(worstC, v)
        if not v < 1e-11:
            fails.append("property %s: differs by %.2g" % (expr[:110], v))

    if fails:
        for f in fails[:25]:
            print("  VIOLATION: " + f)
        print("SCIPY DCT CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("ScipyDct OK: dct, dst, their inverses and the n-D forms -- %d expressions agree with scipy %s (worst %.1e), %d known "
          "(scipy ignores orthogonalize= for complex data); scipy's own tests: FFTW's results at %d sizes to 1024 (worst %.1e, "
          "inverses %.1e), MATLAB's (worst %.1e), and %d properties (round trips, orthogonalize, the definitions summed term "
          "by term; worst %.1e)"
          % (agree, scipy.__version__, worstA, known, len(SIZES), worstB["FFTW"], worstB["FFTW, inverse"], worstB["MATLAB"],
             len(ZERO), worstC))


if __name__ == "__main__":
    main()
