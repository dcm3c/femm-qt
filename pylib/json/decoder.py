# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# json.decoder -- JSON text to Python objects.
#
# Written for femm-qt against CPython 3.15's behaviour, which
# testing/JsonTest.py replays; it is not CPython's file. It accepts exactly
# the JSON that CPython's decoder accepts (RFC 8259, plus NaN, Infinity and
# -Infinity), and refuses the rest with the same message at the same place.
#
# The scanner works on the document's UTF-8 bytes, not on the str. This
# interpreter keeps a str as UTF-8 and finds its i-th character by walking
# from the start, so s[i] on a long string costs time in proportion to i,
# and a scanner that indexes a str is quadratic: 2.5 MB took minutes. A
# byte is reached at once. Positions are byte offsets inside, and turned
# into character positions only for an error.

__all__ = ["JSONDecoder", "JSONDecodeError"]


class JSONDecodeError(ValueError):
    """A JSON document that could not be read. Besides the message: msg, the
    reason alone; doc, the text; pos, where it went wrong; and lineno and
    colno, the same place as a line and column, both counted from 1."""

    def __init__(self, msg, doc, pos):
        lineno = doc.count("\n", 0, pos) + 1
        colno = pos - doc.rfind("\n", 0, pos)
        errmsg = "%s: line %d column %d (char %d)" % (msg, lineno, colno, pos)
        super().__init__(errmsg)
        self.msg = msg
        self.doc = doc
        self.pos = pos
        self.lineno = lineno
        self.colno = colno

    def __reduce__(self):
        return self.__class__, (self.msg, self.doc, self.pos)


class _Fail(Exception):
    """An error at a byte offset, made into a JSONDecodeError by the caller,
    which has the str."""

    def __init__(self, msg, pos):
        super().__init__(msg)
        self.msg = msg
        self.pos = pos


class _NoValue(Exception):
    def __init__(self, pos):
        super().__init__(pos)
        self.pos = pos


_SPACE, _TAB, _LF, _CR = 32, 9, 10, 13
_QUOTE, _BSLASH = 34, 92
_CONSTANTS = {"-Infinity": float("-inf"), "Infinity": float("inf"), "NaN": float("nan")}
_BACKSLASH = {34: '"', 92: "\\", 47: "/", 98: "\b", 102: "\f", 110: "\n", 114: "\r", 116: "\t"}
_HEXDIGITS = b"0123456789abcdefABCDEF"


def _skip(b, i):
    n = len(b)
    while i < n:
        c = b[i]
        if c != _SPACE and c != _LF and c != _CR and c != _TAB:
            break
        i += 1
    return i


def _hex4(b, pos):
    """The value of the four hex digits after the \\u whose u is at b[pos]."""
    esc = b[pos + 1:pos + 5]
    if len(esc) == 4 and esc[1] not in (120, 88):     # not 'x' or 'X'
        for c in esc:
            if c not in _HEXDIGITS:
                break
        else:
            return int(esc.decode(), 16)
    raise _Fail("Invalid \\uXXXX escape", pos)


def _string(b, end, strict):
    """The string whose opening quote is at b[end-1]; returns (str, offset
    after the closing quote)."""
    begin = end - 1
    chunks = []
    n = len(b)
    while True:
        q = b.find(b'"', end)
        if q < 0:
            raise _Fail("Unterminated string starting at", begin)
        bs = b.find(b"\\", end, q)
        stop = bs if bs >= 0 else q
        if stop > end:
            run = b[end:stop]
            if strict and min(run) < 32:
                for k in range(len(run)):
                    if run[k] < 32:
                        raise _Fail("Invalid control character at", end + k)
            chunks.append(run.decode("utf-8", "surrogatepass"))
        if bs < 0:
            return "".join(chunks), q + 1
        end = stop + 1
        if end >= n:
            raise _Fail("Unterminated string starting at", begin)
        esc = b[end]
        if esc != 117:                                  # not 'u'
            ch = _BACKSLASH.get(esc)
            if ch is None:
                raise _Fail("Invalid \\escape", end - 1)
            chunks.append(ch)
            end += 1
            continue
        uni = _hex4(b, end)
        end += 5
        if 0xD800 <= uni <= 0xDBFF and b[end:end + 2] == b"\\u":
            uni2 = _hex4(b, end + 1)
            if 0xDC00 <= uni2 <= 0xDFFF:
                uni = 0x10000 + (((uni - 0xD800) << 10) | (uni2 - 0xDC00))
                end += 6
        chunks.append(chr(uni))


