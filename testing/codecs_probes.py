# codecs_probes.py -- run by CodecsTest.py under CPython and in the engine;
# each line printed is compared. str.encode, bytes.decode, str()/bytes() with
# encoding and errors, and the UnicodeError subclasses' text and attributes.


def show(label, f):
    try:
        r = f()
        print("%s -> %s" % (label, ascii(r)))
    except Exception as e:
        attrs = ""
        if isinstance(e, (UnicodeDecodeError, UnicodeEncodeError)):
            attrs = " %s %s %r %r %s" % (e.encoding, ascii(e.object), e.start, e.end, e.reason)
        print("%s -> RAISES %s %s%s" % (label, type(e).__name__, ascii(str(e)), attrs))


BYTES = [b"", b"abc", b"caf\xc3\xa9", b"caf\xe9", b"caf\xe9x", b"\xe9", b"\x80", b"\xc0\xaf", b"\xc1\x81",
         b"\xe2\x82", b"\xe2\x82x", b"\xe2\x28\xa1", b"\xf0\x9f\x98", b"\xf0\x9f\x98\x80", b"\xf0\x8f\xbf\xbf",
         b"\xf4\x90\x80\x80", b"\xf5\x80", b"\xff\xfe", b"\xed\xa0\x80", b"\xed\xb3\xa9", b"\xed\x9f\xbf",
         b"a\xed\xa0\x80b", b"\xe0\x80\x80", b"\xe0\xa0\x80", b"x\x00y", b"\x81\x8d\x8f\x90\x9d", b"\x80\x9f\xa0\xff",
         b"\xc3", b"\xc3\xa9\xe9\xc3\xa9", b"\x7f\x80"]
ENCS = ["utf-8", "UTF8", "utf_8", "ascii", "latin-1", "Latin1", "iso-8859-1", "cp1252", "windows-1252"]
ERRS = [None, "strict", "ignore", "replace", "backslashreplace", "surrogateescape", "surrogatepass",
        "xmlcharrefreplace", "bogus"]

for b in BYTES:
    for enc in ENCS:
        for err in ERRS:
            if err is None:
                show("%s.decode(%r)" % (ascii(b), enc), lambda: b.decode(enc))
            else:
                show("%s.decode(%r, %r)" % (ascii(b), enc, err), lambda: b.decode(enc, err))
    show("%s.decode()" % ascii(b), lambda: b.decode())
    show("%s.decode(errors=replace)" % ascii(b), lambda: b.decode(errors="replace"))
    show("str(%s, 'latin-1')" % ascii(b), lambda: str(b, "latin-1"))
    show("str(%s, errors=ignore)" % ascii(b), lambda: str(b, errors="ignore"))
    show("str(bytearray %s, 'utf-8', 'replace')" % ascii(b), lambda: str(bytearray(b), "utf-8", "replace"))

STRS = ["", "abc", "café", "€5", "中文", "\U0001f600", "caf\udce9", "\udce9\udcff",
        "a\ud83dz", "\udc80", "\udc7f", "x𐀀y", "\x80\x9f", "Œ™\u0081", "\xffĀ"]
for s in STRS:
    for enc in ENCS:
        for err in ERRS:
            if err is None:
                show("%s.encode(%r)" % (ascii(s), enc), lambda: s.encode(enc))
            else:
                show("%s.encode(%r, %r)" % (ascii(s), enc, err), lambda: s.encode(enc, err))
    show("%s.encode()" % ascii(s), lambda: s.encode())
    show("%s.encode(errors=xmlcharrefreplace)" % ascii(s), lambda: s.encode(errors="xmlcharrefreplace"))
    show("bytes(%s, 'utf-8')" % ascii(s), lambda: bytes(s, "utf-8"))
    show("bytes(%s, encoding=ascii, errors=replace)" % ascii(s), lambda: bytes(s, encoding="ascii", errors="replace"))

show("unknown encoding", lambda: b"x".decode("utf-16-xx"))
show("unknown encoding encode", lambda: "x".encode("klingon"))
show("encoding not str", lambda: b"x".decode(5))
show("errors not str", lambda: b"x".decode("utf-8", 5))
show("decode str", lambda: str("abc", "utf-8"))
show("bytes no encoding", lambda: bytes("abc"))
show("bytes encoding no str", lambda: bytes(b"abc", "utf-8"))
show("bytes errors no str", lambda: bytes(3, errors="strict"))
show("str(object=)", lambda: str(object=b"ab"))
show("str(b, encoding=)", lambda: str(b"ab", encoding="ascii"))
show("bytes(source=)", lambda: bytes(source=b"ab"))
show("round trip", lambda: "caf\udce9".encode("utf-8", "surrogateescape").decode("utf-8", "surrogateescape"))
show("exc args", lambda: UnicodeDecodeError("utf-8", b"ab\xff", 2, 3, "invalid start byte").args)
show("exc str", lambda: str(UnicodeDecodeError("utf-8", b"ab\xff", 2, 3, "invalid start byte")))
show("exc str2", lambda: str(UnicodeEncodeError("ascii", "a€b", 1, 2, "ordinal not in range(128)")))
show("exc str3", lambda: str(UnicodeEncodeError("ascii", "a€€b", 1, 3, "ordinal not in range(128)")))
show("exc attrs", lambda: (lambda e: (e.encoding, e.object, e.start, e.end, e.reason))(
    UnicodeDecodeError("ascii", b"\xff", 0, 1, "x")))
show("subclasses", lambda: [issubclass(UnicodeDecodeError, c) for c in (UnicodeError, ValueError, Exception)])
show("isinstance", lambda: (issubclass(UnicodeDecodeError, UnicodeError), issubclass(UnicodeEncodeError, ValueError)))
try:
    b"\xff".decode()
except ValueError as e:
    print("caught as ValueError", type(e).__name__)
