# femm-qt's changes to the vendored ulab

`ulab/code/` is upstream micropython-ulab with the modifications below applied
in place. `regen.sh` does **not** touch this directory (it removes only
`build-embed/` and `micropython_embed/`), so these survive a MicroPython
regeneration — but they would be lost by a naive re-vendoring of ulab, which is
what this file exists to prevent. Read it before updating ulab.

**Vendored version: ulab 6.12.0** (`ULAB_VERSION` in `code/ulab.c`). Record the
new number here when you update.

## Re-applying after an upstream ulab update

**There is no patch mechanism for ulab, and that is the thing to understand
before starting.** The MicroPython core has one — seven numbered files in
`micropython/patches/`, which `regen.sh` re-applies automatically and which
*fail loudly* if upstream has moved (`FAILED: NN-....patch — manual re-apply
needed`, then `exit 1`). ulab has none of that. `ulab/code/` is edited in place,
this file is the only record, and an upstream merge that clobbers a change
produces a clean compile and a working build.

So the update procedure is: diff the new upstream against `ulab/code/`, re-apply
each item below by hand, then run the checks. The reason to be careful is in the
last column — **almost nothing here fails loudly.**

| # | change | files | how it fails if dropped |
|---|---|---|---|
| 1 | `NDARRAY_INT32` dtype | `ndarray.h`, `ndarray.c`, `ulab_tools.c`, `numpy/{numpy,numerical,compare,vector,create}.c` | `np.int32` disappears, or worse, survives partially — an untaught function reads int32 bytes as doubles and returns plausible numbers |
| 2 | int32 arithmetic kernel | `ndarray_operators.{c,h}` + **two routing points**: `ndarray_binary_op()` in `ndarray.c` and `bitwise_binary_operators()` in `numpy/bitwise.c` | drop the kernel and it will not link. **Drop either routing point and it compiles**: the `ndarray.c` one silently restores widen-to-float (`conn - 1` goes float, `np.take` refuses it); the `bitwise.c` one returns `MP_OBJ_NULL`, which MicroPython reports as "local variable referenced before assignment" — an error pointing nowhere near the cause |
| 3 | int32 scalars in `ndarray_from_mp_obj()` | `ndarray.c` | silent: `int32_array - 1` goes back to float64 because the `1` becomes a uint8 |
| 4 | `np.delete` overrun fix (rewind before `HEAPSORT1`) | `numpy/transform.c` | silent heap corruption; the crash lands at an unrelated allocation later. **Check whether upstream has fixed it before re-applying** |
| 5 | atomic ndarray payloads | `ndarray.c` (`gc_alloc_atomic`) | silent: arrays go back under the collector's scanner — slower collections and false retention, no failure |
| 6 | complex support / `ULAB_MAX_DIMS` config | `ulab.h` | `ULAB_MAX_DIMS` must stay **2**; see `docs/ulab-max-dims.md` before raising it |
| 7 | `nonzero()` returns int32 indices, counted in a `size_t` | `numpy/compare.c` | **the worst one here**: back to uint16, and an input longer than 65535 returns indices reduced mod 65536 (silently wrong), while an input with more than 65535 *hits* wraps the COUNT and then overruns the allocation it just sized from it — measured as a hard SIGSEGV at 200k, and as silent heap corruption at 70k |
| 8 | `arange()` escapes int16 → int32 rather than → float | `numpy/create.c` | `np.take(x, np.arange(n))` starts failing for n > 32768 and working below it — the same line, deciding on length |
| 9 | `uint16+int16` and `int8+uint16` promote to int32 | `ulab_tools.c` + the upcast test in `ndarray_binary_op()` (`ndarray.c`) | drop the `ulab_tools.c` half and the promotions revert (one to float, one silently wrong for negative int8). **Drop the `ndarray.c` half and it compiles**: the pair upcasts to int32, misses the kernel, and falls into a dtype chain that assumes float |
| 11 | `savetxt` number formatting: no digit chopped, complex written whole | `numpy/io/io.c` (`io_format_float`) | silent: every real value loses its last digit, and an exponent loses its last digit too (`1e300` is written `1e+30`); complex arrays are saved as their real parts. Upstream assumed `mp_format_float` counts the NUL and that its last argument is a suffix; it is a leading sign character. `NumpySavetxtTest.py` |
| 10 | the `@` operator | `ndarray.c` (handler + hook), `numpy/transform.h` (a real prototype for `transform_dot`), `libfemm/py_clinalg.cpp` (registers the hook) | loudly: `@` goes back to "unsupported types for `__matmul__`". Drop only the **prototype** and it still compiles — with a warning — and segfaults, because C then assumes `transform_dot` returns `int` |
| 12 | indexing: integer arrays and lists, row and element masks on 2-D, lists of bools, `None`; assignment through all of them | `ndarray.c` (the `femm_*` block before `ndarray_get_slice()`, and its first lines) | loudly for the most part: `a[[0, 2]]` and `a[:, None]` go back to raising. **Two parts fail silently**: the length check added to `ndarray_assign_from_boolean_index()` (drop it and a mask shorter than the array is read past its end), and the refusal there of a value array of the wrong length (drop it and `a[mask] = [1, 2]` with three trues sets all three to 1). `NumpyAdditionsTest.py` |
| 13 | array methods `max`, `min`, `sum`, `mean`, `std`, `argmax`, `argmin`, `any`, `all`, `round`, `conj`, `conjugate` | `ulab.c` (`femm_numpy_method()` and the locals table); the `conj` qstr, so **regenerate** (`regen.sh`) | loudly: "no attribute 'max'". If someone "simplifies" a method to point at ulab's own function, it compiles and `z.sum()` starts refusing complex arrays that `np.sum(z)` adds up |
| 14 | `concatenate` of masks returns a mask | `numpy/create.c` (`create_concatenate()`) | silent: two Boolean arrays join as `uint8` |
| 15 | a float converted to an integer dtype is TRUNCATED, as numpy casts (upstream rounded) | `ndarray.c` (`ndarray_copy_view_convert_type()`) | silent: `np.array(x, dtype=int16)`, `x.astype(int16)` and `a[1:3] = 2.7` give 3 where numpy gives 2. `NumpyAdditionsTest.py` |
| 16 | complex arrays use femm's arithmetic: abs, quotient (complex/complex and real/complex), exp, sqrt | `femm_complex.h` (new; the prototypes), `numpy/carray/carray.c` (abs, complex/complex), `numpy/carray/carray.h` (`BINARY_LOOP_COMPLEX_RIGHT_DIVIDE1`, real/complex), `numpy/vector.c` (exp, sqrt) | silent: back to ulab's own formulas -- abs and both quotients overflow past 1.3e154 and underflow below 1e-154, sqrt(-4) is 1.2e-16+2j, exp(inf) is nan -- and arrays disagree with scalars and the solvers in the last bit. `ComplexFunctionsTest.py` |
| 17 | `%`, `//` and `%=` with numpy's definitions for every real dtype but int32 (which already had them) | `ndarray_operators.c` (`femm_binary_floormod`, `femm_inplace_modulo`), the three cases in `ndarray_binary_op()` (`ndarray.c`) | silent for the sign: `np.array([-1.0]) % 3.0` back to -1.0, where numpy gives 2.0. Loud for a zero integer divisor: the PROCESS dies (Windows 0xC0000094). `NumpyAdditionsTest.py` |

Then run, in this order:

