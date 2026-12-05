# RootProblemsTest.py -- the scripts' scipy.optimize root finders on scipy's own
# collections of hard root-finding problems (CPython; drives femm_headless).
#
# The problems are scipy's: scipy/optimize/_tstutils.py, read at run time from
# the reference Python's scipy -- the 154 problems of Alefeld, Potra and Shi
# (TOMS Algorithm 748), Chandrupatla's 45, and scipy's complex ones, each with
# its known root. They are run as scipy's tests/test_zeros.py runs them:
#   brentq, brenth, ridder, bisect, toms748 on the APS problems with a
#     continuous first derivative, xtol = rtol = 4 eps;
#   bisect, ridder, toms748 on Chandrupatla's;
#   newton (and with fprime2, Halley) on the APS problems with a continuous
#     second derivative and on the complex ones, tol = 4 eps;
# and judged as test_zeros judges: converged, and the root within
# isclose(rtol = 4 eps, atol = the x tolerance) of the known one, or the
# function exactly 0 at the root found.
#
# The same problems go through CPython's scipy too. A problem fails the row
# only where scipy solves it and the engine does not: what scipy itself cannot
# do (its known_fail lists) is reported, not failed. A method the scripts'
# scipy does not provide is listed as such.
#
# The engine runs _tstutils.py itself, with its two imports of scipy internals
# replaced: _zeros_py (used only for a backward-compatible list of methods,
# removed) and array_namespace (three Chandrupatla functions call xp.abs and
# xp.exp on a float; abs and math.exp here); and the Chandrupatla roots, kept
# as function attributes there, kept as module variables.
#
# Usage:  python3 RootProblemsTest.py [path-to-femm_headless] [-v]

import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

ARGS = [a for a in sys.argv[1:] if a != "-v"]
VERBOSE = "-v" in sys.argv[1:]
BIN = os.path.abspath(ARGS[0] if ARGS else _default_engine("femm_headless"))
PORT = 48169

try:
    import numpy as np
    from scipy import optimize
    from scipy.optimize import _tstutils as T
except Exception as e:
    print("RootProblems SKIP (needs scipy, with scipy.optimize._tstutils, in the Python that runs the suite: %s)" % e)
    sys.exit(0)

EPS = float(np.finfo(float).eps)
XTOL = RTOL = 4 * EPS

# (method, collection, smoothness, kind) as test_zeros runs them
PLAN = [(m, "aps", 1, "bracket") for m in ("bisect", "ridder", "brenth", "brentq", "toms748")]
PLAN += [(m, "chandrupatla", None, "bracket") for m in ("bisect", "ridder", "toms748")]
PLAN += [(m, c, 2, m) for m in ("newton", "halley") for c in ("aps", "complex")]


def patched_source():
    src = open(T.__file__, encoding="utf-8").read()
    for old, new in (
            ("from scipy.optimize import _zeros_py as cc\n", ""),
            ("from scipy._lib._array_api import array_namespace\n",
             "import math\n"
             "class _XP:\n"
             "    abs = staticmethod(abs)\n"
             "    exp = staticmethod(math.exp)\n"
             "def array_namespace(*a):\n"
             "    return _XP\n"),
            ("methods = [cc.bisect, cc.ridder, cc.brenth, cc.brentq]\n", ""),
            # nor a __name__: the IDs are fun1.1 ... fun9.5, five problems to each
            # of the nine functions in order
            ("[f'{test[0].__name__}.{i%5+1}']", "['fun%d.%d' % (i//5 + 1, i%5 + 1)]"),
            ("mstrings = ['cc.bisect', 'cc.ridder', 'cc.brenth', 'cc.brentq']\n", "")):
        if src.count(old) != 1:
            raise RuntimeError("scipy's _tstutils.py has changed: %r" % old.strip())
        src = src.replace(old, new)
    # The Chandrupatla roots are function attributes (fun1.root = ...), which
    # the interpreter's functions cannot carry: module variables instead.
    import re
    src, n = re.subn(r"\b(fun\d+)\.root\b", r"_root_\1", src)
    if n != 9 + 45:
        raise RuntimeError("scipy's _tstutils.py has changed: %d uses of funN.root" % n)
    return src


# One runner, for both interpreters: T is _tstutils, opt is scipy.optimize.
RUNNER = r'''
def run_plan(T, opt, PLAN, XTOL, RTOL, out):
    for name, coll, smooth, kind in PLAN:
        tests = T.get_tests(coll, smoothness=smooth)
        for tc in tests:
            args = tc.get("args", ())
            try:
                if kind == "bracket":
                    f = getattr(opt, name)
                    r, rr = f(tc["f"], tc["a"], tc["b"], args=args, xtol=XTOL, rtol=RTOL,
                              full_output=True, disp=False)
                else:
                    kw = {"fprime": tc["fprime"], "tol": XTOL, "full_output": True, "disp": False}
                    if kind == "halley":
                        kw["fprime2"] = tc["fprime2"]
                    r, rr = opt.newton(tc["f"], tc["x0"], args=args, **kw)
                conv = 1 if rr.converged else 0
                root = complex(rr.root)
                res = "%d %r %r %s" % (conv, root.real, root.imag, rr.method)
            except NotImplementedError:
                res = "NI"
            except Exception as e:
                res = "ERR " + type(e).__name__
            out.write("%s|%s|%s|%s\n" % (name, coll, tc["ID"], res))
'''

