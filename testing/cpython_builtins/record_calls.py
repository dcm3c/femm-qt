# record_calls.py -- regenerate calls.jsonl.gz, the inputs CPythonBuiltinsTest.py
# replays: every call CPython's own test_builtin, test_float, test_format and
# test_strtod make of the builtins abs, divmod, pow, round, sum, min, max,
# sorted, format, hex, oct, bin, chr, ord, ascii and repr; their %-formatting
# (test_format's own testformat helper); test_strtod's float() of text; and
# the two data files test_float reads (formatfloat_testcases.txt,
# floating_points.txt). Only calls with plain arguments are kept (numbers,
# str, bytes, tuples, lists, dicts of those), then every call CPython raises
# on and up to 2000 others of each kind (a fixed sample).
#
# Usage: python3 -I record_calls.py <dir holding CPython 3.15's Lib/test as test/>
# (the source release's Lib/test, copied so that test/ is a package beside the
# installed standard library: CPython's own test.support is needed). The
# answers are not stored: CPythonBuiltinsTest.py asks the reference Python.
import builtins, json, os, random, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[1] if len(sys.argv) > 1 else "C:/temp/cpy_src315/testroot"
sys.path.insert(0, ROOT)


class NotPlain(Exception):
    pass


def enc(v, depth=0):
    if depth > 4:
        raise NotPlain
    t = type(v)
    if v is None:
        return {"t": "none"}
    if t is bool:
        return {"t": "bool", "v": v}
    if t is int:
        if abs(v) > 10 ** 4000:
            raise NotPlain
        return {"t": "int", "v": str(v)}
    if t is float:
        return {"t": "float", "v": v.hex()}
    if t is complex:
        return {"t": "complex", "v": [v.real.hex(), v.imag.hex()]}
    if t is str:
        if len(v) > 2000:
            raise NotPlain
        return {"t": "str", "v": v}
    if t is bytes:
        if len(v) > 2000:
            raise NotPlain
        return {"t": "bytes", "v": v.hex()}
    if t in (tuple, list):
        if len(v) > 200:
            raise NotPlain
        return {"t": t.__name__, "v": [enc(x, depth + 1) for x in v]}
    if t is dict:
        if len(v) > 50 or not all(type(k) is str for k in v):
            raise NotPlain
        return {"t": "dict", "v": {k: enc(x, depth + 1) for k, x in v.items()}}
    raise NotPlain


seen = {}
_busy = [False]


def note(kind, payload, fn):
    was = _busy[0]
    _busy[0] = True
    try:
        key = json.dumps([kind, payload], sort_keys=True)
    except TypeError:
        key = None
    finally:
        _busy[0] = was
    if key is None:
        return fn()
    try:
        r = fn()
    except Exception as e:
        if key not in seen:
            seen[key] = {"exc": type(e).__name__, "mro": [c.__name__ for c in type(e).__mro__]}
        raise
    if key not in seen:
        _busy[0] = True
        try:
            seen[key] = {"out": enc(r)}
        except NotPlain:
            pass
        finally:
            _busy[0] = was
    return r


class _Builtinlike:
    def __init__(self, w, fn):
        self._w = w
        self.__name__ = fn.__name__
        self.__qualname__ = fn.__qualname__
        self.__doc__ = fn.__doc__
        self.__module__ = "builtins"

    def __call__(self, *a, **k):
        return self._w(*a, **k)


WRAP = ["abs", "divmod", "pow", "round", "sum", "min", "max", "sorted", "format", "hex", "oct", "bin",
        "chr", "ord", "ascii", "repr"]


def wrap_builtin(name):
    fn = getattr(builtins, name)

    def w(*args, **kw):
        if _busy[0]:
            return fn(*args, **kw)
        _busy[0] = True
        try:
            try:
                payload = [name, [enc(a) for a in args], {k: enc(x) for k, x in kw.items()}]
                key_ok = True
            except NotPlain:
                key_ok = False
        finally:
            _busy[0] = False
        if not key_ok:
            return fn(*args, **kw)
        return note("call", payload, lambda: fn(*args, **kw))
    return _Builtinlike(w, fn)


