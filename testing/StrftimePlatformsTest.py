# time.strftime's per-platform rules, checked on any platform.
#
#     build/bin/femm_headless -run testing/StrftimePlatformsTest.py
#
# pylib/time.py follows each platform's C library between the % and the
# letter (glibc's flags and widths; BSD libc's flags, extra directives and
# dropped %). Each set of rules runs only on its own platform, so a mistake in
# one is invisible to a suite run anywhere else -- which is how a strftime
# that raised NameError on Linux for " %3" (a format ending after a width)
# reached the Ubuntu tester on 4 Dec 2026, after passing on Windows.
#
# Here the engine is made to take each platform's branch in turn, and its
# answers are compared with that platform's CPython 3.15, recorded there:
#   strftime_platforms/glibc_grid_utc.txt  754 formats (13 flag sets x two
#       widths x 29 directives), Ubuntu, glibc 2.39, in UTC
#   strftime_platforms/glibc_tail_utc.txt  formats that end inside a
#       directive (" %3", "%-5", "abc%", ...), the same machine
#   BSD (below)  macOS 27.2.1 and FreeBSD 15.0, the zone-independent lines
# Zone-dependent directives are pinned: the tuple is taken as UTC (as the
# recordings were made in UTC), and lines whose answer depends on the
# machine's zone are left out of the BSD tables.

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."
D = HERE + "/strftime_platforms/"
T = (2024, 7, 3, 9, 5, 9, 2, 185, 0)
fails = []
count = [0]


def check(label, got, want):
    count[0] += 1
    if got != want:
        fails.append("%s: got %r, %s CPython %r" % (label, got, PLAT, want))


saved = (time._WIN, time._GLIBC, time._DARWIN, time._FREEBSD, time.mktime, time.tzname)


def take(plat):
    global PLAT
    PLAT = plat
    time._WIN = plat == "win32"
    time._GLIBC = plat == "glibc"
    time._DARWIN = plat == "macos"
    time._FREEBSD = plat == "freebsd"
    time.mktime = lambda f: float(time._timegm(*f[:6]))    # the tuple as UTC
    time.tzname = ("UTC", "UTC")


def run(fmt):
    try:
        return repr(time.strftime(fmt, T))
    except BaseException as e:
        return "RAISES %s" % type(e).__name__


def lines(name):
    f = open(D + name, "rb")
    out = f.read().decode("utf-8").replace("\r\n", "\n").split("\n")
    f.close()
    return [ln for ln in out if ln]


try:
    # glibc: the grid ("%fmt '<answer>|'") and the tails ("'fmt' '<answer>'")
    take("glibc")
    for ln in lines("glibc_grid_utc.txt"):
        fmt, want = ln.split(" ", 1)
        check(fmt, run(fmt + "|"), want)
    for ln in lines("glibc_tail_utc.txt"):
        k = ln.index("' ", 1) + 1
        fmt, want = eval(ln[:k]), ln[k + 1:]
        check(repr(fmt), run(fmt), want)
    # also the seven CPythonTime cases that broke on Linux
    for w in range(3, 10):
        check(repr(" %%%d" % w), run(" %%%d" % w), repr(" " + " " * (w - 2) + "%%%d" % w))

    # BSD libc, as measured on macOS and FreeBSD (the zone-independent lines)
    BSD = (("%k", "' 9'"), ("%l", "' 9'"), ("%P", "'P'"), ("%_d", "' 3'"), ("%-d", "'3'"),
           ("%0e", "'03'"), ("%^a", "'^a'"), ("%#b", "'#b'"), ("%#Z", "'#Z'"), ("%10Y", "'10Y'"),
           ("%-k", "'9'"), ("%_H", "' 9'"), ("%Q", "'Q'"), ("abc%", "'abc%'"))
    YEAR5 = (("%Y", "'0005'"), ("%-Y", "'0005'"), ("%_Y", "'0005'"), ("%0Y", "'0005'"),
             ("%G", "'0005'"), ("%-G", "'0005'"), ("%C", "'00'"), ("%-C", "'00'"),
             ("%-y", "'05'"), ("%_m", "' 1'"), ("%-j", "'1'"))
    for plat in ("macos", "freebsd"):
        take(plat)
        for fmt, want in BSD:
            check(fmt, run(fmt), want)
        T5 = (5, 1, 1, 0, 0, 0, 0, 1, 0)
        for fmt, want in YEAR5:
            try:
                got = repr(time.strftime(fmt, T5))
            except BaseException as e:
                got = "RAISES %s" % type(e).__name__
            check(fmt + " of year 5", got, want)
        # " %v" is macOS's and FreeBSD's alike
        check(" %v", run(" %v"), "'  3-Jul-2024'")
    # FreeBSD reads a plain tuple's %s as UTC
    take("freebsd")
    check("%s", run("%s"), "'1719997509'")
finally:
    (time._WIN, time._GLIBC, time._DARWIN, time._FREEBSD, time.mktime, time.tzname) = saved

if fails:
    for m in fails[:25]:
        print("   " + m)
    print("strftime platforms: %d FAILED of %d" % (len(fails), count[0]))
else:
    print("strftime platforms: %d answers as glibc's, macOS's and FreeBSD's CPython give them, "
          "each platform's rules taken in turn here -- glibc's flag grid and the formats that end "
          "inside a directive, BSD's flags, extra directives and year" % count[0])
