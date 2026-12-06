# numpy loads on first use, every way of importing it works, and names hash to
# more than one byte.
#
#     python3 ImportFormsTest.py <path-to-femm_headless>
#
# Three things found together on 5 Dec 2026, while comparing 5.0.20261204's
# speed with 5.0.20261112's:
#
# 1. "import numpy.linalg", "import numpy.fft as f" and "from numpy.linalg
#    import det" were a segmentation fault. sys.modules['numpy'] is a Python
#    object here, not a module, and MicroPython's dotted import read module
#    fields from it (patch 26). Each form below runs in an engine of its own,
#    since the first import in a process is the one that matters.
#
# 2. The numpy layer (300 kB of Python, 23 ms to parse and compile) ran at
#    every start. It now runs on first use: an engine that never touches numpy
#    must still have the stand-in in sys.modules at the end, and each way of
#    first touching it -- an import, an array method on an array from a script
#    that imported nothing, the clinalg global -- must give the real thing.
#
# 3. Names were hashed to ONE byte (MicroPython's default at the configuration
#    level femm-qt builds at), so the script namespace, about 790 names, was
#    one long run of collisions and every global or builtin lookup walked it:
#    2 us each, 50 times what it costs with two bytes. That is not timed here
#    (a timing is not a test); the hash's width is checked directly.
#
# Driven from outside because each case needs a fresh engine.
import os
import subprocess
import sys
import tempfile

# (label, script, what its last line of output must be)
LOADED = "print('R', type(sys.modules['numpy']).__name__ != '_LazyNumpy')\n"
CASES = [
    ("no numpy: the stand-in is still there",
     "import sys\nx = [i * 2.0 for i in range(10)]\n"
     "print('R', type(sys.modules['numpy']).__name__)\n", "R _LazyNumpy"),
    ("import numpy",
     "import sys\nimport numpy\nprint('R', numpy is sys.modules['numpy'], "
     "type(numpy).__name__ != '_LazyNumpy', float(numpy.array([1.0, 2.0]).sum()))\n",
     "R True True 3.0"),
    ("import numpy as np; dir(np) has numpy's names",
     "import numpy as np\nd = dir(np)\nprint('R', 'argsort' in d, 'linalg' in d)\n", "R True True"),
    ("from numpy import array, pi",
     "from numpy import array, pi\nprint('R', float(array([pi]).sum()) > 3.14)\n", "R True"),
    ("import numpy.linalg",
     "import numpy.linalg\nprint('R', round(float(numpy.linalg.det(numpy.eye(3))), 9))\n", "R 1.0"),
    ("import numpy.linalg as la",
     "import numpy.linalg as la\nimport numpy as np\nprint('R', round(float(la.det(np.eye(2))), 9), la is np.linalg)\n",
     "R 1.0 True"),
    ("from numpy.linalg import det",
     "from numpy.linalg import det\nimport numpy as np\nprint('R', round(float(det(np.eye(2))), 9))\n", "R 1.0"),
    ("import numpy.fft as f",
     "import numpy.fft as f\nimport numpy as np\nprint('R', len(f.fft(np.array([1.0, 0.0, 0.0, 0.0]))))\n", "R 4"),
    ("from numpy import linalg, fft",
     "from numpy import linalg, fft\nprint('R', hasattr(linalg, 'det'), hasattr(fft, 'fft'))\n", "R True True"),
    ("import numpy.nosuch is an ImportError",
     "try:\n    import numpy.nosuch\n    print('R imported')\nexcept ImportError as e:\n    print('R ImportError')\n",
     "R ImportError"),
    ("a submodule of another stand-in (cmath) is an ImportError, not a crash",
     "try:\n    import cmath.nosuch\n    print('R imported')\nexcept ImportError as e:\n    print('R ImportError')\n",
     "R ImportError"),
    ("an array method first (no import of numpy)",
     "import sys\nfrom ulab import numpy as u\na = u.array([3.0, 1.0, 2.0])\n"
     "before = type(sys.modules['numpy']).__name__\ns = float(a.sum())\n"
     "print('R', before, s, type(sys.modules['numpy']).__name__ != '_LazyNumpy')\n",
     "R _LazyNumpy 6.0 True"),
    ("clinalg first (the back-compat global)",
     "import sys\nw = clinalg.eig([[2.0, 0.0], [0.0, 3.0]])[0]\n"
     "print('R', sorted(round(float(v.real), 9) for v in w), "
     "type(sys.modules['numpy']).__name__ != '_LazyNumpy')\n", "R [2.0, 3.0] True"),
    ("import scipy first",
     "import sys\nimport scipy\nfrom scipy import optimize\n"
     "print('R', round(optimize.brentq(lambda x: x * x - 2.0, 0.0, 2.0), 9))\n", "R 1.414213562"),
    ("import scipy.optimize as so; import scipy.special",
     "import scipy.optimize as so\nimport scipy.special\n"
     "print('R', round(so.brentq(lambda x: x * x - 2.0, 0.0, 2.0), 9), round(float(scipy.special.erf(0.5)), 9))\n",
     "R 1.414213562 0.520499878"),
    ("import os.path as p (a real package still imports as before)",
     "import os.path as p\nimport os\nprint('R', p is os.path)\n", "R True"),
    ("numpy imported twice is one object, in a function too",
     "import numpy as a\ndef f():\n    import numpy as b\n    return b\nprint('R', a is f())\n", "R True"),
    ("names hash to more than one byte",
     "h = [hash('name_%d' % i) for i in range(2000)]\n"
     "print('R', max(h) > 255, len(set(h)) > 1500)\n", "R True True"),
]


def main(argv):
    if len(argv) != 2:
        print("usage: ImportFormsTest.py <femm_headless>")
        return 2
    exe = argv[1]
    if not os.path.exists(exe):
        print("SKIP: no femm_headless at %s" % exe)
        return 0
    fails = []
    tmp = tempfile.mkdtemp()
    for i, (label, src, want) in enumerate(CASES):
        path = os.path.join(tmp, "case_%d.py" % i)
        with open(path, "w", newline="\n") as f:
            f.write(src)
        try:
            out = subprocess.run([exe, "-run", path], capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            fails.append("%s: did not finish" % label)
            continue
        lines = [l for l in (out.stdout or "").splitlines() if l.startswith("R")]
        got = lines[-1].strip() if lines else None
        if got != want:
            blob = ((out.stdout or "") + (out.stderr or "")).strip().splitlines()
            why = got if got is not None else ("exit %d, %s" % (out.returncode, blob[-1] if blob else "no output"))
            fails.append("%s: wanted %r, got %s" % (label, want, why))
    if fails:
        for f in fails:
            print("  VIOLATION:", f)
        print("IMPORT FORMS CHECK FAILED: %d case(s)" % len(fails))
        return 1
    print("import forms: %d cases, each in an engine of its own -- numpy loads on first use "
          "(import, array method, clinalg) and not before; numpy.linalg and numpy.fft import "
          "in every dotted form; names hash to two bytes" % len(CASES))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
