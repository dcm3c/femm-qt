# The os module and the OSError family, as a script written for CPython
# expects them.
#
#     build/bin/femm_headless -run testing/OsCPythonTest.py
#
# os was a short native module from the Lua port's days: thirteen functions,
# no keyword arguments, os.stat a bare list, "/" as the separator on Windows,
# and every failure a plain OSError -- FileNotFoundError did not exist, so
# `except FileNotFoundError:` was itself a NameError. A survey against CPython
# 3.15 (1 Dec 2026) found 245 differences in 454 calls.
#
# It is now pylib/os.py over the native _femm_os (libfemm/py_os.cpp), with
# the OSError subclasses from micropython/patches/23. Each check below is
# what CPython does; the Windows-only ones say so. OsModuleTest.py holds the
# agreement of os, the FEMM commands, open() and import on one path, and
# OsPathTest.py the
# pure path functions against CPython's recorded answers.
import errno
import os
import sys
import tempfile

fails = []
count = [0]


def check(label, cond, detail=""):
    count[0] += 1
    if not cond:
        fails.append(label + (": " + str(detail) if detail != "" else ""))


def raises(label, cls, fn, **attrs):
    """fn must raise exactly cls, with the given attributes."""
    count[0] += 1
    try:
        fn()
    except BaseException as e:
        if type(e) is not cls:
            fails.append("%s: raised %s, not %s (%s)" % (label, type(e).__name__, cls.__name__, e))
            return None
        for k in attrs:
            if getattr(e, k, "<no attribute>") != attrs[k]:
                fails.append("%s: %s is %r, not %r" % (label, k, getattr(e, k, "<no attribute>"), attrs[k]))
        return e
    fails.append("%s: did not raise %s" % (label, cls.__name__))
    return None


NT = os.name == "nt"
ROOT = tempfile.mkdtemp()
J = os.path.join


def put(p, data="hello"):
    f = open(p, "w")
    f.write(data)
    f.close()


class PL:
    def __init__(self, p):
        self.p = p

    def __fspath__(self):
        return self.p


# ---- the OSError family ------------------------------------------------------
for nm, parent in (("FileNotFoundError", OSError), ("FileExistsError", OSError),
                   ("PermissionError", OSError), ("NotADirectoryError", OSError),
                   ("IsADirectoryError", OSError), ("TimeoutError", OSError),
                   ("InterruptedError", OSError), ("BlockingIOError", OSError),
                   ("ChildProcessError", OSError), ("ProcessLookupError", OSError),
                   ("ConnectionError", OSError), ("BrokenPipeError", ConnectionError),
                   ("ConnectionAbortedError", ConnectionError),
                   ("ConnectionRefusedError", ConnectionError),
                   ("ConnectionResetError", ConnectionError),
                   ("ModuleNotFoundError", ImportError)):
    try:
        c = eval(nm)
        check(nm + " is a " + parent.__name__, issubclass(c, parent) and c.__name__ == nm)
    except NameError:
        check(nm + " exists", False)

e = OSError(errno.ENOENT, "msg", "f.txt")
check("OSError(ENOENT) is FileNotFoundError", type(e) is FileNotFoundError)
check("args are (errno, strerror)", e.args == (errno.ENOENT, "msg"), e.args)
check("attributes", (e.errno, e.strerror, e.filename, e.filename2) == (errno.ENOENT, "msg", "f.txt", None))
check("str", str(e) == "[Errno %d] msg: 'f.txt'" % errno.ENOENT, str(e))
check("repr", repr(e) == "FileNotFoundError(%d, 'msg')" % errno.ENOENT, repr(e))
check("two names", str(OSError(errno.ENOENT, "m", "a", None, "b")).endswith("m: 'a' -> 'b'"))
check("EEXIST", type(OSError(errno.EEXIST, "m")) is FileExistsError)
check("EACCES", type(OSError(errno.EACCES, "m")) is PermissionError)
check("EPERM", type(OSError(errno.EPERM, "m")) is PermissionError)
check("ENOTDIR", type(OSError(errno.ENOTDIR, "m")) is NotADirectoryError)
check("EISDIR", type(OSError(errno.EISDIR, "m")) is IsADirectoryError)
check("another errno stays OSError", type(OSError(errno.EINVAL, "m")) is OSError)
check("one argument", (str(OSError("x")), OSError("x").strerror, OSError("x").filename) == ("x", None, None))
check("no arguments", (OSError().args, str(OSError())) == ((), ""))
check("a subclass is kept", type(FileNotFoundError(errno.EEXIST, "m")) is FileNotFoundError)
check("repr of one argument", repr(ValueError("x")) == "ValueError('x')", repr(ValueError("x")))
check("repr of none", repr(ValueError()) == "ValueError()", repr(ValueError()))
check("repr of two", repr(ValueError(1, 2)) == "ValueError(1, 2)", repr(ValueError(1, 2)))
if NT:
    w = OSError(0, "m", "f", 183)
    check("winerror decides errno", (type(w) is FileExistsError, w.errno, w.winerror) == (True, errno.EEXIST, 183))
    check("winerror text", str(w) == "[WinError 183] m: 'f'", str(w))


