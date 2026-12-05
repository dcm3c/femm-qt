// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// shim/Python.h -- what CPython's dtoa.c takes from <Python.h>, and nothing
// else, so that dtoa.c (third_party/dtoa/, unmodified) compiles outside
// CPython. Only dtoa.c and femm_dtoa.c see this directory; it is not a
// Python header for anything else. See FEMM-VENDORED.md.
#ifndef FEMM_DTOA_SHIM_PYTHON_H
#define FEMM_DTOA_SHIM_PYTHON_H

#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef ptrdiff_t Py_ssize_t;

// dtoa.c's memory: its own pools first, then these
#define PyMem_Malloc malloc
#define PyMem_Free free

// _PyDtoa_Init's status value
typedef struct { int failed; } PyStatus;
#define PyStatus_Ok() ((PyStatus){0})
#define PyStatus_NoMemory() ((PyStatus){1})

// a deliberate fall-through in a switch
#if defined(__GNUC__) && __GNUC__ >= 7
#define _Py_FALLTHROUGH __attribute__((fallthrough))
#else
#define _Py_FALLTHROUGH do { } while (0)
#endif

// The layout of a double. Every platform FEMM is built for (x86-64, arm64)
// stores IEEE 754 doubles little-endian, with integers of the same order.
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_BIG_ENDIAN__
#define DOUBLE_IS_BIG_ENDIAN_IEEE754
#define WORDS_BIGENDIAN
#else
#define DOUBLE_IS_LITTLE_ENDIAN_IEEE754
#endif

typedef struct _is PyInterpreterState;

#endif
