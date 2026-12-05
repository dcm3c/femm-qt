# The probes behind testing/JsonTest.py: json.dumps and json.loads over a few
# hundred inputs and option sets, including the documents json must refuse,
# where the message and the position are compared too.
#
# Run under CPython 3.15 it writes the expected answers (json_expected.txt);
# run in the engine, JsonTest.py compares. A dict's order is not compared --
# this interpreter's dicts do not keep insertion order -- so a decoded value
# is shown with its keys sorted, and dumps() of a dict with more than one key
# is either sorted or read back.
import json


def canon(v):
    """repr, with every dict's items in key order."""
    if isinstance(v, dict):
        items = sorted(v.items(), key=lambda kv: repr(kv[0]))
        return "{" + ", ".join("%s: %s" % (canon(k), canon(x)) for k, x in items) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(canon(x) for x in v) + "]"
    if isinstance(v, tuple):
        return "(" + ", ".join(canon(x) for x in v) + ("," if len(v) == 1 else "") + ")"
    if isinstance(v, float) and v != v:
        return "nan"
    return repr(v)


def show(fn):
    try:
        return canon(fn())
    except json.JSONDecodeError as e:
        return "JSONDecodeError %r msg=%r pos=%d line=%d col=%d" % (str(e), e.msg, e.pos, e.lineno, e.colno)
    except RuntimeError as e:
        # too deep: CPython says RecursionError, MicroPython RuntimeError (its base)
        return "RAISES RuntimeError (recursion)"
    except BaseException as e:
        msg = str(e)
        if isinstance(e, TypeError) and ("unexpected keyword" in msg or
                                         ("JSON" not in msg and "keys must" not in msg)):
            msg = ""       # an interpreter's own TypeError wording is not json's contract
        return "RAISES %s %s" % (type(e).__name__, msg)


OUT = []


def P(label, fn):
    OUT.append("%s => %s" % (label, show(fn)))


class Pt:
    def __init__(self, x):
        self.x = x


class Enc(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Pt):
            return {"x": o.x}
        if isinstance(o, set):
            return sorted(o)
        return json.JSONEncoder.default(self, o)


class Dec(json.JSONDecoder):
    pass


# ---- loads: documents that are JSON ----------------------------------------
GOOD = ['0', '-0', '1', '-1', '12345678901234567890123', '1.5', '-1.5', '1e3', '1E3', '1e+3',
        '1e-3', '1.5e300', '1e400', '-1e400', '1e-400', '0.1', '2.2250738585072014e-308',
        '123.456e-2', '0e0', '-0.0', '"', '""', '"a"', '"\\u00c4"', '"\\u00e4\\u20ac"',
        '"\\ud83d\\ude00"', '"\\ud83d"', '"\\ude00"', '"\\ud83d x"', '"\\ud83dx"',
        '"\\ud83d\\u0041"', '"\\"\\\\\\/\\b\\f\\n\\r\\t"', '"\u00c4\u20ac\U0001F600"',
        '"a\\u0000b"', '"\\u0041\\u0042"', '"\\uABCD"', '"\\uabcd"', 'null', 'true', 'false',
        '[]', '{}', '[1]', '[1, 2, 3]', '[[], [[]], {}]', '{"a": 1}', '{"a": {"b": [1, {"c": null}]}}',
        '{"": 0}', '{"a": 1, "a": 2}', ' \t\n\r[ 1 , 2 ] \t\n\r', '[1,2]', '{"a":1,"b":2}',
        'NaN', 'Infinity', '-Infinity', '[NaN, Infinity, -Infinity]', '"\\/"',
        '[true, false, null]', '[-0, 0.0, -0.0]', '"' + "x" * 300 + '"',
        '[' + ",".join(str(i) for i in range(100)) + ']', '{"k\\u00e9y": "v"}',
        '"\x7f"', '"\u2028\u2029"', '[1.0, 10.0, 1.25]', '9007199254740993', '1.7976931348623157e308']
