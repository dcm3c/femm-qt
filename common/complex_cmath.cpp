// SPDX-License-Identifier: PSF-2.0 AND MIT
// Copyright (c) 2001-2024 Python Software Foundation; All Rights Reserved
// Copyright (C) 2026 David Meeker and contributors
//
// The complex elementary functions of CComplex: sin, cos, tan, sinh, cosh,
// tanh, their inverses, log, exp and sqrt; and its division and powers.
//
// These are DERIVED FROM CPYTHON. They follow Modules/cmathmodule.c, the C
// implementation of Python's cmath module, function for function: c_sqrt (as
// Csqrt99 here), c_exp, c_log, c_sinh, c_cosh, c_tanh, c_asinh, c_acos,
// c_acosh and c_atanh, with sin, cos, tan, asin and atan obtained from them by
// the same quarter-turn identities cmathmodule.c uses; and Objects/
// complexobject.c for the quotient (_Py_c_quot), the power (_Py_c_pow) and
// the integer power (c_powi/c_powu). The algorithms are W. Kahan's,
// "Branch cuts for complex elementary functions, or much ado about nothing's
// sign bit" (1987), which cmathmodule.c credits; the implementation choices
// -- the overflow thresholds, the x - 1 rescaling in sinh and cosh, the form
// of tanh, the 0.71..1.73 window in log, the scaling in the square root --
// are CPython's.
//
// CPython is distributed under the Python Software Foundation License
// Version 2, whose full text, with the history of the software, is in
// LICENSE.python beside this file. That license, and PSF's copyright notice
// above, apply to the parts of this file derived from CPython; femm-qt's
// changes to them are under the MIT License (LICENSE-MIT).
//
// Summary of the changes made to CPython's code (PSF License, clause 3):
//   * rewritten from C to C++, on femm's CComplex type, with the errno
//     handling left out: where CPython raises ValueError or OverflowError at
//     a singularity or an overflow, these return inf or nan;
//   * the special-value tables (infinite and nan arguments) of acos, acosh,
//     asinh, atanh, cosh, sinh and tanh are CPython's, ported value for value
//     on 26 Nov 2026 (until then they were left out, and 80 of 454 non-finite
//     arguments of the 16 functions differed from CPython: atanh(inf) was
//     nan + i pi/2, tanh(-inf - inf i) was -1 + nan i); exp, log and sqrt
//     work theirs out in the code, as before, and agree with CPython's;
//   * the square root (Csqrt99) serves the inverse functions and, since
//     26 Nov 2026, femm's sqrt() itself;
//   * the quotient's zero divisor gives C11 Annex G's result (a nonzero over
//     zero is infinite, zero over zero nan) where CPython raises
//     ZeroDivisionError; so does a zero to a negative or complex power;
//   * exp's special values are worked out in the code rather than read from
//     CPython's table, for the cases the table and C99 Annex G agree on;
//   * the two scaled-down branches use femm's own constants and ldexp
//     exponents;
//   * comments rewritten.

#include "StdAfx.h"
#include "complex.h"
#include <cfloat>
#include <cmath>

static const double kLn2 = 0.6931471805599453094;
static const double kE = 2.7182818284590452354;
// Beyond these the formulas below would overflow and the asymptotic forms
// take over: a quarter of the largest double, its square root and logarithm,
// and the square root of the smallest normal double.
static const double kLarge = DBL_MAX / 4.;
static const double kSqrtLarge = 6.7039039649712985e+153;	// sqrt(DBL_MAX/4)
static const double kLogLarge = 708.3964185322641;		// log(DBL_MAX/4)
static const double kSqrtMin = 1.4916681462400413e-154;	// sqrt(DBL_MIN)

// Infinite and nan arguments: CPython's special-value tables (cmathmodule.c,
// cmath_exec), indexed by the kind of the real and of the imaginary part --
// negative infinity, negative, -0, +0, positive, positive infinity, nan --
// and consulted, as in CPython, before any formula, which at an infinity
// would give inf - inf or inf / inf. Ported mechanically from CPython 3.13's
// initialisers, value for value, and brought to 3.15's on 29 Nov 2026 (eight
// cells, C11's Annex G: acosh(+-0 + nan i) is nan + i pi/2, and tanh(+-0 +
// i y) is +-0 + nan i for an infinite or nan y; found by replaying CPython's
// test_cmath, C:/temp/sweep/mathrec). sin, cos, tan, asin and atan are these
// functions of the rotated argument, so they take the tables from them, as in
// CPython. exp, log and the square root work their special values out in the
// code and agree with CPython's tables at every one of them.
enum { ST_NINF, ST_NEG, ST_NZERO, ST_PZERO, ST_POS, ST_PINF, ST_NAN };

