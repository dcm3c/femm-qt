# AxiCurrentBalanceTest.py -- the total current of a solid conductor, by block
# integral, is its circuit's current: axisymmetric as well as planar
# (CPython; drives femm_headless).
#
# The current density of a solid conductor in a circuit has a part from the
# circuit's voltage, which in an axisymmetric model goes as 1/r. The solver
# takes 1/r at each element's centroid. The postprocessor took it corner by
# corner (as FEMM 4.2 does), so the block integral of the current density
# came out O(h^2) from the current the solve had imposed: 100.03 A for 100 A
# on a 1 mm mesh at r = 26 mm, 101.4 A on a 3 mm mesh at r = 14 mm. Integrals
# now use the solver's own quadrature and balance to rounding on any mesh;
# plots and point values keep the corner values.
#
# Fixture: two copper rings (planar: two bars) in one series circuit carrying
# 100 A, on a coarse mesh and a finer one.
#
# Checks, at DC and at 200 Hz, axisymmetric and planar: each conductor's block
# integral of total current is 100 A to 1e-9, whatever the mesh.
#
# Usage:  python3 AxiCurrentBalanceTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes acb_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "acb_tmp").replace("\\", "/")
PORT = 48195

ENGINE = r'''
D = "@BASE@"
def draw(freq, mesh, geom):
    newdocument(0)
    mi_probdef(freq, "millimeters", geom, 1e-10, 100, 30)
    mi_smartmesh(0)
    mi_addmaterial("Air", 1, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0)
    mi_addmaterial("Copper", 1, 1, 0, 0, 58, 0, 0, 1, 0, 0, 0, 1, 0)
    mi_addboundprop("A=0", 0, 0, 0, 0, 0, 0, 0, 0, 0)
    mi_addcircprop("bars", 100, 1)
    if geom == "axi":
        mi_drawrectangle(0, -100, 150, 100)
        edges = ((75, -100), (150, 0), (75, 100))
    else:
        mi_drawrectangle(-150, -100, 150, 100)
        edges = ((0, -100), (150, 0), (0, 100), (-150, 0))
    for (x, y) in edges:
        mi_selectsegment(x, y)
    mi_setsegmentprop("A=0", 0, 1, 0, 0); mi_clearselected()
    for x in (14, 60):
        mi_drawrectangle(x - 6, -8, x + 6, 8)
        mi_addblocklabel(x, 0); mi_selectlabel(x, 0)
        mi_setblockprop("Copper", 0, mesh, "bars", 0, 0, 1); mi_clearselected()
    mi_addblocklabel(100, 70); mi_selectlabel(100, 70)
    mi_setblockprop("Air", 0, 10, "<None>", 0, 0, 0); mi_clearselected()
    mi_saveas(D + ".fem")

for geom in ("axi", "planar"):
    for freq in (0, 200):
        for mesh in (3.0, 1.0):
            draw(freq, mesh, geom)
            mi_analyze(1)
            mi_loadsolution()
            out = []
            for x in (14, 60):
                mo_selectblock(x, 0)
                z = complex(mo_blockintegral(7))
                mo_clearblock()
                out += [repr(z.real), repr(z.imag)]
            c = complex(mo_getcircuitproperties("bars")[0])
            print("R", geom, freq, mesh, repr(c.real), *out)
            mo_close(); mi_close()
print("DONE")
'''


def main():
    sp = BASE + "_run.py"
    with open(sp, "w") as f:
        f.write(ENGINE.replace("@BASE@", BASE))
    try:
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=1800)
    finally:
        for fn in os.listdir(HERE):
            if fn.startswith("acb_tmp"):
                try:
                    os.remove(os.path.join(HERE, fn))
                except OSError:
                    pass
    out = r.stdout
    if "DONE" not in out:
        print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, out[-2500:], r.stderr[-1500:]))
        sys.exit(1)
    fails, worst, n = [], 0.0, 0
    for l in out.splitlines():
        w = l.split()
        if len(w) != 9 or w[0] != "R":
            continue
        n += 1
        circ = float(w[4])
        for k, what in ((5, "inner"), (7, "outer")):
            z = complex(float(w[k]), float(w[k + 1]))
            e = abs(z - circ) / abs(circ)
            worst = max(worst, e)
            if not e < 1e-9:
                fails.append("%s, %s Hz, mesh %s: the %s conductor's block integral is %r A, its circuit carries %r A"
                             % (w[1], w[2], w[3], what, z, circ))
    if n != 8:
        fails.append("%d cases came back, want 8" % n)
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("AXI CURRENT BALANCE CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("AxiCurrentBalance OK: a solid conductor's block integral of current is its circuit's current, axisymmetric and "
          "planar, DC and 200 Hz, on a 3 mm and a 1 mm mesh (worst %.1e)" % worst)


if __name__ == "__main__":
    main()
