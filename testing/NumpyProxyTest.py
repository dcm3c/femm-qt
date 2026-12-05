# The numpy proxy's own additions -- the things femm-qt supplies that ulab does
# not.
#
#     build/bin/femm_headless -run testing/NumpyProxyTest.py
#
# `import numpy` here is ulab, a subset. libfemm/py_init_script.cpp wraps it in
# a proxy that fills in what a pasted numpy snippet expects, and this file
# covers that proxy rather than ulab itself. Everything is checked against a
# closed form or an invariant computed in this file, so it needs no CPython --
# though each was also compared against CPython numpy 2.4.4 when written, worst
# error 8.0e-12 (the cubic in `roots`, whose conditioning numpy shares).
#
# Two of these existed and were simply unreachable: matrix_rank was shipped
# under the non-numpy name `rank`, and where() rejected its one-argument form.
import math

import numpy as np

fails = []


def check(label, got, want, tol=1e-9):
    if abs(got - want) > tol:
        fails.append("%s is %r, want %r" % (label, got, want))


def same(label, got, want):
    """Exact equality, for dtypes and value lists -- check() subtracts."""
    if list(got) != list(want) if isinstance(want, list) else got != want:
        fails.append("%s is %r, want %r" % (label, got, want))


M = np.array([[1.0, 2.0], [3.0, 4.0]])
A = np.array([[1.0, 1.0], [1.0, 2.0], [1.0, 3.0]])
b3 = np.array([1.0, 2.0, 2.0])
A2 = np.array([[1.0, 2.0], [2.0, 4.0], [3.0, 6.0]])      # rank 1, deficient

# --- matrix_rank: numpy's spelling of what shipped as `rank` ----------------
check("matrix_rank(M)", np.linalg.matrix_rank(M), 2)
check("matrix_rank(A2)", np.linalg.matrix_rank(A2), 1)
# The old name has to keep working -- scripts written against this proxy may
# already use it, even though numpy has no such function.
check("rank(M) alias", np.linalg.rank(M), 2)

# --- eigvals: eig without the vectors --------------------------------------
# [[1,2],[3,4]] has eigenvalues (5 +- sqrt(33))/2 in closed form.
w = np.linalg.eigvals(M)
want = sorted([(5 + math.sqrt(33)) / 2, (5 - math.sqrt(33)) / 2])
got = sorted([complex(v).real for v in w])
if len(w) != 2:
    fails.append("eigvals returned %d values, want 2" % len(w))
else:
    for i in range(2):
        check("eigvals[%d]" % i, got[i], want[i])
    for v in w:
        if abs(complex(v).imag) > 1e-12:
            fails.append("eigvals of a real symmetric-spectrum matrix is not "
                         "real: %r" % (complex(v),))
# It must agree with eig(), which is what it is built on.
if max(abs(complex(a) - complex(b))
       for a, b in zip(np.linalg.eigvals(M), np.linalg.eig(M)[0])) > 1e-12:
    fails.append("eigvals disagrees with eig()[0]")

# --- lstsq -----------------------------------------------------------------
# Overdetermined and full rank. The normal equations give the answer exactly:
# A'A = [[3,6],[6,14]], A'b = [5,11], so x = [2/3, 1/2] and the residual sum of
# squares is 1/6.
x, res, rk, sv = np.linalg.lstsq(A, b3)
check("lstsq x[0]", complex(x[0]).real, 2.0 / 3.0)
check("lstsq x[1]", complex(x[1]).real, 0.5)
check("lstsq rank", rk, 2)
if len(res) != 1:
    fails.append("lstsq gave %d residuals, want 1 for a full-rank "
                 "overdetermined system" % len(res))
else:
    check("lstsq residual", float(res[0]), 1.0 / 6.0)
if len(sv) != 2:
    fails.append("lstsq returned %d singular values, want 2" % len(sv))

