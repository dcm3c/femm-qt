# The probes behind testing/ReTest.py: what re supports, against CPython's
# answers -- matching on ASCII and non-ASCII text, classes, \w \d \s, the
# escapes, IGNORECASE, DOTALL, VERBOSE and ASCII, "$" before a final newline,
# {m,n}, findall, finditer, split and sub with their empty-match rules, the
# Match and Pattern objects, and escape().
#
# Run under CPython 3.15 it writes the expected answers (re_expected.txt);
# run in the engine, ReTest.py compares. What re refuses (\b, lookaround,
# back-references, named groups, MULTILINE) is not here; ReTest checks that
# it is refused.
import re


def show(fn):
    try:
        v = fn()
        if isinstance(v, re.Match):
            return "Match(span=%r, group=%r, groups=%r)" % (v.span(), v.group(0), v.groups())
        return repr(v)
    except BaseException as e:
        return "RAISES " + ("error" if isinstance(e, re.error) else type(e).__name__)


OUT = []


def P(label, fn):
    OUT.append("%s => %s" % (label, show(fn)))


TEXTS = ["", "abc", "a1 b22 c333", "Hello, World!", "x=1.5e-3, y=-2, z=.5", "a\nb\nc\n",
         "  leading and trailing  ", "tab\tsep\tvalues", "Prüfung der Spule", "20°C und 5 µm",
         "ÄÖÜ äöü ß", "Ω = 50 μΗ", "€ 1.234,56", "naïve café",
         "Москва 2026", "中文 text 日本", "line1\r\nline2\r\n",
         "a.b*c+d?e", "abÄÄcd", "éééx"]

PATTERNS = [r"\w+", r"\W+", r"\d+", r"\D+", r"\s+", r"\S+", r".", r".+", r"..", r"[a-z]+", r"[^a-z]+",
            r"[A-ZÄ-Ü]+", r"[^\s,]+", r"\w", r"[\w.]+", r"[\d.eE+-]+",
            r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", r"Ä+", r"é{2}", r"(\w+)\s(\w+)", r"^\w+",
            r"\w+$", r"\S+$", r"[äöü]", r"[^äöü ]+", r"\t", r"\x41|\x62",
            r"a|Ä|Ω", r"(?:\w|\.)+", r"[0-9]{2,3}", r"\d{1,}", r"\s*,\s*", r"=\s*(\S+)",
            r"[^\n]+", r"(\w)(\w)?", r"\.", r"[.]", r"\n", r"\r?\n", r"[一-鿿]+",
            r"[Ѐ-ӿ]+", r"x*", r"\$|\^", r"[\]\[]"]
# (Not "a??": after an empty match, CPython tries a lazy pattern again at the
# same place for a longer one, and this engine cannot. A known difference.)

for p in PATTERNS:
    for t in TEXTS:
        P("search(%r, %r)" % (p, t), lambda p=p, t=t: re.search(p, t))
        P("findall(%r, %r)" % (p, t), lambda p=p, t=t: re.findall(p, t))

# ---- flags -------------------------------------------------------------------
for p, fl, t in ((r"hello", re.I, "HeLLo world"), (r"[a-c]+", re.I, "xABCabcx"), (r"äö", re.I, "ÄÖ"),
                 (r"[à-ÿ]+", re.I, "ÀÉé"), (r"straße", re.I, "STRAßE"),
                 (r"ω", re.I, "Ω"), (r"[^a]+", re.I, "bAaB"), (r"k", re.I, "K"),
                 (r"a.b", re.S, "a\nb"), (r"a.b", 0, "a\nb"), (r".+", re.S, "x\ny"),
                 (r"a  b # comment", re.X, "ab"), (r"""(\d+) \s* = \s* (\d+)   # pairs""", re.X, "3 = 4"),
                 (r"[ ]x", re.X, " x"), (r"a\ b", re.X, "a b"), (r"\w+", re.A, "äbc"),
                 (r"(?i)abc", 0, "ABC"), (r"(?s)a.b", 0, "a\nb"), (r"(?x) a b ", 0, "ab"),
                 (r"(?a)\w+", 0, "äb"), (r"(?is)a.B", 0, "A\nb"), (r"[\d]+", re.I, "12a")):
    P("search(%r, %r, %d)" % (p, t, fl), lambda p=p, t=t, fl=fl: re.search(p, t, fl))
    P("findall(%r, %r, %d)" % (p, t, fl), lambda p=p, t=t, fl=fl: re.findall(p, t, fl))