static int special_type(double d)
{
	if (std::isfinite(d)) {
		if (d != 0) return std::copysign(1., d) == 1. ? ST_POS : ST_NEG;
		return std::copysign(1., d) == 1. ? ST_PZERO : ST_NZERO;
	}
	if (std::isnan(d)) return ST_NAN;
	return std::copysign(1., d) == 1. ? ST_PINF : ST_NINF;
}

struct SpecialValue { double re, im; };

#define SV_P   3.14159265358979323846
#define SV_P14 (0.25 * SV_P)
#define SV_P12 (0.5 * SV_P)
#define SV_P34 (0.75 * SV_P)
#define SV_INF INFINITY
#define SV_N   NAN
#define SV_U   -9.5426319407711027e33	// CPython's placeholder: a finite argument, never read

static const SpecialValue acos_sv[7][7] = {
	{ {SV_P34, SV_INF}, {SV_P, SV_INF}, {SV_P, SV_INF}, {SV_P, -SV_INF}, {SV_P, -SV_INF}, {SV_P34, -SV_INF}, {SV_N, SV_INF} },
	{ {SV_P12, SV_INF}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_P12, -SV_INF}, {SV_N, SV_N} },
	{ {SV_P12, SV_INF}, {SV_U, SV_U}, {SV_P12, 0.}, {SV_P12, -0.}, {SV_U, SV_U}, {SV_P12, -SV_INF}, {SV_P12, SV_N} },
	{ {SV_P12, SV_INF}, {SV_U, SV_U}, {SV_P12, 0.}, {SV_P12, -0.}, {SV_U, SV_U}, {SV_P12, -SV_INF}, {SV_P12, SV_N} },
	{ {SV_P12, SV_INF}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_P12, -SV_INF}, {SV_N, SV_N} },
	{ {SV_P14, SV_INF}, {0., SV_INF}, {0., SV_INF}, {0., -SV_INF}, {0., -SV_INF}, {SV_P14, -SV_INF}, {SV_N, SV_INF} },
	{ {SV_N, SV_INF}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, -SV_INF}, {SV_N, SV_N} },
};

static const SpecialValue acosh_sv[7][7] = {
	{ {SV_INF, -SV_P34}, {SV_INF, -SV_P}, {SV_INF, -SV_P}, {SV_INF, SV_P}, {SV_INF, SV_P}, {SV_INF, SV_P34}, {SV_INF, SV_N} },
	{ {SV_INF, -SV_P12}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_INF, SV_P12}, {SV_N, SV_N} },
	{ {SV_INF, -SV_P12}, {SV_U, SV_U}, {0., -SV_P12}, {0., SV_P12}, {SV_U, SV_U}, {SV_INF, SV_P12}, {SV_N, SV_P12} },
	{ {SV_INF, -SV_P12}, {SV_U, SV_U}, {0., -SV_P12}, {0., SV_P12}, {SV_U, SV_U}, {SV_INF, SV_P12}, {SV_N, SV_P12} },
	{ {SV_INF, -SV_P12}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_INF, SV_P12}, {SV_N, SV_N} },
	{ {SV_INF, -SV_P14}, {SV_INF, -0.}, {SV_INF, -0.}, {SV_INF, 0.}, {SV_INF, 0.}, {SV_INF, SV_P14}, {SV_INF, SV_N} },
	{ {SV_INF, SV_N}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_INF, SV_N}, {SV_N, SV_N} },
};

