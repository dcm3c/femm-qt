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
#include <assert.h>

#include "py/parsenum.h"
#include "py/runtime.h"
#include "py/objstr.h"  // FEMM patch 21: mp_obj_is_str_or_bytes, for from_number

#if MICROPY_PY_BUILTINS_COMPLEX

#include <math.h>
#include "py/formatfloat.h"

// FEMM patch 12: femm's complex arithmetic (common/complex_c.h, in femm_common),
// so that a script's quotient and power agree with the solvers', bit for bit.
void femm_cquot(double ar, double ai, double br, double bi, double *rr, double *ri);
void femm_cpow(double ar, double ai, double br, double bi, double *rr, double *ri);
// FEMM patch 15: CPython 3.14+'s complex product (C11 Annex G's infinities)
void femm_cprod(double ar, double ai, double br, double bi, double *rr, double *ri);

typedef struct _mp_obj_complex_t {
    mp_obj_base_t base;
    mp_float_t real;
    mp_float_t imag;
} mp_obj_complex_t;

static void complex_print(const mp_print_t *print, mp_obj_t o_in, mp_print_kind_t kind) {
    (void)kind;
    mp_obj_complex_t *o = MP_OBJ_TO_PTR(o_in);
    const char *suffix;
    int flags = 0;
    // FEMM patch 20: the real part is left out only when it is +0.0, as in
    // CPython's complex_repr (copysign(1, real) == 1). Upstream tested
    // real != 0, which is false for -0.0, so complex(-0.0, 1) printed "1j"
    // where CPython prints "(-0+1j)".
    if (o->real != 0 || signbit(o->real)) {
        mp_print_str(print, "(");
        mp_print_float(print, o->real, 'g', 0, '\0', -1, MP_FLOAT_REPR_PREC);
        flags = PF_FLAG_SHOW_SIGN;
        suffix = "j)";
    } else {
        suffix = "j";
    }
    mp_print_float(print, o->imag, 'g', flags, '\0', -1, MP_FLOAT_REPR_PREC);
    mp_print_str(print, suffix);
}

static mp_obj_t complex_make_new(const mp_obj_type_t *type_in, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    (void)type_in;
    mp_arg_check_num(n_args, n_kw, 0, 2, false);

    switch (n_args) {
        case 0:
            return mp_obj_new_complex(0, 0);

        case 1:
            if (mp_obj_is_str(args[0])) {
                // a string, parse it
                size_t l;
                const char *s = mp_obj_str_get_data(args[0], &l);
                return mp_parse_num_complex(s, l, NULL);
            } else if (mp_obj_is_type(args[0], &mp_type_complex)) {
                // a complex, just return it
                return args[0];
            } else {
                mp_float_t real, imag;
                mp_obj_get_complex(args[0], &real, &imag);
                return mp_obj_new_complex(real, imag);
            }

        case 2:
        default: {
            // FEMM patch 08: the imaginary part is the second argument as
            // given when the first is not complex, as in CPython. Upstream
            // started from imag = 0 and added it, and 0.0 + -0.0 is +0.0, so
            // complex(1.5, -0.0) lost the sign that puts it on the lower side
            // of a branch cut (cmath.asin(complex(1.5, -0.0)) came out on the
            // wrong side).
            mp_float_t real, imag, imag1 = 0;
            bool first_complex = mp_obj_is_type(args[0], &mp_type_complex);
            if (first_complex) {
                mp_obj_complex_get(args[0], &real, &imag1);
            } else {
                real = mp_obj_get_float(args[0]);
            }
            if (mp_obj_is_type(args[1], &mp_type_complex)) {
                mp_float_t real2, imag2;
                mp_obj_complex_get(args[1], &real2, &imag2);
                real -= imag2;
                imag = real2;
            } else {
                imag = mp_obj_get_float(args[1]);
            }
            if (first_complex) {
                imag += imag1;
            }
            return mp_obj_new_complex(real, imag);
        }
    }
}

static mp_obj_t complex_unary_op(mp_unary_op_t op, mp_obj_t o_in) {
    mp_obj_complex_t *o = MP_OBJ_TO_PTR(o_in);
    switch (op) {
        case MP_UNARY_OP_BOOL:
            return mp_obj_new_bool(o->real != 0 || o->imag != 0);
        case MP_UNARY_OP_HASH:
            return MP_OBJ_NEW_SMALL_INT(mp_float_hash(o->real) ^ mp_float_hash(o->imag));
        case MP_UNARY_OP_POSITIVE:
            return o_in;
        case MP_UNARY_OP_NEGATIVE:
            return mp_obj_new_complex(-o->real, -o->imag);
        // FEMM patch 09: hypot, as CPython uses. sqrt(re*re + im*im) squared
        // the parts first, so abs(1e200+1e200j) was inf and abs(1e-200+1e-200j)
        // was 0.0; hypot scales and is exact to the last bit or so.
        case MP_UNARY_OP_ABS:
            return mp_obj_new_float(MICROPY_FLOAT_C_FUN(hypot)(o->real, o->imag));
        // FEMM patch: int(z) extracts the real part and truncates to int.
        case MP_UNARY_OP_INT_MAYBE:
            return mp_obj_new_int_from_float(o->real);
        default:
            return MP_OBJ_NULL;      // op not supported
    }
}

