# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# _strptime.py -- the parser behind time.strptime and datetime's strptime,
# answering as CPython 3.15's does in the C locale. Written here: no CPython
# code is copied. testing/CPythonTimeTest.py replays the calls CPython's own
# test_strptime makes and compares every answer with CPython's.
#
# CPython builds one regular expression from the format and reads the fields
# from its named groups. This interpreter's re has no named groups, so the
# format becomes a list of tokens here instead, each accepting what CPython's
# expression accepts for that directive, alternatives tried in the same
# order; a small matcher walks them with backtracking, so the first way
# through the format, from the start of the text, is the match CPython finds,
# and text after it is "unconverted data".
#
# The C locale only: English names, "%a %b %d %H:%M:%S %Y" for %c, "%m/%d/%y"
# for %x, "%H:%M:%S" for %X, and no alternative digits (so %Od and the like
# match nothing, as in CPython there). %Z takes "UTC", "GMT" and the names in
# time.tzname. Digits are 0-9 only, where CPython's take other scripts' too.

import time

__all__ = []

# What \s matches in CPython: the str.isspace() characters.
_WS = (" \x09\x0a\x0d\x0b\x0c\x1c\x1d\x1e\x1f\x85\xa0\u1680\u2000"
       "\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000")
_DIG = "0123456789"

