// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

#include "StdAfx.h"
#include "math.h"
#include "stdio.h"
#include "complex.h"
#include <cfloat>
#include <cmath>

CComplex::CComplex(double x)
{
	re=x; im=0.;
}

CComplex::CComplex(int x)
{
	re=(double) x;
	im=0.;
}

CComplex::CComplex()
{
	re=0.;	im=0.;
}

CComplex::CComplex(double x, double y)
{
	re=x; im=y;
}

CComplex CComplex::Sqrt()
{
	return sqrt(*this);		// complex_cmath.cpp
}

CComplex CComplex::Conj()
{
	return CComplex(re,-im);
}

// |z| is hypot(re, im), correctly rounded to within an ulp and safe from
// overflow and underflow, as CPython's abs() and C99's cabs; it also gives
// inf for an infinite component whatever the other is (inf + nan j included)
double CComplex::Abs()
{
	return std::hypot(re, im);
}

// atan2 honours the sign of a zero: arg(-1-0j) is -pi, arg(-0-0j) is -pi,
// as in C99's carg and CPython's cmath.phase (this returned 0 for any zero)
double CComplex::Arg()
{
	return std::atan2(im, re);
}

CComplex CComplex::Inv()
{
	return cquot(CComplex(1., 0.), *this);
}

double CComplex::Re()
{
	return re;
}

double CComplex::Im()
{
	return im;
}

void CComplex::Set(double x, double y)
{
	re=x; im=y;
}

char* CComplex::ToString(char *s)
{
	return ToString(s, 256);
}

// DISPLAY precision. This drives the lua4 client's print()/tostring()/REPL
// output, so it uses %.14g for readable numbers (0.1, not 0.10000000000000001).
// It is deliberately NOT the wire format: luafemm's format_arg() sends command
// arguments to femm_gui/femm_headless with an explicit %.17g via format(), so
// values still round-trip losslessly regardless of this display precision.
char* CComplex::ToString(char *s, size_t n)
{
	if (im==0) snprintf(s, n,"%.14g",re);
	else if (im==1)
	{
		if (re==0) snprintf(s, n,"I");
		else snprintf(s, n,"%.14g+I",re);
	}
	else if (im==-1)
	{
		if (re==0) snprintf(s, n,"-I");
		else snprintf(s, n,"%.14g-I",re);
	}
	else if (im<0)
	{
		if (re!=0) snprintf(s, n,"%.14g-I*%.14g",re,fabs(im));
		else  snprintf(s, n,"-I*%.14g",fabs(im));
	}
	else if (im>0)
	{
		if (re!=0) snprintf(s, n,"%.14g+I*%.14g",re,im);
		else snprintf(s, n,"I*%.14g",im);
	}
	else s[0]=0;

	return s;
}

//******* Addition ***************************************************

CComplex CComplex::operator+( const CComplex& z )
{
	return CComplex(re+z.re,im+z.im);
};

CComplex CComplex::operator+( int z )
{
	return CComplex(re+((double) z),im);
};

CComplex CComplex::operator+( double z )
{
	return CComplex(re+z,im);
};

void CComplex::operator+=( const CComplex& z)
{
	re+=z.re;
	im+=z.im;
};

void CComplex::operator+=( double z )
{
	re+=z;
};

void CComplex::operator+=( int z )
{
	re+=(double) z;
};

CComplex operator+( int x, const CComplex& y )
{
	return CComplex( ((double) x) + y.re, y.im );
}

CComplex operator+( double x, const CComplex& y )
{
	return CComplex( x + y.re, y.im );
}

CComplex operator+( const CComplex& x, const CComplex& y )
{
	return CComplex( x.re + y.re, x.im + y.im );
}


//******* Subtraction ***************************************************
CComplex CComplex::operator-()
{
	return CComplex(-re,-im);
}

CComplex CComplex::operator-( const CComplex& z)
{
	return CComplex(re-z.re,im-z.im);
};

CComplex CComplex::operator-( int z )
{
	return CComplex(re-((double) z),im);
};

CComplex CComplex::operator-( double z )
{
	return CComplex(re-z,im);
};

void CComplex::operator-=( const CComplex& z)
{
	re-=z.re;
	im-=z.im;
};

void CComplex::operator-=( double z )
{
	re-=z;
};

void CComplex::operator-=( int z )
{
	re-=(double) z;
};

CComplex operator-( int x, const CComplex& y )
{
	return CComplex( ((double) x) - y.re, - y.im );
}

CComplex operator-( double x, const CComplex& y )
{
	return CComplex( x - y.re, - y.im );
}

CComplex operator-( const CComplex& x, const CComplex& y )
{
	return CComplex( x.re - y.re, x.im - y.im );
}

CComplex operator-( const CComplex& y )
{
	return CComplex( -y.re,-y.im );
}
//******* Multiplication ***************************************************

