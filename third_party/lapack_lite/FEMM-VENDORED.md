# lapack_lite, as vendored into femm-qt

numpy's `lapack_lite`: an f2c translation into C of the LAPACK and BLAS routines
`numpy.linalg` needs, which numpy builds when no system LAPACK is linked. femm-qt
uses its complex-double routines for the scripting layer's `numpy.linalg`
(`libfemm/dense_linalg.cpp`): `zgeev` (eig), `zgeqrf`/`zungqr` (qr), `zgesdd`
(svd, and from it pinv, cond and rank), `zgesv` (solve, inv), `zgetrf` (det) --
the routines numpy itself calls. The solvers do not link it.

It replaced, on 26 Nov 2026, femm's own dense kernels in `common/fullmatrix.cpp`
(an eigensolver ported from melihaltun/complexEigenPairSolver, Givens QR, a
Jacobi SVD), which `testing/ComplexLinalgTest.py` showed returning non-finite
eigenvectors for ordinary matrices (the identity among them), taking minutes for
a 30 x 30 Hermitian matrix, and failing at extreme scales through absolute
tolerances.

## Version

| | |
|---|---|
| From | numpy `v2.4.4`, `numpy/linalg/lapack_lite/` (and the repository's `LICENSE.txt`) |
| URL | https://github.com/numpy/numpy/tree/v2.4.4/numpy/linalg/lapack_lite |
| LAPACK | 3.2.2, as numpy's `README.rst` says: later LAPACK uses Fortran that f2c no longer translates |

sha256 of each file as fetched:

| file | sha256 |
|---|---|
| `f2c.c` | `30ff26031c4a563c9b3bff035b67dc803fd437ddff0ac8dc921fff40a912c3c9` |
| `f2c.h` | `230eb2f8c4f37f309045dec574d4cd83ee075e595c7ec46d3bf25657e11634d2` |
| `f2c_blas.c` | `8e86fc4768ff8ac863589cc53c6c48383985ea840c05f2a3249db7fb0be1333f` |
| `f2c_lapack.c` | `467c1d4ff22220f85cd0769ae7aeff2f2332645753ebe5817ad85fb9c5001132` |
| `f2c_config.c` | `738f73fa85e94bbcc2e6fcfc48d9fe138f6518fc35c4b0c811febec7104a4e9b` |
| `f2c_z_lapack.c` | `f14974a1276e6243bd781076a9043780b5484aa12933da777e24b41af5da7b8c` |
| `f2c_d_lapack.c` | `324cf7772bca516b2910cf60bb4ff969bf6f3405aff116f281f9276f856f7fd4` |
| `lapack_lite_names.h` | `35cd8ff06eb0ef076d904f4c905e99135434203aae7d81df738fe8d9d968fb15` |
| `LICENSE.txt` | `a14cc25e10d40a3aa705b7de2fb764a6535d8ee9b2db4e1724900585457dfd55` |
| `README.rst` | `d8d55779a0f4f9bef062ae0ee7292926d652d3f1314a0269274730ee2afae061` |

## Nothing here is modified

Every file above is byte-identical to numpy's. Added beside them, femm-qt's own
(MIT): `LICENSE-numpy.txt` (numpy's repository `LICENSE.txt`, which covers the
translation), this file, and `femm/`:

* `femm/Python.h`, `femm/numpy/npy_common.h` -- empty: `f2c.h` and `f2c.c`
  include them and use nothing from them;
* `femm/npy_cblas.h` -- `CBLAS_INT` (int, 32 bits) and `BLAS_FUNC(name)`, which
  names every routine `femm_<name>_` so that none can collide with another
  LAPACK in the program;
* `femm/femm_xerbla.c` -- LAPACK's invalid-argument handler, replacing numpy's
  `python_xerbla.c` (which raises through the Python C API): it records the
  message and returns.

`femm/` is first on the include path, so the vendored files find these in place
of numpy's. Compiled with warnings off: the code is machine-translated and is
not ours to tidy.

## What was kept, and what was dropped

Kept: the complex-double routines (`f2c_z_lapack.c`), the real-double ones they
call (`f2c_d_lapack.c`: 22 routines, the SVD's bidiagonal solver among them),
the BLAS (`f2c_blas.c`), the shared LAPACK and f2c support (`f2c_lapack.c`,
`f2c_config.c`, `f2c.c`, `f2c.h`), `lapack_lite_names.h`, `LICENSE.txt` and
`README.rst`.

Dropped: the single-precision files (`f2c_s_lapack.c`, `f2c_c_lapack.c`), which
nothing here calls; numpy's `python_xerbla.c` (replaced, above); the `.patch`
files and the regeneration scripts (`make_lite.py`, `clapack_scrub.py`,
`fortran.py`, `wrapped_routines`), which make these files from a LAPACK tree
and are not needed to build them.

## Size

About 1.1 MB of code in each program that links libfemm (317 routines;
femm_headless 9.6 MB, femm_gui 8.8 MB, on 26 Nov 2026), although step 1 calls
six. The linker takes whole object files, and `f2c_z_lapack.c` is one file.
Measured and decided against (26 Nov 2026):

* `-ffunction-sections -fdata-sections` with `-Wl,--gc-sections`: removes
  nothing for a PE executable with GNU ld 2.39 (MinGW) -- `zheevd`, `zpotrf`
  and `zgelsd` all survive.
* Link-time optimisation: shrinks a probe program's code by half, but it is a
  whole-program change (inlining across files can change floating-point
  results, as FMA contraction once changed the mesh on macOS) for a 12% size
  gain. Not worth it.
* Splitting the vendored files per routine would work, but they are not
  modified here.

## Re-vendoring

Fetch the same files at a newer numpy tag, compare checksums, copy them over,
update the table. Then `testing/ComplexLinalgTest.py`, `NumpyComplexTest.py`
and `NumpyProxyTest.py`, and the full suite.

## Licences

`LICENSE.txt` is LAPACK's (modified BSD; the University of Tennessee, the
University of California Berkeley, the University of Colorado Denver).
`LICENSE-numpy.txt` is numpy's (BSD 3-clause, NumPy Developers), for the
translation. Both are installed with the program as `LICENSE-LAPACK.txt` and
`LICENSE-numpy.txt`, and listed in `packaging/license.txt` and the About box.
