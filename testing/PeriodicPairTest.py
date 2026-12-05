# PeriodicPairTest.py -- two well-formed periodic models that the mesher
# used to refuse now mesh and solve (CPython; drives femm_headless).
#
# Both came from shipped examples made periodic (a femm-qt handoff to the
# mesher, November 2026), and both are models FEMM 4.2 meshes:
#
#   1. Arc angles that differ in the last digits. Each arc was divided by its
#      own ceil(angle / max segment), so the two arcs of a periodic pair
#      stored as 90.00000000000001 and 89.99999999999999 degrees, max segment
#      5, came out as 19 and 18 chords and the pair was refused ("Give both
#      arcs the same angle and the same maximum segment size"). Angles like
#      these are what copy-and-rotate leaves behind. The second arc of a pair
#      now takes the first arc's count, which is FEMM's rule.
#   2. A Kelvin exterior region that touches the main boundary. One node then
#      ends both arcs of a periodic pair, and refinement ended with
#      "(anti)periodic boundary segment(s) have no matching partner".
#
# Fixed in tangle 0.4.23 (and 0.6.10 on the symmetric-mesh line).
#
# Fixtures (the mesher project's own, derived from its Kelvin half model):
#   kelvin_arcround   the two arcs of one periodic pair differ in the last digit
#   kelvin_touch      the exterior half-disk touches the main one at a node
#
# Each must mesh through mi_createmesh() and solve through mi_analyze(), with
# the solution on the mesh that createmesh reported.
#
# Usage:  python3 PeriodicPairTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes ppt_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
H = HERE.replace("\\", "/")
BASE = H + "/ppt_tmp"
PORT = 48149
FIXTURES = ["kelvin_arcround", "kelvin_touch"]

SCRIPT = r'''
H = "%s"
D = "%s"
for tag in %r:
    opendocument(H + "/" + tag + ".fem")
    mi_saveas(D + "_" + tag + ".fem")
    try:
        n = mi_createmesh()
        mi_analyze(1)
        mi_loadsolution()
        print("RESULT", tag, "ok", n, mo_numnodes())
        mo_close()
    except Exception as e:
        print("RESULT", tag, "refused", str(e).replace("\n", " "))
    mi_close()
''' % (H, BASE, FIXTURES)


def main():
    with open(BASE + ".py", "w") as f:
        f.write(SCRIPT)
    r = subprocess.run([BIN, "--port", str(PORT), "-run", BASE + ".py"], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=900)
    got = {}
    for ln in r.stdout.splitlines():
        v = ln.split(None, 3)
        if len(v) >= 3 and v[0] == "RESULT":
            got[v[1]] = (v[2], v[3] if len(v) > 3 else "")
    fails = []
    if r.returncode != 0 or len(got) != len(FIXTURES):
        fails.append("engine exit %d, %d of %d results\n%s%s" % (r.returncode, len(got), len(FIXTURES), r.stdout, r.stderr))
    else:
        for tag in FIXTURES:
            how, rest = got[tag]
            if how != "ok":
                print("  %-16s REFUSED: %s" % (tag, rest[:160]))
                fails.append("%s was refused: %s" % (tag, rest[:300]))
                continue
            v = rest.split()
            print("  %-16s createmesh %s nodes, solution %s nodes" % (tag, v[0], v[1]))
            if not (int(v[0]) > 0 and v[0] == v[1]):
                fails.append("%s did not mesh and solve: %s" % (tag, rest))
    for f in os.listdir(HERE):
        if f.startswith("ppt_tmp"):
            try:
                os.remove(os.path.join(HERE, f))
            except OSError:
                pass
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("PERIODIC PAIR CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("periodic pairs: arcs whose angles differ in the last digit, and a Kelvin region touching the main boundary, "
          "both mesh and solve")


if __name__ == "__main__":
    main()
