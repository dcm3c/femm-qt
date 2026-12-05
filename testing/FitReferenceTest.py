# FitReferenceTest.py -- the scripts' curve fitting and smoothing against independent
# references: NIST's certified results and GCVSPL (CPython; drives femm_headless).
#
# NIST's Statistical Reference Datasets for nonlinear regression: 27 problems,
# lower to higher difficulty, each with two starting points and parameters
# certified to 11 digits (testing/nist_strd/, vendored). Each is fitted with
# scipy.optimize.curve_fit at its defaults, in the engine and in CPython's
# scipy, and scored as NIST scores a fit: the log relative error (LRE, correct
# significant digits) of the worst parameter against the certified value. A
# fit fails the row only where scipy reaches 4 digits and the engine does not;
# what scipy's own default fit cannot do from a given start is reported, not
# failed.
#
# And scipy.interpolate.make_smoothing_spline:
#   - against GCVSPL (Woltring's Fortran generalized cross-validation
#     smoothing spline): the data and GCVSPL's values that scipy's own test
#     uses (scipy/interpolate/tests/data/gcvspl.npz, read from the reference
#     Python's scipy), within scipy's tolerance, 1e-4;
#   - against CPython's make_smoothing_spline: with lam given, to 1e-7
#     relative (the banded solve of X + lam wE is ill-conditioned as lam
#     grows -- 3e-9 apart at lam = 100 -- and LAPACK's elimination rounds
#     differently from the engine's); with lam chosen by GCV, to 1e-4 like
#     GCVSPL (the GCV function is flat at its minimum, so rounding moves the
#     bounded search's stopping point: 2e-6 apart); errors by message;
#   - scipy.linalg.cholesky_banded and cho_solve_banded, which it uses, to
#     1e-13.
#
# Usage:  python3 FitReferenceTest.py [path-to-femm_headless] [-v]

import math, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

ARGS = [a for a in sys.argv[1:] if a != "-v"]
VERBOSE = "-v" in sys.argv[1:]
BIN = os.path.abspath(ARGS[0] if ARGS else _default_engine("femm_headless"))
PORT = 48170
DATA = os.path.join(HERE, "nist_strd")

try:
    import numpy as np
    from scipy import optimize
except Exception as e:
    print("FitReference SKIP (needs numpy and scipy in the Python that runs the suite: %s)" % e)
    sys.exit(0)

