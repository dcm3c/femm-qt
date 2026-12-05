# openlibm, as vendored into femm-qt

The double-precision trigonometric functions of openlibm, the Julia project's
standalone libm built from FreeBSD's msun (itself FDLIBM): `sin`, `cos`, `tan`
and `sincos`, their polynomial kernels, and the argument reduction --
`e_rem_pio2.c` (Cody-Waite for moderate arguments) and `k_rem_pio2.c` (Payne-
Hanek, against 1200 bits of 2/pi, for large ones) -- with the headers they
include; and `acosh` (`e_acosh.c`), added 29 Nov 2026. (`pow` is musl's:
third_party/musl/FEMM-VENDORED.md. openlibm's `e_pow.c` was tried that day and
misrounds too often -- see there.) CMake compiles them as the object library `femm_openlibm` and links
the objects into every executable (top-level `CMakeLists.txt`, option
`FEMM_OPENLIBM`, ON by default), so they are the `sin`, `cos`, `tan`,
`sincos` and `acosh` of the whole program on every platform: solvers,
mesher, GUI and scripts.

Why: mingw-w64 (runtime v11, msvcrt target, as in Qt's MinGW kit) computes
`sin` and `cos` with x87 `fsin`/`fcos`, which reduce against a 66-bit pi, so a
script's `math.cos(1e22)` was -0.887 (true 0.523) and `cos(pi/2)` wrong in the
5th digit (6.12303e-17 for 6.12323e-17). Its `acosh` loses 4e-9 relative
just above 1 -- found by the ufunc sweep, 29 Nov 2026. On Linux and macOS the system libm is
correct but rounds its own way; with openlibm, and with `-ffp-contract=off` on
these files (no fused multiply-adds: ARM rounds as x86), these functions
give the same bits for the same input on every platform -- `acosh` apart from
the `log` and `log1p` it calls, which are still the platform's, as is
everything else in the math library.

## Version

| | |
|---|---|
| From | JuliaMath/openlibm, tag `v0.8.8` (released 2 Sep 2026) |
| URL | https://github.com/JuliaMath/openlibm/tree/v0.8.8 |
| Fetched | 26 Nov 2026, `https://codeload.github.com/JuliaMath/openlibm/tar.gz/refs/tags/v0.8.8` (sha256 `721bab18ff37160fd9e903eb211ff26fdee38c3d0041d556b07d76089c435d17`) |

## Nothing here is modified

Every file is byte-identical to the tarball's, at its path there. Only the
ten sources above and what they include were copied, plus every
`*_fpmath.h` (`fpmath.h` picks one by architecture).

The one file that is not openlibm's is `femm_sincos_stret.c`, FEMM's own
(MIT): on macOS only, it gives Apple clang's merged sin-and-cos call
(`__sincos_stret`) to openlibm's `sincos`, so those call sites do not fall
through to Apple's libm. Found on the first macOS pass (27 Nov 2026): before
it, every binary imported `__sincos_stret` from libSystem -- 20 call sites in
fkn, 142 in femm_headless (complex exp/cosh/sinh/tanh/pow, the file readers,
the air-gap ring, xsf). It is not in the table below.

## Licences

`LICENSE.md` is openlibm's, shipped as `LICENSE-openlibm.txt`. It covers more
than is here; what applies to these files, as their own headers state:

* the ten `.c` files, `math_private.h`, `math_private_openbsd.h` and
  `include/openlibm_math.h`: Sun's FDLIBM notice ("Copyright (C) 1993 by Sun
  Microsystems, Inc. ... Permission to use, copy, modify, and distribute this
  software is freely granted, provided that this notice is preserved");
* `fpmath.h` and the `*_fpmath.h` headers: FreeBSD's 2-clause BSD licence
  (Mike Barcroft, David Schultz);
* `include/openlibm_complex.h`: ISC (Martynas Venckus, OpenBSD);
* `cdefs-compat.h`, `types-compat.h`, `include/openlibm_defs.h`: openlibm's
  own (MIT, the Julia project).

`LICENSE.md`'s LGPL paragraph is about openlibm's test programs, which are not
here.

## sha256 of each file as fetched

| file | sha256 |
|---|---|
| `LICENSE.md` | `b1843fbf5b03f519a5f0a44fce751bdd1022ae7148614923f9d6293e17a18b17` |
| `include/openlibm_complex.h` | `fe9cd6b24c166532b4c5a13cf98f3dbab66c3f93f6c68e4cc0dae09795cc19cd` |
| `include/openlibm_defs.h` | `3967372af64f76527304d752755b4ccaa2c23f8797e92413899111553df26931` |
| `include/openlibm_math.h` | `0330f443aadc9016e6722912f83f1512fea7da9e533d09e8ea890c94879b964f` |
| `src/aarch64_fpmath.h` | `1f38b5ed74fb2b64bf217856c7bae8be3ac4c7c8ff8e2bbc488dff41326b432c` |
| `src/amd64_fpmath.h` | `7b03076c9b5e0701bb7d040ed498e4c2ffc499d98bdc6fb2eb13610369d9a168` |
| `src/cdefs-compat.h` | `0735fe65ceaee64ac4eb45576682b7d64b410838ae33253b9b7c775f55ccbc93` |
| `src/e_acosh.c` | `c2148cbb765d5c63cdddb94cbc466f31c422ecf43db7583119d906c617d71370` |
| `src/e_rem_pio2.c` | `70218a9f96dde3f3045521600330d9c46040212c617a1bfd539cc1e766e6660b` |
| `src/fpmath.h` | `49bce4b53605cf4886fa6d4abe7e5b18cb5d61a235d9a0f203d131cc770c731b` |
| `src/i386_fpmath.h` | `06add276f04f8b1fbc37ff0a6965d792a5f7c4457d68885da1852e0441390155` |
| `src/k_cos.c` | `3d7fce5fa51a8469bf69ff3757109986872f889b73efecd2a9787f0584797cb3` |
| `src/k_rem_pio2.c` | `ade789bf2edce95bcbe7582caf9978c4b0759891c1f5e4fca9278bd4715de2a8` |
| `src/k_sin.c` | `1c9ab096c98e3f589aeb7a14619fb82e4b63e82f6ee9be8349af8c96de2a3e7a` |
| `src/k_tan.c` | `064042ee5d51dd4aa7ecfb21ea20e941565a21475d156a80ecacb1db0aa3771a` |
| `src/loongarch64_fpmath.h` | `a44eef40878ae07028ffd9d9ce42517dbeb6e640e83042f3df78c9cc39479f21` |
| `src/math_private.h` | `7be165cf6b3e18967db4fba46fff1f59e5164fb93947b08b4ebc6407d5125445` |
| `src/math_private_openbsd.h` | `c27fb884f372de93426727e6674f592bf29c21b2c72463a6ce4bc47f57c7ba2c` |
| `src/mips_fpmath.h` | `04719bf260823adf48dafeee2bb97bc4982b5cacc7da5b2352268064a2e633c0` |
| `src/powerpc_fpmath.h` | `07e6d13e54257f1e37a733e9978eaee65257fe056c51310a636c658fb8a32336` |
| `src/riscv_fpmath.h` | `ee4a33017f7b60e41ae3e96cf2efb01e8443df39b58a076e353dbf14977123f7` |
| `src/s390_fpmath.h` | `d5eed9f7ad4a09ea787ac1da27f082f9c283c735e423eb7237a7297a8b080d0b` |
| `src/s_cos.c` | `e3e86b502f3629cd6cb14f83585266b43e2595646ad62fbbbebd0a349c34458c` |
| `src/s_sin.c` | `c6a867fea444a062615ea521c6f307531baf35d03b039615cb7fcdaf3775e6ee` |
| `src/s_sincos.c` | `3a872d76c10007b8b2646a18a282fc7c9af3e634a1bb23866c7152827d44de7d` |
| `src/s_tan.c` | `e2f7ff6a0ae13c287d53b401d1c395936701f28ea8a368cd1e8ab65103414ee7` |
| `src/types-compat.h` | `9160de0e95c492f7ae07a2f5b3f3a32b199b21e40aee2ccf3e4900af7f9c116c` |
