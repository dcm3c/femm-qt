// SPDX-License-Identifier: MIT AND BSD-3-Clause
// Copyright (C) 2026 David Meeker and contributors
// eval_legendre_l is adapted from SciPy 1.18.1 (scipy/special/orthogonal_eval.pxd),
// Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy Developers, BSD-3-Clause;
// see pyfemmlib/scipy/LICENSE.txt.
//
// py_special.cpp -- scipy.special's functions for the embedded Python, computed
// by xsf, the C++ library scipy.special itself is built on (third_party/xsf,
// vendored unmodified at the commit scipy 1.18.1 pins: Cephes, Faddeeva, AMOS,
// Zhang & Jin's specfun). The same code as scipy's, so the same numbers.
//
// The Python side (pyfemmlib/scipy/special.py) does what a numpy ufunc does --
// argument conversion, broadcasting, the result's shape -- and calls
//
//   _sp(name, x)            one argument
//   _sp(name, a, x)         two (a order or parameter, always real)
//   _sp(name, a, b, x)      three, all real (lpmv)
//
// with dense 1-D arrays of equal length (float64 or complex128), getting back a
// 1-D array, or a tuple of arrays for the functions with several results
// (kelvin, sici, shichi, fresnel, ellipj). A complex result is returned when
// the function is complex-valued (hankel1, wofz, kelvin) or any argument is
// complex; a function with no complex form raises TypeError, as scipy's
// ufuncs do ("not supported for the input types").

#include "py_bind.h"
#include "py_special.h"

#include <complex>
#include <cstring>
#include <cmath>

#include "xsf/bessel.h"
#include "xsf/beta.h"
#include "xsf/binom.h"
#include "xsf/digamma.h"
#include "xsf/ellip.h"
#include "xsf/erf.h"
#include "xsf/expint.h"
#include "xsf/fresnel.h"
#include "xsf/gamma.h"
#include "xsf/kelvin.h"
#include "xsf/loggamma.h"
#include "xsf/sici.h"
#include "xsf/struve.h"
#include "xsf/cephes/erfinv.h"
#include "xsf/cephes/expn.h"
#include "xsf/cephes/yn.h"
#include "xsf/hyp2f1.h"
#include "xsf/sph_bessel.h"
#include "xsf/specfun.h"

extern "C" {
#include "py/obj.h"
#include "py/runtime.h"
#include "ndarray.h"
}