# Rank-deficient: numpy reports an EMPTY residual array rather than a number,
# because there is no unique residual to report. Getting this wrong gives a
# plausible value instead of nothing.
x2, res2, rk2, sv2 = np.linalg.lstsq(A2, b3)
check("lstsq rank-deficient rank", rk2, 1)
if len(res2) != 0:
    fails.append("lstsq on a rank-deficient system returned %d residuals, "
                 "want 0" % len(res2))

# rcond is implemented since 26 Nov 2026 (gelsd, as numpy): a small one leaves
# a well-conditioned answer alone, a large one cuts the smaller singular value.
x3 = np.linalg.lstsq(A, b3, rcond=1e-10)[0]
check("lstsq rcond=1e-10 x[0]", complex(x3[0]).real, 2.0 / 3.0)
check("lstsq rcond=1e-10 x[1]", complex(x3[1]).real, 0.5)
check("lstsq rcond=0.5 rank", np.linalg.lstsq(A, b3, rcond=0.5)[2], 1)

# --- roots -----------------------------------------------------------------
# Checked by substitution rather than against a table: every returned root must
# actually be a root. That catches a wrong companion matrix, which a
# hand-written expected list for one polynomial would not.
def polyval(p, z):
    s = 0j
    for c in p:
        s = s * z + c
    return s


for p, n in (([1.0, -3.0, 2.0], 2),
             ([1.0, 0.0, 1.0], 2),               # +-i, so complex is required
             ([1.0, -6.0, 11.0, -6.0], 3),
             ([2.0, -4.0], 1),
             ([1.0, 2.0, 3.0, 4.0, 5.0], 4),
             ([1.0, -3.0, 2.0, 0.0], 3),         # trailing zero -> root at 0
             ([0.0, 1.0, -3.0, 2.0], 2)):        # leading zero is dropped
    r = np.roots(p)
    if len(r) != n:
        fails.append("roots(%r) gave %d roots, want %d" % (p, len(r), n))
        continue
    scale = max(abs(c) for c in p)
    for z in r:
        if abs(polyval(p, complex(z))) > 1e-8 * scale:
            fails.append("roots(%r): %r is not a root (p(z) = %.2e)"
                         % (p, complex(z), abs(polyval(p, complex(z)))))

if len(np.roots([5.0])) != 0:
    fails.append("roots of a constant should be empty")
if len(np.roots([0.0])) != 0:
    fails.append("roots of the zero polynomial should be empty")
if len(np.roots(np.array([1.0, -3.0, 2.0]))) != 2:
    fails.append("roots does not accept an ndarray")

# --- where -----------------------------------------------------------------
a = np.array([3.0, 1.0, 2.0, 5.0])
idx = np.where(a > 2)
if not isinstance(idx, tuple) or len(idx) != 1:
    fails.append("where(cond) must return a tuple of one index array, got %r"
                 % (idx,))
elif [int(v) for v in idx[0]] != [0, 3]:
    fails.append("where(a > 2) gave %r, want [0, 3]"
                 % ([int(v) for v in idx[0]],))
sel = np.where(a > 2, a, 0.0)
if [float(v) for v in sel] != [3.0, 0.0, 0.0, 5.0]:
    fails.append("where(cond, x, y) gave %r" % ([float(v) for v in sel],))
try:
    np.where(a > 2, a)
    fails.append("where() accepted two arguments; numpy takes 1 or 3")
except (ValueError, TypeError):
    pass

# --- np.array's dtype argument -----------------------------------------------
#
# The proxy wraps np.array to handle complex lists, which ulab rejects. That
# fallback used to run on ANY TypeError/ValueError, not just the complex one --
# so np.array(floats, dtype=np.int32) came back COMPLEX, silently, at 16 bytes
# per element. ulab refuses to truncate a float into an integer dtype; the
# fallback swallowed that and produced the wrong type. It also dropped the
# dtype= argument entirely, since the fallback never forwarded *args/**kw.
#
# numpy truncates float -> int, so the proxy now does too.

I32 = int(np.int32)
CPX = int(np.complex)

check("array(floats, dtype=int32) is int32",
      int(np.array([1.0, 2.9, -1.7], dtype=np.int32).dtype), I32)
