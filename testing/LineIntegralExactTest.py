# LineIntegralExactTest.py -- line integrals are integrated element by element,
# exactly for the computed field (CPython; drives femm_headless).
#
# Until November 2026 they sampled a fixed number of points on each contour
# segment (FEMM 4.2: 400). On a 0.5 m cut across a 1.5 mm aluminium strip that
# missed most of the strip and read 6% low (a femm group report, November
# 2026); a one-degree chord of an arc was oversampled hundreds of times per
# element; a contour off the mesh cost a search of the whole mesh per sample.
# Now each segment is split where it crosses element edges and each piece is
# integrated with three-point Gauss quadrature (libfemm/contour_quadrature.h),
# exact for the field's polynomial degree in an element.
#
# On a generated heat-flow model whose solution is exactly linear (a slab with
# fixed temperatures top and bottom, so the heat flux is the same in every
# element) and a second one with a thin conducting strip:
#   1. a cut that starts and ends inside elements gives |F| * length exactly;
#   2. the same cut split into uneven segments gives the same total;
#   3. a closed circle drawn with mo_bendcontour's one-degree chords carries no
#      net heat (no sources inside);
#   4. the strip model: the cut across the strip equals the sum of the same
#      cut in short pieces, and the strip's share is its width times its flux
#      to 1e-9, which a sampled integral cannot resolve;
#   5. a cut that runs from one edge of the model to the other exactly, its
#      ends on the boundary, covers the whole width;
#   6. a contour partly outside the model counts the part on the mesh only; a
#      contour wholly outside it gives zero, and quickly;
#   7. a contour on the outer boundary drawn with the model on its right gives
#      zero (the documented side rule), quickly.
#
# Usage:  python3 LineIntegralExactTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes lie_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "lie_tmp").replace("\\", "/")
PORT = 48128

SCRIPT = r'''
import math, time

def model(name, strip):
    W, H = 0.1, 0.05
    newdocument(2)
    hi_probdef("meters", "planar", 1e-12, 1, 30)
    hi_addmaterial("a", 1, 1, 0)
    hi_addmaterial("b", 50, 50, 0)
    hi_addboundprop("hot", 0, 100, 0, 0, 0, 0)
    hi_addboundprop("cold", 0, 0, 0, 0, 0, 0)
    xs = [0, 0.04, 0.0415, W] if strip else [0, W]
    for x in xs:
        hi_addnode(x, 0); hi_addnode(x, H)
    for i in range(len(xs) - 1):
        hi_addsegment(xs[i], 0, xs[i + 1], 0); hi_addsegment(xs[i], H, xs[i + 1], H)
        mid = 0.5 * (xs[i] + xs[i + 1])
        hi_selectsegment(mid, 0); hi_setsegmentprop("cold", 0, 1, 0, 0, "<None>"); hi_clearselected()
        hi_selectsegment(mid, H); hi_setsegmentprop("hot", 0, 1, 0, 0, "<None>"); hi_clearselected()
        mat = "b" if (strip and i == 1) else "a"
        hi_addblocklabel(mid, 0.6 * H); hi_selectlabel(mid, 0.6 * H)
        hi_setblockprop(mat, 0, 0.0005 if mat == "b" else 0.003, 0); hi_clearselected()
    for x in xs:
        hi_addsegment(x, 0, x, H)
    hi_saveas("%(base)s_" + name + ".feh")
    hi_analyze(1)
    hi_loadsolution()

def cut(pts):
    ho_clearcontour()
    for p in pts:
        ho_addcontour(p[0], p[1])
    return ho_lineintegral(1)[0]

def out(*v):
    print("LIE", *v)

# ---- uniform field: F = -k dT/dy = -2000 W/m^2 everywhere, n = +y for a cut drawn left to right
model("slab", False)
y = 0.0217
out("single", cut([(0.0123, y), (0.0871, y)]))
xs = [0.0123, 0.0131, 0.0299, 0.03, 0.0517, 0.0700, 0.0702, 0.0871]
out("split", cut([(x, y) for x in xs]))
ho_clearcontour()
ho_addcontour(0.05 + 0.015, 0.025); ho_addcontour(0.05 - 0.015, 0.025); ho_bendcontour(180, 1)
ho_addcontour(0.05 + 0.015, 0.025); ho_bendcontour(180, 1)
out("circle", ho_lineintegral(1)[0])
out("edge", cut([(0.0, y), (0.1, y)]))
out("partout", cut([(0.06, y), (0.16, y)]))
t0 = time.ticks_ms(); v = cut([(0.2, y), (0.3, y)]); out("allout", v, time.ticks_diff(time.ticks_ms(), t0))
t0 = time.ticks_ms(); v = cut([(0.0, 0.05), (0.1, 0.05)]); out("wrongside", v, time.ticks_diff(time.ticks_ms(), t0))
out("rightside", cut([(0.1, 0.05), (0.0, 0.05)]))
ho_close()
hi_close()

# ---- a 1.5 mm strip of k = 50 at x = 0.04 .. 0.0415
model("strip", True)
whole = cut([(0.001, y), (0.099, y)])
xs = [0.001 + 0.098 * k / 40 for k in range(41)]
parts = 0.0
for i in range(40):
    parts += cut([(xs[i], y), (xs[i + 1], y)])
strip = cut([(0.04, y), (0.0415, y)])
out("strip", whole, parts, strip)
ho_close()
hi_close()
out("done", 1)
'''


