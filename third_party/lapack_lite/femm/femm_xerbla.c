/* SPDX-License-Identifier: MIT
 * Copyright (C) 2026 David Meeker and contributors
 *
 * XERBLA, LAPACK's handler for an invalid argument, for femm-qt. LAPACK's own
 * prints and stops the program; numpy's (python_xerbla.c) raises ValueError
 * through the Python C API. This one records the message and returns, and the
 * routine that called it then returns with INFO < 0, which the caller
 * (libfemm/dense_linalg.cpp) turns into an error. An invalid argument is a bug
 * in that caller, never something a script can provoke, so the message is
 * kept for the error text rather than shown.
 */
#include <stdio.h>
#include "npy_cblas.h"

char femm_xerbla_message[96];

CBLAS_INT BLAS_FUNC(xerbla)(char *srname, CBLAS_INT *info)
{
    int len = 0;
    while (len < 6 && srname[len] != '\0')
        len++;
    while (len && srname[len - 1] == ' ')
        len--;
    snprintf(femm_xerbla_message, sizeof femm_xerbla_message,
             "LAPACK %.*s: parameter %d had an illegal value", len, srname, (int)*info);
    return 0;
}
