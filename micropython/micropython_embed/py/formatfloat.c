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

#include "py/mpconfig.h"
#include "py/misc.h"
#if MICROPY_FLOAT_IMPL != MICROPY_FLOAT_IMPL_NONE

#include <assert.h>
#include <stdlib.h>
#include <stdint.h>
#include <math.h>
#include "py/formatfloat.h"
#include "py/parsenum.h"

#if MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_DOUBLE
#include <stdio.h>
#include <string.h>
// FEMM patch 10: a finite, non-negative double to text with the C library's
// correctly rounded conversions, in place of MicroPython's own arithmetic.
//
// MicroPython's formatter is exact only where `long double` is wider than
// `double` (x86). On Apple Silicon it is not, MicroPython falls back to an
// approximate method, and floats printed by scripts came out wrong: one
// value in a few hundred did not read back as the same number, and
// subnormals were garbage. Its exact method also differs from CPython in
// small ways everywhere (repr not always the shortest that reads back,
// halfway cases rounded up, "%.17g" cut short at 16 digits). The C library
// has none of these problems on any platform FEMM is built for, so it is
// used on all of them and every platform prints what CPython prints.
//
//   repr/str (prec == MP_FLOAT_REPR_PREC): the fewest digits, up to 17, that
//       read back as the same double; positional for exponents -4..15,
//       else d.ddde+XX. This is CPython's float repr.
//   %e %f %g with a precision: the C library's rendering, which is what
//       CPython's % and format() give.
//
// The caller's buffer is small (36 characters). MicroPython turned a %f that
// does not fit into %g; that is kept, and the precision then comes down
// until the text fits.
#ifdef __MINGW32__
// mingw-w64's own (gdtoa) conversions, not the Microsoft runtime's
#define FEMM_FF_SNPRINTF __mingw_snprintf
#define FEMM_FF_STRTOD __mingw_strtod
extern int __mingw_snprintf(char *, size_t, const char *, ...);
extern double __mingw_strtod(const char *, char **);
#else
#define FEMM_FF_SNPRINTF snprintf
#define FEMM_FF_STRTOD strtod
#endif
// FEMM patch 19: repr's digits, and float()'s value, are CPython's own
// conversions (third_party/dtoa, femm_dtoa.h); %e %f %g with a precision stay
// the C library's.
#ifndef FEMM_FF_DTOA
#define FEMM_FF_DTOA 1
#endif
#if FEMM_FF_DTOA
#include "femm_dtoa.h"
#endif

