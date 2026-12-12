# ScipyFftTest.py -- scipy.fft as scripts see it, against CPython's scipy.fft
# (CPython; drives femm_headless; needs numpy and scipy >= 1.18).
#
# pyfemmlib/scipy/fft.py gives scipy's names and signatures to the transforms
# the built-in numpy has. Each case below is one expression, evaluated by the
# engine and by CPython's scipy on the same data, and compared: the kind of
# result, its shape, and its values to 1e-11 of the largest; or, where scipy
# raises, the exception's type.
#
# Cases: the fourteen functions, each with scipy's defaults and with n=,
# axis= (1-D and 2-D arrays, even and odd lengths, real and complex data),
# s= for the 2-D transforms, all three values of norm=, the round trips,
# the hints scipy accepts (overwrite_x, workers), and what scipy refuses (a
# wrong norm, workers=0, a plan). The three import spellings are checked in
# the engine alone.
#
# KNOWN lists what the engine refuses on purpose, each with its reason; a
# KNOWN case that comes to agree with scipy fails as stale.
#
# Usage:  python3 ScipyFftTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes sfft_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

try:
    import numpy as np
    import scipy
    import scipy.fft as sf
except ImportError:
    print("ScipyFft SKIP (needs numpy and scipy in the Python that runs the suite)")
    sys.exit(0)
if tuple(int(v) for v in scipy.__version__.split(".")[:2]) < (1, 18):
    print("ScipyFft SKIP (the reference is scipy >= 1.18; this Python has %s -- set FEMM_SUITE_PYTHON)" % scipy.__version__)
    sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "sfft_tmp").replace("\\", "/")
PORT = 48197

SETUP = '''
x = np.array([1.0, 2.0, 0.5, -1.0, 3.0, 0.25])
xo = np.array([0.5, -2.0, 1.5, 4.0, -0.75, 2.0, 1.0])
z = np.array([1 + 2j, -0.5 + 0.25j, 3 - 1j, 0.75j, -2.0 + 0j, 1.5 - 0.5j])
M = np.array([[1.0, 2.0, 0.5, -1.0], [3.0, 0.25, -2.0, 1.5], [0.5, -0.5, 4.0, 2.0]])
Mz = np.array([[1 + 1j, 2 - 1j, 0.5j, -1.0 + 0j], [3 + 0.5j, 0.25 + 0j, -2j, 1.5 + 1j], [0.5 - 2j, -0.5 + 0j, 4 + 1j, 2 - 0.5j]])
'''

CASES = []
for f in ("fft", "ifft"):
    for a in ("x", "xo", "z", "[1, 2, 3, 4]"):
        CASES.append("sf.%s(%s)" % (f, a))
    CASES += ["sf.%s(x, 8)" % f, "sf.%s(x, n=4)" % f, "sf.%s(z, 9)" % f, "sf.%s(M)" % f, "sf.%s(M, axis=0)" % f,
              "sf.%s(M, axis=-2)" % f, "sf.%s(Mz, 6, 1)" % f, "sf.%s(Mz, n=2, axis=0)" % f]
    for nm in ("backward", "ortho", "forward"):
        CASES += ["sf.%s(z, norm='%s')" % (f, nm), "sf.%s(M, 5, 0, '%s')" % (f, nm)]
for f in ("rfft", "ihfft"):
    CASES += ["sf.%s(x)" % f, "sf.%s(xo)" % f, "sf.%s(x, 8)" % f, "sf.%s(x, n=5)" % f, "sf.%s(M)" % f, "sf.%s(M, axis=0)" % f,
              "sf.%s(M, 6, 1)" % f]
    for nm in ("backward", "ortho", "forward"):
        CASES += ["sf.%s(xo, norm='%s')" % (f, nm), "sf.%s(x, 9, norm='%s')" % (f, nm)]
for f in ("irfft", "hfft"):
    CASES += ["sf.%s(z)" % f, "sf.%s(z, 7)" % f, "sf.%s(z, n=10)" % f, "sf.%s(z, n=4)" % f, "sf.%s(Mz)" % f, "sf.%s(Mz, axis=0)" % f,
              "sf.%s(Mz, 5, 1)" % f]
    for nm in ("backward", "ortho", "forward"):
        CASES += ["sf.%s(z, norm='%s')" % (f, nm), "sf.%s(z, 7, norm='%s')" % (f, nm)]
