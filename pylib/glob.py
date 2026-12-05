# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# glob -- the paths that match a pattern, answering as CPython 3.15's glob
# does. Written here: no CPython code is copied. testing/GlobTest.py holds
# CPython's recorded answers.
#
#     for path in glob.glob("models/*.fem"):
#         open(path)
#         mi_analyze()
#
# What CPython does, and so what this does:
#   - A path is built with os.path.join, so on Windows a match comes back
#     with backslashes after the part that had a wildcard ("models\\a.fem"),
#     and the part before it as written. A part with no wildcard is not
#     looked up in a listing, only checked to exist.
#   - A wildcard does not match a name that starts with a dot, unless the
#     pattern's part does too, or include_hidden=True.
#   - A pattern ending in a separator matches directories only, and the
#     match keeps the separator.
#   - With recursive=True, "**" as a whole part matches this directory and
#     every file and directory below it, following links to directories.
#   - root_dir: match relative to that directory instead of the current one;
#     the results are relative to it too.
#   - A bytes pattern gives bytes paths.
#   - Unreadable or missing directories match nothing; they are not errors.
#   - The order is the directory listing's: sort the result if it matters.
#   - On Windows the case of a name does not matter.
# Not here: translate(), whose result is a regular expression in syntax this
# interpreter's re refuses (lookahead), and dir_fd (no fd-relative calls).

import os

__all__ = ["escape", "glob", "iglob"]


def has_magic(s):
    """Whether s holds a wildcard: * ? or [."""
    if isinstance(s, bytes):
        return any(c in b"*?[" for c in s)
    return any(c in "*?[" for c in s)


def escape(pathname):
    """pathname with each wildcard character quoted ("[*]"), so that glob
    matches it literally. A drive is left alone."""
    drive, rest = os.path.splitdrive(pathname)
    if isinstance(rest, bytes):
        out = b"".join(b"[" + bytes((c,)) + b"]" if c in b"*?[" else bytes((c,)) for c in rest)
    else:
        out = "".join("[" + c + "]" if c in "*?[" else c for c in rest)
    return drive + out


# ---- one name against one pattern part, as fnmatch matches it ---------------

_compiled = {}


def _set_items(body, chars):
    """The (low, high) ranges a bracket expression's body allows: "a-c" is a
    range, a reversed range allows nothing, and a "-" that cannot be part of
    a range is itself."""
    items = []
    p, n = 0, len(body)
    while p < n:
        if p + 2 < n and body[p + 1] == chars[1]:
            items.append((body[p], body[p + 2]))
            p += 3
        else:
            items.append((body[p], body[p]))
            p += 1
    return items


def _compile(pat):
    """pat as a list of parts: "*", "?", a set (negated, ranges), or a literal
    character. A "[" with no "]" to close it is a literal "["."""
    key = pat
    got = _compiled.get(key)
    if got is not None:
        return got
    isb = isinstance(pat, bytes)
    seq = list(pat)                           # characters, or byte values
    if isb:
        star, quest, lb, rb, bang, dash = 42, 63, 91, 93, 33, 45
    else:
        star, quest, lb, rb, bang, dash = "*", "?", "[", "]", "!", "-"
    out = []
    i, n = 0, len(seq)
    while i < n:
        c = seq[i]
        i += 1
        if c == star:
            if not out or out[-1] != "*":
                out.append("*")
        elif c == quest:
            out.append("?")
        elif c == lb:
            j = i
            if j < n and seq[j] == bang:
                j += 1
            if j < n and seq[j] == rb:        # a "]" first in the set is in it
                j += 1
            while j < n and seq[j] != rb:
                j += 1
            if j >= n:
                out.append(("lit", c))
                continue
            body = seq[i:j]
            neg = bool(body) and body[0] == bang
            if neg:
                body = body[1:]
            out.append(("set", neg, _set_items(body, (None, dash))))
            i = j + 1
        else:
            out.append(("lit", c))
    if len(_compiled) > 256:
        _compiled.clear()
    _compiled[key] = out
    return out


def _one(part, c):
    if part == "?":
        return True
    if part[0] == "lit":
        return part[1] == c
    hit = False
    for lo, hi in part[2]:
        if lo <= c <= hi:
            hit = True
            break
    return hit != part[1]


