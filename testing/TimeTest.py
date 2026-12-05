# time as CPython has it: struct_time, the clocks, local time, text.
#
#     build/bin/femm_headless -run testing/TimeTest.py
#
# time was MicroPython's: localtime and gmtime gave a plain 8-tuple (no
# t.tm_year), mktime an int that ignored the daylight flag; there was no
# struct_time, strptime, asctime, ctime, timezone or tzname, and no clock but
# the wall clock -- no perf_counter, monotonic or process_time. strftime
# lacked %e %D %T %F %r and the like, and sleep(-1) returned quietly. A survey
# against CPython 3.15 (1 Dec 2026) found 116 differences in 157 calls. It is
# now pylib/time.py over the built-in.
#
# Two parts. The answers that do not depend on the time zone (gmtime;
# strftime on every day across several year ends; asctime; strptime;
# struct_time) are compared with CPython 3.15's, recorded in
# time_expected.txt with
#
#     python testing/time_probes.py testing/time_expected.txt
#
# Local time depends on the machine's zone, so it is checked against itself:
# localtime and mktime are each other's inverse, through daylight-saving
# changes; tm_gmtoff is the zone's offset; timezone, altzone, daylight and
# tzname agree with them; and the clocks move as clocks should.
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."
fails = []
count = [0]


def check(label, cond, detail=""):
    count[0] += 1
    if not cond:
        fails.append(label + (": " + str(detail) if detail != "" else ""))


# ---- recorded answers -------------------------------------------------------------
f = open(HERE + "/time_probes.py", "r")
src = f.read()
f.close()
ns = {"__name__": "time_probes"}
exec(src, ns)
got = ns["OUT"]
f = open(HERE + "/time_expected.txt", "rb")
want = f.read().decode("utf-8").replace("\r\n", "\n").split("\n")
f.close()
if want and want[-1] == "":
    want.pop()
if len(got) != len(want):
    fails.append("%d probes ran, %d are recorded" % (len(got), len(want)))
for g, w in zip(got, want):
    count[0] += 1
    if g != w:
        fails.append("here:     %s\n      recorded: %s" % (g, w))

# ---- local time, checked against itself -------------------------------------------
WIN = sys.platform == "win32"
# in the engine, not CPython: where the engine does more than CPython does
ENGINE = hasattr(time, "ticks_ms")
for t in range(1704067200, 1735689600, 86400 * 3 + 3607):     # 2024, hour by hour drift
    lt = time.localtime(t)
    back = time.mktime(lt)
    if back != t:
        fails.append("mktime(localtime(%d)) is %r" % (t, back))
        break
    gm = time.gmtime(t + lt.tm_gmtoff)
    if tuple(gm)[:6] != tuple(lt)[:6]:
        fails.append("tm_gmtoff of localtime(%d) does not move gmtime onto it" % t)
        break
    want_off = -(time.altzone if lt.tm_isdst > 0 else time.timezone)
    if lt.tm_gmtoff != want_off:
        fails.append("localtime(%d): tm_gmtoff %d, but the zone says %d" % (t, lt.tm_gmtoff, want_off))
        break
    if lt.tm_zone != time.tzname[1 if lt.tm_isdst > 0 else 0]:
        fails.append("localtime(%d): tm_zone %r, tzname %r" % (t, lt.tm_zone, time.tzname))
        break
count[0] += 1
check("localtime has a struct_time's shape", type(time.localtime()).__name__ == "struct_time"
      and len(time.localtime()) == 9 and time.localtime(0).tm_year in (1969, 1970))
check("timezone and altzone", type(time.timezone) is int and type(time.altzone) is int
      and (time.daylight == 0) == (time.timezone == time.altzone))
check("tzname", type(time.tzname) is tuple and len(time.tzname) == 2)
check("mktime gives a float", type(time.mktime(time.localtime())) is float)
check("mktime normalises", time.mktime((2024, 13, 1, 12, 0, 0, 0, 0, -1)) ==
      time.mktime((2025, 1, 1, 12, 0, 0, 0, 0, -1)))
