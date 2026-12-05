# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# re -- regular expressions, through the interpreter's small engine, with
# every gap that would give a WRONG answer either closed or refused.
#
# This SHADOWS the built-in `re`: `python/` is on sys.path and a module there
# wins over a built-in of the same name. The engine is still the C one,
# MicroPython's re1.5, reached here as `ure`; this file translates each
# pattern into one the engine reads as CPython would read the original, and
# gives the results CPython's Pattern and Match objects.
#
# The engine works on bytes, not characters: "." took one byte of an "Ä",
# a class could not hold one, and "Ä+" repeated only its last byte. So the
# translation is to a bytes pattern that works on whole UTF-8 characters,
# matched against the text's UTF-8, with positions turned back into
# characters. Also translated (1 Dec 2026): \t \n \x41 Ä and the rest
# (the engine read them as a letter); "." no longer matching a newline;
# "$" matching before a final newline (a line read from a file ends in one);
# {m,n} (the engine read "{" as a character, and matched nothing);
# re.IGNORECASE, re.DOTALL, re.VERBOSE and re.ASCII.
#
# What the engine cannot do is refused when the pattern is compiled, with an
# error saying so, never accepted and then wrong: \b \B \A \Z, back-references,
# named groups, lookahead and lookbehind, and re.MULTILINE.
#
# Two differences remain that this cannot fix: \w, \d and \s are ASCII only
# (as with re.ASCII in CPython), and after an empty match a lazy pattern that
# could also match a character there ("a??") moves on rather than taking it.
import ure as _engine

__all__ = ["compile", "match", "search", "fullmatch", "sub", "subn", "split",
           "findall", "finditer", "escape", "purge", "error", "PatternError",
           "Pattern", "Match", "A", "ASCII", "I", "IGNORECASE", "L", "LOCALE",
           "M", "MULTILINE", "S", "DOTALL", "U", "UNICODE", "X", "VERBOSE",
           "NOFLAG"]


class PatternError(ValueError):
    """A pattern that cannot be compiled: msg says why, pattern is the
    pattern, and pos (where known) the place in it.

    A ValueError as well (CPython's is an Exception only): the engine raised
    ValueError, and code written for MicroPython catches that -- the vendored
    fnmatch does, to fall back to a simpler pattern. `except re.error` works
    as in CPython."""

    def __init__(self, msg, pattern=None, pos=None):
        if pos is not None:
            msg2 = "%s at position %d" % (msg, pos)
        else:
            msg2 = msg
        super().__init__(msg2)
        self.msg = msg
        self.pattern = pattern
        self.pos = pos
        if pattern is not None and pos is not None:
            text = pattern if isinstance(pattern, str) else pattern.decode("latin-1")
            self.lineno = text.count("\n", 0, pos) + 1
            self.colno = pos - text.rfind("\n", 0, pos)
        else:
            self.lineno = self.colno = None


error = PatternError

NOFLAG = 0
I = IGNORECASE = 2
L = LOCALE = 4
M = MULTILINE = 8
S = DOTALL = 16
U = UNICODE = 32
X = VERBOSE = 64
A = ASCII = 256
_FLAG_NAMES = ((IGNORECASE, "re.IGNORECASE"), (LOCALE, "re.LOCALE"), (MULTILINE, "re.MULTILINE"),
               (DOTALL, "re.DOTALL"), (UNICODE, "re.UNICODE"), (VERBOSE, "re.VERBOSE"),
               (ASCII, "re.ASCII"))

_MAX_REPEAT = 1000          # a single {n}
_MAX_EXPANSION = 20000      # the whole rewritten pattern


# ---------------------------------------------------------------------------
# {m,n} -> repeated atoms
# ---------------------------------------------------------------------------

def _atom_start(pat, end):
    """Index where the atom ending at `end` (exclusive) begins, or -1.

    Walks BACKWARDS from the quantifier, because that is the only direction in
    which "the thing being repeated" is defined: a group, a character class, an
    escape, or one plain character.
    """
    if end <= 0:
        return -1
    i = end - 1
    ch = pat[i]

    if ch == ")":
        depth = 0
        while i >= 0:
            c = pat[i]
            if c == ")" and not _escaped(pat, i):
                depth += 1
            elif c == "(" and not _escaped(pat, i):
                depth -= 1
                if depth == 0:
                    return i
            i -= 1
        return -1

    if ch == "]":
        while i >= 0:
            if pat[i] == "[" and not _escaped(pat, i):
                return i
            i -= 1
        return -1

    if _escaped(pat, i):        # the char is the tail of an escape like \d
        return i - 1
    return i


def _escaped(pat, i):
    """True if pat[i] is preceded by an odd number of backslashes."""
    n = 0
    j = i - 1
    while j >= 0 and pat[j] == "\\":
        n += 1
        j -= 1
    return n % 2 == 1


def _read_quantifier(pat, i):
    """Parse `{m}`, `{m,}` or `{m,n}` at pat[i]; return (m, n, end) or None.

    None means "not a quantifier", and the brace is then left alone as a
    literal -- which is what CPython does with, say, `a{foo}`.
    """
    j = i + 1
    lo = ""
    while j < len(pat) and "0" <= pat[j] <= "9":
        lo += pat[j]
        j += 1
    if not lo:
        return None
    if j < len(pat) and pat[j] == "}":
        return int(lo), int(lo), j + 1
    if j >= len(pat) or pat[j] != ",":
        return None
    j += 1
    hi = ""
    while j < len(pat) and "0" <= pat[j] <= "9":
        hi += pat[j]
        j += 1
    if j >= len(pat) or pat[j] != "}":
        return None
    return int(lo), (int(hi) if hi else None), j + 1


