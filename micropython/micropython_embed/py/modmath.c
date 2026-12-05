/*
 * This file is part of the MicroPython project, http://micropython.org/
 *
 * The MIT License (MIT)
 *
 * Copyright (c) 2013-2017 Damien P. George
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in
 * all copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
 * THE SOFTWARE.
 */

#include "py/builtin.h"
#include "py/runtime.h"

#if MICROPY_PY_BUILTINS_FLOAT && MICROPY_PY_MATH

#include <math.h>

// M_PI is not part of the math.h standard and may not be defined
// And by defining our own we can ensure it uses the correct const format.
#define MP_PI MICROPY_FLOAT_CONST(3.14159265358979323846)
#define MP_PI_4 MICROPY_FLOAT_CONST(0.78539816339744830962)
#define MP_3_PI_4 MICROPY_FLOAT_CONST(2.35619449019234492885)

#include <limits.h>  // FEMM patch 21: INT_MAX and INT_MIN, for ldexp
#include "py/objint.h"  // FEMM patch 21: mp_obj_int_sign, femm_int_bit_length

static MP_NORETURN void math_error(void) {
    mp_raise_ValueError(MP_ERROR_TEXT("math domain error"));
}

// FEMM patch 21: every argument of these functions as CPython converts it:
// an int too big for a float is an OverflowError ("int too large to convert
// to float"), where MicroPython took it as inf -- so math.dist, hypot, fsum
// and sumprod with 10**400 gave inf. (log, log2 and log10 take such an int
// exactly, before converting.)
static mp_float_t femm_math_get_float(mp_obj_t o) {
    mp_float_t f = mp_obj_get_float(o);
    if (isinf(f) && mp_obj_is_int(o)) {
        mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("int too large to convert to float"));
    }
    return f;
}
#define mp_obj_get_float femm_math_get_float

// FEMM patch 21: CPython's error rules (Modules/mathmodule.c, math_1 and
// math_2). A nan from a number is a ValueError; an infinity from a finite
// number is an OverflowError where the function can overflow (exp, expm1,
// cosh, sinh, pow, ...) and a ValueError where it is a singularity (log(0),
// atanh(1)). MicroPython raised ValueError "math domain error" for both, so
// math.exp(1000) was a domain error. The ValueError carries CPython's message
// naming the argument where CPython's has one.
static MP_NORETURN void femm_math_overflow(void) {
    mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("math range error"));
}

static MP_NORETURN void femm_math_domain(mp_rom_error_text_t fmt, mp_float_t x) {
    if (fmt == NULL) {
        math_error();
    }
    vstr_t vstr;
    mp_print_t print;
    vstr_init_print(&vstr, 16, &print);
    mp_obj_print_helper(&print, mp_obj_new_float(x), PRINT_REPR);
    mp_raise_msg_varg(&mp_type_ValueError, fmt, vstr_null_terminated_str(&vstr));
}

static mp_obj_t math_generic_1(mp_obj_t x_obj, mp_float_t (*f)(mp_float_t), bool can_overflow, mp_rom_error_text_t err) {
    mp_float_t x = mp_obj_get_float(x_obj);
    mp_float_t ans = f(x);
    if (isnan(ans) && !isnan(x)) {
        femm_math_domain(err, x);
    }
    if (isinf(ans) && isfinite(x)) {
        if (can_overflow) {
            femm_math_overflow();
        }
        femm_math_domain(err, x);
    }
    return mp_obj_new_float(ans);
}

static mp_obj_t math_generic_2(mp_obj_t x_obj, mp_obj_t y_obj, mp_float_t (*f)(mp_float_t, mp_float_t)) {
    mp_float_t x = mp_obj_get_float(x_obj);
    mp_float_t y = mp_obj_get_float(y_obj);
    mp_float_t ans = f(x, y);
    if (isnan(ans) && !isnan(x) && !isnan(y)) {
        math_error();
    }
    if (isinf(ans) && isfinite(x) && isfinite(y)) {
        femm_math_overflow();
    }
    return mp_obj_new_float(ans);
}

#define MATH_FUN_1(py_name, c_name) \
    static mp_obj_t mp_math_##py_name(mp_obj_t x_obj) { \
        return math_generic_1(x_obj, MICROPY_FLOAT_C_FUN(c_name), false, NULL); \
    } \
    static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_##py_name##_obj, mp_math_##py_name);

// FEMM patch 21: one that can overflow, or whose domain error names its
// argument as CPython's does
#define MATH_FUN_1_EX(py_name, c_name, can_overflow, err) \
    static mp_obj_t mp_math_##py_name(mp_obj_t x_obj) { \
        return math_generic_1(x_obj, MICROPY_FLOAT_C_FUN(c_name), can_overflow, err); \
    } \
    static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_##py_name##_obj, mp_math_##py_name);

#define MATH_FUN_1_TO_BOOL(py_name, c_name) \
    static mp_obj_t mp_math_##py_name(mp_obj_t x_obj) { return mp_obj_new_bool(c_name(mp_obj_get_float(x_obj))); } \
    static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_##py_name##_obj, mp_math_##py_name);

#define MATH_FUN_1_TO_INT(py_name, c_name) \
    static mp_obj_t mp_math_##py_name(mp_obj_t x_obj) { return mp_obj_new_int_from_float(MICROPY_FLOAT_C_FUN(c_name)(mp_obj_get_float(x_obj))); } \
    static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_##py_name##_obj, mp_math_##py_name);

#define MATH_FUN_2(py_name, c_name) \
    static mp_obj_t mp_math_##py_name(mp_obj_t x_obj, mp_obj_t y_obj) { \
        return math_generic_2(x_obj, y_obj, MICROPY_FLOAT_C_FUN(c_name)); \
    } \
    static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_##py_name##_obj, mp_math_##py_name);

#define MATH_FUN_2_FLT_INT(py_name, c_name) \
    static mp_obj_t mp_math_##py_name(mp_obj_t x_obj, mp_obj_t y_obj) { \
        return mp_obj_new_float(MICROPY_FLOAT_C_FUN(c_name)(mp_obj_get_float(x_obj), mp_obj_get_int(y_obj))); \
    } \
    static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_##py_name##_obj, mp_math_##py_name);

#if MP_NEED_LOG2
#undef log2
#undef log2f
// 1.442695040888963407354163704 is 1/_M_LN2
mp_float_t MICROPY_FLOAT_C_FUN(log2)(mp_float_t x) {
    return MICROPY_FLOAT_C_FUN(log)(x) * MICROPY_FLOAT_CONST(1.442695040888963407354163704);
}
#endif

// sqrt(x): returns the square root of x
// FEMM patch 21: CPython's overflow flags and messages on each of these
MATH_FUN_1_EX(sqrt, sqrt, false, MP_ERROR_TEXT("expected a nonnegative input, got %s"))
// pow(x, y): returns x to the power of y
// FEMM patch 21: CPython's math.pow (math_pow_impl): its IEEE specials, and
// for finite operands a nan is a ValueError (a negative base to a
// non-integer power), an infinity from a zero base a ValueError (division by
// zero) and any other infinity an OverflowError. MicroPython raised
// ValueError for an overflow.
static mp_obj_t mp_math_pow(mp_obj_t x_obj, mp_obj_t y_obj) {
    mp_float_t x = mp_obj_get_float(x_obj), y = mp_obj_get_float(y_obj), r;
    if (!isfinite(x) || !isfinite(y)) {
        if (isnan(x)) {
            r = y == 0 ? MICROPY_FLOAT_CONST(1.0) : x;
        } else if (isnan(y)) {
            r = x == 1 ? MICROPY_FLOAT_CONST(1.0) : y;
        } else if (isinf(x)) {
            bool odd_y = isfinite(y) && MICROPY_FLOAT_C_FUN(fmod)(MICROPY_FLOAT_C_FUN(fabs)(y), 2) == 1;
            if (y > 0) {
                r = odd_y ? x : MICROPY_FLOAT_C_FUN(fabs)(x);
            } else if (y == 0) {
                r = MICROPY_FLOAT_CONST(1.0);
            } else {
                r = odd_y ? MICROPY_FLOAT_C_FUN(copysign)(0, x) : MICROPY_FLOAT_CONST(0.0);
            }
        } else {
            mp_float_t ax = MICROPY_FLOAT_C_FUN(fabs)(x);
            if (ax == 1) {
                r = MICROPY_FLOAT_CONST(1.0);
            } else if (y > 0 && ax > 1) {
                r = y;
            } else if (y < 0 && ax < 1) {
                r = -y;
            } else {
                r = MICROPY_FLOAT_CONST(0.0);
            }
        }
        return mp_obj_new_float(r);
    }
    r = MICROPY_FLOAT_C_FUN(pow)(x, y);
    if (isnan(r)) {
        math_error();
    }
    if (isinf(r)) {
        if (x == 0) {
            math_error();
        }
        femm_math_overflow();
    }
    return mp_obj_new_float(r);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_pow_obj, mp_math_pow);
