// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// complex_c.cpp -- CComplex's arithmetic for C callers (see complex_c.h).

#include "complex.h"
#include "complex_c.h"

extern "C" void femm_cquot(double ar, double ai, double br, double bi, double *rr, double *ri)
{
	CComplex r = cquot(CComplex(ar, ai), CComplex(br, bi));
	*rr = r.re;
	*ri = r.im;
}

extern "C" void femm_rcquot(double a, double br, double bi, double *rr, double *ri)
{
	CComplex r = rcquot(a, CComplex(br, bi));
	*rr = r.re;
	*ri = r.im;
}

extern "C" void femm_cprod(double ar, double ai, double br, double bi, double *rr, double *ri)
{
	CComplex r = cprod(CComplex(ar, ai), CComplex(br, bi));
	*rr = r.re;
	*ri = r.im;
}

extern "C" void femm_cpow(double ar, double ai, double br, double bi, double *rr, double *ri)
{
	CComplex r = cpow(CComplex(ar, ai), CComplex(br, bi));
	*rr = r.re;
	*ri = r.im;
}

extern "C" void femm_cexp(double ar, double ai, double *rr, double *ri)
{
	CComplex r = exp(CComplex(ar, ai));
	*rr = r.re;
	*ri = r.im;
}

extern "C" void femm_csqrt(double ar, double ai, double *rr, double *ri)
{
	CComplex r = sqrt(CComplex(ar, ai));
	*rr = r.re;
	*ri = r.im;
}

extern "C" double femm_cabs(double ar, double ai)
{
	return abs(CComplex(ar, ai));
}
