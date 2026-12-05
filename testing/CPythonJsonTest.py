# CPythonJsonTest.py -- json answers the cases CPython's own test_json puts
# to it as CPython does (CPython; drives femm_headless).
#
# testing/cpython_json/calls.jsonl.gz holds the calls CPython 3.15's
# test_json makes, with plain arguments, of json.dumps, json.loads,
# JSONDecoder.decode and raw_decode, JSONEncoder.encode and the encoder's
# encode_basestring(_ascii), recorded by record_calls.py there -- JSON_checker's
# pass and fail documents among them. Each is evaluated here, by the
# reference Python, and in the engine, and the answers must be the same:
# values exactly (floats to the bit), and for a document refused, the
# exception's class, message, position, line and column.
#
# This is a second opinion on pylib/json, written by other people:
# JsonTest.py holds femm-qt's own probes.
#
# Known and accepted (known() below): this interpreter's dicts do not keep
# insertion order, so dumps() of a dict with several keys (and no
# sort_keys) writes them in another order; the text is then compared by what
# it reads back as.
#
# Usage:  python3 CPythonJsonTest.py [path-to-femm_headless]

import gzip, json, math, os, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose


BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48171

# The same in both interpreters: decode the arguments, make the call, encode
# the answer. ENGINE below is this for the engine, with ujson as the carrier.
COMMON = r'''
def dec(e):
    t = e["t"]
    if t == "none": return None
    if t == "bool": return e["v"]
    if t == "int": return int(e["v"])
    if t == "float": return float.fromhex(e["v"])
    if t == "str": return e["v"]
    if t == "bytes": return bytes.fromhex(e["v"])
    if t == "tuple": return tuple(dec(x) for x in e["v"])
    if t == "list": return [dec(x) for x in e["v"]]
    if t == "dict":
        d = {}
        for k, x in e["v"]:
            d[dec(k)] = dec(x)
        return d
    raise ValueError(t)
def enc(v):
    if v is None: return {"t": "none"}
    if isinstance(v, bool): return {"t": "bool", "v": v}
    if isinstance(v, int): return {"t": "int", "v": str(v)}
    if isinstance(v, float): return {"t": "float", "v": v.hex()}
    if isinstance(v, str): return {"t": "str", "v": v}
    if isinstance(v, bytes): return {"t": "bytes", "v": v.hex()}
    if isinstance(v, tuple): return {"t": "tuple", "v": [enc(x) for x in v]}
    if isinstance(v, list): return {"t": "list", "v": [enc(x) for x in v]}
    if isinstance(v, dict):
        items = [[enc(k), enc(x)] for k, x in v.items()]
        items.sort(key=lambda kv: repr(kv[0]))
        return {"t": "dict", "v": items}
    return {"t": "other", "v": type(v).__name__}
def call(json, p):
    kind, args, kw = p[0], [dec(a) for a in p[1]], {k: dec(v) for k, v in p[2].items()}
    if kind == "loads":
        return json.loads(*args, **kw)
    if kind == "dumps":
        return json.dumps(*args, **kw)
    if kind == "decode":
        return json.JSONDecoder(**kw).decode(*args)
    if kind == "raw_decode":
        return json.JSONDecoder(**kw).raw_decode(*args)
    if kind == "encode":
        return json.JSONEncoder(**kw).encode(*args)
    if kind == "encode_basestring":
        return json.encoder.encode_basestring(*args)
    if kind == "encode_basestring_ascii":
        return json.encoder.encode_basestring_ascii(*args)
    raise ValueError(kind)
def answer(json, p):
    try:
        return {"out": enc(call(json, p))}
    except Exception as e:
        r = {"exc": type(e).__name__}
        mro = getattr(type(e), "__mro__", None)
        if mro:
            r["mro"] = [c.__name__ for c in mro]
        if isinstance(e, json.JSONDecodeError):
            r["jde"] = [e.msg, e.pos, e.lineno, e.colno]
        return r
'''

ENGINE = r'''
import ujson, json
''' + COMMON + r'''
def hexify(o):
    if isinstance(o, dict):
        if o.get("t") == "str":
            return {"t": "str", "x": o["v"].encode("utf-8", "surrogatepass").hex()}
        return {k: hexify(v) for k, v in o.items()}
    if isinstance(o, list):
        return [hexify(v) for v in o]
    return o
out = open(OUTFILE, "w")
for line in open(INFILE, encoding="utf-8"):
    j = ujson.loads(line)
    a = hexify(answer(json, j["p"]))
    a["i"] = j["i"]
    out.write(ujson.dumps(a) + "\n")
out.close()
print("DONE")
'''

ns = {}
exec(COMMON, ns)


