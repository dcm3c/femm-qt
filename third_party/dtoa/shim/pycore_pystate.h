// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// shim/pycore_pystate.h -- where dtoa.c finds its state: the one instance in
// femm_dtoa.c. See FEMM-VENDORED.md.
#ifndef FEMM_DTOA_SHIM_PYSTATE_H
#define FEMM_DTOA_SHIM_PYSTATE_H

#include "pycore_interp_structs.h"

extern PyInterpreterState femm_dtoa_interp;
#define _PyInterpreterState_GET() (&femm_dtoa_interp)

#endif
