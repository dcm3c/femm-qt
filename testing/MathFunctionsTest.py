# MathFunctionsTest.py -- the math functions MicroPython lacks, added by
# micropython/patches/18-modmath-cpython-functions.patch, against the CPython
# that runs the suite (CPython; drives femm_headless).
#
# The engine's math module now has every name CPython 3.15's has: hypot, dist,
# fsum, prod, sumprod, cbrt, exp2, log1p, fma, remainder, nextafter, ulp,
# fmax, fmin, signbit, isnormal, issubnormal, gcd, lcm, isqrt, comb, perm, and
# the math.integer submodule. Each case below is evaluated by the engine and
# by CPython, and compared:
#
#   * EXACTLY (repr for repr) where the result is defined exactly -- the
#     integer functions, fsum, prod, fma, remainder, nextafter, ulp, fmax,
#     fmin, the predicates -- and for hypot, dist and sumprod, whose
#     algorithms are CPython's own (Modules/mathmodule.c);
#   * to ONE UNIT IN THE LAST PLACE for cbrt, exp2 and log1p, which each side
#     takes from its own platform's C library (the number that agree exactly
#     is reported);
#   * an error by its TYPE everywhere, and by its MESSAGE where the patch uses
#     CPython's (a float conversion's own message is MicroPython's).
#
# Inputs: seeded random floats across the whole range, the special values
# (+-0, +-inf, nan, subnormals, the largest float), and integers to 10**200.
# Also: math has every name CPython's has, and `from math.integer import gcd`
# imports the same function as math.gcd.
#
# Usage:  python3 MathFunctionsTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes mf_tmp* scratch files.
# Exits nonzero on any violation.

import math, os, random, struct, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "mf_tmp").replace("\\", "/")
PORT = 48177

SPECIAL = [0.0, -0.0, 1.0, -1.0, 5e-324, -5e-324, 2.2250738585072014e-308, 1e-310,
           1.7976931348623157e308, -1.7976931348623157e308, 1e300, 1e-300]
ULP1 = {"cbrt", "exp2", "log1p"}
# errors whose message is the engine's own (a float conversion, iteration, or
# multiplication -- MicroPython's wording, not this patch's), compared by type
TYPE_ONLY = {"hypot_str", "fsum_str", "cbrt_str"}
TYPE_ONLY_EXPR = {"math.dist(1, 2)", "math.prod('ab')"}


def floats(rng, n):
    out = []
    for _ in range(n):
        k = rng.random()
        if k < 0.6:
            out.append(rng.uniform(-10, 10) * 10 ** rng.randint(-30, 30))
        elif k < 0.9:
            out.append(rng.uniform(-1, 1) * 10 ** rng.randint(-307, 307))
        else:
            out.append(struct.unpack("<d", struct.pack("<Q", rng.getrandbits(63)))[0] * rng.choice((1, -1)))
    return [x for x in out if math.isfinite(x)]