// exp(x)
MATH_FUN_1_EX(exp, exp, true, NULL)
#if MICROPY_PY_MATH_SPECIAL_FUNCTIONS
// expm1(x)
MATH_FUN_1_EX(expm1, expm1, true, NULL)
// (log2 and log10 are below with log: FEMM patch 21)
// cosh(x)
MATH_FUN_1_EX(cosh, cosh, true, NULL)
// sinh(x)
MATH_FUN_1_EX(sinh, sinh, true, NULL)
// tanh(x)
MATH_FUN_1(tanh, tanh)
// acosh(x)
MATH_FUN_1_EX(acosh, acosh, false, MP_ERROR_TEXT("expected argument value not less than 1, got %s"))
// asinh(x)
MATH_FUN_1(asinh, asinh)
// atanh(x)
MATH_FUN_1_EX(atanh, atanh, false, MP_ERROR_TEXT("expected a number between -1 and 1, got %s"))
#endif
// cos(x)
MATH_FUN_1_EX(cos, cos, false, MP_ERROR_TEXT("expected a finite input, got %s"))
// sin(x)
MATH_FUN_1_EX(sin, sin, false, MP_ERROR_TEXT("expected a finite input, got %s"))
// tan(x)
MATH_FUN_1_EX(tan, tan, false, MP_ERROR_TEXT("expected a finite input, got %s"))
// acos(x)
MATH_FUN_1_EX(acos, acos, false, MP_ERROR_TEXT("expected a number in range from -1 up to 1, got %s"))
// asin(x)
MATH_FUN_1_EX(asin, asin, false, MP_ERROR_TEXT("expected a number in range from -1 up to 1, got %s"))
// atan(x)
MATH_FUN_1(atan, atan)
// atan2(y, x)
#if MICROPY_PY_MATH_ATAN2_FIX_INFNAN
mp_float_t atan2_func(mp_float_t x, mp_float_t y) {
    if (isinf(x) && isinf(y)) {
        return copysign(y < 0 ? MP_3_PI_4 : MP_PI_4, x);
    }
    return atan2(x, y);
}
MATH_FUN_2(atan2, atan2_func)
#else
MATH_FUN_2(atan2, atan2)
#endif
// ceil(x)
MATH_FUN_1_TO_INT(ceil, ceil)
// copysign(x, y)
static mp_float_t MICROPY_FLOAT_C_FUN(copysign_func)(mp_float_t x, mp_float_t y) {
    #if MICROPY_PY_MATH_COPYSIGN_FIX_NAN
    if (isnan(y)) {
        y = 0.0;
    }
    #endif
    return MICROPY_FLOAT_C_FUN(copysign)(x, y);
}
MATH_FUN_2(copysign, copysign_func)
// fabs(x)
static mp_float_t MICROPY_FLOAT_C_FUN(fabs_func)(mp_float_t x) {
    return MICROPY_FLOAT_C_FUN(fabs)(x);
}
MATH_FUN_1(fabs, fabs_func)
// floor(x)
MATH_FUN_1_TO_INT(floor, floor) // TODO: delegate to x.__floor__() if x is not a float
// fmod(x, y)
#if MICROPY_PY_MATH_FMOD_FIX_INFNAN
mp_float_t fmod_func(mp_float_t x, mp_float_t y) {
    return (!isinf(x) && isinf(y)) ? x : fmod(x, y);
}
MATH_FUN_2(fmod, fmod_func)
#else
MATH_FUN_2(fmod, fmod)
#endif
// isfinite(x)
MATH_FUN_1_TO_BOOL(isfinite, isfinite)
// isinf(x)
MATH_FUN_1_TO_BOOL(isinf, isinf)
// isnan(x)
MATH_FUN_1_TO_BOOL(isnan, isnan)
// trunc(x)
MATH_FUN_1_TO_INT(trunc, trunc)
// ldexp(x, exp)
// FEMM patch 21: CPython's (math_ldexp_impl). The exponent is any int, a
// huge one clamped (so ldexp(inf, -10**20) is inf, where converting it to a C
// int raised OverflowError); zeros, infinities and nans come back unchanged;
// an infinite result from a finite x is an OverflowError (it was inf); and a
// float exponent is a TypeError, as CPython's.
static mp_obj_t mp_math_ldexp(mp_obj_t x_obj, mp_obj_t i_obj) {
    mp_float_t x = mp_obj_get_float(x_obj);
    if (!mp_obj_is_int(i_obj) && !mp_obj_is_bool(i_obj)) {
        mp_raise_TypeError(MP_ERROR_TEXT("Expected an int as second argument to ldexp."));
    }
    mp_int_t e;
    if (mp_obj_is_bool(i_obj)) {
        e = i_obj == mp_const_true;
    } else if (mp_obj_is_small_int(i_obj)) {
        e = MP_OBJ_SMALL_INT_VALUE(i_obj);
    } else {
        e = mp_obj_int_sign(i_obj) < 0 ? -(mp_int_t)INT_MAX - 2 : (mp_int_t)INT_MAX + 1;
    }
    if (x == 0 || !isfinite(x)) {
        return mp_obj_new_float(x);
    }
    if (e > INT_MAX) {
        femm_math_overflow();
    }
    if (e < INT_MIN) {
        return mp_obj_new_float(MICROPY_FLOAT_C_FUN(copysign)(0, x));
    }
    mp_float_t r = MICROPY_FLOAT_C_FUN(ldexp)(x, (int)e);
    if (isinf(r)) {
        femm_math_overflow();
    }
    return mp_obj_new_float(r);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_ldexp_obj, mp_math_ldexp);
#if MICROPY_PY_MATH_SPECIAL_FUNCTIONS
// erf(x): return the error function of x
MATH_FUN_1(erf, erf)
// erfc(x): return the complementary error function of x
MATH_FUN_1(erfc, erfc)
// FEMM patch 21: gamma and lgamma are CPython's (Modules/mathmodule.c,
// m_tgamma and m_lgamma: Lanczos' approximation, with N = 13 and g =
// 6.024680040776729583740234375, and CPython's error cases), not the C
// library's. MinGW's lgamma was 6144 ulp from the true value near its zeros
// and refused a subnormal argument; its gamma refused a large negative
// non-integer (CPython: -0.0, an underflow) and lost several ulp. CPython's
// code, so its answers to the bit wherever exp, log, pow, sin and cos agree;
// the Python Software Foundation License, as patch 18's other ports.
static int femm_gamma_errno;   // 0, or the EDOM / ERANGE of CPython's code
#define FEMM_EDOM 1
#define FEMM_ERANGE 2
#define FEMM_LANCZOS_N 13
static const double femm_lanczos_g = 6.024680040776729583740234375;
static const double femm_lanczos_g_minus_half = 5.524680040776729583740234375;
static const double femm_lanczos_num_coeffs[FEMM_LANCZOS_N] = {
    23531376880.410759688572007674451636754734846804940,
    42919803642.649098768957899047001988850926355848959,
    35711959237.355668049440185451547166705960488635843,
    17921034426.037209699919755754458931112671403265390,
    6039542586.3520280050642916443072979210699388420708,
    1439720407.3117216736632230727949123939715485786772,
    248874557.86205415651146038641322942321632125127801,
    31426415.585400194380614231628318205362874684987640,
    2876370.6289353724412254090516208496135991145378768,
    186056.26539522349504029498971604569928220784236328,
    8071.6720023658162106380029022722506138218516325024,
    210.82427775157934587250973392071336271166969580291,
    2.5066282746310002701649081771338373386264310793408
};
static const double femm_lanczos_den_coeffs[FEMM_LANCZOS_N] = {
    0.0, 39916800.0, 120543840.0, 150917976.0, 105258076.0, 45995730.0,
    13339535.0, 2637558.0, 357423.0, 32670.0, 1925.0, 66.0, 1.0};
#define FEMM_NGAMMA_INTEGRAL 23
static const double femm_gamma_integral[FEMM_NGAMMA_INTEGRAL] = {
    1.0, 1.0, 2.0, 6.0, 24.0, 120.0, 720.0, 5040.0, 40320.0, 362880.0,
    3628800.0, 39916800.0, 479001600.0, 6227020800.0, 87178291200.0,
    1307674368000.0, 20922789888000.0, 355687428096000.0,
    6402373705728000.0, 121645100408832000.0, 2432902008176640000.0,
    51090942171709440000.0, 1124000727777607680000.0,
};
static const double femm_pi = 3.141592653589793238462643383279502884197;
static const double femm_logpi = 1.144729885849400174143427351353058711647;

static double femm_sinpi(double x) {
    double y, r;
    int n;
    y = fmod(fabs(x), 2.0);
    n = (int)round(2.0 * y);
    switch (n) {
        case 0:
            r = sin(femm_pi * y);
            break;
        case 1:
            r = cos(femm_pi * (y - 0.5));
            break;
        case 2:
            r = sin(femm_pi * (1.0 - y));
            break;
        case 3:
            r = -cos(femm_pi * (y - 1.5));
            break;
        default:
            r = sin(femm_pi * (y - 2.0));
            break;
    }
    return copysign(1.0, x) * r;
}

static double femm_lanczos_sum(double x) {
    double num = 0.0, den = 0.0;
    int i;
    if (x < 5.0) {
        for (i = FEMM_LANCZOS_N; --i >= 0;) {
            num = num * x + femm_lanczos_num_coeffs[i];
            den = den * x + femm_lanczos_den_coeffs[i];
        }
    } else {
        for (i = 0; i < FEMM_LANCZOS_N; i++) {
            num = num / x + femm_lanczos_num_coeffs[i];
            den = den / x + femm_lanczos_den_coeffs[i];
        }
    }
    return num / den;
}

