# record_calls.py -- regenerate calls.jsonl.gz, the inputs CPythonJsonTest.py
# replays: every call CPython 3.15's own test_json makes of json.dumps,
# json.loads, JSONDecoder.decode and raw_decode, JSONEncoder.encode, and the
# encoder's encode_basestring / encode_basestring_ascii -- in both the pure
# Python and the C-accelerated json the tests run against -- with plain
# arguments (numbers, str, bytes, lists, tuples, dicts with str, int, float,
# bool or None keys) and plain options (indent, separators, sort_keys,
# ensure_ascii, allow_nan, skipkeys, check_circular, strict). A call with a
# hook, a cls, a default or an object of some other type is left out. That
# includes JSON_checker's pass and fail documents, which test_pass1-3 and
# test_fail hand to loads.
#
# Usage: python3 record_calls.py <dir holding CPython 3.15's Lib/test as test/>
# The answers are not stored: CPythonJsonTest.py asks the reference Python.
import json as _json_for_us
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[1] if len(sys.argv) > 1 else "C:/temp/cpy_src315/testroot"
sys.path.insert(0, ROOT)

OPTS = {"indent", "separators", "sort_keys", "ensure_ascii", "allow_nan", "skipkeys",
        "check_circular", "strict"}


class NotPlain(Exception):
    pass


def enc(v, depth=0):
    if depth > 40:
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
    if t is str:
        if len(v) > 20000:
            raise NotPlain
        return {"t": "str", "v": v}
    if t is bytes:
        if len(v) > 20000:
            raise NotPlain
        return {"t": "bytes", "v": v.hex()}
    if t in (tuple, list):
        if len(v) > 2000:
            raise NotPlain
        return {"t": t.__name__, "v": [enc(x, depth + 1) for x in v]}
    if t is dict:
        if len(v) > 500:
            raise NotPlain
        for k in v:
            if type(k) not in (str, int, float, bool) and k is not None:
                raise NotPlain
        return {"t": "dict", "v": [[enc(k, depth + 1), enc(x, depth + 1)] for k, x in v.items()]}
    raise NotPlain


seen = {}
order = []
_busy = [False]


def note(kind, args, kw):
    if _busy[0]:
        return
    _busy[0] = True
    try:
        for k in kw:
            if k not in OPTS:
                raise NotPlain
        payload = [kind, [enc(a) for a in args], {k: enc(x) for k, x in kw.items()}]
        key = _json_for_us.dumps(payload, sort_keys=True)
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
    return w


def main():
    if os.environ.get("PYTHONHASHSEED") != "0":
        import subprocess
        sys.exit(subprocess.call([sys.executable, "-P", "-s", os.path.abspath(__file__)] + sys.argv[1:],
                                 env=dict(os.environ, PYTHONHASHSEED="0")))
    import test.test_json as tj
    for mod in (tj.pyjson, tj.cjson):
        if mod is None:
            continue
        mod.dumps = wrap("dumps", mod.dumps)
        mod.loads = wrap("loads", mod.loads)
        enc_ = mod.encoder
        enc_.encode_basestring = wrap("encode_basestring", enc_.encode_basestring)
        enc_.encode_basestring_ascii = wrap("encode_basestring_ascii", enc_.encode_basestring_ascii)
        D, E = mod.JSONDecoder, mod.JSONEncoder
        d0, r0, e0 = D.decode, D.raw_decode, E.encode
        dinit, einit = D.__init__, E.__init__

        def dinit2(self, *a, _f=dinit, **k):
            self._rec_kw = k
            _f(self, *a, **k)

        def einit2(self, *a, _f=einit, **k):
            self._rec_kw = k
            _f(self, *a, **k)

        def decode2(self, s, *a, _f=d0, **k):
            if type(self) is D and not a and not k:
                note("decode", [s], getattr(self, "_rec_kw", {}))
            return _f(self, s, *a, **k)

        def raw_decode2(self, s, idx=0, _f=r0):
            if type(self) is D:
                note("raw_decode", [s, idx], getattr(self, "_rec_kw", {}))
            return _f(self, s, idx)

        def encode2(self, o, _f=e0):
            if type(self) is E:
                note("encode", [o], getattr(self, "_rec_kw", {}))
            return _f(self, o)
        D.__init__, E.__init__ = dinit2, einit2
        D.decode, D.raw_decode, E.encode = decode2, raw_decode2, encode2
    for cls in (tj.PyTest, tj.CTest):
        if cls.json is not None:
            cls.loads = staticmethod(cls.json.loads)
            cls.dumps = staticmethod(cls.json.dumps)
    loader = unittest.defaultTestLoader
    suite = loader.discover(os.path.join(ROOT, "test", "test_json"), top_level_dir=ROOT)
    res = unittest.TextTestRunner(stream=open(os.devnull, "w"), verbosity=0).run(suite)
    print("CPython: %d tests, %d failures, %d errors, %d skipped"
          % (res.testsRun, len(res.failures), len(res.errors), len(res.skipped)))
    for t, tb in (res.failures + res.errors)[:8]:
        print("  ", t, tb.strip().splitlines()[-1][:150])
    import gzip
    import random
    import re
    # loads, as the tests call it, runs decode and raw_decode inside: keep
    # those only where a test called them itself. And test_unicode loads
    # "\uXXXX" for every code point of the BMP: keep a fixed sample of that
    # family (with every surrogate case), and everything else whole.
    loads_args = set(_json_for_us.dumps(seen[k][1][0], sort_keys=True) for k in order
                     if seen[k][0] == "loads")
    family = re.compile(r'^"\\u[0-9a-fA-F]{4}"$')
    keep, fam = [], []
    for k in order:
        kind, args = seen[k][0], seen[k][1]
        if kind in ("decode", "raw_decode") and \
                _json_for_us.dumps(args[0], sort_keys=True) in loads_args:
            continue
        a = args[0] if args else {}
        if kind == "loads" and a.get("t") == "str" and family.match(a["v"]):
            if a["v"][3:4].lower() == "d" and a["v"][4:5].lower() in "89abcdef":
                keep.append(k)                    # the surrogates: all of them
            else:
                fam.append(k)
            continue
        keep.append(k)
    rnd = random.Random(1122026)
    keep += rnd.sample(fam, min(1000, len(fam)))
    order[:] = [k for k in order if k in set(keep)]
    data = "".join(_json_for_us.dumps({"p": seen[k]}, ensure_ascii=True, separators=(",", ":")) + "\n"
                   for k in order).encode()
    with gzip.GzipFile(os.path.join(HERE, "calls.jsonl.gz"), "wb", 9, mtime=0) as f:
        f.write(data)
    kinds = {}
    for k in order:
        kinds[seen[k][0]] = kinds.get(seen[k][0], 0) + 1
    print("recorded %d distinct calls: %s" % (len(order), kinds))


if __name__ == "__main__":
    main()