def _number(b, i):
    """The extent of the number starting at b[i]: (end, is_integer), or None
    if b[i] does not start one."""
    n = len(b)
    j = i
    if j < n and b[j] == 45:                            # '-'
        j += 1
    if j >= n or not 48 <= b[j] <= 57:
        return None
    if b[j] == 48:                                      # a leading 0 stands alone
        j += 1
    else:
        while j < n and 48 <= b[j] <= 57:
            j += 1
    integer = True
    if j + 1 < n and b[j] == 46 and 48 <= b[j + 1] <= 57:     # '.' and a digit
        integer = False
        j += 2
        while j < n and 48 <= b[j] <= 57:
            j += 1
    if j < n and (b[j] == 101 or b[j] == 69):           # 'e' or 'E'
        k = j + 1
        if k < n and (b[k] == 43 or b[k] == 45):
            k += 1
        if k < n and 48 <= b[k] <= 57:
            integer = False
            j = k + 1
            while j < n and 48 <= b[j] <= 57:
                j += 1
    return j, integer


class _Scanner:
    def __init__(self, decoder):
        self.strict = decoder.strict
        self.object_hook = decoder.object_hook
        self.object_pairs_hook = decoder.object_pairs_hook
        self.parse_float = decoder.parse_float
        self.parse_int = decoder.parse_int
        self.parse_constant = decoder.parse_constant

    def value(self, b, i):
        """The value starting at b[i] (no whitespace before it); returns
        (value, offset after it)."""
        if i >= len(b):
            raise _NoValue(i)
        c = b[i]
        if c == _QUOTE:
            return _string(b, i + 1, self.strict)
        if c == 123:                                    # '{'
            return self.object(b, i + 1)
        if c == 91:                                     # '['
            return self.array(b, i + 1)
        if c == 110 and b[i:i + 4] == b"null":
            return None, i + 4
        if c == 116 and b[i:i + 4] == b"true":
            return True, i + 4
        if c == 102 and b[i:i + 5] == b"false":
            return False, i + 5
        num = _number(b, i)
        if num is not None:
            end, integer = num
            text = b[i:end].decode("utf-8", "surrogatepass")
            if integer:
                return self.parse_int(text), end
            return self.parse_float(text), end
        if c == 78 and b[i:i + 3] == b"NaN":
            return self.parse_constant("NaN"), i + 3
        if c == 73 and b[i:i + 8] == b"Infinity":
            return self.parse_constant("Infinity"), i + 8
        if c == 45 and b[i:i + 9] == b"-Infinity":
            return self.parse_constant("-Infinity"), i + 9
        raise _NoValue(i)

    def _member(self, b, i):
        try:
            return self.value(b, i)
        except _NoValue as e:
            raise _Fail("Expecting value", e.pos) from None

    def object(self, b, end):
        pairs = []
        end = _skip(b, end)
        nextchar = b[end:end + 1]
        if nextchar != b'"':
            if nextchar == b"}":
                return self._finish_object(pairs), end + 1
            raise _Fail("Expecting property name enclosed in double quotes", end)
        end += 1
        while True:
            key, end = _string(b, end, self.strict)
            end = _skip(b, end)
            if b[end:end + 1] != b":":
                raise _Fail("Expecting ':' delimiter", end)
            end = _skip(b, end + 1)
            value, end = self._member(b, end)
            pairs.append((key, value))
            end = _skip(b, end)
            nextchar = b[end:end + 1]
            end += 1
            if nextchar == b"}":
                break
            if nextchar != b",":
                raise _Fail("Expecting ',' delimiter", end - 1)
            comma = end - 1
            end = _skip(b, end)
            nextchar = b[end:end + 1]
            end += 1
            if nextchar != b'"':
                if nextchar == b"}":
                    raise _Fail("Illegal trailing comma before end of object", comma)
                raise _Fail("Expecting property name enclosed in double quotes", end - 1)
        return self._finish_object(pairs), end

    def _finish_object(self, pairs):
        if self.object_pairs_hook is not None:
            return self.object_pairs_hook(pairs)
        d = {}
        for k, v in pairs:
            d[k] = v
        if self.object_hook is not None:
            return self.object_hook(d)
        return d

    def array(self, b, end):
        values = []
        end = _skip(b, end)
        if b[end:end + 1] == b"]":
            return values, end + 1
        while True:
            value, end = self._member(b, end)
            values.append(value)
            end = _skip(b, end)
            nextchar = b[end:end + 1]
            end += 1
            if nextchar == b"]":
                break
            if nextchar != b",":
                raise _Fail("Expecting ',' delimiter", end - 1)
            comma = end - 1
            end = _skip(b, end)
            if b[end:end + 1] == b"]":
                raise _Fail("Illegal trailing comma before end of array", comma)
        return values, end


