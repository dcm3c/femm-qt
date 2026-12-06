
/*
 * This file is part of the micropython-ulab project,
 *
 * https://github.com/v923z/micropython-ulab
 *
 * The MIT License (MIT)
 *
 * Copyright (c) 2019-2024 Zoltán Vörös
 *               2020 Jeff Epler for Adafruit Industries
 *               2020 Taku Fukada
*/

#include <unistd.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "py/runtime.h"
#include "py/binary.h"
#include "py/obj.h"
#include "py/objtuple.h"
#include "py/objint.h"

#include "femm_gc.h"       // femm-qt: gc_alloc_atomic for ndarray payloads
#include "ulab_tools.h"
// femm-qt: transform_dot(), for the @ operator handled in ndarray_binary_op()
#include "numpy/transform.h"

// femm-qt: set by libfemm so complex @ matches complex np.dot; NULL otherwise
mp_obj_t (*ndarray_matmul_complex_hook)(mp_obj_t, mp_obj_t) = NULL;
#include "ndarray.h"
#include "ndarray_operators.h"
#include "numpy/carray/carray.h"
#include "numpy/carray/carray_tools.h"

mp_uint_t ndarray_print_threshold = NDARRAY_PRINT_THRESHOLD;
mp_uint_t ndarray_print_edgeitems = NDARRAY_PRINT_EDGEITEMS;

//| """Manipulate numeric data similar to numpy
//|
//| `ulab` is a numpy-like module for micropython, meant to simplify and
//| speed up common mathematical operations on arrays. The primary goal was to
//| implement a small subset of numpy that might be useful in the context of a
//| microcontroller. This means low-level data processing of linear (array) and
//| two-dimensional (matrix) data.
//|
//| `ulab` is adapted from micropython-ulab, and the original project's
//| documentation can be found at
//| https://micropython-ulab.readthedocs.io/en/latest/
//|
//| `ulab` is modeled after numpy, and aims to be a compatible subset where
//| possible.  Numpy's documentation can be found at
//| https://docs.scipy.org/doc/numpy/index.html"""
//|

void ndarray_set_complex_value(void *p, size_t index, mp_obj_t value) {
    mp_float_t real, imag;
    if(mp_obj_is_type(value, &mp_type_complex)) {
        mp_obj_get_complex(value, &real, &imag);
        ((mp_float_t *)p)[2 * index] = real;
        ((mp_float_t *)p)[2 * index + 1] = imag;
    } else {
        real = mp_obj_get_float(value);
        ((mp_float_t *)p)[2 * index] = real;
        ((mp_float_t *)p)[2 * index + 1] = MICROPY_FLOAT_CONST(0.0);
    }
}

void ndarray_fill_array_iterable(mp_float_t *array, mp_obj_t iterable) {
    mp_obj_iter_buf_t x_buf;
    mp_obj_t x_item, x_iterable = mp_getiter(iterable, &x_buf);
    while ((x_item = mp_iternext(x_iterable)) != MP_OBJ_STOP_ITERATION) {
        *array++ = (mp_float_t)mp_obj_get_float(x_item);
    }
}

#if ULAB_HAS_FUNCTION_ITERATOR
size_t *ndarray_new_coords(uint8_t ndim) {
    size_t *coords = m_new0(size_t, ndim);
    return coords;
}

void ndarray_rewind_array(uint8_t ndim, uint8_t *array, size_t *shape, int32_t *strides, size_t *coords) {
    // resets the data pointer of a single array, whenever an axis is full
    // since we always iterate over the very last axis, we have to keep track of
    // the last ndim-2 axes only
    array -= shape[ULAB_MAX_DIMS - 1] * strides[ULAB_MAX_DIMS - 1];
    array += strides[ULAB_MAX_DIMS - 2];
    for(uint8_t i=1; i < ndim-1; i++) {
        coords[ULAB_MAX_DIMS - 1 - i] += 1;
        if(coords[ULAB_MAX_DIMS - 1 - i] == shape[ULAB_MAX_DIMS - 1 - i]) { // we are at a dimension boundary
            array -= shape[ULAB_MAX_DIMS - 1 - i] * strides[ULAB_MAX_DIMS - 1 - i];
            array += strides[ULAB_MAX_DIMS - 2 - i];
            coords[ULAB_MAX_DIMS - 1 - i] = 0;
            coords[ULAB_MAX_DIMS - 2 - i] += 1;
        } else { // coordinates can change only, if the last coordinate changes
            return;
        }
    }
}
#endif

static int32_t *strides_from_shape(size_t *shape, uint8_t dtype) {
    // returns a strides array that corresponds to a dense array with the prescribed shape
    int32_t *strides = m_new(int32_t, ULAB_MAX_DIMS);
    strides[ULAB_MAX_DIMS-1] = (int32_t)ulab_binary_get_size(dtype);
    for(uint8_t i=ULAB_MAX_DIMS; i > 1; i--) {
        strides[i-2] = strides[i-1] * shape[i-1];
    }
    return strides;
}

size_t *ndarray_shape_vector(size_t a, size_t b, size_t c, size_t d) {
    // returns a ULAB_MAX_DIMS-aware array of shapes
    // WARNING: this assumes that the maximum possible dimension is 4!
    size_t *shape = m_new(size_t, ULAB_MAX_DIMS);
    shape[ULAB_MAX_DIMS - 1] = d;
    #if ULAB_MAX_DIMS > 1
    shape[ULAB_MAX_DIMS - 2] = c;
    #endif
    #if ULAB_MAX_DIMS > 2
    shape[ULAB_MAX_DIMS - 3] = b;
    #endif
    #if ULAB_MAX_DIMS > 3
    shape[ULAB_MAX_DIMS - 4] = a;
    #endif
    return shape;
}

bool ndarray_object_is_array_like(mp_obj_t o_in) {
    if(mp_obj_is_type(o_in, &ulab_ndarray_type) ||
      mp_obj_is_type(o_in, &mp_type_tuple) ||
      mp_obj_is_type(o_in, &mp_type_list) ||
      mp_obj_is_type(o_in, &mp_type_range)) {
        return true;
    }
    return false;
}

void fill_array_iterable(mp_float_t *array, mp_obj_t iterable) {
    mp_obj_iter_buf_t x_buf;
    mp_obj_t x_item, x_iterable = mp_getiter(iterable, &x_buf);
    size_t i=0;
    while ((x_item = mp_iternext(x_iterable)) != MP_OBJ_STOP_ITERATION) {
        array[i] = (mp_float_t)mp_obj_get_float(x_item);
        i++;
    }
}

#if NDARRAY_HAS_DTYPE
#if ULAB_HAS_DTYPE_OBJECT
void ndarray_dtype_print(const mp_print_t *print, mp_obj_t self_in, mp_print_kind_t kind) {
    (void)kind;
    dtype_obj_t *self = MP_OBJ_TO_PTR(self_in);
    mp_print_str(print, "dtype('");
    if(self->dtype == NDARRAY_BOOLEAN) {
        mp_print_str(print, "bool')");
    } else if(self->dtype == NDARRAY_UINT8) {
        mp_print_str(print, "uint8')");
    } else if(self->dtype == NDARRAY_INT8) {
        mp_print_str(print, "int8')");
    } else if(self->dtype == NDARRAY_UINT16) {
        mp_print_str(print, "uint16')");
    } else if(self->dtype == NDARRAY_INT16) {
        mp_print_str(print, "int16')");
    } else if(self->dtype == NDARRAY_INT32) {
        mp_print_str(print, "int32')");
    }
    #if ULAB_SUPPORTS_COMPLEX
    else if(self->dtype == NDARRAY_COMPLEX) {
        mp_print_str(print, "complex')");
    }
    #endif
    else {
        #if MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_FLOAT
        mp_print_str(print, "float32')");
        #else
        mp_print_str(print, "float64')");
        #endif
    }
}

mp_obj_t ndarray_dtype_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    (void) type;
    mp_arg_check_num(n_args, n_kw, 0, 1, true);
    mp_map_t kw_args;
    mp_map_init_fixed_table(&kw_args, n_kw, args + n_args);

    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_, MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
    };
    mp_arg_val_t _args[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all(n_args, args, &kw_args, MP_ARRAY_SIZE(allowed_args), allowed_args, _args);

    dtype_obj_t *dtype = m_new_obj(dtype_obj_t);
    dtype->base.type = &ulab_dtype_type;

    if(mp_obj_is_type(args[0], &ulab_ndarray_type)) {
        // return the dtype of the array
        ndarray_obj_t *ndarray = MP_OBJ_TO_PTR(args[0]);
        dtype->dtype = ndarray->dtype;
    } else {
        uint8_t _dtype;
        if(mp_obj_is_int(_args[0].u_obj)) {
            _dtype = mp_obj_get_int(_args[0].u_obj);
            if((_dtype != NDARRAY_BOOL) && (_dtype != NDARRAY_UINT8)
                && (_dtype != NDARRAY_INT8) && (_dtype != NDARRAY_UINT16)
                && (_dtype != NDARRAY_INT16) && (_dtype != NDARRAY_INT32)
                && (_dtype != NDARRAY_FLOAT)) {
                mp_raise_TypeError(MP_ERROR_TEXT("data type not understood"));
            }
        } else {
            GET_STR_DATA_LEN(_args[0].u_obj, _dtype_, len);
            if(memcmp(_dtype_, "uint8", 5) == 0) {
                _dtype = NDARRAY_UINT8;
            } else if(memcmp(_dtype_, "int8", 4) == 0) {
                _dtype = NDARRAY_INT8;
            } else if(memcmp(_dtype_, "uint16", 6) == 0) {
                _dtype = NDARRAY_UINT16;
            } else if(memcmp(_dtype_, "int32", 5) == 0) {
                _dtype = NDARRAY_INT32;
            } else if(memcmp(_dtype_, "int16", 5) == 0) {
                _dtype = NDARRAY_INT16;
            } else if(memcmp(_dtype_, "float", 5) == 0) {
                _dtype = NDARRAY_FLOAT;
            }
            #if ULAB_SUPPORTS_COMPLEX
            else if(memcmp(_dtype_, "complex", 7) == 0) {
                _dtype = NDARRAY_COMPLEX;
            }
            #endif
            else {
                mp_raise_TypeError(MP_ERROR_TEXT("data type not understood"));
            }
        }
        dtype->dtype = _dtype;
    }
    return MP_OBJ_FROM_PTR(dtype);
}

mp_obj_t ndarray_dtype(mp_obj_t self_in) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    dtype_obj_t *dtype = m_new_obj(dtype_obj_t);
    dtype->base.type = &ulab_dtype_type;
    dtype->dtype = self->dtype;
    return MP_OBJ_FROM_PTR(dtype);
}

#else
// this is the cheap implementation of tbe dtype
mp_obj_t ndarray_dtype(mp_obj_t self_in) {
    uint8_t dtype;
    if(mp_obj_is_type(self_in, &ulab_ndarray_type)) {
        ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
        dtype = self->dtype;
    } else { // we assume here that the input is a single character
        GET_STR_DATA_LEN(self_in, _dtype, len);
        if((len != 1) || ((*_dtype != NDARRAY_BOOL) && (*_dtype != NDARRAY_UINT8)
            && (*_dtype != NDARRAY_INT8) && (*_dtype != NDARRAY_UINT16)
            && (*_dtype != NDARRAY_INT16) && (*_dtype != NDARRAY_INT32)
            && (*_dtype != NDARRAY_FLOAT)
            #if ULAB_SUPPORTS_COMPLEX
                && (*_dtype != NDARRAY_COMPLEX)
            #endif
        )) {
            mp_raise_TypeError(MP_ERROR_TEXT("data type not understood"));
        }
        dtype = *_dtype;
    }
    return mp_obj_new_int(dtype);
}
#endif /* ULAB_HAS_DTYPE_OBJECT */
#endif /* NDARRAY_HAS_DTYPE */

#if ULAB_HAS_PRINTOPTIONS
mp_obj_t ndarray_set_printoptions(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_threshold, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_NONE} },
        { MP_QSTR_edgeitems, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_NONE} },
    };

    mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all(n_args, pos_args, kw_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);
    if(args[0].u_obj != mp_const_none) {
        ndarray_print_threshold = mp_obj_get_int(args[0].u_obj);
    }
    if(args[1].u_obj != mp_const_none) {
        ndarray_print_edgeitems = mp_obj_get_int(args[1].u_obj);
    }
    return mp_const_none;
}

MP_DEFINE_CONST_FUN_OBJ_KW(ndarray_set_printoptions_obj, 0, ndarray_set_printoptions);

mp_obj_t ndarray_get_printoptions(void) {
    mp_obj_t dict = mp_obj_new_dict(2);
    mp_obj_dict_store(MP_OBJ_FROM_PTR(dict), MP_OBJ_NEW_QSTR(MP_QSTR_threshold), mp_obj_new_int(ndarray_print_threshold));
    mp_obj_dict_store(MP_OBJ_FROM_PTR(dict), MP_OBJ_NEW_QSTR(MP_QSTR_edgeitems), mp_obj_new_int(ndarray_print_edgeitems));
    return dict;
}

MP_DEFINE_CONST_FUN_OBJ_0(ndarray_get_printoptions_obj, ndarray_get_printoptions);
#endif

mp_obj_t ndarray_get_item(ndarray_obj_t *ndarray, void *array) {
    // returns a proper micropython object from an array
    if(!ndarray->boolean) {
        #if ULAB_SUPPORTS_COMPLEX
        if(ndarray->dtype == NDARRAY_COMPLEX) {
            mp_float_t *c = (mp_float_t *)array;
            mp_float_t real = *c++;
            mp_float_t imag = *c;
            return mp_obj_new_complex(real, imag);
        }
        #endif
        return mp_binary_get_val_array(ndarray->dtype, array, 0);
    } else {
        if(*(uint8_t *)array) {
            return mp_const_true;
        } else {
            return mp_const_false;
        }
    }
}

static void ndarray_print_element(const mp_print_t *print, ndarray_obj_t *ndarray, uint8_t *array) {
    #if ULAB_SUPPORTS_COMPLEX
        if(ndarray->dtype == NDARRAY_COMPLEX) {
            // real part first
            mp_float_t fvalue = *(mp_float_t *)array;
            mp_obj_print_helper(print, mp_obj_new_float(fvalue), PRINT_REPR);
            // imaginary part
            array += ndarray->itemsize / 2;
            fvalue = *(mp_float_t *)array;
            // femm-qt (FEMM-MODIFICATIONS.md item 47): the sign BIT decides, as
            // the repr that follows writes it. Upstream tested fvalue >= 0,
            // which is true of -0.0, and printed "+-0.0j".
            if(!signbit(fvalue) || isnan(fvalue)) {
                mp_print_str(print, "+");
            }
            array += ndarray->itemsize / 2;
            mp_obj_print_helper(print, mp_obj_new_float(fvalue), PRINT_REPR);
            mp_print_str(print, "j");
        } else {
            mp_obj_print_helper(print, ndarray_get_item(ndarray, array), PRINT_REPR);
        }
    #else
        mp_obj_print_helper(print, ndarray_get_item(ndarray, array), PRINT_REPR);
    #endif
}

static void ndarray_print_row(const mp_print_t *print, ndarray_obj_t *ndarray, uint8_t *array, int32_t stride, size_t n) {
    if(n == 0) {
        return;
    }
    mp_print_str(print, "[");
    if((n <= ndarray_print_threshold) || (n <= 2*ndarray_print_edgeitems)) { // if the array is short, print everything
        ndarray_print_element(print, ndarray, array);
        array += stride;
        for(size_t i=1; i < n; i++, array += stride) {
            mp_print_str(print, ", ");
            ndarray_print_element(print, ndarray, array);
        }
    } else {
        ndarray_print_element(print, ndarray, array);
        array += stride;
        for(size_t i=1; i < ndarray_print_edgeitems; i++, array += stride) {
            mp_print_str(print, ", ");
            ndarray_print_element(print, ndarray, array);
        }
        mp_printf(print, ", ..., ");
        array += stride * (n - 2 * ndarray_print_edgeitems);
        ndarray_print_element(print, ndarray, array);
        array += stride;
        for(size_t i=1; i < ndarray_print_edgeitems; i++, array += stride) {
            mp_print_str(print, ", ");
            ndarray_print_element(print, ndarray, array);
        }
    }
    mp_print_str(print, "]");
}

#if ULAB_MAX_DIMS > 1
static void ndarray_print_bracket(const mp_print_t *print, const size_t condition, const size_t shape, const char *string) {
    if(condition < shape) {
        mp_print_str(print, string);
    }
}
#endif

void ndarray_print(const mp_print_t *print, mp_obj_t self_in, mp_print_kind_t kind) {
    (void)kind;
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    uint8_t *array = (uint8_t *)self->array;
    mp_print_str(print, "array(");
    if(self->len == 0) {
        mp_print_str(print, "[]");
        if(self->ndim > 1) {
            mp_print_str(print, ", shape=(");
            #if ULAB_MAX_DIMS > 1
            for(uint8_t ndim = self->ndim; ndim > 1; ndim--) {
                mp_printf(MP_PYTHON_PRINTER, "%d,", self->shape[ULAB_MAX_DIMS - ndim]);
            }
            #else
            mp_printf(MP_PYTHON_PRINTER, "%d,", self->shape[0]);
            #endif
            mp_printf(MP_PYTHON_PRINTER, "%d)", self->shape[ULAB_MAX_DIMS - 1]);
        }
    } else {
        #if ULAB_MAX_DIMS > 3
        size_t i=0;
        ndarray_print_bracket(print, 0, self->shape[ULAB_MAX_DIMS-4], "[");
        do {
        #endif
            #if ULAB_MAX_DIMS > 2
            size_t j = 0;
            ndarray_print_bracket(print, 0, self->shape[ULAB_MAX_DIMS-3], "[");
            do {
            #endif
                #if ULAB_MAX_DIMS > 1
                size_t k = 0;
                ndarray_print_bracket(print, 0, self->shape[ULAB_MAX_DIMS-2], "[");
                do {
                #endif
                    ndarray_print_row(print, self, array, self->strides[ULAB_MAX_DIMS-1], self->shape[ULAB_MAX_DIMS-1]);
                #if ULAB_MAX_DIMS > 1
                    array += self->strides[ULAB_MAX_DIMS-2];
                    k++;
                    ndarray_print_bracket(print, k, self->shape[ULAB_MAX_DIMS-2], ",\n       ");
                } while(k < self->shape[ULAB_MAX_DIMS-2]);
                ndarray_print_bracket(print, 0, self->shape[ULAB_MAX_DIMS-2], "]");
                #endif
            #if ULAB_MAX_DIMS > 2
                j++;
                ndarray_print_bracket(print, j, self->shape[ULAB_MAX_DIMS-3], ",\n\n       ");
                array -= self->strides[ULAB_MAX_DIMS-2] * self->shape[ULAB_MAX_DIMS-2];
                array += self->strides[ULAB_MAX_DIMS-3];
            } while(j < self->shape[ULAB_MAX_DIMS-3]);
            ndarray_print_bracket(print, 0, self->shape[ULAB_MAX_DIMS-3], "]");
            #endif
        #if ULAB_MAX_DIMS > 3
            array -= self->strides[ULAB_MAX_DIMS-3] * self->shape[ULAB_MAX_DIMS-3];
            array += self->strides[ULAB_MAX_DIMS-4];
            i++;
            ndarray_print_bracket(print, i, self->shape[ULAB_MAX_DIMS-4], ",\n\n       ");
        } while(i < self->shape[ULAB_MAX_DIMS-4]);
        ndarray_print_bracket(print, 0, self->shape[ULAB_MAX_DIMS-4], "]");
        #endif
    }
    mp_print_str(print, ", dtype=");
    if(self->boolean) {
        mp_print_str(print, "bool)");
    } else if(self->dtype == NDARRAY_UINT8) {
        mp_print_str(print, "uint8)");
    } else if(self->dtype == NDARRAY_INT8) {
        mp_print_str(print, "int8)");
    } else if(self->dtype == NDARRAY_UINT16) {
        mp_print_str(print, "uint16)");
    } else if(self->dtype == NDARRAY_INT16) {
        mp_print_str(print, "int16)");
    } else if(self->dtype == NDARRAY_INT32) {
        mp_print_str(print, "int32)");
    }
    #if ULAB_SUPPORTS_COMPLEX
    else if(self->dtype == NDARRAY_COMPLEX) {
        mp_print_str(print, "complex)");
    }
    #endif /* ULAB_SUPPORTS_COMPLEX */
    else {
        #if MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_FLOAT
        mp_print_str(print, "float32)");
        #else
        mp_print_str(print, "float64)");
        #endif
    }
}

