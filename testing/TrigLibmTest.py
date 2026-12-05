# TrigLibmTest.py -- sin, cos and tan are openlibm's and pow is musl's, the same
# bits on every platform; acosh is openlibm's too
# (CPython; drives femm_headless).
#
# femm-qt links openlibm's sin, cos, tan and sincos into every executable
# (third_party/openlibm/FEMM-VENDORED.md, CMake option FEMM_OPENLIBM): on
# Windows mingw-w64's are x87 fsin/fcos with a 66-bit pi (math.cos(1e22) was
# -0.887, true 0.523; cos(pi/2) wrong in the 5th digit), and on every platform
# the system libm rounds its own way. This row holds both halves:
#
#  1. the values below are openlibm's, to the bit, for arguments that break a
#     naive argument reduction (1e22, 1e300, 2**60, -3e18), sit next to
#     multiples of pi/2, or are ordinary; each was checked within 1 ulp of the
#     exact value (mpmath, 60 digits) when this file was written. A platform
#     on which the engine is not using openlibm's code -- the option off, the
#     link order wrong, the compiler fusing multiply-adds into its kernels --
#     gives different bits and fails here;
#  2. a script's math.sin/cos/tan, numpy's, and cmath's for a real argument
#     all come from that one implementation;
#  3. pow and acosh (added 29 Nov 2026: mingw-w64's pow was off by up to 152
#     ulp for an integer exponent, 0.1**100, and its acosh by 4e-9 relative
#     just above 1): math.pow, x ** y and numpy's power give musl's pow to the
#     bit (third_party/musl/FEMM-VENDORED.md: openlibm's misrounds too often);
#     math.acosh and numpy's arccosh are within 1 ulp of openlibm's (they call
#     the platform's log and log1p).
#
# Usage:  python3 TrigLibmTest.py [path-to-femm_headless]

import math, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48166

# (x, sin(x), cos(x), tan(x)) as openlibm v0.8.8 computes them
EXPECTED = [
    (1e+22, -0.8522008497671888, 0.523214785395139, -1.628778225606899),
    (10000000000.0, -0.4875060250875107, 0.873119622676856, -0.5583496378112418),
    (1e+300, -0.8178819121159085, -0.5753861119575491, 1.4214488238747245),
    (1.5707963267948966, 1.0, 6.123233995736766e-17, 1.633123935319537e+16),
    (3.141592653589793, 1.2246467991473532e-16, -1.0, -1.2246467991473532e-16),
    (6.283185307179586, -2.4492935982947064e-16, 1.0, -2.4492935982947064e-16),
    (1e-300, 1e-300, 1.0, 1e-300),
    (0.5, 0.479425538604203, 0.8775825618903728, 0.5463024898437905),
    (100.0, -0.5063656411097588, 0.8623188722876839, -0.5872139151569291),
    (1000000.0, -0.34999350217129294, 0.9367521275331447, -0.373624453987599),
    (-7.0, -0.6569865987187891, 0.7539022543433046, -0.8714479827243187),
    (1000000000000000.2, 0.7046250079258086, -0.7095798744366656, -0.9930171828579685),
    (1.152921504606847e+18, -0.8306492176372546, -0.5567960822766417, 1.4918373962705977),
    (710.0, 6.0288706691585265e-05, 0.999999998182636, 6.0288706801151796e-05),
    (0.7853981633974483, 0.7071067811865475, 0.7071067811865476, 0.9999999999999999),
    (100000.25, -0.21260836606769953, -0.9771374942545307, 0.2175828553482137),
    (2.5e-08, 2.4999999999999996e-08, 0.9999999999999997, 2.5000000000000005e-08),
    (4000000000.0, 0.7392870259917508, -0.6733904463238786, -1.09785790699528),
    (-3e+18, -0.9373156619552789, -0.3484814914071296, 2.6897143322318273),
]

# (x, y, pow(x, y)) as musl 1.2.5 computes them, each the correctly rounded
# value (mpmath, 300 bits) when added (29 Nov 2026)
POW_EXPECTED = [
    (0.1, 100.0, 1.0000000000000056e-100),
    (2.5, 710.0, 3.446721213759026e+282),
    (0.9999999999999999, -2147483648.0, 1.0000002384186075),
    (-46341.0, 31.0, -4.414966771310463e+144),
    (0.1, 181.0, 1.0000000000000101e-181),
    (31.0, 200.0, 1.8721419156117087e+298),
    (7.0, 23.0, 2.7368747340080914e+19),
    (1.0000001, 10000000.0, 2.7182816941320818),
    (2.0, 0.5, 1.4142135623730951),
    (10.0, -5.0, 1e-05),
    (3.0, 7.5, 3787.995116153135),
    (1.5, 1023.0, 1.3847074026888646e+180),
    (0.5, 1074.0, 5e-324),
    (-2.0, 3.0, -8.0),
    (123.456, -2.75, 1.7715011782461382e-06),
    (1e-300, 0.5, 1e-150),
    (9.99, 20.0, 9.80188864829535e+19),
    (0.37, -13.0, 410560.9003840546),
]
# (x, acosh(x)) as openlibm computes them, within 0.7 ulp of exact; acosh calls
# the platform's log and log1p, so it is held to 1 ulp, not to the bit
ACOSH_EXPECTED = [
    (1.0000000000000002, 2.1073424255447017e-08),
    (1.0001, 0.014142017775251545),
    (1.5, 0.9624236501192069),
    (2.0, 1.3169578969248166),
    (10.0, 2.993222846126381),
    (10000000000.0, 23.7189981105004),
    (1e+300, 691.4686750787736),
    (1.25, 0.6931471805599453),
]