def _charpos(b, pos):
    """The character position of byte offset pos."""
    return len(b[:pos].decode("utf-8", "surrogatepass"))


class JSONDecoder:
    """Reads JSON text.

    object_hook, if given, is called with each object read (a dict) and its
    result used in its place; object_pairs_hook, with the object's (key,
    value) pairs in the document's order, and takes priority. parse_float,
    parse_int and parse_constant are called with the text of each number of
    that kind, and with "NaN", "Infinity" or "-Infinity". With strict false,
    control characters are allowed inside strings."""

    def __init__(self, *, object_hook=None, parse_float=None, parse_int=None,
                 parse_constant=None, strict=True, object_pairs_hook=None):
        self.object_hook = object_hook
        self.parse_float = parse_float or float
        self.parse_int = parse_int or int
        self.parse_constant = parse_constant or _CONSTANTS.__getitem__
        self.strict = strict
        self.object_pairs_hook = object_pairs_hook
        self._scanner = _Scanner(self)

    def decode(self, s):
        """The Python value of the JSON document s. Whitespace around it is
        allowed; anything else after it is an error."""
        b = s.encode("utf-8", "surrogatepass")
        try:
            try:
                obj, end = self._scanner.value(b, _skip(b, 0))
            except _NoValue as e:
                raise _Fail("Expecting value", e.pos) from None
            end = _skip(b, end)
            if end != len(b):
                raise _Fail("Extra data", end)
        except _Fail as e:
            raise JSONDecodeError(e.msg, s, _charpos(b, e.pos)) from None
        return obj

    def raw_decode(self, s, idx=0):
        """The value starting at s[idx], and the index after it -- for a
        document with something else after the JSON."""
        if idx < 0:
            raise ValueError("idx cannot be negative")
        if idx >= len(s):
            raise JSONDecodeError("Expecting value", s, idx)
        b = s.encode("utf-8", "surrogatepass")
        start = len(s[:idx].encode("utf-8", "surrogatepass"))
        try:
            try:
                obj, end = self._scanner.value(b, start)
            except _NoValue as e:
                raise _Fail("Expecting value", e.pos) from None
        except _Fail as e:
            raise JSONDecodeError(e.msg, s, _charpos(b, e.pos) if e.pos <= len(b) else idx) from None
        return obj, _charpos(b, end)
