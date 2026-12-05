# The probes behind testing/TimeTest.py: the parts of the time module whose
# answers do not depend on the machine's time zone or platform -- gmtime,
# strftime on given dates (every day across several year ends, where the week
# numbers turn over), asctime, strptime and struct_time.
#
# Run under CPython 3.15 it writes the expected answers (time_expected.txt);
# run in the engine, TimeTest.py compares. Directives whose output differs
# between platforms in CPython itself (%Y below year 1000, %c's padding, an
# unknown directive) are left to TimeTest's own checks.
import sys
import time


def show(fn):
    try:
        return repr(fn())
    except BaseException as e:
        msg = str(e)
        if isinstance(e, TypeError):
            msg = ""        # an interpreter's own TypeError wording is not the contract
        return "RAISES %s %s" % (type(e).__name__, msg)


OUT = []


def P(label, fn):
    OUT.append("%s => %s" % (label, show(fn)))


# ---- gmtime ---------------------------------------------------------------------
for t in (0, 1, -1, 59, 86399, 86400, -86400, -86401, 951782400, 951868800, 1709164800,
          1720000000, 1704067199, 1704067200, 2147483647, 2147483648, 4102444800,
          -2208988800, 1.5, -1.5, 1e9 + 0.999, -0.5):
    P("gmtime(%r)" % t, lambda t=t: tuple(time.gmtime(t)))
# The C library names UTC: "GMT" in glibc, "UTC" elsewhere -- so the probe asks
# whether the name is this platform's, not what it is.
P("gmtime zone", lambda: (time.gmtime(0).tm_zone == ("GMT" if sys.platform == "linux" else "UTC"),
                          time.gmtime(0).tm_gmtoff))
P("gmtime nan", lambda: time.gmtime(float("nan")))
P("gmtime inf", lambda: time.gmtime(float("inf")))
P("gmtime str", lambda: time.gmtime("1"))

# ---- strftime on every day around year ends --------------------------------------
DIRS = "%a %A %b %B %d %e %H %I %j %m %M %p %S %U %W %w %u %G %g %V %y %C %D %F %T %R %r %x %X %h %%"
for y in (2015, 2016, 2019, 2020, 2021, 2024, 2026, 2027):
    for t0 in range(-10, 12):
        jan1 = (y - 1970) * 365 + (y - 1969) // 4 - (y - 1901) // 100 + (y - 1601) // 400
        t = time.gmtime((jan1 + t0) * 86400 + 3600 * 13)
        P("strftime %d%+d" % (y, t0), lambda t=t: time.strftime(DIRS, t))
for tt in ((2024, 7, 3, 0, 0, 0, 2, 185, 0), (2024, 7, 3, 12, 0, 0, 2, 185, 0),
           (2024, 7, 3, 23, 59, 60, 2, 185, 0),
           (1999, 12, 31, 13, 1, 2, 4, 365, 0), (2000, 2, 29, 1, 1, 1, 1, 60, 0)):
    P("strftime %r" % (tt,), lambda tt=tt: time.strftime(DIRS, tt))

# ---- strftime: the checks on a tuple ---------------------------------------------
BAD = [(2024, 13, 1, 0, 0, 0, 0, 1, 0), (2024, 0, 0, 0, 0, 0, 0, 0, 0), (2024, 1, 32, 0, 0, 0, 0, 1, 0),
       (2024, 1, 1, 24, 0, 0, 0, 1, 0), (2024, 1, 1, 0, 60, 0, 0, 1, 0), (2024, 1, 1, 0, 0, 62, 0, 1, 0),
       (2024, 1, 1, 0, 0, 0, -1, 1, 0), (2024, 1, 1, 0, 0, 0, 7, 1, 0), (2024, 1, 1, 0, 0, 0, 0, 367, 0),
       (2024, 1, 1, 0, 0, 0, 0, 1, 2), (2024, 1, 1, 0, 0, 0, 0, 1, -2), (2024, -1, 1, 0, 0, 0, 0, 1, 0),
       (2024, 1, -1, 0, 0, 0, 0, 1, 0)]
for tt in BAD:
    P("strftime check %r" % (tt,), lambda tt=tt: time.strftime("%Y %m %d %H %M %S %a %j", tt))
P("strftime 8-tuple", lambda: time.strftime("%Y", (2024, 1, 1, 0, 0, 0, 0, 1)))
P("strftime list", lambda: time.strftime("%Y", [2024, 1, 1, 0, 0, 0, 0, 1, 0]))
P("strftime float field", lambda: time.strftime("%Y", (2024.0, 1, 1, 0, 0, 0, 0, 1, 0)))
P("strftime text", lambda: time.strftime("a Ä %Y € b", (2024, 1, 1, 0, 0, 0, 0, 1, 0)))
P("strftime empty", lambda: time.strftime("", (2024, 1, 1, 0, 0, 0, 0, 1, 0)))
P("strftime %%%%", lambda: time.strftime("%%%%", (2024, 1, 1, 0, 0, 0, 0, 1, 0)))