_A_WEEKDAY = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_F_WEEKDAY = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_A_MONTH = ("", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_F_MONTH = ("", "january", "february", "march", "april", "may", "june", "july", "august",
            "september", "october", "november", "december")
_AM_PM = ("am", "pm")
_LC_DATE_TIME = "%a %b %d %H:%M:%S %Y"
_LC_DATE = "%m/%d/%y"
_LC_TIME = "%H:%M:%S"
_LC_TIME_AMPM = "%I:%M:%S %p"


def _alts(spec):
    """CPython's alternation of fixed-width digit patterns -- "1[0-2]|0[1-9]"
    -- as a list of alternatives, each a list of the characters each position
    allows."""
    out = []
    for alt in spec.split("|"):
        pos, k = [], 0
        while k < len(alt):
            c = alt[k]
            if c == "\\":
                pos.append(_DIG)          # \d
                k += 2
            elif c == "[":
                e = alt.index("]", k)
                body, cs = alt[k + 1:e], ""
                m = 0
                while m < len(body):
                    if m + 2 < len(body) and body[m + 1] == "-":
                        cs += "".join(chr(x) for x in range(ord(body[m]), ord(body[m + 2]) + 1))
                        m += 3
                    else:
                        cs += body[m]
                        m += 1
                pos.append(cs)
                k = e + 1
            else:
                pos.append(c)
                k += 1
        out.append(pos)
    return out


def _names(seq):
    """CPython's __seqToRE: longest first, so a name is not cut short by one
    that begins it. None where every name is empty (the directive then
    matches nothing and records nothing)."""
    s = sorted(seq, key=len, reverse=True)
    if not s or not s[0]:
        return None
    return s


_DIGIT_RES = {
    "d": ("d", "3[0-1]|[1-2]\\d|0[1-9]|[1-9]| [1-9]"),
    "H": ("H", "2[0-3]|[0-1]\\d|\\d| \\d"),
    "k": ("H", "2[0-3]|[0-1]\\d|\\d| \\d"),
    "I": ("I", "1[0-2]|0[1-9]|[1-9]| [1-9]"),
    "l": ("I", "1[0-2]|0[1-9]|[1-9]| [1-9]"),
    "G": ("G", "\\d\\d\\d\\d"),
    "j": ("j", "36[0-6]|3[0-5]\\d|[1-2]\\d\\d|0[1-9]\\d|00[1-9]|[1-9]\\d|0[1-9]|[1-9]"),
    "m": ("m", "1[0-2]|0[1-9]|[1-9]"),
    "M": ("M", "[0-5]\\d|\\d"),
    "S": ("S", "6[0-1]|[0-5]\\d|\\d"),
    "U": ("U", "5[0-3]|[0-4]\\d|\\d"),
    "W": ("W", "5[0-3]|[0-4]\\d|\\d"),
    "w": ("w", "[0-6]"),
    "u": ("u", "[1-7]"),
    "V": ("V", "5[0-3]|0[1-9]|[1-4]\\d|\\d"),
    "y": ("y", "\\d\\d"),
    "Y": ("Y", "\\d\\d\\d\\d"),
}
_DIGIT_TOKENS = {}
for _k, (_g, _spec) in _DIGIT_RES.items():
    _DIGIT_TOKENS[_k] = ("alt", _g, _alts(_spec))
_NAME_TOKENS = {
    "A": ("names", "A", _names(_F_WEEKDAY)),
    "a": ("names", "a", _names(_A_WEEKDAY)),
    "B": ("names", "B", _names(_F_MONTH[1:])),
    "b": ("names", "b", _names(_A_MONTH[1:])),
    "p": ("names", "p", _names(_AM_PM)),
    "P": ("names", "p", _names(_AM_PM)),
    "Op": ("names", "p", _names(_AM_PM)),
}
_COMPOSITE = {"D": "%m/%d/%y", "F": "%Y-%m-%d", "T": "%H:%M:%S", "R": "%H:%M",
              "r": _LC_TIME_AMPM, "X": _LC_TIME, "x": _LC_DATE, "c": _LC_DATE_TIME}
# No alternative digits in the C locale: CPython's pattern for these is empty.
_EMPTY = ("Od", "Oe", "Om", "Ow", "Oy", "OC", "OH", "OI", "OM", "OS")


def _zones():
    tzname, daylight = time.tzname, time.daylight
    no_saving = {"utc", "gmt", tzname[0].lower()}
    has_saving = {tzname[1].lower()} if daylight else set()
    return (no_saving, has_saving), tzname, daylight


def _token(directive, zone_names):
    """The tokens for one directive, or KeyError, as CPython's TimeRE lookup."""
    if directive in _DIGIT_TOKENS:
        return [_DIGIT_TOKENS[directive]]
    if directive in _NAME_TOKENS:
        return [_NAME_TOKENS[directive]]
    if directive == "e":
        return [_DIGIT_TOKENS["d"]]
    if directive == "f":
        return [("f", "f")]
    if directive == "z":
        return [("z", "z", False)]
    if directive == ":z":
        return [("z", "colon_z", True)]
    if directive == "Z":
        nm = _names([tz for names in zone_names for tz in names])
        return [("names", "Z", nm)] if nm else []
    if directive in ("n", "t"):
        return [("ws", 0)]
    if directive == "%":
        return [("lit", "%")]
    if directive in _EMPTY:
        return []
    if directive in _COMPOSITE:
        return _pattern(_COMPOSITE[directive], zone_names)
    raise KeyError(directive)


def _pattern(format, zone_names):
    """The tokens for a format: CPython's TimeRE.pattern, the same escaping and
    the same directive syntax, read into tokens instead of a regex."""
    # Escaped as CPython escapes it, so that what follows a % is cut off
    # where CPython cuts it, and a bad directive is named as CPython names it.
    esc = []
    k, n = 0, len(format)
    while k < n:
        c = format[k]
        if c in _WS:
            while k < n and format[k] in _WS:
                k += 1
            esc.append("\\s+")
            continue
        if c in "\\.^$*+?(){}[]|":
            esc.append("\\" + c)
        elif c == "'":
            esc.append("['\u02bc]")
        else:
            esc.append(c)
        k += 1
    e = "".join(esc)
    toks = []
    year_in_format = day_d_in_format = False
    k, n = 0, len(e)
    while k < n:
        c = e[k]
        if c == "%":
            q = k + 1
            while q < n and e[q] in "-_0^#":
                q += 1
            while q < n and e[q] in _DIG:
                q += 1
            if q < n and e[q] in "OE":
                q += 1
            if q < n and e[q] in ":\\":
                q += 1
            if q < n and e[q] != "\n":
                q += 1
            directive = e[k + 1:q]
            if directive in ("Y", "y", "G"):
                year_in_format = True
            elif directive == "d":
                day_d_in_format = True
            toks.extend(_token(directive, zone_names))
            k = q
        elif c == "\\":
            if e[k + 1:k + 3] == "s+":
                toks.append(("ws", 1))
                k += 3
            else:
                toks.append(("lit", e[k + 1].lower()))
                k += 2
        elif c == "[":
            toks.append(("quote",))
            k += len("['\u02bc]")
        else:
            toks.append(("lit", c.lower()))
            k += 1
    if not year_in_format and day_d_in_format:
        raise ValueError(
            "Day of month directive '%d' may not be used without "
            "a year directive. Parsing dates involving a day of "
            "month without a year is ambiguous and fails to parse "
            "leap day. Add a year to the input and format. "
            "See https://github.com/python/cpython/issues/70647.")
    return toks


_cache = {}
_CACHE_MAX_SIZE = 5


def _compile(format):
    zone_names, tzname, daylight = _zones()
    key = (format, tzname, daylight)
    toks = _cache.get(key)
    if toks is None:
        try:
            toks = _pattern(format, zone_names)
        except KeyError as err:
            # Named as CPython names it: the directive as it stands in the
            # escaped format, less the escaping. Nothing left (a % before
            # whitespace, or at the end) is a stray %.
            bad = err.args[0].replace("\\s", "")
            if bad:
                raise ValueError("'%s' is a bad directive in format '%s'"
                                 % (bad.replace("\\", "", 1), format)) from None
            raise ValueError("stray %% in format '%s'" % format) from None
        seen = set()
        for t in toks:
            if t[0] in ("alt", "names", "f", "z"):
                if t[1] in seen:
                    import re
                    raise re.PatternError("redefinition of group name %r" % t[1])
                seen.add(t[1])
        if len(_cache) > _CACHE_MAX_SIZE:
            _cache.clear()
        _cache[key] = toks
    return toks, zone_names


def _z_ends(s, i, colon):
    """Where CPython's %z (or %:z) expression can end, in the order its
    backtracking tries them: [+-]HH:?MM(:?SS(.ffffff)?)? or Z, then nothing."""
    n = len(s)

    def dig(p):
        return p < n and s[p] in _DIG

    def sep(p):
        # where the optional (or, for %:z, required) colon can leave us
        if colon:
            return [p + 1] if p < n and s[p] == ":" else []
        return ([p + 1] if p < n and s[p] == ":" else []) + [p]

    out = []
    if i < n and s[i] in "+-" and dig(i + 1) and dig(i + 2):
        for p1 in sep(i + 3):
            if p1 < n and s[p1] in "012345" and dig(p1 + 1):
                p2 = p1 + 2
                for p3 in sep(p2):
                    if p3 < n and s[p3] in "012345" and dig(p3 + 1):
                        p4 = p3 + 2
                        if p4 < n and s[p4] == ".":
                            m = 0
                            while m < 6 and dig(p4 + 1 + m):
                                m += 1
                            for kk in range(m, 0, -1):
                                out.append(p4 + 1 + kk)
                        out.append(p4)
                out.append(p2)
    if i < n and s[i] == "Z":
        out.append(i + 1)
    return out


def _cands(t, s, i):
    """(end, captured text) for each way token t can match at s[i:], in the
    order the regular expression would try them."""
    kind = t[0]
    n = len(s)
    if kind == "lit":
        return [(i + 1, None)] if i < n and s[i].lower() == t[1] else []
    if kind == "quote":
        return [(i + 1, None)] if i < n and s[i] in "'\u02bc" else []
    if kind == "ws":
        m = i
        while m < n and s[m] in _WS:
            m += 1
        return [(e, None) for e in range(m, i + t[1] - 1, -1)]
    if kind == "alt":
        out = []
        for alt in t[2]:
            e = i + len(alt)
            if e <= n and all(s[i + q] in cs for q, cs in enumerate(alt)):
                out.append((e, s[i:e]))
        return out
    if kind == "names":
        out = []
        for nm in t[2]:
            e = i + len(nm)
            if e <= n and s[i:e].lower() == nm:
                out.append((e, s[i:e]))
        return out
    if kind == "f":
        m = 0
        while m < 6 and i + m < n and s[i + m] in _DIG:
            m += 1
        return [(i + q, s[i:i + q]) for q in range(m, 0, -1)]
    if kind == "z":
        return [(e, s[i:e]) for e in _z_ends(s, i, t[2])] + [(i, None)]
    raise ValueError(kind)


def _match(toks, k, s, i, caps):
    """The end of the first way through toks[k:] from s[i], or None; the
    groups it captured are left in caps."""
    if k == len(toks):
        return i
    t = toks[k]
    named = t[0] in ("alt", "names", "f", "z")
    for e, cap in _cands(t, s, i):
        if named:
            caps.append((t[1], cap))
        r = _match(toks, k + 1, s, e, caps)
        if r is not None:
            return r
        if named:
            caps.pop()
    return None

# ---- from the fields matched to a date ---------------------------------------
# Days are counted with time.py's own calendar arithmetic, from 1970-01-01.

def _check_date(y, m, d):
    """The ValueError datetime.date(y, m, d) would raise, if any."""
    if not 1 <= y <= 9999:
        raise ValueError("year must be in 1..9999, not %d" % y)
    if not 1 <= m <= 12:
        raise ValueError("month must be in 1..12, not %d" % m)
    last = 29 if m == 2 and time._leap(y) else (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[m - 1]
    if not 1 <= d <= last:
        raise ValueError("day %d must be in range 1..%d for month %d in year %d" % (d, last, m, y))


def _jan1(y):
    """Days from 1970 to 1 January of year y (which must be 1..9999)."""
    _check_date(y, 1, 1)
    return time._days_from_civil(y, 1, 1)


def _date_of(days):
    """The date `days` after 1970-01-01, refused outside years 1..9999."""
    if days < time._days_from_civil(1, 1, 1):
        raise ValueError("ordinal must be >= 1")
    y, m, d = time._civil_from_days(days)
    if y > 9999:
        raise ValueError("year %d is out of range" % y)
    return y, m, d


def _wday(days):
    return (days + 3) % 7                     # 1970-01-01 was a Thursday; Monday is 0


def _iso_date(year, week, day):
    """The date of ISO year/week/day (day 1 is Monday), refused as
    datetime.date.fromisocalendar refuses it."""
    if not 1 <= year <= 9999:
        raise ValueError("year must be in 1..9999, not %d" % year)
    j1 = _jan1(year)
    # Week 1 holds the year's first Thursday, so it starts on the Monday on or
    # before 4 January; a year has week 53 when it starts on a Thursday, or on
    # a Wednesday in a leap year.
    if not 1 <= week <= 52:
        w = _wday(j1)
        if not (week == 53 and (w == 3 or (w == 2 and time._leap(year)))):
            raise ValueError("Invalid week: %d" % week)
    if not 1 <= day <= 7:
        raise ValueError("Invalid weekday: %d (range is [1, 7])" % day)
    jan4 = j1 + 3
    monday1 = jan4 - _wday(jan4)
    return _date_of(monday1 + 7 * (week - 1) + day - 1)


def _yday_from_week(year, week, wday, monday_first):
    """The day of the year (1 for 1 January; 0 or less is in the year
    before) of weekday wday (Monday 0) in week `week` as %W counts weeks
    (monday_first) or %U does: week 1 begins on the year's first Monday (or
    Sunday), and the days before it are week 0."""
    first = _wday(_jan1(year))                # weekday of 1 January
    if not monday_first:                      # count the days from Sunday
        first = (first + 1) % 7
        wday = (wday + 1) % 7
    yday = 1 + wday - first + 7 * week
    # A year that starts on the week's first day has no week 0: its week 1
    # starts on 1 January. Week 0 is then read as week 1 (CPython does).
    if week and first == 0:
        yday -= 7
    return yday


def _offset(z):
    """Seconds and microseconds east of UTC from %z's text: Z, or +HHMM with
    optional seconds and fraction, colons optional but used throughout or not
    at all."""
    if z == "Z":
        return 0, 0
    sign = -1 if z[0] == "-" else 1
    body = z[1:]
    if body[2:3] == ":":
        body = body[:2] + body[3:]
        if len(body) > 4:
            if body[4] != ":":
                raise ValueError("Inconsistent use of : in %s" % z)
            body = body[:4] + body[5:]
    secs = int(body[0:2]) * 3600 + int(body[2:4]) * 60 + int(body[4:6] or 0)
    frac = body[7:]
    micro = int((frac + "000000")[:6]) if frac else 0
    return sign * secs, sign * micro


def _strptime(data_string, format="%a %b %d %H:%M:%S %Y"):
    """Parse data_string by format: ((year, month, day, hour, minute, second,
    weekday, day of year, isdst, zone name, UTC offset), microseconds, the
    offset's microseconds)."""
    for index, arg in enumerate((data_string, format)):
        if not isinstance(arg, str):
            raise TypeError("strptime() argument %d must be str, not %s" % (index, type(arg)))

    toks, zone_names = _compile(format)
    caps = []
    end = _match(toks, 0, data_string, 0, caps)
    if end is None:
        raise ValueError("time data %r does not match format %r" % (data_string, format))
    if end != len(data_string):
        rest = data_string[end:]
        for name, text in caps:
            if name == "colon_z" and text is not None and rest[0] != ":":
                raise ValueError("Missing colon in %%:z before '%s', got '%s'" % (rest, data_string))
        raise ValueError("unconverted data remains: %s" % rest)

    year = iso_year = iso_week = week = wday = yday = None
    month = day = 1
    hour = minute = second = micro = 0
    monday_first = False
    isdst = -1
    off = None
    off_us = 0
    zone = None
    pm = None
    for name, text in caps:
        if name == "p":
            pm = text.lower() == _AM_PM[1]
    # Each field in the order the format gives them; a later one overrides
    # an earlier one that sets the same thing.
    for name, text in caps:
        if text is None:                      # %z that matched nothing
            continue
        if name == "Y":
            year = int(text)
        elif name == "y":
            year = int(text)
            year += 2000 if year < 69 else 1900   # POSIX: 69-99 are 1900s
        elif name == "G":
            iso_year = int(text)
        elif name == "m":
            month = int(text)
        elif name == "B":
            month = _F_MONTH.index(text.lower())
        elif name == "b":
            month = _A_MONTH.index(text.lower())
        elif name == "d":
            day = int(text)
        elif name == "H":
            hour = int(text)
        elif name == "I":
            hour = int(text) % 12 + (12 if pm else 0)   # no %p reads as AM
        elif name == "M":
            minute = int(text)
        elif name == "S":
            second = int(text)
        elif name == "f":
            micro = int((text + "00000")[:6])
        elif name == "A":
            wday = _F_WEEKDAY.index(text.lower())
        elif name == "a":
            wday = _A_WEEKDAY.index(text.lower())
        elif name == "w":
            wday = (int(text) + 6) % 7        # %w counts from Sunday
        elif name == "u":
            wday = int(text) - 1              # %u counts from Monday, as 1
        elif name == "j":
            yday = int(text)
        elif name in ("U", "W"):
            week = int(text)
            monday_first = name == "W"
        elif name == "V":
            iso_week = int(text)
        elif name in ("z", "colon_z"):
            off, off_us = _offset(text)
        elif name == "Z":
            low = text.lower()
            if low in zone_names[0]:
                isdst = 0
            elif low in zone_names[1]:
                isdst = 1
            # A zone whose two names are the same says nothing about
            # daylight saving -- unless it is UTC or GMT.
            if (time.tzname[0] == time.tzname[1] and time.daylight
                    and low not in ("utc", "gmt")):
                isdst = -1

    # The ISO calendar's three fields go together, and with no other year.
    if iso_year is not None:
        if yday is not None:
            raise ValueError("Day of the year directive '%j' is not "
                             "compatible with ISO year directive '%G'. "
                             "Use '%Y' instead.")
        if iso_week is None or wday is None:
            raise ValueError("ISO year directive '%G' must be used with "
                             "the ISO week directive '%V' and a weekday "
                             "directive ('%A', '%a', '%w', or '%u').")
    elif iso_week is not None:
        if year is None or wday is None:
            raise ValueError("ISO week directive '%V' must be used with "
                             "the ISO year directive '%G' and a weekday "
                             "directive ('%A', '%a', '%w', or '%u').")
        raise ValueError("ISO week directive '%V' is incompatible with "
                         "the year directive '%Y'. Use the ISO year '%G' "
                         "instead.")

    # No year: 1900, but 29 February is worked out in 1904 (1900 has none)
    # and reported as 1900 afterwards.
    feb29 = year is None and month == 2 and day == 29
    if year is None:
        year = 1904 if feb29 else 1900

    if yday is None and wday is not None:
        if week is not None:
            yday = _yday_from_week(year, week, wday, monday_first)
        elif iso_year is not None:
            year, month, day = _iso_date(iso_year, iso_week, wday + 1)
        if yday is not None and yday <= 0:
            year -= 1
            yday += 366 if time._leap(year) else 365

    if yday is None:
        _check_date(year, month, day)
        yday = time._days_from_civil(year, month, day) - _jan1(year) + 1
    else:
        # A day of the year (given, or from a week) decides the date; it may
        # run past the year's end, and the date then does too.
        year, month, day = _date_of(_jan1(year) + yday - 1)
    if wday is None:
        wday = _wday(time._days_from_civil(year, month, day))
    for name, text in caps:
        if name == "Z":
            zone = text
    if feb29:
        year = 1900

    return ((year, month, day, hour, minute, second, wday, yday, isdst, zone, off),
            micro, off_us)


def _strptime_time(data_string, format="%a %b %d %H:%M:%S %Y"):
    """time.strptime: a struct_time, with tm_zone and tm_gmtoff."""
    return time.struct_time(_strptime(data_string, format)[0])


def _tz(zone, off, off_us):
    from datetime import timedelta, timezone
    delta = timedelta(seconds=off, microseconds=off_us)
    return timezone(delta, zone) if zone else timezone(delta)


def _strptime_datetime_date(cls, data_string, format="%a %b %d %Y"):
    """date.strptime."""
    return cls(*_strptime(data_string, format)[0][:3])


def _strptime_datetime_time(cls, data_string, format="%H:%M:%S"):
    """datetime.time.strptime: aware when the text gave an offset."""
    tt, micro, off_us = _strptime(data_string, format)
    if tt[10] is None:
        return cls(tt[3], tt[4], tt[5], micro)
    return cls(tt[3], tt[4], tt[5], micro, _tz(tt[9], tt[10], off_us))


def _strptime_datetime_datetime(cls, data_string, format="%a %b %d %H:%M:%S %Y"):
    """datetime.strptime: aware when the text gave an offset."""
    tt, micro, off_us = _strptime(data_string, format)
    args = tt[:6] + (micro,)
    if tt[10] is None:
        return cls(*args)
    return cls(*(args + (_tz(tt[9], tt[10], off_us),)))