def expand_braces(pat):
    """Rewrite every `x{m,n}` as repeated atoms. Exposed for testing."""
    out = []
    i = 0
    n = len(pat)
    in_class = False
    _just_expanded = False      # was the last thing emitted a {m,n} expansion?
    while i < n:
        ch = pat[i]

        if ch == "\\" and i + 1 < n:        # an escape is two characters
            out.append(pat[i:i + 2])
            _just_expanded = False
            i += 2
            continue
        if in_class:
            out.append(ch)
            if ch == "]":
                in_class = False
            i += 1
            continue
        if ch == "[":
            out.append(ch)
            in_class = True
            i += 1
            continue
        if ch != "{":
            out.append(ch)
            _just_expanded = False
            i += 1
            continue

        q = _read_quantifier(pat, i)
        if q is None:
            out.append(ch)                  # not a quantifier: a literal brace
            _just_expanded = False
            i += 1
            continue
        lo, hi, end = q

        built = "".join(out)
        start = _atom_start(built, len(built))
        # A well-formed quantifier with nothing before it is an ERROR in
        # CPython, not a literal -- only MALFORMED ones (a{foo}) are literal,
        # and those never get here because _read_quantifier returned None.
        if start < 0:
            raise error("nothing to repeat at position %d" % i)
        atom = built[start:]

        # `a{1}{2}` and `a*{2}` are "multiple repeat" in CPython. After an
        # expansion the atom would be the previous repetition, and after `*`
        # or `+` it would be the quantifier character itself -- both nonsense,
        # so refuse them the way CPython does rather than inventing a meaning.
        if atom in ("*", "+", "?") or _just_expanded:
            raise error("multiple repeat at position %d" % i)

        # A CAPTURING group cannot be expanded without changing what .group(k)
        # and \1 refer to -- CPython keeps one group that holds the LAST
        # repetition, and no arrangement of copies reproduces that. Say so
        # rather than quietly renumbering the groups.
        if atom.startswith("(") and not atom.startswith("(?"):
            raise error("cannot repeat a capturing group with {%s}: write "
                        "(?:...) instead of (...), or repeat it by hand"
                        % pat[i + 1:end - 1])

        if lo > _MAX_REPEAT or (hi is not None and hi > _MAX_REPEAT):
            raise error("repeat count above %d in %r" % (_MAX_REPEAT, pat))

        out = [built[:start]]

        if hi is None:                      # {m,}
            if lo == 0:
                out.append(atom + "*")
            else:
                out.append(atom * (lo - 1) + atom + "+")
        elif hi == lo:                      # {m}
            out.append(atom * lo)
        else:                               # {m,n}
            if hi < lo:
                raise error("min repeat greater than max repeat in %r" % pat)
            out.append(atom * lo + (atom + "?") * (hi - lo))

        if sum(len(s) for s in out) > _MAX_EXPANSION:
            raise error("pattern expands beyond %d characters: %r"
                        % (_MAX_EXPANSION, pat))
        _just_expanded = True
        i = end
    return "".join(out)




# ---------------------------------------------------------------------------
# the translation
# ---------------------------------------------------------------------------

# What the engine reads after a backslash as the character itself.
_SPECIAL_B = b"()[]{}?*+|^$\\.-#&~ "
_FLAG_LETTERS = {"a": ASCII, "i": IGNORECASE, "L": LOCALE, "m": MULTILINE, "s": DOTALL,
                 "u": UNICODE, "x": VERBOSE}
_HEX = "0123456789abcdefABCDEF"
_OCT = "01234567"
_CTRL = {"a": "\a", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}


def _other_case(c):
    """The other case of a letter (Latin-1, Latin Extended-A, Greek and
    Cyrillic, which covers the languages FEMM's users write), or None."""
    o = ord(c)
    if o < 128:
        if "a" <= c <= "z":
            return chr(o - 32)
        if "A" <= c <= "Z":
            return chr(o + 32)
        return None
    if 0xC0 <= o <= 0xDE and o != 0xD7:
        return chr(o + 32)
    if 0xE0 <= o <= 0xFE and o != 0xF7:
        return chr(o - 32)
    if o == 0xFF:
        return chr(0x178)
    if o == 0x178:
        return chr(0xFF)
    if 0x100 <= o <= 0x137 or 0x14A <= o <= 0x177:
        return chr(o + 1) if o % 2 == 0 else chr(o - 1)
    if 0x139 <= o <= 0x148 or 0x179 <= o <= 0x17E:
        return chr(o + 1) if o % 2 == 1 else chr(o - 1)
    if 0x391 <= o <= 0x3A9 and o != 0x3A2:
        return chr(o + 32)
    if 0x3B1 <= o <= 0x3C9 and o != 0x3C2:
        return chr(o - 32)
    if 0x410 <= o <= 0x42F:
        return chr(o + 32)
    if 0x430 <= o <= 0x44F:
        return chr(o - 32)
    if 0x400 <= o <= 0x40F:
        return chr(o + 80)
    if 0x450 <= o <= 0x45F:
        return chr(o - 80)
    return None