same("array(floats, dtype=int32) truncates",
     list(np.array([1.0, 2.9, -1.7], dtype=np.int32)), [1, 2, -1])
check("2-D float list, dtype=int32",
      int(np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.int32).dtype), I32)
check("float ndarray -> int32",
      int(np.array(np.array([1.0, 2.9]), dtype=np.int32).dtype), I32)
check("dtype passed positionally",
      int(np.array([1.0, 2.0], np.int32).dtype), I32)
check("narrower integer dtypes too",
      int(np.array([1.0, 2.0], dtype=np.int16).dtype),
      int(np.array([1], dtype=np.int16).dtype))

# the complex cases the fallback exists for, which must still work
check("complex list is complex", int(np.array([1 + 2j, 3]).dtype), CPX)
same("complex list values", list(np.array([1 + 2j, 3])), [1 + 2j, 3 + 0j])
check("nested complex list", int(np.array([[1 + 2j], [3 + 0j]]).dtype), CPX)
check("complex ndarray dense copy",
      int(np.array(np.array([1 + 2j, 3 - 1j])).dtype), CPX)

# and the ordinary paths are untouched
# a list of Python ints is an integer array, as numpy's (int32 here: ulab has
# no int64); it was float64 until 28 Nov 2026 and so could not index
check("int list is int32", int(np.array([1, 2, 3]).dtype), I32)
check("nested int list is int32", int(np.array([[1, 2], [3, 4]]).dtype), I32)
check("bools among ints is int32", int(np.array([True, 2]).dtype), I32)
check("an int past int32 is float", int(np.array([2 ** 40, 1]).dtype), int(np.float))
check("asarray of an int list is int32", int(np.asarray([1, 2]).dtype), I32)
check("integer arange is int32", int(np.arange(4).dtype), I32)
same("an int list indexes", list(np.array([10.0, 20.0, 30.0])[np.array([2, 0])]), [30.0, 10.0])
check("int list, dtype=int32", int(np.array([1, 2, 3], dtype=np.int32).dtype), I32)
check("float list", int(np.array([1.0, 2.0]).dtype), int(np.float))

# A failure that is NOT about complex input must propagate rather than be
# masked by the complex fallback.
try:
    np.array([1.0], dtype="not a dtype")
    fails.append("array() accepted a nonsense dtype")
except (TypeError, ValueError):
    pass

# KNOWN DIVERGENCE, deliberately not guarded: ulab silently drops the imaginary
# part for np.array(complex, dtype=<int>) where numpy raises. ulab does not
# raise, so the proxy's fallback never sees it, and detecting it would cost a
# full pass over the input on every integer-dtype construction -- the hot path
# for the bulk mesh getters -- to defend a call with no sensible meaning.
same("complex -> int dtype takes the real part (ulab, not numpy)",
     list(np.array([1 + 2j, 3 - 4j], dtype=np.int32)), [1, 3])


# --- real input must give a real result (2026-09-01) -------------------------
#
# The proxy exists to add complex support to dot and linalg, and it used to buy
# that by coercing EVERY input to complex.  So np.dot on two float arrays came
# back complex, where numpy -- and ulab's own dot, which this proxy shadows --
# returns a float.  It was also less accurate: real work routed through the
# complex kernel lost the exactness of the real one.
#
# Two behaviours are pinned here, and they pull in opposite directions, which
# is why both are needed: real in / real out, AND complex still working.
F64 = int(np.float)
CPX = int(np.complex)
_v = np.array([1.0, 2.0])

