// femm-qt addition (FEMM-MODIFICATIONS.md, item 16): femm's complex arithmetic,
// which ulab's complex arrays use in place of their own formulas, so that an
// array's quotient, abs, exp and sqrt are the solvers' and a script scalar's,
// bit for bit. Defined in femm-qt's common/complex_c.cpp (femm_common, linked
// into micropython_embed); the declarations are repeated here rather than
// putting common/ on ulab's include path, where femm's complex.h would hide the
// system's <complex.h>.
#ifndef FEMM_ULAB_COMPLEX_H
#define FEMM_ULAB_COMPLEX_H

void femm_cquot(double ar, double ai, double br, double bi, double *rr, double *ri);
void femm_cexp(double ar, double ai, double *rr, double *ri);
void femm_csqrt(double ar, double ai, double *rr, double *ri);
double femm_cabs(double ar, double ai);
// item 33: a ** b with a complex operand (CComplex's cpow)
void femm_cpow(double ar, double ai, double br, double bi, double *rr, double *ri);
// item 46: a real divided by a complex (CPython 3.14+'s _Py_rc_quot), and the
// product of two complexes with C11 Annex G's recovery of infinities (_Py_c_prod)
void femm_rcquot(double a, double br, double bi, double *rr, double *ri);
void femm_cprod(double ar, double ai, double br, double bi, double *rr, double *ri);

#endif
