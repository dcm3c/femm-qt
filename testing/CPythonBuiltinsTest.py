# CPythonBuiltinsTest.py -- the builtins, %-formatting, format specs and
# float() answer the cases CPython's own tests put to them as CPython does
# (CPython; drives femm_headless).
#
# testing/cpython_builtins/calls.jsonl.gz holds the cases CPython 3.15's
# test_builtin, test_float, test_format and test_strtod make (recorded by
# record_calls.py there): calls of abs, divmod, pow, round, sum, min, max,
# sorted, format, hex, oct, bin, chr, ord, ascii and repr; %-formatting;
# float() of text -- every one CPython raises on and up to 2000 others of
# each kind, 13,156 in all. Each is evaluated here, by the reference Python,
# and in the engine, and the answers -- value, type, or exception class (a
# subclass of CPython's counts) -- must be the same, floats to the bit.
#
# Written 29 Nov 2026 with MicroPython patch 22, which the first replay
# prompted: round() through dtoa (round(0.005, 2) was 0.0), sum()'s
# compensated summation, 3-argument pow, format() and ascii(), %e/%f/%g as
# CPython's format_float_short, the format spec's grouping and omitted type,
# float() syntax, exact int / int, %a and !a, repr of printable non-ASCII;
# then, the same day, widths and precisions in characters, any fill
# character, CPython's %-key and width errors, and float and complex **
# raising OverflowError.
#
# EXPRS below adds 90 hand-written expressions for those later fixes, which
# the recorded tests barely reach (non-ASCII padding, json surrogate pairs,
# an untyped complex, powers that overflow), evaluated in both the same way.
#
# Known and left (known() below): strings holding lone surrogates, 6 cases --
# MicroPython's strings are UTF-8 and cannot hold one.
#
# Usage:  python3 CPythonBuiltinsTest.py [path-to-femm_headless]

import builtins, gzip, json, math, os, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48169


def dec(e):
    t = e["t"]
    if t == "none": return None
    if t == "bool": return e["v"]
    if t == "int": return int(e["v"])
    if t == "float": return float.fromhex(e["v"])
    if t == "complex": return complex(float.fromhex(e["v"][0]), float.fromhex(e["v"][1]))
    if t == "str": return e["v"]
    if t == "bytes": return bytes.fromhex(e["v"])
    if t == "tuple": return tuple(dec(x) for x in e["v"])
    if t == "list": return [dec(x) for x in e["v"]]
    if t == "dict": return {k: dec(x) for k, x in e["v"].items()}
    raise ValueError(t)


def enc(v):
    if v is None: return {"t": "none"}
    if isinstance(v, bool): return {"t": "bool", "v": v}
    if isinstance(v, int): return {"t": "int", "v": str(v)}
    if isinstance(v, float): return {"t": "float", "v": v.hex()}
    if isinstance(v, complex): return {"t": "complex", "v": [v.real.hex(), v.imag.hex()]}
    if isinstance(v, str): return {"t": "str", "v": v}
    if isinstance(v, bytes): return {"t": "bytes", "v": v.hex()}
    if isinstance(v, tuple): return {"t": "tuple", "v": [enc(x) for x in v]}
    if isinstance(v, list): return {"t": "list", "v": [enc(x) for x in v]}
    return {"t": "other", "v": type(v).__name__}


def evaluate(kind, p):
    # the same in both interpreters (ENGINE below is this, for MicroPython)
    try:
        if kind == "call":
            r = getattr(builtins, p[0])(*[dec(a) for a in p[1]], **{k: dec(v) for k, v in p[2].items()})
        elif kind == "mod":
            r = p[0] % dec(p[1])
        elif kind == "expr":
            r = eval(p, {"json": json})
        else:
            r = float(p[0])
        return {"out": enc(r)}
    except Exception as e:
        return {"exc": type(e).__name__, "mro": [c.__name__ for c in type(e).__mro__]}


