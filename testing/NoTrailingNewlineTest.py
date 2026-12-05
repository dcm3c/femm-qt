# NoTrailingNewlineTest.py -- a model file whose last line has no newline still
# produces a readable solution (CPython; drives the solvers and femm_headless).
#
# Every solver begins its results file by echoing the model file and then
# writes the "[Solution]" marker. If the model's last line had no newline (a
# hand-written file, or one written by another program) the marker was glued
# onto that line, the postprocessor never found it, and the solution opened
# with zero nodes and no error. Found November 2026 on a generated model whose
# last section was not one femm-qt writes.
#
# For one shipped model per solver path (magnetics static, magnetics harmonic,
# electrostatics, heat flow, current flow): copy it with the trailing newline
# stripped, run the solver DIRECTLY on the copy (opening it in the engine would
# re-save it with a newline), then open the result. It must have nodes, and the
# same number as the solution of the untouched model.
#
# Part 2: a results file in which the marker IS glued on (what solvers before
# this fix wrote) has no solution section. All four postprocessors must refuse
# to open it. The electrostatics and current-flow readers used to crash on it
# and the magnetics reader opened an empty window.
#
# Usage:  python3 NoTrailingNewlineTest.py [path-to-femm_headless]
# The solvers are taken from beside the engine. Runs from testing/; writes and
# removes ntn_tmp* scratch files. Exits nonzero on any violation.

import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BINDIR = os.path.dirname(os.path.abspath(BIN))
EXE = ".exe" if os.name == "nt" else ""
EX = os.path.join(HERE, "..", "examples")
BASE = os.path.join(HERE, "ntn_tmp").replace("\\", "/")

CASES = [  # tag, model, solver, results extension, postprocessor prefix
    ("magnetics-static", "coil.fem", "fkn", ".ans", "mo"),
    ("magnetics-harmonic", "ProximityApprox.fem", "fkn", ".ans", "mo"),
    ("electrostatics", "bdemo1.fee", "belasolv", ".res", "eo"),
    ("heat-flow", "htutor.feh", "hsolv", ".anh", "ho"),
    ("current-flow", "cdemo2.fec", "csolv", ".anc", "co"),
]


def main():
    fails = []
    script = ""
    for tag, model, solver, rext, o in CASES:
        ext = os.path.splitext(model)[1]
        data = open(os.path.join(EX, model), "rb").read()
        for kind, payload in (("ref", data.rstrip(b"\r\n") + b"\n"), ("cut", data.rstrip(b"\r\n"))):
            base = "%s_%s_%s" % (BASE, tag, kind)
            with open(base + ext, "wb") as f:
                f.write(payload)
            r = subprocess.run([os.path.join(BINDIR, solver + EXE), base], capture_output=True, text=True)
            if r.returncode != 0:
                fails.append("%s (%s): %s exit %d" % (tag, kind, solver, r.returncode))
            script += 'opendocument("%s%s")\nprint("RESULT", "%s", "%s", %s_numnodes())\n%s_close()\n' % (base, rext, tag, kind, o, o)
        assert not open("%s_%s_cut%s" % (BASE, tag, ext), "rb").read().endswith(b"\n")
        # Part 2: what an older solver wrote for such a model -- the marker glued
        # onto the last line, so the file has no solution section a reader can
        # find. Opening it must be refused (-1 below), not crash and not open
        # an empty window.
        with open("%s_%s_glued%s" % (BASE, tag, rext), "wb") as f:
            f.write(data.rstrip(b"\r\n") + b"[Solution]\n")
        script += ('try:\n    opendocument("%s_%s_glued%s")\n    n = %s_numnodes()\n    %s_close()\nexcept Exception as e:\n    n = -1\n'
                   'print("RESULT", "%s", "glued", n)\n' % (BASE, tag, rext, o, o, tag))
    with open(BASE + ".py", "w") as f:
        f.write(script)
    q = subprocess.run([BIN, "-run", BASE + ".py"], capture_output=True, text=True)
    got = {}
    for ln in q.stdout.splitlines():
        v = ln.split()
        if v and v[0] == "RESULT":
            got[(v[1], v[2])] = int(v[3])
    if q.returncode != 0 or len(got) != 3 * len(CASES):
        fails.append("engine exit %d, %d of %d results (a crash shows up here)\n%s%s" % (q.returncode, len(got), 3 * len(CASES), q.stdout, q.stderr))
    else:
        for tag, model, solver, rext, o in CASES:
            ref, cut, glued = got[(tag, "ref")], got[(tag, "cut")], got[(tag, "glued")]
            print("  %-19s %-20s nodes with newline %6d, without %6d; file with no solution section %s"
                  % (tag, model, ref, cut, "refused" if glued == -1 else "OPENED with %d nodes" % glued))
            if not (ref > 0 and cut == ref):
                fails.append("%s: %d nodes read from the solution of the file without a trailing newline, %d with" % (tag, cut, ref))
            if glued != -1:
                fails.append("%s: a results file with no solution section opened (%d nodes) instead of being refused" % (tag, glued))
    for f in os.listdir(HERE):
        if f.startswith("ntn_tmp"):
            try:
                os.remove(os.path.join(HERE, f))
            except OSError:
                pass
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("NO-TRAILING-NEWLINE CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("no trailing newline: all five solver paths write a readable solution, and a results file with no solution section is refused")


if __name__ == "__main__":
    main()
