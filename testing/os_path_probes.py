# The probes behind testing/OsPathTest.py: every os.path function that only
# takes a path apart or puts one together, for Windows paths (ntpath) and
# POSIX paths (posixpath), over a few hundred inputs.
#
# None of these touch a file, the working directory or the environment, so
# the output is the same on every platform and in every interpreter that has
# CPython's os.path. Run under CPython 3.15 it writes the expected answers
# (os_path_expected.txt); run in the engine, OsPathTest.py compares.
import ntpath
import posixpath


def show(fn):
    try:
        return repr(fn())
    except BaseException as e:
        # the class only: CPython's wording of a TypeError is not the contract
        return "RAISES " + type(e).__name__


OUT = []


def P(label, fn):
    OUT.append("%s => %s" % (label, show(fn)))


class PL:
    def __init__(self, p):
        self.p = p

    def __fspath__(self):
        return self.p


NT = ["", ".", "..", "a", "a.b", "a/b", "a\\b", "a/b/", "a\\b\\", "/a", "\\a", "/", "\\",
      "C:", "c:", "C:\\", "C:/", "C:a", "C:a\\b", "C:\\a\\b.txt", "C:/a/b.txt",
      "c:\\A\\..\\b", "C:\\a\\.\\b\\", "C:\\\\a\\\\b", "C:\\..\\a", "C:..\\a", "C:.",
      "\\\\srv\\share", "\\\\srv\\share\\", "\\\\srv\\share\\x.y", "//srv/share/x",
      "\\\\srv", "\\\\srv\\", "\\\\", "\\\\\\a", "\\\\?\\C:\\a\\b", "\\\\?\\UNC\\srv\\share\\x",
      "\\\\.\\COM1", "\\\\?\\", "//?/c:/x",
      "a.tar.gz", ".bashrc", "a.", "a..", "...", ".a.b", "..a", "dir.d/file", "dir.d\\file",
      "a b.txt", "\u00c4.fem", "a//b", "a\\\\b", "a/./b", "x/../y", "x/../../y", "../x",
      "..\\..\\x", ".\\x", "./", ".\\", " ", "a.b.c/d.e\\f", "a/b/../../..", "a\\b\\..\\..\\..\\c",
      "CON", "con.txt", "NUL", "nul.fem", "COM1", "LPT9", "a/NUL/b", "a*b", "a?", "x.", "x ",
      "a:b", "1:\\x", "::", "C::\\x", "\\a\\b\\", "/a/b/", "a/b\\c/d", "~", "~/x", "~user\\x",
      "$HOME/x", "%TEMP%\\x", "\t", "a\nb"]

POSIX = ["", ".", "..", "a", "a.b", "a/b", "a/b/", "/a", "/", "//", "///", "//a", "///a",
         "//a/b", "/a/b/", "/a//b", "/a/./b", "/a/../b", "/../a", "/..", "../a", "../../a",
         "a/..", "a/../..", "a/../../b", "./a", "./", "a/.", "a//", "a.tar.gz", ".bashrc",
         "a.", "a..", "...", ".a.b", "..a", "dir.d/file", "a b.txt", "\u00c4.fem",
         "a\\b", "C:\\a", "C:/a/b", "\\\\srv\\share", "~", "~/x", "~user/x", "$HOME/x",
         "/a/b/../../../c", "a/b/c/../../..", " ", "/.", "/./", "//./a", "/a/b.c/d", "x/../y"]

ONE = ["normcase", "isabs", "splitdrive", "splitroot", "split", "splitext", "basename",
       "dirname", "normpath"]