# NIST's models, as written in each file; Nelson's is for log(y), against two
# predictors (x[0], x[1]). Shared by both interpreters.
SHARED = r'''
PI = 3.141592653589793
EXP3 = "b1*np.exp(-b2*x) + b3*np.exp(-b4*x) + b5*np.exp(-b6*x)"
GAUSS = "b1*np.exp(-b2*x) + b3*np.exp(-(x-b4)**2/b5**2) + b6*np.exp(-(x-b7)**2/b8**2)"
RAT33 = "(b1+b2*x+b3*x**2+b4*x**3)/(1+b5*x+b6*x**2+b7*x**3)"
MODELS = {
    "Misra1a": (2, "b1*(1-np.exp(-b2*x))"),
    "Chwirut2": (3, "np.exp(-b1*x)/(b2+b3*x)"),
    "Chwirut1": (3, "np.exp(-b1*x)/(b2+b3*x)"),
    "Lanczos3": (6, EXP3),
    "Gauss1": (8, GAUSS),
    "Gauss2": (8, GAUSS),
    "DanWood": (2, "b1*x**b2"),
    "Misra1b": (2, "b1*(1-(1+b2*x/2)**(-2))"),
    "Kirby2": (5, "(b1 + b2*x + b3*x**2)/(1 + b4*x + b5*x**2)"),
    "Hahn1": (7, RAT33),
    "Nelson": (3, "b1 - b2*x[0]*np.exp(-b3*x[1])"),
    "MGH17": (5, "b1 + b2*np.exp(-x*b4) + b3*np.exp(-x*b5)"),
    "Lanczos1": (6, EXP3),
    "Lanczos2": (6, EXP3),
    "Gauss3": (8, GAUSS),
    "Misra1c": (2, "b1*(1-(1+2*b2*x)**(-0.5))"),
    "Misra1d": (2, "b1*b2*x*((1+b2*x)**(-1))"),
    "Roszman1": (4, "b1 - b2*x - np.arctan(b3/(x-b4))/PI"),
    "ENSO": (9, "b1 + b2*np.cos(2*PI*x/12) + b3*np.sin(2*PI*x/12) + b5*np.cos(2*PI*x/b4)"
                " + b6*np.sin(2*PI*x/b4) + b8*np.cos(2*PI*x/b7) + b9*np.sin(2*PI*x/b7)"),
    "MGH09": (4, "b1*(x**2+x*b2)/(x**2+x*b3+b4)"),
    "Thurber": (7, RAT33),
    "BoxBOD": (2, "b1*(1-np.exp(-b2*x))"),
    "Rat42": (3, "b1/(1+np.exp(b2-b3*x))"),
    "MGH10": (3, "b1*np.exp(b2/(x+b3))"),
    "Eckerle4": (3, "(b1/b2)*np.exp(-0.5*((x-b3)/b2)**2)"),
    "Rat43": (4, "b1/((1+np.exp(b2-b3*x))**(1/b4))"),
    "Bennett5": (3, "b1*(b2+x)**(-1/b3)"),
}

def model(name):
    n, expr = MODELS[name]
    args = ", ".join(["b%d" % (k + 1) for k in range(n)])
    ns = {"np": np, "PI": PI}
    exec("def f(x, %s):\n    return %s\n" % (args, expr), ns)
    return ns["f"]

def fit_all(cases, out):
    # cases: (name, start number, x, y, p0); x is a list, or a pair of lists
    for name, st, x, y, p0 in cases:
        f = model(name)
        xa = np.array(x)
        ya = np.array(y)
        try:
            p, cov = optimize.curve_fit(f, xa, ya, p0=p0)
            res = " ".join([repr(float(v)) for v in p])
        except Exception as e:
            res = "ERR " + type(e).__name__
        out.write("%s|%d|%s\n" % (name, st, res))
'''


def read_dat(name):
    """(starts [[s1...], [s2...]], certified [...], x, y) from a NIST .dat file."""
    lines = open(os.path.join(DATA, name + ".dat")).read().splitlines()
    s1, s2, cert = [], [], []
    for l in lines:
        m = re.match(r"\s*b(\d+)\s*=\s*(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$", l)
        if m:
            s1.append(float(m.group(2))); s2.append(float(m.group(3)))
            cert.append(float(m.group(4)))
    k = max(i for i, l in enumerate(lines) if l.startswith("Data:"))
    cols = lines[k].split()[1:]
    rows = [[float(v) for v in l.split()] for l in lines[k + 1:] if l.strip()]
    y = [r[0] for r in rows]
    if len(cols) == 3:                       # Nelson: log(y) against x1, x2
        x = [[r[1] for r in rows], [r[2] for r in rows]]
        y = [math.log(v) for v in y]
    else:
        x = [r[1] for r in rows]
    return [s1, s2], cert, x, y


def lre(est, cert):
    """NIST's log relative error, the worst over the parameters, capped at 11."""
    worst = 11.0
    for e, c in zip(est, cert):
        if not math.isfinite(e):
            return 0.0
        d = abs(e - c) / abs(c) if c != 0 else abs(e)
        v = 11.0 if d == 0 else min(11.0, -math.log10(d))
        worst = min(worst, max(v, 0.0))
    return worst


