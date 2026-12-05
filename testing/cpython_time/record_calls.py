# record_calls.py -- regenerate calls.jsonl.gz, the inputs CPythonTimeTest.py
# replays: every call CPython 3.15's own test_strptime and test_time make of
# time.strptime (and _strptime._strptime_time, which it is), time.strftime,
# time.asctime, time.ctime, time.mktime, time.gmtime and time.localtime with
# plain arguments (numbers, str, tuples and struct_times of numbers).
#
# Usage: python3 record_calls.py <dir holding CPython 3.15's Lib/test as test/>
# The answers are not stored: CPythonTimeTest.py asks the reference Python.
import json as _j
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[1] if len(sys.argv) > 1 else "C:/temp/cpy_src315/testroot"
sys.path.insert(0, ROOT)


class NotPlain(Exception):
    pass


def enc(v):
    t = type(v)
    if v is None:
        return {"t": "none"}
    if t is bool:
        return {"t": "bool", "v": v}
    if t is int:
        if abs(v) > 10 ** 30:
            raise NotPlain
        return {"t": "int", "v": str(v)}
    if t is float:
        return {"t": "float", "v": v.hex()}
    if t is str:
        if len(v) > 2000:
            raise NotPlain
        return {"t": "str", "v": v}
    if t is time.struct_time:
        return {"t": "struct_time", "v": [enc(x) for x in v],
                "zone": enc(v.tm_zone), "gmtoff": enc(v.tm_gmtoff)}
    if t in (tuple, list):
        if len(v) > 20:
            raise NotPlain
        return {"t": t.__name__, "v": [enc(x) for x in v]}
    raise NotPlain


seen = {}
order = []
_busy = [False]


def note(kind, args, kw):
    if _busy[0]:
        return
    _busy[0] = True
    try:
        payload = [kind, [enc(a) for a in args], {k: enc(x) for k, x in kw.items()}]
        key = _j.dumps(payload, sort_keys=True)
        if key not in seen:
            seen[key] = payload
            order.append(key)
    except NotPlain:
        pass
    finally:
        _busy[0] = False


def wrap(kind, fn):
    def w(*a, **k):
        note(kind, a, k)
        return fn(*a, **k)
    w.__name__ = getattr(fn, "__name__", kind)
    w.__doc__ = getattr(fn, "__doc__", None)
    return w


NAMES = ("strptime", "strftime", "asctime", "ctime", "mktime", "gmtime", "localtime")


def main():
    if os.environ.get("PYTHONHASHSEED") != "0":
        import subprocess
        sys.exit(subprocess.call([sys.executable, "-P", "-s", os.path.abspath(__file__)] + sys.argv[1:],
                                 env=dict(os.environ, PYTHONHASHSEED="0")))
    import _strptime
    saved = {n: getattr(time, n) for n in NAMES}
    for n in NAMES:
        setattr(time, n, wrap(n, saved[n]))
    orig_st = _strptime._strptime_time
    _strptime._strptime_time = wrap("strptime", orig_st)
    try:
        import test.test_strptime, test.test_time
        suite = unittest.TestSuite()
        for m in (test.test_strptime, test.test_time):
            suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(m))
        res = unittest.TextTestRunner(stream=open(os.devnull, "w"), verbosity=0).run(suite)
    finally:
        for n, f in saved.items():
            setattr(time, n, f)
        _strptime._strptime_time = orig_st
    print("CPython: %d tests, %d failures, %d errors, %d skipped"
          % (res.testsRun, len(res.failures), len(res.errors), len(res.skipped)))
    for t, tb in (res.failures + res.errors)[:8]:
        print("  ", t, tb.strip().splitlines()[-1][:150])
    import gzip
    data = "".join(_j.dumps({"p": seen[k]}, ensure_ascii=True, separators=(",", ":")) + "\n"
                   for k in order).encode()
    with gzip.GzipFile(os.path.join(HERE, "calls.jsonl.gz"), "wb", 9, mtime=0) as f:
        f.write(data)
    kinds = {}
    for k in order:
        kinds[seen[k][0]] = kinds.get(seen[k][0], 0) + 1
    print("recorded %d distinct calls: %s" % (len(order), kinds))


if __name__ == "__main__":
    main()
