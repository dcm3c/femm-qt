# ComplexLinalgTest.py -- the dense linear algebra scripts get from numpy.linalg,
# on matrices that are large, badly scaled, non-normal or nearly defective
# (CPython; drives femm_headless; needs numpy).
#
# np.linalg.eig, qr, svd, solve, inv, det and pinv in the engine are femm's own
# kernels (common/fullmatrix.cpp: eig is the Francis double-shift QR ported
# from melihaltun/complexEigenPairSolver, qr complex Givens, svd one-sided
# Jacobi), reached through libfemm/py_clinalg.cpp and the numpy proxy. Their
# rotations and shifts are made of CComplex's division, abs and sqrt, which
# since 26 Nov 2026 are CPython's (common/complex_cmath.cpp). Until this row
# they were checked on 2x2 matrices only (NumpyProxyTest, NumpyComplexTest).
#
# CPython makes the matrices (seeded), the engine decomposes them, and CPython
# checks every result with its own numpy -- nothing in the check uses the
# arithmetic under test. Each property is judged as a backward error, scaled
# by the matrix's size and norm:
#
#   eig    A v_i = w_i v_i for every pair: |A v - w v| <= tol |A| |v|; and where
#          the eigenvalues are well conditioned (normal matrices, triangular
#          ones, a real matrix's complex pairs) they equal numpy's.
#   qr     QR = A, Q unitary, R upper triangular.
#   svd    U S V^H = A, U and V orthonormal, S descending and non-negative,
#          S equal to numpy's singular values.
#   solve  A x = b to backward error;  inv  A X = I;  det  numpy's, to the
#          accuracy the matrix's condition number allows;  pinv  the four
#          Moore-Penrose conditions.
#
# tol = 200 n eps throughout (a backward-stable algorithm's error is a modest
# multiple of n eps; the factor is generous so that a pass means "stable", not
# "lucky", and a failure is far outside it).
#
# Usage:  python3 ComplexLinalgTest.py [path-to-femm_headless]
# Works in a temporary folder, removed afterwards. Exits nonzero on any
# violation.

import os, shutil, subprocess, sys, tempfile
try:
    import numpy as np
except ImportError:
    print("ComplexLinalg SKIP (needs numpy in the Python that runs the suite)")
    sys.exit(0)
if int(np.__version__.split(".")[0]) < 2:
    # the reference uses numpy 2's API (np.linalg.svdvals, ...); numpy 1
    # crashed the row rather than skipping it
    print("ComplexLinalg SKIP (the reference is numpy >= 2; this Python has %s -- "
          "set FEMM_SUITE_PYTHON)" % np.__version__)
    sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48162
EPS = np.finfo(float).eps


def unitary(rng, n):
    q, r = np.linalg.qr(rng.standard_normal((n, n)) + 1j * rng.standard_normal((n, n)))
    return q * (np.diag(r) / np.abs(np.diag(r)))


def matrices():
    """(name, A, what to check) -- 'eigval' means the eigenvalues are well
    conditioned and must equal numpy's; 'nonsing' that solve/inv/det apply."""
    rng = np.random.default_rng(20261126)
    out = []
    cg = lambda m, n: rng.standard_normal((m, n)) + 1j * rng.standard_normal((m, n))
    for n in (1, 2, 3, 5, 8, 13, 21, 34, 50):
        out.append(("random complex %d" % n, cg(n, n), {"nonsing"}))
    for n in (3, 10, 30):
        m = cg(n, n)
        out.append(("Hermitian %d" % n, (m + m.conj().T) / 2, {"eigval", "nonsing"}))
    for n in (4, 9, 20):
        out.append(("real %d (complex pairs)" % n, rng.standard_normal((n, n)), {"eigval", "nonsing", "real"}))
    for n in (5, 15, 30):
        # a Schur form with large off-diagonal entries, turned by a unitary
        # similarity: strongly non-normal, eigenvalues ill-conditioned
        t = np.triu(100 * cg(n, n), 1) + np.diag(cg(n, 1)[:, 0])
        q = unitary(rng, n)
        out.append(("non-normal %d" % n, q @ t @ q.conj().T, {"nonsing"}))
    # nearly defective: Jordan blocks (4 at 2+1j, 3 at -1) split by 1e-10
    j = np.zeros((7, 7), complex)
    j[:4, :4] = (2 + 1j) * np.eye(4) + np.diag(np.ones(3), 1)
    j[4:, 4:] = -np.eye(3) + np.diag(np.ones(2), 1)
    q = unitary(rng, 7)
    out.append(("nearly defective 7", q @ (j + 1e-10 * cg(7, 7)) @ q.conj().T, set()))
    # a normal matrix with a cluster of eigenvalues 1e-8 apart
    q = unitary(rng, 10)
    lam = np.concatenate([1 + 1e-8 * np.arange(6), cg(4, 1)[:, 0]])
    out.append(("clustered normal 10", q @ np.diag(lam) @ q.conj().T, {"eigval", "nonsing"}))
    t = np.triu(cg(12, 12))
    out.append(("upper triangular 12", t, {"eigval", "nonsing"}))
    for s in (1e150, 1e-150):
        out.append(("random complex 10 times %g" % s, s * cg(10, 10), {"nonsing"}))
    d = np.diag(10.0 ** np.linspace(-6, 6, 12))
    out.append(("graded 12 (D A D^-1, D from 1e-6 to 1e6)", d @ cg(12, 12) @ np.linalg.inv(d), set()))
    out.append(("zero 3", np.zeros((3, 3), complex), {"eigval"}))
    out.append(("identity 5", np.eye(5) + 0j, {"eigval", "nonsing"}))
    out.append(("rank 4 of 10", cg(10, 4) @ cg(4, 10), set()))
    out.append(("tall 7x4", cg(7, 4), {"rect"}))
    out.append(("wide 4x7", cg(4, 7), {"rect"}))
    return out


