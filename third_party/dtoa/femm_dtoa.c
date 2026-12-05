// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// femm_dtoa.c -- the state CPython's dtoa.c keeps in its interpreter, and the
// three entry points of femm_dtoa.h. dtoa.c itself is unmodified; it finds
// this state through shim/pycore_pystate.h. See FEMM-VENDORED.md.
#include "Python.h"
#include "pycore_dtoa.h"
#include "pycore_pystate.h"
#include "femm_dtoa.h"

PyInterpreterState femm_dtoa_interp;

// CPython sets up the state when the interpreter starts (_dtoa_state_INIT,
// then _PyDtoa_Init, which computes the cached powers of 5 the conversions
// multiply by). Here: before the first conversion.
static int femm_dtoa_ready;

static void femm_dtoa_init(void) {
    if (!femm_dtoa_ready) {
        femm_dtoa_interp.dtoa.preallocated_next = femm_dtoa_interp.dtoa.preallocated;
        PyStatus st = _PyDtoa_Init(&femm_dtoa_interp);
        if (st.failed) {
            abort();        // out of memory computing a few small numbers
        }
        femm_dtoa_ready = 1;
    }
}

double femm_dtoa_strtod(const char *s, char **end) {
    femm_dtoa_init();
    return _Py_dg_strtod(s, end);
}

char *femm_dtoa_dtoa(double d, int mode, int ndigits, int *decpt, int *sign, char **end) {
    femm_dtoa_init();
    return _Py_dg_dtoa(d, mode, ndigits, decpt, sign, end);
}

void femm_dtoa_free(char *s) {
    _Py_dg_freedtoa(s);
}