# ---- $ and a final newline -----------------------------------------------------
for p, t in ((r"b$", "ab\n"), (r"b$", "ab"), (r"b$", "ab\n\n"), (r"(\d+)$", "x 42\n"),
             (r"^\s*(\S+)\s*$", "  value  \n"), (r"\n$", "a\n"), (r"$", "a\n"), (r"a$", "a\nb")):
    P("search(%r, %r)" % (p, t), lambda p=p, t=t: re.search(p, t))
    P("findall(%r, %r)" % (p, t), lambda p=p, t=t: re.findall(p, t))
    P("match(%r, %r)" % (p, t), lambda p=p, t=t: re.match(p, t))

# ---- match, fullmatch, positions ---------------------------------------------------
for p, t in ((r"\d+", "12ab"), (r"\d+", "ab12"), (r"\w+", "äöü!"), (r".", "é"),
             (r"a+", "aaa"), (r"a+", "aaab"), (r"(a)(b)?", "a")):
    P("match(%r, %r)" % (p, t), lambda p=p, t=t: re.match(p, t))
    P("fullmatch(%r, %r)" % (p, t), lambda p=p, t=t: re.fullmatch(p, t))
rx = re.compile(r"\w+")
T = "äö üß xy"
P("Pattern.search pos", lambda: rx.search(T, 2))
P("Pattern.search pos endpos", lambda: rx.search(T, 3, 5))
P("Pattern.match pos", lambda: rx.match(T, 3))
P("Pattern.fullmatch pos endpos", lambda: rx.fullmatch(T, 3, 5))
P("Pattern.findall pos", lambda: rx.findall(T, 1))
P("spans on non-ASCII", lambda: [m.span() for m in rx.finditer(T)])
P("start end", lambda: (lambda m: (m.start(), m.end(), m.start(0), m.end(0)))(rx.search(T, 3)))

# ---- the Match object -----------------------------------------------------------
m = re.search(r"(\w+)=(\d+)(x)?", "key äb=12;")
P("group()", lambda: m.group())
P("group(1, 2)", lambda: m.group(1, 2))
P("group(0, 3)", lambda: m.group(0, 3))
P("m[2]", lambda: m[2])
P("groups()", lambda: m.groups())
P("groups('-')", lambda: m.groups("-"))
P("groupdict()", lambda: m.groupdict())
P("span(1)", lambda: m.span(1))
P("span(3)", lambda: m.span(3))
P("lastindex", lambda: m.lastindex)
P("lastgroup", lambda: m.lastgroup)
P("string pos endpos", lambda: (m.string, m.pos, m.endpos))
P("re", lambda: m.re.pattern)
P("expand", lambda: m.expand(r"<\2|\1|\g<0>>\n"))
P("group(4)", lambda: m.group(4))
P("group(-1)", lambda: m.group(-1))
P("bool", lambda: bool(m))
P("repr", lambda: repr(re.match("ab", "abc")))
P("lastindex nested", lambda: re.match(r"((a)b)", "ab").lastindex)

# ---- the Pattern object ----------------------------------------------------------
p = re.compile(r"(\d+)-(\d+)", re.I)
P("pattern", lambda: p.pattern)
P("groups", lambda: p.groups)
P("groupindex", lambda: dict(p.groupindex))
P("repr", lambda: repr(re.compile(r"\d+")))
P("repr flags", lambda: repr(re.compile(r"a", re.I | re.S)))
P("compile(compiled)", lambda: re.compile(p) is p)
P("compile(compiled, flags)", lambda: re.compile(p, re.I))
P("flags I", lambda: int(re.compile("a", re.I).flags & re.I))

