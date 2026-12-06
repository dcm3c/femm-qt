# MicroPython Vendored Patches

These patches are applied to the generated `micropython_embed/` package
after every regen (`regen.sh` applies them automatically).

**These files are modified third-party code, and are treated as such:**
MicroPython's own copyright header stays at the top of every patched file, no
femm-qt copyright is added to any of them, and each change is marked inline
with a `FEMM patch NN` comment so a reader can tell ours from upstream's
without a diff. MIT does not require a modification notice the way Apache-2.0
does, but leaving a patched file indistinguishable from upstream would be
unkind to whoever next compares the two. (Contrast `pylib/`, where nothing
vendored is modified at all — see `pylib/README.md`.)

**Write patch files with LF line endings.** The regenerated sources are copied
straight from upstream and are LF; a patch saved with CRLF has CRLF in its
context lines and `git apply` then finds no match, failing with a bare
"patch does not apply". Generating with `git diff ... > file.patch` from bash
is safe; a Python `write_text()` on Windows is not. Patch 07 was written that
way and failed on the next regen, with nothing in the message to suggest line
endings.

They fall into three groups: behaviors that deliberately diverge from
CPython (01, 02), fixes that restore CPython parity where MicroPython
falls short (03 and 08 to 26; 26 also carries a femm-qt hook), and platform correctness (05, 06, 07). 01's
divergence is narrow — it accepts a complex where CPython raises, but
prints what CPython prints.

## FEMM-specific (deliberately non-CPython — do not upstream)

### 01-objstr-complex-format.patch
`py/objstr.c`: Makes `%g`/`%f`/`%e` string formatting accept complex
values instead of raising. Both the `%`-operator and `str.format()`.

