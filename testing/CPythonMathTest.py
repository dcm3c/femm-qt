# CPythonMathTest.py -- scripts' math and cmath answer CPython's own tests as
# CPython does (CPython; drives femm_headless).
#
# CPython's test_math and test_cmath (testing/cpython_math, v3.15.0, see its
# README) are run under the reference Python with every math and cmath
# function wrapped, which records each distinct call they make, with plain
# numbers for arguments, and CPython's answer -- about 940,000 calls. The
# engine then replays every call that raised and up to 2,000 others per
# function (a fixed sample). It fails where:
#
#  * CPython raised and the engine did not, or raised another class (a
#    subclass of CPython's counts);
#  * CPython answered and the engine raised;
#  * an int, bool or the shape of a result differs, or a float is more than
#    5 ulp from CPython's (test_math's own tolerance; a zero's sign, an
#    infinity and a nan must match exactly).
#
# Written 29 Nov 2026, when the first replay found overflow reported as a
# domain error, ldexp's overflow returned as inf, logs of huge ints, gamma
# and lgamma off and refusing what CPython takes, cmath returning inf where
# CPython raises, and eight special values CPython 3.15 changed (MicroPython
# patch 21, common/complex_cmath.cpp, py_init_script.cpp).
#
# Usage:  python3 CPythonMathTest.py [path-to-femm_headless]

import concurrent.futures, json, math, os, random, shutil, struct, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT0 = 48180
WORKERS = 4
SAMPLE = 2000
MAXULP = 5


# ---- recording, in this (the reference) Python -----------------------------

class _NotPlain(Exception):
    pass


def _enc(v, depth=0):
    if depth > 3:
        raise _NotPlain
    if v is None:
        return {"t": "none"}
    if isinstance(v, bool):
        return {"t": "bool", "v": v}
    if type(v) is int:
        return {"t": "int", "v": str(v)}
    if type(v) is float:
        return {"t": "float", "v": v.hex()}
    if type(v) is complex:
        return {"t": "complex", "v": [v.real.hex(), v.imag.hex()]}
    if type(v) in (tuple, list):
        if len(v) > 64:
            raise _NotPlain
        return {"t": type(v).__name__, "v": [_enc(x, depth + 1) for x in v]}
    raise _NotPlain


class _Builtinlike:
    # a callable that is not a descriptor, as a builtin is not: test classes
    # that keep a function as a class attribute (IsCloseTests.isclose) must
    # not get it bound as a method
    def __init__(self, w, fn):
        self._w = w
        self.__name__ = fn.__name__
        self.__doc__ = fn.__doc__

    def __call__(self, *a, **k):
        return self._w(*a, **k)


def record():
    import cmath
    seen = {}

    def wrap(modname, name, fn):
        def w(*args, **kw):
            try:
                key = json.dumps([modname, name, [_enc(a) for a in args],
                                  {k: _enc(x) for k, x in kw.items()}], sort_keys=True)
            except _NotPlain:
                key = None
            try:
                r = fn(*args, **kw)
            except Exception as e:
                if key is not None and key not in seen:
                    seen[key] = {"exc": type(e).__name__, "mro": [c.__name__ for c in type(e).__mro__]}
                raise
            if key is not None and key not in seen:
                try:
                    seen[key] = {"out": _enc(r)}
                except _NotPlain:
                    pass
            return r
        return _Builtinlike(w, fn)

    saved = []
    for mod in (math, cmath):
        for name in dir(mod):
            f = getattr(mod, name)
            if name.startswith("_") or not callable(f):
                continue
            saved.append((mod, name, f))
            setattr(mod, name, wrap(mod.__name__, name, f))
    sys.path.insert(0, os.path.join(HERE, "cpython_math"))
    # test_math's random sweeps draw from the random module unseeded; seeded,
    # the recording (and so the sample) is the same on every run
    random.seed(29112026)
    try:
        import test.test_math, test.test_cmath
        suite = unittest.TestSuite()
        for m in (test.test_math, test.test_cmath):
            suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(m))
        res = unittest.TextTestRunner(stream=open(os.devnull, "w"), verbosity=0).run(suite)
    finally:
        for mod, name, f in saved:
            setattr(mod, name, f)
        sys.path.pop(0)
    if res.failures or res.errors:
        print("CPythonMath STOPPED: CPython's own tests did not pass under the wrappers "
              "(%d failures, %d errors) -- the recording would be incomplete"
              % (len(res.failures), len(res.errors)))
        sys.exit(1)
    rows = []
    for key, out in seen.items():
        mod, name, args, kw = json.loads(key)
        rows.append(dict(mod=mod, fn=name, args=args, kw=kw, **out))
    return rows, res.testsRun


