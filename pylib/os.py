# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# os -- the operating-system interface a script written for CPython expects.
#
# Written for femm-qt against CPython 3.15's behaviour, which
# testing/OsModuleTest.py replays; it is not CPython's file.
#
# The system calls are in the native module _femm_os (libfemm/py_os.cpp),
# which takes positional str arguments and nothing else. This file gives them
# CPython's signatures -- keywords, os.PathLike objects, bytes paths -- and
# holds what CPython itself writes in Python: os.path, makedirs, walk,
# environ and the rest.
#
# Left out, on purpose: file-descriptor I/O (os.open, read, write, pipe --
# a script uses open()), process control (exec*, spawn*, kill, popen), and
# links and permissions (symlink, readlink, chmod, umask).
import sys
import _femm_os as _nt

name = _nt.name

if name == "nt":
    import ntpath as path
    linesep = "\r\n"
else:
    import posixpath as path
    linesep = "\n"

sys.modules["os.path"] = path

curdir = path.curdir
pardir = path.pardir
sep = path.sep
pathsep = path.pathsep
defpath = path.defpath
extsep = path.extsep
altsep = path.altsep
devnull = path.devnull

error = OSError

F_OK = 0
R_OK = 4
W_OK = 2
X_OK = 1
SEEK_SET = 0
SEEK_CUR = 1
SEEK_END = 2

supports_bytes_environ = name != "nt"


# ---- paths as arguments ------------------------------------------------------

class PathLike:
    """The base of an object that names a file-system path through __fspath__."""

    def __fspath__(self):
        raise NotImplementedError


def fspath(path):
    """The str or bytes a path object stands for."""
    if isinstance(path, (str, bytes)):
        return path
    f = getattr(type(path), "__fspath__", None)
    if f is None:
        raise TypeError("expected str, bytes or os.PathLike object, not "
                        + type(path).__name__)
    r = f(path)
    if not isinstance(r, (str, bytes)):
        raise TypeError("expected %s.__fspath__() to return str or bytes, not %s"
                        % (type(path).__name__, type(r).__name__))
    return r


if name == "nt":
    def _enc(s):
        return s.encode("utf-8", "surrogatepass")

    def _dec(b):
        return b.decode("utf-8", "surrogatepass")
else:
    # A POSIX name is bytes, and need not be UTF-8. As in CPython, a byte that
    # does not decode is carried in the str as a lone surrogate
    # (surrogateescape: b"caf\xe9" is "caf\udce9") and turned back on the way
    # to the system, so every name round-trips (_femm_os does both ways).
    _enc = _nt.fsencode
    _dec = _nt.fsdecode


def fsencode(filename):
    """A path as the bytes the system uses: UTF-8, with surrogateescape on
    POSIX."""
    filename = fspath(filename)
    if isinstance(filename, str):
        return _enc(filename)
    return filename


def fsdecode(filename):
    """A path as str: from UTF-8, with surrogateescape on POSIX."""
    filename = fspath(filename)
    if isinstance(filename, bytes):
        return _dec(filename)
    return filename


def _p(path, fn, allow_none=False):
    """A path argument as the str the native call takes, or CPython's error
    for one that is not a path."""
    if isinstance(path, str):
        p = path
    elif isinstance(path, bytes):
        p = _dec(path)
    else:
        f = getattr(type(path), "__fspath__", None)
        if f is None:
            raise TypeError("%s: path should be string, bytes%s or os.PathLike%s, not %s"
                            % (fn, "" if allow_none else "",
                               " or None" if allow_none else "",
                               type(path).__name__))
        p = f(path)
        if isinstance(p, bytes):
            p = _dec(p)
        elif not isinstance(p, str):
            raise TypeError("expected %s.__fspath__() to return str or bytes, not %s"
                            % (type(path).__name__, type(p).__name__))
    if "\x00" in p:
        raise ValueError(fn + ": embedded null character in path")
    return p


