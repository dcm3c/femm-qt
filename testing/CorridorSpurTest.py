# A vertex the mesher's constraint corridor wraps around must survive.
#
#     build/bin/femm_headless -run testing/CorridorSpurTest.py
#
# From a femm group report, 30 Nov 2026: a few thin rectangles side by side
# stopped the mesher with "Mesher failed (error 4)". To place a boundary
# segment, the mesher removes the triangles the segment crosses (the corridor)
# and fills that space in again. When the short end of one thin rectangle
# sits beside the long side of another, the corridor can wrap right around
# the first rectangle's corner. Filling in only the corridor's OUTER outline
# dropped that corner, and the segments meeting there could then never be
# placed. Fixed in tangle 0.4.25 (tangle2 a773264) and 0.6.13 (fable2
# 84de9b1): a vertex the corridor encloses is kept.
#
# The geometry is tangle2's corridor_spur.poly, drawn here. A wall
# (x 0.5..9.5, y 5.00..5.05), a strip below it (x 3..7, y 4.70..4.75) and a
# block above it (x 2.5..3.5, y 5.3..6.5) sit in a 10 x 10 box. The strip's
# upper-left corner (3, 4.75) has three Delaunay neighbours: the strip
# corner below it, and the block's two lower corners on the far side of the
# wall. So the corridor of either long side of the wall wraps around it.
# Up to tangle 0.4.24 this geometry gave error 4.

fails = []

import tempfile

D = tempfile.mkdtemp()

BOX = ((0, 0), (10, 0), (10, 10), (0, 10))
WALL = ((0.5, 5.00), (9.5, 5.00), (9.5, 5.05), (0.5, 5.05))
STRIP = ((3, 4.70), (7, 4.70), (7, 4.75), (3, 4.75))
BLOCK = ((2.5, 5.3), (3.5, 5.3), (3.5, 6.5), (2.5, 6.5))
SPUR = (3.0, 4.75)

newdocument(0)
mi_probdef(0, "inches", "planar", 1e-8, 1, 30)
mi_getmaterial("Air")
mi_addboundprop("A=0", 0, 0, 0, 0, 0, 0, 0, 0, 0)
for poly in (BOX, WALL, STRIP, BLOCK):
    for x, y in poly:
        mi_addnode(x, y)
    for k in range(4):
        (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % 4]
        mi_addsegment(x1, y1, x2, y2)
for k in range(4):
    (x1, y1), (x2, y2) = BOX[k], BOX[(k + 1) % 4]
    mi_selectsegment((x1 + x2) / 2, (y1 + y2) / 2)
mi_setsegmentprop("A=0", 0, 1, 0, 0)
mi_clearselected()
for x, y in ((1, 1), (5, 5.025), (5, 4.725), (3, 6)):
    mi_addblocklabel(x, y)
    mi_selectlabel(x, y)
    mi_setblockprop("Air", 1, 0, "<None>", 0, 0, 0)
    mi_clearselected()
mi_saveas(D + "/corridor_spur.fem")

meshed = False
try:
    mi_createmesh()
    meshed = True
except Exception as e:
    fails.append("createmesh refused corridor_spur: %r" % str(e)[:110])

if meshed:
    mi_analyze(1)
    mi_loadsolution()
    n = mo_numnodes()
    found = False
    for k in range(1, n + 1):
        x, y = mo_getnode(k)
        if abs(x - SPUR[0]) < 1e-9 and abs(y - SPUR[1]) < 1e-9:
            found = True
            break
    if not found:
        fails.append("the spur vertex (3, 4.75) is not in the mesh (%d nodes)" % n)
    mo_close()
mi_close()

if fails:
    for m in fails:
        print("   " + m)
    print("corridor spur: %d FAILED" % len(fails))
else:
    print("corridor spur: a vertex the constraint corridor wraps around is kept, "
          "so the wall/strip/block geometry meshes (%d nodes) and (3, 4.75) is "
          "in the mesh" % n)