static double femm_tgamma(double x) {
    double absx, r, y, z, sqrtpow;
    if (!isfinite(x)) {
        if (isnan(x) || x > 0.0) {
            return x;
        }
        femm_gamma_errno = FEMM_EDOM;
        return NAN;
    }
    if (x == 0.0) {
        femm_gamma_errno = FEMM_EDOM;
        return copysign(INFINITY, x);
    }
    if (x == floor(x)) {
        if (x < 0.0) {
            femm_gamma_errno = FEMM_EDOM;
            return NAN;
        }
        if (x <= FEMM_NGAMMA_INTEGRAL) {
            return femm_gamma_integral[(int)x - 1];
        }
    }
    absx = fabs(x);
    if (absx < 1e-20) {
        r = 1.0 / x;
        if (isinf(r)) {
            femm_gamma_errno = FEMM_ERANGE;
        }
        return r;
    }
    if (absx > 200.0) {
        if (x < 0.0) {
            return 0.0 / femm_sinpi(x);
        }
        femm_gamma_errno = FEMM_ERANGE;
        return INFINITY;
    }
    y = absx + femm_lanczos_g_minus_half;
    if (absx > femm_lanczos_g_minus_half) {
        double q = y - absx;
        z = q - femm_lanczos_g_minus_half;
    } else {
        double q = y - femm_lanczos_g_minus_half;
        z = q - absx;
    }
    z = z * femm_lanczos_g / y;
    if (x < 0.0) {
        r = -femm_pi / femm_sinpi(absx) / absx * exp(y) / femm_lanczos_sum(absx);
        r -= z * r;
        if (absx < 140.0) {
            r /= pow(y, absx - 0.5);
        } else {
            sqrtpow = pow(y, absx / 2.0 - 0.25);
            r /= sqrtpow;
            r /= sqrtpow;
        }
    } else {
        r = femm_lanczos_sum(absx) / exp(y);
        r += z * r;
        if (absx < 140.0) {
            r *= pow(y, absx - 0.5);
        } else {
            sqrtpow = pow(y, absx / 2.0 - 0.25);
            r *= sqrtpow;
            r *= sqrtpow;
        }
    }
    if (isinf(r)) {
        femm_gamma_errno = FEMM_ERANGE;
    }
    return r;
}

static double femm_lgamma(double x) {
    double r, absx;
    if (!isfinite(x)) {
        if (isnan(x)) {
            return x;
        }
        return INFINITY;
    }
    if (x == floor(x) && x <= 2.0) {
        if (x <= 0.0) {
            femm_gamma_errno = FEMM_EDOM;
            return INFINITY;
        }
        return 0.0;
    }
    absx = fabs(x);
    if (absx < 1e-20) {
        return -log(absx);
    }
    r = log(femm_lanczos_sum(absx)) - femm_lanczos_g;
    r += (absx - 0.5) * (log(absx + femm_lanczos_g - 0.5) - 1);
    if (x < 0.0) {
        r = femm_logpi - log(fabs(femm_sinpi(absx))) - log(absx) - r;
    }
    if (isinf(r)) {
        femm_gamma_errno = FEMM_ERANGE;
    }
    return r;
}

// CPython's math_1a with is_error: EDOM is a ValueError naming the argument;
// ERANGE an OverflowError unless the result is small (an underflow, which is
// not an error)
static mp_obj_t femm_gamma_call(mp_obj_t x_obj, double (*f)(double)) {
    mp_float_t x = mp_obj_get_float(x_obj);
    femm_gamma_errno = 0;
    mp_float_t r = f(x);
    if (femm_gamma_errno == FEMM_EDOM) {
        femm_math_domain(MP_ERROR_TEXT("expected a noninteger or positive integer, got %s"), x);
    }
    if (femm_gamma_errno == FEMM_ERANGE && MICROPY_FLOAT_C_FUN(fabs)(r) >= MICROPY_FLOAT_CONST(1.5)) {
        femm_math_overflow();
    }
    return mp_obj_new_float(r);
}
// gamma(x): return the gamma function of x
static mp_obj_t mp_math_gamma(mp_obj_t x_obj) {
    return femm_gamma_call(x_obj, femm_tgamma);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_gamma_obj, mp_math_gamma);
// lgamma(x): return the natural logarithm of the gamma function of x
static mp_obj_t mp_math_lgamma(mp_obj_t x_obj) {
    return femm_gamma_call(x_obj, femm_lgamma);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_lgamma_obj, mp_math_lgamma);
#endif
// TODO: fsum

#if MICROPY_PY_MATH_ISCLOSE
static mp_obj_t mp_math_isclose(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    enum { ARG_rel_tol, ARG_abs_tol };
    static const mp_arg_t allowed_args[] = {
        {MP_QSTR_rel_tol, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_obj = MP_OBJ_NULL}},
        {MP_QSTR_abs_tol, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_obj = MP_OBJ_NEW_SMALL_INT(0)}},
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all(n_args - 2, pos_args + 2, kw_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);
    const mp_float_t a = mp_obj_get_float(pos_args[0]);
    const mp_float_t b = mp_obj_get_float(pos_args[1]);
    const mp_float_t rel_tol = args[ARG_rel_tol].u_obj == MP_OBJ_NULL
        ? (mp_float_t)1e-9 : mp_obj_get_float(args[ARG_rel_tol].u_obj);
    const mp_float_t abs_tol = mp_obj_get_float(args[ARG_abs_tol].u_obj);
    if (rel_tol < (mp_float_t)0.0 || abs_tol < (mp_float_t)0.0) {
        math_error();
    }
    if (a == b) {
        return mp_const_true;
    }
    const mp_float_t difference = MICROPY_FLOAT_C_FUN(fabs)(a - b);
    if (isinf(difference)) { // Either a or b is inf
        return mp_const_false;
    }
    if ((difference <= abs_tol) ||
        (difference <= MICROPY_FLOAT_C_FUN(fabs)(rel_tol * a)) ||
        (difference <= MICROPY_FLOAT_C_FUN(fabs)(rel_tol * b))) {
        return mp_const_true;
    }
    return mp_const_false;
}
MP_DEFINE_CONST_FUN_OBJ_KW(mp_math_isclose_obj, 2, mp_math_isclose);
#endif

// Function that takes a variable number of arguments

// FEMM patch 21: log, log2 and log10 as CPython's (loghelper, m_log): an int
// is taken as itself, not as a float -- one too big for a float (10**400) has
// its logarithm computed from its top bits and its length (CPython's
// _PyLong_Frexp, then fma(log(2), e, log(m))), where it gave inf or nan; a
// zero or negative int is a ValueError. For a float, a zero or negative is a
// ValueError naming the argument, log(inf) is inf and log(nan) nan.
// log(x, base) is log(x) / log(base) by float division (base 1: a
// ZeroDivisionError, CPython's "division by zero").

// x, a positive int, as m * 2**e with 0.5 <= m < 1 rounded to nearest-even
// from all of x's bits (the low bits folded into a sticky bit before the one
// rounding, as _PyLong_Frexp does)
static mp_float_t femm_int_frexp(mp_obj_t x, mp_int_t *e) {
    size_t n = femm_int_bit_length(x);
    if (n <= 53) {
        int k;
        mp_float_t m = MICROPY_FLOAT_C_FUN(frexp)(mp_obj_get_float(x), &k);
        *e = k;
        return m;
    }
    mp_int_t shift = (mp_int_t)n - 55;
    mp_obj_t sh = MP_OBJ_NEW_SMALL_INT(shift);
    mp_obj_t top = mp_binary_op(MP_BINARY_OP_RSHIFT, x, sh);
    if (mp_obj_is_true(mp_binary_op(MP_BINARY_OP_NOT_EQUAL, mp_binary_op(MP_BINARY_OP_LSHIFT, top, sh), x))) {
        top = mp_binary_op(MP_BINARY_OP_OR, top, MP_OBJ_NEW_SMALL_INT(1));
    }
    int k;
    mp_float_t m = MICROPY_FLOAT_C_FUN(frexp)((mp_float_t)mp_obj_get_int(top), &k);
    *e = k + shift;
    return m;
}

enum { FEMM_LOG_E, FEMM_LOG_2, FEMM_LOG_10 };

// patch 18's correctly rounded fma, defined below
#if defined(__MINGW32__) && defined(__SIZEOF_FLOAT128__)
static double femm_fma(double x, double y, double z);
#else
#define femm_fma(x, y, z) MICROPY_FLOAT_C_FUN(fma)(x, y, z)
#endif

static mp_float_t femm_log_of(mp_float_t x, int kind) {
    return kind == FEMM_LOG_2 ? MICROPY_FLOAT_C_FUN(log2)(x)
         : kind == FEMM_LOG_10 ? MICROPY_FLOAT_C_FUN(log10)(x) : MICROPY_FLOAT_C_FUN(log)(x);
}

static mp_float_t femm_loghelper(mp_obj_t arg, int kind) {
    if (mp_obj_is_int(arg) || mp_obj_is_bool(arg)) {
        if (mp_obj_is_bool(arg) ? arg != mp_const_true : mp_obj_int_sign(arg) <= 0) {
            mp_raise_ValueError(MP_ERROR_TEXT("expected a positive input"));
        }
        if (mp_obj_is_int(arg) && !mp_obj_is_small_int(arg) && femm_int_bit_length(arg) > 1000) {
            mp_int_t e;
            mp_float_t m = femm_int_frexp(arg, &e);
            return femm_fma(femm_log_of(2, kind), (mp_float_t)e, femm_log_of(m, kind));
        }
        return femm_log_of(mp_obj_get_float(arg), kind);
    }
    mp_float_t x = mp_obj_get_float(arg);
    if (isnan(x) || (isinf(x) && x > 0)) {
        return x;
    }
    if (!(x > 0)) {
        femm_math_domain(MP_ERROR_TEXT("expected a positive input, got %s"), x);
    }
    return femm_log_of(x, kind);
}

// log(x[, base])
static mp_obj_t mp_math_log(size_t n_args, const mp_obj_t *args) {
    mp_float_t l = femm_loghelper(args[0], FEMM_LOG_E);
    if (n_args == 1) {
        return mp_obj_new_float(l);
    }
    mp_float_t d = femm_loghelper(args[1], FEMM_LOG_E);
    if (d == 0) {
        mp_raise_msg(&mp_type_ZeroDivisionError, MP_ERROR_TEXT("division by zero"));
    }
    return mp_obj_new_float(l / d);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mp_math_log_obj, 1, 2, mp_math_log);

