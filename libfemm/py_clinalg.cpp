// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// py_clinalg.cpp — dense linear algebra for the embedded Python (ulab).
//
// ulab's numpy.linalg rejects complex dtype (COMPLEX_DTYPE_NOT_IMPLEMENTED) and
// has no general (non-symmetric) eig, no qr-for-complex, and no svd. FEMM is
// complex-valued throughout (AC magnetics, eddy currents, AC E/J fields), so
// this fills the gap by exposing femm_linalg (dense_linalg.cpp: LAPACK from
// numpy's lapack_lite -- the d routines for real arrays, the z routines for
// complex ones, as numpy calls them) to Python, as private globals
// _clinalg_eig, _clinalg_qr, ...; the init script builds numpy.linalg on them
// with numpy's signatures, and a `clinalg` namespace.
//
// Data marshalling is nearly free: CComplex is two contiguous doubles (re, im),
// bit-identical to ulab's complex ndarray element (2 * mp_float_t), so a dense
// complex ndarray buffer is reinterpreted directly as a CComplex array.

#include "py_bind.h"
#include "py_clinalg.h"
#include "dense_linalg.h"
#include <cstring>

extern "C" {
#include "py/obj.h"
#include "py/runtime.h"
#include "ndarray.h"   // ulab — header is not extern-"C" guarded, so wrap it
}

namespace {

// A femm_linalg call failed: MemoryError if memory ran out, else the reason.
[[noreturn]] void linalg_fail(mp_rom_error_text_t why) {
    if (femm_linalg::out_of_memory())
        mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("linalg: not enough memory for this matrix"));
    mp_raise_msg(&mp_type_RuntimeError, why);
}

// An argument as LAPACK takes it: a dense array of doubles or of CComplex.
// Integer and Boolean arrays become float, as numpy computes with them; with
// want_complex a real array becomes complex (a real and a complex argument
// together).
struct Mat {
    ndarray_obj_t *a;
    bool cplx;
    int m, n;          // rows and columns (a 1-D array: n x 1, a column)
    bool vec;          // was 1-D
};

ndarray_obj_t *as_dense(ndarray_obj_t *a, uint8_t dtype) {
    if (a->dtype != dtype) return ndarray_copy_view_convert_type(a, dtype);
    if (!ndarray_is_dense(a)) return ndarray_copy_view(a);
    return a;
}

Mat matrix(mp_obj_t o, int want_ndim, bool want_complex = false) {
    if (!mp_obj_is_type(o, &ulab_ndarray_type))
        mp_raise_TypeError(MP_ERROR_TEXT("linalg: argument must be an ndarray"));
    ndarray_obj_t *a = (ndarray_obj_t *)MP_OBJ_TO_PTR(o);
    if (want_ndim == 2 && a->ndim != 2)
        mp_raise_ValueError(MP_ERROR_TEXT("linalg: the matrix must be 2-D"));
    if (a->ndim < 1 || a->ndim > 2)
        mp_raise_ValueError(MP_ERROR_TEXT("linalg: argument must be 1-D or 2-D"));
    Mat r;
    r.cplx = want_complex || a->dtype == NDARRAY_COMPLEX;
    r.a = as_dense(a, r.cplx ? NDARRAY_COMPLEX : NDARRAY_FLOAT);
    r.vec = (a->ndim == 1);
    r.m = r.vec ? (int)a->shape[ULAB_MAX_DIMS - 1] : (int)a->shape[ULAB_MAX_DIMS - 2];
    r.n = r.vec ? 1 : (int)a->shape[ULAB_MAX_DIMS - 1];
    return r;
}

void need_square(const Mat &A) {
    if (A.m != A.n) mp_raise_ValueError(MP_ERROR_TEXT("linalg: the matrix must be square"));
}