The output is CPython's own — `format(3+4j, 'g')` is `3+4j`, `format(1j,
'g')` is `0+1j`, `format(3+0j, 'g')` is `3+0j`, and a signed zero real
part survives as CPython keeps it. Nothing is collapsed or parenthesised;
that is `str()`/`repr()`'s job. (This said MicroPython already matched
CPython there. It did not for a -0.0 real part, which it left out:
`complex(-0.0, 1)` printed `1j`. Patch 20, 28 Nov 2026.) The `a+I*b` spelling belongs to the TCP wire format alone
(libfemm/py_state.cpp), which is an interface contract with the octave /
matlab / mathematica clients — it has no business in a script's own
output. This patch printed it until 2026-08.

The two paths share one helper (`femm_print_complex`), which renders into
a vstr and then pads it as a unit, so width and alignment mean the same
thing for a complex as for a real: `"{:14g}"` right-aligns either.

`str.format()` needed a third change to work at all. Its float branch is
guarded by `arg_looks_numeric()`, which knows about int and float only, so
a complex fell through to the "not a number" branch and raised
`unknown format code 'g'` — the complex case in the switch was written but
unreachable, and only `%g` ever used it. The guard (and the default-
alignment test beside it) now admit complex. Type codes that make no sense
for a complex — `{:d}`, `{:s}` — still land on the same "unknown format
code" error a float would give, which is also what CPython raises.

### 02-objcomplex-compare-int.patch
`py/objcomplex.c`: Adds `<`/`<=`/`>`/`>=` comparison operators (compare
on real part, matching Lua CComplex) and `int()` conversion (extracts
and truncates real part).

These violate CPython semantics that MicroPython correctly follows:
- CPython raises TypeError for `"%g" % complex_val`
- CPython removed ordering comparisons from complex (no natural total order)
- CPython raises TypeError for `int(complex_val)`

They are domain-specific conventions from FEMM's CComplex type system,
not general-purpose improvements.

## CPython-parity fixes (MicroPython gaps — upstreamable in principle)

### 03-numeric-tower-attrs.patch
`py/objfloat.c`, `py/objint.c`: Exposes the CPython numeric-tower
attributes on `float` and `int` — `x.real`, `x.imag`, `x.conjugate()` —
which MicroPython omits (CPython has had them since 3.5). Without these,
generic numeric code that works in CPython fails here. `objint.c` falls
through via `MP_OBJ_SENTINEL` so the existing `locals_dict` (e.g.
`to_bytes`) still resolves.

### 04 (retired 26 Nov 2026; absorbed into 12)
`04-objcomplex-integer-power.patch` computed a small integral power by
repeated squaring instead of MicroPython's polar `exp(z2*ln(z1))`, which leaves
`sin(pi_double)` behind: `(1j)**2` was `-1+1.2246e-16j`. Patch 12 now hands
every complex power to femm's own `cpow`, which does the same (CPython's
`c_powi`) and also inverts a negative power with Smith's quotient rather than
04's `|z|^2`. The number is not reused.

### 08-objcomplex-signed-zero-imag.patch
`py/objcomplex.c`: `complex(re, im)` keeps the sign of a zero imaginary part.

Upstream started the imaginary part at 0 and added the second argument to it,
and `0.0 + -0.0` is `+0.0`, so `complex(1.5, -0.0)` came back `(1.5+0j)`.
The sign of a zero imaginary part is what puts a value on one side or the
other of a branch cut, so `cmath.asin(complex(1.5, -0.0))` landed on the wrong
side (CPython: `1.5708-0.9624j`). Now the imaginary part is the second
argument as given when the first is not complex, which is CPython's rule; when
the first IS complex its imaginary part is still added, as in CPython. Found
while checking the complex functions of `common/complex.cpp` against CPython's
`cmath` (`testing/ComplexFunctionsTest.py`).

### 09-objcomplex-abs-hypot.patch
`py/objcomplex.c`: `abs()` of a complex number is `hypot(re, im)`, as in
CPython. Upstream computed `sqrt(re*re + im*im)`, squaring first, so
`abs(1e200+1e200j)` was `inf` and `abs(1e-200+1e-200j)` was `0.0`. Found in the
same check as 08.

### 12-objcomplex-femm-arithmetic.patch
`py/objcomplex.c`: a script's complex quotient and power are femm's own
(`common/complex_c.h`, which wraps `CComplex`'s `cquot` and `cpow` in
`common/complex_cmath.cpp`), so that a script, a numpy array (ulab, the same
routines: `ulab/FEMM-MODIFICATIONS.md` item 16) and the solvers agree bit for
bit, and all three agree with CPython.

- **Division by a complex number**: Smith's method, CPython's `_Py_c_quot`.
  MicroPython divided by `|z|^2`, which overflows and underflows:
  `(1e200+1e200j)/(1e200+1e200j)` was `nan+nanj`, `1e-200j/1e-200j` was `0j`.
- **Division by a real number** (int, float, bool) stays component by
  component, as `CComplex / double` and C99's mixed arithmetic divide. Smith's
  method handed `(x, 0)` would lose the sign of a zero:
  `log10(1e-300-0j)` is `log(z) / ln 10` and must keep its `-0j`.
- **Powers**: CPython's `complex_pow` -- repeated squaring for an integral
  exponent within +-100 (exact: `(1j)**2` is `-1`), the polar form otherwise.
  A zero base to a negative or complex power raises `ZeroDivisionError`, as in
  CPython; any other zero base is computed, so `(-0j)**2` is `0j` as in
  CPython. The test for a zero base was `sqrt(re^2+im^2) == 0`, which
  underflows: `(1e-200)**0.5` was `0`.

Where CPython raises because a power under- or overflowed, this gives an
infinity or nan, as MicroPython does for every complex overflow. Declared
inline in the patch (no include path into `common/`, where femm's `complex.h`
would hide the system's `<complex.h>`); `micropython_embed` links
`femm_common` (`CMakeLists.txt`).

Verify after a regen: `testing/ComplexFunctionsTest.py` divides and raises to
powers over a grid from 1e-300 to 1e300 against the CPython that runs it.

### 10-float-text-libc.patch
`py/formatfloat.c`, `py/parsenum.c`: a double goes to text, and text to a
double, through the C library's correctly rounded conversions, on every
platform.

MicroPython does both in its own floating-point arithmetic, which is exact
only where `long double` is wider than `double`. `py/mpconfig.h` picks the
method by that width, so x86 Windows and Linux got the "exact" one and
Apple Silicon, where the two types are the same, got the "approximate" one.
Reported from the macOS test machine (November 2026), in every Mac build up
to and including 5.0.20261112: about one value in six hundred printed with a
last digit that did not read back as the same number, and subnormals printed
as garbage (`1e-310` as `1.0732e-310`). Only what a script itself turns into
text was affected; nothing FEMM computes or writes to its own files.

The "exact" method is not CPython's either. Measured on Windows before the
patch, over 12,000 doubles: `repr` was not the shortest text that reads back
for 1.6% of ordinary values and nearly all subnormals (`0.999999999999997e-310`
for `1e-310`); `"%.17g"` stopped at 16 digits (`0.1` for
`0.10000000000000001`); halfway cases rounded up (`"%.1g" % 2.5` gave `3`);
and `float()` of 11 texts in 42,000 was one unit in the last place off.

With the patch:
- `repr`/`str`: the fewest digits, up to 17, that read back as the same
  double, laid out as CPython lays them out.
- `%e`, `%f`, `%g` with a precision: the C library's rendering, which is
  CPython's.
- `float(text)` and float literals: MicroPython still scans the text; the
  digits (up to 40) and the exponent then go to `strtod`.

On MinGW the calls are `__mingw_snprintf` and `__mingw_strtod` (mingw-w64's
own gdtoa code), not the Microsoft runtime's. The text handed to `strtod` has
no decimal mark and the mark in `snprintf`'s output is rewritten to a point,
so the process locale does not matter.

One limit is MicroPython's and is kept: a float is formatted into 36
characters, so a `%f` that needs more (`"%f" % 1e30`) comes out in `%g` form,
as it did before.

**Since patch 19** the repr's digits and `float()`'s value are CPython's own
conversions (dtoa.c), not the C library's; the `%e`/`%f`/`%g` rendering
described here, and the layout of the repr, are still this patch's.

Verify after a regen: `testing/FloatTextTest.py` (suite row FloatText)
compares the engine with the CPython that runs it, over thousands of doubles
and texts, and must report no difference. Without the patch it fails on
every platform, differently on each.

### 11-stdio-flush.patch
`shared/runtime/sys_stdio_mphal.c`: `sys.stdout.flush()` and
`sys.stderr.flush()` exist. CPython scripts call them routinely (to make a
progress line appear before a long step), and here they raised
`AttributeError: 'TextIOWrapper' object has no attribute 'flush'`, which
stopped the script. Nothing is buffered at this layer -- every write goes
straight to `mp_hal_stdout_tx_strn` and on to femm-qt's output sink -- so the
method does nothing and returns None, as CPython's does when there is nothing
to write. Two changes: the method in the locals table, and `MP_STREAM_FLUSH`
answered in `stdio_ioctl()`, which otherwise refuses every request but poll
and close (the method alone would raise `OSError: EINVAL`).

Verify after a regen: `testing/NumpyAdditionsTest.py` calls both before it
reports.

### 13-obj-equal-identity.patch
`py/obj.c`: `mp_obj_equal()` -- the Boolean equality behind `in`,
`list.index`, `list.count`, `list.remove` and dict and set lookup -- tests
identity first, as CPython's `PyObject_RichCompareBool` does. The `==`
operator itself (`mp_obj_equal_not_equal()`) is unchanged.

It is half of a pair. ulab's ndarray now declares its equality not reflexive
(`MP_TYPE_FLAG_EQ_NOT_REFLEXIVE`, `ulab/FEMM-MODIFICATIONS.md` item 19),
because MicroPython used to answer `a == a` with a single `True` and `a != a`
with `False` before ulab was asked, where numpy gives the element-wise array
-- and `a != a` is the idiom that finds the nans. With the flag alone,
`a in [a, b]` would compare `a` with `b`, get an array, and ask it for a truth
value (an error, as in numpy, for more than one element); CPython never gets
there because the identity test answers first. Floats change only where
CPython agrees: `nan in [nan]` is True for the same object.

Verify after a regen: `testing/NumpyAdditionsTest.py` (`a == a` is an array,
`a in [a]` is True).

### 14-runtime-reflected-compare.patch
`py/runtime.c`: reflected comparisons, as CPython makes them. When the left
operand's type cannot compare with the right one -- a float or an int with an
ndarray, `0.5 < x` -- CPython asks the right operand with the mirrored
operator (`x > 0.5`); MicroPython raised `unsupported types for __lt__`.
Only `<`, `<=`, `>`, `>=`: `==` and `!=` have their own path, which already
tries both sides. The reflected arithmetic and bitwise operators MicroPython
already had (`MICROPY_PY_REVERSE_SPECIAL_METHODS`); ulab now takes all of them
(`ulab/FEMM-MODIFICATIONS.md` item 39), so `10 % x` and `1 & mask` work too.

Verify after a regen: `testing/NumpyAdditionsTest.py` section 8 (a scalar on
the left).

### 15-objcomplex-mixed-real-complex.patch
`py/objcomplex.c`, `obj.h`, `objfloat.c`, `objint_longlong.c`, `objint_mpz.c`,
`runtime.c`: complex arithmetic with a real operand as CPython 3.14+ does it
(C11 Annex G mixed-mode arithmetic; `Objects/complexobject.c`,
`_Py_cr_*`/`_Py_rc_*`). A real operand is used as it is, not turned into
`complex(x, 0)` first: `1.5 - 0j` is `(1.5-0j)`, `0.0/(1e-300+0j)` is `-0j`,
`(1-0j) + 1` keeps its `-0j`, and `2 * complex(inf, nan)` is `inf+nanj` (it
was `nan+nanj`). A new `mp_obj_real_complex_binary_op` takes a real left operand
(float, int, small int, bool); a real right operand is handled in
`mp_obj_complex_binary_op`. complex * complex is CPython 3.14+'s product
(`femm_cprod`, common/complex_c.h): the formula, and Annex G's recovery of
infinities where it gives nan+nanj. Only signed zeros, infinities and nans
change. numpy arrays are ulab's, not this patch's: numpy promotes the real
operand to complex, but ulab applies it to each part (found 27 Nov 2026;
finite non-zero values agree to the bit, signed zeros, infinities and nans
can differ -- left as an open item).

Verify after a regen: `testing/ComplexFunctionsTest.py` and
`testing/NumpyAdditionsTest.py`, run with CPython >= 3.14 as the reference
(`FEMM_SUITE_PYTHON`).

### 16-objstr-ljust-rjust-center-zfill.patch
`py/objstr.c`: `str.ljust`, `rjust`, `center` and `zfill` (and the same on
`bytes`), as CPython defines them. MicroPython has no `ljust`, `rjust` or
`zfill`, and its own `center` (`MICROPY_PY_BUILTINS_STR_CENTER`, left off in
`mpconfigport.h`) takes no fill character, counts bytes and splits an odd
margin the other way. Here: the width in characters (UTF-8), an optional fill
character that must be exactly one character, `center`'s left margin
`marg/2 + (marg & width & 1)` as CPython's `pad()` computes it, and `zfill`'s
zeros after a leading `+`/`-`. A width not more than the length returns the
string itself.

**New qstrs:** `ljust`, `rjust`, `zfill` and `center` are named in
`../qstrdefsport.h`, which `micropython_embed.mk` passes as `QSTR_DEFS`: the
regen's qstr scan runs over the unpatched upstream tree, so a name only a
patch uses is never collected otherwise. A patch that introduces a new name
must add it there.

### 17-objtype-str-falls-back-to-repr.patch
`py/objtype.c`, `instance_print`: `str()` (and `print`, `%s`) of an instance
of a subclass of a built-in type -- `dict`, `list`, ... -- that defines
`__repr__` but not `__str__` gave the built-in's own text (the bare dict),
because the `__str__` lookup stops at the built-in's print slot before the
subclass's `__repr__` is seen. CPython's `object.__str__` calls `repr()`,
which is the subclass's. A Python-level `__repr__` is now looked for first,
except for `str`, `bytes` and exceptions, whose own `__str__` differs from
their repr. Found through scipy's `OptimizeResult` (a dict subclass), whose
`print()` showed the raw dict.

Verify after a regen: `testing/StrMethodsTest.py`.

### 18-modmath-cpython-functions.patch
`py/modmath.c`, under `MICROPY_PY_MATH_FEMM_CPYTHON` (`mpconfigport.h`): the
23 names of CPython 3.15's `math` that MicroPython has no version of at all --
`hypot`, `dist`, `fsum`, `prod`, `sumprod`, `cbrt`, `exp2`, `log1p`, `fma`,
`remainder`, `nextafter` (with `steps=`), `ulp`, `fmax`, `fmin`, `signbit`,
`isnormal`, `issubnormal`, `gcd`, `lcm`, `isqrt`, `comb`, `perm`, and the
`math.integer` submodule. With it the engine's `math` has every public name
CPython's has. Found when a script's `math.hypot` raised AttributeError.

- `fsum` is CPython's (Shewchuk's partials, the half-way correction, its
  overflow and `-inf + inf` errors). `hypot` and `dist` are CPython's
  `vector_norm` (scaled, the squares summed exactly, one differential
  correction), so they agree with CPython to the bit. `sumprod` splits each
  float product exactly with fma and sums the parts with fsum's partials;
  int * int stays exact; anything else (a complex, a Fraction) goes through
  ordinary `*` and `+`.
- `nextafter(..., steps=n)` is CPython's bit-pattern walk; one step is C's
  `nextafter`, except `x == y` (returns `y`), which MinGW gets wrong.
- `fma`: MinGW's `fma` is not fused (it rounds the product, then the sum; the
  test found dozens of its random cases off in the last bit), so on MinGW it is
  computed in GCC's `__float128`: the product of two doubles is exact there,
  the sum is rounded to odd and then to nearest, which is the correctly
  rounded result. Elsewhere the C library's `fma` is used. `hypot`, `dist` and
  `sumprod` depend on it being exact.
- `cbrt`, `exp2`, `log1p`, `remainder` are the C library's, with CPython's
  error cases (`exp2` overflow, `log1p(x <= -1)`, `remainder(inf, y)` and
  `remainder(x, 0)`).
- The integer functions work on MicroPython's arbitrary-precision ints through
  its own int operations (`isqrt` by Newton's iteration from above, `comb`
  and `perm` by the product), and refuse a float as CPython does. `bool` is an
  int.
- `math.integer` is a module object in `math`'s globals table, imported as
  `math.integer` through `MICROPY_MODULE_BUILTIN_SUBPACKAGES` (turned on in
  `mpconfigport.h`; its default ties it to t-strings). Its functions are
  `math`'s own objects.

Error messages are CPython's, except where MicroPython raises first (a float
conversion, iteration, multiplication), whose wording is MicroPython's.

**New qstrs:** the 23 names, `start`, `steps` and `math.integer`, in
`../qstrdefsport.h`.

Verify after a regen: `testing/MathFunctionsTest.py` (4729 cases against the
reference CPython; float results compared by their bits -- written when the
engine's float repr was not always CPython's, before patch 19).

### 19-float-text-dtoa.patch
`py/formatfloat.c`, `py/parsenum.c`, on top of patch 10: a float's repr and
`float()` of text are CPython's own conversions -- David Gay's dtoa.c as
CPython carries it, vendored unmodified in `../../third_party/dtoa/` (see its
`FEMM-VENDORED.md`) and reached through `femm_dtoa.h`.

- repr/str: `_Py_dg_dtoa` mode 0, the shortest digits that read back, then
  patch 10's layout. Patch 10 tried each count of digits correctly rounded
  until the C library's `strtod` read it back. That misses a shortest text
  that is not the correctly rounded one of its length (`2.0**-24`, exactly
  halfway between two 16-digit texts, printed with 17), and trusts `strtod`.
- `float()` and float literals: the text as written, underscores removed, to
  `_Py_dg_strtod`. Patch 10 rebuilt the number in 40 digits for the C
  library's `strtod`. 40 digits can round the wrong way at an exact halfway
  case, and mingw-w64's `__mingw_strtod` misreads texts just below a power
  of two (`4.030567406735727e+264` as `2.0**879`, not the double below).
- `%e`, `%f`, `%g` with a precision: unchanged, the C library's (patch 10).

Found 28 Nov 2026, through `math.ulp` in `MathFunctionsTest.py`. With the
edge cases since added to `FloatTextTest.py`, patch 10 alone misread 6112 of
34,734 texts, printed 151 of 15,464 reprs unlike CPython, and 6 of those did
not read back even in the engine; with this patch, none. `FEMM_FF_DTOA` and
`FEMM_PN_DTOA` (each 1) select the new code, for checking the old against
it. If dtoa.c runs out of memory, the repr falls back to patch 10's search.

The build: `CMakeLists.txt` compiles `dtoa.c` and `femm_dtoa.c` into
`micropython_embed` (with `shim/` on the include path for those two only,
and `-ffp-contract=off`), and puts `third_party/dtoa` on the target's include
path for `femm_dtoa.h`; `build_test.sh` does the same.

Verify after a regen: `testing/FloatTextTest.py`.

### 20-objcomplex-repr-negative-zero.patch
`py/objcomplex.c`, `complex_print`: the real part is left out of a complex's
repr/str only when it is +0.0, as CPython's `complex_repr` does
(`copysign(1, real) == 1`). Upstream tested `real != 0`, false for -0.0, so
`complex(-0.0, 1)` printed `1j` (CPython `(-0+1j)`) and `complex(-0.0, -0.0)`
printed `-0j`. The imaginary part was already right: `mp_format_float` takes
the sign from the sign bit. Patch 01's notes had said MicroPython's repr
already matched CPython; it did not here.

The same day, femm's own `print()` display (`_femm_fmt` in
`libfemm/py_init_script.cpp`, and its twin `format_complex_display` in
`py_state.cpp`) and ulab's array printing (ulab item 47) got the same signs:
both printed `complex(5, -0.0)` as `5+-0j`.

Verify after a regen: `testing/ComplexTextTest.py`.

### 21-numeric-tower-and-math-errors.patch
Found by replaying CPython 3.15's own `test_math` and `test_cmath` in the
engine (29 Nov 2026). It has two parts.

**The `math` module as CPython raises and answers** (`py/modmath.c`):
- **Error rules from CPython's `math_1`/`math_2`.** A nan from a number is
  a ValueError. An infinity from a finite number is an OverflowError for
  the functions that can overflow (`exp`, `expm1`, `cosh`, `sinh`) and a
  ValueError at a singularity. MicroPython raised ValueError "math domain
  error" for both. The ValueErrors carry CPython 3.15's messages naming the
  argument ("expected a nonnegative input, got -1.0", ...).
- **`pow`** is CPython's `math_pow_impl`: its IEEE specials, a ValueError
  for a negative base to a non-integer power or a zero to a negative power,
  and OverflowError otherwise.
- **`ldexp`** is CPython's. A huge int exponent is clamped, so
  `ldexp(inf, -10**20)` is inf where it raised. An infinite result is an
  OverflowError where it was inf. A float exponent is a TypeError.
- **`log`, `log2` and `log10`** are CPython's `loghelper`. An int too big for
  a float is taken from its top bits and length (`log(10**400)` is 921.03…;
  it was inf). A zero or negative is a ValueError. `log(x, 1)` is
  ZeroDivisionError "division by zero".
- **`gamma` and `lgamma`** are CPython's Lanczos code (`m_tgamma`,
  `m_lgamma`), with its EDOM/ERANGE handling. MinGW's `lgamma` was 6144 ulp
  off near its zeros and refused subnormals. Its `gamma` refused large
  negative non-integers, which CPython takes to -0.0.
- **`modf`** keeps a zero fraction's sign (`modf(-inf)` is `(-0.0, -inf)`),
  whatever `MICROPY_PY_MATH_MODF_FIX_NEGZERO` says.
- **An int too big for a float** is CPython's OverflowError "int too large
  to convert to float", wherever CPython raises it: `float(10**400)`
  (`py/objfloat.c`), float arithmetic with such an int (`py/objfloat.c`,
  `py/objint_mpz.c`), and every argument of a `math` function (`dist`,
  `hypot`, `fsum`, `sumprod` took it as inf). A comparison still takes it as
  inf, which orders it correctly against every finite float. Int/int true
  division was left to patch 22.
- **Patch 18's functions:**
  - `fma(x, y, ±inf)` with finite x and y is the infinity, even where x * y
    overflows in doubles (it raised).
  - `sumprod` follows CPython's order: an int path in C long, an exact float
    path, then plain `+` and `*`, each closed for good at the first pair that
    does not fit it. CPython's test fixes the result
    `sumprod((-5, -5, 10), (1.5, 2**62, 2**61)) == 0.0`; patch 18 gave the
    more exact -7.5. A nonfinite product now falls back to plain arithmetic
    (a nan) where it raised.
  - `prod`'s `start` is keyword-only.

**CPython's numeric methods** that MicroPython omits:
- **float** (`py/objfloat.c`, now with a locals_dict; `float_attr` falls
  through to it): `hex` and `fromhex` ported from CPython's
  `float_hex_impl` and `float_fromhex_impl`, with the same digits and
  fromhex's single correct rounding, subnormals and overflow included; plus
  `as_integer_ratio`, `is_integer` and `from_number`.
- **int** (`py/objint.c`): `bit_length` and `bit_count` (of abs(x), on
  arbitrary-precision ints, exported as `femm_int_bit_length` in
  `py/objint.h` for the logs above), `as_integer_ratio`, `is_integer`, and
  `numerator` and `denominator` in `int_attr`.
- **bool** (`py/objbool.c`): an attr handler forwarding to the int 0 or 1, so
  `True.real`, `True.bit_length()` and `True.to_bytes(...)` work. MicroPython's
  bool is not an int subclass.
- **complex** (`py/objcomplex.c`): `from_number`.

**New qstrs:** `hex`, `fromhex`, `as_integer_ratio`, `is_integer`,
`from_number`, `bit_length`, `bit_count`, `numerator` and `denominator`, in
`../qstrdefsport.h`.

The same day, outside MicroPython: the scripts' `cmath` proxy
(`libfemm/py_init_script.cpp`) raises where CPython's does (the maintainer's
choice), and CComplex's special-value tables (`common/complex_cmath.cpp`) got
CPython 3.15's eight changed cells.

Verify after a regen: `testing/CPythonMathTest.py`,
`testing/NumericMethodsTest.py`, `testing/MathFunctionsTest.py`.

### 22-builtins-float-text-cpython.patch
Found by replaying CPython 3.15's own `test_builtin`, `test_float`,
`test_format` and `test_strtod` in the engine (29 Nov 2026): every call they
make of the builtins, every %-formatting, every float() of text. 53,872 of
61,370 distinct cases answered as CPython's before; all but those holding
a lone surrogate do after. The maintainer's rule for it: every behaviour
change at once, before FEMM 5 scripts are widespread -- so the second half
of the same day closed what the first half had left (widths in characters,
any fill, the %-errors, `**` overflow, json pairs, untyped complex).

**Builtins** (`py/modbuiltins.c`, `py/builtin.h`):
- **`round`** is CPython's `double_round`: dtoa mode 3 and one strtod, so
  `round(0.005, 2)` is 0.01 as in CPython (MicroPython scaled by 10**n and
  rounded the product: 0.0). Keywords `number` and `ndigits`, None as no
  ndigits, CPython's ValueError/OverflowError for a nan or infinity to int.
- **`sum`** takes `start` by keyword, refuses a str/bytes/bytearray start,
  and sums floats and complexes with CPython 3.12's compensated (Neumaier)
  summation: `sum([0.1] * 10)` is 1.0.
- **`pow`** takes `base`, `exp`, `mod` by keyword; three-argument pow is
  square-and-multiply on arbitrary-precision ints, with the modular inverse
  for a negative exponent and the result taking mod's sign.
- **`min`/`max`**: `key=None` is no key; `default=` with several positional
  arguments is a TypeError. **`chr`** of a huge int is a ValueError.
- **New: `format(value, spec)`** (as `'{:spec}'.format(value)`; a spec
  holding `{` or `}` is refused) and **`ascii`**.

**Float text** (`py/formatfloat.c/.h`, `py/mpprint.c/.h`, `py/objstr.c`):
- **`%e/%f/%g`, `{:e}`/`{:f}`/`{:g}`, `{:r}`** go through
  `femm_format_float_cpython`, a port of CPython's `format_float_short`
  (dtoa underneath), so every digit is CPython's. MicroPython's own
  formatter was off in the last digits past 16 and at large precisions.
- **Format specs:** the `,` and `_` grouping on floats, in the integer
  part and (3.14's) the fractional part after `.`; grouped zero padding;
  a float with no type is `repr`-like ('r'), or 'g' that keeps a `.0` when
  a precision is given; 'n' with a grouping is a ValueError; "precision
  too big"; the space sign; '#'.
- **`%` operator:** '-' overrides '0'; `%c` takes a code point; `%a`;
  `str.format`'s `!a`. A `*` width below zero left-adjusts and a `*`
  precision below zero is 0. CPython's errors: parentheses nest in a
  `%(key)` and an unclosed one is a ValueError (it was a KeyError); `*` with
  a key, and a keyless conversion after a keyed one, are ValueErrors (they
  were TypeErrors).
- **Widths and precisions** past an int: a width that overflowed made
  `'%99999999999999999999d' % 1` **hang**. Now past a Py_ssize_t it is
  CPython's ValueError ("width too big", "Too many decimal digits in format
  string"), and between an int and that a MemoryError (CPython tries to
  build the string; the engine's widths are ints).
- **Widths and precisions count characters in a str** (`femm_utf8_prefix`,
  `femm_utf8_width`), in `%` and `str.format` alike: they counted bytes, so
  `'%4s' % 'é'` had two spaces and `'%.1s' % 'éè'` cut the `é` in half. A
  bytes pattern still counts bytes. `'{:c}'` takes a code point as `%c` does
  (it took the low byte).
- **Any fill character** in a format spec: `format(1, '★^5')` was "invalid
  format specifier". The printers pad with one byte, so a multi-byte fill
  pads with 0xff, which valid UTF-8 never holds, and `femm_fill_flush`
  replaces it with the fill's bytes when the field is done.
- **A complex with no type** is CPython's `complex_format`: `str()`'s layout,
  in parentheses, or the imaginary part alone for a +0.0 real part --
  `format(3+4j, '^12')` is `'   (3+4j)   '` (patch 01's helper printed
  `'    3+4j    '`, and `0+1e+20j` for `1e20j`). The sign, `#` and grouping
  apply to each part; a '0' fill, '=' alignment and type '%' are ValueErrors.