for doc in GOOD:
    P("loads(%r)" % doc, lambda doc=doc: json.loads(doc))

# ---- loads: documents that are not JSON -------------------------------------
BAD = ['', ' ', '[', ']', '{', '}', '[1', '[1,', '[1,]', '[,1]', '[1 2]', '[1,,2]', '{"a"', '{"a":',
       '{"a":1', '{"a":1,', '{"a":1,}', '{"a" 1}', '{a:1}', "{'a':1}", '{1:1}', '{"a":1 "b":2}',
       '{,}', '{"a":1,,}', '"abc', '"\\', '"\\x"', '"\\u12"', '"\\u12G4"', '"\\uX123"',
       '"\\u 123"', '"a\nb"', '"a\tb"', '"a\x00b"', '"a\x1fb"', '01', '00', '-', '-a', '+1',
       '.5', '1.', '1.e3', '1e', '1e+', '1E-', '0x10', '1 2', '[1] x', 'nul', 'tru', 'True',
       'None', 'nan', 'inf', '-nan', 'infinity', '-Inf', '"a" "b"', '[1]]', '{}}', '\ufeff[1]',
       '[1,\n2,\n]', '[\n1\n,\n]', '{\n"a"\n:\n1\n,\n}', '\n\n  x', '[1, 2\n, 3 x]',
       '[' * 5, '[\u00c4]', '"\\u0041\\', '"\\ud83d\\', '"\\ud83d\\u12"', '{"a":1}garbage',
       '[1,2,3,]', '{"a": [1,]}', '\x00', '[\x00]', '/* c */ 1', '1 // c']
for doc in BAD:
    P("loads(%r)" % doc, lambda doc=doc: json.loads(doc))

# ---- loads: options, types and other inputs ---------------------------------
P("loads bytes", lambda: json.loads(b'{"a": [1]}'))
P("loads bytearray", lambda: json.loads(bytearray(b'[1]')))
P("loads utf-8 bytes", lambda: json.loads('["\u00c4"]'.encode("utf-8")))
P("loads utf-8-sig bytes", lambda: json.loads(b'\xef\xbb\xbf[1]'))
# The bytes are written out (they are CPython's str.encode of the text): the engine's
# str.encode knows utf-8, ascii, latin-1 and cp1252 only, and before patch 25
# it ignored the codec and gave UTF-8 -- so these probes read UTF-8 and passed.
P("loads utf-16-le bytes", lambda: json.loads(b'[\x00"\x00\xc4\x00"\x00]\x00'))
P("loads utf-16-be bytes", lambda: json.loads(b'\x00[\x00"\x00\xc4\x00"\x00]'))
P("loads utf-16 bytes", lambda: json.loads(b'\xff\xfe[\x00"\x00\xc4\x00"\x00]\x00'))
P("loads utf-32-le bytes", lambda: json.loads(b'[\x00\x00\x001\x00\x00\x00]\x00\x00\x00'))
P("loads utf-32 bytes", lambda: json.loads(b'\xff\xfe\x00\x00[\x00\x00\x00"\x00\x00\x00\x00\xf6\x01\x00"\x00\x00\x00]\x00\x00\x00'))
P("loads utf-16 astral", lambda: json.loads(b'[\x00"\x00=\xd8\x00\xde"\x00]\x00'))
P("loads int", lambda: json.loads(3))
P("loads None", lambda: json.loads(None))
P("loads list", lambda: json.loads([1]))
P("loads object_hook", lambda: json.loads('{"a": {"b": 1}}', object_hook=lambda d: sorted(d.items())))
P("loads object_pairs_hook", lambda: json.loads('{"b": 1, "a": 2, "c": {"z": 0, "y": 1}}', object_pairs_hook=list))
P("loads both hooks", lambda: json.loads('{"b": 1}', object_hook=dict, object_pairs_hook=tuple))
P("loads parse_float", lambda: json.loads('[1.5, 2, 1e3]', parse_float=str))
P("loads parse_int", lambda: json.loads('[1.5, 2, -0]', parse_int=str))
P("loads parse_constant", lambda: json.loads('[NaN, Infinity, -Infinity]', parse_constant=str))
P("loads strict=False", lambda: json.loads('"a\nb\tc"', strict=False))
P("loads cls", lambda: json.loads('[1]', cls=Dec))
P("loads unknown kw", lambda: json.loads('[1]', nope=1))
P("JSONDecoder().decode", lambda: json.JSONDecoder().decode(' [1] '))
P("raw_decode", lambda: json.JSONDecoder().raw_decode('[1] trailing'))
P("raw_decode idx", lambda: json.JSONDecoder().raw_decode('xx{"a": 1} yy', 2))
P("raw_decode leading space", lambda: json.JSONDecoder().raw_decode(' [1]'))
P("raw_decode past end", lambda: json.JSONDecoder().raw_decode('[1]', 5))
P("JSONDecodeError is ValueError", lambda: issubclass(json.JSONDecodeError, ValueError))
P("decoder module", lambda: json.decoder.JSONDecodeError is json.JSONDecodeError)
P("encoder module", lambda: json.encoder.JSONEncoder is json.JSONEncoder)
P("detect_encoding", lambda: [json.detect_encoding(b) for b in
                              (b"[1]", b"\xef\xbb\xbf[", b"[\x00", b"\x00[", b"[\x00\x00\x00",
                               b"\x00\x00\x00[", b"\xff\xfe[\x00", b"\xfe\xff\x00[", b"1",
                               b"\xff\xfe\x00\x00")])

