# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# time -- clocks and calendar time, as CPython's time module has them.
#
# Written for femm-qt against CPython 3.15's behaviour, which
# testing/TimeTest.py checks; it is not CPython's file.
#
# This SHADOWS the built-in time: python/ is on sys.path, and a module there
# wins over a built-in of the same name. The built-in is MicroPython's, with
# femm-qt's patch 06 (the host's time zone) and strftime; it is still there
# as utime, and this module works through it: it converts seconds to the
# local calendar for any year, which the C library on Windows will not do
# before 1970 or after 3000. The clocks are _femm_time (libfemm/py_time.cpp).
#
# What the built-in lacked: struct_time (localtime gave a plain 8-tuple, so
# t.tm_year failed), strptime, asctime, ctime, timezone, altzone, daylight,
# tzname, and every clock but the wall clock -- perf_counter, monotonic,
# process_time, thread_time, get_clock_info. mktime gave an int and ignored
# the daylight-saving flag; strftime lacked %e %D %T %F %C %g %h %r %R %n %t
# and passed an unknown directive through; sleep(-1) returned quietly.
#
# One deliberate difference: on Windows, CPython's localtime and mktime fail
# for a time before 1970 (the C library's limit). Here they work, as they do
# in CPython on Linux and macOS.
#
# MicroPython's own names (ticks_ms, ticks_us, ticks_diff, sleep_ms, ...) are
# kept, for scripts written for MicroPython.
import sys
import utime as _u
import _femm_time as _c

_WIN = sys.platform == "win32"
# glibc, measured on Ubuntu: gmtime's zone is "GMT", a plain tuple's %Z and %z
# follow the daylight flag alone, and %k %l %P and the "_" flag exist.
_GLIBC = sys.platform == "linux"
# macOS's libc, measured on macOS 27: %Y padded to four digits, an unknown
# directive loses its %, and a tuple's %z goes by the daylight flag alone.
_DARWIN = sys.platform == "darwin"
# FreeBSD's libc, measured on GhostBSD: %Y and unknown directives as macOS's,
# %Z and %z as glibc's (a plain tuple has no offset, so +0000).
_FREEBSD = sys.platform.startswith("freebsd")

__all__ = ["altzone", "asctime", "ctime", "daylight", "get_clock_info", "gmtime",
           "localtime", "mktime", "monotonic", "monotonic_ns", "perf_counter",
           "perf_counter_ns", "process_time", "process_time_ns", "sleep", "strftime",
           "strptime", "struct_time", "thread_time", "thread_time_ns", "time",
           "time_ns", "timezone", "tzname"]

# MicroPython's names, and the private one datetime uses
ticks_ms = _u.ticks_ms
ticks_us = _u.ticks_us
ticks_cpu = _u.ticks_cpu
ticks_diff = _u.ticks_diff
ticks_add = _u.ticks_add
sleep_ms = _u.sleep_ms
sleep_us = _u.sleep_us
_tzinfo = _u._tzinfo

time = _u.time
time_ns = _u.time_ns

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_DAYS_LONG = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MONTHS_LONG = ("January", "February", "March", "April", "May", "June", "July", "August",
                "September", "October", "November", "December")

_FIELDS = ("tm_year", "tm_mon", "tm_mday", "tm_hour", "tm_min", "tm_sec", "tm_wday",
           "tm_yday", "tm_isdst")


# ---- struct_time -------------------------------------------------------------

