"""Layer 2 'text': a reply that IS text survives the binding unchanged.

    femm_headless -run l2_text_reference.py

Every binding's callfemm parses a reply as numbers: pyfemm turned each I and i
into 1j and eval'd it, mathfemm each e into *^ (Mathematica's exponent),
octavefemm each I into i, scifemm each I into %i -- and each fell back to the
REWRITTEN text when the eval failed. So *_gettitle, whose reply is a path,
came back as 'C:/temp/co1jl.fem' (pyfemm) or 'C:/Claud*^/x.f*^m' (mathfemm).
Nothing noticed: no scenario here asked for text. Since 29 Nov 2026 the
title getters go through a text call in each binding (callfemm_text,
MLPutText), and this scenario holds them to it.

This script builds the fixture and the reference. It copies four example
models, one per physics, into a directory whose path holds an I, an i, an e,
spaces and non-ASCII letters (the German and Belgian testers' case):

    l2_text_tmp/Iie <a-umlaut><o-umlaut><u-umlaut>/IABC <e-acute> I <model>.<ext>

writes the directory's (ASCII) base to l2_text_tmp/base.txt for the drivers,
and prints, for each of the eight title getters, the UTF-8 bytes of the title
as hex. The drivers print the same: hex is plain ASCII, so a host's console
encoding cannot touch what is compared. Each driver opens the documents with
an all-ASCII command (the non-ASCII part is bytes.fromhex(...) built in the
engine), so its source-file encoding is out of it too; the reply, and the
binding's handling of it, is all that is tested.
"""
import os

NAMEHEX = "49696520C3A4C3B6C3BC2F4941424320C3A9204920"     # "Iie äöü/IABC é I "
CASES = [("mi", "mo", "coil", ".fem"), ("ei", "eo", "bdemo1", ".fee"),
         ("hi", "ho", "htutor", ".feh"), ("ci", "co", "cdemo2", ".fec")]

here = os.getcwd().replace("\\", "/")          # -run runs from the script's directory
base = here + "/l2_text_tmp"
name = bytes.fromhex(NAMEHEX).decode()
sub = base + "/" + name.split("/")[0]
for d in (base, sub):
    try:
        os.mkdir(d)
    except OSError:
        pass
ex = here + "/../../examples"
for i, o, stem, ext in CASES:
    src = open(ex + "/" + stem + ext, "rb").read()
    f = open(base + "/" + name + stem + ext, "wb")
    f.write(src)
    f.close()
f = open(base + "/base.txt", "w")
f.write(base + "\n")
f.close()

g = globals()
def hx(s):
    return s.encode().hex().upper()
for i, o, stem, ext in CASES:
    path = base + "/" + name + stem + ext
    opendocument(path)
    t = g[i + "_gettitle"]()
    if t != path:
        raise RuntimeError("in-process %s_gettitle() is %r, not the path opened, %r" % (i, t, path))
    print("  %s_gettitle = %s" % (i, hx(t)))
    g[i + "_analyze"](1)
    g[i + "_loadsolution"]()
    print("  %s_gettitle = %s" % (o, hx(g[o + "_gettitle"]())))
    g[o + "_close"]()
    g[i + "_close"]()