same("dot(real, real) dtype", int(np.dot(M, M).dtype), F64)
same("dot(vec, vec) is a real scalar", isinstance(np.dot(_v, _v), complex), False)
same("linalg.inv(real) dtype", int(np.linalg.inv(M).dtype), F64)
same("linalg.solve(real) dtype", int(np.linalg.solve(M, _v).dtype), F64)
same("linalg.pinv(real) dtype", int(np.linalg.pinv(M).dtype), F64)
same("linalg.qr(real) dtype", int(np.linalg.qr(M)[0].dtype), F64)
same("linalg.svd(real) dtype", int(np.linalg.svd(M)[1].dtype), F64)
same("linalg.det(real) is not complex", isinstance(np.linalg.det(M), complex), False)
# Accuracy, not just dtype. Since 26 Nov 2026 a real matrix goes to the LAPACK
# d routines numpy calls (getrf, gesv), from numpy's lapack_lite. That is not
# a promise of numpy's last bit: a numpy wheel links OpenBLAS's LAPACK, whose
# blocked kernels round differently (inv(M)[0][0] is -1.9999999999999996
# there, -1.9999999999999998 here). So each is pinned to within 4 ulp.
# (Until then ulab's own real kernels gave -2 exactly.)
check("det(M)", np.linalg.det(M), -2.0, 4 * 2.2e-16 * 2)
check("inv(M)[0][0]", np.linalg.inv(M)[0][0], -2.0, 4 * 2.2e-16 * 2)

_C = np.array([[1 + 1j, 2.0], [3.0, 4.0]])
same("dot(complex) stays complex", int(np.dot(_C, _C).dtype), CPX)
same("inv(complex) stays complex", int(np.linalg.inv(_C).dtype), CPX)
same("solve(complex) stays complex",
     int(np.linalg.solve(_C, np.array([1 + 0j, 2 + 0j])).dtype), CPX)
same("det(complex) stays complex", isinstance(np.linalg.det(_C), complex), True)

# eig is deliberately NOT in the real-in-real-out set: a real matrix can have
# genuinely complex eigenvalues, so collapsing it would be wrong rather than
# tidy.  (It also cannot delegate to ulab, whose eig refuses a non-symmetric
# matrix outright.)
same("eig(real, non-symmetric) is complex", int(np.linalg.eig(M)[0].dtype), CPX)
# In numpy's ORDER as well as its values: since 26 Nov 2026 eig is LAPACK's
# zgeev, the routine numpy calls, and numpy gives [-0.372..., 5.372...]. (The
# eigensolver before it returned 5.372 first, which this line used to pin.)
check("eig value [0]", np.linalg.eig(M)[0][0].real, -0.3722813232690143)
check("eig value [1]", np.linalg.eig(M)[0][1].real, 5.372281323269014)

# --- the @ operator (2026-09-01) ---------------------------------------------
#
# MicroPython's compiler always emitted MP_BINARY_OP_MAT_MULTIPLY for `@` and
# delivered it to the ndarray type; upstream ulab just had no case for it, so
# it fell through as "unsupported types for __matmul__".  Now routed to the
# same code np.dot uses -- which is exact rather than approximate here, because
# numpy distinguishes matmul from dot only above 2 dimensions and ULAB_MAX_DIMS
# is 2.
#
# The pairing with np.dot is the thing to protect.  A complex `@` that raised
# while np.dot worked would be worse than no `@` at all, and the complex path
# reaches femm-qt's kernel through a hook, since ulab cannot call it directly.
_P = np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
_Q = np.array([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]])
_w = np.array([1.0, 2.0, 3.0])

same("M @ N agrees with dot, row 0", list((_P @ _Q)[0]), list(np.dot(_P, _Q)[0]))
same("M @ N agrees with dot, row 1", list((_P @ _Q)[1]), list(np.dot(_P, _Q)[1]))
# SHAPE first, then values. list() of a 2-D result yields ROWS, and comparing
# that against a list of floats does not report a difference here -- so a
# values-only check passes even when the result has the wrong rank, which a
# mutation test caught.
same("matrix @ vector shape", (_P @ _w).shape, (2,))
same("matrix @ vector", list(_P @ _w), [14.0, 32.0])
check("vector @ vector is a scalar", _w @ _w, 14.0)
same("@ keeps a real result real", int((_P @ _Q).dtype), F64)

