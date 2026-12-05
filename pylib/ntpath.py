# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# ntpath -- os.path for Windows paths.
#
# Written for femm-qt against CPython 3.15's behaviour, which
# testing/OsModuleTest.py replays; it is not CPython's file. The functions
# that only take a path apart or put one together touch no file and work on
# any platform, as CPython's do: `import ntpath` on a Mac splits a Windows
# path correctly.
#
# Either separator is accepted everywhere. What a function adds is a
# backslash; what the caller wrote is left as written.
import os
import genericpath
from genericpath import *

__all__ = ["normcase", "isabs", "join", "splitdrive", "splitroot", "split",
           "splitext", "basename", "dirname", "commonprefix", "getsize",
           "getmtime", "getatime", "getctime", "islink", "exists", "lexists",
           "isdir", "isfile", "ismount", "isreserved", "expanduser",
           "expandvars", "normpath", "abspath", "curdir", "pardir", "sep",
           "pathsep", "defpath", "altsep", "extsep", "devnull", "realpath",
           "supports_unicode_filenames", "relpath", "samefile", "sameopenfile",
           "samestat", "commonpath", "isjunction", "isdevdrive", "ALLOW_MISSING"]

curdir = "."
pardir = ".."
extsep = "."
sep = "\\"
pathsep = ";"
altsep = "/"
defpath = ".;C:\\bin"
devnull = "nul"
supports_unicode_filenames = True


def _b(s, like):
    """s, as the type of `like`: a path given as bytes is answered in bytes."""
    return s.encode("utf-8", "surrogatepass") if isinstance(like, bytes) else s


def _fs(p, funcname=None):
    """The str or bytes of a path argument, or CPython's TypeError."""
    if isinstance(p, (str, bytes)):
        return p
    f = getattr(type(p), "__fspath__", None)
    if f is None:
        raise TypeError("expected str, bytes or os.PathLike object, not "
                        + type(p).__name__)
    r = f(p)
    if not isinstance(r, (str, bytes)):
        raise TypeError("expected %s.__fspath__() to return str or bytes, not %s"
                        % (type(p).__name__, type(r).__name__))
    return r


def _lower(s):
    """s in lower case. The interpreter's str.lower() changes ASCII letters
    only, and a Windows name is found whatever the case of its accented,
    Greek or Cyrillic letters too -- so those ranges are folded here. (Not
    every script: the Latin, Greek and Cyrillic blocks FEMM's users write.)"""
    s = s.lower()
    for c in s:
        if ord(c) > 127:
            break
    else:
        return s
    out = []
    for c in s:
        o = ord(c)
        if o < 0xC0:
            pass
        elif o <= 0xDE:
            if o != 0xD7:
                o += 32
        elif 0x100 <= o <= 0x17F:
            if o == 0x178:
                o = 0xFF
            elif o == 0x130 or o == 0x138 or o == 0x149:
                pass
            elif (o <= 0x137 or 0x14A <= o <= 0x177) and o % 2 == 0:
                o += 1
            elif (0x139 <= o <= 0x148 or 0x179 <= o <= 0x17E) and o % 2 == 1:
                o += 1
        elif 0x391 <= o <= 0x3AB and o != 0x3A2:
            o += 32
        elif 0x400 <= o <= 0x40F:
            o += 80
        elif 0x410 <= o <= 0x42F:
            o += 32
        out.append(chr(o))
    return "".join(out)


def normcase(s):
    """Lower case, and forward slashes to backslashes."""
    s = _fs(s)
    if isinstance(s, bytes):
        return _lower(s.decode("utf-8", "surrogatepass").replace("/", "\\")).encode("utf-8", "surrogatepass")
    return _lower(s.replace("/", "\\"))


def isabs(s):
    """Whether a path is absolute: a drive with a root, or a UNC path. A
    rooted path with no drive ("\\x") is not."""
    s = _fs(s)
    if isinstance(s, bytes):
        s = s.decode("utf-8", "surrogatepass")
    s = s[:3].replace("/", "\\")
    return s.startswith(":\\", 1) or s.startswith("\\\\")


