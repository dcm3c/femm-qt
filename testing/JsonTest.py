# json against CPython's, for what it writes, what it reads and what it refuses.
#
#     build/bin/femm_headless -run testing/JsonTest.py
#
# json was MicroPython's: dump, dumps, load and loads, with no options at all
# (indent=, sort_keys=, default=, object_hook= were TypeErrors). It wrote what
# it could not encode as its repr() -- a set as "{2, 1}", NaN as "nan", none of
# it JSON -- and read "[1,]", "01" and a raw newline in a string without
# complaint. It is now pylib/json, written to do what CPython's does.
#
# The probes (json_probes.py) are a few hundred dumps and loads calls across
# the options, including the documents json must refuse; for those the
# message, position, line and column are compared too. json_expected.txt is
# CPython 3.15's output, recorded with
#
#     python testing/json_probes.py testing/json_expected.txt
#
# and this row is the engine's output compared with it line by line. A
# dict's key order is not compared: this interpreter's dicts do not keep
# insertion order (see json/__init__.py).
import os

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "."

f = open(HERE + "/json_probes.py", "r")
src = f.read()
f.close()
ns = {"__name__": "json_probes"}
exec(src, ns)
got = ns["OUT"]

f = open(HERE + "/json_expected.txt", "rb")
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
    print("json: %d FAILED of %d" % (len(bad), len(want)))
else:
    print("json: %d dumps and loads calls give what CPython 3.15 gives -- every option, "
          "the text written, and the message and position of each document refused"
          % len(want))