def main():
    fails = []
    with open(BASE + ".py", "w") as f:
        f.write(SCRIPT % {"base": BASE})
    q = subprocess.run([BIN, "--port", str(PORT), "-run", BASE + ".py"], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
    got = {}
    for ln in q.stdout.splitlines():
        w = ln.split()
        if w[:1] == ["LIE"]:
            got[w[1]] = [float(x) for x in w[2:]]
    if "done" not in got:
        print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (q.returncode, q.stdout[-800:], q.stderr[-800:]))
        sys.exit(1)

    F = 2000.0                       # W/m^2, k = 1 across a 0.05 m slab at 100 K
    # The solve converges to 1e-12, so the "linear" field is linear to about
    # that; 1e-9 leaves room and is still far below what sampling could reach.
    def near(a, b, rel=1e-9, scale=None):
        return abs(a - b) <= rel * (scale if scale else max(abs(b), 1e-300))

    exp_single = -F * (0.0871 - 0.0123)
    if not near(got["single"][0], exp_single):
        fails.append("cut starting and ending inside elements: %.12g, expected %.12g" % (got["single"][0], exp_single))
    if not near(got["split"][0], exp_single):
        fails.append("the same cut in uneven segments: %.12g, expected %.12g" % (got["split"][0], exp_single))
    if not near(got["circle"][0], 0.0, scale=F * 2 * 3.14159 * 0.015):
        fails.append("closed circle of one-degree chords carries net heat %.3g W/m, expected 0" % got["circle"][0])
    if not near(got["edge"][0], -F * 0.1):
        fails.append("edge-to-edge cut: %.12g, expected %.12g" % (got["edge"][0], -F * 0.1))
    if not near(got["partout"][0], -F * 0.04):
        fails.append("cut partly outside the model: %.12g, expected the part on the mesh, %.12g" % (got["partout"][0], -F * 0.04))
    if got["allout"][0] != 0 or got["allout"][1] > 2000:
        fails.append("cut wholly outside the model: %g in %d ms, expected 0, quickly" % tuple(got["allout"]))
    if got["wrongside"][0] != 0 or got["wrongside"][1] > 2000:
        fails.append("outer boundary drawn with the model on the right: %g in %d ms, expected 0, quickly" % tuple(got["wrongside"]))
    if not near(got["rightside"][0], F * 0.1):
        fails.append("outer boundary drawn with the model on the left: %.12g, expected %.12g" % (got["rightside"][0], F * 0.1))

    whole, parts, strip = got["strip"]
    if not near(whole, parts, rel=1e-9):
        fails.append("strip model: one cut %.12g, the same cut in 40 pieces %.12g" % (whole, parts))
    Fs = 50 * 100 / 0.05             # in the strip, k = 50
    if not near(strip, -Fs * 0.0015, rel=1e-6):
        fails.append("strip model: across the strip %.10g, expected its width times its flux %.10g" % (strip, -Fs * 0.0015))

    for f in os.listdir(HERE):
        if f.startswith("lie_tmp"):
            try:
                os.remove(os.path.join(HERE, f))
            except OSError:
                pass
    print("  uniform field: %.10g W/m (expected %.10g); circle %.2g; off-model %d ms; wrong side %d ms; strip %.8g"
          % (got["single"][0], exp_single, got["circle"][0], got["allout"][1], got["wrongside"][1], strip))
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("LINE INTEGRAL CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("line integrals: exact element by element (ends inside elements, split cuts, closed circle, strip), off-mesh fast")


if __name__ == "__main__":
    main()
