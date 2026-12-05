# FloatTextTest.py -- floats to text and back in scripts, against CPython
# (CPython; drives femm_headless).
#
# The scripting engine's float printing and parsing are MicroPython's, with
# FEMM patch 10 (micropython/patches): the digits come from the C library on
# every platform. Before it, MicroPython's own arithmetic was exact only
# where `long double` is wider than `double`. On Apple Silicon it is not,
# and there one value in a few hundred printed with a wrong last digit and
# subnormals printed as garbage (reported from the macOS test machine,
# November 2026). On the other platforms the differences from CPython were
# smaller: repr not always the shortest text that reads back, halfway cases
# rounded up, "%.17g" stopping at 16 digits, and float() of a few texts in
# ten thousand one unit in the last place off.
#
# Since patch 19 (28 Nov 2026) the repr's digits and float()'s value are
# CPython's own conversions (dtoa.c, third_party/dtoa). Patch 10's C library
# search gave a 17-digit repr where a 16-digit one reads back (2.0**-24, at a
# tie), and MinGW's strtod misread texts just below a power of two
# (4.030567406735727e+264 as 2.0**879); the edge values below find both.
#
# The same doubles and the same texts go through this CPython and through the
# engine -- random ones, and the edges: every power of two and its two
# neighbours, short exact decimals (many halfway between two shorter texts),
# and exact midpoints between neighbouring doubles written out in full and
# nudged past the 40th digit:
#  1. repr, str and the %e/%g family print exactly what CPython prints, and
#     so does %f wherever the text fits the engine's 33 characters (a longer
#     %f becomes %g there, as it always did);
#  2. every repr the engine prints reads back, in the engine, as the same
#     double;
#  3. float() of decimal text of many shapes (up to 25 digits, any exponent,
#     underscores) gives the double CPython gives.
#
# Usage:  python3 FloatTextTest.py [path-to-femm_headless]
# Works in a temporary folder, removed afterwards. Exits nonzero on any
# violation.

import os, random, shutil, struct, subprocess, sys, tempfile, math

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48160
FMTS = ("%r", "%s", "%.17g", "%g", "%.12g", "%.6e", "%.3f", "%.0f", "%.15e", "%e", "%f", "%.1g", "%.10f")
FITS = 32          # the engine formats into 36 characters, three of them spare, one for a sign

ENGINE = r'''
import io, struct
D = "%(dir)s/"
FMTS = %(fmts)r
fh = io.open(D + "values.txt"); vals = fh.read().split(); fh.close()
out = io.open(D + "engine.txt", "w")
bad = 0
for h in vals:
    x = struct.unpack("<d", struct.pack("<Q", int(h, 16)))[0]
    out.write(h + "\t" + "\t".join(fm %% x for fm in FMTS) + "\n")
    if struct.pack("<d", float(repr(x))) != struct.pack("<d", x):
        bad += 1
out.close()
print("ROUNDTRIP", bad)
fh = io.open(D + "strings.txt"); rows = fh.read().split("\n"); fh.close()
bad = 0
for row in rows:
    if not row:
        continue
    text, bits = row.split("\t")
    got = "%%016x" %% struct.unpack("<Q", struct.pack("<d", float(text)))[0]
    if got != bits:
        bad += 1
        if bad <= 5:
            print("MISREAD", text, got, bits)
print("PARSED", bad)
print("DONE")
'''