void ndarray_assign_elements(ndarray_obj_t *ndarray, mp_obj_t iterable, uint8_t dtype, size_t *idx) {
    // assigns a single row in the tensor
    mp_obj_t item;
    if(ndarray->boolean) {
        uint8_t *array = (uint8_t *)ndarray->array;
        array += *idx;
        while ((item = mp_iternext(iterable)) != MP_OBJ_STOP_ITERATION) {
            if(mp_obj_is_true(item)) {
                *array = 1;
            }
            array++;
            (*idx)++;
        }
    } else {
        while ((item = mp_iternext(iterable)) != MP_OBJ_STOP_ITERATION) {
            #if ULAB_SUPPORTS_COMPLEX
                mp_float_t real;
                mp_float_t imag;
                if(dtype == NDARRAY_COMPLEX) {
                    mp_obj_get_complex(item, &real, &imag);
                    ndarray_set_value(NDARRAY_FLOAT, ndarray->array, (*idx)++, mp_obj_new_float(real));
                    ndarray_set_value(NDARRAY_FLOAT, ndarray->array, (*idx)++, mp_obj_new_float(imag));
                } else {
                    ndarray_set_value(dtype, ndarray->array, (*idx)++, item);
                }
            #else
                ndarray_set_value(dtype, ndarray->array, (*idx)++, item);
            #endif
        }
    }
}

bool ndarray_is_dense(ndarray_obj_t *ndarray) {
    // returns true, if the array is dense, false otherwise
    // femm-qt (FEMM-MODIFICATIONS.md item 24): EVERY stride is checked, as
    // numpy's C-contiguity test checks them (a dimension of length 1 has no
    // stride that matters). Upstream compared only the outermost one, so a
    // view with its columns reversed, F2[:, ::-1] -- outer stride a whole row,
    // inner stride negative -- passed for dense, and everything that then read
    // it as contiguous from its start pointer read the wrong memory, past the
    // end of the data: F2[:, ::-1].reshape((12,)) gave [0.5, 4.0, 0.0, ...].
    int32_t stride = ndarray->itemsize;
    for(uint8_t i = ULAB_MAX_DIMS; i > ULAB_MAX_DIMS - ndarray->ndim; i--) {
        if((ndarray->shape[i - 1] > 1) && (ndarray->strides[i - 1] != stride)) {
            return false;
        }
        stride *= (int32_t)ndarray->shape[i - 1];
    }
    return true;
}

static size_t multiply_size(size_t a, size_t b) {
    size_t result;
    if (__builtin_mul_overflow(a, b, &result)) {
            mp_raise_ValueError(MP_ERROR_TEXT("array is too big"));
    }
    return result;
}

ndarray_obj_t *ndarray_new_ndarray(uint8_t ndim, size_t *shape, int32_t *strides, uint8_t dtype, uint8_t *buffer) {
    // Creates the base ndarray with shape, and initialises the values to straight 0s
    // optionally, values can be supplied via the last argument
    ndarray_obj_t *ndarray = m_new_obj(ndarray_obj_t);
    ndarray->base.type = &ulab_ndarray_type;
    ndarray->dtype = dtype == NDARRAY_BOOL ? NDARRAY_UINT8 : dtype;
    ndarray->boolean = dtype == NDARRAY_BOOL ? NDARRAY_BOOLEAN : NDARRAY_NUMERIC;
    ndarray->ndim = ndim;
    ndarray->len = ndim == 0 ? 0 : 1;
    ndarray->itemsize = ulab_binary_get_size(dtype);
    int32_t *_strides;
    if(strides == NULL) {
        _strides = strides_from_shape(shape, ndarray->dtype);
    } else {
        _strides = strides;
    }
    for(uint8_t i=ULAB_MAX_DIMS; i > ULAB_MAX_DIMS-ndim; i--) {
        ndarray->shape[i-1] = shape[i-1];
        ndarray->strides[i-1] = _strides[i-1];
        ndarray->len = multiply_size(ndarray->len, shape[i-1]);
    }

    if (SIZE_MAX / ndarray->itemsize <= ndarray->len) {
      mp_raise_ValueError(MP_ERROR_TEXT("ndarray length overflows"));
    }

    // if the length is 0, still allocate a single item, so that contractions can be handled
    size_t len = multiply_size(ndarray->itemsize, MAX(1, ndarray->len));
    uint8_t *array;
    array = buffer;
    if(array == NULL) {
        // this should set all elements to 0, irrespective of the of the dtype (all bits are zero)
        // we could, perhaps, leave this step out, and initialise the array only, when needed
        // femm-qt: pointer-free (atomic) allocation. ndarray payloads are bulk
        // numeric data, never pointers, so the collector must not scan them --
        // scanning a 240 MB float64 array costs a full pass over it, and an
        // int32 pair that happens to spell a heap address would pin garbage.
        // See docs/bdwgc-handoff-plan.md and ulab/FEMM-MODIFICATIONS.md.
        array = gc_alloc_atomic(len);
        if(array == NULL) {
            m_malloc_fail(len);
        }
    }
    ndarray->array = array;
    ndarray->origin = array;
    return ndarray;
}

ndarray_obj_t *ndarray_new_dense_ndarray(uint8_t ndim, size_t *shape, uint8_t dtype) {
    // creates a dense array, i.e., one, where the strides are derived directly from the shapes
    // the function should work in the general n-dimensional case
    // int32_t *strides = m_new(int32_t, ULAB_MAX_DIMS);
    // strides[ULAB_MAX_DIMS - 1] = (int32_t)ulab_binary_get_size(dtype);
    // for(size_t i = ULAB_MAX_DIMS; i > 1; i--) {
    //     strides[i-2] = strides[i-1] * MAX(1, shape[i-1]);
    // }
    return ndarray_new_ndarray(ndim, shape, NULL, dtype, NULL);
}

ndarray_obj_t *ndarray_new_ndarray_from_tuple(mp_obj_tuple_t *_shape, uint8_t dtype) {
    // creates a dense array from a tuple
    // the function should work in the general n-dimensional case
    if(_shape->len > ULAB_MAX_DIMS) {
        mp_raise_ValueError(MP_ERROR_TEXT("maximum number of dimensions is " MP_STRINGIFY(ULAB_MAX_DIMS)));
    }
    size_t *shape = m_new0(size_t, ULAB_MAX_DIMS);
    for(size_t i = 0; i < _shape->len; i++) {
        shape[ULAB_MAX_DIMS - 1 - i] = mp_obj_get_int(_shape->items[_shape->len - 1 - i]);
    }
    return ndarray_new_dense_ndarray(_shape->len, shape, dtype);
}

void ndarray_copy_array(ndarray_obj_t *source, ndarray_obj_t *target, uint8_t shift) {
    // TODO: if the array is dense, the content could be copied in a single pass
    // copies the content of source->array into a new dense void pointer
    // it is assumed that the dtypes in source and target are the same
    // Since the target is a new array, it is supposed to be dense
    uint8_t *sarray = (uint8_t *)source->array;
    uint8_t *tarray = (uint8_t *)target->array;
    #if ULAB_SUPPORTS_COMPLEX
    if(source->dtype == NDARRAY_COMPLEX) {
        sarray += shift;
    }
    #endif

    ITERATOR_HEAD();
        memcpy(tarray, sarray, target->itemsize);
        tarray += target->itemsize;
    ITERATOR_TAIL(source, sarray);
}

// femm-qt addition. int32 is a storage dtype: the arithmetic kernels are
// macro-expanded over the upstream dtypes only, and their if-chains end in an
// unconditional float branch -- so an int32 operand reaching them would have
// its bytes reinterpreted as a double rather than raising. Widening to float64
// first is exact (every int32 value, and every sum or difference of them, is
// exactly representable) and leaves that whole macro matrix untouched, which
// is what keeps this build mergeable with upstream ulab.
//
// The conversion itself is upstream's, and it is dtype-generic: it moves
// elements through mp_binary_get_val_array, which reads MicroPython typecodes
// and so already understands 'i'.
ndarray_obj_t *ndarray_widen_int32(ndarray_obj_t *source) {
    return ndarray_copy_view_convert_type(source, NDARRAY_FLOAT);
}

ndarray_obj_t *ndarray_new_view(ndarray_obj_t *source, uint8_t ndim, size_t *shape, int32_t *strides, int32_t offset) {
    // creates a new view from the input arguments
    ndarray_obj_t *ndarray = m_new_obj(ndarray_obj_t);
    ndarray->base.type = &ulab_ndarray_type;
    ndarray->boolean = source->boolean;
    ndarray->dtype = source->dtype;
    ndarray->ndim = ndim;
    ndarray->itemsize = source->itemsize;
    ndarray->len = ndim == 0 ? 0 : 1;
    for(uint8_t i=ULAB_MAX_DIMS; i > ULAB_MAX_DIMS-ndim; i--) {
        ndarray->shape[i-1] = shape[i-1];
        ndarray->strides[i-1] = strides[i-1];
        ndarray->len *= shape[i-1];
    }
    uint8_t *pointer = (uint8_t *)source->array;
    pointer += offset;
    ndarray->array = pointer;
    ndarray->origin = source->origin;
    return ndarray;
}

ndarray_obj_t *ndarray_copy_view(ndarray_obj_t *source) {
    // creates a one-to-one deep copy of the input ndarray or its view
    // the function should work in the general n-dimensional case
    // In order to make it dtype-agnostic, we copy the memory content
    // instead of reading out the values

    int32_t *strides = strides_from_shape(source->shape, source->dtype);

    uint8_t dtype = source->dtype;
    if(source->boolean) {
        dtype = NDARRAY_BOOL;
    }
    ndarray_obj_t *ndarray = ndarray_new_ndarray(source->ndim, source->shape, strides, dtype, NULL);
    ndarray_copy_array(source, ndarray, 0);
    return ndarray;
}

ndarray_obj_t *ndarray_copy_view_convert_type(ndarray_obj_t *source, uint8_t dtype) {
    // creates a copy, similar to ndarray_copy_view, but it also converts the dtype, if necessary
    // femm-qt (FEMM-MODIFICATIONS.md item 53): a Boolean array is stored as
    // uint8 with its boolean flag set, and NDARRAY_BOOL is never a stored
    // dtype. So dtype=bool never equalled the source's dtype, the copy went
    // element by element through ndarray_set_value('?'), which writes
    // nothing, and np.array(mask, dtype=bool) came back all False; and
    // dtype=uint8 of a Boolean array matched the storage and came back still
    // Boolean. A bool target is now a truth test of every value (numpy's
    // cast: any nonzero is True), and a numeric target of a Boolean source is
    // its 0s and 1s, numeric.
    if(dtype == NDARRAY_BOOL) {
        if(source->boolean) {
            return ndarray_copy_view(source);
        }
        #if ULAB_SUPPORTS_COMPLEX
        if(source->dtype == NDARRAY_COMPLEX) {
            mp_raise_TypeError(MP_ERROR_TEXT("cannot convert complex type"));
        }
        #endif
        ndarray_obj_t *bres = ndarray_new_dense_ndarray(source->ndim, source->shape, NDARRAY_BOOL);
        uint8_t *sarray = (uint8_t *)source->array;
        uint8_t *barray = (uint8_t *)bres->array;
        if(source->len == 0) {
            return bres;                         // the iterator is do-while: it would run once
        }
        ITERATOR_HEAD()
            *barray++ = (ndarray_get_float_value(sarray, source->dtype) != MICROPY_FLOAT_CONST(0.0)) ? 1 : 0;
        ITERATOR_TAIL(source, sarray);
        return bres;
    }
    if(dtype == source->dtype) {
        ndarray_obj_t *same = ndarray_copy_view(source);
        if(source->boolean && (dtype == NDARRAY_UINT8)) {
            same->boolean = NDARRAY_NUMERIC;     // uint8 asked for: numbers, not a mask
        }
        return same;
    }
    ndarray_obj_t *ndarray = ndarray_new_dense_ndarray(source->ndim, source->shape, dtype);
    uint8_t *sarray = (uint8_t *)source->array;
    uint8_t *array = (uint8_t *)ndarray->array;
    if(source->len == 0) {
        // femm-qt (item 53): the iterator is do-while and would convert one
        // element of an empty array, writing past the new array's end
        return ndarray;
    }

    #if ULAB_SUPPORTS_COMPLEX
    uint8_t complex_size = 2 * sizeof(mp_float_t);
    #endif

    ITERATOR_HEAD()
        mp_obj_t item;
        #if ULAB_SUPPORTS_COMPLEX
        if(source->dtype == NDARRAY_COMPLEX) {
            if(dtype != NDARRAY_COMPLEX) {
                mp_raise_TypeError(MP_ERROR_TEXT("cannot convert complex type"));
            } else {
                memcpy(array, sarray, complex_size);
            }
        } else {
        #endif
            // femm-qt (FEMM-MODIFICATIONS.md item 18): float -> complex keeps
            // the value. Upstream sent it down the integer branch below, so
            // np.array(x, dtype=complex) truncated 1.5 to 1+0j.
            if((source->dtype == NDARRAY_FLOAT) && (dtype == NDARRAY_COMPLEX)) {
                item = mp_obj_new_float(ndarray_get_float_value(sarray, source->dtype));
            } else if((source->dtype == NDARRAY_FLOAT) && (dtype != NDARRAY_FLOAT)) {
                // floats must be treated separately, because they can't directly be converted to integer types
                // femm-qt (FEMM-MODIFICATIONS.md item 15): TRUNCATE, as numpy
                // casts. Upstream rounded, so np.array(x, dtype=int16),
                // x.astype(int16) and a[1:3] = 2.7 gave 3 where numpy gives 2.
                // A float outside int32's range (or nan) is undefined
                // behaviour in C, and x86 and ARM disagree about it; numpy on
                // x86 gives INT32_MIN, so that is the answer on every
                // platform (found with the sanitizers, 4 Dec 2026).
                mp_float_t f = ndarray_get_float_value(sarray, source->dtype);
                int32_t fi = (f >= -2147483648.0 && f < 2147483648.0) ? (int32_t)f : INT32_MIN;
                item = mp_obj_new_int(fi);
            } else {
                item = mp_binary_get_val_array(source->dtype, sarray, 0);
            }
        #if ULAB_SUPPORTS_COMPLEX
            if(dtype == NDARRAY_COMPLEX) {
                ndarray_set_value(NDARRAY_FLOAT, array, 0, item);
            } else {
                ndarray_set_value(dtype, array, 0, item);
            }
        }
        #else
        ndarray_set_value(dtype, array, 0, item);
        #endif
        array += ndarray->itemsize;
    ITERATOR_TAIL(source, sarray);
    return ndarray;
}

#if NDARRAY_HAS_BYTESWAP
mp_obj_t ndarray_byteswap(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    // changes the endiannes of an array
    // if the dtype of the input uint8/int8/bool, simply return a copy or view
    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
        { MP_QSTR_inplace, MP_ARG_KW_ONLY | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_FALSE } },
    };

    mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all(n_args, pos_args, kw_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);

    ndarray_obj_t *self = MP_OBJ_TO_PTR(args[0].u_obj);
    ndarray_obj_t *ndarray = NULL;
    if(args[1].u_obj == mp_const_false) {
        ndarray = ndarray_copy_view(self);
    } else {
        ndarray = ndarray_new_view(self, self->ndim, self->shape, self->strides, 0);
    }
    if((self->dtype == NDARRAY_BOOL) || (self->dtype == NDARRAY_UINT8) || (self->dtype == NDARRAY_INT8)) {
        return MP_OBJ_FROM_PTR(ndarray);
    } else {
        uint8_t *array = (uint8_t *)ndarray->array;
        ITERATOR_HEAD();
            if(self->dtype == NDARRAY_FLOAT) {
                #if MICROPY_FLOAT_IMPL == MICROPY_FLOAT_IMPL_FLOAT
                SWAP(uint8_t, array[0], array[3]);
                SWAP(uint8_t, array[1], array[2]);
                #else
                SWAP(uint8_t, array[0], array[7]);
                SWAP(uint8_t, array[1], array[6]);
                SWAP(uint8_t, array[2], array[5]);
                SWAP(uint8_t, array[3], array[4]);
                #endif
            } else {
                SWAP(uint8_t, array[0], array[1]);
            }
        ITERATOR_TAIL(ndarray, array);
    }
    return MP_OBJ_FROM_PTR(ndarray);
}

MP_DEFINE_CONST_FUN_OBJ_KW(ndarray_byteswap_obj, 1, ndarray_byteswap);
#endif

#if NDARRAY_HAS_COPY
mp_obj_t ndarray_copy(mp_obj_t self_in) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    return MP_OBJ_FROM_PTR(ndarray_copy_view(self));
}

MP_DEFINE_CONST_FUN_OBJ_1(ndarray_copy_obj, ndarray_copy);
#endif

ndarray_obj_t *ndarray_new_linear_array(size_t len, uint8_t dtype) {
    // femm-qt (FEMM-MODIFICATIONS.md item 37): an empty linear array has one
    // dimension, of length 0 -- numpy's shape (0,), ndim 1. Upstream gave it
    // NO dimensions (and an uninitialised shape), the same as the scalar left
    // by indexing every dimension away, so code indexing shape[MAX - ndim + i]
    // read past the shape array: np.zeros(0)[::-1] was an access violation,
    // and E1.ndim was 0.
    size_t *shape = m_new0(size_t, ULAB_MAX_DIMS);
    shape[ULAB_MAX_DIMS-1] = len;
    return ndarray_new_dense_ndarray(1, shape, dtype);
}

