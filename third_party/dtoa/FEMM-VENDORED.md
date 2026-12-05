# dtoa.c, as vendored into femm-qt

CPython's float <-> text conversions: David Gay's `dtoa.c` as CPython carries
it (`Python/dtoa.c`), with its header. They are what CPython's own `repr` of a
float and `float()` of a string call. In femm-qt they serve the scripting
engine (MicroPython patch 19, `micropython/patches/19-float-text-dtoa.patch`):

- `repr`/`str` of a float: `_Py_dg_dtoa` mode 0, the shortest digits that
  read back as the same double, laid out as before (patch 10);
- `float()` of text and float literals: `_Py_dg_strtod`, correctly rounded
  from all of the text's digits.

`%e`, `%f` and `%g` with a precision stay the C library's (patch 10), which
`testing/FloatTextTest.py` holds to CPython's output.

Why: patch 10 used the C library both ways, and found the shortest repr by
trying each count of digits, correctly rounded, until the C library's `strtod`
read it back. Two things were wrong with that (found 28 Nov 2026 through
`math.ulp` in `testing/MathFunctionsTest.py`):

1. the shortest text that reads back is not always the correctly rounded one
   of its length: `2.0**-24` lies exactly halfway between two 16-digit texts,
   `%.16g` rounds the tie to even, that text reads back as the double below,
   and the repr went to 17 digits where CPython prints 16;
2. mingw-w64's `__mingw_strtod` misreads texts just below a power of two,
   where the spacing of the doubles halves: `4.030567406735727e+264` came
   back as `2.0**879`, not the double below it, and so that text was taken as
   `2.0**879`'s repr.

Patch 10 also cut a text at 40 digits before `strtod`, which can round the
wrong way at an exact halfway case. With the edge values now in
`FloatTextTest.py` (every power of two and its neighbours, short exact
decimals, exact midpoints written out in full), patch 10 alone misread 6112
of 34,734 texts and printed 151 of 15,464 reprs unlike CPython, 6 of which did
not even read back in the engine. With dtoa.c: none.

## Version

| | |
|---|---|
| From | python/cpython, tag `v3.15.2` (the reference CPython of the suite) |
| Files | `Python/dtoa.c`, `Include/internal/pycore_dtoa.h` |
| Fetched | 28 Nov 2026, `https://raw.githubusercontent.com/python/cpython/v3.15.2/<path>` |
| sha256 | `dtoa.c` `6d30c32eebef5e802b315bc65ac5f4033259da9f1a55193ab05e4eefae85ffaa`, `pycore_dtoa.h` `7af833ee7d3a3761844a84309e30af3c22852b0a78dc1f29d659b0ab6ab3b4f4` |

## Nothing in dtoa.c is modified

`dtoa.c` and `pycore_dtoa.h` are byte-identical to CPython's (line endings
aside). Since 3.12, dtoa.c keeps its cache (a freelist, a preallocated pool,
the powers of 5) in CPython's interpreter state, and it includes the CPython
headers that define it. `shim/` stands in for them, for these files only
(`CMakeLists.txt` sets the include path per source file):

| shim file | gives dtoa.c |
|---|---|
| `Python.h` | `Py_ssize_t`; `PyMem_Malloc`/`PyMem_Free` as `malloc`/`free`; `PyStatus`; `_Py_FALLTHROUGH`; the byte order of a double (little-endian IEEE 754 on every FEMM platform) |
| `pycore_pymath.h` | `_PY_SHORT_FLOAT_REPR 1` (CPython's own setting on these platforms) |
| `pycore_interp_structs.h` | `struct Bigint` and `struct _dtoa_state`, copied from CPython 3.15.2's `Include/internal/pycore_interp_structs.h` as they stand there, and an interpreter state holding only that |
| `pycore_pystate.h` | `_PyInterpreterState_GET()`: the one state, in `femm_dtoa.c` |

`femm_dtoa.c` holds that state, sets it up before the first conversion (as
CPython does when an interpreter starts: `_dtoa_state_INIT`, `_PyDtoa_Init`),
and gives the three functions of `femm_dtoa.h`. One state means one thread:
the conversions are called only by the MicroPython interpreter, on the thread
that runs scripts.

Compiled with `-ffp-contract=off`, as openlibm is: dtoa.c's fast paths rely on
each floating-point operation rounding once, and clang fuses a multiply and an
add on arm64 unless told not to.

## Updating

Fetch both files from the new tag, compare `struct Bigint` and
`struct _dtoa_state` with that tag's `pycore_interp_structs.h` and update the
shim copy if they changed, check that dtoa.c includes no new CPython header
and uses no new `Py`-prefixed name (`grep -o '\bPy[A-Za-z_]*' dtoa.c`), and
run `testing/FloatTextTest.py` with that CPython as the reference.
