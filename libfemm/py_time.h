// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// py_time.h - the clocks of the time module for the embedded interpreter
// (`_femm_time`; pylib/time.py is the module a script imports).
#ifndef PY_TIME_H
#define PY_TIME_H

// Build the `_femm_time` module. Called once from init_py().
void register_time_py();

#endif  // PY_TIME_H