# A vector on the LEFT is the case that reads differently from the one above,
# and numpy treats them differently: P @ u contracts the matrix's COLUMNS,
# u @ P its ROWS, so the two give different answers for the same operands.
_R = np.array([[1.0, 2.0], [3.0, 4.0]])
_u = np.array([1.0, 2.0])
same("matrix @ vector shape (columns)", (_R @ _u).shape, (2,))
same("matrix @ vector (columns)", list(_R @ _u), [5.0, 11.0])
same("vector @ matrix shape (rows)", (_u @ _R).shape, (2,))
same("vector @ matrix (rows)", list(_u @ _R), [7.0, 10.0])

# @ must be MATRIX multiplication, not an elementwise product and not a
# symmetric one.  Both of those would still return an array of the right shape
# for square operands, so shape agreement proves nothing on its own.
_S = np.array([[5.0, 6.0], [7.0, 8.0]])
same("@ is not commutative",
     [list(r) for r in _R @ _S] == [list(r) for r in _S @ _R], False)
same("@ is not elementwise",
     [list(r) for r in _R @ _S] == [list(r) for r in _R * _S], False)
same("R @ S", [list(r) for r in _R @ _S], [[19.0, 22.0], [43.0, 50.0]])
same("S @ R", [list(r) for r in _S @ _R], [[23.0, 34.0], [31.0, 46.0]])

_D = np.array([[1 + 1j, 2.0], [3.0, 4.0]])
same("complex @ complex agrees with dot, row 0",
     list((_D @ _D)[0]), list(np.dot(_D, _D)[0]))
same("complex @ complex is complex", int((_D @ _D).dtype), CPX)
same("complex @ real is complex", int((_D @ M).dtype), CPX)
same("real @ complex is complex", int((M @ _D).dtype), CPX)

# The operand on either side may be a plain list -- the reverse form.
same("list @ ndarray", list(([[1.0, 0.0], [0.0, 1.0]] @ M)[0]), list(M[0]))
same("ndarray @ list", list((M @ [[1.0, 0.0], [0.0, 1.0]])[0]), list(M[0]))

# Shape errors must still be errors, not silence.  This is also what pins the
# handler's POSITION: ndarray_can_broadcast() runs later in ndarray_binary_op,
# and matmul shapes are deliberately not broadcastable, so a handler placed
# after it would reject (2,3) @ (3,2) as un-broadcastable instead of
# multiplying it.
try:
    np.array([[1.0, 2.0, 3.0]]) @ M
    fails.append("@ with mismatched shapes did not raise")
except (ValueError, TypeError):
    pass

# --- conj: numpy's short name for conjugate --------------------------------
same("conj(complex array)", [complex(v) for v in np.conj(np.array([1 + 2j, 3j, 4]))], [1 - 2j, -3j, 4 + 0j])
same("conj(list)", [complex(v) for v in np.conj([1j, 2])], [-1j, 2 + 0j])
same("conj(scalar)", np.conj(1 + 2j), 1 - 2j)
same("conj(real array) stays real", [v for v in np.conj(np.array([1.0, 2.0]))], [1.0, 2.0])
z2 = np.conj(np.array([[1j, 2], [3, 4j]]))
same("conj(2-D)", [complex(z2[0, 0]), complex(z2[1, 1])], [-1j, -4j])

# --- fftshift / ifftshift ----------------------------------------------------
# Values are numpy 2.4.4's. An even length shifts by half; an odd length
# puts the zero-frequency term in the exact middle, and the two functions
# then differ.
same("fftshift even", [v for v in np.fft.fftshift(np.array([0.0, 1, 2, 3]))], [2.0, 3.0, 0.0, 1.0])
same("fftshift odd", [v for v in np.fft.fftshift(np.array([0.0, 1, 2, 3, 4]))], [3.0, 4.0, 0.0, 1.0, 2.0])
same("ifftshift odd", [v for v in np.fft.ifftshift(np.array([0.0, 1, 2, 3, 4]))], [2.0, 3.0, 4.0, 0.0, 1.0])
same("fftshift of a list", [v for v in np.fft.fftshift([0.0, 1, 2, 3])], [2.0, 3.0, 0.0, 1.0])
same("fftshift complex", [complex(v) for v in np.fft.fftshift(np.array([1j, 2, 3]))], [3 + 0j, 1j, 2 + 0j])
for n in (1, 2, 5, 8, 9):
    x = np.array([float(k) for k in range(n)])
    same("ifftshift(fftshift) length %d" % n, [v for v in np.fft.ifftshift(np.fft.fftshift(x))], [float(k) for k in range(n)])
