# ProxyNamespaceTest.py -- a script's own globals cannot break numpy or scipy
# (CPython; drives femm_headless).
#
# The init script shares the scripts' global namespace (py_init_script.cpp,
# deliberately), and until 29 Nov 2026 the numpy/scipy proxy's private helpers
# lived there too: a script that defined _dtname -- NumpyAdditionsTest's own
# harness does -- replaced the proxy's and broke numpy for itself. The proxy
# now runs in a namespace of its own (PY_NUMPY_PROXY_SCRIPT). This row:
#
#  1. finds every name the proxy defines at its top level, read from
#     libfemm/py_init_script.cpp (about a thousand);
#  2. runs a broad sample of numpy and scipy calls twice -- in a clean script,
#     and in one that first binds every one of those names to a junk object --
#     and requires the two outputs to be identical;
#  3. checks that none of those names is visible to a script at all.
#
# Usage:  python3 ProxyNamespaceTest.py [path-to-femm_headless]

import os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48167
SRC = os.path.join(HERE, "..", "libfemm", "py_init_script.cpp")


def proxy_names():
    # the names PY_NUMPY_PROXY_SCRIPT binds at its top level (its body is one
    # try: block, so its top level is indented four spaces)
    s = open(SRC, encoding="utf-8").read()
    body = s[s.index('const char *PY_NUMPY_PROXY_SCRIPT = R"PYSRC('):]
    body = body[:body.index(')PYSRC";')]
    names = set()
    for m in re.finditer(r"^    (?:def |class )?([A-Za-z_]\w*)\s*(?:\(|=(?!=)|:)", body, re.M):
        names.add(m.group(1))
    for m in re.finditer(r"^    (?:def|class) ([A-Za-z_]\w*)", body, re.M):
        names.add(m.group(1))
    for m in re.finditer(r"^    global ([\w, ]+)", body, re.M):
        names.update(n.strip() for n in m.group(1).split(","))
    for m in re.finditer(r"^        global ([\w, ]+)", body, re.M):
        names.update(n.strip() for n in m.group(1).split(","))
    keywords = {"try", "except", "if", "else", "elif", "for", "while", "return", "import",
                "from", "del", "raise", "with", "pass", "global", "assert", "class", "def"}
    # clinalg is published on purpose (back-compat), so a script may rebind it
    return sorted(n for n in names - keywords - {"clinalg"} if n.startswith("_"))


SAMPLE = r'''
import numpy as np, scipy
from scipy import optimize, integrate, interpolate, special, linalg as sla, signal
x = np.linspace(0.0, 2.0, 9)
A = np.array([[4.0, 1.0, 0.5], [1.0, 3.0, 0.2], [0.5, 0.2, 2.0]])
Z = A * (1 + 0.5j)
I8 = np.array([-128, 5, 127], dtype=np.int8)
CASES = [
    lambda: np.sin(x) ** 2 + np.cos(x) ** 2,
    lambda: np.array([1, 2, 3]) ** 2,
    lambda: np.arange(10).reshape((2, 5)).T,
    lambda: np.linalg.det(A), lambda: np.linalg.inv(A), lambda: np.linalg.eig(Z)[0],
    lambda: np.linalg.solve(A, np.array([1.0, 2.0, 3.0])), lambda: np.linalg.svd(A)[1],
    lambda: np.fft.fft(np.arange(6.0)), lambda: np.fft.ifft(np.fft.fft(np.arange(5.0))),
    lambda: np.polyfit(x, 3 * x ** 2 - x + 1, 2), lambda: np.polyval([1.0, -2.0, 1.0], x),
    lambda: np.interp(np.array([0.3, 1.7]), x, x ** 3), lambda: np.convolve([1, 2, 3], [0, 1, 0.5], 'same'),
    lambda: np.unique(np.array([3, 1, 2, 3, 1])), lambda: np.cumsum(x), lambda: np.diff(x ** 2),
    lambda: np.gcd(np.array([12, 18], dtype=np.int32), 8), lambda: np.bitwise_and(I8, 3),
    lambda: np.left_shift(I8, 1), lambda: np.maximum(I8, 2), lambda: np.fmod(np.array([-5.0, 7.5]), 2.0),
    lambda: np.histogram(x, bins=3), lambda: np.percentile(x, 30), lambda: np.median(x),
    lambda: np.std(x), lambda: np.sum(np.eye(3)), lambda: np.where(x > 1, x, -x),
    lambda: np.concatenate((x, x))[::4], lambda: np.round(np.array([0.5, 1.5, 2.5])),
    lambda: np.array([1.0, 2.0])[np.array([True, False])], lambda: np.trapezoid(x ** 2, x),
    lambda: np.clip(x, 0.5, 1.5), lambda: np.outer([1, 2], [3, 4]), lambda: np.kron(np.eye(2), A[:2, :2]),
    lambda: np.zeros(3, dtype=complex) + 1j, lambda: np.cross([1.0, 0, 0], [0, 1.0, 0]),
    lambda: np.emath.sqrt(np.array([-4.0, 4.0])), lambda: np.isposinf(np.array([np.inf, 1.0])),
    lambda: optimize.brentq(lambda t: t ** 3 - 2, 0, 2),
    lambda: optimize.minimize(lambda p: (p[0] - 1) ** 2 + (p[1] + 2) ** 2, [0.0, 0.0]).x,
    lambda: optimize.curve_fit(lambda t, a, b: a * np.exp(b * t), x, 2 * np.exp(0.5 * x))[0],
    lambda: optimize.least_squares(lambda p: p - np.array([1.0, 2.0]), [0.0, 0.0]).x,
    lambda: integrate.quad(lambda t: t ** 2, 0, 1)[0], lambda: integrate.simpson(x ** 2, x=x),
    lambda: integrate.solve_ivp(lambda t, y: -y, (0, 1), [1.0]).y[0][-1],
    lambda: interpolate.CubicSpline(x, x ** 3)(0.55), lambda: interpolate.interp1d(x, x ** 2)(1.1),
    lambda: special.jv(1, 2.5), lambda: special.gamma(4.5), lambda: special.erf(0.3),
    lambda: sla.expm(A * 0.1)[0], lambda: sla.lu_factor(A)[1],
    lambda: signal.lfilter([1.0, 1.0], [1.0], x),
]
for k, f in enumerate(CASES):
    try:
        r = f()
        print("%%d %%s" %% (k, repr(r)))
    except Exception as e:
        print("%%d EXC %%s %%s" %% (k, type(e).__name__, e))
'''

