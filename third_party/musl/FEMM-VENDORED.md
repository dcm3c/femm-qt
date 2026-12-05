# musl's pow, as vendored into femm-qt

The double-precision `pow` of musl libc, which is Arm's optimized-routines
`pow` (Szabolcs Nagy, 2018; the same algorithm as glibc's since 2.28), with
the tables and error helpers it calls: `pow.c`, `pow_data.c`/`.h` (the log
table), `exp_data.c`/`.h` (the exp table) and `__math_oflow.c`,
`__math_uflow.c`, `__math_xflow.c`, `__math_invalid.c`. CMake compiles them as
the object library `femm_musl_pow` and links the objects into every executable
beside openlibm's (top-level `CMakeLists.txt`, option `FEMM_OPENLIBM`, ON by
default), so this is the `pow` of the whole program on every platform:
solvers, mesher, GUI and scripts (`x ** y`, `math.pow`, ulab's power).

Why: mingw-w64's `pow` (runtime v11, msvcrt target, as in Qt's MinGW kit) is
off by up to 152 ulp when the exponent is an integer (`0.1**100` gave
1.0000000000000108e-100, true 1.0000000000000056e-100; up to 10 ulp for
exponents of 20 or less). Found by the ufunc sweep, 29 Nov 2026. openlibm's
`pow` (FDLIBM's) was tried first and was worse in another way: it misrounded
1672 of 20000 random cases, up to 1.48 ulp, and at `11 ** (1/11)` gave the
neighbour of the right answer, so the root finders stopped short of the root
on Alefeld-Potra-Shi problem 12 (RootProblems failed 8 runs). musl's
misrounded 15 of the same 20000, never past 0.503 ulp, and is correctly
rounded at every point those runs stopped (C:/temp/sweep/olm_pow, checked
against mpmath at 200-300 bits).

Same bits on every platform: the files are compiled with `-ffp-contract=off`,
as openlibm's are, and FEMM's `femm/libm.h` undefines `__FP_FAST_FMA`, so
`pow.c` takes its exact-splitting path even where fma is one instruction
(arm64, so Apple silicon) rather than its two fma products.

## Version

| | |
|---|---|
| From | musl 1.2.5 (released 29 Feb 2024) |
| URL | https://musl.libc.org/releases/musl-1.2.5.tar.gz |
| Fetched | 29 Nov 2026, sha256 `a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4`; its signature (`.tar.gz.asc`) checked good against musl's key, fingerprint `8364 8929 0BB6 B70F 99FF DA05 56BC DB59 3020 450F` |

## What is musl's and what is FEMM's

Every file under `src/math/` and `COPYRIGHT` is byte-identical to the
tarball's, at its path there. The two headers under `femm/` are FEMM's own:

* `femm/libm.h` stands in for musl's `src/internal/libm.h`, which includes
  `<endian.h>` and musl's `fp_arch.h` and declares the whole of musl's libm --
  nothing the files here need, and not available on MinGW or macOS. It holds
  only the definitions they use, copied from musl's header, and undefines
  `__FP_FAST_FMA` (above).
* `femm/features.h` stands in for musl's `src/include/features.h`, for its
  `hidden` attribute; it includes the C library's own `<features.h>` first
  where there is one (glibc).

Both carry musl's notice for what they copy.

## Licence

`COPYRIGHT` is musl's, shipped as `LICENSE-musl.txt`: musl is MIT (Copyright
(c) 2005-2020 Rich Felker, et al.). The files here say, in their own
headers, "Copyright (c) 2018, Arm Limited. SPDX-License-Identifier: MIT"
(`pow.c`, `pow_data.c`/`.h`, `exp_data.c`/`.h`); the four `__math_*.c` have no
header of their own and fall under musl's.

## sha256 of each file as fetched

| file | sha256 |
|---|---|
| `COPYRIGHT` | `f9bc4423732350eb0b3f7ed7e91d530298476f8fec0c6c427a1c04ade22655af` |
| `src/math/__math_invalid.c` | `b56440ed59fa1e1aaaf6bf8b672c8bb71eaf844457906f7773da1d67d7ef013b` |
| `src/math/__math_oflow.c` | `74669de53bc4b250183cfa262a8a03ee8106f33a83e3aca6b217bafc7363b83c` |
| `src/math/__math_uflow.c` | `9a841197bbe9ade9bbd684f8bc65424a97c481d37dabb9fa1790bafe7959034a` |
| `src/math/__math_xflow.c` | `5feafe10347636884a071a5096f912d5ca4a0939844804ca09b88241405648ad` |
| `src/math/exp_data.c` | `c55dff64e369fe816cd8ce367064989bb119f85783599680d1a329031c660689` |
| `src/math/exp_data.h` | `df77fca837edd02b260dd09a2914202775909ae67a059218ae38cfab104e6d16` |
| `src/math/pow.c` | `b06f0a08d74fcff8cced7afa2c0e47e301e3e8a19c0de5becdec28cd7b014027` |
| `src/math/pow_data.c` | `2052ec913f9b4a2170a98a6fcbcd7694f5dec220036b00c36106a2b4b65a4c55` |
| `src/math/pow_data.h` | `5014345a7958adcf6ff835b5e96afa99dd5a98c40dfe968442288e002b8e01a3` |