- **`repr` of a str** shows printable non-ASCII characters as they are, as
  CPython does: `repr('Müller')` is `'Müller'` (it was `'M\xfcller'`).
  Printable is `str.isprintable()`, from `py/femm_printable.h` -- 741 ranges
  generated from CPython 3.15.2's Unicode 17.0.0 database. Only controls,
  format characters, unassigned code points and separators other than the
  space are escaped.

**Numbers:**
- **`float()` of text** (`py/parsenum.c`): the mantissa needs a digit and
  `_` stands only between digits, as CPython's grammar says (`float('.')`,
  `float('1__0')`, `float('_1')` were accepted).
- **Int / int** (`py/objint.c` `femm_int_true_divide`, called from
  `py/objint_mpz.c` and, past 2**53, `py/runtime.c`) is CPython's
  `long_true_divide`: an exact quotient to about 60 bits with a sticky bit,
  rounded once to the double (or the subnormal grid), OverflowError "integer
  division result too large for a float" past the largest double.
  `10**400 / 10**399` is 10.0 (it was nan, inf / inf) and ints past 2**53
  are no longer rounded twice.
- **`(-inf) ** 0.5`** is inf, as CPython's, not a complex (`py/objfloat.c`).
- **Powers that overflow raise**, as CPython's. A float `**` whose finite
  operands give an infinity is `OverflowError(34, 'Result too large')`
  (`py/objfloat.c`; `10.0 ** 400` was inf), as patch 21 made `math.pow`. A
  complex `**` with an infinite part is OverflowError "complex
  exponentiation", and `z ** -n` of a power that underflowed to zero is
  ZeroDivisionError "zero to a negative or complex power" (`py/objcomplex.c`;
  they were `inf+nanj`). CComplex's `cpow` itself is unchanged: the solvers
  share it.