def _call(fn, native, path, *rest):
    """native(path, *rest), with the path as the script gave it in any error."""
    p = _p(path, fn)
    if p is path:
        return native(p, *rest)
    try:
        return native(p, *rest)
    except OSError as e:
        err = e
    # a bytes path is named in bytes; a path object by what it stands for
    raise OSError(err.errno, err.strerror, path if isinstance(path, bytes) else p,
                  getattr(err, "winerror", None))


def _call2(fn, native, src, dst):
    s = _p(src, fn)
    d = _p(dst, fn)
    if s is src and d is dst:
        return native(s, d)
    try:
        return native(s, d)
    except OSError as e:
        err = e
    raise OSError(err.errno, err.strerror, src if isinstance(src, bytes) else s,
                  getattr(err, "winerror", None), dst if isinstance(dst, bytes) else d)


# ---- the working directory ---------------------------------------------------

def getcwd():
    """The current working directory."""
    return _nt.getcwd()


def getcwdb():
    """The current working directory, as bytes."""
    return _enc(_nt.getcwd())


def chdir(path):
    """Change the current working directory."""
    _call("chdir", _nt.chdir, path)


# ---- directories -------------------------------------------------------------

_ATTR_DIRECTORY = 0x10
_ATTR_REPARSE = 0x400
_TAG_SYMLINK = 0xA000000C
_TAG_MOUNT_POINT = 0xA0000003


def listdir(path=None):
    """The names in a directory, in no particular order. A bytes path gives
    bytes names."""
    if path is None:
        rows = _nt.scandir(".")
        return [r[0] for r in rows]
    if isinstance(path, (int, float)) and not isinstance(path, bool):
        raise TypeError("listdir: path should be string, bytes, os.PathLike or None, not "
                        + type(path).__name__)
    rows = _call("listdir", _nt.scandir, path)
    if isinstance(fspath(path), bytes):
        return [_enc(r[0]) for r in rows]
    return [r[0] for r in rows]


def ilistdir(path="."):
    """MicroPython's listing: (name, type, inode, size) tuples, with type
    0x4000 for a directory and 0x8000 for a file. Kept for code written for
    MicroPython; os.scandir is CPython's."""
    for e in scandir(path):
        if e.is_dir():
            yield (e.name, 0x4000, 0, 0)
        else:
            yield (e.name, 0x8000, 0, e.stat().st_size)


class DirEntry:
    """One entry of a directory, as os.scandir yields it."""

    def __init__(self, dirpath, row, as_bytes):
        nm = row[0]
        self._row = row
        self._stat = None
        self._lstat = None
        if as_bytes:
            self.name = _enc(nm)
            self.path = path.join(dirpath, self.name)
        else:
            self.name = nm
            self.path = path.join(dirpath, nm)

    def __fspath__(self):
        return self.path

    def __repr__(self):
        return "<DirEntry %r>" % (self.name,)

    def _is_link(self):
        r = self._row
        if r[1] < 0:
            import stat as _st
            return _st.S_ISLNK(self.stat(follow_symlinks=False).st_mode)
        return bool(r[1] & _ATTR_REPARSE) and r[2] == _TAG_SYMLINK

    def is_symlink(self):
        """Whether the entry is a symbolic link."""
        return self._is_link()

    def is_junction(self):
        """Whether the entry is a junction (Windows)."""
        r = self._row
        return r[1] >= 0 and bool(r[1] & _ATTR_REPARSE) and r[2] == _TAG_MOUNT_POINT

    def is_dir(self, *, follow_symlinks=True):
        """Whether the entry is a directory."""
        r = self._row
        if r[1] < 0 or (follow_symlinks and self._is_link()):
            import stat as _st
            try:
                return _st.S_ISDIR(self.stat(follow_symlinks=follow_symlinks).st_mode)
            except OSError:
                return False
        return bool(r[1] & _ATTR_DIRECTORY)

    def is_file(self, *, follow_symlinks=True):
        """Whether the entry is a regular file."""
        r = self._row
        if r[1] < 0 or (follow_symlinks and self._is_link()):
            import stat as _st
            try:
                return _st.S_ISREG(self.stat(follow_symlinks=follow_symlinks).st_mode)
            except OSError:
                return False
        return not (r[1] & _ATTR_DIRECTORY)

    def stat(self, *, follow_symlinks=True):
        """The entry's stat result, fetched once and kept."""
        if follow_symlinks:
            if self._stat is None:
                self._stat = stat(self.path)
            return self._stat
        if self._lstat is None:
            self._lstat = lstat(self.path)
        return self._lstat

    def inode(self):
        """The entry's inode number."""
        return self.stat(follow_symlinks=False).st_ino