// A new m x n array. ulab stores shape[] RIGHT-aligned (the last dimension in
// shape[ULAB_MAX_DIMS-1]); { m, n } at the front coincides only while
// ULAB_MAX_DIMS is 2 (docs/ulab-max-dims.md), so the dimensions go at the end.
ndarray_obj_t *new2(int m, int n, bool cplx) {
    size_t sh[ULAB_MAX_DIMS] = { 0 };
    sh[ULAB_MAX_DIMS - 2] = (size_t)m;
    sh[ULAB_MAX_DIMS - 1] = (size_t)n;
    return ndarray_new_dense_ndarray(2, sh, cplx ? NDARRAY_COMPLEX : NDARRAY_FLOAT);
}
ndarray_obj_t *new1(int n, bool cplx) {
    return ndarray_new_linear_array((size_t)n, cplx ? NDARRAY_COMPLEX : NDARRAY_FLOAT);
}
double *dp(ndarray_obj_t *a) { return (double *)a->array; }
CComplex *cp(ndarray_obj_t *a) { return (CComplex *)a->array; }
mp_obj_t tuple2(mp_obj_t x, mp_obj_t y) { mp_obj_t t[2] = { x, y }; return mp_obj_new_tuple(2, t); }
mp_obj_t tuple3(mp_obj_t x, mp_obj_t y, mp_obj_t z) { mp_obj_t t[3] = { x, y, z }; return mp_obj_new_tuple(3, t); }
char uplo_of(mp_obj_t o) {
    const char *s = mp_obj_str_get_str(o);
    if ((s[0] == 'L' || s[0] == 'U') && s[1] == 0) return s[0];
    mp_raise_ValueError(MP_ERROR_TEXT("UPLO argument must be 'L' or 'U'"));
}

// eig(a) -> (w, v): eigenvalues and eigenvectors as columns, complex always
mp_obj_t clinalg_eig(size_t, const mp_obj_t *args) {
    Mat A = matrix(args[0], 2, true);
    need_square(A);
    ndarray_obj_t *w = new1(A.n, true), *v = new2(A.n, A.n, true);
    if (!femm_linalg::eig(cp(A.a), A.n, cp(w), cp(v)))
        linalg_fail(MP_ERROR_TEXT("eig: the eigenvalue iteration did not converge"));
    return tuple2(MP_OBJ_FROM_PTR(w), MP_OBJ_FROM_PTR(v));
}

// eigh(a, uplo, vectors) -> (w, v) or w: a Hermitian (symmetric) matrix's
// eigenvalues, real and ascending, and its eigenvectors as columns
mp_obj_t clinalg_eigh(size_t, const mp_obj_t *args) {
    Mat A = matrix(args[0], 2);
    need_square(A);
    char uplo = uplo_of(args[1]);
    bool vectors = mp_obj_is_true(args[2]);
    ndarray_obj_t *w = new1(A.n, false), *v = vectors ? new2(A.n, A.n, A.cplx) : nullptr;
    int ok = A.cplx ? femm_linalg::eigh(cp(A.a), A.n, uplo, dp(w), v ? cp(v) : nullptr)
                    : femm_linalg::eigh(dp(A.a), A.n, uplo, dp(w), v ? dp(v) : nullptr);
    if (!ok) linalg_fail(MP_ERROR_TEXT("Eigenvalues did not converge"));
    return vectors ? tuple2(MP_OBJ_FROM_PTR(w), MP_OBJ_FROM_PTR(v)) : MP_OBJ_FROM_PTR(w);
}

// qr(a, mode) -> (q, r), or r for mode 'r'
mp_obj_t clinalg_qr(size_t, const mp_obj_t *args) {
    Mat A = matrix(args[0], 2);
    const char *ms = mp_obj_str_get_str(args[1]);
    char mode = !strcmp(ms, "reduced") ? 'd' : !strcmp(ms, "complete") ? 'c' : !strcmp(ms, "r") ? 'r' : 0;
    if (!mode) mp_raise_ValueError(MP_ERROR_TEXT("qr: mode must be 'reduced', 'complete' or 'r'"));
    int m = A.m, n = A.n, k = m < n ? m : n;
    ndarray_obj_t *r = new2(mode == 'c' ? m : k, n, A.cplx);
    ndarray_obj_t *q = mode == 'r' ? nullptr : new2(m, mode == 'c' ? m : k, A.cplx);
    int ok = A.cplx ? femm_linalg::qr(cp(A.a), m, n, mode, q ? cp(q) : nullptr, cp(r))
                    : femm_linalg::qr(dp(A.a), m, n, mode, q ? dp(q) : nullptr, dp(r));
    if (!ok) linalg_fail(MP_ERROR_TEXT("qr: computation failed"));
    return mode == 'r' ? MP_OBJ_FROM_PTR(r) : tuple2(MP_OBJ_FROM_PTR(q), MP_OBJ_FROM_PTR(r));
}