class Mine(OSError):
    pass


check("a Python subclass", isinstance(Mine(errno.ENOENT, "m", "f"), OSError)
      and Mine(errno.ENOENT, "m", "f").filename == "f")

missing = J(ROOT, "no_such_file")
e = raises("open() of a missing file", FileNotFoundError, lambda: open(missing, "r"),
           errno=errno.ENOENT, filename=missing)
if e is not None:
    check("open(): str", str(e) == "[Errno %d] No such file or directory: %r" % (errno.ENOENT, missing), str(e))
    check("open(): args", e.args == (errno.ENOENT, "No such file or directory"), e.args)
count[0] += 1
try:
    open(missing, "r")
    fails.append("except FileNotFoundError: nothing raised")
except FileNotFoundError:
    pass
except OSError:
    fails.append("except FileNotFoundError: the OSError arm caught it instead")
raises("import of a missing module", ModuleNotFoundError, lambda: __import__("no_such_module_zz"))
count[0] += 1
try:
    __import__("no_such_module_zz")
except ImportError as e:
    if str(e) != "No module named 'no_such_module_zz'":
        fails.append("ModuleNotFoundError text: " + str(e))

# ---- the module's shape ------------------------------------------------------
check("os.name", os.name in ("nt", "posix"))
check("os.sep", os.sep == ("\\" if NT else "/") and os.path.sep == os.sep)
check("os.altsep", os.altsep == ("/" if NT else None))
check("os.linesep", os.linesep == ("\r\n" if NT else "\n"))
check("os.pathsep", os.pathsep == (";" if NT else ":"))
check("os.curdir, pardir, extsep", (os.curdir, os.pardir, os.extsep) == (".", "..", "."))
check("os.devnull", os.devnull == ("nul" if NT else "/dev/null"))
check("os.error", os.error is OSError)
check("sys.modules['os.path']", sys.modules["os.path"] is os.path)
check("os.path's name", os.path.__name__ == ("ntpath" if NT else "posixpath"))
gone = [n for n in ("walk", "scandir", "replace", "environ", "fspath", "fsencode", "fsdecode",
                    "utime", "access", "truncate", "removedirs", "renames", "getpid", "cpu_count",
                    "urandom", "strerror", "system", "lstat", "getenv", "putenv", "unsetenv",
                    "get_exec_path", "get_terminal_size", "getlogin", "getcwdb", "PathLike",
                    "DirEntry", "stat_result", "terminal_size", "listdir", "mkdir", "makedirs",
                    "remove", "unlink", "rename", "rmdir", "stat", "chdir", "getcwd")
        if not hasattr(os, n)]
check("os names", not gone, gone)
gone = [n for n in ("abspath", "basename", "commonpath", "commonprefix", "dirname", "exists",
                    "expanduser", "expandvars", "getatime", "getctime", "getmtime", "getsize",
                    "isabs", "isdir", "isfile", "islink", "ismount", "join", "lexists",
                    "normcase", "normpath", "realpath", "relpath", "samefile", "samestat",
                    "split", "splitdrive", "splitext", "splitroot") if not hasattr(os.path, n)]
check("os.path names", not gone, gone)

