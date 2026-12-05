# StrMethodsTest.py -- string methods and str() of subclasses in scripts, case by
# case against the CPython that runs the suite (CPython; drives femm_headless).
#
# MicroPython patches 16 and 17 and three mpconfigport.h options (27 Nov 2026):
#   str/bytes .ljust .rjust .center .zfill as CPython defines them (patch 16);
#   .partition .rpartition .splitlines (MICROPY_PY_BUILTINS_STR_PARTITION,
#   _SPLITLINES); a function's __name__ (MICROPY_PY_FUNCTION_ATTRS);
#   str() of a subclass of dict, list, ... with __repr__ and no __str__
#   (patch 17).
# Each case is evaluated in both interpreters and the repr of the result, or
# the exception's type, must be identical.
#
# Usage:  python3 StrMethodsTest.py [path-to-femm_headless]

import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48171

CASES = []
for s in ("", "a", "ab", "abc", "abcd", "été", "∑x", "-12", "+7", "-", "3.5"):
    for w in (-1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10):
        for m in ("ljust", "rjust", "center"):
            CASES.append("%r.%s(%d)" % (s, m, w))
            CASES.append("%r.%s(%d, '*')" % (s, m, w))
            CASES.append("%r.%s(%d, '·')" % (s, m, w))
        CASES.append("%r.zfill(%d)" % (s, w))
for s in (b"", b"ab", b"abc", b"-5"):
    for w in (0, 3, 4, 6, 7):
        for m in ("ljust", "rjust", "center"):
            CASES.append("%r.%s(%d)" % (s, m, w))
            CASES.append("%r.%s(%d, b'#')" % (s, m, w))
        CASES.append("%r.zfill(%d)" % (s, w))
CASES += [
    "'ab'.ljust(5, '**')", "'ab'.ljust(5, '')", "'ab'.ljust(5, 3)", "'ab'.center(5, b'*')",
    "b'ab'.ljust(5, '*')", "b'ab'.ljust(5, b'**')", "'ab'.ljust('5')", "'ab'.zfill(2.0)",
    "'%-8s|%8s|' % ('ab', 'cd')", "'{:>8}|{:^8}|{:<8}'.format('a', 'bc', 'def')",
]
for s in ("a,b,c", "abc", ",", "", "a,,b", "x=1=2"):
    for sep in (",", "=", "b"):
        CASES.append("%r.partition(%r)" % (s, sep))
        CASES.append("%r.rpartition(%r)" % (s, sep))
CASES += ["'abc'.partition('')", "'abc'.rpartition('')"]
for s in ("", "a", "a\nb", "a\nb\n", "a\r\nb\rc\n", "\n\n", "one line", "a\n\nb"):
    CASES.append("%r.splitlines()" % s)
    CASES.append("%r.splitlines(True)" % s)
CASES += [
    # __name__ of functions a script defines (MICROPY_PY_FUNCTION_ATTRS); a built-in
    # such as len has none here, as the manual says
    "f.__name__", "g.__name__", "(lambda: 0).__name__",
    "str(D(a=1))", "repr(D(a=1))", "'%s' % (D(a=1),)", "str(L([1, 2]))", "'%s' % (L([1]),)",
    "str(DS(a=1))", "str(Dplain(a=1))", "str(S('hi'))", "repr(S('hi'))", "str(E('boom'))",
    "str(P())", "str(I(5))",
]

SETUP = r'''
def f(x):
    return x
g = f
class D(dict):
    def __repr__(self):
        return "D-repr"
class DS(dict):
    def __repr__(self):
        return "DS-repr"
    def __str__(self):
        return "DS-str"
class Dplain(dict):
    pass
class L(list):
    def __repr__(self):
        return "L-repr"
class S(str):
    def __repr__(self):
        return "S-repr"
class E(Exception):
    def __repr__(self):
        return "E-repr"
class P:
    def __repr__(self):
        return "P-repr"
class I(int):
    def __repr__(self):
        return "I-repr"
'''

# Values compared, not their repr: the interpreter's repr() escapes printable
# non-ASCII characters ('\xb7' for a middle dot) where CPython shows them.
RUN = r'''
def ser(v):
    if isinstance(v, str):
        return "s[" + ",".join([str(ord(ch)) for ch in v]) + "]"
    if isinstance(v, bytes):
        return "b[" + ",".join([str(x) for x in v]) + "]"
    if isinstance(v, (tuple, list)):
        return ("t(" if isinstance(v, tuple) else "l(") + ";".join([ser(x) for x in v]) + ")"
    return repr(v)

def run_cases(cases, out):
    for c in cases:
        try:
            r = "V " + ser(eval(c))
        except Exception as e:
            r = "E " + type(e).__name__
        out.write(r + "\n")
'''

ENGINE = r'''
%s
%s
out = open(%r, "w")
run_cases(%r, out)
out.close()
print("DONE")
'''


def main():
    work = tempfile.mkdtemp(prefix="femm_str_")
    try:
        ns = {}
        exec(SETUP + RUN, ns)
        cp = os.path.join(work, "c.txt")
        with open(cp, "w", encoding="utf-8") as f:
            ns["run_cases"](CASES, f)
        ep = os.path.join(work, "e.txt")
        sp = os.path.join(work, "s.py")
        with open(sp, "w", encoding="utf-8") as f:
            f.write(ENGINE % (SETUP, RUN, ep.replace("\\", "/"), CASES))
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=300)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
            sys.exit(1)
        want = open(cp, encoding="utf-8").read().split("\n")
        got = open(ep, encoding="utf-8").read().split("\n")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    bad = [(c, w, g) for c, w, g in zip(CASES, want, got) if w != g]
    if bad:
        print("StrMethods FAIL: %d of %d cases differ from CPython" % (len(bad), len(CASES)))
        for c, w, g in bad[:40]:
            print("  %s: engine %s, CPython %s" % (c, g, w))
        sys.exit(1)
    print("StrMethods OK: %d cases agree with CPython (ljust, rjust, center, zfill on str and bytes, "
          "partition, rpartition, splitlines, __name__, str() of dict/list/int/str/exception "
          "subclasses)" % len(CASES))


if __name__ == "__main__":
    main()
