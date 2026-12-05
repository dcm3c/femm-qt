# NumericMethodsTest.py -- float, int, bool and complex have CPython's numeric
# methods, answering as CPython's (CPython; drives femm_headless).
#
# MicroPython patch 21 (29 Nov 2026) added what MicroPython omits: float.hex,
# float.fromhex, as_integer_ratio, is_integer and from_number; int.bit_length,
# bit_count, as_integer_ratio, is_integer, numerator and denominator;
# complex.from_number; and a bool's int attributes (True.real,
# True.bit_length(), ...). The same expressions run in the engine and in the
# reference Python; every answer -- value, type, or exception class -- must
# be the same:
#
#  * hex() of edge floats (zeros, subnormals, the largest, infinities, nan)
#    and of 2000 random bit patterns, and fromhex() of each back;
#  * fromhex() of strings that need rounding (half-way cases both sides of
#    even, the subnormal boundary, the overflow boundary), of every accepted
#    spelling (whitespace, signs, 0x/0X, no point, a point first, p/P,
#    inf/infinity/nan in any case), and of malformed ones;
#  * as_integer_ratio() and is_integer() of the same floats;
#  * bit_length(), bit_count(), as_integer_ratio(), numerator and
#    denominator of ints from 0 to past 2**200, negative too;
#  * the bool attributes, and from_number of numbers and of what it refuses.
#
# Usage:  python3 NumericMethodsTest.py [path-to-femm_headless]

import os, random, re, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48168


def floats():
    edge = [0.0, -0.0, 1.0, -1.0, 0.5, 1.5, 0.1, 1e-5, 3.0, 1e22, 1e300, -1e300, 5e-324, -5e-324,
            1e-310, 2.2250738585072009e-308, 2.2250738585072014e-308, 1.7976931348623157e308,
            -1.7976931348623157e308, 4.9406564584124654e-324 * 3, 2.0 ** 52, 2.0 ** 53 + 2, 2.0 ** 1023,
            0.9999999999999999, 1.0000000000000002, 123.456]
    rnd = random.Random(29112026)
    out = []
    while len(out) < 2000:
        v = struct.unpack("<d", struct.pack("<Q", rnd.getrandbits(64)))[0]
        if v == v and v not in (float("inf"), float("-inf")):
            out.append(v)
    return edge + out


HEXSTRINGS = [
    # exact, every spelling
    "0x1.8p+1", "0X1.8P+1", "  -0x1.8p+1  ", "+0x1.8p1", "0x1p0", "0x.8p1", "0x1.p0", "1.8p1", "0x10",
    "0x0p0", "-0x0p0", "0x0.0000000000001p-1022", "0x1.fffffffffffffp+1023", "0x1p-1074",
    "inf", "-inf", "INF", "Infinity", "-iNfInItY", "nan", "-nan", "NaN", "  nan  ",
    # rounding: half-way cases on both sides of even, and past
    "0x1.00000000000008p0", "0x1.00000000000018p0", "0x1.000000000000081p0", "0x1.00000000000007fp0",
    "0x1.0000000000000800000000000001p0", "0x1.fffffffffffff8p0", "0x1.ffffffffffffffp0",
    # subnormals and underflow
    "0x1p-1075", "0x1.0000000000001p-1075", "0x1p-1076", "0x3p-1076", "0x1.8p-1074", "0x1p-1100",
    "0x0.00000000000008p-1022", "0x0.0000000000000fp-1022", "0x1.fffffffffffff8p-1023",
    # overflow, at and past the boundary
    "0x1.fffffffffffff7p+1023", "0x1.fffffffffffff8p+1023", "0x1p1024", "0x2p1023", "0x1p99999",
    "0x0.0000000000000000000000001p99999", "0x1p-99999", "0x0p99999",
    # long coefficients and exponents
    "0x" + "1" * 300 + "p0", "0x." + "0" * 300 + "1p1200", "0x1p+000000000000000000000000000000001",
    # malformed
    "", " ", "0x", "0x.", "0x1p", "0x1p+", "0x1.8q1", "1e5", "0x1.8p1x", "--0x1p0", "0x 1p0", "infinit",
    "nana", "0xg", "0x1..8p1", "0x1p1.5",
]

INTS = ([0, 1, -1, 2, 3, 7, -7, 255, 256, 2 ** 31 - 1, -2 ** 31, 2 ** 62 - 1, 2 ** 62, 2 ** 63 - 1, -2 ** 63,
         2 ** 63, 2 ** 64 - 1, 2 ** 64, 10 ** 30, -10 ** 30, 2 ** 200, 2 ** 200 - 1, -(2 ** 200 + 12345)]
        + [random.Random(k).getrandbits(k) for k in range(1, 300, 7)])

