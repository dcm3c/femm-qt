# OffMeshEndTest.py -- the potential-difference line integrals with an end off
# the mesh, and the depth of a magnetics file that has none (CPython; drives
# femm_headless).
#
# 1. E.t (electrostatics, current flow) and G.t (heat flow) are the potential
#    at the contour's first point minus that at its last. Each end was read
#    into ONE shared point-value struct, which GetPointValues leaves untouched
#    off the mesh, so an end off the mesh read the other end's value and the
#    result was 0 (inherited from FEMM 4.2). Each end has its own struct now,
#    as in magnetics' B.n: an end off the mesh counts as 0. Checked on a slab
#    whose potential is exactly 10 + x (x in mm), for both ends on, the end
#    off, the start off, and both off.
# 2. A v3.2 magnetics file carries no [Depth]; 3.2 computed everything per
#    meter, so the depth is 1 m in the model's units (FEMM 4.2, and the other
#    three readers, did this; the magnetics reader had lost it and gave 1
#    length unit). Checked in inches and millimeters.
#
# Usage:  python3 OffMeshEndTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes ome_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "ome_tmp").replace("\\", "/")
PORT = 48155

V32 = """[Format]      =  3.2
[Frequency]   =  0
[Precision]   =  1e-008
[MinAngle]    =  30
[LengthUnits] =  %s
[ProblemType] =  planar
[Coordinates] =  cartesian
[Comment]     =  "a v3.2 file: no [Depth]"
[PointProps]   = 0
[BdryProps]  = 0
[BlockProps]  = 0
[CircuitProps]  = 0
[NumPoints] = 0
[NumSegments] = 0
[NumArcSegments] = 0
[NumHoles] = 0
[NumBlockLabels] = 0
"""

ENGINE = r'''
D = "%(base)s"

def slab(kind):
    # a 10 mm square, potential 10 on the left edge and 20 on the right:
    # exactly 10 + x inside
    p = {1: "ei", 2: "hi", 3: "ci"}[kind]
    newdocument(kind)
    if kind == 1:
        ei_probdef("millimeters", "planar", 1e-10, 1, 30)
        ei_addmaterial("m", 1, 1, 0)
        ei_addboundprop("lo", 10, 0, 0, 0, 0)
        ei_addboundprop("hi", 20, 0, 0, 0, 0)
    elif kind == 2:
        hi_probdef("millimeters", "planar", 1e-10, 1, 30)
        hi_addmaterial("m", 1, 1, 0)
        hi_addboundprop("lo", 0, 10)
        hi_addboundprop("hi", 0, 20)
    else:
        ci_probdef("millimeters", "planar", 0, 1e-10, 1, 30)
        ci_addmaterial("m", 1e6, 1e6, 0, 0, 0, 0)
        ci_addboundprop("lo", 10, 0, 0, 0, 0)
        ci_addboundprop("hi", 20, 0, 0, 0, 0)
    g = globals()
    g[p + "_drawrectangle"](0, 0, 10, 10)
    for x, prop in ((0, "lo"), (10, "hi")):
        g[p + "_selectsegment"](x, 5)
        g[p + "_setsegmentprop"](prop, 0, 1, 0, 0, "<None>")
        g[p + "_clearselected"]()
    g[p + "_addblocklabel"](5, 5)
    g[p + "_selectlabel"](5, 5)
    g[p + "_setblockprop"]("m", 1, 0, 0)
    g[p + "_clearselected"]()
    g[p + "_saveas"](D + "_%%d.%%s" %% (kind, {1: "fee", 2: "feh", 3: "fec"}[kind]))
    g[p + "_analyze"](1)
    g[p + "_loadsolution"]()
    o = {1: "eo", 2: "ho", 3: "co"}[kind]
    for tag, a, b in (("on", (2, 5), (8, 5)), ("endoff", (5, 5), (15, 5)),
                      ("startoff", (15, 5), (5, 5)), ("bothoff", (15, 5), (25, 5))):
        g[o + "_clearcontour"]()
        g[o + "_addcontour"](*a)
        g[o + "_addcontour"](*b)
        v = g[o + "_lineintegral"](0)[0]
        print("L", kind, tag, repr(complex(v).real))
    g[o + "_close"]()
    g[p + "_close"]()

for kind in (1, 2, 3):
    slab(kind)

for units in ("inches", "millimeters"):
    opendocument(D + "_v32_" + units + ".fem")
    print("DEPTH", units, repr(mi_getprobleminfo()[2]))
    mi_close()
print("DONE")
'''


def main():
    for units in ("inches", "millimeters"):
        with open(BASE + "_v32_" + units + ".fem", "w") as f:
            f.write(V32 % units)
    with open(BASE + ".py", "w") as f:
        f.write(ENGINE % {"base": BASE})
    r = subprocess.run([BIN, "--port", str(PORT), "-run", BASE + ".py"], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=900)
    L, DEPTH = {}, {}
    for ln in r.stdout.splitlines():
        w = ln.split()
        if w[:1] == ["L"]:
            L[(int(w[1]), w[2])] = float(w[3])
        elif w[:1] == ["DEPTH"]:
            DEPTH[w[1]] = float(w[2])
    fails = []
    if "DONE" not in r.stdout:
        fails.append("the engine script did not finish (exit %d)\n%s%s" % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
    else:
        # potential 10 + x: at x = 2, 5, 8 it is 12, 15, 18; off the mesh it counts as 0
        want = {"on": 12.0 - 18.0, "endoff": 15.0, "startoff": -15.0, "bothoff": 0.0}
        name = {1: "electrostatics E.t", 2: "heat flow G.t", 3: "current flow E.t"}
        for kind in (1, 2, 3):
            for tag, w in want.items():
                got = L.get((kind, tag))
                if got is None or abs(got - w) > 1e-6:
                    fails.append("%s, %s: %r, expected %g" % (name[kind], tag, got, w))
        for units, w in (("inches", 1 / 0.0254), ("millimeters", 1000.0)):
            got = DEPTH.get(units)
            if got is None or abs(got - w) > 1e-9 * w:
                fails.append("a v3.2 magnetics file in %s: depth %r, expected %g (1 m)" % (units, got, w))
    for f in os.listdir(HERE):
        if f.startswith("ome_tmp"):
            try:
                os.remove(os.path.join(HERE, f))
            except OSError:
                pass
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("OFF-MESH END CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("off-mesh ends: E.t / G.t / E.t with an end off the mesh count it as 0 in all three physics; "
          "a v3.2 magnetics file gets a depth of 1 m")


if __name__ == "__main__":
    main()