// svd(a, full_matrices, compute_uv) -> (u, s, vh), or s
mp_obj_t clinalg_svd(size_t, const mp_obj_t *args) {
    Mat A = matrix(args[0], 2);
    bool full = mp_obj_is_true(args[1]), uv = mp_obj_is_true(args[2]);
    int m = A.m, n = A.n, k = m < n ? m : n;
    ndarray_obj_t *s = new1(k, false);
    ndarray_obj_t *u = uv ? new2(m, full ? m : k, A.cplx) : nullptr;
    ndarray_obj_t *vh = uv ? new2(full ? n : k, n, A.cplx) : nullptr;
    int ok = A.cplx ? femm_linalg::svd(cp(A.a), m, n, uv, full, u ? cp(u) : nullptr, dp(s), vh ? cp(vh) : nullptr)
                    : femm_linalg::svd(dp(A.a), m, n, uv, full, u ? dp(u) : nullptr, dp(s), vh ? dp(vh) : nullptr);
    if (!ok) linalg_fail(MP_ERROR_TEXT("SVD did not converge"));
    return uv ? tuple3(MP_OBJ_FROM_PTR(u), MP_OBJ_FROM_PTR(s), MP_OBJ_FROM_PTR(vh)) : MP_OBJ_FROM_PTR(s);
}

// solve(a, b) -> x;  b is n (a vector) or n x nrhs
mp_obj_t clinalg_solve(size_t, const mp_obj_t *args) {
    bool cplx = mp_obj_is_type(args[0], &ulab_ndarray_type) && mp_obj_is_type(args[1], &ulab_ndarray_type) &&
                (((ndarray_obj_t *)MP_OBJ_TO_PTR(args[0]))->dtype == NDARRAY_COMPLEX ||
                 ((ndarray_obj_t *)MP_OBJ_TO_PTR(args[1]))->dtype == NDARRAY_COMPLEX);
    Mat A = matrix(args[0], 2, cplx), B = matrix(args[1], 0, cplx);
    need_square(A);
    if (B.m != A.n) mp_raise_ValueError(MP_ERROR_TEXT("solve: a and b do not agree in shape"));
    ndarray_obj_t *x = B.vec ? new1(A.n, cplx) : new2(A.n, B.n, cplx);
    int ok = cplx ? femm_linalg::solve(cp(A.a), A.n, cp(B.a), B.n, cp(x))
                  : femm_linalg::solve(dp(A.a), A.n, dp(B.a), B.n, dp(x));
    if (!ok) linalg_fail(MP_ERROR_TEXT("Singular matrix"));
    return MP_OBJ_FROM_PTR(x);
}

mp_obj_t clinalg_inv(size_t, const mp_obj_t *args) {
    Mat A = matrix(args[0], 2);
    need_square(A);
    ndarray_obj_t *x = new2(A.n, A.n, A.cplx);
    int ok = A.cplx ? femm_linalg::inv(cp(A.a), A.n, cp(x)) : femm_linalg::inv(dp(A.a), A.n, dp(x));
    if (!ok) linalg_fail(MP_ERROR_TEXT("Singular matrix"));
    return MP_OBJ_FROM_PTR(x);
}

mp_obj_t clinalg_det(size_t, const mp_obj_t *args) {
    Mat A = matrix(args[0], 2);
    need_square(A);
    if (A.cplx) {
        CComplex d;
        if (!femm_linalg::det(cp(A.a), A.n, &d)) linalg_fail(MP_ERROR_TEXT("det: failed"));
        return mp_obj_new_complex(d.re, d.im);
    }
    double d;
    if (!femm_linalg::det(dp(A.a), A.n, &d)) linalg_fail(MP_ERROR_TEXT("det: failed"));
    return mp_obj_new_float(d);
}

// slogdet(a) -> (sign, logabsdet)
mp_obj_t clinalg_slogdet(size_t, const mp_obj_t *args) {
    Mat A = matrix(args[0], 2);
    need_square(A);
    double l;
    if (A.cplx) {
        CComplex s;
        if (!femm_linalg::slogdet(cp(A.a), A.n, &s, &l)) linalg_fail(MP_ERROR_TEXT("slogdet: failed"));
        return tuple2(mp_obj_new_complex(s.re, s.im), mp_obj_new_float(l));
    }
    double s;
    if (!femm_linalg::slogdet(dp(A.a), A.n, &s, &l)) linalg_fail(MP_ERROR_TEXT("slogdet: failed"));
    return tuple2(mp_obj_new_float(s), mp_obj_new_float(l));
}