static int femm_format_double(double f, char *buf, size_t size, char fmt, int prec) {
    char lofmt = (char)(fmt | 0x20);
    char echar = (fmt & 0x20) ? 'e' : 'E';
    int n;

    if (prec == MP_FLOAT_REPR_PREC) {
        // the shortest run of digits that reads back as f
        char dig[20];
        int nd = 0, x = 0;
        #if FEMM_FF_DTOA
        // FEMM patch 19: CPython's own (dtoa.c mode 0, femm_dtoa.h). Patch
        // 10's search -- each count of digits correctly rounded, kept if the
        // C library's strtod read it back -- missed a shortest text that is
        // not the correctly rounded one (2.0**-24, exactly halfway between
        // two 16-digit texts: 17 digits, where CPython prints 16), and took a
        // text that MinGW's strtod misreads (2.0**879: 16 digits that read
        // back elsewhere as the float below).
        int decpt, sign;
        char *end;
        char *d = femm_dtoa_dtoa(f, 0, 0, &decpt, &sign, &end);
        if (d != NULL) {
            for (const char *q = d; q < end && nd < 17; q++) {
                dig[nd++] = *q;
            }
            femm_dtoa_free(d);
            if (nd == 0) {
                dig[nd++] = '0';        // f is zero: "0", the point after it
                decpt = 1;
            }
            x = decpt - 1;
        } else
        #endif
        {
            char tmp[40];
            int p;
            for (p = 1; p <= 17; p++) {
                FEMM_FF_SNPRINTF(tmp, sizeof(tmp), "%.*e", p - 1, f);
                if (p == 17 || FEMM_FF_STRTOD(tmp, NULL) == f) {
                    break;
                }
            }
            // tmp is d[.ddd]e+XX (the decimal mark is the locale's): take the
            // digits and the exponent apart
            const char *q = tmp;
            for (; *q && *q != 'e' && *q != 'E'; q++) {
                if (*q >= '0' && *q <= '9' && nd < 18) {
                    dig[nd++] = *q;
                }
            }
            if (*q) {
                x = (int)strtol(q + 1, NULL, 10);
            }
        }
        while (nd > 1 && dig[nd - 1] == '0') {
            nd--;
        }
        char *s = buf;
        if (x >= -4 && x < 16) {
            if (x >= 0) {
                for (int i = 0; i <= x; i++) {
                    *s++ = (i < nd) ? dig[i] : '0';
                }
                if (nd > x + 1) {
                    *s++ = '.';
                    for (int i = x + 1; i < nd; i++) {
                        *s++ = dig[i];
                    }
                }
            } else {
                *s++ = '0';
                *s++ = '.';
                for (int i = -1; i > x; i--) {
                    *s++ = '0';
                }
                for (int i = 0; i < nd; i++) {
                    *s++ = dig[i];
                }
            }
        } else {
            *s++ = dig[0];
            if (nd > 1) {
                *s++ = '.';
                for (int i = 1; i < nd; i++) {
                    *s++ = dig[i];
                }
            }
            *s++ = echar;
            *s++ = (x < 0) ? '-' : '+';
            int ax = (x < 0) ? -x : x;
            if (ax >= 100) {
                *s++ = (char)('0' + ax / 100);
            }
            *s++ = (char)('0' + (ax / 10) % 10);
            *s++ = (char)('0' + ax % 10);
        }
        *s = '\0';
        return (int)(s - buf);
    }

    if (prec < 0) {
        prec = 6;
    }
    char spec[5] = {'%', '.', '*', fmt, '\0'};
    n = FEMM_FF_SNPRINTF(buf, size, spec, prec, f);
    if (n < 0 || (size_t)n >= size) {
        // does not fit: %f becomes %g with one more digit, as MicroPython
        // did, and then the precision comes down until it fits
        if (lofmt == 'f') {
            spec[3] = (char)(fmt + ('g' - 'f'));
            prec++;
        }
        for (;;) {
            n = FEMM_FF_SNPRINTF(buf, size, spec, prec, f);
            if ((n >= 0 && (size_t)n < size) || prec == 0) {
                break;
            }
            prec--;
        }
        if (n < 0 || (size_t)n >= size) {
            buf[0] = '\0';
            return 0;
        }
    }
    // the decimal mark is a point whatever the locale says
    for (char *s = buf; *s; s++) {
        char c = *s;
        if (!((c >= '0' && c <= '9') || c == '+' || c == '-' || c == 'e' || c == 'E')) {
            *s = '.';
        }
    }
    return n;
}
#endif

/***********************************************************************

  Routine for converting a arbitrary floating
  point number into a string.

  The code in this function was inspired from Dave Hylands's previous
  version, which was itself inspired from Fred Bayer's pdouble.c.

  The original code can be found in https://github.com/dhylands/format-float

***********************************************************************/

// Float formatting debug code is intended for use in ports/unix only,
// as it uses the libc float printing function as a reference.
#define DEBUG_FLOAT_FORMATTING 0

#if DEBUG_FLOAT_FORMATTING
#define DEBUG_PRINTF(...) fprintf(stderr, __VA_ARGS__)
#else
#define DEBUG_PRINTF(...)
#endif

#if MICROPY_FLOAT_FORMAT_IMPL == MICROPY_FLOAT_FORMAT_IMPL_EXACT || MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_DOUBLE
#define MP_FFUINT_FMT "%lu"
#else
#define MP_FFUINT_FMT "%u"
#endif

static inline int fp_expval(mp_float_t x) {
    mp_float_union_t fb = { x };
    return (int)fb.p.exp - MP_FLOAT_EXP_OFFSET;
}

#if MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_DOUBLE

static inline int fp_isless1(mp_float_t x) {
    return x < 1.0;
}

static inline int fp_iszero(mp_float_t x) {
    return x == 0.0;
}