def splitroot(p):
    """Split a path into drive, root and tail. The drive is a letter and
    colon, or a UNC share; the root is the one separator after it."""
    p = _fs(p)
    if isinstance(p, bytes):
        d, r, t = splitroot(p.decode("utf-8", "surrogatepass"))
        return d.encode("utf-8", "surrogatepass"), r.encode("utf-8", "surrogatepass"), t.encode("utf-8", "surrogatepass")
    normp = p.replace("/", "\\")
    if normp[:1] == "\\":
        if normp[1:2] == "\\":
            # \\server\share, \\?\UNC\server\share, \\.\device, \\?\device
            start = 8 if normp[:8].upper() == "\\\\?\\UNC\\" else 2
            index = normp.find("\\", start)
            if index == -1:
                return p, "", ""
            index2 = normp.find("\\", index + 1)
            if index2 == -1:
                return p, "", ""
            return p[:index2], p[index2:index2 + 1], p[index2 + 1:]
        # a root with no drive: \Windows
        return "", p[:1], p[1:]
    if normp[1:2] == ":":
        if normp[2:3] == "\\":
            return p[:2], p[2:3], p[3:]
        return p[:2], "", p[2:]
    return "", "", p


def splitdrive(p):
    """Split a path into its drive (or UNC share) and the rest."""
    drive, root, tail = splitroot(p)
    return drive, root + tail


def join(path, *paths):
    """Join path components. A later component that is absolute, or on
    another drive, replaces what came before it."""
    path = _fs_join(path)
    paths = [_fs_join(p) for p in paths]
    genericpath._check_arg_types("join", path, *paths)
    if isinstance(path, bytes):
        r = join(path.decode("utf-8", "surrogatepass"), *[p.decode("utf-8", "surrogatepass") for p in paths])
        return r.encode("utf-8", "surrogatepass")
    seps = "\\/"
    colon_seps = ":\\/"
    result_drive, result_root, result_path = splitroot(path)
    for p in paths:
        p_drive, p_root, p_path = splitroot(p)
        if p_root:
            # absolute: it replaces the path, and the drive too if it has one
            if p_drive or not result_drive:
                result_drive = p_drive
            result_root = p_root
            result_path = p_path
            continue
        elif p_drive and p_drive != result_drive:
            if _lower(p_drive) != _lower(result_drive):
                # another drive: everything before it is dropped
                result_drive = p_drive
                result_root = p_root
                result_path = p_path
                continue
            # the same drive in another case
            result_drive = p_drive
        if result_path and result_path[-1] not in seps:
            result_path = result_path + "\\"
        result_path = result_path + p_path
    # a UNC share and a relative path need a separator between them
    if (result_path and not result_root and result_drive
            and result_drive[-1] not in colon_seps):
        return result_drive + "\\" + result_path
    return result_drive + result_root + result_path


def _fs_join(p):
    if isinstance(p, (str, bytes)):
        return p
    f = getattr(type(p), "__fspath__", None)
    if f is None:
        if p is None:
            raise TypeError("expected str, bytes or os.PathLike object, not NoneType")
        raise TypeError("join() argument must be str, bytes, or os.PathLike object, not %r"
                        % type(p).__name__)
    return f(p)


def split(p):
    """Split a path into (head, tail): tail is the last component, and has
    no separator in it."""
    p = _fs(p)
    if isinstance(p, bytes):
        h, t = split(p.decode("utf-8", "surrogatepass"))
        return h.encode("utf-8", "surrogatepass"), t.encode("utf-8", "surrogatepass")
    seps = "\\/"
    d, r, p = splitroot(p)
    i = len(p)
    while i and p[i - 1] not in seps:
        i -= 1
    head, tail = p[:i], p[i:]
    return d + r + head.rstrip(seps), tail


def splitext(p):
    """Split off the extension, dot included."""
    p = _fs(p)
    if isinstance(p, bytes):
        return genericpath._splitext(p, b"\\", b"/", b".")
    return genericpath._splitext(p, "\\", "/", ".")


def basename(p):
    """The last component of a path."""
    return split(p)[1]


def dirname(p):
    """A path without its last component."""
    return split(p)[0]


def normpath(path):
    """Collapse doubled separators, "." and "x\\..", and turn slashes into
    backslashes."""
    path = _fs(path)
    if isinstance(path, bytes):
        return normpath(path.decode("utf-8", "surrogatepass")).encode("utf-8", "surrogatepass")
    path = path.replace("/", "\\")
    drive, root, path = splitroot(path)
    prefix = drive + root
    comps = path.split("\\")
    i = 0
    while i < len(comps):
        if not comps[i] or comps[i] == ".":
            del comps[i]
        elif comps[i] == "..":
            if i > 0 and comps[i - 1] != "..":
                del comps[i - 1:i + 1]
                i -= 1
            elif i == 0 and root:
                del comps[i]
            else:
                i += 1
        else:
            i += 1
    if not prefix and not comps:
        comps.append(".")
    return prefix + "\\".join(comps)