// cholesky(a, uplo) -> the lower ('L') or upper ('U') factor
mp_obj_t clinalg_cholesky(size_t, const mp_obj_t *args) {
    Mat A = matrix(args[0], 2);
    need_square(A);
    char uplo = uplo_of(args[1]);
    ndarray_obj_t *l = new2(A.n, A.n, A.cplx);
    int ok = A.cplx ? femm_linalg::cholesky(cp(A.a), A.n, uplo, cp(l))
                    : femm_linalg::cholesky(dp(A.a), A.n, uplo, dp(l));
    if (!ok) linalg_fail(MP_ERROR_TEXT("Matrix is not positive definite"));
    return MP_OBJ_FROM_PTR(l);
}

// lstsq(a, b, rcond) -> (x, s, rank); the residuals are worked out in Python
mp_obj_t clinalg_lstsq(size_t, const mp_obj_t *args) {
    bool cplx = mp_obj_is_type(args[0], &ulab_ndarray_type) && mp_obj_is_type(args[1], &ulab_ndarray_type) &&
                (((ndarray_obj_t *)MP_OBJ_TO_PTR(args[0]))->dtype == NDARRAY_COMPLEX ||
                 ((ndarray_obj_t *)MP_OBJ_TO_PTR(args[1]))->dtype == NDARRAY_COMPLEX);
    Mat A = matrix(args[0], 2, cplx), B = matrix(args[1], 0, cplx);
    if (B.m != A.m) mp_raise_ValueError(MP_ERROR_TEXT("lstsq: a and b do not agree in shape"));
    double rcond = mp_obj_get_float(args[2]);
    int m = A.m, n = A.n, k = m < n ? m : n, rank = 0;
    ndarray_obj_t *x = B.vec ? new1(n, cplx) : new2(n, B.n, cplx);
    ndarray_obj_t *s = new1(k, false);
    int ok = cplx ? femm_linalg::lstsq(cp(A.a), m, n, cp(B.a), B.n, rcond, cp(x), dp(s), &rank)
                  : femm_linalg::lstsq(dp(A.a), m, n, dp(B.a), B.n, rcond, dp(x), dp(s), &rank);
    if (!ok) linalg_fail(MP_ERROR_TEXT("SVD did not converge in Linear Least Squares"));
    return tuple3(MP_OBJ_FROM_PTR(x), MP_OBJ_FROM_PTR(s), mp_obj_new_int(rank));
}

// pinv(a, rcond)
mp_obj_t clinalg_pinv(size_t, const mp_obj_t *args) {
    Mat A = matrix(args[0], 2);
    double rcond = mp_obj_get_float(args[1]);
    ndarray_obj_t *x = new2(A.n, A.m, A.cplx);
    int ok = A.cplx ? femm_linalg::pinv(cp(A.a), A.m, A.n, rcond, cp(x))
                    : femm_linalg::pinv(dp(A.a), A.m, A.n, rcond, dp(x));
    if (!ok) linalg_fail(MP_ERROR_TEXT("SVD did not converge"));
    return MP_OBJ_FROM_PTR(x);
}

ndarray_obj_t *check_complex_dense(mp_obj_t o, const char *who) {
    if (!mp_obj_is_type(o, &ulab_ndarray_type))
        mp_raise_TypeError(MP_ERROR_TEXT("clinalg: argument must be an ndarray"));
    ndarray_obj_t *a = (ndarray_obj_t *)MP_OBJ_TO_PTR(o);
    if (a->dtype != NDARRAY_COMPLEX)
        mp_raise_ValueError(MP_ERROR_TEXT("clinalg: argument must be complex"));
    if (!ndarray_is_dense(a))
        mp_raise_ValueError(MP_ERROR_TEXT("clinalg: argument must be C-contiguous"));
    (void)who;
    return a;
}