ENGINE = r'''
import io
import numpy as np
D = "%(dir)s/"
f = io.open(D + "in.txt")
lines = f.read().split("\n")
f.close()
out = io.open(D + "out.txt", "w")
def put(name, kind, a):
    if isinstance(a, (int, float, complex)):
        a = np.array([complex(a)], dtype=complex)
    sh = a.shape
    n = 1
    for d in sh:
        n *= d
    flat = a.reshape((n,))
    vals = []
    for k in range(n):
        z = complex(flat[k])
        vals.append(repr(z.real) + "," + repr(z.imag))
    out.write("%%s\t%%s\t%%s\t%%s\n" %% (name, kind, "x".join(str(d) for d in sh), " ".join(vals)))
k = 0
while k < len(lines) and lines[k]:
    name, m, n, real, nonsing, rect = lines[k].split("\t")
    m = int(m); n = int(n)
    vals = lines[k + 1].split()
    b = lines[k + 2].split()
    k += 3
    if real == "1":
        A = np.array([float(v) for v in vals]).reshape((m, n))
    else:
        A = np.array([complex(float(v.split(",")[0]), float(v.split(",")[1])) for v in vals], dtype=complex).reshape((m, n))
    bb = np.array([complex(float(v.split(",")[0]), float(v.split(",")[1])) for v in b], dtype=complex)
    def run(kind, fn):
        try:
            r = fn()
        except Exception as e:
            out.write("%%s\t%%s\tERROR\t%%s: %%s\n" %% (name, kind, type(e).__name__, e))
            return
        if isinstance(r, tuple):
            for i, x in enumerate(r):
                put(name, kind + str(i), x)
        else:
            put(name, kind, r)
    if rect != "1":
        run("eig", lambda: np.linalg.eig(A))
    run("qr", lambda: np.linalg.qr(A))
    run("svd", lambda: np.linalg.svd(A))
    run("pinv", lambda: np.linalg.pinv(A))
    if nonsing == "1":
        run("solve", lambda: np.linalg.solve(A, bb))
        run("inv", lambda: np.linalg.inv(A))
        run("det", lambda: np.linalg.det(A))
# np.roots: the eigenvalues of the companion matrix, as numpy computes them
POLYS = %(polys)r
for name, coeffs in POLYS:
    try:
        r = np.roots([complex(a, b) for a, b in coeffs])
        put(name, "roots", r)
    except Exception as e:
        out.write("%%s\troots\tERROR\t%%s: %%s\n" %% (name, type(e).__name__, e))
out.close()
print("DONE")
'''

# (name, coefficients highest power first, "separated" if numpy's roots are to be matched)
def polynomials():
    rng = np.random.default_rng(31)
    out = [("roots 1,2,3", np.poly([1.0, 2.0, 3.0]), True),
           ("roots of unity 5", np.array([1.0, 0, 0, 0, 0, -1.0]), True),
           ("complex coefficients 6", rng.standard_normal(7) + 1j * rng.standard_normal(7), True),
           ("random degree 20", rng.standard_normal(21), True),
           ("Wilkinson 8 (roots 1..8)", np.poly(np.arange(1.0, 9.0)), False),
           ("triple root at 1", np.poly([1.0, 1.0, 1.0, 2.0]), False),
           ("trailing zero (a root at 0)", np.array([1.0, -3.0, 2.0, 0.0]), True)]
    return out



