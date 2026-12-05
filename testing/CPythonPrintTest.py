# CPythonPrintTest.py -- print(), the console's echo and the count/index
# getters as a CPython user expects them (CPython; drives femm_headless).
#
#  1. print(): each case printed in the engine (to an io.StringIO, and once to
#     the console) is the text CPython prints for it. Until 29 Nov 2026 a
#     script's print was femm's own -- %.14g for a float, a complex without
#     its parentheses, a tab between values (the FEMM Lua print) -- so
#     print(1.0) was "1", print(0.1 + 0.2) "0.3" although it is not 0.3, and
#     flush= was a TypeError.
#  2. the echo of an expression (femm_headless -i, and the GUI console, which
#     share py_last_display): repr(), as CPython's REPL echoes. It was the
#     wire's layout: a tuple tab-separated, true/false, 1.0 shown as 1.
#  3. the getters of a count, a node number, a group, the problem type,
#     makeplot's point count, a harmonic number and the symmetry cells return
#     ints, in all four physics. FEMM 4.2's Lua pushed every number as a double
#     and the port kept that: range(mo_numnodes()) raised TypeError, and
#     print's %.14g hid the 73404.0. The wire text is unchanged ("73404").
#
# Usage:  python3 CPythonPrintTest.py [path-to-femm_headless]

import io, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
BASE = os.path.join(HERE, "cpp_tmp").replace("\\", "/")
EX = os.path.abspath(os.path.join(HERE, "..", "examples")).replace("\\", "/")
TD = HERE.replace("\\", "/")

# print()'s arguments, as source text
PRINTS = [
    "1.0, 2", "0.1 + 0.2", "3+4j, 2j, True, None", "[1.0, 0.1 + 0.2, (3+4j)]",
    "123456789012345.0, 1e-05, 1 / 3", "1e16, 1e-7, 2.5e-300", "float('nan'), float('-inf'), -0.0",
    "complex(-0.0, 1), complex(5, -0.0), 0j", "{'a': 1.5, 'b': (1, 2.0)}", "(1,), [], ()",
    "'a', 'b', sep='-'", "'x', 'y', end='|'", "*range(4), sep=', '", "'e', 1.0, flush=True",
    "", "'tab\\tin', 'text'", "'M\\u00fcller', 3.0", "10**20, -7, 2**64 / 3",
    "'a', sep=None, end=None", "1, 2, sep=''",
]
PRINT_ERRORS = ["1, sep=1", "1, end=2", "1, bogus=3"]

# expressions whose echo is checked (none of them None: the echo of None is nothing)
ECHOES = [
    "1.0", "0.1 + 0.2", "3+4j", "2j", "True", "False", "(1, 2.5, 'a')", "'text'",
    "[1.0, 2j]", "{'k': 1.5}", "123456789012345.0", "1 / 3", "complex(-0.0, 1)", "10**20",
    "(1.0,)", "float('inf')", "'M\\u00fcller'",
]

CASES = [  # editor prefix, postprocessor prefix, model
    ("mi", "mo", EX + "/coil.fem"), ("ei", "eo", EX + "/bdemo1.fee"),
    ("hi", "ho", EX + "/htutor.feh"), ("ci", "co", EX + "/cdemo2.fec"),
]

SCRIPT = r'''
import io
out = open("%(base)s_out.txt", "w")
def put(tag, i, s):
    out.write("%%s %%d %%r\n" %% (tag, i, s))
for i, a in enumerate(%(prints)r):
    s = io.StringIO()
    exec("print(" + a + (", " if a else "") + "file=s)")
    put("print", i, s.getvalue())
for i, a in enumerate(%(errors)r):
    try:
        exec("print(" + a + ")")
        put("perr", i, "no error")
    except Exception as e:
        put("perr", i, type(e).__name__)
print("TO-CONSOLE", 1.0, 3+4j, True, sep="|")
g = globals()
def tn(v):
    return type(v).__name__
for i, o, path in %(cases)r:
    opendocument(path)
    ext = path[path.rfind("."):]
    g[i + "_saveas"]("%(base)s_" + i + ext)
    pi = g[i + "_getprobleminfo"]()
    put("types", 0, (i + "_getprobleminfo", [tn(v) for v in pi]))
    x0, x1, y0, y1 = g[i + "_getboundingbox"]()
    g[i + "_analyze"](1)
    g[i + "_loadsolution"]()
    put("types", 0, (o + "_numnodes", [tn(g[o + "_numnodes"]())]))
    put("types", 0, (o + "_numelements", [tn(g[o + "_numelements"]())]))
    put("types", 0, (o + "_getelement", [tn(v) for v in g[o + "_getelement"](1)]))
    put("types", 0, (o + "_getprobleminfo", [tn(v) for v in g[o + "_getprobleminfo"]()]))
    g[o + "_addcontour"](x0 + 0.4 * (x1 - x0), y0 + 0.4 * (y1 - y0))
    g[o + "_addcontour"](x0 + 0.6 * (x1 - x0), y0 + 0.6 * (y1 - y0))
    put("types", 0, (o + "_makeplot", [tn(g[o + "_makeplot"](0, 20))]))
    n = g[o + "_numnodes"]()
    put("range", 0, (o, len(range(n)) == n))
    g[o + "_close"]()
    g[i + "_close"]()
opendocument("%(td)s/RadialMagneticBearingAGE.fem")
mi_saveas("%(base)s_age.fem")
mi_analyze(1)
mi_loadsolution()
put("types", 0, ("mo_getgapharmonics(name)", [tn(mo_getgapharmonics("AGE"))]))
mo_close()
mi_close()
# symmetry cells: a master-only feature (no such command on release-5.0)
if "mi_getsymmetrycells" in g:
    opendocument("%(td)s/2horseAGEstamp.fem")
    put("types", 0, ("mi_getsymmetrycells", [tn(v) for v in mi_getsymmetrycells()]))
    put("tuple", 0, type(mi_getsymmetrycells()).__name__)
    mi_close()
out.close()
print("DONE")
'''