# ---- paths as arguments ------------------------------------------------------
check("fspath", (os.fspath("a"), os.fspath(b"a"), os.fspath(PL("p"))) == ("a", b"a", "p"))
raises("fspath(3)", TypeError, lambda: os.fspath(3))
check("fsencode / fsdecode", (os.fsencode("\u00c4"), os.fsdecode(b"\xc3\x84")) == (b"\xc3\x84", "\u00c4"))

# ---- the working directory ---------------------------------------------------
start = os.getcwd()
check("getcwd is absolute", os.path.isabs(start), start)
if NT:
    check("getcwd has backslashes", "/" not in start, start)
check("chdir returns None", os.chdir(ROOT) is None)
check("getcwd follows chdir", os.path.samefile(os.getcwd(), ROOT))
check("chdir by keyword", os.chdir(path=ROOT) is None)
check("chdir to a path object", os.chdir(PL(ROOT)) is None)
raises("chdir to nothing", FileNotFoundError, lambda: os.chdir(missing), errno=errno.ENOENT, filename=missing)
raises("chdir(3.5)", TypeError, lambda: os.chdir(3.5))
check("getcwdb", os.getcwdb() == os.getcwd().encode("utf-8"))

# ---- making and listing ------------------------------------------------------
os.mkdir(J(ROOT, "d"))
raises("mkdir of an existing directory", FileExistsError, lambda: os.mkdir(J(ROOT, "d")),
       errno=errno.EEXIST, filename=J(ROOT, "d"))
raises("mkdir with no parent", FileNotFoundError, lambda: os.mkdir(J(ROOT, "no", "d")), errno=errno.ENOENT)
check("mkdir(path, mode)", os.mkdir(J(ROOT, "d2"), 0o777) is None)
check("mkdir(path=, mode=)", os.mkdir(path=J(ROOT, "d3"), mode=0o755) is None)
check("mkdir of a path object", os.mkdir(PL(J(ROOT, "d4"))) is None and os.path.isdir(J(ROOT, "d4")))
check("mkdir, a name with an umlaut", os.mkdir(J(ROOT, "\u00c4rger \u00fcber")) is None
      and "\u00c4rger \u00fcber" in os.listdir(ROOT))
os.makedirs(J(ROOT, "a", "b", "c"))
check("makedirs makes each level", os.path.isdir(J(ROOT, "a", "b", "c")))
raises("makedirs of an existing directory", FileExistsError, lambda: os.makedirs(J(ROOT, "a", "b", "c")))
check("makedirs(exist_ok=True)", os.makedirs(J(ROOT, "a", "b", "c"), exist_ok=True) is None)
check("makedirs(name, mode, exist_ok)", os.makedirs(J(ROOT, "a", "b", "c"), 0o777, True) is None)
put(J(ROOT, "f.txt"))
put(J(ROOT, "g.dat"), "0123456789")
raises("makedirs over a file, exist_ok or not", FileExistsError,
       lambda: os.makedirs(J(ROOT, "f.txt"), exist_ok=True))
check("makedirs with a trailing separator", os.makedirs(J(ROOT, "t", "u") + os.sep) is None
      and os.path.isdir(J(ROOT, "t", "u")))
names = sorted(os.listdir(ROOT))
check("listdir", "f.txt" in names and "d" in names and "." not in names, names)
check("listdir with no argument", sorted(os.listdir()) == names)
check("listdir(path=)", sorted(os.listdir(path=ROOT)) == names)
check("listdir of bytes gives bytes", sorted(os.listdir(ROOT.encode("utf-8"))) == [n.encode("utf-8") for n in names])
check("listdir of an empty directory", os.listdir(J(ROOT, "d")) == [])
raises("listdir of nothing", FileNotFoundError, lambda: os.listdir(missing), errno=errno.ENOENT, filename=missing)
raises("listdir of a file", NotADirectoryError, lambda: os.listdir(J(ROOT, "f.txt")), errno=errno.ENOTDIR)

