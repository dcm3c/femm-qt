# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# json -- JSON text to and from Python values, as CPython has it.
#
# Written for femm-qt against CPython 3.15's behaviour, which
# testing/JsonTest.py replays; it is not CPython's file.
#
# This SHADOWS the built-in json: python/ is on sys.path, and a module there
# wins over a built-in of the same name. The built-in is MicroPython's: four
# functions and no options, and it wrote what it could not encode as its
# repr() (a set as "{2, 1}", NaN as "nan" -- not JSON) and read things that
# are not JSON ("[1,]", "01") without complaint. It is still there as ujson,
# which femm-qt's own wire code uses where speed matters and the data is its
# own (pybridge).
#
# One difference from CPython that is not json's: this interpreter's dicts do
# not keep insertion order, so dumps() writes a dict's keys in the dict's own
# order. sort_keys=True gives a fixed one; object_pairs_hook sees the
# document's order on the way in.

from .decoder import JSONDecoder, JSONDecodeError
from .encoder import JSONEncoder

__all__ = ["dump", "dumps", "load", "loads", "JSONDecoder", "JSONDecodeError",
           "JSONEncoder"]

_default_encoder = JSONEncoder()
_default_decoder = JSONDecoder()


def dumps(obj, *, skipkeys=False, ensure_ascii=True, check_circular=True,
          allow_nan=True, cls=None, indent=None, separators=None, default=None,
          sort_keys=False, **kw):
    """obj as a JSON string. The keywords are JSONEncoder's; cls is a
    JSONEncoder subclass to use instead."""
    if (not skipkeys and ensure_ascii and check_circular and allow_nan and
            cls is None and indent is None and separators is None and
            default is None and not sort_keys and not kw):
        return _default_encoder.encode(obj)
    if cls is None:
        cls = JSONEncoder
    return cls(skipkeys=skipkeys, ensure_ascii=ensure_ascii,
               check_circular=check_circular, allow_nan=allow_nan, indent=indent,
               separators=separators, default=default, sort_keys=sort_keys,
               **kw).encode(obj)


def dump(obj, fp, *, skipkeys=False, ensure_ascii=True, check_circular=True,
         allow_nan=True, cls=None, indent=None, separators=None, default=None,
         sort_keys=False, **kw):
    """Write obj as JSON to the file fp (anything with a write() method)."""
    fp.write(dumps(obj, skipkeys=skipkeys, ensure_ascii=ensure_ascii,
                   check_circular=check_circular, allow_nan=allow_nan, cls=cls,
                   indent=indent, separators=separators, default=default,
                   sort_keys=sort_keys, **kw))


def detect_encoding(b):
    """The encoding of a JSON document given as bytes: UTF-8, -16 or -32,
    told by a byte-order mark or by where the zero bytes fall."""
    bstartswith = b.startswith
    if bstartswith((b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")):
        return "utf-32"
    if bstartswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    if bstartswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if len(b) >= 4:
        if not b[0]:
            return "utf-16-be" if b[1] else "utf-32-be"
        if not b[1]:
            return "utf-16-le" if b[2] or b[3] else "utf-32-le"
    elif len(b) == 2:
        if not b[0]:
            return "utf-16-be"
        if not b[1]:
            return "utf-16-le"
    return "utf-8"


def _decode_bytes(b, encoding):
    if encoding == "utf-8":
        return b.decode("utf-8", "surrogatepass")
    if encoding == "utf-8-sig":
        return b[3:].decode("utf-8", "surrogatepass")
    # UTF-16 and UTF-32 by hand: the interpreter decodes UTF-8 only.
    if encoding == "utf-16":
        big = b[:2] == b"\xfe\xff"
        b = b[2:]
        width = 2
    elif encoding == "utf-32":
        big = b[:4] == b"\x00\x00\xfe\xff"
        b = b[4:]
        width = 4
    else:
        big = encoding.endswith("be")
        width = 2 if encoding.startswith("utf-16") else 4
    units = []
    for i in range(0, len(b) - width + 1, width):
        chunk = b[i:i + width]
        units.append(int.from_bytes(chunk, "big" if big else "little"))
    out = []
    i = 0
    while i < len(units):
        u = units[i]
        if width == 2 and 0xD800 <= u <= 0xDBFF and i + 1 < len(units) \
                and 0xDC00 <= units[i + 1] <= 0xDFFF:
            u = 0x10000 + ((u - 0xD800) << 10) + (units[i + 1] - 0xDC00)
            i += 1
        out.append(chr(u))
        i += 1
    return "".join(out)


def loads(s, *, cls=None, object_hook=None, parse_float=None, parse_int=None,
          parse_constant=None, object_pairs_hook=None, **kw):
    """The Python value of a JSON document, given as str, bytes or
    bytearray. The keywords are JSONDecoder's; cls is a JSONDecoder subclass
    to use instead. A document that is not JSON raises JSONDecodeError."""
    if isinstance(s, str):
        if s.startswith("﻿"):
            raise JSONDecodeError("Unexpected UTF-8 BOM (decode using utf-8-sig)", s, 0)
    else:
        if not isinstance(s, (bytes, bytearray)):
            raise TypeError("the JSON object must be str, bytes or bytearray, not "
                            + type(s).__name__)
        s = _decode_bytes(bytes(s), detect_encoding(s))
    if (cls is None and object_hook is None and parse_int is None and
            parse_float is None and parse_constant is None and
            object_pairs_hook is None and not kw):
        return _default_decoder.decode(s)
    if cls is None:
        cls = JSONDecoder
    if object_hook is not None:
        kw["object_hook"] = object_hook
    if object_pairs_hook is not None:
        kw["object_pairs_hook"] = object_pairs_hook
    if parse_float is not None:
        kw["parse_float"] = parse_float
    if parse_int is not None:
        kw["parse_int"] = parse_int
    if parse_constant is not None:
        kw["parse_constant"] = parse_constant
    return cls(**kw).decode(s)


def load(fp, *, cls=None, object_hook=None, parse_float=None, parse_int=None,
         parse_constant=None, object_pairs_hook=None, **kw):
    """The Python value of the JSON document read from the file fp."""
    return loads(fp.read(), cls=cls, object_hook=object_hook,
                 parse_float=parse_float, parse_int=parse_int,
                 parse_constant=parse_constant, object_pairs_hook=object_pairs_hook,
                 **kw)