#if MICROPY_PY_MATH_SPECIAL_FUNCTIONS
// log2(x)
static mp_obj_t mp_math_log2(mp_obj_t x_obj) {
    return mp_obj_new_float(femm_loghelper(x_obj, FEMM_LOG_2));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_log2_obj, mp_math_log2);
// log10(x)
static mp_obj_t mp_math_log10(mp_obj_t x_obj) {
    return mp_obj_new_float(femm_loghelper(x_obj, FEMM_LOG_10));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_log10_obj, mp_math_log10);
#endif

// Functions that return a tuple

// frexp(x): converts a floating-point number to fractional and integral components
static mp_obj_t mp_math_frexp(mp_obj_t x_obj) {
    int int_exponent = 0;
    mp_float_t significand = MICROPY_FLOAT_C_FUN(frexp)(mp_obj_get_float(x_obj), &int_exponent);
    mp_obj_t tuple[2];
    tuple[0] = mp_obj_new_float(significand);
    tuple[1] = mp_obj_new_int(int_exponent);
    return mp_obj_new_tuple(2, tuple);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_frexp_obj, mp_math_frexp);

// modf(x)
static mp_obj_t mp_math_modf(mp_obj_t x_obj) {
    mp_float_t int_part = 0.0;
    mp_float_t x = mp_obj_get_float(x_obj);
    mp_float_t fractional_part = MICROPY_FLOAT_C_FUN(modf)(x, &int_part);
    // FEMM patch 21: always (MICROPY_PY_MATH_MODF_FIX_NEGZERO was off): a zero
    // fraction has x's sign, as C's and CPython's -- modf(-1.0) and
    // modf(-inf) are (-0.0, -1.0) and (-0.0, -inf); MinGW's gives 0.0
    if (fractional_part == MICROPY_FLOAT_CONST(0.0)) {
        fractional_part = copysign(fractional_part, x);
    }
    mp_obj_t tuple[2];
    tuple[0] = mp_obj_new_float(fractional_part);
    tuple[1] = mp_obj_new_float(int_part);
    return mp_obj_new_tuple(2, tuple);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_modf_obj, mp_math_modf);

// Angular conversions

// radians(x)
static mp_obj_t mp_math_radians(mp_obj_t x_obj) {
    return mp_obj_new_float(mp_obj_get_float(x_obj) * (MP_PI / MICROPY_FLOAT_CONST(180.0)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_radians_obj, mp_math_radians);

// degrees(x)
static mp_obj_t mp_math_degrees(mp_obj_t x_obj) {
    return mp_obj_new_float(mp_obj_get_float(x_obj) * (MICROPY_FLOAT_CONST(180.0) / MP_PI));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_degrees_obj, mp_math_degrees);

#if MICROPY_PY_MATH_FACTORIAL

#if MICROPY_OPT_MATH_FACTORIAL

// factorial(x): slightly efficient recursive implementation
static mp_obj_t mp_math_factorial_inner(mp_uint_t start, mp_uint_t end) {
    if (start == end) {
        return mp_obj_new_int(start);
    } else if (end - start == 1) {
        return mp_binary_op(MP_BINARY_OP_MULTIPLY, MP_OBJ_NEW_SMALL_INT(start), MP_OBJ_NEW_SMALL_INT(end));
    } else if (end - start == 2) {
        mp_obj_t left = MP_OBJ_NEW_SMALL_INT(start);
        mp_obj_t middle = MP_OBJ_NEW_SMALL_INT(start + 1);
        mp_obj_t right = MP_OBJ_NEW_SMALL_INT(end);
        mp_obj_t tmp = mp_binary_op(MP_BINARY_OP_MULTIPLY, left, middle);
        return mp_binary_op(MP_BINARY_OP_MULTIPLY, tmp, right);
    } else {
        mp_uint_t middle = start + ((end - start) >> 1);
        mp_obj_t left = mp_math_factorial_inner(start, middle);
        mp_obj_t right = mp_math_factorial_inner(middle + 1, end);
        return mp_binary_op(MP_BINARY_OP_MULTIPLY, left, right);
    }
}
static mp_obj_t mp_math_factorial(mp_obj_t x_obj) {
    mp_int_t max = mp_obj_get_int(x_obj);
    if (max < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("negative factorial"));
    } else if (max == 0) {
        return MP_OBJ_NEW_SMALL_INT(1);
    }
    return mp_math_factorial_inner(1, max);
}

#else

// factorial(x): squared difference implementation
// based on http://www.luschny.de/math/factorial/index.html
static mp_obj_t mp_math_factorial(mp_obj_t x_obj) {
    mp_int_t max = mp_obj_get_int(x_obj);
    if (max < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("negative factorial"));
    } else if (max <= 1) {
        return MP_OBJ_NEW_SMALL_INT(1);
    }
    mp_int_t h = max >> 1;
    mp_int_t q = h * h;
    mp_int_t r = q << 1;
    if (max & 1) {
        r *= max;
    }
    mp_obj_t prod = MP_OBJ_NEW_SMALL_INT(r);
    for (mp_int_t num = 1; num < max - 2; num += 2) {
        q -= num;
        prod = mp_binary_op(MP_BINARY_OP_MULTIPLY, prod, MP_OBJ_NEW_SMALL_INT(q));
    }
    return prod;
}

#endif

static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_factorial_obj, mp_math_factorial);

#endif

#if MICROPY_PY_MATH_FEMM_CPYTHON
// FEMM patch 18: the rest of CPython's math module (3.15), which MicroPython
// does not have: hypot, dist, fsum, prod, sumprod, cbrt, exp2, log1p, fma,
// remainder, nextafter, ulp, fmax, fmin, signbit, isnormal, issubnormal,
// gcd, lcm, isqrt, comb, perm, and the math.integer submodule. fsum, hypot,
// dist and nextafter's steps follow CPython's own algorithms
// (Modules/mathmodule.c); the integer functions work on MicroPython's
// arbitrary-precision ints through its own int operations.

#include <float.h>
#include <stdint.h>
#include <string.h>
#include "py/objint.h"

static MP_NORETURN void femm_math_range_error(void) {
    mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("math range error"));
}

// x * y + z, rounded once. MinGW's fma is not fused (it rounds the product,
// then the sum: often wrong in the last bit), so there it is done in GCC's
// software 128-bit float: the product of two doubles is exact in 113 bits;
// the sum is rounded to odd at 113 bits and then to nearest at 53, which is
// the correctly rounded result (Boldo and Melquiond, 2008), subnormal
// results included. Elsewhere the C library's fma is right.
#if defined(__MINGW32__) && defined(__SIZEOF_FLOAT128__)
static double femm_fma(double x, double y, double z) {
    if (!isfinite(x) || !isfinite(y) || !isfinite(z)) {
        // FEMM patch 21: x and y finite, z infinite (or a nan): the exact
        // product is finite, so the result is z, even where x * y in doubles
        // overflows -- fma(1e300, 1e300, -inf) is -inf, which the plain
        // expression made inf - inf, a nan, and so a ValueError
        if (isfinite(x) && isfinite(y)) {
            return z;
        }
        return x * y + z;                   // the infinities and nans of the plain expression
    }
    __float128 p = (__float128)x * (__float128)y;
    __float128 s = p + (__float128)z;
    __float128 bb = s - p;
    __float128 err = (p - (s - bb)) + ((__float128)z - bb);
    if (err != 0) {
        union { __float128 f; uint64_t w[2]; } u;
        u.f = s;
        if ((u.w[0] & 1) == 0) {
            // inexact and even: step to the odd neighbour on err's side
            bool away = (s > 0) == (err > 0);
            if (away) {
                if (++u.w[0] == 0) {
                    u.w[1]++;
                }
            } else {
                if (u.w[0]-- == 0) {
                    u.w[1]--;
                }
            }
            s = u.f;
        }
    } else if (s == 0) {
        return x * y + z;                   // an exact zero: the plain expression's sign
    }
    return (double)s;
}
#else
#define femm_fma(x, y, z) MICROPY_FLOAT_C_FUN(fma)(x, y, z)
#endif

// the float usteps steps from x toward y, on the bit patterns (CPython's
// nextafter with steps; one step is C's nextafter, whose MinGW version gets
// nextafter(0.0, -0.0) wrong)
static double femm_nextafter_n(double x, double y, uint64_t usteps) {
    if (usteps == 0 || isnan(x)) {
        return x;
    }
    if (isnan(y)) {
        return y;
    }
    union { double f; uint64_t i; } ux, uy, res;
    ux.f = x;
    uy.f = y;
    if (ux.i == uy.i) {
        return x;
    }
    const uint64_t sign_bit = (uint64_t)1 << 63;
    uint64_t ax = ux.i & ~sign_bit, ay = uy.i & ~sign_bit;
    if ((ux.i ^ uy.i) & sign_bit) {
        // opposite signs
        if (ax + ay <= usteps) {
            return uy.f;
        } else if (ax < usteps) {
            res.i = (uy.i & sign_bit) | (usteps - ax);
            return res.f;
        } else {
            ux.i -= usteps;
            return ux.f;
        }
    } else if (ax > ay) {
        if (ax - ay >= usteps) {
            ux.i -= usteps;
            return ux.f;
        }
        return uy.f;
    } else {
        if (ay - ax >= usteps) {
            ux.i += usteps;
            return ux.f;
        }
        return uy.f;
    }
}

// ---- exact sums: Shewchuk's partials, as CPython's fsum ----

typedef struct {
    mp_float_t *p;
    size_t n, alloc;
    mp_float_t special_sum, inf_sum;
} femm_msum_t;