def unhexify(o):
    if isinstance(o, dict):
        if o.get("t") == "str" and "x" in o:
            return {"t": "str", "v": bytes.fromhex(o["x"]).decode("utf-8", "surrogatepass")}
        return {k: unhexify(v) for k, v in o.items()}
    if isinstance(o, list):
        return [unhexify(v) for v in o]
    return o


def bits(x):
    i = struct.unpack("<q", struct.pack("<d", x))[0]
    return -(1 << 63) - i if i < 0 else i


def same(a, b):
    if a["t"] != b["t"]:
        return False
    if a["t"] == "float":
        x, y = float.fromhex(a["v"]), float.fromhex(b["v"])
        return (math.isnan(x) and math.isnan(y)) or bits(x) == bits(y)
    if a["t"] in ("tuple", "list"):
        return len(a["v"]) == len(b["v"]) and all(same(x, y) for x, y in zip(a["v"], b["v"]))
    if a["t"] == "dict":
        return len(a["v"]) == len(b["v"]) and all(same(ka, kb) and same(xa, xb)
                                                  for (ka, xa), (kb, xb) in zip(a["v"], b["v"]))
    return a == b


def has_multikey_dict(e):
    if isinstance(e, dict):
        if e.get("t") == "dict" and len(e["v"]) > 1:
            return True
        return any(has_multikey_dict(x) for x in e.values())
    if isinstance(e, list):
        return any(has_multikey_dict(x) for x in e)
    return False


def known(p, ref, got):
    """Why a difference is accepted, or None."""
    kind = p[0]
    if ref.get("exc") == "ValueError" and "out" in got and got["out"]["t"] == "int" \
            and len(got["out"]["v"].lstrip("-")) > 4300:
        return ("an integer of more than 4300 digits: CPython's int() refuses one "
                "(sys.int_info.default_max_str_digits), this interpreter's does not")
    if (kind in ("dumps", "encode") and "out" in ref and "out" in got and ref["out"]["t"] == "str"
            and got["out"]["t"] == "str" and has_multikey_dict(p[1])
            and not (p[2].get("sort_keys", {}).get("v"))):
        try:
            if json.loads(ref["out"]["v"]) == json.loads(got["out"]["v"]):
                return "dict key order (this interpreter's dicts do not keep insertion order)"
        except ValueError:
            pass
    return None


def main():
    rows = [json.loads(l)["p"] for l in gzip.open(os.path.join(HERE, "cpython_json", "calls.jsonl.gz"),
                                                    "rt", encoding="utf-8")]
    refs = [ns["answer"](json, p) for p in rows]
    work = tempfile.mkdtemp(prefix="femm_cpyjson_")
    try:
        inf = os.path.join(work, "in.jsonl")
        outf = os.path.join(work, "out.jsonl")
        with open(inf, "w", encoding="utf-8") as f:
            for i, p in enumerate(rows):
                f.write(json.dumps({"i": i, "p": p}, ensure_ascii=True) + "\n")
        sp = os.path.join(work, "s.py")
        with open(sp, "w") as f:
            f.write("INFILE = %r\nOUTFILE = %r\n" % (inf.replace("\\", "/"), outf.replace("\\", "/")) + ENGINE)
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=1800)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
            sys.exit(1)
        got = {}
        for line in open(outf, encoding="utf-8", errors="replace"):
            o = unhexify(json.loads(line))
            got[o["i"]] = o
    finally:
        shutil.rmtree(work, ignore_errors=True)
    fails, kn = [], {}
    for i, (p, ref) in enumerate(zip(rows, refs)):
        g = got.get(i, {"exc": "LOST"})
        if "exc" in ref:
            ok = "exc" in g and (g["exc"] == ref["exc"] or g["exc"] in ref.get("mro", ())) \
                and g.get("jde") == ref.get("jde")
        else:
            ok = "exc" not in g and same(ref["out"], g["out"])
        if ok:
            continue
        why = known(p, ref, g)
        if why:
            kn[why] = kn.get(why, 0) + 1
            continue
        fails.append("%s: CPython %s, the engine %s" % (
            json.dumps(p, ensure_ascii=True)[:150],
            json.dumps(ref.get("out", [ref.get("exc"), ref.get("jde")]), ensure_ascii=True)[:160],
            json.dumps(g.get("out", [g.get("exc"), g.get("jde")]), ensure_ascii=True)[:160]))
    if fails:
        print("CPythonJson FAIL: %d of %d calls" % (len(fails), len(rows)))
        for f in fails[:40]:
            print("  " + f)
        sys.exit(1)
    print("CPythonJson OK: %d calls from CPython's test_json (JSON_checker's documents among them) answer "
          "as CPython's -- values, and for a refused document the message, position, line and column; "
          "%d known: %s" % (len(rows), sum(kn.values()),
                            "; ".join("%d %s" % (n, w) for w, n in kn.items()) or "none"))


if __name__ == "__main__":
    main()