#if MICROPY_FLOAT_FORMAT_IMPL != MICROPY_FLOAT_FORMAT_IMPL_APPROX
static inline int fp_equal(mp_float_t x, mp_float_t y) {
    return x == y;
}
#else
static inline mp_float_t fp_diff(mp_float_t x, mp_float_t y) {
    return x - y;
}
#endif

#elif MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_FLOAT

// The functions below are roughly equivalent to the ones above,
// but they are optimized to reduce code footprint by skipping
// handling for special values such as nan, inf, +/-0.0
// for ports where FP support is done in software.
//
// They also take into account lost bits of REPR_C as needed.

static inline int fp_isless1(mp_float_t x) {
    mp_float_union_t fb = { x };
    return fb.i < 0x3f800000;
}

static inline int fp_iszero(mp_float_t x) {
    mp_float_union_t x_check = { x };
    return !x_check.i; // this is valid for REPR_C as well
}

#if MICROPY_FLOAT_FORMAT_IMPL != MICROPY_FLOAT_FORMAT_IMPL_APPROX
static inline int fp_equal(mp_float_t x, mp_float_t y) {
    mp_float_union_t x_check = { x };
    mp_float_union_t y_check = { y };
    #if MICROPY_OBJ_REPR == MICROPY_OBJ_REPR_C
    return (x_check.i & ~3) == (y_check.i & ~3);
    #else
    return x_check.i == y_check.i;
    #endif
}
#else
static inline mp_float_t fp_diff(mp_float_t x, mp_float_t y) {
    #if MICROPY_OBJ_REPR == MICROPY_OBJ_REPR_C
    mp_float_union_t x_check = { x };
    mp_float_union_t y_check = { y };
    x_check.i &= ~3;
    y_check.i &= ~3;
    return x_check.f - y_check.f;
    #else
    return x - y;
    #endif
}
#endif

#endif

#if MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_FLOAT
#define FPMIN_BUF_SIZE 6 // +9e+99
#define MAX_MANTISSA_DIGITS  (9)
#define SAFE_MANTISSA_DIGITS (6)
#elif MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_DOUBLE
#define FPMIN_BUF_SIZE 7 // +9e+199
#define MAX_MANTISSA_DIGITS  (19)
#define SAFE_MANTISSA_DIGITS (16)
#endif

// Internal formatting flags
#define FMT_MODE_E 0x01  // render using scientific notation (%e)
#define FMT_MODE_G 0x02  // render using general format (%g)
#define FMT_MODE_F 0x04  // render using using expanded fixed-point format (%f)
#define FMT_E_CASE 0x20  // don't change this value (used for case conversion!)

static char *mp_prepend_zeros(char *s, int cnt) {
    *s++ = '0';
    *s++ = '.';
    while (cnt > 0) {
        *s++ = '0';
        cnt--;
    }
    return s;
}

