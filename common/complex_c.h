// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// complex_c.h -- CComplex's arithmetic for C callers.
//
// The scripting layer's C code -- MicroPython's complex type (patch 12 in
// micropython/patches) and ulab's complex arrays (FEMM-MODIFICATIONS.md) --
// calls these rather than keeping formulas of its own, so that a quotient, a
// power, an exponential or a square root comes out the same, bit for bit, in
// the solvers, in a script's scalar arithmetic and in a numpy array. The
// definitions are CComplex's (complex.cpp, complex_cmath.cpp).

#ifndef FEMM_COMPLEX_C_H
#define FEMM_COMPLEX_C_H

#ifdef __cplusplus
extern "C" {
#endif

// (ar + i ai) / (br + i bi), Smith's method (CPython's quotient). A zero
// divisor gives C11 Annex G's infinities; callers that must raise check first.
void femm_cquot(double ar, double ai, double br, double bi, double *rr, double *ri);
// a / (br + i bi), a real dividend: CPython 3.14+'s _Py_rc_quot (the sign of a
// zero and the infinities as CPython; a zero divisor as femm_cquot)
void femm_rcquot(double a, double br, double bi, double *rr, double *ri);
// (ar + i ai) * (br + i bi), CPython 3.14+'s product: the formula, and C11
// Annex G's infinities where the formula gives nan+nanj
void femm_cprod(double ar, double ai, double br, double bi, double *rr, double *ri);
// (ar + i ai) ** (br + i bi), CPython's complex_pow (a zero base included)
void femm_cpow(double ar, double ai, double br, double bi, double *rr, double *ri);
void femm_cexp(double ar, double ai, double *rr, double *ri);
void femm_csqrt(double ar, double ai, double *rr, double *ri);
// |ar + i ai|: hypot
double femm_cabs(double ar, double ai);

#ifdef __cplusplus
}
#endif

#endif