# ---- asctime ---------------------------------------------------------------------
for tt in ((2024, 7, 3, 14, 5, 9, 2, 185, 0), (2024, 1, 13, 4, 5, 6, 5, 13, 0),
           (1, 1, 1, 0, 0, 0, 0, 1, 0), (12345, 1, 1, 0, 0, 0, 0, 1, 0), (2024, 0, 0, 0, 0, 0, 0, 0, 0)):
    P("asctime %r" % (tt,), lambda tt=tt: time.asctime(tt))
P("asctime bad month", lambda: time.asctime((2024, 13, 1, 0, 0, 0, 0, 1, 0)))
P("asctime gmtime", lambda: time.asctime(time.gmtime(1720000000)))

# ---- struct_time -----------------------------------------------------------------
P("struct_time 9", lambda: (tuple(time.struct_time(range(9))), time.struct_time(range(9)).tm_mday))
P("struct_time 11", lambda: (lambda s: (tuple(s), s.tm_zone, s.tm_gmtoff))(time.struct_time(range(11))))
P("struct_time 8", lambda: time.struct_time(range(8)))
P("struct_time 12", lambda: time.struct_time(range(12)))
P("struct_time repr", lambda: repr(time.gmtime(0)))
P("struct_time fields", lambda: (time.struct_time.n_fields, time.struct_time.n_sequence_fields,
                                 time.struct_time.n_unnamed_fields))
P("struct_time tuple ops", lambda: (time.gmtime(0)[:3], time.gmtime(0)[-1], len(time.gmtime(0)),
                                    time.gmtime(0) == (1970, 1, 1, 0, 0, 0, 3, 1, 0), list(time.gmtime(0))))

# ---- strptime --------------------------------------------------------------------
for s, f in (("2024-07-03", "%Y-%m-%d"), ("2024-07-03 14:05:09", "%Y-%m-%d %H:%M:%S"),
             ("03 Jul 2024", "%d %b %Y"), ("Wednesday, July 3, 2024", "%A, %B %d, %Y"),
             ("2:05 PM", "%I:%M %p"), ("12:00 AM", "%I:%M %p"), ("12:00 PM", "%I:%M %p"),
             ("185", "%j"), ("2024 60", "%Y %j"), ("24", "%y"), ("69", "%y"), ("68", "%y"),
             ("2024-07-03T14:05:09+0200", "%Y-%m-%dT%H:%M:%S%z"),
             ("2024-07-03T14:05:09-05:30", "%Y-%m-%dT%H:%M:%S%z"), ("2024-07-03 Z", "%Y-%m-%d %z"),
             ("x", "%Y"), ("2024", "%Y %m"), ("2024-02-30", "%Y-%m-%d"), ("2023-02-29", "%Y-%m-%d"),
             ("2024-13-01", "%Y-%m-%d"), ("2024-07-03 extra", "%Y-%m-%d"),
             ("Wed Jul  3 14:05:09 2024", "%a %b %d %H:%M:%S %Y"), ("  2024", "%Y"),
             ("100%", "%Y%%"), ("2024%", "%Y%%"), ("07/03/24", "%m/%d/%y"), ("14:05", "%H:%M"),
             ("JULY 3 2024", "%B %d %Y"), ("jul 3 2024", "%b %d %Y")):
    P("strptime(%r, %r)" % (s, f), lambda s=s, f=f: (lambda r: (tuple(r), r.tm_gmtoff))(time.strptime(s, f)))
P("strptime default format", lambda: tuple(time.strptime("Wed Jul  3 14:05:09 2024")))
P("strptime type", lambda: type(time.strptime("2024", "%Y")).__name__)
P("strptime int", lambda: time.strptime(2024, "%Y"))

# ---- the clocks' descriptions ----------------------------------------------------
for nm in ("time", "monotonic", "perf_counter", "process_time", "thread_time"):
    P("get_clock_info(%r) kind" % nm, lambda nm=nm: (lambda c: (c.monotonic, c.adjustable))(time.get_clock_info(nm)))
P("get_clock_info('nope')", lambda: time.get_clock_info("nope"))

# ---- sleep's checks --------------------------------------------------------------
P("sleep(-1)", lambda: time.sleep(-1))
P("sleep(nan)", lambda: time.sleep(float("nan")))
P("sleep('1')", lambda: time.sleep("1"))
P("sleep(0)", lambda: time.sleep(0))

if __name__ == "__main__":
    import sys
    text = "\n".join(OUT) + "\n"
    if len(sys.argv) > 1:
        f = open(sys.argv[1], "wb")
        f.write(text.encode("utf-8"))
        f.close()
    else:
        sys.stdout.write(text)
