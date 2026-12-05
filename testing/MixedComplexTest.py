# MixedComplexTest.py -- array arithmetic that mixes real and complex values,
# element by element against CPython's own scalar arithmetic.
# (CPython; drives femm_headless.)
#
# The engine follows CPython 3.14+ for mixed real/complex arithmetic (C11
# Annex G mixed mode: a real operand is used as it is, not turned into x+0j
# first; MicroPython patch 15), and its arrays (ulab) do the same, element by
# element. numpy does not: it promotes the real operand to x+0j, which makes
# a nan of inf*0 and loses the sign of a zero (-2.0 * (-inf+0j) is inf+nanj
# in numpy, inf-0j in CPython and here). Scripts are Python, so the engine's
# arrays give, element by element, what the same operation on CPython scalars
# gives -- a deliberate difference from numpy at signed zeros, infinities and
# nans (decided 28 Nov 2026). Finite non-zero values agree with numpy too.
#
# Found and fixed with this test (28 Nov 2026, ulab item 46): an array's
# complex * complex was the bare formula, without the Annex G recovery the
# scalars have ((inf+infj) * 1.5j was nan+nanj; CPython -inf+infj), and a
# real divided by a complex was taken as (x+0j) / z, wrong in the sign of a
# zero (-2.5 / 1.5j). Both are now CComplex's (cprod, and rcquot -- which is
# also what double / CComplex is, in the solvers too).
#
# Every combination, for + - * /:
#   real array op complex scalar, complex scalar op real array,
#   complex array op real scalar, real scalar op complex array,
#   complex array op real array, real array op complex array,
#   complex array op complex scalar and complex array,
#   and the same operand pairs as the engine's scalars (patches 12 and 15),
# over a grid of values with +-0, +-inf, nan and ordinary numbers in either
# part. Each element must equal CPython's scalar result exactly: the same
# bits, both signs of zero, nan as nan. Where CPython raises (division by a
# zero), the element is not compared; the count is reported.
#
# Usage:  python3 MixedComplexTest.py [path-to-femm_headless]
# Writes and removes mc_tmp* scratch files. Exits nonzero on any violation.

import math, os, struct, subprocess, sys

if sys.version_info < (3, 14):
    print("MixedComplex SKIP (the reference is CPython >= 3.14, whose mixed real/complex "
          "arithmetic is Annex G's; this is %d.%d -- set FEMM_SUITE_PYTHON)" % sys.version_info[:2])
    sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "mc_tmp").replace("\\", "/")
PORT = 48178

inf = float("inf")
nan = float("nan")
REALS = [0.0, -0.0, 1.0, -2.5, inf, -inf, nan, 3e-320, 1e300]
PARTS = [0.0, -0.0, 1.5, -2.0, inf, -inf, nan]
COMPLEX = [complex(a, b) for a in PARTS for b in PARTS]
OPS = ["+", "-", "*", "/"]

ENGINE = r'''
import numpy as np, struct, binascii
inf = float("inf"); nan = float("nan")
R = %(reals)r
C = [complex(a, b) for a, b in %(cpairs)r]
OPS = %(ops)r
def h(x):
    x = complex(x)
    return binascii.hexlify(struct.pack("<dd", x.real, x.imag)).decode()
ra = np.array(R)
ca = np.array(C)
out = open("%(base)s_eng.txt", "w")
def emit(tag, arr):
    out.write(tag + " " + " ".join(h(v) for v in arr) + "\n")
for op in OPS:
    f = {"+": lambda a, b: a + b, "-": lambda a, b: a - b,
         "*": lambda a, b: a * b, "/": lambda a, b: a / b}[op]
    for j, c in enumerate(C):
        emit("ra%%s%%d" %% (op, j), f(ra, c))          # real array op complex scalar
        emit("cs%%s%%d" %% (op, j), f(c, ra))          # complex scalar op real array
    for j, r in enumerate(R):
        emit("ca%%s%%d" %% (op, j), f(ca, r))          # complex array op real scalar
        emit("rs%%s%%d" %% (op, j), f(r, ca))          # real scalar op complex array
        emit("cR%%s%%d" %% (op, j), f(ca, np.full(len(C), r)))   # complex array op real array
        emit("Rc%%s%%d" %% (op, j), f(np.full(len(C), r), ca))   # real array op complex array
    for j, c in enumerate(C):
        emit("cc%%s%%d" %% (op, j), f(ca, c))          # complex array op complex scalar
        emit("cA%%s%%d" %% (op, j), f(ca, np.full(len(C), c)))   # complex array op complex array
    # the same operations on the engine's scalars (patches 12 and 15)
    def sc(a, b):
        try:
            return h(f(a, b))
        except ZeroDivisionError:
            return "Z"
    for j, c in enumerate(C):
        out.write("Sr%%s%%d " %% (op, j) + " ".join(sc(x, c) for x in R) + "\n")
        out.write("Sc%%s%%d " %% (op, j) + " ".join(sc(c, x) for x in R) + "\n")
        out.write("Sk%%s%%d " %% (op, j) + " ".join(sc(x, c) for x in C) + "\n")
out.close()
print("DONE")
'''