static const SpecialValue asinh_sv[7][7] = {
	{ {-SV_INF, -SV_P14}, {-SV_INF, -0.}, {-SV_INF, -0.}, {-SV_INF, 0.}, {-SV_INF, 0.}, {-SV_INF, SV_P14}, {-SV_INF, SV_N} },
	{ {-SV_INF, -SV_P12}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {-SV_INF, SV_P12}, {SV_N, SV_N} },
	{ {-SV_INF, -SV_P12}, {SV_U, SV_U}, {-0., -0.}, {-0., 0.}, {SV_U, SV_U}, {-SV_INF, SV_P12}, {SV_N, SV_N} },
	{ {SV_INF, -SV_P12}, {SV_U, SV_U}, {0., -0.}, {0., 0.}, {SV_U, SV_U}, {SV_INF, SV_P12}, {SV_N, SV_N} },
	{ {SV_INF, -SV_P12}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_INF, SV_P12}, {SV_N, SV_N} },
	{ {SV_INF, -SV_P14}, {SV_INF, -0.}, {SV_INF, -0.}, {SV_INF, 0.}, {SV_INF, 0.}, {SV_INF, SV_P14}, {SV_INF, SV_N} },
	{ {SV_INF, SV_N}, {SV_N, SV_N}, {SV_N, -0.}, {SV_N, 0.}, {SV_N, SV_N}, {SV_INF, SV_N}, {SV_N, SV_N} },
};

static const SpecialValue atanh_sv[7][7] = {
	{ {-0., -SV_P12}, {-0., -SV_P12}, {-0., -SV_P12}, {-0., SV_P12}, {-0., SV_P12}, {-0., SV_P12}, {-0., SV_N} },
	{ {-0., -SV_P12}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {-0., SV_P12}, {SV_N, SV_N} },
	{ {-0., -SV_P12}, {SV_U, SV_U}, {-0., -0.}, {-0., 0.}, {SV_U, SV_U}, {-0., SV_P12}, {-0., SV_N} },
	{ {0., -SV_P12}, {SV_U, SV_U}, {0., -0.}, {0., 0.}, {SV_U, SV_U}, {0., SV_P12}, {0., SV_N} },
	{ {0., -SV_P12}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {0., SV_P12}, {SV_N, SV_N} },
	{ {0., -SV_P12}, {0., -SV_P12}, {0., -SV_P12}, {0., SV_P12}, {0., SV_P12}, {0., SV_P12}, {0., SV_N} },
	{ {0., -SV_P12}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, SV_N}, {0., SV_P12}, {SV_N, SV_N} },
};

static const SpecialValue cosh_sv[7][7] = {
	{ {SV_INF, SV_N}, {SV_U, SV_U}, {SV_INF, 0.}, {SV_INF, -0.}, {SV_U, SV_U}, {SV_INF, SV_N}, {SV_INF, SV_N} },
	{ {SV_N, SV_N}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_N, SV_N}, {SV_N, SV_N} },
	{ {SV_N, 0.}, {SV_U, SV_U}, {1., 0.}, {1., -0.}, {SV_U, SV_U}, {SV_N, 0.}, {SV_N, 0.} },
	{ {SV_N, 0.}, {SV_U, SV_U}, {1., -0.}, {1., 0.}, {SV_U, SV_U}, {SV_N, 0.}, {SV_N, 0.} },
	{ {SV_N, SV_N}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_N, SV_N}, {SV_N, SV_N} },
	{ {SV_INF, SV_N}, {SV_U, SV_U}, {SV_INF, -0.}, {SV_INF, 0.}, {SV_U, SV_U}, {SV_INF, SV_N}, {SV_INF, SV_N} },
	{ {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, 0.}, {SV_N, 0.}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, SV_N} },
};

static const SpecialValue sinh_sv[7][7] = {
	{ {SV_INF, SV_N}, {SV_U, SV_U}, {-SV_INF, -0.}, {-SV_INF, 0.}, {SV_U, SV_U}, {SV_INF, SV_N}, {SV_INF, SV_N} },
	{ {SV_N, SV_N}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_N, SV_N}, {SV_N, SV_N} },
	{ {0., SV_N}, {SV_U, SV_U}, {-0., -0.}, {-0., 0.}, {SV_U, SV_U}, {0., SV_N}, {0., SV_N} },
	{ {0., SV_N}, {SV_U, SV_U}, {0., -0.}, {0., 0.}, {SV_U, SV_U}, {0., SV_N}, {0., SV_N} },
	{ {SV_N, SV_N}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_N, SV_N}, {SV_N, SV_N} },
	{ {SV_INF, SV_N}, {SV_U, SV_U}, {SV_INF, -0.}, {SV_INF, 0.}, {SV_U, SV_U}, {SV_INF, SV_N}, {SV_INF, SV_N} },
	{ {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, -0.}, {SV_N, 0.}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, SV_N} },
};