def _verbose(p):
    """re.VERBOSE: whitespace and #-comments out, outside classes."""
    out = []
    i = 0
    n = len(p)
    in_class = False
    while i < n:
        c = p[i]
        if c == "\\" and i + 1 < n:
            out.append(p[i:i + 2])
            i += 2
            continue
        if in_class:
            if c == "]":
                in_class = False
            out.append(c)
        elif c == "[":
            in_class = True
            out.append(c)
            if i + 1 < n and p[i + 1] == "^":
                out.append("^")
                i += 1
            if i + 1 < n and p[i + 1] == "]":
                out.append("]")
                i += 1
        elif c in " \t\n\r\f\v":
            pass
        elif c == "#":
            while i < n and p[i] != "\n":
                i += 1
        else:
            out.append(c)
        i += 1
    return "".join(out)




# ---------------------------------------------------------------------------
# sets of characters, as byte patterns over their UTF-8
# ---------------------------------------------------------------------------
#
# A class, ".", \w and the rest are each a set of characters (code points).
# The engine sees bytes, so a set becomes an alternation of byte sequences:
# the ASCII members as one class, and each run of non-ASCII members as the
# byte ranges its UTF-8 occupies. The C engine reads a pattern as a C string,
# so a NUL byte cannot appear in one; a set holding NUL is written as the
# complement of what it lacks ([^...]).

_MAXCP = 0x10FFFF
_ALL = ((0, _MAXCP),)

# \w for text, as CPython's: the ASCII ones, and these. The two-byte region
# (U+0080 to U+07FF: Latin, Greek, Cyrillic, Armenian, Hebrew, Arabic) is
# exact, from CPython 3.15's Unicode data; beyond it, the kana, CJK and Hangul
# blocks and the fullwidth letters and digits.
_WORD_HIGH = ((0xAA, 0xAA), (0xB2, 0xB3), (0xB5, 0xB5), (0xB9, 0xBA), (0xBC, 0xBE),
              (0xC0, 0xD6), (0xD8, 0xF6), (0xF8, 0x2C1), (0x2C6, 0x2D1), (0x2E0, 0x2E4),
              (0x2EC, 0x2EC), (0x2EE, 0x2EE), (0x370, 0x374), (0x376, 0x377),
              (0x37A, 0x37D), (0x37F, 0x37F), (0x386, 0x386), (0x388, 0x38A),
              (0x38C, 0x38C), (0x38E, 0x3A1), (0x3A3, 0x3F5), (0x3F7, 0x481),
              (0x48A, 0x52F), (0x531, 0x556), (0x559, 0x559), (0x560, 0x588),
              (0x5D0, 0x5EA), (0x5EF, 0x5F2), (0x620, 0x64A), (0x660, 0x669),
              (0x66E, 0x66F), (0x671, 0x6D3), (0x6D5, 0x6D5), (0x6E5, 0x6E6),
              (0x6EE, 0x6FC), (0x6FF, 0x6FF), (0x710, 0x710), (0x712, 0x72F),
              (0x74D, 0x7A5), (0x7B1, 0x7B1), (0x7C0, 0x7EA), (0x7F4, 0x7F5),
              (0x7FA, 0x7FA), (0x3041, 0x3096), (0x30A1, 0x30FA), (0x3400, 0x4DBF),
              (0x4E00, 0x9FFF), (0xAC00, 0xD7A3), (0xFF10, 0xFF19), (0xFF21, 0xFF3A),
              (0xFF41, 0xFF5A))
_DIGIT = ((0x30, 0x39),)
# \s for text, as CPython's, exactly
_SPACE = ((0x09, 0x0D), (0x1C, 0x20), (0x85, 0x85), (0xA0, 0xA0), (0x1680, 0x1680),
          (0x2000, 0x200A), (0x2028, 0x2029), (0x202F, 0x202F), (0x205F, 0x205F),
          (0x3000, 0x3000))
_SPACE_ASCII = ((0x09, 0x0D), (0x20, 0x20))
_WORD_ASCII = ((0x30, 0x39), (0x41, 0x5A), (0x5F, 0x5F), (0x61, 0x7A))


def _merge(rs):
    rs = sorted(rs)
    out = []
    for a, b in rs:
        if out and a <= out[-1][1] + 1:
            if b > out[-1][1]:
                out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def _complement(rs, top):
    out = []
    nxt = 0
    for a, b in _merge(rs):
        if a > nxt:
            out.append((nxt, a - 1))
        nxt = b + 1
    if nxt <= top:
        out.append((nxt, top))
    return out


def _utf8(cp):
    if cp < 0x80:
        return bytes([cp])
    if cp < 0x800:
        return bytes([0xC0 | (cp >> 6), 0x80 | (cp & 0x3F)])
    if cp < 0x10000:
        return bytes([0xE0 | (cp >> 12), 0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F)])
    return bytes([0xF0 | (cp >> 18), 0x80 | ((cp >> 12) & 0x3F), 0x80 | ((cp >> 6) & 0x3F),
                  0x80 | (cp & 0x3F)])


