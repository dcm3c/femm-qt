# DtypeMatrixTest.py -- every binary operator over every pair of the engine's dtypes, against numpy
# (CPython; drives femm_headless; needs numpy).
#
# Scripts' numpy is ulab, whose arithmetic is a chain of hand-written kernels,
# one per operator and pair of dtypes -- several hundred loops, each naming its
# operands' C types. A kernel that names one wrongly (int16 read as uint16) is
# silently wrong for exactly one pair, which no test of "the operator" finds.
# This runs all of them: 16 operators (+ - * / // % ** < <= == != > >= & | ^)
# over every pair of uint8, int8, uint16, int16, int32, float, bool and complex
# arrays, and each array with a Python int, a negative int and a float on the
# right -- about 1,250 calls -- each evaluated by the engine and by the
# CPython running the suite.
#
# The values are chosen to expose a wrong operand type: negatives, zero, and
# 200 / 60000 / 30000 / 100000 (past the next-narrower type's range). Each
# result is compared by VALUE (to 1e-12); the dtype numpy promotes to is not,
# since ulab has no int64 and promotes differently by design. A crash or hang
# of the engine is pinned to its call (results are flushed one per line, and
# the run resumes after it).
#
# Fails on: a crash, a value that differs from numpy's (outside KNOWN), and a
# refusal of a call numpy accepts. A call numpy refuses and the engine answers
# is reported, not failed: those are integer cases numpy refuses for overflow
# or a negative power, which the engine computes in a wider type.
#
# Found on 26 Nov 2026 (ulab FEMM-MODIFICATIONS.md items 20, 32, 33): int16 - float
# read the int16 operand as uint16 (-1 - (-2.0) was 65537), so did int16 > and
# >= float and int16 ** float; integer true division divided as integers and
# raised the CPU's divide exception on a zero; a real array ** a complex one
# was all zeros and real < complex all False.
#
# Usage:  python3 DtypeMatrixTest.py [path-to-femm_headless]

import math, os, shutil, subprocess, sys, tempfile, warnings
try:
    import numpy as np
except ImportError:
    print("DtypeMatrix SKIP (needs numpy in the Python that runs the suite)")
    sys.exit(0)
warnings.simplefilter("ignore")
np.seterr(all="ignore")

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48164

VALS = {
    "uint8":  ("np.uint8",  [0, 1, 2, 7, 200]),
    "int8":   ("np.int8",   [-3, -1, 0, 2, 100]),
    "uint16": ("np.uint16", [0, 1, 2, 7, 60000]),
    "int16":  ("np.int16",  [-3, -1, 0, 2, 30000]),
    "int32":  ("np.int32",  [-3, -1, 0, 2, 100000]),
    "float":  ("float",     [-2.5, -1.0, 0.0, 0.5, 3.0]),
    "bool":   (None,        [1.0, 0.0, 1.0, 0.0, 1.0]),
    "complex": ("complex",  [1 + 2j, -1j, 0j, 2.0, -3 + 0.5j]),
}
OPS = ["+", "-", "*", "/", "//", "%", "**", "<", "<=", "==", "!=", ">", ">=", "&", "|", "^"]

# Differences from numpy that are known and deliberate, with the reason.
KNOWN = {
    # (integer ** integer was here, ten pairs: ulab computed powers in float.
    # Since 29 Nov 2026 (ulab item 56) it is numpy's integer power, wrapping
    # in numpy's result type -- 7**7 in uint8 is 247 -- and agrees.)
    # a zero base to a negative power: inf + nan i femm-wide (the maintainer's
    # choice, 26 Nov 2026; CComplex's cpow), numpy nan + nan i
    "complex ** scalar -2": "zero base to a negative power",
}


def build(name):
    dt, v = VALS[name]
    if name == "bool":
        return "(np.array(%r) > 0.5)" % (v,)
    return "np.array(%r, dtype=%s)" % (v, dt)


CASES = []
for a in VALS:
    for b in VALS:
        for op in OPS:
            CASES.append(("%s %s %s" % (a, op, b), "%s %s %s" % (build(a), op, build(b))))
    for sc in ("3", "-2", "2.5"):
        for op in OPS:
            CASES.append(("%s %s scalar %s" % (a, op, sc), "%s %s (%s)" % (build(a), op, sc)))