def bits(x):
    x = complex(x)
    return canon(struct.pack("<dd", x.real, x.imag).hex())


def canon(hx):
    # a nan is a nan: its sign and payload bits are not part of the result
    re_, im = struct.unpack("<dd", bytes.fromhex(hx))
    re_ = nan if math.isnan(re_) else re_
    im = nan if math.isnan(im) else im
    return struct.pack("<dd", re_, im).hex()


def ref(op, a, b):
    try:
        return bits({"+": a + b, "-": None, "*": None, "/": None}[op] if op == "+" else
                     (a - b) if op == "-" else (a * b) if op == "*" else (a / b))
    except ZeroDivisionError:
        return None


def show(hx):
    re_, im = struct.unpack("<dd", bytes.fromhex(hx))
    return repr(complex(re_, im))


def main():
    script = BASE + "_run.py"
    with open(script, "w") as f:
        f.write(ENGINE % {"reals": REALS, "cpairs": [(c.real, c.imag) for c in COMPLEX],
                          "ops": OPS, "base": BASE})
    try:
        r = subprocess.run([BIN, "--port", str(PORT), "-run", script], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
            sys.exit(1)
        eng = {}
        with open(BASE + "_eng.txt") as f:
            for line in f:
                w = line.split()
                eng[w[0]] = w[1:]
    finally:
        for fn in os.listdir(HERE):
            if fn.startswith("mc_tmp"):
                try:
                    os.remove(os.path.join(HERE, fn))
                except OSError:
                    pass

    fails = []
    compared = skipped = 0
    def check(tag, pairs, op, label):
        nonlocal compared, skipped
        got = eng.get(tag)
        if got is None or len(got) != len(pairs):
            fails.append("%s: no result from the engine" % tag)
            return
        for g, (a, b) in zip(got, pairs):
            w = ref(op, a, b)
            if w is None:
                skipped += 1
                continue
            compared += 1
            if g == "Z":
                fails.append("%s: %r %s %r -- engine raised ZeroDivisionError, CPython %s" % (label, a, op, b, show(w)))
                continue
            g = canon(g)
            if g != w:
                fails.append("%s: %r %s %r -- engine %s, CPython %s" % (label, a, op, b, show(g), show(w)))
    for op in OPS:
        for j, c in enumerate(COMPLEX):
            check("ra%s%d" % (op, j), [(x, c) for x in REALS], op, "real array op complex")
            check("cs%s%d" % (op, j), [(c, x) for x in REALS], op, "complex op real array")
            check("cc%s%d" % (op, j), [(x, c) for x in COMPLEX], op, "complex array op complex")
            check("cA%s%d" % (op, j), [(x, c) for x in COMPLEX], op, "complex array op complex array")
            check("Sr%s%d" % (op, j), [(x, c) for x in REALS], op, "SCALAR real op complex")
            check("Sc%s%d" % (op, j), [(c, x) for x in REALS], op, "SCALAR complex op real")
            check("Sk%s%d" % (op, j), [(x, c) for x in COMPLEX], op, "SCALAR complex op complex")
        for j, x in enumerate(REALS):
            check("ca%s%d" % (op, j), [(c, x) for c in COMPLEX], op, "complex array op real")
            check("rs%s%d" % (op, j), [(x, c) for c in COMPLEX], op, "real op complex array")
            check("cR%s%d" % (op, j), [(c, x) for c in COMPLEX], op, "complex array op real array")
            check("Rc%s%d" % (op, j), [(x, c) for c in COMPLEX], op, "real array op complex array")
    if fails:
        print("MixedComplex FAIL: %d of %d elements differ from CPython %d.%d" % (len(fails), compared, *sys.version_info[:2]))
        cats = {}
        for f in fails:
            k = f.split(":")[0] + " " + f.split(" -- ")[0].split()[-2]
            cats[k] = cats.get(k, 0) + 1
        for k in sorted(cats):
            print("  %-40s %d" % (k, cats[k]))
        for f in fails[:25]:
            print("  " + f)
        sys.exit(1)
    print("MixedComplex OK: %d elements of + - * / mixing real and complex arrays and scalars equal CPython %d.%d's "
          "scalar results bit for bit, signed zeros, infinities and nans included (%d divisions by zero, which "
          "CPython refuses, not compared)" % (compared, sys.version_info[0], sys.version_info[1], skipped))


if __name__ == "__main__":
    main()