// Helper to convert a decimal mantissa (provided as an mp_large_float_uint_t) to string
static int mp_format_mantissa(mp_large_float_uint_t mantissa, mp_large_float_uint_t mantissa_cap, char *buf, char *s,
    int num_digits, int max_exp_zeros, int trailing_zeros, int dec, int e, int fmt_flags) {

    DEBUG_PRINTF("mantissa=" MP_FFUINT_FMT " exp=%d (cap=" MP_FFUINT_FMT "):\n", mantissa, e, mantissa_cap);

    if (mantissa) {
        // If rounding/searching created an extra digit or removed too many, fix mantissa first
        if (mantissa >= mantissa_cap) {
            if (fmt_flags & FMT_MODE_F) {
                assert(e >= 0);
                num_digits++;
                dec++;
            } else {
                mantissa /= 10;
                e++;
            }
        }
    }

    // When 'g' format is used, replace small exponents by explicit zeros
    if ((fmt_flags & FMT_MODE_G) && e != 0) {
        if (e >= 0) {
            // If 0 < e < max_exp_zeros, expand positive exponent into trailing zeros
            if (e < max_exp_zeros) {
                dec += e;
                if (dec >= num_digits) {
                    trailing_zeros = dec - (num_digits - 1);
                }
                e = 0;
            }
        } else {
            // If -4 <= e < 0, expand negative exponent without losing significant digits
            if (e >= -4) {
                int cnt = 0;
                while (e < 0 && !(mantissa % 10)) {
                    mantissa /= 10;
                    cnt++;
                    e++;
                }
                num_digits -= cnt;
                s = mp_prepend_zeros(s, cnt - e - 1);
                dec = 255;
                e = 0;
            }
        }
    }

    // Convert the integer mantissa to string
    for (int digit = num_digits - 1; digit >= 0; digit--) {
        int digit_ofs = (digit > dec ? digit + 1 : digit);
        s[digit_ofs] = '0' + (int)(mantissa % 10);
        mantissa /= 10;
    }
    int dot = (dec >= 255);
    if (dec + 1 < num_digits) {
        dot = 1;
        s++;
        s[dec] = '.';
    }
    s += num_digits;
    #if DEBUG_FLOAT_FORMATTING
    *s = 0;
    DEBUG_PRINTF("  =      %s exp=%d num_digits=%d zeros=%d dec=%d\n", buf, e, num_digits, trailing_zeros, dec);
    #endif

    // Append or remove trailing zeros, as required by format
    if (trailing_zeros) {
        dec -= num_digits - 1;
        while (trailing_zeros--) {
            if (!dec--) {
                *s++ = '.';
                dot = 1;
            }
            *s++ = '0';
        }
    }
    if (fmt_flags & FMT_MODE_G) {
        // 'g' format requires to remove trailing zeros after decimal point
        if (dot) {
            while (s[-1] == '0') {
                s--;
            }
            if (s[-1] == '.') {
                s--;
            }
        }
    }

    // Append the exponent if needed
    if (((e != 0) || (fmt_flags & FMT_MODE_E)) && !(fmt_flags & FMT_MODE_F)) {
        *s++ = 'E' | (fmt_flags & FMT_E_CASE);
        if (e >= 0) {
            *s++ = '+';
        } else {
            *s++ = '-';
            e = -e;
        }
        if (e >= 100) {
            *s++ = '0' + (e / 100);
        }
        *s++ = '0' + ((e / 10) % 10);
        *s++ = '0' + (e % 10);
    }
    *s = '\0';
    DEBUG_PRINTF("  ===>   %s\n", buf);

    return s - buf;
}

// minimal value expected for buf_size, to avoid checking everywhere for overflow
#define MIN_BUF_SIZE (MAX_MANTISSA_DIGITS + 10)

