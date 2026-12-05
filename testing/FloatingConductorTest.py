# FloatingConductorTest.py -- a floating conductor (a given total charge,
# current or heat flow) next to a fixed-value conductor (CPython; drives
# femm_headless).
#
# A femm group report, 27 Nov 2026: in electrostatics a floating foil 1 mm
# from a 1 V conductor came back at 0.03 V instead of 0.94 V, with no
# warning, once the mesh size on it reached about 0.95 times the gap -- when
# the mesher first places triangles across the gap with every corner on one
# of the two conductors. Where an element ties a floating conductor straight
# to a node of prescribed value, that coupling goes to the right-hand side as
# the element is assembled; the conductor's row then lost both halves of it
# (its diagonal was taken as minus the sum of the row's other entries, and
# its right-hand side was overwritten with the given total), so the
# conductor floated as if its neighbour were not there. FEMM 4.2 has the same
# code, in all three solvers that have floating conductors: electrostatics
# (belasolv), current flow (csolv) and heat (hsolv).
#
# Fixture: two coaxial conductors at r = 25 mm (1) and 50 mm (0), a foil at
# 26 mm (1 mm from the first) or at 49 mm (1 mm from the second), all 0.6 m
# long, in a grounded box; one uniform medium. Each physics solves Laplace's
# equation, so the foil's value is ln(50/rf)/ln(50/25) (axisymmetric) or
# (50 - rf)/(50 - 25) (planar), less what fringing at the ends takes.
#
# Checks, for each case and a mesh size on the conductors of 0.5, 1 and 2
# times the gap:
#  1. the foil's value does not depend on the mesh size, where it used to
#     jump at about 0.95 times the gap (to 1e-3 of the 1 V);
#  2. it is the coaxial (linear) value, to what fringing allows (5e-3);
#  3. held at the value the floating solve found, the foil carries no net
#     charge (current, heat flow): a check of the floating solution against
#     the fixed-value one on the same mesh, which no fringing touches
#     (to 1e-6 of what the 1 V conductor carries).
#
# Usage:  python3 FloatingConductorTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes fc_tmp* scratch files.
# Exits nonzero on any violation.

import math, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "fc_tmp").replace("\\", "/")
PORT = 48174

ENGINE = r'''
D = "@BASE@"
A, B, HALF, R, H = 0.025, 0.05, 0.3, 0.1, 0.4
GAP = 0.001

def build(phys, kind, rf, h, fixed):
    # phys: 'e' electrostatics, 'c' current flow, 'h' heat
    tag = "%s%s%d%d%s" % (phys, kind, int(rf * 1e3), int(h * 1e5), "f" if fixed is not None else "")
    if phys == "e":
        newdocument(1)
        ei_probdef("meters", kind, 1e-12, 1, 25)
        ei_addmaterial("m", 4.2, 4.2, 0)
        cp, sp, bp = ei_addconductorprop, ei_setsegmentprop, ei_setblockprop
        an, ase, ss, cs, al, sl = ei_addnode, ei_addsegment, ei_selectsegment, ei_clearselected, ei_addblocklabel, ei_selectlabel
    elif phys == "c":
        newdocument(3)
        ci_probdef("meters", kind, 0, 1e-12, 1, 25)
        ci_addmaterial("m", 5.8e7, 5.8e7, 0, 0, 0, 0)
        cp, sp, bp = ci_addconductorprop, ci_setsegmentprop, ci_setblockprop
        an, ase, ss, cs, al, sl = ci_addnode, ci_addsegment, ci_selectsegment, ci_clearselected, ci_addblocklabel, ci_selectlabel
    else:
        newdocument(2)
        hi_probdef("meters", kind, 1e-12, 1, 25)
        hi_addmaterial("m", 1, 1, 0, 0)
        cp, sp, bp = hi_addconductorprop, hi_setsegmentprop, hi_setblockprop
        an, ase, ss, cs, al, sl = hi_addnode, hi_addsegment, hi_selectsegment, hi_clearselected, hi_addblocklabel, hi_selectlabel
    cp("hv", 1, 0, 1)
    cp("gnd", 0, 0, 1)
    cp("tap", 0, 0, 1)
    if fixed is None:
        cp("float", 0, 0, 0)
    else:
        cp("float", fixed, 0, 1)

    def seg(x1, y1, x2, y2, cond, size):
        an(x1, y1); an(x2, y2); ase(x1, y1, x2, y2)
        ss((x1 + x2) / 2, (y1 + y2) / 2)
        if size > 0:
            sp("<None>", size, 0, 0, 0, cond)
        else:
            sp("<None>", 0, 1, 0, 0, cond)
        cs()

    seg(A, -H, A, H, "hv", h)
    seg(A, H, R, H, "gnd", 0); seg(R, H, R, -H, "gnd", 0); seg(R, -H, A, -H, "gnd", 0)
    seg(B, -HALF, B, HALF, "tap", h)
    seg(rf, -HALF, rf, HALF, "float", h)
    al(0.08, 0); sl(0.08, 0)
    bp("m", 0, 4 * GAP, 0)
    cs()
    return tag

def solve(phys, kind, rf, h, fixed=None):
    tag = build(phys, kind, rf, h, fixed)
    if phys == "e":
        ei_saveas(D + "_" + tag + ".fee"); ei_analyze(1); ei_loadsolution()
        vf, qf = eo_getconductorproperties("float")[:2]
        vh, qh = eo_getconductorproperties("hv")[:2]
        eo_close(); ei_close()
    elif phys == "c":
        ci_saveas(D + "_" + tag + ".fec"); ci_analyze(1); ci_loadsolution()
        vf, qf = co_getconductorproperties("float")[:2]
        vh, qh = co_getconductorproperties("hv")[:2]
        co_close(); ci_close()
    else:
        hi_saveas(D + "_" + tag + ".feh"); hi_analyze(1); hi_loadsolution()
        vf, qf = ho_getconductorproperties("float")[:2]
        vh, qh = ho_getconductorproperties("hv")[:2]
        ho_close(); hi_close()
    return complex(vf).real, complex(qf).real, complex(qh).real

for phys, kind, rf in (("e", "axi", 0.026), ("e", "axi", 0.049), ("e", "planar", 0.026),
                       ("c", "axi", 0.026), ("h", "axi", 0.026)):
    for m in (0.5, 1.0, 2.0):
        h = m * GAP
        vf, qf, qh = solve(phys, kind, rf, h)
        vx, qx, qhx = solve(phys, kind, rf, h, vf)
        print("FC", phys, kind, repr(rf), repr(m), repr(vf), repr(qx), repr(qhx))
print("DONE")
'''

