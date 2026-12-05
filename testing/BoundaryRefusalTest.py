# BoundaryRefusalTest.py -- malformed air-gap and periodic boundaries are
# refused with a message that says what to fix, never a crash and never a
# silent wrong answer (CPython; drives femm_headless).
#
# Two defects, both reported from one model (a femm user's three-copy motor
# model, November 2026):
#
#   1. Air gap. The sliding-band ring builder sizes its arrays for a band that
#      tiles the full circle. One air-gap property assigned to the gap arcs of
#      several machines, or a band whose span does not divide 360 degrees,
#      wrote past the end of them: heap corruption, in the mesher and again in
#      the magnetics solver's own copy of the builder.
#   2. Periodic. A periodic or anti-periodic property that is not on exactly
#      two segments (or two arcs) was ignored with a console warning, leaving
#      that boundary open: the model solved, to an answer nobody asked for.
#
# tangle 0.4.22 refuses all of these in the reader; fkn's BuildAgeRing checks
# the same invariant for itself; and the engine now passes the mesher's own
# sentence to the user instead of "error 3".
#
# Fixtures (make_age_fixtures.py regenerates them): a 90 degree sector machine,
# rotor 5..10, gap arcs at r = 10 and 10.5, stator to 20, anti-periodic sides.
#   age_sector     well formed                               must solve
#   age_twocopy    two copies sharing every property         refused: not concentric
#   age_span100    one band spanning 100 degrees             refused: does not tile
#   pbc_foursegs   two copies, own gaps, shared periodic     refused: 4 segments
#   pbc_oneseg     periodic property on one segment          refused: 1 segment
#
# For each refused model both entry points are tried, mi_createmesh() and
# mi_analyze(): each must raise, the message must contain the phrase that names
# the fault, and the engine must still be alive to run the next case.
#
# Usage:  python3 BoundaryRefusalTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes brt_tmp* scratch files.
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
BASE = H + "/brt_tmp"

REFUSED = [   # fixture, phrase the message must contain
    ("age_twocopy", "not concentric"),
    ("age_span100", "does not tile a full circle"),
    ("pbc_foursegs", "assigned to 4 segments"),
    ("pbc_oneseg", "assigned to 1 segment"),
]

SCRIPT = r'''
H = "%s"
D = "%s"
def attempt(tag, what):
    opendocument(H + "/" + tag + ".fem")
    mi_saveas(D + "_" + tag + "_" + what + ".fem")
    msg = ""
    try:
        if what == "mesh":
            mi_createmesh()
        else:
            mi_analyze(1)
        msg = "NO-ERROR"
    except Exception as e:
        msg = str(e)
    print("RESULT", tag, what, msg.replace("\n", " "))
    mi_close()
''' % (H, BASE)
for tag, phrase in REFUSED:
    SCRIPT += 'attempt("%s", "mesh")\nattempt("%s", "analyze")\n' % (tag, tag)
SCRIPT += r'''
opendocument(H + "/age_sector.fem")
mi_saveas(D + "_age_sector.fem")
n = mi_createmesh()
mi_analyze(1)
mi_loadsolution()
print("RESULT age_sector solve", n, mo_numnodes())
mo_close()
mi_close()
'''


def main():
    with open(BASE + ".py", "w") as f:
        f.write(SCRIPT)
    r = subprocess.run([BIN, "-run", BASE + ".py"], capture_output=True, text=True)
    got = {}
    for ln in r.stdout.splitlines():
        v = ln.split(None, 3)
        if len(v) >= 3 and v[0] == "RESULT":
            got[(v[1], v[2])] = v[3] if len(v) > 3 else ""
    fails = []
    want = 2 * len(REFUSED) + 1
    if r.returncode != 0 or len(got) != want:
        fails.append("engine exit %d, %d of %d results (a crash shows up here)\n%s%s"
                     % (r.returncode, len(got), want, r.stdout, r.stderr))
    else:
        for tag, phrase in REFUSED:
            for what in ("mesh", "analyze"):
                msg = got[(tag, what)]
                ok = phrase in msg
                print("  %-13s %-8s %s" % (tag, what, "refused: ..." + phrase + "..." if ok else "WRONG: " + msg[:200]))
                if not ok:
                    fails.append("%s via %s: expected a refusal containing '%s', got: %s" % (tag, what, phrase, msg[:300]))
        v = got[("age_sector", "solve")].split()
        print("  %-13s %-8s createmesh %s nodes, solution %s nodes" % ("age_sector", "solve", v[0], v[1]))
        if not (int(v[0]) > 0 and v[0] == v[1]):
            fails.append("age_sector did not mesh and solve: %s" % got[("age_sector", "solve")])
    for f in os.listdir(HERE):
        if f.startswith("brt_tmp"):
            try:
                os.remove(os.path.join(HERE, f))
            except OSError:
                pass
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("BOUNDARY REFUSAL CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("boundary refusals: 4 malformed air-gap/periodic models refused by name through mesh and analyze, the well-formed sector solves")


if __name__ == "__main__":
    main()