for f in ("fft2", "ifft2"):
    CASES += ["sf.%s(M)" % f, "sf.%s(Mz)" % f, "sf.%s(M, s=(4, 6))" % f, "sf.%s(Mz, (2, 3))" % f, "sf.%s(M, axes=(0, 1))" % f]
    for nm in ("backward", "ortho", "forward"):
        CASES += ["sf.%s(Mz, norm='%s')" % (f, nm), "sf.%s(M, s=(5, 5), norm='%s')" % (f, nm)]
CASES += ["sf.rfft2(M)", "sf.rfft2(M, s=(4, 6))", "sf.rfft2(M, norm='ortho')", "sf.rfft2(M, norm='forward')", "sf.rfft2(M, s=(4, 6), norm='ortho')",
          "sf.irfft2(Mz)", "sf.irfft2(Mz, s=(3, 5))", "sf.irfft2(Mz, norm='ortho')", "sf.irfft2(Mz, s=(3, 5), norm='forward')"]
# the first axis counted from the end
CASES += ["sf.rfft(M, axis=-2)", "sf.irfft(Mz, axis=-2)", "sf.hfft(Mz, axis=-2)", "sf.ihfft(M, axis=-2)", "sf.fft(M, 5, -2)",
          "sf.rfft(M, 5, -2)", "sf.irfft(Mz, 5, -2)", "sf.fft(x, axis=1)", "sf.fft(M, axis=2)", "sf.fftshift(M, axes=-2)",
          "sf.rfft(M, axis=-3)", "sf.hfft(z, axis=1)", "sf.fftshift(x, axes=1)", "sf.ifftshift(M, axes=(0, 2))"]
# round trips
CASES += ["sf.ifft(sf.fft(z))", "sf.irfft(sf.rfft(x), 6)", "sf.irfft(sf.rfft(xo), 7)", "sf.ifft2(sf.fft2(Mz))",
          "sf.irfft2(sf.rfft2(M), s=(3, 4))", "sf.ifft(sf.fft(z, norm='ortho'), norm='ortho')",
          "sf.irfft(sf.rfft(xo, norm='forward'), 7, norm='forward')", "sf.hfft(sf.ihfft(x), 6)"]
# the helpers
for f in ("fftfreq", "rfftfreq"):
    CASES += ["sf.%s(8)" % f, "sf.%s(9)" % f, "sf.%s(8, 0.1)" % f, "sf.%s(9, d=0.25)" % f, "sf.%s(1)" % f]
for f in ("fftshift", "ifftshift"):
    CASES += ["sf.%s(x)" % f, "sf.%s(xo)" % f, "sf.%s(M)" % f, "sf.%s(M, axes=0)" % f, "sf.%s(M, axes=1)" % f, "sf.%s(M, axes=(0, 1))" % f,
              "sf.%s(sf.fftfreq(9, 0.5))" % f, "sf.%s([0, 1, 2, 3, 4, -4, -3, -2, -1])" % f]
# the hints, and what scipy refuses
CASES += ["sf.fft(x, overwrite_x=True)", "sf.fft(x, workers=2)", "sf.fft(x, workers=-1)", "sf.rfft(x, workers=1)", "sf.fft2(M, workers=2)",
          "sf.fft(x, workers=0)", "sf.fft(x, norm='unitary')", "sf.rfft(x, norm='none')", "sf.fft(x, plan=1)", "sf.irfft2(Mz, plan=1)",
          "sf.fftfreq(8, 0.1, xp=np)"]
# beyond what is built in
CASES += ["sf.fft2(np.array([1.0, 2.0, 3.0]))", "sf.fft2(M, axes=(1, 0))"]

KNOWN = {
    "sf.fftfreq(8, 0.1, xp=np)": "there is one array library here; choosing one is refused",
    "sf.fft2(np.array([1.0, 2.0, 3.0]))": "scipy refuses a 1-D array for the two default axes too, with another exception",
    "sf.fft2(M, axes=(1, 0))": "the 2-D transforms take a 2-D array over its two axes in order",
}