POLLUTE = r'''
class _Junk:
    def __getattr__(self, n): raise RuntimeError("a script's own %%s was used" %% n)
    def __call__(self, *a, **k): raise RuntimeError("a script's own global was called")
_junk = _Junk()
NAMES = %r
for _n in NAMES:
    globals()[_n] = _junk
'''

PROBE = r'''
NAMES = %r
seen = [n for n in NAMES if n in globals()]
print("VISIBLE %%d %%s" %% (len(seen), " ".join(seen[:20])))
'''


def run(work, tag, text):
    sp = os.path.join(work, tag + ".py")
    with open(sp, "w") as f:
        f.write(text + "\nprint('DONE')\n")
    r = subprocess.run([BIN, "--port", str(PORT), "-run", sp], capture_output=True, text=True,
                       env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
    out = [l for l in r.stdout.splitlines()
           if not re.match(r"^(FEMM headless|IPC:|Executing:|Script complete)", l)]
    if "DONE" not in out:
        print("STOPPED: the %s script did not finish (exit %d)\n%s%s"
              % (tag, r.returncode, "\n".join(out)[-1500:], r.stderr[-800:]))
        sys.exit(1)
    return [l for l in out if l != "DONE"]


def main():
    names = proxy_names()
    if len(names) < 300:
        print("ProxyNamespace FAIL: found only %d proxy names in %s -- has PY_NUMPY_PROXY_SCRIPT moved?"
              % (len(names), SRC))
        sys.exit(1)
    work = tempfile.mkdtemp(prefix="femm_proxyns_")
    try:
        clean = run(work, "clean", SAMPLE % ())
        dirty = run(work, "dirty", (POLLUTE % (names,)) + SAMPLE % ())
        probe = run(work, "probe", PROBE % (names,))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    fails = []
    exc = [l for l in clean if " EXC " in l]
    if exc:
        fails.append("the clean run raised in %d sample calls: %s" % (len(exc), "; ".join(exc[:3])))
    for a, b in zip(clean, dirty):
        if a != b:
            fails.append("differs with the proxy's names bound: clean %r, polluted %r" % (a[:150], b[:150]))
    if len(clean) != len(dirty):
        fails.append("%d lines clean, %d polluted" % (len(clean), len(dirty)))
    vis = probe[0].split() if probe else ["VISIBLE", "?"]
    if vis[1] != "0":
        fails.append("%s of the proxy's names are a script's globals: %s" % (vis[1], " ".join(vis[2:])))
    if fails:
        print("ProxyNamespace FAIL: %d problems" % len(fails))
        for f in fails[:25]:
            print("  " + f)
        sys.exit(1)
    print("ProxyNamespace OK: %d numpy and scipy calls give the same answers with every one of the "
          "proxy's %d top-level names bound by the script, and none of those names is a script's global"
          % (len(clean), len(names)))


if __name__ == "__main__":
    main()