```
rm micropython/build-test/libmpyembed.a                  # see the note below
```

**Clear that archive before anything else.** `build_test.sh` caches the
compiled embed tree and only rebuilds it when the file is absent, so after an
edit under `ulab/code/` a stale archive fails at the LINK with an undefined
reference naming the *caller*, not the edit. Then:

```
build/bin/femm_headless -run testing/UlabInt32Test.py    # the sweep — see below
build/bin/femm_headless -run testing/GcTest.py           # atomic payloads
build/bin/femm_headless -run testing/FftTest.py          # Bluestein + the fast path
bash testing/_verify_all.sh                              # everything else
```

Two structural checks that no test can make for you, because both fail silently:

* **`ndarray_new_ndarray()` must still be the only payload allocation site** — a
  new `m_new(byte, ...)` for payloads upstream puts arrays back under the
  scanner. (Detail in the atomic-payload section below.)
* **The dtype chains must still not contain `NDARRAY_INT32`.** That is the
  invariant the kernel design buys: if a future change adds int32 leaves to the
  chains as well, the two implementations will disagree somewhere and only the
  sweep will notice.

## int32 (2026-08-16)

Upstream's integer dtypes stop at 16 bits: `int8`, `uint8`, `int16`, `uint16`,
plus one float (whichever `mp_float_t` is) and complex. That is a sound
tradeoff for a microcontroller — ulab's arithmetic is macro-expanded over every
*pair* of dtypes, so each new type widens a matrix of 126 dispatch sites — and
the wrong one for a desktop finite-element program, where 32767 does not index
a mesh and exceeding it wraps silently:

```python
np.array([40000], dtype=np.int16)[0]     # -25536, no warning
```

MicroPython itself is not the constraint: its own `array` module has
`i`/`I`/`l`/`L`/`q`/`Q`, and `mp_binary_get_size`/`mp_binary_get_val_array`
already understand those typecodes. The limit is ulab's alone.

### What was added

`NDARRAY_INT32 = 'i'` (4 bytes, signed), supported for construction, element
access and assignment, slicing and views, boolean masking, `reshape`,
`tobytes`/`frombuffer`, printing, sorting, and every one-array numpy function.
`np.int32` is exposed from the `numpy` module, which is why the qstr pool had
to be regenerated (`regen.sh`).

### Arithmetic (revised 2026-08-28)

int32 is a **full dtype**: `int32 + int32` is an `int32` array, and integer
semantics match numpy — `+`, `-`, `*` wrap; `//` and `%` floor toward negative
infinity; division or modulo by zero yields 0; a negative integer power raises;
comparisons give a boolean array; `/` is the one operator that leaves the
integers. In-place operators follow what ulab already does for its own integer
dtypes: `/=` and `**=` are refused, `+=`, `-=`, `*=`, `%=` preserve the dtype.

It is **not** implemented by adding an int32 row and column to each of the ten
macro-expanded dtype chains — that is ~100 leaves to re-apply on every upstream
update, and a missed one is silent, because every chain ends in a trailing
"assume float" branch that would reinterpret the bytes. Instead
`ndarray_binary_op()` routes: int32 with float or complex (or true division) is
widened to float and handled by ulab's own chains, which therefore still never
see an int32; int32 with another integer type goes to `ndarray_binary_int32()`,
one kernel for every operator. `numpy/bitwise.c` has its own separate chains and
routes to the same kernel.

#### What this replaced, and why

Until 2026-08-28 **arithmetic on int32 produced float64**, via
`ndarray_widen_int32()`. That was exact — every int32, and every sum or
difference of two, is representable in a double — but it had two problems:

* It **diverged from numpy**, verified against CPython numpy 2.4.4, which keeps
  `int32 -1 / +1 / *2 / -int32 / //1` as int32. It was not ulab's general
  behaviour either: every *upstream* integer dtype preserves itself under
  arithmetic; only this one widened.
* It **broke the use the dtype was added for**. `conn - 1` on a 1-based mesh
  connectivity array came back float64, and `np.take` refuses a float index —
  so the type could store a mesh index but not compute one.

The rationale recorded here cited `uint16 + int16 => float` as upstream
precedent. That does not hold up: numpy returns **int32** there, and upstream
widens only because it lacks the 32-bit type this patch adds. The maintenance
argument was real but roughly double the true cost — of the 126 `BINARY_LOOP`
sites, `logical` (30) needs nothing and `true_divide` (25) always yields float.

Products of two large int32 values can exceed 2^53, which is why the old design
looked attractive — but numpy's `int32 * int32` wraps there too, so matching
numpy costs nothing that numpy itself does not also cost, and one rule for all
operators beats an exception for one.

### Why not int64, uint32, float32

`int64`/`uint64` cannot round-trip through float64 above 2^53, so the
widen-to-float design would silently lose precision instead of being exactly
right — the failure this change exists to remove.

**`uint32` is not "could be added if a use case appears" — it should NOT be
added** (revised 2026-09-01, after the question was asked directly). NumPy
promotes `int32 + uint32` to **int64**, which is ruled out above, so adding it
manufactures a type pair with no correct destination. Nor is there a use for
it: int32 reaches 2147483647, and an index that large means an array of 2.1e9
elements — 17 GB at float64 — so it cannot be approached. And index types
*want* to be signed, because `idx - 1` (1-based connectivity to 0-based, the
use int32 was added for) turns element 0 into a huge positive number on an
unsigned type instead of -1. numpy's own `nonzero`/`argsort`/`arange` all
return signed. int32 is the last integer type that fits this design.

`float32` remains the same pattern as int32 and could be added; nothing needs
it.

### Where the changes are

| file | what |
|---|---|
| `code/ndarray.h` | the enum value, and the rationale in full |
| `code/ndarray.c` | `ndarray_widen_int32()`, the binary-op routing, int32 scalars in `ndarray_from_mp_obj()`, the empty-result dtype, printing, unary ops, dtype validation, boolean-assignment matrix |
| `code/ndarray_operators.c` | `ndarray_binary_int32()` and `ndarray_inplace_int32()` — the whole arithmetic implementation, in one place |
| `code/ulab_tools.c` | the five generic float accessor tables, `ndarray_get_int32_function()`, and the upcasting rule |
| `code/numpy/bitwise.c` | routes int32 to the same kernel; raises instead of returning `MP_OBJ_NULL` for an uncovered combination |
| `code/numpy/numpy.c` | exposes `np.int32` |
| `code/numpy/numerical.c` | `sum`, `mean`/`std`, `argmin`/`argmax`, `sort`, `argsort`, `diff` |
| `code/numpy/compare.c` | widening at the compare entry, and in `nonzero()` |
| `code/numpy/vector.c`, `code/numpy/create.c` | iteration and `arange` |

## 2026-09-01 — the three places int32 had not reached

Found by asking why `np.arange` widens int16 to *float* when int32 exists. All
three predate the int32 dtype and were never revisited; all three are items
7–9 in the re-apply table above.

**`nonzero()` (`numpy/compare.c`) — wrong answers past 65535, and a heap
overrun.** The hit counter was a `uint16_t` and the indices came back in an
`NDARRAY_UINT16` array, so both the *length* and the *values* wrapped. Two
distinct failures, and the second is worse than it first looked:

* **Wrong indices**, whenever an index exceeds 65535. Measured before the fix:
  a single nonzero at position 99999 was reported as 34463, and `np.take`
  gathered element 34463 without complaint.