def _fnmatch(name, pat):
    """Whether name matches pat; the case of both is normalised first, as
    os.path.normcase does (on Windows, case-blind)."""
    name = os.path.normcase(name)
    parts = _compile(os.path.normcase(pat))
    s = list(name)
    # Greedy match with a single backtrack point per "*": the last star seen
    # takes one more character each time the rest fails.
    si = pi = 0
    star_pi = star_si = -1
    ns, np_ = len(s), len(parts)
    while si < ns:
        if pi < np_ and parts[pi] == "*":
            star_pi, star_si = pi, si
            pi += 1
        elif pi < np_ and _one(parts[pi], s[si]):
            si += 1
            pi += 1
        elif star_pi >= 0:
            star_si += 1
            si = star_si
            pi = star_pi + 1
        else:
            return False
    while pi < np_ and parts[pi] == "*":
        pi += 1
    return pi == np_


# ---- the filesystem ----------------------------------------------------------

def _hidden(name):
    return name[:1] in (".", b".")


def _join(a, b):
    if not a or not b:
        return a or b
    return os.path.join(a, b)


def _names(dirname, dironly):
    """The names in dirname ("" is the current directory), directories only
    if dironly; nothing for a directory that cannot be read."""
    if not dirname:
        dirname = b"." if isinstance(dirname, bytes) else "."
    try:
        out = []
        for entry in os.scandir(dirname):
            try:
                if not dironly or entry.is_dir():
                    out.append(entry.name)
            except OSError:
                pass
        return out
    except OSError:
        return []


def _in_dir(dirname, pattern, dironly, include_hidden):
    """A wildcard part: the matching names in dirname."""
    names = _names(dirname, dironly)
    if not (include_hidden or _hidden(pattern)):
        names = [x for x in names if not _hidden(x)]
    return [x for x in names if _fnmatch(x, pattern)]


def _literal(dirname, basename):
    """A part with no wildcard: the name if it exists (a trailing separator,
    an empty name, asks for dirname to be a directory)."""
    if basename:
        return [basename] if os.path.lexists(_join(dirname, basename)) else []
    return [basename] if os.path.isdir(dirname) else []


def _below(dirname, dironly, include_hidden):
    """Every path below dirname, relative to it, each directory before what
    it holds."""
    for x in _names(dirname, dironly):
        if include_hidden or not _hidden(x):
            yield x
            for y in _below(_join(dirname, x), dironly, include_hidden):
                yield _join(x, y)


def _recursive(dirname, pattern, dironly, include_hidden):
    """"**": dirname itself (as the empty name), then everything below it."""
    if not dirname or os.path.isdir(dirname):
        yield pattern[:0]
    for x in _below(dirname, dironly, include_hidden):
        yield x


def _is_rec(part):
    return part in ("**", b"**")


def _iglob(pathname, root_dir, recursive, dironly, include_hidden):
    dirname, basename = os.path.split(pathname)
    if not has_magic(pathname):
        if basename:
            if os.path.lexists(_join(root_dir, pathname)):
                yield pathname
        elif os.path.isdir(_join(root_dir, dirname)):
            yield pathname
        return
    if not dirname:
        if recursive and _is_rec(basename):
            found = _recursive(root_dir, basename, dironly, include_hidden)
        else:
            found = _in_dir(root_dir, basename, dironly, include_hidden)
        for x in found:
            yield x
        return
    # A drive or UNC root splits into itself: do not recurse on it.
    if dirname != pathname and has_magic(dirname):
        dirs = _iglob(dirname, root_dir, recursive, True, include_hidden)
    else:
        dirs = [dirname]
    for d in dirs:
        where = _join(root_dir, d)
        if not has_magic(basename):
            names = _literal(where, basename)
        elif recursive and _is_rec(basename):
            names = _recursive(where, basename, dironly, include_hidden)
        else:
            names = _in_dir(where, basename, dironly, include_hidden)
        for name in names:
            yield os.path.join(d, name)


def iglob(pathname, *, root_dir=None, dir_fd=None, recursive=False, include_hidden=False):
    """glob(), as an iterator."""
    if dir_fd is not None:
        raise NotImplementedError("glob: dir_fd is not available here")
    # Not os.fspath(pathname): CPython takes str or bytes here, not a path object.
    root_dir = os.fspath(root_dir) if root_dir is not None else pathname[:0]
    it = _iglob(pathname, root_dir, recursive, False, include_hidden)
    if not pathname or (recursive and _is_rec(pathname[:2])):
        # "**" first yields the starting directory as an empty name: not a match.
        def drop_empty(it):
            first = True
            for x in it:
                if first and not x:
                    first = False
                    continue
                first = False
                yield x
        it = drop_empty(it)
    return it


def glob(pathname, *, root_dir=None, dir_fd=None, recursive=False, include_hidden=False):
    """Every path matching pathname, as a list, in the directory listing's
    order: sorted(glob.glob("*.fem")) if the order matters."""
    return list(iglob(pathname, root_dir=root_dir, dir_fd=dir_fd, recursive=recursive,
                      include_hidden=include_hidden))