# ---- split, sub, subn ----------------------------------------------------------------
for args in ((r",", "a,b,,c"), (r",\s*", "a, b,c"), (r"(,)", "a,b"), (r"\s+", "  a b  "),
             (r"x*", "axbc"), (r"", "abc"), (r"(\s)|(,)", "a b,c"), (r"\W+", "Prüfung, der Spule!"),
             (r"ß", "Straße groß"), (r"(?:)", "ab")):
    P("split%r" % (args,), lambda args=args: re.split(*args))
P("split maxsplit", lambda: re.split(r",", "a,b,c,d", maxsplit=2))
P("split positional maxsplit", lambda: re.split(r",", "a,b,c,d", 1))
for args in ((r"\d+", "#", "a1b22c"), (r"(\w+)=(\d+)", r"\2=\1", "x=1 y=2"), (r"x*", "-", "abxd"),
             (r"a", r"\n", "bab"), (r"(\w+)", r"\g<1>!", "hi there"), (r"(\w+)", r"[\g<0>]", "äö ü"),
             (r"\s+", " ", "a  \t b\n c"), (r"(a)|b", r"<\1>", "ab"), (r"", "-", "ab"),
             (r"ä", "ae", "Käse und Bär"), (r"(\d)", r"\\\1", "a1")):
    P("sub%r" % (args,), lambda args=args: re.sub(*args))
    P("subn%r" % (args,), lambda args=args: re.subn(*args))
P("sub count", lambda: re.sub(r"a", "b", "aaa", count=2))
P("sub function", lambda: re.sub(r"\d+", lambda m: str(int(m.group(0)) * 2), "a1b22"))
P("sub function non-ASCII", lambda: re.sub(r"\w+", lambda m: str(len(m.group(0))), "abc déf äö"))
P("sub bad group", lambda: re.sub(r"(a)", r"\2", "a"))
P("sub bad escape", lambda: re.sub(r"a", r"\q", "a"))
P("subn count", lambda: re.subn(r"a", "b", "aaa", 2))

# ---- finditer and findall shapes ------------------------------------------------------
P("findall empty matches", lambda: re.findall(r"a*", "baac"))
P("findall one group", lambda: re.findall(r"(\d)\w", "1a 2b"))
P("findall groups", lambda: re.findall(r"(\d)(\w)?", "1a 2"))
P("finditer spans", lambda: [m.span() for m in re.finditer(r"\d+", "a1 b22")])
P("finditer empty", lambda: [m.span() for m in re.finditer(r"x*", "äxö")])

# ---- escape -------------------------------------------------------------------------------
for s in ("a.b", "1+1=2", "[x]", "ä ö", "a-b_c", "tab\there", "(*)", "100%", "a/b\\c"):
    P("escape(%r)" % s, lambda s=s: re.escape(s))
    P("escape round trip %r" % s, lambda s=s: re.fullmatch(re.escape(s), s) is not None)

# ---- bytes ----------------------------------------------------------------------------------
P("bytes search", lambda: re.search(rb"\d+", b"ab12c"))
P("bytes findall", lambda: re.findall(rb"[a-z]+", b"ab1cd\xff"))
P("bytes dot high byte", lambda: re.match(rb"a.b", b"a\xffb"))
P("bytes sub", lambda: re.sub(rb"b", rb"\x41", b"abc"))
P("bytes on str", lambda: re.search(rb"a", "a"))
P("str on bytes", lambda: re.search(r"a", b"a"))

# ---- errors on a malformed pattern ------------------------------------------------------------
for bad in ("(", ")", "[a", "a**", "*a", "a{2}{3}", r"\q", "[b-a]", "(?<x", r"\x4", r"\u00"):
    P("compile(%r)" % bad, lambda bad=bad: re.compile(bad))
P("error is PatternError", lambda: re.error is re.PatternError)
P("flags values", lambda: tuple(int(f) for f in (re.I, re.M, re.S, re.X, re.A, re.U, re.L)))

if __name__ == "__main__":
    import sys
    text = "\n".join(OUT) + "\n"
    if len(sys.argv) > 1:
        f = open(sys.argv[1], "wb")
        f.write(text.encode("utf-8"))
        f.close()
    else:
        sys.stdout.write(text)