static const SpecialValue tanh_sv[7][7] = {
	{ {-1., 0.}, {SV_U, SV_U}, {-1., -0.}, {-1., 0.}, {SV_U, SV_U}, {-1., 0.}, {-1., 0.} },
	{ {SV_N, SV_N}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_N, SV_N}, {SV_N, SV_N} },
	{ {-0., SV_N}, {SV_U, SV_U}, {-0., -0.}, {-0., 0.}, {SV_U, SV_U}, {-0., SV_N}, {-0., SV_N} },
	{ {0., SV_N}, {SV_U, SV_U}, {0., -0.}, {0., 0.}, {SV_U, SV_U}, {0., SV_N}, {0., SV_N} },
	{ {SV_N, SV_N}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_U, SV_U}, {SV_N, SV_N}, {SV_N, SV_N} },
	{ {1., 0.}, {SV_U, SV_U}, {1., -0.}, {1., 0.}, {SV_U, SV_U}, {1., 0.}, {1., 0.} },
	{ {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, -0.}, {SV_N, 0.}, {SV_N, SV_N}, {SV_N, SV_N}, {SV_N, SV_N} },
};

#undef SV_P
#undef SV_P14
#undef SV_P12
#undef SV_P34
#undef SV_INF
#undef SV_N
#undef SV_U

static CComplex special_value(const SpecialValue t[7][7], double x, double y)
{
	const SpecialValue &v = t[special_type(x)][special_type(y)];
	return CComplex(v.re, v.im);
}

static bool nonfinite(double x, double y) { return !std::isfinite(x) || !std::isfinite(y); }

// The principal square root, with the branch cut on the negative real axis
// and its side chosen by the sign of the imaginary part, zero included. Scaled
// so that neither a huge nor a subnormal argument loses the result.
static CComplex Csqrt99(double x, double y)
{
	if (std::isinf(y)) return CComplex(INFINITY, y);
	if (std::isnan(x)) return CComplex(x, std::isnan(y) ? y : NAN);
	if (std::isinf(x)) {
		if (x > 0) return CComplex(x, std::isnan(y) ? y : std::copysign(0., y));
		return CComplex(std::isnan(y) ? y : 0., std::copysign(INFINITY, y));
	}
	if (std::isnan(y)) return CComplex(NAN, y);
	if (x == 0 && y == 0) return CComplex(0., y);
	double ax = std::fabs(x), ay = std::fabs(y), s;
	if (ax < DBL_MIN && ay < DBL_MIN) {
		// both tiny: scale up by 2^54 so the hypotenuse is not subnormal
		s = std::ldexp(std::sqrt(std::ldexp(ax, 54) + std::hypot(std::ldexp(ax, 54), std::ldexp(ay, 54))), -27)
		    * std::sqrt(0.5);
	}
	else {
		// eighths, so that ax + hypot() cannot overflow
		s = 2. * std::sqrt(ax / 8. + std::hypot(ax / 8., ay / 8.));
	}
	double d = ay / (2. * s);
	if (x >= 0) return CComplex(s, std::copysign(d, y));
	return CComplex(d, std::copysign(s, y));
}

static CComplex Csinh(double x, double y)
{
	if (nonfinite(x, y)) {
		if (std::isinf(x) && std::isfinite(y) && y != 0.) {
			if (x > 0) return CComplex(std::copysign(INFINITY, std::cos(y)), std::copysign(INFINITY, std::sin(y)));
			return CComplex(-std::copysign(INFINITY, std::cos(y)), std::copysign(INFINITY, std::sin(y)));
		}
		return special_value(sinh_sv, x, y);
	}
	if (y == 0) return CComplex(std::sinh(x), y);
	if (std::fabs(x) > kLogLarge) {
		// sinh and cosh of x overflow before the product with cos(y) does
		double xm = x - std::copysign(1., x);
		return CComplex(std::cos(y) * std::sinh(xm) * kE, std::sin(y) * std::cosh(xm) * kE);
	}
	return CComplex(std::cos(y) * std::sinh(x), std::sin(y) * std::cosh(x));
}

static CComplex Ccosh(double x, double y)
{
	if (nonfinite(x, y)) {
		if (std::isinf(x) && std::isfinite(y) && y != 0.) {
			if (x > 0) return CComplex(std::copysign(INFINITY, std::cos(y)), std::copysign(INFINITY, std::sin(y)));
			return CComplex(std::copysign(INFINITY, std::cos(y)), -std::copysign(INFINITY, std::sin(y)));
		}
		return special_value(cosh_sv, x, y);
	}
	if (y == 0) return CComplex(std::cosh(x), std::copysign(1., x) * y);
	if (std::fabs(x) > kLogLarge) {
		double xm = x - std::copysign(1., x);
		return CComplex(std::cos(y) * std::cosh(xm) * kE, std::sin(y) * std::sinh(xm) * kE);
	}
	return CComplex(std::cos(y) * std::cosh(x), std::sin(y) * std::sinh(x));
}