ENGINE = r'''
import math, sys
import numpy as np
from scipy import optimize as opt
SRC = %r
T = {}
exec(SRC, T)
class _Mod:
    pass
TM = _Mod()
for k, v in T.items():
    setattr(TM, k, v)
%s
out = open(%r, "w")
run_plan(TM, opt, %r, %r, %r, out)
out.close()
print("DONE")
'''


def parse(path):
    res = {}
    for line in open(path):
        name, coll, tid, r = line.rstrip("\n").split("|", 3)
        res[(name, coll, tid)] = r
    return res


def judge(r, tc, kind):
    """test_zeros' verdict on one result line: True, False, or 'NI'."""
    if r == "NI":
        return "NI"
    if r.startswith("ERR"):
        return False
    conv, re_, im, method = r.split(" ")
    if conv != "1":
        return False
    root = complex(float(re_), float(im))
    if not np.iscomplexobj(tc["root"]) and im in ("0.0", "-0.0"):
        root = root.real
    if np.isclose(root, tc["root"], rtol=RTOL, atol=XTOL):
        return True
    try:
        if tc["f"](root, *tc.get("args", ())) == 0:
            return True
    except Exception:
        return False
    return _zero_with_correct_pow(tc, root)


class _CorrectPow:
    """numpy, but with np.power correctly rounded for two floats (decimal,
    80 digits) -- which the engine's musl pow nearly always gives (0.54 ulp at worst)."""
    def __getattr__(self, name):
        return getattr(np, name)

    @staticmethod
    def power(x, y):
        # (x may be an int: aps.12 is x**(1/n) - n**(1/n), and FreeBSD's pow
        # is the one that is off at 11**(1/11))
        if (type(x) in (int, float) and isinstance(y, float) and x > 0 and np.isfinite(x)
                and np.isfinite(y)):
            from decimal import Decimal, localcontext
            with localcontext() as c:
                c.prec = 80
                return float(Decimal(x) ** Decimal(y))
        return np.power(x, y)


def _zero_with_correct_pow(tc, root):
    """Whether root is a zero of the problem's function as written when the
    C library's pow is correctly rounded. The judge evaluates the function in
    the reference Python, whose pow is the platform's: FreeBSD's is 1 ulp off
    in places, and x**(1/n) - n**(1/n) (aps.12) is then not zero at the root
    the engine finds -- the same root, to the bit, that it finds everywhere."""
    f = tc["f"]
    g = getattr(f, "__globals__", None)
    if not isinstance(root, float) or g is None or g.get("np") is not np:
        return False
    g["np"] = _CorrectPow()
    try:
        return f(root, *tc.get("args", ())) == 0
    except Exception:
        return False
    finally:
        g["np"] = np


def main():
    work = tempfile.mkdtemp(prefix="femm_roots_")
    try:
        # CPython's scipy, the baseline
        cp = os.path.join(work, "cpython.txt")
        ns = {}
        exec(RUNNER, ns)
        import warnings
        with open(cp, "w") as f, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ns["run_plan"](T, optimize, PLAN, XTOL, RTOL, f)
        # the engine
        ep = os.path.join(work, "engine.txt")
        sp = os.path.join(work, "s.py")
        with open(sp, "w") as f:
            f.write(ENGINE % (patched_source(), RUNNER, ep.replace("\\", "/"), PLAN, XTOL, RTOL))
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=1800)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
            sys.exit(1)
        base, eng = parse(cp), parse(ep)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    tcs = {}
    for name, coll, smooth, kind in PLAN:
        for tc in T.get_tests(coll, smoothness=smooth):
            tcs[(name, coll, tc["ID"])] = (tc, kind)
    fails, scipy_misses, both_miss, ni = [], [], [], set()
    npass = 0
    for key, (tc, kind) in tcs.items():
        e = judge(eng.get(key, "ERR missing"), tc, kind)
        b = judge(base[key], tc, kind)
        if e == "NI":
            ni.add(key[0]); continue
        if e and b:
            npass += 1
        elif e and not b:
            npass += 1; scipy_misses.append(key)
        elif b and not e:
            fails.append("%s on %s: engine %s, root %r" % (key[0], key[2], eng.get(key), tc["root"]))
        else:
            both_miss.append(key)
    total = len(tcs) - sum(1 for k in tcs if k[0] in ni)
    print("RootProblems %s: %d of %d problem runs solved as scipy's test_zeros asks (APS 154, "
          "Chandrupatla 45, complex 6; bisect, ridder, brenth, brentq, newton, halley); "
          "%d that scipy 1.x also misses; %d the engine solves and scipy does not%s"
          % ("FAIL" if fails else "OK", npass, total, len(both_miss), len(scipy_misses),
             "; not provided: " + ", ".join(sorted(ni)) if ni else ""))
    for m in fails:
        print("  " + m)
    if VERBOSE:
        for k in both_miss:
            print("  (scipy misses too) %s %s %s" % k)
        for k in scipy_misses:
            print("  (scipy misses) %s %s %s" % k)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
