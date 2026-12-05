# NumpyAdditionsTest.py -- the numpy that scripts see, against CPython numpy
# (CPython; drives femm_headless; needs numpy).
#
# Scripts' numpy is ulab behind femm-qt's proxy (libfemm/py_init_script.cpp).
# This row holds what was added to it on 26 Nov 2026, each case evaluated by
# the CPython running the suite AND by the engine, the two results compared
# in one canonical form (dtype, shape and every value exactly; a few
# reductions to 12 digits, since their summation order is numpy's own):
#
#  1. INDEXING (ulab, ndarray.c, FEMM-MODIFICATIONS.md item 12): integer
#     arrays and lists, negative indices, Boolean masks picking rows of a 2-D
#     array or elements of a same-shape one, lists of bools, None (newaxis);
#     reading and assignment, broadcasting of assigned values, views as the
#     indexed array, and the refusals (out of bounds, wrong mask length, a
#     float index, a value array of the wrong shape).
#  2. METHODS (ulab, ulab.c, item 13): a.max() ... z.conj() are the numpy
#     functions of the same name, complex arrays included.
#     Also a.astype(dtype) (numpy.array(a, dtype)) and a.ravel().
#  3. PROXY FUNCTIONS: unique, searchsorted, round/around (half to even,
#     decimals, integer dtypes, scalars), concatenate (dtype promotion, lists,
#     empty arrays, axis=None), logical_not/and/or/xor, ravel, and angle
#     (now one arctan2 over the array, not a Python loop).
#  4. sys.stdout.flush() and sys.stderr.flush() exist (MicroPython patch 11):
#     the engine script calls both before it reports.
# 10-14. NUMPY NAMES (28 Nov 2026): every public name of numpy 2.5 that fits
#     rank <= 2 arrays and ulab's dtypes -- 127 added, by group: 10 the
#     aliases and one-liners (amax, atan2, matmul, gcd, ldexp, logaddexp,
#     vdot, linalg.vector_norm, ...); 11 sets, selection and placement (isin,
#     union1d, unique_counts, lexsort, select, piecewise, put, copyto, ...),
#     with np.sort of a nan and unique's first index fixed on the way; 12
#     indexing and shape helpers (tril_indices, ix_, unravel_index,
#     take_along_axis, broadcast_to, block, resize, ...); 13 windows, i0,
#     base_repr, geomspace, the nan variants, histogram2d; 14 the index tricks
#     (r_, c_, mgrid, ogrid, s_), pad, poly1d, fft.rfft2/irfft2/hfft/ihfft.
#     Left out on purpose: text and file formats, results past two
#     dimensions (refused by name: see EXTRA_ENGINE_ONLY), dtypes ulab does
#     not have, and what an embedded engine has no use for.
#  9. COMPLEX ARRAYS (28 Nov 2026): a copy keeps inf+infj and -0.0 (the proxy
#     copied by * (1+0j), which made nan), np.full with a complex value
#     (ulab item 45), np.array of a list of complex arrays, np.sum/mean of
#     them along an axis, and np.where with a complex operand (by a mask).
#  8. THE NUMPY GAP SWEEP, STEPS 3b AND 3c: numpy's signatures over ulab's
#     functions, scalars on the left, complex in place, pair indexing,
#     norm, cmath.rect, and numpy's Boolean arithmetic.
#  7. THE NUMPY GAP SWEEP, STEP 3a: numpy's names ulab lacks (shims in the proxy)
#     and more array methods, call by call.
#  6. THE NUMPY GAP SWEEP, STEP 1: the crashes and silently wrong results it
#     found in ulab (FEMM-MODIFICATIONS.md items 19-35), call by call.
#  5. INVERSE TRIG AND HYPERBOLIC FUNCTIONS, AND numpy.emath: arccos/acos ...
#     arctanh/atanh by both spellings as numpy (nan outside the domain for a
#     real argument, complex for complex input); a complex scalar or a list
#     holding one through the shared helper of sqrt, log, sin ... (a complex
#     scalar reached ulab's real function: np.log(-1+0j) was array([nan+0j]));
#     np.emath's nine functions as numpy.emath, real wherever every element is
#     inside the domain and complex otherwise, on numpy.emath's side of the
#     branch cut (MATLAB takes the other side for x > 1 in arccos/arcsin and
#     x < -1 in arctanh).
#
# DIVERGENCES lists the cases where the engine differs from numpy on purpose,
# with the result it must give instead; anything else that differs fails.
#
# Usage:  python3 NumpyAdditionsTest.py [path-to-femm_headless]
# Works in a temporary folder, removed afterwards. Exits nonzero on any
# violation.

import os, shutil, subprocess, sys, tempfile
try:
    import numpy as np
except ImportError:
    print("NumpyAdditions SKIP (needs numpy in the Python that runs the suite)")
    sys.exit(0)
if sys.version_info < (3, 14):
    # the cases write complex arrays as 1.5 - 0j, whose sign of zero is the
    # reference's mixed real/complex arithmetic: C11 Annex G from 3.14, which
    # the engine follows (MicroPython patch 15)
    print("NumpyAdditions SKIP (the reference is CPython >= 3.14; this is %d.%d -- "
          "set FEMM_SUITE_PYTHON)" % sys.version_info[:2])
    sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless"))
PORT = 48161

# Every case starts from these. dtypes are given explicitly: ulab makes a
# list of integers a float array, numpy an integer one (a known difference,
# not under test here).
SETUP = """
a1 = np.array([10., 11., 12., 13., 14.])
i1 = np.array([10, 11, 12, 13, 14], dtype=np.int16)
u1 = np.array([1, 2, 250], dtype=np.uint8)
s1 = np.array([-3, 4], dtype=np.int8)
w1 = np.array([7, 60000], dtype=np.uint16)
j1 = np.array([5, -100000], dtype=np.int32)
z1 = np.array([1+2j, 3-1j, -2+0.5j, 0j], dtype=complex)
A = np.array([[0., 1., 2.], [3., 4., 5.], [6., 7., 8.], [9., 10., 11.]])
Z = A * (1+1j)
I2 = np.array([[1, 2, 3], [4, 5, 6]], dtype=np.int16)
m4 = np.array([1., 0., 1., 1.]) > 0.5
mA = A > 4.5
idx = np.array([2, 0, -1, 2], dtype=np.int32)
idx16 = np.array([1, 3], dtype=np.int16)
h = np.array([0.5, 1.5, 2.5, -0.5, -1.5, 2.675, 1.25, -2.5, 3.5, 1e15 + 0.5])
nanv = np.array([3.0, float("nan"), 1.0, float("nan"), 1.0])
S = lambda s: np.array([ord(c) for c in s], dtype=np.int16)   # a string, compared exactly
"""

