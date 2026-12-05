// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

#ifndef CCOMPLEX
#define CCOMPLEX

#include <cstddef>
#include <cmath>

#define PI 3.141592653589793238462643383
#define SmallNo 1.e-14
#define DEG 0.01745329251994329576923690768

class CComplex
{
	public:
		// data members
		double re,im;

		// member functions
		CComplex();
		CComplex(double x);
		CComplex(int x);
		CComplex(long x) : re((double)x), im(0) {}
		CComplex(long long x) : re((double)x), im(0) {}
		CComplex(double x, double y);
		CComplex Sqrt();
		CComplex Conj();
		CComplex Inv();
		void Set(double x, double y);
		double Abs();
		double Arg();
		double Re();
		double Im();
		char* ToString(char *s);
		char* ToString(char *s, size_t n);
		char* ToStringAlt(char *s);
		
	//operator redefinition
		//Addition
		CComplex operator+( const CComplex& z );
		CComplex operator+(double z);
		CComplex operator+(int z);
		friend CComplex operator+( int x,  const CComplex& y );
		friend CComplex operator+( double x,  const CComplex& y );
		friend CComplex operator+( const CComplex& x,  const CComplex& y );
		void operator+=( const CComplex& z);
		void operator+=(double z);
		void operator+=(int z);

		//Subtraction
		CComplex operator-();
		CComplex operator-( const CComplex& z );
		CComplex operator-(double z);
		CComplex operator-(int z);
		friend CComplex operator-( int x,  const CComplex& y );
		friend CComplex operator-( double x,  const CComplex& y );
		friend CComplex operator-( const CComplex& x,  const CComplex& y );
		friend CComplex operator-( const CComplex& x );
		void operator-=( const CComplex& z);
		void operator-=(double z);
		void operator-=(int z);

		//Multiplication
		CComplex operator*( const CComplex& z );
		CComplex operator*(double z);
		CComplex operator*(int z);
		friend CComplex operator*( int x,  const CComplex& y );
		friend CComplex operator*( double x,  const CComplex& y );
		friend CComplex operator*( const CComplex& x,  const CComplex& y );
		void operator*=( const CComplex& z);
		void operator*=(double z);
		void operator*=(int z);

		//Division
		CComplex operator/( const CComplex& z );
		CComplex operator/(double z);
		CComplex operator/(int z);
		friend CComplex operator/( int x,  const CComplex& y );
		friend CComplex operator/( double x,  const CComplex& y );
		friend CComplex operator/( const CComplex &x,  const CComplex& y );
		void operator/=( const CComplex& z);
		void operator/=(double z);
		void operator/=(int z);

		//Equals
		void operator=(double z);
		void operator=(int z);

		//Tests
		bool operator==( const CComplex& z);
		bool operator==(double z);
		bool operator==(int z);
		
		bool operator!=( const CComplex& z);
		bool operator!=(double z);
		bool operator!=(int z);

		bool operator<( const CComplex& z) { return re < z.re; }
		bool operator<( double z) { return re < z; }
		bool operator<( int z) { return re < z; }

		bool operator<=( const CComplex& z) { return re <= z.re; }
		bool operator<=( double z) { return re <= z; }
		bool operator<=( int z) { return re <= z; }

		bool operator>( const CComplex& z) { return re > z.re; }
		bool operator>( double z) { return re > z; }
		bool operator>( int z) { return re > z; }

		bool operator>=( const CComplex& z) { return re >= z.re; }
		bool operator>=( double z) { return re >= z; }
		bool operator>=( int z);


	private:

};

// useful functions...
double Re( const CComplex& a);
double Im( const CComplex& a);
double abs( const CComplex& x );
// |x|^2 = re^2 + im^2 — squared magnitude (no sqrt; useful in tight loops).
inline double absq( const CComplex& x ) { return x.re * x.re + x.im * x.im; }
double arg( const CComplex& x );
CComplex conj( const CComplex& x);
CComplex exp( const CComplex& x );
CComplex sqrt( const CComplex& x );
CComplex tanh( const CComplex& x );
CComplex sinh( const CComplex& x );
CComplex cosh( const CComplex& x );
CComplex cos( const CComplex& x );
CComplex acos( const CComplex& x );
CComplex sin( const CComplex& x );
CComplex asin( const CComplex& x );
CComplex tan( const CComplex& x );
CComplex atan( const CComplex& x );
CComplex asinh( const CComplex& x );
CComplex acosh( const CComplex& x );
CComplex atanh( const CComplex& x );
inline CComplex atan2( const CComplex& y, const CComplex& x) {
	return CComplex(std::atan2(y.re, x.re));
}
CComplex log( const CComplex& x );
CComplex pow( const CComplex& x, int y);
CComplex pow( const CComplex& x, double y);
CComplex pow( const CComplex& x,  const CComplex& y);
// The quotient and the power all of the above use (complex_cmath.cpp, from
// CPython): Smith's method; repeated squaring for a small integral exponent,
// the polar form otherwise.
CComplex cquot( const CComplex& a, const CComplex& b);
// A real divided by a complex, as CPython 3.14+ (_Py_rc_quot): what
// double / CComplex is. Differs from cquot(a + 0i, b) only in zero signs and
// infinities.
CComplex rcquot( double a, const CComplex& b);
// The product with C11 Annex G's recovery of infinities (CPython 3.14+)
CComplex cprod( const CComplex& z, const CComplex& w);
CComplex cpow( const CComplex& a, const CComplex& b);
CComplex Chop( const CComplex& a, double tol=1.e-12);




#endif // CCOMPLEX check