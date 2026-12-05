# Quality refinement must stay linear on long thin features.
#
#     build/bin/femm_headless -run testing/LayerStackTest.py
#
# From a report on the mesher's issue tracker, 2 Dec 2026: a stack of N
# full-width thin layers (a laminated section) took time per triangle that
# doubled each time N doubled. Two causes, both in the segment index that
# refinement uses to ask "does this point encroach on a segment?". Each long
# layer side was registered in nearly every cell of a uniform grid, and erased
# from every one of them when it split; and the grid's bounding box was padded
# by 1 unit whatever the model's size, so a model drawn in metres fell into a
# handful of cells. Fixed in tangle 0.4.27 (tangle2 b1cf8ab) and 0.6.14
# (fable2 8c79d89): a multi-level index that holds each segment once.
#
# The model is drawn here, in metres as the report's was: N layers, each
# 20 mm wide and 40 um thick, each its own block with a mesh size of one
# layer thickness. It is meshed at N and at 4 N. Linear work means the time
# per node is the same at both (1.04 times, measured); quadratic work would
# make it four times as much, and the old index made it 2.97 times. The check
# is that it is less than twice as much: half way, on a log scale, between
# linear and quadratic.

import tempfile
import time

fails = []
D = tempfile.mkdtemp()
W, T = 0.02, 40e-6


def stack(n):
    """Draw and mesh an n-layer stack; (nodes, seconds in the mesher)."""
    newdocument(0)
    mi_probdef(0, "meters", "planar", 1e-8, 1, 30)
    mi_smartmesh(0)
    mi_getmaterial("Air")
    mi_addboundprop("A=0", 0, 0, 0, 0, 0, 0, 0, 0, 0)
    for k in range(n + 1):
        mi_addnode(0, k * T)
        mi_addnode(W, k * T)
        mi_addsegment(0, k * T, W, k * T)
    for k in range(n):
        mi_addsegment(0, k * T, 0, (k + 1) * T)
        mi_addsegment(W, k * T, W, (k + 1) * T)
        mi_addblocklabel(W / 2, (k + 0.5) * T)
        mi_selectlabel(W / 2, (k + 0.5) * T)
        mi_setblockprop("Air", 0, T, "<None>", 0, 0, 0)
        mi_clearselected()
    for y in (0, n * T):
        mi_selectsegment(W / 2, y)
    mi_setsegmentprop("A=0", 0, 1, 0, 0)
    mi_clearselected()
    mi_saveas(D + "/stack%d.fem" % n)
    t0 = time.perf_counter()
    nodes = mi_createmesh()
    dt = time.perf_counter() - t0
    mi_close()
    return nodes, dt


N = 30
try:
    n1, t1 = stack(N)
    n2, t2 = stack(4 * N)
    ratio = (t2 / n2) / (t1 / n1)
    if not n2 > 3 * n1:
        fails.append("the 4 N stack has %d nodes against %d: not the model intended" % (n2, n1))
    if ratio >= 2:
        fails.append("time per node grew %.2f times from %d to %d layers (%.2f s for %d nodes, "
                     "%.2f s for %d): refinement is not linear" % (ratio, N, 4 * N, t1, n1, t2, n2))
except Exception as e:
    fails.append("the stack did not mesh: %r" % str(e)[:150])

if fails:
    for m in fails:
        print("   " + m)
    print("layer stack: %d FAILED" % len(fails))
else:
    print("layer stack: a stack of thin full-width layers, drawn in metres, meshes in linear time -- "
          "%d nodes at %d layers and %d at %d, the time per node %.2f times as much (about 3 before the "
          "segment index held each segment once)" % (n1, N, n2, 4 * N, ratio))
