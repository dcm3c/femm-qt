# glob_probes.py -- run by GlobTest.py, under CPython and in the engine, from
# inside a fixture directory it builds; each line printed is compared.
import os, sys, glob

WIN = sys.platform == "win32"


def show(label, f):
    try:
        r = f()
        if isinstance(r, list):
            r = sorted(r)
        print("%s -> %r" % (label, r))
    except Exception as e:
        print("%s -> RAISES %s" % (label, type(e).__name__))


PATS = ["*", "*.fem", "?.fem", "[ab].*", "[!a]*", "[a-c]*", "[c-a]*", "[!c-a]*", "[]]*", "[!]]*",
        "[-]*", "[a-]*", "[*]*", "[?]*", "[[]*", "[*", "a*b*", "*.FEM", "A.fem", "*.f?m",
        "[a--z]*", "[z-a-c]*", "x[", "x[!", "[\\]*", "*[!.]*", "**", "*/", "*/*", "*/*.fem",
        "sub", "sub/", "sub/c.fem", "sub//c.fem", "./*.fem", "nothing/*", "nothing", "*/nothing",
        ".*", ".h*", "*.txt", "sub/*", "sub/**", "**/*.fem", "**/", "**/**", "sub/**/*.fem",
        "s*/d*/*", "*/.hid", "*/*/", "a**b", "**.fem", "s*b/**", "[sS]ub", "[s][u][b]/[c].fem",
        "\u00fcn\u00ef*", "*\u00ef*", "caf?.txt", "spa ce*", "we(i)rd*", "plus+*", "dollar$*",
        "brace{1}*", "hat^*", "[^a]*", "[x^]*"]
if WIN:
    PATS += ["sub\\*", "sub\\**\\*.fem", "*\\*.fem", "SUB/C.FEM", "Sub/*"]

for p in PATS:
    show("glob %r" % p, lambda: glob.glob(p))
    show("glob %r recursive" % p, lambda: glob.glob(p, recursive=True))
    show("glob %r hidden" % p, lambda: glob.glob(p, recursive=True, include_hidden=True))
    show("glob %r root_dir" % p, lambda: glob.glob(p, root_dir="sub", recursive=True))
    show("glob %r bytes" % p, lambda: glob.glob(p.encode(), recursive=True))
    show("iglob %r" % p, lambda: list(glob.iglob(p, recursive=True)))
show("abs", lambda: [x[len(os.getcwd()):] for x in glob.glob(os.path.join(os.getcwd(), "*.fem"))])
show("abs fwd", lambda: [x[len(os.getcwd()):] for x in glob.glob(os.getcwd().replace("\\", "/") + "/*.fem")])
show("root_dir bytes", lambda: glob.glob(b"*", root_dir=b"sub"))
show("root_dir missing", lambda: glob.glob("*", root_dir="nothing"))
show("empty", lambda: glob.glob(""))
show("empty recursive", lambda: glob.glob("", recursive=True))
for s in ("a*b?c[d]", "C:/x[*]", "//srv/sh[a]re/x*", "plain", b"b*[?]", "[", "x]"):
    show("escape %r" % (s,), lambda: glob.escape(s))
    show("has_magic %r" % (s,), lambda: glob.has_magic(s))
show("escape round trip", lambda: glob.glob(glob.escape("we(i)rd[1].txt")))
show("unreadable", lambda: glob.glob("locked/*"))
show("link dir", lambda: glob.glob("dlink/*"))
show("link rec", lambda: glob.glob("**/g.txt", recursive=True))
show("broken link", lambda: glob.glob("broke*"))
show("glob0", lambda: glob.glob0("sub", "c.fem"))
show("glob1", lambda: glob.glob1("sub", "*.fem"))
show("pathlike", lambda: glob.glob(type("P", (), {"__fspath__": lambda self: "*.fem"})()))
