# TimeZoneTest.py -- time.strftime's %Z and %z against the machine's own
# CPython (CPython; drives femm_headless).
#
# The interpreter's time module had no strftime; femm-qt's is pylib/time.py
# (it was micropython/femm_modtime.c until 1 Dec 2026). The timezone half of it is
# the platform-dependent part: on Windows the zone's name comes from the
# system as a wide string, elsewhere from the C library's tzname[], and
# whether daylight saving time is in force from the C library on all of
# them. StdlibModuleTest.py checks the offsets and the logic in any zone;
# this checks the TEXT against CPython on the same machine, in the same zone,
# which is the only reference that knows what that platform prints.
#
# For each instant -- noon on the 15th of every month of 2026, so both sides
# of daylight saving time in either hemisphere, and a few other years --
# femm-qt and CPython format the same times: time.localtime(t), which carries
# the zone; the same local time as a plain 9-tuple with each daylight flag,
# -1, 0 and 1; and time.gmtime(t). Each answer must equal CPython's exactly.
# The plain tuples are where the platforms part company: CPython on Windows
# takes any flag but 0 for daylight time and prints the zone's real offset;
# on Linux (glibc) a flag of -1 prints no zone and no offset, and 0 or 1 print
# the zone's name with +0000, the plain tuple carrying no offset. (Until
# 1 Dec 2026 this compared femm-qt's plain tuple with CPython's localtime(),
# which hid the Linux difference.) Times within an hour of a change of clocks
# are left out: they are ambiguous or do not exist.
#
# Usage:  python3 TimeZoneTest.py [path-to-femm_headless]
# Runs from testing/; writes and removes tzt_tmp* scratch files.
# Exits nonzero on any violation.

import os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
BASE = os.path.join(HERE, "tzt_tmp").replace("\\", "/")
PORT = 48150
FMT = "%Y-%m-%d %H:%M:%S|%Z|%z"



def main():
    instants = [(2026, m, 15) for m in range(1, 13)] + [(2010, 6, 15), (2010, 12, 15), (2000, 1, 15), (2037, 7, 15)]
    cases = []
    for (y, m, d) in instants:
        t = time.mktime((y, m, d, 12, 0, 0, 0, 0, -1))
        lt = time.localtime(t)
        t8 = tuple(lt[:8])
        want = [time.strftime(FMT, lt)] + [time.strftime(FMT, t8 + (f,)) for f in (-1, 0, 1)] \
            + [time.strftime(FMT, time.gmtime(t))]
        cases.append((t8, want, int(t)))
    script = ("import time\nFMT = %r\nfor t, t8 in %r:\n"
              "    print('R', time.strftime(FMT, time.localtime(t)))\n"
              "    for f in (-1, 0, 1):\n"
              "        print('R', time.strftime(FMT, t8 + (f,)))\n"
              "    print('R', time.strftime(FMT, time.gmtime(t)))\n"
              "print('DONE')\n" % (FMT, [(c[2], c[0]) for c in cases]))
    with open(BASE + ".py", "w", encoding="utf-8") as f:
        f.write(script)
    r = subprocess.run([BIN, "--port", str(PORT), "-run", BASE + ".py"], capture_output=True,
                       encoding="utf-8", errors="replace", env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=300)
    try:
        os.remove(BASE + ".py")
    except OSError:
        pass
    fails = []
    got = [ln[2:] for ln in r.stdout.splitlines() if ln.startswith("R ") or ln == "R"]
    if "DONE" not in r.stdout or len(got) != 5 * len(cases):
        fails.append("the engine script did not finish (exit %d)\n%s%s" % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
    else:
        what = ("localtime()", "a plain tuple, flag -1", "a plain tuple, flag 0", "a plain tuple, flag 1", "gmtime()")
        for k, (t8, want, t) in enumerate(cases):
            for j in range(5):
                if got[5 * k + j] != want[j]:
                    fails.append("%s from %s: femm-qt gives %r, CPython %r" % (t8[:6], what[j], got[5 * k + j], want[j]))
    zones = sorted(set(c[1][0].split("|", 1)[1] for c in cases))
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("TIME ZONE CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("time zone: time.strftime's %%Z and %%z match this machine's CPython on %d instants, from "
          "localtime(), from plain tuples with each daylight flag, and from gmtime() (%s)"
          % (len(cases), "; ".join(zones)))


if __name__ == "__main__":
    main()