static void femm_msum_init(femm_msum_t *s) {
    s->alloc = 32;
    s->p = m_new(mp_float_t, s->alloc);
    s->n = 0;
    s->special_sum = 0;
    s->inf_sum = 0;
}

static void femm_msum_add(femm_msum_t *s, mp_float_t x) {
    mp_float_t xsave = x;
    size_t i = 0;
    for (size_t j = 0; j < s->n; j++) {
        mp_float_t y = s->p[j];
        if (MICROPY_FLOAT_C_FUN(fabs)(x) < MICROPY_FLOAT_C_FUN(fabs)(y)) {
            mp_float_t t = x;
            x = y;
            y = t;
        }
        mp_float_t hi = x + y;
        mp_float_t yr = hi - x;
        mp_float_t lo = y - yr;
        if (lo != 0) {
            s->p[i++] = lo;
        }
        x = hi;
    }
    s->n = i;
    if (x != 0) {
        if (!isfinite(x)) {
            // a nonfinite x could arise either from an infinity or nan among
            // the inputs, or from an overflow in the partials
            if (isfinite(xsave)) {
                mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("intermediate overflow in fsum"));
            }
            if (isinf(xsave)) {
                s->inf_sum += xsave;
            }
            s->special_sum += xsave;
            s->n = 0;
        } else {
            if (s->n >= s->alloc) {
                s->p = m_renew(mp_float_t, s->p, s->alloc, s->alloc * 2);
                s->alloc *= 2;
            }
            s->p[s->n++] = x;
        }
    }
}

static mp_float_t femm_msum_result(femm_msum_t *s) {
    if (s->special_sum != 0) {
        if (isnan(s->inf_sum)) {
            mp_raise_ValueError(MP_ERROR_TEXT("-inf + inf in fsum"));
        }
        return s->special_sum;
    }
    mp_float_t hi = 0;
    size_t n = s->n;
    if (n > 0) {
        mp_float_t lo = 0;
        hi = s->p[--n];
        // sum the partials from the top, stopping when the sum becomes inexact
        while (n > 0) {
            mp_float_t x = hi;
            mp_float_t y = s->p[--n];
            hi = x + y;
            mp_float_t yr = hi - x;
            lo = y - yr;
            if (lo != 0) {
                break;
            }
        }
        // make half-way cases round correctly: the next partial has the
        // same sign as lo, so the true sum lies past the half-way point
        if (n > 0 && ((lo < 0 && s->p[n - 1] < 0) || (lo > 0 && s->p[n - 1] > 0))) {
            mp_float_t y = lo * 2;
            mp_float_t x = hi + y;
            mp_float_t yr = x - hi;
            if (y == yr) {
                hi = x;
            }
        }
    }
    return hi;
}

// fsum(iterable): the correctly rounded sum
static mp_obj_t mp_math_fsum(mp_obj_t iterable) {
    femm_msum_t s;
    femm_msum_init(&s);
    mp_obj_t iter = mp_getiter(iterable, NULL);
    mp_obj_t item;
    while ((item = mp_iternext(iter)) != MP_OBJ_STOP_ITERATION) {
        femm_msum_add(&s, mp_obj_get_float(item));
    }
    return mp_obj_new_float(femm_msum_result(&s));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_fsum_obj, mp_math_fsum);

// ---- hypot and dist: CPython's vector_norm ----

// x * y exactly, as hi + lo
static void femm_dl_mul(mp_float_t x, mp_float_t y, mp_float_t *hi, mp_float_t *lo) {
    *hi = x * y;
    *lo = femm_fma(x, y, -*hi);
}

// a + b exactly, as hi + lo, when |a| >= |b|
static void femm_dl_fast_sum(mp_float_t a, mp_float_t b, mp_float_t *hi, mp_float_t *lo) {
    *hi = a + b;
    *lo = (a - *hi) + b;
}

static mp_float_t femm_vector_norm(size_t n, mp_float_t *vec, mp_float_t max, bool found_nan) {
    if (isinf(max)) {
        return max;
    }
    if (found_nan) {
        return MICROPY_FLOAT_CONST(NAN);
    }
    if (max == 0 || n <= 1) {
        return max;
    }
    int max_e;
    MICROPY_FLOAT_C_FUN(frexp)(max, &max_e);
    if (max_e < -1023) {
        // ldexp(1.0, -max_e) would overflow: scale the subnormals up first
        for (size_t i = 0; i < n; i++) {
            vec[i] /= DBL_MIN;
        }
        return DBL_MIN * femm_vector_norm(n, vec, max / DBL_MIN, found_nan);
    }
    mp_float_t scale = MICROPY_FLOAT_C_FUN(ldexp)(1.0, -max_e);
    mp_float_t csum = 1.0, frac1 = 0.0, frac2 = 0.0, hi, lo, shi, slo;
    for (size_t i = 0; i < n; i++) {
        mp_float_t x = vec[i] * scale;        // lossless scaling
        femm_dl_mul(x, x, &hi, &lo);          // lossless squaring
        femm_dl_fast_sum(csum, hi, &shi, &slo); // lossless addition
        csum = shi;
        frac1 += lo;                          // lossy addition
        frac2 += slo;                         // lossy addition
    }
    mp_float_t h = MICROPY_FLOAT_C_FUN(sqrt)(csum - 1.0 + (frac1 + frac2));
    femm_dl_mul(-h, h, &hi, &lo);
    femm_dl_fast_sum(csum, hi, &shi, &slo);
    csum = shi;
    frac1 += lo;
    frac2 += slo;
    mp_float_t x = csum - 1.0 + (frac1 + frac2);
    h += x / (2.0 * h);                       // differential correction
    return h / scale;
}