G = np.array([[1.0, 2, 3], [4, 5, 6], [7, 8, 9]])
s = np.fft.fftshift(G)                       # every axis when none is named
same("fftshift 2-D", [[s[r, c] for c in range(3)] for r in range(3)], [[9.0, 7.0, 8.0], [3.0, 1.0, 2.0], [6.0, 4.0, 5.0]])
s = np.fft.fftshift(G, axes=1)
same("fftshift axes=1", [s[0, c] for c in range(3)], [3.0, 1.0, 2.0])
s = np.fft.fftshift(G, axes=(0,))
same("fftshift axes=(0,)", [s[r, 0] for r in range(3)], [7.0, 1.0, 4.0])
s = np.fft.fftshift(G, axes=-1)
same("fftshift axes=-1", [s[0, c] for c in range(3)], [3.0, 1.0, 2.0])
try:
    np.fft.fftshift(G, axes=2)
    fails.append("fftshift with an axis out of range did not raise")
except ValueError:
    pass
# with the fft itself: the spectrum of a pure tone, shifted, peaks at +k
N = 16
tone = np.array([math.cos(2 * math.pi * 3 * k / N) + 1j * math.sin(2 * math.pi * 3 * k / N) for k in range(N)])
spec = np.fft.fftshift(abs(np.fft.fft(tone)))
same("fftshift(fft(tone)) peak", max(range(N), key=lambda k: spec[k]), N // 2 + 3)

# --- dtype= as numpy takes it: Python's types and numpy's names ------------
# ulab's dtypes are integer codes and it refused dtype=complex outright.
CPLX, REAL, I32 = int(np.complex), int(np.float), int(np.int32)
# (ulab reports a boolean array's dtype as its unsigned-byte code, whichever
# way it was made, so the reference is what its own np.bool gives)
BOOL = int(np.zeros(1, dtype=np.bool).dtype)
for ty, code in ((complex, CPLX), (float, REAL), (int, I32), (bool, BOOL),
                 ("complex", CPLX), ("complex128", CPLX), ("float64", REAL), ("int32", I32),
                 (np.complex128, CPLX), (np.float64, REAL), (np.complex, CPLX)):
    for label, f in (("zeros", lambda: np.zeros(3, dtype=ty)), ("ones", lambda: np.ones(3, dtype=ty)),
                     ("full", lambda: np.full(3, 1, dtype=ty)), ("array", lambda: np.array([1, 0, 2], dtype=ty)),
                     ("asarray", lambda: np.asarray([1, 0, 2], dtype=ty)), ("eye", lambda: np.eye(3, dtype=ty)),
                     # (two values: numpy 2 refuses a longer Boolean arange)
                     ("arange", lambda: np.arange(2, dtype=ty))):
        try:
            same("%s(dtype=%r).dtype" % (label, ty), int(f().dtype), code)
        except Exception as e:
            fails.append("%s(dtype=%r) raised %r" % (label, ty, e))
# numpy lets these give the dtype positionally
same("zeros(3, complex)", int(np.zeros(3, complex).dtype), CPLX)
same("ones((2, 2), float)", int(np.ones((2, 2), float).dtype), REAL)
same("full(2, 7, complex)", [complex(v) for v in np.full(2, 7, complex)], [7 + 0j, 7 + 0j])
same("array([1, 2], complex)", [complex(v) for v in np.array([1, 2], complex)], [1 + 0j, 2 + 0j])
same("zeros((2, 3), dtype=complex).shape", np.zeros((2, 3), dtype=complex).shape, (2, 3))
# Values, not just the dtype: ulab's own eye/arange/linspace/logspace wrote a
# complex result two reals to an element (arange(4) came back [0+1j, 2+3j, 0,
# 0]); they are now built real and converted. Values are numpy 2.4.4's.
same("eye(3, complex) diagonal", [complex(np.eye(3, dtype=complex)[k, k]) for k in range(3)], [1 + 0j] * 3)
same("eye(3, complex) off-diagonal", complex(np.eye(3, dtype=complex)[0, 1]), 0j)
same("arange(4, complex)", [complex(v) for v in np.arange(4, dtype=complex)], [0j, 1 + 0j, 2 + 0j, 3 + 0j])
same("arange(1, 7, 2, complex)", [complex(v) for v in np.arange(1, 7, 2, dtype=complex)], [1 + 0j, 3 + 0j, 5 + 0j])
same("linspace(0, 1, 5, complex)", [complex(v) for v in np.linspace(0, 1, 5, dtype=complex)],
     [0j, 0.25 + 0j, 0.5 + 0j, 0.75 + 0j, 1 + 0j])
same("logspace(0, 2, 3, complex)", [complex(v) for v in np.logspace(0, 2, 3, dtype=complex)], [1 + 0j, 10 + 0j, 100 + 0j])
same("int truncates", [v for v in np.array([1.7, -1.7], dtype=int)], [1, -1])
z = np.zeros(4, dtype=complex)
z[1] = 2 - 3j
same("a complex zeros() holds a complex value", complex(z[1]), 2 - 3j)
# refused, with a reason, rather than given another width or type
for bad in ("int64", "float32", "nonsense", [1], 3.5):
    try:
        np.zeros(2, dtype=bad)
        fails.append("zeros(dtype=%r) did not raise" % (bad,))
    except TypeError:
        pass
try:
    np.array([1j, 2], dtype=float)
    fails.append("array(complex values, dtype=float) did not raise")
except TypeError:
    pass

# --- a list of complex values into an array: ulab builds it ---------------
# ulab cannot infer complex from the values, and the proxy used to split the
# list into real and imaginary parts in Python: 15.7 ms for 1335 values.
# Told the result is complex, ulab does it in 0.07 ms.
import time
L = [complex(k, -k) for k in range(1335)]
a = np.array(L)
same("list of complex: dtype", int(a.dtype), CPLX)
same("list of complex: values", [complex(a[k]) for k in (0, 1, 700, 1334)], [L[0], L[1], L[700], L[1334]])
same("mixed list", [complex(v) for v in np.array([1, 2.5, 3j])], [1 + 0j, 2.5 + 0j, 3j])
same("tuple of complex", [complex(v) for v in np.array((1j, 2 - 1j))], [1j, 2 - 1j])
m2 = np.array([[1j, 2], [3, 4 - 1j]])
same("2-D list of complex", (m2.shape, complex(m2[0, 0]), complex(m2[1, 1])), ((2, 2), 1j, 4 - 1j))
t0 = time.ticks_ms()
for _ in range(20):
    np.array(L)
ms = time.ticks_diff(time.ticks_ms(), t0) / 20
# (a generous bound: the split it replaced took 15.7 ms here, ulab 0.07)
if ms > 5:
    fails.append("np.array of 1335 complex values took %.2f ms; ulab's own path takes well under 1" % ms)


if fails:
    for m in fails:
        print("   " + m)
    print("numpy proxy: %d FAILED" % len(fails))
else:
    print("numpy proxy check: matrix_rank (and the rank alias), eigvals, lstsq "
          "with numpy's empty-residual rule, roots verified by substitution, "
          "where in both its 1- and 3-argument forms, array()'s dtype argument "
          "(float->int truncates; complex still round-trips), real input giving "
          "real output from dot/inv/solve/pinv/qr/svd/det while complex still "
          "works and eig stays complex, and the @ operator agreeing with dot on "
          "real, complex and mixed operands while being a genuine matrix "
          "product -- shapes contract, a vector on the left differs from one on "
          "the right, and it is neither commutative nor elementwise; conj; and "
          "fftshift/ifftshift on one and two dimensions with numpy's axes; "
          "dtype=complex/float/int/bool and numpy's names, positional where numpy "
          "allows, with correct values from eye/arange/linspace/logspace")