# ---------------------------------------------------------------------------
# numpy's API (26 Nov 2026, LAPACK step 2): numpy's default shapes (qr's
# mode='reduced', svd's full_matrices=True), real results for real input (the
# d routines), eigh, eigvalsh, cholesky, slogdet, lstsq (gelsd, with rcond),
# pinv's rcond/rtol, matrix_rank's tol, cond, polyfit (lstsq on a scaled
# Vandermonde matrix), and numpy.linalg.LinAlgError -- each case evaluated by
# the engine and by this CPython's numpy.
#   close  dtype kind, shape and every value as numpy's (to 1e-9 of the largest)
#   qr     numpy's shapes and dtype; Q orthonormal, R upper triangular, QR = A
#   svd    numpy's shapes and dtype; singular values as numpy's; U and V
#          orthonormal; U S V^H = A
#   eigh   eigenvalues as numpy's; A v = w v; v orthonormal
#   error  the same exception class (LinAlgError is also a ValueError)

API_CASES = [
    ("qr real, reduced (default)", "np.linalg.qr(Ar)", "qr"),
    ("qr real, complete", "np.linalg.qr(Ar, mode='complete')", "qr"),
    ("qr real, r", "np.linalg.qr(Ar, mode='r')", "qr"),
    ("qr wide real", "np.linalg.qr(Ar.transpose())", "qr"),
    ("qr complex, reduced", "np.linalg.qr(Ac)", "qr"),
    ("qr complex, complete", "np.linalg.qr(Ac, mode='complete')", "qr"),
    ("svd real, full (default)", "np.linalg.svd(Ar)", "svd"),
    ("svd real, economy", "np.linalg.svd(Ar, full_matrices=False)", "svd"),
    ("svd wide real, full", "np.linalg.svd(Ar.transpose())", "svd"),
    ("svd complex, full", "np.linalg.svd(Ac)", "svd"),
    ("svd values only", "np.linalg.svd(Ac, compute_uv=False)", "close"),
    ("svdvals", "np.linalg.svdvals(Ar)", "close"),
    ("eigh real", "np.linalg.eigh(Spd)", "eigh"),
    ("eigh complex Hermitian", "np.linalg.eigh(Hpd)", "eigh"),
    ("eigh lower triangle of a non-symmetric matrix", "np.linalg.eigh(Sq)", "eigh"),
    ("eigh upper triangle", "np.linalg.eigh(Sq, UPLO='U')", "eigh"),
    ("eigvalsh", "np.linalg.eigvalsh(Hpd)", "close"),
    ("cholesky real", "np.linalg.cholesky(Spd)", "close"),
    ("cholesky complex", "np.linalg.cholesky(Hpd)", "close"),
    ("cholesky upper", "np.linalg.cholesky(Spd, upper=True)", "close"),
    ("slogdet real", "np.linalg.slogdet(Sq)", "close"),
    ("slogdet complex", "np.linalg.slogdet(Sc)", "close"),
    ("slogdet singular", "np.linalg.slogdet(Sing)", "close"),
    ("det real is real", "np.linalg.det(Sq)", "close"),
    ("det complex", "np.linalg.det(Sc)", "close"),
    ("det of [[1,2],[3,4]], numpy's value", "np.linalg.det(np.array([[1.0, 2.0], [3.0, 4.0]]))", "close"),
    ("inv real is real", "np.linalg.inv(Sq)", "close"),
    ("inv complex", "np.linalg.inv(Sc)", "close"),
    ("solve real vector", "np.linalg.solve(Sq, Bq)", "close"),
    ("solve real matrix", "np.linalg.solve(Sq, np.concatenate((Bq.reshape((4, 1)), Bq.reshape((4, 1)) * 2.0), axis=1))", "close"),
    ("solve complex a, real b", "np.linalg.solve(Sc, Bq)", "close"),
    ("lstsq real", "np.linalg.lstsq(Ar, Bv)", "close"),
    ("lstsq real, 2-D b", "np.linalg.lstsq(Ar, Bm)", "close"),
    ("lstsq complex", "np.linalg.lstsq(Ac, Bc)", "close"),
    ("lstsq rank-deficient (no residuals)", "np.linalg.lstsq(Sing, np.array([1.0, 2.0, 3.0]))", "close"),
    ("lstsq rcond", "np.linalg.lstsq(Ar, Bv, rcond=0.5)", "close"),
    ("pinv default", "np.linalg.pinv(Ar)", "close"),
    ("pinv rcond", "np.linalg.pinv(Ar, rcond=0.5)", "close"),
    ("pinv rtol=None", "np.linalg.pinv(Ar, rtol=None)", "close"),
    ("pinv complex", "np.linalg.pinv(Ac)", "close"),
    ("matrix_rank", "np.linalg.matrix_rank(Ar)", "close"),
    ("matrix_rank singular", "np.linalg.matrix_rank(Sing)", "close"),
    ("matrix_rank tol", "np.linalg.matrix_rank(Ar, tol=1e3)", "close"),
    ("cond", "np.linalg.cond(Sq)", "close"),
    ("polyfit cubic", "np.polyfit(px, py, 3)", "close"),
    ("polyfit weighted", "np.polyfit(px, py, 2, w=pw)", "close"),
    ("polyfit full", "np.polyfit(px, py, 3, full=True)", "close"),
    ("polyfit 2-D y", "np.polyfit(px, py2, 2)", "close"),
    ("polyfit degree 0", "np.polyfit(px, py, 0)", "close"),
    ("polyfit degree 9 (numpy's scaling)", "np.polyfit(px, py, 9)", "close"),
    ("inv singular", "np.linalg.inv(Sing)", "error"),
    ("solve singular", "np.linalg.solve(Sing, np.array([1.0, 2.0, 3.0]))", "error"),
    ("cholesky not positive definite", "np.linalg.cholesky(-Spd)", "error"),
    ("svd hermitian refused", "np.linalg.svd(Spd, hermitian=True)", "error-ours"),
    ("qr raw refused", "np.linalg.qr(Ar, mode='raw')", "error-ours"),
    ("polyfit cov refused", "np.polyfit(px, py, 2, cov=True)", "error-ours"),
]


