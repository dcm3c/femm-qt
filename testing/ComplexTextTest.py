# ComplexTextTest.py -- complex numbers as text in scripts: signs of zero,
# infinities and nans. (CPython; drives femm_headless.)
#
# Three printers, each checked over a grid of complex values with +-0, +-inf,
# nan and ordinary numbers in either part:
#
#  1. repr(), str(), "%s", "{}" and a complex inside a list: exactly CPython's
#     text. MicroPython's complex_print left out a -0.0 real part
#     (complex(-0.0, 1) was "1j", CPython "(-0+1j)"); MicroPython patch 20.
#  2. print(z, 1.0): exactly CPython's -- str() of each, a space between.
#     Until 29 Nov 2026 it was femm's own convention (j notation without
#     parentheses, %.14g digits, a tab: the FEMM Lua print), and this held
#     that. The line edit's twin of it, format_complex_display in
#     py_state.cpp, which writes a value back into a dialog field, keeps the
#     old layout and is checked by tests/test_py_state.cpp.
#  3. a complex numpy array's elements: ulab's layout (each part as a float's
#     repr), with the sign of the imaginary part from its sign bit. It printed
#     "5.0+-0.0j" (ulab item 47).
#
# Usage:  python3 ComplexTextTest.py [path-to-femm_headless]
# Writes and removes ct_tmp* scratch files. Exits nonzero on any violation.

import math, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "ct_tmp").replace("\\", "/")
PORT = 48179

inf = float("inf")
nan = float("nan")
PARTS = [0.0, -0.0, 1.0, -1.0, 2.5, -1e-300, 1e300, 1.0 / 3.0, inf, -inf, nan, -nan]
GRID = [(a, b) for a in PARTS for b in PARTS]

ENGINE = r'''
import io
import numpy as np
inf = float("inf"); nan = float("nan")
G = %(grid)r
out = open("%(base)s_eng.txt", "w")
def put(tag, i, s):
    out.write("%%s %%d %%s\n" %% (tag, i, s))
for i, (a, b) in enumerate(G):
    z = complex(a, b)
    put("repr", i, repr(z))
    put("str", i, str(z))
    put("pct", i, "%%s" %% z)
    put("fmt", i, "{}".format(z))
    put("list", i, repr([z]))
    s = io.StringIO()
    print(z, 1.0, file=s)
    put("print", i, s.getvalue().rstrip("\n"))
    put("arr", i, repr(np.array([z])))
out.close()
print("DONE")
'''


def cpython_print(*values):
    # what CPython's print() writes (without the newline)
    import io
    s = io.StringIO()
    print(*values, file=s)
    return s.getvalue().rstrip("\n")


def arr_elem(z):
    # ulab's element: each part as a float's repr, the imaginary sign its bit
    re_, im = z.real, z.imag
    sign = "+" if (math.copysign(1.0, im) > 0 or im != im) else ""
    return "%s%s%rj" % (repr(abs(re_) if re_ != re_ else re_), sign, abs(im) if im != im else im)


def main():
    script = BASE + "_run.py"
    with open(script, "w") as f:
        f.write(ENGINE % {"grid": GRID, "base": BASE})
    try:
        r = subprocess.run([BIN, "--port", str(PORT), "-run", script], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
            sys.exit(1)
        got = {}
        with open(BASE + "_eng.txt") as f:
            for line in f:
                tag, i, s = line.rstrip("\n").split(" ", 2)
                got[(tag, int(i))] = s
    finally:
        for fn in os.listdir(HERE):
            if fn.startswith("ct_tmp"):
                try:
                    os.remove(os.path.join(HERE, fn))
                except OSError:
                    pass

    fails = []
    n = 0
    for i, (a, b) in enumerate(GRID):
        z = complex(a, b)
        want = {"repr": repr(z), "str": str(z), "pct": "%s" % z, "fmt": "{}".format(z),
                "list": repr([z]), "print": cpython_print(z, 1.0),
                "arr": "array([%s], dtype=complex)" % arr_elem(z)}
        for tag, w in want.items():
            n += 1
            g = got.get((tag, i))
            if g != w:
                fails.append("%-5s complex(%r, %r): engine %r, expected %r" % (tag, a, b, g, w))
    if fails:
        print("ComplexText FAIL: %d of %d" % (len(fails), n))
        for f in fails[:30]:
            print("  " + f)
        sys.exit(1)
    print("ComplexText OK: %d texts of %d complex values (signed zeros, infinities, nans): repr, str, %%s, {} and "
          "lists and print() exactly CPython %d.%d's; numpy arrays in ulab's layout with CPython's signs"
          % (n, len(GRID), sys.version_info[0], sys.version_info[1]))


if __name__ == "__main__":
    main()
