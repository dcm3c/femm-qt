# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# posixpath -- os.path for POSIX paths (macOS and Linux).
#
# Written for femm-qt against CPython 3.15's behaviour, which
# testing/OsModuleTest.py replays; it is not CPython's file. The functions
# that only take a path apart or put one together touch no file and work on
# any platform: `import posixpath` on Windows splits a POSIX path correctly.
import os
import genericpath
from genericpath import *

__all__ = ["normcase", "isabs", "join", "splitdrive", "splitroot", "split",
           "splitext", "basename", "dirname", "commonprefix", "getsize",
           "getmtime", "getatime", "getctime", "islink", "exists", "lexists",
           "isdir", "isfile", "ismount", "expanduser", "expandvars",
           "normpath", "abspath", "samefile", "sameopenfile", "samestat",
           "curdir", "pardir", "sep", "pathsep", "defpath", "altsep", "extsep",
           "devnull", "realpath", "supports_unicode_filenames", "relpath",
           "commonpath", "isjunction", "isdevdrive", "ALLOW_MISSING"]

curdir = "."
pardir = ".."
extsep = "."
sep = "/"
pathsep = ":"
defpath = "/bin:/usr/bin"
altsep = None
devnull = "/dev/null"
supports_unicode_filenames = False


def _fs(p):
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


def normcase(s):
    """A POSIX path's case matters: the path, unchanged."""
    return _fs(s)


def isabs(s):
    """Whether a path starts at the root."""
    s = _fs(s)
    return s.startswith(b"/" if isinstance(s, bytes) else "/")


def join(a, *p):
    """Join path components. A later component that starts at the root
    replaces what came before it."""
    a = _fs_join(a)
    p = [_fs_join(b) for b in p]
    genericpath._check_arg_types("join", a, *p)
    sep = b"/" if isinstance(a, bytes) else "/"
    path = a
    for b in p:
        if b.startswith(sep) or not path:
            path = b
        elif path.endswith(sep):
            path += b
        else:
            path += sep + b
    return path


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
    """Split a path into (head, tail): tail is the last component."""
    p = _fs(p)
    sep = b"/" if isinstance(p, bytes) else "/"
    i = p.rfind(sep) + 1
    head, tail = p[:i], p[i:]
    if head and head != sep * len(head):
        head = head.rstrip(sep)
    return head, tail


def splitext(p):
    """Split off the extension, dot included."""
    p = _fs(p)
    if isinstance(p, bytes):
        return genericpath._splitext(p, b"/", None, b".")
    return genericpath._splitext(p, "/", None, ".")


def splitdrive(p):
    """A POSIX path has no drive: ('', p)."""
    p = _fs(p)
    return p[:0], p


def splitroot(p):
    """Split a path into drive (always empty), root and tail. Exactly two
    leading slashes are a root of their own, as POSIX allows."""
    p = _fs(p)
    if isinstance(p, bytes):
        d, r, t = splitroot(os.fsdecode(p))
        return os.fsencode(d), os.fsencode(r), os.fsencode(t)
    if p[:1] != "/":
        return "", "", p
    if p[1:2] != "/" or p[2:3] == "/":
        return "", "/", p[1:]
    return "", p[:2], p[2:]


def basename(p):
    """The last component of a path."""
    p = _fs(p)
    sep = b"/" if isinstance(p, bytes) else "/"
    return p[p.rfind(sep) + 1:]


def dirname(p):
    """A path without its last component."""
    return split(p)[0]


def ismount(path):
    """Whether a path is where a file system is mounted."""
    try:
        s1 = os.lstat(path)
    except (OSError, ValueError):
        return False
    import stat
    if stat.S_ISLNK(s1.st_mode):
        return False
    path = _fs(path)
    parent = join(path, b".." if isinstance(path, bytes) else "..")
    try:
        s2 = os.lstat(parent)
    except (OSError, ValueError):
        return False
    return s1.st_dev != s2.st_dev or s1.st_ino == s2.st_ino


