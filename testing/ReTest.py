# re against CPython's: what it supports gives CPython's answer, and what it
# does not support is refused when the pattern is compiled.
#
#     build/bin/femm_headless -run testing/ReTest.py
#
# The engine is MicroPython's re1.5, and it worked on bytes, not characters:
# "." took one byte of an "Ä", a class could not hold one, "Ä+" repeated half
# of it, and \w matched no accented letter. \t, \x41 and the like matched a
# letter; "." matched a newline; \b, \A, \Z and back-references compiled and
# never matched; "$" missed a line's final newline; there were no flags. All
# of it without an error. pylib/re now translates a pattern to whole-UTF-8-
# character form, supports re.IGNORECASE, DOTALL, VERBOSE and ASCII, and
# refuses the rest (1 Dec 2026). Patch 24 widened the engine's jumps, which
# had limited a repeated group to 127 bytes of compiled code.
#
# Three parts:
# * re_probes.py's calls (1958), compared with CPython 3.15's answers in
#   re_expected.txt, recorded with
#       python testing/re_probes.py testing/re_expected.txt
# * each construct the engine cannot do must raise re.error at compile time;
# * a large repeated group compiles, and a long text is searched in
#   reasonable time.
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."
fails = []
count = [0]


def check(label, cond, detail=""):
    count[0] += 1
    if not cond:
        fails.append(label + (": " + str(detail) if detail != "" else ""))


# ---- recorded answers -------------------------------------------------------------
f = open(HERE + "/re_probes.py", "r")
src = f.read()
f.close()
ns = {"__name__": "re_probes"}
exec(src, ns)
got = ns["OUT"]
f = open(HERE + "/re_expected.txt", "rb")
want = f.read().decode("utf-8").replace("\r\n", "\n").split("\n")
f.close()
if want and want[-1] == "":
    want.pop()
if len(got) != len(want):
    fails.append("%d probes ran, %d are recorded" % (len(got), len(want)))
nbad = 0
for g, w in zip(got, want):
    count[0] += 1
    if g != w:
        nbad += 1
        if nbad <= 20:
            fails.append("engine:  %s\n      CPython: %s" % (g, w))

# ---- refused, never wrong (in the engine; CPython supports all of these) --------------
ENGINE = not hasattr(re, "Scanner")
if ENGINE:
    for pat, flags in ((r"\bfoo\b", 0), (r"\Boo", 0), (r"\Aab", 0), (r"ab\Z", 0), (r"(a)\1", 0),
                       (r"(?P<k>a)", 0), (r"(?P<k>a)(?P=k)", 0), (r"(?<k>a)", 0), (r"a(?=b)", 0),
                       (r"a(?!b)", 0), (r"(?<=a)b", 0), (r"(?<!a)b", 0), (r"(?>a)", 0),
                       (r"(?(1)a|b)", 0), (r"^a", re.M), (r"(?m)^a", 0), (r"(?i:a)b", 0),
                       (r"a(?i)b", 0), (r"\N{LATIN SMALL LETTER A}", 0), (r"a", re.L)):
        count[0] += 1
        try:
            re.compile(pat, flags)
            fails.append("%r (flags %d) compiled: it must be refused" % (pat, flags))
        except re.error as e:
            if "supported" not in str(e) and "only at the start" not in str(e) and "LOCALE" not in str(e):
                fails.append("%r refused, but the message does not say why: %s" % (pat, e))
    try:
        re.compile(r"\bx")
    except re.error as e:
        check("the error names the position", e.pos == 0 and e.pattern == r"\bx", (e.pos, e.pattern))

# ---- size and speed ------------------------------------------------------------------
big = "abcdefghij" * 30
check("a repeated group of 300 characters compiles and matches",
      re.fullmatch("(?:" + big + "|z)+", big * 3 + "z") is not None)
check("several Unicode classes in one repeated group",
      re.fullmatch(r"(?:\w+\s*=\s*\d+[,;]?\s*)+", "a = 1, äb = 22; cö = 3") is not None)
line = "x" * 20000 + " 42.5e3 äöü " + "y" * 20000
t0 = time.time()
m = re.search(r"(\d+\.\d+e\d+)\s+(\w+)", line)
dt = time.time() - t0
check("search of a 40,000-character line", m is not None and m.groups() == ("42.5e3", "äöü"),
      m and m.groups())
check("... in reasonable time", dt < 5.0, "%.2f s" % dt)
t0 = time.time()
n = len(re.findall(r"\w+", "Prüfung der Spule, 20°C. " * 2000))
dt = time.time() - t0
check("findall over 60,000 characters", n == 2000 * 5, n)
check("... in reasonable time", dt < 10.0, "%.2f s" % dt)

if fails:
    for m in fails[:30]:
        print("   " + m)
    if nbad > 20:
        print("   ... and %d more recorded differences" % (nbad - 20))
    print("re: %d FAILED of %d" % (len(fails) + max(0, nbad - 20), count[0]))
else:
    print("re: %d checks -- %d recorded answers of CPython 3.15 (on ASCII and non-ASCII text, "
          "the flags, $, sub/split/findall, the Match and Pattern objects), what the engine cannot "
          "do refused at compile time, and large groups and long texts" % (count[0], len(want)))