# ---- stat --------------------------------------------------------------------
st = os.stat(J(ROOT, "g.dat"))
check("stat is a tuple of ten", isinstance(st, tuple) and len(st) == 10 and type(st).__name__ == "stat_result")
check("stat: size", st.st_size == 10 and st[6] == 10)
check("stat: the tuple's times are whole seconds", all(type(x) is int for x in st))
check("stat: st_mtime is a float", type(st.st_mtime) is float and st[8] == int(st.st_mtime))
check("stat: st_mtime_ns", type(st.st_mtime_ns) is int and abs(st.st_mtime_ns / 1e9 - st.st_mtime) < 1e-3)
import stat as statmod
check("stat: a file's mode", statmod.S_ISREG(st.st_mode) and not statmod.S_ISDIR(st.st_mode))
check("stat: a directory's mode", statmod.S_ISDIR(os.stat(J(ROOT, "d")).st_mode))
check("stat: repr", repr(st).startswith("os.stat_result(st_mode="), repr(st)[:30])
check("stat(path=)", os.stat(path=J(ROOT, "g.dat")).st_size == 10)
check("stat of a path object", os.stat(PL(J(ROOT, "g.dat"))).st_size == 10)
check("lstat", os.lstat(J(ROOT, "g.dat")).st_size == 10)
raises("stat of nothing", FileNotFoundError, lambda: os.stat(missing), errno=errno.ENOENT, filename=missing)
raises("stat of a name with a NUL", ValueError, lambda: os.stat("a\x00b"))
if NT:
    check("stat: Windows modes", (oct(st.st_mode), oct(os.stat(J(ROOT, "d")).st_mode)) == ("0o100666", "0o40777"))
    check("stat: Windows fields", hasattr(st, "st_file_attributes") and hasattr(st, "st_birthtime"))
    e = raises("a Windows error carries its code", FileNotFoundError, lambda: os.stat(missing), winerror=2)
    if e is not None:
        check("a Windows error's text", str(e).startswith("[WinError 2] ") and str(e).endswith(": %r" % missing), str(e))

# ---- os.path, the functions that look at the system -------------------------
check("exists, isfile, isdir of a file", (os.path.exists(J(ROOT, "f.txt")), os.path.isfile(J(ROOT, "f.txt")),
                                          os.path.isdir(J(ROOT, "f.txt"))) == (True, True, False))
check("exists, isfile, isdir of a directory", (os.path.exists(J(ROOT, "d")), os.path.isfile(J(ROOT, "d")),
                                               os.path.isdir(J(ROOT, "d"))) == (True, False, True))
check("exists of nothing", (os.path.exists(missing), os.path.isfile(missing), os.path.isdir(missing),
                            os.path.exists(""), os.path.exists("a\x00b")) == (False,) * 5)
check("exists of a path object", os.path.exists(PL(J(ROOT, "f.txt"))))
raises("exists(None)", TypeError, lambda: os.path.exists(None))
check("getsize", os.path.getsize(J(ROOT, "g.dat")) == 10)
raises("getsize of nothing", FileNotFoundError, lambda: os.path.getsize(missing))
check("getmtime", type(os.path.getmtime(J(ROOT, "g.dat"))) is float)
check("samefile", os.path.samefile(J(ROOT, "g.dat"), J(ROOT, "d", "..", "g.dat"))
      and not os.path.samefile(J(ROOT, "g.dat"), J(ROOT, "f.txt")))
check("abspath of a relative name", os.path.abspath("x") == J(os.getcwd(), "x"))
check("abspath collapses ..", os.path.abspath(J(ROOT, "d", "..", "f.txt")) == J(os.path.abspath(ROOT), "f.txt"))
check("abspath('')", os.path.abspath("") == os.getcwd())
check("relpath", os.path.relpath(J(ROOT, "a", "b"), J(ROOT, "a")) == "b"
      and os.path.relpath(J(ROOT, "a"), J(ROOT, "a", "b")) == "..")
raises("relpath('')", ValueError, lambda: os.path.relpath(""))
check("realpath of a name that is not there", os.path.realpath(missing).endswith("no_such_file"))
if NT:
    check("abspath answers in backslashes", os.path.abspath("C:/x/./y/") == "C:\\x\\y")
    check("join adds a backslash, and keeps what was written", J("c:/x", "y") == "c:/x\\y")
    check("a trailing separator on a file", not os.path.exists(J(ROOT, "f.txt") + os.sep))
    check("either separator reaches the file", os.path.isfile(J(ROOT, "f.txt").replace("\\", "/")))
    check("realpath spells it as the disk does",
          os.path.realpath(J(ROOT, "F.TXT")) == os.path.realpath(J(ROOT, "f.txt")))