# The smoothing spline cases, run alike by both interpreters. Each line:
# SP|label|kind|values (kind: gcvspl, lam, gcv, chol, err).
SPLINE = r'''
def spline_cases(GX, GY, out):
    from scipy.interpolate import make_smoothing_spline
    from scipy.linalg import cholesky_banded, cho_solve_banded

    def L(v):
        return " ".join([repr(float(t)) for t in np.array(v).flatten().tolist()])

    def put(label, kind, fn):
        try:
            r = L(fn())
        except Exception as e:
            r = "ERR " + type(e).__name__ + ": " + str(e)
        out.write("SP|%s|%s|%s\n" % (label, kind, r))

    x = np.array(GX)
    y = np.array(GY)
    pts = np.array([-1.9, -1.5, -0.3, 0.0, 0.7, 1.2, 1.9])
    put("GCV at the data", "gcvspl", lambda: make_smoothing_spline(x, y)(x))
    for lam in (0.0, 1e-6, 1e-3, 0.1, 1.0, 10.0, 100.0):
        put("lam=%r" % lam, "lam", lambda: make_smoothing_spline(x, y, lam=lam)(pts))
        put("lam=%r, derivative" % lam, "lam", lambda: make_smoothing_spline(x, y, lam=lam).derivative()(pts))
    w = np.array([1.0 + (k % 3) for k in range(len(GX))])
    put("weights, GCV", "gcv", lambda: make_smoothing_spline(x, y, w=w)(pts))
    put("weights, lam=0.5", "lam", lambda: make_smoothing_spline(x, y, w=w, lam=0.5)(pts))
    Y2 = np.array([[a, 2 * a + 1] for a in GY])
    put("2-D y, lam=0.5", "lam", lambda: make_smoothing_spline(x, Y2, lam=0.5)(pts))
    put("2-D y, GCV", "gcv", lambda: make_smoothing_spline(x, Y2)(pts))
    put("2-D y on axis 1, lam=0.5", "lam", lambda: make_smoothing_spline(x, Y2.transpose(), lam=0.5, axis=1)(pts))
    put("five points", "lam", lambda: make_smoothing_spline(np.array([0.0, 1.0, 2.0, 3.0, 4.0]),
                                                           np.array([1.0, 3.0, 2.0, 5.0, 4.0]), lam=0.2)(pts))
    put("descending x", "err", lambda: make_smoothing_spline(x[::-1], y))
    put("four points", "err", lambda: make_smoothing_spline(x[:4], y[:4]))
    put("zero weight", "err", lambda: make_smoothing_spline(x, y, w=np.zeros(len(GX))))
    put("negative lam", "err", lambda: make_smoothing_spline(x, y, lam=-1.0))
    A = np.array([[0.0, 0.0, 1.0, 1.0, 0.5], [0.0, 2.0, 2.0, 2.0, 1.0], [4.0, 5.0, 6.0, 7.0, 8.0]])
    Al = np.array([[4.0, 5.0, 6.0, 7.0, 8.0], [2.0, 2.0, 2.0, 1.0, 0.0], [1.0, 1.0, 0.5, 0.0, 0.0]])
    b = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    put("cholesky_banded upper", "chol", lambda: cholesky_banded(A))
    put("cholesky_banded lower", "chol", lambda: cholesky_banded(Al, lower=True))
    put("cho_solve_banded upper", "chol", lambda: cho_solve_banded((cholesky_banded(A), False), b))
    put("cho_solve_banded lower", "chol", lambda: cho_solve_banded((cholesky_banded(Al, lower=True), True), b))
    put("cho_solve_banded 2-D b", "chol", lambda: cho_solve_banded((cholesky_banded(A), False),
                                                                    np.array([[1.0, 0.0], [0.0, 1.0], [2.0, 1.0],
                                                                              [1.0, 3.0], [0.5, 0.5]])))
    put("not positive definite", "err", lambda: cholesky_banded(np.array([[0.0, 1.0], [-1.0, 1.0]])))
'''

ENGINE = r'''
import numpy as np
from scipy import optimize
%s
%s
CASES = %r
out = open(%r, "w")
fit_all(CASES, out)
spline_cases(%r, %r, out)
out.close()
print("DONE")
'''


def parse(path):
    res, sp = {}, {}
    for line in open(path):
        line = line.rstrip("\n")
        if line.startswith("SP|"):
            _, label, kind, r = line.split("|", 3)
            sp[label] = (kind, r)
            continue
        name, st, r = line.split("|", 2)
        res[(name, int(st))] = None if r.startswith("ERR") else [float(v) for v in r.split()]
    return res, sp


SPLINE_TOL = {"lam": 1e-7, "gcv": 1e-4, "chol": 1e-13}