WANT_TYPES = {
    "getprobleminfo": None,          # first item int, the rest float (checked below)
    "numnodes": ["int"], "numelements": ["int"],
    "getelement": ["int", "int", "int", "float", "float", "float", "int"],
    "makeplot": ["int"], "getgapharmonics(name)": ["int"],
}


def cpython_print(a):
    s = io.StringIO()
    exec("print(" + a + (", " if a else "") + "file=s)", {"s": s})
    return s.getvalue()


def cpython_perr(a):
    try:
        exec("print(" + a + ", file=io.StringIO())", {"io": io})
        return "no error"
    except Exception as e:
        return type(e).__name__


def main():
    sp = BASE + "_run.py"
    with open(sp, "w") as f:
        f.write(SCRIPT % {"base": BASE, "prints": PRINTS, "errors": PRINT_ERRORS, "cases": CASES, "td": TD})
    fails, n = [], 0
    try:
        r = subprocess.run([BIN, "-run", sp], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=900)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
            sys.exit(1)
        n += 1
        if "TO-CONSOLE|1.0|(3+4j)|True" not in r.stdout:
            fails.append("print to the console: %r" % [l for l in r.stdout.splitlines() if "TO-CONSOLE" in l])
        rows = []
        for line in open(BASE + "_out.txt", encoding="utf-8"):
            tag, i, val = line.rstrip("\n").split(" ", 2)
            rows.append((tag, int(i), eval(val)))
        # 1. print
        for tag, i, val in rows:
            if tag == "print":
                n += 1
                want = cpython_print(PRINTS[i])
                if val != want:
                    fails.append("print(%s): engine %r, CPython %r" % (PRINTS[i], val, want))
            elif tag == "perr":
                n += 1
                want = cpython_perr(PRINT_ERRORS[i])
                if val != want:
                    fails.append("print(%s): engine %s, CPython %s" % (PRINT_ERRORS[i], val, want))
        # 3. the getters
        seen = 0
        for tag, i, val in rows:
            if tag == "types":
                name, types = val
                seen += 1
                n += 1
                key = name.split("_", 1)[1]
                if key == "getprobleminfo":
                    ok = types[0] == "int" and all(t == "float" for t in types[1:])
                elif key == "getsymmetrycells":
                    ok = len(types) > 0 and all(t == "int" for t in types)
                else:
                    ok = types == WANT_TYPES[key]
                if not ok:
                    fails.append("%s returns %s" % (name, types))
            elif tag == "range":
                n += 1
                if not val[1]:
                    fails.append("range(%s_numnodes()) is not the count" % val[0])
            elif tag == "tuple":
                n += 1
                if val != "tuple":
                    fails.append("mi_getsymmetrycells returns a %s, not a tuple (a list goes out on the "
                                 "wire as Python text, which luafemm and mathfemm cannot parse)" % val)
        # 24 per physics and the gap harmonics; the symmetry cells where the engine has them (master)
        has_sym = any(t == "tuple" for t, _, _ in rows)
        want_seen = 4 * 6 + 1 + (1 if has_sym else 0)
        if seen != want_seen:
            fails.append("%d getter checks, want %d" % (seen, want_seen))
        # 2. the echo (femm_headless -i): one line per expression, after the prompts
        r = subprocess.run([BIN, "-i"], input="\n".join(ECHOES) + "\n", capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=dict(os.environ, FEMM_NO_PREFS="1"),
                           timeout=300)
        got = [p.strip() for p in r.stdout.replace("\r", "").split(">>> ") if p.strip()]
        want = [repr(eval(e)) for e in ECHOES]
        n += len(want)
        if got != want:
            for e, g, w in zip(ECHOES, got + [None] * len(want), want):
                if g != w:
                    fails.append("echo of %s: engine %r, CPython %r" % (e, g, w))
            if len(got) != len(want):
                fails.append("echo: %d lines, want %d" % (len(got), len(want)))
    finally:
        for fn in os.listdir(HERE):
            if fn.startswith("cpp_tmp"):
                try:
                    os.remove(os.path.join(HERE, fn))
                except OSError:
                    pass
    if fails:
        print("CPythonPrint FAIL: %d of %d checks" % (len(fails), n))
        for f in fails[:30]:
            print("  " + f)
        sys.exit(1)
    print("CPythonPrint OK: %d checks -- print() (%d cases, its errors, the console) and the echo of %d "
          "expressions are CPython's; counts, node numbers, groups, the problem type, makeplot's points, a "
          "harmonic number and the symmetry cells are ints in all four physics" % (n, len(PRINTS), len(ECHOES)))


if __name__ == "__main__":
    main()