ndarray_obj_t *ndarray_from_iterable(mp_obj_t obj, uint8_t dtype) {
    // returns an ndarray from an iterable micropython object
    // if the input is an ndarray, returns the input...
    if(mp_obj_is_type(obj, &ulab_ndarray_type)) {
        return MP_OBJ_TO_PTR(obj);
    }
    // ... otherwise, takes the values from the iterable, and creates the corresponding ndarray

    // First, we have to figure out, whether the elements of the iterable are iterables themself
    uint8_t ndim = 0;
    size_t shape[ULAB_MAX_DIMS];
    mp_obj_iter_buf_t iter_buf[ULAB_MAX_DIMS];
    mp_obj_t iterable[ULAB_MAX_DIMS];
    // inspect only the very first element in each dimension; this is fast,
    // but not completely safe, e.g., length compatibility is not checked
    mp_obj_t item = obj;

    while(1) {
        if(mp_obj_len_maybe(item) == MP_OBJ_NULL) {
            break;
        }
        if(ndim == ULAB_MAX_DIMS) {
            mp_raise_ValueError(MP_ERROR_TEXT("too many dimensions"));
        }
        shape[ndim] = MP_OBJ_SMALL_INT_VALUE(mp_obj_len_maybe(item));
        if(shape[ndim] == 0) {
            ndim++;
            break;
        }
        iterable[ndim] = mp_getiter(item, &iter_buf[ndim]);
        item = mp_iternext(iterable[ndim]);
        ndim++;
    }
    for(uint8_t i = 0; i < ndim; i++) {
        // align all values to the right
        shape[ULAB_MAX_DIMS - i - 1] = shape[ndim - 1 - i];
    }

    ndarray_obj_t *ndarray = ndarray_new_dense_ndarray(ndim, shape, dtype);
    item = obj;
    for(uint8_t i = 0; i < ndim - 1; i++) {
        // if ndim > 1, descend into the hierarchy
        iterable[ULAB_MAX_DIMS - ndim + i] = mp_getiter(item, &iter_buf[ULAB_MAX_DIMS - ndim + i]);
        item = mp_iternext(iterable[ULAB_MAX_DIMS - ndim + i]);
    }

    size_t idx = 0;
    // TODO: this could surely be done in a more elegant way...
    #if ULAB_MAX_DIMS > 3
    do {
    #endif
        #if ULAB_MAX_DIMS > 2
        do {
        #endif
            #if ULAB_MAX_DIMS > 1
            do {
            #endif
                iterable[ULAB_MAX_DIMS - 1] = mp_getiter(item, &iter_buf[ULAB_MAX_DIMS - 1]);
                ndarray_assign_elements(ndarray, iterable[ULAB_MAX_DIMS - 1], ndarray->dtype, &idx);
            #if ULAB_MAX_DIMS > 1
                item = ndim > 1 ? mp_iternext(iterable[ULAB_MAX_DIMS - 2]) : MP_OBJ_STOP_ITERATION;
            } while(item != MP_OBJ_STOP_ITERATION);
            #endif
        #if ULAB_MAX_DIMS > 2
            item = ndim > 2 ? mp_iternext(iterable[ULAB_MAX_DIMS - 3]) : MP_OBJ_STOP_ITERATION;
            if(item != MP_OBJ_STOP_ITERATION) {
                iterable[ULAB_MAX_DIMS - 2] = mp_getiter(item, &iter_buf[ULAB_MAX_DIMS - 2]);
                item = mp_iternext(iterable[ULAB_MAX_DIMS - 2]);
            } else {
                iterable[ULAB_MAX_DIMS - 2] = MP_OBJ_STOP_ITERATION;
            }
        } while(iterable[ULAB_MAX_DIMS - 2] != MP_OBJ_STOP_ITERATION);
        #endif
    #if ULAB_MAX_DIMS > 3
        item = ndim > 3 ? mp_iternext(iterable[ULAB_MAX_DIMS - 4]) : MP_OBJ_STOP_ITERATION;
        if(item != MP_OBJ_STOP_ITERATION) {
            iterable[ULAB_MAX_DIMS - 3] = mp_getiter(item, &iter_buf[ULAB_MAX_DIMS - 3]);
            item = mp_iternext(iterable[ULAB_MAX_DIMS - 3]);
        } else {
            iterable[ULAB_MAX_DIMS - 3] = MP_OBJ_STOP_ITERATION;
        }
    } while(iterable[ULAB_MAX_DIMS - 3] != MP_OBJ_STOP_ITERATION);
    #endif

    return ndarray;
}

static uint8_t ndarray_init_helper(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_, MP_ARG_REQUIRED | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_NONE } },
        { MP_QSTR_dtype, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_INT(NDARRAY_FLOAT) } },
    };

    mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all(n_args, pos_args, kw_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);

    uint8_t _dtype;
    #if ULAB_HAS_DTYPE_OBJECT
    if(mp_obj_is_type(args[1].u_obj, &ulab_dtype_type)) {
        dtype_obj_t *dtype = MP_OBJ_TO_PTR(args[1].u_obj);
        _dtype = dtype->dtype;
    } else { // this must be an integer defined as a class constant (ulab.numpy.uint8 etc.)
        _dtype = mp_obj_get_int(args[1].u_obj);
    }
    #else
    _dtype = mp_obj_get_int(args[1].u_obj);
    #endif
    return _dtype;
}

static mp_obj_t ndarray_make_new_core(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args, mp_map_t *kw_args) {
    uint8_t dtype = ndarray_init_helper(n_args, args, kw_args);

    if(mp_obj_is_type(args[0], &ulab_ndarray_type)) {
        ndarray_obj_t *source = MP_OBJ_TO_PTR(args[0]);
        return MP_OBJ_FROM_PTR(ndarray_copy_view_convert_type(source, dtype));
    } else {
        // assume that the input is an iterable
        return MP_OBJ_FROM_PTR(ndarray_from_iterable(args[0], dtype));
    }
}

mp_obj_t ndarray_array_constructor(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    // array constructor for ndarray, equivalent to numpy.array(...)
    return ndarray_make_new_core(&ulab_ndarray_type, n_args, kw_args->used, pos_args, kw_args);
}
MP_DEFINE_CONST_FUN_OBJ_KW(ndarray_array_constructor_obj, 1, ndarray_array_constructor);

mp_obj_t ndarray_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    (void) type;
    mp_arg_check_num(n_args, n_kw, 1, 2, true);
    mp_map_t kw_args;
    mp_map_init_fixed_table(&kw_args, n_kw, args + n_args);
    return ndarray_make_new_core(type, n_args, n_kw, args, &kw_args);
}

// broadcasting is used at a number of places, always include
bool ndarray_can_broadcast(ndarray_obj_t *lhs, ndarray_obj_t *rhs, uint8_t *ndim, size_t *shape, int32_t *lstrides, int32_t *rstrides) {
    // Returns true or false, depending on, whether the two arrays can be broadcast together
    // with numpy's broadcasting rules. These are as follows:
    //
    // 1. the two shapes are either equal
    // 2. one of the shapes is 1

    lstrides[ULAB_MAX_DIMS - 1] = lhs->strides[ULAB_MAX_DIMS - 1];
    rstrides[ULAB_MAX_DIMS - 1] = rhs->strides[ULAB_MAX_DIMS - 1];
    for(uint8_t i=ULAB_MAX_DIMS; i > 0; i--) {
        if((lhs->shape[i-1] == rhs->shape[i-1]) || (lhs->shape[i-1] == 0) || (lhs->shape[i-1] == 1) ||
        (rhs->shape[i-1] == 0) || (rhs->shape[i-1] == 1)) {
            shape[i-1] = MAX(lhs->shape[i-1], rhs->shape[i-1]);
            if(shape[i-1] > 0) (*ndim)++;
            if(lhs->shape[i-1] < 2) {
                lstrides[i-1] = 0;
            } else {
                lstrides[i-1] = lhs->strides[i-1];
            }
            if(rhs->shape[i-1] < 2) {
                rstrides[i-1] = 0;
            } else {
                rstrides[i-1] = rhs->strides[i-1];
            }
        } else {
            return false;
        }
    }
    return true;
}

#if NDARRAY_HAS_INPLACE_OPS
bool ndarray_can_broadcast_inplace(ndarray_obj_t *lhs, ndarray_obj_t *rhs, int32_t *rstrides) {
    // returns true or false, depending on, whether the two arrays can be broadcast together inplace
    // this means that the right hand side always must be "smaller" than the left hand side, i.e.
    // the broadcasting rules are as follows:
    //
    // 1. the two shapes are either equal
    // 2. the shapes on the right hand side is 1

    rstrides[ULAB_MAX_DIMS - 1] = rhs->strides[ULAB_MAX_DIMS - 1];
    for(uint8_t i=ULAB_MAX_DIMS; i > 0; i--) {
        if((lhs->shape[i-1] == rhs->shape[i-1]) || (rhs->shape[i-1] == 0) || (rhs->shape[i-1] == 1)) {
            if(rhs->shape[i-1] < 2) {
                rstrides[i-1] = 0;
            } else {
                rstrides[i-1] = rhs->strides[i-1];
            }
        } else {
            return false;
        }
    }
    return true;
}
#endif

#if NDARRAY_IS_SLICEABLE
static size_t slice_length(mp_bound_slice_t slice) {
    ssize_t len, correction = 1;
    if(slice.step > 0) correction = -1;
    len = (ssize_t)(slice.stop - slice.start + (slice.step + correction)) / slice.step;
    if(len < 0) return 0;
    return (size_t)len;
}

static mp_bound_slice_t generate_slice(mp_int_t n, mp_obj_t index) {
    mp_bound_slice_t slice;
    if(mp_obj_is_type(index, &mp_type_slice)) {
        mp_obj_slice_indices(index, n, &slice);
    } else if(mp_obj_is_int(index)) {
        mp_int_t _index = mp_obj_get_int(index);
        if(_index < 0) {
            _index += n;
        }
        if((_index >= n) || (_index < 0)) {
            mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("index is out of bounds"));
        }
        slice.start = _index;
        slice.stop = _index + 1;
        slice.step = 1;
    } else {
        mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("indices must be integers, slices, or Boolean lists"));
    }
    return slice;
}

static ndarray_obj_t *ndarray_view_from_slices(ndarray_obj_t *ndarray, mp_obj_tuple_t *tuple) {
    size_t *shape = m_new0(size_t, ULAB_MAX_DIMS);
    int32_t *strides = m_new0(int32_t, ULAB_MAX_DIMS);

    uint8_t ndim = ndarray->ndim;

    for(uint8_t i=0; i < ndim; i++) {
        // copy from the end
        shape[ULAB_MAX_DIMS - 1 - i] = ndarray->shape[ULAB_MAX_DIMS  - 1 - i];
        strides[ULAB_MAX_DIMS - 1 - i] = ndarray->strides[ULAB_MAX_DIMS  - 1 - i];
    }
    int32_t offset = 0;
    for(uint8_t i=0; i  < tuple->len; i++) {
        if(mp_obj_is_int(tuple->items[i])) {
            // if item is an int, the dimension will first be reduced ...
            ndim--;
            int32_t k = mp_obj_get_int(tuple->items[i]);
            if(k < 0) {
                k += ndarray->shape[ULAB_MAX_DIMS - ndarray->ndim + i];
            }
            if((k >= (int32_t)ndarray->shape[ULAB_MAX_DIMS - ndarray->ndim + i]) || (k < 0)) {
                mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("index is out of bounds"));
            }
            offset += ndarray->strides[ULAB_MAX_DIMS - ndarray->ndim + i] * k;
            // ... and then we have to shift the shapes to the right
            for(uint8_t j=0; j < i; j++) {
                shape[ULAB_MAX_DIMS - ndarray->ndim + i - j] = shape[ULAB_MAX_DIMS - ndarray->ndim + i - j - 1];
                strides[ULAB_MAX_DIMS - ndarray->ndim + i - j] = strides[ULAB_MAX_DIMS - ndarray->ndim + i - j - 1];
            }
        } else {
            mp_bound_slice_t slice = generate_slice(shape[ULAB_MAX_DIMS - ndarray->ndim + i], tuple->items[i]);
            shape[ULAB_MAX_DIMS - ndarray->ndim + i] = slice_length(slice);
            offset += ndarray->strides[ULAB_MAX_DIMS - ndarray->ndim + i] * (int32_t)slice.start;
            strides[ULAB_MAX_DIMS - ndarray->ndim + i] = (int32_t)slice.step * ndarray->strides[ULAB_MAX_DIMS - ndarray->ndim + i];
        }
    }
    return ndarray_new_view(ndarray, ndim, shape, strides, offset);
}

void ndarray_assign_view(ndarray_obj_t *view, ndarray_obj_t *values) {
    if(values->len == 0) {
        return;
    }
    uint8_t ndim = 0;
    size_t *shape = m_new0(size_t, ULAB_MAX_DIMS);
    int32_t *lstrides = m_new0(int32_t, ULAB_MAX_DIMS);
    int32_t *rstrides = m_new0(int32_t, ULAB_MAX_DIMS);
    if(!ndarray_can_broadcast(view, values, &ndim, shape, lstrides, rstrides)) {
        mp_raise_ValueError(MP_ERROR_TEXT("operands could not be broadcast together"));
    } else {

        ndarray_obj_t *ndarray = ndarray_copy_view_convert_type(values, view->dtype);
        // re-calculate rstrides, since the copy operation might have changed the directions of the strides
        ndarray_can_broadcast(view, ndarray, &ndim, shape, lstrides, rstrides);
        uint8_t *rarray = (uint8_t *)ndarray->array;


        uint8_t *larray = (uint8_t *)view->array;

        #if ULAB_MAX_DIMS > 3
        size_t i = 0;
        do {
        #endif
            #if ULAB_MAX_DIMS > 2
            size_t j = 0;
            do {
            #endif
                #if ULAB_MAX_DIMS > 1
                size_t k = 0;
                do {
                #endif
                    size_t l = 0;
                    do {
                        memcpy(larray, rarray, view->itemsize);
                        larray += lstrides[ULAB_MAX_DIMS - 1];
                        rarray += rstrides[ULAB_MAX_DIMS - 1];
                        l++;
                    } while(l <  view->shape[ULAB_MAX_DIMS - 1]);
                #if ULAB_MAX_DIMS > 1
                    larray -= lstrides[ULAB_MAX_DIMS - 1] * view->shape[ULAB_MAX_DIMS-1];
                    larray += lstrides[ULAB_MAX_DIMS - 2];
                    rarray -= rstrides[ULAB_MAX_DIMS - 1] * view->shape[ULAB_MAX_DIMS-1];
                    rarray += rstrides[ULAB_MAX_DIMS - 2];
                    k++;
                } while(k <  view->shape[ULAB_MAX_DIMS - 2]);
                #endif
            #if ULAB_MAX_DIMS > 2
                larray -= lstrides[ULAB_MAX_DIMS - 2] * view->shape[ULAB_MAX_DIMS-2];
                larray += lstrides[ULAB_MAX_DIMS - 3];
                rarray -= rstrides[ULAB_MAX_DIMS - 2] * view->shape[ULAB_MAX_DIMS-2];
                rarray += rstrides[ULAB_MAX_DIMS - 3];
                j++;
            } while(j <  view->shape[ULAB_MAX_DIMS - 3]);
            #endif
        #if ULAB_MAX_DIMS > 3
            larray -= lstrides[ULAB_MAX_DIMS - 3] * view->shape[ULAB_MAX_DIMS-3];
            larray += lstrides[ULAB_MAX_DIMS - 4];
            rarray -= rstrides[ULAB_MAX_DIMS - 3] * view->shape[ULAB_MAX_DIMS-3];
            rarray += rstrides[ULAB_MAX_DIMS - 4];
            i++;
        } while(i <  view->shape[ULAB_MAX_DIMS - 4]);
        #endif
    }

    m_del(size_t, shape, ULAB_MAX_DIMS);
    m_del(int32_t, lstrides, ULAB_MAX_DIMS);
    m_del(int32_t, rstrides, ULAB_MAX_DIMS);

    return;
}

static mp_obj_t ndarray_from_boolean_index(ndarray_obj_t *ndarray, ndarray_obj_t *index) {
    // returns a 1D array, indexed by a Boolean array
    if(ndarray->len != index->len) {
        // femm-qt: IndexError, as numpy raises (upstream: ValueError)
        mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("boolean index did not match indexed array along axis 0"));
    }
    uint8_t *iarray = (uint8_t *)index->array;
    // first we have to find out how many trues there are
    size_t count = 0;
    for(size_t i=0; i < index->len; i++) {
        count += *iarray;
        iarray += index->strides[ULAB_MAX_DIMS - 1];
    }
    ndarray_obj_t *results = ndarray_new_linear_array(count, ndarray->dtype);
    uint8_t *rarray = (uint8_t *)results->array;
    uint8_t *array = (uint8_t *)ndarray->array;
    // re-wind the index array
    iarray = index->array;
    for(size_t i=0; i < index->len; i++) {
        if(*iarray) {
            memcpy(rarray, array, results->itemsize);
            rarray += results->itemsize;
            count++;
        }
        array += ndarray->strides[ULAB_MAX_DIMS - 1];
        iarray += index->strides[ULAB_MAX_DIMS - 1];
    }
    return MP_OBJ_FROM_PTR(results);
}