class _ScandirIterator:
    def __init__(self, entries):
        self._it = iter(entries)

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._it)

    def close(self):
        self._it = iter(())

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
        return False


def scandir(path=None):
    """An iterator of DirEntry objects for a directory. It is also a context
    manager, as CPython's is."""
    if path is None:
        rows = _nt.scandir(".")
        return _ScandirIterator([DirEntry(".", r, False) for r in rows])
    rows = _call("scandir", _nt.scandir, path)
    base = fspath(path)
    return _ScandirIterator([DirEntry(base, r, isinstance(base, bytes)) for r in rows])


def mkdir(path, mode=0o777, *, dir_fd=None):
    """Create one directory. Its parent must exist."""
    _call("mkdir", _nt.mkdir, path, mode)


def makedirs(name, mode=0o777, exist_ok=False):
    """Create a directory and any parents it needs. An existing directory is
    an error unless exist_ok is true."""
    head, tail = path.split(name)
    if not tail:
        head, tail = path.split(head)
    if head and tail and not path.exists(head):
        try:
            makedirs(head, exist_ok=exist_ok)
        except FileExistsError:
            # another process made it first
            pass
        cdir = curdir
        if isinstance(tail, bytes):
            cdir = curdir.encode("utf-8")
        if tail == cdir:
            return
    try:
        mkdir(name, mode)
    except OSError:
        if not exist_ok or not path.isdir(name):
            raise


def rmdir(path, *, dir_fd=None):
    """Remove an empty directory."""
    _call("rmdir", _nt.rmdir, path)


def removedirs(name):
    """Remove a directory, then each parent that is left empty."""
    rmdir(name)
    head, tail = path.split(name)
    if not tail:
        head, tail = path.split(head)
    while head and tail:
        try:
            rmdir(head)
        except OSError:
            break
        head, tail = path.split(head)


def walk(top, topdown=True, onerror=None, followlinks=False):
    """Walk a directory tree, yielding (dirpath, dirnames, filenames) for
    each directory. With topdown, dirnames may be edited in place to prune
    the walk."""
    top = fspath(top)
    stack = [top]
    islink, join = path.islink, path.join
    while stack:
        top = stack.pop()
        if isinstance(top, tuple):
            yield top
            continue
        dirs = []
        nondirs = []
        walk_dirs = []
        try:
            entries = list(scandir(top))
        except OSError as error:
            if onerror is not None:
                onerror(error)
            continue
        for entry in entries:
            try:
                is_dir = entry.is_dir()
            except OSError:
                is_dir = False
            if is_dir:
                dirs.append(entry.name)
            else:
                nondirs.append(entry.name)
            if not topdown and is_dir:
                if followlinks:
                    walk_into = True
                else:
                    try:
                        walk_into = not entry.is_symlink()
                    except OSError:
                        walk_into = True
                if walk_into:
                    walk_dirs.append(entry.path)
        if topdown:
            yield top, dirs, nondirs
            for dirname in reversed(dirs):
                new_path = join(top, dirname)
                if followlinks or not islink(new_path):
                    stack.append(new_path)
        else:
            stack.append((top, dirs, nondirs))
            for new_path in reversed(walk_dirs):
                stack.append(new_path)


# ---- files -------------------------------------------------------------------