def abspath(path):
    """The absolute, normalized form of a path."""
    path = _fs(path)
    if isinstance(path, bytes):
        return abspath(path.decode("utf-8", "surrogatepass")).encode("utf-8", "surrogatepass")
    try:
        f = getattr(os, "_fullpath", None)
        if f is not None:
            return f(normpath(path))
    except (OSError, ValueError):
        pass
    if not isabs(path):
        path = join(os.getcwd(), path)
    return normpath(path)


def realpath(path, *, strict=False):
    """The absolute path as the file system spells it: links followed, and
    each name in the case it has on disk. The part of a path that does not
    exist is kept as written, unless strict is true, when it is an error."""
    path = _fs(path)
    if isinstance(path, bytes):
        return realpath(path.decode("utf-8", "surrogatepass"), strict=strict).encode("utf-8", "surrogatepass")
    path = abspath(path)
    final = getattr(os, "_finalpath", None)
    if final is None:
        if strict is True:
            os.stat(path)
        return path
    if strict is True:
        return _unprefix(final(path), path)
    # resolve the longest part that exists, and keep the rest as written
    tail = ""
    head = path
    while head:
        try:
            resolved = _unprefix(final(head), head)
            return join(resolved, tail) if tail else resolved
        except (OSError, ValueError):
            pass
        new_head, name = split(head)
        if new_head == head or not name:
            break
        tail = join(name, tail) if tail else name
        head = new_head
    return path


def _unprefix(final, asked):
    """Windows answers with a \\\\?\\ prefix; a path asked for without one
    is given back without one."""
    if asked.startswith("\\\\?\\"):
        return final
    if final.startswith("\\\\?\\UNC\\"):
        return "\\\\" + final[8:]
    if final.startswith("\\\\?\\"):
        return final[4:]
    return final


def relpath(path, start=None):
    """A path to `path` from `start` (the current directory if not given)."""
    path = _fs(path)
    if not path:
        raise ValueError("no path specified")
    if isinstance(path, bytes):
        s = None if start is None else _fs(start).decode("utf-8", "surrogatepass")
        return relpath(path.decode("utf-8", "surrogatepass"), s).encode("utf-8", "surrogatepass")
    if start is None:
        start = "."
    start = _fs(start)
    start_abs = abspath(start)
    path_abs = abspath(path)
    start_drive, _, start_rest = splitroot(start_abs)
    path_drive, _, path_rest = splitroot(path_abs)
    if normcase(start_drive) != normcase(path_drive):
        raise ValueError("path is on mount %r, start on mount %r"
                         % (path_drive, start_drive))
    start_list = start_rest.split("\\") if start_rest else []
    path_list = path_rest.split("\\") if path_rest else []
    i = 0
    for e1, e2 in zip(start_list, path_list):
        if normcase(e1) != normcase(e2):
            break
        i += 1
    rel_list = [".."] * (len(start_list) - i) + path_list[i:]
    if not rel_list:
        return "."
    return "\\".join(rel_list)


def commonpath(paths):
    """The longest common leading path of the given paths, component by
    component. Case is ignored, and the first path's spelling is kept."""
    paths = tuple(_fs(p) for p in paths)
    if not paths:
        raise ValueError("commonpath() arg is an empty iterable")
    if isinstance(paths[0], bytes):
        genericpath._check_arg_types("commonpath", *paths)
        return commonpath([p.decode("utf-8", "surrogatepass") for p in paths]).encode("utf-8", "surrogatepass")
    genericpath._check_arg_types("commonpath", *paths)
    drivesplits = [splitroot(_lower(p.replace("/", "\\"))) for p in paths]
    split_paths = [p.split("\\") for d, r, p in drivesplits]
    if len({d for d, r, p in drivesplits}) != 1:
        raise ValueError("Paths don't have the same drive")
    drive, root, path = splitroot(paths[0].replace("/", "\\"))
    if len({r for d, r, p in drivesplits}) != 1:
        if drive:
            raise ValueError("Can't mix absolute and relative paths")
        raise ValueError("Can't mix rooted and not-rooted paths")
    common = [c for c in path.split("\\") if c and c != "."]
    split_paths = [[c for c in s if c and c != "."] for s in split_paths]
    s1 = min(split_paths)
    s2 = max(split_paths)
    n = len(s1)
    for i in range(len(s1)):
        if s1[i] != s2[i]:
            n = i
            break
    return drive + root + "\\".join(common[:n])