class struct_time(tuple):
    """A time as nine numbers: (tm_year, tm_mon, tm_mday, tm_hour, tm_min,
    tm_sec, tm_wday, tm_yday, tm_isdst), also as attributes, with tm_wday 0
    for Monday and tm_yday counted from 1. tm_zone and tm_gmtoff (the zone's
    name and its offset east of UTC in seconds) are attributes only, as in
    CPython."""

    n_sequence_fields = 9
    n_fields = 11
    n_unnamed_fields = 0

    def __init__(self, seq, dict=None):
        seq = tuple(seq)
        n = len(seq)
        if n < 9:
            raise TypeError("time.struct_time() takes an at least 9-sequence (%d-sequence given)" % n)
        if n > 11:
            raise TypeError("time.struct_time() takes an at most 11-sequence (%d-sequence given)" % n)
        super().__init__(seq[:9])
        (self.tm_year, self.tm_mon, self.tm_mday, self.tm_hour, self.tm_min, self.tm_sec,
         self.tm_wday, self.tm_yday, self.tm_isdst) = seq[:9]
        self.tm_zone = seq[9] if n > 9 else None
        self.tm_gmtoff = seq[10] if n > 10 else None
        if dict:
            if "tm_zone" in dict:
                self.tm_zone = dict["tm_zone"]
            if "tm_gmtoff" in dict:
                self.tm_gmtoff = dict["tm_gmtoff"]

    def __repr__(self):
        return "time.struct_time(" + ", ".join(
            "%s=%r" % (_FIELDS[i], self[i]) for i in range(9)) + ")"

    def __reduce__(self):
        return struct_time, (tuple(self), {"tm_zone": self.tm_zone, "tm_gmtoff": self.tm_gmtoff})


# ---- the calendar, in arithmetic ---------------------------------------------

def _leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def _days_from_civil(y, m, d):
    """Days since 1970-01-01 of a date in the proleptic Gregorian calendar."""
    y -= m <= 2
    era = y // 400                  # Python's // floors already (the C original truncates)
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _civil_from_days(z):
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + (3 if mp < 10 else -9)
    return y + (m <= 2), m, d


def _yday(y, m, d):
    return _days_from_civil(y, m, d) - _days_from_civil(y, 1, 1) + 1


def _timegm(y, m, d, hh, mi, ss):
    return ((_days_from_civil(y, m, d) * 24 + hh) * 60 + mi) * 60 + ss


