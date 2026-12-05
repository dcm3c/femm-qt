# The standard-library modules built into the interpreter. Runs inside
# femm_headless:
#
#     build/bin/femm_headless -run testing/StdlibModuleTest.py
#
# Each of these is a config flag plus a source file copied by regen.sh, and the
# flags come in layers -- `re` without RE_SUB, or `random` without EXTRA_FUNCS,
# imports happily and then fails on the call a user actually makes. So this
# checks the calls, not the imports. It also pins the FEMM patches that change values (01-04, 08, 09), which
# a regen must re-apply and which nothing else would notice losing.

import binascii
import errno
import hashlib
import json
import random
import sys
import re
import time

fails = []


def check(label, got, want):
    if got != want:
        fails.append("%s: got %r, want %r" % (label, got, want))


# --- json ---
check("json.loads", json.loads('{"a": [1, 2.5, null, true]}'),
      {"a": [1, 2.5, None, True]})
check("json.dumps", json.dumps({"b": [1, 2]}), '{"b": [1, 2]}')

# --- re, including the pieces that need the extra flags ---
m = re.match(r"([A-Za-z]+)_(\d+)", "coil_42")
check("re.match groups", (m.group(1), m.group(2)), ("coil", "42"))
check("re.match .groups()", m.groups(), ("coil", "42"))
check("re.match span", m.span(1), (0, 4))
check("re.sub", re.sub(r"\s+", " ", "a   b    c"), "a b c")
check("re.search", re.search(r"\d+", "abc 123").group(0), "123")
# split() is a method on a compiled pattern here, not a module-level function
# as in CPython. Upstream's API, not something this port chose.
check("re.compile().split", re.compile(r",").split("a,b,c"), ["a", "b", "c"])

# --- time: local clock, 1970 epoch, float seconds, monotonic ticks ---
now = time.time()
check("time.time is a float", type(now) is float, True)
check("time.time is this century", 1.7e9 < now < 2.5e9, True)
lt = time.localtime()
check("localtime year", lt[0] >= 2026, True)
check("mktime round trip",
      time.localtime(time.mktime((2026, 8, 16, 13, 30, 0, 0, 0, -1)))[:6],
      (2026, 8, 16, 13, 30, 0))
t0 = time.ticks_ms()
time.sleep(0.2)
slept = time.ticks_diff(time.ticks_ms(), t0)
check("sleep(0.2) waits >= 200 ms", slept >= 195, True)
check("sleep(0.2) does not overshoot wildly", slept < 600, True)

# --- time.strftime: upstream has none; pylib/time.py has CPython's (and
# TimeTest.py the detail). Values are CPython's.
T = (2026, 11, 20, 9, 5, 7, 4, 324, 0)
check("strftime date and time", time.strftime("%d-%b-%Y_%H%M%S", T), "20-Nov-2026_090507")
check("strftime names", time.strftime("%A %a %B %j %p %I %y %%", T), "Friday Fri November 324 AM 09 26 %")
check("strftime ISO", time.strftime("%Y-%m-%dT%H:%M:%S", T), "2026-11-20T09:05:07")
check("strftime of localtime()", time.strftime("%Y", time.localtime()), str(time.localtime()[0]))
check("strftime with no time is now", time.strftime("%Y") >= "2026", True)
check("strftime takes a 9-tuple", time.strftime("%H:%M", (2026, 1, 2, 3, 4, 5, 4, 2, -1)), "03:04")
# (CPython takes February 30 without complaint: it checks each field's range,
# not the date)
for bad, exc in (((2026, 13, 1, 0, 0, 0, 0, 0, 0), ValueError), ((2026, 1, 1, 0, 0, 0, 0, 0), TypeError),
                 ((2026, 1, 1), TypeError)):
    try:
        time.strftime("%Y", bad)
        fails.append("strftime(%r) did not raise" % (bad,))
    except exc:
        pass

# %z and %Z: the local timezone's, as CPython gives them. The expected offset
# is worked out here a second way, from datetime arithmetic on the fields
# against mktime, so it does not depend on which zone the machine is in.
import datetime
def offset_of(T):
    ts = time.mktime(T[:8] + (-1,))
    return round((datetime.datetime(*T[:6]) - datetime.datetime(1970, 1, 1)).total_seconds() - ts)
