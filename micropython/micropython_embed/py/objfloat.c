/*
 * This file is part of the MicroPython project, http://micropython.org/
 *
 * The MIT License (MIT)
 *
 * Copyright (c) 2013, 2014 Damien P. George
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

#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>

#include "py/parsenum.h"
#include "py/runtime.h"
#include "py/objstr.h"  // FEMM patch 21: mp_obj_is_str_or_bytes, for from_number

#if MICROPY_PY_BUILTINS_FLOAT

// Workaround a bug in Windows SDK version 10.0.26100.0, where NAN is no longer constant.
#if defined(_MSC_VER) && !defined(_UCRT_NOISY_NAN)
#define _UCRT_NOISY_NAN
#endif

#include <math.h>
#include <float.h>   // FEMM patch 21: DBL_MIN_EXP and friends, for hex and fromhex
#include <limits.h>  // FEMM patch 21: LONG_MIN and LONG_MAX, for fromhex
#include "py/formatfloat.h"

#if MICROPY_OBJ_REPR != MICROPY_OBJ_REPR_C && MICROPY_OBJ_REPR != MICROPY_OBJ_REPR_D

// M_E and M_PI are not part of the math.h standard and may not be defined
#ifndef M_E
#define M_E (2.7182818284590452354)
#endif
#ifndef M_PI
#define M_PI (3.14159265358979323846)
#endif

typedef struct _mp_obj_float_t {
    mp_obj_base_t base;
    mp_float_t value;
} mp_obj_float_t;

const mp_obj_float_t mp_const_float_e_obj = {{&mp_type_float}, (mp_float_t)M_E};
const mp_obj_float_t mp_const_float_pi_obj = {{&mp_type_float}, (mp_float_t)M_PI};
#if MICROPY_PY_MATH_CONSTANTS
#ifndef NAN
#error NAN macro is not defined
#endif
const mp_obj_float_t mp_const_float_tau_obj = {{&mp_type_float}, (mp_float_t)(2.0 * M_PI)};
const mp_obj_float_t mp_const_float_inf_obj = {{&mp_type_float}, (mp_float_t)INFINITY};
const mp_obj_float_t mp_const_float_nan_obj = {{&mp_type_float}, (mp_float_t)NAN};
#endif

#endif

#define MICROPY_FLOAT_ZERO MICROPY_FLOAT_CONST(0.0)

#if MICROPY_FLOAT_HIGH_QUALITY_HASH
// must return actual integer value if it fits in mp_int_t
mp_int_t mp_float_hash(mp_float_t src) {
    mp_float_union_t u = {.f = src};
    mp_int_t val;
    const int adj_exp = (int)u.p.exp - MP_FLOAT_EXP_BIAS;
    if (adj_exp < 0) {
        // value < 1; must be sure to handle 0.0 correctly (ie return 0)
        val = u.i;
    } else {
        // if adj_exp is max then: u.p.frc==0 indicates inf, else NaN
        // else: 1 <= value
        mp_float_uint_t frc = u.p.frc | ((mp_float_uint_t)1 << MP_FLOAT_FRAC_BITS);

        if (adj_exp <= MP_FLOAT_FRAC_BITS) {
            // number may have a fraction; xor the integer part with the fractional part
            val = (frc >> (MP_FLOAT_FRAC_BITS - adj_exp))
                ^ (frc & (((mp_float_uint_t)1 << (MP_FLOAT_FRAC_BITS - adj_exp)) - 1));
        } else if ((unsigned int)adj_exp < MP_BITS_PER_BYTE * sizeof(mp_int_t) - 1) {
            // the number is a (big) whole integer and will fit in val's signed-width
            val = (mp_int_t)frc << (adj_exp - MP_FLOAT_FRAC_BITS);
        } else {
            // integer part will overflow val's width so just use what bits we can
            val = frc;
        }
    }

    if (u.p.sgn) {
        val = -(mp_uint_t)val;
    }

    return val;
}
#endif

static void float_print(const mp_print_t *print, mp_obj_t o_in, mp_print_kind_t kind) {
    (void)kind;
    mp_float_t o_val = mp_obj_float_get(o_in);
    mp_print_float(print, o_val, 'g', PF_FLAG_ALWAYS_DECIMAL, '\0', -1, MP_FLOAT_REPR_PREC);
}

static mp_obj_t float_make_new(const mp_obj_type_t *type_in, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    (void)type_in;
    mp_arg_check_num(n_args, n_kw, 0, 1, false);

    switch (n_args) {
        case 0:
            return mp_obj_new_float(0);

        case 1:
        default: {
            mp_buffer_info_t bufinfo;
            if (mp_get_buffer(args[0], &bufinfo, MP_BUFFER_READ)) {
                // a textual representation, parse it
                return mp_parse_num_float(bufinfo.buf, bufinfo.len, false, NULL);
            } else if (mp_obj_is_float(args[0])) {
                // a float, just return it
                return args[0];
            } else {
                // something else, try to cast it to a float
                mp_float_t f = mp_obj_get_float(args[0]);
                // FEMM patch 21: float(10**400) is CPython's OverflowError (it was inf)
                if (isinf(f) && mp_obj_is_int(args[0])) {
                    mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("int too large to convert to float"));
                }
                return mp_obj_new_float(f);
            }
        }
    }
}

static mp_obj_t float_unary_op(mp_unary_op_t op, mp_obj_t o_in) {
    mp_float_t val = mp_obj_float_get(o_in);
    switch (op) {
        case MP_UNARY_OP_BOOL:
            return mp_obj_new_bool(val != 0);
        case MP_UNARY_OP_HASH:
            return MP_OBJ_NEW_SMALL_INT(mp_float_hash(val));
        case MP_UNARY_OP_POSITIVE:
            return o_in;
        case MP_UNARY_OP_NEGATIVE:
            return mp_obj_new_float(-val);
        case MP_UNARY_OP_ABS: {
            if (signbit(val)) {
                return mp_obj_new_float(-val);
            } else {
                return o_in;
            }
        }
        default:
            return MP_OBJ_NULL;      // op not supported
    }
}

static mp_obj_t float_binary_op(mp_binary_op_t op, mp_obj_t lhs_in, mp_obj_t rhs_in) {
    mp_float_t lhs_val = mp_obj_float_get(lhs_in);
    #if MICROPY_PY_BUILTINS_COMPLEX
    if (mp_obj_is_type(rhs_in, &mp_type_complex)) {
        return mp_obj_real_complex_binary_op(op, lhs_val, rhs_in); // FEMM patch 15
    }
    #endif
    return mp_obj_float_binary_op(op, lhs_val, rhs_in);
}

// FEMM patch: expose the CPython numeric-tower attributes on float — x.real,
// x.imag, x.conjugate() — which MicroPython omits (unlike CPython 3.5+). Needed
// so .real/.imag/.conjugate work uniformly across float/int/complex; in
// particular block integrals now return a real float for real-valued quantities
// and legacy scripts still write result.real on them. float has no locals_dict,
// so any other attribute simply falls through to AttributeError.
static mp_obj_t float_conjugate(mp_obj_t self_in) {
    return self_in;  // conjugate of a real number is itself
}
static MP_DEFINE_CONST_FUN_OBJ_1(float_conjugate_obj, float_conjugate);

static void float_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) {
        return;  // load only
    }
    if (attr == MP_QSTR_real) {
        dest[0] = self_in;                  // real part of a float is itself
    } else if (attr == MP_QSTR_imag) {
        dest[0] = mp_obj_new_float(0);      // imaginary part is 0.0
    } else if (attr == MP_QSTR_conjugate) {
        dest[0] = MP_OBJ_FROM_PTR(&float_conjugate_obj);
        dest[1] = self_in;                  // bound method
    } else {
        dest[1] = MP_OBJ_SENTINEL;          // FEMM patch 21: on to locals_dict
    }
}

// FEMM patch 21: the rest of CPython's float methods -- hex, fromhex,
// as_integer_ratio, is_integer and from_number -- which MicroPython omits.
// hex and fromhex are CPython's (Objects/floatobject.c, float_hex_impl and
// float_fromhex_impl: the same digits, and fromhex's single correct rounding,
// subnormals and overflow included), so a float round-trips exactly through
// text in either direction.

static mp_obj_t float_is_integer(mp_obj_t self_in) {
    mp_float_t x = mp_obj_float_get(self_in);
    return mp_obj_new_bool(isfinite(x) && MICROPY_FLOAT_C_FUN(floor)(x) == x);
}
static MP_DEFINE_CONST_FUN_OBJ_1(float_is_integer_obj, float_is_integer);

static mp_obj_t float_as_integer_ratio(mp_obj_t self_in) {
    mp_float_t x = mp_obj_float_get(self_in);
    if (isinf(x)) {
        mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("cannot convert Infinity to integer ratio"));
    }
    if (isnan(x)) {
        mp_raise_ValueError(MP_ERROR_TEXT("cannot convert NaN to integer ratio"));
    }
    int e;
    mp_float_t m = MICROPY_FLOAT_C_FUN(frexp)(x, &e);
    for (int i = 0; i < 300 && m != MICROPY_FLOAT_C_FUN(floor)(m); i++) {
        m *= 2;
        e--;
    }
    mp_obj_t num = mp_obj_new_int_from_float(m), den = MP_OBJ_NEW_SMALL_INT(1);
    if (e > 0) {
        num = mp_binary_op(MP_BINARY_OP_LSHIFT, num, MP_OBJ_NEW_SMALL_INT(e));
    } else {
        den = mp_binary_op(MP_BINARY_OP_LSHIFT, den, MP_OBJ_NEW_SMALL_INT(-e));
    }
    mp_obj_t t[2] = { num, den };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(float_as_integer_ratio_obj, float_as_integer_ratio);

static char femm_hex_char(int d) {
    return "0123456789abcdef"[d & 15];
}

static mp_obj_t float_hex(mp_obj_t self_in) {
    mp_float_t x = mp_obj_float_get(self_in);
    if (isnan(x)) {
        return mp_obj_new_str("nan", 3);
    }
    if (isinf(x)) {
        return x > 0 ? mp_obj_new_str("inf", 3) : mp_obj_new_str("-inf", 4);
    }
    if (x == 0) {
        return MICROPY_FLOAT_C_FUN(copysign)(1, x) < 0 ? mp_obj_new_str("-0x0.0p+0", 9) : mp_obj_new_str("0x0.0p+0", 8);
    }
    int e, shift;
    mp_float_t m = MICROPY_FLOAT_C_FUN(frexp)(MICROPY_FLOAT_C_FUN(fabs)(x), &e);
    shift = 1 - ((DBL_MIN_EXP - e) > 0 ? (DBL_MIN_EXP - e) : 0);
    m = MICROPY_FLOAT_C_FUN(ldexp)(m, shift);
    e -= shift;
    char s[32];
    int si = 0;
    s[si++] = femm_hex_char((int)m);
    m -= (int)m;
    s[si++] = '.';
    for (int i = 0; i < 13; i++) {
        m *= 16;
        s[si++] = femm_hex_char((int)m);
        m -= (int)m;
    }
    s[si] = 0;
    vstr_t vstr;
    vstr_init(&vstr, 32);
    vstr_printf(&vstr, "%s0x%sp%c%d", x < 0 ? "-" : "", s, e < 0 ? '-' : '+', e < 0 ? -e : e);
    return mp_obj_new_str_from_vstr(&vstr);
}
static MP_DEFINE_CONST_FUN_OBJ_1(float_hex_obj, float_hex);

static int femm_hex_from_char(char c) {
    if (c >= '0' && c <= '9') {
        return c - '0';
    }
    if (c >= 'a' && c <= 'f') {
        return c - 'a' + 10;
    }
    if (c >= 'A' && c <= 'F') {
        return c - 'A' + 10;
    }
    return -1;
}

static bool femm_isspace(char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v';
}

static bool femm_casecmp(const char *p, const char *w, size_t n) {
    for (size_t k = 0; k < n; k++) {
        char c = p[k];
        if (c >= 'A' && c <= 'Z') {
            c = (char)(c - 'A' + 'a');
        }
        if (c != w[k]) {
            return false;
        }
    }
    return true;
}

// CPython's _Py_parse_inf_or_nan: an optional sign and inf, infinity or nan
// in any case; *end is s when there is none
static double femm_parse_inf_or_nan(const char *s, const char *s_end, const char **end) {
    const char *p = s;
    bool neg = false;
    if (p < s_end && (*p == '-' || *p == '+')) {
        neg = *p == '-';
        p++;
    }
    size_t left = (size_t)(s_end - p);
    if (left >= 8 && femm_casecmp(p, "infinity", 8)) {
        *end = p + 8;
        return neg ? -INFINITY : INFINITY;
    }
    if (left >= 3 && femm_casecmp(p, "inf", 3)) {
        *end = p + 3;
        return neg ? -INFINITY : INFINITY;
    }
    if (left >= 3 && femm_casecmp(p, "nan", 3)) {
        *end = p + 3;
        return neg ? -NAN : NAN;
    }
    *end = s;
    return 0;
}

static mp_obj_t float_fromhex(mp_obj_t type_in, mp_obj_t string) {
    (void)type_in;
    size_t length;
    const char *s = mp_obj_str_get_data(string, &length);
    const char *s_end = s + length, *coeff_start, *s_store, *coeff_end, *exp_start;
    double x;
    long exp, top_exp, lsb, key_digit;
    int half_eps, digit, round_up, negate = 0;
    long ndigits, fdigits, i;

    while (s < s_end && femm_isspace(*s)) {
        s++;
    }
    x = femm_parse_inf_or_nan(s, s_end, &coeff_end);
    if (coeff_end != s) {
        s = coeff_end;
        goto finished;
    }
    if (s < s_end && *s == '-') {
        s++;
        negate = 1;
    } else if (s < s_end && *s == '+') {
        s++;
    }
    s_store = s;
    if (s < s_end && *s == '0') {
        s++;
        if (s < s_end && (*s == 'x' || *s == 'X')) {
            s++;
        } else {
            s = s_store;
        }
    }
    coeff_start = s;
    while (s < s_end && femm_hex_from_char(*s) >= 0) {
        s++;
    }
    s_store = s;
    if (s < s_end && *s == '.') {
        s++;
        while (s < s_end && femm_hex_from_char(*s) >= 0) {
            s++;
        }
        coeff_end = s - 1;
    } else {
        coeff_end = s;
    }
    ndigits = coeff_end - coeff_start;
    fdigits = coeff_end - s_store;
    if (ndigits == 0) {
        goto parse_error;
    }
    {
        long lim1 = DBL_MIN_EXP - DBL_MANT_DIG - LONG_MIN / 2, lim2 = LONG_MAX / 2 + 1 - DBL_MAX_EXP;
        if (ndigits > (lim1 < lim2 ? lim1 : lim2) / 4) {
            mp_raise_ValueError(MP_ERROR_TEXT("hexadecimal string too long to convert"));
        }
    }
    if (s < s_end && (*s == 'p' || *s == 'P')) {
        s++;
        exp_start = s;
        if (s < s_end && (*s == '-' || *s == '+')) {
            s++;
        }
        if (!(s < s_end && '0' <= *s && *s <= '9')) {
            goto parse_error;
        }
        s++;
        while (s < s_end && '0' <= *s && *s <= '9') {
            s++;
        }
        // strtol of the digits, saturating as strtol does
        bool eneg = *exp_start == '-';
        const char *q = (*exp_start == '-' || *exp_start == '+') ? exp_start + 1 : exp_start;
        exp = 0;
        for (; q < s; q++) {
            if (exp > (LONG_MAX - 9) / 10) {
                exp = LONG_MAX;
                break;
            }
            exp = exp * 10 + (*q - '0');
        }
        if (eneg) {
            exp = exp == LONG_MAX ? LONG_MIN : -exp;
        }
    } else {
        exp = 0;
    }

    #define HEX_DIGIT(j) femm_hex_from_char(*((j) < fdigits ? coeff_end - (j) : coeff_end - 1 - (j)))

    while (ndigits > 0 && HEX_DIGIT(ndigits - 1) == 0) {
        ndigits--;
    }
    if (ndigits == 0 || exp < LONG_MIN / 2) {
        x = 0.0;
        goto finished;
    }
    if (exp > LONG_MAX / 2) {
        goto overflow_error;
    }
    exp = exp - 4 * fdigits;
    top_exp = exp + 4 * (ndigits - 1);
    for (digit = HEX_DIGIT(ndigits - 1); digit != 0; digit /= 2) {
        top_exp++;
    }
    if (top_exp < DBL_MIN_EXP - DBL_MANT_DIG) {
        x = 0.0;
        goto finished;
    }
    if (top_exp > DBL_MAX_EXP) {
        goto overflow_error;
    }
    lsb = (top_exp > DBL_MIN_EXP ? top_exp : (long)DBL_MIN_EXP) - DBL_MANT_DIG;
    x = 0.0;
    if (exp >= lsb) {
        for (i = ndigits - 1; i >= 0; i--) {
            x = 16.0 * x + HEX_DIGIT(i);
        }
        x = ldexp(x, (int)exp);
        goto finished;
    }
    half_eps = 1 << (int)((lsb - exp - 1) % 4);
    key_digit = (lsb - exp - 1) / 4;
    for (i = ndigits - 1; i > key_digit; i--) {
        x = 16.0 * x + HEX_DIGIT(i);
    }
    digit = HEX_DIGIT(key_digit);
    x = 16.0 * x + (double)(digit & (16 - 2 * half_eps));
    if ((digit & half_eps) != 0) {
        round_up = 0;
        if ((digit & (3 * half_eps - 1)) != 0 || (half_eps == 8 &&
                                                  key_digit + 1 < ndigits && (HEX_DIGIT(key_digit + 1) & 1) != 0)) {
            round_up = 1;
        } else {
            for (i = key_digit - 1; i >= 0; i--) {
                if (HEX_DIGIT(i) != 0) {
                    round_up = 1;
                    break;
                }
            }
        }
        if (round_up) {
            x += 2 * half_eps;
            if (top_exp == DBL_MAX_EXP && x == ldexp((double)(2 * half_eps), DBL_MANT_DIG)) {
                goto overflow_error;
            }
        }
    }
    x = ldexp(x, (int)(exp + 4 * key_digit));
    #undef HEX_DIGIT

finished:
    while (s < s_end && femm_isspace(*s)) {
        s++;
    }
    if (s != s_end) {
        goto parse_error;
    }
    return mp_obj_new_float(negate ? -x : x);

overflow_error:
    mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("hexadecimal value too large to represent as a float"));

parse_error:
    mp_raise_ValueError(MP_ERROR_TEXT("invalid hexadecimal floating-point string"));
}
static MP_DEFINE_CONST_FUN_OBJ_2(float_fromhex_fun_obj, float_fromhex);
static MP_DEFINE_CONST_CLASSMETHOD_OBJ(float_fromhex_obj, MP_ROM_PTR(&float_fromhex_fun_obj));

// float.from_number(x): a real number as a float; a string, complex or None
// is refused, as CPython's
static mp_obj_t float_from_number(mp_obj_t type_in, mp_obj_t x) {
    (void)type_in;
    if (mp_obj_is_str_or_bytes(x) || mp_obj_is_type(x, &mp_type_complex) || x == mp_const_none) {
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("must be real number, not %s"), mp_obj_get_type_str(x));
    }
    mp_float_t f = mp_obj_get_float(x);
    if (isinf(f) && mp_obj_is_int(x)) {
        mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("int too large to convert to float"));
    }
    return mp_obj_new_float(f);
}
static MP_DEFINE_CONST_FUN_OBJ_2(float_from_number_fun_obj, float_from_number);
static MP_DEFINE_CONST_CLASSMETHOD_OBJ(float_from_number_obj, MP_ROM_PTR(&float_from_number_fun_obj));

static const mp_rom_map_elem_t float_locals_dict_table[] = {
    { MP_ROM_QSTR(MP_QSTR_hex), MP_ROM_PTR(&float_hex_obj) },
    { MP_ROM_QSTR(MP_QSTR_fromhex), MP_ROM_PTR(&float_fromhex_obj) },
    { MP_ROM_QSTR(MP_QSTR_as_integer_ratio), MP_ROM_PTR(&float_as_integer_ratio_obj) },
    { MP_ROM_QSTR(MP_QSTR_is_integer), MP_ROM_PTR(&float_is_integer_obj) },
    { MP_ROM_QSTR(MP_QSTR_from_number), MP_ROM_PTR(&float_from_number_obj) },
};
static MP_DEFINE_CONST_DICT(float_locals_dict, float_locals_dict_table);

MP_DEFINE_CONST_OBJ_TYPE(
    mp_type_float, MP_QSTR_float, MP_TYPE_FLAG_EQ_NOT_REFLEXIVE | MP_TYPE_FLAG_EQ_CHECKS_OTHER_TYPE,
    make_new, float_make_new,
    print, float_print,
    unary_op, float_unary_op,
    binary_op, float_binary_op,
    attr, float_attr,
    locals_dict, &float_locals_dict
    );

#if MICROPY_OBJ_REPR != MICROPY_OBJ_REPR_C && MICROPY_OBJ_REPR != MICROPY_OBJ_REPR_D

mp_obj_t mp_obj_new_float(mp_float_t value) {
    // Don't use mp_obj_malloc here to avoid extra function call overhead.
    mp_obj_float_t *o = m_new_obj(mp_obj_float_t);
    o->base.type = &mp_type_float;
    o->value = value;
    return MP_OBJ_FROM_PTR(o);
}

mp_float_t mp_obj_float_get(mp_obj_t self_in) {
    assert(mp_obj_is_float(self_in));
    mp_obj_float_t *self = MP_OBJ_TO_PTR(self_in);
    return self->value;
}

#endif

static void mp_obj_float_divmod(mp_float_t *x, mp_float_t *y) {
    // logic here follows that of CPython
    // https://docs.python.org/3/reference/expressions.html#binary-arithmetic-operations
    // x == (x//y)*y + (x%y)
    // divmod(x, y) == (x//y, x%y)
    mp_float_t mod = MICROPY_FLOAT_C_FUN(fmod)(*x, *y);
    mp_float_t div = (*x - mod) / *y;

    // Python specs require that mod has same sign as second operand
    if (mod == MICROPY_FLOAT_ZERO) {
        mod = MICROPY_FLOAT_C_FUN(copysign)(MICROPY_FLOAT_ZERO, *y);
    } else {
        if ((mod < MICROPY_FLOAT_ZERO) != (*y < MICROPY_FLOAT_ZERO)) {
            mod += *y;
            div -= MICROPY_FLOAT_CONST(1.0);
        }
    }

    mp_float_t floordiv;
    if (div == MICROPY_FLOAT_ZERO) {
        // if division is zero, take the correct sign of zero
        floordiv = MICROPY_FLOAT_C_FUN(copysign)(MICROPY_FLOAT_ZERO, *x / *y);
    } else {
        // Python specs require that x == (x//y)*y + (x%y)
        floordiv = MICROPY_FLOAT_C_FUN(floor)(div);
        if (div - floordiv > MICROPY_FLOAT_CONST(0.5)) {
            floordiv += MICROPY_FLOAT_CONST(1.0);
        }
    }

    // return results
    *x = floordiv;
    *y = mod;
}

mp_obj_t mp_obj_float_binary_op(mp_binary_op_t op, mp_float_t lhs_val, mp_obj_t rhs_in) {
    mp_float_t rhs_val;
    if (!mp_obj_get_float_maybe(rhs_in, &rhs_val)) {
        return MP_OBJ_NULL; // op not supported
    }
    // FEMM patch 21: an int too big for a float, in arithmetic with a float,
    // is CPython's OverflowError ("int too large to convert to float"; it was
    // inf). Not in a comparison, which takes it as inf and so orders it
    // correctly against every finite float.
    if (isinf(rhs_val) && mp_obj_is_int(rhs_in) && op > MP_BINARY_OP_EXCEPTION_MATCH) {
        mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("int too large to convert to float"));
    }

    switch (op) {
        case MP_BINARY_OP_ADD:
        case MP_BINARY_OP_INPLACE_ADD:
            lhs_val += rhs_val;
            break;
        case MP_BINARY_OP_SUBTRACT:
        case MP_BINARY_OP_INPLACE_SUBTRACT:
            lhs_val -= rhs_val;
            break;
        case MP_BINARY_OP_MULTIPLY:
        case MP_BINARY_OP_INPLACE_MULTIPLY:
            lhs_val *= rhs_val;
            break;
        case MP_BINARY_OP_FLOOR_DIVIDE:
        case MP_BINARY_OP_INPLACE_FLOOR_DIVIDE:
            if (rhs_val == 0) {
            zero_division_error:
                mp_raise_msg(&mp_type_ZeroDivisionError, MP_ERROR_TEXT("divide by zero"));
            }
            // Python specs require that x == (x//y)*y + (x%y) so we must
            // call divmod to compute the correct floor division, which
            // returns the floor divide in lhs_val.
            mp_obj_float_divmod(&lhs_val, &rhs_val);
            break;
        case MP_BINARY_OP_TRUE_DIVIDE:
        case MP_BINARY_OP_INPLACE_TRUE_DIVIDE:
            if (rhs_val == 0) {
                goto zero_division_error;
            }
            lhs_val /= rhs_val;
            break;
        case MP_BINARY_OP_MODULO:
        case MP_BINARY_OP_INPLACE_MODULO:
            if (rhs_val == MICROPY_FLOAT_ZERO) {
                goto zero_division_error;
            }
            lhs_val = MICROPY_FLOAT_C_FUN(fmod)(lhs_val, rhs_val);
            // Python specs require that mod has same sign as second operand
            if (lhs_val == MICROPY_FLOAT_ZERO) {
                lhs_val = MICROPY_FLOAT_C_FUN(copysign)(0.0, rhs_val);
            } else {
                if ((lhs_val < MICROPY_FLOAT_ZERO) != (rhs_val < MICROPY_FLOAT_ZERO)) {
                    lhs_val += rhs_val;
                }
            }
            break;
        case MP_BINARY_OP_POWER:
        case MP_BINARY_OP_INPLACE_POWER:
            if (lhs_val == 0 && rhs_val < 0 && !isinf(rhs_val)) {
                goto zero_division_error;
            }
            // FEMM patch 22: not for -inf, whose powers are IEEE's special
            // values, as CPython's float_pow takes them first: (-inf) ** 0.5 is
            // inf, (-inf) ** -0.5 is 0.0 (they came out complex)
            if (lhs_val < 0 && !isinf(lhs_val) && rhs_val != MICROPY_FLOAT_C_FUN(floor)(rhs_val) && !isnan(rhs_val)) {
                #if MICROPY_PY_BUILTINS_COMPLEX
                return mp_obj_complex_binary_op(MP_BINARY_OP_POWER, lhs_val, 0, rhs_in);
                #else
                mp_raise_ValueError(MP_ERROR_TEXT("complex values not supported"));
                #endif
            }
            #if MICROPY_PY_MATH_POW_FIX_NAN // Also see modmath.c.
            if (lhs_val == MICROPY_FLOAT_CONST(1.0) || rhs_val == MICROPY_FLOAT_CONST(0.0)) {
                lhs_val = MICROPY_FLOAT_CONST(1.0);
                break;
            }
            if (isnan(rhs_val)) {
                lhs_val = rhs_val;
                break;
            }
            #endif
            {
                mp_float_t base = lhs_val;
                lhs_val = MICROPY_FLOAT_C_FUN(pow)(lhs_val, rhs_val);
                // FEMM patch 22: an infinity from finite numbers is CPython's
                // OverflowError(34, 'Result too large'), as math.pow's (patch
                // 21); 10.0 ** 400 was inf
                if (isinf(lhs_val) && isfinite(base) && isfinite(rhs_val)) {
                    mp_obj_t eargs[2] = {MP_OBJ_NEW_SMALL_INT(34), mp_obj_new_str("Result too large", 16)};
                    nlr_raise(mp_obj_new_exception_args(&mp_type_OverflowError, 2, eargs));
                }
            }
            break;
        case MP_BINARY_OP_DIVMOD: {
            if (rhs_val == 0) {
                goto zero_division_error;
            }
            mp_obj_float_divmod(&lhs_val, &rhs_val);
            mp_obj_t tuple[2] = {
                mp_obj_new_float(lhs_val),
                mp_obj_new_float(rhs_val),
            };
            return mp_obj_new_tuple(2, tuple);
        }
        case MP_BINARY_OP_LESS:
            return mp_obj_new_bool(lhs_val < rhs_val);
        case MP_BINARY_OP_MORE:
            return mp_obj_new_bool(lhs_val > rhs_val);
        case MP_BINARY_OP_EQUAL:
            return mp_obj_new_bool(lhs_val == rhs_val);
        case MP_BINARY_OP_LESS_EQUAL:
            return mp_obj_new_bool(lhs_val <= rhs_val);
        case MP_BINARY_OP_MORE_EQUAL:
            return mp_obj_new_bool(lhs_val >= rhs_val);

        default:
            return MP_OBJ_NULL; // op not supported
    }
    return mp_obj_new_float(lhs_val);
}

#endif // MICROPY_PY_BUILTINS_FLOAT
