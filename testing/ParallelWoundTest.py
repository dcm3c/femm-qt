# ParallelWoundTest.py -- a parallel circuit made only of wound blocks reports
# the same voltage as the same coil in a series circuit (CPython; drives
# femm_headless).
#
# A wound block (stranded, magnet or Litz wire) has no bulk conductivity in a
# circuit's integrals, so a parallel circuit with no solid block cannot solve
# for a common voltage gradient: the solver spreads the circuit current evenly
# over the blocks' area. mo_getcircuitproperties then has to compute the
# voltage from the field, and FEMM 4.2 (and this port until 27 Nov 2026) took
# 2 pi f <A> -- no j, no resistive drop -- so a Litz coil driven in parallel
# reported its inductive voltage as real: enormous real power, small negative
# reactive power (a femm group report, 25 Nov 2026). At DC it reported 0 V.
#
# One Litz ring, solved as a one-turn series circuit and as a parallel
# circuit, axisymmetric at 10 kHz and at DC, and planar at 10 kHz:
#   - voltage and flux linkage agree between the two, to 1e-9 relative;
#   - at AC, Re(V I*)/2 equals the block's losses (block integral 6), to 1e-5.
#
# Usage:  python3 ParallelWoundTest.py [path-to-femm_headless]

import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48167

CASES = [("axisymmetric, 10 kHz", "axi", 10000.0),
         ("axisymmetric, DC", "axi", 0.0),
         ("planar, 10 kHz", "planar", 10000.0)]

ENGINE = r'''
CASES = %r
WORK = %r
out = open(WORK + "/out.txt", "w")

def c(z):
    return complex(z) if isinstance(z, complex) else complex(float(z), 0.0)

def solve(kind, f, par):
    newdocument(0)
    mi_probdef(f, "millimeters", kind, 1e-8, 100, 30)
    mi_addmaterial("Air", 1, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0)
    # Litz wire (LamType 5): 100 strands of 0.2 mm copper, fill 0.5
    mi_addmaterial("Litz", 1, 1, 0, 0, 58, 0, 0, 0.5, 5, 0, 0, 100, 0.2)
    mi_addcircprop("drive", 2, 0 if par else 1)
    mi_drawrectangle(10, -2, 14, 2)
    mi_addblocklabel(12, 0)
    mi_selectlabel(12, 0)
    mi_setblockprop("Litz", 1, 0, "drive", 0, 0, 1)
    mi_clearselected()
    mi_makeABC(7, 60, 0, 0, 0)
    mi_addblocklabel(30, 30)
    mi_selectlabel(30, 30)
    mi_setblockprop("Air", 1, 0, "<None>", 0, 0, 0)
    mi_clearselected()
    mi_saveas(WORK + "/ring.fem")
    mi_analyze()
    mi_loadsolution()
    I, V, Fl = mo_getcircuitproperties("drive")
    mo_selectblock(12, 0)
    loss = mo_blockintegral(6)
    mo_clearblock()
    mo_close()
    mi_close()
    return [c(I), c(V), c(Fl), c(loss)]

for name, kind, f in CASES:
    vals = solve(kind, f, False) + solve(kind, f, True)
    out.write(" ".join("%%r %%r" %% (z.real, z.imag) for z in vals) + "\n")
out.close()
print("DONE")
'''


def main():
    work = tempfile.mkdtemp(prefix="femm_parwound_")
    try:
        sp = os.path.join(work, "s.py")
        with open(sp, "w") as f:
            f.write(ENGINE % (CASES, work.replace("\\", "/")))
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
            sys.exit(1)
        rows = []
        for line in open(os.path.join(work, "out.txt")):
            v = [float(x) for x in line.split()]
            rows.append([complex(v[2 * k], v[2 * k + 1]) for k in range(len(v) // 2)])
    finally:
        shutil.rmtree(work, ignore_errors=True)

    fails = []
    for (name, kind, f), z in zip(CASES, rows):
        Is, Vs, Fs, Ls, Ip, Vp, Fp, Lp = z
        for what, s, p in (("voltage", Vs, Vp), ("flux linkage", Fs, Fp)):
            err = abs(p - s) / abs(s)
            if not err <= 1e-9:
                fails.append("%s: %s in parallel %r, in series %r (relative %.2g)" % (name, what, p, s, err))
        if f > 0:
            P = (Vp * Ip.conjugate()).real / 2
            err = abs(P - Lp.real) / abs(Lp.real)
            # two quadratures of one field (the circuit's over the coil, the
            # block integral's per element): 7e-7 apart on Windows, so 1e-5;
            # the bug this row holds was off by a factor of 3 to 13
            if not err <= 1e-5:
                fails.append("%s: parallel Re(V I*)/2 = %.10g W, block losses %.10g W (relative %.2g)"
                             % (name, P, Lp.real, err))
    if fails:
        print("ParallelWound FAIL: %d checks" % len(fails))
        for m in fails:
            print("  " + m)
        sys.exit(1)
    print("ParallelWound OK: a Litz coil in a parallel circuit reports the voltage and flux linkage "
          "it reports in a one-turn series circuit (axisymmetric and planar, 10 kHz and DC), "
          "and Re(V I*)/2 equals its losses")


if __name__ == "__main__":
    main()