static CComplex Ctanh(double x, double y)
{
	if (nonfinite(x, y)) {
		if (std::isinf(x) && std::isfinite(y) && y != 0.)
			return CComplex(x > 0 ? 1. : -1., std::copysign(0., 2. * std::sin(y) * std::cos(y)));
		return special_value(tanh_sv, x, y);
	}
	if (std::fabs(x) > kLogLarge)
		return CComplex(std::copysign(1., x), 4. * std::sin(y) * std::cos(y) * std::exp(-2. * std::fabs(x)));
	// Kahan's form: with t = tan(y) and tx = tanh(x), no term can cancel
	double tx = std::tanh(x), ty = std::tan(y), cx = 1. / std::cosh(x);
	double txty = tx * ty;
	double den = 1. + txty * txty;
	return CComplex(tx * (1. + ty * ty) / den, ((ty / den) * cx) * cx);
}

static CComplex Casinh(double x, double y)
{
	if (nonfinite(x, y)) return special_value(asinh_sv, x, y);
	if (std::fabs(x) > kLarge || std::fabs(y) > kLarge) {
		double r = std::log(std::hypot(x / 2., y / 2.)) + 2. * kLn2;
		return CComplex(y >= 0 ? std::copysign(r, x) : -std::copysign(r, -x), std::atan2(y, std::fabs(x)));
	}
	CComplex s1 = Csqrt99(1. + y, -x);	// sqrt(1 - iz)
	CComplex s2 = Csqrt99(1. - y, x);	// sqrt(1 + iz)
	return CComplex(std::asinh(s1.re * s2.im - s2.re * s1.im),
	                std::atan2(y, s1.re * s2.re - s1.im * s2.im));
}

static CComplex Cacos(double x, double y)
{
	if (nonfinite(x, y)) return special_value(acos_sv, x, y);
	if (std::fabs(x) > kLarge || std::fabs(y) > kLarge) {
		double r = std::log(std::hypot(x / 2., y / 2.)) + 2. * kLn2;
		return CComplex(std::atan2(std::fabs(y), x), x < 0 ? -std::copysign(r, y) : std::copysign(r, -y));
	}
	CComplex s1 = Csqrt99(1. - x, -y);	// sqrt(1 - z)
	CComplex s2 = Csqrt99(1. + x, y);	// sqrt(1 + z)
	return CComplex(2. * std::atan2(s1.re, s2.re),
	                std::asinh(s2.re * s1.im - s2.im * s1.re));
}

static CComplex Cacosh(double x, double y)
{
	if (nonfinite(x, y)) return special_value(acosh_sv, x, y);
	if (std::fabs(x) > kLarge || std::fabs(y) > kLarge)
		return CComplex(std::log(std::hypot(x / 2., y / 2.)) + 2. * kLn2, std::atan2(y, x));
	CComplex s1 = Csqrt99(x - 1., y);	// sqrt(z - 1)
	CComplex s2 = Csqrt99(x + 1., y);	// sqrt(z + 1)
	return CComplex(std::asinh(s1.re * s2.re + s1.im * s2.im),
	                2. * std::atan2(s1.im, s2.re));
}

static CComplex Catanh(double x, double y)
{
	if (nonfinite(x, y)) return special_value(atanh_sv, x, y);
	if (std::signbit(x)) {
		// odd: work in the right half plane, where the formulas are accurate
		CComplex r = Catanh(-x, -y);
		return CComplex(-r.re, -r.im);
	}
	double ay = std::fabs(y);
	if (x > kSqrtLarge || ay > kSqrtLarge) {
		double h = std::hypot(x / 2., y / 2.);
		return CComplex(x / 4. / h / h, -std::copysign(PI / 2., -y));
	}
	if (x == 1. && ay < kSqrtMin) {
		// at or beside the singularity at 1
		if (ay == 0) return CComplex(INFINITY, y);
		return CComplex(-std::log(std::sqrt(ay) / std::sqrt(std::hypot(ay, 2.))),
		                std::copysign(std::atan2(2., -ay) / 2., y));
	}
	return CComplex(std::log1p(4. * x / ((1. - x) * (1. - x) + ay * ay)) / 4.,
	                -std::atan2(-2. * y, (1. - x) * (1. + x) - ay * ay) / 2.);
}