// dot(a, b) -> matmul / mat-vec / vec-mat / inner product
mp_obj_t clinalg_dot(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    ndarray_obj_t *a = check_complex_dense(args[0], "dot");
    ndarray_obj_t *b = check_complex_dense(args[1], "dot");
    const CComplex *A = (const CComplex *)a->array, *B = (const CComplex *)b->array;
    bool a2 = (a->ndim == 2), b2 = (b->ndim == 2);
    int ar = a2 ? (int)a->shape[ULAB_MAX_DIMS - 2] : 1;
    int ac = (int)a->shape[ULAB_MAX_DIMS - 1];
    int br = b2 ? (int)b->shape[ULAB_MAX_DIMS - 2] : (int)b->shape[ULAB_MAX_DIMS - 1];
    int bc = b2 ? (int)b->shape[ULAB_MAX_DIMS - 1] : 1;
    if (ac != br) mp_raise_ValueError(MP_ERROR_TEXT("dot: shapes not aligned"));
    int m = ar, k = ac, n = bc;
    if (a2 && b2) {
        ndarray_obj_t *c = new2(m, n, true);
        if (!femm_linalg::dot(A, m, k, B, n, (CComplex *)c->array))
            linalg_fail(MP_ERROR_TEXT("dot: failed"));
        return MP_OBJ_FROM_PTR(c);
    } else if (a2 && !b2) {                          // matrix . vector
        ndarray_obj_t *c = ndarray_new_linear_array((size_t)m, NDARRAY_COMPLEX);
        if (!femm_linalg::dot(A, m, k, B, 1, (CComplex *)c->array))
            linalg_fail(MP_ERROR_TEXT("dot: failed"));
        return MP_OBJ_FROM_PTR(c);
    } else if (!a2 && b2) {                          // vector . matrix
        ndarray_obj_t *c = ndarray_new_linear_array((size_t)n, NDARRAY_COMPLEX);
        if (!femm_linalg::dot(A, 1, k, B, n, (CComplex *)c->array))
            linalg_fail(MP_ERROR_TEXT("dot: failed"));
        return MP_OBJ_FROM_PTR(c);
    }
    CComplex r;                                      // vector . vector -> scalar
    if (!femm_linalg::dot(A, 1, k, B, 1, &r))
        linalg_fail(MP_ERROR_TEXT("dot: failed"));
    return mp_obj_new_complex(r.re, r.im);
}

mp_obj_t clinalg_norm(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    ndarray_obj_t *a = check_complex_dense(args[0], "norm");
    double nrm;
    femm_linalg::norm((const CComplex *)a->array, (int)a->len, &nrm);
    return mp_obj_new_float((mp_float_t)nrm);
}

} // namespace

// The @ operator's complex path. ulab's ndarray type handles `A @ B` in C, so
// it cannot reach the Python-level numpy proxy where complex support lives --
// without this, `A @ B` would raise "not implemented for complex dtype" while
// np.dot(A, B) on the same arrays worked, which is a worse state than not
// having @ at all.
//
// Coercion is `x * (1+0j)`, i.e. ulab's own multiply, which is exactly what the
// proxy's _asc() does in Python and yields the dense complex array the clinalg
// kernel requires. Calling ndarray_binary_op for it cannot recurse: multiply is
// not matmul.
static mp_obj_t clinalg_as_complex(mp_obj_t o) {
    return ndarray_binary_op(MP_BINARY_OP_MULTIPLY, o,
                             mp_obj_new_complex(1, 0));
}

static mp_obj_t clinalg_matmul(mp_obj_t a, mp_obj_t b) {
    mp_obj_t args[2] = { clinalg_as_complex(a), clinalg_as_complex(b) };
    return clinalg_dot(2, args);
}

// _cmap(name, a): femm's complex function `name` (complex.cpp,
// complex_cmath.cpp) applied to every element of the array a, in C, as a new
// complex array of a's shape. The numpy proxy's complex branches of sqrt, log,
// sin, ..., arcsin, ... call this; they used to apply the same scalar function
// to each element in a Python loop, which gave the same values 2.5 times more
// slowly (np.sin of 300,000 values: 35.9 ms against 14.7; the complex sin
// itself is most of the cost). A real array is taken as complex.
typedef CComplex (*CFun)(const CComplex &);
static CComplex cfun_sqrt(const CComplex &z)  { return sqrt(z); }
static CComplex cfun_exp(const CComplex &z)   { return exp(z); }
static CComplex cfun_log(const CComplex &z)   { return log(z); }
static CComplex cfun_sin(const CComplex &z)   { return sin(z); }
static CComplex cfun_cos(const CComplex &z)   { return cos(z); }
static CComplex cfun_tan(const CComplex &z)   { return tan(z); }
static CComplex cfun_asin(const CComplex &z)  { return asin(z); }
static CComplex cfun_acos(const CComplex &z)  { return acos(z); }
static CComplex cfun_atan(const CComplex &z)  { return atan(z); }
static CComplex cfun_sinh(const CComplex &z)  { return sinh(z); }
static CComplex cfun_cosh(const CComplex &z)  { return cosh(z); }
static CComplex cfun_tanh(const CComplex &z)  { return tanh(z); }
static CComplex cfun_asinh(const CComplex &z) { return asinh(z); }
static CComplex cfun_acosh(const CComplex &z) { return acosh(z); }
static CComplex cfun_atanh(const CComplex &z) { return atanh(z); }

