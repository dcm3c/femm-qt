# CPythonTimeTest.py -- time answers the cases CPython's own test_strptime
# and test_time put to it as CPython does (CPython; drives femm_headless).
#
# testing/cpython_time/calls.jsonl.gz holds the calls CPython 3.15's
# test_strptime and test_time make of time.strptime, strftime, asctime,
# ctime, mktime, gmtime and localtime with plain arguments, recorded by
# record_calls.py there. Each is evaluated here, by the reference Python, and
# in the engine, in the same time zone, and the answers must be the same: a
# struct_time field by field (tm_zone and tm_gmtoff too), text exactly, and
# an exception's class.
#
# This is a second opinion on pylib/time, written by other people: TimeTest.py
# holds femm-qt's own probes.
#
# Left out: a call that reads the clock (localtime() and the like with no
# time given), which the two processes would make at different moments.
# Known and accepted (known() below), on Windows only: where CPython refuses
# a time its C library cannot convert, or answers localtime() for one wrongly
# (before 1970 tm_isdst -1 under the daylight name; far ahead a tm_gmtoff of
# billions of seconds), and the engine, which works the calendar out itself,
# answers as CPython does on Linux.
#
# Usage:  python3 CPythonTimeTest.py [path-to-femm_headless]

import gzip, json, math, os, shutil, struct, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))


def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose


BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48173

COMMON = r'''
def dec(e):
    t = e["t"]
    if t == "none": return None
    if t == "bool": return e["v"]
    if t == "int": return int(e["v"])
    if t == "float": return float.fromhex(e["v"])
    if t == "str": return e["v"]
    if t == "tuple": return tuple(dec(x) for x in e["v"])
    if t == "list": return [dec(x) for x in e["v"]]
    if t == "struct_time":
        return time.struct_time(tuple(dec(x) for x in e["v"]) + (dec(e["zone"]), dec(e["gmtoff"])))
    raise ValueError(t)
def enc(v):
    if v is None: return {"t": "none"}
    if isinstance(v, bool): return {"t": "bool", "v": v}
    if isinstance(v, time.struct_time):
        return {"t": "struct_time", "v": [enc(x) for x in v], "zone": enc(v.tm_zone),
                "gmtoff": enc(v.tm_gmtoff)}
    if isinstance(v, int): return {"t": "int", "v": str(v)}
    if isinstance(v, float): return {"t": "float", "v": v.hex()}
    if isinstance(v, str): return {"t": "str", "v": v}
    if isinstance(v, tuple): return {"t": "tuple", "v": [enc(x) for x in v]}
    if isinstance(v, list): return {"t": "list", "v": [enc(x) for x in v]}
    return {"t": "other", "v": type(v).__name__}
def answer(p):
    kind, args, kw = p[0], [dec(a) for a in p[1]], {k: dec(v) for k, v in p[2].items()}
    try:
        return {"out": enc(getattr(time, kind)(*args, **kw))}
    except Exception as e:
        r = {"exc": type(e).__name__, "msg": str(e)}
        mro = getattr(type(e), "__mro__", None)
        if mro:
            r["mro"] = [c.__name__ for c in mro]
        return r
'''

ENGINE = r'''
import ujson, time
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
    a = hexify(answer(j["p"]))
    a.pop("msg", None)
    out.write(ujson.dumps({"i": j["i"], "a": a}) + "\n")
out.close()
print("DONE")
'''

ns = {"time": time}
exec(COMMON, ns)


def unhexify(o):
    if isinstance(o, dict):
        if o.get("t") == "str" and "x" in o:
            return {"t": "str", "v": bytes.fromhex(o["x"]).decode("utf-8", "surrogatepass")}
        return {k: unhexify(v) for k, v in o.items()}
    if isinstance(o, list):
        return [unhexify(v) for v in o]
    return o


def reads_clock(p):
    kind, args = p[0], p[1]
    if kind in ("localtime", "gmtime", "ctime"):
        return not args or args[0]["t"] == "none"
    if kind == "asctime":
        return not args
    if kind == "strftime":
        return len(args) < 2
    return False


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
    if a["t"] == "struct_time":
        return (len(a["v"]) == len(b["v"]) and all(same(x, y) for x, y in zip(a["v"], b["v"]))
                and same(a["zone"], b["zone"]) and same(a["gmtoff"], b["gmtoff"]))
    return a == b


def known(p, ref, got):
    if sys.platform == "win32" and p[0] == "localtime" and "out" in ref and "out" in got:
        v = ref["out"]["v"]
        gmtoff = ref["out"]["gmtoff"]
        if v[8]["v"] == "-1" or (gmtoff["t"] == "int" and abs(int(gmtoff["v"])) > 86400):
            return ("CPython on Windows: localtime before 1970 answers tm_isdst -1 under the "
                    "daylight zone's name, and far ahead a tm_gmtoff of billions of seconds; the "
                    "engine answers as CPython does on Linux")
    if sys.platform == "win32" and p[0] in ("localtime", "gmtime", "mktime", "ctime", "asctime",
                                            "strftime") \
            and ref.get("exc") in ("OSError", "OverflowError", "ValueError") and "out" in got:
        return ("a time the C library on Windows cannot convert (CPython refuses it there; "
                "the engine answers, as CPython does on Linux)")
    return None


def main():
    rows = [json.loads(l)["p"] for l in gzip.open(os.path.join(HERE, "cpython_time", "calls.jsonl.gz"),
                                                    "rt", encoding="utf-8")]
    skipped = sum(1 for p in rows if reads_clock(p))
    rows = [p for p in rows if not reads_clock(p)]
    refs = [ns["answer"](p) for p in rows]
    work = tempfile.mkdtemp(prefix="femm_cpytime_")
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
            o = json.loads(line)
            got[o["i"]] = unhexify(o["a"])
    finally:
        shutil.rmtree(work, ignore_errors=True)
    fails, kn = [], {}
    for i, (p, ref) in enumerate(zip(rows, refs)):
        g = got.get(i, {"exc": "LOST"})
        if "exc" in ref:
            ok = "exc" in g and (g["exc"] == ref["exc"] or g["exc"] in ref.get("mro", ()))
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
            json.dumps(ref.get("out", [ref.get("exc"), ref.get("msg")]), ensure_ascii=True)[:160],
            json.dumps(g.get("out", g.get("exc")), ensure_ascii=True)[:160]))
    if fails:
        print("CPythonTime FAIL: %d of %d calls" % (len(fails), len(rows)))
        for f in (fails if os.environ.get("ALLFAILS") else fails[:40]):
            print("  " + f)
        sys.exit(1)
    print("CPythonTime OK: %d calls from CPython's test_strptime and test_time answer as CPython's "
          "(strptime, strftime, asctime, ctime, mktime, gmtime, localtime; %d that read the clock left "
          "out); %d known: %s" % (len(rows), skipped, sum(kn.values()),
                                  "; ".join("%d %s" % (n, w) for w, n in kn.items()) or "none"))


if __name__ == "__main__":
    main()