def main():
    # str hashing is randomised per process, and some tests shuffle sets of
    # strings: run again with PYTHONHASHSEED=0, so that the recording is the
    # same every time (-P -s: -I would ignore the variable)
    if os.environ.get("PYTHONHASHSEED") != "0":
        import subprocess
        sys.exit(subprocess.call([sys.executable, "-P", "-s", os.path.abspath(__file__)] + sys.argv[1:],
                                 env=dict(os.environ, PYTHONHASHSEED="0")))
    import test.test_format as tf
    import test.test_strtod as ts
    import test.test_float, test.test_builtin

    # %-formatting: test_format's helper, str format strings only
    orig_testformat = tf.testformat

    def testformat(formatstr, args, output=None, limit=None, overflowok=False):
        if isinstance(formatstr, str):
            try:
                payload = [formatstr, enc(args)]
                note("mod", payload, lambda: formatstr % args)
            except (NotPlain, Exception):
                pass
        return orig_testformat(formatstr, args, output, limit, overflowok)
    tf.testformat = testformat

    # float(str) in test_strtod: its module's own name float, shadowed
    real_float = float

    def rec_float(s=0.0):
        if type(s) is str and len(s) <= 2000:
            return note("float", [s], lambda: real_float(s))
        return real_float(s)
    ts.float = rec_float

    saved = {n: getattr(builtins, n) for n in WRAP}
    for n in WRAP:
        setattr(builtins, n, wrap_builtin(n))
    random.seed(29112026)
    try:
        suite = unittest.TestSuite()
        for m in (test.test_builtin, test.test_float, tf, ts):
            suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(m))
        res = unittest.TextTestRunner(stream=open(os.devnull, "w"), verbosity=0).run(suite)
    finally:
        for n, f in saved.items():
            setattr(builtins, n, f)
        tf.testformat = orig_testformat
        del ts.float
    print("CPython: %d tests, %d failures, %d errors, %d skipped"
          % (res.testsRun, len(res.failures), len(res.errors), len(res.skipped)))
    for t, tb in (res.failures + res.errors)[:8]:
        print("  ", t, tb.strip().splitlines()[-1][:150])

    # the two data files test_float reads
    md = os.path.join(ROOT, "test", "mathdata")
    for line in open(os.path.join(md, "formatfloat_testcases.txt"), encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("--"):
            continue
        lhs, rhs = line.split("->")
        fmt, arg = lhs.split()
        x = float(arg)
        note("mod", [fmt, enc(x)], lambda: fmt % x)
        if fmt[1:] and fmt[-1] in "eEfFgG%":
            note("call", ["format", [enc(x), enc(fmt[1:])], {}], lambda: format(x, fmt[1:]))
    for line in open(os.path.join(md, "floating_points.txt"), encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        note("float", [line], lambda: float(line))
        note("call", ["repr", [enc(float(line))], {}], lambda: repr(float(line)))

    import collections, gzip
    by = collections.defaultdict(list)
    for key, out in seen.items():
        kind, payload = json.loads(key)
        by[kind + ("." + payload[0] if kind == "call" else "")].append((kind, payload, "exc" in out))
    rnd = random.Random(29112026)
    keep = []
    for k in sorted(by):
        exc = [r for r in by[k] if r[2]]
        val = [r for r in by[k] if not r[2]]
        keep += exc + (val if len(val) <= 2000 else rnd.sample(val, 2000))
    data = "".join(json.dumps({"kind": kind, "p": p}, ensure_ascii=True, separators=(",", ":")) + "\n"
                   for kind, p, _ in keep).encode()
    with gzip.GzipFile(os.path.join(HERE, "calls.jsonl.gz"), "wb", 9, mtime=0) as f:
        f.write(data)
    print("recorded %d distinct calls, kept %d" % (len(seen), len(keep)))


if __name__ == "__main__":
    main()