def sample(rows):
    by = {}
    for r in rows:
        by.setdefault(r["mod"] + "." + r["fn"], []).append(r)
    rnd = random.Random(29112026)
    keep = []
    for k in sorted(by):
        exc = [r for r in by[k] if "exc" in r]
        val = [r for r in by[k] if "exc" not in r]
        keep += exc + (val if len(val) <= SAMPLE else rnd.sample(val, SAMPLE))
    return keep


# ---- replay in the engine ---------------------------------------------------

def _to_engine(e):
    t = e["t"]
    if t == "float":
        return {"t": "f", "v": repr(float.fromhex(e["v"]))}
    if t == "complex":
        return {"t": "c", "v": [repr(float.fromhex(x)) for x in e["v"]]}
    if t in ("tuple", "list"):
        return {"t": t, "v": [_to_engine(x) for x in e["v"]]}
    if t == "int":
        return {"t": "i", "v": e["v"]}
    if t == "bool":
        return {"t": "b", "v": e["v"]}
    return {"t": "n"}


ENGINE = r'''
import json, math, cmath
def dec(e):
    t = e["t"]
    if t == "f": return float(e["v"])
    if t == "c": return complex(float(e["v"][0]), float(e["v"][1]))
    if t == "i": return int(e["v"])
    if t == "b": return e["v"]
    if t == "tuple": return tuple(dec(x) for x in e["v"])
    if t == "list": return [dec(x) for x in e["v"]]
    return None
def enc(v):
    if v is None: return {"t": "n"}
    if isinstance(v, bool): return {"t": "b", "v": v}
    if isinstance(v, int): return {"t": "i", "v": str(v)}
    if isinstance(v, float): return {"t": "f", "v": v.hex()}
    if isinstance(v, complex): return {"t": "c", "v": [v.real.hex(), v.imag.hex()]}
    if isinstance(v, (tuple, list)): return {"t": "tuple", "v": [enc(x) for x in v]}
    return {"t": "other", "v": type(v).__name__}
MODS = {"math": math, "cmath": cmath}
out = open(OUTFILE, "w")
for line in open(INFILE):
    j = json.loads(line)
    try:
        f = getattr(MODS[j["mod"]], j["fn"])
    except AttributeError:
        out.write(json.dumps({"i": j["i"], "exc": "MISSING"}) + "\n")
        continue
    try:
        r = f(*[dec(a) for a in j["args"]], **{k: dec(v) for k, v in j["kw"].items()})
        out.write(json.dumps({"i": j["i"], "out": enc(r)}) + "\n")
    except Exception as e:
        out.write(json.dumps({"i": j["i"], "exc": type(e).__name__}) + "\n")
out.close()
print("DONE")
'''