def api_inputs():
    rng = np.random.default_rng(99)
    m = rng.standard_normal((4, 4))
    h = rng.standard_normal((4, 4)) + 1j * rng.standard_normal((4, 4))
    px = np.linspace(0.0, 1.0, 12)
    return {
        "Ar": rng.standard_normal((5, 3)),
        "Ac": rng.standard_normal((5, 3)) + 1j * rng.standard_normal((5, 3)),
        "Sq": rng.standard_normal((4, 4)),
        "Sc": rng.standard_normal((4, 4)) + 1j * rng.standard_normal((4, 4)),
        "Spd": m @ m.T + 4 * np.eye(4),
        "Hpd": h @ h.conj().T + 4 * np.eye(4),
        "Sing": np.array([[1.0, 2.0, 3.0], [0.0, 0.0, 0.0], [4.0, 5.0, 6.0]]),
        "Bq": rng.standard_normal(4),
        "Bv": rng.standard_normal(5),
        "Bm": rng.standard_normal((5, 2)),
        "Bc": rng.standard_normal(5) + 1j * rng.standard_normal(5),
        "px": px,
        "py": np.cos(3 * px) + 0.01 * rng.standard_normal(12),
        "py2": np.stack([np.cos(3 * px), np.sin(2 * px)], axis=1),
        "pw": 1.0 + px,
    }


API_ENGINE = r"""
import io
import numpy as np
D = "%(dir)s/"
INPUTS = %(inputs)r
for k, (shape, cplx, vals) in INPUTS.items():
    if cplx:
        a = np.array([complex(float(r), float(i)) for r, i in vals], dtype=complex)
    else:
        a = np.array([float(v) for v in vals])
    globals()[k] = a.reshape(tuple(shape)) if len(shape) == 2 else a
KIND = {66: "u", 98: "i", 72: "u", 104: "i", 105: "i", 100: "f", 99: "c"}
def ser(r):
    if isinstance(r, tuple):
        return ["T", [ser(e) for e in r]]
    if hasattr(r, "shape"):
        n = 1
        for d in r.shape:
            n *= d
        flat = r.reshape((n,)) if n else r
        vals = [[repr(complex(flat[k]).real), repr(complex(flat[k]).imag)] for k in range(n)]
        return ["A", KIND.get(int(r.dtype), "?"), list(r.shape), vals]
    if isinstance(r, bool):
        return ["S", "b", [[repr(float(r)), "0.0"]]]
    if isinstance(r, int):
        return ["S", "i", [[repr(float(r)), "0.0"]]]
    z = complex(r)
    return ["S", "c" if isinstance(r, complex) else "f", [[repr(z.real), repr(z.imag)]]]
out = io.open(D + "api.txt", "w")
for name, code, kind in %(cases)r:
    try:
        r = ser(eval(code))
    except Exception as e:
        r = ["E", type(e).__name__, isinstance(e, ValueError)]
    out.write(name + "\t" + repr(r) + "\n")
out.close()
print("DONE")
"""


def _np_ser(r):
    """numpy's answer in the engine's form"""
    if isinstance(r, tuple) or type(r).__name__.endswith("Result"):
        return ["T", [_np_ser(e) for e in tuple(r)]]
    if isinstance(r, np.ndarray):
        kind = {"b": "u", "i": "i", "u": "u", "f": "f", "c": "c"}[r.dtype.kind]
        return ["A", kind, list(r.shape), [[repr(complex(v).real), repr(complex(v).imag)] for v in r.ravel()]]
    if isinstance(r, (bool, np.bool_)):
        return ["S", "b", [[repr(float(r)), "0.0"]]]
    if isinstance(r, (int, np.integer)):
        return ["S", "i", [[repr(float(r)), "0.0"]]]
    z = complex(r)
    return ["S", "c" if isinstance(r, (complex, np.complexfloating)) else "f", [[repr(z.real), repr(z.imag)]]]