def check_spline(ssp, bsp, gref):
    """Failures in the smoothing spline part, and its one-line summary."""
    fails = []
    worst = {}
    for label, (kind, er) in ssp.items():
        bk, br = bsp.get(label, (kind, "ERR missing"))
        if kind == "err":
            if er != br:
                fails.append("make_smoothing_spline %s: engine %s; scipy %s" % (label, er, br))
            continue
        if er.startswith("ERR") or br.startswith("ERR"):
            if er != br:
                fails.append("%s: engine %s; scipy %s" % (label, er[:80], br[:80]))
            continue
        e = [float(v) for v in er.split()]
        if kind == "gcvspl":
            d = max(abs(a - c) for a, c in zip(e, gref))
            worst["GCVSPL"] = d
            if not d <= 1e-4:
                fails.append("make_smoothing_spline against GCVSPL: max |difference| %.3g (scipy's 1e-4)" % d)
            b = [float(v) for v in br.split()]
            worst["gcv"] = max(worst.get("gcv", 0.0), max(abs(a - c) for a, c in zip(e, b)))
            continue
        b = [float(v) for v in br.split()]
        tol = SPLINE_TOL[kind]
        d = max(abs(a - c) / max(abs(c), 1.0) for a, c in zip(e, b)) if len(e) == len(b) else float("inf")
        worst[kind] = max(worst.get(kind, 0.0), d)
        if not d <= tol:
            fails.append("%s: %.3g from scipy (allowed %g)" % (label, d, tol))
    summary = ("make_smoothing_spline %.2g from GCVSPL (scipy's 1e-4), %.2g from scipy with lam given, "
               "%.2g with lam by GCV; cholesky_banded %.2g"
               % (worst.get("GCVSPL", float("nan")), worst.get("lam", float("nan")),
                  worst.get("gcv", float("nan")), worst.get("chol", float("nan"))))
    return fails, summary


def main():
    ns = {"np": np, "optimize": optimize}
    exec(SHARED, ns)
    names = list(ns["MODELS"])
    cases, certs = [], {}
    for name in names:
        starts, cert, x, y = read_dat(name)
        certs[name] = cert
        for st in (1, 2):
            cases.append((name, st, x, y, starts[st - 1]))

    import scipy.interpolate as _SI
    g = np.load(os.path.join(os.path.dirname(_SI.__file__), "tests", "data", "gcvspl.npz"))
    gx, gy, gref = g["x"].tolist(), g["y"].tolist(), g["y_GCVSPL"].tolist()
    exec(SPLINE, ns)

    work = tempfile.mkdtemp(prefix="femm_fitref_")
    try:
        cp = os.path.join(work, "cpython.txt")
        import warnings
        with open(cp, "w") as f, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ns["fit_all"](cases, f)
            ns["spline_cases"](gx, gy, f)
        ep = os.path.join(work, "engine.txt")
        sp = os.path.join(work, "s.py")
        with open(sp, "w") as f:
            f.write(ENGINE % (SHARED, SPLINE, cases, ep.replace("\\", "/"), gx, gy))
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=1800)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
            sys.exit(1)
        (base, bsp), (eng, esp) = parse(cp), parse(ep)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    sfails, ssummary = check_spline(esp, bsp, gref)
    fails, table = list(sfails), []
    n_ok = n_both_miss = n_scipy_miss = 0
    for name in names:
        for st in (1, 2):
            e, b = eng[(name, st)], base[(name, st)]
            le = lre(e, certs[name]) if e else 0.0
            lb = lre(b, certs[name]) if b else 0.0
            table.append("%-9s start %d: engine %4.1f digits, scipy %4.1f" % (name, st, le, lb))
            if le >= 4:
                n_ok += 1
                if lb < 4:
                    n_scipy_miss += 1
            elif lb >= 4:
                fails.append("NIST %s from start %d: engine %.1f digits (%s), scipy %.1f"
                             % (name, st, le, "no fit" if e is None else "fit", lb))
            else:
                n_both_miss += 1
    print("FitReference %s: NIST StRD nonlinear regression, %d of %d fits (27 problems x 2 starts) "
          "to 4 or more certified digits with curve_fit's defaults; %d that CPython's scipy also "
          "misses, %d the engine reaches and scipy does not. %s"
          % ("FAIL" if fails else "OK", n_ok, len(table), n_both_miss, n_scipy_miss, ssummary))
    for m in fails:
        print("  " + m)
    if VERBOSE:
        for t in table:
            print("  " + t)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