def remove(path, *, dir_fd=None):
    """Remove a file. A directory is an error: os.rmdir removes those."""
    _call("remove", _nt.remove, path)


def unlink(path, *, dir_fd=None):
    """Remove a file. The same as os.remove."""
    _call("unlink", _nt.remove, path)


def rename(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
    """Rename a file or directory. On Windows an existing dst is an error;
    os.replace overwrites."""
    _call2("rename", _nt.rename, src, dst)


def replace(src, dst, *, src_dir_fd=None, dst_dir_fd=None):
    """Rename a file or directory, overwriting dst if it exists."""
    _call2("replace", _nt.replace, src, dst)


def renames(old, new):
    """Rename, creating the directories new needs and removing the ones old
    leaves empty."""
    head, tail = path.split(new)
    if head and tail and not path.exists(head):
        makedirs(head)
    rename(old, new)
    head, tail = path.split(old)
    if head and tail:
        try:
            removedirs(head)
        except OSError:
            pass


def truncate(path, length):
    """Cut a file to at most length bytes, or extend it with zeros."""
    _call("truncate", _nt.truncate, path, length)


def access(path, mode, *, dir_fd=None, effective_ids=False, follow_symlinks=True):
    """Whether the file can be reached in the given mode (F_OK, R_OK, W_OK,
    X_OK). False, not an exception, when it cannot."""
    try:
        return _nt.access(_p(path, "access"), mode)
    except ValueError:
        return False


def utime(path, times=None, *, ns=None, dir_fd=None, follow_symlinks=True):
    """Set a file's access and modification times: times=(atime, mtime) in
    seconds, or ns=(atime_ns, mtime_ns), or neither for now."""
    if times is not None and ns is not None:
        raise ValueError("utime: you may specify either 'times' or 'ns' but not both")
    if ns is not None:
        if not isinstance(ns, tuple) or len(ns) != 2:
            raise TypeError("utime: 'ns' must be a tuple of two ints")
        a_s, a_ns = divmod(ns[0], 1000000000)
        m_s, m_ns = divmod(ns[1], 1000000000)
    else:
        if times is None:
            import time
            t = time.time()
            times = (t, t)
        elif not isinstance(times, tuple) or len(times) != 2:
            raise TypeError("utime: 'times' must be either a tuple of two ints or None")
        a_s = int(times[0] // 1)
        a_ns = int((times[0] - a_s) * 1e9)
        m_s = int(times[1] // 1)
        m_ns = int((times[1] - m_s) * 1e9)
    _call("utime", _nt.utime, path, float(a_s), a_ns, float(m_s), m_ns)


# ---- stat --------------------------------------------------------------------

class stat_result(tuple):
    """What os.stat returns. A tuple of ten integers
        (st_mode, st_ino, st_dev, st_nlink, st_uid, st_gid, st_size,
         st_atime, st_mtime, st_ctime)
    with the times in whole seconds, and the same values as attributes --
    where st_atime, st_mtime and st_ctime are floats, and st_atime_ns and its
    fellows are integers in nanoseconds."""

    def __init__(self, f):
        super().__init__((f[0], f[1], f[2], f[3], f[4], f[5], f[6],
                          f[7] // 1000000000, f[8] // 1000000000, f[9] // 1000000000))
        self.st_mode = f[0]
        self.st_ino = f[1]
        self.st_dev = f[2]
        self.st_nlink = f[3]
        self.st_uid = f[4]
        self.st_gid = f[5]
        self.st_size = f[6]
        self.st_atime_ns = f[7]
        self.st_mtime_ns = f[8]
        self.st_ctime_ns = f[9]
        self.st_atime = f[7] / 1e9
        self.st_mtime = f[8] / 1e9
        self.st_ctime = f[9] / 1e9
        if name == "nt":
            self.st_birthtime_ns = f[10]
            self.st_birthtime = f[10] / 1e9
            self.st_file_attributes = f[11]
            self.st_reparse_tag = f[12]

    def __repr__(self):
        return ("os.stat_result(st_mode=%d, st_ino=%d, st_dev=%d, st_nlink=%d, st_uid=%d, "
                "st_gid=%d, st_size=%d, st_atime=%d, st_mtime=%d, st_ctime=%d)" % tuple(self))


def stat(path, *, dir_fd=None, follow_symlinks=True):
    """The status of a file: its size, times and kind."""
    if isinstance(path, int) and not isinstance(path, bool):
        raise OSError(9, strerror(9))
    return stat_result(_call("stat", _nt.stat, path, bool(follow_symlinks)))


def lstat(path, *, dir_fd=None):
    """Like os.stat, but of a link itself and not of what it points to."""
    return stat_result(_call("lstat", _nt.stat, path, False))


def fstat(fd):
    """Not available: femm-qt's os has no file descriptors."""
    raise OSError(9, strerror(9))


# ---- the environment ---------------------------------------------------------

def _envkey(key):
    if not isinstance(key, str):
        raise TypeError("str expected, not %s" % type(key).__name__)
    return key.upper() if name == "nt" else key


class _Environ:
    """os.environ: the environment as a mapping. Setting or deleting an item
    changes this process's environment too. On Windows a name is found
    whatever its case, and is kept in upper case."""

    def __init__(self):
        self._data = {}
        for k, v in _nt.environ():
            self._data[_envkey(k)] = v

    def __getitem__(self, key):
        try:
            return self._data[_envkey(key)]
        except KeyError:
            pass
        raise KeyError(key)

    def __setitem__(self, key, value):
        k = _envkey(key)
        if not isinstance(value, str):
            raise TypeError("str expected, not %s" % type(value).__name__)
        _nt.putenv(k, value)
        self._data[k] = value

    def __delitem__(self, key):
        k = _envkey(key)
        if k not in self._data:
            raise KeyError(key)
        _nt.unsetenv(k)
        del self._data[k]

    def __contains__(self, key):
        return _envkey(key) in self._data

    def __iter__(self):
        return iter(list(self._data))

    def __len__(self):
        return len(self._data)

    def __repr__(self):
        items = ", ".join("%r: %r" % (k, self._data[k]) for k in self._data)
        return "environ({" + items + "})"

    def get(self, key, default=None):
        k = _envkey(key)
        if k in self._data:
            return self._data[k]
        return default

    def keys(self):
        return list(self._data.keys())

    def values(self):
        return list(self._data.values())

    def items(self):
        return list(self._data.items())

    def copy(self):
        return dict(self._data)

    def setdefault(self, key, value):
        if key not in self:
            self[key] = value
        return self[key]

    def pop(self, key, *default):
        if key in self:
            v = self[key]
            del self[key]
            return v
        if default:
            return default[0]
        raise KeyError(key)

    def update(self, other=(), **kw):
        if hasattr(other, "keys"):
            for k in other.keys():
                self[k] = other[k]
        else:
            for k, v in other:
                self[k] = v
        for k in kw:
            self[k] = kw[k]


environ = _Environ()


def reload_environ():
    """Read the environment again, after something outside os changed it."""
    environ.__init__()


def getenv(key, default=None):
    """The value of an environment variable, or default if it is not set."""
    return environ.get(key, default)


def putenv(name, value):
    """Set an environment variable. os.environ[name] = value does this and
    keeps os.environ in step."""
    if not isinstance(name, str) or not isinstance(value, str):
        raise TypeError("str expected, not %s"
                        % type(name if not isinstance(name, str) else value).__name__)
    environ[name] = value


def unsetenv(name):
    """Remove an environment variable."""
    if not isinstance(name, str):
        raise TypeError("str expected, not %s" % type(name).__name__)
    if name in environ:
        del environ[name]
    else:
        _nt.unsetenv(name)


def get_exec_path(env=None):
    """The directories searched for a program: PATH, split."""
    if env is None:
        env = environ
    path_list = env.get("PATH")
    if path_list is None:
        path_list = defpath
    return path_list.split(pathsep)


# ---- the process and the system ----------------------------------------------

def getpid():
    """This process's id."""
    return _nt.getpid()


def cpu_count():
    """The number of logical processors, or None if it cannot be told."""
    n = _nt.cpu_count()
    return n if n > 0 else None


def process_cpu_count():
    """The number of logical processors this process can use."""
    return cpu_count()


def system(command):
    """Run a command in the system's shell and return its exit status."""
    if not isinstance(command, str):
        raise TypeError("system() argument 'command' must be str, not "
                        + type(command).__name__)
    return _nt.system(command)


def urandom(size):
    """size random bytes from the system's source."""
    if size < 0:
        raise ValueError("negative argument not allowed")
    return _nt.urandom(size)


def getppid():
    """The id of this process's parent."""
    return _nt.getppid()


def waitstatus_to_exitcode(status):
    """The exit code in a wait status, as os.system returns one on POSIX
    (768 for "exit 3"); minus the signal number for a process a signal
    ended. On Windows os.system returns the exit code itself, and this is
    the status shifted right by eight bits, as in CPython."""
    if not isinstance(status, int) or isinstance(status, bool):
        raise TypeError("an integer is required (got type %s)" % type(status).__name__)
    if name == "nt":
        if status < 0:
            raise OverflowError("can't convert negative int to unsigned")
        if status > 0xFFFFFFFF:
            raise OverflowError("Python int too large to convert to C unsigned long")
        return status >> 8
    if status < -0x80000000 or status > 0x7FFFFFFF:
        raise OverflowError("signed integer is greater than maximum"
                            if status > 0 else "signed integer is less than minimum")
    sig = status & 0x7F
    if sig == 0:
        return (status >> 8) & 0xFF
    if sig != 0x7F:
        return -sig
    raise ValueError("invalid wait status: %d" % status)


def strerror(code):
    """The system's message for an error number."""
    return _nt.strerror(code)


def getlogin():
    """The name of the user logged in."""
    return _nt.getlogin()


class terminal_size(tuple):
    """(columns, lines), also as attributes."""

    def __init__(self, t):
        super().__init__(t)
        self.columns = t[0]
        self.lines = t[1]

    def __repr__(self):
        return "os.terminal_size(columns=%d, lines=%d)" % tuple(self)


def get_terminal_size(fd=1):
    """The size of the terminal window. OSError when there is no terminal;
    shutil.get_terminal_size falls back to a default."""
    return terminal_size(_nt.terminal_size())


if name != "nt":
    class uname_result(tuple):
        """(sysname, nodename, release, version, machine), also as
        attributes."""

        def __init__(self, t):
            super().__init__(t)
            self.sysname, self.nodename, self.release, self.version, self.machine = t

        def __repr__(self):
            return ("posix.uname_result(sysname=%r, nodename=%r, release=%r, version=%r, "
                    "machine=%r)" % tuple(self))

    def uname():
        """The system's name, the machine's network name, the release and
        version of the system, and the hardware."""
        return uname_result(_nt.uname())

    def getuid():
        """This process's real user id."""
        return _nt.getuid()

    def geteuid():
        """This process's effective user id."""
        return _nt.geteuid()

    def getgid():
        """This process's real group id."""
        return _nt.getgid()

    def getegid():
        """This process's effective group id."""
        return _nt.getegid()

    def _readlink(p):
        return _nt.readlink(_p(p, "readlink"))

    def _home_of(user):
        return _nt.home_of(user)

if name == "nt":
    def startfile(filepath, operation=None):
        """Open a file with the program Windows associates with it."""
        if operation is None:
            _call("startfile", _nt.startfile, filepath)
        else:
            _call("startfile", _nt.startfile, filepath, operation)

    def listdrives():
        """The drives on this machine: ['C:\\\\', ...]."""
        return _nt.listdrives()

    def _fullpath(p):
        return _nt.fullpath(_p(p, "_getfullpathname"))

    def _finalpath(p):
        return _nt.finalpath(_p(p, "_getfinalpathname"))