def _arr_of(r):
    """an engine or numpy serialisation of an array, as numpy"""
    vals = [complex(float(a), float(b)) for a, b in r[3]]
    a = np.array(vals, dtype=complex).reshape(r[2]) if r[2] else np.array(vals, dtype=complex)
    return a if r[1] == "c" else a.real


def _close(g, w, path=""):
    """'' if the engine's g matches numpy's w (dtype kind, shape, values), else why"""
    if g[0] != w[0]:
        return "%s: %s, numpy %s" % (path or "result", g[0], w[0])
    if g[0] == "T":
        if len(g[1]) != len(w[1]):
            return "%s: %d items, numpy %d" % (path or "result", len(g[1]), len(w[1]))
        for k, (a, b) in enumerate(zip(g[1], w[1])):
            why = _close(a, b, "%s[%d]" % (path, k))
            if why:
                return why
        return ""
    if g[1] != w[1] and not (g[0] == "S" and {g[1], w[1]} <= {"i", "f", "b"}):
        return "%s: dtype kind %s, numpy %s" % (path or "result", g[1], w[1])
    if g[0] == "A" and list(g[2]) != list(w[2]):
        return "%s: shape %s, numpy %s" % (path or "result", g[2], w[2])
    gv = [complex(float(a), float(b)) for a, b in g[-1]]
    wv = [complex(float(a), float(b)) for a, b in w[-1]]
    scale = max([abs(v) for v in wv if np.isfinite(v)] + [1.0])
    for a, b in zip(gv, wv):
        if not np.isfinite(b) or not np.isfinite(a):
            if not (np.isnan(a) and np.isnan(b)) and a != b:
                return "%s: %r, numpy %r" % (path or "result", a, b)
        elif abs(a - b) > 1e-9 * scale:
            return "%s: %r, numpy %r" % (path or "result", a, b)
    return ""


def _first_arg(code):
    """the text of a call's first argument: "f(Ar.transpose(), x)" -> "Ar.transpose()" """
    i = code.index("(") + 1
    depth = 0
    for j in range(i, len(code)):
        c = code[j]
        if c in "([":
            depth += 1
        elif c in ")]":
            if depth == 0:
                return code[i:j]
            depth -= 1
        elif c == "," and depth == 0:
            return code[i:j]
    raise ValueError(code)