def cases():
    rng = random.Random(20261128)
    C = []                      # (kind, expression)
    fs = floats(rng, 300) + SPECIAL
    sp = ["inf", "-inf", "nan"]
    lit = lambda x: repr(x) if math.isfinite(x) else ("inf" if x > 0 else "-inf") if math.isinf(x) else "nan"
    # one-argument floats
    for f in ("cbrt", "exp2", "log1p", "ulp", "signbit", "isnormal", "issubnormal"):
        for x in fs[:120] + SPECIAL:
            arg = lit(x)
            if f == "exp2":
                arg = repr(rng.uniform(-1100, 1100)) if rng.random() < 0.7 else arg
            if f == "log1p" and rng.random() < 0.5:
                arg = repr(rng.uniform(-1.5, 1.5) * 10 ** rng.randint(-20, 2))
            C.append((f, "math.%s(%s)" % (f, arg)))
        for s in sp:
            C.append((f, "math.%s(%s)" % (f, s)))
    C.append(("log1p", "math.log1p(-1)"))
    C.append(("exp2", "math.exp2(2000)"))
    # two-argument floats
    pairs = [(rng.choice(fs), rng.choice(fs)) for _ in range(250)] + [(a, b) for a in SPECIAL[:6] for b in SPECIAL[:6]]
    for f in ("remainder", "fmax", "fmin", "nextafter"):
        for a, b in pairs:
            C.append((f, "math.%s(%s, %s)" % (f, lit(a), lit(b))))
        for s in sp:
            for t in ("1.5", "0.0", "-0.0", "inf", "nan"):
                C.append((f, "math.%s(%s, %s)" % (f, s, t)))
    for a, b in pairs[:120]:
        st = rng.choice((0, 1, 2, 7, 1000, 2 ** 52, 2 ** 70))
        C.append(("nextafter", "math.nextafter(%s, %s, steps=%d)" % (lit(a), lit(b), st)))
    for e in ("math.nextafter(1.0, 2.0, steps=-1)", "math.nextafter(5e-324, -1.0, steps=3)",
              "math.nextafter(-0.0, 1.0, steps=1)", "math.nextafter(0.0, -1.0, steps=2)", "math.remainder(5, 0)",
              "math.remainder(inf, 3)", "math.remainder(5.0, inf)"):
        C.append(("exact", e))
    # fma
    for _ in range(250):
        C.append(("fma", "math.fma(%s, %s, %s)" % (lit(rng.choice(fs)), lit(rng.choice(fs)), lit(rng.choice(fs)))))
    for e in ("math.fma(inf, 0, 1)", "math.fma(1e308, 10, 0)", "math.fma(nan, 0, 1)", "math.fma(inf, 1, -inf)",
              "math.fma(0.1, 10, -1)", "math.fma(1 + 2**-30, 1 + 2**-30, -1 - 2**-29)"):
        C.append(("fma", e))
    # hypot and dist
    for _ in range(250):
        n = rng.randint(0, 6)
        v = [rng.choice(fs) if rng.random() < 0.7 else rng.uniform(-3, 3) for _ in range(n)]
        C.append(("hypot", "math.hypot(%s)" % ", ".join(lit(x) for x in v)))
        w = [rng.uniform(-1e3, 1e3) for _ in range(n)]
        u = [rng.uniform(-1e3, 1e3) for _ in range(n)]
        C.append(("dist", "math.dist([%s], [%s])" % (", ".join(map(repr, w)), ", ".join(map(repr, u)))))
    for e in ("math.hypot()", "math.hypot(3)", "math.hypot(3, 4)", "math.hypot(inf, nan)", "math.hypot(nan, 1)",
              "math.hypot(1e308, 1e308)", "math.hypot(5e-324, 5e-324)", "math.hypot(-3, -4, 12)",
              "math.dist([1, 2], [3])", "math.dist((0, 0), (3, 4))", "math.dist(1, 2)", "math.dist([], [])"):
        C.append(("exact", e))
    C.append(("hypot_str", "math.hypot('a')"))
    # fsum
    for _ in range(150):
        n = rng.randint(0, 40)
        v = [rng.choice(fs) if rng.random() < 0.5 else rng.uniform(-1, 1) * 10 ** rng.randint(-5, 20) for _ in range(n)]
        if v and rng.random() < 0.5:
            v += [-x for x in v[: len(v) // 2]]
            rng.shuffle(v)
        C.append(("fsum", "math.fsum([%s])" % ", ".join(lit(x) for x in v)))
    for e in ("math.fsum([1e308, 1e308])", "math.fsum([inf, -inf])", "math.fsum([inf, 1])", "math.fsum([nan, 1])",
              "math.fsum([0.1] * 10)", "math.fsum([])", "math.fsum([1e100, 1.0, -1e100, 1e-100, 1e50, -1.0, -1e50])",
              "math.fsum(iter([1, 2.5, 3]))", "math.fsum([2**53, 1, 1])"):
        C.append(("exact", e))
    C.append(("fsum_str", "math.fsum(['a'])"))
    # prod and sumprod
    for e in ("math.prod([])", "math.prod([2, 3], start=4)", "math.prod([2.5, 2])", "math.prod(range(1, 30))",
              "math.prod(x for x in [1.5, 2, 3])", "math.prod([3], start=0.5)", "math.prod('ab')",
              "math.sumprod([1, 2], [3])", "math.sumprod([1, 2], [3, 4])", "math.sumprod([], [])",
              "math.sumprod([1, 2.5], [2, 3])", "math.sumprod([10**30, 2], [10**30, 3])", "math.sumprod(iter([1, 2]), (3, 4))"):
        C.append(("exact", e))
    for _ in range(200):
        n = rng.randint(1, 12)
        a = [rng.uniform(-1, 1) * 10 ** rng.randint(-8, 8) for _ in range(n)]
        b = [rng.uniform(-1, 1) * 10 ** rng.randint(-8, 8) for _ in range(n)]
        C.append(("sumprod", "math.sumprod([%s], [%s])" % (", ".join(map(repr, a)), ", ".join(map(repr, b)))))
    # integers
    ints = [0, 1, -1, 2, 6, 12, 18, 27, -4, 97, 2 ** 31, 2 ** 64, -(2 ** 62), 10 ** 20, 10 ** 30 + 7, 3 ** 80, -(10 ** 25)]
    ints += [rng.randint(-10 ** rng.randint(1, 60), 10 ** rng.randint(1, 60)) for _ in range(60)]
    for _ in range(200):
        k = rng.randint(0, 4)
        args = ", ".join(str(rng.choice(ints)) for _ in range(k))
        C.append(("exact", "math.gcd(%s)" % args))
        C.append(("exact", "math.lcm(%s)" % args))
    for n in [0, 1, 2, 3, 4, 15, 16, 17, 10 ** 40, 10 ** 40 - 1, 2 ** 200, 2 ** 200 - 1] + [rng.randint(0, 10 ** rng.randint(1, 200)) for _ in range(150)]:
        C.append(("exact", "math.isqrt(%d)" % n))
        if n > 1:
            C.append(("exact", "math.isqrt(%d * %d)" % (n, n)))
            C.append(("exact", "math.isqrt(%d * %d - 1)" % (n, n)))
    for _ in range(200):
        n = rng.choice((rng.randint(0, 60), rng.randint(0, 400), 10 ** 20 + rng.randint(0, 100)))
        k = rng.randint(0, 70)
        C.append(("exact", "math.comb(%d, %d)" % (n, k)))
        C.append(("exact", "math.perm(%d, %d)" % (n, k)))
    for e in ("math.perm(5)", "math.perm(0)", "math.perm(30)", "math.perm(5, None)", "math.comb(5, 7)", "math.perm(5, 7)",
              "math.comb(-1, 2)", "math.comb(5, -1)", "math.perm(-1, 2)", "math.perm(5, -2)", "math.perm(-3)",
              "math.comb(5.0, 2)", "math.gcd(2.0, 4)", "math.lcm(1.5)", "math.isqrt(-1)", "math.isqrt(2.0)",
              "math.gcd(True, 4)", "math.isqrt(True)", "math.gcd()", "math.lcm()", "math.lcm(0, 5)", "math.lcm(-4, 6)",
              "math.integer.gcd(12, 18)", "math.integer.comb(6, 2)", "math.integer.isqrt(99)",
              "math.integer.gcd is math.gcd", "math.integer.factorial is math.factorial",
              "sorted(n for n in dir(math.integer) if not n.startswith('_'))"):
        C.append(("exact", e))
    C.append(("cbrt_str", "math.cbrt('a')"))
    return C


ENGINE_HEAD = r'''
import math, struct, binascii
inf = float("inf")
nan = float("nan")
CASES = @CASES@
for i, e in enumerate(CASES):
    try:
        r = eval(e)
        print("R%d|%s" % (i, repr(r)))
        if type(r) is float:
            print("X%d|%s" % (i, binascii.hexlify(struct.pack("<d", r)).decode()))
    except Exception as x:
        print("E%d|%s|%s" % (i, type(x).__name__, str(x)))
names = sorted(n for n in dir(math) if not n.startswith("_"))
print("N|" + " ".join(names))
try:
    from math.integer import gcd
    print("I|" + ("same" if gcd is math.gcd else "different"))
except Exception as x:
    print("I|" + type(x).__name__ + ": " + str(x))
try:
    import math.integer as mi
    print("J|" + ("same" if mi is math.integer else "different"))
except Exception as x:
    print("J|" + type(x).__name__ + ": " + str(x))
print("DONE")
'''


def cpython(exprs):
    g = {"math": math, "inf": float("inf"), "nan": float("nan")}
    out = []
    for e in exprs:
        try:
            out.append(("R", repr(eval(e, g))))
        except Exception as x:
            out.append(("E", "%s|%s" % (type(x).__name__, x)))
    return out


def as_float(t):
    try:
        return float(t)
    except ValueError:
        return None


def same_float(a, b):
    return struct.pack("<d", a) == struct.pack("<d", b) or (math.isnan(a) and math.isnan(b))


def ulps(a, b):
    ia = struct.unpack("<q", struct.pack("<d", a))[0]
    ib = struct.unpack("<q", struct.pack("<d", b))[0]
    if ia < 0:
        ia = -(ia & 0x7fffffffffffffff)
    if ib < 0:
        ib = -(ib & 0x7fffffffffffffff)
    return abs(ia - ib)


def main():
    C = cases()
    exprs = [e for _, e in C]
    script = ENGINE_HEAD.replace("@CASES@", repr(exprs))
    sp = BASE + "_run.py"
    with open(sp, "w") as f:
        f.write(script)
    try:
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=900)
    finally:
        for fn in os.listdir(HERE):
            if fn.startswith("mf_tmp"):
                try:
                    os.remove(os.path.join(HERE, fn))
                except OSError:
                    pass
    out = r.stdout
    if "DONE" not in out:
        print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, out[-2500:], r.stderr[-1500:]))
        sys.exit(1)
    eng = {}
    bits = {}               # a float result's 8 bytes, from the engine
    names = integer_import = integer_as = None
    for l in out.splitlines():
        if l[:1] in "RE" and "|" in l and l[1:l.index("|")].isdigit():
            i = int(l[1:l.index("|")])
            eng[i] = (l[0], l[l.index("|") + 1:])
        elif l[:1] == "X" and "|" in l and l[1:l.index("|")].isdigit():
            bits[int(l[1:l.index("|")])] = l[l.index("|") + 1:]
        elif l.startswith("N|"):
            names = set(l[2:].split())
        elif l.startswith("I|"):
            integer_import = l[2:]
        elif l.startswith("J|"):
            integer_as = l[2:]
    ref = cpython(exprs)
    fails = []
    approx_total = approx_exact = repr_only = 0
    count = {}
    for i, ((kind, e), (rk, rv)) in enumerate(zip(C, ref)):
        if i not in eng:
            fails.append("%s: no result from the engine" % e)
            continue
        ek, ev = eng[i]
        count[kind] = count.get(kind, 0) + 1
        if rk != ek:
            fails.append("%s: engine %s %s, CPython %s %s" % (e, ek, ev, rk, rv))
            continue
        if rk == "E":
            et, em = ev.split("|", 1)
            rt, rm = rv.split("|", 1)
            if et != rt or (kind not in TYPE_ONLY and e not in TYPE_ONLY_EXPR and em != rm):
                fails.append("%s: engine raised %s(%r), CPython %s(%r)" % (e, et, em, rt, rm))
            continue
        # a float is compared by its bits, not its text, so that this row tests
        # math and nothing else: the float printer has its own row (FloatText;
        # before MicroPython patch 19, repr(2.0**-24) had 17 digits here)
        fb = as_float(rv)
        if ev != rv and i in bits and fb is not None and same_float(struct.unpack("<d", bytes.fromhex(bits[i]))[0], fb):
            repr_only += 1
            ev = rv
        if ev == rv:
            if kind in ULP1:
                approx_total += 1
                approx_exact += 1
            continue
        if kind in ULP1:
            approx_total += 1
            try:
                a = struct.unpack("<d", bytes.fromhex(bits[i]))[0] if i in bits else float(ev)
                b = float(rv)
            except ValueError:
                fails.append("%s: engine %s, CPython %s" % (e, ev, rv))
                continue
            if math.isfinite(a) and math.isfinite(b) and ulps(a, b) <= 1:
                continue
        if e.startswith(("math.fmax(", "math.fmin(")) and ev in ("0.0", "-0.0") and rv in ("0.0", "-0.0"):
            # Two zeros of opposite sign: C leaves the sign of the answer
            # unspecified, and CPython passes its C library's through (glibc
            # returns the first argument, so fmax(-0.0, 0.0) is -0.0 on
            # Linux). The engine orders -0.0 below +0.0, as IEEE 754-2019's
            # maximum and minimum do (Ubuntu pass, 1 Dec 2026).
            continue
        fails.append("%s: engine %s, CPython %s" % (e, ev, rv))
    cp = set(n for n in dir(math) if not n.startswith("_"))
    if names is None or cp - names:
        fails.append("math lacks: %s" % (sorted(cp - names) if names else "(no list)"))
    if integer_import != "same":
        fails.append("from math.integer import gcd: %s" % integer_import)
    if integer_as != "same":
        fails.append("import math.integer as mi: %s" % integer_as)
    if fails:
        print("MathFunctions FAIL: %d of %d cases" % (len(fails), len(C)))
        for f in fails[:40]:
            print("  " + f[:240])
        sys.exit(1)
    print("MathFunctions OK: %d cases against CPython %d.%d -- every name of its math module is in the engine's; "
          "exact where the result is defined exactly (and hypot, dist, sumprod, fsum with CPython's algorithms); "
          "cbrt, exp2, log1p within one unit in the last place, %d of %d exactly; errors by type and message; "
          "math.integer imports as CPython's does (%d float results equal in value whose repr is not CPython's)"
          % (len(C), sys.version_info[0], sys.version_info[1], approx_exact, approx_total, repr_only))


if __name__ == "__main__":
    main()