def bits_of(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def main():
    rnd = random.Random(20261125)
    vals = []
    for x in (0.0, 1.0, 0.1, 0.3, 1e23, 1e22, 9.999999999999999e22, 5e-324, 1e-310, 1.699342e-317,
              2.2250738585072014e-308, 2.225073858507201e-308, math.exp(-20) * math.sin(1e-300),
              1.7976931348623157e308, 123456789.0, 1e16, 1e17, 0.0001, 0.00001, 2.5, 0.5, 1.5, 0.125, 1e15,
              9007199254740993.0, 0.005, 0.015, 0.045, 1.005, 2.675, 123456.789, 0.1 + 0.2, 1 / 3.0, 100.0, 1e100, 1e-100):
        vals += [bits_of(x), bits_of(-x)]
    for k in range(3000):
        vals.append(bits_of(rnd.uniform(1, 10) * 10.0 ** rnd.randint(-300, 300)))
    for k in range(1500):
        b = rnd.getrandbits(64)
        if (b >> 52) & 0x7FF != 0x7FF:
            vals.append(b)
    for k in range(800):
        vals.append(rnd.getrandbits(52) >> rnd.randint(0, 40))            # subnormals
    for k in range(800):
        vals.append(bits_of(round(rnd.uniform(-1000, 1000), rnd.randint(0, 6))))
    # The edges, where a random sample rarely lands (MicroPython patch 19,
    # 28 Nov 2026). Every power of two and its two neighbours: below a power
    # of two the spacing of the doubles halves, and MinGW's strtod read
    # 4.030567406735727e+264 as 2.0**879 instead of the double below.
    # Small odd multiples of powers of two: their exact decimal values are
    # short, so many lie exactly halfway between two shorter texts -- the
    # case patch 10's repr missed (2.0**-24 has a 16-digit repr that is not
    # its correctly rounded 16 digits; it printed 17).
    edges = []
    for e in range(-1074, 1024):
        p = math.ldexp(1.0, e)
        edges += [p, math.nextafter(p, 0.0), math.nextafter(p, math.inf)]
    for k in range(3000):
        m = rnd.randrange(1, 1 << rnd.randint(1, 20), 2)
        x = math.ldexp(m, rnd.randint(-1074, 1000))
        if math.isfinite(x) and x != 0.0:
            edges.append(x)
    vals += [bits_of(x) for x in edges if math.isfinite(x) and x != 0.0]
    doubles = [struct.unpack("<d", struct.pack("<Q", v))[0] for v in vals]

    texts = []
    for x in doubles[::3]:
        texts += [repr(x), "%.17e" % x, "%.15g" % x]
    for k in range(3000):
        nd = rnd.randint(1, 25)
        digits = "".join(rnd.choice("0123456789") for _ in range(nd)).lstrip("0") or "0"
        cut = rnd.randint(0, len(digits))
        t = (digits[:cut] or "0") + "." + digits[cut:]
        if rnd.random() < 0.7:
            t += "e%d" % rnd.randint(-330, 310)
        texts.append(t)
    texts += ["1e23", "9007199254740993", "4.9e-324", "2.5e-324", "2.4e-324", "1.7976931348623157e308", "1e309", "1e-400",
              "123456789012345678901234567890", "0.000000000000000000000000000001", "1_000.5",
              "590762787357056.34733908e-16", "4.030567406735727e+264", "5.960464477539063e-08"]
    # The 16 significant digits of each edge double (what patch 10's repr
    # tried before 17), and the exact midpoint between neighbouring doubles,
    # written out in full -- hundreds of digits for the smallest and largest
    # -- and nudged either way by a digit far past the 40th: a halfway text
    # rounds to even, and one a hair either side rounds away from it, which
    # 40 digits cannot always tell.
    from decimal import Decimal, getcontext
    getcontext().prec = 1200
    for x in edges[::2]:
        if not (math.isfinite(x) and x > 0.0):
            continue
        texts.append("%.16g" % x)
        up = math.nextafter(x, math.inf)
        if not math.isfinite(up):
            continue
        mid = (Decimal(x) + Decimal(up)) / 2
        s = format(mid, "f").rstrip("0")
        if "." not in s:
            s += ".0"
        texts += [s, s + "0" * 60 + "1"]
        if rnd.random() < 0.5:
            lower = mid - Decimal(10) ** (-(1120 + rnd.randint(0, 40)))
            texts.append(format(lower, "f")[:len(s) + 70].rstrip("0") or "0")

    work = tempfile.mkdtemp(prefix="femm_floattext_")
    fails = []
    try:
        d = work.replace("\\", "/")
        with open(os.path.join(work, "values.txt"), "w") as f:
            f.write("\n".join("%016x" % v for v in vals) + "\n")
        with open(os.path.join(work, "strings.txt"), "w") as f:
            f.write("\n".join("%s\t%016x" % (t, bits_of(float(t))) for t in texts) + "\n")
        with open(os.path.join(work, "s.py"), "w") as f:
            f.write(ENGINE % {"dir": d, "fmts": FMTS})
        r = subprocess.run([BIN, "--port", str(PORT), "-run", os.path.join(work, "s.py")], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=900)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
            sys.exit(1)
        info = {}
        for ln in r.stdout.splitlines():
            w = ln.split()
            if w[:1] in (["ROUNDTRIP"], ["PARSED"]):
                info[w[0]] = int(w[1])
            elif w[:1] == ["MISREAD"]:
                fails.append("float(%r) is %s in the engine and %s in CPython" % (w[1], w[2], w[3]))
        diff = dict((fm, 0) for fm in FMTS)
        first = {}
        compared = 0
        with open(os.path.join(work, "engine.txt")) as f:
            for x, line in zip(doubles, f):
                got = line.rstrip("\n").split("\t")[1:]
                for fm, g in zip(FMTS, got):
                    want = fm % x
                    if len(want.lstrip("-")) >= FITS:
                        continue
                    compared += 1
                    if g != want:
                        diff[fm] += 1
                        first.setdefault(fm, (x, want, g))
        for fm in FMTS:
            if diff[fm]:
                x, want, g = first[fm]
                fails.append("%s differs from CPython for %d of %d values; the first: %s, CPython %s, engine %s"
                             % (fm, diff[fm], len(doubles), x.hex(), want, g))
        print("  %d doubles x %d formats (%d texts compared): %d differ from CPython"
              % (len(doubles), len(FMTS), compared, sum(diff.values())))
        print("  repr read back in the engine: %d of %d not the same double" % (info.get("ROUNDTRIP", -1), len(doubles)))
        print("  float() of %d decimal texts: %d not the double CPython reads" % (len(texts), info.get("PARSED", -1)))
        if info.get("ROUNDTRIP", -1) != 0:
            fails.append("%d reprs do not read back as the same double" % info.get("ROUNDTRIP", -1))
        if info.get("PARSED", -1) != 0:
            fails.append("%d texts are read as a different double than CPython reads" % info.get("PARSED", -1))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if fails:
        for f in fails[:12]:
            print("  VIOLATION: " + f)
        print("FLOAT TEXT CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("float text: repr, str and the e/f/g formats print what CPython prints, every repr reads back as itself, "
          "and float() reads decimal text as CPython does")


if __name__ == "__main__":
    main()
