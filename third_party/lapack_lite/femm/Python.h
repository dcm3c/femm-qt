/* SPDX-License-Identifier: MIT
 * Copyright (C) 2026 David Meeker and contributors
 *
 * femm-qt's stand-in for Python.h. numpy's f2c.h and f2c.c include it, but
 * nothing in the LAPACK and BLAS routines uses it: only numpy's
 * python_xerbla.c does, which femm-qt replaces (femm_xerbla.c). Empty on
 * purpose. (See ../FEMM-VENDORED.md.)
 */