static mp_obj_t complex_binary_op(mp_binary_op_t op, mp_obj_t lhs_in, mp_obj_t rhs_in) {
    mp_obj_complex_t *lhs = MP_OBJ_TO_PTR(lhs_in);
    return mp_obj_complex_binary_op(op, lhs->real, lhs->imag, rhs_in);
}

// FEMM patch: complex.conjugate() for parity with float/int and CPython (real
// and imag already handled below; conjugate rounds out the numeric tower so
// x.conjugate() works on any numeric x).
static mp_obj_t complex_conjugate(mp_obj_t self_in) {
    mp_obj_complex_t *self = MP_OBJ_TO_PTR(self_in);
    return mp_obj_new_complex(self->real, -self->imag);
}
static MP_DEFINE_CONST_FUN_OBJ_1(complex_conjugate_obj, complex_conjugate);

static void complex_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) {
        // not load attribute
        return;
    }
    mp_obj_complex_t *self = MP_OBJ_TO_PTR(self_in);
    if (attr == MP_QSTR_real) {
        dest[0] = mp_obj_new_float(self->real);
    } else if (attr == MP_QSTR_imag) {
        dest[0] = mp_obj_new_float(self->imag);
    } else if (attr == MP_QSTR_conjugate) {
        dest[0] = MP_OBJ_FROM_PTR(&complex_conjugate_obj);
        dest[1] = self_in;
    } else {
        dest[1] = MP_OBJ_SENTINEL;   // FEMM patch 21: on to locals_dict
    }
}

// FEMM patch 21: complex.from_number(x), CPython 3.14's: a number as a
// complex; a string or None is refused
static mp_obj_t complex_from_number(mp_obj_t type_in, mp_obj_t x) {
    (void)type_in;
    if (mp_obj_is_type(x, &mp_type_complex)) {
        mp_float_t re, im;
        mp_obj_get_complex(x, &re, &im);
        return mp_obj_new_complex(re, im);
    }
    if (mp_obj_is_str_or_bytes(x) || x == mp_const_none) {
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("must be real number, not %s"), mp_obj_get_type_str(x));
    }
    mp_float_t f = mp_obj_get_float(x);
    if (isinf(f) && mp_obj_is_int(x)) {
        mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("int too large to convert to float"));
    }
    return mp_obj_new_complex(f, 0);
}
static MP_DEFINE_CONST_FUN_OBJ_2(complex_from_number_fun_obj, complex_from_number);
static MP_DEFINE_CONST_CLASSMETHOD_OBJ(complex_from_number_obj, MP_ROM_PTR(&complex_from_number_fun_obj));

static const mp_rom_map_elem_t complex_locals_dict_table[] = {
    { MP_ROM_QSTR(MP_QSTR_from_number), MP_ROM_PTR(&complex_from_number_obj) },
};
static MP_DEFINE_CONST_DICT(complex_locals_dict, complex_locals_dict_table);

MP_DEFINE_CONST_OBJ_TYPE(
    mp_type_complex, MP_QSTR_complex, MP_TYPE_FLAG_EQ_NOT_REFLEXIVE | MP_TYPE_FLAG_EQ_CHECKS_OTHER_TYPE,
    make_new, complex_make_new,
    print, complex_print,
    unary_op, complex_unary_op,
    binary_op, complex_binary_op,
    attr, complex_attr,
    locals_dict, &complex_locals_dict
    );

mp_obj_t mp_obj_new_complex(mp_float_t real, mp_float_t imag) {
    mp_obj_complex_t *o = mp_obj_malloc(mp_obj_complex_t, &mp_type_complex);
    o->real = real;
    o->imag = imag;
    return MP_OBJ_FROM_PTR(o);
}

void mp_obj_complex_get(mp_obj_t self_in, mp_float_t *real, mp_float_t *imag) {
    assert(mp_obj_is_type(self_in, &mp_type_complex));
    mp_obj_complex_t *self = MP_OBJ_TO_PTR(self_in);
    *real = self->real;
    *imag = self->imag;
}