* **A heap overrun**, whenever the number of HITS exceeds 65535. The count
  wraps, the result array is allocated from the wrapped count, and the fill
  loop then writes the true number of entries into it. `np.nonzero(np.zeros(70000) + 1.0)`
  returned length 4464 having written 70000 — 131 kB past the end — and
  survived; adding a 200000 case took the process down with SIGSEGV. Same
  shape as the upstream `np.delete` overrun in the section below, and equally
  liable to crash somewhere unrelated.

FE meshes pass 65535 routinely — this tree ships a 156k-node example — and
`nonzero()` over a group mask is the obvious way to select part of one. The
tell that it is an oversight rather than a limit accepted on purpose:
upstream's own `argsort()` guards exactly this ceiling with an explicit
"axis too long".

**`arange()` (`numpy/create.c`) — escaped to float.** Upstream jumps int16 →
float because float is the only wider type it has. Visible as a length-dependent
failure, since `np.take` refuses a float index: `np.take(x, np.arange(32768))`
worked and `np.arange(32769)` did not. Note the `dtype == NDARRAY_INT16` guard
now wrapping that test — it also fires for float arguments, harmlessly upstream
because float is both the default and the escape, so retargeting it without the
guard makes `arange(100000.5)` return integers.

**Promotion (`ulab_tools.c`, `ndarray.c`) — two pairs that need a wider signed
type.** `uint16 + int16` gave float and `int8 + uint16` gave uint16, where NumPy
gives int32 for both; the second was silently *wrong* for a negative int8. The
`ndarray.h` note already identified the first as upstream precedent rather than
NumPy behaviour — the reasoning had landed, the code had not. Two halves, and
only one of them fails loudly: `ndarray_binary_op()` must also route a pair
whose *upcast* is int32 even when neither operand is, or it falls into a dtype
chain whose trailing branch assumes float.

While there: `ndarray_binary_op()`'s empty-array case kept its own hand-written
copy of the promotion table, which is how an empty result could come back a
different dtype from a non-empty one. It now calls `ndarray_upcast_dtype()`
like everything else, and that function is compiled unconditionally (its guard
was `NDARRAY_BINARY_USES_FUN_POINTER | ULAB_NUMPY_HAS_WHERE`, so turning
`np.where` off would have failed the link). `ndarray_upcast_dtype()` also grew
a complex rule, which it needed once it was typing empty results.

### An upstream bug fixed along the way

`code/numpy/transform.c`, `np.delete()`: the loop that fills `index_array`
advances the pointer as it writes, and upstream rewinds it — but only *after*
`HEAPSORT1` has already sorted `index_len` elements starting from the end of the
allocation. That is a heap overrun on every `np.delete()` call with more than one
index, for **every dtype**, and it takes the process down at some unrelated
allocation later. The rewind now happens before the sort. Not an int32 issue;
found because the dir(numpy) sweep is the first thing here to call `delete` with
an index array.

### How it was verified, and how to re-verify

Every dtype chain in ulab ends in an unconditional float branch, so a function
that has not been taught about int32 does not raise — it reinterprets the bytes
as doubles. That is invisible to inspection, so the check is behavioural:
`testing/UlabInt32Test.py` pins the contract by sweeping *every* callable in
`dir(numpy)` and comparing int32 against an oracle array — 190 calls over four
passes. That sweep is how `sort`, `argsort`, `median` and `nonzero` were found
in 2026-08, and how the `np.delete` overrun above was found in 2026-08-28.
**Re-run it after any ulab update**; it is the only thing that will notice.

Three things about the sweep that are not obvious, and that anyone extending it
will otherwise get wrong:

* **It needs two oracles.** float64 for the elementwise maths, but **int16** for
  the two-argument and 2-D passes — because `np.bitwise_and`, `np.take` and
  friends are *supposed* to reject a float array. Compared against float64 they
  report correct behaviour as a failure; compared against int16 they ask the
  sharper question, which is whether int32 is as well supported as the narrow
  dtype it exists to replace.
* **It carries a canary.** The last two checks drive the same comparator with a
  pair that must differ (int16 wrapping 40000). A sweep that reports nothing is
  worthless unless it is known to be capable of reporting something, and a
  broken comparator otherwise looks exactly like a clean run.
* **Constructors are skipped deliberately.** `zeros`/`ones`/`eye`/`full`/
  `arange`/`linspace` read their arguments as a *shape*; handed an array of
  values they try to allocate that many elements and take the process down
  before anything is reported. They also test nothing about int32 data handling.

---

## 2026-08-25 — ndarray payloads are allocated pointer-free (atomic)

### What

One line in `code/ndarray.c`, in `ndarray_new_ndarray()`:

```c
array = m_new0(byte, len);        // was
array = gc_alloc_atomic(len);     // is
```

with the `m_malloc_fail(len)` that `m_new0` used to do internally, and a new
`#include "femm_gc.h"`.

`gc_alloc_atomic()` is `GC_MALLOC_ATOMIC` plus a `memset` (see
`micropython/femm_gc.c`). Atomic means the collector never scans the block for
pointers. Under the fallback collector (`-DFEMM_GC_BDWGC=OFF`) the same name
resolves to an ordinary allocation in `femm_port_hooks.c`, so this file
compiles and behaves either way.

### Why

An ndarray payload is bulk numeric data. It never contains a pointer, and the
old allocation left the collector scanning every byte of it. Two consequences,
both measured (`docs/bdwgc-handoff-plan.md` §0):

* **Scan cost.** `gc.collect()` with a 48 MB float64 array live took 28 ms; not
  scanning it takes ~0. At 240 MB the difference is the whole collection.
* **False retention.** 500 int32 pairs whose bit patterns happened to spell
  heap addresses pinned ~520 KB of dead objects. Numeric data that a
  conservative collector reads as pointers is not a hypothetical: an int32 pair
  is exactly 64 bits, and mesh index arrays are full of small integers.

### The re-verification rule, after any ulab update

**Grep that `ndarray_new_ndarray()` is still the only payload allocation site.**
It is the funnel today — `ndarray_new_dense_ndarray`, `_linear_array`,
`copy_view`, `frombuffer` and all of `numpy/*.c` reach it — but an upstream
change that adds a second `m_new(byte, ...)` for payloads would silently put
those arrays back under the scanner, and nothing would fail. The remaining
`m_new` calls in `linalg.c`, `poly.c` and `optimize.c` are small scratch
buffers and are deliberately left alone.

`ndarray_new_view()` and `frombuffer()` need no change: `origin` already points
into the payload, and the collector runs with interior pointers enabled, so any
pointer into a payload keeps it alive. `testing/GcTest.py` pins both cases —
a view outliving its base, and `frombuffer(offset=8)` outliving its source.

## 2026-09-01 — the `@` operator

`A @ B` raised "unsupported types for `__matmul__`". Nothing was missing from
MicroPython: its compiler already emits `MP_BINARY_OP_MAT_MULTIPLY` and
delivers it to the ndarray type's `binary_op` slot. Upstream ulab simply has no
case for it, so it fell out of the switch as `MP_OBJ_NULL`.

Routed to `transform_dot()`, the same code `np.dot` uses. That is exact rather
than approximate: numpy distinguishes `matmul` from `dot` only above two
dimensions, and `ULAB_MAX_DIMS` is 2 here. **Raising MAX_DIMS makes them
differ** — add that to the list in `docs/ulab-max-dims.md`.

Two things about it are not obvious, and both cost time:

* **The handler's POSITION.** It sits immediately after the operands become
  ndarrays and *before* `ndarray_can_broadcast()`, not in the switch below.
  Matmul shapes are deliberately not broadcastable — `(2,3) @ (3,4)` is the
  entire point — so a case in the switch would reject every non-trivial matrix
  product with "operands could not be broadcast together".
* **`numpy/transform.h` declared only the callable OBJECT**, never the
  function. Calling `transform_dot()` from `ndarray.c` therefore compiled with
  nothing worse than `-Wimplicit-function-declaration`, C assumed a return type
  of `int`, the `mp_obj_t` pointer was truncated to 32 bits, and every `@`
  segfaulted. The prototype is now in the header.

**Complex goes through a hook.** `ndarray_matmul_complex_hook` is a function
pointer in `ndarray.c`, NULL in a plain ulab build, set by
`libfemm/py_clinalg.cpp` to a wrapper over the clinalg kernel. It exists
because the `@` handler is C inside ulab and cannot reach the Python-level
numpy proxy where complex support lives — without it `A @ B` would raise
"not implemented for complex dtype" on arrays `np.dot(A, B)` handles, which is
a worse state than not having `@`. Coercion of a real operand is `x * (1+0j)`,
ulab's own multiply, exactly as the proxy's `_asc()` does it.

Known divergence, deliberately not chased: `a @= b` rebinds rather than writing
in place, so where numpy raises on an output shape that does not match the left
operand, this quietly rebinds. Every other observable is the same.

## 2026-11-26 — indexing, array methods, masks in concatenate (items 12–14)

Asked for so that ordinary numpy code runs as written (the symmetry-cell
converter, `pyfemmlib/fem2cells`, was the occasion). What upstream took as an
index: an int, a slice, a tuple of those, or a 1-D Boolean array on a 1-D
array. Everything else raised, and `a[[0, 2]]` and `a[:, None]` are among the
commonest lines in numpy code.

**Indexing (item 12).** All in one block of `ndarray.c`, `femm_*`, entered from
the top of `ndarray_get_slice()`:

* an integer array (any of ulab's integer dtypes) or a list of ints indexes
  the FIRST axis; negative indices count from the end; out of range is an
  IndexError naming the index and the axis length. A 2-D integer index array
  (a 3-D result for a 2-D array) is refused: `ULAB_MAX_DIMS` is 2;
* a list of bools is a mask; a 1-D mask on a 2-D array picks rows; a 2-D mask
  of the array's own shape picks elements, in order, into a 1-D array;
* `None` (numpy.newaxis) anywhere in the index adds a length-1 axis. Unlike the
  rest this is a VIEW, as in numpy, and its stride is chosen so a dense array
  stays dense. Past two dimensions it is refused;
* assignment through every one of them. The values broadcast against the
  indexed result (or the assignment is refused), a float into an integer
  array TRUNCATES and anything into a mask is "nonzero", both as numpy does.
  `femm_values_for()` was written when ulab's own conversion rounded a float
  into an integer dtype; since item 15 that conversion truncates too, and the
  function's remaining job is the Boolean target ("nonzero").

The 1-D mask on a 1-D array keeps upstream's code, with two fixes, both of
which upstream had wrong silently: the assignment compared nothing and walked
the mask for the length of the ARRAY (a shorter mask was read past its end),
and with a value count other than 1 or the number of trues it used the first
value for all of them. Both now raise as numpy does. The read path's length
error is now IndexError (numpy's), not ValueError.

**Methods (item 13).** `a.max(...)` is `numpy.max(a, ...)` where `numpy` is
whatever `sys.modules['numpy']` holds: femm-qt's proxy, where complex support
for `sum`, `mean`, `max` and the rest lives. With no proxy (a plain ulab
build) the name is looked up in ulab's own numpy module. So a method and its
function cannot disagree. Also `a.astype(dtype)`, which is `numpy.array(a,
dtype)`, and `a.ravel()`, which is `a.flatten()`. `conj`, `astype` and `ravel`
needed new qstrs, hence a regeneration.

**Empty arrays.** ulab gives an empty 1-D array NO dimensions (it prints as
shape `(0,)`), so an empty mask on an empty array matched none of the cases
above. An empty array now takes only an empty index and gives itself back,
and an empty index of any dtype on a full array is an empty integer index, as
numpy treats it.

**Truncation (item 15).** `ndarray_copy_view_convert_type()` rounded a float
into an integer dtype; numpy truncates. Every conversion goes through it --
`np.array(x, dtype=...)`, `astype`, slice assignment -- so the one change
fixes them all. The 1-D Boolean assignment was already right (a C cast).
A float outside int32's range, or nan, gives INT32_MIN, as numpy does on x86;
the C cast it replaced is undefined there and saturates on ARM (found with
the sanitizers, 4 Dec 2026). The same run found `femm_call` (item 13) passing
a NULL `pos` to `memcpy` when there are no positional arguments; guarded.

**concatenate (item 14).** A Boolean array's dtype is `uint8` with a flag
beside it, and `create_concatenate()` built its result from the dtype alone.

**The proxy half** (`libfemm/py_init_script.cpp`, nothing in ulab): `unique`,
`searchsorted`, `logical_not/and/or/xor`; `round`/`around` rewritten (ulab's
`around` rounds half away from zero, returns float for integers, refuses
scalars, and takes `decimals` only by keyword -- the old proxy passed it
positionally, so `np.around(x, 2)` raised); `concatenate` promotes mixed dtypes
as numpy does, takes a list, `axis=None` and empty arrays, and ends in ulab's
for the joining.

**Verified** by `testing/NumpyAdditionsTest.py`: 166 cases evaluated by CPython
numpy and by the engine and compared exactly (dtype, shape, every value), plus
4 the engine must refuse. Known differences it records rather than hides:
ulab's `abs` of a complex ARRAY is `sqrt(re*re + im*im)` where numpy uses
`hypot` (last bit), and a mask promotes as `uint8` (bool + int8 is int16 here,
int8 in numpy). Re-run it after any ulab update, with `UlabInt32Test`,
`GcTest`, `FftTest` and `NumpyProxyTest`.

## 2026-11-26 — complex arrays on femm's arithmetic (item 16)

femm's `CComplex` (`common/complex.cpp`, `common/complex_cmath.cpp`) is the one
implementation of complex arithmetic: its quotient (Smith's method), powers,
`abs` (hypot), `exp` and `sqrt` follow CPython's, as its elementary functions
already did. MicroPython's complex type uses it (patch 12), and so do ulab's
complex arrays, in place of ulab's own formulas:

| operation | ulab's own | now |
|---|---|---|
| `abs` | `sqrt(re*re + im*im)`: overflow past 1.3e154, underflow below 1e-154, last bit off | `femm_cabs` (hypot) |
| complex / complex | divided by `c*c + d*d`: the same overflow and underflow | `femm_cquot` |
| real / complex | `a / (c*c + d*d)` times the conjugate: the same | `femm_cquot(a, 0, c, d)` |
| `exp` | `e^x cos y`: `exp(inf)` is `inf * sin(0)` = nan; overflows early past 709 | `femm_cexp` |
| `sqrt` (with `dtype=complex`, or a complex scalar) | polar, `sqrt|z| cis(arg/2)`: `sqrt(-4)` is `1.2e-16+2j` | `femm_csqrt` |

complex / real stays component by component (ulab's own, and `CComplex /
double`'s): Smith's method handed `(x, 0)` would lose the sign of a zero.

The prototypes are in `femm_complex.h` rather than on an include path into
femm's `common/`, where femm's `complex.h` would hide the system's
`<complex.h>`. The definitions are in `common/complex_c.cpp` (femm_common), which
`micropython_embed` links.

The other complex array functions (log, sin ... atanh, log10, log2) are not
ulab's at all: the numpy proxy applies femm's scalar functions to every
element, which since this change happens in C (`_cmap`, `libfemm/py_clinalg.cpp`)
rather than in a Python loop -- the same values, 2.5 times faster (np.sin of
300,000 values: 14.7 ms against 35.9 ms; the complex sin itself is most of the
cost).
Its copy is a copy, not `x * (1+0j)`: that product turns `0-0j` into `0+0j`, and
the sign of a zero picks the side of a branch cut.

Verified by `testing/ComplexFunctionsTest.py`: quotients scalar and array (complex
and real numerators), `abs` scalar and array, integral and complex powers, and
every complex array function, against CPython over a grid from 1e-300 to 1e300
with signed zeros -- 120,937 values.

## 2026-11-26 -- `%` and `//` (item 17)

Found when fem2cells gave a different refusal message in the engine than in
CPython: `angle % (2 * pi)` of a negative angle. Upstream's modulo loops use
C's `%` for integers and `fmod` for floats, and both take the sign of the
DIVIDEND, where numpy and Python take the divisor's: `np.array([-1.0]) % 3.0`
was -1.0, numpy gives 2.0. Its `//` floors, so `(x // y) * y + x % y` was
not `x` for a negative `x`. Any script doing angle arithmetic on arrays with
`%` got wrong answers for negative angles, silently.

Worse, C's `%` and `/` with a zero integer divisor are undefined, and on
x86 they raise the CPU's divide exception: an int16 array `%` (or `//`) an
array holding a 0 killed the whole program, GUI included, with no message
(exit 0xC0000094). numpy gives 0 (with a warning).

`femm_binary_floormod()` replaces upstream's `ndarray_binary_modulo()` and
`ndarray_binary_floor_divide()` in the dispatch (they are left in the file,
unused, so a re-vendor diff stays small), and `femm_inplace_modulo()` replaces
`ndarray_inplace_modulo()`. Floats follow numpy's `npy_divmod` step for step
(the sign correction, a zero result signed like the divisor, floor division
rounded as numpy rounds it, nan and inf for a zero divisor); integers are
computed in 64 bits with floor semantics and 0 for a zero divisor. The result
dtype is `ndarray_upcast_dtype()`'s, which for these pairs is upstream's table
and numpy's. int32 is untouched: its kernel already had these definitions.
Elementwise through the broadcast strides, one generic loop for any number of
dimensions.

Still missing, found at the same time and left for the planned numpy sweep: a
scalar on the LEFT of `%`, `//` or a comparison (`3.0 < x`, `10 % x`) raises
TypeError; `np.mod`, `np.remainder` and `np.fmod` do not exist.

## 2026-11-26 -- float to complex conversion (item 18)

`ndarray_copy_view_convert_type()` (ndarray.c) sent every float source with
a non-float target down its float-to-integer branch, complex included, so
`np.array(x, dtype=complex)` of a float array truncated each element to an
integer: 1.5 became 1+0j, 0.25 became 0j. Silent, and the conversion every
mixed real/complex operation needs (found when linalg.solve of a complex
matrix and a real right-hand side, converted this way, gave a wrong answer).
A float to complex conversion now keeps the value; float to integer still
truncates (item 15).

## 2026-11-26 -- the numpy gap sweep, step 1: crashes and silently wrong results (items 19-35)

Found by a generated differential test (5,493 calls numpy accepts, from
templates over numpy's public names, operators, indexing and assignment; the
engine against CPython's numpy 2.4.4), and by an operator x dtype matrix (16
operators over every pair of ulab's dtypes and Python scalars). Before: 27
calls killed the program and 91 returned wrong values silently. Each item
below was a real failing call first; each is marked `FEMM-MODIFICATIONS.md
item NN` in the code.

- **19 -- `a == a` and `a != a` are element-wise** (`ulab.c`): the ndarray type
  declares `MP_TYPE_FLAG_EQ_NOT_REFLEXIVE`. Without it MicroPython answered an
  object compared with itself with one bool before ulab was asked: `a != a`,
  numpy's idiom for finding nans, was `False`. MicroPython patch 13 keeps
  `a in [a]`, `list.index` and dict lookup working, by identity first, as
  CPython does.
- **20 -- integer true division** (`ndarray_operators.c`, `ndarray.c`): an
  integer operand is read as a float before the division. The chains divided
  in the operands' own types and stored the quotient as float: int16
  `[-1] / 3` was `0.0`, and a zero integer divisor raised the CPU's divide
  exception (the program died, exit 0xC0000094 -- the twin of item 17's `%`).
  A pair that only promotes to int32 (`uint16 / int16`) no longer goes to the
  int32 kernel, which has no division and raised "unsupported types".
- **21 -- `np.take` with a scalar index** (`numpy/create.c`): refused with a
  TypeError instead of an access violation (the length of a scalar was NULL,
  converted to an int). The proxy (`libfemm/py_init_script.cpp`) serves a
  scalar as numpy does: an element without an axis, else that row or column.
- **22 -- `np.polyval`'s coefficient count** (`numpy/poly.c`) is a size_t. As a
  uint8_t, no coefficients made the loop run 255 times past the buffer (an
  access violation), and more than 255 were evaluated with the count cut to its
  low byte -- and the fill loop's index wrapped and overwrote the first ones.
  No coefficients evaluate to 0, as numpy.
- **23 -- `np.compress` of an empty array** (`numpy/transform.c`) returns the
  empty result. The do-while loops ran once regardless and tested the
  iterator's stop marker for truth: an access violation.
- **24 -- `ndarray_is_dense()` checks every stride** (`ndarray.c`), as numpy's
  C-contiguity test does (a dimension of length 1 has no stride that matters).
  Upstream compared only the outermost, so `F2[:, ::-1]` -- outer stride a
  whole row, inner stride negative -- passed for dense, and every caller that
  then read it contiguously from its start pointer read past the end of the
  data: `F2[:, ::-1].reshape((12,))` gave `[0.5, 4.0, 0.0, ..., 0.0]`. Thirteen
  callers, in ulab and in libfemm's linear algebra; a stricter test can only
  make them copy more.
- **25 -- signed sort** (`numpy/numerical.c`): int8 and int16 sort and argsort as
  signed. Upstream sorted them as uint8_t/uint16_t, so the negative values came
  last (`np.sort(int16 [3, -1, 0, 7])` was `[0, 3, 7, -1]`), and median, which
  sorts first, was wrong with them (`5.0` for `1.5`).
- **26 -- `keepdims=True`** (`ulab_tools.c`, `ulab_tools_restore_dims`): the
  result keeps the input's number of dimensions and has its OWN item size's
  strides. Upstream took the input's: a float std of an int16 array was read 2
  bytes apart where it was written 8 apart (`[3.56, -5e-298, 5e-247, ...]`),
  an int16 argmax of a float array 8 apart where written 2; and `ndim += 1`
  made a 1-D input's result 2-D, shape (0, 1).
- **27 -- sum, mean and std of an empty array** (`numpy/numerical.c`): 0, nan,
  nan, as numpy. The loops ran once regardless: the mean of nothing was one
  value read from an empty buffer (0.0).
- **28 -- `np.all`/`np.any` of a list or tuple** (`numpy/numerical.c`): the list
  branch read upstream's `anytype` (true for ALL, sic) the other way round:
  `np.all([True, False, True])` was True, `np.any([0, 0, 1])` False. A list
  or tuple is now the array it makes, as numpy takes it, so `np.all((F1, P1))`
  is over every element and `axis=` applies.
- **29 -- `np.size` of a list** (`numpy/transform.c`) is the element count of the
  array it makes: `np.size([[1, 2], [3, 4]])` was 2 (its len()); axis= applies.
- **30 -- integer sums along an axis** (`numpy/numerical.h`, `RUN_SUM1`)
  accumulate in 64 bits and return int32 (numpy accumulates integers in int64;
  ulab has none). They accumulated in the input's type: a uint8 column 1, 2,
  0, 255 summed to 2. A sum beyond int32 wraps where numpy's would not.
- **31 -- `np.clip`** (`numpy/compare.c`) in numpy's order,
  minimum(maximum(x, lo), hi): with lo > hi the result is hi. Upstream applied
  the lower bound last (`np.clip(1, 9, 2)` was 9; numpy 2).
- **32 -- operand types in the kernel chains** (`ndarray_operators.c`): five
  loops read an int16 operand as uint16 (or the reverse), found by a scan of
  all 206 BINARY/EQUALITY/POWER loops against the dtype branch they sit in:
  int16 - float (`-1 - (-2.0)` was 65537), int16 > float and >= float (`-1 >
  2.5` was True; `<` and `<=` swap into these), int16 ** float, and int8 %
  uint16 in the unused upstream modulo kernel.
- **33 -- `**` and the orderings with a complex operand**
  (`ndarray_operators.c` `femm_binary_complex`, dispatched in `ndarray.c`):
  upstream had neither -- a real array ** a complex one came back all zeros and
  real < complex all False, silently, and complex ** anything raised. `**` is
  femm's complex power (CComplex's cpow, CPython's); the orderings are numpy's,
  lexicographic. `%` and `//` of a complex operand are refused, as numpy
  refuses them (upstream returned zeros).
- **34 -- `np.median` along an axis** (`numpy/numerical.c`): the reduced shape
  was freed (m_del) before the loops that read it, so a reused block's contents
  decided the count: the first element was computed and the rest left 0.0.
- **35 -- `bool()` of an array and `x in a`** (`ndarray.c`): numpy's rules. ulab
  had no case for either, so MicroPython fell back to len() != 0 -- every
  non-empty array was True, `bool(np.array([False]))` included, and `x in a`
  walked the rows and was True for any non-empty one. One element gives its own
  truth; none, or more than one, numpy 2's ValueError ("ambiguous"); `x in a`
  is `(a == x).any()`.

Left for later, with reasons: integer `**` returns float (numpy keeps the
integer dtype and wraps on overflow: 7**7 in uint8 is 247 there, 823543
here); Boolean arrays are uint8 in arithmetic (`B1 + B1` is 2, numpy True);
`0j ** -2` is inf+nanj (the maintainer's choice for a zero base, femm-wide).

## 2026-11-26 -- the numpy gap sweep, step 3a (items 36-38)

numpy's names ulab lacks are shims in femm-qt's numpy proxy
(`libfemm/py_init_script.cpp`), not here -- about 130 of them, installed only
where neither the proxy nor ulab has the name. Three things needed the C side:

- **36 -- more of numpy's array methods** (`ulab.c`, as item 13): `cumsum`,
  `cumprod`, `prod`, `var`, `clip`, `squeeze`, `swapaxes`, `repeat`, `take`,
  `nonzero`, `dot`, `trace`, `diagonal`, `argsort`, `searchsorted`,
  `compress`, `item` and `fill`, each the numpy function of its name (item and
  fill through the proxy's `_ndarray_item`/`_ndarray_fill`). New qstrs, so
  `micropython_embed` is regenerated. `ptp` is NOT a method: numpy 2 removed it.
- **37 -- an empty array has one dimension** (`ndarray.c`,
  `ndarray_new_linear_array`): numpy's shape (0,), ndim 1. Upstream gave it no
  dimensions and an uninitialised shape -- the same as the scalar left after
  indexing every dimension away -- so code reading `shape[MAX - ndim + i]`
  read past the shape array: `np.zeros(0)[::-1]` was an access violation, and
  `E1.ndim` was 0. Item 12's indexing tests `len == 0` for an empty array now,
  and an empty index of either kind selects nothing (`a[np.zeros(0) > 1]`).
- **38 -- `maximum` and `minimum` propagate a nan from either operand**
  (`numpy/compare.h`, COMPARE_LOOP), as numpy's do. `(l OP r) ? l : r` lost a
  nan on the left: `np.maximum([nan], 2.0)` was 2.0, `np.clip(nan, 0, 3)` 0.0.
  Silent, and under clip, corrcoef and every shim built on them.

## 2026-11-26 -- the numpy gap sweep, steps 3b and 3c (items 39-43)

The arguments numpy takes and ulab refused, and numpy's Boolean arithmetic
(the maintainer's decision). numpy's signatures over ulab's own functions --
positional arguments, lists and scalars, negative axes, numpy's defaults, a
complex array along an axis -- are proxy wrappers (`libfemm/py_init_script.cpp`),
as are `linalg.norm`'s `ord=`/`axis=`/`keepdims=`, `meshgrid` of any input,
`linspace`/`logspace` with array endpoints and `roll` by tuples. The C side:

- **39 -- every reflected operator but @** (`ndarray.c`): an ndarray on the right
  of `%`, `//`, `&`, `|`, `^`, `<<` or `>>` -- `10 % a`, `7 // a`, `1 & mask` --
  raised "unsupported types"; upstream took only + - * / ** reflected. With
  MicroPython patch 14 (reflected comparisons), `0.5 < a` works too. (`<<` and
  `>>` themselves are not implemented by ulab, so they still refuse.)
- **40 -- in-place + - * / ** with a complex operand** (`ndarray.c`): `z += 1j`,
  `z *= w`, refused upstream ("not implemented for complex dtype"). The plain
  operator's result is assigned into the left array's own storage, so a view is
  updated in place, as numpy's is; a real array with a complex right operand is
  refused, as numpy refuses it.
- **41 -- `a.sort(axis=-1)`** (`ulab.c`): the method is numpy's -- in place, a
  positional axis, the last axis by default -- served by the proxy's
  `_ndarray_sort` (np.sort with numpy's signature, then assigned back).
- **42 -- a 2-D array indexed by a pair with an index array in it** (`ndarray.c`,
  `femm_pair_index`): `a[:, [0, 2]]` (columns), `a[[0, 2], 1]`, `a[1, [0, 3]]`,
  a Boolean mask in either place, and two arrays paired element by element,
  `a[[0, 1], [1, 2]]`. Upstream's tuple path handed the list to the slice code,
  which refused it. Reads and assignments both, through item 12's
  `femm_gather_scatter`. A result with a zero-length axis of a 2-D array
  (`a[:, []]`, numpy's shape (3, 0)) has none here: ulab cannot hold one.
- **43 -- numpy's Boolean arithmetic** (`ndarray.c`, `numpy/numerical.c`): ulab
  computed with a Boolean array as uint8 -- `B + B` was 2 (numpy: True, a logical
  or), `B - 3` was 254 (numpy: an int), `B & B` lost its Boolean flag. Two
  Booleans: `+` and `|` are or, `*` and `&` are and, `^` is xor, all Boolean;
  `-` and unary `-` are refused, as numpy refuses them (`~` was already not). A
  Boolean array with a Python int is taken as int32 first. The max and min of a
  Boolean array are bools. (`np.array` of a list of bools is a Boolean array --
  the proxy's `array()`.)
- **44 -- an empty operand of every elementwise operator gives an empty
  array** (`ndarray.c`, the empty-array switch in `ndarray_binary_op`): upstream
  returned None for `&`, `|`, `^`, `%` and `//` (`np.logical_and(E1, E1)` and
  `E1 % E1` were None), and item 43's Boolean path then marked that None as an
  array and crashed. The Boolean path also checks that it holds an array.

## 2026-11-28 -- full() with a complex value (item 45)

- **45 -- `np.full(shape, value)` with no dtype takes complex from the value**
  (`numpy/create.c`, `create_full`): upstream always made a float array, then
  refused the complex value ("can't convert complex to float"), so
  `np.full(3, 1j)` raised where numpy gives a complex array. Any other value
  keeps float, as before: an int fill making int32 would change what
  `np.full(n, 0)` gives existing scripts. Dropped, it fails loudly (the
  TypeError again). `NumpyAdditionsTest.py` section 9.

The same day, in the proxy (`libfemm/py_init_script.cpp`, no ulab change):
copying a complex array (`np.array(z)`, and `_asc` before the linear algebra)
uses ulab's own exact conversion instead of `* (1 + 0j)`, which turned
`inf+infj` into `nan+nanj`; `np.array([z1, z2])` stacks complex arrays;
`np.sum`/`mean` take a list of complex arrays; and `np.where` selects with a
complex operand by a mask (ulab's refuses complex).

## 2026-11-28 -- complex arithmetic in arrays as CPython 3.14+ (item 46)

- **46 -- complex * complex and real / complex** (`numpy/carray/carray.c`,
  the complex/complex multiply; `numpy/carray/carray.h`,
  `BINARY_LOOP_COMPLEX_RIGHT_DIVIDE1`; prototypes in `femm_complex.h`):
  an array's elements now give what the same operation on CPython 3.14+'s
  scalars gives, as the engine's own scalars already did (MicroPython patches
  12 and 15). The product is CComplex's `cprod` (`femm_cprod`, CPython's
  `_Py_c_prod`: the formula, and C11 Annex G's recovery of infinities where it
  gives nan+nanj -- `(inf+infj) * 1.5j` was nan+nanj, CPython -inf+infj). A
  real divided by a complex is CComplex's new `rcquot` (`femm_rcquot`,
  CPython's `_Py_rc_quot`: the real used as it is, not as x+0j -- `-2.5 /
  1.5j` has real part -0.0), which is now also what `double / CComplex` is
  in femm's C++ (finite non-zero results unchanged to the bit; only zero
  signs and infinities). Every other mixed real/complex operation already
  matched CPython element by element. numpy itself differs here on purpose
  -- it promotes the real to x+0j (`-2.0 * (-inf+0j)` is inf+nanj in numpy,
  inf-0j in CPython) -- and the engine follows Python. Dropped, both fail
  silently, at special values only: `testing/MixedComplexTest.py` (every
  combination over a grid of signed zeros, infinities and nans, arrays and
  scalars, against CPython's scalar results).
- **47 -- a complex element's imaginary sign is its sign bit** (`ndarray.c`,
  `ndarray_print_element`): upstream wrote "+" when the imaginary part was
  >= 0, true of -0.0, and the repr that follows wrote its own "-":
  `np.array([complex(5, -0.0)])` printed `5.0+-0.0j`. Now `5.0-0.0j`; a nan
  keeps "+". Dropped, it fails silently (display only):
  `testing/ComplexTextTest.py`. With MicroPython patch 20 (a scalar's repr)
  and femm's print() display, the same day.

## 2026-11-28 -- two hangs, found by replaying numpy's own test suite (items 48, 49)

- **48 -- int32 floor division and modulo by -1** (`ndarray_operators.c`,
  `ndarray_int32_apply`): the most negative int32 divided by -1 overflows,
  and x86 traps on it exactly as on a zero divisor -- the engine froze (a
  script's `a // -1`). -1 is now handled before the C division: numpy's
  wrapped quotient (INT_MIN // -1 is INT_MIN) and a remainder of 0. The other
  floor/mod path computes in int64 and could not overflow. Dropped, the
  engine hangs: `NumpyAdditionsTest.py` section 15 ("int32 INT_MIN // -1").
- **49 -- max, min, argmax, argmin along an axis** (`numpy/numerical.h`,
  `RUN_ARGMIN1`; `numpy/numerical.c`, the result dtype): the loop counter
  and the best index were uint16_t and the index result int16. Along an axis
  longer than 65535 the counter wrapped and the loop never ended (the engine
  hung on `np.max(a, axis=1)`); past 32767 the index came out negative
  (39999 as -25537). Now a size_t counter, an int32 index and an int32
  result (numpy's int64 here). Dropped: silently wrong past 32767, a hang past
  65535 -- `NumpyAdditionsTest.py` section 15 ("argmax along a long axis").
  (argsort refuses an axis past 65535 by name -- loud, left as it was.)

## 2026-11-28 -- nan in min/max, integer cross product (items 50, 51)

- **50 -- a nan in max, min, argmax, argmin** (`numpy/numerical.h`,
  `RUN_ARGMIN1`; `numpy/numerical.c`, `numerical_argmin_argmax_iterable`):
  the first nan now wins, as numpy propagates it (min/max give nan,
  argmin/argmax the index of the first one). A nan compares false with
  everything, so the answer depended on where it stood: `min([1, nan, 0])`
  was 0, `min([nan, 1, 0])` nan. The loop still runs to the end of the axis
  (the callers step the pointer back by its whole length). Dropped, it fails
  silently: `NumpyAdditionsTest.py` section 15 ("nan in min/max").
- **51 -- cross of integer vectors** (`numpy/numerical.c`,
  `numerical_cross`): int32 was missing from the result's branches and fell
  through to the float one, so three doubles were written into an int32
  array -- `cross([0,1,2], [1,2,3])` read back as `[0, -1074790400, 0]`. An
  integer result is now computed in integers modulo 2^64 and wraps to its
  type as numpy's does; the promotion follows numpy (int8 or int16 with
  uint16, and anything integer with int32, give int32); two boolean vectors
  are refused, as numpy refuses them (they too were written as doubles into
  a bool array). Dropped, it fails silently: `NumpyAdditionsTest.py`
  section 15 ("cross of int32").

## 2026-11-28 -- integer and Boolean products keep their type (item 52)

- **52 -- dot and @ of integer or Boolean arrays** (`numpy/transform.c`,
  `transform_dot`): upstream always built a float result, so `np.dot` and the
  `@` operator (routed to `transform_dot` by item 10) turned two int16
  matrices into float64 and two Boolean ones into counts. numpy keeps the
  type: an integer product accumulates in the promoted integer type and
  wraps, and a Boolean one is an or of ands. Integers now accumulate modulo
  2^64 and wrap to numpy's promotion of the two types (int32 with any other
  integer is int32; a Boolean with an integer is that integer); two vectors
  give a scalar of that type. A float operand, or an int32 beside a float,
  keeps the float path. Dropped, the type changes silently (an integer
  product can no longer index): `NumpyAdditionsTest.py` section 15
  ("@ of int16", "dot of booleans").
  The proxy's `matmul` and `vdot` held a Python-level version of this for a
  day and no longer do -- the rule lives here only.
- Item 51's refusal of two Boolean vectors in `cross` tested
  `dtype == NDARRAY_BOOL`, which ulab never stores (a Boolean array is uint8
  with its `boolean` flag set); it tests the flag.

## 2026-11-28 -- a Boolean array copied to bool, or to uint8 (item 53)

- **53 -- `ndarray_copy_view_convert_type` and Boolean arrays**
  (`ndarray.c`): a Boolean array is stored as uint8 with its `boolean` flag
  set, and `NDARRAY_BOOL` is never a stored dtype. So `dtype=bool` never
  equalled the source's dtype; the copy went element by element through
  `ndarray_set_value('?')`, which writes nothing, and
  `array(mask, dtype=bool)` came back all False. `dtype=uint8` of a Boolean
  array matched the storage and came back still Boolean. Now a bool target
  is a truth test of every value (numpy's cast: nonzero is True), and a uint8
  target of a Boolean source is its 0s and 1s, numeric. Both this path and
  the general one return at once for an empty source: the iterator is
  do-while and would have converted one element of an empty array, writing
  past the new array's end. Found with the numpy proxy's `np.array(x)`, which
  now keeps x's own dtype (ulab's `array()` defaults to float, so every copy
  of an integer or Boolean array was float64). Dropped, it fails silently:
  `NumpyAdditionsTest.py` section 15 ("copy of a mask, dtype bool").

## 2026-11-29 -- arange of an impossible length (item 54)

- **54 -- `arange` length past SIZE_MAX** (`numpy/create.c`, `create_arange`):
  the length `ceil((stop - start) / step)` is refused while it is still a
  float, with numpy's "Maximum allowed size exceeded". It was cast straight
  to size_t, which C leaves undefined past SIZE_MAX; on x86 the length came
  out as garbage and `np.arange(2**64)` segfaulted the engine. Found by the
  full replay of numpy's test suite (29 Nov 2026), which runs every call in
  a chunk that survives an engine crash. Dropped, the engine crashes:
  `NumpyAdditionsTest.py` section 15 ("arange of 2**64").

## 2026-11-29 -- numpy's summation order: sum, mean, std (item 55)

- **55 -- sum, mean and std as numpy computes them** (`numpy/numerical.c`,
  `numerical_sum_mean_std_ndarray` with `femm_pairwise`, `femm_reduce_add`,
  `femm_sum_mean_std`, `femm_axis_reduce`): upstream took the mean by
  Welford's running update and the float sum as mean * n, so the sum of an
  identity matrix's nine values was 3.0000000000000004, and the
  whole-array integer sum was round(mean * n) -- wrong for a large int32
  sum. Now numpy's order, matched bit for bit against numpy 2.5's own
  results (C:/temp/sweep/pairwise_check.py, sumcheck.py): a float add
  reduced along the inner loop is numpy's pairwise_sum (eight accumulators
  over blocks of up to 128, halved at a multiple of 8 above that) started
  from the identity 0.0; along an outer loop, a running sum. An axis
  reduction is pairwise when the reduced axis has the smallest stride;
  axis=None is one pairwise run over the elements in logical order (memory
  order for a transposed view); flipped views keep logical order. mean is
  that sum / n; std the square root of the same-order sum of (x - mean)^2
  over max(n - ddof, 0) -- inf or nan when that is 0, as numpy's division
  gives (it returned 0). An integer whole-array sum is exact in 64 bits.
  Handles up to two dimensions (#error past that, ULAB_MAX_DIMS). Dropped,
  every sum rounds differently from numpy: `NumpyAdditionsTest.py`
  section 15 ("sum of eye(3)", "sum axis 0 (running)", "std axis 1", ...).

## 2026-11-29 -- numpy 2's integer scalars and integer power (item 56)

- **56 -- a Python int beside an integer array, and integer `**`**
  (`ndarray.c`, `ndarray_from_mp_obj` and the reflected-operator branch of
  `ndarray_binary_op`; `ndarray_operators.c`, `femm_int_kind`,
  `femm_power_type`, `femm_binary_int_power`). numpy 2's rule (NEP 50): a
  Python int takes the array's type, and one the type cannot hold is an
  OverflowError ("Python integer 200 out of bounds for int8"; the number is
  left out past a C int) -- `int8_array + 200` was promoted to int16. The
  reflected operators give the scalar the array's type as its hint too:
  `2 ** int8_array` was int16. `**` of two integer operands is an integer
  power by squaring in 64 bits, wrapped to numpy's result type (a Boolean
  with a Boolean is int8), with numpy's ValueError for a negative exponent;
  it was a float power. Found by the ufunc sweep (C:/temp/sweep/nprec/
  gen_ufunc.py, 29 Nov 2026). Dropped, `int8_array + 200` is int16 again and
  narrow powers are floats: `UlabInt32Test.py` (power and pow in WRAPS) and
  `NumpyAdditionsTest.py` section 16 ("int8 + an int it cannot hold",
  "int8 ** int wraps", "int ** int8 reflected", ...).

## 2026-11-29 -- the ufunc sweep: types, abs, ordering, rounding (item 57)

- **57 -- what the ufunc sweep found in ulab's operators and kernels**
  (29 Nov 2026; every elementwise numpy ufunc on each dtype, with edge
  values and Python scalars on either side, against numpy 2.5):
  - `ndarray.c`, `ndarray_unary_op`, `MP_UNARY_OP_ABS`: the float loop is
    for floats only, and is `fabs`. It was a bare `else`, so a uint8, uint16
    or Boolean array -- "nothing to do", as its comment says -- had its
    bytes read and negated as doubles, `len` of them, past the end of its
    buffer: `abs()` of a uint8 array holding 128 gave 0. And `abs(-0.0)`
    was -0.0.
  - `ndarray.c`, `ndarray_binary_op` (item 43's Boolean block): a Boolean
    array with an int8 array is int8, as numpy (ulab's uint8 with int8 is
    int16); Boolean `//` and `%` are int8 (they were uint8).
  - `ndarray.c`, `ndarray_binary_op`: a comparison or true division of an
    integer array with a Python int its type cannot hold is no
    OverflowError (item 56 is for the operators whose result has the
    array's type): both are taken as floats, so `uint8_array > -1` is all
    True, as numpy.
  - `ndarray_operators.c`, `femm_binary_complex`: a nan in any part makes a
    complex ordering False, as numpy (and the comment there) say;
    `0 > (-1 + nan j)` was True, decided by the real parts.
  - `numpy/vector.c`: `sqrt` through `femm_sqrt_`, which the compiler makes
    the sqrtsd instruction. Passed as a function pointer, sqrt was the
    MinGW library's, which rounds twice: `sqrt(0.9999999999999999)` was
    1.0. `degrees` and `radians` multiply once, by 180/pi and pi/180, as
    numpy; `x * 180 / pi` rounded twice.
  Dropped, each fails its case in `NumpyAdditionsTest.py` section 16 ("abs
  of uint8 holding 128", "Boolean + int8 is int8", "uint8 > -1 compares",
  "complex ordering with a nan", "sqrt rounded once", "degrees in one
  multiplication", ...).