def expanduser(path):
    """Replace a leading "~" with $HOME (or, without it, the user's home from
    the system's user database), and "~name" with that user's home. Left as
    written when there is no such user."""
    path = _fs(path)
    if isinstance(path, bytes):
        return os.fsencode(expanduser(os.fsdecode(path)))
    if not path.startswith("~"):
        return path
    i = path.find("/", 1)
    if i < 0:
        i = len(path)
    home_of = getattr(os, "_home_of", None)
    if i != 1:
        if home_of is None:
            return path
        userhome = home_of(path[1:i])
        if userhome is None:
            return path
    elif "HOME" in os.environ:
        userhome = os.environ["HOME"]
    else:
        try:
            userhome = home_of(os.getlogin()) if home_of is not None else None
        except OSError:
            userhome = None
        if userhome is None:
            return path
    if userhome != "/":
        userhome = userhome.rstrip("/")
    return (userhome + path[i:]) or "/"


_VARCHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"


def expandvars(path):
    """Expand $name and ${name} from the environment. A name that is not set
    is left as written."""
    path = _fs(path)
    if isinstance(path, bytes):
        return os.fsencode(expandvars(os.fsdecode(path)))
    if "$" not in path:
        return path
    environ = os.environ
    res = ""
    i = 0
    n = len(path)
    while i < n:
        c = path[i]
        if c != "$":
            res += c
            i += 1
            continue
        if path[i + 1:i + 2] == "{":
            j = path.find("}", i + 2)
            if j < 0:
                res += path[i:]
                break
            name = path[i + 2:j]
            nxt = j + 1
            whole = path[i:nxt]
        else:
            j = i + 1
            while j < n and path[j] in _VARCHARS:
                j += 1
            name = path[i + 1:j]
            nxt = j
            whole = path[i:nxt]
        if name and name in environ:
            res += environ[name]
        else:
            res += whole
        i = nxt
    return res


def normpath(path):
    """Collapse doubled slashes, "." and "x/..". Exactly two leading slashes
    are kept, as POSIX allows them a meaning of their own."""
    path = _fs(path)
    if isinstance(path, bytes):
        return os.fsencode(normpath(os.fsdecode(path)))
    if not path:
        return "."
    _, initial_slashes, path = splitroot(path)
    comps = path.split("/")
    new_comps = []
    for comp in comps:
        if not comp or comp == ".":
            continue
        if (comp != ".." or (not initial_slashes and not new_comps)
                or (new_comps and new_comps[-1] == "..")):
            new_comps.append(comp)
        elif new_comps:
            new_comps.pop()
    path = initial_slashes + "/".join(new_comps)
    return path or "."


def abspath(path):
    """The absolute, normalized form of a path."""
    path = _fs(path)
    if isinstance(path, bytes):
        return os.fsencode(abspath(os.fsdecode(path)))
    if not path.startswith("/"):
        path = join(os.getcwd(), path)
    return normpath(path)


