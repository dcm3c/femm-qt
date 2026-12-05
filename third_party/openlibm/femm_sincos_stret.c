/* SPDX-License-Identifier: MIT
 * Copyright (C) 2026 David Meeker and contributors
 *
 * __sincos_stret for macOS -- FEMM's own file, not openlibm's.
 *
 * When code computes both sin(x) and cos(x), Apple's clang merges the two
 * calls into one call to __sincos_stret, Apple's sin-and-cos-at-once. openlibm
 * does not provide it, so without this file those call sites (complex exp,
 * cosh, sinh, tanh and pow, the solvers' file readers, the air-gap ring, xsf)
 * still went to Apple's libm: correct, but not the bits Windows gets.
 *
 * openlibm's sincos gives the same bits as its sin and cos (checked on 2e7
 * arguments), so this simply forwards to it. Compiled into femm_openlibm with
 * -fno-builtin, which keeps clang from turning the sincos call back into
 * __sincos_stret. The struct of two doubles is returned in d0/d1 (arm64) or
 * xmm0/xmm1 (x86-64), as Apple's is.
 */
void sincos(double x, double *s, double *c);

struct __double2 { double __sinval; double __cosval; };

struct __double2 __sincos_stret(double x)
{
	struct __double2 r;
	sincos(x, &r.__sinval, &r.__cosval);
	return r;
}