# ---- the environment ---------------------------------------------------------
os.environ["FEMM_OS_TEST"] = "v1"
check("environ: set and get", os.environ["FEMM_OS_TEST"] == "v1" and os.getenv("FEMM_OS_TEST") == "v1")
check("environ: in", "FEMM_OS_TEST" in os.environ and "FEMM_OS_NOPE" not in os.environ)
check("environ: get with a default", os.environ.get("FEMM_OS_NOPE", "d") == "d" and os.getenv("FEMM_OS_NOPE") is None)
check("getenv(key, default)", os.getenv("FEMM_OS_NOPE", "d") == "d" and os.getenv("FEMM_OS_NOPE", default=7) == 7)
raises("environ: a missing name", KeyError, lambda: os.environ["FEMM_OS_NOPE"])
raises("environ: a value that is not a str", TypeError, lambda: os.environ.__setitem__("FEMM_OS_TEST", 3))
raises("getenv(3)", TypeError, lambda: os.getenv(3))
check("environ: iteration", "FEMM_OS_TEST" in list(os.environ) and "FEMM_OS_TEST" in os.environ.keys())
check("environ: a child process sees it",
      os.system('if not "%FEMM_OS_TEST%"=="v1" exit 7' if NT else '[ "$FEMM_OS_TEST" = v1 ]') == 0)
del os.environ["FEMM_OS_TEST"]
check("environ: del", "FEMM_OS_TEST" not in os.environ and os.getenv("FEMM_OS_TEST") is None)
raises("environ: del of a missing name", KeyError, lambda: os.environ.__delitem__("FEMM_OS_NOPE"))
check("environ: pop and setdefault", os.environ.setdefault("FEMM_OS_SD", "s") == "s"
      and os.environ.pop("FEMM_OS_SD") == "s" and os.environ.pop("FEMM_OS_SD", "gone") == "gone")
if NT:
    os.environ["femm_os_low"] = "v"
    check("environ: Windows names fold to upper case", "FEMM_OS_LOW" in list(os.environ)
          and os.environ["Femm_Os_Low"] == "v")
    del os.environ["FEMM_OS_LOW"]
os.environ["FEMM_OS_V"] = "val"
check("expandvars", os.path.expandvars("$FEMM_OS_V/${FEMM_OS_V}/$FEMM_OS_NOPE") == "val/val/$FEMM_OS_NOPE")
if NT:
    check("expandvars: %name%", os.path.expandvars("%FEMM_OS_V%-%FEMM_OS_NOPE%") == "val-%FEMM_OS_NOPE%")
check("expanduser", os.path.expanduser("~") != "~" and os.path.expanduser("x~") == "x~")
check("get_exec_path", os.get_exec_path({"PATH": "a" + os.pathsep + "b"}) == ["a", "b"])

# ---- times, access, size -----------------------------------------------------
g = J(ROOT, "g.dat")
os.utime(g, (1000000000, 1500000000))
check("utime(times)", (os.stat(g)[7], os.stat(g)[8]) == (1000000000, 1500000000))
os.utime(g, ns=(1600000000123456700, 1700000000987654300))
check("utime(ns=)", abs(os.stat(g).st_mtime_ns - 1700000000987654300) < 1000, os.stat(g).st_mtime_ns)
raises("utime of nothing", FileNotFoundError, lambda: os.utime(missing, (1, 2)))
raises("utime with both", ValueError, lambda: os.utime(g, (1, 2), ns=(1, 2)))
check("access", os.access(g, os.F_OK) and os.access(g, os.R_OK | os.W_OK) and not os.access(missing, os.F_OK))
os.truncate(g, 4)
check("truncate shortens", os.path.getsize(g) == 4)
os.truncate(g, 12)
check("truncate lengthens", os.path.getsize(g) == 12)
raises("truncate of nothing", FileNotFoundError, lambda: os.truncate(missing, 0))