**json** (`extmod/modjson.c`): a surrogate pair is one character, as in
CPython: `json.loads('"\uD83D\uDE00"')` is U+1F600. CPython's `json.dumps`
writes every character past U+FFFF that way by default, so its files
decoded wrong. A low surrogate right after a high one replaces it, which
needs no lookahead in a stream. A bad hex digit in `\u` is an error (it
decoded as garbage).

**New qstrs:** `number`, `ndigits`, `base`, `exp`, `mod`, `ascii`, in
`../qstrdefsport.h`.

**Left as it is:** a lone surrogate. MicroPython's strings are UTF-8 and
cannot hold one; it would take another internal encoding throughout.

Verify after a regen: `testing/CPythonBuiltinsTest.py`,
`testing/ComplexFunctionsTest.py`, `testing/CPythonMathTest.py`,
`testing/FloatTextTest.py`.

### 23-oserror-cpython.patch
`py/objexcept.c`, `py/obj.h`, `py/modbuiltins.c`, `py/runtime.c`,
`py/builtinimport.c`, `extmod/vfs_posix_file.c`: OSError as CPython has it
(1 Dec 2026).

MicroPython has one OSError and nothing below it: its subclasses sit in a
comment in `objexcept.c`. So `except FileNotFoundError:` was a NameError at
the moment a file was missing, and an OSError carried a number and no name
of the file. A survey of the `os` module against CPython 3.15 found this
under most of its 245 differences.

