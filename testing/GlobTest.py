# GlobTest.py -- glob answers as CPython's does (CPython; drives femm_headless).
#
# Builds a fixture directory (wildcard characters, hidden names, non-ASCII
# names, nested directories; on POSIX also links, a broken link and an
# unreadable directory), then runs glob_probes.py there under the reference
# Python and in the engine and compares every line: separators, trailing
# separators, ** with and without recursive, include_hidden, root_dir, bytes
# patterns, bracket expressions down to the odd ones, escape(), and on
# Windows the case-blind match.
#
# Usage:  python3 GlobTest.py [path-to-femm_headless]

import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose


BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48175
FILES = ["a.fem", "b.txt", "c.fem", ".h.fem", "A2.FEM", "]x", "-dash", "*star", "?q", "[br",
         "\\bs", "ab", "axxb", "ünï.txt", "café.txt", "spa ce.txt", "we(i)rd[1].txt",
         "plus+.txt", "dollar$.txt", "brace{1}.txt", "hat^.txt", "x^y",
         "sub/c.fem", "sub/.hid", "sub/deep/d.fem", "sub/deep/.e.fem", ".hdir/z.fem", "sub/g.txt"]


def build(root):
    for f in FILES:
        if os.name == "nt" and any(c in f for c in '*?\\'):
            continue                          # not a Windows name
        p = os.path.join(root, f)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").close()
    if os.name != "nt":
        os.symlink("sub", os.path.join(root, "dlink"))
        os.symlink("nowhere", os.path.join(root, "broken"))
        os.mkdir(os.path.join(root, "locked"))
        open(os.path.join(root, "locked", "x"), "w").close()
        os.chmod(os.path.join(root, "locked"), 0)


def main():
    work = tempfile.mkdtemp(prefix="femm_glob_")
    fx = os.path.join(work, "fx")
    os.mkdir(fx)
    try:
        build(fx)
        probes = os.path.join(HERE, "glob_probes.py")
        ref = subprocess.run([sys.executable, "-X", "utf8", probes], cwd=fx, capture_output=True,
                             text=True, encoding="utf-8", errors="replace")
        if ref.returncode:
            print("STOPPED: the probes failed under CPython\n" + ref.stderr[-1500:])
            sys.exit(1)
        sp = os.path.join(work, "s.py")
        with open(sp, "w", encoding="utf-8") as f:
            f.write("import os, sys\n" + os.environ.get("FEMM_GLOB_PRELUDE", "")
                    + "os.chdir(%r)\n" % fx.replace("\\", "/")
                    + "_out = open(%r, 'w', encoding='utf-8')\n" % os.path.join(work, "e.txt").replace("\\", "/")
                    + "_p = print\n"
                    + "def print(*a, **k):\n    _p(*a, file=_out)\n"
                    + open(probes, encoding="utf-8").read() + "\n_out.close()\n_p('DONE')\n")
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
            sys.exit(1)
        want = ref.stdout.splitlines()
        got = open(os.path.join(work, "e.txt"), encoding="utf-8", errors="replace").read().splitlines()
    finally:
        if os.name != "nt" and os.path.isdir(os.path.join(fx, "locked")):
            os.chmod(os.path.join(fx, "locked"), 0o755)
        shutil.rmtree(work, ignore_errors=True)
    fails = []
    for k in range(max(len(want), len(got))):
        w = want[k] if k < len(want) else "<missing>"
        g = got[k] if k < len(got) else "<missing>"
        if w != g:
            fails.append("   CPython: %s\n   engine:  %s" % (w, g))
    if fails:
        print("glob FAIL: %d of %d lines differ" % (len(fails), len(want)))
        for f in fails[:30]:
            print(f.encode("ascii", "backslashreplace").decode())
        sys.exit(1)
    print("glob: %d answers as CPython's -- separators, trailing separators, ** with and without "
          "recursive, include_hidden, root_dir, bytes patterns, bracket expressions, escape()%s"
          % (len(want), "" if os.name != "nt" else ", case-blind on Windows"))


if __name__ == "__main__":
    main()