TEMPLATE = r'''
FLOATS = %r
HEXS = %r
INTS = %r
out = []
def show(label, f):
    try:
        v = f()
        out.append(label + " " + type(v).__name__ + " " + repr(v))
    except Exception as e:
        out.append(label + " EXC " + type(e).__name__)
for k, x in enumerate(FLOATS):
    show("hex %%d" %% k, lambda: x.hex())
    show("back %%d" %% k, lambda: float.fromhex(x.hex()) == x and repr(float.fromhex(x.hex())) == repr(x))
    show("ratio %%d" %% k, lambda: x.as_integer_ratio())
    show("isint %%d" %% k, lambda: x.is_integer())
for k, s in enumerate(HEXS):
    show("fromhex %%d" %% k, lambda: float.fromhex(s))
for x in (float("inf"), float("-inf"), float("nan")):
    show("hex " + repr(x), lambda: x.hex())
    show("ratio " + repr(x), lambda: x.as_integer_ratio())
    show("isint " + repr(x), lambda: x.is_integer())
for k, n in enumerate(INTS):
    show("bitlen %%d" %% k, lambda: n.bit_length())
    show("bitcount %%d" %% k, lambda: n.bit_count())
    show("iratio %%d" %% k, lambda: n.as_integer_ratio())
    show("iisint %%d" %% k, lambda: n.is_integer())
    show("num %%d" %% k, lambda: (n.numerator, n.denominator))
for b in (True, False):
    for a in ("real", "imag", "numerator", "denominator"):
        show("bool %%s %%s" %% (b, a), lambda: getattr(b, a))
    show("bool %%s conjugate" %% b, lambda: b.conjugate())
    show("bool %%s bit_length" %% b, lambda: b.bit_length())
    show("bool %%s bit_count" %% b, lambda: b.bit_count())
    show("bool %%s as_integer_ratio" %% b, lambda: b.as_integer_ratio())
    show("bool %%s is_integer" %% b, lambda: b.is_integer())
    show("bool %%s to_bytes" %% b, lambda: b.to_bytes(2, "big"))
for k, v in enumerate([True, 3, -7, 2.5, -0.0, 10 ** 30, 10 ** 400, "1", b"1", None, 1j, [1]]):
    show("ffn %%d" %% k, lambda: float.from_number(v))
    show("cfn %%d" %% k, lambda: complex.from_number(v))
show("cfn complex", lambda: complex.from_number(1 + 2j))
f = open(%r, "w")
for line in out:
    f.write(line + "\n")
f.close()
print("DONE")
'''


def lines_of(text):
    return [l for l in text.splitlines() if l]


def main():
    fl = floats()
    work = tempfile.mkdtemp(prefix="femm_nummeth_")
    try:
        res_e = os.path.join(work, "e.txt").replace("\\", "/")
        res_c = os.path.join(work, "c.txt").replace("\\", "/")
        se = os.path.join(work, "e.py")
        sc = os.path.join(work, "c.py")
        with open(se, "w") as f:
            f.write(TEMPLATE % (fl, HEXSTRINGS, INTS, res_e))
        with open(sc, "w") as f:
            f.write(TEMPLATE % (fl, HEXSTRINGS, INTS, res_c))
        r = subprocess.run([BIN, "--port", str(PORT), "-run", se], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
            sys.exit(1)
        subprocess.run([sys.executable, sc], check=True, timeout=600, capture_output=True)
        eng, cpy = lines_of(open(res_e).read()), lines_of(open(res_c).read())
    finally:
        shutil.rmtree(work, ignore_errors=True)
    fails = []
    for a, b in zip(cpy, eng):
        if a != b:
            fails.append("CPython %s\n      engine  %s" % (a[:200], b[:200]))
    if len(cpy) != len(eng):
        fails.append("%d answers from CPython, %d from the engine" % (len(cpy), len(eng)))
    if fails:
        print("NumericMethods FAIL: %d of %d" % (len(fails), len(cpy)))
        for f in fails[:30]:
            print("  " + f)
        sys.exit(1)
    print("NumericMethods OK: %d answers agree with CPython -- float.hex and fromhex (%d floats round-tripped, "
          "%d fromhex strings: rounding, subnormals, overflow, every spelling, malformed), as_integer_ratio, "
          "is_integer, int bit_length/bit_count/numerator/denominator (%d ints, past 2**200), bool's int "
          "attributes, from_number" % (len(cpy), len(fl), len(HEXSTRINGS), len(INTS)))


if __name__ == "__main__":
    main()