- **The subclasses exist**, all fifteen of the OSError family
  (FileNotFoundError, FileExistsError, PermissionError, NotADirectoryError,
  IsADirectoryError, TimeoutError, InterruptedError, BlockingIOError,
  ChildProcessError, ProcessLookupError, ConnectionError and its four), and
  ModuleNotFoundError under ImportError.
- **`OSError(errno, strerror[, filename[, winerror[, filename2]]])`** takes
  CPython's shape: `args` is `(errno, strerror)`, and `errno`, `strerror`,
  `filename`, `filename2` and (Windows) `winerror` are attributes, `None`
  when not given. With a Windows code, `errno` is derived from it
  (`femm_winerror_to_errno`, in `femm_port_hooks.c`). Plain `OSError` with
  an errno becomes the subclass CPython picks.
- **The text is CPython's**: `[Errno 2] No such file or directory: 'x'`, or
  `[WinError 2] ...: 'a' -> 'b'`. Upstream printed `[Errno 2] ENOENT`.
- **An OSError raised from C carries the same things.** `mp_raise_OSError`
  builds `(errno, strerror(errno))`, and `open()` adds the file name, so
  `open("missing")` is a FileNotFoundError that names the file.
- **`import` of a missing module** raises ModuleNotFoundError, worded
  `No module named 'x'`.