// hypot(*coordinates): the Euclidean norm
static mp_obj_t mp_math_hypot(size_t n_args, const mp_obj_t *args) {
    mp_float_t *v = m_new(mp_float_t, n_args ? n_args : 1);
    mp_float_t max = 0;
    bool found_nan = false;
    for (size_t i = 0; i < n_args; i++) {
        mp_float_t x = MICROPY_FLOAT_C_FUN(fabs)(mp_obj_get_float(args[i]));
        v[i] = x;
        found_nan |= isnan(x);
        if (x > max) {
            max = x;
        }
    }
    mp_float_t r = femm_vector_norm(n_args, v, max, found_nan);
    m_del(mp_float_t, v, n_args ? n_args : 1);
    return mp_obj_new_float(r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR(mp_math_hypot_obj, 0, mp_math_hypot);

// the items of an iterable, as a fresh tuple
static mp_obj_t femm_as_tuple(mp_obj_t o) {
    if (mp_obj_is_type(o, &mp_type_tuple)) {
        return o;
    }
    return MP_OBJ_TYPE_GET_SLOT(&mp_type_tuple, make_new)(&mp_type_tuple, 1, 0, &o);
}

// dist(p, q): the Euclidean distance between two points
static mp_obj_t mp_math_dist(mp_obj_t p_in, mp_obj_t q_in) {
    size_t np, nq;
    mp_obj_t *p, *q;
    mp_obj_tuple_get(femm_as_tuple(p_in), &np, &p);
    mp_obj_tuple_get(femm_as_tuple(q_in), &nq, &q);
    if (np != nq) {
        mp_raise_ValueError(MP_ERROR_TEXT("both points must have the same number of dimensions"));
    }
    mp_float_t *v = m_new(mp_float_t, np ? np : 1);
    mp_float_t max = 0;
    bool found_nan = false;
    for (size_t i = 0; i < np; i++) {
        mp_float_t x = MICROPY_FLOAT_C_FUN(fabs)(mp_obj_get_float(p[i]) - mp_obj_get_float(q[i]));
        v[i] = x;
        found_nan |= isnan(x);
        if (x > max) {
            max = x;
        }
    }
    mp_float_t r = femm_vector_norm(np, v, max, found_nan);
    m_del(mp_float_t, v, np ? np : 1);
    return mp_obj_new_float(r);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_dist_obj, mp_math_dist);

// ---- prod and sumprod ----

// prod(iterable, *, start=1)
static mp_obj_t mp_math_prod(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    // FEMM patch 21: start is keyword-only, as CPython's (prod([10, 20], 1)
    // was taken as start=1)
    if (n_args != 1) {
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("prod() takes exactly 1 positional argument (%d given)"), (int)n_args);
    }
    mp_obj_t result = MP_OBJ_NEW_SMALL_INT(1);
    mp_map_elem_t *start = mp_map_lookup(kw_args, MP_OBJ_NEW_QSTR(MP_QSTR_start), MP_MAP_LOOKUP);
    if (start) {
        result = start->value;
    }
    if (kw_args->used > (start ? 1u : 0u)) {
        mp_raise_TypeError(MP_ERROR_TEXT("prod() takes one keyword argument, start"));
    }
    mp_obj_t iter = mp_getiter(pos_args[0], NULL);
    mp_obj_t item;
    while ((item = mp_iternext(iter)) != MP_OBJ_STOP_ITERATION) {
        result = mp_binary_op(MP_BINARY_OP_MULTIPLY, result, item);
    }
    return result;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(mp_math_prod_obj, 1, mp_math_prod);

static bool femm_is_int(mp_obj_t o) {
    return mp_obj_is_int(o) || mp_obj_is_bool(o);
}

// sumprod(p, q): the sum of the products, as CPython's (math_sumprod_impl)
// FEMM patch 21: CPython's order of evaluation, which its own test fixes
// (sumprod((-5, -5, 10), (1.5, 2**62, 2**61)) is 0.0 there). The pairs are
// taken left to right through three paths, each closed for good -- its
// running total added to the result -- the first time a pair does not fit
// it: ints whose products and running sum fit a C long; floats (and
// float-int pairs), each product split exactly by fma and the parts summed
// exactly, while that total stays finite; then everything else by plain *
// and +. Patch 18 summed every float pair and every int pair separately and
// exactly, which is more exact (that example is -7.5) but not CPython's.
// an int or bool as a C long long, false when it does not fit
static bool femm_int_ll(mp_obj_t o, long long *v) {
    if (mp_obj_is_bool(o)) {
        *v = o == mp_const_true;
        return true;
    }
    if (mp_obj_is_small_int(o)) {
        *v = MP_OBJ_SMALL_INT_VALUE(o);
        return true;
    }
    if (femm_int_bit_length(o) > 63) {
        return false;
    }
    *v = mp_obj_get_int(o);
    return true;
}

static mp_obj_t mp_math_sumprod(mp_obj_t p_in, mp_obj_t q_in) {
    mp_obj_t pi = mp_getiter(p_in, NULL), qi = mp_getiter(q_in, NULL);
    mp_obj_t total = MP_OBJ_NEW_SMALL_INT(0);
    bool int_path = true, flt_path = true;
    long long int_total = 0;
    bool int_in_use = false;
    femm_msum_t s;
    femm_msum_init(&s);
    bool flt_in_use = false;
    mp_float_t approx = 0;
    for (;;) {
        mp_obj_t a = mp_iternext(pi), b = mp_iternext(qi);
        bool finished = a == MP_OBJ_STOP_ITERATION || b == MP_OBJ_STOP_ITERATION;
        if (finished && a != b) {
            mp_raise_ValueError(MP_ERROR_TEXT("Inputs are not the same length"));
        }
        if (int_path) {
            if (!finished && femm_is_int(a) && femm_is_int(b)) {
                // each must fit a C long (CPython: PyLong_AsLongAndOverflow),
                // and so must the product and the running sum
                long long x = 0, y = 0, prod, sum;
                bool fits = femm_int_ll(a, &x) && femm_int_ll(b, &y);
                if (fits) {
                    fits = !__builtin_mul_overflow(x, y, &prod) && !__builtin_add_overflow(int_total, prod, &sum);
                }
                if (fits) {
                    int_total = sum;
                    int_in_use = true;
                    continue;
                }
            }
            int_path = false;
            if (int_in_use) {
                total = mp_binary_op(MP_BINARY_OP_ADD, total, mp_obj_new_int_from_ll(int_total));
            }
        }
        if (flt_path) {
            // (at the end a and b are MP_OBJ_STOP_ITERATION, no object to test)
            bool af = !finished && mp_obj_is_float(a), bf = !finished && mp_obj_is_float(b);
            if (!finished && ((af && bf) || (af && femm_is_int(b)) || (bf && femm_is_int(a)))) {
                // an int too big for a float closes the path (CPython: its
                // conversion error, cleared), as does a nonfinite total
                mp_float_t x = af ? mp_obj_float_get(a) : MICROPY_FLOAT_CONST(0.0);
                mp_float_t y = bf ? mp_obj_float_get(b) : MICROPY_FLOAT_CONST(0.0);
                bool ok = true;
                if (!af) {
                    x = mp_obj_is_bool(a) ? (a == mp_const_true) : mp_obj_get_float_maybe(a, &x) ? x : INFINITY;
                    ok = isfinite(x);
                }
                if (!bf) {
                    y = mp_obj_is_bool(b) ? (b == mp_const_true) : mp_obj_get_float_maybe(b, &y) ? y : INFINITY;
                    ok = ok && isfinite(y);
                }
                if (ok && isfinite(x * y) && isfinite(approx + x * y)) {
                    mp_float_t hi, lo;
                    femm_dl_mul(x, y, &hi, &lo);
                    femm_msum_add(&s, hi);
                    femm_msum_add(&s, lo);
                    approx += x * y;
                    flt_in_use = true;
                    continue;
                }
            }
            flt_path = false;
            if (flt_in_use) {
                total = mp_binary_op(MP_BINARY_OP_ADD, total, mp_obj_new_float(femm_msum_result(&s)));
            }
        }
        if (finished) {
            break;
        }
        total = mp_binary_op(MP_BINARY_OP_ADD, total, mp_binary_op(MP_BINARY_OP_MULTIPLY, a, b));
    }
    return total;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_sumprod_obj, mp_math_sumprod);

// ---- single floats ----

// cbrt(x): the cube root
static mp_obj_t mp_math_cbrt(mp_obj_t x_obj) {
    return mp_obj_new_float(MICROPY_FLOAT_C_FUN(cbrt)(mp_obj_get_float(x_obj)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_cbrt_obj, mp_math_cbrt);

// exp2(x): 2 to the power x
static mp_obj_t mp_math_exp2(mp_obj_t x_obj) {
    mp_float_t x = mp_obj_get_float(x_obj);
    mp_float_t r = MICROPY_FLOAT_C_FUN(exp2)(x);
    if (isinf(r) && isfinite(x)) {
        femm_math_range_error();
    }
    return mp_obj_new_float(r);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_exp2_obj, mp_math_exp2);

// log1p(x): the natural logarithm of 1 + x, accurate for x near zero
static mp_obj_t mp_math_log1p(mp_obj_t x_obj) {
    mp_float_t x = mp_obj_get_float(x_obj);
    if (x <= -1) {
        vstr_t vstr;
        mp_print_t print;
        vstr_init_print(&vstr, 16, &print);
        mp_obj_print_helper(&print, mp_obj_new_float(x), PRINT_REPR);
        mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("expected argument value > -1, got %s"), vstr_null_terminated_str(&vstr));
    }
    return mp_obj_new_float(MICROPY_FLOAT_C_FUN(log1p)(x));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_log1p_obj, mp_math_log1p);

// fma(x, y, z): x * y + z, rounded once
static mp_obj_t mp_math_fma(mp_obj_t x_obj, mp_obj_t y_obj, mp_obj_t z_obj) {
    mp_float_t x = mp_obj_get_float(x_obj), y = mp_obj_get_float(y_obj), z = mp_obj_get_float(z_obj);
    mp_float_t r = femm_fma(x, y, z);
    if (!isfinite(r)) {
        if (isnan(r)) {
            if (!isnan(x) && !isnan(y) && !isnan(z)) {
                mp_raise_ValueError(MP_ERROR_TEXT("invalid operation in fma"));
            }
        } else if (isfinite(x) && isfinite(y) && isfinite(z)) {
            mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("overflow in fma"));
        }
    }
    return mp_obj_new_float(r);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mp_math_fma_obj, mp_math_fma);

// remainder(x, y): IEEE 754 remainder, x - n y with n the integer nearest x / y
static mp_obj_t mp_math_remainder(mp_obj_t x_obj, mp_obj_t y_obj) {
    mp_float_t x = mp_obj_get_float(x_obj), y = mp_obj_get_float(y_obj);
    if (isnan(x)) {
        return mp_obj_new_float(x);
    }
    if (isnan(y)) {
        return mp_obj_new_float(y);
    }
    if (isinf(x) || y == 0) {
        math_error();
    }
    if (isinf(y)) {
        return mp_obj_new_float(x);
    }
    return mp_obj_new_float(MICROPY_FLOAT_C_FUN(remainder)(x, y));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_remainder_obj, mp_math_remainder);

// nextafter(x, y, *, steps=None): the float steps away from x toward y
static mp_obj_t mp_math_nextafter(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    mp_float_t x = mp_obj_get_float(pos_args[0]), y = mp_obj_get_float(pos_args[1]);
    mp_map_elem_t *se = mp_map_lookup(kw_args, MP_OBJ_NEW_QSTR(MP_QSTR_steps), MP_MAP_LOOKUP);
    if (kw_args->used > (se ? 1u : 0u)) {
        mp_raise_TypeError(MP_ERROR_TEXT("nextafter() takes one keyword argument, steps"));
    }
    if (!se || se->value == mp_const_none) {
        // one step is C's nextafter (toward a zero of the other sign it stops at
        // the zero of its own); only x == y is done here, which MinGW gets wrong
        return mp_obj_new_float(x == y ? y : MICROPY_FLOAT_C_FUN(nextafter)(x, y));
    }
    if (!femm_is_int(se->value)) {
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("'%s' object cannot be interpreted as an integer"), mp_obj_get_type_str(se->value));
    }
    if (mp_obj_int_sign(se->value) < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("steps must be a non-negative integer"));
    }
    // a step count past 2**64 - 1 goes no further than that many
    uint64_t usteps = UINT64_MAX;
    mp_obj_t big = mp_obj_new_int_from_ull(UINT64_MAX);
    if (!mp_obj_is_true(mp_binary_op(MP_BINARY_OP_MORE, se->value, big))) {
        usteps = (uint64_t)mp_obj_int_get_uint_checked(se->value);
    }
    return mp_obj_new_float(femm_nextafter_n(x, y, usteps));
}
static MP_DEFINE_CONST_FUN_OBJ_KW(mp_math_nextafter_obj, 2, mp_math_nextafter);

// ulp(x): the value of the least significant bit of x
static mp_obj_t mp_math_ulp(mp_obj_t x_obj) {
    mp_float_t x = mp_obj_get_float(x_obj);
    if (isnan(x)) {
        return mp_obj_new_float(x);
    }
    x = MICROPY_FLOAT_C_FUN(fabs)(x);
    if (isinf(x)) {
        return mp_obj_new_float(x);
    }
    mp_float_t x2 = femm_nextafter_n(x, INFINITY, 1);
    if (isinf(x2)) {
        // x is the largest finite float
        x2 = femm_nextafter_n(x, -INFINITY, 1);
        return mp_obj_new_float(x - x2);
    }
    return mp_obj_new_float(x2 - x);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_ulp_obj, mp_math_ulp);