for modname, mod, inputs in (("ntpath", ntpath, NT), ("posixpath", posixpath, POSIX)):
    for fn in ONE:
        f = getattr(mod, fn)
        for s in inputs:
            P("%s.%s(%r)" % (modname, fn, s), lambda f=f, s=s: f(s))
        P("%s.%s(bytes)" % (modname, fn), lambda f=f: f(b"a/b.c"))
        P("%s.%s(PathLike)" % (modname, fn), lambda f=f: f(PL("a/b.c")))
        P("%s.%s(int)" % (modname, fn), lambda f=f: f(3))
        P("%s.%s(None)" % (modname, fn), lambda f=f: f(None))
    if modname == "ntpath":
        for s in inputs:
            P("ntpath.isreserved(%r)" % s, lambda s=s: ntpath.isreserved(s))

    # join: every pair from a short list, then a few longer ones
    J = (["", "a", "a/", "/a", "..", "."] if modname == "posixpath" else
         ["", "a", "a\\", "a/", "\\a", "/a", "C:", "C:a", "C:\\", "C:\\a", "c:b", "D:b", "D:\\b",
          "\\\\srv\\share", "\\\\srv\\share\\", "..", "."])
    for a in J:
        P("%s.join(%r)" % (modname, a), lambda a=a: mod.join(a))
        for b in J:
            P("%s.join(%r, %r)" % (modname, a, b), lambda a=a, b=b: mod.join(a, b))
    for t in (("a", "b", "c"), ("a", "", "b"), ("a", "b", ""), ("", "", "a"), ("a", "/b", "c"),
              ("C:\\a", "D:b", "c"), ("C:\\a", "\\b", "c"), ("a", "b", "c", "d", "e", "f")):
        P("%s.join%r" % (modname, t), lambda t=t: mod.join(*t))
    P("%s.join()" % modname, lambda: mod.join())
    P("%s.join(int)" % modname, lambda: mod.join("a", 3))
    P("%s.join(bytes)" % modname, lambda: mod.join(b"a", b"b"))
    P("%s.join(mixed)" % modname, lambda: mod.join("a", b"b"))
    P("%s.join(PathLike)" % modname, lambda: mod.join(PL("a"), "b", PL("c")))
    P("%s.join(None)" % modname, lambda: mod.join(None, "b"))

    # commonprefix and commonpath
    if modname == "ntpath":
        C = [["C:\\a\\b", "C:\\a\\c"], ["C:\\a\\b", "c:/A/B/d"], ["C:\\a", "D:\\a"],
             ["C:\\a", "a"], ["\\a\\b", "\\a\\c"], ["\\a", "a"], ["a\\b", "a\\b\\c"],
             ["a/b/c", "a\\b\\d"], ["a", "b"], ["a"], [], ["C:\\a\\b\\", "C:\\a\\b"],
             ["C:a\\b", "C:a\\c"], ["C:a", "C:\\a"], ["\\\\s\\h\\a\\b", "\\\\s\\h\\a\\c"],
             ["\\\\s\\h\\a", "\\\\s\\k\\a"], ["a\\.\\b", "a\\b"], ["a\\\\b", "a\\b\\c"],
             ["abc", "abd"], ["", "a"], ["C:\\", "C:\\"], ["C:\\a\\b\\c", "C:\\a\\b\\c"]]
    else:
        C = [["/a/b", "/a/c"], ["/a", "a"], ["a/b", "a/b/c"], ["a", "b"], ["a"], [],
             ["/a/b/", "/a/b"], ["/a//b", "/a/b/c"], ["a/./b", "a/b"], ["abc", "abd"],
             ["", "a"], ["/", "/"], ["/a/b/c", "/a/b/c"], ["//a", "/a"], ["/usr/lib", "/usr/local/lib"]]
    for c in C:
        P("%s.commonpath(%r)" % (modname, c), lambda c=c: mod.commonpath(c))
        P("%s.commonprefix(%r)" % (modname, c), lambda c=c: mod.commonprefix(c))
    P("%s.commonpath(mixed)" % modname, lambda: mod.commonpath(["a", b"b"]))
    P("%s.commonpath(bytes)" % modname, lambda: mod.commonpath([b"a/b", b"a/c"]))
    P("%s.commonprefix(lists)" % modname, lambda: mod.commonprefix([[1, 2, 3], [1, 2, 4]]))

    for nm in ("curdir", "pardir", "extsep", "sep", "pathsep", "altsep", "defpath", "devnull"):
        P("%s.%s" % (modname, nm), lambda nm=nm: getattr(mod, nm))

    # splitext and splitroot keep what they were given, piece for piece
    for s in inputs:
        P("%s roundtrip split(%r)" % (modname, s),
          lambda s=s: (lambda h, t: (h, t, mod.join(h, t)))(*mod.split(s)))
        P("%s roundtrip splitroot(%r)" % (modname, s),
          lambda s=s: "".join(mod.splitroot(s)) == s)
        P("%s roundtrip splitext(%r)" % (modname, s),
          lambda s=s: "".join(mod.splitext(s)) == s)

if __name__ == "__main__":
    import sys
    text = "\n".join(OUT) + "\n"
    if len(sys.argv) > 1:
        f = open(sys.argv[1], "wb")
        f.write(text.encode("utf-8"))
        f.close()
    else:
        sys.stdout.write(text)