int mp_format_float(mp_float_t f_entry, char *buf_entry, size_t buf_size, char fmt, int prec, char sign) {
    assert(buf_size >= MIN_BUF_SIZE);

    // Handle sign
    mp_float_t f = f_entry;
    char *buf = buf_entry;
    if (signbit(f_entry) && !isnan(f_entry)) {
        f = -f;
        sign = '-';
    }
    if (sign) {
        *buf++ = sign;
        buf_size--;
    }

    // Handle inf/nan
    char uc = fmt & 0x20;
    {
        char *s = buf;
        if (isinf(f)) {
            *s++ = 'I' ^ uc;
            *s++ = 'N' ^ uc;
            *s++ = 'F' ^ uc;
            goto ret;
        } else if (isnan(f)) {
            *s++ = 'N' ^ uc;
            *s++ = 'A' ^ uc;
            *s++ = 'N' ^ uc;
        ret:
            *s = '\0';
            return s - buf_entry;
        }
    }

    #if MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_DOUBLE
    // FEMM patch 10: the digits come from the C library (femm_format_double,
    // above). Everything below this is MicroPython's own method, no longer
    // reached for a double.
    if (1) {
        return femm_format_double((double)f, buf, buf_size, fmt, prec) + (int)(buf - buf_entry);
    }
    #endif

    // Decode format character
    int fmt_flags = (unsigned char)uc;  // setup FMT_E_CASE, clear all other bits
    char lofmt = (char)(fmt | 0x20);  // fmt in lowercase
    if (lofmt == 'f') {
        fmt_flags |= FMT_MODE_F;
    } else if (lofmt == 'g') {
        fmt_flags |= FMT_MODE_G;
    } else {
        fmt_flags |= FMT_MODE_E;
    }

    // When precision is unspecified, default to 6
    if (prec < 0) {
        prec = 6;
    }
    // Use high precision for `repr`, but switch to exponent mode
    // after 16 digits in any case to match CPython behaviour
    int max_exp_zeros = (prec < (int)buf_size - 3 ? prec : (int)buf_size - 3);
    if (prec == MP_FLOAT_REPR_PREC) {
        prec = MAX_MANTISSA_DIGITS;
        max_exp_zeros = 16;
    }

    // Precompute the exact decimal exponent of f, such that
    // abs(e) is lower bound on abs(power of 10 exponent).
    int e = 0;
    if (!fp_iszero(f)) {
        // Approximate power of 10 exponent from binary exponent.
        e = (int)(fp_expval(f) * MICROPY_FLOAT_CONST(0.3010299956639812));  // 1/log2(10).
        int positive_exp = !fp_isless1(f);
        mp_float_t u_base = (mp_float_t)mp_decimal_exp((mp_large_float_t)1.0, e + positive_exp);
        while ((f >= u_base) == positive_exp) {
            e += (positive_exp ? 1 : -1);
            u_base = (mp_float_t)mp_decimal_exp((mp_large_float_t)1.0, e + positive_exp);
        }
    }

    // For 'e' format, prec is # digits after the decimal
    // For 'f' format, prec is # digits after the decimal
    // For 'g' format, prec is the max number of significant digits
    //
    // For 'e' & 'g' format, there will be a single digit before the decimal
    // For 'f' format, zeros must be expanded instead of using an exponent.
    // Make sure there is enough room in the buffer for them, or switch to format 'g'.
    if ((fmt_flags & FMT_MODE_F) && e > 0) {
        int req_size = e + prec + 2;
        if (req_size > (int)buf_size) {
            fmt_flags ^= FMT_MODE_F;
            fmt_flags |= FMT_MODE_G;
            prec++;
        }
    }

    // To work independently of the format, we precompute:
    // - the max number of significant digits to produce
    // - the number of leading zeros to prepend (mode f only)
    // - the number of trailing zeros to append
    int max_digits = prec;
    int lead_zeros = 0;
    int trail_zeros = 0;
    if (fmt_flags & FMT_MODE_F) {
        if (max_digits > (int)buf_size - 3) {
            // cannot satisfy requested number of decimals given buf_size, sorry
            max_digits = (int)buf_size - 3;
        }
        if (e < 0) {
            if (max_digits > 2 && e < -2) {
                // Insert explicit leading zeros
                lead_zeros = (-e < max_digits ? -e : max_digits) - 2;
                max_digits -= lead_zeros;
            } else {
                max_digits++;
            }
        } else {
            max_digits += e + 1;
        }
    } else {
        if (!(fmt_flags & FMT_MODE_G) || max_digits == 0) {
            max_digits++;
        }
    }
    if (max_digits > MAX_MANTISSA_DIGITS) {
        // use trailing zeros to avoid overflowing the mantissa
        trail_zeros = max_digits - MAX_MANTISSA_DIGITS;
        max_digits = MAX_MANTISSA_DIGITS;
    }
    int overhead = (fmt_flags & FMT_MODE_F ? 3 : FPMIN_BUF_SIZE + 1);
    if (trail_zeros > (int)buf_size - max_digits - overhead) {
        // cannot satisfy requested number of decimals given buf_size, sorry
        trail_zeros = (int)buf_size - max_digits - overhead;
    }

    // When the caller asks for more precision than available for sure,
    // Look for a shorter (rounded) representation first, and only dig
    // into more digits if there is no short representation.
    int num_digits = (SAFE_MANTISSA_DIGITS < max_digits ? SAFE_MANTISSA_DIGITS : max_digits);
try_again:
    ;

    char *s = buf;
    int extra_zeros = trail_zeros + (max_digits - num_digits);
    int decexp;
    int dec = 0;

    if (fp_iszero(f)) {
        // no need for scaling 0.0
        decexp = 0;
    } else if (fmt_flags & FMT_MODE_F) {
        decexp = num_digits - 1;
        if (e < 0) {
            // Negative exponent: we keep a single leading zero in the mantissa,
            // as using more would waste precious digits needed for accuracy.
            if (lead_zeros > 0) {
                // We are using leading zeros
                s = mp_prepend_zeros(s, lead_zeros);
                decexp += lead_zeros + 1;
                dec = 255; // no decimal dot
            } else {
                // Small negative exponent, work directly on the mantissa
                dec = 0;
            }
        } else {
            // Positive exponent: we will add trailing zeros separately
            decexp -= e;
            dec = e;
        }
    } else {
        decexp = num_digits - e - 1;
    }
    DEBUG_PRINTF("input=%.19g e=%d fmt=%c max_d=%d num_d=%d decexp=%d dec=%d l0=%d r0=%d\n",
        (double)f, e, lofmt, max_digits, num_digits, decexp, dec, lead_zeros, extra_zeros);

    // At this point,
    // - buf points to beginning of output buffer for the unsigned representation
    // - num_digits == the number of mantissa digits to add
    // - (dec + 1) == the number of digits to print before adding a decimal point
    // - decexp == the power of 10 exponent to apply to f to get the decimal mantissa
    // - e == the power of 10 exponent to append ('e' or 'g' format)
    mp_large_float_uint_t mantissa_cap = 10;
    for (int n = 1; n < num_digits; n++) {
        mantissa_cap *= 10;
    }

    // Build the decimal mantissa into a large uint
    mp_large_float_uint_t mantissa = 1;
    if (sizeof(mp_large_float_t) == sizeof(mp_float_t) && num_digits > SAFE_MANTISSA_DIGITS && decexp > 1) {
        // if we don't have large floats, use integer multiply to produce the last digits
        if (num_digits > SAFE_MANTISSA_DIGITS + 1 && decexp > 2) {
            mantissa = 100;
            decexp -= 2;
        } else {
            mantissa = 10;
            decexp -= 1;
        }
    }
    mp_large_float_t mantissa_f = mp_decimal_exp((mp_large_float_t)f, decexp);
    mantissa *= (mp_large_float_uint_t)(mantissa_f + (mp_large_float_t)0.5);
    DEBUG_PRINTF("input=%.19g fmt=%c num_digits=%d dec=%d mantissa=" MP_FFUINT_FMT " r0=%d\n", (double)f, lofmt, num_digits, dec, mantissa, extra_zeros);

    // Finally convert the decimal mantissa to a floating-point string, according to formatting rules
    int reprlen = mp_format_mantissa(mantissa, mantissa_cap, buf, s, num_digits, max_exp_zeros, extra_zeros, dec, e, fmt_flags);
    assert(reprlen + 1 <= (int)buf_size);

    #if MICROPY_FLOAT_FORMAT_IMPL != MICROPY_FLOAT_FORMAT_IMPL_APPROX

    if (num_digits < max_digits) {
        // The initial precision might not be sufficient for an exact representation
        // for all numbers. If the result is not exact, restart using next precision.
        // parse the resulting number and compare against the original
        mp_float_t check;
        DEBUG_PRINTF("input=%.19g, compare to float('%s')\n", (double)f, buf);
        mp_parse_float_internal(buf, reprlen, &check);
        if (!fp_equal(check, f)) {
            num_digits++;
            DEBUG_PRINTF("Not perfect, retry using more digits (%d)\n", num_digits);
            goto try_again;
        }
    }

    #else

    // The initial decimal mantissa might not have been be completely accurate due
    // to the previous loating point operations. The best way to verify this is to
    // parse the resulting number and compare against the original
    mp_float_t check;
    DEBUG_PRINTF("input=%.19g, compare to float('%s')\n", (double)f, buf);
    mp_parse_float_internal(buf, reprlen, &check);
    mp_float_t diff = fp_diff(check, f);
    mp_float_t best_diff = diff;
    mp_large_float_uint_t best_mantissa = mantissa;

    if (fp_iszero(diff)) {
        // we have a perfect match
        DEBUG_PRINTF(MP_FFUINT_FMT ": perfect match (direct)\n", mantissa);
    } else {
        // In order to get the best possible representation, we will perform a
        // dichotomic search for a reversible representation.
        // This will also provide optimal rounding on the fly.
        unsigned err_range = 1;
        if (num_digits > SAFE_MANTISSA_DIGITS) {
            err_range <<= 3 * (num_digits - SAFE_MANTISSA_DIGITS);
        }
        int maxruns = 3 + 3 * (MAX_MANTISSA_DIGITS - SAFE_MANTISSA_DIGITS);
        while (maxruns-- > 0) {
            // update mantissa according to dichotomic search
            if (signbit(diff)) {
                mantissa += err_range;
            } else {
                // mantissa is expected to always have more significant digits than err_range
                assert(mantissa >= err_range);
                mantissa -= err_range;
            }
            // retry conversion
            reprlen = mp_format_mantissa(mantissa, mantissa_cap, buf, s, num_digits, max_exp_zeros, extra_zeros, dec, e, fmt_flags);
            assert(reprlen + 1 <= (int)buf_size);
            DEBUG_PRINTF("input=%.19g, compare to float('%s')\n", (double)f, buf);
            mp_parse_float_internal(buf, reprlen, &check);
            DEBUG_PRINTF("check=%.19g num_digits=%d e=%d mantissa=" MP_FFUINT_FMT "\n", (double)check, num_digits, e, mantissa);
            diff = fp_diff(check, f);
            if (fp_iszero(diff)) {
                // we have a perfect match
                DEBUG_PRINTF(MP_FFUINT_FMT ": perfect match\n", mantissa);
                break;
            }
            // keep track of our best estimate
            mp_float_t delta = MICROPY_FLOAT_C_FUN(fabs)(diff) - MICROPY_FLOAT_C_FUN(fabs)(best_diff);
            if (signbit(delta) || (fp_iszero(delta) && !(mantissa % 10u))) {
                best_diff = diff;
                best_mantissa = mantissa;
            }
            // string repr is not perfect: continue a dichotomic improvement
            DEBUG_PRINTF(MP_FFUINT_FMT ": %.19g, err_range=%d\n", mantissa, (double)check, err_range);
            if (err_range > 1) {
                err_range >>= 1;
            } else {
                // We have tried all possible mantissa, without finding a reversible repr.
                // Check if we have an alternate precision to try.
                if (num_digits < max_digits) {
                    num_digits++;
                    DEBUG_PRINTF("Failed to find a perfect match, try with more digits (%d)\n", num_digits);
                    goto try_again;
                }
                // Otherwise, keep the closest one, which is either the first one or the last one.
                if (mantissa == best_mantissa) {
                    // Last guess is the best one
                    DEBUG_PRINTF(MP_FFUINT_FMT ": last guess was the best one\n", mantissa);
                } else {
                    // We had a better guess earlier
                    DEBUG_PRINTF(MP_FFUINT_FMT ": use best guess\n", mantissa);
                    reprlen = mp_format_mantissa(best_mantissa, mantissa_cap, buf, s, num_digits, max_exp_zeros, extra_zeros, dec, e, fmt_flags);
                }
                break;
            }
        }
    }
    #endif

    return buf + reprlen - buf_entry;
}