// FEMM patch 15: a REAL left operand with a complex right one, as CPython 3.14+
// computes it (Objects/complexobject.c, _Py_rc_sum/_diff/_prod/_quot; C11
// Annex G): x + complex(c, d) is complex(x + c, d), x - complex(c, d) is
// complex(x - c, -d) -- so 1.5 - 0j is (1.5-0j), the -0 kept --, x * complex(c,
// d) is complex(x * c, x * d), and x / complex(c, d) is Smith's quotient
// without the numerator's imaginary part (0.0 / (1e-300+0j) is -0j). Every
// other operator treats x as complex(x, 0), as CPython does. Called by the
// float, int and small-int operators, which passed complex(x, 0) before.
mp_obj_t mp_obj_real_complex_binary_op(mp_binary_op_t op, mp_float_t a, mp_obj_t rhs_in) {
    mp_float_t c, d;
    if (!mp_obj_get_complex_maybe(rhs_in, &c, &d)) {
        return MP_OBJ_NULL;
    }
    mp_float_t rr, ri;
    switch (op) {
        case MP_BINARY_OP_ADD:
        case MP_BINARY_OP_INPLACE_ADD:
            rr = a + c;
            ri = d;
            break;
        case MP_BINARY_OP_SUBTRACT:
        case MP_BINARY_OP_INPLACE_SUBTRACT:
            rr = a - c;
            ri = -d;
            break;
        case MP_BINARY_OP_MULTIPLY:
        case MP_BINARY_OP_INPLACE_MULTIPLY:
            rr = c * a;
            ri = d * a;
            break;
        case MP_BINARY_OP_TRUE_DIVIDE:
        case MP_BINARY_OP_INPLACE_TRUE_DIVIDE: {
            mp_float_t abr = c < 0 ? -c : c;
            mp_float_t abi = d < 0 ? -d : d;
            if (abr >= abi) {
                if (abr == 0) {
                    mp_raise_msg(&mp_type_ZeroDivisionError, MP_ERROR_TEXT("complex divide by zero"));
                }
                mp_float_t ratio = d / c;
                mp_float_t denom = c + d * ratio;
                rr = a / denom;
                ri = (-a * ratio) / denom;
            } else if (abi >= abr) {
                mp_float_t ratio = c / d;
                mp_float_t denom = c * ratio + d;
                rr = (a * ratio) / denom;
                ri = (-a) / denom;
            } else {
                rr = ri = MICROPY_FLOAT_C_FUN(nan)("");
            }
            if (isnan(rr) && isnan(ri) && isfinite(a) && (isinf(abr) || isinf(abi))) {
                mp_float_t x = MICROPY_FLOAT_C_FUN(copysign)(isinf(c) ? 1.0 : 0.0, c);
                mp_float_t y = MICROPY_FLOAT_C_FUN(copysign)(isinf(d) ? 1.0 : 0.0, d);
                rr = 0.0 * (a * x);
                ri = 0.0 * (-a * y);
            }
            break;
        }
        default:
            return mp_obj_complex_binary_op(op, a, 0, rhs_in);
    }
    return mp_obj_new_complex(rr, ri);
}