// fmax(x, y), fmin(x, y): a nan loses to a number; +0.0 is above -0.0
static mp_obj_t mp_math_fmax(mp_obj_t x_obj, mp_obj_t y_obj) {
    mp_float_t x = mp_obj_get_float(x_obj), y = mp_obj_get_float(y_obj);
    if (isnan(x)) {
        return mp_obj_new_float(y);
    }
    if (isnan(y)) {
        return mp_obj_new_float(x);
    }
    if (x == 0 && y == 0) {
        return mp_obj_new_float((signbit(x) && signbit(y)) ? -0.0 : 0.0);
    }
    return mp_obj_new_float(x > y ? x : y);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_fmax_obj, mp_math_fmax);

static mp_obj_t mp_math_fmin(mp_obj_t x_obj, mp_obj_t y_obj) {
    mp_float_t x = mp_obj_get_float(x_obj), y = mp_obj_get_float(y_obj);
    if (isnan(x)) {
        return mp_obj_new_float(y);
    }
    if (isnan(y)) {
        return mp_obj_new_float(x);
    }
    if (x == 0 && y == 0) {
        return mp_obj_new_float((signbit(x) || signbit(y)) ? -0.0 : 0.0);
    }
    return mp_obj_new_float(x < y ? x : y);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_fmin_obj, mp_math_fmin);

static mp_obj_t mp_math_signbit(mp_obj_t x_obj) {
    return mp_obj_new_bool(signbit(mp_obj_get_float(x_obj)) != 0);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_signbit_obj, mp_math_signbit);

static mp_obj_t mp_math_isnormal(mp_obj_t x_obj) {
    return mp_obj_new_bool(isnormal(mp_obj_get_float(x_obj)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_isnormal_obj, mp_math_isnormal);

static mp_obj_t mp_math_issubnormal(mp_obj_t x_obj) {
    return mp_obj_new_bool(fpclassify(mp_obj_get_float(x_obj)) == FP_SUBNORMAL);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_issubnormal_obj, mp_math_issubnormal);

// ---- integers ----

static mp_obj_t femm_int_arg(mp_obj_t o) {
    if (mp_obj_is_bool(o)) {
        return MP_OBJ_NEW_SMALL_INT(o == mp_const_true ? 1 : 0);
    }
    if (!mp_obj_is_int(o)) {
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("'%s' object cannot be interpreted as an integer"), mp_obj_get_type_str(o));
    }
    return o;
}

static bool femm_int_is_zero(mp_obj_t o) {
    return mp_obj_int_sign(o) == 0;
}

static mp_obj_t femm_gcd2(mp_obj_t a, mp_obj_t b) {
    a = mp_unary_op(MP_UNARY_OP_ABS, a);
    b = mp_unary_op(MP_UNARY_OP_ABS, b);
    while (!femm_int_is_zero(b)) {
        mp_obj_t t = mp_binary_op(MP_BINARY_OP_MODULO, a, b);
        a = b;
        b = t;
    }
    return a;
}

// gcd(*integers)
static mp_obj_t mp_math_gcd(size_t n_args, const mp_obj_t *args) {
    mp_obj_t g = MP_OBJ_NEW_SMALL_INT(0);
    for (size_t i = 0; i < n_args; i++) {
        g = femm_gcd2(g, femm_int_arg(args[i]));
    }
    return g;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR(mp_math_gcd_obj, 0, mp_math_gcd);

// lcm(*integers)
static mp_obj_t mp_math_lcm(size_t n_args, const mp_obj_t *args) {
    mp_obj_t l = MP_OBJ_NEW_SMALL_INT(1);
    for (size_t i = 0; i < n_args; i++) {
        mp_obj_t a = femm_int_arg(args[i]);
        if (femm_int_is_zero(a) || femm_int_is_zero(l)) {
            l = MP_OBJ_NEW_SMALL_INT(0);
            continue;
        }
        mp_obj_t g = femm_gcd2(l, a);
        l = mp_unary_op(MP_UNARY_OP_ABS,
            mp_binary_op(MP_BINARY_OP_MULTIPLY, mp_binary_op(MP_BINARY_OP_FLOOR_DIVIDE, l, g), a));
    }
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR(mp_math_lcm_obj, 0, mp_math_lcm);

// isqrt(n): the integer square root, Newton's iteration from above
static mp_obj_t mp_math_isqrt(mp_obj_t n_in) {
    mp_obj_t n = femm_int_arg(n_in);
    int sign = mp_obj_int_sign(n);
    if (sign < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("isqrt() argument must be nonnegative"));
    }
    if (sign == 0) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    // n's bit length, to start from 2**ceil(bits/2), which is above the root
    mp_int_t bits = 0;
    mp_obj_t t = n;
    mp_obj_t big = MP_OBJ_NEW_SMALL_INT(1 << 30);
    while (mp_obj_is_true(mp_binary_op(MP_BINARY_OP_MORE_EQUAL, t, big))) {
        t = mp_binary_op(MP_BINARY_OP_RSHIFT, t, MP_OBJ_NEW_SMALL_INT(30));
        bits += 30;
    }
    for (mp_int_t s = mp_obj_get_int(t); s > 0; s >>= 1) {
        bits++;
    }
    mp_obj_t x = mp_binary_op(MP_BINARY_OP_LSHIFT, MP_OBJ_NEW_SMALL_INT(1), MP_OBJ_NEW_SMALL_INT((bits + 1) / 2));
    for (;;) {
        mp_obj_t y = mp_binary_op(MP_BINARY_OP_RSHIFT,
            mp_binary_op(MP_BINARY_OP_ADD, x, mp_binary_op(MP_BINARY_OP_FLOOR_DIVIDE, n, x)), MP_OBJ_NEW_SMALL_INT(1));
        if (mp_obj_is_true(mp_binary_op(MP_BINARY_OP_MORE_EQUAL, y, x))) {
            return x;
        }
        x = y;
    }
}
static MP_DEFINE_CONST_FUN_OBJ_1(mp_math_isqrt_obj, mp_math_isqrt);

static void femm_nk_args(mp_obj_t *n, mp_obj_t *k) {
    *n = femm_int_arg(*n);
    *k = femm_int_arg(*k);
    if (mp_obj_int_sign(*n) < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("n must be a non-negative integer"));
    }
    if (mp_obj_int_sign(*k) < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("k must be a non-negative integer"));
    }
}

// comb(n, k): the number of ways to choose k items of n, unordered
static mp_obj_t mp_math_comb(mp_obj_t n, mp_obj_t k) {
    femm_nk_args(&n, &k);
    if (mp_obj_is_true(mp_binary_op(MP_BINARY_OP_MORE, k, n))) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    mp_obj_t nk = mp_binary_op(MP_BINARY_OP_SUBTRACT, n, k);
    if (mp_obj_is_true(mp_binary_op(MP_BINARY_OP_LESS, nk, k))) {
        k = nk;
        nk = mp_binary_op(MP_BINARY_OP_SUBTRACT, n, k);
    }
    mp_int_t kk = mp_obj_get_int(k);
    mp_obj_t r = MP_OBJ_NEW_SMALL_INT(1);
    for (mp_int_t i = 1; i <= kk; i++) {
        r = mp_binary_op(MP_BINARY_OP_MULTIPLY, r, mp_binary_op(MP_BINARY_OP_ADD, nk, MP_OBJ_NEW_SMALL_INT(i)));
        r = mp_binary_op(MP_BINARY_OP_FLOOR_DIVIDE, r, MP_OBJ_NEW_SMALL_INT(i));
    }
    return r;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mp_math_comb_obj, mp_math_comb);

// perm(n, k=None): the number of ways to choose k items of n, in order
static mp_obj_t mp_math_perm(size_t n_args, const mp_obj_t *args) {
    mp_obj_t n = args[0];
    if (n_args < 2 || args[1] == mp_const_none) {
        n = femm_int_arg(n);
        if (mp_obj_int_sign(n) < 0) {
            mp_raise_ValueError(MP_ERROR_TEXT("factorial() not defined for negative values"));
        }
        return mp_math_factorial(n);
    }
    mp_obj_t k = args[1];
    femm_nk_args(&n, &k);
    if (mp_obj_is_true(mp_binary_op(MP_BINARY_OP_MORE, k, n))) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    mp_int_t kk = mp_obj_get_int(k);
    mp_obj_t r = MP_OBJ_NEW_SMALL_INT(1);
    for (mp_int_t i = 0; i < kk; i++) {
        r = mp_binary_op(MP_BINARY_OP_MULTIPLY, r, mp_binary_op(MP_BINARY_OP_SUBTRACT, n, MP_OBJ_NEW_SMALL_INT(i)));
    }
    return r;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mp_math_perm_obj, 1, 2, mp_math_perm);

// math.integer: the integer functions, gathered as in CPython 3.15 (the same
// objects as math's own)
static const mp_rom_map_elem_t mp_module_math_integer_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_math_dot_integer) },
    { MP_ROM_QSTR(MP_QSTR_comb), MP_ROM_PTR(&mp_math_comb_obj) },
    { MP_ROM_QSTR(MP_QSTR_factorial), MP_ROM_PTR(&mp_math_factorial_obj) },
    { MP_ROM_QSTR(MP_QSTR_gcd), MP_ROM_PTR(&mp_math_gcd_obj) },
    { MP_ROM_QSTR(MP_QSTR_isqrt), MP_ROM_PTR(&mp_math_isqrt_obj) },
    { MP_ROM_QSTR(MP_QSTR_lcm), MP_ROM_PTR(&mp_math_lcm_obj) },
    { MP_ROM_QSTR(MP_QSTR_perm), MP_ROM_PTR(&mp_math_perm_obj) },
};
static MP_DEFINE_CONST_DICT(mp_module_math_integer_globals, mp_module_math_integer_globals_table);