ENGINE = r'''
import math, cmath
import numpy as np
X = %r
out = open(%r, "w")
for x in X:
    s, c, t = math.sin(x), math.cos(x), math.tan(x)
    a = np.array([x])
    ns, nc, nt = float(np.sin(a)[0]), float(np.cos(a)[0]), float(np.tan(a)[0])
    z = complex(x, 0.0)
    cs, cc = cmath.sin(z).real, cmath.cos(z).real
    out.write(" ".join([repr(v) for v in (s, c, t, ns, nc, nt, cs, cc)]) + "\n")
for x, y in %r:
    out.write("P " + " ".join(repr(v) for v in (math.pow(x, y), x ** y,
                                                  float(np.power(np.array([x]), y)[0]))) + "\n")
for x in %r:
    out.write("A " + " ".join(repr(v) for v in (math.acosh(x), float(np.arccosh(np.array([x]))[0]))) + "\n")
out.close()
print("DONE")
'''


def main():
    xs = [e[0] for e in EXPECTED]
    work = tempfile.mkdtemp(prefix="femm_trig_")
    try:
        res = os.path.join(work, "out.txt").replace("\\", "/")
        sp = os.path.join(work, "s.py")
        with open(sp, "w") as f:
            f.write(ENGINE % (xs, res, [(x, y) for x, y, _ in POW_EXPECTED], [x for x, _ in ACOSH_EXPECTED]))
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=120)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
            sys.exit(1)
        lines = [line.split() for line in open(res)]
        got = [[float(v) for v in l] for l in lines if l[0] not in ("P", "A")]
        gotp = [[float(v) for v in l[1:]] for l in lines if l[0] == "P"]
        gota = [[float(v) for v in l[1:]] for l in lines if l[0] == "A"]
    finally:
        shutil.rmtree(work, ignore_errors=True)
    fails = []
    for (x, s, c, t), g in zip(EXPECTED, got):
        for name, want, have in (("math.sin", s, g[0]), ("math.cos", c, g[1]), ("math.tan", t, g[2])):
            if have != want:
                fails.append("%s(%r) = %r, openlibm's is %r" % (name, x, have, want))
        for name, want, have in (("np.sin", g[0], g[3]), ("np.cos", g[1], g[4]), ("np.tan", g[2], g[5]),
                                 ("cmath.sin", g[0], g[6]), ("cmath.cos", g[1], g[7])):
            if have != want:
                fails.append("%s(%r) = %r, math's is %r" % (name, x, have, want))
    for (x, y, want), g in zip(POW_EXPECTED, gotp):
        for name, have in zip(("math.pow", "**", "np.power"), g):
            if have != want:
                fails.append("%s(%r, %r) = %r, musl's is %r" % (name, x, y, have, want))
    for (x, want), g in zip(ACOSH_EXPECTED, gota):
        for name, have in zip(("math.acosh", "np.arccosh"), g):
            if abs(have - want) > math.ulp(want):
                fails.append("%s(%r) = %r, openlibm's is %r (more than 1 ulp apart)" % (name, x, have, want))
    if len(gotp) != len(POW_EXPECTED) or len(gota) != len(ACOSH_EXPECTED):
        fails.append("the engine wrote %d pow and %d acosh lines, %d and %d expected"
                     % (len(gotp), len(gota), len(POW_EXPECTED), len(ACOSH_EXPECTED)))
    total = 8 * len(EXPECTED) + 3 * len(POW_EXPECTED) + 2 * len(ACOSH_EXPECTED)
    if fails:
        print("TrigLibm FAIL: %d of %d values" % (len(fails), total))
        for f in fails:
            print("  " + f)
        sys.exit(1)
    print("TrigLibm OK: sin, cos and tan of %d arguments (1e22, 1e300, next to multiples of pi/2, ...) "
          "are openlibm's to the bit, in math, numpy and cmath alike; pow of %d (0.1**100, ...) "
          "is musl's to the bit in math.pow, ** and np.power; acosh of %d within 1 ulp"
          % (len(EXPECTED), len(POW_EXPECTED), len(ACOSH_EXPECTED)))


if __name__ == "__main__":
    main()
