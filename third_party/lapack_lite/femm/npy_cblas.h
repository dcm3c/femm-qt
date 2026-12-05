/* SPDX-License-Identifier: MIT
 * Copyright (C) 2026 David Meeker and contributors
 *
 * femm-qt's stand-in for numpy's npy_cblas.h: the two things lapack_lite's
 * f2c.h takes from it. (See ../FEMM-VENDORED.md.)
 *
 *   CBLAS_INT   the Fortran INTEGER: 32 bits, as numpy's default build has it
 *   BLAS_FUNC   the name every routine is given (lapack_lite_names.h maps
 *               zgeev_ to BLAS_FUNC(zgeev), and so on): femm_zgeev_. The
 *               prefix keeps them apart from any other BLAS or LAPACK that a
 *               platform library might bring into the same program.
 */
#ifndef FEMM_LAPACK_LITE_NPY_CBLAS_H
#define FEMM_LAPACK_LITE_NPY_CBLAS_H

#define CBLAS_INT int
#define BLAS_FUNC(name) femm_##name##_

#endif