def expanduser(path):
    """Replace a leading "~" or "~user" with that user's home directory."""
    path = _fs(path)
    if isinstance(path, bytes):
        return expanduser(path.decode("utf-8", "surrogatepass")).encode("utf-8", "surrogatepass")
    if not path.startswith("~"):
        return path
    i, n = 1, len(path)
    while i < n and path[i] not in "\\/":
        i += 1
    if "USERPROFILE" in os.environ:
        userhome = os.environ["USERPROFILE"]
    elif "HOMEPATH" not in os.environ:
        return path
    else:
        userhome = join(os.environ.get("HOMEDRIVE", ""), os.environ["HOMEPATH"])
    if i != 1:
        target_user = path[1:i]
        current_user = os.environ.get("USERNAME")
        if target_user != current_user:
            # another user: a guess, that their home is beside this one
            if current_user != basename(userhome):
                return path
            userhome = join(dirname(userhome), target_user)
    return userhome + path[i:]


_VARCHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"


def expandvars(path):
    """Expand $name, ${name} and %name% from the environment. A name that is
    not set is left as written, and nothing in single quotes is expanded."""
    path = _fs(path)
    if isinstance(path, bytes):
        return expandvars(path.decode("utf-8", "surrogatepass")).encode("utf-8", "surrogatepass")
    if "$" not in path and "%" not in path:
        return path
    environ = os.environ
    res = ""
    index = 0
    pathlen = len(path)
    while index < pathlen:
        c = path[index:index + 1]
        if c == "'":
            path = path[index + 1:]
            pathlen = len(path)
            index = path.find(c)
            if index < 0:
                res += c + path
                index = pathlen - 1
            else:
                res += c + path[:index + 1]
        elif c == "%":
            if path[index + 1:index + 2] == "%":
                res += c
                index += 1
            else:
                path = path[index + 1:]
                pathlen = len(path)
                index = path.find("%")
                if index < 0:
                    res += "%" + path
                    index = pathlen - 1
                else:
                    var = path[:index]
                    if var in environ:
                        res += environ[var]
                    else:
                        res += "%" + var + "%"
        elif c == "$":
            if path[index + 1:index + 2] == "$":
                res += c
                index += 1
            elif path[index + 1:index + 2] == "{":
                path = path[index + 2:]
                pathlen = len(path)
                index = path.find("}")
                if index < 0:
                    res += "${" + path
                    index = pathlen - 1
                else:
                    var = path[:index]
                    if var in environ:
                        res += environ[var]
                    else:
                        res += "${" + var + "}"
            else:
                var = ""
                index += 1
                c = path[index:index + 1]
                while c and c in _VARCHARS:
                    var += c
                    index += 1
                    c = path[index:index + 1]
                if var in environ:
                    res += environ[var]
                else:
                    res += "$" + var
                if c:
                    index -= 1
        else:
            res += c
        index += 1
    return res


def ismount(path):
    """Whether a path is a drive root or a UNC share root."""
    path = _fs(path)
    if isinstance(path, bytes):
        path = path.decode("utf-8", "surrogatepass")
    path = abspath(path)
    drive, root, rest = splitroot(path)
    if drive and drive[0] in "\\/":
        return not rest
    if root and not rest:
        return True
    return False


_RESERVED_CHARS = frozenset([chr(i) for i in range(32)] + list('"*:<>?|/\\'))
_RESERVED_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"]
    + ["COM" + c for c in "123456789\u00b9\u00b2\u00b3"]
    + ["LPT" + c for c in "123456789\u00b9\u00b2\u00b3"])


def _isreservedname(name):
    if name[-1:] in (".", " "):
        return name not in (".", "..")
    for c in name:
        if c in _RESERVED_CHARS:
            return True
    return name.partition(".")[0].rstrip(" ").upper() in _RESERVED_NAMES


def isreserved(path):
    """Whether a path has a component Windows reserves (CON, NUL, a name
    ending in a dot, one with a character such as "*")."""
    path = _fs(path)
    if isinstance(path, bytes):
        path = path.decode("utf-8", "surrogatepass")
    path = splitroot(path)[2].replace("/", "\\")
    for name in path.split("\\"):
        if _isreservedname(name):
            return True
    return False