def _utf8_ranges(lo, hi, out):
    """Split lo..hi (code points, all needing two bytes or more) into runs
    whose UTF-8 is a fixed byte range at each position; append each as
    (first bytes, last bytes)."""
    for top in (0x7FF, 0xFFFF):
        if lo <= top < hi:
            _utf8_ranges(lo, top, out)
            _utf8_ranges(top + 1, hi, out)
            return
    n = len(_utf8(lo))
    for i in range(1, n):
        m = (1 << (6 * i)) - 1
        if (lo & ~m) != (hi & ~m):
            if lo & m:
                _utf8_ranges(lo, lo | m, out)
                _utf8_ranges((lo | m) + 1, hi, out)
                return
            if (hi & m) != m:
                _utf8_ranges(lo, (hi & ~m) - 1, out)
                _utf8_ranges(hi & ~m, hi, out)
                return
    out.append((_utf8(lo), _utf8(hi)))


def _byte_esc(b):
    if b in b"]\\^-":
        return b"\\" + bytes([b])
    return bytes([b])


def _byte_class(rs, top):
    """A class for byte values rs (within 0..top), never holding a NUL."""
    rs = _merge(rs)
    if rs == [(0, 255)]:
        return b"(?:.|\n)"
    if rs and rs[0][0] == 0:
        rs = _complement(rs, 255)
        neg = b"^"
    else:
        neg = b""
    body = b"".join(_byte_esc(a) if a == b else _byte_esc(a) + b"-" + _byte_esc(b)
                    for a, b in rs)
    if not neg and len(rs) == 1 and rs[0][0] == rs[0][1]:
        b = rs[0][0]
        return b"\\" + bytes([b]) if bytes([b]) in _SPECIAL_B else bytes([b])
    return b"[" + neg + body + b"]"


_MB = b"[\xc0-\xff][\x80-\xbf]+"


def _set_pattern(rs, is_bytes):
    """A set of code points (or bytes) as a pattern the engine reads."""
    rs = _merge(rs)
    if is_bytes:
        rs = [(a, min(b, 255)) for a, b in rs if a <= 255]
        if not rs:
            raise PatternError("an empty character class")
        return _byte_class(rs, 255)
    low = [(a, min(b, 0x7F)) for a, b in rs if a <= 0x7F]
    high = [(max(a, 0x80), b) for a, b in rs if b >= 0x80]
    parts = []
    if low:
        # (a set holding NUL comes back as [^...] over all 256 bytes, so it
        # already keeps out the bytes of a longer character)
        parts.append(_byte_class(low, 0x7F))
    if high:
        if high == [(0x80, _MAXCP)]:
            parts.append(_MB)
        else:
            seqs = []
            for a, b in high:
                _utf8_ranges(a, b, seqs)
            for blo, bhi in seqs:
                piece = []
                for k in range(len(blo)):
                    if blo[k] == bhi[k]:
                        piece.append(bytes([blo[k]]))
                    else:
                        piece.append(b"[" + bytes([blo[k]]) + b"-" + bytes([bhi[k]]) + b"]")
                parts.append(b"".join(piece))
    if not parts:
        raise PatternError("an empty character class")
    if len(parts) == 1 and not high:
        return parts[0]
    # grouped, so a quantifier after it repeats the whole character
    return b"(?:" + b"|".join(parts) + b")"


def _fold(rs, is_bytes):
    """re.IGNORECASE: a set with the other case of each of its letters."""
    extra = []
    for a, b in rs:
        for base, other in ((0x61, 0x41), (0x41, 0x61)):
            s, e = max(a, base), min(b, base + 25)
            if s <= e:
                extra.append((s - base + other, e - base + other))
        if b >= 0x80 and not is_bytes:
            lo, hi = max(a, 0x80), min(b, 0x52F)
            if hi - lo <= 4000:
                for cp in range(lo, hi + 1):
                    o = _other_case(chr(cp))
                    if o is not None:
                        extra.append((ord(o), ord(o)))
        elif b >= 0x80 and is_bytes:
            lo, hi = max(a, 0xC0), min(b, 0xFE)
            for cp in range(lo, hi + 1):
                o = _other_case(chr(cp))
                if o is not None and ord(o) < 256:
                    extra.append((ord(o), ord(o)))
    return _merge(list(rs) + extra)