def realpath(filename, *, strict=False):
    """The absolute path with every symbolic link in it resolved.

    strict=False: a part that does not exist, or cannot be looked at, is
    taken as written, and resolving goes on past it. strict=True: that is an
    OSError naming the part, and so is a file with more path after it.
    strict=ALLOW_MISSING: a part that does not exist is taken as written, any
    other failure raises. A loop of links is the system's ELOOP error when
    strict, and is otherwise left where the loop closes."""
    filename = _fs(filename)
    if isinstance(filename, bytes):
        try:
            return os.fsencode(realpath(os.fsdecode(filename), strict=strict))
        except OSError as e:
            # named in bytes, as the path was given
            if not isinstance(e.filename, str):
                raise
            err = e
        raise type(err)(err.errno, err.strerror, os.fsencode(err.filename)) from None
    if strict is ALLOW_MISSING:
        ignored = FileNotFoundError
        strict = True
    elif strict:
        ignored = ()
    else:
        ignored = OSError
    readlink = getattr(os, "_readlink", None)
    import stat as _stat

    # The parts still to resolve, last first, so the next is pop()'d. A link
    # met on the way pushes the link's own path and a None, then its target's
    # parts: when the None comes back up, the target is resolved, and what it
    # resolved to is recorded for the link. `left` counts the parts of the
    # path still to come (not the markers), so a file with more after it is
    # known for what it is.
    todo = filename.split("/")
    todo.reverse()
    left = len(todo)
    path = "/" if filename.startswith("/") else os.getcwd()
    resolved = {}       # link path -> what it resolves to; None while resolving
    while left:
        name = todo.pop()
        if name is None:
            resolved[todo.pop()] = path
            continue
        left -= 1
        if not name or name == ".":
            continue
        if name == "..":
            path = path[:path.rfind("/")] or "/"
            continue
        newpath = path + name if path == "/" else path + "/" + name
        try:
            st = os.lstat(newpath)
            if not _stat.S_ISLNK(st.st_mode) or readlink is None:
                if strict and left and not _stat.S_ISDIR(st.st_mode):
                    raise NotADirectoryError(20, os.strerror(20), newpath)
                path = newpath
                continue
            if newpath in resolved:
                done = resolved[newpath]
                if done is not None:
                    path = done
                    continue
                # a loop of links: the system's own error for it, when strict
                if strict:
                    try:
                        os.stat(newpath)
                    except OSError as e:
                        raise OSError(e.errno, e.strerror, newpath) from None
                path = newpath
                continue
            target = readlink(newpath)
        except ignored:
            path = newpath
            continue
        resolved[newpath] = None
        todo.append(newpath)
        todo.append(None)
        if target.startswith("/"):
            path = "/"
        parts = target.split("/")
        parts.reverse()
        todo.extend(parts)
        left += len(parts)
    while todo:
        # markers left by links whose targets ran out together with the path
        name = todo.pop()
        if name is None:
            resolved[todo.pop()] = path
    return path


def relpath(path, start=None):
    """A path to `path` from `start` (the current directory if not given)."""
    path = _fs(path)
    if not path:
        raise ValueError("no path specified")
    if isinstance(path, bytes):
        s = None if start is None else os.fsdecode(_fs(start))
        return os.fsencode(relpath(os.fsdecode(path), s))
    if start is None:
        start = "."
    else:
        start = _fs(start)
    start_tail = abspath(start).lstrip("/")
    path_tail = abspath(path).lstrip("/")
    start_list = start_tail.split("/") if start_tail else []
    path_list = path_tail.split("/") if path_tail else []
    i = 0
    for e1, e2 in zip(start_list, path_list):
        if e1 != e2:
            break
        i += 1
    rel_list = [".."] * (len(start_list) - i) + path_list[i:]
    if not rel_list:
        return "."
    return "/".join(rel_list)


def commonpath(paths):
    """The longest common leading path of the given paths, component by
    component."""
    paths = tuple(_fs(p) for p in paths)
    if not paths:
        raise ValueError("commonpath() arg is an empty iterable")
    genericpath._check_arg_types("commonpath", *paths)
    if isinstance(paths[0], bytes):
        return os.fsencode(commonpath([os.fsdecode(p) for p in paths]))
    split_paths = [p.split("/") for p in paths]
    if len({p[:1] == "/" for p in paths}) != 1:
        raise ValueError("Can't mix absolute and relative paths")
    isabs_ = paths[0][:1] == "/"
    split_paths = [[c for c in s if c and c != "."] for s in split_paths]
    s1 = min(split_paths)
    s2 = max(split_paths)
    common = s1
    for i in range(len(s1)):
        if s1[i] != s2[i]:
            common = s1[:i]
            break
    return ("/" if isabs_ else "") + "/".join(common)
