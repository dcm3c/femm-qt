# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# genericpath -- the path functions that are the same on every platform.
#
# Written for femm-qt against CPython 3.15's behaviour, which
# testing/OsModuleTest.py replays; it is not CPython's file. ntpath and
# posixpath import everything here, as CPython's do.
import os
import stat

__all__ = ["commonprefix", "exists", "getatime", "getctime", "getmtime",
           "getsize", "isdevdrive", "isdir", "isfile", "isjunction", "islink",
           "lexists", "samefile", "sameopenfile", "samestat", "ALLOW_MISSING"]


class _AllowMissing:
    def __repr__(self):
        return "os.path.ALLOW_MISSING"


ALLOW_MISSING = _AllowMissing()


def exists(path):
    """Whether path names something. False for a broken link."""
    try:
        os.stat(path)
    except (OSError, ValueError):
        return False
    return True


def lexists(path):
    """Whether path names something, a broken link included."""
    try:
        os.lstat(path)
    except (OSError, ValueError):
        return False
    return True


def isfile(path):
    """Whether path is a regular file."""
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return False
    return stat.S_ISREG(st.st_mode)


def isdir(s):
    """Whether s is a directory."""
    try:
        st = os.stat(s)
    except (OSError, ValueError):
        return False
    return stat.S_ISDIR(st.st_mode)


def islink(path):
    """Whether path is a symbolic link."""
    try:
        st = os.lstat(path)
    except (OSError, ValueError, AttributeError):
        return False
    return stat.S_ISLNK(st.st_mode)


def isjunction(path):
    """Whether path is a junction. Always False off Windows."""
    os.fspath(path)
    return False


def isdevdrive(path):
    """Whether path is on a Windows Dev Drive. Always False here."""
    os.fspath(path)
    return False


def getsize(filename):
    """The size of a file, as os.stat reports it."""
    return os.stat(filename).st_size


def getmtime(filename):
    """The time of last modification, as os.stat reports it."""
    return os.stat(filename).st_mtime


def getatime(filename):
    """The time of last access, as os.stat reports it."""
    return os.stat(filename).st_atime


def getctime(filename):
    """The creation (Windows) or metadata-change time, as os.stat reports it."""
    return os.stat(filename).st_ctime


def commonprefix(m):
    """The longest common leading part of a list of paths, character by character."""
    if not m:
        return ""
    if not isinstance(m[0], (list, tuple)):
        m = tuple(os.fspath(x) for x in m)
    s1 = min(m)
    s2 = max(m)
    for i in range(len(s1)):
        if s1[i] != s2[i]:
            return s1[:i]
    return s1


def samestat(s1, s2):
    """Whether two stat results are of the same file."""
    return s1.st_ino == s2.st_ino and s1.st_dev == s2.st_dev


def samefile(f1, f2):
    """Whether two paths name the same file. Raises if either cannot be stat'ed."""
    return samestat(os.stat(f1), os.stat(f2))


def sameopenfile(fp1, fp2):
    """Whether two file descriptors are of the same file."""
    return samestat(os.fstat(fp1), os.fstat(fp2))


def _splitext(p, sep, altsep, extsep):
    """Split off the extension: the last dot of the last component and what
    follows it. Leading dots of that component are part of the name."""
    sepIndex = p.rfind(sep)
    if altsep:
        altsepIndex = p.rfind(altsep)
        if altsepIndex > sepIndex:
            sepIndex = altsepIndex
    dotIndex = p.rfind(extsep)
    if dotIndex > sepIndex:
        filenameIndex = sepIndex + 1
        while filenameIndex < dotIndex:
            if p[filenameIndex:filenameIndex + 1] != extsep:
                return p[:dotIndex], p[dotIndex:]
            filenameIndex += 1
    return p, p[:0]


def _check_arg_types(funcname, *args):
    hasstr = hasbytes = False
    for s in args:
        if isinstance(s, str):
            hasstr = True
        elif isinstance(s, bytes):
            hasbytes = True
        else:
            raise TypeError("%s() argument must be str, bytes, or os.PathLike object, not %r"
                            % (funcname, type(s).__name__))
    if hasstr and hasbytes:
        raise TypeError("Can't mix strings and bytes in path components")