- **`repr` of a one-argument exception** has no trailing comma:
  `ValueError('x')`, as CPython since 3.7. This one is every exception's.

How the extra fields are held: the args tuple of an OSError built with two
to five arguments is allocated with five items and a visible length of two
(or of all it was given, when there is no file name -- CPython keeps `args`
whole then). Items 2 to 4 ride along unseen. Every such exception is built
by `mp_obj_exception_make_new`, which is what makes the layout safe to rely
on in the print and attribute functions.

One place it is more lenient than CPython, on purpose: an OSError with a
single integer argument still answers `.errno` with it (CPython says
`None`). Code written for MicroPython raises `OSError(errno.EEXIST)` and
reads `e.errno` back.

New qstrs, so a regen: the sixteen class names and `strerror`, `filename`,
`filename2`, `winerror` are in `qstrdefsport.h`. The same change extended
the errno module's names (`MICROPY_PY_ERRNO_LIST` in `mpconfigport.h`):
upstream's default list has no ENOTDIR or ENOTEMPTY.

On POSIX, `open()` goes through `femm_open_posix` (`femm_port_hooks.c`,
added by an Ubuntu pass, 1 Dec 2026): a name's lone surrogates are turned
back into the bytes they stand for (surrogateescape, so a file whose name is
not UTF-8 opens), and a directory is refused at `open()` with
IsADirectoryError, as CPython refuses it -- POSIX lets a directory be opened
read-only, and the error used to come only at `read()`.