ENGINE = r'''
import json, builtins
def dec(e):
    t = e["t"]
    if t == "none": return None
    if t == "bool": return e["v"]
    if t == "int": return int(e["v"])
    if t == "float": return float.fromhex(e["v"])
    if t == "complex": return complex(float.fromhex(e["v"][0]), float.fromhex(e["v"][1]))
    if t == "str": return e["v"]
    if t == "bytes": return bytes.fromhex(e["v"])
    if t == "tuple": return tuple(dec(x) for x in e["v"])
    if t == "list": return [dec(x) for x in e["v"]]
    if t == "dict": return {k: dec(x) for k, x in e["v"].items()}
    raise ValueError(t)
def enc(v):
    if v is None: return {"t": "none"}
    if isinstance(v, bool): return {"t": "bool", "v": v}
    if isinstance(v, int): return {"t": "int", "v": str(v)}
    if isinstance(v, float): return {"t": "float", "v": v.hex()}
    if isinstance(v, complex): return {"t": "complex", "v": [v.real.hex(), v.imag.hex()]}
    if isinstance(v, str): return {"t": "str", "v": v}
    if isinstance(v, bytes): return {"t": "bytes", "v": v.hex()}
    if isinstance(v, tuple): return {"t": "tuple", "v": [enc(x) for x in v]}
    if isinstance(v, list): return {"t": "list", "v": [enc(x) for x in v]}
    return {"t": "other", "v": type(v).__name__}
out = open(OUTFILE, "w")
for line in open(INFILE, encoding="utf-8"):
    j = json.loads(line)
    k, p = j["kind"], j["p"]
    try:
        if k == "call":
            r = getattr(builtins, p[0])(*[dec(a) for a in p[1]], **{a: dec(b) for a, b in p[2].items()})
        elif k == "mod":
            r = p[0] % dec(p[1])
        elif k == "expr":
            r = eval(p, {"json": json})
        else:
            r = float(p[0])
        out.write(json.dumps({"i": j["i"], "out": enc(r)}) + "\n")
    except Exception as e:
        out.write(json.dumps({"i": j["i"], "exc": type(e).__name__}) + "\n")
out.close()
print("DONE")
'''


def has_surrogate(obj):
    s = json.dumps(obj, ensure_ascii=False)
    return any(0xD800 <= ord(c) <= 0xDFFF for c in s)


def _pow_operands(kind, p):
    """(x, y) when the case is x ** y or pow(x, y) of two floats, else None."""
    try:
        if kind == "call" and p[0] == "pow" and len(p[1]) == 2 and not p[2]:
            x, y = dec(p[1][0]), dec(p[1][1])
        elif kind == "expr" and p.count("**") == 1:
            a, b = p.split("**")
            x, y = eval(a, {}), eval(b, {})
        else:
            return None
    except Exception:
        return None
    if type(x) is float and type(y) is float and math.isfinite(x) and math.isfinite(y) and x != 0:
        return x, y
    return None


def _cr_pow(x, y):
    """x ** y for x > 0, correctly rounded (decimal, 80 digits)."""
    from decimal import Decimal, localcontext
    with localcontext() as c:
        c.prec = 80
        return float(Decimal(x) ** Decimal(y))


def _pow_with_correct_libm(x, y):
    """What CPython's own float/complex pow computes when the C library's
    pow is correctly rounded: float_pow, or for a negative base and a
    fractional exponent complex c_pow (|a|**b.real, then cos and sin of
    atan2 * b.real)."""
    if x > 0:
        return {"t": "float", "v": _cr_pow(x, y).hex()}
    if y == int(y):
        return None
    ln = _cr_pow(abs(x), y)
    phase = math.atan2(0.0, x) * y
    return {"t": "complex", "v": [(ln * math.cos(phase)).hex(), (ln * math.sin(phase)).hex()]}


def known(kind, p, ref, got):
    # the reason, if this case is a known and accepted difference
    if has_surrogate(p) or has_surrogate(ref.get("out")):
        return "a lone surrogate: MicroPython's strings are UTF-8 and cannot hold one"
    # The engine's pow is musl's on every platform (nearly always correctly rounded: 0.54 ulp at worst); the
    # reference Python's is the platform's (FreeBSD's is 1 ulp off at
    # 2.0 ** 1023.5). Accepted only where CPython's own algorithm, given a
    # correctly rounded pow, produces the engine's answer exactly.
    xy = _pow_operands(kind, p)
    if xy and "out" in ref and "out" in got:
        try:
            want = _pow_with_correct_libm(*xy)
        except (OverflowError, ValueError, ArithmeticError):
            want = None
        if want and same(want, got["out"]):
            return "pow: the platform C library's pow is not correctly rounded; here the engine's (musl) is"
    return None


def bits(x):
    i = struct.unpack("<q", struct.pack("<d", x))[0]
    return -(1 << 63) - i if i < 0 else i