ENGINE = r'''
import io
import numpy as np
out = io.open(%(out)r, "a")
for line in io.open(%(cases)r):
    name, code = line.rstrip("\n").split("\t", 1)
    try:
        r = eval(code)
        if hasattr(r, "shape"):
            rep = ("A", [(complex(r[k]).real, complex(r[k]).imag) for k in range(len(r))])
        else:
            rep = ("S", [(complex(r).real, complex(r).imag)])
    except Exception as e:
        rep = ("E", type(e).__name__ + ": " + str(e)[:80])
    out.write(name + "\t" + repr(rep) + "\n")
    out.flush()
out.close()
print("CHUNK-DONE")
'''


def numpy_result(code):
    try:
        r = eval(code, {"np": np})
    except Exception as e:
        return ("E", type(e).__name__)
    vals = [complex(x) for x in (r.ravel() if isinstance(r, np.ndarray) else [r])]
    return ("V", vals)


def close(a, b):
    for x, y in ((a.real, b.real), (a.imag, b.imag)):
        if math.isnan(y):
            if not math.isnan(x):
                return False
        elif math.isinf(y):
            if x != y:
                return False
        elif abs(x - y) > 1e-12 * max(1.0, abs(y)):
            return False
    return True


def main():
    work = tempfile.mkdtemp(prefix="femm_dtmatrix_")
    eng = os.path.join(work, "engine.tsv").replace("\\", "/")
    got, fails, crashes = {}, [], []
    try:
        pos = 0
        while pos < len(CASES):
            chunk = CASES[pos:]
            cp = os.path.join(work, "cases.tsv").replace("\\", "/")
            with open(cp, "w") as f:
                for name, code in chunk:
                    f.write(name + "\t" + code + "\n")
            sp = os.path.join(work, "run.py")
            with open(sp, "w") as f:
                f.write(ENGINE % {"out": eng, "cases": cp})
            try:
                r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                                   env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
                rc, done_marker = r.returncode, "CHUNK-DONE" in r.stdout
            except subprocess.TimeoutExpired:
                rc, done_marker = "timeout", False
            done = set()
            if os.path.exists(eng):
                done = {ln.split("\t", 1)[0] for ln in open(eng)}
            n = 0
            for name, _ in chunk:
                if name not in done:
                    break
                n += 1
            if done_marker and n == len(chunk):
                break
            crashes.append("%s (exit %s): %s" % (chunk[n][0], rc, chunk[n][1]))
            with open(eng, "a") as f:
                f.write(chunk[n][0] + "\t" + repr(("CRASH",)) + "\n")
            pos += n + 1
        for ln in open(eng):
            name, rep = ln.rstrip("\n").split("\t", 1)
            got[name] = eval(rep, {"nan": float("nan"), "inf": float("inf")})
    finally:
        shutil.rmtree(work, ignore_errors=True)

    lenient = 0
    known_seen = set()
    for c in crashes:
        fails.append("CRASH " + c)
    for name, code in CASES:
        g, w = got.get(name), numpy_result(code)
        if g is None:
            fails.append("%s: no result" % name)
            continue
        if g[0] == "CRASH":
            continue
        if w[0] == "E":
            if g[0] != "E":
                lenient += 1
            continue
        if g[0] == "E":
            fails.append("%s: refused (%s), numpy answers" % (name, g[1]))
            continue
        gv = [complex(a, b) for a, b in g[1]]
        same = len(gv) == len(w[1]) and all(close(a, b) for a, b in zip(gv, w[1]))
        if name in KNOWN:
            known_seen.add(name)
            if same:
                fails.append("%s now agrees with numpy: remove it from KNOWN" % name)
            continue
        if not same:
            fails.append("%s: engine %s, numpy %s" % (name, [str(x) for x in gv], [str(x) for x in w[1]]))
    stale = sorted(set(KNOWN) - known_seen)
    for k in stale:
        fails.append("KNOWN entry %r matched no call (remove it)" % k)
    if fails:
        print("DtypeMatrix FAIL: %d of %d calls" % (len(fails), len(CASES)))
        for f in fails[:40]:
            print("  " + f)
        sys.exit(1)
    print("DtypeMatrix OK: %d calls (16 operators x every pair of 8 dtypes, and Python scalars) agree with numpy "
          "%s by value; %d known difference (a zero base to a negative power); %d calls numpy refuses answered here in a wider type"
          % (len(CASES), np.__version__, len(KNOWN), lenient))


if __name__ == "__main__":
    main()