class _Tr:
    """Translates one pattern. The output is bytes for the engine."""

    def __init__(self, pattern, flags, is_bytes):
        self.src = pattern
        self.flags = flags
        self.is_bytes = is_bytes
        self.groups = 0
        self.dollar = False

    def fail(self, msg, pos):
        raise PatternError(msg, self.src, pos)

    # ---- sets ---------------------------------------------------------------

    def shorthand_set(self, c):
        """The set \\d \\s \\w (or a capital) stands for."""
        ascii_only = self.is_bytes or (self.flags & ASCII)
        lc = c.lower()
        if lc == "d":
            rs = _DIGIT
        elif lc == "s":
            rs = _SPACE_ASCII if ascii_only else _SPACE
        else:
            rs = _WORD_ASCII if ascii_only else _WORD_ASCII + _WORD_HIGH
        if c != lc:
            rs = _complement(rs, 255 if self.is_bytes else _MAXCP)
        return list(rs)

    def emit_set(self, rs):
        if self.flags & IGNORECASE:
            rs = _fold(rs, self.is_bytes)
        return _set_pattern(rs, self.is_bytes)

    def literal(self, cp, p, j):
        """One character; grouped if it is several bytes and a quantifier
        follows, so the quantifier repeats all of it."""
        if self.flags & IGNORECASE:
            folded = _fold([(cp, cp)], self.is_bytes)
            if folded != [(cp, cp)]:
                return _set_pattern(folded, self.is_bytes)
        if self.is_bytes or cp < 0x80:
            b = bytes([cp])
            return b"\\" + b if b in _SPECIAL_B else b
        b = _utf8(cp)
        if j < len(p) and p[j] in "*+?{":
            return b"(?:" + b + b")"
        return b

    # ---- escapes -------------------------------------------------------------

    def escape_char(self, p, i, in_class=False):
        """The backslash escape at p[i]: (code point, end), or (None, end)
        for \\d \\s \\w and their capitals. Refuses what the engine cannot do."""
        n = len(p)
        if i + 1 >= n:
            self.fail("bad escape (end of pattern)", i)
        c = p[i + 1]
        if c in "dDsSwW":
            return None, i + 2
        if c in _CTRL:
            return ord(_CTRL[c]), i + 2
        if c == "b" and in_class:
            return 8, i + 2                     # a backspace, inside a class
        if c == "x":
            h = p[i + 2:i + 4]
            if len(h) != 2 or h[0] not in _HEX or h[1] not in _HEX:
                self.fail("incomplete escape \\x" + h, i)
            return int(h, 16), i + 4
        if c in "uU" and not self.is_bytes:
            k = 4 if c == "u" else 8
            h = p[i + 2:i + 2 + k]
            if len(h) != k or any(ch not in _HEX for ch in h):
                self.fail("incomplete escape \\%s%s" % (c, h), i)
            v = int(h, 16)
            if v > _MAXCP:
                self.fail("bad escape \\%s%s" % (c, h), i)
            return v, i + 2 + k
        if c == "N" and not self.is_bytes:
            self.fail("\\N{...} (a character by name) is not supported here; write the character", i)
        if c == "0":
            j = i + 2
            while j < n and j < i + 4 and p[j] in _OCT:
                j += 1
            return int(p[i + 1:j], 8), j
        if c in "123456789":
            three = p[i + 1:i + 4]
            if in_class or (len(three) == 3 and c <= "3" and all(ch in _OCT for ch in three)):
                if len(three) == 3 and all(ch in _OCT for ch in three):
                    return int(three, 8), i + 4
                self.fail("bad escape \\" + c, i)
            self.fail("back-references (\\%s) are not supported by this interpreter's "
                      "regular expressions" % c, i)
        if c in "bBAZz":
            what = {"b": "\\b (a word boundary)", "B": "\\B (not a word boundary)",
                    "A": "\\A (the start of the string; use ^)",
                    "Z": "\\Z (the end of the string; use $)",
                    "z": "\\z (the end of the string; use $)"}[c]
            if in_class:
                self.fail("bad escape \\" + c, i)
            self.fail(what + " is not supported by this interpreter's regular expressions", i)
        if ("a" <= c <= "z") or ("A" <= c <= "Z"):
            self.fail("bad escape \\" + c, i)
        return ord(c), i + 2

    # ---- a class ---------------------------------------------------------------

    def klass(self, p, i):
        """The class starting at p[i] ('['): (bytes, end)."""
        n = len(p)
        j = i + 1
        neg = False
        if j < n and p[j] == "^":
            neg = True
            j += 1
        rs = []
        first = True
        while True:
            if j >= n:
                self.fail("unterminated character set", i)
            c = p[j]
            if c == "]" and not first:
                j += 1
                break
            first = False
            if c == "\\":
                cp, j2 = self.escape_char(p, j, True)
                if cp is None:
                    rs.extend(self.shorthand_set(p[j + 1]))
                    j = j2
                    continue
                j = j2
            else:
                cp = ord(c)
                j += 1
            if j + 1 < n and p[j] == "-" and p[j + 1] != "]":
                if p[j + 1] == "\\":
                    hi, j3 = self.escape_char(p, j + 1, True)
                    if hi is None:
                        self.fail("bad character range %s-%s" % (chr(cp), p[j + 1:j + 3]), j - 1)
                else:
                    hi, j3 = ord(p[j + 1]), j + 2
                if hi < cp:
                    self.fail("bad character range %s-%s" % (chr(cp), chr(hi)), j - 1)
                rs.append((cp, hi))
                j = j3
                continue
            rs.append((cp, cp))
        if self.flags & IGNORECASE:
            rs = _fold(rs, self.is_bytes)
        if neg:
            rs = _complement(rs, 255 if self.is_bytes else _MAXCP)
        return _set_pattern(rs, self.is_bytes), j

    # ---- groups ------------------------------------------------------------------

    def group_open(self, p, i):
        """'(' at p[i]: (bytes, end)."""
        if p[i + 1:i + 2] != "?":
            self.groups += 1
            return b"(", i + 1
        q = p[i + 2:i + 3]
        if q == ":":
            return b"(?:", i + 3
        if q == "#":
            k = p.find(")", i)
            if k < 0:
                self.fail("missing ), unterminated comment", i)
            return b"", k + 1
        if q == "P":
            if p[i + 3:i + 4] == "<":
                self.fail("named groups (?P<name>...) are not supported by this interpreter's "
                          "regular expressions; use (...) and number them", i)
            self.fail("(?P=name) back-references are not supported here", i)
        if q == "<" and p[i + 3:i + 4] in ("=", "!"):
            self.fail("lookbehind (?<=...) and (?<!...) is not supported by this interpreter's "
                      "regular expressions", i)
        if q == "<":
            self.fail("named groups (?<name>...) are not supported by this interpreter's "
                      "regular expressions; use (...) and number them", i)
        if q in ("=", "!"):
            self.fail("lookahead (?=...) and (?!...) is not supported by this interpreter's "
                      "regular expressions", i)
        if q == ">":
            self.fail("atomic groups (?>...) are not supported here", i)
        if q == "(":
            self.fail("conditional groups (?(...)) are not supported here", i)
        k = i + 2
        while k < len(p) and p[k] in _FLAG_LETTERS:
            k += 1
        if k < len(p) and p[k] == ":" and k > i + 2:
            letters = p[i + 2:k]
            if any(c not in "au" for c in letters):
                self.fail("scoped inline flags (?%s:...) are not supported here; give the flag "
                          "for the whole pattern" % letters, i)
            return b"(?:", k + 1
        if k < len(p) and p[k] == ")" and k > i + 2:
            self.fail("inline flags (?%s) are allowed only at the start of the pattern"
                      % p[i + 2:k], i)
        self.fail("unknown extension ?" + q, i)

    # ---- the whole pattern ----------------------------------------------------------

    def run(self, p):
        out = []
        i = 0
        n = len(p)
        while i < n:
            c = p[i]
            if c == "\\":
                cp, j = self.escape_char(p, i)
                if cp is None:
                    out.append(self.emit_set(self.shorthand_set(p[i + 1])))
                else:
                    out.append(self.literal(cp, p, j))
                i = j
            elif c == "[":
                piece, j = self.klass(p, i)
                out.append(piece)
                i = j
            elif c == ".":
                if self.flags & DOTALL:
                    out.append(_set_pattern(list(_ALL), self.is_bytes))
                else:
                    out.append(_set_pattern([(0, 9), (11, _MAXCP)], self.is_bytes))
                i += 1
            elif c == "(":
                piece, j = self.group_open(p, i)
                out.append(piece)
                i = j
            elif c == "$":
                self.dollar = True
                out.append(b"$")
                i += 1
            elif c in ")|^*+?{}":
                out.append(c.encode("utf-8", "surrogatepass"))
                i += 1
            else:
                out.append(self.literal(ord(c), p, i + 1))
                i += 1
        return b"".join(out)