# ---- scandir and walk --------------------------------------------------------
os.makedirs(J(ROOT, "tree", "a", "aa"))
os.makedirs(J(ROOT, "tree", "b"))
for p in (("t1.txt",), ("a", "a1.txt"), ("a", "aa", "aa1.txt"), ("b", "b1.txt")):
    put(J(ROOT, "tree", *p))
tree = J(ROOT, "tree")
ents = sorted((e.name, e.path, e.is_dir(), e.is_file(), e.is_symlink()) for e in os.scandir(tree))
check("scandir", ents == [("a", J(tree, "a"), True, False, False), ("b", J(tree, "b"), True, False, False),
                          ("t1.txt", J(tree, "t1.txt"), False, True, False)], ents)
with os.scandir(tree) as it:
    check("scandir is a context manager", sorted(e.name for e in it) == ["a", "b", "t1.txt"])
check("scandir: an entry's stat and fspath", [(e.stat().st_size, os.fspath(e)) for e in os.scandir(tree)
                                             if e.is_file()] == [(5, J(tree, "t1.txt"))])
check("scandir: repr", sorted(repr(e) for e in os.scandir(tree))[0] == "<DirEntry 'a'>")
raises("scandir of nothing", FileNotFoundError, lambda: os.scandir(missing))
w = sorted((d, sorted(dirs), sorted(files)) for d, dirs, files in os.walk(tree))
check("walk", w == [(tree, ["a", "b"], ["t1.txt"]), (J(tree, "a"), ["aa"], ["a1.txt"]),
                    (J(tree, "a", "aa"), [], ["aa1.txt"]), (J(tree, "b"), [], ["b1.txt"])], w)
check("walk goes top down", [d for d, _, _ in os.walk(tree)][0] == tree)
check("walk(topdown=False) ends at the top", [d for d, _, _ in os.walk(tree, topdown=False)][-1] == tree)
seen = []
for d, dirs, files in os.walk(tree):
    if "a" in dirs:
        dirs.remove("a")
    seen.append(d)
check("walk: a pruned directory is not entered", sorted(seen) == [tree, J(tree, "b")], seen)
errs = []
check("walk of nothing yields nothing", list(os.walk(missing, onerror=errs.append)) == []
      and len(errs) == 1 and type(errs[0]) is FileNotFoundError)

# ---- renaming and removing ---------------------------------------------------
put(J(ROOT, "r1.txt"), "one")
put(J(ROOT, "r2.txt"), "two")
check("rename", os.rename(J(ROOT, "r1.txt"), J(ROOT, "r1b.txt")) is None
      and os.path.exists(J(ROOT, "r1b.txt")) and not os.path.exists(J(ROOT, "r1.txt")))
e = raises("rename of nothing", FileNotFoundError, lambda: os.rename(missing, J(ROOT, "x")),
           errno=errno.ENOENT, filename=missing, filename2=J(ROOT, "x"))
if e is not None:
    check("rename: both names in the text", str(e).endswith("%r -> %r" % (missing, J(ROOT, "x"))), str(e))
if NT:
    raises("rename onto an existing file (Windows)", FileExistsError,
           lambda: os.rename(J(ROOT, "r1b.txt"), J(ROOT, "r2.txt")), errno=errno.EEXIST)
check("rename(src=, dst=)", os.rename(src=J(ROOT, "r1b.txt"), dst=J(ROOT, "r1c.txt")) is None)
os.replace(J(ROOT, "r1c.txt"), J(ROOT, "r2.txt"))
f = open(J(ROOT, "r2.txt"), "r")
check("replace overwrites", f.read() == "one" and not os.path.exists(J(ROOT, "r1c.txt")))
f.close()
raises("replace of nothing", FileNotFoundError, lambda: os.replace(missing, J(ROOT, "x")))
os.renames(J(ROOT, "r2.txt"), J(ROOT, "n1", "n2", "r3.txt"))
check("renames makes the directories", os.path.isfile(J(ROOT, "n1", "n2", "r3.txt")))
os.renames(J(ROOT, "n1", "n2", "r3.txt"), J(ROOT, "r2.txt"))
check("renames removes the ones left empty", not os.path.exists(J(ROOT, "n1")))
check("remove", os.remove(J(ROOT, "r2.txt")) is None and not os.path.exists(J(ROOT, "r2.txt")))
raises("remove of nothing", FileNotFoundError, lambda: os.remove(missing), errno=errno.ENOENT, filename=missing)
# Windows, macOS and FreeBSD refuse it as "not permitted"; Linux says "is a
# directory". Either way it is one of these two, and the directory stays.
count[0] += 1
try:
    os.remove(J(ROOT, "d"))
    fails.append("remove of a directory: did not raise")
