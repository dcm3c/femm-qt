# NumpySavetxtTest.py -- numpy.savetxt writes every digit it means to
# (CPython; drives femm_headless).
#
# numpy is ulab, and ulab's savetxt formats each value with MicroPython's
# mp_format_float, 16 decimal places. Upstream took one character off the
# length it returned, believing it counted the terminating NUL; it does not,
# so every real value lost its last digit -- and a value printed with an
# exponent lost the exponent's last digit, so 1e300 was written as 1e+30.
# Its complex branch was overwritten by the line after it, so a complex array
# was saved as its real parts. (micropython/ulab/FEMM-MODIFICATIONS.md, #11.)
#
# Checks, on what the file holds:
#   1. real values: 16 decimal places, and each line reads back (float()) as
#      the value rounded to 16 places -- 1/3, 2/3, a negative, 1e-7;
#   2. large values written with an exponent keep it whole (1e300, -1e200);
#   3. complex values are written re+imj with both parts, and read back with
#      complex() to the same rounding;
#   4. a 2-D array with a delimiter, read back by numpy.loadtxt.
#
# Usage:  python3 NumpySavetxtTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes nst_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "nst_tmp").replace("\\", "/")
PORT = 48156

REALS = [1 / 3, 2 / 3, -12345.678901234567, 1e-7, 0.1, 7.0]
BIGS = [1e300, -1e200]
CPLX = [1 / 3 + 2j / 3, -0.5 - 0.25j, 3 + 0j]

ENGINE = r'''
import numpy as np
D = "%(base)s"
np.savetxt(D + "_r.txt", np.array(%(reals)r))
np.savetxt(D + "_b.txt", np.array(%(bigs)r))
np.savetxt(D + "_c.txt", np.array(%(cplx)r, dtype=complex))
np.savetxt(D + "_m.txt", np.array([[1 / 3, 2 / 3], [0.1, 7.0]]), delimiter=",")
back = np.loadtxt(D + "_m.txt", delimiter=",")
print("BACK", " ".join(repr(float(back[i, j])) for i in range(2) for j in range(2)))
print("DONE")
'''


def lines(suffix):
    with open(BASE + suffix) as f:
        return [l.strip() for l in f.read().split("\n") if l.strip()]


def main():
    with open(BASE + ".py", "w") as f:
        f.write(ENGINE % {"base": BASE, "reals": REALS, "bigs": BIGS, "cplx": CPLX})
    r = subprocess.run([BIN, "--port", str(PORT), "-run", BASE + ".py"], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=300)
    fails = []
    if "DONE" not in r.stdout:
        fails.append("the engine script did not finish (exit %d)\n%s%s" % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
    else:
        got = lines("_r.txt")
        for v, s in zip(REALS, got):
            dec = s.split(".")[1] if "." in s else ""
            if len(dec) != 16:
                fails.append("real %r written %r: %d decimal places, expected 16" % (v, s, len(dec)))
            if abs(float(s) - round(v, 16)) > 1e-16 * max(1.0, abs(v)):
                fails.append("real %r written %r, which reads back as %r" % (v, s, float(s)))
        if len(got) != len(REALS):
            fails.append("%d real lines for %d values" % (len(got), len(REALS)))
        for v, s in zip(BIGS, lines("_b.txt")):
            if float(s) != v:
                fails.append("large value %r written %r, which reads back as %r" % (v, s, float(s)))
        got = lines("_c.txt")
        for v, s in zip(CPLX, got):
            try:
                c = complex(s)
            except ValueError:
                fails.append("complex %r written %r, not a complex literal" % (v, s))
                continue
            if abs(c.real - round(v.real, 16)) > 1e-16 or abs(c.imag - round(v.imag, 16)) > 1e-16:
                fails.append("complex %r written %r, which reads back as %r" % (v, s, c))
        if len(got) != len(CPLX):
            fails.append("%d complex lines for %d values" % (len(got), len(CPLX)))
        back = [float(x) for x in [l for l in r.stdout.splitlines() if l.startswith("BACK")][0].split()[1:]]
        want = [round(1 / 3, 16), round(2 / 3, 16), 0.1, 7.0]
        if any(abs(a - b) > 1e-16 for a, b in zip(back, want)):
            fails.append("savetxt then loadtxt of a 2-D array: %r, expected %r" % (back, want))
    for f in os.listdir(HERE):
        if f.startswith("nst_tmp"):
            try:
                os.remove(os.path.join(HERE, f))
            except OSError:
                pass
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("NUMPY SAVETXT CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("numpy.savetxt: every digit written (16 places), exponents whole, complex values whole, "
          "a 2-D table read back by loadtxt")


if __name__ == "__main__":
    main()