def _translate(pattern, flags):
    is_bytes = isinstance(pattern, (bytes, bytearray))
    p = bytes(pattern).decode("latin-1") if is_bytes else pattern
    # flags at the start of the pattern: (?x), (?s), (?i) ...
    while p.startswith("(?"):
        k = 2
        while k < len(p) and p[k] in _FLAG_LETTERS:
            k += 1
        if k == 2 or k >= len(p) or p[k] != ")":
            break
        for c in p[2:k]:
            flags |= _FLAG_LETTERS[c]
        p = p[k + 1:]
    if flags & MULTILINE:
        raise PatternError("re.MULTILINE is not supported by this interpreter's regular "
                           "expressions; split the text into lines and match each", pattern)
    if flags & LOCALE:
        raise PatternError("re.LOCALE is not supported here", pattern)
    if flags & VERBOSE:
        p = _verbose(p)
    p = expand_braces(p)
    tr = _Tr(pattern, flags, is_bytes)
    return tr.run(p), tr.groups, tr.dollar, flags


# ---------------------------------------------------------------------------
# Pattern and Match
# ---------------------------------------------------------------------------

class Pattern:
    """A compiled regular expression."""

    def __init__(self, pattern, flags):
        bp, ngroups, dollar, flags = _translate(pattern, flags)
        try:
            self._rx = _engine.compile(bp)
        except ValueError:
            raise PatternError("the pattern could not be compiled (unbalanced parentheses "
                               "or brackets, or a quantifier with nothing to repeat)",
                               pattern) from None
        self._bp = bp
        self._full = None
        self._dollar = dollar
        self.pattern = pattern
        self.flags = flags | (0 if isinstance(pattern, (bytes, bytearray)) else UNICODE)
        self.groups = ngroups
        self.groupindex = {}
        self._bytes = isinstance(pattern, (bytes, bytearray))

    def __repr__(self):
        names = [nm for f, nm in _FLAG_NAMES if self.flags & f and f != UNICODE]
        return "re.compile(%r%s)" % (self.pattern, (", " + "|".join(names)) if names else "")

    def __eq__(self, other):
        return isinstance(other, Pattern) and self.pattern == other.pattern and self.flags == other.flags

    def __hash__(self):
        return hash((self.pattern, self.flags))

    def _data(self, string):
        if self._bytes:
            if isinstance(string, str):
                raise TypeError("cannot use a bytes pattern on a string-like object")
            d = bytes(string)
            return d, True
        if not isinstance(string, str):
            raise TypeError("cannot use a string pattern on a bytes-like object")
        d = string.encode("utf-8", "surrogatepass")
        return d, len(d) == len(string)

    def _bounds(self, string, data, ascii, pos, endpos):
        n = len(string)
        if pos < 0:
            pos = 0
        if endpos is None or endpos > n:
            endpos = n
        if ascii:
            return min(pos, n), endpos
        return len(string[:pos].encode("utf-8", "surrogatepass")), len(string[:endpos].encode("utf-8", "surrogatepass"))

    def _find(self, how, data, bpos, bend):
        f = self._rx.match if how == "match" else self._rx.search
        if bpos > bend:
            return None
        m = f(data, bpos, bend)
        if self._dollar and bend > bpos and data[bend - 1] == 10:
            # "$" also matches just before a newline that ends the text: that
            # is the text one shorter, and a search takes whichever of the
            # two matches starts first
            m1 = f(data, bpos, bend - 1)
            if m1 is not None and (m is None or m1.start() < m.start()):
                m = m1
        return m

    def match(self, string, pos=0, endpos=None):
        """A match at the start (or at pos), or None."""
        data, ascii = self._data(string)
        bp, be = self._bounds(string, data, ascii, pos, endpos)
        m = self._find("match", data, bp, be)
        return None if m is None else Match(self, m, string, data, ascii, pos, endpos)

    def search(self, string, pos=0, endpos=None):
        """The first match anywhere (from pos), or None."""
        data, ascii = self._data(string)
        bp, be = self._bounds(string, data, ascii, pos, endpos)
        m = self._find("search", data, bp, be)
        return None if m is None else Match(self, m, string, data, ascii, pos, endpos)

    def fullmatch(self, string, pos=0, endpos=None):
        """A match of the whole string (or of pos..endpos), or None."""
        if self._full is None:
            self._full = _engine.compile(b"(?:" + self._bp + b")$")
        data, ascii = self._data(string)
        bp, be = self._bounds(string, data, ascii, pos, endpos)
        if bp > be:
            return None
        m = self._full.match(data, bp, be)
        return None if m is None else Match(self, m, string, data, ascii, pos, endpos)

    def finditer(self, string, pos=0, endpos=None):
        """Every non-overlapping match, left to right."""
        data, ascii = self._data(string)
        bp, be = self._bounds(string, data, ascii, pos, endpos)
        while bp <= be:
            m = self._find("search", data, bp, be)
            if m is None:
                return
            s, e = m.span()
            yield Match(self, m, string, data, ascii, pos, endpos)
            if e > s:
                bp = e
            else:
                # step past the empty match, by a whole character
                bp = e + 1
                while bp < be and 0x80 <= data[bp] < 0xC0 and not self._bytes:
                    bp += 1

    def findall(self, string, pos=0, endpos=None):
        """Every match: the whole match if the pattern has no groups, the
        group if one, a tuple of the groups if more."""
        out = []
        for m in self.finditer(string, pos, endpos):
            if self.groups == 0:
                out.append(m.group(0))
            elif self.groups == 1:
                g = m.group(1)
                out.append(g if g is not None else m.string[:0])
            else:
                e = m.string[:0]
                out.append(tuple(e if g is None else g for g in m.groups()))
        return out

    def split(self, string, maxsplit=0):
        """string split at every match; the groups of each match go between."""
        out = []
        last = 0
        n = 0
        for m in self.finditer(string):
            if maxsplit and n >= maxsplit:
                break
            out.append(string[last:m.start()])
            out.extend(m.groups())
            last = m.end()
            n += 1
        out.append(string[last:])
        return out

    def subn(self, repl, string, count=0):
        """(the string with matches replaced, the number replaced). repl is a
        template (\\1, \\g<1>, \\n ...) or a function of the match."""
        if callable(repl):
            fn = repl
        else:
            tpl = _parse_template(repl, self)
            fn = lambda m: _expand(tpl, m)
        out = []
        last = 0
        n = 0
        for m in self.finditer(string):
            if count and n >= count:
                break
            out.append(string[last:m.start()])
            out.append(fn(m))
            last = m.end()
            n += 1
        out.append(string[last:])
        return string[:0].join(out), n

    def sub(self, repl, string, count=0):
        """string with matches replaced by repl."""
        return self.subn(repl, string, count)[0]