# (name, code, flags). The code's last line is the value compared; earlier
# lines run first. Flags: "i" the result holds indices (numpy int64 = int32
# here), "t" compare floats to 12 significant digits.
CASES = [
    # ---- 1. indexing: reading
    ("int list 1-D", "a1[[0, 2, 4]]", ""),
    ("negative indices", "a1[[-1, 0, -5]]", ""),
    ("int32 index array", "a1[idx]", ""),
    ("int16 index, int16 data", "i1[idx16]", ""),
    ("complex gather", "z1[[3, 0, 0]]", ""),
    ("empty list", "a1[[]]", ""),
    ("bool list mask", "a1[[True, False, True, False, True]]", ""),
    ("rows by list", "A[[2, 0]]", ""),
    ("rows, negative", "A[[-1]]", ""),
    ("rows, int16 index", "A[idx16]", ""),
    ("complex rows", "Z[[1, 3]]", ""),
    ("int16 rows repeated", "I2[[1, 1, 0]]", ""),
    ("row mask", "A[m4]", ""),
    ("row mask as list", "A[[True, False, True, True]]", ""),
    ("element mask 2-D", "A[mA]", ""),
    ("element mask complex", "Z[mA]", ""),
    ("element mask int16", "I2[I2 > 2]", ""),
    ("rows of a strided view", "A[::2][[1, 0]]", ""),
    ("column view gathered", "A[:, 1][[0, 3, 3]]", ""),
    ("rows of a transposed view", "A.transpose()[[0, 2]]", ""),
    ("mask on a sliced view", "A[1:, :][m4[1:]]", ""),
    ("bool data gathered", "m4[[0, 1, 1]]", ""),
    ("1-D mask, 1-D (upstream path)", "a1[a1 > 11.5]", ""),
    ("int index of a mask result", "A[m4][[1]]", ""),
    # refusals
    ("out of bounds", "a1[[5]]", ""),
    ("out of bounds, negative", "a1[[-6]]", ""),
    ("row out of bounds", "A[[4]]", ""),
    ("float index array", "a1[np.array([1.0])]", ""),
    ("float in a list", "a1[[1.0]]", ""),
    ("row mask too short", "A[m4[:3]]", ""),
    ("1-D mask too short", "a1[np.array([1., 0.]) > 0.5]", ""),
    ("2-D mask, wrong shape", "A[mA[:3]]", ""),
    # None
    ("column of a 1-D", "a1[:, None]", ""),
    ("row of a 1-D", "a1[None, :]", ""),
    ("bare None", "a1[None]", ""),
    ("slice then None", "a1[1:4, None]", ""),
    ("int then None", "a1[2, None]", ""),
    ("2-D int then None", "A[1, None]", ""),
    ("2-D None then int", "A[None, 2]", ""),
    ("None on a view", "A[:, 1][:, None]", ""),
    ("complex column", "z1[:, None]", ""),
    ("outer difference by broadcasting", "a1[:, None] - a1[None, :]", ""),
    # (to 12 digits: ulab's abs of a complex ARRAY is sqrt(re*re + im*im),
    # numpy's is hypot, and they differ in the last bit -- sqrt(13) here)
    ("pairwise distances", "np.abs(z1[:, None] - z1)", "t"),
    ("min over the broadcast axis", "np.min(np.abs(z1[:, None] - z1[:2]), axis=1)", ""),
    ("newaxis is a view", "b = a1.copy()\nc = b[:, None]\nb[0] = 99.0\nc", ""),
    # ---- 1. indexing: assignment
    ("assign scalar by list", "b = a1.copy()\nb[[0, 2]] = 5.0\nb", ""),
    ("assign array by list", "b = a1.copy()\nb[[0, 2]] = np.array([7., 8.])\nb", ""),
    ("assign, repeated index: last wins", "b = a1.copy()\nb[[1, 1]] = np.array([1., 2.])\nb", ""),
    ("assign, negative index", "b = a1.copy()\nb[[-1]] = 0.0\nb", ""),
    ("float into int16 truncates", "b = i1.copy()\nb[[0, 1]] = np.array([2.7, -2.7])\nb", ""),
    ("int into float", "b = a1.copy()\nb[[0]] = np.array([3], dtype=np.int16)\nb", ""),
    ("assign rows, scalar", "b = A.copy()\nb[[0, 2]] = 0.0\nb", ""),
    ("assign a row, broadcast", "b = A.copy()\nb[[1, 3]] = np.array([1., 2., 3.])\nb", ""),
    ("assign rows, full", "b = A.copy()\nb[[0, 1]] = np.array([[1., 2., 3.], [4., 5., 6.]])\nb", ""),
    ("assign rows, column broadcast", "b = A.copy()\nb[[0, 1]] = np.array([[1.], [2.]])\nb", ""),
    ("assign by row mask", "b = A.copy()\nb[m4] = -1.0\nb", ""),
    ("assign by element mask, scalar", "b = A.copy()\nb[mA] = 0.0\nb", ""),
    ("assign by element mask, values", "b = A.copy()\nb[mA] = np.array([1., 2., 3., 4., 5., 6., 7.])\nb", ""),
    ("assign complex rows", "b = Z.copy()\nb[[0]] = 1j\nb", ""),
    ("real into complex", "b = z1.copy()\nb[[0, 3]] = 2.0\nb", ""),
    ("assign into a mask", "b = a1 > 11.5\nb[[0, 1]] = 2.0\nb", ""),
    ("assign zero into a mask", "b = a1 > 11.5\nb[[3]] = 0\nb", ""),
    ("assign into a view", "b = A.copy()\nv = b[:, 1]\nv[[0, 2]] = -5.0\nb", ""),
    ("assign through None", "b = a1.copy()\nb[None, :] = 3.0\nb", ""),
    ("assign a column through None", "b = a1.copy()\nb[:, None] = np.array([[1.], [2.], [3.], [4.], [5.]])\nb", ""),
    ("1-D mask assign, values (upstream path)", "b = a1.copy()\nb[a1 > 11.5] = np.array([1., 2., 3.])\nb", ""),
    # assignment refusals
    ("value shape mismatch, rows", "b = A.copy()\nb[[0, 1]] = np.array([1., 2.])\nb", ""),
    ("value count mismatch", "b = a1.copy()\nb[[0, 1, 2]] = np.array([1., 2.])\nb", ""),
    ("1-D mask, too few values", "b = a1.copy()\nb[a1 > 11.5] = np.array([1., 2.])\nb", ""),
    ("1-D mask too short, assign", "b = a1.copy()\nb[np.array([1., 0.]) > 0.5] = 1.0\nb", ""),
    ("assign out of bounds", "b = a1.copy()\nb[[7]] = 1.0\nb", ""),
    # ---- 2. methods
    ("max", "A.max()", ""),
    ("max axis 0", "A.max(axis=0)", ""),
    ("min axis 1", "A.min(axis=1)", ""),
    ("sum", "A.sum()", "t"),
    ("sum axis 0", "A.sum(axis=0)", "t"),
    ("mean", "A.mean()", "t"),
    ("mean axis 1", "A.mean(axis=1)", "t"),
    ("std", "A.std()", "t"),
    ("argmax", "a1.argmax()", "i"),
    ("argmin", "A[:, 0].argmin()", "i"),
    ("any", "(A > 10.5).any()", ""),
    ("all", "(A > -1.0).all()", ""),
    ("round method", "h.round()", ""),
    ("round method, decimals", "(a1 / 3.0).round(2)", ""),
    ("conj", "z1.conj()", ""),
    ("conjugate", "z1.conjugate()", ""),
    ("complex sum", "z1.sum()", "t"),
    ("complex mean", "z1.mean()", "t"),
    ("complex sum axis 0", "Z.sum(axis=0)", "t"),
    ("int16 sum", "i1.sum()", ""),
    ("method of a gathered array", "A[[0, 3]].max()", ""),
    ("astype float to int16 truncates", "np.array([2.7, -2.7, 0.5, 11.0]).astype(np.int16)", ""),
    ("astype 2-D", "A.astype(np.int16)", ""),
    ("astype int16 to float", "i1.astype(float)", ""),
    ("astype int16 to complex", "i1.astype(complex)", ""),
    ("astype mask to int16", "m4.astype(np.int16)", ""),
    ("astype int", "a1.astype(int)", "i"),
    ("astype by keyword", "a1.astype(dtype=np.int16)", ""),
    # ulab's float -> integer conversion now truncates (it rounded), which
    # every path below goes through
    ("np.array float to int16", "np.array(np.array([2.7, -2.7, 0.5]), dtype=np.int16)", ""),
    ("slice assign float into int16", "b = i1.copy()\nb[1:3] = 2.7\nb", ""),
    ("slice assign array into int16", "b = i1.copy()\nb[0:2] = np.array([-1.9, 3.9])\nb", ""),
    ("ravel", "A.ravel()", ""),
    ("ravel F order", "A.ravel(order='F')", ""),
    ("ravel of a view", "A[:, 1:].ravel()", ""),
    ("np.ravel", "np.ravel(I2)", ""),
    ("np.ravel of a list", "np.ravel([[1.0, 2.0], [3.0, 4.0]])", ""),
    # ---- empty arrays (ulab gives an empty 1-D array no dimensions)
    ("empty masked by empty", "e = np.zeros(0)\ne[e > 1.0]", ""),
    ("empty complex masked", "e = np.zeros(0, dtype=complex)\ne[np.abs(e) > 1.0]", ""),
    ("empty by empty list", "np.zeros(0)[[]]", ""),
    ("assign into empty by mask", "e = np.zeros(0)\ne[e > 1.0] = 5.0\ne", ""),
    ("empty mask on a full array", "a1[np.zeros(0) > 1.0]", ""),
    ("index into empty", "np.zeros(0)[[0]]", ""),
    # ---- angle (vectorised)
    ("angle complex", "np.angle(z1)", ""),
    ("angle real, signs", "np.angle(np.array([-1.0, 0.0, 2.0, -0.0]))", ""),
    ("angle deg", "np.angle(z1, deg=True)", ""),
    ("angle 2-D complex", "np.angle(Z - (5 + 5j))", ""),
    ("angle scalar", "np.angle(-1 + 1j)", ""),
    ("angle int16", "np.angle(np.array([-3, 4], dtype=np.int16))", ""),
    # ---- % and // (ulab item 17): numpy's definitions -- the sign of the
    # DIVISOR, (x // y) * y + x % y == x -- and a zero divisor is 0 for
    # integers (it crashed the engine) and nan/inf for floats
    ("float % float, negatives", "np.array([-7.0, -1.0, -0.5, 0.5, 7.0, -3.0, 3.0]) % 3.0", ""),
    ("float % negative divisor", "np.array([-7.0, -1.0, -0.5, 0.5, 7.0, -3.0, 3.0]) % -3.0", ""),
    ("float // float, negatives", "np.array([-7.0, -1.0, -0.5, 0.5, 7.0]) // 3.0", ""),
    ("float % array divisor", "np.array([-7.0, 7.0, -7.0, 7.0]) % np.array([3.0, -3.0, -3.0, 3.0])", ""),
    ("int16 % int16, negatives", "np.array([-7, -1, 0, 1, 7], dtype=np.int16) % np.array([3, 3, 3, -3, -3], dtype=np.int16)", ""),
    ("int16 // int16, negatives", "np.array([-7, -1, 0, 1, 7], dtype=np.int16) // np.array([3, 3, 3, -3, -3], dtype=np.int16)", ""),
    ("int8 % uint8 promotes", "np.array([-7, 5], dtype=np.int8) % np.array([3, 3], dtype=np.uint8)", ""),
    ("uint16 % scalar", "np.array([7, 60000], dtype=np.uint16) % 7", ""),
    ("int16 % 0 is 0", "np.array([5, -5], dtype=np.int16) % np.array([0, 0], dtype=np.int16)", ""),
    ("int16 // 0 is 0", "np.array([5, -5], dtype=np.int16) // np.array([0, 0], dtype=np.int16)", ""),
    ("float % 0 is nan", "np.array([5.0, -5.0]) % 0.0", ""),
    ("float // 0 is inf", "np.array([5.0, -5.0, 0.0]) // 0.0", ""),
    ("float % inf", "np.array([-1.0, 1.0]) % float('inf')", ""),
    ("int16 % float", "np.array([-7, 7], dtype=np.int16) % 2.5", ""),
    ("2-D % broadcast row", "np.array([[-5.0, 5.0], [-1.0, 1.0]]) % np.array([3.0, -3.0])", ""),
    ("in place %=, float", "b = np.array([-7.0, -1.0, 7.0])\nb %= 3.0\nb", ""),
    ("in place %=, int16", "b = np.array([-7, -1, 7], dtype=np.int16)\nb %= 3\nb", ""),
    ("divmod identity", "x = np.array([-7.5, -1.0, 2.25, 9.0])\n(x // 2.5) * 2.5 + x % 2.5 - x", ""),
    # ---- 3. unique
    ("unique int16", "np.unique(np.array([3, 1, 3, 2, 1], dtype=np.int16))", ""),
    ("unique float", "np.unique(np.array([2.5, -1.0, 2.5, 0.0]))", ""),
    ("unique index", "np.unique(np.array([3, 1, 3, 2, 1], dtype=np.int16), return_index=True)[1]", "i"),
    ("unique inverse", "np.unique(np.array([3, 1, 3, 2, 1], dtype=np.int16), return_inverse=True)[1]", "i"),
    ("unique counts", "np.unique(np.array([3, 1, 3, 2, 1], dtype=np.int16), return_counts=True)[1]", "i"),
    ("unique all three", "np.unique(np.array([3., 1., 3., 2., 1.]), return_index=True, return_inverse=True, return_counts=True)", "i"),
    ("unique 2-D, inverse shape", "np.unique(I2 % 3, return_inverse=True)", "i"),
    ("unique NaN collapsed", "np.unique(nanv)", ""),
    ("unique NaN kept apart", "np.unique(nanv, equal_nan=False)", ""),
    ("unique NaN counts", "np.unique(nanv, return_counts=True)", "i"),
    ("unique complex", "np.unique(np.array([1+2j, 1+1j, 0+5j, 1+1j], dtype=complex))", ""),
    ("unique empty", "np.unique(np.zeros(0))", ""),
    ("unique of a mask", "np.unique(A > 4.5)", ""),
    ("unique, list input", "np.unique([2.0, 1.0, 2.0])", ""),
    ("unique axis refused", "np.unique(A, axis=0)", ""),
    # searchsorted
    ("searchsorted scalar", "np.searchsorted(np.array([1., 2., 2., 3.]), 2.0)", "i"),
    ("searchsorted right", "np.searchsorted(np.array([1., 2., 2., 3.]), 2.0, side='right')", "i"),
    ("searchsorted below and above", "np.searchsorted(np.array([1., 2., 3.]), np.array([-5., 9.]))", "i"),
    ("searchsorted 2-D values", "np.searchsorted(np.array([1., 2., 3.]), np.array([[0.5, 2.5], [3.5, 1.0]]))", "i"),
    ("searchsorted NaN", "np.searchsorted(np.array([1., 2., float('nan')]), np.array([float('nan'), 5.0]))", "i"),
    ("searchsorted int16", "np.searchsorted(np.array([1, 5, 9], dtype=np.int16), np.array([5, 6], dtype=np.int16))", "i"),
    ("searchsorted sorter", "np.searchsorted(np.array([3., 1., 2.]), 2.5, sorter=np.array([1, 2, 0], dtype=np.int32))", "i"),
    ("searchsorted list", "np.searchsorted([1.0, 2.0, 3.0], [2.0, 2.5])", "i"),
    ("searchsorted bad side", "np.searchsorted(np.array([1., 2.]), 1.0, side='middle')", ""),
    ("searchsorted 2-D a", "np.searchsorted(A, 1.0)", ""),
    # round / around
    ("round halves to even", "np.round(h)", ""),
    ("around is round", "np.around(h)", ""),
    ("round decimals 1", "np.round(h, 1)", ""),
    ("round decimals 2", "np.round(h, 2)", ""),
    ("round decimals -1", "np.round(np.array([14., 15., 25., -15., 149.]), -1)", ""),
    ("round int16 keeps dtype", "np.round(i1)", ""),
    ("round int16 decimals 1", "np.round(i1, 1)", ""),
    ("round int16 decimals -1", "np.round(np.array([14, 15, 25, -15], dtype=np.int16), -1)", ""),
    ("round negative zero", "np.round(np.array([-0.4, -0.5, 0.4]))", ""),
    ("round inf and nan", "np.round(np.array([float('inf'), -float('inf'), float('nan')]))", ""),
    ("round complex", "np.round(np.array([1.5+2.5j, -0.5-1.5j], dtype=complex))", ""),
    ("round 2-D", "np.round(A / 4.0)", ""),
    ("round scalar 2.5", "np.round(2.5)", ""),
    ("round scalar 3.5", "np.round(3.5)", ""),
    ("round scalar decimals", "np.round(1.25, 1)", ""),
    ("round int scalar", "np.round(7)", ""),
    ("round list", "np.round([0.5, 1.5])", ""),
    # concatenate
    ("concat list", "np.concatenate([a1, a1[:2]])", ""),
    ("concat int16 + float", "np.concatenate((i1, a1))", ""),
    ("concat float + int16", "np.concatenate((a1, i1))", ""),
    ("concat float + complex", "np.concatenate((a1, z1))", ""),
    ("concat int16 + int32", "np.concatenate((i1, j1))", ""),
    ("concat uint8 + int8", "np.concatenate((u1, s1))", ""),
    ("concat uint16 + int16", "np.concatenate((w1, i1))", ""),
    ("concat int8 + uint16", "np.concatenate((s1, w1))", ""),
    ("concat uint8 + uint16", "np.concatenate((u1, w1))", ""),
    ("concat two masks", "np.concatenate((m4, m4))", ""),
    ("concat empty first", "np.concatenate((np.zeros(0), a1))", ""),
    ("concat empty complex", "np.concatenate((a1, np.zeros(0, dtype=complex)))", ""),
    ("concat only empties", "np.concatenate((np.zeros(0), np.zeros(0)))", ""),
    ("concat 2-D axis 0", "np.concatenate((A, A[:1]))", ""),
    ("concat 2-D axis 1", "np.concatenate((A, A[:, :1]), axis=1)", ""),
    ("concat axis -1", "np.concatenate((A, A[:, :1]), axis=-1)", ""),
    ("concat axis None", "np.concatenate((A, a1), axis=None)", ""),
    ("concat ndim mismatch", "np.concatenate((A, a1))", ""),
    ("concat shape mismatch", "np.concatenate((A, I2))", ""),
    ("concat axis out of range", "np.concatenate((a1, a1), axis=1)", ""),
    ("concat nothing", "np.concatenate([])", ""),
    # logical_*
    ("logical_not int16", "np.logical_not(np.array([0, 1, 2], dtype=np.int16))", ""),
    ("logical_not float", "np.logical_not(np.array([0.0, -0.0, 0.5]))", ""),
    ("logical_not mask", "np.logical_not(m4)", ""),
    ("logical_not complex", "np.logical_not(z1)", ""),
    ("logical_not scalar", "np.logical_not(0.0)", ""),
    ("logical_and", "np.logical_and(a1 > 10.5, a1 < 13.5)", ""),
    ("logical_or with a scalar", "np.logical_or(a1 > 13.5, 0)", ""),
    ("logical_xor with True", "np.logical_xor(a1 > 11.5, True)", ""),
    ("logical_and of numbers", "np.logical_and(np.array([0., 1., 2.]), np.array([3., 0., 4.]))", ""),
    ("logical_and scalars", "np.logical_and(1, 0)", ""),
    ("logical_and 2-D", "np.logical_and(mA, A < 9.5)", ""),
    # 5. INVERSE TRIG AND HYPERBOLIC FUNCTIONS, AND numpy.emath (26 Nov 2026):
    # np.arccos ... np.atanh by both spellings as numpy (nan outside the
    # domain for real input); complex scalars and lists through the shared
    # helper; np.emath's nine functions as numpy.emath, its side of the
    # branch cut and its real-or-complex rule included.
    ('np.arccos, real (nan outside, as numpy)', 'np.arccos(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.arccos, complex input', 'np.arccos(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.arccos, complex scalar', 'np.arccos(1.5 + 0j)', "t"),
    ('np.arccos, list holding a complex', 'np.arccos([0.5, 2.0 - 1j])', "t"),
    ('np.acos, real (nan outside, as numpy)', 'np.acos(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.acos, complex input', 'np.acos(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.acos, complex scalar', 'np.acos(1.5 + 0j)', "t"),
    ('np.acos, list holding a complex', 'np.acos([0.5, 2.0 - 1j])', "t"),
    ('np.arcsin, real (nan outside, as numpy)', 'np.arcsin(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.arcsin, complex input', 'np.arcsin(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.arcsin, complex scalar', 'np.arcsin(1.5 + 0j)', "t"),
    ('np.arcsin, list holding a complex', 'np.arcsin([0.5, 2.0 - 1j])', "t"),
    ('np.asin, real (nan outside, as numpy)', 'np.asin(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.asin, complex input', 'np.asin(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.asin, complex scalar', 'np.asin(1.5 + 0j)', "t"),
    ('np.asin, list holding a complex', 'np.asin([0.5, 2.0 - 1j])', "t"),
    ('np.arctan, real (nan outside, as numpy)', 'np.arctan(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.arctan, complex input', 'np.arctan(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.arctan, complex scalar', 'np.arctan(1.5 + 0j)', "t"),
    ('np.arctan, list holding a complex', 'np.arctan([0.5, 2.0 - 1j])', "t"),
    ('np.atan, real (nan outside, as numpy)', 'np.atan(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.atan, complex input', 'np.atan(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.atan, complex scalar', 'np.atan(1.5 + 0j)', "t"),
    ('np.atan, list holding a complex', 'np.atan([0.5, 2.0 - 1j])', "t"),
    ('np.arccosh, real (nan outside, as numpy)', 'np.arccosh(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.arccosh, complex input', 'np.arccosh(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.arccosh, complex scalar', 'np.arccosh(1.5 + 0j)', "t"),
    ('np.arccosh, list holding a complex', 'np.arccosh([0.5, 2.0 - 1j])', "t"),
    ('np.acosh, real (nan outside, as numpy)', 'np.acosh(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.acosh, complex input', 'np.acosh(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.acosh, complex scalar', 'np.acosh(1.5 + 0j)', "t"),
    ('np.acosh, list holding a complex', 'np.acosh([0.5, 2.0 - 1j])', "t"),
    ('np.arcsinh, real (nan outside, as numpy)', 'np.arcsinh(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.arcsinh, complex input', 'np.arcsinh(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.arcsinh, complex scalar', 'np.arcsinh(1.5 + 0j)', "t"),
    ('np.arcsinh, list holding a complex', 'np.arcsinh([0.5, 2.0 - 1j])', "t"),
    ('np.asinh, real (nan outside, as numpy)', 'np.asinh(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.asinh, complex input', 'np.asinh(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.asinh, complex scalar', 'np.asinh(1.5 + 0j)', "t"),
    ('np.asinh, list holding a complex', 'np.asinh([0.5, 2.0 - 1j])', "t"),
    ('np.arctanh, real (nan outside, as numpy)', 'np.arctanh(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.arctanh, complex input', 'np.arctanh(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.arctanh, complex scalar', 'np.arctanh(1.5 + 0j)', "t"),
    ('np.arctanh, list holding a complex', 'np.arctanh([0.5, 2.0 - 1j])', "t"),
    ('np.atanh, real (nan outside, as numpy)', 'np.atanh(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.atanh, complex input', 'np.atanh(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.atanh, complex scalar', 'np.atanh(1.5 + 0j)', "t"),
    ('np.atanh, list holding a complex', 'np.atanh([0.5, 2.0 - 1j])', "t"),
    ('np.sqrt, complex scalar', 'np.sqrt(-1.5 + 0.5j)', "t"),
    ('np.sqrt, list holding a complex', 'np.sqrt([0.5, -2.0 + 1j])', "t"),
    ('np.log, complex scalar', 'np.log(-1.5 + 0.5j)', "t"),
    ('np.log, list holding a complex', 'np.log([0.5, -2.0 + 1j])', "t"),
    ('np.exp, complex scalar', 'np.exp(-1.5 + 0.5j)', "t"),
    ('np.exp, list holding a complex', 'np.exp([0.5, -2.0 + 1j])', "t"),
    ('np.sin, complex scalar', 'np.sin(-1.5 + 0.5j)', "t"),
    ('np.sin, list holding a complex', 'np.sin([0.5, -2.0 + 1j])', "t"),
    ('np.cos, complex scalar', 'np.cos(-1.5 + 0.5j)', "t"),
    ('np.cos, list holding a complex', 'np.cos([0.5, -2.0 + 1j])', "t"),
    ('np.tan, complex scalar', 'np.tan(-1.5 + 0.5j)', "t"),
    ('np.tan, list holding a complex', 'np.tan([0.5, -2.0 + 1j])', "t"),
    ('np.sinh, complex scalar', 'np.sinh(-1.5 + 0.5j)', "t"),
    ('np.sinh, list holding a complex', 'np.sinh([0.5, -2.0 + 1j])', "t"),
    ('np.cosh, complex scalar', 'np.cosh(-1.5 + 0.5j)', "t"),
    ('np.cosh, list holding a complex', 'np.cosh([0.5, -2.0 + 1j])', "t"),
    ('np.tanh, complex scalar', 'np.tanh(-1.5 + 0.5j)', "t"),
    ('np.tanh, list holding a complex', 'np.tanh([0.5, -2.0 + 1j])', "t"),
    ('np.emath.sqrt, real across the domain edge', 'np.emath.sqrt(np.array([-4.0, -1.0, -0.0, 0.0, 0.5, 2.0]))', "t"),
    ('np.emath.sqrt, inside the domain stays real', 'np.emath.sqrt(np.array([4.0, 4.0]))', "t"),
    ('np.emath.sqrt, scalar outside', 'np.emath.sqrt(-4.0)', "t"),
    ('np.emath.sqrt, scalar inside', 'np.emath.sqrt(4.0)', "t"),
    ('np.emath.sqrt, list', 'np.emath.sqrt([4.0, -4.0])', "t"),
    ('np.emath.sqrt, 2-D', 'np.emath.sqrt(np.array([[4.0, -4.0], [-4.0, 4.0]]))', "t"),
    ('np.emath.sqrt, complex input', 'np.emath.sqrt(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.emath.log, real across the domain edge', 'np.emath.log(np.array([-4.0, -1.0, -0.0, 0.0, 0.5, 2.0]))', "t"),
    ('np.emath.log, inside the domain stays real', 'np.emath.log(np.array([2.0, 2.0]))', "t"),
    ('np.emath.log, scalar outside', 'np.emath.log(-2.0)', "t"),
    ('np.emath.log, scalar inside', 'np.emath.log(2.0)', "t"),
    ('np.emath.log, list', 'np.emath.log([2.0, -2.0])', "t"),
    ('np.emath.log, 2-D', 'np.emath.log(np.array([[2.0, -2.0], [-2.0, 2.0]]))', "t"),
    ('np.emath.log, complex input', 'np.emath.log(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.emath.log10, real across the domain edge', 'np.emath.log10(np.array([-4.0, -1.0, -0.0, 0.0, 0.5, 2.0]))', "t"),
    ('np.emath.log10, inside the domain stays real', 'np.emath.log10(np.array([100.0, 100.0]))', "t"),
    ('np.emath.log10, scalar outside', 'np.emath.log10(-100.0)', "t"),
    ('np.emath.log10, scalar inside', 'np.emath.log10(100.0)', "t"),
    ('np.emath.log10, list', 'np.emath.log10([100.0, -100.0])', "t"),
    ('np.emath.log10, 2-D', 'np.emath.log10(np.array([[100.0, -100.0], [-100.0, 100.0]]))', "t"),
    ('np.emath.log10, complex input', 'np.emath.log10(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.emath.log2, real across the domain edge', 'np.emath.log2(np.array([-4.0, -1.0, -0.0, 0.0, 0.5, 2.0]))', "t"),
    ('np.emath.log2, inside the domain stays real', 'np.emath.log2(np.array([8.0, 8.0]))', "t"),
    ('np.emath.log2, scalar outside', 'np.emath.log2(-8.0)', "t"),
    ('np.emath.log2, scalar inside', 'np.emath.log2(8.0)', "t"),
    ('np.emath.log2, list', 'np.emath.log2([8.0, -8.0])', "t"),
    ('np.emath.log2, 2-D', 'np.emath.log2(np.array([[8.0, -8.0], [-8.0, 8.0]]))', "t"),
    ('np.emath.log2, complex input', 'np.emath.log2(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.emath.arccos, real across the domain edge', 'np.emath.arccos(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.emath.arccos, inside the domain stays real', 'np.emath.arccos(np.array([0.5, 0.5]))', "t"),
    ('np.emath.arccos, scalar outside', 'np.emath.arccos(1.5)', "t"),
    ('np.emath.arccos, scalar inside', 'np.emath.arccos(0.5)', "t"),
    ('np.emath.arccos, list', 'np.emath.arccos([0.5, 1.5])', "t"),
    ('np.emath.arccos, 2-D', 'np.emath.arccos(np.array([[0.5, 1.5], [1.5, 0.5]]))', "t"),
    ('np.emath.arccos, complex input', 'np.emath.arccos(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.emath.arcsin, real across the domain edge', 'np.emath.arcsin(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.emath.arcsin, inside the domain stays real', 'np.emath.arcsin(np.array([-0.5, -0.5]))', "t"),
    ('np.emath.arcsin, scalar outside', 'np.emath.arcsin(-3.0)', "t"),
    ('np.emath.arcsin, scalar inside', 'np.emath.arcsin(-0.5)', "t"),
    ('np.emath.arcsin, list', 'np.emath.arcsin([-0.5, -3.0])', "t"),
    ('np.emath.arcsin, 2-D', 'np.emath.arcsin(np.array([[-0.5, -3.0], [-3.0, -0.5]]))', "t"),
    ('np.emath.arcsin, complex input', 'np.emath.arcsin(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.emath.arctanh, real across the domain edge', 'np.emath.arctanh(np.array([-3.0, -1.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1.5, 3.0]))', "t"),
    ('np.emath.arctanh, inside the domain stays real', 'np.emath.arctanh(np.array([0.5, 0.5]))', "t"),
    ('np.emath.arctanh, scalar outside', 'np.emath.arctanh(1.5)', "t"),
    ('np.emath.arctanh, scalar inside', 'np.emath.arctanh(0.5)', "t"),
    ('np.emath.arctanh, list', 'np.emath.arctanh([0.5, 1.5])', "t"),
    ('np.emath.arctanh, 2-D', 'np.emath.arctanh(np.array([[0.5, 1.5], [1.5, 0.5]]))', "t"),
    ('np.emath.arctanh, complex input', 'np.emath.arctanh(np.array([0.5 + 0.25j, 1.5 - 0j, -1.5 + 0j]))', "t"),
    ('np.emath.logn', 'np.emath.logn(2, np.array([-8.0, 0.5, 8.0]))', "t"),
    ('np.emath.logn, negative base', 'np.emath.logn(-2, 8.0)', "t"),
    # 0.25, not 0.5: (-8)**0.5 has a real part that is the rounding residue of
    # cos(pi/2) times its magnitude, whose digits are each library's own
    ('np.emath.power, negative base', 'np.emath.power(np.array([-8.0, 4.0]), 0.25)', "t"),
    ('np.emath.power, all positive stays real', 'np.emath.power(np.array([0.0, 0.25, 1.0, 2.5, 4.0]), 0.5)', "t"),
    ('np.emath.power, scalar', 'np.emath.power(-8.0, 1 / 3)', "t"),
    # 6. THE NUMPY GAP SWEEP, STEP 1 (26 Nov 2026): crashes and silently
    # wrong results in ulab, FEMM-MODIFICATIONS.md items 19-35, each against
    # numpy (index results compared as tuples of ints: ulab's index dtype is
    # uint16, numpy's int64).
    ('take, scalar index', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.take(f, 1)', ''),
    ('take, negative scalar index', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.take(f, -1)', ''),
    ('take, scalar index along axis 0', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.take(m, 2, axis=0)', ''),
    ('take, scalar index along axis 1', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.take(m, 1, axis=1)', ''),
    ('take, list of indices', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.take(f, [0, 3])', ''),
    ('polyval of no coefficients', 'np.polyval(np.zeros(0), 2.5)', ''),
    ('polyval of 300 coefficients', 'np.polyval(np.ones(300), 0.5)', 't'),
    ('compress of an empty array', 'np.compress(np.zeros(0), np.zeros(0))', ''),
    ('reshape of a column-reversed view', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[:, ::-1].reshape((12,))', ''),
    ('reshape of a reversed, strided view', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[::-1, ::-2].reshape((6,))', ''),
    ('flatten of a column-reversed view', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[:, ::-1].flatten()', ''),
    ('int16 sort', 'np.sort(np.array([3, -1, 0, 7, -30000], dtype=np.int16))', ''),
    ('int8 sort', 'np.sort(np.array([3, -1, 0, 7, -100], dtype=np.int8))', ''),
    ('int16 sort along axis 0', 'j = np.array([[1, 2, -3, 4], [0, 5, 6, -7], [8, -9, 1, 2]], dtype=np.int16)\nnp.sort(j, axis=0)', ''),
    ('int16 argsort', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\ntuple(int(k) for k in np.argsort(i, axis=0))', ''),
    ('int16 argsort along axis 0', 'j = np.array([[1, 2, -3, 4], [0, 5, 6, -7], [8, -9, 1, 2]], dtype=np.int16)\ntuple(int(k) for k in np.argsort(j, axis=0).flatten())', ''),
    ('int16 median (sorts first)', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\nnp.median(i)', ''),
    ('median along axis 0', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.median(m, axis=0)', ''),
    ('median along axis 1', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.median(m, axis=1)', ''),
    ('int16 median along axis 1', 'j = np.array([[1, 2, -3, 4], [0, 5, 6, -7], [8, -9, 1, 2]], dtype=np.int16)\nnp.median(j, axis=1)', ''),
    ('std of int16 along axis 0, keepdims', 'j = np.array([[1, 2, -3, 4], [0, 5, 6, -7], [8, -9, 1, 2]], dtype=np.int16)\nnp.std(j, axis=0, keepdims=True)', 't'),
    ('mean along axis 1, keepdims', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.mean(m, axis=1, keepdims=True)', 't'),
    ('mean of 1-D along axis 0, keepdims', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.mean(f, axis=0, keepdims=True)', 't'),
    ('argmax along axis 0, keepdims', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\ntuple(int(k) for k in np.argmax(m, axis=0, keepdims=True).flatten())', ''),
    ('argmax keepdims keeps the shape', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.argmax(m, axis=0, keepdims=True).shape', ''),
    ('argmin along axis 1, keepdims', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\ntuple(int(k) for k in np.argmin(m, axis=1, keepdims=True).flatten())', ''),
    ('sum of an empty array', 'np.sum(np.zeros(0))', ''),
    ('mean of an empty array', 'np.mean(np.zeros(0))', ''),
    ('std of an empty array', 'np.std(np.zeros(0))', ''),
    ('all of a list', 'np.all([True, False, True])', ''),
    ('any of a list', 'np.any([0, 0, 1])', ''),
    ('all of a tuple of arrays', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.all((f, f + 10.0))', ''),
    ('any of a tuple of arrays', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.any((f * 0.0, f))', ''),
    ('all of a nested list along axis 0', 'np.all([[1, 1], [1, 0]], axis=0)', ''),
    ('size of a nested list', 'np.size([[1.0, 2.0], [3.0, 4.0]])', ''),
    ('size of a list holding a complex', 'np.size([1 + 1j, 2.0])', ''),
    ('uint8 sum along axis 0, past 255', 'int(np.array([[1, 2], [255, 3]], dtype=np.uint8).sum(axis=0)[0])', ''),
    ('int16 sum along axis 1, past 32767', 'int(np.array([[30000, 30000]], dtype=np.int16).sum(axis=1)[0])', ''),
    ('clip, lower above upper, scalar', 'np.clip(1, 9, 2)', ''),
    ('clip, lower above upper, array', 'np.clip(np.array([1.0, 5.0, 12.0]), 9.0, 2.0)', ''),
    ('clip, ordinary', 'np.clip(np.array([1.0, 5.0, 12.0]), 2.0, 9.0)', ''),
    ('a == a is element-wise', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nf == f', ''),
    ('a != a finds the nans', 'f = np.array([1.0, np.nan, 3.0])\nf != f', ''),
    ('a in [a] by identity', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nf in [f]', ''),
    ('[a].index(a) by identity', 'f = np.array([1.5, -2.0, 0.0, 3.25])\n[f].index(f)', ''),
    ('bool of one False element', 'bool(np.array([1.0]) > 2.0)', ''),
    ('bool of one True element', 'bool(np.array([3.0]) > 2.0)', ''),
    ('bool of an empty array', 'bool(np.zeros(0))', ''),
    ('bool of two elements is ambiguous', 'bool(np.array([1.0, 2.0]))', ''),
    ('a value in a 2-D array', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\n3.0 in m', ''),
    ('an absent value', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\n7.0 in m', ''),
    ('a row in a 2-D array', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[1] in m', ''),
    ('a row of absent values', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.array([9.0, 9.0, 9.0, 9.0]) in m', ''),
    ('int16 / int', 'np.array([-1, 3, 0, 7], dtype=np.int16) / 3', ''),
    ('int16 / int16 holding a zero (was the divide exception)', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\ni / i', ''),
    ('uint8 / uint8 holding a zero', 'u = np.array([0, 1, 2, 255], dtype=np.uint8)\nu / u', ''),
    ('uint16 / int16 (promotes to int32)', 'np.array([1, 2], dtype=np.uint16) / np.array([-1, 4], dtype=np.int16)', ''),
    ('int8 / uint16 (promotes to int32)', 'np.array([-3, 2], dtype=np.int8) / np.array([2, 4], dtype=np.uint16)', ''),
    ('int16 - float', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\nf = np.array([1.5, -2.0, 0.0, 3.25])\ni - f', ''),
    ('int16 - 2.5', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\ni - 2.5', ''),
    ('int16 > float', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\nf = np.array([1.5, -2.0, 0.0, 3.25])\ni > f', ''),
    ('int16 >= float', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\nf = np.array([1.5, -2.0, 0.0, 3.25])\ni >= f', ''),
    ('float < int16', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\nf = np.array([1.5, -2.0, 0.0, 3.25])\nf < i', ''),
    ('int16 ** float', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\ni ** np.array([2.0, -1.0, 0.5, 1.0])', 't'),
    ('float ** complex', 'np.array([2.0, -1.0, 4.0]) ** np.array([0.5j, 2.0 + 0j, 0.5 + 0j])', 't'),
    ('complex ** int', 'np.array([1 + 1j, 2j, -1 + 0j]) ** 2', 't'),
    ('complex ** float', 'np.array([1 + 1j, 2j, -1 + 0j]) ** 0.5', 't'),
    ('complex ** complex', 'np.array([1 + 1j, 2j]) ** np.array([1j, 0.5 - 0.5j])', 't'),
    ('real < complex, lexicographic', 'np.array([1.0, 2.0, 1.0]) < np.array([1 + 1j, 1 + 0j, 1 - 1j])', ''),
    ('complex >= real', 'np.array([1 + 1j, 1 - 1j, 2 + 0j]) >= np.array([1.0, 1.0, 2.0])', ''),
    ('complex % is refused', 'np.array([1 + 1j]) % 2', ''),
    ('complex // is refused', 'np.array([1 + 1j]) // 2', ''),
    # 7. THE NUMPY GAP SWEEP, STEP 3a (26 Nov 2026): numpy's names ulab lacks,
    # as proxy shims (libfemm/py_init_script.cpp), and more of numpy's array
    # methods (ulab item 36); maximum/minimum's nan (item 38) and the empty
    # array's one dimension (item 37). Integer results are compared with
    # numpy's int64 taken as int32 (flag 'i'), the widest integer here.
    ('add', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.add(f, g)', ''),
    ('subtract, scalar first', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.subtract(10.0, f)', ''),
    ('multiply', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.multiply(f, g)', ''),
    ('divide', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.divide(f, g)', ''),
    ('floor_divide, scalar first', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.floor_divide(7.0, np.array([2.0, -3.0, 4.0]))', ''),
    ('mod, scalar first', 'np.mod(7.0, np.array([2.0, -3.0, 4.0]))', ''),
    ('remainder', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.remainder(f, g)', ''),
    ('fmod (sign of the dividend)', 'np.fmod(np.array([-7.0, 7.0, -7.5]), np.array([3.0, -3.0, 2.0]))', ''),
    ('hypot', 'np.hypot(np.array([3.0, 5.0, 1e300]), np.array([4.0, 12.0, 1e300]))', 't'),
    ('float_power', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.float_power(np.abs(f), 1.5)', 't'),
    ('greater, scalar first', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.greater(1.0, f)', ''),
    ('less_equal', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.less_equal(f, g)', ''),
    ('copysign', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.copysign(np.array([1.0, 2.0, 3.0, 4.0]), f)', ''),
    ('negative', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.negative(f)', ''),
    ('absolute', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.absolute(f)', ''),
    ('fabs', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.fabs(f)', ''),
    ('square', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.square(f)', ''),
    ('reciprocal', 'g = np.array([0.5, 2.0, -1.0, 4.0])\nnp.reciprocal(g)', ''),
    ('cbrt', 'np.cbrt(np.array([27.0, -8.0, 2.0, 0.0, 1e-300]))', 't'),
    ('exp2', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.exp2(f)', 't'),
    ('log1p of small and below -1', 'np.log1p(np.array([1e-12, 0.5, -1.0, -2.0]))', 't'),
    ('rint (half to even)', 'np.rint(np.array([0.5, 1.5, 2.5, -0.5, 2.6]))', ''),
    ('trunc', 'np.trunc(np.array([1.7, -1.7, 0.2, -0.0]))', ''),
    ('fix', 'np.fix(np.array([2.9, -2.9]))', ''),
    ('sign', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.sign(f)', ''),
    ('sign of complex', 'c = np.array([1 + 2j, -0.5j, 3.0 + 0j, -1 - 1j])\nnp.sign(c)', 't'),
    ('signbit', 'np.signbit(np.array([-0.0, 0.0, -2.0, 3.0]))', ''),
    ('isnan', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.isnan(n)', ''),
    ('isposinf', 'np.isposinf(np.array([np.inf, -np.inf, 1.0]))', ''),
    ('isneginf', 'np.isneginf(np.array([np.inf, -np.inf, 1.0]))', ''),
    ('nan_to_num', 'np.nan_to_num(np.array([np.nan, np.inf, -np.inf, 2.0]))', ''),
    ('nan_to_num, own values', 'np.nan_to_num(np.array([np.nan, np.inf, -np.inf]), nan=9.0, posinf=7.0, neginf=-7.0)', ''),
    ('deg2rad', 'np.deg2rad(np.array([180.0, 90.0]))', 't'),
    ('rad2deg', 'np.rad2deg(np.array([np.pi, 1.0]))', 't'),
    ('prod', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.prod(g)', ''),
    ('prod along axis 0', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.prod(m, axis=0)', 't'),
    ('cumsum', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.cumsum(f)', ''),
    ('cumsum along axis 1', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.cumsum(m, axis=1)', ''),
    ('cumsum of a 2-D array, flattened', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.cumsum(m)', ''),
    ('cumprod', 'g = np.array([0.5, 2.0, -1.0, 4.0])\nnp.cumprod(g)', ''),
    ('int16 cumsum stays integer', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\nnp.cumsum(i)', 'i'),
    ('var', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.var(f)', 't'),
    ('var, ddof=1, axis 0', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.var(m, axis=0, ddof=1)', 't'),
    ('var of complex', 'c = np.array([1 + 2j, -0.5j, 3.0 + 0j, -1 - 1j])\nnp.var(c)', 't'),
    ('ptp', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.ptp(m, axis=1)', ''),
    ('average', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.average(f, weights=np.abs(g))', 't'),
    ('average along axis 1 with weights', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.average(m, axis=1, weights=[1.0, 2.0, 3.0, 4.0])', 't'),
    ('count_nonzero', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.count_nonzero(f)', ''),
    ('count_nonzero along axis 0', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.count_nonzero(m, axis=0)', 'i'),
    ('nansum', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nansum(n)', ''),
    ('nanmean', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nanmean(n)', 't'),
    ('nanmax', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nanmax(n)', ''),
    ('nanmin', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nanmin(n)', ''),
    ('nanstd', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nanstd(n)', 't'),
    ('nanvar', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nanvar(n)', 't'),
    ('nanmedian', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nanmedian(n)', ''),
    ('nanargmax', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nanargmax(n)', ''),
    ('nanargmin', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nanargmin(n)', ''),
    ('nanprod', 'n = np.array([1.0, np.nan, 3.0, -2.0])\nnp.nanprod(n)', ''),
    ('percentile', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.percentile(f, 30.0)', 't'),
    ('percentile, several', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.percentile(m, [25.0, 50.0, 90.0])', 't'),
    ('quantile along axis 0', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.quantile(m, 0.5, axis=0)', 't'),
    ('isclose', 'np.isclose(np.array([1.0, 1e10, np.nan, np.inf]), np.array([1.0 + 1e-9, 1.0001e10, np.nan, np.inf]))', ''),
    ('isclose, equal_nan', 'np.isclose(np.array([np.nan, 1.0]), np.array([np.nan, 2.0]), equal_nan=True)', ''),
    ('allclose', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.allclose(f, f + 1e-10)', ''),
    ('allclose, not', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.allclose(f, f + 1e-3)', ''),
    ('array_equal', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.array_equal(f, f.copy())', ''),
    ('array_equal, shapes differ', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.array_equal(f, m)', ''),
    ('array_equiv, broadcast', 'np.array_equiv(np.array([1.0, 2.0]), np.array([[1.0, 2.0], [1.0, 2.0]]))', ''),
    ('copy', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.copy(f)', ''),
    ('reshape', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.reshape(m, (4, 3))', ''),
    ('reshape -1', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.reshape(m, -1)', ''),
    ('transpose', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.transpose(m)', ''),
    ('squeeze', 'np.squeeze(np.array([[1.0, 2.0, 3.0]]))', ''),
    ('expand_dims axis 0', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.expand_dims(f, 0)', ''),
    ('expand_dims axis 1', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.expand_dims(f, 1)', ''),
    ('swapaxes', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.swapaxes(m, 0, 1)', ''),
    ('atleast_2d', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.atleast_2d(f)', ''),
    ('shape', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.shape(m)', ''),
    ('ndim', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.ndim(m)', ''),
    ('vstack', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.vstack((f, g))', ''),
    ('hstack', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.hstack((f, g))', ''),
    ('hstack of 2-D', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.hstack((m, m))', ''),
    ('column_stack', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.column_stack((f, g))', ''),
    ('stack axis 0', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.stack((f, g))', ''),
    ('stack axis 1', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.stack((f, g), axis=1)', ''),
    ('append', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.append(f, [9.0, 8.0])', ''),
    ('append along axis 0', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.append(m, m[:1], axis=0)', ''),
    ('insert', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.insert(f, 2, 7.0)', ''),
    ('insert several', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.insert(f, [1, 3], [7.0, 8.0])', ''),
    ('insert a column', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.insert(m, 1, 9.0, axis=1)', ''),
    ('split', 'np.split(np.arange(6.0), 3)', ''),
    ('array_split, unequal', 'np.array_split(np.arange(7.0), 3)', ''),
    ('hsplit', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.hsplit(m, 2)', ''),
    ('vsplit', 'np.vsplit(np.arange(8.0).reshape((4, 2)), 2)', ''),
    ('tile', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.tile(f, 2)', ''),
    ('tile 2-D', 'q = np.array([[4.0, 1.0], [2.0, 3.0]])\nnp.tile(q, (2, 3))', ''),
    ('repeat', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.repeat(f, 2)', ''),
    ('repeat along axis 0', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.repeat(m, [1, 2, 0], axis=0)', ''),
    ('rot90', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.rot90(m)', ''),
    ('rot90 k=3', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.rot90(m, 3)', ''),
    ('fliplr', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.fliplr(m)', ''),
    ('flipud', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.flipud(m)', ''),
    ('flipud of an empty array (was an access violation)', 'np.flipud(np.zeros(0))', ''),
    ('zeros_like', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.zeros_like(m)', ''),
    ('ones_like int16', 'i = np.array([3, -1, 0, 7], dtype=np.int16)\nnp.ones_like(i)', ''),
    ('full_like', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.full_like(f, 7.5)', ''),
    ('identity', 'np.identity(3)', ''),
    ('tri', 'np.tri(3, 4, 1)', ''),
    ('tril', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.tril(m)', ''),
    ('triu k=1', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.triu(m, 1)', ''),
    ('vander', 'np.vander(np.array([1.0, 2.0, 3.0]))', ''),
    ('vander, increasing', 'np.vander(np.array([1.0, 2.0, 3.0]), 4, increasing=True)', ''),
    ('outer', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.outer(f, g)', ''),
    ('inner', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.inner(f, g)', ''),
    ('kron', 'q = np.array([[4.0, 1.0], [2.0, 3.0]])\nnp.kron(q, np.eye(2))', ''),
    ('diagflat', 'np.diagflat([1.0, 2.0])', ''),
    ('diagonal', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.diagonal(m)', ''),
    ('diagonal offset', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.diagonal(m, 1)', ''),
    ('poly of roots', 'np.poly([1.0, 2.0, 3.0])', ''),
    ('polyder', 'np.polyder(np.array([3.0, 2.0, 1.0, 5.0]))', ''),
    ('polyder twice', 'np.polyder(np.array([3.0, 2.0, 1.0, 5.0]), 2)', ''),
    ('polyint', 'np.polyint(np.array([3.0, 2.0, 1.0]))', 't'),
    ('polyadd', 'np.polyadd(np.array([1.0, 2.0]), np.array([3.0, 4.0, 5.0]))', ''),
    ('polysub', 'np.polysub(np.array([1.0, 2.0]), np.array([3.0, 4.0, 5.0]))', ''),
    ('polymul', 'np.polymul(np.array([1.0, 2.0]), np.array([3.0, 4.0, 5.0]))', ''),
    ('polydiv', 'np.polydiv(np.array([1.0, 5.0, 6.0]), np.array([1.0, 2.0]))', 't'),
    ('gradient', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.gradient(f)', ''),
    ('gradient, spacing', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.gradient(f, 0.5)', ''),
    ('gradient, coordinates', 't = np.linspace(0.0, 1.0, 9)\nnp.gradient(t * t, t)', 't'),
    ('gradient, edge_order=2', 't = np.linspace(0.0, 1.0, 9)\nnp.gradient(t * t * t, t, edge_order=2)', 't'),
    ('gradient of 2-D', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.gradient(m)', 't'),
    ('gradient of 2-D along axis 1', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.gradient(m, axis=1)', 't'),
    ('trapezoid', 't = np.linspace(0.0, 1.0, 9)\nnp.trapezoid(t * t, t)', 't'),
    ('trapezoid, dx', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.trapezoid(f, dx=0.5)', 't'),
    ('trapezoid of 2-D rows', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.trapezoid(m)', 't'),
    ('correlate valid', 'np.correlate(np.array([1.0, 2.0, 3.0, 4.0]), np.array([0.0, 1.0, 0.5]))', ''),
    ('correlate full', "np.correlate(np.array([1.0, 2.0, 3.0]), np.array([0.0, 1.0, 0.5]), 'full')", ''),
    ('correlate same', "np.correlate(np.array([1.0, 2.0, 3.0]), np.array([0.0, 1.0, 0.5]), 'same')", ''),
    ('cov', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.cov(m)', 't'),
    ('cov of two vectors', 'f = np.array([1.5, -2.0, 0.0, 3.25])\ng = np.array([0.5, 2.0, -1.0, 4.0])\nnp.cov(f, g)', 't'),
    ('corrcoef', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.corrcoef(m)', 't'),
    ('digitize', 'np.digitize(np.array([0.2, 6.4, 3.0, 1.6]), np.array([0.0, 1.0, 2.5, 4.0, 10.0]))', 'i'),
    ('digitize, right', 'np.digitize(np.array([1.0, 2.5]), np.array([0.0, 1.0, 2.5]), right=True)', 'i'),
    ('histogram', 'np.histogram(np.array([1.0, 2.0, 1.0, 4.0, 2.5, 9.0]), bins=4)', 'ti'),
    ('histogram, edges', 'np.histogram(np.array([1.0, 2.0, 1.0, 4.0]), bins=[0.0, 1.5, 3.0, 5.0])', 'ti'),
    ('histogram, density', 'np.histogram(np.array([1.0, 2.0, 1.0, 4.0, 2.5]), bins=3, density=True)', 't'),
    ('unwrap', 'np.unwrap(np.array([0.0, 3.0, 6.5, 9.9, 0.4]))', 't'),
    ('argwhere', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.argwhere(m > 1.0)', 'i'),
    ('flatnonzero', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.flatnonzero(f)', 'i'),
    ('rfft', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.fft.rfft(f)', 't'),
    ('rfft, n', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.fft.rfft(f, 6)', 't'),
    ('rfft of 2-D rows', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.fft.rfft(m)', 't'),
    ('irfft round trip', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.round(np.fft.irfft(np.fft.rfft(f), 4), 12)', 't'),
    ('irfft odd length', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.fft.irfft(np.fft.rfft(f), 5)', 't'),
    ('fftfreq', 'np.fft.fftfreq(8, 0.1)', 't'),
    ('fftfreq odd', 'np.fft.fftfreq(7)', 't'),
    ('rfftfreq', 'np.fft.rfftfreq(9, 0.5)', 't'),
    ('matrix_power', 'q = np.array([[4.0, 1.0], [2.0, 3.0]])\nnp.linalg.matrix_power(q, 3)', ''),
    ('matrix_power -2', 'q = np.array([[4.0, 1.0], [2.0, 3.0]])\nnp.linalg.matrix_power(q, -2)', 't'),
    ('multi_dot', 'q = np.array([[4.0, 1.0], [2.0, 3.0]])\nnp.linalg.multi_dot([q, q, q])', ''),
    ('finfo eps', 'np.finfo(float).eps', ''),
    ('finfo tiny', 'np.finfo(float).tiny', ''),
    ('iinfo int16', '(np.iinfo(np.int16).min, np.iinfo(np.int16).max)', ''),
    ('euler_gamma', 'np.euler_gamma', ''),
    ('newaxis is None', 'np.newaxis is None', ''),
    ('isscalar', '(np.isscalar(2.5), np.isscalar([1.0]))', ''),
    ('iscomplexobj', 'c = np.array([1 + 2j, -0.5j, 3.0 + 0j, -1 - 1j])\nnp.iscomplexobj(c)', ''),
    ('isrealobj', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.isrealobj(f)', ''),
    ('iscomplex', 'c = np.array([1 + 2j, -0.5j, 3.0 + 0j, -1 - 1j])\nnp.iscomplex(c)', ''),
    ('a.cumsum()', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm.cumsum()', ''),
    ('a.prod(axis=1)', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm.prod(axis=1)', 't'),
    ('a.var()', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nf.var()', 't'),
    ('a.clip(lo, hi)', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nf.clip(-1.0, 1.0)', ''),
    ('a.clip(max=)', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nf.clip(max=1.0)', ''),
    ('a.squeeze()', 'np.array([[1.0], [2.0]]).squeeze()', ''),
    ('a.repeat(2)', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nf.repeat(2)', ''),
    ('a.take([0, 2])', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nf.take([0, 2])', ''),
    ('a.dot(b)', 'q = np.array([[4.0, 1.0], [2.0, 3.0]])\nq.dot(q)', ''),
    ('a.dot(scalar)', 'q = np.array([[4.0, 1.0], [2.0, 3.0]])\nq.dot(2.0)', ''),
    ('a.trace()', 'q = np.array([[4.0, 1.0], [2.0, 3.0]])\nq.trace()', ''),
    ('a.trace(offset)', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm.trace(1)', ''),
    ('a.diagonal()', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm.diagonal()', ''),
    ('a.argsort()', 'f = np.array([1.5, -2.0, 0.0, 3.25])\na = f.argsort()\ntuple(int(k) for k in a)', ''),
    ('a.searchsorted(v)', 'np.array([1.0, 2.0, 3.0]).searchsorted(2.5)', ''),
    ('a.item()', 'np.array([[3.5]]).item()', ''),
    ('a.item(i)', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm.item(5)', ''),
    ('a.item(i, j)', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm.item(2, 1)', ''),
    ('a.fill(v)', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nf.fill(2.5)\nf', ''),
    ('a.nonzero()', 'f = np.array([1.5, -2.0, 0.0, 3.25])\na = f.nonzero()[0]\ntuple(int(k) for k in a)', ''),
    ('argsort, default axis', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\na = np.argsort(m)\ntuple(int(k) for k in a.flatten())', ''),
    ('argsort of ties keeps their order', 'a = np.argsort(np.array([2.0, 1.0, 2.0, 1.0, 2.0]))\ntuple(int(k) for k in a)', ''),
    ('argsort with a nan (nan last)', 'a = np.argsort(np.array([2.0, np.nan, 1.0]))\ntuple(int(k) for k in a)', ''),
    ('argsort of complex (lexicographic)', 'a = np.argsort(np.array([1 + 1j, 1 - 1j, 0.5 + 9j]))\ntuple(int(k) for k in a)', ''),
    ('maximum with a nan on the left', 'np.maximum(np.array([np.nan, 1.0, 5.0]), 2.0)', ''),
    ('minimum with a nan on the left', 'np.minimum(np.array([np.nan, 1.0, 5.0]), 2.0)', ''),
    ('clip of a nan', 'np.clip(np.array([np.nan, 1.0, 5.0]), 0.0, 3.0)', ''),
    ('an empty array has ndim 1', 'np.zeros(0).ndim', ''),
    ('an empty array reversed (was an access violation)', 'np.zeros(0)[::-1]', ''),
    ('an empty mask selects nothing', 'a1 = np.array([1.0, 2.0])\na1[np.zeros(0) > 1.0]', ''),
    # 8. THE NUMPY GAP SWEEP, STEPS 3b AND 3c (26 Nov 2026): numpy's signatures
    # over ulab's functions (positional arguments, lists, negative axes, numpy's
    # defaults, complex along an axis), a scalar on the left of an operator
    # (item 39, MicroPython patch 14), complex in place (40), a pair with an
    # index array (42), linalg.norm's ord/axis, cmath.rect's special values,
    # and numpy's Boolean arithmetic (43).
    ('scalar < array', 'f = np.array([1.5, -2.0, 0.0, 3.25])\n0.5 < f', ''),
    ('scalar >= array', 'f = np.array([1.5, -2.0, 0.0, 3.25])\n1.5 >= f', ''),
    ('int scalar > int16 array', 'i = np.array([3, 6, 0, 12], dtype=np.int16)\n5 > i', ''),
    ('a mask with the scalar first', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nf[0.0 < f]', ''),
    ('scalar % array', '10.0 % np.array([3.0, -4.0, 2.5])', ''),
    ('scalar // array', '7.0 // np.array([2.0, -3.0, 0.5])', ''),
    ('int scalar % int16 array', '10 % np.array([3, -4, 5], dtype=np.int16)', ''),
    ('scalar & int16 array', 'i = np.array([3, 6, 0, 12], dtype=np.int16)\n1 & i', ''),
    ('scalar | int16 array', 'i = np.array([3, 6, 0, 12], dtype=np.int16)\n5 | i', ''),
    ('scalar ^ int16 array', 'i = np.array([3, 6, 0, 12], dtype=np.int16)\n6 ^ i', ''),
    ('complex += scalar', 'z = np.array([1 + 1j, 2 - 1j])\nz += 1j\nz', ''),
    ('complex *= array', 'z = np.array([1 + 1j, 2 - 1j])\nz *= np.array([2.0, 1j])\nz', ''),
    ('complex /= real', 'z = np.array([1 + 1j, 2j])\nz /= 2.0\nz', ''),
    ('complex **= 2', 'z = np.array([1 + 1j, 2j])\nz **= 2\nz', 't'),
    ('complex view -= updates the array', 'z = np.array([[1 + 1j, 2 - 1j], [3j, -1.0 + 0j]])\nv = z[0]\nv -= 1.0\nz', ''),
    ('real += complex is refused', 'x = np.array([1.0, 2.0])\nx += 1j\nx', ''),
    ('columns by a list', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[:, [0, 2]]', ''),
    ('rows sliced, columns listed', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[1:, [3, 0]]', ''),
    ('listed rows of a column', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[[0, 2], 1]', ''),
    ("a row's listed columns", 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[1, [0, 3]]', ''),
    ('paired lists', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[[0, 1], [1, 2]]', ''),
    ('paired, one broadcast', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[[2], [0, 1, 3]]', ''),
    ('listed rows, sliced columns', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[[0, 2], 1:3]', ''),
    ('columns by a mask', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nb = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nm[:, b]', ''),
    ('assign listed columns', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[:, [0, 2]] = 9.0\nm', ''),
    ('assign listed columns a block', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[:, [0, 2]] = np.array([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]])\nm', ''),
    ('assign paired', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[[0, 1], [1, 2]] = -1.0\nm', ''),
    ("assign a row's listed columns", 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm[1, [0, 3]] = np.array([5.0, 6.0])\nm', ''),
    ('sort along the last axis by default', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.sort(m)', ''),
    ('sort, axis positional', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.sort(m, 0)', ''),
    ('sort, axis=None', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.sort(m, axis=None)', ''),
    ('sort of complex along an axis', 'z = np.array([[1 + 1j, 2 - 1j], [3j, -1.0 + 0j]])\nnp.sort(z, axis=0)', ''),
    ('a.sort() in place, last axis', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm.sort()\nm', ''),
    ('a.sort(0)', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm.sort(0)\nm', ''),
    ('median along axis 1, again (3b signature)', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.median(m, axis=1)', ''),
    ('median of a list', 'np.median([3.0, 1.0, 2.0])', ''),
    ('median of complex along an axis (was the median of everything)', 'z = np.array([[1 + 1j, 2 - 1j], [3j, -1.0 + 0j]])\nnp.median(z, axis=0)', ''),
    ('median, keepdims', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.median(m, axis=0, keepdims=True)', ''),
    ('std, negative axis', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.std(m, axis=-1)', 't'),
    ('a.std(-1)', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nm.std(-1)', 't'),
    ('std, ddof', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.std(m, axis=0, ddof=1)', 't'),
    ('std of complex along an axis', 'z = np.array([[1 + 1j, 2 - 1j], [3j, -1.0 + 0j]])\nnp.std(z, axis=0)', 't'),
    ('diff, positional n and axis', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.diff(m, 1, 0)', ''),
    ('diff, n=2', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.diff(f, 2)', ''),
    ('diff along the last axis by default', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.diff(m)', ''),
    ('diff, prepend', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.diff(f, prepend=0.0)', ''),
    ('diff of complex along axis 0', 'z = np.array([[1 + 1j, 2 - 1j], [3j, -1.0 + 0j]])\nnp.diff(z, axis=0)', ''),
    ('flip, axis positional', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.flip(m, 0)', ''),
    ('flip of all axes', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.flip(m)', ''),
    ('flip of a list', 'np.flip([1.0, 2.0, 3.0])', ''),
    ('diag, k positional', 'np.diag(np.array([1.0, 2.0]), 1)', ''),
    ('diag of a list', 'np.diag([1.0, 2.0])', ''),
    ('size, axis positional', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.size(m, 1)', ''),
    ('roll', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.roll(f, 1)', ''),
    ('roll along an axis', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.roll(m, -1, axis=1)', ''),
    ('roll by a tuple', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.roll(m, (1, 2), axis=(0, 1))', ''),
    ('roll of 2-D, no axis', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.roll(m, 5)', ''),
    ('isinf of a list', 'np.isinf([1.0, np.inf])', ''),
    ('isfinite of a list', 'np.isfinite([1.0, np.nan])', ''),
    ('linspace with array endpoints', 'np.linspace(np.array([0.0, 10.0]), np.array([1.0, 20.0]), 5)', 't'),
    ('linspace, retstep', 'np.linspace(0.0, 1.0, 5, retstep=True)', 't'),
    ('logspace with array endpoints', 'np.logspace(np.array([0.0, 1.0]), np.array([1.0, 2.0]), 3)', 't'),
    ('meshgrid', 'np.meshgrid(np.array([1.0, 2.0, 3.0]), np.array([4.0, 5.0]))', ''),
    ("meshgrid, indexing='ij'", "np.meshgrid(np.array([1.0, 2.0, 3.0]), np.array([4.0, 5.0]), indexing='ij')", ''),
    ('meshgrid of 2-D input (flattened)', 'np.meshgrid(np.array([[1.0, 2.0]]), np.array([3.0]))', ''),
    ('norm', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.linalg.norm(f)', 't'),
    ('norm, ord=1', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.linalg.norm(f, 1)', 't'),
    ('norm, ord=inf', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.linalg.norm(f, np.inf)', ''),
    ('norm, ord=3', 'f = np.array([1.5, -2.0, 0.0, 3.25])\nnp.linalg.norm(f, 3)', 't'),
    ('norm along axis 0', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.linalg.norm(m, axis=0)', 't'),
    ('norm along axis 1, ord=1', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.linalg.norm(m, 1, axis=1)', 't'),
    ('norm of a matrix, fro', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.linalg.norm(m)', 't'),
    ('norm of a matrix, ord=1', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.linalg.norm(m, 1)', ''),
    ('norm of a matrix, ord=inf', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.linalg.norm(m, np.inf)', ''),
    ('norm of a matrix, ord=2', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.linalg.norm(m, 2)', 't'),
    ('norm of a matrix, nuc', "m = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.linalg.norm(m, 'nuc')", 't'),
    ('norm, keepdims', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.linalg.norm(m, axis=1, keepdims=True)', 't'),
    ('norm of a complex vector', 'np.linalg.norm(np.array([3 + 4j, 1j]))', 't'),
    ('an axis that is not an integer is refused', 'm = np.array([[1.0, -2.5, 3.0, 0.5], [4.0, 0.0, -1.0, 2.0], [-3.0, 1.5, 2.5, -0.5]])\nnp.prod(m, np.array([0.0]))', ''),
    ('cmath.rect', 'import cmath\ncmath.rect(2.0, 0.5)', 't'),
    ('cmath.rect(inf, 0)', "import cmath\ncmath.rect(float('inf'), 0.0)", ''),
    ('cmath.rect(0, inf)', "import cmath\ncmath.rect(0.0, float('inf'))", ''),
    ('cmath.rect(-inf, 1)', "import cmath\ncmath.rect(float('-inf'), 1.0)", ''),
    ('np.array of bools is Boolean', 'np.array([True, False])', ''),
    ('np.array of nested bools', 'np.array([[True], [False]])', ''),
    ('bool + bool is or', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb + c', ''),
    ('bool * bool is and', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb * c', ''),
    ('bool & bool stays Boolean', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb & c', ''),
    ('bool | bool', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb | c', ''),
    ('bool ^ bool', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb ^ c', ''),
    ('bool + True', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb + True', ''),
    ('~bool', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\n~b', ''),
    ('bool + int is an int', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb + 3', 'i'),
    ('bool - int (was 254)', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb - 3', 'i'),
    ('int - bool', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\n3 - b', 'i'),
    ('bool * float', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb * 2.5', ''),
    ('bool + int16 array', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb + np.array([1, 2, 3, 4], dtype=np.int16)', ''),
    ('max of bool is a bool', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nnp.max(b)', ''),
    ('a.min() of bool', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb.min()', ''),
    ('bool += bool', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb += c\nb', ''),
    ('bool - bool is refused', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\nb - c', ''),
    ('-bool is refused', 'b = np.array([True, False, True, False])\nc = np.array([True, True, False, False])\n-b', ''),
    ('empty & empty (was None, then a crash)', 'e = np.zeros(0)\n(e > 0) & (e > 0)', ''),
    ('empty | True', 'e = np.zeros(0)\n(e > 0) | True', ''),
    ('empty % empty (was None)', 'e = np.zeros(0)\ne % e', ''),
    ('logical_and of empty arrays', 'e = np.zeros(0)\nnp.logical_and(e, e)', ''),
    ('around of an empty array', 'e = np.zeros(0)\nnp.around(e)', ''),
    ('isclose of Booleans', 'np.isclose(np.array([True, False]), np.array([True, True]))', ''),
    ('square of Booleans', 'np.square(np.array([True, False]))', ''),
    # ---- 9. complex arrays: copy, full, stacking, sums over an axis, where
    ('copy keeps inf+infj (was nan+nanj)', 'zi = np.array([complex(float("inf"), float("inf")), 1+2j, complex(-0.0, -float("inf"))])\nnp.array(zi)', ''),
    ('copy keeps -0.0', 'zi = np.array([complex(-0.0, 1), complex(1, -0.0)])\nnp.array(zi)', ''),
    ('np.array(complex, dtype=complex)', 'zi = np.array([complex(float("inf"), float("inf")), 1+2j])\nnp.array(zi, dtype=complex)', ''),
    ('real inf to complex', 'np.array(np.array([1.0, float("inf"), -float("inf")]), dtype=complex)', ''),
    ('solve with an inf-free complex rhs', 'np.linalg.solve(np.array([[2.0, 1.0], [1.0, 3.0]]), np.array([1+1j, 2-1j]))', 't'),
    ('full(3, 1j)', 'np.full(3, 1j)', ''),
    ('full((2, 2), 1-2j)', 'np.full((2, 2), 1-2j)', ''),
    ('full(3, 2.5) stays float', 'np.full(3, 2.5)', ''),
    ('full(2, 1j, dtype=complex)', 'np.full(2, 1j, dtype=complex)', ''),
    ('stack two complex arrays', 'np.array([z1, z1 * 2])', ''),
    ('stack a tuple of complex arrays', 'np.array((z1[:2], z1[2:]))', ''),
    ('stack a complex array and a list', 'np.array([z1[:2], [5, 6j]])', ''),
    ('stack complex arrays holding inf', 'zi = np.array([complex(float("inf"), float("inf")), 1+2j])\nnp.array([zi, zi])', ''),
    ('sum of stacked complex, axis 0', 'np.sum(np.array([z1, z1 * 2]), axis=0)', ''),
    ('sum of stacked complex, axis 1', 'np.sum(np.array([z1, z1 * 2]), axis=1)', ''),
    ('sum of a tuple of complex arrays, axis 0', 'np.sum((z1, z1 * 2), axis=0)', ''),
    ('sum of a list of complex arrays', 'np.sum([z1, z1 * 2])', ''),
    ('mean of stacked complex, axis 0', 'np.mean(np.array([z1, z1 * 2]), axis=0)', ''),
    ('where, complex both sides', 'np.where(np.array([True, False, True, False]), z1, z1 * 2)', ''),
    ('where, complex and 0', 'np.where(np.abs(z1) > 1.5, z1, 0)', ''),
    ('where, 0 and complex', 'np.where(np.abs(z1) > 1.5, 0, z1)', ''),
    ('where, complex scalars', 'np.where(np.array([True, False]), 1j, 2)', ''),
    ('where, 2-D complex', 'np.where(Z.real > 4.5, Z, -1)', ''),
    ('where, keeps inf+infj', 'zi = np.array([complex(float("inf"), float("inf")), 1+2j])\nnp.where(np.array([True, False]), zi, z1[:2])', ''),
    ('where, 2-D condition broadcast over a complex row', 'np.where(np.array([[True, False], [False, True]]), z1[:2], 0)', ''),
    ('where, broadcast keeps -0.0', 'zn = np.array([complex(-0.0, -0.0), complex(1, -0.0)])\nnp.where(np.array([[True, False], [True, True]]), zn, np.array([-0.0, 2.0]))', ''),
    ('where, float condition', 'np.where(np.array([0.0, 2.0, 0.0, -1.0]), z1, 7)', ''),
    # ---- 10. numpy names, group 1: aliases and one-liners (28 Nov 2026)
    ('amax', 'np.amax(A)', ''), ('amax axis 0', 'np.amax(A, axis=0)', ''), ('amin', 'np.amin(a1)', ''),
    ('atan2', 'np.atan2(a1, 3.0)', 't'), ('pow', 'np.pow(a1, 2)', ''),
    ('concat', 'np.concat((a1, a1))', ''), ('concat axis 1', 'np.concat([A, A], axis=1)', ''),
    ('asanyarray', 'np.asanyarray([1.5, 2.5])', ''), ('ascontiguousarray', 'np.ascontiguousarray(A)', ''),
    ('asfortranarray', 'np.asfortranarray([[1.5, 2.0], [3.0, 4.0]])', ''), ('require', 'np.require(a1)', ''),
    ('asarray_chkfinite', 'np.asarray_chkfinite(a1)', ''),
    ('asarray_chkfinite nan', 'np.asarray_chkfinite([1.0, float("nan")])', ''),
    ('astype to int16', 'np.astype(a1 + 0.7, np.int16)', ''), ('astype to float', 'np.astype(i1, np.float64)', ''),
    ('iterable list', 'np.iterable([1])', ''), ('iterable float', 'np.iterable(3.0)', ''),
    ('real_if_close real', 'np.real_if_close(np.array([1+1e-16j, 2+0j]))', ''),
    ('real_if_close stays complex', 'np.real_if_close(z1)', ''),
    ('cumulative_sum', 'np.cumulative_sum(a1)', ''),
    ('cumulative_sum initial', 'np.cumulative_sum(a1, include_initial=True)', ''),
    ('cumulative_sum axis 1', 'np.cumulative_sum(A, axis=1)', ''),
    ('cumulative_sum axis 0 initial', 'np.cumulative_sum(A, axis=0, include_initial=True)', ''),
    ('cumulative_sum 2-D no axis', 'np.cumulative_sum(A)', ''),
    ('cumulative_prod', 'np.cumulative_prod(a1)', ''),
    ('matmul matrix vector', 'np.matmul(A, np.ones(3))', ''), ('matmul vectors', 'np.matmul(np.ones(3), np.ones(3))', ''),
    ('matmul mismatch', 'np.matmul(a1[:3], a1[:2])', ''),
    ('matrix_transpose', 'np.matrix_transpose(A)', ''), ('matrix_transpose 1-D', 'np.matrix_transpose(a1)', ''),
    ('permute_dims', 'np.permute_dims(A)', ''), ('permute_dims axes', 'np.permute_dims(A, (1, 0))', ''),
    ('divmod', 'np.divmod(a1, 3.0)', ''), ('divmod negative', 'np.divmod(np.array([-7.0, 7.5]), 2.0)', ''),
    ('fmax nan', 'np.fmax(nanv, 2.0)', ''), ('fmin nan', 'np.fmin(nanv, 2.0)', ''),
    ('fmax arrays', 'np.fmax(np.array([1.0, 5.0, -2.0]), np.array([3.0, 4.0, -1.0]))', ''),
    ('fmax complex', 'np.fmax(np.array([1+2j, 3-1j, 2+0j, complex(float("nan"), 1), 1+1j]), '
                     'np.array([2+1j, 3-2j, 2+0j, 1+1j, complex(1, float("nan"))]))', ''),
    ('fmin complex', 'np.fmin(np.array([1+2j, 3-1j, 2+5j]), np.array([2+1j, 3-2j, 2+4j]))', ''),
    ('frexp', 'np.frexp(a1)', ''), ('frexp specials', 'np.frexp(np.array([0.0, -3.5, 1e-310]))', ''),
    ('frexp scalar', 'np.frexp(2.0)', ''), ('modf', 'np.modf(np.array([2.5, -2.5, 0.0]))', ''),
    ('ldexp', 'np.ldexp(np.array([1.0, 3.0]), np.array([2, -1], dtype=np.int32))', ''),
    ('gcd', 'np.gcd(np.array([12, 18, -27], dtype=np.int32), 6)', 'i'),
    ('lcm', 'np.lcm(np.array([4, 6], dtype=np.int32), 10)', 'i'), ('gcd of a float', 'np.gcd(2.0, 4)', ''),
    ('nextafter', 'np.nextafter(a1, 0.0)', ''), ('nextafter scalar', 'np.nextafter(1.0, 2.0)', ''),
    ('spacing', 'np.spacing(np.array([1.0, -1.0, 0.0, 1e300]))', ''),
    ('heaviside', 'np.heaviside(np.array([-1.5, 0.0, 2.0, nanv[1]]), 0.5)', ''),
    ('logaddexp', 'np.logaddexp(a1, 10.5)', 't'), ('logaddexp2', 'np.logaddexp2(a1, 12.0)', 't'),
    ('invert bool', 'np.invert(m4)', ''), ('invert uint8', 'np.invert(u1)', ''),
    ('invert int32', 'np.invert(j1)', ''), ('bitwise_not int8', 'np.bitwise_not(s1)', ''),
    ('bitwise_invert uint16', 'np.bitwise_invert(w1)', ''),
    ('invert float', 'np.invert(a1)', ''), ('invert int', 'np.invert(5)', ''),
    ('vdot complex', 'np.vdot(z1, z1)', ''), ('vdot 2-D', 'np.vdot(A, A)', ''),
    ('vecdot', 'np.vecdot(a1, a1)', ''), ('vecdot rows', 'np.vecdot(A, np.ones(3))', ''),
    ('matvec', 'np.matvec(A, np.ones(3))', ''), ('vecmat', 'np.vecmat(np.ones(4), A)', ''),
    ('linalg.cross', 'np.linalg.cross(np.array([1.0, 0, 0]), np.array([0, 1.0, 0]))', ''),
    ('linalg.cross 2-vectors', 'np.linalg.cross(np.array([1.0, 0]), np.array([0, 1.0]))', ''),
    ('linalg.outer', 'np.linalg.outer(a1, a1[:2])', ''), ('linalg.diagonal', 'np.linalg.diagonal(A)', ''),
    ('linalg.trace', 'np.linalg.trace(A)', ''),
    ('linalg.vector_norm', 'np.linalg.vector_norm(A)', 't'),
    ('linalg.vector_norm ord 1', 'np.linalg.vector_norm(a1, ord=1)', ''),
    ('linalg.matrix_norm', 'np.linalg.matrix_norm(A)', 't'),
    ('linalg.matrix_norm ord 1', 'np.linalg.matrix_norm(A, ord=1)', ''),
    ('linalg.matmul', 'np.linalg.matmul(A, np.ones(3))', ''),
    ('linalg.matrix_transpose', 'np.linalg.matrix_transpose(A)', ''),
    ('linalg.vecdot', 'np.linalg.vecdot(a1, a1)', ''),
    ('True_', 'np.True_', ''), ('False_', 'np.False_', ''),
    ('bool_ dtype', 'np.array([1, 0], dtype=np.bool_)', ''),
    ('double dtype', 'np.array([1.5], dtype=np.double)', ''),
    ('cdouble dtype', 'np.array([1j], dtype=np.cdouble)', ''),
    ('int_ dtype', 'np.array([3, 4], dtype=np.int_)', 'i'), ('intp dtype', 'np.array([3], dtype=np.intp)', 'i'),
    # ---- 11. numpy names, group 2a: sets, selection and placement (28 Nov 2026)
    ('isin', 'np.isin(a1, [11.0, 14.0, 99.0])', ''), ('isin invert 2-D', 'np.isin(A, [1.0, 5.0], invert=True)', ''),
    ('isin nan', 'np.isin(nanv, [float("nan"), 1.0])', ''), ('isin scalar', 'np.isin(2.0, [1.0, 2.0])', ''),
    ('union1d', 'np.union1d(a1, [9.0, 11.0])', ''), ('union1d int16', 'np.union1d(i1, i1)', ''),
    ('intersect1d', 'np.intersect1d(a1, [11.0, 13.0, 99.0])', ''), ('intersect1d nan', 'np.intersect1d(nanv, nanv)', ''),
    ('intersect1d indices', 'np.intersect1d(np.array([3.0, 1.0, 2.0, 1.0]), np.array([1.0, 3.0]), return_indices=True)', 'i'),
    ('setdiff1d', 'np.setdiff1d(a1, [11.0, 13.0])', ''), ('setdiff1d nan', 'np.setdiff1d(nanv, [1.0])', ''),
    ('setxor1d', 'np.setxor1d(a1, [11.0, 99.0])', ''), ('setxor1d nan', 'np.setxor1d(nanv, nanv)', ''),
    ('unique_values', 'np.sort(np.unique_values(np.array([3.0, 1.0, 3.0, 2.0])))', ''),
    ('unique_counts', 'np.unique_counts(np.array([3.0, 1.0, 3.0, 2.0]))', 'i'),
    ('unique_counts nan apart', 'np.unique_counts(nanv)', 'i'),
    ('unique_counts .counts', 'np.unique_counts(np.array([3.0, 1.0, 3.0])).counts', 'i'),
    ('unique_inverse', 'np.unique_inverse(np.array([3.0, 1.0, 3.0]))', 'i'),
    ('unique_all', 'np.unique_all(np.array([2.0, 2.0, 5.0]))', 'i'),
    ('lexsort', 'np.lexsort((np.array([1.0, 5.0, 1.0, 4.0]), np.array([9.0, 4.0, 0.0, 4.0])))', 'i'),
    ('lexsort nan last', 'np.lexsort([nanv, np.zeros(5)])', 'i'),
    ('ediff1d', 'np.ediff1d(a1)', ''), ('ediff1d ends', 'np.ediff1d(A, to_begin=-1.0, to_end=[100.0, 200.0])', ''),
    ('ediff1d int16', 'np.ediff1d(i1)', ''),
    ('trim_zeros', 'np.trim_zeros(np.array([0.0, 0.0, 1.0, 2.0, 0.0]))', ''),
    ('trim_zeros front', "np.trim_zeros(np.array([0.0, 1.0, 0.0]), 'f')", ''),
    ('trim_zeros all zero', 'np.trim_zeros(np.zeros(3))', ''),
    ('extract', 'np.extract(A > 4.5, A)', ''), ('extract shorter mask', 'np.extract(m4, a1)', ''),
    ('place', 'b = a1.copy()\nnp.place(b, b > 11.5, [0.0, -1.0])\nb', ''),
    ('place 2-D', 'B = A.copy()\nnp.place(B, B > 7.5, [9.0])\nB', ''),
    ('put', 'b = a1.copy()\nnp.put(b, [0, -1], [7.0, 8.0])\nb', ''),
    ('put 2-D', 'B = A.copy()\nnp.put(B, [1, 5], 0.5)\nB', ''),
    ('put out of bounds', 'b = a1.copy()\nnp.put(b, 9, 1.0)', ''),
    ('put wrap', "b = a1.copy()\nnp.put(b, 9, 1.0, mode='wrap')\nb", ''),
    ('putmask', 'b = a1.copy()\nnp.putmask(b, b > 11.5, [-1.0, -2.0])\nb', ''),
    ('copyto scalar', 'b = a1.copy()\nnp.copyto(b, 2.5)\nb', ''),
    ('copyto broadcast row', 'B = A.copy()\nnp.copyto(B, np.array([1.0, 2.0, 3.0]))\nB', ''),
    ('copyto where', 'B = A.copy()\nnp.copyto(B, 0.0, where=A > 6.5)\nB', ''),
    ('copyto float into int', 'c = i1.copy()\nnp.copyto(c, a1)', ''),
    ('choose', 'np.choose(np.array([0, 1, 1, 0], dtype=np.int16), [np.zeros(4), np.ones(4)])', ''),
    ('choose bad index', 'np.choose(np.array([2, 0], dtype=np.int16), [np.array([1.0, 2.0]), np.array([3.0, 4.0])])', ''),
    ('choose 2-D broadcast', 'np.choose(np.array([[0, 1], [1, 0]], dtype=np.int16), [np.array([1.0, 2.0]), np.array([10.0, 20.0])])', ''),
    ('select', 'np.select([a1 < 11.5, a1 > 13.5], [a1 * 2, a1 * 10], default=-1.0)', ''),
    ('select default 0', 'np.select([A > 8], [A])', ''),
    ('piecewise', 'np.piecewise(a1, [a1 < 12, a1 >= 12], [lambda v: -v, lambda v: v * 2])', ''),
    ('piecewise default', 'np.piecewise(a1, [a1 < 12], [0.0, 1.0])', ''),
    ('piecewise 2-D', 'np.piecewise(A, [A > 5], [lambda v: v + 100])', ''),
    # found by the cases above: numpy sorts a nan last (ulab's sort left the
    # array out of order), and unique's return_index is the FIRST occurrence
    # (MicroPython's sort is not stable)
    ('sort with nan', 'np.sort(np.array([1.0, 3.0, float("nan"), 1.0, 3.0, float("nan")]))', ''),
    ('sort with nan, 2-D', 'np.sort(np.array([[3.0, float("nan"), 1.0], [float("nan"), 2.0, 0.5]]), axis=1)', ''),
    ('sort with nan, axis 0', 'np.sort(np.array([[3.0, float("nan")], [float("nan"), 2.0], [1.0, 0.5]]), axis=0)', ''),
    ('unique first index', 'np.unique(np.array([5.0, 2.0, 2.0, 2.0, 1.0, 2.0]), return_index=True)', 'i'),
    ('argsort nan ties', 'np.argsort(np.array([2.0, float("nan"), 2.0, 1.0, 2.0]))', 'i'),
    # ---- 12. numpy names, group 2b: indexing and shape helpers (28 Nov 2026)
    ('diag_indices', 'np.diag_indices(3)', 'i'),
    ('diag_indices_from', 'np.diag_indices_from(np.zeros((3, 3)))', 'i'),
    ('diag_indices_from not square', 'np.diag_indices_from(A)', ''),
    ('tril_indices', 'np.tril_indices(3)', 'i'), ('tril_indices k m', 'np.tril_indices(3, k=-1, m=4)', 'i'),
    ('triu_indices', 'np.triu_indices(3, k=1)', 'i'),
    ('tril_indices_from', 'np.tril_indices_from(A)', 'i'), ('triu_indices_from', 'np.triu_indices_from(A, k=1)', 'i'),
    ('tril_indices_from 1-D', 'np.tril_indices_from(a1)', ''),
    ('mask_indices', 'np.mask_indices(3, np.triu)', 'i'), ('mask_indices k', 'np.mask_indices(3, np.triu, 1)', 'i'),
    ('indices 1-D', 'np.indices((4,))', 'i'), ('indices sparse', 'np.indices((2, 3), sparse=True)', 'i'),
    ('ix_', 'np.ix_(np.array([0, 2], dtype=np.int32), np.array([1, 2], dtype=np.int32))', 'i'),
    ('ix_ mask', 'np.ix_([True, False, True])', 'i'),
    ('unravel_index', 'np.unravel_index(7, (3, 4))', ''),
    ('unravel_index array', 'np.unravel_index(np.array([1, 11], dtype=np.int32), (3, 4))', 'i'),
    ('unravel_index out of bounds', 'np.unravel_index(12, (3, 4))', ''),
    ('ravel_multi_index', 'np.ravel_multi_index((np.array([0, 2], dtype=np.int32), np.array([3, 1], dtype=np.int32)), (3, 4))', 'i'),
    ('ravel_multi_index scalar', 'np.ravel_multi_index((2, 1), (3, 4))', ''),
    ('ravel_multi_index out of bounds', 'np.ravel_multi_index((3, 0), (3, 4))', ''),
    ('take_along_axis 1-D', 'np.take_along_axis(a1, np.array([4, 0, 2], dtype=np.int32), 0)', ''),
    ('take_along_axis rows', 'np.take_along_axis(A, np.argsort(-A, axis=1), 1)', ''),
    ('take_along_axis cols', 'np.take_along_axis(A, np.array([[0, 3, 1]], dtype=np.int32), 0)', ''),
    ('put_along_axis', 'B = A.copy()\nnp.put_along_axis(B, np.array([[0], [2], [1], [0]], dtype=np.int32), -1.0, 1)\nB', ''),
    ('fill_diagonal', 'B = A.copy()\nnp.fill_diagonal(B, 0.5)\nB', ''),
    ('fill_diagonal wrap', 'B = np.zeros((7, 3))\nnp.fill_diagonal(B, 1.0, wrap=True)\nB', ''),
    ('fill_diagonal values', 'B = np.zeros((3, 3))\nnp.fill_diagonal(B, [1.0, 2.0])\nB', ''),
    ('broadcast_shapes', 'np.broadcast_shapes((4, 1), (3,))', ''),
    ('broadcast_shapes clash', 'np.broadcast_shapes((2,), (3,))', ''),
    ('broadcast_to', 'np.broadcast_to(np.array([1.0, 2.0, 3.0]), (2, 3))', ''),
    ('broadcast_to int16', 'np.broadcast_to(i1, (2, 5))', ''),
    ('broadcast_arrays', 'np.broadcast_arrays(np.array([1.0, 2.0]), np.array([[3.0], [4.0], [5.0]]))', ''),
    ('block 1-D', 'np.block([a1, a1[:2]])', ''),
    ('block 2-D', 'np.block([[np.eye(2), np.zeros((2, 1))], [np.ones((1, 2)), np.ones((1, 1)) * 5]])', ''),
    ('resize', 'np.resize(a1, (2, 4))', ''), ('resize smaller', 'np.resize(a1, 3)', ''),
    ('resize int16', 'np.resize(i1, (3,))', ''),
    ('rollaxis 1', 'np.rollaxis(A, 1)', ''), ('rollaxis 0 to 2', 'np.rollaxis(A, 0, 2)', ''),
    ('rollaxis 0 to 1', 'np.rollaxis(A, 0, 1)', ''),
    ('unstack', 'np.unstack(A)', ''), ('unstack axis 1', 'np.unstack(A, axis=1)', ''),
    ('unstack 1-D', 'np.unstack(np.array([1.5, 2.5]))', ''),
    ('partition kth', 'np.partition(np.array([3.0, 1.0, 4.0, 1.5, 5.0]), 2)[2]', ''),
    ('partition values', 'np.sort(np.partition(np.array([3.0, 1.0, 4.0, 1.5, 5.0]), 2))', ''),
    ('argpartition kth', 'b = np.array([3.0, 1.0, 4.0, 1.5, 5.0])\nb[np.argpartition(b, 2)[2]]', ''),
    ('apply_along_axis sum', 'np.apply_along_axis(np.sum, 0, A)', ''),
    ('apply_along_axis rows', 'np.apply_along_axis(lambda v: v * 2, 1, A)', ''),
    ('apply_along_axis max', 'np.apply_along_axis(np.max, 1, A)', ''),
    ('fromfunction 2-D', 'np.fromfunction(lambda i, j: i * 10 + j, (2, 3))', ''),
    ('fromfunction 1-D', 'np.fromfunction(lambda i: i * i, (4,))', ''),
    ('fromiter', 'np.fromiter((x * 0.5 for x in range(5)), dtype=float)', ''),
    ('fromiter count', 'np.fromiter(iter([1.0, 2.0, 3.0]), float, count=2)', ''),
    ('fromiter too short', 'np.fromiter([1.0], float, count=3)', ''),
    # ---- 13. numpy names, group 2c: windows, i0, integer text, geomspace, nan
    # variants, histogram helpers (28 Nov 2026). Where cos, exp or sqrt enter,
    # to 12 digits: numpy has its own SIMD versions, the engine openlibm's
    # (trig) and the C library's.
    ('i0', 'np.i0(np.array([0.0, 1.0, 5.0, 10.0, -3.0]))', 't'), ('i0 scalar', 'np.i0(0.5)', 't'),
    ('i0 complex', 'np.i0(np.array([1+1j]))', ''),
    ('bartlett', 'np.bartlett(5)', ''), ('bartlett 1', 'np.bartlett(1)', ''), ('bartlett 0', 'np.bartlett(0)', ''),
    ('blackman', 'np.blackman(6)', 't'), ('hamming', 'np.hamming(5)', 't'), ('hanning', 'np.hanning(7)', 't'),
    ('kaiser', 'np.kaiser(6, 14)', 't'), ('kaiser 1', 'np.kaiser(1, 5)', ''),
    ('base_repr hex', 'S(np.base_repr(255, 16))', ''), ('base_repr padding', 'S(np.base_repr(-10, 3, padding=2))', ''),
    ('base_repr zero', 'S(np.base_repr(0))', ''), ('base_repr base 40', 'np.base_repr(5, 40)', ''),
    ('binary_repr', 'S(np.binary_repr(10))', ''), ('binary_repr negative', 'S(np.binary_repr(-3))', ''),
    ('binary_repr two\'s complement', 'S(np.binary_repr(-3, width=5))', ''),
    ('binary_repr power of two', 'S(np.binary_repr(-8, width=4))', ''),
    ('binary_repr too narrow', 'np.binary_repr(9, width=2)', ''), ('binary_repr zero', 'S(np.binary_repr(0, width=3))', ''),
    ('geomspace', 'np.geomspace(1, 1000, 4)', ''), ('geomspace negative', 'np.geomspace(-1, -1000, 4)', ''),
    # (geomspace raises 10 to a power: numpy's own pow, a last bit apart --
    # numpy gives 7.999999999999999 for the 8.0 here)
    ('geomspace no endpoint', 'np.geomspace(1, 256, 9, endpoint=False)', 't'),
    ('geomspace zero', 'np.geomspace(0, 10)', ''), ('geomspace 2 to 32', 'np.geomspace(2.0, 32.0, 5)', 't'),
    ('nancumsum', 'np.nancumsum(nanv)', ''), ('nancumprod', 'np.nancumprod(nanv)', ''),
    ('nancumsum axis 0', 'np.nancumsum(np.array([[1.0, float("nan")], [2.0, 3.0]]), axis=0)', ''),
    ('nanpercentile', 'np.nanpercentile(nanv, 50)', ''), ('nanpercentile list', 'np.nanpercentile(nanv, [25, 75])', ''),
    ('nanquantile', 'np.nanquantile(nanv, 0.5)', ''),
    ('nanpercentile axis 0', 'np.nanpercentile(np.array([[1.0, float("nan")], [3.0, 4.0]]), 50, axis=0)', ''),
    ('histogram_bin_edges', 'np.histogram_bin_edges(a1, bins=4)', ''),
    ('histogram_bin_edges range', 'np.histogram_bin_edges(a1, bins=3, range=(0.0, 30.0))', ''),
    ('histogram2d', 'np.histogram2d(np.array([0.1, 0.5, 0.9, 0.5]), np.array([0.2, 0.2, 0.8, 0.9]), bins=2)', ''),
    # complex input is binned as numpy bins it: lexicographically, between
    # complex edges (2-2j falls below the edge 2+0j); one complex coordinate
    # makes both so
    ('histogram2d complex', 'np.histogram2d(np.array([1+2j, 3-1j, 2+0j, 1-1j]), '
                            'np.array([2+1j, 1-2j, 1+1j, 3+0j]), bins=2)', ''),
    ('histogram2d complex at an edge', 'np.histogram2d(np.array([1+0j, 2-2j, 2+2j, 3+0j]), '
                                      'np.array([0.0, 0.0, 0.0, 1.0]), bins=2)', ''),
    ('histogram complex at an edge', 'np.histogram(np.array([1+0j, 2-2j, 2+2j, 3+0j]), bins=2)', 'i'),
    ('histogram complex', 'np.histogram(np.array([1+2j, 3-1j, 2+0j, 1-1j, 2.5+3j]), bins=3)', 'i'),
    ('histogram2d density','np.histogram2d(np.array([1.0, 2.0, 3.0]), np.array([1.0, 1.0, 2.0]), bins=[2, 3], density=True)', ''),
    # ---- 14. numpy names, group 2d: index tricks, pad, poly1d, fft (28 Nov 2026)
    ('s_', 'a1[np.s_[1:4]]', ''), ('s_ 2-D', 'A[np.s_[::2, 1]]', ''), ('index_exp', 'a1[np.index_exp[::2]]', ''),
    ('r_ float slice', 'np.r_[1.0:4.0]', ''), ('r_ arrays and a scalar', 'np.r_[a1, 0.5, a1[:2]]', ''),
    ('r_ points', 'np.r_[0:1:5j]', ''), ('r_ ints', 'np.r_[1:4, 7]', 'i'),
    ('c_', 'np.c_[a1, a1 * 2]', ''), ('c_ 2-D and 1-D', 'np.c_[A, np.ones(4)]', ''),
    ('mgrid 1-D', 'np.mgrid[0:5]', 'i'), ('mgrid points', 'np.mgrid[0:1:5j]', ''),
    ('ogrid', 'np.ogrid[0:3, 0:2]', 'i'),
    ('pad constant', 'np.pad(a1, 2)', ''),
    ('pad constant values', 'np.pad(a1, (1, 2), constant_values=(-1.0, 9.0))', ''),
    ('pad edge', "np.pad(a1, 2, mode='edge')", ''), ('pad wrap', "np.pad(a1, 3, mode='wrap')", ''),
    ('pad reflect', "np.pad(a1, 3, mode='reflect')", ''), ('pad symmetric', "np.pad(a1, 3, mode='symmetric')", ''),
    ('pad linear_ramp', "np.pad(a1, (2, 3), mode='linear_ramp', end_values=(0.0, 5.0))", 't'),
    ('pad 2-D constant', 'np.pad(A, 1)', ''), ('pad 2-D edge', "np.pad(A, ((1, 0), (0, 2)), mode='edge')", ''),
    ('pad 2-D reflect', "np.pad(A, 1, mode='reflect')", ''), ('pad int16', 'np.pad(i1, 1)', ''),
    ('pad maximum', "np.pad(a1, 2, mode='maximum')", ''), ('pad mean', "np.pad(a1, 1, mode='mean')", ''),
    ('poly1d call', 'p = np.poly1d([1.0, -3.0, 2.0])\np(4.0)', ''),
    ('poly1d coeffs', 'p = np.poly1d([1.0, -3.0, 2.0])\np.coeffs', ''),
    ('poly1d order', 'p = np.poly1d([1.0, -3.0, 2.0])\np.order', ''),
    ('poly1d roots', 'p = np.poly1d([1.0, -3.0, 2.0])\nnp.sort(np.real(p.roots))', ''),
    ('poly1d product', 'p = np.poly1d([1.0, -3.0, 2.0])\n(p * p).coeffs', ''),
    ('poly1d deriv', 'p = np.poly1d([1.0, -3.0, 2.0])\np.deriv().coeffs', ''),
    ('poly1d integ', 'p = np.poly1d([1.0, -3.0, 2.0])\np.integ().coeffs', ''),
    ('poly1d plus scalar', 'p = np.poly1d([1.0, -3.0, 2.0])\n(p + 1.0).coeffs', ''),
    ('poly1d [0]', 'p = np.poly1d([1.0, -3.0, 2.0])\np[0]', ''), ('poly1d [2]', 'p = np.poly1d([1.0, -3.0, 2.0])\np[2]', ''),
    ('poly1d power', 'p = np.poly1d([1.0, -3.0, 2.0])\n(p ** 2).coeffs', ''),
    ('poly1d leading zeros', 'np.poly1d([0.0, 0.0, 1.5, 2.0]).coeffs', ''),
    ('poly1d from roots', 'np.poly1d([1.0, 2.0], r=True).coeffs', ''),
    ('poly1d equal', 'np.poly1d([1.0, -1.0]) == np.poly1d([1.0, -1.0])', ''),
    # (rounded to 9 places, + (0+0j) so a rounded -0.0 reads as 0: numpy's FFT
    # returns exact zeros where this one leaves round-off of 1e-15)
    ('fft.rfft2', 'np.round(np.fft.rfft2(A), 9) + (0+0j)', ''),
    ('fft.irfft2 round trip', 'np.fft.irfft2(np.fft.rfft2(A[:, :2]))', 't'),
    ('fft.irfft2 shape', 'np.round(np.fft.irfft2(np.fft.rfft2(A), s=(4, 3)), 9) + 0.0', ''),
    ('fft.hfft', 'np.fft.hfft(np.array([1.0, 2.0 + 1j, 3.0]))', 't'), ('fft.ihfft', 'np.fft.ihfft(a1)', 't'),
    # the index tricks read a slice's parts: slice.start/.stop/.step and
    # slice.indices() are now on (mpconfigport.h), as in CPython. (A slice is
    # made with np.s_: MicroPython has no slice() constructor.)
    ('slice.indices', 'np.s_[1:9:2].indices(5)', ''), ('slice.start', 'np.s_[2:].start', ''),
    ('slice.step', 'np.s_[::3].step', ''),
    # ---- 15. found by replaying numpy's own test suite (28 Nov 2026)
    ('max of a 2-D list', 'np.max([[3.0, 6.0, 9.0], [8.0, 10.0, 2.0]], axis=0)', ''),
    ('min of a 2-D list', 'np.min([[3.0, 6.0], [8.0, 1.0]])', ''),
    ('argmax of a 2-D list', 'np.argmax([[1.0, 5.0], [3.0, 4.0]], axis=0)', 'i'),
    ('argmin of a 2-D list', 'np.argmin([[1.0, 5.0], [3.0, 4.0]], axis=1)', 'i'),
    ('sum of a 2-D list', 'np.sum([[1.0, 2.0], [3.0, 4.0]], axis=0)', ''),
    ('mean of a 2-D list', 'np.mean([[1.0, 2.0], [3.0, 4.0]], axis=1)', ''),
    ('abs of a 2-D list', 'np.abs([[-1.5, 2.0], [3.0, -4.0]])', ''),
    ('amax of a 2-D list', 'np.amax([[3.0, 6.0, 9.0], [8.0, 10.0, 2.0]], axis=1)', ''),
    ('dtype f8', "np.array([1.5, 2.0], dtype='f8')", ''), ('dtype <f8', "np.zeros(2, dtype='<f8')", ''),
    ('dtype i4', "np.zeros(3, dtype='i4')", 'i'), ('dtype c16', "np.array([1j], dtype='c16')", ''),
    ('dtype ?', "np.array([1, 0], dtype='?')", ''),
    ('require f8 C', "np.require(A, 'f8', ['C'])", ''),
    ('require unknown flag', "np.require(A, None, 'Q')", ''),
    ('require C and F', "np.require(A, None, ['C', 'F'])", ''),
    ('trim_zeros 2-D', 'np.trim_zeros(np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 2.0], [0.0, 3.0, 0.0], [0.0, 0.0, 0.0]]))', ''),
    ('trim_zeros 2-D axis 0', 'np.trim_zeros(np.array([[0.0, 0.0], [0.0, 1.0], [0.0, 0.0]]), axis=0)', ''),
    ('trim_zeros of a list is a list', 'type(np.trim_zeros([0.0, 1.0, 0.0])) is list', ''),
    ('trim_zeros bad trim', "np.trim_zeros(a1, 'front')", ''),
    ('select keeps int8', 'np.select([np.array([True, False, True])], [np.array([1, 2, 3], dtype=np.int8)])', ''),
    ('select float default', 'np.select([np.array([True, False, True])], [np.array([1, 2, 3], dtype=np.int8)], 0.5)', ''),
    ('select non-bool condition', 'np.select([np.array([1.0, 0.0, 1.0])], [a1[:3]])', ''),
    ('indices dtype float', 'np.indices((3,), dtype=float)', ''),
    ('astype of a numpy scalar', 'np.astype(a1[0], np.int16)', ''),
    ('astype of a Python float', 'np.astype(2.7, np.int16)', ''),
    ('piecewise scalar, two conditions', 'np.piecewise(4.0, [False, True], [1.0])', ''),
    ('place on a list', 'np.place([1.0, 2.0], [True, False], [0.0])', ''),
    ('int32 INT_MIN // -1', 'np.array([-2147483647 - 1, 7, -7], dtype=np.int32) // -1', ''),
    ('int32 INT_MIN % -1', 'np.array([-2147483647 - 1, 7, -7], dtype=np.int32) % -1', ''),
    ('int32 divmod by -1', 'np.divmod(np.array([-2147483647 - 1, 9], dtype=np.int32), -1)', ''),
    # along an axis longer than 32767: the index was int16 and wrapped
    # (39999 came out -25537); past 65535 the loop never ended (ulab item 49)
    ('argmax along a long axis', 'a = np.zeros((2, 40000))\na[0, 39999] = 1.0\na[1, 35000] = 2.0\nnp.argmax(a, axis=1)', 'i'),
    ('argmin along a long axis', 'a = np.zeros((2, 40000))\na[1, 33000] = -1.0\nnp.argmin(a, axis=1)', 'i'),
    ('max along an axis past 65535', 'a = np.zeros((2, 70000))\na[0, 69999] = 3.0\nnp.max(a, axis=1)', ''),
    # nan in min/max: the first nan wins (ulab item 50); it depended on where
    # the nan stood -- min([1, nan, 0]) was 0
    ('nan in min/max: min, nan mid', 'np.min(np.array([1.0, float("nan"), 0.0]))', ''),
    ('nan in min/max: max, nan mid', 'np.max(np.array([1.0, float("nan"), 0.0]))', ''),
    ('nan in min/max: argmin', 'np.argmin(np.array([1.0, float("nan"), 0.0, float("nan")]))', ''),
    ('nan in min/max: argmax', 'np.argmax(np.array([1.0, 0.0, float("nan")]))', ''),
    ('nan in min/max: along axis 1', 'np.min(np.array([[1.0, float("nan"), 0.0], [float("nan"), 2.0, 3.0], [4.0, 5.0, 6.0]]), axis=1)', ''),
    ('nan in min/max: along axis 0', 'np.max(np.array([[1.0, float("nan"), 0.0], [float("nan"), 2.0, 3.0]]), axis=0)', ''),
    ('nan in min/max: argmax axis 1', 'np.argmax(np.array([[1.0, float("nan"), 7.0], [2.0, 3.0, 1.0]]), axis=1)', 'i'),
    # cross of integer vectors (ulab item 51): int32 came out as the bytes of doubles
    ('cross of int32', 'np.cross(np.array([0, 1, 2], dtype=np.int32), np.array([1, 2, 3], dtype=np.int32))', ''),
    ('cross of int16, uint16', 'np.cross(np.array([0, 1, 2], dtype=np.int16), np.array([1, 2, 3], dtype=np.uint16))', ''),
    ('cross of int8 wraps', 'np.cross(np.array([100, 1, 0], dtype=np.int8), np.array([0, 100, 1], dtype=np.int8))', ''),
    ('linalg.cross of a stack', 'np.linalg.cross(np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int32), np.array([[1, 2, 3], [4, 5, 7]], dtype=np.int32))', ''),
    ('array of an array, dtype int32', 'np.array([np.array([-1.5, 2.0])], dtype=np.int32)', ''),
    # from the replay of numpy's own tests
    ('take_along_axis broadcasts', 'np.take_along_axis(np.array([[1.0, 2.0], [3.0, 4.0]]), np.array([[1, 0]], dtype=np.int32), axis=-1)', ''),
    ('take_along_axis axis None 2-D refused', 'np.take_along_axis(np.ones((3, 3)), np.ones((3, 1), dtype=np.int32), axis=None)', ''),
    ('take_along_axis negative index', 'np.take_along_axis(np.array([[1.0, 2.0, 3.0]]), np.array([[-1]], dtype=np.int32), axis=1)', ''),
    ('put_along_axis broadcasts', 'a = np.array([[10, 30, 20], [60, 40, 50]], dtype=np.int32)\nnp.put_along_axis(a, np.array([[0], [1]], dtype=np.int32), np.array([[2], [1]], dtype=np.int32), axis=0)\na', ''),
    ('pad reflect odd', 'np.pad(np.arange(0.0, 6.0), (8, 9), "reflect", reflect_type="odd")', ''),
    ('pad symmetric odd', 'np.pad(np.arange(0.0, 6.0), (8, 9), "symmetric", reflect_type="odd")', ''),
    ('pad reflect, long pad', 'np.pad(np.array([1.0, 5.0, 2.0]), (7, 8), "reflect")', ''),
    ('pad symmetric 2-D', 'np.pad(np.array([[1.0, 2.0], [3.0, 4.0]]), ((3, 1), (2, 4)), "symmetric")', ''),
    ('pad linear_ramp complex', 'np.pad(np.array([3.0 + 1.0j]), 3, mode="linear_ramp", end_values=0)', ''),
    ('pad linear_ramp int', 'np.pad(np.array([7, 1], dtype=np.int16), (4, 3), mode="linear_ramp", end_values=(0, -4))', ''),
    ('pad mean int rounds', 'np.pad(np.array([4, 5], dtype=np.int32), 2, "mean")', ''),
    ('pad negative stat_length', 'np.pad(np.arange(0.0, 6.0), 2, "mean", stat_length=-2)', ''),
    ('matmul of booleans', 'np.matmul(np.array([[True, False], [True, True]]), np.array([[True, False], [True, True]]))', ''),
    ('matmul of int16', 'np.matmul(np.array([[1, 2], [3, 4]], dtype=np.int16), np.array([[1, 0], [2, 1]], dtype=np.int16))', ''),
    # integer and Boolean products keep numpy's type (ulab item 52), in @ too
    ('@ of int16', 'np.array([[1, 2], [3, 4]], dtype=np.int16) @ np.array([[5, 6], [7, 8]], dtype=np.int16)', ''),
    ('@ of int8 wraps', 'np.array([[100, 100]], dtype=np.int8) @ np.array([[1], [1]], dtype=np.int8)', ''),
    ('@ of uint8 and int8', 'np.array([[200, 1]], dtype=np.uint8) @ np.array([[1], [-3]], dtype=np.int8)', ''),
    ('@ of int32 and uint16', 'np.array([[70000, 1]], dtype=np.int32) @ np.array([[2], [60000]], dtype=np.uint16)', ''),
    ('@ of int16 and float', 'np.array([[1, 2]], dtype=np.int16) @ np.array([[0.5], [0.25]])', ''),
    ('@ of booleans', 'np.array([[True, False], [False, False]]) @ np.array([[True, True], [False, True]])', ''),
    ('@ of bool and uint8', 'np.array([[True, True]]) @ np.array([[3], [4]], dtype=np.uint8)', ''),
    ('dot of booleans', 'np.dot(np.array([True, False]), np.array([True, True]))', ''),
    ('dot of int16 vectors', 'np.dot(np.array([1, 2, 3], dtype=np.int16), np.array([4, 5, 6], dtype=np.int16))', ''),
    ('dot of int32 matrix, vector', 'np.dot(np.array([[1, 2], [3, 4]], dtype=np.int32), np.array([5, 6], dtype=np.int32))', ''),
    # the int32 default (28 Nov 2026): a list of Python ints is an integer
    # array (numpy's int64, int32 here -- the 'i' flag compares them alike)
    ('int list is integer', 'np.array([3, 1, 2])', 'i'),
    ('nested int list is integer', 'np.array([[1, 2], [3, 4]])', 'i'),
    ('bools among ints', 'np.array([True, 2, 3])', 'i'),
    ('int list indexes', 'np.array([10.0, 20.0, 30.0])[np.array([2, 0])]', ''),
    ('int list / 2 is float', 'np.array([1, 2]) / 2', ''),
    ('int list ** 2 stays integer', 'np.array([1, 2, 3]) ** 2', 'i'),
    ('asarray of an int list', 'np.asarray([4, 5])', 'i'),
    ('integer arange', 'np.arange(5)', 'i'),
    ('short arange * 20000 does not wrap', 'np.arange(4) * 20000', 'i'),
    ('dot of int lists', 'np.dot([1, 2], [3, 4])', 'i'),
    ('sum of an int list', 'np.sum([1, 2, 3])', 'i'),
    ('histogram int edges', 'np.histogram(np.array([0.5, 1.5, 1.7]), bins=[0, 1, 2])', 'i'),
    # np.array(x) keeps x's dtype (ulab's array() defaulted to float), and a
    # mask copied to bool is a mask (ulab item 53: it came back all False)
    ('copy of int16 keeps int16', 'np.array(np.array([1, 2], dtype=np.int16))', ''),
    ('copy of uint8 keeps uint8', 'np.array(np.array([1, 200], dtype=np.uint8))', ''),
    ('copy of a mask', 'np.array(np.array([1.0, 0.0, 2.0]) > 0.5)', ''),
    ('copy of a mask, dtype bool', 'np.array(np.array([1.0, 0.0, 2.0]) > 0.5, dtype=bool)', ''),
    ('mask to uint8', 'np.array(np.array([1.0, 0.0, 2.0]) > 0.5, dtype=np.uint8)', ''),
    ('floats to bool', 'np.array(np.array([0.5, 0.0, -2.0]), dtype=bool)', ''),
    ('ix_ of an empty list', 'np.ix_([])', 'i'),
    ('empty int16 to float', 'np.array(np.zeros(0, dtype=np.int16), dtype=float)', ''),
    # ulab item 54: the length was cast to size_t past SIZE_MAX -- a segfault
    # ulab item 55: sum, mean and std in numpy's summation order (pairwise,
    # 8 accumulators, blocks of 128; a running sum along an outer axis) --
    # the sum of an identity matrix was 3.0000000000000004
    ('sum of eye(3)', 'np.sum(np.eye(3))', ''),
    ('sum, 1000 mixed magnitudes', 'np.sum(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(1000)]))', ''),
    ('sum, 129 values', 'np.sum(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(129)]))', ''),
    ('mean, 300 values', 'np.mean(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(300)]))', ''),
    ('std, 300 values', 'np.std(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(300)]))', ''),
    ('std ddof=1', 'np.std(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(300)]), ddof=1)', ''),
    ('var, 300 values', 'np.var(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(300)]))', ''),
    ('sum axis 0 (running)', 'np.sum(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(391)]).reshape((17, 23)), axis=0)', ''),
    ('sum axis 1 (pairwise)', 'np.sum(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(391)]).reshape((17, 23)), axis=1)', ''),
    ('mean axis 0', 'np.mean(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(391)]).reshape((17, 23)), axis=0)', ''),
    ('std axis 1', 'np.std(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(391)]).reshape((17, 23)), axis=1)', ''),
    ('var axis 0', 'np.var(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(391)]).reshape((17, 23)), axis=0)', ''),
    ('sum of a transpose', 'np.sum(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(391)]).reshape((17, 23)).T)', ''),
    ('std ddof = n is inf', 'np.std(np.array([1.0, 2.0]), ddof=2)', ''),
    ('int32 sum past 2**31', 'np.sum(np.array([2147483647, 2147483647, -5], dtype=np.int32))', ''),
    ('nansum axis 0', 'np.nansum(np.where(np.arange(391).reshape((17, 23)) % 5 == 0, float("nan"), np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(391)]).reshape((17, 23))), axis=0)', ''),
    ('nanmean, every ninth nan', 'np.nanmean(np.where(np.arange(300) % 9 == 0, float("nan"), np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(300)])))', ''),
    ('nanvar axis 1', 'np.nanvar(np.where(np.arange(391).reshape((17, 23)) % 5 == 0, float("nan"), np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(391)]).reshape((17, 23))), axis=1)', ''),
    ('nanstd, every ninth nan', 'np.nanstd(np.where(np.arange(300) % 9 == 0, float("nan"), np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(300)])))', ''),
    ('nanmean all nan', 'np.nanmean(np.array([float("nan"), float("nan")]))', ''),
    # argsort and sort with nans: numpy puts them last, in index order
    ('argsort two nans', 'np.argsort(np.array([float("nan"), float("nan"), 1.0]))', 'i'),
    ('argsort nans among values', 'np.argsort(np.array([float("nan"), 0.4, -0.4, float("nan"), 0.1]))', 'i'),
    ('sort complex with nans', 'np.sort(np.array([complex(float("nan"), 1), 2 + 0j, complex(1, float("nan")), -1 + 0j]))', ''),
    # where and full take numpy's result type
    ('where of two bools', 'np.where(m4, False, True)', ''),
    ('where of two ints', 'np.where(m4, 1, 0)', 'i'),
    ('where int16 and a Python int', 'np.where(m4[:2], s1.astype(np.int16), 0)', ''),
    ('where int16 and a float', 'np.where(m4[:2], s1.astype(np.int16), 0.5)', ''),
    ('full of True', 'np.full(3, True)', ''),
    ('full of an int', 'np.full(2, 7)', 'i'),
    # more wrong answers from the full replay (29 Nov 2026)
    ('norm of int32 INT_MIN, ord 3', 'np.linalg.norm(np.array([-2147483647 - 1], dtype=np.int32), ord=3)', 't'),
    ('matrix_power of a Boolean matrix', 'np.linalg.matrix_power(np.array([[True, False], [True, True]]), 3)', ''),
    ('clip a mask by ints', 'np.clip(m4, 1, 0)', 'i'),
    ('clip int8 by Python ints', 'np.clip(s1.astype(np.int8), -2, 2)', ''),
    ('clip int8 by a float', 'np.clip(np.array([-100, 5, 100], dtype=np.int8), -50.5, 50)', ''),
    ('all of a Python bool', 'np.all(True)', ''),
    ('any of a Python int', 'np.any(0)', ''),
    ('svd of a matrix with inf', 'np.linalg.svd(np.array([[float("inf"), 1.0], [1.0, 1.0]]))', ''),
    ('lstsq of a matrix with nan', 'np.linalg.lstsq(np.array([[float("nan"), 1.0], [1.0, 1.0]]), np.array([1.0, 2.0]))', ''),
    ('histogram of 0 bins', 'np.histogram(np.array([1.0, 2.0]), bins=0)', ''),
    ('median with a nan', 'np.median(np.array([1.0, float("nan"), 3.0]))', ''),
    ('percentile with a nan', 'np.percentile(np.array([15.0, float("nan"), 35.0, 40.0, 50.0]), 40.0)', ''),
    ('quantile, numpy lerp above 0.5', 'np.quantile(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(300)]), 0.73)', ''),
    ('percentile, numpy lerp below 0.5', 'np.percentile(np.array([((k * 7919) % 1000 - 500) * 10.0 ** ((k * 31) % 17 - 8) for k in range(129)]), 31.0)', ''),
    ('complex max with a nan', 'np.max(np.array([0j, complex(float("nan"), 0), 3 + 0j]))', ''),
    ('complex min with a nan', 'np.min(np.array([0j, complex(0, float("nan")), 3 + 0j]))', ''),
    ('nansum of complex nans', 'np.nansum(np.array([complex(float("nan"), 0), complex(float("nan"), 0)]))', ''),
    ('nanmean of complex', 'np.nanmean(np.array([1 + 2j, complex(float("nan"), 0), 3 - 1j]))', ''),
    ('array of two int8 arrays', 'np.array((np.array([-128, 1], dtype=np.int8), np.array([0, 2], dtype=np.int8)))', ''),
    ('array of int16 and int8 arrays', 'np.array([np.array([1, 2], dtype=np.int16), np.array([3, 4], dtype=np.int8)])', ''),
    ('histogram density', 'np.histogram(np.arange(10.0), [0, 1, 3, 6, 10], density=True)', 'i'),
    ('interp of a scalar', 'np.interp(0.3, np.array([0.0, 0.5, 1.0]), np.array([0.0, 1.0, 4.0]))', ''),
    ('interp with a period', 'np.interp(np.array([5.0, 355.0, 370.0]), np.array([350.0, 10.0, 20.0]), np.array([1.0, 2.0, 3.0]), period=360)', ''),
    ('interp period 0', 'np.interp(0.5, np.array([0.0, 1.0]), np.array([1.0, 2.0]), period=0)', ''),
    # numpy's keywords the full replay found missing (29 Nov 2026)
    ('array copy=None of an array', 'x = np.array([1.0, 2.0])\nnp.array(x, copy=None) is x', ''),
    ('array copy=False of an array', 'x = np.array([1.0, 2.0])\nnp.array(x, copy=False) is x', ''),
    ('array copy=False of a list', 'np.array([1.0, 2.0], copy=False)', ''),
    ('array copy=True copies', 'x = np.array([1.0, 2.0])\nnp.array(x, copy=True) is x', ''),
    ('array ndmin=2', 'np.array([1.0, 2.0], ndmin=2)', ''),
    ('array ndmin=1 of a 2-D', 'np.array([[1.0], [2.0]], ndmin=1)', ''),
    ('array order=F', 'np.array([[1.0, 2.0], [3.0, 4.0]], order="F")', ''),
    ('array bad order', 'np.array([1.0], order="X")', ''),
    ('sum initial=', 'np.sum(np.array([1.0, 2.0]), initial=10.0)', ''),
    ('sum where=', 'np.sum(np.array([1.0, 2.0, 4.0]), where=np.array([True, False, True]))', ''),
    ('sum dtype=float of ints', 'np.sum(np.array([1, 2, 3], dtype=np.int16), dtype=float)', ''),
    ('sum axis None keepdims', 'np.sum(np.eye(2), keepdims=True)', ''),
    ('mean where=', 'np.mean(np.array([[1.0, 2.0], [3.0, 4.0]]), axis=0, where=np.array([[True, False], [True, True]]))', ''),
    ('argmax out=', 'o = np.zeros(1, dtype=np.int32)\nnp.argmax(np.array([3.0, 1.0, 7.0]), axis=0, out=o, keepdims=True)\no', 'i'),
    ('argmin keepdims axis None', 'np.argmin(np.array([[3.0, 1.0], [0.5, 7.0]]), keepdims=True)', 'i'),
    ('sort descending', 'np.sort(np.array([3.0, 1.0, float("nan"), 3.0, 2.0]), descending=True)', ''),
    ('argsort stable descending', 'np.argsort(np.array([3.0, 1.0, float("nan"), 3.0, 2.0, 1.0]), stable=True, descending=True)', 'i'),
    ('argsort descending ints', 'np.argsort(np.array([2, 1, 2, 1, 2], dtype=np.int16), stable=True, descending=True)', 'i'),
    ('zeros shape= order=', 'np.zeros(shape=(2, 3), order="C")', ''),
    ('full fill_value= order=', 'np.full((2,), fill_value=3.5, order="F")', ''),
    ('empty device=None', 'np.empty((2, 2), device=None).shape', ''),
    ('full_like fill_value= dtype code', 'np.full_like(np.arange(3), dtype="c16", fill_value=0)', ''),
    ('zeros_like of a mask', 'np.zeros_like(m4)', ''),
    ('bincount of int32', 'np.bincount(np.array([1, 5, 2, 4, 1]))', 'i'),
    ('bincount minlength', 'np.bincount(np.array([0, 1, 1]), minlength=5)', 'i'),
    ('bincount weights', 'np.bincount(np.array([0, 1, 1]), weights=np.array([0.5, 1.0, 2.0]))', ''),
    ('bincount negative', 'np.bincount(np.array([0, -1]))', ''),
    ('bincount of floats', 'np.bincount(np.array([0.5, 1.0]))', ''),
    ('delete a slice', 'np.delete(np.arange(6), np.s_[1:4])', 'i'),
    ('delete a negative-step slice', 'np.delete(np.arange(6), np.s_[::-2])', 'i'),
    ('delete a mask', 'np.delete(np.arange(4), np.array([True, False, True, False]))', 'i'),
    ('delete a row', 'np.delete(np.array([[1, 2], [3, 4], [5, 6]]), 1, axis=0)', 'i'),
    ('delete columns', 'np.delete(np.array([[1, 2, 3], [4, 5, 6]]), [0, 2], axis=1)', 'i'),
    ('delete out of bounds', 'np.delete(np.arange(3), 5)', ''),
    ('eye with M positional', 'np.eye(4, 3)', ''),
    ('eye N, M, k positional', 'np.eye(2, 3, 1)', ''),
    ('linspace of one point', 'np.linspace(0, 1, 1)', ''),
    ('linspace of none', 'np.linspace(0, 1, 0)', ''),
    ('inner with a scalar', 'np.inner(np.array([1, 2], dtype=np.int8), 3)', 'i'),
    ('interp of nothing', 'np.interp([], [], [])', ''),
    ('all where=', 'np.all(np.array([[True, False], [False, False]]), axis=0, where=np.array([[True], [False]]))', ''),
    ('any where=', 'np.any(np.array([0, 1]), where=np.array([True, False]))', ''),
    ('full_like int8 overflow', 'np.full_like(np.array([1, 1], dtype=np.int8), 1000)', ''),
    ('full uint8 overflow', 'np.full(2, 300, dtype=np.uint8)', ''),
    ('put empty values', 'a = np.zeros(3)\nnp.put(a, [0, 1], [])\na', ''),
    ('sum initial -0.0', 'np.sum(np.array([-0.0, -0.0]), initial=-0.0)', ''),
    ('average weighted keepdims', 'np.average(np.array([1.0, 2.0, 3.0]), weights=np.array([3.0, 1.0, 0.0]), keepdims=True)', ''),
    ('average weights sum to zero', 'np.average(np.array([1.0, 2.0]), weights=np.array([1.0, -1.0]))', ''),
    ('array of a Python float', 'np.array(5.0)', ''),
    # numpy's argument checks, made before any refusal (29 Nov 2026): the
    # exception class is compared (E:Type)
    ('check 1: np.var([1.0, -1.0, 1.0, -1.0], ddof=1, correction=1)', 'np.var([1.0, -1.0, 1.0, -1.0], ddof=1, correction=1)', ''),
    ('check 2: np.nanvar(np.array([1.0, 2.0]), ddof=0.5, correction=0.5)', 'np.nanvar(np.array([1.0, 2.0]), ddof=0.5, correction=0.5)', ''),
    ('check 3: np.nanvar(np.array([1.0, 2.0]), dtype=bool)', 'np.nanvar(np.array([1.0, 2.0]), dtype=bool)', ''),
    ('check 4: np.nanmean(np.array([1.0, 2.0]), dtype=bool)', 'np.nanmean(np.array([1.0, 2.0]), dtype=bool)', ''),
    ("check: np.quantile([1.0, 2.0], 0.5, method='foobar')", "np.quantile([1.0, 2.0], 0.5, method='foobar')", ''),
    ("check: np.quantile([1.0, 2.0], 0.5, weights=[-0.5, 1.0], method='inverted_cdf", "np.quantile([1.0, 2.0], 0.5, weights=[-0.5, 1.0], method='inverted_cdf')", ''),
    ('check 5: np.quantile([1.0, 2.0], 0.5, weights=[0.5, 1.0])', 'np.quantile([1.0, 2.0], 0.5, weights=[0.5, 1.0])', ''),
    ('check 6: np.cross([1, 2], [3, 4])', 'np.cross([1, 2], [3, 4])', ''),
    ('check 7: np.array_split(np.arange(10), 0)', 'np.array_split(np.arange(10), 0)', ''),
    ("check: np.bincount(['1'])", "np.bincount(['1'])", ''),
    ('check 8: np.bincount(2)', 'np.bincount(2)', ''),
    ('check 9: np.copyto([1, 2, 3], [2, 3, 4])', 'np.copyto([1, 2, 3], [2, 3, 4])', ''),
    ("check: np.copyto(np.zeros(3, dtype=np.uint8), 3, casting='equiv')", "np.copyto(np.zeros(3, dtype=np.uint8), 3, casting='equiv')", ''),
    ('check 10: np.reshape(np.zeros((1, 1)), (1.0, 1.0))', 'np.reshape(np.zeros((1, 1)), (1.0, 1.0))', ''),
    ('check 11: np.searchsorted(np.array([5, 2, 1, 3, 4]), 0, sorter=[1, 2])', 'np.searchsorted(np.array([5, 2, 1, 3, 4]), 0, sorter=[1, 2])', ''),
    ('check 12: np.searchsorted(np.array([5, 2, 1, 3, 4]), 0, sorter=[1.1])', 'np.searchsorted(np.array([5, 2, 1, 3, 4]), 0, sorter=[1.1])', ''),
    ('check 13: np.unique(np.arange(10), axis=2)', 'np.unique(np.arange(10), axis=2)', ''),
    ('check 14: np.unique(np.arange(4.0), axis=0.0)', 'np.unique(np.arange(4.0), axis=0.0)', ''),
    ('check 15: np.polyfit([1.0], [1.0], 0, cov=True)', 'np.polyfit([1.0], [1.0], 0, cov=True)', ''),
    ("check: np.convolve(np.ones(10), np.ones(3), mode='f')", "np.convolve(np.ones(10), np.ones(3), mode='f')", ''),
    ('check 16: np.correlate(np.ones(10), np.ones(3), mode=None)', 'np.correlate(np.ones(10), np.ones(3), mode=None)', ''),
    ("check: np.correlate(np.zeros(0), np.ones(10), mode='full')", "np.correlate(np.zeros(0), np.ones(10), mode='full')", ''),
    ('check 17: np.zeros((3037000500, 3037000500), dtype=np.int8)', 'np.zeros((3037000500, 3037000500), dtype=np.int8)', ''),
    ('check 18: np.zeros((1,), like=1)', 'np.zeros((1,), like=1)', ''),
    ('check 19: np.full((1,), 2, like=1)', 'np.full((1,), 2, like=1)', ''),
    ('check 20: np.ascontiguousarray((2, 3), like=1)', 'np.ascontiguousarray((2, 3), like=1)', ''),
    ('check 21: np.delete(np.arange(5), True)', 'np.delete(np.arange(5), True)', ''),
    ('check 22: np.delete([0, 1, 2], np.zeros(0))', 'np.delete([0, 1, 2], np.zeros(0))', ''),
    ('check 23: np.insert([0, 1, 2], np.array([1.0, 2.0]), [10, 20])', 'np.insert([0, 1, 2], np.array([1.0, 2.0]), [10, 20])', ''),
    ('check 24: np.clip(np.arange(5), 2)', 'np.clip(np.arange(5), 2)', ''),
    ('check 25: np.clip(np.arange(5), 2, 3, max=3)', 'np.clip(np.arange(5), 2, 3, max=3)', ''),
    ('check 26: np.digitize([-1, 0, 1], [0, 0, 1, 0])', 'np.digitize([-1, 0, 1], [0, 0, 1, 0])', ''),
    ('check 27: np.gradient(np.arange(25.0).reshape((5, 5)), np.array([1.0, 2.0, 3.0, ', 'np.gradient(np.arange(25.0).reshape((5, 5)), np.array([1.0, 2.0, 3.0, 4.0, 5.0]))', ''),
    ('check 28: np.gradient(np.array([[1.0, 1.0], [3.0, 4.0]]), axis=3)', 'np.gradient(np.array([[1.0, 1.0], [3.0, 4.0]]), axis=3)', ''),
    ('check 29: np.where([True], np.array([1], dtype=np.uint8), 1000)', 'np.where([True], np.array([1], dtype=np.uint8), 1000)', ''),
    ("check: np.arange(3, dtype='bool')", "np.arange(3, dtype='bool')", ''),
    ('check 30: np.array([256], dtype=np.uint8)', 'np.array([256], dtype=np.uint8)', ''),
    ('check 31: np.choose(np.zeros((5, 3)), [3, -1])', 'np.choose(np.zeros((5, 3)), [3, -1])', ''),
    ("check: np.empty_like([], device='nonsense')", "np.empty_like([], device='nonsense')", ''),
    ('check 32: np.histogram(np.linspace(0, 1, 100), 2.4)', 'np.histogram(np.linspace(0, 1, 100), 2.4)', ''),
    ('check 33: np.histogram(np.arange(10.0) + 0.5, range=[1, 0])', 'np.histogram(np.arange(10.0) + 0.5, range=[1, 0])', ''),
    ('check 34: np.hsplit(1, 1)', 'np.hsplit(1, 1)', ''),
    ('check 35: np.interp([], [], [3, 4, 5])', 'np.interp([], [], [3, 4, 5])', ''),
    ('check 36: np.isneginf(np.array([1 + 0j]))', 'np.isneginf(np.array([1 + 0j]))', ''),
    ('check 37: np.linalg.matrix_rank(np.eye(4), tol=0.01, rtol=0.01)', 'np.linalg.matrix_rank(np.eye(4), tol=0.01, rtol=0.01)', ''),
    ('check 38: np.fft.ifft([])', 'np.fft.ifft([])', ''),
    ('check 39: np.array_split(np.arange(10), -1)', 'np.array_split(np.arange(10), -1)', ''),
    ("check: np.percentile([1.0, 2.0], 56, method='foobar')", "np.percentile([1.0, 2.0], 56, method='foobar')", ''),
    ('check 40: np.cov(np.array([[0.0, 1.0, 2.0], [2.0, 1.0, 0.0]]), fweights=np.array', 'np.cov(np.array([[0.0, 1.0, 2.0], [2.0, 1.0, 0.0]]), fweights=np.array([1.5, 4.5, 1.0]))', ''),
    ('check 41: np.cov(np.array([[0.0, 1.0, 2.0], [2.0, 1.0, 0.0]]), fweights=np.array', 'np.cov(np.array([[0.0, 1.0, 2.0], [2.0, 1.0, 0.0]]), fweights=np.array([-1, -1, -1]))', ''),
    ('check 42: np.convolve(np.array([1.0, 2.0, 3.0]), np.array([0.0, 1.0, 0.5]), mode', "np.convolve(np.array([1.0, 2.0, 3.0]), np.array([0.0, 1.0, 0.5]), mode='same')", ''),
    ('check 43: np.convolve(np.array([1.0, 2.0, 3.0, 4.0]), np.array([1.0, -1.0]), mod', "np.convolve(np.array([1.0, 2.0, 3.0, 4.0]), np.array([1.0, -1.0]), mode='valid')", ''),
    # loadtxt: numpy's argument checks, and its squeeze of a one-row or
    # one-column file to 1-D (ulab's reader kept it 2-D) -- 29 Nov 2026
    ('loadtxt one column', "f = open('C:/temp/_na_lt.txt', 'w')\\nf.write('1\\n2\\n3\\n')\\nf.close()\\nnp.loadtxt('C:/temp/_na_lt.txt')", ''),
    ('loadtxt one column ndmin=2', "f = open('C:/temp/_na_lt.txt', 'w')\\nf.write('1\\n2\\n3\\n')\\nf.close()\\nnp.loadtxt('C:/temp/_na_lt.txt', ndmin=2)", ''),
    ('loadtxt one row', "f = open('C:/temp/_na_lt.txt', 'w')\\nf.write('1 2 3\\n')\\nf.close()\\nnp.loadtxt('C:/temp/_na_lt.txt')", ''),
    ('loadtxt one row ndmin=2', "f = open('C:/temp/_na_lt.txt', 'w')\\nf.write('1 2 3\\n')\\nf.close()\\nnp.loadtxt('C:/temp/_na_lt.txt', ndmin=2)", ''),
    ('loadtxt table', "f = open('C:/temp/_na_lt.txt', 'w')\\nf.write('1 2\\n3 4\\n')\\nf.close()\\nnp.loadtxt('C:/temp/_na_lt.txt')", ''),
    ('loadtxt bad ndmin', "f = open('C:/temp/_na_lt.txt', 'w')\\nf.write('1 2\\n')\\nf.close()\\nnp.loadtxt('C:/temp/_na_lt.txt', ndmin=3)", ''),
    ('loadtxt negative skiprows', "f = open('C:/temp/_na_lt.txt', 'w')\\nf.write('1 2\\n')\\nf.close()\\nnp.loadtxt('C:/temp/_na_lt.txt', skiprows=-1)", ''),
    ('loadtxt float usecols', "f = open('C:/temp/_na_lt.txt', 'w')\\nf.write('1 2\\n')\\nf.close()\\nnp.loadtxt('C:/temp/_na_lt.txt', usecols=1.5)", ''),
    ('arange of 2**64', 'np.arange(2 ** 64)', ''),
    ('arange of an impossible step', 'np.arange(0.0, 1e300, 1e-300)', ''),
    ('vdot of booleans','np.vdot(np.array([True, False]), np.array([True, True]))', ''),
    ('gcd keeps int16', 'np.gcd(np.array([12, 120], dtype=np.int16), np.array([20, 200], dtype=np.int16))', ''),
    ('geomspace one point', 'np.geomspace(0.3, 20.3, num=1)', ''),
    ('geomspace complex through 1j', 'np.round(np.geomspace(-1, 1, num=3, dtype=complex) + (1 + 1j), 12)', ''),
    ('geomspace imaginary', 'np.geomspace(1j, 16j, num=5)', 't'),
    ('histogram_bin_edges range, 30 bins', 'np.histogram_bin_edges(np.array([0.0, 1.0, 3.0]), bins=30, range=(-0.5, 5.0))', ''),
    ('partition kth out of range', 'np.partition(np.arange(0.0, 10.0), 11)', ''),
    ('partition bad kind', 'np.partition(np.arange(0.0, 10.0), 2, kind="nonsense")', ''),
    ('put on an empty array', 'np.put(np.zeros(0), 1, 1.0, mode="wrap")', ''),
    ('putmask size mismatch', 'a = np.arange(0.0, 3.0)\nnp.putmask(a, [True], 5.0)', ''),
    ('ravel_multi_index modes per axis', 'np.ravel_multi_index((np.array([3, 6, 6], dtype=np.int32), np.array([4, 5, 1], dtype=np.int32)), (4, 4), mode=("clip", "wrap"))', 'i'),
    ('ravel_multi_index order F', 'np.ravel_multi_index((np.array([1, 2], dtype=np.int32), np.array([3, 0], dtype=np.int32)), (3, 4), order="F")', 'i'),
    ('ravel_multi_index float refused', 'np.ravel_multi_index((0.1, 0.0), (2, 2))', ''),
    ('unravel_index float refused', 'np.unravel_index(0.5, (2, 2))', ''),
    ('lexsort axis out of range', 'np.lexsort(np.ones((3, 4)), axis=2)', ''),
    ('ediff1d float into int refused', 'np.ediff1d(np.array([1, 2, 3], dtype=np.int32), to_end=float("nan"))', ''),
    ('ediff1d int ends', 'np.ediff1d(np.array([1, 2], dtype=np.int32), to_begin=7, to_end=9)', ''),
    ('ascontiguousarray of a scalar', 'np.ascontiguousarray(3.5)', ''),
    ('amax of a scalar, axis 1', 'np.amax(1.5, 1)', ''),

    # ---- 16. the ufunc sweep (29 Nov 2026): every elementwise ufunc on each
    # dtype, edge values and Python scalars on either side, against numpy
    ('int8 + an int it cannot hold', 'np.array([1, 2], dtype=np.int8) + 200', ''),
    ('int8 + an int it holds', 'np.array([1, 2], dtype=np.int8) + 100', ''),
    ('reflected int beside int8', '2 - np.array([1, -128], dtype=np.int8)', ''),
    ('int8 ** int wraps', 'np.array([3, -2, 5], dtype=np.int8) ** 5', ''),
    ('int16 ** int16 wraps', 'np.array([6, 7], dtype=np.int16) ** np.array([6, 5], dtype=np.int16)', ''),
    ('int ** int8 reflected', '2 ** np.array([3, 7], dtype=np.int8)', ''),
    ('Boolean ** Boolean is int8', 'np.array([True, False]) ** np.array([True, True])', ''),
    ('integer to a negative power refused', 'np.array([2, 3], dtype=np.int32) ** -1', ''),
    ('power int16 with int32', 'np.power(np.array([3, -2], dtype=np.int16), np.array([20, 31], dtype=np.int32))', ''),
    ('bitwise_and int8 with an int','np.bitwise_and(np.array([-128, 5, 127], dtype=np.int8), 2)', ''),
    ('bitwise_and Boolean with an int', 'np.bitwise_and(np.array([True, False, True]), 3)', ''),   # DIVERGENCES
    ('bitwise_and Boolean with Boolean', 'np.bitwise_and(np.array([True, False, True]), np.array([True, True, False]))', ''),
    ('bitwise_or Boolean with int8', 'np.bitwise_or(np.array([True, False]), np.array([-2, 4], dtype=np.int8))', ''),
    ('Boolean + int8 is int8', 'np.array([True, False, True]) + np.array([-128, 5, 127], dtype=np.int8)', ''),
    ('Boolean // Boolean is int8', 'np.array([True, False, True]) // np.array([True, True, True])', ''),
    ('Boolean % Boolean is int8', 'np.array([True, False, True]) % np.array([True, True, True])', ''),
    ('left_shift int8 wraps', 'np.left_shift(np.array([-128, 5, 127], dtype=np.int8), 1)', ''),
    ('left_shift uint16 wraps', 'np.left_shift(np.array([1, 40000], dtype=np.uint16), np.array([3, 1], dtype=np.uint16))', ''),
    ('left_shift past the width', 'np.left_shift(np.array([-5, 0, 7], dtype=np.int32), 40)', ''),
    ('right_shift past the width', 'np.right_shift(np.array([-5, 0, 7], dtype=np.int32), 40)', ''),
    ('right_shift negative count', 'np.right_shift(np.array([-5, 0, 7], dtype=np.int32), -1)', ''),
    ('maximum int32 with an int', 'np.maximum(np.array([-5, 0, 7], dtype=np.int32), 2)', ''),
    ('maximum int8 with an int', 'np.maximum(np.array([-128, 5, 127], dtype=np.int8), 2)', ''),
    ('minimum uint8 with int8', 'np.minimum(np.array([0, 200], dtype=np.uint8), np.array([-3, 100], dtype=np.int8))', ''),
    ('maximum Boolean', 'np.maximum(np.array([True, False, False]), np.array([False, False, True]))', ''),
    ('maximum complex unchanged', 'np.maximum(np.array([1 + 5j, 2 + 0j]), np.array([1 + 6j, 1 + 9j]))', ''),
    ('bitwise_and an int out of range', 'np.bitwise_and(np.array([0, 128, 255], dtype=np.uint8), -1)', ''),
    ('uint8 > -1 compares', 'np.array([0, 128, 255], dtype=np.uint8) > -1', ''),
    ('greater uint8 and 300', 'np.greater(np.array([0, 255], dtype=np.uint8), 300)', ''),
    ('uint8 / -1 divides', 'np.array([0, 128, 255], dtype=np.uint8) / -1', ''),
    ('bitwise_and refuses floats', 'np.bitwise_and(np.array([1.5, 2.0]), 1)', ''),
    ('left_shift refuses floats', 'np.left_shift(np.array([1.5, 2.0]), 1)', ''),
    ('ldexp refuses a float exponent', 'np.ldexp(np.array([1.5, -0.0, 2.0]), 1.5)', ''),
    ('arctan2 refuses complex', 'np.arctan2(np.array([1j]), 1)', ''),
    ('fmod refuses complex', 'np.fmod(np.array([1j]), 1)', ''),
    ('hypot refuses complex', 'np.hypot(np.array([1j]), 1)', ''),
    ('copysign refuses complex', 'np.copysign(np.array([1j]), 1)', ''),
    ('heaviside refuses complex', 'np.heaviside(2, np.array([1j]))', ''),
    ('degrees refuses complex', 'np.degrees(np.array([1j]))', ''),
    ('trunc refuses complex', 'np.trunc(np.array([1j]))', ''),
    ('ceil keeps int32', 'np.ceil(np.array([-5, 0, 7], dtype=np.int32))', ''),
    ('floor keeps uint8', 'np.floor(np.array([0, 255], dtype=np.uint8))', ''),
    ('trunc keeps int8', 'np.trunc(np.array([-128, 127], dtype=np.int8))', ''),
    ('rint of int32 is float', 'np.rint(np.array([-5, 0, 7], dtype=np.int32))', ''),
    ('reciprocal of int32 is int32', 'np.reciprocal(np.array([1, -1, 2, 3, -7], dtype=np.int32))', ''),
    ('fmax keeps int32', 'np.fmax(np.array([-5, 0, 7], dtype=np.int32), 2)', ''),
    ('fmod keeps int32', 'np.fmod(np.array([-5, 0, 7], dtype=np.int32), 3)', ''),
    ('fmod by an infinity', 'np.fmod(np.array([0.0, 2.5, -3.0]), float("inf"))', ''),
    ('fmod keeps the zero sign', 'np.fmod(np.array([-2.0, 2.0, -0.0]), 1.0)', ''),
    ('fmod exact', 'np.fmod(np.array([1e22, 0.1]), np.array([3.0, 0.03]))', ''),
    ('power of a Boolean and an int', 'np.power(np.array([True, False]), 2)', ''),
    ('abs of uint8 holding 128', 'abs(np.array([0, 1, 128, 200, 255], dtype=np.uint8))', ''),
    ('abs of uint16', 'np.abs(np.array([0, 40000, 65535], dtype=np.uint16))', ''),
    ('abs of minus zero', 'np.abs(np.array([-0.0, -1.5, 2.0]))', ''),
    ('copysign int8 least value', 'np.copysign(np.array([-128, 5], dtype=np.int8), 1.0)', ''),
    ('copysign int32 least value', 'np.copysign(np.array([-2147483648, 3], dtype=np.int32), -1)', ''),
    ('copysign of minus zero', 'np.copysign(np.array([-0.0, 0.0]), np.array([0.0, -0.0]))', ''),
    ('hypot int32 least value', 'np.hypot(np.array([-2147483648, 3], dtype=np.int32), np.array([0, 4], dtype=np.int32))', ''),
    ('hypot inf beside nan', 'np.hypot(np.array([float("inf"), float("nan")]), np.array([float("nan"), float("-inf")]))', ''),
    ('gcd wraps in int8', 'np.gcd(np.array([-128, 12], dtype=np.int8), np.array([0, 8], dtype=np.int8))', ''),
    ('lcm wraps in int8', 'np.lcm(np.array([-127, 100, 4], dtype=np.int8), np.array([-2, 3, 6], dtype=np.int8))', ''),
    ('gcd refuses two Booleans', 'np.gcd(np.array([True, False]), np.array([True, True]))', ''),
    ('modf keeps the zero sign', 'np.modf(np.array([-1.0, -7.0, 2.5]))', ''),
    ('sqrt rounded once', 'np.sqrt(np.array([0.9999999999999999, 2.0]))', ''),
    ('degrees in one multiplication', 'np.degrees(np.array([0.1, 1.0]))', ''),
    ('radians in one multiplication', 'np.radians(np.array([1.5, 90.0]))', ''),
    ('cbrt of a subnormal', 'np.cbrt(np.array([5e-324, -1e-310]))', 't'),
    ('complex ordering with a nan', 'np.array([0j, 1 + 0j]) > np.array([complex(-1, float("nan")), 0j])', ''),
    ('expm1 of a small complex', 'np.expm1(np.array([1e-10 + 1e-10j, 1j]))', 't'),
    ('sign refuses a Boolean', 'np.sign(np.array([True, False]))', ''),
    ('positive refuses a Boolean', 'np.positive(np.array([True, False]))', ''),
]

# The engine's own answer where it differs from numpy on purpose. Each is
# checked: the engine must give exactly this.
DIVERGENCES = {
    # ulab has no 0-d arrays: np.array of a Python number is a one-element
    # array (shape (1,)), as every function here takes a number -- numpy's is
    # 0-d, shape (). It raised "'float' object isn't iterable" until 29 Nov 2026.
    'array of a Python float': 'A float64 1 [5.0]',
    # numpy's astype takes an array or a NUMPY scalar and refuses a Python
    # float (AttributeError). The engine has no numpy scalars -- an element
    # taken from an array is a Python number -- so it takes Python numbers,
    # as numpy takes np.float64(2.7), or np.astype(a[0], ...) would fail.
    'astype of a Python float': 'S i 2',
    # complex powers are CPython's (CComplex's cpow, femm-wide), and these three
    # are CPython's values to the bit: (-1+0j)**2 is (1+0j) there, (1-0j) in
    # numpy; (-1+0j)**0.5 is (6.123233995736766e-17+1j) there, exactly 1j in
    # numpy; 2.0 ** (2+0j) has a +0 imaginary part there, -0 in numpy
    "float ** complex": "A complex128 3 [(0.940542104683,0.339677125103) (1,0) (2,0)]",
    "complex ** int": "A complex128 3 [(0,2) (-4,0) (1,0)]",
    # (6.12303176911e-17 here until 26 Nov 2026: MinGW's x87 cos of pi/2,
    # wrong in the 5th digit -- the comment above was right, the frozen value
    # was not; openlibm's cos gives CPython's)
    "complex ** float": "A complex128 3 [(1.09868411347,0.455089860562) (1,1) (6.12323399574e-17,1)]",
    # numpy's unique(axis=): not implemented here, refused rather than ignored
    "unique axis refused": "E:NotImplementedError",
    # numpy gives float32 for an int16 input; ulab has one float type
    "angle int16": "A float64 2 [3.141592653589793 0.0]",
    # a Python int beside a Boolean array is numpy's default integer: int64
    # there, int32 here (the widest integer type)
    "bitwise_and Boolean with an int": "A int32 3 [1 0 1]",
    "power of a Boolean and an int": "A int32 2 [1 0]",
}
# Where the CPython numpy of one platform is wrong and the engine is right: on
# macOS numpy's complex arctanh is the system's catanh, and Apple's gives
# catanh(+-1 + i0) = +-inf + i pi/4, where C99 Annex G (and numpy on Windows
# and Linux) has +-inf + i0. Found on the first macOS pass, 27 Nov 2026.
PLATFORM_LIBM = {
    "darwin": {
        "np.emath.arctanh, real across the domain edge":
            "A complex128 10 [(-0.34657359028,1.57079632679) (-0.804718956217,1.57079632679) (-inf,0) "
            "(-0.549306144334,0) (-0,0) (0,0) (0.549306144334,0) (inf,0) (0.804718956217,1.57079632679) "
            "(0.34657359028,1.57079632679)]",
    },
}

EXTRA_ENGINE_ONLY = [
    # (name, code, the engine's answer) -- numpy answers these and the engine
    # refuses them, each with a reason, rather than answering wrongly
    # past ULAB_MAX_DIMS = 2
    ("indices, dense 2-D (3-D result)", "np.indices((2, 3))", "E:NotImplementedError"),
    ("mgrid over two slices (3-D result)", "np.mgrid[0:3, 0:2]", "E:NotImplementedError"),
    ("ix_ of three (3-D result)", "np.ix_([0], [1], [2])", "E:NotImplementedError"),
    ("None past two dimensions", "A[:, None]", "E:ValueError"),
    ("None on a 2-D array", "A[None]", "E:ValueError"),
    ("2-D integer index", "a1[np.array([[0, 1]], dtype=np.int16)]", "E:NotImplementedError"),
    # numpy drops the imaginary part with a ComplexWarning; the program's rule
    # is that a dtype is never changed silently
    ("complex into float refused", "b = a1.copy()\nb[[0]] = 1j\nb", "E:TypeError"),
]

# The canonical form, the same source in both interpreters. In the engine a
# Boolean array reports dtype uint8; its repr says bool.
CANON = r'''
_ENGINE_DT = {66: "uint8", 98: "int8", 72: "uint16", 104: "int16", 105: "int32", 100: "float64", 99: "complex128"}

def _dtname(a, idx):
    if hasattr(a.dtype, "name"):
        n = a.dtype.name
    else:
        n = "bool" if repr(a).endswith("dtype=bool)") else _ENGINE_DT.get(int(a.dtype), "?%d" % int(a.dtype))
    return "int32" if (idx and n == "int64") else n

def _v(x, tol):
    if isinstance(x, bool):
        return "T" if x else "F"
    if isinstance(x, int):
        return "%d" % x
    if isinstance(x, complex):
        return "(" + _v(x.real, tol) + "," + _v(x.imag, tol) + ")"
    x = float(x)
    if x != x:
        return "nan"
    return ("%.12g" % x) if tol else repr(x)

def _scalar(x):
    # numpy scalars to Python's, so both sides print alike
    if hasattr(x, "item") and not hasattr(x, "shape"):
        return x.item()
    if hasattr(x, "item") and hasattr(x, "shape") and x.shape == ():
        return x.item()
    return x

def canon(r, flags):
    tol, idx = "t" in flags, "i" in flags
    if isinstance(r, tuple):
        return "T(" + " | ".join(canon(e, flags) for e in r) + ")"
    r = _scalar(r)
    if hasattr(r, "shape"):
        shape = tuple(r.shape)
        n = 1
        for d in shape:
            n *= d
        vals = []
        if n:
            flat = r.reshape((n,))
            vals = [_v(_scalar(flat[k]), tol) for k in range(n)]
        return "A %s %s [%s]" % (_dtname(r, idx), "x".join("%d" % d for d in shape), " ".join(vals))
    kind = "b" if isinstance(r, bool) else "i" if isinstance(r, int) else "c" if isinstance(r, complex) else "f"
    return "S %s %s" % (kind, _v(r, tol))

def run_case(setup, code, flags):
    ns = {"np": np}
    exec(setup, ns)
    lines = code.split("\n")
    try:
        for ln in lines[:-1]:
            exec(ln, ns)
        return canon(eval(lines[-1], ns), flags)
    except Exception as e:
        for name in ("NotImplementedError", "IndexError", "TypeError", "ValueError"):
            if type(e).__name__ == name:
                return "E:" + name
        # numpy's UFuncTypeError is a TypeError
        if isinstance(e, TypeError):
            return "E:TypeError"
        # numpy's AxisError is a ValueError and an IndexError; ulab says ValueError
        if isinstance(e, ValueError):
            return "E:ValueError"
        if isinstance(e, IndexError):
            return "E:IndexError"
        return "E:" + type(e).__name__
'''

ENGINE = r'''
import io
import numpy as np
%(canon)s
SETUP = %(setup)r
CASES = %(cases)r
out = io.open("%(dir)s/engine.txt", "w")
for name, code, flags in CASES:
    out.write(name + "\t" + run_case(SETUP, code, flags) + "\n")
out.close()
import sys
sys.stdout.flush()          # MicroPython patch 11; raised AttributeError before it
sys.stderr.flush()
print("DONE")
'''


def main():
    import warnings
    warnings.simplefilter("ignore")
    ns = {}
    exec(CANON, {"np": np}, ns)
    g = {"np": np}
    exec(CANON, g)
    run_case = g["run_case"]

    want = {}
    for name, code, flags in CASES:
        want[name] = run_case(SETUP, code, flags)
    names = [c[0] for c in CASES]
    assert len(set(names)) == len(names), "duplicate case names"

    all_cases = CASES + [(n, c, "") for n, c, _ in EXTRA_ENGINE_ONLY]
    work = tempfile.mkdtemp(prefix="femm_npadd_")
    fails = []
    try:
        d = work.replace("\\", "/")
        with open(os.path.join(work, "s.py"), "w") as f:
            f.write(ENGINE % {"canon": CANON, "setup": SETUP, "cases": all_cases, "dir": d})
        r = subprocess.run([BIN, "--port", str(PORT), "-run", os.path.join(work, "s.py")], capture_output=True,
                           text=True, env=dict(os.environ, FEMM_NO_PREFS="1"), timeout=600)
        if "DONE" not in r.stdout:
            print("STOPPED: the engine script did not finish (exit %d)\n%s%s" % (r.returncode, r.stdout[-1500:], r.stderr[-800:]))
            sys.exit(1)
        got = {}
        with open(os.path.join(work, "engine.txt")) as f:
            for line in f:
                n, v = line.rstrip("\n").split("\t", 1)
                got[n] = v
    finally:
        shutil.rmtree(work, ignore_errors=True)

    for name, code, flags in CASES:
        g_, w_ = got.get(name), want[name]
        expect = DIVERGENCES.get(name, PLATFORM_LIBM.get(sys.platform, {}).get(name, w_))
        if g_ != expect:
            fails.append("%s: %s\n      engine: %s\n      %s: %s"
                         % (name, code.replace("\n", "; "), g_, "numpy" if name not in DIVERGENCES else "expected", expect))
    for name, code, expect in EXTRA_ENGINE_ONLY:
        if got.get(name) != expect:
            fails.append("%s: %s\n      engine: %s\n      expected: %s" % (name, code.replace("\n", "; "), got.get(name), expect))

    n = len(CASES) + len(EXTRA_ENGINE_ONLY)
    if fails:
        print("NumpyAdditions FAIL: %d of %d cases" % (len(fails), n))
        for x in fails:
            print("  " + x)
        sys.exit(1)
    print("NumpyAdditions OK: %d cases agree with numpy %s (%d refused where numpy has more than ulab can hold)"
          % (len(CASES), np.__version__, len(EXTRA_ENGINE_ONLY)))


if __name__ == "__main__":
    main()