#if MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_DOUBLE
#include "femm_dtoa.h"
#include "py/misc.h"
// FEMM patch 22: %e, %f, %g (and E, F, G, and the format spec's '%') with a
// precision as CPython's, through dtoa: CPython's format_float_short
// (Python/pystrtod.c, PyOS_double_to_string), ported. MicroPython formatted
// into a 36-character buffer, so a long %f switched to an exponent ('%.0f' %
// 1e50 was '1e+50', CPython's 100000000000000007629769841091887003294964970946560)
// and a long precision was cut ('%.50f' % 0 was '0'); the C library's digits
// past the 17th were its own; and the '#' (alternate) form was not honoured.
// code: e, E, f, F, g or G; prec >= 0; plus: a '+' on a non-negative value;
// alt: '#'; add_dot_0: CPython's Py_DTSF_ADD_DOT_0, for 'g' (a float formatted
// with no presentation type: 1.0 stays 1.0). The text is appended to out.
void femm_format_float_cpython(vstr_t *out, double d, char code, int prec, bool plus, bool alt, bool add_dot_0) {
    bool upper = code == 'E' || code == 'F' || code == 'G';
    char fc = (char)(code | 0x20);
    int mode;
    if (fc == 'r') {
        mode = 0;       // repr's shortest digits (a format spec with no type)
        prec = 0;
    } else if (fc == 'e') {
        mode = 2;
        prec++;
    } else if (fc == 'f') {
        mode = 3;
    } else {
        mode = 2;
        if (prec == 0) {
            prec = 1;
        }
    }
    int decpt_i, sign;
    char *digits_end;
    char *digits = femm_dtoa_dtoa(d, mode, prec, &decpt_i, &sign, &digits_end);
    if (digits == NULL) {
        m_malloc_fail(0);
    }
    long decpt = decpt_i;
    long digits_len = (long)(digits_end - digits);
    if (digits_len && !(digits[0] >= '0' && digits[0] <= '9')) {
        // infinities and nans; the sign of a nan is ignored
        if (digits[0] == 'n' || digits[0] == 'N') {
            sign = 0;
        }
        if (sign == 1) {
            vstr_add_byte(out, '-');
        } else if (plus) {
            vstr_add_byte(out, '+');
        }
        const char *w = (digits[0] == 'i' || digits[0] == 'I') ? (upper ? "INF" : "inf") : (upper ? "NAN" : "nan");
        vstr_add_str(out, w);
        femm_dtoa_free(digits);
        return;
    }
    long vdigits_end = digits_len, exp = 0;
    bool use_exp = false;
    if (fc == 'r') {
        if (decpt <= -4 || decpt > 16) {
            use_exp = true;
        }
    } else if (fc == 'e') {
        use_exp = true;
        vdigits_end = prec;
    } else if (fc == 'f') {
        vdigits_end = decpt + prec;
    } else {
        if (decpt <= -4 || decpt > (add_dot_0 ? prec - 1 : prec)) {
            use_exp = true;
        }
        if (alt) {
            vdigits_end = prec;
        }
    }
    if (use_exp) {
        exp = decpt - 1;
        decpt = 1;
    }
    long vdigits_start = decpt <= 0 ? decpt - 1 : 0;
    if (!use_exp && add_dot_0) {
        vdigits_end = vdigits_end > decpt ? vdigits_end : decpt + 1;
    } else {
        vdigits_end = vdigits_end > decpt ? vdigits_end : decpt;
    }
    if (sign == 1) {
        vstr_add_byte(out, '-');
    } else if (plus) {
        vstr_add_byte(out, '+');
    }
    size_t start = out->len;
    if (decpt <= 0) {
        for (long k = 0; k < decpt - vdigits_start; k++) {
            vstr_add_byte(out, '0');
        }
        vstr_add_byte(out, '.');
        for (long k = 0; k < -decpt; k++) {
            vstr_add_byte(out, '0');
        }
    } else {
        for (long k = 0; k < -vdigits_start; k++) {
            vstr_add_byte(out, '0');
        }
    }
    if (0 < decpt && decpt <= digits_len) {
        vstr_add_strn(out, digits, (size_t)decpt);
        vstr_add_byte(out, '.');
        vstr_add_strn(out, digits + decpt, (size_t)(digits_len - decpt));
    } else {
        vstr_add_strn(out, digits, (size_t)digits_len);
    }
    if (digits_len < decpt) {
        for (long k = 0; k < decpt - digits_len; k++) {
            vstr_add_byte(out, '0');
        }
        vstr_add_byte(out, '.');
        for (long k = 0; k < vdigits_end - decpt; k++) {
            vstr_add_byte(out, '0');
        }
    } else {
        for (long k = 0; k < vdigits_end - digits_len; k++) {
            vstr_add_byte(out, '0');
        }
    }
    // a trailing decimal point goes, unless in the alternate form
    if (out->len > start && out->buf[out->len - 1] == '.' && !alt) {
        out->len--;
    }
    if (use_exp) {
        char e[16];
        snprintf(e, sizeof(e), "%c%c%02ld", upper ? 'E' : 'e', exp < 0 ? '-' : '+', exp < 0 ? -exp : exp);
        vstr_add_str(out, e);
    }
    femm_dtoa_free(digits);
}
#endif

#endif // MICROPY_FLOAT_IMPL != MICROPY_FLOAT_IMPL_NONE