class Match:
    """The result of a successful match."""

    def __init__(self, pattern, m, string, data, ascii, pos, endpos):
        self.re = pattern
        self._m = m
        self.string = string
        self._data = data
        self._ascii = ascii
        self.pos = pos if pos > 0 else 0
        self.endpos = len(string) if endpos is None or endpos > len(string) else endpos
        self.lastgroup = None

    def _idx(self, g):
        if isinstance(g, bool) or not isinstance(g, int) or not 0 <= g <= self.re.groups:
            raise IndexError("no such group")
        return g

    def _chars(self, b):
        if b < 0 or self._ascii:
            return b
        return len(self._data[:b].decode("utf-8", "surrogatepass"))

    def span(self, group=0):
        s, e = self._m.span(self._idx(group))
        return self._chars(s), self._chars(e)

    def start(self, group=0):
        return self.span(group)[0]

    def end(self, group=0):
        return self.span(group)[1]

    def _one(self, g):
        g = self._idx(g)
        s, e = self._m.span(g)
        if s < 0:
            return None
        piece = self._data[s:e]
        return piece if self.re._bytes else piece.decode("utf-8", "surrogatepass")

    def group(self, *groups):
        if not groups:
            return self._one(0)
        if len(groups) == 1:
            return self._one(groups[0])
        return tuple(self._one(g) for g in groups)

    def __getitem__(self, g):
        return self._one(g)

    def groups(self, default=None):
        return tuple(default if v is None else v
                     for v in (self._one(i) for i in range(1, self.re.groups + 1)))

    def groupdict(self, default=None):
        return {}

    @property
    def lastindex(self):
        best = None
        best_end = -1
        for i in range(1, self.re.groups + 1):
            s, e = self._m.span(i)
            if s >= 0 and e > best_end:
                best, best_end = i, e
        return best

    def expand(self, template):
        return _expand(_parse_template(template, self.re), self)

    def __repr__(self):
        return "<re.Match object; span=%r, match=%r>" % (self.span(), self.group(0))

    def __bool__(self):
        return True


