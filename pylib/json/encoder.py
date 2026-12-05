# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# json.encoder -- Python objects to JSON text.
#
# Written for femm-qt against CPython 3.15's behaviour, which
# testing/JsonTest.py replays; it is not CPython's file. What it writes is
# CPython's text, character for character, and what it refuses it refuses
# with CPython's exception: an object that is not JSON is a TypeError, never
# its repr() written into the file.

__all__ = ["JSONEncoder"]

INFINITY = float("inf")

_ESC = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t",
        "\b": "\\b", "\f": "\\f"}


def _needs_escape(s, ascii_only):
    if '"' in s or "\\" in s or min(s) < " ":
        return True
    return ascii_only and max(s) > "~"


def py_encode_basestring(s):
    """s as a JSON string, non-ASCII characters left as they are."""
    if not s or not _needs_escape(s, False):
        return '"' + s + '"'
    out = []
    for c in s:
        e = _ESC.get(c)
        if e is not None:
            out.append(e)
        elif c < " ":
            out.append("\\u%04x" % ord(c))
        else:
            out.append(c)
    return '"' + "".join(out) + '"'


def py_encode_basestring_ascii(s):
    """s as a JSON string in ASCII: every other character as \\uXXXX, and one
    outside the first 65536 as a surrogate pair."""
    if not s or not _needs_escape(s, True):
        return '"' + s + '"'
    out = []
    for c in s:
        e = _ESC.get(c)
        if e is not None:
            out.append(e)
            continue
        n = ord(c)
        if " " <= c <= "~":
            out.append(c)
        elif n < 0x10000:
            out.append("\\u%04x" % n)
        else:
            n -= 0x10000
            out.append("\\u%04x\\u%04x" % (0xD800 | ((n >> 10) & 0x3FF), 0xDC00 | (n & 0x3FF)))
    return '"' + "".join(out) + '"'


encode_basestring = py_encode_basestring
encode_basestring_ascii = py_encode_basestring_ascii


def _float_repr(o, allow_nan):
    if o != o:
        text = "NaN"
    elif o == INFINITY:
        text = "Infinity"
    elif o == -INFINITY:
        text = "-Infinity"
    else:
        return repr(float(o))
    if not allow_nan:
        raise ValueError("Out of range float values are not JSON compliant: " + repr(o))
    return text


class JSONEncoder:
    """Writes Python values as JSON text.

    dict, list, tuple, str, int, float, True, False and None are written as
    JSON; anything else is passed to default(), whose result is written in
    its place (the default default() raises TypeError).

    skipkeys: leave out a dict item whose key is not a str, int, float, bool
    or None, instead of raising TypeError. ensure_ascii: escape every
    non-ASCII character. check_circular: raise ValueError for a container
    that contains itself. allow_nan: write NaN and the infinities, which JSON
    itself does not have. sort_keys: write each dict's items in key order.
    indent: put each item on its own line, indented by that many spaces (or
    by that string). separators: the (item, key) separators, by default
    (', ', ': '), or (',', ': ') with an indent."""

    item_separator = ", "
    key_separator = ": "

    def __init__(self, *, skipkeys=False, ensure_ascii=True, check_circular=True,
                 allow_nan=True, sort_keys=False, indent=None, separators=None,
                 default=None):
        self.skipkeys = skipkeys
        self.ensure_ascii = ensure_ascii
        self.check_circular = check_circular
        self.allow_nan = allow_nan
        self.sort_keys = sort_keys
        self.indent = indent
        if separators is not None:
            self.item_separator, self.key_separator = separators
        elif indent is not None:
            self.item_separator = ","
        if default is not None:
            self.default = default

    def default(self, o):
        """Called for an object the encoder cannot write; return something it
        can, or raise TypeError (which is what this one does)."""
        raise TypeError("Object of type %s is not JSON serializable" % type(o).__name__)

    def encode(self, o):
        """The JSON text of o, as one string."""
        if isinstance(o, str):
            if self.ensure_ascii:
                return encode_basestring_ascii(o)
            return encode_basestring(o)
        return "".join(self.iterencode(o, _one_shot=True))

    def iterencode(self, o, _one_shot=False):
        """The JSON text of o, in pieces."""
        chunks = []
        _Writer(self, chunks).value(o, 0)
        return chunks


class _Writer:
    def __init__(self, enc, out):
        self.enc = enc
        self.out = out
        self.markers = {} if enc.check_circular else None
        self.string = encode_basestring_ascii if enc.ensure_ascii else encode_basestring
        indent = enc.indent
        if indent is not None and not isinstance(indent, str):
            indent = " " * indent
        self.indent = indent

    def _mark(self, o):
        if self.markers is None:
            return None
        k = id(o)
        if k in self.markers:
            raise ValueError("Circular reference detected")
        self.markers[k] = o
        return k

    def _unmark(self, k):
        if k is not None:
            del self.markers[k]

    def value(self, o, level):
        out = self.out
        if isinstance(o, str):
            out.append(self.string(o))
        elif o is None:
            out.append("null")
        elif o is True:
            out.append("true")
        elif o is False:
            out.append("false")
        elif isinstance(o, int):
            out.append(repr(int(o)))
        elif isinstance(o, float):
            out.append(_float_repr(o, self.enc.allow_nan))
        elif isinstance(o, (list, tuple)):
            self.array(o, level)
        elif isinstance(o, dict):
            self.object(o, level)
        else:
            k = self._mark(o)
            self.value(self.enc.default(o), level)
            self._unmark(k)

    def _newline(self, level):
        return "\n" + self.indent * level

    def array(self, lst, level):
        out = self.out
        if not lst:
            out.append("[]")
            return
        k = self._mark(lst)
        out.append("[")
        if self.indent is not None:
            level += 1
            sep = self.enc.item_separator + self._newline(level)
            out.append(self._newline(level))
        else:
            sep = self.enc.item_separator
        first = True
        for v in lst:
            if not first:
                out.append(sep)
            first = False
            self.value(v, level)
        if self.indent is not None:
            level -= 1
            out.append(self._newline(level))
        out.append("]")
        self._unmark(k)

    def _key(self, key):
        if isinstance(key, str):
            return key
        if isinstance(key, float):
            return _float_repr(key, self.enc.allow_nan)
        if key is True:
            return "true"
        if key is False:
            return "false"
        if key is None:
            return "null"
        if isinstance(key, int):
            return repr(int(key))
        if self.enc.skipkeys:
            return None
        raise TypeError("keys must be str, int, float, bool or None, not %s" % type(key).__name__)

    def object(self, dct, level):
        out = self.out
        if not dct:
            out.append("{}")
            return
        k = self._mark(dct)
        out.append("{")
        if self.indent is not None:
            level += 1
            sep = self.enc.item_separator + self._newline(level)
            out.append(self._newline(level))
        else:
            sep = self.enc.item_separator
        items = list(dct.items())
        if self.enc.sort_keys:
            items = sorted(items, key=lambda kv: kv[0])
        first = True
        for key, v in items:
            ks = self._key(key)
            if ks is None:
                continue
            if not first:
                out.append(sep)
            first = False
            out.append(self.string(ks))
            out.append(self.enc.key_separator)
            self.value(v, level)
        if self.indent is not None:
            level -= 1
            out.append(self._newline(level))
        out.append("}")
        self._unmark(k)