# ---- dumps -------------------------------------------------------------------
VALS = [None, True, False, 0, -0, 1, -1, 12345678901234567890123, 1.0, -1.5, 0.1, 1e22, 1e-7,
        1.5e300, -0.0, 1e16, 123456.789, 2.0 ** 60, float("nan"), float("inf"), -float("inf"),
        "", "a", "\u00c4", "\u20ac", "\U0001F600", "a\"b\\c/d", "\n\r\t\b\f", "\x00\x01\x1f\x7f",
        "\u2028\u2029", "\ud83d" if False else "z", [], [1], [1, [2, [3]]], (), (1, 2), {}, {"a": 1},
        {"a": [1, {"b": None}]}, [{}, [], ""], {"a": {}}, {"a": []}, ["x" * 50], {"\u00e9": "\u00e9"}]
OPTS = [{}, {"ensure_ascii": False}, {"indent": 2}, {"indent": 0}, {"indent": "\t"},
        {"indent": -1}, {"separators": (",", ":")}, {"indent": 2, "separators": (",", " = ")},
        {"allow_nan": False}, {"sort_keys": True}]
for i, v in enumerate(VALS):
    for o in OPTS:
        P("dumps(VALS[%d], %r)" % (i, sorted(o.items())), lambda v=v, o=o: json.dumps(v, **o))

D = {"b": 1, "a": [1, 2, {"d": 4, "c": 3}], "c": {"y": None, "x": True}}
for o in ({}, {"indent": 2}, {"indent": 4, "separators": (", ", ": ")}, {"separators": (",", ":")}):
    P("dumps(D, sort_keys, %r)" % sorted(o.items()), lambda o=o: json.dumps(D, sort_keys=True, **o))
    P("dumps(D, %r) read back" % sorted(o.items()), lambda o=o: json.loads(json.dumps(D, **o)) == D)
