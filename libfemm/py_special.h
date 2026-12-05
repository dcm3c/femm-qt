// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// py_special.h -- register _sp, scipy.special's functions computed by xsf, into
// the femm module. Call once from init_py(), before the init script runs.

#ifndef PY_SPECIAL_H
#define PY_SPECIAL_H

void register_special();

#endif // PY_SPECIAL_H