except (PermissionError, IsADirectoryError) as e:
    if NT and type(e) is not PermissionError:
        fails.append("remove of a directory: %s on Windows" % type(e).__name__)
except OSError as e:
    fails.append("remove of a directory: plain %s" % type(e).__name__)
check("remove of a directory leaves it", os.path.isdir(J(ROOT, "d")))
put(J(ROOT, "u.txt"))
check("unlink(path=)", os.unlink(path=J(ROOT, "u.txt")) is None and not os.path.exists(J(ROOT, "u.txt")))
e = raises("rmdir of a directory with something in it", OSError, lambda: os.rmdir(tree), errno=errno.ENOTEMPTY)
raises("rmdir of nothing", FileNotFoundError, lambda: os.rmdir(missing))
raises("rmdir of a file", NotADirectoryError, lambda: os.rmdir(J(ROOT, "f.txt")))
check("rmdir", os.rmdir(J(ROOT, "d")) is None and not os.path.exists(J(ROOT, "d")))
os.removedirs(J(ROOT, "a", "b", "c"))
check("removedirs removes each empty level", not os.path.exists(J(ROOT, "a")) and os.path.isdir(ROOT))
os.chdir(start)

# ---- the process and the system ----------------------------------------------
check("getpid", type(os.getpid()) is int and os.getpid() > 0)
check("cpu_count", os.cpu_count() >= 1)
r = os.urandom(16)
check("urandom", type(r) is bytes and len(r) == 16 and r != os.urandom(16) and os.urandom(0) == b"")
raises("urandom(-1)", ValueError, lambda: os.urandom(-1))
check("strerror", os.strerror(errno.ENOENT) == "No such file or directory")
check("system", os.system("exit 0") == 0 and os.system("exit 3") != 0)
check("terminal_size", (os.terminal_size((80, 24)).columns, os.terminal_size((80, 24)).lines,
                        os.terminal_size((80, 24))[0]) == (80, 24, 80))
if NT:
    check("listdrives", type(os.listdrives()) is list and len(os.listdrives()) >= 1)
check("getppid", type(os.getppid()) is int and os.getppid() > 0 and os.getppid() != os.getpid())
# os.system's answer: the exit code itself on Windows, a wait status on POSIX
# (768 for "exit 3"); waitstatus_to_exitcode turns a wait status into the code.
check("waitstatus_to_exitcode", (os.waitstatus_to_exitcode(0), os.waitstatus_to_exitcode(768)) == (0, 3))
if not NT:
    check("waitstatus_to_exitcode(os.system(...))",
          os.waitstatus_to_exitcode(os.system("exit 3")) == 3)
    check("waitstatus_to_exitcode of a signal", os.waitstatus_to_exitcode(9) == -9)
    raises("waitstatus_to_exitcode of a stopped process", ValueError,
           lambda: os.waitstatus_to_exitcode(0x137f))
raises("waitstatus_to_exitcode('3')", TypeError, lambda: os.waitstatus_to_exitcode("3"))