// The quotient a/b: Smith's method, CPython's _Py_c_quot. Scaling by the
// larger component of b means that neither b's squared magnitude nor any
// intermediate overflows or underflows before the result itself would, and
// each component is rounded once. Where that leaves nan+nanj for an answer
// that has a value (an infinity over a finite number, a finite number over an
// infinity), it is recovered as C11 Annex G.5.2's _Cdivd recovers it, which is
// also what CPython does.
// The product as CPython 3.14+ computes it (Objects/complexobject.c,
// _Py_c_prod): the textbook formula, and where that gives nan+nanj, C11
// Annex G.5.1's recovery of the infinite result (_Cmultd): (inf+0j)*(inf+0j)
// is inf+nanj, not nan+nanj. Finite operands give exactly the formula, so
// CComplex::operator* (the solvers' product) keeps the formula alone.
CComplex cprod( const CComplex& z, const CComplex& w)
{
	double a = z.re, b = z.im, c = w.re, d = w.im;
	double ac = a * c, bd = b * d, ad = a * d, bc = b * c;
	double rr = ac - bd, ri = ad + bc;
	if (std::isnan(rr) && std::isnan(ri)) {
		bool recalc = false;
		if (std::isinf(a) || std::isinf(b)) {
			a = std::copysign(std::isinf(a) ? 1. : 0., a);
			b = std::copysign(std::isinf(b) ? 1. : 0., b);
			if (std::isnan(c)) c = std::copysign(0., c);
			if (std::isnan(d)) d = std::copysign(0., d);
			recalc = true;
		}
		if (std::isinf(c) || std::isinf(d)) {
			c = std::copysign(std::isinf(c) ? 1. : 0., c);
			d = std::copysign(std::isinf(d) ? 1. : 0., d);
			if (std::isnan(a)) a = std::copysign(0., a);
			if (std::isnan(b)) b = std::copysign(0., b);
			recalc = true;
		}
		if (!recalc && (std::isinf(ac) || std::isinf(bd) || std::isinf(ad) || std::isinf(bc))) {
			if (std::isnan(a)) a = std::copysign(0., a);
			if (std::isnan(b)) b = std::copysign(0., b);
			if (std::isnan(c)) c = std::copysign(0., c);
			if (std::isnan(d)) d = std::copysign(0., d);
			recalc = true;
		}
		if (recalc) {
			rr = INFINITY * (a * c - b * d);
			ri = INFINITY * (a * d + b * c);
		}
	}
	return CComplex(rr, ri);
}

CComplex cquot( const CComplex& a, const CComplex& b)
{
	double abr = std::fabs(b.re), abi = std::fabs(b.im);
	double rr, ri;
	if (abr >= abi) {
		if (abr == 0.) {
			// a zero divisor, as C11 Annex G.5.2's _Cdivd: each component
			// infinite with its sign (and 0 * inf = nan where a component is
			// zero). CPython raises ZeroDivisionError here instead.
			double s = std::copysign(INFINITY, b.re);
			return CComplex(s * a.re, s * a.im);
		}
		double ratio = b.im / b.re;
		double denom = b.re + b.im * ratio;
		rr = (a.re + a.im * ratio) / denom;
		ri = (a.im - a.re * ratio) / denom;
	}
	else if (abi >= abr) {
		double ratio = b.re / b.im;
		double denom = b.re * ratio + b.im;
		rr = (a.re * ratio + a.im) / denom;
		ri = (a.im * ratio - a.re) / denom;
	}
	else {
		// at least one of b's components is a nan
		rr = ri = NAN;
	}
	if (std::isnan(rr) && std::isnan(ri)) {
		if ((std::isinf(a.re) || std::isinf(a.im)) && std::isfinite(b.re) && std::isfinite(b.im)) {
			double x = std::copysign(std::isinf(a.re) ? 1. : 0., a.re);
			double y = std::copysign(std::isinf(a.im) ? 1. : 0., a.im);
			rr = INFINITY * (x * b.re + y * b.im);
			ri = INFINITY * (y * b.re - x * b.im);
		}
		else if ((std::isinf(abr) || std::isinf(abi)) && std::isfinite(a.re) && std::isfinite(a.im)) {
			double x = std::copysign(std::isinf(b.re) ? 1. : 0., b.re);
			double y = std::copysign(std::isinf(b.im) ? 1. : 0., b.im);
			rr = 0. * (a.re * x + a.im * y);
			ri = 0. * (a.im * x - a.re * y);
		}
	}
	return CComplex(rr, ri);
}

