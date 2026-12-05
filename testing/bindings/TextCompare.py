"""Compare a 'text' driver against the in-process reference.

    python3 TextCompare.py reference.txt candidate.txt

Each line is `name = HEX`, the UTF-8 bytes of a title getter's reply as hex
(see l2_text_reference.py). A reply is text, so it must arrive EXACTLY: a
binding that rewrote one letter (I to 1j, e to *^) differs here. Prints one
verdict line in the form run_layer2.py reads, and the differences under it,
decoded, so that a failure says which characters changed.
"""
import io
import re
import sys

LINE = re.compile(r"^\s*([a-z][a-z]_gettitle)\s*=\s*([0-9A-Fa-f]*)\s*$")


def parse(path):
    out = {}
    for line in io.open(path, encoding="utf-8", errors="replace"):
        m = LINE.match(line)
        if m:
            out[m.group(1)] = m.group(2).upper()
    return out


def text(h):
    try:
        return bytes.fromhex(h).decode("utf-8", errors="replace")
    except ValueError:
        return "(not hex: %r)" % h


def main():
    ref, got = parse(sys.argv[1]), parse(sys.argv[2])
    n, bad = 0, []
    for k in sorted(ref):
        if k not in got:
            continue
        n += 1
        if got[k] != ref[k]:
            bad.append("  %s: got %r, want %r" % (k, text(got[k]), text(ref[k])))
    print("compared %d text replies: %d agree, %d flagged" % (n, n - len(bad), len(bad)))
    for b in bad:
        print(b)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