def same(a, b):
    # floats to the bit (a zero's sign, nan and inf included)
    if a["t"] != b["t"]:
        return False
    if a["t"] == "float":
        x, y = float.fromhex(a["v"]), float.fromhex(b["v"])
        return (math.isnan(x) and math.isnan(y)) or bits(x) == bits(y)
    if a["t"] == "complex":
        return all(same({"t": "float", "v": a["v"][k]}, {"t": "float", "v": b["v"][k]}) for k in (0, 1))
    if a["t"] in ("tuple", "list"):
        return len(a["v"]) == len(b["v"]) and all(same(x, y) for x, y in zip(a["v"], b["v"]))
    return a == b


# Cases of patch 22's later fixes that the recorded tests barely reach,
# written by hand; each is evaluated in both interpreters as it stands.
EXPRS = [
    # widths and precisions count characters in a str
    "format('\u00e9', '>3')", "'{:^6}'.format('\u00e9\u00e9')", "'%4s|' % '\u00e9'",
    "'%-4s|' % '\u00e9'", "'%.1s|' % '\u00e9\u00e8'", "'{:.1}|'.format('\u00e9\u00e8')",
    "'%3c|' % '\u00e9'", "'%5r|' % '\u00e9'", "'%5a|' % '\u00e9'", "'{:>4c}'.format(0x20ac)",
    "'{:c}'.format(0x1f600)", "'{:c}'.format(0x110000)", "'%-6s|' % 'M\u00fcller'",
    "'{:<8}|'.format('\U0001f600x')", "b'%3s' % b'\\xc3\\xa9'",
    # repr of printable and unprintable non-ASCII
    "repr('M\u00fcller \u03b1 \U0001f600')", "repr('\x85\u00a0\u200b\u2028')", "ascii('\u00e9')",
    "'{!a}'.format('\u00e9')", "'{!r:>8}'.format('\u00e9')",
    # '*' widths and precisions, and huge ones
    "'%*d|' % (-5, 1)", "'%.*f|' % (-3, 1.5)", "'%-*d|' % (5, 1)", "'%*.*f|' % (8, 2, 3.14159)",
    "'%99999999999999999999d' % 1", "'%.99999999999999999999f' % 1.5", "'%*d' % (2**40, 1)",
    "'%9223372036854775807d' % 1", "'%*d' % (2**63, 1)", "'%.*f' % (2**40, 1.5)",
    "'{:99999999999999999999}'.format(1)", "'{99999999999999999999}'.format(1)",
    "'{:9223372036854775807}'.format(1)", "format(1.5, '.3000000000f')",
    # %-keys
    "'%((x))s' % {'(x)': 2}", "'%((x)r' % {'x': 1}", "'%(x)r %r' % {'x': 1}", "'%r %(x)r' % {'x': 1}",
    "'%(x)*d' % {'x': 1}", "'%(x).*f' % {'x': 1}", "'%(x)s %(y)s %%' % {'x': 1, 'y': 2}",
    # any fill character
    "format(1, '\u2605^5')", "format(-12, '\u2605=8')", "format(1234.5, '\u00b7>12,.1f')",
    "format('ab', '\U0001f600<5')", "format(3+4j, '\u2605^12')", "'{:\u2605>{}}'.format('x', 4)",
    "'{:\u00e9<3}{:\u2605>3}'.format(1, 2)", "'{:{}^7}'.format('x', '\u00e9')",
    # a complex with no type is str()'s layout
    "format(3+4j, '')", "format(3+4j, '^12')", "format(-0.0-2.5j, '12')", "format(1e20j, '<12')",
    "format(3+4j, '.3')", "format(3+4j, '+')", "format(1e20j, '+^14')", "format(12345.5+1j, ',')",
    "format(3+4j, '+g')", "format(3+4j, ' .2f')", "format(3+4j, '0>12')", "format(3+4j, '=12')",
    "format(3+4j, '%')", "format(complex(1, float('nan')), '')", "format(complex(-0.0, 1), '')",
    "'{}'.format(3+4j)", "'{:10}|'.format(1j)",
    # powers that overflow
    "10.0 ** 400", "(-10.0) ** 401.0", "10.0 ** -400.0", "0.5 ** -2000.0", "2.0 ** 1023.5",
    "pow(10.0, 400)", "1e200j ** 2", "(1e300+0j) ** 2.0", "(2+0j) ** 2000", "complex(float('inf'), 0) ** 2",
    "(1e-300+1e-300j) ** -2", "(1e-160+0j) ** -2", "(1e-170+0j) ** -2", "0j ** -1", "0j ** 1j",
    "(1+0j) ** float('inf')", "float('inf') ** 2.0", "(1e308+0j) ** 1",
    # json: surrogate pairs and bad escapes
    "json.loads('\"\\ud83d\\ude00\"')", "json.loads(json.dumps('a\U0001f600b'))",
    "json.loads('\"\\ud83d x\"') == '\\ud83d x'", "json.loads('\"\\u00e9\\u20ac\"')",
    "json.loads('\"\\uZZZZ\"')", "json.loads('\"\\u12\"')",
]


