
/*
 * This file is part of the micropython-ulab project,
 *
 * https://github.com/v923z/micropython-ulab
 *
 * The MIT License (MIT)
 *
 * Copyright (c) 2019-2021 Zoltán Vörös
 *               2020 Jeff Epler for Adafruit Industries
*/

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "py/runtime.h"
#include "py/binary.h"
#include "py/obj.h"
#include "py/objarray.h"

#include "ulab.h"
#include "ndarray.h"
#include "ndarray_properties.h"
#include "numpy/create.h"
#include "numpy/ndarray/ndarray_iter.h"

#include "numpy/numpy.h"
#include "scipy/scipy.h"
// TODO: we should get rid of this; array.sort depends on it
#include "numpy/numerical.h"

#include "user/user.h"
#include "utils/utils.h"

#define ULAB_VERSION 6.12.0
#define xstr(s) str(s)
#define str(s) #s

#if ULAB_SUPPORTS_COMPLEX
#define ULAB_VERSION_STRING xstr(ULAB_VERSION) xstr(-) xstr(ULAB_MAX_DIMS) xstr(D-c)
#else
#define ULAB_VERSION_STRING xstr(ULAB_VERSION) xstr(-) xstr(ULAB_MAX_DIMS) xstr(D)
#endif

static MP_DEFINE_STR_OBJ(ulab_version_obj, ULAB_VERSION_STRING);

#ifdef ULAB_HASH
static MP_DEFINE_STR_OBJ(ulab_sha_obj, xstr(ULAB_HASH));
#endif

// femm-qt addition (FEMM-MODIFICATIONS.md, item 13): the array methods numpy
// scripts call -- a.max(), a.sum(axis=0), z.conj() ... Each is numpy.<name>(a,
// ...) for the numpy the script sees, sys.modules['numpy']: femm-qt's proxy
// (libfemm/py_init_script.cpp), which is where complex support for sum, mean,
// max and the rest lives. Calling ulab's own function instead would make
// z.sum() refuse a complex array that np.sum(z) adds up. With no proxy loaded
// (a plain ulab build) the name is taken from ulab's numpy module.
// fn(*pos, **kw)
static mp_obj_t femm_call(mp_obj_t fn, size_t n_args, const mp_obj_t *pos, mp_map_t *kw) {
    size_t n_kw = (kw != NULL) ? kw->used : 0;
    mp_obj_t *args = m_new(mp_obj_t, n_args + 2 * n_kw);
    if(n_args > 0) {
        memcpy(args, pos, n_args * sizeof(mp_obj_t));   // pos may be NULL when there are none
    }
    size_t j = n_args;
    for(size_t i = 0; (kw != NULL) && (i < kw->alloc); i++) {
        if(mp_map_slot_is_filled(kw, i)) {
            args[j++] = kw->table[i].key;
            args[j++] = kw->table[i].value;
        }
    }
    mp_obj_t result = mp_call_function_n_kw(fn, n_args, n_kw, args);
    m_del(mp_obj_t, args, n_args + 2 * n_kw);
    return result;
}

static mp_obj_t femm_numpy_method(qstr name, qstr ulab_name, size_t n_args, const mp_obj_t *pos, mp_map_t *kw) {
    mp_obj_t fn;
    mp_map_elem_t *e = mp_map_lookup(&MP_STATE_VM(mp_loaded_modules_dict).map, MP_OBJ_NEW_QSTR(MP_QSTR_numpy), MP_MAP_LOOKUP);
    if(e != NULL) {
        fn = mp_load_attr(e->value, name);
    } else {
        fn = mp_load_attr(MP_OBJ_FROM_PTR(&ulab_numpy_module), ulab_name);
    }
    return femm_call(fn, n_args, pos, kw);
}

// a.astype(dtype) is numpy.array(a, dtype): a new array, converted as numpy's
// array() converts here (the proxy truncates a float into an integer dtype,
// takes Python's types and numpy's names as dtypes). Other arguments numpy
// takes (copy=, casting=) are refused by array(), not ignored.
static mp_obj_t femm_method_astype(size_t n_args, const mp_obj_t *pos, mp_map_t *kw) {
    return femm_numpy_method(MP_QSTR_array, MP_QSTR_array, n_args, pos, kw);
}
static MP_DEFINE_CONST_FUN_OBJ_KW(femm_method_astype_obj, 1, femm_method_astype);

