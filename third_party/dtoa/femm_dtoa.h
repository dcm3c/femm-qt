// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// femm_dtoa.h -- CPython's float <-> text conversions (David Gay's dtoa.c, as
// CPython carries it; third_party/dtoa/FEMM-VENDORED.md), for the scripting
// engine's float repr and float() (MicroPython patch 19). These are what
// CPython's own repr and float() call, so the engine gives CPython's text and
// CPython's doubles, bit for bit, on every platform.
//
// Not thread-safe: the conversions share one cache. They are called only by
// the MicroPython interpreter, on the thread that runs scripts.
#ifndef FEMM_DTOA_H
#define FEMM_DTOA_H

#ifdef __cplusplus
extern "C" {
#endif

// text -> double: _Py_dg_strtod. The text is an unsigned decimal number --
// digits, an optional point, an optional exponent; no sign, no spaces, no
// underscores, no inf/nan. Correctly rounded, however many digits; out of
// range gives inf or 0, as CPython's float() does.
double femm_dtoa_strtod(const char *s, char **end);

// double -> digits: _Py_dg_dtoa. Mode 0 is the shortest digit string that
// reads back as d (CPython's repr); modes 2 and 3 give ndigits significant
// digits / digits after the point, correctly rounded. The digits (no point,
// no trailing zeros) are returned in a string freed with femm_dtoa_free;
// *decpt is where the point goes, *sign is 1 for a negative d. NULL if out
// of memory.
char *femm_dtoa_dtoa(double d, int mode, int ndigits, int *decpt, int *sign, char **end);
void femm_dtoa_free(char *s);

#ifdef __cplusplus
}
#endif

#endif
