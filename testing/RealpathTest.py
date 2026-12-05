# posixpath.realpath against CPython's, links and all.
#
#     build/bin/femm_headless -run testing/RealpathTest.py
#
# realpath did not follow symbolic links (the native os layer could not read
# them), which on Linux and macOS -- where /tmp itself is a link -- gave a
# different answer from CPython's (an Ubuntu pass, 1 Dec 2026). It now walks
# the path a part at a time, as CPython's does.
#
# The probes (realpath_probes.py) run it over a simulated file system of
# links to links, links up and across, broken links and loops, in all three
# strict modes, for str and bytes paths. Simulated, so the answers do not
# depend on the machine and the row runs on Windows too.
# realpath_expected.txt is CPython 3.15's output, recorded with
#
#     python testing/realpath_probes.py testing/realpath_expected.txt
#
# and this row is the engine's output compared with it line by line.
import os

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."

f = open(HERE + "/realpath_probes.py", "r")
src = f.read()
f.close()
ns = {"__name__": "realpath_probes"}
exec(src, ns)
got = ns["OUT"]

f = open(HERE + "/realpath_expected.txt", "rb")
want = f.read().decode("utf-8").replace("\r\n", "\n").split("\n")
f.close()
if want and want[-1] == "":
    want.pop()

bad = []
if len(got) != len(want):
    bad.append("%d probes ran, %d are recorded" % (len(got), len(want)))
for g, w in zip(got, want):
    if g != w:
        bad.append("engine:  %s\n      CPython: %s" % (g, w))

if bad:
    for m in bad[:25]:
        print("   " + m)
    if len(bad) > 25:
        print("   ... and %d more" % (len(bad) - 25))
    print("realpath: %d FAILED of %d" % (len(bad), len(want)))
else:
    print("realpath: %d calls on a simulated tree of links give what CPython 3.15 gives "
          "(all three strict modes, str and bytes)" % len(want))