LABEL = {"e": "electrostatics", "c": "current flow", "h": "heat"}


def main():
    eng = ENGINE.replace("@BASE@", BASE)
    sp = BASE + "_run.py"
    with open(sp, "w") as f:
        f.write(eng)
    try:
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=3600)
    finally:
        for fn in os.listdir(HERE):
            if fn.startswith("fc_tmp"):
                try:
                    os.remove(os.path.join(HERE, fn))
                except OSError:
                    pass
    out = r.stdout
    if "DONE" not in out:
        print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, out[-2500:], r.stderr[-1500:]))
        sys.exit(1)
    fails, notes = [], []
    cases = {}
    for l in out.splitlines():
        w = l.split()
        if not w or w[0] != "FC":
            continue
        key = (w[1], w[2], float(w[3]))
        cases.setdefault(key, []).append((float(w[4]), float(w[5]), float(w[6]), float(w[7])))
    for (phys, kind, rf), rows in cases.items():
        what = "%s, %s, foil at %g mm" % (LABEL[phys], kind, rf * 1e3)
        want = math.log(0.05 / rf) / math.log(2) if kind == "axi" else (0.05 - rf) / 0.025
        vs = [r[1] for r in rows]
        spread = max(vs) - min(vs)
        notes.append("%s: %s at 0.5, 1, 2 gaps (formula %.4f)" % (what, ", ".join("%.5f" % v for v in vs), want))
        if spread > 1e-3:
            fails.append("%s: the foil's value moves with the mesh size by %.3g (%s)" % (what, spread, vs))
        for m, v, qx, qhx in rows:
            if abs(v - want) > 5e-3:
                fails.append("%s, mesh %g gaps: the foil at %.5f, the formula gives %.5f" % (what, m, v, want))
            if abs(qx) > 1e-6 * abs(qhx):
                fails.append("%s, mesh %g gaps: held at its floating value the foil carries %.3g (the 1 V conductor %.3g)"
                             % (what, m, qx, qhx))
    if len(cases) != 5:
        fails.append("%d cases ran, 5 wanted" % len(cases))
    if fails:
        print("FloatingConductor FAIL: %d" % len(fails))
        for f in fails:
            print("  " + f)
        for n in notes:
            print("  (" + n + ")")
        sys.exit(1)
    # the notes first: the suite reads a row's verdict from its LAST line
    for n in notes:
        print("  (" + n + ")")
    print("FloatingConductor OK: a floating conductor 1 mm from a fixed one, meshed at 0.5 to 2 gaps -- electrostatics "
          "(axisymmetric beside 1 V and beside 0 V, planar), current flow, heat: its value is the coaxial one and "
          "does not move with the mesh; held there, it carries nothing")


if __name__ == "__main__":
    main()
