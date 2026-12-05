# PrevSolutionExitTest.py -- a previous solution that cannot be loaded is
# reported as exit code 3 by the solvers that use one. (CPython; drives
# femm_headless.)
#
# fkn (an incremental magnetics problem, [PrevType] > 0) and hsolv (a
# transient heat flow problem) both read a previous solution. Given one that
# does not exist, hsolv returned 3, "could not load the previous solution",
# while fkn returned 2, "meshing or mesh loading failed" -- it reads its mesh
# from the previous solution, and the failure took the mesh-loading exit
# (found 28 Nov 2026). Both now return 3, as the manual's table of solver
# exit codes ("When an analysis fails") says. electrostatics and current flow
# have no previous solution.
#
# Also checked, so that the change is seen to be that one case only: a model
# with a region left without a material still gives its own code, 10.
#
# Usage:  python3 PrevSolutionExitTest.py [path-to-femm_headless]
# Works in a temporary folder, removed afterwards. Exits nonzero on any
# violation.

import os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
EX = os.path.join(HERE, "..", "examples")
PORT = 48181


def with_prev(src, dst, missing, extra):
    # point a model at a previous solution that does not exist
    with open(src) as f:
        s = f.read()
    s = re.sub(r"(?m)^\[PrevSoln\].*\n", "", s)
    s = re.sub(r"(?m)^\[PrevType\].*\n", "", s)
    s = re.sub(r"(?m)^(\[Coordinates\].*\n)", lambda m: m.group(1) + extra + '[PrevSoln] = "%s"\n' % missing, s, count=1)
    with open(dst, "w") as f:
        f.write(s)


def run(work, doc, call):
    script = os.path.join(work, "s.py")
    with open(script, "w") as f:
        f.write('opendocument("%s")\ntry:\n    %s(1)\n    print("RESULT solved")\nexcept Exception as e:\n    print("RESULT", e)\n'
                % (doc.replace("\\", "/"), call))
    r = subprocess.run([BIN, "--port", str(PORT), "-run", script], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
    for line in r.stdout.splitlines():
        if line.startswith("RESULT"):
            return line[6:].strip()
    return "no result (exit %d): %s" % (r.returncode, (r.stdout + r.stderr)[-300:])


def main():
    work = tempfile.mkdtemp(prefix="femm_prevexit_")
    fails = []
    try:
        missing = os.path.join(work, "no_such_solution").replace("\\", "/")
        mag = os.path.join(work, "mag.fem")
        with_prev(os.path.join(EX, "coil.fem"), mag, missing + ".ans", "[PrevType] = 1\n")
        heat = os.path.join(work, "heat.feh")
        with_prev(os.path.join(EX, "htutor.feh"), heat, missing + ".anh", "[dT] = 1\n")
        for name, doc, call in (("fkn, incremental", mag, "mi_analyze"), ("hsolv, transient", heat, "hi_analyze")):
            got = run(work, doc, call)
            if "(exit code 3)" not in got:
                fails.append("%s, missing previous solution: %s (want exit code 3)" % (name, got))
        # control: a region with no material keeps its own code
        with open(os.path.join(EX, "coil.fem")) as f:
            s = f.read()
        lines = s.split("\n")
        i = lines.index(next(l for l in lines if l.startswith("[NumBlockLabels]")))
        parts = lines[i + 1].split()
        parts[2] = "0"                       # the first block label: no material
        lines[i + 1] = "\t".join(parts)
        nomat = os.path.join(work, "nomat.fem")
        with open(nomat, "w") as f:
            f.write("\n".join(lines))
        got = run(work, nomat, "mi_analyze")
        if "(exit code 10)" not in got and "no material" not in got.lower():
            fails.append("fkn, a region with no material: %s (want its own code, 10)" % got)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if fails:
        print("PrevSolutionExit FAIL")
        for f in fails:
            print("  " + f)
        sys.exit(1)
    print("PrevSolutionExit OK: a previous solution that cannot be loaded is exit code 3 in fkn and hsolv alike; "
          "a region with no material keeps its own code")


if __name__ == "__main__":
    main()