# ---- POSIX: names that are not UTF-8, links, times, the rest ------------------
# From an Ubuntu pass (1 Dec 2026). A POSIX name is bytes and need not be
# UTF-8; one such name made a whole directory unreadable. As in CPython, a byte
# that does not decode is carried in the str as a lone surrogate and turned
# back on the way to the system.
if not NT:
    P = tempfile.mkdtemp()
    bad = os.fsdecode(b"caf\xe9")
    check("fsdecode: surrogateescape", bad == "caf\udce9", repr(bad))
    check("fsencode: surrogateescape", os.fsencode("caf\udce9") == b"caf\xe9")
    check("fsencode of valid UTF-8", os.fsencode("Ä") == b"\xc3\x84")
    put(J(P, "ok.txt"))
    try:
        put(J(P, bad), "latin")
        made = True
    except OSError:
        # macOS's APFS refuses a name that is not UTF-8 (EILSEQ): there is
        # nothing to list, and nothing to test, on such a file system
        made = False
        print("  (the file system refuses a name that is not UTF-8: that part is skipped)")
    if made:
        check("listdir with a name that is not UTF-8", sorted(os.listdir(P)) == sorted([bad, "ok.txt"]),
              sorted(os.listdir(P)))
        check("listdir(bytes) gives the raw name", sorted(os.listdir(os.fsencode(P))) ==
              sorted([b"caf\xe9", b"ok.txt"]), sorted(os.listdir(os.fsencode(P))))
        check("scandir with it", sorted(e.name for e in os.scandir(P)) == sorted([bad, "ok.txt"]))
        check("walk with it", sorted(f for _, _, fs in os.walk(P) for f in fs) == sorted([bad, "ok.txt"]))
        f = open(J(P, bad), "r")
        check("open() of it reads the same file", f.read() == "latin")
        f.close()
        check("stat of it", os.stat(J(P, bad)).st_size == 5)
        os.rename(J(P, bad), J(P, bad + "2"))
        check("rename of it", os.path.exists(J(P, bad + "2")) and not os.path.exists(J(P, bad)))
        os.remove(J(P, bad + "2"))
    # open() of a directory: refused at open(), as CPython refuses it
    raises("open() of a directory", IsADirectoryError, lambda: open(P, "r"), errno=errno.EISDIR)
    # utime keeps nanoseconds
    os.utime(J(P, "ok.txt"), ns=(1000000001123456789, 1000000001987654321))
    check("utime(ns=) keeps nanoseconds", os.stat(J(P, "ok.txt")).st_mtime_ns == 1000000001987654321,
          os.stat(J(P, "ok.txt")).st_mtime_ns)
    # realpath follows links (the system's realpath; RealpathTest has the detail)
    os.mkdir(J(P, "real"))
    check("realpath of a plain path", os.path.realpath(J(P, "real", ".", "..", "real")) ==
          os.path.join(os.path.realpath(P), "real"))
    # the POSIX-only names
    for nm in ("getuid", "geteuid", "getgid", "getegid", "uname"):
        check("os." + nm, hasattr(os, nm))
    u = os.uname()
    check("uname", len(u) == 5 and u.sysname == u[0] and len(u.sysname) > 0)
    check("getuid", type(os.getuid()) is int and os.getuid() >= 0)
    check("expanduser('~name') of nobody", os.path.expanduser("~nosuchuser_zz/x") == "~nosuchuser_zz/x")
    # every POSIX system has a root user, whose home is an absolute path
    r = os.path.expanduser("~root/x")
    check("expanduser('~root')", r.startswith("/") and r.endswith("/x"), r)
    shutil_rm = __import__("shutil").rmtree
    shutil_rm(P)
else:
    # Windows: a directory cannot be opened at all, and the error is PermissionError
    raises("open() of a directory", PermissionError, lambda: open(ROOT, "r"), errno=errno.EACCES)

# ---- the modules built on os still work --------------------------------------
import glob
import shutil
put(J(ROOT, "s1.txt"))
check("glob", [os.path.basename(p) for p in glob.glob(J(ROOT, "s*.txt"))] == ["s1.txt"])
shutil.copyfile(J(ROOT, "s1.txt"), J(ROOT, "s2.txt"))
check("shutil.copyfile", os.path.getsize(J(ROOT, "s2.txt")) == 5)
shutil.rmtree(ROOT)
check("shutil.rmtree", not os.path.exists(ROOT))

if fails:
    for m in fails:
        print("   " + m)
    print("os module: %d FAILED of %d" % (len(fails), count[0]))
else:
    print("os module: %d checks of what CPython does -- the OSError subclasses and their "
          "errno, filename and text; keyword and path-object arguments; os.stat's result; "
          "environ; scandir and walk; rename, replace and the removers; and glob and shutil "
          "on top of it" % count[0])