namespace {

typedef std::complex<double> cd;
typedef double (*R1)(double);
typedef cd (*C1)(cd);
typedef double (*R2)(double, double);
typedef cd (*C2)(double, cd);

// One argument. cplx_out: the result is complex for a real argument too.
struct Unary { const char *name; R1 r; C1 c; bool cplx_out; };
// Two arguments, the first real. r takes (a, x), c takes (a, complex x).
struct Binary { const char *name; R2 r; C2 c; bool cplx_out; };

int toint(double n) { return (int)n; }

// Cephes' erfinv is ndtri((y + 1) / 2) / sqrt(2), which loses digits as y
// goes to 0 (1e-13 relative at y = 0.001); scipy computes erfinv with Boost.
// One Newton step on erf, which is accurate, restores them.
double erfinv_refined(double y) {
    double x = xsf::cephes::erfinv(y);
    if (std::isfinite(x) && x != 0.0) {
        double d = M_2_SQRTPI * std::exp(-x * x);
        if (d > 0.0) x -= (xsf::erf(x) - y) / d;
    }
    return x;
}
double erfcinv_refined(double y) {
    double x = xsf::cephes::erfcinv(y);
    if (std::isfinite(x) && x != 0.0) {
        double d = -M_2_SQRTPI * std::exp(-x * x);
        if (d < 0.0) x -= (xsf::erfc(x) - y) / d;
    }
    return x;
}

// scipy's eval_legendre for an integer degree (scipy/special/orthogonal_eval.pxd,
// eval_legendre_l, SciPy 1.18.1, BSD-3-Clause; see pyfemmlib/scipy/LICENSE.txt):
// Bonnet's recurrence in the form scipy writes it, and a power series about
// zero for |x| < 1e-5, where the recurrence loses precision. Same operations in
// the same order, so the same bits.
double eval_legendre_l(double nd, double x) {
    long n = (long)nd;
    if (n < 0) n = -n - 1;                      // symmetry
    if (n == 0) return 1.0;
    if (n == 1) return x;
    if (std::fabs(x) < 1e-5) {
        long a = n / 2;
        double d = (a % 2 == 0) ? 1 : -1;
        if (n == 2 * a) d *= -2 / xsf::beta(a + 1, -0.5);
        else d *= 2 * x / xsf::beta(a + 1, 0.5);
        double p = 0;
        for (long kk = 0; kk < a + 1; kk++) {
            p += d;
            d *= -2 * (x * x) * (a - kk) * (2 * n + 1 - 2 * a + 2 * kk) /
                 (double)((n + 1 - 2 * a + 2 * kk) * (n + 2 - 2 * a + 2 * kk));
            if (std::fabs(d) < 1e-20 * std::fabs(p)) break;
        }
        return p;
    }
    double d = x - 1, p = x;
    for (long kk = 0; kk < n - 1; kk++) {
        double k = kk + 1.0;
        d = ((2 * k + 1) / (k + 1)) * (x - 1) * p + (k / (k + 1)) * d;
        p = d + p;
    }
    return p;
}

// eval_legendre's complex argument 0.5*(1-z), as scipy's Cython computes it:
// both constants made complex and multiplied out in full (0.5 * (-inf+0j) is
// -inf+nanj there; std::complex's scalar product would give -inf-0j).
cd half_one_minus(cd z) {
    const double dr = 1.0 - z.real(), di = 0.0 - z.imag();
    return cd(0.5 * dr - 0.0 * di, 0.5 * di + 0.0 * dr);
}

// Spherical Bessel functions as scipy.special gives them: the order is cast to
// an integer (truncated, as numpy's cast is; not finite gives nan), and a
// negative real argument is reflected (DLMF 10.47(v), scipy's use_reflection):
// f(n, -x) times +-1 by the parity of n, negated again for a derivative; k_n
// instead through its complex form. A complex argument is not reflected.
template <class F>
double sph_reflect(double nd, double x, int sign_n_even, bool deriv, F f) {
    if (!std::isfinite(nd)) return std::numeric_limits<double>::quiet_NaN();
    long n = (long)nd;
    if (x >= 0) return f(n, x);
    int s = (n % 2 == 0) ? sign_n_even : -sign_n_even;
    if (deriv) s = -s;
    return f(n, -x) * s;
}
long sph_n(double nd) { return std::isfinite(nd) ? (long)nd : -1; }
double sph_kn_r(double nd, double x, bool deriv) {
    if (!std::isfinite(nd)) return std::numeric_limits<double>::quiet_NaN();
    long n = (long)nd;
    if (x >= 0) return deriv ? xsf::sph_bessel_k_jac(n, x) : xsf::sph_bessel_k(n, x);
    cd z(x, 0.0);
    return (deriv ? xsf::sph_bessel_k_jac(n, z) : xsf::sph_bessel_k(n, z)).real();
}

const Unary kUnary[] = {
    {"erf",     [](double x) { return xsf::erf(x); },     [](cd z) { return xsf::erf(z); }, false},
    {"erfc",    [](double x) { return xsf::erfc(x); },    [](cd z) { return xsf::erfc(z); }, false},
    {"erfcx",   [](double x) { return xsf::erfcx(x); },   [](cd z) { return xsf::erfcx(z); }, false},
    {"erfi",    [](double x) { return xsf::erfi(x); },    [](cd z) { return xsf::erfi(z); }, false},
    {"dawsn",   [](double x) { return xsf::dawsn(x); },   [](cd z) { return xsf::dawsn(z); }, false},
    {"wofz",    nullptr,                                  [](cd z) { return xsf::wofz(z); }, true},
    {"erfinv",  erfinv_refined,  nullptr, false},
    {"erfcinv", erfcinv_refined, nullptr, false},
    {"gamma",   [](double x) { return xsf::gamma(x); },   [](cd z) { return xsf::gamma(z); }, false},
    {"gammaln", [](double x) { return xsf::gammaln(x); }, nullptr, false},
    {"loggamma",[](double x) { return xsf::loggamma(x); },[](cd z) { return xsf::loggamma(z); }, false},
    {"rgamma",  [](double x) { return xsf::rgamma(x); },  [](cd z) { return xsf::rgamma(z); }, false},
    {"psi",     [](double x) { return xsf::digamma(x); }, [](cd z) { return xsf::digamma(z); }, false},
    {"j0",      [](double x) { return xsf::cyl_bessel_j0(x); },  nullptr, false},
    {"j1",      [](double x) { return xsf::cyl_bessel_j1(x); },  nullptr, false},
    {"y0",      [](double x) { return xsf::cyl_bessel_y0(x); },  nullptr, false},
    {"y1",      [](double x) { return xsf::cyl_bessel_y1(x); },  nullptr, false},
    {"i0",      [](double x) { return xsf::cyl_bessel_i0(x); },  nullptr, false},
    {"i0e",     [](double x) { return xsf::cyl_bessel_i0e(x); }, nullptr, false},
    {"i1",      [](double x) { return xsf::cyl_bessel_i1(x); },  nullptr, false},
    {"i1e",     [](double x) { return xsf::cyl_bessel_i1e(x); }, nullptr, false},
    {"k0",      [](double x) { return xsf::cyl_bessel_k0(x); },  nullptr, false},
    {"k0e",     [](double x) { return xsf::cyl_bessel_k0e(x); }, nullptr, false},
    {"k1",      [](double x) { return xsf::cyl_bessel_k1(x); },  nullptr, false},
    {"k1e",     [](double x) { return xsf::cyl_bessel_k1e(x); }, nullptr, false},
    {"ellipk",  [](double m) { return xsf::ellipk(m); },   nullptr, false},
    {"ellipkm1",[](double p) { return xsf::ellipkm1(p); }, nullptr, false},
    {"ellipe",  [](double m) { return xsf::ellipe(m); },   nullptr, false},
    {"ber",     [](double x) { return xsf::ber(x); },  nullptr, false},
    {"bei",     [](double x) { return xsf::bei(x); },  nullptr, false},
    {"ker",     [](double x) { return xsf::ker(x); },  nullptr, false},
    {"kei",     [](double x) { return xsf::kei(x); },  nullptr, false},
    {"berp",    [](double x) { return xsf::berp(x); }, nullptr, false},
    {"beip",    [](double x) { return xsf::beip(x); }, nullptr, false},
    {"kerp",    [](double x) { return xsf::kerp(x); }, nullptr, false},
    {"keip",    [](double x) { return xsf::keip(x); }, nullptr, false},
    {"exp1",    [](double x) { return xsf::exp1(x); }, [](cd z) { return xsf::exp1(z); }, false},
    {"expi",    [](double x) { return xsf::expi(x); }, [](cd z) { return xsf::expi(z); }, false},
};

const Binary kBinary[] = {
    {"jv",   [](double v, double x) { return xsf::cyl_bessel_j(v, x); },  [](double v, cd z) { return xsf::cyl_bessel_j(v, z); }, false},
    {"yv",   [](double v, double x) { return xsf::cyl_bessel_y(v, x); },  [](double v, cd z) { return xsf::cyl_bessel_y(v, z); }, false},
    {"iv",   [](double v, double x) { return xsf::cyl_bessel_i(v, x); },  [](double v, cd z) { return xsf::cyl_bessel_i(v, z); }, false},
    {"kv",   [](double v, double x) { return xsf::cyl_bessel_k(v, x); },  [](double v, cd z) { return xsf::cyl_bessel_k(v, z); }, false},
    {"jve",  [](double v, double x) { return xsf::cyl_bessel_je(v, x); }, [](double v, cd z) { return xsf::cyl_bessel_je(v, z); }, false},
    {"yve",  [](double v, double x) { return xsf::cyl_bessel_ye(v, x); }, [](double v, cd z) { return xsf::cyl_bessel_ye(v, z); }, false},
    {"ive",  [](double v, double x) { return xsf::cyl_bessel_ie(v, x); }, [](double v, cd z) { return xsf::cyl_bessel_ie(v, z); }, false},
    {"kve",  [](double v, double x) { return xsf::cyl_bessel_ke(v, x); }, [](double v, cd z) { return xsf::cyl_bessel_ke(v, z); }, false},
    {"hankel1",  nullptr, [](double v, cd z) { return xsf::cyl_hankel_1(v, z); },  true},
    {"hankel2",  nullptr, [](double v, cd z) { return xsf::cyl_hankel_2(v, z); },  true},
    {"hankel1e", nullptr, [](double v, cd z) { return xsf::cyl_hankel_1e(v, z); }, true},
    {"hankel2e", nullptr, [](double v, cd z) { return xsf::cyl_hankel_2e(v, z); }, true},
    {"yn",   [](double n, double x) { return xsf::cephes::yn(toint(n), x); }, nullptr, false},
    // K_n through AMOS's K_v, as scipy's kn computes it (it equals scipy.special.kv
    // there to the bit). cephes::kn's power series, used up to x = 9.55, loses
    // seven digits near that end: K_0(9.507) came out 5e-9 relative off Boost's
    // value (SpecialDataTest, the Boost bessel_k_int set).
    {"kn",   [](double n, double x) { return xsf::cyl_bessel_k((double)toint(n), x); }, nullptr, false},
    {"expn", [](double n, double x) { return xsf::cephes::expn(toint(n), x); }, nullptr, false},
    {"struve",    [](double v, double x) { return xsf::struve_h(v, x); }, nullptr, false},
    {"modstruve", [](double v, double x) { return xsf::struve_l(v, x); }, nullptr, false},
    {"beta",      [](double a, double b) { return xsf::beta(a, b); },     nullptr, false},
    {"betaln",    [](double a, double b) { return xsf::betaln(a, b); },   nullptr, false},
    {"binom",     [](double n, double k) { return xsf::binom(n, k); },    nullptr, false},
    {"ellipkinc", [](double p, double m) { return xsf::ellipkinc(p, m); }, nullptr, false},
    {"ellipeinc", [](double p, double m) { return xsf::ellipeinc(p, m); }, nullptr, false},
    {"gammainc",  [](double a, double x) { return xsf::gammainc(a, x); },  nullptr, false},
    {"gammaincc", [](double a, double x) { return xsf::gammaincc(a, x); }, nullptr, false},
    // Spherical Bessel functions and their derivatives (sph_bessel.h)
    {"spherical_jn",   [](double n, double x) { return sph_reflect(n, x, +1, false, [](long k, double t) { return xsf::sph_bessel_j(k, t); }); },
                       [](double n, cd z) { return xsf::sph_bessel_j(sph_n(n), z); }, false},
    {"spherical_jn_d", [](double n, double x) { return sph_reflect(n, x, +1, true, [](long k, double t) { return xsf::sph_bessel_j_jac(k, t); }); },
                       [](double n, cd z) { return xsf::sph_bessel_j_jac(sph_n(n), z); }, false},
    {"spherical_yn",   [](double n, double x) { return sph_reflect(n, x, -1, false, [](long k, double t) { return xsf::sph_bessel_y(k, t); }); },
                       [](double n, cd z) { return xsf::sph_bessel_y(sph_n(n), z); }, false},
    {"spherical_yn_d", [](double n, double x) { return sph_reflect(n, x, -1, true, [](long k, double t) { return xsf::sph_bessel_y_jac(k, t); }); },
                       [](double n, cd z) { return xsf::sph_bessel_y_jac(sph_n(n), z); }, false},
    {"spherical_in",   [](double n, double x) { return sph_reflect(n, x, +1, false, [](long k, double t) { return xsf::sph_bessel_i(k, t); }); },
                       [](double n, cd z) { return xsf::sph_bessel_i(sph_n(n), z); }, false},
    {"spherical_in_d", [](double n, double x) { return sph_reflect(n, x, +1, true, [](long k, double t) { return xsf::sph_bessel_i_jac(k, t); }); },
                       [](double n, cd z) { return xsf::sph_bessel_i_jac(sph_n(n), z); }, false},
    {"spherical_kn",   [](double n, double x) { return sph_kn_r(n, x, false); },
                       [](double n, cd z) { return xsf::sph_bessel_k(sph_n(n), z); }, false},
    {"spherical_kn_d", [](double n, double x) { return sph_kn_r(n, x, true); },
                       [](double n, cd z) { return xsf::sph_bessel_k_jac(sph_n(n), z); }, false},
    // Legendre P_n: an integer degree by scipy's recurrence; any other degree,
    // or a complex argument, through hyp2f1(-n, n + 1; 1; (1 - x) / 2) as
    // scipy's eval_legendre does. special.py picks one, as scipy's loops do.
    {"eval_legendre_l", eval_legendre_l, nullptr, false},
    {"eval_legendre_d", [](double n, double x) { return xsf::hyp2f1(-n, n + 1, 1.0, 0.5 * (1 - x)); },
                        [](double n, cd z) { return xsf::hyp2f1(-n, n + 1, 1.0, half_one_minus(z)); }, false},
};

// Three real arguments.
typedef double (*R3)(double, double, double);
struct Ternary { const char *name; R3 r; };
const Ternary kTernary[] = {
    {"lpmv", [](double m, double v, double x) { return xsf::pmv(m, v, x); }},
};

ndarray_obj_t *arg_array(mp_obj_t o, bool cplx) {
    if (!mp_obj_is_type(o, &ulab_ndarray_type))
        mp_raise_TypeError(MP_ERROR_TEXT("_sp: arguments must be ndarrays"));
    ndarray_obj_t *a = (ndarray_obj_t *)MP_OBJ_TO_PTR(o);
    uint8_t want = cplx ? NDARRAY_COMPLEX : NDARRAY_FLOAT;
    // a dense copy in the wanted type, whatever the strides
    return a->dtype == want ? ndarray_copy_view(a) : ndarray_copy_view_convert_type(a, want);
}

bool is_cplx(mp_obj_t o) {
    return mp_obj_is_type(o, &ulab_ndarray_type) &&
           ((ndarray_obj_t *)MP_OBJ_TO_PTR(o))->dtype == NDARRAY_COMPLEX;
}

[[noreturn]] void unsupported(const char *name) {
    mp_raise_msg_varg(&mp_type_TypeError,
                      MP_ERROR_TEXT("ufunc '%s' not supported for the input types"), name);
}

ndarray_obj_t *new1(size_t n, bool cplx) {
    return ndarray_new_linear_array(n, cplx ? NDARRAY_COMPLEX : NDARRAY_FLOAT);
}
double *dp(ndarray_obj_t *a) { return (double *)a->array; }
cd *cp(ndarray_obj_t *a) { return (cd *)a->array; }

mp_obj_t tuple_of(ndarray_obj_t **a, size_t n) {
    mp_obj_t t[4];
    for (size_t i = 0; i < n; i++) t[i] = MP_OBJ_FROM_PTR(a[i]);
    return mp_obj_new_tuple(n, t);
}

// The functions with several results.
mp_obj_t multi(const char *name, size_t n_args, const mp_obj_t *args, bool *found) {
    *found = true;
    if (n_args == 2) {
        bool cplx = is_cplx(args[1]);
        if (!strcmp(name, "kelvin")) {
            if (cplx) unsupported(name);
            ndarray_obj_t *x = arg_array(args[1], false), *o[4];
            for (int k = 0; k < 4; k++) o[k] = new1(x->len, true);
            for (size_t i = 0; i < x->len; i++)
                xsf::kelvin(dp(x)[i], cp(o[0])[i], cp(o[1])[i], cp(o[2])[i], cp(o[3])[i]);
            return tuple_of(o, 4);
        }
        int which = !strcmp(name, "sici") ? 1 : !strcmp(name, "shichi") ? 2 : !strcmp(name, "fresnel") ? 3 : 0;
        if (which) {
            ndarray_obj_t *x = arg_array(args[1], cplx), *o[2] = { new1(x->len, cplx), new1(x->len, cplx) };
            for (size_t i = 0; i < x->len; i++) {
                if (cplx) {
                    cd &a = cp(o[0])[i], &b = cp(o[1])[i];
                    if (which == 1) xsf::sici(cp(x)[i], a, b);
                    else if (which == 2) xsf::shichi(cp(x)[i], a, b);
                    else xsf::fresnel(cp(x)[i], a, b);
                } else {
                    double &a = dp(o[0])[i], &b = dp(o[1])[i];
                    if (which == 1) xsf::sici(dp(x)[i], a, b);
                    else if (which == 2) xsf::shichi(dp(x)[i], a, b);
                    else xsf::fresnel(dp(x)[i], a, b);
                }
            }
            return tuple_of(o, 2);
        }
    } else if (n_args == 3 && !strcmp(name, "ellipj")) {
        if (is_cplx(args[1]) || is_cplx(args[2])) unsupported(name);
        ndarray_obj_t *u = arg_array(args[1], false), *m = arg_array(args[2], false), *o[4];
        if (u->len != m->len) mp_raise_ValueError(MP_ERROR_TEXT("_sp: arguments differ in length"));
        for (int k = 0; k < 4; k++) o[k] = new1(u->len, false);
        for (size_t i = 0; i < u->len; i++)
            xsf::ellipj(dp(u)[i], dp(m)[i], dp(o[0])[i], dp(o[1])[i], dp(o[2])[i], dp(o[3])[i]);
        return tuple_of(o, 4);
    }
    *found = false;
    return mp_const_none;
}

mp_obj_t sp_call(size_t n_args, const mp_obj_t *args) {
    const char *name = mp_obj_str_get_str(args[0]);
    bool found;
    mp_obj_t r = multi(name, n_args, args, &found);
    if (found) return r;
    if (n_args == 2) {
        for (const auto &e : kUnary) {
            if (strcmp(e.name, name)) continue;
            bool cin = is_cplx(args[1]);
            if (cin && !e.c) unsupported(name);
            bool cout = cin || e.cplx_out;
            ndarray_obj_t *x = arg_array(args[1], cout), *o = new1(x->len, cout);
            if (cout)
                for (size_t i = 0; i < x->len; i++) cp(o)[i] = e.c(cp(x)[i]);
            else
                for (size_t i = 0; i < x->len; i++) dp(o)[i] = e.r(dp(x)[i]);
            return MP_OBJ_FROM_PTR(o);
        }
    } else if (n_args == 3) {
        for (const auto &e : kBinary) {
            if (strcmp(e.name, name)) continue;
            if (is_cplx(args[1])) unsupported(name);
            bool cin = is_cplx(args[2]);
            if (cin && !e.c) unsupported(name);
            bool cout = cin || e.cplx_out;
            ndarray_obj_t *a = arg_array(args[1], false), *x = arg_array(args[2], cout);
            if (a->len != x->len) mp_raise_ValueError(MP_ERROR_TEXT("_sp: arguments differ in length"));
            ndarray_obj_t *o = new1(x->len, cout);
            if (cout)
                for (size_t i = 0; i < x->len; i++) cp(o)[i] = e.c(dp(a)[i], cp(x)[i]);
            else
                for (size_t i = 0; i < x->len; i++) dp(o)[i] = e.r(dp(a)[i], dp(x)[i]);
            return MP_OBJ_FROM_PTR(o);
        }
    } else if (n_args == 4) {
        for (const auto &e : kTernary) {
            if (strcmp(e.name, name)) continue;
            if (is_cplx(args[1]) || is_cplx(args[2]) || is_cplx(args[3])) unsupported(name);
            ndarray_obj_t *a = arg_array(args[1], false), *b = arg_array(args[2], false),
                          *x = arg_array(args[3], false);
            if (a->len != x->len || b->len != x->len)
                mp_raise_ValueError(MP_ERROR_TEXT("_sp: arguments differ in length"));
            ndarray_obj_t *o = new1(x->len, false);
            for (size_t i = 0; i < x->len; i++) dp(o)[i] = e.r(dp(a)[i], dp(b)[i], dp(x)[i]);
            return MP_OBJ_FROM_PTR(o);
        }
    }
    mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("_sp: no function '%s' taking %d arguments"),
                      name, (int)n_args - 1);
}

}  // namespace

void register_special() {
    femm_py::femm_module.def_raw("_sp", 2, 4, sp_call);
}
