// shim/pycore_interp_structs.h -- the part of CPython's
// Include/internal/pycore_interp_structs.h (v3.15.2) that dtoa.c uses:
// struct Bigint and the conversions' state (struct _dtoa_state), copied as
// they stand there (Python Software Foundation License, common/LICENSE.python),
// and an interpreter state holding only that. See FEMM-VENDORED.md.
#ifndef FEMM_DTOA_SHIM_INTERP_STRUCTS_H
#define FEMM_DTOA_SHIM_INTERP_STRUCTS_H

#include "Python.h"
#include "pycore_pymath.h"

struct
Bigint {
    struct Bigint *next;
    int k, maxwds, sign, wds;
    uint32_t x[1];
};

#if defined(Py_USING_MEMORY_DEBUGGER) || _PY_SHORT_FLOAT_REPR == 0

struct _dtoa_state {
    int _not_used;
};

#else  // !Py_USING_MEMORY_DEBUGGER && _PY_SHORT_FLOAT_REPR != 0

/* The size of the Bigint freelist */
#define Bigint_Kmax 7

/* The size of the cached powers of 5 array */
#define Bigint_Pow5size 8

#ifndef PRIVATE_MEM
#define PRIVATE_MEM 2304
#endif
#define Bigint_PREALLOC_SIZE \
    ((PRIVATE_MEM+sizeof(double)-1)/sizeof(double))

struct _dtoa_state {
    // p5s is an array of powers of 5 of the form:
    // 5**(2**(i+2)) for 0 <= i < Bigint_Pow5size
    struct Bigint *p5s[Bigint_Pow5size];
    // XXX This should be freed during runtime fini.
    struct Bigint *freelist[Bigint_Kmax+1];
    double preallocated[Bigint_PREALLOC_SIZE];
    double *preallocated_next;
};

#endif  // !Py_USING_MEMORY_DEBUGGER

// femm: the interpreter state, reduced to the conversions' state. There is
// one (femm_dtoa.c), used from the thread that runs scripts.
struct _is {
    struct _dtoa_state dtoa;
};

#endif
