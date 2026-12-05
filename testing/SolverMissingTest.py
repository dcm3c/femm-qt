# SolverMissingTest.py -- an engine with no solver beside it says so, by name
# (CPython; drives a COPY of femm_headless).
#
# The solvers are separate programs that the engine looks for in its own
# folder. A femm_headless copied out of its install (reported on macOS: a
# stray copy in /usr/local/bin, found by a binding before the installed one)
# opens and draws models and then fails every analysis. It used to say
# "Solver returned error code 32512" on macOS and Linux (the shell's exit
# status 127, never decoded from system()'s wait status) and "error code -1"
# on Windows. It now names the solver it could not find.
#
# The same change decodes system()'s status on macOS and Linux, so that a
# solver's own exit code reaches the table of messages (it came back times
# 256 and never matched). That part is checked here only where it applies:
# a stand-in solver that exits 7 must give the message for exit code 7.
#
# Usage:  python3 SolverMissingTest.py [path-to-femm_headless]
# Works in a temporary folder, removed afterwards. Exits nonzero on any
# violation.

import os, shutil, stat, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48159
EXE = ".exe" if os.name == "nt" else ""

SCRIPT = r'''
newdocument(0)
mi_probdef(0, "millimeters", "planar", 1e-8, 1, 30)
mi_addmaterial("Air", 1, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0)
mi_addboundprop("A=0", 0, 0, 0, 0, 0, 0, 0, 0, 0)
mi_drawrectangle(0, 0, 10, 10)
for (x, y) in ((5, 0), (10, 5), (5, 10), (0, 5)):
    mi_selectsegment(x, y)
mi_setsegmentprop("A=0", 0, 1, 0, 0)
mi_clearselected()
mi_addblocklabel(5, 5)
mi_selectlabel(5, 5)
mi_setblockprop("Air", 1, 0, "<None>", 0, 0, 0)
mi_clearselected()
mi_saveas("%(dir)s/m.fem")
try:
    mi_analyze(1)
    print("RESULT solved")
except Exception as e:
    print("RESULT " + str(e).replace("\n", " "))
'''


def run(folder):
    with open(os.path.join(folder, "s.py"), "w") as f:
        f.write(SCRIPT % {"dir": folder.replace("\\", "/")})
    r = subprocess.run([os.path.join(folder, "femm_headless" + EXE), "--port", str(PORT), "-run", os.path.join(folder, "s.py")],
                       capture_output=True, text=True, env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=300)
    for ln in r.stdout.splitlines():
        if ln.startswith("RESULT "):
            return ln[7:]
    return "(no result; exit %d) %s %s" % (r.returncode, r.stdout[-300:], r.stderr[-300:])


def main():
    fails = []
    work = tempfile.mkdtemp(prefix="femm_nosolver_")
    try:
        src = os.path.dirname(BIN)
        # the engine and whatever it needs to start (runtime libraries, its
        # python folder), but none of the solvers
        solvers = {"fkn", "belasolv", "hsolv", "csolv"}
        for name in os.listdir(src):
            p = os.path.join(src, name)
            stem = name[:-4] if name.lower().endswith(".exe") else name
            if stem in solvers or stem in ("femm_gui", "femm_headlessw", "lua4"):
                continue
            if os.path.isfile(p) and (name.startswith("femm_headless") or name.lower().endswith((".dll", ".so", ".dylib"))):
                shutil.copy2(p, work)
            elif os.path.isdir(p) and name == "python":
                shutil.copytree(p, os.path.join(work, name))
        got = run(work)
        want = "fkn" + EXE
        ok = ("Cannot find the solver" in got) and (want in got) and (work.replace("\\", "/").split("/")[-1] in got.replace("\\", "/"))
        print("  no solver beside the engine: %s" % got)
        if not ok:
            fails.append("with no solver beside the engine, mi_analyze said: %s" % got)

        if os.name != "nt":
            # a stand-in solver that exits 7: the message for 7, not "error code 1792"
            fake = os.path.join(work, "fkn")
            with open(fake, "w") as f:
                f.write("#!/bin/sh\nexit 7\n")
            os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            got = run(work)
            print("  a solver that exits 7: %s" % got)
            if "exit code 7" not in got or "1792" in got:
                fails.append("a solver exiting 7 was reported as: %s" % got)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("SOLVER MISSING CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("solver missing: an engine with no solver beside it names the solver it could not find"
          + ("" if os.name == "nt" else "; a solver's exit code reaches its message"))


if __name__ == "__main__":
    main()