def want_z(T):
    s = offset_of(T)
    sign = "-" if s < 0 else "+"
    s = abs(s)
    return "%s%02d%02d" % (sign, s // 3600, (s % 3600) // 60)
JAN = (2026, 1, 15, 12, 0, 0, 3, 15)
JUL = (2026, 7, 15, 12, 0, 0, 2, 196)
zj, zl = time.strftime("%Z|%z", time.localtime(time.mktime(JAN + (-1,)))), \
    time.strftime("%Z|%z", time.localtime(time.mktime(JUL + (-1,))))
check("strftime %z in January", zj.split("|")[1], want_z(JAN))
check("strftime %z in July", zl.split("|")[1], want_z(JUL))
check("strftime %Z is a name", (len(zj.split("|")[0]) > 0, len(zl.split("|")[0]) > 0), (True, True))
if want_z(JAN) != want_z(JUL):
    # a zone with daylight saving time: two names, and a ninth item, the
    # daylight flag, picks one whatever the date (east of the standard time
    # is the daylight side in both hemispheres)
    check("strftime %Z differs with daylight time", zj.split("|")[0] != zl.split("|")[0], True)
    std, dst = (zj, zl) if offset_of(JAN) < offset_of(JUL) else (zl, zj)
    # The name only, not the offset. zj/zl come from localtime(), which
    # carries an offset; JUL/JAN here are plain tuples, which since
    # 397dd17 have none, so %z is "+0000" for them by design (glibc's rule,
    # which FreeBSD shares -- see TimeZone). Comparing the whole string made
    # this fail on any machine whose zone is not UTC; what the check is for
    # is that the daylight flag picks the name whatever the date.
    check("strftime flag 0 in July", time.strftime("%Z", JUL + (0,)), std.split("|")[0])
    check("strftime flag 1 in January", time.strftime("%Z", JAN + (1,)), dst.split("|")[0])
    # -1 ("not known"): Windows' C library, and so CPython there, takes any
    # flag but 0 as daylight time
    if sys.platform == "win32":
        check("strftime flag -1 on Windows", time.strftime("%Z|%z", JAN + (-1,)), dst)
check("strftime %z of now has the form", re.match(r"^[+-]\d\d\d\d$", time.strftime("%z")) is not None, True)

# --- math: the functions MicroPython has but leaves off unless asked
# (MICROPY_PY_MATH_SPECIAL_FUNCTIONS, _ISCLOSE, _FACTORIAL, _CONSTANTS) ---
import math
def near(label, got, want, tol=1e-12):
    if not abs(got - want) <= tol * max(1.0, abs(want)):
        fails.append("%s: got %r, want %r" % (label, got, want))
near("math.log10", math.log10(1000.0), 3.0)
near("math.log2", math.log2(1024.0), 10.0)
near("math.expm1", math.expm1(1e-10), 1.00000000005e-10)
near("math.sinh", math.sinh(1.0), 1.1752011936438014)
near("math.cosh", math.cosh(1.0), 1.5430806348152437)
near("math.tanh", math.tanh(1.0), 0.7615941559557649)
near("math.asinh", math.asinh(1.0), 0.881373587019543)
near("math.acosh", math.acosh(2.0), 1.3169578969248166)
near("math.atanh", math.atanh(0.5), 0.5493061443340549)
near("math.erf", math.erf(0.5), 0.5204998778130465)
near("math.erfc", math.erfc(0.5), 0.4795001221869535)
near("math.gamma", math.gamma(5.5), 52.34277778455352)
near("math.lgamma", math.lgamma(10.0), 12.801827480081469)
check("math.factorial", math.factorial(10), 3628800)
check("math.isclose", (math.isclose(1.0, 1.0 + 1e-12), math.isclose(1.0, 1.1)), (True, False))
near("math.tau", math.tau, 6.283185307179586)
# The FEMM-style globals (sinh, cosh, tanh, log10 without "math."), which take
# a complex argument too. They went through the complex library for every
# argument while math lacked them, and lost digits: sinh(1e-10) was
# 1.0000000827e-10, log10(1000) 2.9999999999999996. Values are CPython's.
check("global log10(1000) exactly", log10(1000.0), 3.0)
check("global log10(0.001) exactly", log10(0.001), -3.0)
check("global sinh(1e-10)", sinh(1e-10), 1e-10)
check("global tanh(1e-05)", tanh(1e-05), 9.999999999666668e-06)
check("global cosh(0.5)", cosh(0.5), math.cosh(0.5))
check("global sinh of a real is real", type(sinh(0.5)), float)
near("global log10(-100) is complex", abs(log10(-100.0) - (2 + 1.3643763538418412j)), 0.0)
near("global sinh(1j)", abs(sinh(1j) - 0.8414709848078965j), 0.0)
check("math.inf and nan", (math.inf > 1e308, math.nan != math.nan), (True, True))

# --- random: seeded repeatably, and the extra functions exist ---
random.seed(7)
a = [random.random(), random.randint(1, 6), random.choice("abcdef"),
     random.uniform(0, 1), random.getrandbits(8)]
random.seed(7)
b = [random.random(), random.randint(1, 6), random.choice("abcdef"),
     random.uniform(0, 1), random.getrandbits(8)]
check("random is repeatable when seeded", a, b)
check("random.random in range", 0.0 <= a[0] < 1.0, True)

# --- binascii and hashlib (checked against CPython's answers) ---
check("hexlify", binascii.hexlify(b"FEMM"), b"46454d4d")
check("unhexlify", binascii.unhexlify(b"46454d4d"), b"FEMM")
check("b2a_base64", binascii.b2a_base64(b"FEMM").strip(), b"RkVNTQ==")
check("bytes.hex", b"FEMM".hex(), "46454d4d")
check("sha256", binascii.hexlify(hashlib.sha256(b"the quick brown fox").digest()),
      b"9ecb36561341d18eb65484e833efea61edc74b84cf5e6ae1b81c63533e25fc8f")

# --- errno ---
check("errno.ENOENT", errno.ENOENT, 2)

# --- the FEMM patches: a regen must re-apply them, and only this notices ---
# Patch 01 makes a complex formattable under a numeric type code at all
# (MicroPython raises); the output is CPython's own, since I* notation
# belongs to the TCP wire and nowhere else.
z = 3.0 + 4.0j
check("patch 01: %g on a complex", "%g" % z, "3+4j")
check("patch 01: negative imaginary", "%.3g" % (1.5 - 2.5j), "1.5-2.5j")
# Both formatting paths, not just the % operator: the format() side reached the
# complex code only after the numeric-branch test learned about complex.
check("patch 01: {:g}", "{:g}".format(z), "3+4j")
check("patch 01: {:.3g}", "{:.3g}".format(1.5 - 2.5j), "1.5-2.5j")
check("patch 01: {:f}", "{:f}".format(z), "3.000000+4.000000j")
check("patch 01: real-valued complex", "{:g}".format(3 + 0j), "3+0j")
# -1j is complex(-0.0, -1.0), and CPython keeps that signed zero:
# format(-1j, "g") is "-0-1j" while format(0-1j, "g") is "0-1j".
check("patch 01: unit imaginary", ("{:g}".format(1j), "{:g}".format(-1j)),
      ("0+1j", "-0-1j"))
check("patch 01: signed zero real", "{:g}".format(0 - 1j), "0-1j")
# Width and alignment apply to the whole rendered value, and a complex pads the
# same way a real does -- both right-aligned by default.
check("patch 01: default align", "{:14g}".format(z), "          3+4j")
check("patch 01: same as a real", "{:14g}".format(2.5), "           2.5")
check("patch 01: explicit left", "{:<14g}".format(z), "3+4j          ")
check("patch 01: centred", "{:^14g}".format(z), "     3+4j     ")
check("patch 02: complex ordering", z > 1.0, True)
check("patch 02: int(complex)", int(z), 3)
check("patch 03: numeric tower", ((2.5).real, (2.5).imag, (7).conjugate()), (2.5, 0, 7))
check("patch 04: exact integer powers", ((1j) ** 2, (1j) ** 3), (-1, -1j))
# complex(re, im) keeps the sign of a zero imaginary part, which picks the side
# of a branch cut; upstream added it to 0.0 and lost it
check("patch 08: complex(1.5, -0.0)", math.copysign(1, complex(1.5, -0.0).imag), -1.0)
check("patch 08: complex(c, x) still adds", complex(1 + 2j, 3), 1 + 5j)
# abs() of a complex is hypot(re, im); it squared the parts first and overflowed
check("patch 09: abs does not overflow", abs(abs(complex(3e200, 4e200)) / 5e200 - 1) < 1e-15, True)
check("patch 09: abs does not underflow", abs(abs(complex(3e-200, 4e-200)) / 5e-200 - 1) < 1e-15, True)

if fails:
    print("stdlib module check: %d FAILED" % len(fails))
    for msg in fails:
        print("   " + msg)
else:
    print("stdlib module check: json, re, time (with strftime), random, binascii, "
          "hashlib, errno all behave; math has log10, the hyperbolic and special "
          "functions, isclose, factorial and tau; the FEMM patches survived the regen")