# Answers taken as given rather than evaluated in the reference CPython. A
# terabyte-wide field is refused at once where the allocation is refused
# (Windows; the engine, everywhere), but macOS overcommits: CPython got its
# 1 TB of address space and filled it with spaces until the system ran out
# of memory and killed it ("Your system has run out of application
# memory"; the row then failed with no output). The engine still evaluates it.
_MEM = {"exc": "MemoryError", "mro": ["MemoryError", "Exception", "BaseException", "object"]}
# All three widths that fit ssize_t and so reach the allocator (GhostBSD, 1 Dec
# 2026). This table is the whole protection: the test sets no memory limit of
# its own. It rests on the engine refusing such a request outright, which was
# checked on Windows, macOS and FreeBSD (MemoryError at once, 11 MB peak) and
# held on Ubuntu.
NO_REFERENCE_RUN = {
    "'%*d' % (2**40, 1)": _MEM,
    "'%9223372036854775807d' % 1": _MEM,
    "'{:9223372036854775807}'.format(1)": _MEM,
}


def main():
    rows = [json.loads(l) for l in gzip.open(os.path.join(HERE, "cpython_builtins", "calls.jsonl.gz"), "rt",
                                             encoding="utf-8")]
    rows += [{"kind": "expr", "p": e} for e in EXPRS]
    refs = [(r["kind"] == "expr" and NO_REFERENCE_RUN.get(r["p"])) or evaluate(r["kind"], r["p"]) for r in rows]
    work = tempfile.mkdtemp(prefix="femm_cpybuiltins_")
    try:
        inf = os.path.join(work, "in.jsonl")
        outf = os.path.join(work, "out.jsonl")
        with open(inf, "w", encoding="utf-8", errors="replace") as f:
            for i, r in enumerate(rows):
                f.write(json.dumps({"i": i, "kind": r["kind"], "p": r["p"]}, ensure_ascii=False) + "\n")
        sp = os.path.join(work, "s.py")
        with open(sp, "w") as f:
            f.write("INFILE = %r\nOUTFILE = %r\n" % (inf.replace("\\", "/"), outf.replace("\\", "/")) + ENGINE)
        p = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=1800)
        if "DONE" not in p.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (p.returncode, p.stdout[-1500:], p.stderr[-800:]))
            sys.exit(1)
        got = {}
        for line in open(outf, encoding="utf-8", errors="replace"):
            o = json.loads(line)
            got[o["i"]] = o
    finally:
        shutil.rmtree(work, ignore_errors=True)
    fails, kn = [], {}
    for i, (r, ref) in enumerate(zip(rows, refs)):
        g = got.get(i, {"exc": "LOST"})
        if "exc" in ref:
            ok = "exc" in g and (g["exc"] == ref["exc"] or g["exc"] in ref["mro"])
        else:
            ok = "exc" not in g and same(ref["out"], g["out"])
        if ok:
            continue
        why = known(r["kind"], r["p"], ref, g)
        if why:
            kn[why] = kn.get(why, 0) + 1
            continue
        fails.append("%s %s: CPython %s, the engine %s" % (r["kind"], json.dumps(r["p"])[:140],
                     json.dumps(ref.get("out", ref.get("exc")))[:90], json.dumps(g.get("out", g.get("exc")))[:90]))
    if fails:
        print("CPythonBuiltins FAIL: %d of %d cases" % (len(fails), len(rows)))
        for f in fails[:30]:
            print("  " + f)
        sys.exit(1)
    print("CPythonBuiltins OK: %d cases from CPython's test_builtin, test_float, test_format and test_strtod, "
          "and %d written here, answer as CPython's (builtins, %%-formatting, format specs, float() of text, "
          "complex text, powers, json escapes); %d known: %s"
          % (len(rows) - sum(kn.values()), len(EXPRS), sum(kn.values()),
             "; ".join("%d %s" % (n, w) for w, n in sorted(kn.items(), key=lambda t: -t[1]))))


if __name__ == "__main__":
    main()
