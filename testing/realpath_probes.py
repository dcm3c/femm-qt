# The probes behind testing/RealpathTest.py: posixpath.realpath over a
# simulated file system of directories, files and symbolic links -- links to
# links, links up and across, absolute and relative targets, broken links,
# loops -- in each of its three strict modes, for str and bytes paths.
#
# The file system is simulated (os.lstat, os.stat, os.readlink and os.getcwd
# are replaced) so that the answers do not depend on the machine, and so the
# row can run on Windows, which has no such tree to hand. Run under CPython
# 3.15 it writes the expected answers (realpath_expected.txt); run in the
# engine, RealpathTest.py compares.
import os
import posixpath
import stat

ENOENT, ENOTDIR, EINVAL, ELOOP = 2, 20, 22, 40

FS = {
    "/": "dir", "/home": "dir", "/home/u": "dir", "/home/u/f.txt": "file",
    "/home/u/d": "dir", "/home/u/d/sub": "dir", "/home/u/d/sub/g": "file",
    "/home/u/dlink": ("link", "d"), "/home/u/flink": ("link", "f.txt"),
    "/home/u/broken": ("link", "nowhere"), "/home/u/abs": ("link", "/home/u/d/sub"),
    "/home/u/up": ("link", "../u/d/sub"), "/home/u/loop1": ("link", "loop2"),
    "/home/u/loop2": ("link", "loop1"), "/home/u/self": ("link", "self"),
    "/home/u/chain": ("link", "dlink/sub"), "/home/u/dotdot": ("link", "d/.."),
    "/home/u/toroot": ("link", "/"), "/tmp": ("link", "private/tmp"), "/private": "dir",
    "/private/tmp": "dir", "/private/tmp/x": "file", "/home/u/rel2": ("link", "./d//sub/./"),
    "/home/u/brokendir": ("link", "nodir/inner"), "/home/u/fl2": ("link", "flink"),
}


class St:
    def __init__(self, kind):
        if kind == "dir":
            self.st_mode = stat.S_IFDIR | 0o755
        elif kind == "file":
            self.st_mode = stat.S_IFREG | 0o644
        else:
            self.st_mode = stat.S_IFLNK | 0o777
        self.st_ino = 1
        self.st_dev = 1


def _err(cls, code, path):
    return cls(code, "fake", path)


def lookup(p, follow_last, depth=0, asked=None):
    if depth > 40:
        raise _err(OSError, ELOOP, asked or p)
    comps = [c for c in p.split("/") if c]
    cur = "/"
    for i in range(len(comps)):
        c = comps[i]
        if c == ".":
            continue
        if c == "..":
            cur = cur[:cur.rfind("/")] or "/"
            continue
        if FS.get(cur) != "dir":
            if cur in FS:
                raise _err(NotADirectoryError, ENOTDIR, asked or p)
            raise _err(FileNotFoundError, ENOENT, asked or p)
        nxt = cur.rstrip("/") + "/" + c
        if nxt not in FS:
            raise _err(FileNotFoundError, ENOENT, asked or p)
        e = FS[nxt]
        last = i == len(comps) - 1
        if isinstance(e, tuple) and (not last or follow_last):
            t = e[1]
            base = t if t.startswith("/") else (cur.rstrip("/") + "/" + t)
            rest = "/".join(comps[i + 1:])
            return lookup(base + ("/" + rest if rest else ""), follow_last, depth + 1, asked or p)
        cur = nxt
    return cur


def keep_type(fn):
    """Errors name the path in the type it was given, as the system's do."""
    def w(p, *a, **k):
        b = isinstance(p, bytes)
        try:
            return fn(p.decode() if b else p, *a, **k)
        except OSError as e:
            if b:
                raise type(e)(e.errno, e.strerror, e.filename.encode()) from None
            raise
    return w


@keep_type
def f_lstat(p):
    q = lookup(p, False)
    e = FS[q]
    return St("link" if isinstance(e, tuple) else e)


@keep_type
def f_stat(p, *a, **k):
    return St(FS[lookup(p, True)])


def f_readlink(p, *a, **k):
    b = isinstance(p, bytes)
    s = p.decode() if b else p
    try:
        e = FS[lookup(s, False)]
    except OSError as x:
        raise type(x)(x.errno, x.strerror, p) from None
    if not isinstance(e, tuple):
        raise OSError(EINVAL, "fake", p)
    return e[1].encode() if b else e[1]


PATHS = ["f.txt", "d", "d/sub", "d/sub/g", "dlink", "dlink/sub", "dlink/sub/g", "flink",
         "broken", "broken/x", "abs", "abs/g", "up", "up/g", "loop1", "loop1/x", "self",
         "chain", "chain/g", "dotdot", "dotdot/f.txt", "toroot", "toroot/home", "/tmp",
         "/tmp/x", "/tmp/../tmp/x", "rel2", "rel2/g", "brokendir", "brokendir/y", "fl2",
         "missing", "missing/a/b", "d/missing/../sub", "f.txt/x", "flink/x", "d/../dlink",
         "dlink/..", "dlink/../f.txt", "/", "//", "f.txt/", "flink/", "dlink/", "broken/",
         "d/sub/g/.", "f.txt/..", "/home/u//d/./sub/", "..", "../..", ".", "",
         "/home/u/dlink/sub/..", "a/../d", "/private/tmp/../tmp", "dlink/sub/../../f.txt"]

OUT = []


def show(fn):
    try:
        return repr(fn())
    except OSError as e:
        # A loop of links is the platform's ELOOP: 40 on Linux, 62 on macOS
        # and FreeBSD, and 10062 in CPython on Windows.
        code = "ELOOP" if e.errno in (40, 62, 10062) else e.errno
        return "%s errno=%s filename=%r" % (type(e).__name__, code, e.filename)
    except Exception as e:
        return type(e).__name__


saved = {}
for nm in ("lstat", "stat", "readlink", "_readlink", "getcwd", "getcwdb"):
    saved[nm] = getattr(os, nm, None)
os.lstat = f_lstat
os.stat = f_stat
os.readlink = f_readlink
os._readlink = f_readlink
os.getcwd = lambda: "/home/u"
os.getcwdb = lambda: b"/home/u"
try:
    for mode, strict in (("False", False), ("True", True), ("ALLOW_MISSING", posixpath.ALLOW_MISSING)):
        for p in PATHS:
            OUT.append("realpath(%r, strict=%s) => %s"
                       % (p, mode, show(lambda: posixpath.realpath(p, strict=strict))))
            bp = p.encode()
            OUT.append("realpath(%r, strict=%s) => %s"
                       % (bp, mode, show(lambda: posixpath.realpath(bp, strict=strict))))
finally:
    for nm in saved:
        if saved[nm] is None:
            if hasattr(os, nm):
                delattr(os, nm)
        else:
            setattr(os, nm, saved[nm])

if __name__ == "__main__":
    import sys
    text = "\n".join(OUT) + "\n"
    if len(sys.argv) > 1:
        f = open(sys.argv[1], "wb")
        f.write(text.encode("utf-8"))
        f.close()
    else:
        sys.stdout.write(text)
