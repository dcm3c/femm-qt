# A model file that says "[LengthUnits] = in" is in inches.
#
#     build/bin/femm_headless -run testing/LengthUnitsInTest.py
#
# The file reader matches the unit's name, and a name it does not know leaves
# the units at their starting value. In FEMM 4.2 that value was inches, so a
# file written with "in" loaded as inches by accident. Here the editors start
# at millimeters, so the same file opened as millimeters, silently. The
# readers now take a word that starts with "in" as inches.
#
# Checked in each physics: the editor reads "in" as inches, the results
# reader reads "in" as inches, and the long names still read as themselves.
# The fixtures are the tracked models in this directory.

import os
import tempfile

D = tempfile.mkdtemp()
HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."
fails = []
INCH = 0.0254


def with_units(text, word):
    out = []
    hit = False
    for line in text.split("\n"):
        if line.strip().lower().startswith("[lengthunits]"):
            line = "[LengthUnits] =  " + word
            hit = True
        out.append(line)
    if not hit:
        raise RuntimeError("no [LengthUnits] line")
    return "\n".join(out)


def near(a, b):
    return abs(a - b) <= 1e-12 * abs(b)


CASES = (
    ("magnetics", "PMTest.fem", ".fem", ".ans", "mi", "mo"),
    ("electrostatics", "electrostatic1.fee", ".fee", ".res", "ei", "eo"),
    ("heat flow", "heatFlow1.feh", ".feh", ".anh", "hi", "ho"),
    ("current flow", "currentFlow3.fec", ".fec", ".anc", "ci", "co"),
)

for label, fixture, ext, ansext, ed, po in CASES:
    G = globals()
    with open(HERE + "/" + fixture, "r") as f:
        text = f.read()

    # the editor: "in", and the long names as before
    for word, want in (("in", INCH), ("inches", INCH), ("millimeters", 0.001),
                       ("mils", 2.54e-5), ("meters", 1.0)):
        p = D + "/" + ed + "_" + word + ext
        with open(p, "w") as f:
            f.write(with_units(text, word))
        open_doc = G["opendocument"]
        open_doc(p)
        got = G[ed + "_getprobleminfo"]()[-1]
        if not near(got, want):
            fails.append("%s editor: '%s' read as %g m per unit, not %g"
                         % (label, word, got, want))
        G[ed + "_close"]()

    # the results reader: solve the "inches" copy, then say "in" in its answer file
    base = D + "/" + ed + "_inches"
    G["opendocument"](base + ext)
    G[ed + "_analyze"](1)
    G[ed + "_close"]()
    with open(base + ansext, "r") as f:
        ans = f.read()
    p = D + "/" + ed + "_in_answer" + ansext
    with open(p, "w") as f:
        f.write(with_units(ans, "in"))
    G["opendocument"](p)
    got = G[po + "_getprobleminfo"]()[-1]
    if not near(got, INCH):
        fails.append("%s results: 'in' read as %g m per unit, not %g"
                     % (label, got, INCH))
    G[po + "_close"]()

if fails:
    for m in fails:
        print("   " + m)
    print("length units: %d FAILED" % len(fails))
else:
    print("length units: '[LengthUnits] = in' is inches in the editor and in the "
          "results reader of all four physics, and inches, millimeters, mils and "
          "meters still read as themselves")
