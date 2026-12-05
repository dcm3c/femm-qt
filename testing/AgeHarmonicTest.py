# AgeHarmonicTest.py -- an anti-periodic sliding band in a HARMONIC solve
# (CPython; drives femm_headless).
#
# Where the far end of an anti-periodic band meets its image, two of the
# air-gap element's interpolation weights take a change of sign. The harmonic
# solver's test for "the last element of the band" compared the loop counter
# with a value the loop never reaches, so the sign was never changed. With
# the rotor aligned those two weights are zero and nothing shows; with it
# turned, the field is wrong, by 0.6 to 8 percent in the flux linkages of a
# skewed one-pole motor model. The static solver had the right test. The
# fault is in FEMM 4.2's prob2big.cpp and was found in November 2026, when
# the harmonic solver was first made to agree with the static one on such a
# model (the steady-state start of a transient run).
#
# The check needs nothing but the two solvers. With nothing conducting, a
# harmonic solution IS the static one: so on a 90-degree anti-periodic sector
# with a sliding band (testing/age_sector.fem), driven by two point currents,
# the vector potential from a harmonic solve at 1 Hz must equal the static
# one at every probe point, with the rotor aligned and with it turned.
#
# Usage:  python3 AgeHarmonicTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes ageh_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "ageh_tmp").replace("\\", "/")
PORT = 48137
ANGLES = (0.0, 7.3, -11.9, 33.0)

ENGINE = r'''
import math
D = "%(base)s"
H = "%(here)s"
opendocument(H + "/age_sector.fem")
mi_saveas(D + ".fem")
# a current in the rotor and one in the stator, so that flux crosses the band
mi_addpointprop("Irotor", 0, 100)
mi_addpointprop("Istator", 0, -60)
for (r, deg, name) in ((7.0, 30.0, "Irotor"), (15.0, 55.0, "Istator")):
    x = r * math.cos(math.radians(deg)); y = r * math.sin(math.radians(deg))
    mi_addnode(x, y); mi_selectnode(x, y); mi_setnodeprop(name, 0); mi_clearselected()
PROBES = [(r * math.cos(math.radians(t)), r * math.sin(math.radians(t)))
          for r in (6.0, 8.5, 9.8, 10.7, 13.0, 18.0) for t in (4.0, 21.0, 45.0, 68.0, 86.0)]
for ang in %(angles)r:
    mi_modifyboundprop("AGE", 10, ang)
    for freq in (0, 1):
        mi_probdef(freq)
        mi_analyze(1)
        mi_loadsolution()
        vals = []
        for (x, y) in PROBES:
            a = complex(mo_getpointvalues(x, y)[0])
            vals.append("%%r %%r" %% (a.real, a.imag))
        print("A", repr(ang), freq, " ".join(vals))
        mo_close()
mi_close()
print("DONE")
'''


def main():
    with open(BASE + ".py", "w") as f:
        f.write(ENGINE % {"base": BASE, "here": HERE.replace("\\", "/"), "angles": ANGLES})
    r = subprocess.run([BIN, "--port", str(PORT), "-run", BASE + ".py"], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=1200)
    got, done = {}, False
    for ln in r.stdout.splitlines():
        w = ln.split()
        if w[:1] == ["A"]:
            v = [float(x) for x in w[3:]]
            got[(float(w[1]), int(w[2]))] = [complex(v[i], v[i + 1]) for i in range(0, len(v), 2)]
        elif w[:1] == ["DONE"]:
            done = True
    for f in os.listdir(HERE):
        if f.startswith("ageh_tmp"):
            try:
                os.remove(os.path.join(HERE, f))
            except OSError:
                pass
    if not done or len(got) != 2 * len(ANGLES):
        print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, r.stdout[-1500:], r.stderr[-1200:]))
        sys.exit(1)
    fails = []
    for ang in ANGLES:
        s, h = got[(ang, 0)], got[(ang, 1)]
        scale = max(abs(z) for z in s)
        d = max(abs(a - b) for a, b in zip(s, h)) / scale
        print("  band turned %6.1f deg: harmonic against static, largest difference %.1e of the largest potential" % (ang, d))
        if d > 1e-6:
            fails.append("band at %g deg: the harmonic solution differs from the static one by %.2e" % (ang, d))
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("AGE HARMONIC CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("anti-periodic sliding band, harmonic: equals the static solution with the rotor aligned and turned (%d angles)" % len(ANGLES))


if __name__ == "__main__":
    main()