static const struct { const char *name; CFun fn; } kCFuns[] = {
    {"sqrt", cfun_sqrt}, {"exp", cfun_exp}, {"log", cfun_log},
    {"sin", cfun_sin}, {"cos", cfun_cos}, {"tan", cfun_tan},
    {"asin", cfun_asin}, {"acos", cfun_acos}, {"atan", cfun_atan},
    {"sinh", cfun_sinh}, {"cosh", cfun_cosh}, {"tanh", cfun_tanh},
    {"asinh", cfun_asinh}, {"acosh", cfun_acosh}, {"atanh", cfun_atanh},
};

static mp_obj_t clinalg_cmap(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    const char *name = mp_obj_str_get_str(args[0]);
    CFun fn = nullptr;
    for (const auto &e : kCFuns)
        if (strcmp(e.name, name) == 0) fn = e.fn;
    if (!fn)
        mp_raise_ValueError(MP_ERROR_TEXT("_cmap: no complex function of that name"));
    if (!mp_obj_is_type(args[1], &ulab_ndarray_type))
        mp_raise_TypeError(MP_ERROR_TEXT("_cmap: argument must be an ndarray"));
    // a dense complex COPY (any dtype, any strides), transformed in place. Not
    // x * (1+0j): (0-0j)*(1+0j) is 0+0j, and the sign of a zero picks the side
    // of a branch cut. A real array becomes complex with +0 imaginary parts.
    ndarray_obj_t *src = (ndarray_obj_t *)MP_OBJ_TO_PTR(args[1]);
    ndarray_obj_t *a = (src->dtype == NDARRAY_COMPLEX)
        ? ndarray_copy_view(src)
        : ndarray_copy_view_convert_type(src, NDARRAY_COMPLEX);
    CComplex *z = (CComplex *)a->array;
    for (size_t i = 0; i < a->len; i++)
        z[i] = fn(z[i]);
    return MP_OBJ_FROM_PTR(a);
}

void register_clinalg() {
    // ulab calls this for a matmul with a complex operand; see ndarray.c.
    ndarray_matmul_complex_hook = clinalg_matmul;
    femm_py::femm_module.def_raw("_cmap",          2, 2, clinalg_cmap);
    femm_py::femm_module.def_raw("_clinalg_eig",      1, 1, clinalg_eig);
    femm_py::femm_module.def_raw("_clinalg_eigh",     3, 3, clinalg_eigh);
    femm_py::femm_module.def_raw("_clinalg_qr",       2, 2, clinalg_qr);
    femm_py::femm_module.def_raw("_clinalg_svd",      3, 3, clinalg_svd);
    femm_py::femm_module.def_raw("_clinalg_solve",    2, 2, clinalg_solve);
    femm_py::femm_module.def_raw("_clinalg_inv",      1, 1, clinalg_inv);
    femm_py::femm_module.def_raw("_clinalg_det",      1, 1, clinalg_det);
    femm_py::femm_module.def_raw("_clinalg_slogdet",  1, 1, clinalg_slogdet);
    femm_py::femm_module.def_raw("_clinalg_cholesky", 2, 2, clinalg_cholesky);
    femm_py::femm_module.def_raw("_clinalg_lstsq",    3, 3, clinalg_lstsq);
    femm_py::femm_module.def_raw("_clinalg_dot",      2, 2, clinalg_dot);
    femm_py::femm_module.def_raw("_clinalg_pinv",     2, 2, clinalg_pinv);
    femm_py::femm_module.def_raw("_clinalg_norm",  1, 1, clinalg_norm);
}
