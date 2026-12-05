# SpecialDataTest.py -- the scripts' scipy.special against scipy's own reference
# data: Boost.Math's test values, GSL's and scipy's local sets (CPython; drives
# femm_headless).
#
# The Scipy row compares the engine with CPython's scipy, which computes with the
# same xsf code, so an error the two share passes it: scipy 1.17's j0(1e10),
# off by 1e-6, reached the engine that way. The values here come from
# elsewhere -- Boost's are computed in high precision -- so they hold the
# functions themselves.
#
# The data and the checks are scipy's: scipy/special/tests/test_data.py, read
# from the reference Python's scipy at run time (nothing is vendored). Each
# check names a function, a dataset, its parameter and result columns (a
# column given as an imaginary number is cast to complex), a tolerance, and
# sometimes a filter or a known failure; they are applied as scipy's FuncData
# applies them, and compared as FuncData.check compares (|got - want| <=
# atol + rtol |want|, infinities by sign, nan only against nan).
#
# A check whose function the scripts' scipy.special does not provide is listed
# as such, not failed. scipy's own knownfailure checks are run and reported
# but do not fail the row.
#
# Usage:  python3 SpecialDataTest.py [path-to-femm_headless] [-v]

import os, shutil, subprocess, sys, tempfile, types

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

ARGS = [a for a in sys.argv[1:] if a != "-v"]
VERBOSE = "-v" in sys.argv[1:]
BIN = os.path.abspath(ARGS[0] if ARGS else _default_engine("femm_headless"))
PORT = 48168

try:
    import numpy as np
    import scipy
except ImportError:
    print("SpecialData SKIP (needs numpy and scipy in the Python that runs the suite)")
    sys.exit(0)

# test_data.py imports pytest only to decorate its test functions and to mark
# known failures; a stand-in is enough to read its lists.
if "pytest" not in sys.modules:
    _pt = types.ModuleType("pytest")
    class _Mark:
        def __getattr__(self, name):
            return lambda *a, **k: (lambda f: f)
    _pt.mark = _Mark()
    _pt.xfail = lambda *a, **k: None
    _pt.skip = lambda *a, **k: None
    _pt.raises = lambda *a, **k: None
    _pt.fixture = lambda *a, **k: (lambda f: f)
    sys.modules["pytest"] = _pt
try:
    from scipy.special.tests import test_data as TD
except Exception as e:
    print("SpecialData SKIP (this scipy has no readable special/tests/test_data.py: %s)" % e)
    sys.exit(0)

# The scripts' function for each test_data function, by name: the function
# itself, or test_data's wrapper written for the engine.
DIRECT = {"beta", "binom", "digamma", "psi", "erf", "erfc", "erfinv", "erfcinv", "exp1",
          "expi", "expn", "gamma", "gammainc", "gammaincc", "gammaln", "iv", "jn",
          "jv", "kn", "kv", "yn", "yv", "ellipkm1", "ellipkinc", "ellipeinc",
          "jvp", "yvp", "ivp", "kvp"}
# The engine is handed every parameter as a float; a wrapper that casts to an
# integer type in test_data (n.astype('l')) casts with int() here, which picks
# the same scipy loop.
WRAPPED = {
    "ellipk_": "lambda k: special.ellipk(k * k)",
    "ellipkinc_": "lambda f, k: special.ellipkinc(f, k * k)",
    "ellipe_": "lambda k: special.ellipe(k * k)",
    "ellipeinc_": "lambda f, k: special.ellipeinc(f, k * k)",
    "spherical_jn_": "lambda n, x: special.spherical_jn(int(n), x)",
    "spherical_yn_": "lambda n, x: special.spherical_yn(int(n), x)",
    "eval_legendre_ld": "lambda n, x: special.eval_legendre(int(n), x)",
    "eval_legendre_dd": "lambda n, x: special.eval_legendre(float(n), x)",
    "legendre_p_via_assoc_": "lambda nu, x: special.lpmv(0, nu, x)",
    "assoc_legendre_p_boost_": "lambda nu, mu, x: special.lpmv(mu, int(nu), x)",
}


def checks():
    """(id, FuncData, engine expression or None) for every check in test_data."""
    out = []
    for group in ("BOOST_TESTS", "GSL_TESTS", "LOCAL_TESTS"):
        for t in getattr(TD, group, []):
            name = t.func.__name__
            if name in DIRECT:
                expr = "special." + name
            else:
                expr = WRAPPED.get(name)
            cplx = any(np.iscomplexobj(j) for j in t.param_columns)
            cid = "%s%s %s" % (name, " (complex)" if cplx else "", t.dataname)
            out.append((cid, t, expr))
    return out


def select(t):
    """FuncData.check's filtering and column picking: (params, wanted)."""
    data = t.data
    if t.param_filter and any(t.param_filter):
        mask = np.ones((data.shape[0],), np.bool_)
        for j, f in zip(t.param_columns, t.param_filter):
            if f:
                mask &= np.asarray(list(f(data[:, j])), dtype=bool)
        data = data[mask]
    params = []
    for j in t.param_columns:
        if np.iscomplexobj(j):
            params.append(data[:, int(j.imag)].astype(complex))
        else:
            params.append(data[:, j])
    wanted = tuple(data[:, c] for c in t.result_columns)
    return params, wanted


def tolerances(t):
    info = np.finfo(float)
    return (5 * info.eps if t.rtol is None else t.rtol,
            5 * info.tiny if t.atol is None else t.atol)