// a.ravel() is a.flatten(): numpy may return a view where flatten copies, and
// nothing else differs
static mp_obj_t femm_method_ravel(size_t n_args, const mp_obj_t *pos, mp_map_t *kw) {
    return femm_call(mp_load_attr(pos[0], MP_QSTR_flatten), n_args - 1, pos + 1, kw);
}
static MP_DEFINE_CONST_FUN_OBJ_KW(femm_method_ravel_obj, 1, femm_method_ravel);

#define FEMM_NUMPY_METHOD(name, ulab_name) \
    static mp_obj_t femm_method_##name(size_t n_args, const mp_obj_t *pos, mp_map_t *kw) { \
        return femm_numpy_method(MP_QSTR_##name, MP_QSTR_##ulab_name, n_args, pos, kw); \
    } \
    static MP_DEFINE_CONST_FUN_OBJ_KW(femm_method_##name##_obj, 1, femm_method_##name);

FEMM_NUMPY_METHOD(max, max)
FEMM_NUMPY_METHOD(min, min)
FEMM_NUMPY_METHOD(sum, sum)
FEMM_NUMPY_METHOD(mean, mean)
FEMM_NUMPY_METHOD(std, std)
FEMM_NUMPY_METHOD(argmax, argmax)
FEMM_NUMPY_METHOD(argmin, argmin)
FEMM_NUMPY_METHOD(any, any)
FEMM_NUMPY_METHOD(all, all)
FEMM_NUMPY_METHOD(round, around)
FEMM_NUMPY_METHOD(conj, conjugate)
FEMM_NUMPY_METHOD(conjugate, conjugate)
// femm-qt (FEMM-MODIFICATIONS.md item 36): more of numpy's methods, each the
// numpy function of its name (the proxy's shims where ulab has none). item()
// and fill() have no numpy function; the proxy's _ndarray_item/_ndarray_fill
// serve them. With no proxy loaded the ulab name is tried, as above.
FEMM_NUMPY_METHOD(cumsum, cumsum)
FEMM_NUMPY_METHOD(cumprod, cumprod)
FEMM_NUMPY_METHOD(prod, prod)
FEMM_NUMPY_METHOD(var, var)
FEMM_NUMPY_METHOD(clip, clip)
FEMM_NUMPY_METHOD(squeeze, squeeze)
FEMM_NUMPY_METHOD(swapaxes, swapaxes)
FEMM_NUMPY_METHOD(repeat, repeat)
FEMM_NUMPY_METHOD(take, take)
FEMM_NUMPY_METHOD(nonzero, nonzero)
FEMM_NUMPY_METHOD(dot, dot)
FEMM_NUMPY_METHOD(trace, trace)
FEMM_NUMPY_METHOD(diagonal, diagonal)
FEMM_NUMPY_METHOD(argsort, argsort)
FEMM_NUMPY_METHOD(searchsorted, searchsorted)
FEMM_NUMPY_METHOD(compress, compress)
FEMM_NUMPY_METHOD(_ndarray_item, _ndarray_item)
FEMM_NUMPY_METHOD(_ndarray_fill, _ndarray_fill)
// item 41: a.sort(axis=-1, kind=None) in place, numpy's signature (ulab's took no
// positional axis and sorted 2-D arrays along the last axis only by default)
FEMM_NUMPY_METHOD(_ndarray_sort, sort)

static const mp_rom_map_elem_t ulab_ndarray_locals_dict_table[] = {
    // femm-qt: the methods above
    { MP_ROM_QSTR(MP_QSTR_max), MP_ROM_PTR(&femm_method_max_obj) },
    { MP_ROM_QSTR(MP_QSTR_min), MP_ROM_PTR(&femm_method_min_obj) },
    { MP_ROM_QSTR(MP_QSTR_sum), MP_ROM_PTR(&femm_method_sum_obj) },
    { MP_ROM_QSTR(MP_QSTR_mean), MP_ROM_PTR(&femm_method_mean_obj) },
    { MP_ROM_QSTR(MP_QSTR_std), MP_ROM_PTR(&femm_method_std_obj) },
    { MP_ROM_QSTR(MP_QSTR_argmax), MP_ROM_PTR(&femm_method_argmax_obj) },
    { MP_ROM_QSTR(MP_QSTR_argmin), MP_ROM_PTR(&femm_method_argmin_obj) },
    { MP_ROM_QSTR(MP_QSTR_any), MP_ROM_PTR(&femm_method_any_obj) },
    { MP_ROM_QSTR(MP_QSTR_all), MP_ROM_PTR(&femm_method_all_obj) },
    { MP_ROM_QSTR(MP_QSTR_round), MP_ROM_PTR(&femm_method_round_obj) },
    { MP_ROM_QSTR(MP_QSTR_conj), MP_ROM_PTR(&femm_method_conj_obj) },
    { MP_ROM_QSTR(MP_QSTR_conjugate), MP_ROM_PTR(&femm_method_conjugate_obj) },
    { MP_ROM_QSTR(MP_QSTR_astype), MP_ROM_PTR(&femm_method_astype_obj) },
    { MP_ROM_QSTR(MP_QSTR_ravel), MP_ROM_PTR(&femm_method_ravel_obj) },
    // femm-qt item 36
    { MP_ROM_QSTR(MP_QSTR_cumsum), MP_ROM_PTR(&femm_method_cumsum_obj) },
    { MP_ROM_QSTR(MP_QSTR_cumprod), MP_ROM_PTR(&femm_method_cumprod_obj) },
    { MP_ROM_QSTR(MP_QSTR_prod), MP_ROM_PTR(&femm_method_prod_obj) },
    { MP_ROM_QSTR(MP_QSTR_var), MP_ROM_PTR(&femm_method_var_obj) },
    { MP_ROM_QSTR(MP_QSTR_clip), MP_ROM_PTR(&femm_method_clip_obj) },
    { MP_ROM_QSTR(MP_QSTR_squeeze), MP_ROM_PTR(&femm_method_squeeze_obj) },
    { MP_ROM_QSTR(MP_QSTR_swapaxes), MP_ROM_PTR(&femm_method_swapaxes_obj) },
    { MP_ROM_QSTR(MP_QSTR_repeat), MP_ROM_PTR(&femm_method_repeat_obj) },
    { MP_ROM_QSTR(MP_QSTR_take), MP_ROM_PTR(&femm_method_take_obj) },
    { MP_ROM_QSTR(MP_QSTR_nonzero), MP_ROM_PTR(&femm_method_nonzero_obj) },
    { MP_ROM_QSTR(MP_QSTR_dot), MP_ROM_PTR(&femm_method_dot_obj) },
    { MP_ROM_QSTR(MP_QSTR_trace), MP_ROM_PTR(&femm_method_trace_obj) },
    { MP_ROM_QSTR(MP_QSTR_diagonal), MP_ROM_PTR(&femm_method_diagonal_obj) },
    { MP_ROM_QSTR(MP_QSTR_argsort), MP_ROM_PTR(&femm_method_argsort_obj) },
    { MP_ROM_QSTR(MP_QSTR_searchsorted), MP_ROM_PTR(&femm_method_searchsorted_obj) },
    { MP_ROM_QSTR(MP_QSTR_compress), MP_ROM_PTR(&femm_method_compress_obj) },
    { MP_ROM_QSTR(MP_QSTR_item), MP_ROM_PTR(&femm_method__ndarray_item_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill), MP_ROM_PTR(&femm_method__ndarray_fill_obj) },
    #if ULAB_MAX_DIMS > 1
        #if NDARRAY_HAS_RESHAPE
            { MP_ROM_QSTR(MP_QSTR_reshape), MP_ROM_PTR(&ndarray_reshape_obj) },
        #endif
        #if NDARRAY_HAS_TRANSPOSE
            { MP_ROM_QSTR(MP_QSTR_transpose), MP_ROM_PTR(&ndarray_transpose_obj) },
        #endif
    #endif
    #if NDARRAY_HAS_BYTESWAP
        { MP_ROM_QSTR(MP_QSTR_byteswap), MP_ROM_PTR(&ndarray_byteswap_obj) },
    #endif
    #if NDARRAY_HAS_COPY
        { MP_ROM_QSTR(MP_QSTR_copy), MP_ROM_PTR(&ndarray_copy_obj) },
    #endif
    #if NDARRAY_HAS_FLATTEN
        { MP_ROM_QSTR(MP_QSTR_flatten), MP_ROM_PTR(&ndarray_flatten_obj) },
    #endif
    #if NDARRAY_HAS_TOBYTES
        { MP_ROM_QSTR(MP_QSTR_tobytes), MP_ROM_PTR(&ndarray_tobytes_obj) },
    #endif
    #if NDARRAY_HAS_TOLIST
        { MP_ROM_QSTR(MP_QSTR_tolist), MP_ROM_PTR(&ndarray_tolist_obj) },
    #endif
    #if NDARRAY_HAS_SORT
        { MP_ROM_QSTR(MP_QSTR_sort), MP_ROM_PTR(&femm_method__ndarray_sort_obj) },   // femm-qt item 41
    #endif
};

static MP_DEFINE_CONST_DICT(ulab_ndarray_locals_dict, ulab_ndarray_locals_dict_table);

#if defined(MP_DEFINE_CONST_OBJ_TYPE)
// MicroPython after-b41aaaa (Sept 19 2022).

#if NDARRAY_IS_SLICEABLE
#define NDARRAY_TYPE_SUBSCR subscr, ndarray_subscr,
#else
#define NDARRAY_TYPE_SUBSCR
#endif
#if NDARRAY_IS_ITERABLE
#define NDARRAY_TYPE_ITER iter, ndarray_getiter,
#define NDARRAY_TYPE_ITER_FLAGS MP_TYPE_FLAG_ITER_IS_GETITER
#else
#define NDARRAY_TYPE_ITER
#define NDARRAY_TYPE_ITER_FLAGS 0
#endif
#if NDARRAY_HAS_UNARY_OPS
#define NDARRAY_TYPE_UNARY_OP unary_op, ndarray_unary_op,
#else
#define NDARRAY_TYPE_UNARY_OP
#endif
#if NDARRAY_HAS_BINARY_OPS
#define NDARRAY_TYPE_BINARY_OP binary_op, ndarray_binary_op,
#else
#define NDARRAY_TYPE_BINARY_OP
#endif

// femm-qt (FEMM-MODIFICATIONS.md item 19): EQ_NOT_REFLEXIVE. Without it
// MicroPython answered a == a with True and a != a with False -- one bool --
// before ulab was asked, where numpy gives the element-wise array (and a != a
// is the idiom that finds nans). MicroPython patch 13 keeps `a in [a]` and
// dict lookup working, by identity first, as CPython does.
MP_DEFINE_CONST_OBJ_TYPE(
    ulab_ndarray_type,
    MP_QSTR_ndarray,
    MP_TYPE_FLAG_EQ_NOT_REFLEXIVE | MP_TYPE_FLAG_EQ_CHECKS_OTHER_TYPE | MP_TYPE_FLAG_EQ_HAS_NEQ_TEST | NDARRAY_TYPE_ITER_FLAGS,
    print, ndarray_print,
    make_new, ndarray_make_new,
    locals_dict, &ulab_ndarray_locals_dict,
    NDARRAY_TYPE_SUBSCR
    NDARRAY_TYPE_ITER
    NDARRAY_TYPE_UNARY_OP
    NDARRAY_TYPE_BINARY_OP
    attr, ndarray_properties_attr,
    buffer, ndarray_get_buffer
);

#else
// CircuitPython and earlier MicroPython revisions.
const mp_obj_type_t ulab_ndarray_type = {
    { &mp_type_type },
    .flags = MP_TYPE_FLAG_EXTENDED
    #if defined(MP_TYPE_FLAG_EQ_CHECKS_OTHER_TYPE) && defined(MP_TYPE_FLAG_EQ_HAS_NEQ_TEST)
        | MP_TYPE_FLAG_EQ_CHECKS_OTHER_TYPE | MP_TYPE_FLAG_EQ_HAS_NEQ_TEST
    #endif
        ,
    .name = MP_QSTR_ndarray,
    .print = ndarray_print,
    .make_new = ndarray_make_new,
    .locals_dict = (mp_obj_dict_t*)&ulab_ndarray_locals_dict,
    MP_TYPE_EXTENDED_FIELDS(
    #if NDARRAY_IS_SLICEABLE
    .subscr = ndarray_subscr,
    #endif
    #if NDARRAY_IS_ITERABLE
    .getiter = ndarray_getiter,
    #endif
    #if NDARRAY_HAS_UNARY_OPS
    .unary_op = ndarray_unary_op,
    #endif
    #if NDARRAY_HAS_BINARY_OPS
    .binary_op = ndarray_binary_op,
    #endif
    .attr = ndarray_properties_attr,
    .buffer_p = { .get_buffer = ndarray_get_buffer, },
    )
};
#endif

#if ULAB_HAS_DTYPE_OBJECT

#if defined(MP_DEFINE_CONST_OBJ_TYPE)
MP_DEFINE_CONST_OBJ_TYPE(
    ulab_dtype_type,
    MP_QSTR_dtype,
    MP_TYPE_FLAG_NONE,
    print, ndarray_dtype_print,
    make_new, ndarray_dtype_make_new
);
#else
const mp_obj_type_t ulab_dtype_type = {
    { &mp_type_type },
    .name = MP_QSTR_dtype,
    .print = ndarray_dtype_print,
    .make_new = ndarray_dtype_make_new,
};
#endif
#endif

#if NDARRAY_HAS_FLATITER
#if defined(MP_DEFINE_CONST_OBJ_TYPE)
MP_DEFINE_CONST_OBJ_TYPE(
    ndarray_flatiter_type,
    MP_QSTR_flatiter,
    MP_TYPE_FLAG_ITER_IS_GETITER,
    iter, ndarray_get_flatiterator
);
#else
const mp_obj_type_t ndarray_flatiter_type = {
    { &mp_type_type },
    .name = MP_QSTR_flatiter,
    MP_TYPE_EXTENDED_FIELDS(
    .getiter = ndarray_get_flatiterator,
    )
};
#endif
#endif

static const mp_rom_map_elem_t ulab_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_ulab) },
    { MP_ROM_QSTR(MP_QSTR___version__), MP_ROM_PTR(&ulab_version_obj) },
    #ifdef ULAB_HASH
    { MP_ROM_QSTR(MP_QSTR___sha__), MP_ROM_PTR(&ulab_sha_obj) },
    #endif
    #if ULAB_HAS_DTYPE_OBJECT
        { MP_ROM_QSTR(MP_QSTR_dtype), MP_ROM_PTR(&ulab_dtype_type) },
    #else
        #if NDARRAY_HAS_DTYPE
        { MP_ROM_QSTR(MP_QSTR_dtype), MP_ROM_PTR(&ndarray_dtype_obj) },
        #endif /* NDARRAY_HAS_DTYPE */
    #endif /* ULAB_HAS_DTYPE_OBJECT */
        { MP_ROM_QSTR(MP_QSTR_numpy), MP_ROM_PTR(&ulab_numpy_module) },
    #if ULAB_HAS_SCIPY
        { MP_ROM_QSTR(MP_QSTR_scipy), MP_ROM_PTR(&ulab_scipy_module) },
    #endif
    #if ULAB_HAS_USER_MODULE
        { MP_ROM_QSTR(MP_QSTR_user), MP_ROM_PTR(&ulab_user_module) },
    #endif
    #if ULAB_HAS_UTILS_MODULE
        { MP_ROM_QSTR(MP_QSTR_utils), MP_ROM_PTR(&ulab_utils_module) },
    #endif
};

static MP_DEFINE_CONST_DICT (
    mp_module_ulab_globals,
    ulab_globals_table
);

#ifdef OPENMV
const struct _mp_obj_module_t ulab_user_cmodule = {
#else
const mp_obj_module_t ulab_user_cmodule = {
#endif
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t*)&mp_module_ulab_globals,
};

MP_REGISTER_MODULE(MP_QSTR_ulab, ulab_user_cmodule);
