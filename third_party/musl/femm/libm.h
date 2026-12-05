/*
 * libm.h -- what musl's pow.c, pow_data.c, exp_data.c and __math_*.c take
 * from musl's src/internal/libm.h, for building them outside musl.
 *
 * FEMM's stand-in, not musl's file: musl's includes <endian.h> and its own
 * fp_arch.h and declares the whole of musl's libm, none of which the five
 * files need and which MinGW and macOS cannot supply. The definitions below
 * are musl 1.2.5's own, copied from that header (Copyright (c) 2005-2020
 * Rich Felker, et al.; MIT, see ../COPYRIGHT); the selection and this
 * comment are femm-qt's (MIT).
 *
 * One change of behaviour, deliberately: __FP_FAST_FMA is undefined, so pow
 * takes its exact-splitting path on every target. Compilers define it where
 * fma is a single instruction (always on arm64, so on Apple silicon), and
 * pow.c then computes two of its products with fma instead: a different
 * rounding, so a different last bit now and then from x86. Without it the
 * same code runs everywhere and gives the same bits for the same input (see
 * ../FEMM-VENDORED.md), as -ffp-contract=off does for openlibm.
 */
#ifndef FEMM_MUSL_LIBM_H
#define FEMM_MUSL_LIBM_H

#include <stdint.h>
#include <float.h>
#include <math.h>
#include "features.h"

#ifdef __FP_FAST_FMA
#undef __FP_FAST_FMA
#endif

/* Support non-nearest rounding mode.  */
#define WANT_ROUNDING 1
/* Support signaling NaNs.  */
#define WANT_SNAN 0
#define issignalingf_inline(x) 0
#define issignaling_inline(x) 0

#define TOINT_INTRINSICS 0

/* Helps static branch prediction so hot path can be better optimized.  */
#ifdef __GNUC__
#define predict_true(x) __builtin_expect(!!(x), 1)
#define predict_false(x) __builtin_expect(x, 0)
#else
#define predict_true(x) (x)
#define predict_false(x) (x)
#endif

static inline double eval_as_double(double x)
{
	double y = x;
	return y;
}

/* fp_barrier returns its input, but limits code transformations
   as if it had a side-effect (e.g. observable io) and returned
   an arbitrary value.  */
static inline double fp_barrier(double x)
{
	volatile double y = x;
	return y;
}

/* fp_force_eval ensures that the input value is computed when that's
   otherwise unused.  */
static inline void fp_force_eval(double x)
{
	volatile double y;
	y = x;
}

#define asuint64(f) ((union{double _f; uint64_t _i;}){f})._i
#define asdouble(i) ((union{uint64_t _i; double _f;}){i})._f

hidden double __math_xflow(uint32_t, double);
hidden double __math_uflow(uint32_t);
hidden double __math_oflow(uint32_t);
hidden double __math_invalid(double);

#endif