if time.daylight:
    # a summer local time given as standard time is an hour later
    summer = (2024, 7, 3, 12, 0, 0, 0, 0, -1)
    if time.localtime(time.mktime(summer)).tm_isdst > 0:
        check("mktime honours tm_isdst",
              time.mktime(summer[:8] + (0,)) - time.mktime(summer[:8] + (1,)) == time.timezone - time.altzone)
for bad in ([2024, 1, 1, 0, 0, 0, 0, 1, 0], (2024, 1, 1, 0, 0, 0, 0, 1), "x"):
    try:
        time.mktime(bad)
        fails.append("mktime(%r) accepted" % (bad,))
    except TypeError:
        pass
count[0] += 1
if ENGINE or not WIN:
    # CPython on Windows cannot: the C library stops at 1970 and 3000
    check("mktime before 1970", time.localtime(time.mktime((1960, 6, 1, 12, 0, 0, 0, 0, -1)))[:6] ==
          (1960, 6, 1, 12, 0, 0))
    check("localtime far ahead", time.localtime(time.mktime((2500, 6, 1, 12, 0, 0, 0, 0, -1)))[:6] ==
          (2500, 6, 1, 12, 0, 0))
check("ctime is asctime(localtime)", time.ctime(1720000000) == time.asctime(time.localtime(1720000000)))
check("strftime %Z %z of localtime", time.strftime("%Z", time.localtime(1720000000)) in time.tzname)
z = time.strftime("%z", time.localtime(1720000000))
check("strftime %z", len(z) == 5 and z[0] in "+-", z)

# ---- what differs between platforms in CPython itself -------------------------------
# Windows: %Y padded, an unknown directive refused. BSD libc (macOS,
# FreeBSD): %Y padded, an unknown directive's % dropped ("%Q" is "Q").
# glibc: neither.
MAC = sys.platform == "darwin" or sys.platform.startswith("freebsd")
TT = (1, 1, 1, 0, 0, 0, 0, 1, 0)
check("strftime %Y of year 1", time.strftime("%Y", TT) == ("0001" if WIN or MAC else "1"),
      time.strftime("%Y", TT))
for fmt in ("%Q", "abc%"):
    try:
        r = time.strftime(fmt, (2024, 1, 1, 0, 0, 0, 0, 1, 0))
        check("strftime %r" % fmt, not WIN and r == ("Q" if MAC and fmt == "%Q" else fmt), r)
    except ValueError:
        check("strftime %r" % fmt, WIN)

# Flags, widths and each C library's own conversions, as measured under
# CPython 3.15 on Ubuntu (glibc) and macOS (2 Dec 2026). FreeBSD is taken to
# be as macOS. (%s is the tuple as local time, so it is checked against mktime.)
T2 = (2024, 7, 3, 9, 5, 9, 2, 185, 0)
if sys.platform == "linux":
    EXT = (("%k|%l|%P", " 9| 9|am"), ("%_d|%-d|%0e|%-k|%_H", " 3|3|03|9| 9"), ("%^a|%#b|%^p", "WED|JUL|AM"),
           ("%10Y", "0000002024"), (" %3", "  %3"), (" %9", "        %9"))
elif MAC:
    EXT = (("%k|%l|%P", " 9| 9|P"), ("%_d|%-d|%0e|%-k|%_H", " 3|3|03|9| 9"), ("%^a|%#b|%#Z", "^a|#b|#Z"),
           ("%10Y", "10Y"), (" %v", "  3-Jul-2024"))
else:
    EXT = (("%#d|%#H|%#j", "3|9|185"),)
for fmt, expect in EXT:
    try:
        r = time.strftime(fmt, T2)
    except ValueError as e:
        r = "ValueError"
    check("strftime %r" % fmt, r == expect, r)