def _run_chunk(k, rows, work):
    inf = os.path.join(work, "in_%d.jsonl" % k)
    outf = os.path.join(work, "out_%d.jsonl" % k)
    sp = os.path.join(work, "s_%d.py" % k)
    with open(sp, "w") as f:
        f.write("INFILE = %r\nOUTFILE = %r\n" % (inf.replace("\\", "/"), outf.replace("\\", "/")) + ENGINE)
    res, todo = {}, list(rows)
    while todo:
        with open(inf, "w") as f:
            for i, r in todo:
                f.write(json.dumps({"i": i, "mod": r["mod"], "fn": r["fn"],
                                    "args": [_to_engine(a) for a in r["args"]],
                                    "kw": {a: _to_engine(b) for a, b in r["kw"].items()}}) + "\n")
        p = subprocess.run([BIN, "--port", str(PORT0 + k), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=1800)
        got = []
        if os.path.exists(outf):
            for line in open(outf):
                try:
                    got.append(json.loads(line))
                except ValueError:
                    pass
        for o in got:
            res[o["i"]] = o
        if "DONE" in p.stdout:
            break
        # the engine stopped part way: the next call is the one that stopped it
        bad = todo[len(got)][0]
        res[bad] = {"i": bad, "exc": "ENGINE_CRASH"}
        todo = todo[len(got) + 1:]
    return res


def _bits(x):
    i = struct.unpack("<q", struct.pack("<d", x))[0]
    return -(1 << 63) - i if i < 0 else i


def _fl_ulps(a, b):
    if math.isnan(a) or math.isnan(b):
        return 0 if (math.isnan(a) and math.isnan(b)) else math.inf
    if math.isinf(a) or math.isinf(b):
        return 0 if a == b else math.inf
    if a == 0 and b == 0:
        return 0 if math.copysign(1, a) == math.copysign(1, b) else math.inf
    return abs(_bits(a) - _bits(b))


def _worst(n, e):
    tn, te = n["t"], e["t"]
    if tn == "float" and te == "f":
        return _fl_ulps(float.fromhex(n["v"]), float.fromhex(e["v"]))
    if tn == "complex" and te == "c":
        return max(_fl_ulps(float.fromhex(n["v"][k]), float.fromhex(e["v"][k])) for k in (0, 1))
    if (tn, te) in (("int", "i"), ("bool", "b")):
        return 0 if n["v"] == e["v"] else math.inf
    if tn == "none" and te == "n":
        return 0
    if tn in ("tuple", "list") and te == "tuple" and len(n["v"]) == len(e["v"]):
        return max([_worst(a, b) for a, b in zip(n["v"], e["v"])] or [0])
    return math.inf


def main():
    rows, ntests = record()
    keep = sample(rows)
    work = tempfile.mkdtemp(prefix="femm_cpymath_")
    try:
        idx = list(enumerate(keep))
        chunks = [idx[k::WORKERS] for k in range(WORKERS)]
        got = {}
        with concurrent.futures.ThreadPoolExecutor(WORKERS) as ex:
            for r in ex.map(lambda a: _run_chunk(a[0], a[1], work), enumerate(chunks)):
                got.update(r)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    fails, ulps = [], {}
    for i, r in idx:
        name = r["mod"] + "." + r["fn"]
        e = got.get(i, {"exc": "LOST"})
        what = None
        if "exc" in r:
            if "exc" not in e:
                what = "CPython raises %s, the engine answers %s" % (r["exc"], json.dumps(e.get("out"))[:80])
            elif e["exc"] != r["exc"] and e["exc"] not in r["mro"]:
                what = "CPython raises %s, the engine %s" % (r["exc"], e["exc"])
        elif "exc" in e:
            what = "CPython answers %s, the engine raises %s" % (json.dumps(r["out"])[:80], e["exc"])
        else:
            u = _worst(r["out"], e["out"])
            if u > MAXULP:
                what = "CPython %s, the engine %s (%s ulp)" % (json.dumps(r["out"])[:80], json.dumps(e["out"])[:80],
                                                              "inf" if u == math.inf else u)
            elif u:
                ulps[name] = max(ulps.get(name, 0), u)
        if what:
            args = json.dumps(r["args"])[:120]
            fails.append("%s(%s%s): %s" % (name, args, (", " + json.dumps(r["kw"])) if r["kw"] else "", what))
    nfun = len(set(r["mod"] + "." + r["fn"] for r in keep))
    if fails:
        print("CPythonMath FAIL: %d of %d calls (%d functions)" % (len(fails), len(keep), nfun))
        for f in fails[:40]:
            print("  " + f)
        sys.exit(1)
    worst = max(ulps.values()) if ulps else 0
    print("CPythonMath OK: %d of the %d calls CPython's test_math and test_cmath make (%d tests, %d functions) "
          "answer as CPython's, every exception class included; %d functions within %d ulp of CPython's floats, "
          "the rest to the bit" % (len(keep), len(rows), ntests, nfun, len(ulps), worst))


if __name__ == "__main__":
    main()
