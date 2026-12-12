# HeadlessVerboseTest.py -- femm_headless --verbose: the solver's progress and
# messages on the engine's stderr, and only when asked for (CPython; drives
# femm_headless).
#
# A femm group report, 10 December 2026: under femm_headless nothing of the
# solver's output can be seen, while running the solver by hand shows its
# progress. By default it is still discarded -- nothing changes for anyone who
# does not ask -- and --verbose (what openfemm(2) in the bindings passes) lets
# it through when the analysis is not hidden.
#
# Checks, on a small model solved with -run:
#  1. --verbose and mi_analyze(0): the solver's report is on stderr (its banner,
#     the problem statistics, "solved"), and stdout carries only the script's
#     own print -- stdout is the data channel and must not be mixed.
#  2. --verbose and mi_analyze(1): nothing of the solver's on stderr.
#  3. No --verbose, mi_analyze(0): nothing of the solver's on stderr (as before).
#  4. --help lists --verbose (and, on Windows, --console).
# Not here: the console window openfemm(2) opens on Windows (it needs a desktop
# session; tried by hand, 10 December 2026, from all six bindings in their own
# hosts: opens minimized, main_restore shows it, the solver's report appears in it).
#
# Usage:  python3 HeadlessVerboseTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes hvt_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "hvt_tmp").replace("\\", "/")

SCRIPT = r'''
import sys
newdocument(0)
mi_probdef(0, "millimeters", "planar", 1e-8, 1, 30)
mi_addmaterial("Air", 1, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1, 0)
mi_drawrectangle(-10, -10, 10, 10)
mi_addblocklabel(0, 0); mi_selectlabel(0, 0)
mi_setblockprop("Air", 1, 0, "<None>", 0, 0, 0); mi_clearselected()
mi_saveas("@BASE@.fem")
mi_analyze(int(sys.argv[1]))
mi_close()
print("THE SCRIPT'S OWN LINE")
'''

SOLVER_MARKS = ("hvt_tmp - fkern", "Problem Statistics", "solved")


def run(opts, flag):
    sp = BASE + "_run.py"
    with open(sp, "w") as f:
        f.write(SCRIPT.replace("@BASE@", BASE))
    r = subprocess.run([BIN] + opts + ["-run", sp, str(flag)], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
    return r


def main():
    fails, notes = [], []
    try:
        for opts, flag, want in ((["--verbose"], 0, True), (["--verbose"], 1, False), ([], 0, False)):
            r = run(opts, flag)
            label = "%s mi_analyze(%d)" % (" ".join(opts) or "no option,", flag)
            if r.returncode != 0:
                fails.append("%s: the run failed (exit %d): %s" % (label, r.returncode, r.stderr[-800:]))
                continue
            found = [m for m in SOLVER_MARKS if m in r.stderr]
            if want and len(found) != len(SOLVER_MARKS):
                fails.append("%s: the solver's report is not on stderr (found %s of %s)" % (label, found, list(SOLVER_MARKS)))
            if not want and found:
                fails.append("%s: the solver's output reached stderr: %s" % (label, found))
            if r.stdout.strip() != "THE SCRIPT'S OWN LINE":
                fails.append("%s: stdout is not just the script's print: %r" % (label, r.stdout[:300]))
            notes.append("%s: %d lines on stderr, solver's report %s; stdout the script's line only"
                         % (label, len(r.stderr.splitlines()), "shown" if found else "not shown"))
        h = subprocess.run([BIN, "--help"], capture_output=True, text=True, timeout=60).stdout
        for opt in ["--verbose"] + (["--console"] if os.name == "nt" else []):
            if opt not in h:
                fails.append("--help does not list %s" % opt)
    finally:
        for fn in os.listdir(HERE):
            if fn.startswith("hvt_tmp"):
                try:
                    os.remove(os.path.join(HERE, fn))
                except OSError:
                    pass
    for s in notes:
        print("  " + s)
    if fails:
        print("FAIL\n  " + "\n  ".join(fails))
        sys.exit(1)
    print("headless --verbose: the solver's report on stderr with mi_analyze(0), silent with mi_analyze(1) and without "
          "the option; stdout only ever the script's own output")


if __name__ == "__main__":
    main()
