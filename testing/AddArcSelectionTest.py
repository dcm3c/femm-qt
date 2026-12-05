# AddArcSelectionTest.py -- *_addarc clears the selection, as FEMM 4.2's does
# (CPython; drives femm_headless).
#
# FEMM 4.2 ends every *_addarc with UnselectAll, in all four physics
# (femm/CDRAWLUA.CPP lua_addarc and its three twins), and scripts depend on
# it. Reported against 5.0.20261112: a current-flow script that, in a loop,
# draws a ring of two arcs, adds a block label inside it, selects that label
# and sets its material and mesh size -- and never clears the selection
# itself -- ended with EVERY label carrying the last iteration's material and
# mesh size, because femm-qt's *_addarc left the earlier labels selected.
#
# Checks, in each of the four editors:
#  1. that loop: each label keeps the material and mesh size set for it;
#  2. the other add commands do NOT clear the selection, as in 4.2: a label
#     selected and then followed by addnode, addsegment and addblocklabel is
#     still the one a set applies to.
#
# Usage:  python3 AddArcSelectionTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes aas_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "aas_tmp").replace("\\", "/")
PORT = 48158
NR = 5

ENGINE = r'''
import io
D = "%(base)s"
NR = %(nr)d

def setprop(p, mat, size):
    if p == "mi":
        mi_setblockprop(mat, 0, size, "<None>", 0, 0, 0)
    else:
        globals()[p + "_setblockprop"](mat, 0, size, 0)

def labels(path):
    # (x, y, material index, mesh size) of each block label in a saved model
    fh = io.open(path)
    text = fh.read()
    fh.close()
    out = []
    lines = text.split("[NumBlockLabels]")[1].split(chr(10))[1:]
    for ln in lines:
        w = ln.split()
        if len(w) < 4:
            break
        out.append((float(w[0]), float(w[1]), int(w[2]), float(w[3])))
    return out

for k, p in enumerate(("mi", "ei", "hi", "ci")):
    newdocument(k)
    g = globals()
    g[p + "_addmaterial"]("Inner")
    g[p + "_addmaterial"]("Outer")
    # 1. the reported loop: a ring, its label selected and set, never cleared
    for j in range(NR):
        r = 10.0 + 10.0 * j
        g[p + "_addnode"](0, r)
        g[p + "_addnode"](0, -r)
        g[p + "_addarc"](0, r, 0, -r, 180, 1)
        g[p + "_addarc"](0, -r, 0, r, 180, 1)
        y = r - 5.0
        g[p + "_addblocklabel"](0, y)
        g[p + "_selectlabel"](0, y)
        setprop(p, "Inner" if j %% 2 == 0 else "Outer", 1.0 + j)
    # 2. a label selected, then the other add commands, then a set
    g[p + "_clearselected"]()
    g[p + "_selectlabel"](0, 5.0)
    g[p + "_addnode"](100, 100)
    g[p + "_addnode"](110, 100)
    g[p + "_addsegment"](100, 100, 110, 100)
    g[p + "_addblocklabel"](105, 105)
    setprop(p, "Outer", 9.5)
    path = D + "_" + p + ".fem"
    g[p + "_saveas"](path)
    for (x, y, m, s) in labels(path):
        print("L", p, repr(x), repr(y), m, repr(s))
    g[p + "_close"]()
print("DONE")
'''


def main():
    fails = []
    with open(BASE + ".py", "w") as f:
        f.write(ENGINE % {"base": BASE, "nr": NR})
    r = subprocess.run([BIN, "--port", str(PORT), "-run", BASE + ".py"], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
    got = {}
    for ln in r.stdout.splitlines():
        w = ln.split()
        if w[:1] == ["L"]:
            got.setdefault(w[1], []).append((float(w[2]), float(w[3]), int(w[4]), float(w[5])))
    if "DONE" not in r.stdout:
        print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, r.stdout[-2000:], r.stderr[-1500:]))
        sys.exit(1)
    # materials are numbered from 1 in the file, in the order they were added
    for p in ("mi", "ei", "hi", "ci"):
        lab = {(round(x, 6), round(y, 6)): (m, s) for (x, y, m, s) in got.get(p, [])}
        want = {}
        for j in range(NR):
            want[(0.0, 10.0 + 10.0 * j - 5.0)] = (1 if j % 2 == 0 else 2, 1.0 + j)
        want[(0.0, 5.0)] = (2, 9.5)            # the label selected in check 2
        want[(105.0, 105.0)] = None            # added after the selection: left alone
        bad = []
        for key, w in want.items():
            if key not in lab:
                bad.append("label at %s missing" % (key,))
                continue
            m, s = lab[key]
            if w is None:
                if m == 1 or m == 2:
                    bad.append("label at %s, added after the selection, was set too (material %d, size %g)" % (key, m, s))
            elif (m, s) != w:
                bad.append("label at %s: material %d, mesh size %g; wanted %d, %g" % (key, m, s, w[0], w[1]))
        print("  %s: %d labels set in a loop with arcs drawn between them keep their own material and mesh size; "
              "a selection survives addnode, addsegment and addblocklabel: %s" % (p, NR, "yes" if not bad else "NO"))
        fails += ["%s: %s" % (p, b) for b in bad]

    for f in os.listdir(HERE):
        if f.startswith("aas_tmp"):
            try:
                os.remove(os.path.join(HERE, f))
            except OSError:
                pass
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("ADDARC SELECTION CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("addarc selection: *_addarc clears the selection as FEMM 4.2's does, in all four editors; the other add commands do not")


if __name__ == "__main__":
    main()