def api_checks(work, fails):
    inputs = api_inputs()
    enc = {}
    for k, v in inputs.items():
        cplx = np.iscomplexobj(v)
        flat = v.ravel()
        enc[k] = (list(v.shape), cplx, [(repr(float(z.real)), repr(float(z.imag))) for z in flat] if cplx
                  else [repr(float(z)) for z in flat])
    d = work.replace("\\", "/")
    with open(os.path.join(work, "api.py"), "w") as f:
        f.write(API_ENGINE % {"dir": d, "inputs": enc, "cases": API_CASES})
    r = subprocess.run([BIN, "--port", str(PORT), "-run", os.path.join(work, "api.py")], capture_output=True,
                       text=True, env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=900)
    if "DONE" not in r.stdout:
        fails.append("the numpy-API engine script did not finish (exit %d): %s%s"
                     % (r.returncode, r.stdout[-800:], r.stderr[-400:]))
        return 0
    got = {}
    with open(os.path.join(work, "api.txt")) as f:
        for line in f:
            name, rep = line.rstrip("\n").split("\t", 1)
            got[name] = eval(rep)
    ns = dict(inputs, np=np)
    checks = 0
    for name, code, kind in API_CASES:
        checks += 1
        g = got.get(name)
        if g is None:
            fails.append("%s: no result" % name)
            continue
        try:
            want = eval(code, ns)
            werr = None
        except Exception as e:
            want, werr = None, e
        if kind in ("error", "error-ours"):
            if g[0] != "E":
                fails.append("%s: returned a result, %s" % (name, "numpy raises %s" % type(werr).__name__
                                                             if werr else "it must be refused"))
            elif kind == "error" and (g[1] != type(werr).__name__ or not g[2]):
                fails.append("%s: raised %s, numpy %s (a ValueError: %s)"
                             % (name, g[1], type(werr).__name__ if werr else "nothing", g[2]))
            elif kind == "error-ours" and g[1] != "NotImplementedError":
                fails.append("%s: raised %s, want NotImplementedError" % (name, g[1]))
            continue
        if g[0] == "E":
            fails.append("%s: raised %s" % (name, g[1]))
            continue
        w = _np_ser(want)
        if kind == "close":
            why = _close(g, w)
            if why:
                fails.append("%s: %s" % (name, why))
            continue
        A = np.asarray(eval(_first_arg(code), ns))
        tol = 200 * max(A.shape) * EPS * max(np.linalg.norm(A), 1.0)
        if kind == "qr":
            parts = g[1] if g[0] == "T" else [g]
            wparts = w[1] if w[0] == "T" else [w]
            if [p[2] for p in parts] != [p[2] for p in wparts] or [p[1] for p in parts] != [p[1] for p in wparts]:
                fails.append("%s: shapes/dtypes %s, numpy %s" % (name, [(p[1], p[2]) for p in parts],
                                                                   [(p[1], p[2]) for p in wparts]))
                continue
            R = _arr_of(parts[-1])
            if np.linalg.norm(np.tril(R, -1)) > tol:
                fails.append("%s: R is not upper triangular" % name)
            if len(parts) == 2:
                Q = _arr_of(parts[0])
                if np.linalg.norm(Q.conj().T @ Q - np.eye(Q.shape[1])) > tol:
                    fails.append("%s: Q is not orthonormal" % name)
                k = min(Q.shape[1], R.shape[0])
                if np.linalg.norm(Q[:, :k] @ R[:k] - A) > tol:
                    fails.append("%s: QR is not A" % name)
        elif kind == "svd":
            U, S, Vh = (_arr_of(p) for p in g[1])
            if [p[2] for p in g[1]] != [p[2] for p in w[1]] or [p[1] for p in g[1]] != [p[1] for p in w[1]]:
                fails.append("%s: shapes/dtypes %s, numpy %s" % (name, [(p[1], p[2]) for p in g[1]],
                                                                   [(p[1], p[2]) for p in w[1]]))
                continue
            why = _close(g[1][1], w[1][1], "S")
            if why:
                fails.append("%s: %s" % (name, why))
            k = len(S)
            if np.linalg.norm(U.conj().T @ U - np.eye(U.shape[1])) > tol or \
               np.linalg.norm(Vh @ Vh.conj().T - np.eye(Vh.shape[0])) > tol:
                fails.append("%s: U or V not orthonormal" % name)
            if np.linalg.norm((U[:, :k] * S) @ Vh[:k] - A) > tol:
                fails.append("%s: U S V^H is not A" % name)
        elif kind == "eigh":
            why = _close(g[1][0], w[1][0], "w")
            if why:
                fails.append("%s: %s" % (name, why))
                continue
            wv, V = _arr_of(g[1][0]), _arr_of(g[1][1])
            if [p[1] for p in g[1]] != [p[1] for p in w[1]]:
                fails.append("%s: dtypes %s, numpy %s" % (name, [p[1] for p in g[1]], [p[1] for p in w[1]]))
            uplo = "U" if "UPLO='U'" in code else "L"
            H = np.tril(A) + np.tril(A, -1).conj().T if uplo == "L" else np.triu(A) + np.triu(A, 1).conj().T
            if np.linalg.norm(H @ V - V * wv) > tol or np.linalg.norm(V.conj().T @ V - np.eye(len(wv))) > tol:
                fails.append("%s: A v = w v or orthonormality fails" % name)
    return checks

def fmt(z):
    z = complex(z)
    return repr(z.real) + "," + repr(z.imag)