mp_obj_t mp_obj_complex_binary_op(mp_binary_op_t op, mp_float_t lhs_real, mp_float_t lhs_imag, mp_obj_t rhs_in) {
    mp_float_t rhs_real, rhs_imag;
    if (!mp_obj_get_complex_maybe(rhs_in, &rhs_real, &rhs_imag)) {
        return MP_OBJ_NULL; // op not supported
    }

    // FEMM patch 15: a REAL right operand (an int, a float, a bool) is used as
    // it is, not as complex(x, 0) -- CPython 3.14+'s mixed-mode arithmetic,
    // C11 Annex G.5.1: complex(a, b) + x is complex(a + x, b), so the sign of
    // b's zero survives ((1-0j) + 1 is (2-0j)), and complex(a, b) * x is
    // complex(a * x, b * x), with no inf * 0 nan from the missing part.
    bool rhs_is_real = !mp_obj_is_type(rhs_in, &mp_type_complex);

    switch (op) {
        case MP_BINARY_OP_ADD:
        case MP_BINARY_OP_INPLACE_ADD:
            lhs_real += rhs_real;
            if (!rhs_is_real) {
                lhs_imag += rhs_imag;
            }
            break;
        case MP_BINARY_OP_SUBTRACT:
        case MP_BINARY_OP_INPLACE_SUBTRACT:
            lhs_real -= rhs_real;
            if (!rhs_is_real) {
                lhs_imag -= rhs_imag;
            }
            break;
        case MP_BINARY_OP_MULTIPLY:
        case MP_BINARY_OP_INPLACE_MULTIPLY: {
            // (FEMM patch 12: the division no longer jumps here, so no label)
            if (rhs_is_real) {
                lhs_real *= rhs_real;
                lhs_imag *= rhs_real;
            } else {
                // FEMM patch 15: CPython 3.14+'s product (common/complex_c.h)
                femm_cprod(lhs_real, lhs_imag, rhs_real, rhs_imag, &lhs_real, &lhs_imag);
            }
            break;
        }
        case MP_BINARY_OP_FLOOR_DIVIDE:
        case MP_BINARY_OP_INPLACE_FLOOR_DIVIDE:
            mp_raise_TypeError(MP_ERROR_TEXT("can't truncate-divide a complex number"));

        case MP_BINARY_OP_TRUE_DIVIDE:
        case MP_BINARY_OP_INPLACE_TRUE_DIVIDE:
            if (rhs_real == 0 && rhs_imag == 0) {
                mp_raise_msg(&mp_type_ZeroDivisionError, MP_ERROR_TEXT("complex divide by zero"));
            }
            if (!mp_obj_is_type(rhs_in, &mp_type_complex)) {
                // a REAL divisor (an int, a float, a bool): component by
                // component, as femm's CComplex / double and C99's mixed
                // arithmetic divide. It keeps the sign of a zero that Smith's
                // method, handed (x, 0), would lose: log10(1e-300-0j) is
                // log(z) / ln 10 and must keep its -0j.
                lhs_real /= rhs_real;
                lhs_imag /= rhs_real;
            } else {
                // FEMM patch 12: femm's quotient (common/complex_c.h), which is
                // CPython's -- Smith's method, one rounding per component. This
                // divided by |z|^2, which overflows and underflows: (1e200+1e200j)
                // over itself was nan+nanj, and 1e-200j over itself 0j.
                femm_cquot(lhs_real, lhs_imag, rhs_real, rhs_imag, &lhs_real, &lhs_imag);
            }
            break;

        case MP_BINARY_OP_POWER:
        case MP_BINARY_OP_INPLACE_POWER: {
            // FEMM patch 12: femm's power (common/complex_c.h), CPython's
            // complex_pow: an integral exponent within +-100 by repeated
            // squaring ((1j)**2 is exactly -1, not -1+1.2e-16j), anything else
            // in polar form. A zero base to a negative or complex power raises,
            // as CPython does; any other zero base is computed like any other
            // base, as CPython computes it (so (-0j)**2 is 0j). This tested
            // sqrt(re^2+im^2) == 0, which underflows, so (1e-200)**0.5 was 0.
            // FEMM patch 22: CPython 3.15's message, and its errno rules after
            // the power: a ** -n of a power a ** n that underflowed to zero is
            // 1 / 0, its ZeroDivisionError (c_quot's EDOM), and an infinite
            // part is its OverflowError (_Py_ADJUST_ERANGE2), infinite operands
            // included -- (1e200j)**2 was -inf+nanj, (1e-200j)**-2 inf+nanj
            if (lhs_real == 0 && lhs_imag == 0 && !(rhs_imag == 0 && rhs_real >= 0)) {
                mp_raise_msg(&mp_type_ZeroDivisionError, MP_ERROR_TEXT("zero to a negative or complex power"));
            }
            if (rhs_imag == 0 && rhs_real < 0 && rhs_real >= -100 && rhs_real == MICROPY_FLOAT_C_FUN(floor)(rhs_real)) {
                mp_float_t pr, pi;
                femm_cpow(lhs_real, lhs_imag, -rhs_real, 0, &pr, &pi);
                if (pr == 0 && pi == 0) {
                    mp_raise_msg(&mp_type_ZeroDivisionError, MP_ERROR_TEXT("zero to a negative or complex power"));
                }
            }
            femm_cpow(lhs_real, lhs_imag, rhs_real, rhs_imag, &lhs_real, &lhs_imag);
            if (isinf(lhs_real) || isinf(lhs_imag)) {
                mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("complex exponentiation"));
            }
            break;
        }

        case MP_BINARY_OP_EQUAL:
            return mp_obj_new_bool(lhs_real == rhs_real && lhs_imag == rhs_imag);

        // FEMM patch: compare on real part (matches Lua CComplex __lt/__le).
        case MP_BINARY_OP_LESS:
            return mp_obj_new_bool(lhs_real < rhs_real);
        case MP_BINARY_OP_MORE:
            return mp_obj_new_bool(lhs_real > rhs_real);
        case MP_BINARY_OP_LESS_EQUAL:
            return mp_obj_new_bool(lhs_real <= rhs_real);
        case MP_BINARY_OP_MORE_EQUAL:
            return mp_obj_new_bool(lhs_real >= rhs_real);

        default:
            return MP_OBJ_NULL; // op not supported
    }
    return mp_obj_new_complex(lhs_real, lhs_imag);
}

#endif
