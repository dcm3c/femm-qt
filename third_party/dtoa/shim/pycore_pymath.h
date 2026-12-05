// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// shim/pycore_pymath.h -- the one setting pycore_dtoa.h takes from CPython's
// pycore_pymath.h: the short float repr (dtoa.c's correctly rounded
// conversions) is on. CPython turns it off only on a platform whose doubles
// it cannot rely on, which no FEMM platform is. See FEMM-VENDORED.md.
#ifndef FEMM_DTOA_SHIM_PYMATH_H
#define FEMM_DTOA_SHIM_PYMATH_H
#define _PY_SHORT_FLOAT_REPR 1
#endif