Held by `testing/OsCPythonTest.py`.

### 24-re15-two-byte-jumps.patch
`lib/re1.5/compilecode.c`, `recursiveloop.c`, `re1.5.h`, `dumpcode.c`: the
regex engine's jump offsets are two bytes, not one (1 Dec 2026).

re1.5 stored each Jmp/Split/RSplit offset in a signed byte, so any repeated
or alternated group whose code exceeded 127 bytes failed to compile ("regex
too complex"). femm-qt's `re` (pylib/re) translates a pattern to whole-UTF-8-
character form -- `\w` alone is a few hundred bytes -- so ordinary patterns
would have hit the limit. A jump is now three bytes (opcode, offset low,
offset high); the search prefix is 7 bytes, not 5. `REL()` gained its missing
parentheses on the way: upstream never passed it an expression.

Held by `testing/ReTest.py` (a 300-character repeated group; every pattern).

### 25-codecs-cpython.patch
`py/objstr.c`, `py/objstr.h`, `py/objexcept.c`, `py/obj.h`,
`py/modbuiltins.c`, `extmod/vfs_posix.c`: text encodings as CPython has them
(1 Dec 2026). The codecs themselves are femm-qt's own code, in
`femm_port_hooks.c`; the patch only routes to them.

Upstream ignored both arguments of `str.encode`/`bytes.decode` (and of
`str(b, ...)`/`bytes(s, ...)`): every encoding was UTF-8, so
`b"\xe9".decode("latin-1")` raised, and every failure was a bare
`UnicodeError`; a lone surrogate encoded without complaint, and
`surrogateescape` was not honoured, so a POSIX file name that is not UTF-8
could not be turned back into its bytes the usual way. Now: utf-8, ascii,
latin-1 and cp1252 (with CPython's spellings of their names), the error
handlers strict, ignore, replace, backslashreplace, surrogateescape,
surrogatepass and xmlcharrefreplace, keyword arguments, and
`UnicodeDecodeError`/`UnicodeEncodeError` (new, under `UnicodeError`) with
CPython's arguments, attributes and text. An invalid UTF-8 sequence is
reported as CPython reports it (its longest valid start; "invalid start
byte", "invalid continuation byte", "unexpected end of data"). Any other
encoding raises `LookupError`; `namereplace` raises `NotImplementedError`
(there is no table of character names).

Strict now refuses a lone surrogate, as CPython does; pylib code that goes
from str to bytes internally (json's decoder, re, ntpath, os on Windows) says
`surrogatepass`, as CPython's own json does.

`extmod/vfs_posix.c` (POSIX): the import machinery's existence test goes
through `femm_stat_kind_posix`, which turns an escaped file name back into
its bytes first -- so `import` finds a module in a directory whose name is
not UTF-8 (the open already did, patch 23).

Held by `testing/CodecsTest.py` (3875 calls compared with CPython).

### 26-import-nonmodule-parent.patch

`py/builtinimport.c`, two changes for a `sys.modules` entry that is not a
module object. femm-qt's `numpy` is one: a Python object that serves numpy's
names over ulab (`libfemm/py_init_script.cpp`).

* **A dotted import under such a parent crashed the process.**
  `process_import_at_level` read `mp_obj_module_t` fields from the parent
  whatever it was, so `import numpy.linalg`, `import numpy.fft as f` and
  `from numpy.linalg import det` were a segmentation fault (5 Dec 2026; before
  numpy became an object they were a clean "no attribute '__path__'"). A
  parent that is not a module has no files: its submodule is its attribute of
  that name, and `ImportError` if it has none. This half is CPython parity --
  those imports work there.
* **Such an entry may load itself on import.** If it has a `__lazy_load__`
  method, `import` calls it and returns what it returns. femm-qt's numpy layer
  is 300 kB of Python source, 23 ms to parse and compile, and it ran at every
  start whether or not the script used numpy; now a stand-in sits in
  `sys.modules` until the first `import numpy` (or the first array method,
  which reaches it by attribute). This half is femm-qt's own and not for
  upstream. The name is declared in `qstrdefsport.h`.

Held by `testing/ImportFormsTest.py`.

---

## Platform correctness

### 05-vfs-posix-windows-paths.patch
`extmod/vfs_posix_file.c`, `extmod/vfs_posix.c`: Windows only. Routes the
VFS's file open and its import-time existence test through
`femm_wopen_utf8` / `femm_wstat_utf8_kind` (femm_port_hooks.c) instead of
the CRT's narrow `open()` and `stat()`, and opens in binary mode.

**UTF-8 paths.** MicroPython strings are UTF-8, but the narrow calls
decode a path as ANSI. libfemm widens to UTF-16 at the OS boundary
(`common/utf8_io.h`), so before this patch
`open("C:/temp/Prüfung/x.txt", "w")` and
`mi_saveas("C:/temp/Prüfung/x.fem")` reached two *different* directories
— and Python's side round-tripped consistently with itself, which made
the disagreement invisible until something crossed between them. The
import-stat call is the same problem one level up: `import mymodule` did
not find a module sitting in a non-ASCII directory on `sys.path`.
Non-UTF-8 input falls back to the narrow call, so an ASCII path behaves
exactly as before.

**Translation mode.** The open now states `_O_BINARY` or `_O_TEXT`
instead of inheriting the CRT's global default, which is text for *every*
mode — including `"rb"` and `"wb"`. Text mode on a binary file rewrites
`\n` as `\r\n` both ways, which broke two things: `f.write(b"\n\n\n")`
put 6 bytes on disk, and `import` of a script-written module failed once
the file exceeded the reader's ~48-byte buffer — the collapsing makes a
full read come back short, `mp_reader_vfs_readbyte` reads a short read as
EOF, and the module is truncated mid-statement into a `SyntaxError`.
(Under the buffer size it worked, which is why it survived.)

Text mode keeps its translation, because that is what CPython does on
Windows: its text mode writes `os.linesep` and reads it back as `\n`, so
the string round-trips while the byte count does not. Bare-metal
MicroPython ports translate nothing, but a script here is far more likely
to be written by someone with CPython habits — and a results file that
opens correctly in Notepad matters more than matching a port with no
filesystem.

`os.*` does not depend on this patch (libfemm/py_os.cpp is native and
already widens); it is `open()` and `import` that route through the VFS.

### 06-modtime-host-timezone.patch
`extmod/modtime.c`: Gives the port a real `gmtime`, a local `localtime(t)`
and a local `mktime`, under `MICROPY_PY_TIME_HOST_TIMEZONE`.

Upstream assumes a machine with no timezone, which a microcontroller is
and a desktop is not. It aliases `gmtime` to `localtime` and converts a
passed-in timestamp with `timeutils_seconds_since_epoch_to_struct_time`,
which is pure UTC arithmetic. The port supplies only the *current* time
(`mp_time_localtime_get`, and femm's is local, as it should be), so the
two forms ended up returning each other's answer:

| call | before | correct |
|---|---|---|
| `time.localtime()` | local ✓ | local |
| `time.gmtime()` | local ✗ | UTC |
| `time.localtime(t)` | UTC ✗ | local |
| `time.gmtime(t)` | UTC ✓ | UTC |
| `time.mktime(lt)` | UTC inverse ✗ | local inverse |

Anything built on those inherited it. `datetime.now()` — the reason this
was found — reported UTC wearing a local label, four hours off in EDT,
and `mktime(localtime(t)) != t` everywhere but Greenwich.

The patch factors the 8-tuple build out of `time_localtime` so a separate
`time_gmtime` can share it, then routes the three timezone-aware
conversions to functions the port's `MICROPY_PY_TIME_INCLUDEFILE` must
supply (`micropython/femm_modtime.c`): `mp_time_localtime_epoch`,
`mp_time_now_seconds`, `mp_time_mktime_local`. All of it is `#if`-guarded
on a macro that defaults to 0, so an unpatched port is byte-for-byte
unchanged — upstreamable in principle for the unix port, which has the
same bug.

Two mpconfigport.h flags go with it, and are part of the same fix:
`MICROPY_TIME_SUPPORT_Y1969_AND_BEFORE` / `..._Y2100_AND_BEYOND`. Upstream
enables them only on 64-bit `MP_SSIZE_MAX`, which this build does not have,
so `timeutils` was using an *unsigned* timestamp — `time.gmtime(-1)` came
back as year 53052 (a huge day count with the year truncated into a
`uint16_t`) instead of 1969-12-31. `datetime.fromtimestamp(0)` tripped
over exactly that, because it probes one day earlier to detect DST.

### 07-vfs-newline-arg.patch
`extmod/vfs.c`, `extmod/vfs_posix_file.c`: adds `newline=` to `open()`,
supporting `None` (the default, unchanged) and `""`.

`open(path, "w", newline="")` is how CPython's own csv documentation says to
open a CSV file, and it raised `TypeError` here. The consequence is Windows-
specific and looks like a csv bug rather than an `open()` one: the writer emits
`

`, text mode then translates the `
` to `

`, every record ends
`


`, and Excel shows a blank row between each pair. CPython behaves the
same way, which is precisely why the parameter exists.

Threaded to the file layer as a private mode character (`'N'`) rather than as a
new argument, because the VFS `open` protocol passes exactly two and widening
it would touch every VFS type. Mode parsers ignore characters they do not know,
so the marker is inert for the VFS types that never translated anything. The
file stays *text* at the Python level (str in, str out) and becomes
untranslated at the OS level -- which is what `newline=""` means.

`"
"`, `"
"` and `"

"` are **rejected with ValueError** rather than
accepted. They have real CPython semantics (translate to the given terminator)
that are not implemented, and accepting them while doing something else is the
worse failure. `newline=""` is accepted and validated on every platform, so a
script stays portable; only Windows text mode has anything to stop doing.

No mpconfigport.h change and no new qstr (`MP_QSTR_newline` was already in the
generated header), so this needs no regen and no re-stamp.

---

## Not a patch: `py/gc.c` is not compiled at all

Since 2026-08-25 the collector is bdwgc. `py/gc.c` stays in the regenerated
tree — a regen will keep producing it — but `CMakeLists.txt` filters it out of
the source list, and `micropython/femm_gc.c` implements the same `py/gc.h`
interface on top of `third_party/bdwgc` instead. See
`docs/bdwgc-handoff-plan.md`.

There is nothing to re-apply after a regen. What there *is* to do, when bumping
MicroPython:

* **Re-read `py/gc.h` against `femm_gc.c`.** The shim implements that header;
  a new entry point added upstream is a link error at best and a silently
  missing behaviour at worst. The interface has been stable since the
  split-heap work in 1.20, and the likely future delta is a weakref or
  threading hook — `femm_gc.c` already stubs those under `#if`.
* **Check the CMake exclusion still matches.** It fails the configure loudly if
  `py/gc.c` moves, precisely so this cannot go unnoticed.

`mpconfigport.h` keeps `MICROPY_GC_SPLIT_HEAP*` under `#ifdef
FEMM_GC_MICROPYTHON`, which `-DFEMM_GC_BDWGC=OFF` sets. That fallback exists so
a field problem can be bisected to the collector in one build; it is meant to
be removed after a release without incident.