# ---------------------------------------------------------------------------
# replacement templates
# ---------------------------------------------------------------------------

def _parse_template(tpl, pattern):
    """A replacement string as a list of literal text and group numbers."""
    is_bytes = isinstance(tpl, (bytes, bytearray))
    if is_bytes != pattern._bytes:
        raise TypeError("expected %s, got %s" % ("a bytes-like object" if pattern._bytes else "str",
                                                type(tpl).__name__))
    t = bytes(tpl).decode("latin-1") if is_bytes else tpl
    parts = []
    lit = []
    i = 0
    n = len(t)
    while i < n:
        c = t[i]
        if c != "\\":
            lit.append(c)
            i += 1
            continue
        if i + 1 >= n:
            raise PatternError("bad escape (end of pattern)", tpl, i)
        d = t[i + 1]
        if d == "g":
            if t[i + 2:i + 3] != "<":
                raise PatternError("missing <", tpl, i + 2)
            k = t.find(">", i + 3)
            if k < 0:
                raise PatternError("missing >, unterminated name", tpl, i + 3)
            name = t[i + 3:k]
            if not name.isdigit():
                raise IndexError("unknown group name %r" % name)
            g = int(name)
            if g > pattern.groups:
                raise PatternError("invalid group reference %d" % g, tpl, i + 3)
            parts.append("".join(lit))
            lit = []
            parts.append(g)
            i = k + 1
        elif d in "0123456789":
            if d == "0" or (t[i + 1:i + 4] and len(t[i + 1:i + 4]) == 3 and
                            all(ch in _OCT for ch in t[i + 1:i + 4]) and d <= "3"):
                j = i + 2 if d != "0" else i + 2
                j0 = j
                while j < n and j < i + 4 and t[j] in _OCT:
                    j += 1
                lit.append(chr(int(t[i + 1:j], 8)))
                i = j
                continue
            j = i + 2
            if j < n and t[j] in "0123456789":
                j += 1
            g = int(t[i + 1:j])
            if g > pattern.groups:
                raise PatternError("invalid group reference %d" % g, tpl, i + 1)
            parts.append("".join(lit))
            lit = []
            parts.append(g)
            i = j
        elif d in _CTRL:
            lit.append(_CTRL[d])
            i += 2
        elif d == "\\":
            lit.append("\\")
            i += 2
        elif ("a" <= d <= "z") or ("A" <= d <= "Z"):
            raise PatternError("bad escape \\" + d, tpl, i)
        else:
            lit.append("\\" + d)
            i += 2
    parts.append("".join(lit))
    if is_bytes:
        parts = [p.encode("latin-1") if isinstance(p, str) else p for p in parts]
    return parts


def _expand(parts, m):
    out = []
    for p in parts:
        if isinstance(p, int):
            v = m.group(p)
            if v is not None:
                out.append(v)
        else:
            out.append(p)
    return m.string[:0].join(out)


# ---------------------------------------------------------------------------
# the module's functions, with a cache of compiled patterns
# ---------------------------------------------------------------------------

_cache = {}
_CACHE_MAX = 512


def compile(pattern, flags=0):
    """A compiled regular expression (re.Pattern) for the pattern."""
    if isinstance(pattern, Pattern):
        if flags:
            raise ValueError("cannot process flags argument with a compiled pattern")
        return pattern
    if not isinstance(pattern, (str, bytes, bytearray)):
        raise TypeError("first argument must be string or compiled pattern")
    key = (type(pattern), pattern, flags)
    hit = _cache.get(key)
    if hit is not None:
        return hit
    rx = Pattern(pattern, flags)
    if len(_cache) >= _CACHE_MAX:
        _cache.clear()
    _cache[key] = rx
    return rx


def purge():
    """Forget the compiled patterns the module keeps."""
    _cache.clear()


def match(pattern, string, flags=0):
    return compile(pattern, flags).match(string)


def search(pattern, string, flags=0):
    return compile(pattern, flags).search(string)


def fullmatch(pattern, string, flags=0):
    return compile(pattern, flags).fullmatch(string)


def finditer(pattern, string, flags=0):
    return compile(pattern, flags).finditer(string)


def findall(pattern, string, flags=0):
    return compile(pattern, flags).findall(string)


def split(pattern, string, maxsplit=0, flags=0):
    return compile(pattern, flags).split(string, maxsplit)


def sub(pattern, repl, string, count=0, flags=0):
    return compile(pattern, flags).sub(repl, string, count)


def subn(pattern, repl, string, count=0, flags=0):
    return compile(pattern, flags).subn(repl, string, count)


# CPython escapes exactly this set and leaves ASCII letters, digits and '_'
# alone (3.7 onward).
_SPECIAL = "()[]{}?*+-|^$\\.&~# \t\n\r\v\f"


def escape(pattern):
    """pattern with every character that means something in a regular
    expression escaped."""
    if isinstance(pattern, (bytes, bytearray)):
        return escape(bytes(pattern).decode("latin-1")).encode("latin-1")
    out = []
    for ch in pattern:
        if ch in _SPECIAL:
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)