// A real divided by a complex, as CPython 3.14+ computes it
// (Objects/complexobject.c, _Py_rc_quot): cquot's Smith's method with the
// dividend's imaginary part absent rather than +0. For finite non-zero
// results that is cquot(a + 0i, b) to the bit; it differs in the sign of a
// zero (-2.5 / 1.5j is -0+1.67j, where (-2.5+0j) / 1.5j is +0+1.67j) and in
// the recovery of infinities. A zero divisor is cquot's (C11's infinities;
// CPython raises).
CComplex rcquot( double a, const CComplex& b)
{
	double abr = std::fabs(b.re), abi = std::fabs(b.im);
	double rr, ri;
	if (abr >= abi) {
		if (abr == 0.)
			return cquot(CComplex(a, 0.), b);
		double ratio = b.im / b.re;
		double denom = b.re + b.im * ratio;
		rr = a / denom;
		ri = (-a * ratio) / denom;
	}
	else if (abi >= abr) {
		double ratio = b.re / b.im;
		double denom = b.re * ratio + b.im;
		rr = (a * ratio) / denom;
		ri = (-a) / denom;
	}
	else {
		// at least one of b's components is a nan
		rr = ri = NAN;
	}
	if (std::isnan(rr) && std::isnan(ri) && std::isfinite(a)
		&& (std::isinf(abr) || std::isinf(abi))) {
		double x = std::copysign(std::isinf(b.re) ? 1. : 0., b.re);
		double y = std::copysign(std::isinf(b.im) ? 1. : 0., b.im);
		rr = 0. * (a * x);
		ri = 0. * (-a * y);
	}
	return CComplex(rr, ri);
}

// exp(z) = e^x (cos y + i sin y), CPython's c_exp: past log(DBL_MAX/4) the
// factor is taken as e^(x-1) e, so that a result which fits is not lost to an
// overflow of e^x alone. A zero imaginary part is kept exactly -- e^x + 0i,
// the sign of the zero included -- which also gives exp(inf) = inf, where
// inf * sin(0) would be nan. The other infinities and nans as C99 Annex G.6.3.1.
CComplex exp( const CComplex& z)
{
	double x = z.re, y = z.im;
	if (y == 0.) return CComplex(std::exp(x), y);
	if (std::isinf(x)) {
		if (x < 0) {
			if (!std::isfinite(y)) return CComplex(0., 0.);
			return CComplex(0. * std::cos(y), 0. * std::sin(y));
		}
		if (!std::isfinite(y)) return CComplex(INFINITY, NAN);
		return CComplex(INFINITY * std::cos(y), INFINITY * std::sin(y));
	}
	if (x > kLogLarge) {
		double l = std::exp(x - 1.);
		return CComplex(l * std::cos(y) * kE, l * std::sin(y) * kE);
	}
	double l = std::exp(x);
	return CComplex(l * std::cos(y), l * std::sin(y));
}

// The principal square root (Csqrt99 above).
CComplex sqrt( const CComplex& z) { return Csqrt99(z.re, z.im); }

// a^n for an integer |n| <= 100: CPython's c_powi, by repeated squaring (no
// more roundings than the bits of n), and a negative power as 1 / a^-n.
static CComplex Cpowu(const CComplex& a, unsigned n)
{
	CComplex r(1., 0.), p = a;
	unsigned mask = 1;
	while (mask > 0 && n >= mask) {
		if (n & mask) r = cprod(r, p);         // CPython's c_powu multiplies with _Py_c_prod
		mask <<= 1;
		p = cprod(p, p);
	}
	return r;
}