def main():
    work = tempfile.mkdtemp(prefix="femm_linalg_")
    mats = matrices()
    rng = np.random.default_rng(7)
    rhs = {}
    try:
        d = work.replace("\\", "/")
        with open(os.path.join(work, "in.txt"), "w") as f:
            for name, A, tags in mats:
                m, n = A.shape
                b = rng.standard_normal(m) + 1j * rng.standard_normal(m)
                rhs[name] = b
                real = "real" in tags
                f.write("%s\t%d\t%d\t%d\t%d\t%d\n" % (name, m, n, real, "nonsing" in tags, "rect" in tags))
                f.write(" ".join(repr(float(v)) for v in A.ravel()) if real else " ".join(fmt(v) for v in A.ravel()))
                f.write("\n" + " ".join(fmt(v) for v in b) + "\n")
        polys = polynomials()
        with open(os.path.join(work, "s.py"), "w") as f:
            f.write(ENGINE % {"dir": d, "polys": [(nm, [(complex(c).real, complex(c).imag) for c in p])
                                                   for nm, p, _ in polys]})
        r = subprocess.run([BIN, "--port", str(PORT), "-run", os.path.join(work, "s.py")], capture_output=True,
                           text=True, env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=900)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
            sys.exit(1)
        res = {}
        with open(os.path.join(work, "out.txt")) as f:
            for line in f:
                name, kind, shape, data = line.rstrip("\n").split("\t", 3)
                if shape == "ERROR":
                    res[(name, kind)] = ("ERROR", data)
                    continue
                sh = tuple(int(x) for x in shape.split("x"))
                vals = [complex(float(p.split(",")[0]), float(p.split(",")[1])) for p in data.split()] if data else []
                res[(name, kind)] = np.array(vals, complex).reshape(sh)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    fails = []
    checks = 0
    nrm = lambda x: np.linalg.norm(x)

    def need(name, kind):
        v = res.get((name, kind))
        if v is None:
            fails.append("%s: no %s result" % (name, kind))
        elif isinstance(v, tuple):
            fails.append("%s: %s raised %s" % (name, kind, v[1]))
            return None
        return v

    def ok(name, what, err, bound):
        nonlocal checks
        checks += 1
        if not (err <= bound):
            fails.append("%s: %s %.3g, allowed %.3g" % (name, what, err, bound))

    for name, A, tags in mats:
        m, n = A.shape
        tol = 200 * max(m, n) * EPS
        An = max(nrm(A), np.finfo(float).tiny)
        # ---- eig
        if "rect" not in tags:
            w, V = need(name, "eig0"), need(name, "eig1")
            if w is not None and V is not None:
                w = w.reshape(-1)
                if w.shape[0] != n or V.shape != (n, n):
                    fails.append("%s: eig shapes %s and %s" % (name, w.shape, V.shape))
                else:
                    worst = 0.0
                    for i in range(n):
                        v = V[:, i]
                        vn = nrm(v)
                        if vn == 0:
                            worst = np.inf
                            break
                        worst = max(worst, nrm(A @ v - w[i] * v) / (An * vn))
                    ok(name, "eig residual |Av - wv|/(|A||v|)", worst, tol)
                    if "eigval" in tags:
                        ref = list(np.linalg.eigvals(A))
                        dev = 0.0
                        for x in w:               # nearest-match, each numpy value used once
                            j = min(range(len(ref)), key=lambda k: abs(ref[k] - x))
                            dev = max(dev, abs(ref.pop(j) - x))
                        ok(name, "eigenvalues against numpy, |dw|/|A|", dev / An, tol)
        # ---- qr
        Q, R = need(name, "qr0"), need(name, "qr1")
        if Q is not None and R is not None:
            if Q.shape[0] != m or R.shape[1] != n or Q.shape[1] != R.shape[0]:
                fails.append("%s: qr shapes %s and %s" % (name, Q.shape, R.shape))
            else:
                ok(name, "qr |QR - A|/|A|", nrm(Q @ R - A) / An, tol)
                ok(name, "qr |Q^H Q - I|", nrm(Q.conj().T @ Q - np.eye(Q.shape[1])), tol)
                ok(name, "qr below-diagonal of R / |A|", nrm(np.tril(R, -1)) / An, tol)
        # ---- svd
        U, S, Vh = need(name, "svd0"), need(name, "svd1"), need(name, "svd2")
        if U is not None and S is not None and Vh is not None:
            S = S.reshape(-1)
            k = S.shape[0]
            # numpy's default, full_matrices=True: U is m x m, V^H n x n
            if U.shape != (m, m) or Vh.shape != (n, n):
                fails.append("%s: svd shapes %s %s %s, numpy's (%d, %d) (%d,) (%d, %d)"
                             % (name, U.shape, S.shape, Vh.shape, m, m, k, n, n))
            else:
                ok(name, "svd |U S V^H - A|/|A|", nrm((U[:, :k] * S.real) @ Vh[:k] - A) / An, tol)
                ok(name, "svd |U^H U - I|", nrm(U.conj().T @ U - np.eye(m)), tol)
                ok(name, "svd |V^H V - I|", nrm(Vh @ Vh.conj().T - np.eye(n)), tol)
                ok(name, "svd singular values imaginary part / |A|", nrm(S.imag) / An, 0.0)
                s = S.real
                ok(name, "svd singular values descending (largest rise / |A|)",
                   max([0.0] + list(np.diff(s))) / An, tol)
                ok(name, "svd singular values non-negative (most negative / |A|)", max(0.0, -s.min()) / An, 0.0)
                ref = np.linalg.svd(A, compute_uv=False)
                ok(name, "singular values against numpy, |ds|/|A|", nrm(s[:len(ref)] - ref) / An, tol)
        # ---- pinv: the Moore-Penrose conditions
        X = need(name, "pinv")
        if X is not None:
            if X.shape != (n, m):
                fails.append("%s: pinv shape %s" % (name, X.shape))
            else:
                # The Moore-Penrose conditions hold only to about eps * cond(A),
                # whatever the algorithm: numpy's own pinv of "non-normal 5"
                # (cond 6e10) misses AXA = A by 1e-6. So each condition is
                # judged against numpy's pinv of the same matrix -- within the
                # tolerance, or within 10 times numpy's own miss.
                P = np.linalg.pinv(A)
                Pn = max(nrm(P), np.finfo(float).tiny)
                Xn = max(nrm(X), np.finfo(float).tiny)
                for what, mine, theirs, scale in (
                        ("pinv |AXA - A|/|A|", nrm(A @ X @ A - A) / An, nrm(A @ P @ A - A) / An, 1.0),
                        ("pinv |XAX - X|/|X|", nrm(X @ A @ X - X) / Xn, nrm(P @ A @ P - P) / Pn, max(1.0, An * Xn)),
                        ("pinv |(AX)^H - AX|", nrm((A @ X).conj().T - A @ X), nrm((A @ P).conj().T - A @ P), max(1.0, An * Xn)),
                        ("pinv |(XA)^H - XA|", nrm((X @ A).conj().T - X @ A), nrm((P @ A).conj().T - P @ A), max(1.0, An * Xn))):
                    ok(name, what + " (numpy's: %.3g)" % theirs, mine, max(tol * 10 * scale, 10 * theirs))
        # ---- solve, inv, det
        if "nonsing" in tags:
            b = rhs[name]
            x = need(name, "solve")
            if x is not None:
                x = x.reshape(-1)
                ok(name, "solve backward error |Ax-b|/(|A||x|+|b|)", nrm(A @ x - b) / (An * nrm(x) + nrm(b)), tol)
            Xi = need(name, "inv")
            if Xi is not None:
                ok(name, "inv |AX - I|/(|A||X|)", nrm(A @ Xi - np.eye(n)) / (An * nrm(Xi)), tol)
            dt = need(name, "det")
            if dt is not None:
                dt = complex(dt.reshape(-1)[0])
                ref = np.linalg.det(A)
                cond = np.linalg.cond(A)
                if not np.isfinite(ref):
                    # an overflow: each component infinite where numpy's is, with
                    # its sign (and finite where numpy's is finite)
                    same_inf = all((np.isinf(x) == np.isinf(y)) and (not np.isinf(y) or np.sign(x) == np.sign(y))
                                   for x, y in ((dt.real, ref.real), (dt.imag, ref.imag)))
                    ok(name, "det overflows as numpy's does (%r, numpy %r)" % (dt, complex(ref)), 0.0 if same_inf else 1.0, 0.0)
                elif cond * EPS >= 1:
                    # numerically singular: the data do not determine det, and
                    # numpy's own answer depends on its BLAS kernels -- exactly 0
                    # with OpenBLAS 0.3.34 on AVX2 for non-normal 15, whose exact
                    # det (prod(diag(t)), by construction) is 24.6, and 3e43 for
                    # non-normal 30's 7.2. Only a finite answer is asked for
                    # (the Ubuntu release-5.0 pass, 27 Nov 2026).
                    ok(name, "det of a numerically singular matrix is finite (%r)" % (dt,),
                       0.0 if np.isfinite(dt) else 1.0, 0.0)
                elif ref != 0:
                    ok(name, "det against numpy, relative", abs(dt - ref) / abs(ref), tol * max(1.0, cond))
                else:
                    ok(name, "det against numpy, absolute", abs(dt - ref), tol)

    # ---- numpy's API (step 2)
    work2 = tempfile.mkdtemp(prefix="femm_linalg_api_")
    try:
        checks += api_checks(work2, fails)
    finally:
        shutil.rmtree(work2, ignore_errors=True)

    # ---- np.roots
    for name, p, separated in polys:
        r = need(name, "roots")
        if r is None:
            continue
        r = r.reshape(-1)
        ref = np.roots(p)
        if len(r) != len(ref):
            fails.append("%s: %d roots, numpy %d" % (name, len(r), len(ref)))
            continue
        # backward error of each root: |p(r)| against the size of its terms
        n = len(p) - 1
        worst = 0.0
        for x in r:
            terms = [complex(c) * x ** (n - k) for k, c in enumerate(p)]
            scale = sum(abs(t) for t in terms)
            worst = max(worst, abs(sum(terms)) / scale if scale > 0 else 0.0)
        ok(name, "roots backward error |p(r)|/sum|c_k r^k|", worst, 1000 * n * EPS)
        if separated:
            left = list(ref)
            dev = 0.0
            for x in r:
                j = min(range(len(left)), key=lambda k: abs(left[k] - x))
                dev = max(dev, abs(left.pop(j) - x) / max(1.0, abs(x)))
            ok(name, "roots against numpy's", dev, 1000 * n * EPS)

    if fails:
        print("ComplexLinalg FAIL: %d of %d checks" % (len(fails), checks))
        for x in fails:
            print("  " + x)
        sys.exit(1)
    print("ComplexLinalg OK: %d checks on %d matrices (to n = 50; Hermitian, non-normal, nearly defective, "
          "clustered, graded, scaled 1e+-150, rank-deficient, rectangular): eig, qr, svd, solve, inv, det and "
          "pinv backward stable to 200 n eps, eigenvalues and singular values equal to numpy's; np.roots of %d polynomials (Wilkinson's, a triple root) backward stable; numpy's API (qr/svd default shapes, real results for real input, eigh, cholesky, slogdet, lstsq, pinv, matrix_rank, cond, polyfit, LinAlgError) as numpy" % (checks, len(mats), len(polys)))


if __name__ == "__main__":
    main()