P("dumps int keys", lambda: json.dumps({1: "a", -2: "b", 30: "c"}, sort_keys=True))
P("dumps float key", lambda: json.dumps({2.5: "a"}))
P("dumps 1.0 key", lambda: json.dumps({1.0: "a"}))
P("dumps bool key", lambda: json.dumps({True: "a"}))
P("dumps None key", lambda: json.dumps({None: "a"}))
P("dumps nan key", lambda: json.dumps({float("nan"): 1}))
P("dumps inf key allow_nan=False", lambda: json.dumps({float("inf"): 1}, allow_nan=False))
P("dumps tuple key", lambda: json.dumps({(1, 2): 3}))
P("dumps tuple key skipkeys", lambda: json.dumps({(1, 2): 3}, skipkeys=True))
P("dumps bytes key", lambda: json.dumps({b"a": 1}))
P("dumps sort mixed keys", lambda: json.dumps({1: "a", "b": 2}, sort_keys=True))
P("dumps set", lambda: json.dumps({1, 2}))
P("dumps bytes", lambda: json.dumps(b"x"))
P("dumps bytearray", lambda: json.dumps(bytearray(b"x")))
P("dumps complex", lambda: json.dumps(1j))
P("dumps object", lambda: json.dumps(Pt(1)))
P("dumps nested unserializable", lambda: json.dumps({"a": [1, 1j]}))
P("dumps default", lambda: json.dumps({"a": Pt(3)}, default=lambda o: o.x))
P("dumps default returning unserializable", lambda: json.dumps(Pt(3), default=lambda o: o))
P("dumps default str", lambda: json.dumps([1j, Pt(1)], default=str)[:6])
P("dumps cls", lambda: json.dumps([Pt(2), {3, 1}], cls=Enc))
P("dumps cls sort", lambda: json.dumps({"b": Pt(1), "a": 2}, cls=Enc, sort_keys=True))
P("dumps allow_nan=False nan", lambda: json.dumps(float("nan"), allow_nan=False))
P("dumps allow_nan=False -inf", lambda: json.dumps([-float("inf")], allow_nan=False))
P("dumps unknown kw", lambda: json.dumps(1, nope=1))
P("dumps generator", lambda: json.dumps(x for x in [1]))
P("dumps range", lambda: json.dumps(range(3)))
lst = [1]
lst.append(lst)
P("dumps circular list", lambda: json.dumps(lst))
dct = {}
dct["self"] = dct
P("dumps circular dict", lambda: json.dumps(dct))
P("dumps circular unchecked", lambda: type(json.dumps(lst, check_circular=False)).__name__)
shared = [1]
P("dumps shared (not circular)", lambda: json.dumps([shared, shared]))
P("dumps subclass int", lambda: json.dumps(type("I", (int,), {"__repr__": lambda s: "X"})(5)))
P("dumps subclass list", lambda: json.dumps(type("L", (list,), {})([1, 2])))
P("dumps subclass dict", lambda: json.dumps(type("D", (dict,), {})(a=1)))
P("JSONEncoder().encode", lambda: json.JSONEncoder().encode({"a": [1]}))
P("JSONEncoder(indent=1).encode", lambda: json.JSONEncoder(indent=1).encode([1, [2]]))
P("JSONEncoder().iterencode", lambda: "".join(json.JSONEncoder().iterencode([1, "a"])))
P("JSONEncoder().default", lambda: json.JSONEncoder().default(1j))
P("JSONEncoder separators attr", lambda: (json.JSONEncoder().item_separator, json.JSONEncoder().key_separator,
                                          json.JSONEncoder(indent=2).item_separator))
P("dumps string top", lambda: json.dumps("\u00c4\n"))
P("dumps string top no ascii", lambda: json.dumps("\u00c4\n", ensure_ascii=False))

# ---- round trips -------------------------------------------------------------
for i, v in enumerate(VALS):
    if isinstance(v, float) and v != v:
        continue
    P("roundtrip VALS[%d]" % i, lambda v=v: json.loads(json.dumps(v)) == (list(v) if isinstance(v, tuple) else v))

if __name__ == "__main__":
    import sys
    text = "\n".join(OUT) + "\n"
    if len(sys.argv) > 1:
        f = open(sys.argv[1], "wb")
        f.write(text.encode("utf-8"))
        f.close()
    else:
        sys.stdout.write(text)