static mp_obj_t ndarray_assign_from_boolean_index(ndarray_obj_t *ndarray, ndarray_obj_t *index, ndarray_obj_t *values) {
    // assigns values to a Boolean-indexed array
    // femm-qt: upstream did not compare the lengths, and the loops below walk
    // the mask for the length of the ARRAY: a shorter mask was read past its
    // end, and a longer one partly ignored
    if(ndarray->len != index->len) {
        mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("boolean index did not match indexed array along axis 0"));
    }
    // first we have to find out how many trues there are
    uint8_t *iarray = (uint8_t *)index->array;
    size_t istride = index->strides[ULAB_MAX_DIMS - 1];
    size_t count = 0;
    for(size_t i=0; i < index->len; i++) {
        count += *iarray;
        iarray += istride;
    }
    // re-wind the index array
    iarray = index->array;
    uint8_t *varray = (uint8_t *)values->array;
    size_t vstride;

    if(count == values->len) {
        // there are as many values as true indices
        vstride = values->strides[ULAB_MAX_DIMS - 1];
    } else if(values->len == 1) {
        // there is a single value
        vstride = 0;
    } else {
        // femm-qt: upstream took the first value for every true index whatever
        // the number of values, so a[mask] = [1, 2] with three trues set all
        // three to 1. numpy refuses it; so does this now.
        mp_raise_ValueError(MP_ERROR_TEXT("shape mismatch: value array could not be broadcast to indexing result"));
    }

    #if ULAB_SUPPORTS_COMPLEX
    if(values->dtype == NDARRAY_COMPLEX) {
        if(ndarray->dtype != NDARRAY_COMPLEX) {
            mp_raise_TypeError(MP_ERROR_TEXT("cannot convert complex to dtype"));
        } else {
            uint8_t *array = (uint8_t *)ndarray->array;
            for(size_t i = 0; i < ndarray->len; i++) {
                if(*iarray) {
                    memcpy(array, varray, ndarray->itemsize);
                    varray += vstride;
                }
                array += ndarray->strides[ULAB_MAX_DIMS - 1];
                iarray += istride;
            } while(0);
            return MP_OBJ_FROM_PTR(ndarray);
        }
    }
    #endif

    int32_t lstrides = ndarray->strides[ULAB_MAX_DIMS - 1] / ndarray->itemsize;

    if(ndarray->dtype == NDARRAY_UINT8) {
        if(values->dtype == NDARRAY_UINT8) {
            BOOLEAN_ASSIGNMENT_LOOP(uint8_t, uint8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT8) {
            BOOLEAN_ASSIGNMENT_LOOP(uint8_t, int8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_UINT16) {
            BOOLEAN_ASSIGNMENT_LOOP(uint8_t, uint16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT16) {
            BOOLEAN_ASSIGNMENT_LOOP(uint8_t, int16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT32) {
            BOOLEAN_ASSIGNMENT_LOOP(uint8_t, int32_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_FLOAT) {
            BOOLEAN_ASSIGNMENT_LOOP(uint8_t, mp_float_t, ndarray, lstrides, iarray, istride, varray, vstride);
        }
    } else if(ndarray->dtype == NDARRAY_INT8) {
        if(values->dtype == NDARRAY_UINT8) {
            BOOLEAN_ASSIGNMENT_LOOP(int8_t, uint8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT8) {
            BOOLEAN_ASSIGNMENT_LOOP(int8_t, int8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_UINT16) {
            BOOLEAN_ASSIGNMENT_LOOP(int8_t, uint16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT16) {
            BOOLEAN_ASSIGNMENT_LOOP(int8_t, int16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT32) {
            BOOLEAN_ASSIGNMENT_LOOP(int8_t, int32_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_FLOAT) {
            BOOLEAN_ASSIGNMENT_LOOP(int8_t, mp_float_t, ndarray, lstrides, iarray, istride, varray, vstride);
        }
    } else if(ndarray->dtype == NDARRAY_UINT16) {
        if(values->dtype == NDARRAY_UINT8) {
            BOOLEAN_ASSIGNMENT_LOOP(uint16_t, uint8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT8) {
            BOOLEAN_ASSIGNMENT_LOOP(uint16_t, int8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_UINT16) {
            BOOLEAN_ASSIGNMENT_LOOP(uint16_t, uint16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT16) {
            BOOLEAN_ASSIGNMENT_LOOP(uint16_t, int16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT32) {
            BOOLEAN_ASSIGNMENT_LOOP(uint16_t, int32_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_FLOAT) {
            BOOLEAN_ASSIGNMENT_LOOP(uint16_t, mp_float_t, ndarray, lstrides, iarray, istride, varray, vstride);
        }
    } else if(ndarray->dtype == NDARRAY_INT16) {
        if(values->dtype == NDARRAY_UINT8) {
            BOOLEAN_ASSIGNMENT_LOOP(int16_t, uint8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT8) {
            BOOLEAN_ASSIGNMENT_LOOP(int16_t, int8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_UINT16) {
            BOOLEAN_ASSIGNMENT_LOOP(int16_t, uint16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT16) {
            BOOLEAN_ASSIGNMENT_LOOP(int16_t, int16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT32) {
            BOOLEAN_ASSIGNMENT_LOOP(int16_t, int32_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_FLOAT) {
            BOOLEAN_ASSIGNMENT_LOOP(int16_t, mp_float_t, ndarray, lstrides, iarray, istride, varray, vstride);
        }
    } else if(ndarray->dtype == NDARRAY_INT32) {
        if(values->dtype == NDARRAY_UINT8) {
            BOOLEAN_ASSIGNMENT_LOOP(int32_t, uint8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT8) {
            BOOLEAN_ASSIGNMENT_LOOP(int32_t, int8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_UINT16) {
            BOOLEAN_ASSIGNMENT_LOOP(int32_t, uint16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT16) {
            BOOLEAN_ASSIGNMENT_LOOP(int32_t, int16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT32) {
            BOOLEAN_ASSIGNMENT_LOOP(int32_t, int32_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_FLOAT) {
            BOOLEAN_ASSIGNMENT_LOOP(int32_t, mp_float_t, ndarray, lstrides, iarray, istride, varray, vstride);
        }
    } else {
        #if ULAB_SUPPORTS_COMPLEX
        if(ndarray->dtype == NDARRAY_COMPLEX) {
            lstrides *= 2;
        }
        #endif
        if(values->dtype == NDARRAY_UINT8) {
            BOOLEAN_ASSIGNMENT_LOOP(mp_float_t, uint8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT8) {
            BOOLEAN_ASSIGNMENT_LOOP(mp_float_t, int8_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_UINT16) {
            BOOLEAN_ASSIGNMENT_LOOP(mp_float_t, uint16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT16) {
            BOOLEAN_ASSIGNMENT_LOOP(mp_float_t, int16_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_INT32) {
            BOOLEAN_ASSIGNMENT_LOOP(mp_float_t, int32_t, ndarray, lstrides, iarray, istride, varray, vstride);
        } else if(values->dtype == NDARRAY_FLOAT) {
            BOOLEAN_ASSIGNMENT_LOOP(mp_float_t, mp_float_t, ndarray, lstrides, iarray, istride, varray, vstride);
        }
    }
    return MP_OBJ_FROM_PTR(ndarray);
}

// ---------------------------------------------------------------------------
// femm-qt addition (FEMM-MODIFICATIONS.md, item 12): the indexing numpy has and
// upstream ulab does not. Upstream takes an int, a slice, a tuple of those, or a
// 1-D Boolean array on a 1-D array; everything else raised. Added:
//
//   a[[2, 0, 2]], a[np.array([...], dtype=int)]   integer arrays and lists, on
//                                                  the first axis, negative
//                                                  indices counting from the end
//   a2d[mask1d]                                   a Boolean mask picking rows
//   a2d[mask2d]                                   a Boolean mask of a's own
//                                                  shape, picking elements (1-D)
//   a[[True, False, ...]]                         a list of bools is a mask
//   a[:, None], a[None, :], a[None]               None (numpy.newaxis) adds a
//                                                  length-1 axis: a view
//
// and assignment through all of them. Reading returns a copy, as numpy's
// advanced indexing does; None returns a view, as numpy's basic indexing does.
// Values assigned follow numpy: broadcast against the indexed result or raise,
// a float into an integer array truncates, anything into a Boolean array is
// "nonzero", complex into a real array is refused.
//
// The 1-D Boolean mask on a 1-D array keeps upstream's own code
// (ndarray_from_boolean_index), apart from one check added there below.

static mp_int_t femm_read_index(uint8_t dtype, uint8_t *p) {
    switch(dtype) {
        case NDARRAY_UINT8: { uint8_t v; memcpy(&v, p, 1); return v; }
        case NDARRAY_INT8: { int8_t v; memcpy(&v, p, 1); return v; }
        case NDARRAY_UINT16: { uint16_t v; memcpy(&v, p, 2); return v; }
        case NDARRAY_INT16: { int16_t v; memcpy(&v, p, 2); return v; }
        case NDARRAY_INT32: { int32_t v; memcpy(&v, p, 4); return v; }
        default:
            mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("arrays used as indices must be of integer (or boolean) type"));
    }
    return 0;
}

// The values of an assignment, as a dense array of the target's dtype, converted
// the way numpy converts them (see above).
static ndarray_obj_t *femm_values_for(ndarray_obj_t *target, ndarray_obj_t *values) {
    bool to_int = (target->dtype != NDARRAY_FLOAT)
    #if ULAB_SUPPORTS_COMPLEX
        && (target->dtype != NDARRAY_COMPLEX)
    #endif
        ;
    if(!target->boolean && !(to_int && (values->dtype == NDARRAY_FLOAT))) {
        // ulab's own conversion; it refuses complex into a real dtype
        return ndarray_copy_view_convert_type(values, target->dtype);
    }
    #if ULAB_SUPPORTS_COMPLEX
    if(values->dtype == NDARRAY_COMPLEX) {
        mp_raise_TypeError(MP_ERROR_TEXT("cannot convert complex type"));
    }
    #endif
    ndarray_obj_t *v = ndarray_copy_view(values);   // dense, same dtype
    ndarray_obj_t *out = ndarray_new_dense_ndarray(v->ndim, v->shape, target->boolean ? NDARRAY_BOOL : target->dtype);
    uint8_t *vp = (uint8_t *)v->array;
    for(size_t i = 0; i < v->len; i++) {
        mp_float_t f = ndarray_get_float_value(vp, v->dtype);
        if(target->boolean) {
            ((uint8_t *)out->array)[i] = (f != MICROPY_FLOAT_CONST(0.0)) ? 1 : 0;
        } else {
            ndarray_set_value(target->dtype, out->array, i, mp_obj_new_int((mp_int_t)f));
        }
        vp += v->itemsize;
    }
    return out;
}

// Gather (values == NULL) or scatter `count` items of `ndarray`. Item k starts at
// byte offset offsets[k] and is `row_items` elements `row_stride` bytes apart.
// The indexed result has res_ndim dimensions: (count,), or (count, row_items).
static mp_obj_t femm_gather_scatter(ndarray_obj_t *ndarray, int32_t *offsets, size_t count,
                                    size_t row_items, int32_t row_stride, uint8_t res_ndim,
                                    ndarray_obj_t *values) {
    uint8_t *array = (uint8_t *)ndarray->array;
    size_t itemsize = ndarray->itemsize;
    if(values == NULL) {
        size_t *shape = m_new0(size_t, ULAB_MAX_DIMS);
        shape[ULAB_MAX_DIMS - 1] = (res_ndim == 1) ? count : row_items;
        if(res_ndim == 2) {
            shape[ULAB_MAX_DIMS - 2] = count;
        }
        ndarray_obj_t *results = ndarray_new_dense_ndarray(res_ndim, shape, ndarray->boolean ? NDARRAY_BOOL : ndarray->dtype);
        m_del(size_t, shape, ULAB_MAX_DIMS);
        uint8_t *r = (uint8_t *)results->array;
        for(size_t k = 0; k < count; k++) {
            for(size_t j = 0; j < row_items; j++) {
                memcpy(r, array + offsets[k] + (int32_t)j * row_stride, itemsize);
                r += itemsize;
            }
        }
        return MP_OBJ_FROM_PTR(results);
    }
    // assignment: broadcast the values against the indexed result's shape
    ndarray_obj_t *v = femm_values_for(ndarray, values);
    size_t rlast = (res_ndim == 1) ? count : row_items;
    size_t vlast = (v->ndim > 0) ? v->shape[ULAB_MAX_DIMS - 1] : 1;
    size_t vfirst = (v->ndim > 1) ? v->shape[ULAB_MAX_DIMS - 2] : 1;
    bool ok = v->ndim <= res_ndim;
    int32_t s_last = 0, s_first = 0;
    if(vlast == rlast) {
        s_last = (v->ndim > 0) ? v->strides[ULAB_MAX_DIMS - 1] : 0;
    } else if(vlast != 1) {
        ok = false;
    }
    if(res_ndim == 2) {
        if(vfirst == count) {
            s_first = (v->ndim > 1) ? v->strides[ULAB_MAX_DIMS - 2] : 0;
        } else if(vfirst != 1) {
            ok = false;
        }
    }
    if(!ok) {
        mp_raise_ValueError(MP_ERROR_TEXT("shape mismatch: value array could not be broadcast to indexing result"));
    }
    // (count,): the values' last axis runs along the items; (count, n): along a row
    int32_t s_item = (res_ndim == 1) ? s_last : s_first;
    int32_t s_elem = (res_ndim == 1) ? 0 : s_last;
    uint8_t *vbase = (uint8_t *)v->array;
    for(size_t k = 0; k < count; k++) {
        for(size_t j = 0; j < row_items; j++) {
            memcpy(array + offsets[k] + (int32_t)j * row_stride,
                   vbase + (int32_t)k * s_item + (int32_t)j * s_elem, itemsize);
        }
    }
    return mp_const_none;
}

// a list used as an index: all bools is a mask, all integers an index array
static ndarray_obj_t *femm_index_from_list(mp_obj_t list) {
    size_t n;
    mp_obj_t *items;
    mp_obj_list_get(list, &n, &items);
    bool all_bool = n > 0;
    for(size_t i = 0; i < n; i++) {
        if(!mp_obj_is_bool(items[i])) {
            all_bool = false;
            if(!mp_obj_is_int(items[i])) {
                mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("only integers, slices, None, and integer or boolean arrays are valid indices"));
            }
        }
    }
    ndarray_obj_t *index = ndarray_new_linear_array(n, all_bool ? NDARRAY_BOOL : NDARRAY_INT32);
    for(size_t i = 0; i < n; i++) {
        if(all_bool) {
            ((uint8_t *)index->array)[i] = (items[i] == mp_const_true) ? 1 : 0;
        } else {
            mp_int_t k = mp_obj_get_int(items[i]);   // a bool among integers counts as 0/1, as in numpy
            if((k < (mp_int_t)INT32_MIN) || (k > (mp_int_t)INT32_MAX)) {
                mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("index is out of bounds"));
            }
            ((int32_t *)index->array)[i] = (int32_t)k;
        }
    }
    return index;
}

// an index array other than a 1-D mask on a 1-D array
static mp_obj_t femm_array_index(ndarray_obj_t *ndarray, ndarray_obj_t *nindex, ndarray_obj_t *values) {
    uint8_t nd = ndarray->ndim;
    size_t n0 = ndarray->shape[ULAB_MAX_DIMS - nd];
    int32_t s0 = ndarray->strides[ULAB_MAX_DIMS - nd];
    size_t row_items = (nd == 2) ? ndarray->shape[ULAB_MAX_DIMS - 1] : 1;
    int32_t row_stride = (nd == 2) ? ndarray->strides[ULAB_MAX_DIMS - 1] : 0;
    int32_t *offsets;
    size_t count = 0;

    // an EMPTY index is an empty integer index whatever its dtype, as numpy
    // treats it: a[np.zeros(0) > 1] is a[[]]
    if(nindex->boolean && (nindex->len == 0)) {
        offsets = m_new(int32_t, 1);
        mp_obj_t r = femm_gather_scatter(ndarray, offsets, 0, row_items, row_stride, nd, values);
        m_del(int32_t, offsets, 1);
        return r;
    }

    if(nindex->boolean) {
        if((nd == 2) && (nindex->ndim == 2)) {
            // a mask of the array's own shape: the elements, in order, as a 1-D array
            if((nindex->shape[ULAB_MAX_DIMS - 2] != ndarray->shape[ULAB_MAX_DIMS - 2]) ||
               (nindex->shape[ULAB_MAX_DIMS - 1] != ndarray->shape[ULAB_MAX_DIMS - 1])) {
                mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("boolean index did not match indexed array"));
            }
            size_t n1 = ndarray->shape[ULAB_MAX_DIMS - 1];
            int32_t s1 = ndarray->strides[ULAB_MAX_DIMS - 1];
            int32_t m0 = nindex->strides[ULAB_MAX_DIMS - 2], m1 = nindex->strides[ULAB_MAX_DIMS - 1];
            uint8_t *mask = (uint8_t *)nindex->array;
            for(size_t i = 0; i < n0; i++) {
                for(size_t j = 0; j < n1; j++) {
                    count += mask[(int32_t)i * m0 + (int32_t)j * m1] ? 1 : 0;
                }
            }
            offsets = m_new(int32_t, MAX(1, count));
            size_t c = 0;
            for(size_t i = 0; i < n0; i++) {
                for(size_t j = 0; j < n1; j++) {
                    if(mask[(int32_t)i * m0 + (int32_t)j * m1]) {
                        offsets[c++] = (int32_t)i * s0 + (int32_t)j * s1;
                    }
                }
            }
            mp_obj_t r = femm_gather_scatter(ndarray, offsets, count, 1, 0, 1, values);
            m_del(int32_t, offsets, MAX(1, count));
            return r;
        }
        if((nindex->ndim != 1) || (nindex->len != n0)) {
            mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("boolean index did not match indexed array along axis 0"));
        }
        uint8_t *mask = (uint8_t *)nindex->array;
        int32_t ms = nindex->strides[ULAB_MAX_DIMS - 1];
        for(size_t i = 0; i < n0; i++) {
            count += mask[(int32_t)i * ms] ? 1 : 0;
        }
        offsets = m_new(int32_t, MAX(1, count));
        size_t c = 0;
        for(size_t i = 0; i < n0; i++) {
            if(mask[(int32_t)i * ms]) {
                offsets[c++] = (int32_t)i * s0;
            }
        }
    } else {
        // (an empty index array, a[[]], has no dimensions in ulab: count 0)
        if(nindex->ndim > 1) {
            mp_raise_NotImplementedError(MP_ERROR_TEXT("integer index arrays must be one-dimensional"));
        }
        count = nindex->len;
        offsets = m_new(int32_t, MAX(1, count));
        uint8_t *ip = (uint8_t *)nindex->array;
        int32_t is = nindex->strides[ULAB_MAX_DIMS - 1];
        for(size_t i = 0; i < count; i++) {
            mp_int_t k = femm_read_index(nindex->dtype, ip + (int32_t)i * is);
            mp_int_t kk = (k < 0) ? k + (mp_int_t)n0 : k;
            if((kk < 0) || (kk >= (mp_int_t)n0)) {
                mp_raise_msg_varg(&mp_type_IndexError, MP_ERROR_TEXT("index %d is out of bounds for axis 0 with size %d"),
                                  (int)k, (int)n0);
            }
            offsets[i] = (int32_t)kk * s0;
        }
    }
    mp_obj_t r = femm_gather_scatter(ndarray, offsets, count, row_items, row_stride, nd, values);
    m_del(int32_t, offsets, MAX(1, count));
    return r;
}

// an index that is None, or a tuple holding a None: a view with length-1 axes added
static mp_obj_t femm_newaxis_index(ndarray_obj_t *ndarray, mp_obj_t index, ndarray_obj_t *values) {
    size_t n;
    mp_obj_t *items;
    if(mp_obj_is_type(index, &mp_type_tuple)) {
        mp_obj_tuple_get(index, &n, &items);
    } else {
        n = 1;
        items = &index;
    }
    // the index without its Nones gives the view to which the axes are added
    mp_obj_t *rest = m_new(mp_obj_t, MAX(1, n));
    size_t m = 0;
    for(size_t i = 0; i < n; i++) {
        if(items[i] == mp_const_none) {
            continue;
        }
        if(!mp_obj_is_int(items[i]) && !mp_obj_is_type(items[i], &mp_type_slice)) {
            mp_raise_NotImplementedError(MP_ERROR_TEXT("None can only be combined with integers and slices"));
        }
        rest[m++] = items[i];
    }
    if(m > ndarray->ndim) {
        mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("too many indices"));
    }
    ndarray_obj_t *view = ndarray_view_from_slices(ndarray, MP_OBJ_TO_PTR(mp_obj_new_tuple(m, rest)));
    m_del(mp_obj_t, rest, MAX(1, n));

    // the result's axes in order: a None adds one, a slice keeps the view's next
    // axis, an integer has already removed its axis; the axes not indexed follow
    size_t oshape[2 * ULAB_MAX_DIMS + 8];
    int32_t ostrides[2 * ULAB_MAX_DIMS + 8];
    bool added[2 * ULAB_MAX_DIMS + 8];
    uint8_t out = 0, vd = 0;
    for(size_t i = 0; i < n + ULAB_MAX_DIMS; i++) {
        bool is_new;
        if(i < n) {
            if(mp_obj_is_int(items[i])) {
                continue;                      // its axis is already gone
            }
            is_new = (items[i] == mp_const_none);
        } else {
            is_new = false;                    // the axes no item indexed
        }
        if(!is_new && (vd >= view->ndim)) {
            continue;
        }
        if(out >= ULAB_MAX_DIMS) {
            mp_raise_ValueError(MP_ERROR_TEXT("too many dimensions: arrays have at most " MP_STRINGIFY(ULAB_MAX_DIMS)));
        }
        if(is_new) {
            oshape[out] = 1;
            ostrides[out] = 0;
            added[out++] = true;
        } else {
            oshape[out] = view->shape[ULAB_MAX_DIMS - view->ndim + vd];
            ostrides[out] = view->strides[ULAB_MAX_DIMS - view->ndim + vd];
            added[out++] = false;
            vd++;
        }
    }
    // an added axis gets the stride that keeps a dense array dense
    for(int k = out - 1; k >= 0; k--) {
        if(added[k]) {
            ostrides[k] = (k == out - 1) ? (int32_t)ndarray->itemsize : ostrides[k + 1] * (int32_t)oshape[k + 1];
        }
    }
    size_t *shape = m_new0(size_t, ULAB_MAX_DIMS);
    int32_t *strides = m_new0(int32_t, ULAB_MAX_DIMS);
    for(uint8_t k = 0; k < out; k++) {
        shape[ULAB_MAX_DIMS - out + k] = oshape[k];
        strides[ULAB_MAX_DIMS - out + k] = ostrides[k];
    }
    int32_t offset = (int32_t)((uint8_t *)view->array - (uint8_t *)ndarray->array);
    ndarray_obj_t *result = ndarray_new_view(ndarray, out, shape, strides, offset);
    if(values != NULL) {
        ndarray_assign_view(result, values);
        return mp_const_none;
    }
    if(out == 0) {
        return ndarray_get_item(result, result->array);
    }
    return MP_OBJ_FROM_PTR(result);
}

static bool femm_has_none(mp_obj_t index) {
    if(index == mp_const_none) {
        return true;
    }
    if(mp_obj_is_type(index, &mp_type_tuple)) {
        size_t n;
        mp_obj_t *items;
        mp_obj_tuple_get(index, &n, &items);
        for(size_t i = 0; i < n; i++) {
            if(items[i] == mp_const_none) {
                return true;
            }
        }
    }
    return false;
}
// --------------------------------------------------- end of femm-qt addition

// femm-qt (FEMM-MODIFICATIONS.md item 42): a 2-D array indexed by a pair with an
// index array in it -- a[:, [0, 2]] (columns), a[[0, 2], 1], a[1, [0, 3]], and
// two arrays paired element by element, a[[0, 1], [1, 2]]. Upstream's tuple
// path handed the list to the slice code, which refused it. Each component is
// an integer, a slice, or an integer or Boolean index (list or ndarray); with
// two index arrays they pair (one of length 1 broadcasts), otherwise the
// result is their outer product, as numpy's. Reads and assignments both go
// through femm_gather_scatter, with the offsets of every selected element.
static bool femm_is_index_array(mp_obj_t o) {
    return mp_obj_is_type(o, &mp_type_list) || mp_obj_is_type(o, &ulab_ndarray_type);
}
// the positions an index component selects along an axis of length n
static int32_t *femm_axis_positions(mp_obj_t o, size_t n, size_t *count) {
    if(mp_obj_is_int(o)) {
        mp_int_t k = mp_obj_get_int(o);
        if(k < 0) k += n;
        if((k < 0) || ((size_t)k >= n)) {
            mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("index is out of bounds"));
        }
        int32_t *p = m_new(int32_t, 1);
        p[0] = (int32_t)k;
        *count = 1;
        return p;
    }
    if(mp_obj_is_type(o, &mp_type_slice)) {
        mp_bound_slice_t s;
        mp_obj_slice_indices(o, n, &s);
        size_t len = slice_length(s);
        int32_t *p = m_new(int32_t, MAX(1, len));
        for(size_t i = 0; i < len; i++) {
            p[i] = (int32_t)(s.start + (mp_int_t)i * s.step);
        }
        *count = len;
        return p;
    }
    ndarray_obj_t *ix = mp_obj_is_type(o, &mp_type_list) ? femm_index_from_list(o) : MP_OBJ_TO_PTR(o);
    if(ix->ndim > 1) {
        mp_raise_NotImplementedError(MP_ERROR_TEXT("a 2-D index array in a pair is not supported"));
    }
    if(ix->boolean) {
        if(ix->len != n) {
            mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("boolean index did not match indexed array along axis"));
        }
        size_t c = 0;
        int32_t *p = m_new(int32_t, MAX(1, n));
        uint8_t *b = (uint8_t *)ix->array;
        for(size_t i = 0; i < n; i++) {
            if(b[i * ix->strides[ULAB_MAX_DIMS - 1]]) {
                p[c++] = (int32_t)i;
            }
        }
        *count = c;
        return p;
    }
    int32_t *p = m_new(int32_t, MAX(1, ix->len));
    uint8_t *a = (uint8_t *)ix->array;
    for(size_t i = 0; i < ix->len; i++) {
        mp_int_t k = femm_read_index(ix->dtype, a + i * ix->strides[ULAB_MAX_DIMS - 1]);
        if(k < 0) k += n;
        if((k < 0) || ((size_t)k >= n)) {
            mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("index is out of bounds"));
        }
        p[i] = (int32_t)k;
    }
    *count = ix->len;
    return p;
}
static mp_obj_t femm_pair_index(ndarray_obj_t *ndarray, mp_obj_t i0, mp_obj_t i1, ndarray_obj_t *values) {
    size_t n0 = ndarray->shape[ULAB_MAX_DIMS - 2], n1 = ndarray->shape[ULAB_MAX_DIMS - 1];
    int32_t s0 = ndarray->strides[ULAB_MAX_DIMS - 2], s1 = ndarray->strides[ULAB_MAX_DIMS - 1];
    size_t c0, c1;
    int32_t *p0 = femm_axis_positions(i0, n0, &c0);
    int32_t *p1 = femm_axis_positions(i1, n1, &c1);
    bool a0 = femm_is_index_array(i0), a1 = femm_is_index_array(i1);
    size_t count;
    size_t rshape[2];
    uint8_t rnd;
    int32_t *offsets;
    if(a0 && a1) {
        // paired: equal lengths, or one of length 1
        if((c0 != c1) && (c0 != 1) && (c1 != 1)) {
            mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("shape mismatch: indexing arrays could not be broadcast together"));
        }
        count = MAX(c0, c1);
        if((c0 == 0) || (c1 == 0)) {
            count = 0;
        }
        offsets = m_new(int32_t, MAX(1, count));
        for(size_t k = 0; k < count; k++) {
            offsets[k] = p0[c0 == 1 ? 0 : k] * s0 + p1[c1 == 1 ? 0 : k] * s1;
        }
        rnd = 1;
        rshape[0] = count;
    } else {
        count = c0 * c1;
        offsets = m_new(int32_t, MAX(1, count));
        for(size_t i = 0; i < c0; i++) {
            for(size_t j = 0; j < c1; j++) {
                offsets[i * c1 + j] = p0[i] * s0 + p1[j] * s1;
            }
        }
        // an integer component removes its axis; a slice or an array keeps it
        if(mp_obj_is_int(i0)) {
            rnd = 1; rshape[0] = c1;
        } else if(mp_obj_is_int(i1)) {
            rnd = 1; rshape[0] = c0;
        } else {
            rnd = 2; rshape[0] = c0; rshape[1] = c1;
        }
    }
    if(values == NULL) {
        mp_obj_t flat = femm_gather_scatter(ndarray, offsets, count, 1, 0, 1, NULL);
        if(rnd == 1) {
            return flat;
        }
        size_t *shape = m_new0(size_t, ULAB_MAX_DIMS);
        shape[ULAB_MAX_DIMS - 2] = rshape[0];
        shape[ULAB_MAX_DIMS - 1] = rshape[1];
        ndarray_obj_t *f = MP_OBJ_TO_PTR(flat);
        return MP_OBJ_FROM_PTR(ndarray_new_view(f, 2, shape, strides_from_shape(shape, f->dtype), 0));
    }
    // assignment: the values broadcast to the result's shape, then flattened
    size_t *shape = m_new0(size_t, ULAB_MAX_DIMS);
    if(rnd == 1) {
        shape[ULAB_MAX_DIMS - 1] = rshape[0];
    } else {
        shape[ULAB_MAX_DIMS - 2] = rshape[0];
        shape[ULAB_MAX_DIMS - 1] = rshape[1];
    }
    ndarray_obj_t *target = ndarray_new_dense_ndarray(rnd, shape, values->dtype);
    ndarray_assign_view(target, values);
    size_t *fshape = m_new0(size_t, ULAB_MAX_DIMS);
    fshape[ULAB_MAX_DIMS - 1] = count;
    ndarray_obj_t *flatv = ndarray_new_view(target, 1, fshape, strides_from_shape(fshape, target->dtype), 0);
    return femm_gather_scatter(ndarray, offsets, count, 1, 0, 1, flatv);
}

static mp_obj_t ndarray_get_slice(ndarray_obj_t *ndarray, mp_obj_t index, ndarray_obj_t *values) {
    // femm-qt item 42: a pair with an index array in it, on a 2-D array
    if(mp_obj_is_type(index, &mp_type_tuple) && (ndarray->ndim == 2) && !femm_has_none(index)) {
        mp_obj_tuple_t *t = MP_OBJ_TO_PTR(index);
        if((t->len == 2) && (femm_is_index_array(t->items[0]) || femm_is_index_array(t->items[1]))) {
            return femm_pair_index(ndarray, t->items[0], t->items[1], values);
        }
    }
    // femm-qt: None, lists, and index arrays other than a 1-D mask on a 1-D array
    if(femm_has_none(index)) {
        return femm_newaxis_index(ndarray, index, values);
    }
    if(mp_obj_is_type(index, &mp_type_list)) {
        index = MP_OBJ_FROM_PTR(femm_index_from_list(index));
    }
    if(mp_obj_is_type(index, &ulab_ndarray_type)) {
        ndarray_obj_t *nindex = MP_OBJ_TO_PTR(index);
        if(ndarray->len == 0) {
            // an empty array (femm-qt item 37: now shape (0,), ndim 1; it had no
            // dimensions). Only an empty index applies to it, and gives it back.
            if(nindex->len != 0) {
                if(nindex->boolean) {
                    mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("boolean index did not match indexed array along axis 0"));
                }
                mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("index is out of bounds for axis 0 with size 0"));
            }
            if(values == NULL) {
                return MP_OBJ_FROM_PTR(ndarray_new_linear_array(0, ndarray->boolean ? NDARRAY_BOOL : ndarray->dtype));
            }
            return mp_const_none;
        }
        // femm-qt item 37: an EMPTY index of either kind selects nothing, as an
        // empty integer index (numpy: a1[np.zeros(0) > 1] is empty). It used to
        // arrive with no dimensions and take this route by that accident.
        if(!(nindex->boolean && (nindex->ndim == 1) && (ndarray->ndim == 1)) || (nindex->len == 0)) {
            return femm_array_index(ndarray, nindex, values);
        }
        if(values == NULL) { // return value(s)
            return ndarray_from_boolean_index(ndarray, nindex);
        } else { // assign value(s)
            ndarray_assign_from_boolean_index(ndarray, nindex, values);
        }
        // femm-qt: done; upstream went on to the tests below, which an array index
        // never matches, and returned None from the end of the function
        return mp_const_none;
    }
    if(mp_obj_is_type(index, &mp_type_tuple) || mp_obj_is_int(index) || mp_obj_is_type(index, &mp_type_slice)) {
        mp_obj_tuple_t *tuple;
        if(mp_obj_is_type(index, &mp_type_tuple)) {
            tuple = MP_OBJ_TO_PTR(index);
            if(tuple->len > ndarray->ndim) {
                mp_raise_msg(&mp_type_IndexError, MP_ERROR_TEXT("too many indices"));
            }
        } else {
            mp_obj_t *items = m_new(mp_obj_t, 1);
            items[0] = index;
            tuple = MP_OBJ_TO_PTR(mp_obj_new_tuple(1, items));
        }
        ndarray_obj_t *view = ndarray_view_from_slices(ndarray, tuple);
        if(values == NULL) { // return value(s)
            // if the view has been reduced to nothing, return a single value
            if(view->ndim == 0) {
                return ndarray_get_item(view, view->array);
            } else {
                return MP_OBJ_FROM_PTR(view);
            }
        } else { // assign value(s)
            ndarray_assign_view(view, values);
        }
    }
    return mp_const_none;
}

mp_obj_t ndarray_subscr(mp_obj_t self_in, mp_obj_t index, mp_obj_t value) {
    if(value == MP_OBJ_NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("cannot delete array elements"));
    }
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);

    if (value == MP_OBJ_SENTINEL) { // return value(s)
        return ndarray_get_slice(self, index, NULL);
    } else { // assignment to slices; the value must be an ndarray, or a scalar
        ndarray_obj_t *values = ndarray_from_mp_obj(value, 0);
        return ndarray_get_slice(self, index, values);
    }
    return mp_const_none;
}
#endif /* NDARRAY_IS_SLICEABLE */

#if NDARRAY_IS_ITERABLE

// itarray iterator
mp_obj_t ndarray_getiter(mp_obj_t o_in, mp_obj_iter_buf_t *iter_buf) {
    return ndarray_new_ndarray_iterator(o_in, iter_buf);
}

typedef struct _mp_obj_ndarray_it_t {
    mp_obj_base_t base;
    mp_fun_1_t iternext;
    mp_obj_t ndarray;
    size_t cur;
} mp_obj_ndarray_it_t;

mp_obj_t ndarray_iternext(mp_obj_t self_in) {
    mp_obj_ndarray_it_t *self = MP_OBJ_TO_PTR(self_in);
    ndarray_obj_t *ndarray = MP_OBJ_TO_PTR(self->ndarray);
    uint8_t *array = (uint8_t *)ndarray->array;

    size_t iter_end = ndarray->shape[ULAB_MAX_DIMS-ndarray->ndim];
    if(self->cur < iter_end) {
        // separating this case out saves 50 bytes for 1D arrays
        #if ULAB_MAX_DIMS == 1
        array += self->cur * ndarray->strides[0];
        self->cur++;
        return ndarray_get_item(ndarray, array);
        #else
        if(ndarray->ndim == 1) { // we have a linear array
            array += self->cur * ndarray->strides[ULAB_MAX_DIMS - 1];
            self->cur++;
            return ndarray_get_item(ndarray, array);
        } else { // we have a tensor, return the reduced view
            size_t offset = self->cur * ndarray->strides[ULAB_MAX_DIMS - ndarray->ndim];
            self->cur++;
            return MP_OBJ_FROM_PTR(ndarray_new_view(ndarray, ndarray->ndim-1, ndarray->shape, ndarray->strides, offset));
        }
        #endif
    } else {
        return MP_OBJ_STOP_ITERATION;
    }
}

mp_obj_t ndarray_new_ndarray_iterator(mp_obj_t ndarray, mp_obj_iter_buf_t *iter_buf) {
    assert(sizeof(mp_obj_ndarray_it_t) <= sizeof(mp_obj_iter_buf_t));
    mp_obj_ndarray_it_t *iter = (mp_obj_ndarray_it_t *)iter_buf;
    iter->base.type = &mp_type_polymorph_iter;
    iter->iternext = ndarray_iternext;
    iter->ndarray = ndarray;
    iter->cur = 0;
    return MP_OBJ_FROM_PTR(iter);
}
#endif /* NDARRAY_IS_ITERABLE */

#if NDARRAY_HAS_FLATTEN
mp_obj_t ndarray_flatten(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_order, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_QSTR(MP_QSTR_C)} },
    };

    mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all(n_args - 1, pos_args + 1, kw_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);
    ndarray_obj_t *self = MP_OBJ_TO_PTR(pos_args[0]);
    GET_STR_DATA_LEN(args[0].u_obj, order, len);
    if((len != 1) || ((memcmp(order, "C", 1) != 0) && (memcmp(order, "F", 1) != 0))) {
        mp_raise_ValueError(MP_ERROR_TEXT("flattening order must be either 'C', or 'F'"));
    }

    uint8_t *sarray = (uint8_t *)self->array;
    ndarray_obj_t *ndarray = ndarray_new_linear_array(self->len, self->dtype);
    uint8_t *array = (uint8_t *)ndarray->array;

    if(memcmp(order, "C", 1) == 0) { // C-type ordering
        ITERATOR_HEAD();
            memcpy(array, sarray, self->itemsize);
            array += ndarray->strides[ULAB_MAX_DIMS - 1];
        ITERATOR_TAIL(self, sarray);
    } else { // 'F', Fortran-type ordering
        #if ULAB_MAX_DIMS > 3
        size_t i = 0;
        do {
        #endif
            #if ULAB_MAX_DIMS > 2
            size_t j = 0;
            do {
            #endif
                #if ULAB_MAX_DIMS > 1
                size_t k = 0;
                do {
                #endif
                    size_t l = 0;
                    do {
                        memcpy(array, sarray, self->itemsize);
                        array += ndarray->strides[ULAB_MAX_DIMS - 1];
                        sarray += self->strides[0];
                        l++;
                    } while(l < self->shape[0]);
                #if ULAB_MAX_DIMS > 1
                    sarray -= self->strides[0] * self->shape[0];
                    sarray += self->strides[1];
                    k++;
                } while(k < self->shape[1]);
                #endif
            #if ULAB_MAX_DIMS > 2
                sarray -= self->strides[1] * self->shape[1];
                sarray += self->strides[2];
                j++;
            } while(j < self->shape[2]);
            #endif
        #if ULAB_MAX_DIMS > 3
            sarray -= self->strides[2] * self->shape[2];
            sarray += self->strides[3];
            i++;
        } while(i < self->shape[3]);
        #endif
    }
    return MP_OBJ_FROM_PTR(ndarray);
}

MP_DEFINE_CONST_FUN_OBJ_KW(ndarray_flatten_obj, 1, ndarray_flatten);
#endif

#if NDARRAY_HAS_ITEMSIZE
mp_obj_t ndarray_itemsize(mp_obj_t self_in) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    return MP_OBJ_NEW_SMALL_INT(self->itemsize);
}
#endif

#if NDARRAY_HAS_NDIM
mp_obj_t ndarray_ndim(mp_obj_t self_in) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    return MP_OBJ_NEW_SMALL_INT(self->ndim);
}
#endif

#if NDARRAY_HAS_SHAPE
mp_obj_t ndarray_shape(mp_obj_t self_in) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    uint8_t nitems = MAX(1, self->ndim);
    mp_obj_t *items = m_new(mp_obj_t, nitems);
    for(uint8_t i = 0; i < nitems; i++) {
        items[nitems - i - 1] = mp_obj_new_int(self->shape[ULAB_MAX_DIMS - i - 1]);
    }
    mp_obj_t tuple = mp_obj_new_tuple(nitems, items);
    m_del(mp_obj_t, items, nitems);
    return tuple;
}
#endif

#if NDARRAY_HAS_SIZE
mp_obj_t ndarray_size(mp_obj_t self_in) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    return mp_obj_new_int(self->len);
}
#endif

#if NDARRAY_HAS_STRIDES
mp_obj_t ndarray_strides(mp_obj_t self_in) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    mp_obj_t *items = m_new(mp_obj_t, self->ndim);
    for(int8_t i=0; i < self->ndim; i++) {
        items[i] = mp_obj_new_int(self->strides[ULAB_MAX_DIMS - self->ndim + i]);
    }
    mp_obj_t tuple = mp_obj_new_tuple(self->ndim, items);
    m_del(mp_obj_t, items, self->ndim);
    return tuple;
}
#endif

#if NDARRAY_HAS_TOBYTES
mp_obj_t ndarray_tobytes(mp_obj_t self_in) {
    // As opposed to numpy, this function returns a bytearray object with the data pointer (i.e., not a copy)
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    // Piping into a bytearray makes sense for dense arrays only,
    // so bail out, if that is not the case
    if(!ndarray_is_dense(self)) {
        mp_raise_ValueError(MP_ERROR_TEXT("tobytes can be invoked for dense arrays only"));
    }
    return mp_obj_new_bytearray_by_ref(self->itemsize * self->len, self->array);
}

MP_DEFINE_CONST_FUN_OBJ_1(ndarray_tobytes_obj, ndarray_tobytes);
#endif

#if NDARRAY_HAS_TOLIST
static mp_obj_t ndarray_recursive_list(ndarray_obj_t *self, uint8_t *array, uint8_t dim) {
    int32_t stride = self->strides[ULAB_MAX_DIMS - dim];
    size_t len = self->shape[ULAB_MAX_DIMS - dim];

    mp_obj_list_t *list = MP_OBJ_TO_PTR(mp_obj_new_list(len, NULL));
    for(size_t i = 0; i < len; i++) {
        if(dim == 1) {
            list->items[i] = ndarray_get_item(self, array);
        } else {
            list->items[i] = ndarray_recursive_list(self, array, dim-1);
        }
        array += stride;
    }
    return MP_OBJ_FROM_PTR(list);
}

mp_obj_t ndarray_tolist(mp_obj_t self_in) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    uint8_t *array = (uint8_t *)self->array;
    return ndarray_recursive_list(self, array, self->ndim);
}

MP_DEFINE_CONST_FUN_OBJ_1(ndarray_tolist_obj, ndarray_tolist);
#endif

// Binary operations
ndarray_obj_t *ndarray_from_mp_obj(mp_obj_t obj, uint8_t other_type) {
    // creates an ndarray from a micropython int or float
    // if the input is an ndarray, it is returned
    // if other_type is 0, return the smallest type that can accommodate the object
    ndarray_obj_t *ndarray;

    if(mp_obj_is_int(obj)) {
        // femm-qt (FEMM-MODIFICATIONS.md item 56): numpy 2's rule for a
        // Python int beside an integer array (other_type, which only the
        // binary operators pass): it takes the array's type, and one that type
        // cannot hold is an OverflowError -- int8_array + 200 is refused, not
        // promoted to int16 as it was. (A Boolean array meets a Python int as
        // int32, converted before this.)
        if((other_type == NDARRAY_INT8) || (other_type == NDARRAY_UINT8) || (other_type == NDARRAY_INT16) ||
           (other_type == NDARRAY_UINT16) || (other_type == NDARRAY_INT32)) {
            mp_int_t lo, hi;
            const char *tname;
            switch(other_type) {
                case NDARRAY_INT8: lo = -128; hi = 127; tname = "int8"; break;
                case NDARRAY_UINT8: lo = 0; hi = 255; tname = "uint8"; break;
                case NDARRAY_INT16: lo = -32768; hi = 32767; tname = "int16"; break;
                case NDARRAY_UINT16: lo = 0; hi = 65535; tname = "uint16"; break;
                default: lo = (mp_int_t)INT32_MIN; hi = (mp_int_t)INT32_MAX; tname = "int32"; break;
            }
            mp_int_t v = mp_obj_is_small_int(obj) ? MP_OBJ_SMALL_INT_VALUE(obj) : 0;
            // past a C int the value is not printed (%d would truncate it)
            bool big = !mp_obj_is_small_int(obj) || (v < (mp_int_t)INT32_MIN) || (v > (mp_int_t)INT32_MAX);
            if(big || v < lo || v > hi) {
                if(big) {
                    mp_raise_msg_varg(&mp_type_OverflowError, MP_ERROR_TEXT("Python integer out of bounds for %s"), tname);
                }
                mp_raise_msg_varg(&mp_type_OverflowError, MP_ERROR_TEXT("Python integer %d out of bounds for %s"), (int)v, tname);
            }
        }
        mp_int_t ivalue = mp_obj_get_int(obj);
        // femm-qt: this function predates int32 and was never taught about it,
        // which is why `int32_array - 1` used to leave the integer domain: the
        // 1 became a uint8 and the pair was then widened to float. Two cases
        // now stay integral -- a scalar meeting an int32 array, and any value
        // too big for the 16-bit types but comfortably inside an int32. Only a
        // value that does not fit an int32 at all still falls through to float.
        bool fits_int32 = (ivalue >= (mp_int_t)INT32_MIN) && (ivalue <= (mp_int_t)INT32_MAX);
        if(!fits_int32) {
            ndarray = ndarray_new_linear_array(1, NDARRAY_FLOAT);
            mp_float_t *array = (mp_float_t *)ndarray->array;
            array[0] = (mp_float_t)ivalue;
        } else if((other_type == NDARRAY_INT32) || (ivalue < -32768) || (ivalue > 65535)) {
            ndarray = ndarray_new_linear_array(1, NDARRAY_INT32);
            ((int32_t *)ndarray->array)[0] = (int32_t)ivalue;
        } else {
            uint8_t dtype;
            if(ivalue < 0) {
                if(ivalue >= -128) {
                    dtype = NDARRAY_INT8;
                } else {
                    dtype = NDARRAY_INT16;
                }
            } else { // ivalue >= 0
                if((other_type == NDARRAY_INT8) || (other_type == NDARRAY_INT16)) {
                    if(ivalue < 128) {
                        dtype = NDARRAY_INT8;
                    } else {
                        dtype = NDARRAY_INT16;
                    }
                } else { // other_type = 0 is also included here
                    if(ivalue < 256) {
                        dtype = NDARRAY_UINT8;
                    } else {
                        dtype = NDARRAY_UINT16;
                    }
                }
            }
            ndarray = ndarray_new_linear_array(1, dtype);
            ndarray_set_value(dtype, ndarray->array, 0, obj);
        }
    } else if(mp_obj_is_float(obj)) {
        ndarray = ndarray_new_linear_array(1, NDARRAY_FLOAT);
        mp_float_t *array = (mp_float_t *)ndarray->array;
        array[0] = mp_obj_get_float(obj);
    } else if(mp_obj_is_bool(obj)) {
        ndarray = ndarray_new_linear_array(1, NDARRAY_BOOL);
        uint8_t *array = (uint8_t *)ndarray->array;
        if(obj == mp_const_true) {
            *array = 1;
        }
    } else if(mp_obj_is_type(obj, &ulab_ndarray_type)){
        return MP_OBJ_TO_PTR(obj);
    }
    #if ULAB_SUPPORTS_COMPLEX
    else if(mp_obj_is_type(obj, &mp_type_complex)) {
        ndarray = ndarray_new_linear_array(1, NDARRAY_COMPLEX);
        mp_float_t *array = (mp_float_t *)ndarray->array;
        mp_obj_get_complex(obj, &array[0], &array[1]);
    }
    #endif
    else {
        // assume that the input is an iterable (raises an exception, if it is not the case)
        ndarray = ndarray_from_iterable(obj, NDARRAY_FLOAT);
    }
    return ndarray;
}

#if NDARRAY_HAS_BINARY_OPS || NDARRAY_HAS_INPLACE_OPS
mp_obj_t ndarray_binary_op(mp_binary_op_t _op, mp_obj_t lobj, mp_obj_t robj) {
    // femm-qt (FEMM-MODIFICATIONS.md item 35): `x in a` is numpy's
    // (a == x).any(). ulab had no case for it, so MicroPython walked a's rows
    // and took the truth of each comparison -- True for any non-empty row,
    // whatever its values, and a ValueError once an array's truth became
    // numpy's. MicroPython delivers the container on the left.
    if(_op == MP_BINARY_OP_CONTAINS) {
        mp_obj_t eq = ndarray_binary_op(MP_BINARY_OP_EQUAL, lobj, robj);
        if(mp_obj_is_type(eq, &ulab_ndarray_type)) {
            ndarray_obj_t *e = MP_OBJ_TO_PTR(eq);
            uint8_t *p = (uint8_t *)e->array;
            for(size_t i = 0; i < e->len; i++) {
                if(p[i]) {
                    return mp_const_true;
                }
            }
            return mp_const_false;
        }
        return mp_obj_is_true(eq) ? mp_const_true : mp_const_false;
    }
    // femm-qt (FEMM-MODIFICATIONS.md item 43): numpy's Boolean arithmetic. ulab
    // keeps a Boolean array as uint8 with a flag, and computed with it as uint8:
    // B + B was 2 (numpy: True, a logical or), B - 3 was 254 (numpy: an int),
    // B & B lost its Boolean flag. Two Booleans: + and | are or, * and & are
    // and, ^ is xor, all Boolean; - is refused, as numpy refuses it. A
    // Boolean array with a Python int: the array is taken as integers first.
    {
        bool lb = mp_obj_is_bool(lobj) || (mp_obj_is_type(lobj, &ulab_ndarray_type) && ((ndarray_obj_t *)MP_OBJ_TO_PTR(lobj))->boolean);
        bool rb = mp_obj_is_bool(robj) || (mp_obj_is_type(robj, &ulab_ndarray_type) && ((ndarray_obj_t *)MP_OBJ_TO_PTR(robj))->boolean);
        bool larr = mp_obj_is_type(lobj, &ulab_ndarray_type), rarr = mp_obj_is_type(robj, &ulab_ndarray_type);
        if(lb && rb && (larr || rarr)) {
            mp_binary_op_t plain = _op;
            bool inplace = (_op >= MP_BINARY_OP_INPLACE_OR) && (_op <= MP_BINARY_OP_INPLACE_POWER);
            bool reverse = (_op >= MP_BINARY_OP_REVERSE_OR) && (_op <= MP_BINARY_OP_REVERSE_POWER);
            if(inplace) {
                plain = (mp_binary_op_t)(_op - (MP_BINARY_OP_INPLACE_OR - MP_BINARY_OP_OR));
            } else if(reverse) {
                plain = (mp_binary_op_t)(_op - (MP_BINARY_OP_REVERSE_OR - MP_BINARY_OP_OR));
            }
            mp_binary_op_t as = plain;
            if(plain == MP_BINARY_OP_ADD) {
                as = MP_BINARY_OP_OR;
            } else if(plain == MP_BINARY_OP_MULTIPLY) {
                as = MP_BINARY_OP_AND;
            } else if(plain == MP_BINARY_OP_SUBTRACT) {
                mp_raise_TypeError(MP_ERROR_TEXT("numpy boolean subtract, the `-` operator, is not supported, "
                                                 "use the bitwise_xor, the `^` operator, or the logical_xor function instead."));
            }
            if((as == MP_BINARY_OP_OR) || (as == MP_BINARY_OP_AND) || (as == MP_BINARY_OP_XOR)) {
                mp_obj_t l = reverse ? robj : lobj, r = reverse ? lobj : robj;
                // the operands as uint8 0/1, so that ulab's bitwise kernels take them
                ndarray_obj_t *la = mp_obj_is_type(l, &ulab_ndarray_type) ? MP_OBJ_TO_PTR(l) : NULL;
                ndarray_obj_t *ra = mp_obj_is_type(r, &ulab_ndarray_type) ? MP_OBJ_TO_PTR(r) : NULL;
                mp_obj_t lo = la ? MP_OBJ_FROM_PTR(ndarray_copy_view(la)) : mp_obj_new_int(l == mp_const_true ? 1 : 0);
                mp_obj_t ro = ra ? MP_OBJ_FROM_PTR(ndarray_copy_view(ra)) : mp_obj_new_int(r == mp_const_true ? 1 : 0);
                if(la) ((ndarray_obj_t *)MP_OBJ_TO_PTR(lo))->boolean = 0;
                if(ra) ((ndarray_obj_t *)MP_OBJ_TO_PTR(ro))->boolean = 0;
                mp_obj_t res = ndarray_binary_op(as, lo, ro);
                if(!mp_obj_is_type(res, &ulab_ndarray_type)) {
                    return res;                 // never mark anything but an array (item 44)
                }
                ndarray_obj_t *rr = MP_OBJ_TO_PTR(res);
                rr->boolean = 1;
                if(inplace && larr) {
                    ndarray_assign_view(MP_OBJ_TO_PTR(lobj), rr);
                    return lobj;
                }
                return res;
            }
            if(((as == MP_BINARY_OP_FLOOR_DIVIDE) || (as == MP_BINARY_OP_MODULO)) && !inplace) {
                // femm-qt (item 57): numpy's Boolean // and % are int8 (ulab:
                // uint8, its Boolean storage)
                mp_obj_t l = reverse ? robj : lobj, r = reverse ? lobj : robj;
                ndarray_obj_t *la = mp_obj_is_type(l, &ulab_ndarray_type) ? MP_OBJ_TO_PTR(l) : NULL;
                ndarray_obj_t *ra = mp_obj_is_type(r, &ulab_ndarray_type) ? MP_OBJ_TO_PTR(r) : NULL;
                mp_obj_t lo = la ? MP_OBJ_FROM_PTR(ndarray_copy_view_convert_type(la, NDARRAY_INT8)) : mp_obj_new_int(l == mp_const_true ? 1 : 0);
                mp_obj_t ro = ra ? MP_OBJ_FROM_PTR(ndarray_copy_view_convert_type(ra, NDARRAY_INT8)) : mp_obj_new_int(r == mp_const_true ? 1 : 0);
                if(la) ((ndarray_obj_t *)MP_OBJ_TO_PTR(lo))->boolean = 0;
                if(ra) ((ndarray_obj_t *)MP_OBJ_TO_PTR(ro))->boolean = 0;
                return ndarray_binary_op(as, lo, ro);
            }
        } else if(larr && rarr && (lb != rb) &&
                  (((ndarray_obj_t *)MP_OBJ_TO_PTR(lb ? robj : lobj))->dtype == NDARRAY_INT8) &&
                  !((_op >= MP_BINARY_OP_INPLACE_OR) && (_op <= MP_BINARY_OP_INPLACE_POWER))) {
            // femm-qt (item 57): a Boolean array with an int8 array is int8, as
            // numpy -- ulab took the Boolean as uint8, and uint8 with int8 is
            // int16. (With every other type ulab's uint8 rule is numpy's.)
            ndarray_obj_t *as_int = ndarray_copy_view_convert_type(MP_OBJ_TO_PTR(lb ? lobj : robj), NDARRAY_INT8);
            as_int->boolean = 0;
            return lb ? ndarray_binary_op(_op, MP_OBJ_FROM_PTR(as_int), robj)
                      : ndarray_binary_op(_op, lobj, MP_OBJ_FROM_PTR(as_int));
        } else if((lb && larr && mp_obj_is_int(robj) && !mp_obj_is_bool(robj)) ||
                  (rb && rarr && mp_obj_is_int(lobj) && !mp_obj_is_bool(lobj))) {
            // a Boolean array with a Python int: integers, as numpy (its int64;
            // int32 here, the widest integer type)
            bool on_left = lb && larr;
            uint8_t t = NDARRAY_INT32;
            ndarray_obj_t *b = MP_OBJ_TO_PTR(on_left ? lobj : robj);
            ndarray_obj_t *as_int = ndarray_copy_view_convert_type(b, t);
            as_int->boolean = 0;
            bool inplace = (_op >= MP_BINARY_OP_INPLACE_OR) && (_op <= MP_BINARY_OP_INPLACE_POWER);
            if(!inplace) {
                return on_left ? ndarray_binary_op(_op, MP_OBJ_FROM_PTR(as_int), robj)
                               : ndarray_binary_op(_op, lobj, MP_OBJ_FROM_PTR(as_int));
            }
        }
    }
    // femm-qt (FEMM-MODIFICATIONS.md item 57): a comparison or a true division
    // of an integer array with a Python int its type cannot hold is no
    // OverflowError (item 56's rule is for the operators whose result has the
    // array's type): numpy compares the values, and divides as floats --
    // uint8_array > -1 is all True. Both are taken as floats here.
    if((_op == MP_BINARY_OP_LESS) || (_op == MP_BINARY_OP_MORE) || (_op == MP_BINARY_OP_EQUAL) ||
       (_op == MP_BINARY_OP_LESS_EQUAL) || (_op == MP_BINARY_OP_MORE_EQUAL) || (_op == MP_BINARY_OP_NOT_EQUAL) ||
       (_op == MP_BINARY_OP_TRUE_DIVIDE) || (_op == MP_BINARY_OP_REVERSE_TRUE_DIVIDE)) {
        bool larr = mp_obj_is_type(lobj, &ulab_ndarray_type);
        mp_obj_t arr = larr ? lobj : robj, sc = larr ? robj : lobj;
        if(mp_obj_is_type(arr, &ulab_ndarray_type) && mp_obj_is_int(sc) && !mp_obj_is_bool(sc)) {
            ndarray_obj_t *a = MP_OBJ_TO_PTR(arr);
            mp_int_t lo = 0, hi = -1;
            switch(a->boolean ? 0 : a->dtype) {
                case NDARRAY_INT8: lo = -128; hi = 127; break;
                case NDARRAY_UINT8: lo = 0; hi = 255; break;
                case NDARRAY_INT16: lo = -32768; hi = 32767; break;
                case NDARRAY_UINT16: lo = 0; hi = 65535; break;
                case NDARRAY_INT32: lo = (mp_int_t)INT32_MIN; hi = (mp_int_t)INT32_MAX; break;
                default: break;
            }
            if(lo <= hi) {
                mp_int_t v = mp_obj_is_small_int(sc) ? MP_OBJ_SMALL_INT_VALUE(sc) : 0;
                if(!mp_obj_is_small_int(sc) || (v < lo) || (v > hi)) {
                    ndarray_obj_t *af = ndarray_copy_view_convert_type(a, NDARRAY_FLOAT);
                    mp_obj_t sf = mp_obj_new_float(mp_obj_get_float(sc));
                    return larr ? ndarray_binary_op(_op, MP_OBJ_FROM_PTR(af), sf)
                                : ndarray_binary_op(_op, sf, MP_OBJ_FROM_PTR(af));
                }
            }
        }
    }
    // TODO: implement in-place operators
    // if the ndarray stands on the right hand side of the expression, simply swap the operands
    ndarray_obj_t *lhs, *rhs;
    mp_binary_op_t op = _op;
    // femm-qt (FEMM-MODIFICATIONS.md item 39): EVERY reflected operator but @
    // (whose own code below swaps its operands): an ndarray on the right of
    // %, //, &, |, ^, << or >> -- 10 % a, 7 // a, 1 & mask -- raised
    // "unsupported types", as upstream took only + - * / ** reflected
    if((op >= MP_BINARY_OP_REVERSE_OR) && (op <= MP_BINARY_OP_REVERSE_POWER) &&
        (op != MP_BINARY_OP_REVERSE_MAT_MULTIPLY)) {
        // femm-qt (item 56): the scalar takes the ARRAY's type as its hint,
        // as in the forward case below -- converted first, with no hint, a
        // reflected 2 ** int8_array or 2 - int8_array made the 2 a uint8 and
        // promoted the result to int16 (numpy: int8)
        lhs = ndarray_from_mp_obj(robj, mp_obj_is_type(lobj, &ulab_ndarray_type) ?
                                  ((ndarray_obj_t *)MP_OBJ_TO_PTR(lobj))->dtype : 0);
        rhs = ndarray_from_mp_obj(lobj, lhs->dtype);
    } else {
        lhs = ndarray_from_mp_obj(lobj, 0);
        rhs = ndarray_from_mp_obj(robj, lhs->dtype);
    }
    // femm-qt: int32 routing. Two cases, decided here because this is the single
    // point at which both operands are known to be ndarrays, and because it is
    // before ndarray_can_broadcast() -- widening makes a DENSE copy, so strides
    // computed from the original operand would be stale afterwards.
    //
    //   int32 with float or complex, or fed to an operator whose result is
    //   always float  ->  widen to float here and let ulab's own chains run.
    //                     Exact: every int32 is representable in a double.
    //
    //   int32 with another integer type  ->  left alone here and handled by
    //                     ndarray_binary_int32() below, which keeps the result
    //                     integral the way NumPy does.
    //
    // The chains themselves therefore still never see an int32, which is what
    // keeps this an addition rather than a fork of ulab's arithmetic core.
    if((lhs->dtype == NDARRAY_INT32) || (rhs->dtype == NDARRAY_INT32)) {
        // An in-place operator is never widened: the result has to land in the
        // left operand's own buffer, and widening would write it into a discarded
        // copy instead -- silently leaving the original untouched.
        bool inplace = (op == MP_BINARY_OP_INPLACE_ADD) || (op == MP_BINARY_OP_INPLACE_SUBTRACT) ||
                       (op == MP_BINARY_OP_INPLACE_MULTIPLY) || (op == MP_BINARY_OP_INPLACE_MODULO) ||
                       (op == MP_BINARY_OP_INPLACE_POWER) || (op == MP_BINARY_OP_INPLACE_TRUE_DIVIDE);
        bool to_float = !inplace &&
                        ((lhs->dtype == NDARRAY_FLOAT) || (rhs->dtype == NDARRAY_FLOAT) ||
                         (op == MP_BINARY_OP_TRUE_DIVIDE));
        #if ULAB_SUPPORTS_COMPLEX
        to_float = to_float || (!inplace && ((lhs->dtype == NDARRAY_COMPLEX) || (rhs->dtype == NDARRAY_COMPLEX)));
        #endif
        if(to_float) {
            if(lhs->dtype == NDARRAY_INT32) {
                lhs = ndarray_widen_int32(lhs);
            }
            if(rhs->dtype == NDARRAY_INT32) {
                rhs = ndarray_widen_int32(rhs);
            }
        }
    }

    // femm-qt: the @ operator. MicroPython's compiler already emits
    // MP_BINARY_OP_MAT_MULTIPLY for it and delivers it here; upstream ulab
    // simply has no case for it, so it fell out of the switch below as
    // MP_OBJ_NULL and surfaced as "unsupported types for __matmul__".
    //
    // Handled HERE rather than in that switch, and the position is not
    // cosmetic: ndarray_can_broadcast() runs in between and would reject the
    // operands first. Matmul shapes are deliberately NOT broadcastable --
    // (2,3) @ (3,4) is the whole point -- so a case in the switch would raise
    // "operands could not be broadcast together" for every non-trivial matrix
    // product.
    //
    // Complex goes to the hook, which libfemm registers so that A @ B and
    // np.dot(A, B) agree on a complex-symmetric matrix instead of one of them
    // raising. Left NULL (as in a plain ulab build) it falls through to
    // transform_dot's own "not implemented for complex".
    //
    // numpy distinguishes matmul from dot only for ndim > 2, and ULAB_MAX_DIMS
    // is 2 here, so routing @ to dot is exact rather than approximate. Raise
    // that limit and this needs revisiting -- see docs/ulab-max-dims.md.
    #if ULAB_NUMPY_HAS_DOT
    if((op == MP_BINARY_OP_MAT_MULTIPLY) || (op == MP_BINARY_OP_REVERSE_MAT_MULTIPLY) ||
       (op == MP_BINARY_OP_INPLACE_MAT_MULTIPLY)) {
        ndarray_obj_t *a = lhs, *b = rhs;
        if(op == MP_BINARY_OP_REVERSE_MAT_MULTIPLY) {
            // the ndarray arrived on the RIGHT of the expression
            a = rhs; b = lhs;
        }
        #if ULAB_SUPPORTS_COMPLEX
        if((a->dtype == NDARRAY_COMPLEX) || (b->dtype == NDARRAY_COMPLEX)) {
            if(ndarray_matmul_complex_hook != NULL) {
                return ndarray_matmul_complex_hook(MP_OBJ_FROM_PTR(a), MP_OBJ_FROM_PTR(b));
            }
        }
        #endif
        return transform_dot(MP_OBJ_FROM_PTR(a), MP_OBJ_FROM_PTR(b));
    }
    #endif

    // femm-qt item 39: the operands were swapped above; the operator is the plain one
    if((op >= MP_BINARY_OP_REVERSE_OR) && (op <= MP_BINARY_OP_REVERSE_POWER) &&
        (op != MP_BINARY_OP_REVERSE_MAT_MULTIPLY)) {
        op = (mp_binary_op_t)(op - (MP_BINARY_OP_REVERSE_OR - MP_BINARY_OP_OR));
    }

    uint8_t ndim = 0;
    size_t *shape = m_new0(size_t, ULAB_MAX_DIMS);
    int32_t *lstrides = m_new0(int32_t, ULAB_MAX_DIMS);
    int32_t *rstrides = m_new0(int32_t, ULAB_MAX_DIMS);
    uint8_t broadcastable;
    if((op == MP_BINARY_OP_INPLACE_ADD) || (op == MP_BINARY_OP_INPLACE_MULTIPLY) || (op == MP_BINARY_OP_INPLACE_POWER) ||
        (op == MP_BINARY_OP_INPLACE_SUBTRACT) || (op == MP_BINARY_OP_INPLACE_TRUE_DIVIDE)) {
        broadcastable = ndarray_can_broadcast_inplace(lhs, rhs, rstrides);
    } else {
        broadcastable = ndarray_can_broadcast(lhs, rhs, &ndim, shape, lstrides, rstrides);
    }
    if(!broadcastable) {
        mp_raise_ValueError(MP_ERROR_TEXT("operands could not be broadcast together"));
        m_del(size_t, shape, ULAB_MAX_DIMS);
        m_del(int32_t, lstrides, ULAB_MAX_DIMS);
        m_del(int32_t, rstrides, ULAB_MAX_DIMS);
    }
    // the empty arrays have to be treated separately
    uint8_t dtype = NDARRAY_INT16;
    ndarray_obj_t *nd;
    if((lhs->len == 0) || (rhs->len == 0)) {
        switch(op) {
            case MP_BINARY_OP_INPLACE_ADD:
            case MP_BINARY_OP_INPLACE_MULTIPLY:
            case MP_BINARY_OP_INPLACE_SUBTRACT:
            case MP_BINARY_OP_ADD:
            case MP_BINARY_OP_MULTIPLY:
            case MP_BINARY_OP_SUBTRACT:
                // femm-qt: one source of truth. This used to be a hand-kept
                // cascade duplicating ndarray_upcast_dtype()'s table, which is
                // how an empty result could come back a different dtype from a
                // non-empty one -- and every promotion change had to be made
                // twice, in two files, with nothing to catch it if it was not.
                dtype = ndarray_upcast_dtype(lhs->dtype, rhs->dtype);
                return MP_OBJ_FROM_PTR(ndarray_new_linear_array(0, dtype));
                break;

            case MP_BINARY_OP_INPLACE_POWER:
            case MP_BINARY_OP_INPLACE_TRUE_DIVIDE:
            case MP_BINARY_OP_POWER:
            case MP_BINARY_OP_TRUE_DIVIDE:
                return MP_OBJ_FROM_PTR(ndarray_new_linear_array(0, NDARRAY_FLOAT));
                break;

            case MP_BINARY_OP_LESS:
            case MP_BINARY_OP_LESS_EQUAL:
            case MP_BINARY_OP_MORE:
            case MP_BINARY_OP_MORE_EQUAL:
            case MP_BINARY_OP_EQUAL:
            case MP_BINARY_OP_NOT_EQUAL:
                nd = ndarray_new_linear_array(0, NDARRAY_UINT8);
                nd->boolean = 1;
                return MP_OBJ_FROM_PTR(nd);

            // femm-qt (FEMM-MODIFICATIONS.md item 44): every other elementwise
            // operator gives an empty array too -- upstream returned None here,
            // so np.logical_and(E1, E1) and E1 % E1 were None, and item 43's
            // Boolean path then wrote into that None and crashed
            case MP_BINARY_OP_AND:
            case MP_BINARY_OP_OR:
            case MP_BINARY_OP_XOR:
            case MP_BINARY_OP_INPLACE_AND:
            case MP_BINARY_OP_INPLACE_OR:
            case MP_BINARY_OP_INPLACE_XOR:
                nd = ndarray_new_linear_array(0, ndarray_upcast_dtype(lhs->dtype, rhs->dtype));
                nd->boolean = lhs->boolean && rhs->boolean;
                return MP_OBJ_FROM_PTR(nd);
            case MP_BINARY_OP_FLOOR_DIVIDE:
            case MP_BINARY_OP_MODULO:
            case MP_BINARY_OP_INPLACE_FLOOR_DIVIDE:
            case MP_BINARY_OP_INPLACE_MODULO:
                dtype = ndarray_upcast_dtype(lhs->dtype, rhs->dtype);
                if((lhs->dtype == NDARRAY_FLOAT) || (rhs->dtype == NDARRAY_FLOAT)) {
                    dtype = NDARRAY_FLOAT;
                }
                return MP_OBJ_FROM_PTR(ndarray_new_linear_array(0, dtype));

            default:
                return mp_const_none;
                break;
        }
    }

    // femm-qt: anything still carrying an int32 at this point is an integer-only
    // operation -- the float and complex combinations were widened above. One
    // kernel covers all of them, so none of the dtype chains below has to grow
    // an int32 row and column. See the NDARRAY_INT32 note in ndarray.h.
    //
    // The upcast test is not redundant with the two dtype tests. A pair where
    // NEITHER operand is int32 can still PRODUCE one -- uint16 with int16, and
    // int8 with uint16, both of which need a wider signed type than either
    // holds (see ndarray_upcast_dtype). Without this the pair would fall
    // through to the chains below, whose trailing branch assumes float and
    // would reinterpret the bytes. The kernel itself needs nothing: it reads
    // each operand through ndarray_get_int32_function(), which already covers
    // every integer dtype.
    // femm-qt item 20: a true division never comes here. int32 operands of one
    // were widened to float above, and a pair that only PROMOTES to int32
    // (uint16 / int16, int8 / uint16) raised "unsupported types" in the int32
    // kernel, which has no division; ndarray_binary_true_divide() reads any
    // integer operand as a float.
    if((op != MP_BINARY_OP_TRUE_DIVIDE) &&
       ((lhs->dtype == NDARRAY_INT32) || (rhs->dtype == NDARRAY_INT32) ||
        (ndarray_upcast_dtype(lhs->dtype, rhs->dtype) == NDARRAY_INT32))) {
        if((op == MP_BINARY_OP_INPLACE_ADD) || (op == MP_BINARY_OP_INPLACE_SUBTRACT) ||
           (op == MP_BINARY_OP_INPLACE_MULTIPLY) || (op == MP_BINARY_OP_INPLACE_MODULO) ||
           (op == MP_BINARY_OP_INPLACE_POWER) || (op == MP_BINARY_OP_INPLACE_TRUE_DIVIDE)) {
            return ndarray_inplace_int32(op, lhs, rhs, rstrides);
        }
        return ndarray_binary_int32(op, lhs, rhs, ndim, shape, lstrides, rstrides);
    }

    #if ULAB_SUPPORTS_COMPLEX
    // femm-qt (FEMM-MODIFICATIONS.md item 40): in-place + - * / ** with a complex
    // operand -- z += 1j, z *= w -- which upstream refused ("not implemented for
    // complex dtype"). The plain operator's result is assigned into the left
    // array's own storage, so a view is updated in place as numpy's is. A real
    // array with a complex right operand is refused, as numpy refuses it (the
    // complex result cannot be stored into a float array).
    if(((lhs->dtype == NDARRAY_COMPLEX) || (rhs->dtype == NDARRAY_COMPLEX)) &&
       ((op == MP_BINARY_OP_INPLACE_ADD) || (op == MP_BINARY_OP_INPLACE_SUBTRACT) ||
        (op == MP_BINARY_OP_INPLACE_MULTIPLY) || (op == MP_BINARY_OP_INPLACE_TRUE_DIVIDE) ||
        (op == MP_BINARY_OP_INPLACE_POWER))) {
        if(lhs->dtype != NDARRAY_COMPLEX) {
            mp_raise_TypeError(MP_ERROR_TEXT("cannot cast a complex result into a real array in place"));
        }
        mp_binary_op_t plain = (mp_binary_op_t)(op - (MP_BINARY_OP_INPLACE_OR - MP_BINARY_OP_OR));
        mp_obj_t res = ndarray_binary_op(plain, lobj, robj);
        ndarray_assign_view(lhs, MP_OBJ_TO_PTR(res));
        return lobj;
    }
    // femm-qt (FEMM-MODIFICATIONS.md item 33): ** and the orderings with a
    // complex operand, femm_binary_complex(); % and // of one are refused, as
    // numpy refuses them (upstream returned zeros for both)
    if((lhs->dtype == NDARRAY_COMPLEX) || (rhs->dtype == NDARRAY_COMPLEX)) {
        if((op == MP_BINARY_OP_POWER) || (op == MP_BINARY_OP_LESS) || (op == MP_BINARY_OP_LESS_EQUAL) ||
           (op == MP_BINARY_OP_MORE) || (op == MP_BINARY_OP_MORE_EQUAL)) {
            return femm_binary_complex(op, lhs, rhs, ndim, shape, lstrides, rstrides);
        }
        if((op == MP_BINARY_OP_MODULO) || (op == MP_BINARY_OP_FLOOR_DIVIDE) ||
           (op == MP_BINARY_OP_INPLACE_MODULO) || (op == MP_BINARY_OP_INPLACE_FLOOR_DIVIDE)) {
            mp_raise_TypeError(MP_ERROR_TEXT("% and // are not defined for complex numbers"));
        }
    }
    #endif

    switch(op) {
        // first the in-place operators
        #if NDARRAY_HAS_INPLACE_ADD
        case MP_BINARY_OP_INPLACE_ADD:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            return ndarray_inplace_ams(lhs, rhs, rstrides, op);
            break;
        #endif
        #if NDARRAY_HAS_INPLACE_MODULO
        case MP_BINARY_OP_INPLACE_MODULO:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            // femm-qt (item 17): numpy's definition, not C's
            return femm_inplace_modulo(lhs, rhs, rstrides);
            break;
        #endif
        #if NDARRAY_HAS_INPLACE_MULTIPLY
        case MP_BINARY_OP_INPLACE_MULTIPLY:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            return ndarray_inplace_ams(lhs, rhs, rstrides, op);
            break;
        #endif
        #if NDARRAY_HAS_INPLACE_POWER
        case MP_BINARY_OP_INPLACE_POWER:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            return ndarray_inplace_power(lhs, rhs, rstrides);
            break;
        #endif
        #if NDARRAY_HAS_INPLACE_SUBTRACT
        case MP_BINARY_OP_INPLACE_SUBTRACT:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            return ndarray_inplace_ams(lhs, rhs, rstrides, op);
            break;
        #endif
        #if NDARRAY_HAS_INPLACE_TRUE_DIVIDE
        case MP_BINARY_OP_INPLACE_TRUE_DIVIDE:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            return ndarray_inplace_divide(lhs, rhs, rstrides);
            break;
        #endif
        // end if in-place operators

        #if NDARRAY_HAS_BINARY_OP_LESS
        case MP_BINARY_OP_LESS:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            // here we simply swap the operands
            return ndarray_binary_more(rhs, lhs, ndim, shape, rstrides, lstrides, MP_BINARY_OP_MORE);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_LESS_EQUAL
        case MP_BINARY_OP_LESS_EQUAL:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            // here we simply swap the operands
            return ndarray_binary_more(rhs, lhs, ndim, shape, rstrides, lstrides, MP_BINARY_OP_MORE_EQUAL);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_EQUAL
        case MP_BINARY_OP_EQUAL:
            return ndarray_binary_equality(lhs, rhs, ndim, shape, lstrides, rstrides, MP_BINARY_OP_EQUAL);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_NOT_EQUAL
        case MP_BINARY_OP_NOT_EQUAL:
            return ndarray_binary_equality(lhs, rhs, ndim, shape, lstrides, rstrides, MP_BINARY_OP_NOT_EQUAL);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_ADD
        case MP_BINARY_OP_ADD:
            return ndarray_binary_add(lhs, rhs, ndim, shape, lstrides, rstrides);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_MODULO
        case MP_BINARY_OP_MODULO:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            // femm-qt (item 17): numpy's definition, not C's
            return femm_binary_floormod(op, lhs, rhs, ndim, shape, lstrides, rstrides);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_MULTIPLY
        case MP_BINARY_OP_MULTIPLY:
            return ndarray_binary_multiply(lhs, rhs, ndim, shape, lstrides, rstrides);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_MORE
        case MP_BINARY_OP_MORE:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            return ndarray_binary_more(lhs, rhs, ndim, shape, lstrides, rstrides, MP_BINARY_OP_MORE);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_MORE_EQUAL
        case MP_BINARY_OP_MORE_EQUAL:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            return ndarray_binary_more(lhs, rhs, ndim, shape, lstrides, rstrides, MP_BINARY_OP_MORE_EQUAL);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_SUBTRACT
        case MP_BINARY_OP_SUBTRACT:
            return ndarray_binary_subtract(lhs, rhs, ndim, shape, lstrides, rstrides);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_TRUE_DIVIDE
        case MP_BINARY_OP_TRUE_DIVIDE:
            return ndarray_binary_true_divide(lhs, rhs, ndim, shape, lstrides, rstrides);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_POWER
        case MP_BINARY_OP_POWER:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            return ndarray_binary_power(lhs, rhs, ndim, shape, lstrides, rstrides);
            break;
        #endif
        #if NDARRAY_HAS_BINARY_OP_OR | NDARRAY_HAS_BINARY_OP_XOR | NDARRAY_HAS_BINARY_OP_AND
        case MP_BINARY_OP_OR:
        case MP_BINARY_OP_XOR:
        case MP_BINARY_OP_AND:
            return ndarray_binary_logical(lhs, rhs, ndim, shape, lstrides, rstrides, op);
        #endif
        #if NDARRAY_HAS_BINARY_OP_FLOOR_DIVIDE
        case MP_BINARY_OP_FLOOR_DIVIDE:
            COMPLEX_DTYPE_NOT_IMPLEMENTED(lhs->dtype);
            // femm-qt (item 17): numpy's definition, and no crash on an integer 0
            return femm_binary_floormod(op, lhs, rhs, ndim, shape, lstrides, rstrides);
            break;
        #endif
        default:
            return MP_OBJ_NULL; // op not supported
            break;
    }
    return MP_OBJ_NULL;
}
#endif /* NDARRAY_HAS_BINARY_OPS || NDARRAY_HAS_INPLACE_OPS */

#if NDARRAY_HAS_UNARY_OPS
mp_obj_t ndarray_unary_op(mp_unary_op_t op, mp_obj_t self_in) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    ndarray_obj_t *ndarray = NULL;

    switch (op) {
        #if NDARRAY_HAS_UNARY_OP_ABS
        case MP_UNARY_OP_ABS:
            #if ULAB_SUPPORTS_COMPLEX
            if(self->dtype == NDARRAY_COMPLEX) {
                int32_t *strides = strides_from_shape(self->shape, NDARRAY_FLOAT);
                ndarray_obj_t *target = ndarray_new_ndarray(self->ndim, self->shape, strides, NDARRAY_FLOAT, NULL);
                ndarray = MP_OBJ_TO_PTR(carray_abs(self, target));
            } else {
            #endif
                ndarray = ndarray_copy_view(self);
                // if Boolean, NDARRAY_UINT8, or NDARRAY_UINT16, there is nothing to do
                if(self->dtype == NDARRAY_INT8) {
                    int8_t *array = (int8_t *)ndarray->array;
                    for(size_t i=0; i < self->len; i++, array++) {
                        if(*array < 0) *array = -(*array);
                    }
                } else if(self->dtype == NDARRAY_INT16) {
                    int16_t *array = (int16_t *)ndarray->array;
                    for(size_t i=0; i < self->len; i++, array++) {
                        if(*array < 0) *array = -(*array);
                    }
                } else if(self->dtype == NDARRAY_INT32) {
                    int32_t *array = (int32_t *)ndarray->array;
                    for(size_t i=0; i < self->len; i++, array++) {
                        if(*array < 0) *array = -(*array);
                    }
                } else if(self->dtype == NDARRAY_FLOAT) {
                    // femm-qt (FEMM-MODIFICATIONS.md item 57): fabs, so that
                    // abs(-0.0) is 0.0 as numpy's and C's (x < 0 left it -0.0).
                    // And for floats only: this was a bare else, so a uint8,
                    // uint16 or Boolean array -- "nothing to do", as the comment
                    // above says -- had its bytes read and negated as doubles,
                    // len of them, past the end of its buffer: abs of a uint8
                    // array holding 128 gave 0 (the ufunc sweep, 29 Nov 2026)
                    mp_float_t *array = (mp_float_t *)ndarray->array;
                    for(size_t i=0; i < self->len; i++, array++) {
                        *array = MICROPY_FLOAT_C_FUN(fabs)(*array);
                    }
                }
            #if ULAB_SUPPORTS_COMPLEX
            }
            #endif
            return MP_OBJ_FROM_PTR(ndarray);
            break;
        #endif
        #if NDARRAY_HAS_UNARY_OP_INVERT
        case MP_UNARY_OP_INVERT:
            #if ULAB_SUPPORTS_COMPLEX
            if(self->dtype == NDARRAY_FLOAT || self->dtype == NDARRAY_COMPLEX) {
            #else
            if(self->dtype == NDARRAY_FLOAT) {
            #endif
                mp_raise_ValueError(MP_ERROR_TEXT("operation is not supported for given type"));
            }
            // we can invert the content byte by byte, no need to distinguish between different dtypes
            ndarray = ndarray_copy_view(self); // from this point, this is a dense copy
            uint8_t *array = (uint8_t *)ndarray->array;
            if(ndarray->boolean) {
                for(size_t i=0; i < ndarray->len; i++, array++) *array = *array ^ 0x01;
            } else {
                uint8_t itemsize = ulab_binary_get_size(self->dtype);
                for(size_t i=0; i < ndarray->len*itemsize; i++, array++) *array ^= 0xFF;
            }
            return MP_OBJ_FROM_PTR(ndarray);
            break;
        #endif
        #if NDARRAY_HAS_UNARY_OP_LEN
        case MP_UNARY_OP_LEN:
            return mp_obj_new_int(self->shape[ULAB_MAX_DIMS - self->ndim]);
            break;
        #endif
        // femm-qt (FEMM-MODIFICATIONS.md item 35): bool() of an array, as numpy.
        // ulab had no case for it, so MicroPython fell back to len() != 0 and
        // every non-empty array was True: bool(np.array([False])) was True,
        // and `if a > 5:` on a one-element array always taken. One element: its
        // own truth. None, or more than one: numpy's ValueError (numpy 2's
        // rule for an empty array; numpy 1 said False with a warning).
        case MP_UNARY_OP_BOOL: {
            if(self->len == 0) {
                mp_raise_ValueError(MP_ERROR_TEXT("the truth value of an empty array is ambiguous"));
            }
            if(self->len > 1) {
                mp_raise_ValueError(MP_ERROR_TEXT("the truth value of an array with more than one element is ambiguous; use a.any() or a.all()"));
            }
            #if ULAB_SUPPORTS_COMPLEX
            if(self->dtype == NDARRAY_COMPLEX) {
                mp_float_t *c = (mp_float_t *)self->array;
                return mp_obj_new_bool((c[0] != MICROPY_FLOAT_CONST(0.0)) || (c[1] != MICROPY_FLOAT_CONST(0.0)));
            }
            #endif
            return mp_obj_new_bool(ndarray_get_float_value(self->array, self->dtype) != MICROPY_FLOAT_CONST(0.0));
        }
        #if NDARRAY_HAS_UNARY_OP_NEGATIVE
        case MP_UNARY_OP_NEGATIVE:
            // femm-qt item 43: numpy refuses - of a Boolean array (~ is its not)
            if(self->boolean) {
                mp_raise_TypeError(MP_ERROR_TEXT("The numpy boolean negative, the `-` operator, is not supported, use the `~` operator or the logical_not function instead."));
            }
            ndarray = ndarray_copy_view(self); // from this point, this is a dense copy
            if(self->dtype == NDARRAY_UINT8) {
                uint8_t *array = (uint8_t *)ndarray->array;
                for(size_t i=0; i < self->len; i++, array++) *array = -(*array);
            } else if(self->dtype == NDARRAY_INT8) {
                int8_t *array = (int8_t *)ndarray->array;
                for(size_t i=0; i < self->len; i++, array++) *array = -(*array);
            } else if(self->dtype == NDARRAY_UINT16) {
                uint16_t *array = (uint16_t *)ndarray->array;
                for(size_t i=0; i < self->len; i++, array++) *array = -(*array);
            } else if(self->dtype == NDARRAY_INT16) {
                int16_t *array = (int16_t *)ndarray->array;
                for(size_t i=0; i < self->len; i++, array++) *array = -(*array);
            } else if(self->dtype == NDARRAY_INT32) {
                int32_t *array = (int32_t *)ndarray->array;
                for(size_t i=0; i < self->len; i++, array++) *array = -(*array);
            } else {
                mp_float_t *array = (mp_float_t *)ndarray->array;
                size_t len = self->len;
                #if ULAB_SUPPORTS_COMPLEX
                if(self->dtype == NDARRAY_COMPLEX) {
                    len *= 2;
                }
                #endif
                for(size_t i=0; i < len; i++, array++) *array = -(*array);
            }
            return MP_OBJ_FROM_PTR(ndarray);
            break;
        #endif
        #if NDARRAY_HAS_UNARY_OP_POSITIVE
        case MP_UNARY_OP_POSITIVE:
            return MP_OBJ_FROM_PTR(ndarray_copy_view(self));
        #endif

        default:
            return MP_OBJ_NULL; // operator not supported
            break;
    }
}
#endif /* NDARRAY_HAS_UNARY_OPS */

#if NDARRAY_HAS_TRANSPOSE
// We have to implement the T property separately, for the property can't take keyword arguments

#if ULAB_MAX_DIMS == 1
// isolating the one-dimensional case saves space, because the transpose is sort of meaningless 
mp_obj_t ndarray_T(mp_obj_t self_in) {
    return self_in;
}
#else
mp_obj_t ndarray_T(mp_obj_t self_in) {
    // without argument, simply return a view with axes in reverse order
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if(self->ndim == 1) {
        return self_in;
    }
    size_t *shape = m_new(size_t, self->ndim);
    int32_t *strides = m_new(int32_t, self->ndim);
    for(uint8_t i = 0; i < self->ndim; i++) {
        shape[ULAB_MAX_DIMS - 1 - i] = self->shape[ULAB_MAX_DIMS - self->ndim + i];
        strides[ULAB_MAX_DIMS - 1 - i] = self->strides[ULAB_MAX_DIMS - self->ndim + i];
    }
    ndarray_obj_t *ndarray = ndarray_new_view(self, self->ndim, shape, strides, 0);
    return MP_OBJ_FROM_PTR(ndarray);
}
#endif /* ULAB_MAX_DIMS == 1 */

MP_DEFINE_CONST_FUN_OBJ_1(ndarray_T_obj, ndarray_T);

# if ULAB_MAX_DIMS == 1
// again, nothing to do, if there is only one dimension, though, the arguments might still have to be parsed...
mp_obj_t ndarray_transpose(mp_obj_t self_in) {
    return self_in;
}

MP_DEFINE_CONST_FUN_OBJ_1(ndarray_transpose_obj, ndarray_transpose);
#else
mp_obj_t ndarray_transpose(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
        { MP_QSTR_axes, MP_ARG_OBJ, { .u_rom_obj = MP_ROM_NONE } },
    };

    mp_arg_val_t args[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all(n_args, pos_args, kw_args, MP_ARRAY_SIZE(allowed_args), allowed_args, args);

    ndarray_obj_t *self = MP_OBJ_TO_PTR(args[0].u_obj);

    if(self->ndim == 1) {
        return args[0].u_obj;
    }

    size_t *shape = m_new(size_t, self->ndim);
    int32_t *strides = m_new(int32_t, self->ndim);
    uint8_t *order = m_new(uint8_t, self->ndim);

    mp_obj_t axes = args[1].u_obj;

    if(axes == mp_const_none) {
        // simply swap the order of the axes
        for(uint8_t i = 0; i < self->ndim; i++) {
            order[i] = self->ndim - 1 - i;
        }
    } else {
        if(!mp_obj_is_type(axes, &mp_type_tuple)) {
            mp_raise_TypeError(MP_ERROR_TEXT("keyword argument must be tuple of integers"));
        }
        // start with the straight array, and then swap only those specified in the argument
        for(uint8_t i = 0; i < self->ndim; i++) {
            order[i] = i;
        }

        mp_obj_tuple_t *axes_tuple = MP_OBJ_TO_PTR(axes);

        if(axes_tuple->len > self->ndim) {
            mp_raise_ValueError(MP_ERROR_TEXT("too many axes specified"));
        }

        for(uint8_t i = 0; i < axes_tuple->len; i++) {
            int32_t ax = mp_obj_get_int(axes_tuple->items[i]);
            if((ax >= self->ndim) || (ax < 0)) {
                mp_raise_ValueError(MP_ERROR_TEXT("axis index out of bounds"));
            } else {
                order[i] = (uint8_t)ax;
                // TODO: check that no two identical numbers appear in the tuple
                for(uint8_t j = 0; j < i; j++) {
                    if(order[i] == order[j]) {
                        mp_raise_ValueError(MP_ERROR_TEXT("repeated indices"));
                    }
                }
            }
        }
    }

    uint8_t axis_offset = ULAB_MAX_DIMS - self->ndim;
    for(uint8_t i = 0; i < self->ndim; i++) {
        shape[axis_offset + i] = self->shape[axis_offset + order[i]];
        strides[axis_offset + i] = self->strides[axis_offset + order[i]];
    }

    ndarray_obj_t *ndarray = ndarray_new_view(self, self->ndim, shape, strides, 0);
    return MP_OBJ_FROM_PTR(ndarray);
}

MP_DEFINE_CONST_FUN_OBJ_KW(ndarray_transpose_obj, 1, ndarray_transpose);
#endif /* ULAB_MAX_DIMS == 1 */
#endif /* NDARRAY_HAS_TRANSPOSE */

#if ULAB_MAX_DIMS > 1
#if NDARRAY_HAS_RESHAPE
mp_obj_t ndarray_reshape_core(mp_obj_t oin, mp_obj_t _shape, bool inplace) {
    ndarray_obj_t *source = MP_OBJ_TO_PTR(oin);
    if(!mp_obj_is_type(_shape, &mp_type_tuple) && !mp_obj_is_int(_shape)) {
        mp_raise_TypeError(MP_ERROR_TEXT("shape must be integer or tuple of integers"));
    }

    mp_obj_tuple_t *shape;

    if(mp_obj_is_int(_shape)) {
        mp_obj_t *items = m_new(mp_obj_t, 1);
        items[0] = _shape;
        shape = mp_obj_new_tuple(1, items);
    } else { // at this point it's certain that _shape is a tuple
        shape = MP_OBJ_TO_PTR(_shape);
    }

    if(shape->len > ULAB_MAX_DIMS) {
        mp_raise_ValueError(MP_ERROR_TEXT("maximum number of dimensions is " MP_STRINGIFY(ULAB_MAX_DIMS)));
    }

    size_t new_length = 1;
    size_t *new_shape = m_new0(size_t, ULAB_MAX_DIMS);
    uint8_t unknown_dim = 0;
    uint8_t unknown_index = 0;

    for(uint8_t i = 0; i < shape->len; i++) {
        int32_t ax_len = mp_obj_get_int(shape->items[shape->len - i - 1]);
        if(ax_len >= 0) {
            new_shape[ULAB_MAX_DIMS - i - 1] = (size_t)ax_len;
            new_length *= new_shape[ULAB_MAX_DIMS - i - 1];
        } else {
            unknown_dim++;
            unknown_index = ULAB_MAX_DIMS - i - 1;
        }
    }

    if(unknown_dim > 1) {
        mp_raise_ValueError(MP_ERROR_TEXT("can only specify one unknown dimension"));
    } else if(unknown_dim == 1) {
        new_shape[unknown_index] = source->len / new_length;
        new_length = source->len;
    }

    if(source->len != new_length) {
        mp_raise_ValueError(MP_ERROR_TEXT("cannot reshape array"));
    }

    ndarray_obj_t *ndarray;
    if(ndarray_is_dense(source)) {
        int32_t *new_strides = strides_from_shape(new_shape, source->dtype);
        if(inplace) {
            for(uint8_t i = 0; i < ULAB_MAX_DIMS; i++) {
                source->shape[i] = new_shape[i];
                source->strides[i] = new_strides[i];
            }
            return MP_OBJ_FROM_PTR(oin);
        } else {
            ndarray = ndarray_new_view(source, shape->len, new_shape, new_strides, 0);
        }
    } else {
        if(inplace) {
            mp_raise_ValueError(MP_ERROR_TEXT("cannot assign new shape"));
        }
        ndarray = ndarray_new_dense_ndarray(shape->len, new_shape, source->dtype);
        ndarray_copy_array(source, ndarray, 0);
    }
    return MP_OBJ_FROM_PTR(ndarray);
}

mp_obj_t ndarray_reshape(mp_obj_t oin, mp_obj_t _shape) {
    return ndarray_reshape_core(oin, _shape, 0);
}

MP_DEFINE_CONST_FUN_OBJ_2(ndarray_reshape_obj, ndarray_reshape);
#endif /* NDARRAY_HAS_RESHAPE */
#endif /* ULAB_MAX_DIMS > 1 */

#if ULAB_NUMPY_HAS_NDINFO
mp_obj_t ndarray_info(mp_obj_t obj_in) {
    if(!mp_obj_is_type(obj_in, &ulab_ndarray_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("function is defined for ndarrays only"));
    }
    ndarray_obj_t *ndarray = MP_OBJ_TO_PTR(obj_in);
    mp_printf(MP_PYTHON_PRINTER, "class: ndarray\n");
    mp_printf(MP_PYTHON_PRINTER, "shape: (");
    if(ndarray->ndim == 1) {
        mp_printf(MP_PYTHON_PRINTER, "%d,", ndarray->shape[ULAB_MAX_DIMS-1]);
    } else {
        for(uint8_t i=0; i < ndarray->ndim-1; i++) mp_printf(MP_PYTHON_PRINTER, "%d, ", ndarray->shape[i]);
        mp_printf(MP_PYTHON_PRINTER, "%d", ndarray->shape[ULAB_MAX_DIMS-1]);
    }
    mp_printf(MP_PYTHON_PRINTER, ")\n");
    mp_printf(MP_PYTHON_PRINTER, "strides: (");
    if(ndarray->ndim == 1) {
        mp_printf(MP_PYTHON_PRINTER, "%d,", ndarray->strides[ULAB_MAX_DIMS-1]);
    } else {
        for(uint8_t i=0; i < ndarray->ndim-1; i++) mp_printf(MP_PYTHON_PRINTER, "%d, ", ndarray->strides[i]);
        mp_printf(MP_PYTHON_PRINTER, "%d", ndarray->strides[ULAB_MAX_DIMS-1]);
    }
    mp_printf(MP_PYTHON_PRINTER, ")\n");
    mp_printf(MP_PYTHON_PRINTER, "itemsize: %d\n", ndarray->itemsize);
    mp_printf(MP_PYTHON_PRINTER, "data pointer: 0x%p\n", ndarray->array);
    mp_printf(MP_PYTHON_PRINTER, "type: ");
    if(ndarray->boolean) {
        mp_printf(MP_PYTHON_PRINTER, "bool\n");
    } else if(ndarray->dtype == NDARRAY_UINT8) {
        mp_printf(MP_PYTHON_PRINTER, "uint8\n");
    } else if(ndarray->dtype == NDARRAY_INT8) {
        mp_printf(MP_PYTHON_PRINTER, "int8\n");
    } else if(ndarray->dtype == NDARRAY_UINT16) {
        mp_printf(MP_PYTHON_PRINTER, "uint16\n");
    } else if(ndarray->dtype == NDARRAY_INT16) {
        mp_printf(MP_PYTHON_PRINTER, "int16\n");
    } else if(ndarray->dtype == NDARRAY_FLOAT) {
        mp_printf(MP_PYTHON_PRINTER, "float\n");
    }
    return mp_const_none;
}

MP_DEFINE_CONST_FUN_OBJ_1(ndarray_info_obj, ndarray_info);
#endif

// (the get_buffer protocol returns 0 for success, 1 for failure)
mp_int_t ndarray_get_buffer(mp_obj_t self_in, mp_buffer_info_t *bufinfo, mp_uint_t flags) {
    ndarray_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if(!ndarray_is_dense(self)) {
        return 1;
    }
    bufinfo->len = self->itemsize * self->len;
    bufinfo->buf = self->array;
    bufinfo->typecode = self->dtype;
    return 0;
}
