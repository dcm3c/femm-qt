# CodecsTest.py -- str.encode, bytes.decode, and str()/bytes() with an
# encoding and errors, as CPython has them (CPython; drives femm_headless).
#
# Runs codecs_probes.py under the reference Python and in the engine and
# compares every line: utf-8, ascii, latin-1 and cp1252 under each error
# handler (strict, ignore, replace, backslashreplace, surrogateescape,
# surrogatepass, xmlcharrefreplace, and an unknown one), over invalid UTF-8
# of every kind, lone surrogates and characters a codec cannot hold; the
# UnicodeDecodeError/UnicodeEncodeError raised, with its text, encoding,
# object, start, end and reason. (MicroPython patch 25; before it, every
# encoding was utf-8 and every failure a bare UnicodeError.)
#
# Usage:  python3 CodecsTest.py [path-to-femm_headless]

import os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose


BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48177


def main():
    probes = os.path.join(HERE, "codecs_probes.py")
    ref = subprocess.run([sys.executable, "-X", "utf8", probes], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if ref.returncode:
        print("STOPPED: the probes failed under CPython\n" + ref.stderr[-1500:])
        sys.exit(1)
    with tempfile.TemporaryDirectory(prefix="femm_codecs_") as work:
        out = os.path.join(work, "e.txt")
        sp = os.path.join(work, "s.py")
        with open(sp, "w", encoding="utf-8") as f:
            f.write("_out = open(%r, 'w', encoding='utf-8')\n_p = print\n" % out.replace("\\", "/")
                    + "def print(*a, **k):\n    _p(*a, file=_out)\n"
                    + open(probes, encoding="utf-8").read() + "\n_out.close()\n_p('DONE')\n")
        r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s"
                  % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
            sys.exit(1)
        got = open(out, encoding="utf-8", errors="replace").read().splitlines()
    want = ref.stdout.splitlines()
    fails = []
    for k in range(max(len(want), len(got))):
        w = want[k] if k < len(want) else "<missing>"
        g = got[k] if k < len(got) else "<missing>"
        if w != g:
            fails.append("   CPython: %s\n   engine:  %s" % (w, g))
    if fails:
        print("codecs FAIL: %d of %d lines differ" % (len(fails), len(want)))
        for f in fails[:30]:
            print(f)
        sys.exit(1)
    print("codecs: %d answers as CPython's -- utf-8, ascii, latin-1 and cp1252 under every error "
          "handler, over invalid UTF-8, lone surrogates and unencodable characters, and the "
          "UnicodeDecodeError/UnicodeEncodeError with its text and attributes" % len(want))


if __name__ == "__main__":
    main()
