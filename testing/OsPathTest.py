# os.path's string functions against CPython's, for Windows and POSIX paths.
#
#     build/bin/femm_headless -run testing/OsPathTest.py
#
# os.path was femm-qt's own C++: eleven functions that knew one separator and
# nothing of drives, roots or UNC shares, so dirname("/a") was "" and
# join("C:", "b") was "C:/b". It is now pylib/ntpath.py and posixpath.py,
# written to do what CPython's do.
#
# The probes (os_path_probes.py) call every function that only takes a path
# apart or puts one together, over a few hundred inputs for each flavour.
# None touch a file, so the answers do not depend on the platform:
# os_path_expected.txt is CPython 3.15's output, recorded with
#
#     python testing/os_path_probes.py testing/os_path_expected.txt
#
# and this row is the engine's output compared with it line by line. Where a
# call raises, only the exception's class is compared.
import os

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."

f = open(HERE + "/os_path_probes.py", "r")
src = f.read()
f.close()
ns = {"__name__": "os_path_probes"}
exec(src, ns)
got = ns["OUT"]

f = open(HERE + "/os_path_expected.txt", "rb")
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
    print("os.path: %d FAILED of %d" % (len(bad), len(want)))
else:
    print("os.path: %d calls on Windows and POSIX paths give what CPython 3.15 gives "
          "(split, join, normpath, splitroot, commonpath and the rest)" % len(want))