def bad_points(t, x, y):
    """FuncData.check's comparison: a boolean mask of the failing points."""
    x = np.asarray(x); y = np.asarray(y)
    with np.errstate(all="ignore"):
        if np.iscomplexobj(x) or np.iscomplexobj(y) or t.ignore_inf_sign:
            pinf_x, pinf_y = np.isinf(x), np.isinf(y)
            minf_x, minf_y = pinf_x, pinf_y
        else:
            pinf_x, pinf_y = np.isposinf(x), np.isposinf(y)
            minf_x, minf_y = np.isneginf(x), np.isneginf(y)
        nan_x, nan_y = np.isnan(x), np.isnan(y)
        abs_y = np.absolute(y); abs_y[~np.isfinite(abs_y)] = 0
        diff = np.absolute(x - y); diff[~np.isfinite(diff)] = 0
        rdiff = diff / np.absolute(y); rdiff[~np.isfinite(rdiff)] = 0
    rtol, atol = tolerances(t)
    bad = ~((diff <= atol + rtol * abs_y) & (pinf_x == pinf_y) & (minf_x == minf_y) & (nan_x == nan_y))
    if t.nan_ok:
        bad &= ~nan_x
        bad &= ~nan_y
    if not t.distinguish_nan_and_inf and not t.nan_ok:
        bad &= ~((np.isinf(x) & nan_y) | (nan_x & np.isinf(y)))
    return bad, rdiff


ENGINE = r'''
import scipy.special as special
CASES = %r
OUT = %r

def num(s):
    if "," in s:
        a, b = s.split(",")
        return complex(float(a), float(b))
    return float(s)

def fmt(v):
    if isinstance(v, complex):
        return repr(v.real) + "," + repr(v.imag)
    return repr(float(v))

fo = open(OUT, "w")
fi = open(CASES)
while True:
    head = fi.readline()
    if not head:
        break
    cid, expr, n = head.rstrip("\n").split("\t")
    f = eval(expr)
    fo.write(cid + "\n")
    for k in range(int(n)):
        args = [num(s) for s in fi.readline().split()]
        try:
            r = f(*args)
            if isinstance(r, tuple):
                r = r[0]
            fo.write(fmt(r) + "\n")
        except Exception as e:
            fo.write("ERR " + type(e).__name__ + "\n")
fo.close()
print("DONE")
'''


def fmtnum(v):
    if isinstance(v, (complex, np.complexfloating)):
        return "%r,%r" % (float(v.real), float(v.imag))
    return repr(float(v))


def parse(s):
    if s.startswith("ERR"):
        return None
    if "," in s:
        a, b = s.split(",")
        return complex(float(a), float(b))
    return float(s)


def main():
    allc = checks()
    run = [(cid, t, e) for cid, t, e in allc if e is not None]
    missing = sorted({t.func.__name__ for cid, t, e in allc if e is None})
    work = tempfile.mkdtemp(prefix="femm_specdata_")
    selected = {}
    try:
        cases = os.path.join(work, "cases.txt")
        with open(cases, "w") as f:
            for cid, t, expr in run:
                params, wanted = select(t)
                selected[cid] = (t, params, wanted)
                f.write("%s\t%s\t%d\n" % (cid, expr, len(params[0])))
                for row in zip(*params):
                    f.write(" ".join(fmtnum(v) for v in row) + "\n")
        res = os.path.join(work, "out.txt")
        sp = os.path.join(work, "s.py")
        with open(sp, "w") as f:
            f.write(ENGINE % (cases.replace("\\", "/"), res.replace("\\", "/")))
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=3600)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
            sys.exit(1)
        got = {}
        cur = None
        for line in open(res):
            line = line.rstrip("\n")
            if line in selected:
                cur = line; got[cur] = []
            else:
                got[cur].append(line)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    npoints = nbad = 0
    failed, known = [], []
    for cid, t, expr in run:
        _, params, wanted = selected[cid]
        raw = got[cid]
        errs = sum(1 for s in raw if s.startswith("ERR"))
        vals = [parse(s) for s in raw]
        x = np.array([np.nan if v is None else v for v in vals],
                     dtype=complex if any(isinstance(v, complex) for v in vals) else float)
        y = wanted[0]
        bad, rdiff = bad_points(t, x, y)
        bad |= np.array([v is None for v in vals], dtype=bool)
        npoints += len(bad)
        nb = int(bad.sum())
        if nb == 0:
            continue
        nbad += nb
        rtol, atol = tolerances(t)
        finite = rdiff[bad & np.isfinite(rdiff)]
        worst = float(finite.max()) if finite.size else float("nan")
        j = int(np.argmax(np.where(bad, rdiff, -1)))
        ex = "%s -> %r, want %r" % (tuple(complex(p[j]) if np.iscomplexobj(p) else float(p[j]) for p in params),
                                     x[j], y[j])
        line = "%-62s %5d of %5d  worst rel %.2g (rtol %.0e)%s; e.g. %s" % (
            cid[:62], nb, len(bad), worst, rtol, ", %d raised" % errs if errs else "", ex)
        (known if t.knownfailure else failed).append(line)

    nrun = len(run)
    print("SpecialData %s: %d checks, %d points against scipy's reference data (Boost, GSL, scipy's own); "
          "%d checks fail (%d points); %d scipy-known failures; %d checks need functions not provided (%s)"
          % ("FAIL" if failed else "OK", nrun, npoints, len(failed), nbad, len(known),
             len(allc) - nrun, ", ".join(missing)))
    for l in failed:
        print("  " + l)
    if VERBOSE:
        for l in known:
            print("  (scipy knownfailure) " + l)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