static const mp_obj_module_t mp_module_math_integer = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&mp_module_math_integer_globals,
};

#endif // MICROPY_PY_MATH_FEMM_CPYTHON

static const mp_rom_map_elem_t mp_module_math_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_math) },
    { MP_ROM_QSTR(MP_QSTR_e), mp_const_float_e },
    { MP_ROM_QSTR(MP_QSTR_pi), mp_const_float_pi },
    #if MICROPY_PY_MATH_CONSTANTS
    { MP_ROM_QSTR(MP_QSTR_tau), mp_const_float_tau },
    { MP_ROM_QSTR(MP_QSTR_inf), mp_const_float_inf },
    { MP_ROM_QSTR(MP_QSTR_nan), mp_const_float_nan },
    #endif
    { MP_ROM_QSTR(MP_QSTR_sqrt), MP_ROM_PTR(&mp_math_sqrt_obj) },
    { MP_ROM_QSTR(MP_QSTR_pow), MP_ROM_PTR(&mp_math_pow_obj) },
    { MP_ROM_QSTR(MP_QSTR_exp), MP_ROM_PTR(&mp_math_exp_obj) },
    #if MICROPY_PY_MATH_SPECIAL_FUNCTIONS
    { MP_ROM_QSTR(MP_QSTR_expm1), MP_ROM_PTR(&mp_math_expm1_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_log), MP_ROM_PTR(&mp_math_log_obj) },
    #if MICROPY_PY_MATH_SPECIAL_FUNCTIONS
    { MP_ROM_QSTR(MP_QSTR_log2), MP_ROM_PTR(&mp_math_log2_obj) },
    { MP_ROM_QSTR(MP_QSTR_log10), MP_ROM_PTR(&mp_math_log10_obj) },
    { MP_ROM_QSTR(MP_QSTR_cosh), MP_ROM_PTR(&mp_math_cosh_obj) },
    { MP_ROM_QSTR(MP_QSTR_sinh), MP_ROM_PTR(&mp_math_sinh_obj) },
    { MP_ROM_QSTR(MP_QSTR_tanh), MP_ROM_PTR(&mp_math_tanh_obj) },
    { MP_ROM_QSTR(MP_QSTR_acosh), MP_ROM_PTR(&mp_math_acosh_obj) },
    { MP_ROM_QSTR(MP_QSTR_asinh), MP_ROM_PTR(&mp_math_asinh_obj) },
    { MP_ROM_QSTR(MP_QSTR_atanh), MP_ROM_PTR(&mp_math_atanh_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_cos), MP_ROM_PTR(&mp_math_cos_obj) },
    { MP_ROM_QSTR(MP_QSTR_sin), MP_ROM_PTR(&mp_math_sin_obj) },
    { MP_ROM_QSTR(MP_QSTR_tan), MP_ROM_PTR(&mp_math_tan_obj) },
    { MP_ROM_QSTR(MP_QSTR_acos), MP_ROM_PTR(&mp_math_acos_obj) },
    { MP_ROM_QSTR(MP_QSTR_asin), MP_ROM_PTR(&mp_math_asin_obj) },
    { MP_ROM_QSTR(MP_QSTR_atan), MP_ROM_PTR(&mp_math_atan_obj) },
    { MP_ROM_QSTR(MP_QSTR_atan2), MP_ROM_PTR(&mp_math_atan2_obj) },
    { MP_ROM_QSTR(MP_QSTR_ceil), MP_ROM_PTR(&mp_math_ceil_obj) },
    { MP_ROM_QSTR(MP_QSTR_copysign), MP_ROM_PTR(&mp_math_copysign_obj) },
    { MP_ROM_QSTR(MP_QSTR_fabs), MP_ROM_PTR(&mp_math_fabs_obj) },
    { MP_ROM_QSTR(MP_QSTR_floor), MP_ROM_PTR(&mp_math_floor_obj) },
    { MP_ROM_QSTR(MP_QSTR_fmod), MP_ROM_PTR(&mp_math_fmod_obj) },
    { MP_ROM_QSTR(MP_QSTR_frexp), MP_ROM_PTR(&mp_math_frexp_obj) },
    { MP_ROM_QSTR(MP_QSTR_ldexp), MP_ROM_PTR(&mp_math_ldexp_obj) },
    { MP_ROM_QSTR(MP_QSTR_modf), MP_ROM_PTR(&mp_math_modf_obj) },
    { MP_ROM_QSTR(MP_QSTR_isfinite), MP_ROM_PTR(&mp_math_isfinite_obj) },
    { MP_ROM_QSTR(MP_QSTR_isinf), MP_ROM_PTR(&mp_math_isinf_obj) },
    { MP_ROM_QSTR(MP_QSTR_isnan), MP_ROM_PTR(&mp_math_isnan_obj) },
    #if MICROPY_PY_MATH_ISCLOSE
    { MP_ROM_QSTR(MP_QSTR_isclose), MP_ROM_PTR(&mp_math_isclose_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_trunc), MP_ROM_PTR(&mp_math_trunc_obj) },
    { MP_ROM_QSTR(MP_QSTR_radians), MP_ROM_PTR(&mp_math_radians_obj) },
    { MP_ROM_QSTR(MP_QSTR_degrees), MP_ROM_PTR(&mp_math_degrees_obj) },
    #if MICROPY_PY_MATH_FACTORIAL
    { MP_ROM_QSTR(MP_QSTR_factorial), MP_ROM_PTR(&mp_math_factorial_obj) },
    #endif
    #if MICROPY_PY_MATH_SPECIAL_FUNCTIONS
    { MP_ROM_QSTR(MP_QSTR_erf), MP_ROM_PTR(&mp_math_erf_obj) },
    { MP_ROM_QSTR(MP_QSTR_erfc), MP_ROM_PTR(&mp_math_erfc_obj) },
    { MP_ROM_QSTR(MP_QSTR_gamma), MP_ROM_PTR(&mp_math_gamma_obj) },
    { MP_ROM_QSTR(MP_QSTR_lgamma), MP_ROM_PTR(&mp_math_lgamma_obj) },
    #endif
    #if MICROPY_PY_MATH_FEMM_CPYTHON
    // FEMM patch 18
    { MP_ROM_QSTR(MP_QSTR_cbrt), MP_ROM_PTR(&mp_math_cbrt_obj) },
    { MP_ROM_QSTR(MP_QSTR_comb), MP_ROM_PTR(&mp_math_comb_obj) },
    { MP_ROM_QSTR(MP_QSTR_dist), MP_ROM_PTR(&mp_math_dist_obj) },
    { MP_ROM_QSTR(MP_QSTR_exp2), MP_ROM_PTR(&mp_math_exp2_obj) },
    { MP_ROM_QSTR(MP_QSTR_fma), MP_ROM_PTR(&mp_math_fma_obj) },
    { MP_ROM_QSTR(MP_QSTR_fmax), MP_ROM_PTR(&mp_math_fmax_obj) },
    { MP_ROM_QSTR(MP_QSTR_fmin), MP_ROM_PTR(&mp_math_fmin_obj) },
    { MP_ROM_QSTR(MP_QSTR_fsum), MP_ROM_PTR(&mp_math_fsum_obj) },
    { MP_ROM_QSTR(MP_QSTR_gcd), MP_ROM_PTR(&mp_math_gcd_obj) },
    { MP_ROM_QSTR(MP_QSTR_hypot), MP_ROM_PTR(&mp_math_hypot_obj) },
    { MP_ROM_QSTR(MP_QSTR_integer), MP_ROM_PTR(&mp_module_math_integer) },
    { MP_ROM_QSTR(MP_QSTR_isnormal), MP_ROM_PTR(&mp_math_isnormal_obj) },
    { MP_ROM_QSTR(MP_QSTR_isqrt), MP_ROM_PTR(&mp_math_isqrt_obj) },
    { MP_ROM_QSTR(MP_QSTR_issubnormal), MP_ROM_PTR(&mp_math_issubnormal_obj) },
    { MP_ROM_QSTR(MP_QSTR_lcm), MP_ROM_PTR(&mp_math_lcm_obj) },
    { MP_ROM_QSTR(MP_QSTR_log1p), MP_ROM_PTR(&mp_math_log1p_obj) },
    { MP_ROM_QSTR(MP_QSTR_nextafter), MP_ROM_PTR(&mp_math_nextafter_obj) },
    { MP_ROM_QSTR(MP_QSTR_perm), MP_ROM_PTR(&mp_math_perm_obj) },
    { MP_ROM_QSTR(MP_QSTR_prod), MP_ROM_PTR(&mp_math_prod_obj) },
    { MP_ROM_QSTR(MP_QSTR_remainder), MP_ROM_PTR(&mp_math_remainder_obj) },
    { MP_ROM_QSTR(MP_QSTR_signbit), MP_ROM_PTR(&mp_math_signbit_obj) },
    { MP_ROM_QSTR(MP_QSTR_sumprod), MP_ROM_PTR(&mp_math_sumprod_obj) },
    { MP_ROM_QSTR(MP_QSTR_ulp), MP_ROM_PTR(&mp_math_ulp_obj) },
    #endif
};

static MP_DEFINE_CONST_DICT(mp_module_math_globals, mp_module_math_globals_table);

const mp_obj_module_t mp_module_math = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&mp_module_math_globals,
};

MP_REGISTER_MODULE(MP_QSTR_math, mp_module_math);

#endif // MICROPY_PY_BUILTINS_FLOAT && MICROPY_PY_MATH