ENGINE = r'''
import numpy as np
import scipy.fft as sf
@SETUP@
def ser(v):
    if hasattr(v, "shape"):
        out = ["A", "x".join(str(d) for d in v.shape) or "s"]
        for e in v.flatten():
            c = complex(e)
            out.append(repr(c.real)); out.append(repr(c.imag))
        return " ".join(out)
    c = complex(v)
    return "S " + repr(c.real) + " " + repr(c.imag)
CASES = @CASES@
for k, expr in enumerate(CASES):
    try:
        print("C", k, ser(eval(expr)))
    except Exception as e:
        print("C", k, "E", type(e).__name__, "|", str(e).replace("\n", " ")[:120])
# the spellings of the import
ok = []
import scipy
ok.append(scipy.fft.fft is sf.fft)
from scipy import fft as _m
ok.append(_m.rfft is sf.rfft)
from scipy.fft import fft, ifft, fftfreq, fftshift
ok.append(fft is sf.fft and fftfreq is sf.fftfreq)
ok.append("fft" in dir(scipy))
try:
    sf.fftn
    ok.append(False)
except AttributeError:
    ok.append(True)
print("IMPORTS", ok)
print("DONE")
'''


def ser(v):
    if hasattr(v, "shape") and v.shape != ():
        flat = [complex(e) for e in np.asarray(v).flatten()]
        return ("A", "x".join(str(d) for d in v.shape), flat)
    return ("S", "", [complex(v)])


def main():
    eng = ENGINE.replace("@SETUP@", SETUP).replace("@CASES@", repr(CASES))
    sp = BASE + "_run.py"
    with open(sp, "w") as f:
        f.write(eng)
    try:
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=900)
    finally:
        for fn in os.listdir(HERE):
            if fn.startswith("sfft_tmp"):
                try:
                    os.remove(os.path.join(HERE, fn))
                except OSError:
                    pass
    out = r.stdout
    if "DONE" not in out:
        print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, out[-2500:], r.stderr[-1500:]))
        sys.exit(1)
    got = {}
    imports = ""
    for l in out.splitlines():
        w = l.split()
        if len(w) >= 3 and w[0] == "C":
            got[int(w[1])] = w[2:]
        if l.startswith("IMPORTS"):
            imports = l
    ns = {"np": np, "sf": sf}
    exec(SETUP, ns)
    fails, worst, agree, known = [], 0.0, 0, 0
    for k, expr in enumerate(CASES):
        e = got.get(k)
        if e is None:
            fails.append("%s: the engine gave no answer" % expr)
            continue
        try:
            want = ser(eval(expr, ns))
        except Exception as ex:
            want = ("E", type(ex).__name__, [])
        verdict = None
        if want[0] == "E":
            if e[0] != "E":
                verdict = "scipy raises %s, the engine answers" % want[1]
            elif e[1] != want[1]:
                verdict = "scipy raises %s, the engine %s (%s)" % (want[1], e[1], " ".join(e[3:])[:70])
        elif e[0] == "E":
            verdict = "the engine raises %s (%s), scipy answers" % (e[1], " ".join(e[3:])[:70])
        elif e[0] != want[0] or (e[0] == "A" and e[1] != want[1]):
            verdict = "the engine gives %s %s, scipy %s %s" % (e[0], e[1], want[0], want[1])
        else:
            vals = e[2:] if e[0] == "A" else e[1:]
            mine = [complex(float(vals[2 * i]), float(vals[2 * i + 1])) for i in range(len(vals) // 2)]
            if len(mine) != len(want[2]):
                verdict = "the engine gives %d values, scipy %d" % (len(mine), len(want[2]))
            else:
                scale = max([abs(c) for c in want[2]] + [1e-300])
                err = max([abs(a - b) for a, b in zip(mine, want[2])] + [0.0]) / scale
                worst = max(worst, err)
                if not err < 1e-11:
                    verdict = "values differ by %.2g of the largest" % err
        if expr in KNOWN:
            if verdict is None:
                fails.append("%s: listed as KNOWN (%s) but agrees with scipy: stale" % (expr, KNOWN[expr]))
            else:
                known += 1
        elif verdict is not None:
            fails.append("%s: %s" % (expr, verdict))
        else:
            agree += 1
    if imports.replace(" ", "") != "IMPORTS[True,True,True,True,True]":
        fails.append("the import spellings: %s" % imports)
    if fails:
        for f in fails[:25]:
            print("  VIOLATION: " + f)
        print("SCIPY FFT CHECK FAILED: %d case(s) of %d" % (len(fails), len(CASES)))
        sys.exit(1)
    print("ScipyFft OK: %d cases agree with scipy %s's scipy.fft (worst %.1e of the largest value); %d known differences, "
          "each as listed; import scipy.fft, from scipy import fft and from scipy.fft import ... all work"
          % (agree, scipy.__version__, worst, known))


if __name__ == "__main__":
    main()