if not WIN:
    # On a struct_time from localtime(), %s and mktime agree everywhere. (On a
    # plain tuple they need not: FreeBSD's libc converts with the struct's own
    # tm_gmtoff, and a plain tuple has none. A check on T2 held only in UTC;
    # GhostBSD, in HST, found it, and sent this form, 3 Dec 2026.)
    _t2 = time.localtime(time.mktime(T2))
    check("strftime %s is mktime's", time.strftime("%s", _t2) == "%d" % time.mktime(_t2),
          time.strftime("%s", _t2))
if sys.platform.startswith("freebsd"):
    # and the plain tuple is read as UTC there
    check("strftime %s of a plain tuple is UTC", time.strftime("%s", T2) == "1719997509",
          time.strftime("%s", T2))
    t5 = (5, 1, 1, 0, 0, 0, 0, 1, 0)
    check("BSD: no flags on the year's directives; %G padded",
          time.strftime("%-Y|%_Y|%G|%-G|%-C|%-y|%_m|%-j", t5) == "0005|0005|0005|0005|00|05| 1|1",
          time.strftime("%-Y|%_Y|%G|%-G|%-C|%-y|%_m|%-j", t5))

# ---- the calendar before year 1, and the second before 1970 --------------------------
# (CPython on Windows refuses both; the engine does not)
if ENGINE or not WIN:
    check("gmtime of 1 January of year -1", tuple(time.gmtime(-62198755200))[:8] == (-1, 1, 1, 0, 0, 0, 4, 1),
          tuple(time.gmtime(-62198755200)))
    check("gmtime of 1 January of year 0", tuple(time.gmtime(-62167219200))[:3] == (0, 1, 1),
          tuple(time.gmtime(-62167219200)))
    check("mktime(localtime(-1)) is -1", time.mktime(time.localtime(-1)) == -1.0, time.mktime(time.localtime(-1)))
    try:
        time.asctime((2147483648, 1, 1, 0, 0, 0, 0, 1, 0))
        check("asctime of a year past a C int raises", False)
    except OverflowError:
        check("asctime of a year past a C int raises", True)

# ---- the clocks ------------------------------------------------------------------
for nm in ("monotonic", "perf_counter", "process_time", "thread_time"):
    a = getattr(time, nm)()
    b = getattr(time, nm)()
    check(nm + " is a float that does not go back", type(a) is float and b >= a)
    an = getattr(time, nm + "_ns")()
    check(nm + "_ns is an int", type(an) is int)
p0, m0, w0 = time.perf_counter(), time.monotonic(), time.time()
time.sleep(0.1)
dp, dm, dw = time.perf_counter() - p0, time.monotonic() - m0, time.time() - w0
# The upper bound only catches a clock that runs wild: a loaded virtual
# machine has been seen to take 0.93 s over this sleep.
check("sleep(0.1) is seen by perf_counter", 0.09 < dp < 5, dp)
check("sleep(0.1) is seen by monotonic", 0.09 < dm < 5, dm)
check("sleep(0.1) is seen by time", 0.08 < dw < 5, dw)
# Windows advances its CPU clocks in steps of about 15.6 ms, so work until a
# step comes (two seconds at most)
c0 = time.process_time()
w0 = time.time()
x = 0
while time.process_time() == c0 and time.time() - w0 < 2:
    for i in range(10000):
        x += i
check("process_time counts work", time.process_time() > c0)
check("time_ns and time agree", abs(time.time_ns() / 1e9 - time.time()) < 0.01)
if ENGINE:
    check("MicroPython's names are kept", all(hasattr(time, n) for n in
                                              ("ticks_ms", "ticks_us", "ticks_diff", "sleep_ms")))

if fails:
    for m in fails[:25]:
        print("   " + m)
    if len(fails) > 25:
        print("   ... and %d more" % (len(fails) - 25))
    print("time: %d FAILED of %d" % (len(fails), count[0]))
    if not ENGINE:
        sys.exit(1)      # run under CPython: say so in the exit status too
else:
    print("time: %d checks -- %d recorded answers of CPython 3.15 (gmtime, strftime on every "
          "day across year ends, asctime, strptime, struct_time) and local time checked "
          "against itself through a year of daylight-saving changes, and the clocks"
          % (count[0], len(want)))
