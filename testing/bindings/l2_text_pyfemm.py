"""Layer 2 'text', pyfemm: the eight *_gettitle replies arrive unchanged.

    FEMM_DIR=<build>/bin  python3 l2_text_pyfemm.py > out.txt
    python3 TextCompare.py l2_text_reference.txt out.txt

See l2_text_reference.py, which builds the fixture this opens.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "pyfemm"))
import femm  # noqa: E402

NAMEHEX = "49696520C3A4C3B6C3BC2F4941424320C3A9204920"
CASES = [("mi", "mo", "coil", ".fem"), ("ei", "eo", "bdemo1", ".fee"),
         ("hi", "ho", "htutor", ".feh"), ("ci", "co", "cdemo2", ".fec")]
base = open(os.path.join(HERE, "l2_text_tmp", "base.txt")).read().strip()


def hx(s):
    return s.encode("utf-8").hex().upper()


femm.openfemm(1)
try:
    for i, o, stem, ext in CASES:
        femm.callfemm('opendocument("%s/" + bytes.fromhex("%s").decode() + "%s%s")'
                      % (base, NAMEHEX, stem, ext))
        print("  %s_gettitle = %s" % (i, hx(getattr(femm, i + "_gettitle")())))
        femm.callfemm(i + "_analyze(1)")
        femm.callfemm(i + "_loadsolution()")
        print("  %s_gettitle = %s" % (o, hx(getattr(femm, o + "_gettitle")())))
        femm.callfemm(o + "_close()")
        femm.callfemm(i + "_close()")
finally:
    femm.closefemm()