def _seconds(secs, fn):
    """A timestamp argument as whole seconds (floored), or CPython's error."""
    if secs is None:
        return int(_u.time() // 1)
    if isinstance(secs, bool) or not isinstance(secs, (int, float)):
        raise TypeError("must be real number, not %s" % type(secs).__name__)
    if isinstance(secs, float):
        if secs != secs:
            raise ValueError("Invalid value NaN (not a number)")
        if secs in (float("inf"), float("-inf")):
            raise OverflowError("timestamp out of range for platform time_t")
        secs = int(secs // 1)
    if not -(2 ** 63) <= secs < 2 ** 63:
        raise OverflowError("timestamp out of range for platform time_t")
    return secs


def gmtime(secs=None):
    """The UTC calendar time of a timestamp (now, if not given), as a
    struct_time."""
    t = _seconds(secs, "gmtime")
    if not _WIN:
        return struct_time(_c.gmtime(_clamp(t)))      # the C library's, as CPython's
    days, rem = divmod(t, 86400)
    y, m, d = _civil_from_days(days)
    hh, rem = divmod(rem, 3600)
    mi, ss = divmod(rem, 60)
    wday = (days + 3) % 7                 # 1970-01-01 was a Thursday
    return struct_time((y, m, d, hh, mi, ss, wday, _yday(y, m, d), 0, "UTC", 0))


# ---- local time -------------------------------------------------------------------
# On POSIX localtime, gmtime and mktime are the C library's own (through
# _femm_time), as in CPython: the zone's whole history, the name and offset in
# force at the instant, and the library's own refusals (a year that does not
# fit a C int; on macOS, mktime before 1900).
#
# Windows' C library converts 1970 to 3000 only and knows today's rules alone,
# so there a time outside those years is moved by whole 400-year cycles (the
# calendar repeats exactly) to where the library answers, and moved back.

def _clamp(t):
    """t, kept where it passes to C exactly; beyond this the year overflows
    in any case, and the library says so."""
    return max(-(2 ** 62), min(2 ** 62, t))


_CYCLE = 146097 * 86400                   # 400 Gregorian years, in seconds
_LO, _HI = 2 * 86400, 32503680000 - 2 * 86400     # where the C library answers


def _in_range(t):
    """t moved by whole 400-year cycles into the years the C library knows,
    and the number of cycles moved. The calendar repeats exactly every 400
    years, so the date's fields come out the same, less 400 years a cycle."""
    if _LO <= t < _HI:
        return t, 0
    k = (t - _LO) // _CYCLE
    return t - k * _CYCLE, k


def _zone_name(isdst):
    return _u._tzinfo(_HI // 2)[2 if isdst else 1]


def localtime(secs=None):
    """The local calendar time of a timestamp (now, if not given), as a
    struct_time, with the daylight-saving flag, the zone's name and its
    offset from UTC."""
    t = _seconds(secs, "localtime")
    if not _WIN:
        return struct_time(_c.localtime(_clamp(t)))
    s, k = _in_range(t)
    f = _u.localtime(s)
    y = f[0] + 400 * k
    if not -2147483648 <= y - 1900 <= 2147483647:
        # the year does not fit C's struct tm: CPython's error on Windows
        raise OSError(22, "Invalid argument")
    isdst = _u._tzinfo(s)[0]
    if isdst < 0:
        isdst = 0
    gmtoff = _timegm(f[0], f[1], f[2], f[3], f[4], f[5]) - s
    zone = _zone_name(isdst)
    return struct_time((y, f[1], f[2], f[3], f[4], f[5], f[6], f[7], isdst, zone, gmtoff))


def _timetuple(t, fn):
    """A time-tuple argument as nine numbers, or CPython's TypeError."""
    if not isinstance(t, tuple):
        raise TypeError("Tuple or struct_time argument required")
    if len(t) != 9:
        raise TypeError("%s(): illegal time tuple argument" % fn)
    out = []
    for v in t:
        if isinstance(v, float):
            raise TypeError("'float' object cannot be interpreted as an integer")
        if not isinstance(v, int):
            raise TypeError("an integer is required")
        v = int(v)
        # CPython reads each field as a C int, on every platform
        if v > 2147483647:
            raise OverflowError("signed integer is greater than maximum")
        if v < -2147483648:
            raise OverflowError("signed integer is less than minimum")
        out.append(v)
    if out[0] < -2147483648 + 1900:
        raise OverflowError("year out of range")
    return out


def mktime(t):
    """The timestamp of a local calendar time, a 9-tuple or struct_time: the
    inverse of localtime. Fields out of their range carry over (13th month is
    January of the next year); tm_isdst 1 or 0 says whether daylight saving
    time is in force at that local time, and -1 lets mktime work it out."""
    y, mo, d, hh, mi, ss, wd, yd, isdst = _timetuple(t, "mktime")
    if not _WIN:
        r = _c.mktime(y, mo, d, hh, mi, ss, isdst)
        if r is None:
            raise OverflowError("mktime argument out of range")
        return float(r)
    # normalise through the calendar, then let the C library place the local
    # time, 400-year cycles away from its limits if need be
    y += (mo - 1) // 12
    mo = (mo - 1) % 12 + 1
    days = _days_from_civil(y, mo, 1) + d - 1
    k = 0
    if not 1971 <= y <= 2999:
        k = (y - 1971) // 400
        days -= k * 146097
    y2, mo2, d2 = _civil_from_days(days)
    base = _u.mktime((y2, mo2, d2, hh, mi, ss, 0, 0))
    if isdst >= 0:
        actual = _u._tzinfo(base)[0]
        if isdst == 0 and actual == 1:
            base += timezone - altzone
        elif isdst > 0 and actual == 0:
            base -= timezone - altzone
    return float(base + k * _CYCLE)


# ---- the time zone -------------------------------------------------------------

def _init_zone():
    year = gmtime()[0]
    jan = localtime(_timegm(year, 1, 1, 0, 0, 0))
    jul = localtime(_timegm(year, 7, 1, 0, 0, 0))
    janzone, julzone = -jan.tm_gmtoff, -jul.tm_gmtoff
    if janzone < julzone:
        # daylight saving time in the southern winter (the northern summer)
        return julzone, janzone, int(janzone != julzone), (jul.tm_zone, jan.tm_zone)
    return janzone, julzone, int(janzone != julzone), (jan.tm_zone, jul.tm_zone)


timezone, altzone, daylight, tzname = _init_zone()


def tzset():
    """Read the time zone again (after a change to the TZ variable)."""
    global timezone, altzone, daylight, tzname
    timezone, altzone, daylight, tzname = _init_zone()


# ---- text -------------------------------------------------------------------------

def _checktm(t, fn):
    """The fields of a time tuple for strftime and asctime, checked as CPython
    checks them: month, day of the month and day of the year may be 0
    (taken as their first), anything else outside its range is a ValueError."""
    y, mo, d, hh, mi, ss, wd, yd, isdst = _timetuple(t, fn)
    if mo == 0:
        mo = 1
    elif not 1 <= mo <= 12:
        raise ValueError("month out of range")
    if d == 0:
        d = 1
    elif not 1 <= d <= 31:
        raise ValueError("day of month out of range")
    if not 0 <= hh <= 23:
        raise ValueError("hour out of range")
    if not 0 <= mi <= 59:
        raise ValueError("minute out of range")
    if not 0 <= ss <= 61:
        raise ValueError("seconds out of range")
    # CPython turns the weekday into C's (Sunday 0) with C's remainder, which
    # keeps a sign: -1 is Sunday, and only below that is out of range
    cw = (wd + 1) % 7 if wd + 1 >= 0 else -((-(wd + 1)) % 7)
    if cw < 0:
        raise ValueError("day of week out of range")
    wd = (cw + 6) % 7
    if yd == 0:
        yd = 1
    elif not 1 <= yd <= 366:
        raise ValueError("day of year out of range")
    if isdst < -1:
        isdst = -1
    elif isdst > 1:
        isdst = 1
    return y, mo, d, hh, mi, ss, wd, yd, isdst


def asctime(t=None):
    """A time tuple (now, if not given) as text: 'Wed Jul  3 14:05:09 2024'."""
    if t is None:
        t = localtime()
    y, mo, d, hh, mi, ss, wd, yd, isdst = _checktm(t, "asctime")
    return "%s %s %2d %02d:%02d:%02d %d" % (_DAYS[wd], _MONTHS[mo - 1], d, hh, mi, ss, y)


def ctime(secs=None):
    """A timestamp (now, if not given) as local time in text: asctime(localtime(secs))."""
    # (not through asctime: a year localtime can give need not fit the C int
    # that asctime reads its argument's fields as)
    f = localtime(secs)
    return "%s %s %2d %02d:%02d:%02d %d" % (_DAYS[f[6]], _MONTHS[f[1] - 1], f[2], f[3], f[4], f[5], f[0])


def _iso(y, yd, wd):
    """(ISO year, ISO week) of a date, from its year, day of the year (from 1)
    and weekday (0 for Monday). Week 1 is the week with the year's first
    Thursday in it."""
    week = (yd - (wd + 1) + 10) // 7
    if week < 1:
        # the last week of the year before; its December 31 was a day before
        # this year's day 1, so its weekday is (wd - yd) mod 7
        prev = y - 1
        return prev, ((366 if _leap(prev) else 365) - ((wd - yd) % 7 + 1) + 10) // 7
    if week == 53:
        jan1 = (wd - (yd - 1)) % 7
        if not (jan1 == 3 or (jan1 == 2 and _leap(y))):
            return y + 1, 1              # a year has 53 weeks only so
    return y, week


def _zone_of(t, isdst, y, mo, d, hh, mi, ss):
    """(%Z, %z) for a time tuple: a struct_time's own zone where it has one
    (not on Windows, where CPython goes by the daylight flag alone), else the
    local zone's, standard or daylight by the flag."""
    if _GLIBC or _FREEBSD:
        # glibc's strftime (and FreeBSD's): the tuple's zone name, else (daylight flag known)
        # tzname by the flag, else nothing; the offset is the tuple's own (a
        # plain tuple has none, so +0000), and nothing when the flag is -1.
        own = isinstance(t, struct_time)
        name = t.tm_zone if own and t.tm_zone else ""
        if not name and isdst >= 0:
            name = tzname[1 if isdst else 0]
        if isdst < 0:
            return name, ""
        off = (t.tm_gmtoff or 0) if own else 0
        sign = "-" if off < 0 else "+"
        off = abs(off)
        return name, "%s%02d%02d" % (sign, off // 3600, (off // 60) % 60)
    if _DARWIN:
        # macOS's strftime: the tuple's zone name, else tzname by the flag; the
        # offset by the flag, the tuple's own ignored (so gmtime() prints the
        # local standard offset, as CPython there does); nothing for flag -1.
        own = isinstance(t, struct_time)
        name = t.tm_zone if own and t.tm_zone else (tzname[1 if isdst else 0] if isdst >= 0 else "")
        if isdst < 0:
            return name, ""
        off = -altzone if isdst else -timezone
        sign = "-" if off < 0 else "+"
        off = abs(off)
        return name, "%s%02d%02d" % (sign, off // 3600, (off // 60) % 60)
    if not _WIN and isinstance(t, struct_time) and t.tm_zone is not None and t.tm_gmtoff is not None:
        name, off = t.tm_zone, t.tm_gmtoff
    elif isdst > 0 or (_WIN and isdst != 0):
        # (Windows' C library takes any flag but 0, -1 included, as daylight)
        name, off = tzname[1], -altzone
    else:
        name, off = tzname[0], -timezone
    sign = "-" if off < 0 else "+"
    off = abs(off)
    return name, "%s%02d%02d" % (sign, off // 3600, (off // 60) % 60)


def _pad(v, width, ch):
    """The integer v in at least width characters, padded with ch (zeros go
    after a minus sign)."""
    s = "%d" % abs(v)
    if ch == "0":
        s = "0" * (width - len(s) - (v < 0)) + s
        return "-" + s if v < 0 else s
    if v < 0:
        s = "-" + s
    return " " * (width - len(s)) + s


def _conv(dch, t, f, zone):
    """One strftime conversion. A number comes back as (value, digits, pad
    character), text as a str, and a letter this platform's C library does
    not convert as None. f is the checked tuple; zone a one-item cache."""
    y, mo, d, hh, mi, ss, wd, yd, isdst = f
    bsd = _DARWIN or _FREEBSD
    if dch == "a":
        return _DAYS[wd]
    if dch == "A":
        return _DAYS_LONG[wd]
    if dch in "bh":
        return _MONTHS[mo - 1]
    if dch == "B":
        return _MONTHS_LONG[mo - 1]
    if dch == "d":
        return d, 2, "0"
    if dch == "e":
        return d, 2, " "
    if dch == "H":
        return hh, 2, "0"
    if dch == "I":
        return (hh + 11) % 12 + 1, 2, "0"
    if dch == "k" and (_GLIBC or bsd):
        return hh, 2, " "
    if dch == "l" and (_GLIBC or bsd):
        return (hh + 11) % 12 + 1, 2, " "
    if dch == "P" and _GLIBC:
        return "am" if hh < 12 else "pm"
    if dch == "s" and (_GLIBC or bsd):
        # seconds since 1970: glibc and macOS take the tuple as local time
        # (mktime; -1 where it cannot place it); FreeBSD's libc takes the
        # struct's own tm_gmtoff, which a plain tuple does not have (so UTC)
        if _FREEBSD:
            off = (t.tm_gmtoff or 0) if isinstance(t, struct_time) else 0
            return _timegm(y, mo, d, hh, mi, ss) - off, 1, "0"
        try:
            return int(mktime(f)), 1, "0"
        except OverflowError:
            return -1, 1, "0"
    if dch == "j":
        return yd, 3, "0"
    if dch == "m":
        return mo, 2, "0"
    if dch == "M":
        return mi, 2, "0"
    if dch == "p":
        return "AM" if hh < 12 else "PM"
    if dch == "S":
        return ss, 2, "0"
    if dch == "U":
        return (yd + 6 - (wd + 1) % 7) // 7, 2, "0"
    if dch == "W":
        return (yd + 6 - wd) // 7, 2, "0"
    if dch == "w":
        return (wd + 1) % 7, 1, "0"
    if dch == "u":
        return wd + 1, 1, "0"
    if dch == "y":
        return y % 100, 2, "0"
    if dch == "Y":
        return y, (1 if _GLIBC else 4), "0"      # all but glibc pad the year to four digits
    if dch == "C":
        return y // 100, 2, "0"
    if dch in "GgV":
        iy, iw = _iso(y, yd, wd)
        if dch == "G":
            return iy, (4 if bsd else 1), "0"     # BSD pads it as %Y
        return (iy % 100 if dch == "g" else iw), 2, "0"
    if dch == "D":
        return "%02d/%02d/%02d" % (mo, d, y % 100)
    if dch == "F":
        return "%d-%02d-%02d" % (y, mo, d)
    if dch == "T":
        return "%02d:%02d:%02d" % (hh, mi, ss)
    if dch == "R":
        return "%02d:%02d" % (hh, mi)
    if dch == "r":
        return "%02d:%02d:%02d %s" % ((hh + 11) % 12 + 1, mi, ss, "AM" if hh < 12 else "PM")
    if dch == "c":
        return "%s %s %2d %02d:%02d:%02d %d" % (_DAYS[wd], _MONTHS[mo - 1], d, hh, mi, ss, y)
    if dch == "x":
        return "%02d/%02d/%02d" % (mo, d, y % 100)
    if dch == "X":
        return "%02d:%02d:%02d" % (hh, mi, ss)
    if dch == "n":
        return "\n"
    if dch == "t":
        return "\t"
    if dch in "Zz" or (dch == "+" and bsd):
        if not zone:
            zone.append(_zone_of(t, isdst, y, mo, d, hh, mi, ss))
        if dch == "+":
            # BSD: the date as date(1) prints it
            return "%s %s %2d %02d:%02d:%02d %s %s" % (_DAYS[wd], _MONTHS[mo - 1], d, hh, mi, ss,
                                                         zone[0][0], _pad(y, 4, "0"))
        return zone[0][0] if dch == "Z" else zone[0][1]
    if dch == "v" and bsd:
        return "%2d-%s-%s" % (d, _MONTHS[mo - 1], _pad(y, 4, "0"))
    if dch == "%":
        return "%"
    return None


# What a "#" or "-" flag strips the zeros from on Windows.
_WIN_FLAGGED = "dHIjmMSUWyGgVC"


def strftime(format, t=None):
    """A time tuple (now, if not given) formatted by the directives in format:
    %Y %m %d %H %M %S, %a %A %b %B, %j %U %W %w %u %G %V, %c %x %X, %Z %z and
    the rest of C's set. English names; the C locale's %c, %x and %X.

    Between the % and the letter, and for a letter C does not define, each
    platform's C library has its own rules, and CPython passes them on; so
    does this. Windows: "#" drops a number's leading zeros; anything unknown
    is a ValueError. Linux (glibc): flags "_" (pad with spaces), "-" (no
    padding), "0" (zeros), "^" (upper case), "#" (upper case for names), then
    a field width; %k %l %P %s; anything unknown is left as written. macOS
    and FreeBSD: flags "_", "-", "0" on a number; %k %l %s %v %+; anything
    unknown loses its % and stays."""
    if t is None:
        t = localtime()
    if not isinstance(format, str):
        raise TypeError("strftime() argument 1 must be str, not %s" % type(format).__name__)
    f = _checktm(t, "strftime")
    if _WIN and not 1 <= f[0] <= 9999:
        raise ValueError("strftime() requires year in [1; 9999]")
    out = []
    i = 0
    n = len(format)
    zone = []
    while i < n:
        if format[i] != "%":
            j = format.find("%", i)
            if j < 0:
                j = n
            out.append(format[i:j])
            i = j
            continue
        start = i
        k = i + 1
        if _WIN:
            if k >= n:
                raise ValueError("Invalid format string")
            flag = ""
            if format[k] in "#-" and k + 1 < n:
                flag = format[k]
                k += 1
            dch = format[k]
            i = k + 1
            r = _conv(dch, t, f, zone)
            if r is None:
                raise ValueError("Invalid format string")
            if isinstance(r, tuple):
                r = _pad(r[0], 1 if flag and dch in _WIN_FLAGGED else r[1], r[2])
            out.append(r)
        elif _GLIBC:
            pad = ""
            upper = names_upper = False
            while k < n and format[k] in "_-0^#":
                c = format[k]
                if c == "^":
                    upper = True
                elif c == "#":
                    names_upper = True
                else:
                    pad = c
                k += 1
            w0 = k
            while k < n and format[k] in "0123456789":
                k += 1
            width = int(format[w0:k]) if k > w0 else 0
            if k < n and format[k] in "EO":
                k += 1                       # C's alternative forms: the same in the C locale
            r = None
            dch = ""                         # the format may end before the conversion (" %3")
            if k < n:
                dch = format[k]
                k += 1
                r = _conv(dch, t, f, zone)
            i = k
            if isinstance(r, tuple):
                if pad == "-":
                    # "-" drops the directive's own padding; a width still pads, with spaces
                    r = "%d" % r[0]
                    r = " " * (width - len(r)) + r
                else:
                    r = _pad(r[0], max(r[1], width), " " if pad == "_" else "0" if pad == "0" else r[2])
            else:
                if r is None:
                    r = format[start:i]      # not a conversion: left as written
                elif dch == "p" and names_upper:
                    r = r.lower()            # "#" swaps %p's case: "am", whatever "^" says
                elif dch in "PZ":
                    pass                     # neither "^" nor "#" changes these
                elif upper or (names_upper and dch in "aAbBh"):
                    r = r.upper()
                if len(r) < width and not (dch == "Z" and pad == "-"):   # glibc: %-5Z is unpadded
                    r = ("0" if pad == "0" else " ") * (width - len(r)) + r
            out.append(r)
        else:
            pad = ""
            while k < n and format[k] in "_-0EO":
                if format[k] in "_-0":
                    pad = format[k]
                k += 1
            if k >= n:
                out.append(format[n - 1])    # the format ends inside a directive
                break
            dch = format[k]
            i = k + 1
            r = _conv(dch, t, f, zone)
            if r is None:
                r = dch                      # BSD libc drops the % and keeps the letter
            elif isinstance(r, tuple):
                if dch in "YGCy":
                    pad = ""                # BSD ignores the flags on the year's directives
                if pad == "-":
                    r = "%d" % r[0]
                else:
                    r = _pad(r[0], r[1], " " if pad == "_" else "0" if pad == "0" else r[2])
            out.append(r)
    return "".join(out)


def strptime(string, format="%a %b %d %H:%M:%S %Y"):
    """A struct_time from text in the given format, the inverse of strftime.
    A field the format does not give takes its default: 1900-01-01 00:00:00.
    tm_isdst is -1 (not known) unless %Z names a zone. CPython's parser
    (pylib/_strptime.py), in the C locale."""
    import _strptime
    return _strptime._strptime_time(string, format)


# ---- clocks -----------------------------------------------------------------------

def monotonic_ns():
    """A clock that never goes back, in nanoseconds; only differences mean anything."""
    return _c.monotonic_ns()


def monotonic():
    """A clock that never goes back, in seconds; only differences mean anything."""
    return _c.monotonic_ns() / 1e9


def perf_counter_ns():
    """The clock with the finest resolution, for timing, in nanoseconds."""
    return _c.perf_counter_ns()


def perf_counter():
    """The clock with the finest resolution, for timing, in seconds."""
    return _c.perf_counter_ns() / 1e9


def process_time_ns():
    """CPU time this process has used (user and system), in nanoseconds."""
    return _c.process_time_ns()


def process_time():
    """CPU time this process has used (user and system), in seconds."""
    return _c.process_time_ns() / 1e9


def thread_time_ns():
    """CPU time this thread has used (user and system), in nanoseconds."""
    return _c.thread_time_ns()


def thread_time():
    """CPU time this thread has used (user and system), in seconds."""
    return _c.thread_time_ns() / 1e9


class _ClockInfo:
    def __init__(self, implementation, monotonic, adjustable, resolution):
        self.implementation = implementation
        self.monotonic = monotonic
        self.adjustable = adjustable
        self.resolution = resolution

    def __repr__(self):
        # CPython's order: get_clock_info fills its namespace in this order
        # and SimpleNamespace prints insertion order (3.9 to 3.15 alike).
        return ("namespace(implementation=%r, monotonic=%r, adjustable=%r, resolution=%r)"
                % (self.implementation, self.monotonic, self.adjustable, self.resolution))


if _WIN:
    _CLOCKS = {
        "time": ("GetSystemTimePreciseAsFileTime()", False, True, 1e-07),
        "monotonic": ("QueryPerformanceCounter()", True, False, 1e-07),
        "perf_counter": ("QueryPerformanceCounter()", True, False, 1e-07),
        "process_time": ("GetProcessTimes()", True, False, 1e-07),
        "thread_time": ("GetThreadTimes()", True, False, 1e-07),
    }
else:
    _CLOCKS = {
        "time": ("clock_gettime(CLOCK_REALTIME)", False, True, 1e-09),
        "monotonic": ("clock_gettime(CLOCK_MONOTONIC)", True, False, 1e-09),
        "perf_counter": ("clock_gettime(CLOCK_MONOTONIC)", True, False, 1e-09),
        "process_time": ("clock_gettime(CLOCK_PROCESS_CPUTIME_ID)", True, False, 1e-09),
        "thread_time": ("clock_gettime(CLOCK_THREAD_CPUTIME_ID)", True, False, 1e-09),
    }
    if _DARWIN:
        # mach_absolute_time, as CPython on macOS (libfemm/py_time.cpp)
        _r = _c.monotonic_resolution()
        _CLOCKS["monotonic"] = ("mach_absolute_time()", True, False, _r)
        _CLOCKS["perf_counter"] = ("mach_absolute_time()", True, False, _r)


def get_clock_info(name):
    """How a clock is made: implementation, monotonic, adjustable, resolution."""
    if name not in _CLOCKS:
        raise ValueError("unknown clock")
    return _ClockInfo(*_CLOCKS[name])


# ---- sleep ------------------------------------------------------------------------

def sleep(secs):
    """Wait for secs seconds (a float for a fraction). The program stays
    responsive meanwhile; an interrupt ends the wait."""
    if isinstance(secs, bool) or not isinstance(secs, (int, float)):
        raise TypeError("must be real number, not %s" % type(secs).__name__)
    if secs != secs:
        raise ValueError("Invalid value NaN (not a number)")
    if secs < 0:
        raise ValueError("sleep length must be non-negative")
    if secs == float("inf"):
        raise OverflowError("timestamp too large to convert to C _PyTime_t")
    _u.sleep(secs)