CComplex CComplex::operator*( const CComplex& z)
{
	return CComplex(re*z.re - im*z.im,re*z.im + im*z.re);
};

CComplex CComplex::operator*( int z )
{
	return CComplex( re*((double) z),im*((double) z) );
};

CComplex CComplex::operator*( double z )
{
	return CComplex(re*z,im*z);
};

void CComplex::operator*=( const CComplex& z)
{
	CComplex x(re*z.re - im*z.im,re*z.im + im*z.re);
	re=x.re; im=x.im;
};

void CComplex::operator*=( double z )
{
	re*=z; im*=z;
};

void CComplex::operator*=( int z )
{
	re*=(double) z;
	im*=(double) z;
};

CComplex operator*( int x, const CComplex& y )
{
	return CComplex( ((double) x) * y.re, ((double) x)*y.im );
}

CComplex operator*( double x, const CComplex& y )
{
	return CComplex( x*y.re, x*y.im );
}

CComplex operator*( const CComplex& x, const CComplex& y )
{
	return CComplex( x.re*y.re-x.im*y.im, x.re*y.im+x.im*y.re );
}

//******* Division ***************************************************

// Every complex division is cquot (complex_cmath.cpp), CPython's quotient:
// one rounding per component, no overflow of |z|^2. This multiplied by a
// reciprocal formed first, which rounded twice.
CComplex CComplex::operator/( const CComplex& z)
{
	return cquot(*this, z);
};


CComplex CComplex::operator/( int z )
{
	return CComplex(re/((double) z),im/((double) z));
};

CComplex CComplex::operator/( double z )
{
	return CComplex(re/z,im/z);
};

void CComplex::operator/=( const CComplex& z)
{
	*this=*this/z;
};

void CComplex::operator/=( double z )
{
	re/=z;
	im/=z;
};

void CComplex::operator/=( int z )
{
	re/=(double) z;
	im/=(double) z;
};

// A real dividend is used as it is, not as x + 0i: CPython 3.14+'s rule
// (rcquot). Finite non-zero results are unchanged by that; signs of zero and
// infinities follow CPython.
CComplex operator/( int x, const CComplex& z )
{
	return rcquot((double) x, z);
}

CComplex operator/( double x, const CComplex& z )
{
	return rcquot(x, z);
}

CComplex operator/( const CComplex& x, const CComplex& z )
{
	return cquot(x, z);
}

//****** Equals definitions ********************************

void CComplex::operator=(double z)
{
	re=z;
	im=0;
}

void CComplex::operator=(int z)
{
	re=(double) z;
	im=0;

}

//***** Tests ***********************************************
bool CComplex::operator==( const CComplex& z){
	if ((z.im==im) && (z.re==re)) return TRUE;
	return FALSE;
}

bool CComplex::operator==(double z){
	if ((z==re) && (im==0)) return TRUE;
	return FALSE;
}

bool CComplex::operator==(int z){
	if ((re==(double) z) && (im==0)) return TRUE;
	return FALSE;
}

bool CComplex::operator!=( const CComplex& z){
	if ((z.re==re) && (z.im==im)) return FALSE;
	return TRUE;
}

bool CComplex::operator!=(double z){
	if ((re!=z) || (im!=0)) return TRUE;
	return FALSE;
}

bool CComplex::operator!=(int z){
	if ((re!=(double) z) || (im!=0)) return TRUE;
	return FALSE;
}

//***** Useful functions ************************************

CComplex conj( const CComplex& x)
{
	return CComplex(x.re,-x.im);
}

// exp() and sqrt() are in complex_cmath.cpp (derived from CPython; see there).

// sin, cos, tan, sinh, cosh, tanh and their inverses are in complex_cmath.cpp,
// which is derived from CPython's cmath module and carries its license.

double abs( const CComplex& x)
{
	return std::hypot(x.re, x.im);		// see CComplex::Abs
}

double arg( const CComplex& x)
{
	return std::atan2(x.im, x.re);		// see CComplex::Arg
}

// log() is in complex_cmath.cpp (derived from CPython; see there).

// Powers are cpow (complex_cmath.cpp), CPython's complex_pow: an integral
// exponent within +-100 by repeated squaring, so that a real quantity keeps
// no phantom imaginary part (pow(-3, 2.) is exactly 9; the polar form leaves
// sin(2 pi) behind, since pi is not representable), anything else in polar
// form. The expression evaluators (a "B^2" in a material property) call the
// double and complex overloads, never pow(x,int) directly.
CComplex pow( const CComplex& x, double y)
{
	return cpow(x, CComplex(y, 0.));
}

CComplex pow( const CComplex& x, int y)
{
	return cpow(x, CComplex((double) y, 0.));
}

CComplex pow( const CComplex& x, const CComplex& y)
{
	return cpow(x, y);
}

double Re( const CComplex& a)
{
	return a.re;
}

double Im( const CComplex& a)
{
	return a.im;
}