// a^b in polar form, CPython's _Py_c_pow: |a|^Re(b) e^(-arg(a) Im(b)) at the
// angle arg(a) Re(b) + Im(b) log|a|. A zero base gives 1 for a zero exponent
// and 0 for a positive real one. For a negative real exponent (CPython raises
// here) it gives what the integral path gives, 1 / 0 by cquot -- inf + nan i --
// so that 0 ** -1 and 0 ** -1.5 agree; a complex exponent gives nan + nan i.
static CComplex Cpolarpow(const CComplex& a, const CComplex& b)
{
	if (b.re == 0. && b.im == 0.) return CComplex(1., 0.);
	if (a.re == 0. && a.im == 0.) {
		if (b.im != 0.) return CComplex(NAN, NAN);
		if (b.re < 0.) return cquot(CComplex(1., 0.), CComplex(0., 0.));
		return CComplex(0., 0.);
	}
	double vabs = std::hypot(a.re, a.im);
	double len = std::pow(vabs, b.re);
	double at = std::atan2(a.im, a.re);
	double phase = at * b.re;
	if (b.im != 0.) {
		len /= std::exp(at * b.im);
		phase += b.im * std::log(vabs);
	}
	return CComplex(len * std::cos(phase), len * std::sin(phase));
}

// CPython's complex_pow: an integral real exponent within +-100 by c_powi
// (exact where the arithmetic is: (-3)**2 is 9, (1j)**2 is -1), anything else
// in polar form.
CComplex cpow( const CComplex& a, const CComplex& b)
{
	if (b.im == 0. && b.re == std::floor(b.re) && std::fabs(b.re) <= 100.) {
		int n = (int)b.re;
		if (n >= 0) return Cpowu(a, (unsigned)n);
		return cquot(CComplex(1., 0.), Cpowu(a, (unsigned)(-n)));
	}
	return Cpolarpow(a, b);
}

// The rest follow from those by the identities that rotate the argument
// a quarter turn, which in components are exact: sin(z) = -i sinh(iz),
// cos(z) = cosh(iz), tan(z) = -i tanh(iz), asin(z) = -i asinh(iz),
// atan(z) = -i atanh(iz).
CComplex sinh( const CComplex& z)  { return Csinh(z.re, z.im); }
CComplex cosh( const CComplex& z)  { return Ccosh(z.re, z.im); }
CComplex tanh( const CComplex& z)  { return Ctanh(z.re, z.im); }
CComplex sin( const CComplex& z)   { CComplex s = Csinh(-z.im, z.re); return CComplex(s.im, -s.re); }
CComplex cos( const CComplex& z)   { return Ccosh(-z.im, z.re); }
CComplex tan( const CComplex& z)   { CComplex s = Ctanh(-z.im, z.re); return CComplex(s.im, -s.re); }
CComplex asinh( const CComplex& z) { return Casinh(z.re, z.im); }
CComplex asin( const CComplex& z)  { CComplex s = Casinh(-z.im, z.re); return CComplex(s.im, -s.re); }
CComplex acos( const CComplex& z)  { return Cacos(z.re, z.im); }
CComplex acosh( const CComplex& z) { return Cacosh(z.re, z.im); }
CComplex atanh( const CComplex& z) { return Catanh(z.re, z.im); }
CComplex atan( const CComplex& z)  { CComplex s = Catanh(-z.im, z.re); return CComplex(s.im, -s.re); }

// log(z) = log|z| + i arg(z). The real part was log(abs(z)), which cancels
// when |z| is close to 1: log(1+1e-10j) had a real part of 0 where it is
// 5e-21. There it is now log1p of |z|^2 - 1 worked out without forming |z|
// (Kahan), and far from 1 the magnitude is scaled so that neither a huge nor a
// subnormal argument overflows or underflows on the way. The angle is atan2's,
// which honours the sign of a zero: log(-1-0j) is -i pi, as in C99 and CPython.
CComplex log( const CComplex& x)
{
	double ax = std::fabs(x.re), ay = std::fabs(x.im), re;
	if (ax > DBL_MAX / 4. || ay > DBL_MAX / 4.) {
		re = std::log(std::hypot(ax / 2., ay / 2.)) + 0.6931471805599453094;
	}
	else if (ax < DBL_MIN && ay < DBL_MIN) {
		if (ax > 0 || ay > 0)
			re = std::log(std::hypot(std::ldexp(ax, 53), std::ldexp(ay, 53))) - 53. * 0.6931471805599453094;
		else
			re = -INFINITY;		// log(0)
	}
	else {
		double h = std::hypot(ax, ay);
		if (h >= 0.71 && h <= 1.73) {
			double am = ax > ay ? ax : ay, an = ax > ay ? ay : ax;
			re = std::log1p((am - 1.) * (am + 1.) + an * an) / 2.;
		}
		else {
			re = std::log(h);
		}
	}
	return CComplex(re, std::atan2(x.im, x.re));
}
