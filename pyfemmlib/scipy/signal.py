# SPDX-License-Identifier: BSD-3-Clause AND MIT
# Adapted from SciPy 1.18.1 (scipy/signal/_signaltools.py, _filter_design.py,
# windows/_windows.py, _spectral_py.py, _peak_finding.py, _savitzky_golay.py), Copyright (c)
# 2001-2002 Enthought, Inc. 2003, SciPy Developers; see LICENSE.txt in this
# directory. femm-qt's changes: Copyright (C) 2026 David Meeker and
# contributors, MIT.

import numpy as np
from scipy._lib import is_array, asfloat, rows

from ulab import scipy as _u


def _sos(sos):
    sos = asfloat(sos)
    if len(sos.shape) == 1 and sos.shape[0] == 6:
        sos = sos.reshape((1, 6))
    if len(sos.shape) != 2 or sos.shape[1] != 6:
        raise ValueError('sos array must be 2D with shape (n_sections, 6)')
    if np.any(sos[:, 3] != 1.0):
        sos = sos.copy()
        for s in range(sos.shape[0]):
            a0 = sos[s, 3]
            if a0 == 0:
                raise ValueError('sos[:, 3] should be all ones')
            sos[s] = sos[s] / a0
    return sos


def sosfilt(sos, x, axis=-1, zi=None):
    sos = _sos(sos)
    x = asfloat(x)
    if x.dtype == np.complex or sos.dtype == np.complex:
        raise NotImplementedError('sosfilt: complex input is not supported')
    n_sections = sos.shape[0]
    xr, back = rows(x, axis)
    nrows = xr.shape[0]
    nd = len(x.shape)
    if zi is not None:
        if nd != 1:
            raise NotImplementedError('sosfilt: zi= with a 2-D x needs a 3-D zi, which is not '
                                      'supported; filter each row on its own')
        zi = asfloat(zi)
        want = (n_sections, 2)
        if tuple(zi.shape) != want:
            raise ValueError('Invalid zi shape. With axis=%r, an input with shape %r, and an sos '
                             'array with %d sections, zi must have shape %r, got %r.'
                             % (axis, tuple(x.shape), n_sections, want, tuple(zi.shape)))
    ys = []
    zf = None
    for r in range(nrows):
        xi = xr[r].copy()
        if zi is None:
            ys.append(_u.signal.sosfilt(sos, xi))
        else:
            y, zf = _u.signal.sosfilt(sos, xi, zi=zi.copy())
            ys.append(y)
    if nd == 1:
        return (ys[0], zf) if zi is not None else ys[0]
    Y = np.array([y.tolist() for y in ys])
    ax = axis + nd if axis < 0 else axis
    return Y.transpose() if ax == 0 else Y


# ======================================================== filter design
# scipy/signal/_filter_design.py, in Python complex arithmetic.

import cmath
import math

_EPS = 2.220446049250313e-16


def _clist(a):
    if is_array(a):
        a = a.flatten().tolist() if len(a.shape) > 1 else (a.tolist() if len(a.shape) else [a.item()])
    elif not isinstance(a, (list, tuple)):
        a = [a]
    return [complex(v) for v in a]


def _rlist(a):
    if is_array(a):
        a = a.flatten().tolist() if len(a.shape) > 1 else (a.tolist() if len(a.shape) else [a.item()])
    elif not isinstance(a, (list, tuple)):
        a = [a]
    return [float(v) for v in a]


def _poly(roots):
    # numpy.poly: the monic polynomial with these roots; real when the
    # complex roots come in conjugate pairs
    a = [1 + 0j]
    for r in roots:
        b = a + [0j]
        for i in range(1, len(b)):
            b[i] = b[i] - r * a[i - 1]
        a = b
    pos = sorted([r for r in roots if r.imag > 0], key=lambda z: (z.real, z.imag))
    neg = sorted([r.conjugate() for r in roots if r.imag < 0], key=lambda z: (z.real, z.imag))
    if len(pos) == len(neg) and all([p == q for p, q in zip(pos, neg)]):
        return [v.real for v in a], False
    return a, True


def _prod(vals):
    p = 1 + 0j
    for v in vals:
        p *= v
    return p


def _arr(vals, cplx=None):
    if cplx is None:
        cplx = any([isinstance(v, complex) and v.imag != 0 for v in vals])
    if cplx:
        return np.array([complex(v) for v in vals], dtype=np.complex)
    return np.array([float(v.real) if isinstance(v, complex) else float(v) for v in vals])


def _relative_degree(z, p):
    degree = len(p) - len(z)
    if degree < 0:
        raise ValueError('Improper transfer function. Must have at least as many poles as zeros.')
    return degree


def buttap(N):
    if abs(int(N)) != N:
        raise ValueError('Filter order must be a nonnegative integer')
    N = int(N)
    p = [-cmath.exp(1j * math.pi * m / (2 * N)) for m in range(-N + 1, N, 2)]
    return [], p, 1.0


def cheb1ap(N, rp):
    if abs(int(N)) != N:
        raise ValueError('Filter order must be a nonnegative integer')
    N = int(N)
    if N == 0:
        return [], [], 10 ** (-rp / 20)
    eps = math.sqrt(10 ** (0.1 * rp) - 1.0)
    mu = 1.0 / N * math.asinh(1 / eps)
    p = [-cmath.sinh(mu + 1j * (math.pi * m / (2 * N))) for m in range(-N + 1, N, 2)]
    k = _prod([-v for v in p]).real
    if N % 2 == 0:
        k = k / math.sqrt(1 + eps * eps)
    return [], p, k


def cheb2ap(N, rs):
    if abs(int(N)) != N:
        raise ValueError('Filter order must be a nonnegative integer')
    N = int(N)
    if N == 0:
        return [], [], 1.0
    de = 1.0 / math.sqrt(10 ** (0.1 * rs) - 1)
    mu = math.asinh(1.0 / de) / N
    if N % 2:
        m = list(range(-N + 1, 0, 2)) + list(range(2, N, 2))
    else:
        m = list(range(-N + 1, N, 2))
    z = [1j / math.sin(v * math.pi / (2 * N)) for v in m]
    p = [-1 / cmath.sinh(mu + 1j * (math.pi * v / (2 * N))) for v in range(-N + 1, N, 2)]
    k = (_prod([-v for v in p]) / _prod([-v for v in z])).real
    return z, p, k


def _bessel_poly_roots(N):
    # the zeros of the ordinary Bessel polynomial y_N(x), by companion
    # eigenvalues polished with Newton
    c = [math.factorial(N + k) / (2 ** k * math.factorial(k) * math.factorial(N - k))
         for k in range(N + 1)]
    hi = c[::-1]                          # highest power first
    r = np.roots(np.array(hi))
    out = []
    for z in r.tolist():
        z = complex(z)
        for _ in range(8):
            pv = 0j
            dv = 0j
            for cf in hi:
                dv = dv * z + pv
                pv = pv * z + cf
            if dv == 0:
                break
            step = pv / dv
            z -= step
            if abs(step) <= 1e-17 * abs(z):
                break
        out.append(z)
    return out


def besselap(N, norm='phase'):
    if abs(int(N)) != N:
        raise ValueError('Filter order must be a nonnegative integer')
    N = int(N)
    if N == 0:
        return [], [], 1.0
    p = [1 / z for z in _bessel_poly_roots(N)]
    a_last = math.factorial(2 * N) // math.factorial(N) // 2 ** N
    if norm in ('delay', 'mag'):
        k = float(a_last)
        if norm == 'mag':
            def mag(w):
                return abs(k / _prod([1j * w - q for q in p])) - 1 / math.sqrt(2)
            from scipy.optimize import brentq
            hi = 1.0
            while mag(hi) > 0:
                hi *= 2
            nf = brentq(mag, 1e-12, hi, xtol=1e-15)
            p = [q / nf for q in p]
            k = nf ** -N * a_last
    elif norm == 'phase':
        f = 10 ** (-math.log10(a_last) / N)
        p = [q * f for q in p]
        k = 1.0
    else:
        raise ValueError('normalization not understood')
    # conjugate pairs, as scipy's root ordering gives them
    p = sorted(p, key=lambda z: (z.real, -abs(z.imag), z.imag))
    return [], p, k


def lp2lp_zpk(z, p, k, wo=1.0):
    z, p = _clist(z), _clist(p)
    wo = float(wo)
    degree = _relative_degree(z, p)
    return [wo * v for v in z], [wo * v for v in p], k * wo ** degree


def lp2hp_zpk(z, p, k, wo=1.0):
    z, p = _clist(z), _clist(p)
    wo = float(wo)
    degree = _relative_degree(z, p)
    z_hp = [wo / v for v in z] + [0j] * degree
    k_hp = k * (_prod([-v for v in z]) / _prod([-v for v in p])).real
    return z_hp, [wo / v for v in p], k_hp


def lp2bp_zpk(z, p, k, wo=1.0, bw=1.0):
    z, p = _clist(z), _clist(p)
    wo, bw = float(wo), float(bw)
    degree = _relative_degree(z, p)
    zl = [v * bw / 2 for v in z]
    pl = [v * bw / 2 for v in p]
    z_bp = [v + cmath.sqrt(v * v - wo ** 2) for v in zl] + [v - cmath.sqrt(v * v - wo ** 2) for v in zl]
    p_bp = [v + cmath.sqrt(v * v - wo ** 2) for v in pl] + [v - cmath.sqrt(v * v - wo ** 2) for v in pl]
    return z_bp + [0j] * degree, p_bp, k * bw ** degree


def lp2bs_zpk(z, p, k, wo=1.0, bw=1.0):
    z, p = _clist(z), _clist(p)
    wo, bw = float(wo), float(bw)
    degree = _relative_degree(z, p)
    zh = [bw / 2 / v for v in z]
    ph = [bw / 2 / v for v in p]
    z_bs = [v + cmath.sqrt(v * v - wo ** 2) for v in zh] + [v - cmath.sqrt(v * v - wo ** 2) for v in zh]
    p_bs = [v + cmath.sqrt(v * v - wo ** 2) for v in ph] + [v - cmath.sqrt(v * v - wo ** 2) for v in ph]
    z_bs += [1j * wo] * degree + [-1j * wo] * degree
    k_bs = k * (_prod([-v for v in z]) / _prod([-v for v in p])).real
    return z_bs, p_bs, k_bs


def bilinear_zpk(z, p, k, fs):
    z, p = _clist(z), _clist(p)
    degree = _relative_degree(z, p)
    fs2 = 2.0 * fs
    z_z = [(fs2 + v) / (fs2 - v) for v in z] + [-1 + 0j] * degree
    p_z = [(fs2 + v) / (fs2 - v) for v in p]
    k_z = k * (_prod([fs2 - v for v in z]) / _prod([fs2 - v for v in p])).real
    return z_z, p_z, k_z


def zpk2tf(z, p, k):
    b, bc = _poly(_clist(z))
    b = [k * v for v in b]
    a, ac = _poly(_clist(p))
    return _arr(b, bc), _arr(a, ac)


def tf2zpk(b, a):
    b, a = normalize(b, a)
    bl, al = _rlist(b), _rlist(a)
    k = bl[0]
    bl = [v / bl[0] for v in bl]
    z = _real_poly_roots(bl)
    p = _real_poly_roots(al)
    return z, p, k


def _real_poly_roots(c):
    # numpy.roots of a real polynomial gives exact conjugate pairs (LAPACK's
    # real dgeev); the built-in roots are complex eigenvalues, so the pairs are
    # made exact here: each root with positive imaginary part is averaged with
    # its nearest partner below the axis
    if len(c) <= 1:
        return np.zeros(0)
    r = [complex(v) for v in np.roots(np.array(c)).tolist()]
    tol = 100 * _EPS
    real = [v.real for v in r if abs(v.imag) <= tol * max(abs(v), 1.0)]
    up = [v for v in r if v.imag > tol * max(abs(v), 1.0)]
    down = [v for v in r if v.imag < -tol * max(abs(v), 1.0)]
    out = [complex(v) for v in real]
    for a in up:
        if not down:
            out.append(a)
            continue
        j = min(range(len(down)), key=lambda i: abs(down[i] - a.conjugate()))
        b = down.pop(j)
        m = (a + b.conjugate()) / 2
        out += [m, m.conjugate()]
    out += down
    if all([v.imag == 0 for v in out]):
        return np.array([v.real for v in out])
    return np.array(out, dtype=np.complex)


def normalize(b, a):
    bl, al = _rlist(b), _rlist(a)
    while len(al) > 1 and al[0] == 0:
        al = al[1:]
    if not al or al[0] == 0:
        raise ValueError('Denominator must have at least on nonzero element.')
    while len(bl) > 1 and bl[0] == 0:
        bl = bl[1:]
    a0 = al[0]
    return np.array([v / a0 for v in bl]), np.array([v / a0 for v in al])


def _isreal(v):
    return v.imag == 0


def _cplxreal(z, tol=None):
    z = _clist(z)
    if not z:
        return [], []
    if tol is None:
        tol = 100 * _EPS
    z = sorted(z, key=lambda v: (v.real, abs(v.imag)))
    real_idx = [abs(v.imag) <= tol * abs(v) for v in z]
    zr = [v.real for v, r in zip(z, real_idx) if r]
    if len(zr) == len(z):
        return [], zr
    z = [v for v, r in zip(z, real_idx) if not r]
    zp = [v for v in z if v.imag > 0]
    zn = [v for v in z if v.imag < 0]
    if len(zp) != len(zn):
        raise ValueError('Array contains complex value with no matching conjugate.')
    # runs of equal real part, sorted by |imag|
    i = 0
    while i < len(zp):
        j = i
        while j + 1 < len(zp) and zp[j + 1].real - zp[j].real <= tol * abs(zp[j]):
            j += 1
        if j > i:
            zp[i:j + 1] = sorted(zp[i:j + 1], key=lambda v: abs(v.imag))
            zn[i:j + 1] = sorted(zn[i:j + 1], key=lambda v: abs(v.imag))
        i = j + 1
    for a, b in zip(zp, zn):
        if abs(a - b.conjugate()) > tol * abs(b):
            raise ValueError('Array contains complex value with no matching conjugate.')
    zc = [(a + b.conjugate()) / 2 for a, b in zip(zp, zn)]
    return zc, zr


def _single_zpksos(z, p, k):
    sos = [0.0] * 6
    b, a = zpk2tf(z, p, k)
    b, a = _rlist(b), _rlist(a)
    sos[3 - len(b):3] = b
    sos[6 - len(a):6] = a
    return sos


def _nearest_idx(fro, to, which):
    order = sorted(range(len(fro)), key=lambda i: abs(fro[i] - to))
    if which == 'any':
        return order[0]
    for i in order:
        if _isreal(fro[i]) == (which == 'real'):
            return i
    raise ValueError('no match')


def zpk2sos(z, p, k, pairing=None, *, analog=False):
    z, p = _clist(z), _clist(p)
    if pairing is None:
        pairing = 'minimal' if analog else 'nearest'
    if pairing not in ('nearest', 'keep_odd', 'minimal'):
        raise ValueError("pairing must be one of ['nearest', 'keep_odd', 'minimal'], not %s"
                         % pairing)
    if analog and pairing != 'minimal':
        raise ValueError('for analog zpk2sos conversion, pairing must be "minimal"')
    if len(z) == len(p) == 0:
        return np.array([[k, 0.0, 0.0, 1.0, 0.0, 0.0]]) if not analog else \
            np.array([[0.0, 0.0, k, 0.0, 0.0, 1.0]])
    if pairing != 'minimal':
        p = p + [0j] * max(len(z) - len(p), 0)
        z = z + [0j] * max(len(p) - len(z), 0)
        n_sections = (max(len(p), len(z)) + 1) // 2
        if len(p) % 2 == 1 and pairing == 'nearest':
            p = p + [0j]
            z = z + [0j]
    else:
        if len(p) < len(z):
            raise ValueError('for analog zpk2sos conversion, must have len(p)>=len(z)')
        n_sections = (len(p) + 1) // 2
    zc, zr = _cplxreal(z)
    pc, pr = _cplxreal(p)
    z = [complex(v) for v in zc] + [complex(v) for v in zr]
    p = [complex(v) for v in pc] + [complex(v) for v in pr]
    if isinstance(k, complex):
        if k.imag != 0:
            raise ValueError('k must be real')
        k = k.real
    worst = (lambda q: min(range(len(q)), key=lambda i: abs(1 - abs(q[i])))) if not analog else \
        (lambda q: min(range(len(q)), key=lambda i: abs(q[i].real)))
    sos = [None] * n_sections
    for si in range(n_sections - 1, -1, -1):
        i1 = worst(p)
        p1 = p.pop(i1)
        nreal_p = sum([1 for v in p if _isreal(v)])
        nreal_z = sum([1 for v in z if _isreal(v)])
        if _isreal(p1) and nreal_p == 0:
            if pairing != 'minimal':
                z1 = z.pop(_nearest_idx(z, p1, 'real'))
                sos[si] = _single_zpksos([z1, 0], [p1, 0], 1)
            elif z:
                z1 = z.pop(_nearest_idx(z, p1, 'real'))
                sos[si] = _single_zpksos([z1], [p1], 1)
            else:
                sos[si] = _single_zpksos([], [p1], 1)
        elif len(p) + 1 == len(z) and not _isreal(p1) and nreal_p == 1 and nreal_z == 1:
            z1 = z.pop(_nearest_idx(z, p1, 'complex'))
            sos[si] = _single_zpksos([z1, z1.conjugate()], [p1, p1.conjugate()], 1)
        else:
            if _isreal(p1):
                real_idx = [i for i in range(len(p)) if _isreal(p[i])]
                sub = [p[i] for i in real_idx]
                p2 = p.pop(real_idx[worst(sub)])
            else:
                p2 = p1.conjugate()
            if z:
                z1 = z.pop(_nearest_idx(z, p1, 'any'))
                if not _isreal(z1):
                    sos[si] = _single_zpksos([z1, z1.conjugate()], [p1, p2], 1)
                elif z:
                    z2 = z.pop(_nearest_idx(z, p1, 'real'))
                    sos[si] = _single_zpksos([z1, z2], [p1, p2], 1)
                else:
                    sos[si] = _single_zpksos([z1], [p1, p2], 1)
            else:
                sos[si] = _single_zpksos([], [p1, p2], 1)
    sos[0] = [v * k for v in sos[0][:3]] + sos[0][3:]
    return np.array(sos)


def tf2sos(b, a, pairing=None, *, analog=False):
    z, p, k = tf2zpk(b, a)
    return zpk2sos(z, p, k, pairing=pairing, analog=analog)


def sos2tf(sos):
    sos = _sos(sos)
    b = [1.0]
    a = [1.0]
    for row in sos.tolist():
        b = _conv(b, row[:3])
        a = _conv(a, row[3:])
    return np.array(b), np.array(a)


def sos2zpk(sos):
    sos = _sos(sos)
    z, p = [], []
    k = 1.0
    for row in sos.tolist():
        zz, pp, kk = tf2zpk(row[:3], row[3:])
        z += _clist(zz) + [0j] * (2 - len(_clist(zz)))
        p += _clist(pp) + [0j] * (2 - len(_clist(pp)))
        k *= kk
    return np.array(z, dtype=np.complex), np.array(p, dtype=np.complex), k


def zpk2ss(*a, **k):
    raise NotImplementedError('state-space forms are not built in')


def _conv(a, b):
    out = [0.0] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            out[i + j] += x * y
    return out


_BAND = {'band': 'bandpass', 'bandpass': 'bandpass', 'pass': 'bandpass', 'bp': 'bandpass',
         'bs': 'bandstop', 'bandstop': 'bandstop', 'bands': 'bandstop', 'stop': 'bandstop',
         'l': 'lowpass', 'low': 'lowpass', 'lowpass': 'lowpass', 'lp': 'lowpass',
         'high': 'highpass', 'highpass': 'highpass', 'h': 'highpass', 'hp': 'highpass'}
_FILTERS = {'butter': 'butter', 'butterworth': 'butter', 'cauer': 'ellip', 'elliptic': 'ellip',
            'ellip': 'ellip', 'bessel': 'bessel', 'bessel_phase': 'bessel',
            'bessel_delay': 'bessel', 'bessel_mag': 'bessel', 'cheby1': 'cheby1',
            'chebyshev1': 'cheby1', 'chebyi': 'cheby1', 'cheby2': 'cheby2',
            'chebyshev2': 'cheby2', 'chebyii': 'cheby2'}


def iirfilter(N, Wn, rp=None, rs=None, btype='band', analog=False, ftype='butter', output='ba',
              fs=None, norm='phase'):
    Wn = _rlist(Wn)
    ftype, btype, output = ftype.lower(), btype.lower(), output.lower()
    if fs is not None:
        if analog:
            raise ValueError('fs cannot be specified for an analog filter')
        Wn = [w / (fs / 2) for w in Wn]
    if any([w <= 0 for w in Wn]):
        raise ValueError('filter critical frequencies must be greater than 0')
    if len(Wn) > 1 and not Wn[0] < Wn[1]:
        raise ValueError('Wn[0] must be less than Wn[1]')
    if btype not in _BAND:
        raise ValueError("'%s' is an invalid bandtype for filter." % btype)
    btype = _BAND[btype]
    if ftype not in _FILTERS:
        raise ValueError("'%s' is not a valid basic IIR filter." % ftype)
    kind = _FILTERS[ftype]
    if output not in ('ba', 'zpk', 'sos'):
        raise ValueError("'%s' is not a valid output form." % output)
    if rp is not None and rp < 0:
        raise ValueError('passband ripple (rp) must be positive')
    if rs is not None and rs < 0:
        raise ValueError('stopband attenuation (rs) must be positive')
    if kind == 'butter':
        z, p, k = buttap(N)
    elif kind == 'bessel':
        z, p, k = besselap(N, norm=ftype[7:] if ftype.startswith('bessel_') else norm)
    elif kind == 'cheby1':
        if rp is None:
            raise ValueError('passband ripple (rp) must be provided to design a Chebyshev I filter.')
        z, p, k = cheb1ap(N, rp)
    elif kind == 'cheby2':
        if rs is None:
            raise ValueError('stopband attenuation (rs) must be provided to design an Chebyshev '
                             'II filter.')
        z, p, k = cheb2ap(N, rs)
    else:
        raise NotImplementedError("iirfilter: elliptic filters are not built in")
    if not analog:
        if any([w <= 0 or w >= 1 for w in Wn]):
            if fs is not None:
                raise ValueError('Digital filter critical frequencies must be 0 < Wn < fs/2 '
                                 '(fs=%s -> fs/2=%s)' % (fs, fs / 2))
            raise ValueError('Digital filter critical frequencies must be 0 < Wn < 1')
        fs2 = 2.0
        warped = [2 * fs2 * math.tan(math.pi * w / fs2) for w in Wn]
    else:
        warped = Wn
    if btype in ('lowpass', 'highpass'):
        if len(Wn) != 1:
            raise ValueError('Must specify a single critical frequency Wn for lowpass or highpass '
                             'filter')
        if btype == 'lowpass':
            z, p, k = lp2lp_zpk(z, p, k, wo=warped[0])
        else:
            z, p, k = lp2hp_zpk(z, p, k, wo=warped[0])
    else:
        if len(warped) < 2:
            raise ValueError('Wn must specify start and stop frequencies for bandpass or bandstop '
                             'filter')
        bw = warped[1] - warped[0]
        wo = math.sqrt(warped[0] * warped[1])
        if btype == 'bandpass':
            z, p, k = lp2bp_zpk(z, p, k, wo=wo, bw=bw)
        else:
            z, p, k = lp2bs_zpk(z, p, k, wo=wo, bw=bw)
    if not analog:
        z, p, k = bilinear_zpk(z, p, k, fs=2.0)
    if output == 'zpk':
        return _arr(z, True if any([v.imag != 0 for v in _clist(z)]) else None), \
            np.array(_clist(p), dtype=np.complex), k
    if output == 'ba':
        return zpk2tf(z, p, k)
    return zpk2sos(z, p, k, analog=analog)


def butter(N, Wn, btype='low', analog=False, output='ba', fs=None):
    return iirfilter(N, Wn, btype=btype, analog=analog, output=output, ftype='butter', fs=fs)


def cheby1(N, rp, Wn, btype='low', analog=False, output='ba', fs=None):
    return iirfilter(N, Wn, rp=rp, btype=btype, analog=analog, output=output, ftype='cheby1',
                     fs=fs)


def cheby2(N, rs, Wn, btype='low', analog=False, output='ba', fs=None):
    return iirfilter(N, Wn, rs=rs, btype=btype, analog=analog, output=output, ftype='cheby2',
                     fs=fs)


def bessel(N, Wn, btype='low', analog=False, output='ba', norm='phase', fs=None):
    return iirfilter(N, Wn, btype=btype, analog=analog, output=output, ftype='bessel_' + norm,
                     fs=fs)


def ellip(*args, **kwargs):
    raise NotImplementedError('ellip: elliptic filters are not built in')


# ============================================================= filtering

def lfilter(b, a, x, axis=-1, zi=None):
    bl, al = _rlist(b), _rlist(a)
    if len(al) == 1 and al[0] == 0 or not al:
        raise ValueError('BUG: filter coefficient a[0] == 0 not supported yet')
    while len(al) > 1 and al[0] == 0:
        al = al[1:]
    a0 = al[0]
    if a0 != 1.0:
        bl = [v / a0 for v in bl]
        al = [v / a0 for v in al]
    n = max(len(al), len(bl))
    bl += [0.0] * (n - len(bl))
    al += [0.0] * (n - len(al))
    x = asfloat(x)
    xr, back = rows(x, axis)
    nd = len(x.shape)
    cplx = x.dtype == np.complex
    if zi is not None:
        zi = asfloat(zi)
        if nd != 1:
            raise NotImplementedError('lfilter: zi= with a 2-D x is not supported')
        if len(zi.flatten().tolist()) != n - 1:
            raise ValueError('Unexpected shape for zi: expected (%d,), found %r.'
                             % (n - 1, tuple(zi.shape)))
    outs = []
    zf = None
    for r in range(xr.shape[0]):
        xs = xr[r].tolist()
        Z = (zi.flatten().tolist() if zi is not None else [0.0] * (n - 1))
        y = []
        for xk in xs:
            if n > 1:
                yk = Z[0] + bl[0] * xk
                for i in range(n - 2):
                    Z[i] = Z[i + 1] + xk * bl[i + 1] - yk * al[i + 1]
                Z[n - 2] = xk * bl[n - 1] - yk * al[n - 1]
            else:
                yk = xk * bl[0]
            y.append(yk)
        outs.append(y)
        zf = Z
    dt = np.complex if cplx or any([isinstance(v, complex) for v in outs[0]]) else np.float
    if nd == 1:
        y = np.array(outs[0], dtype=dt)
        return (y, np.array(zf, dtype=dt)) if zi is not None else y
    Y = np.array(outs, dtype=dt)
    ax = axis + nd if axis < 0 else axis
    return Y.transpose() if ax == 0 else Y


def lfilter_zi(b, a):
    # scipy 1.18's closed form: the steady state y_inf = sum(b)/sum(a), and
    # zi the reversed cumulative sum of b - y_inf a, without its first term
    bl, al = _rlist(b), _rlist(a)
    if al[0] == 0:
        raise ValueError('First coefficient of parameter `a` must be non-zero!')
    if al[0] != 1:
        a0 = al[0]
        bl = [v / a0 for v in bl]
        al = [v / a0 for v in al]
    sum_a = sum(al)
    if sum_a == 0:
        raise ValueError('Filter not stable due to sum(a) == 0, i.e., having a pole at z = 1!')
    y_inf = sum(bl) / sum_a
    n = max(len(al), len(bl))
    al += [0.0] * (n - len(al))
    bl += [0.0] * (n - len(bl))
    d = [bl[i] - y_inf * al[i] for i in range(n)]
    out = [0.0] * n
    acc = 0.0
    for i in range(n - 1, -1, -1):
        acc += d[i]
        out[i] = acc
    return np.array(out[1:])


def sosfilt_zi(sos):
    sos = _sos(sos)
    n_sections = sos.shape[0]
    zi = np.zeros((n_sections, 2))
    scale = 1.0
    for s in range(n_sections):
        b = sos[s, :3]
        a = sos[s, 3:]
        z = lfilter_zi(b, a)
        zi[s] = scale * z
        scale *= float(np.sum(b)) / float(np.sum(a))
    return zi


def _ext(x, n, padtype):
    xs = x.tolist()
    if padtype == 'odd':
        left = [2 * xs[0] - v for v in xs[n:0:-1]]
        right = [2 * xs[-1] - v for v in xs[-2:-(n + 2):-1]]
    elif padtype == 'even':
        left = xs[n:0:-1]
        right = xs[-2:-(n + 2):-1]
    else:
        left = [xs[0]] * n
        right = [xs[-1]] * n
    return np.array(left + xs + right, dtype=x.dtype)


def _validate_pad(padtype, padlen, length, ntaps):
    if padtype not in ('even', 'odd', 'constant', None):
        raise ValueError("Unknown value '%s' given to padtype.  padtype must be 'even', 'odd', "
                         "'constant', or None." % padtype)
    if padtype is None:
        padlen = 0
    edge = ntaps * 3 if padlen is None else padlen
    if length <= edge:
        raise ValueError('The length of the input vector x must be greater than padlen, which '
                         'is %d.' % edge)
    return edge


def _forward_backward(x, axis, edge, padtype, run):
    x = asfloat(x)
    xr, back = rows(x, axis)
    nd = len(x.shape)
    outs = []
    for r in range(xr.shape[0]):
        xi = xr[r].copy()
        ext = _ext(xi, edge, padtype) if (padtype is not None and edge > 0) else xi
        y = run(ext)
        if edge > 0:
            y = y[edge:-edge]
        outs.append(y.tolist())
    dt = x.dtype
    if nd == 1:
        return np.array(outs[0], dtype=dt)
    Y = np.array(outs, dtype=dt)
    ax = axis + nd if axis < 0 else axis
    return Y.transpose() if ax == 0 else Y


def filtfilt(b, a, x, axis=-1, padtype='odd', padlen=None, method='pad', irlen=None):
    if method not in ('pad', 'gust'):
        raise ValueError("method must be 'pad' or 'gust'.")
    if method == 'gust':
        raise NotImplementedError("filtfilt: method='gust' is not supported")
    bl, al = _rlist(b), _rlist(a)
    x = asfloat(x)
    xr, _ = rows(x, axis)
    edge = _validate_pad(padtype, padlen, xr.shape[1], max(len(al), len(bl)))
    zi = lfilter_zi(bl, al)

    def run(ext):
        y, _ = lfilter(bl, al, ext, zi=zi * float(ext[0]))
        y, _ = lfilter(bl, al, y[::-1].copy(), zi=zi * float(y[-1]))
        return y[::-1].copy()
    return _forward_backward(x, axis, edge, padtype, run)


def sosfiltfilt(sos, x, axis=-1, padtype='odd', padlen=None):
    sos = _sos(sos)
    n_sections = sos.shape[0]
    ntaps = 2 * n_sections + 1
    ntaps -= min(int(np.sum(sos[:, 2] == 0)), int(np.sum(sos[:, 5] == 0)))
    x = asfloat(x)
    xr, _ = rows(x, axis)
    edge = _validate_pad(padtype, padlen, xr.shape[1], ntaps)
    zi = sosfilt_zi(sos)

    def run(ext):
        y, _ = sosfilt(sos, ext, zi=zi * float(ext[0]))
        y, _ = sosfilt(sos, y[::-1].copy(), zi=zi * float(y[-1]))
        return y[::-1].copy()
    return _forward_backward(x, axis, edge, padtype, run)


# ====================================================== frequency response

def _freqs_w(worN, whole, fs, include_nyquist):
    lastpoint = 2 * math.pi if whole else math.pi
    if worN is None:
        worN = 512
    if isinstance(worN, int) or (isinstance(worN, float) and worN == int(worN)):
        N = int(worN)
        endpoint = include_nyquist and not whole
        if N == 1:
            w = [0.0]
        else:
            step = lastpoint / (N - 1 if endpoint else N)
            w = [i * step for i in range(N)]
        return w, [v * fs / (2 * math.pi) for v in w]
    wf = _rlist(worN)
    return [2 * math.pi * v / fs for v in wf], wf


def freqz(b, a=1, worN=512, whole=False, plot=None, fs=2 * math.pi, include_nyquist=False):
    if plot is not None:
        raise NotImplementedError('freqz: plot= is not supported')
    bl, al = _clist(b), _clist(a)
    wr, wout = _freqs_w(worN, whole, fs, include_nyquist)
    h = []
    for w in wr:
        zm1 = cmath.exp(-1j * w)
        num = 0j
        for c in reversed(bl):
            num = num * zm1 + c
        den = 0j
        for c in reversed(al):
            den = den * zm1 + c
        h.append(num / den)
    return np.array(wout), np.array(h, dtype=np.complex)


def freqz_sos(sos, worN=512, whole=False, fs=2 * math.pi):
    sos = _sos(sos)
    w = None
    h = None
    for row in sos.tolist():
        w, hs = freqz(row[:3], row[3:], worN=worN, whole=whole, fs=fs)
        h = hs if h is None else h * hs
    return w, h


sosfreqz = freqz_sos


def group_delay(*a, **k):
    raise NotImplementedError('group_delay is not built in')


# ================================================================ windows

def _len_guards(M):
    if int(M) != M or M < 0:
        raise ValueError('Window length M must be a non-negative integer')
    return M <= 1


def _extend(M, sym):
    return (M, False) if sym else (M + 1, True)


def _truncate(w, needed):
    return w[:-1] if needed else w


def general_cosine(M, a, sym=True):
    if _len_guards(M):
        return np.ones(int(M))
    M, trunc = _extend(int(M), sym)
    fac = [-math.pi + 2 * math.pi * i / (M - 1) for i in range(M)]
    w = [sum([a[k] * math.cos(k * f) for k in range(len(a))]) for f in fac]
    return np.array(_truncate(w, trunc))


def general_hamming(M, alpha, sym=True):
    return general_cosine(M, [alpha, 1.0 - alpha], sym)


def hann(M, sym=True):
    return general_hamming(M, 0.5, sym)


def hamming(M, sym=True):
    return general_hamming(M, 0.54, sym)


def blackman(M, sym=True):
    return general_cosine(M, [0.42, 0.50, 0.08], sym)


def blackmanharris(M, sym=True):
    return general_cosine(M, [0.35875, 0.48829, 0.14128, 0.01168], sym)


def nuttall(M, sym=True):
    return general_cosine(M, [0.3635819, 0.4891775, 0.1365995, 0.0106411], sym)


def flattop(M, sym=True):
    return general_cosine(M, [0.21557895, 0.41663158, 0.277263158, 0.083578947, 0.006947368], sym)


def boxcar(M, sym=True):
    _len_guards(M)
    return np.ones(int(M))


def triang(M, sym=True):
    if _len_guards(M):
        return np.ones(int(M))
    M, trunc = _extend(int(M), sym)
    n = list(range(1, (M + 1) // 2 + 1))
    if M % 2 == 0:
        w = [(2 * v - 1.0) / M for v in n]
        w = w + w[::-1]
    else:
        w = [2 * v / (M + 1.0) for v in n]
        w = w + w[-2::-1]
    return np.array(_truncate(w, trunc))


def bartlett(M, sym=True):
    if _len_guards(M):
        return np.ones(int(M))
    M, trunc = _extend(int(M), sym)
    w = [2.0 * n / (M - 1) if n <= (M - 1) / 2.0 else 2.0 - 2.0 * n / (M - 1) for n in range(M)]
    return np.array(_truncate(w, trunc))


def kaiser(M, beta, sym=True):
    if _len_guards(M):
        return np.ones(int(M))
    from scipy.special import i0
    M, trunc = _extend(int(M), sym)
    alpha = (M - 1) / 2.0
    w = [i0(beta * math.sqrt(max(0.0, 1 - ((n - alpha) / alpha) ** 2))) / i0(float(beta))
         for n in range(M)]
    return np.array(_truncate(w, trunc))


def gaussian(M, std, sym=True):
    if _len_guards(M):
        return np.ones(int(M))
    M, trunc = _extend(int(M), sym)
    w = [math.exp(-(n - (M - 1.0) / 2.0) ** 2 / (2 * std * std)) for n in range(M)]
    return np.array(_truncate(w, trunc))


def tukey(M, alpha=0.5, sym=True):
    if _len_guards(M):
        return np.ones(int(M))
    if alpha <= 0:
        return np.ones(int(M))
    if alpha >= 1.0:
        return hann(M, sym=sym)
    M, trunc = _extend(int(M), sym)
    width = int(math.floor(alpha * (M - 1) / 2.0))
    w = []
    for n in range(M):
        if n <= width:
            w.append(0.5 * (1 + math.cos(math.pi * (-1 + 2.0 * n / alpha / (M - 1)))))
        elif n < M - width - 1:
            w.append(1.0)
        else:
            w.append(0.5 * (1 + math.cos(math.pi * (-2.0 / alpha + 1 + 2.0 * n / alpha / (M - 1)))))
    return np.array(_truncate(w, trunc))


def cosine(M, sym=True):
    if _len_guards(M):
        return np.ones(int(M))
    M, trunc = _extend(int(M), sym)
    return np.array(_truncate([math.sin(math.pi / M * (n + 0.5)) for n in range(M)], trunc))


_WINDOWS = {'hann': hann, 'hanning': hann, 'han': hann, 'hamming': hamming, 'hamm': hamming,
            'ham': hamming, 'blackman': blackman, 'black': blackman, 'blk': blackman,
            'blackmanharris': blackmanharris, 'blackharr': blackmanharris, 'bkh': blackmanharris,
            'nuttall': nuttall, 'nutl': nuttall, 'nut': nuttall, 'flattop': flattop,
            'flat': flattop, 'flt': flattop, 'boxcar': boxcar, 'box': boxcar, 'ones': boxcar,
            'rect': boxcar, 'rectangular': boxcar, 'triang': triang, 'triangle': triang,
            'tri': triang, 'bartlett': bartlett, 'bart': bartlett, 'brt': bartlett,
            'kaiser': kaiser, 'ksr': kaiser, 'gaussian': gaussian, 'gauss': gaussian,
            'gss': gaussian, 'tukey': tukey, 'tuk': tukey, 'cosine': cosine, 'halfcosine': cosine,
            'general_cosine': general_cosine, 'general_hamming': general_hamming}


def get_window(window, Nx, fftbins=True):
    sym = not fftbins
    args = ()
    if isinstance(window, (int, float)) and not isinstance(window, bool):
        return kaiser(Nx, window, sym)
    if isinstance(window, tuple):
        name, args = window[0], tuple(window[1:])
    elif isinstance(window, str):
        name = window
    else:
        raise ValueError('%s as window type is not supported.' % str(type(window)))
    name = name.lower()
    if name not in _WINDOWS:
        raise ValueError('Unknown window type.')
    if name in ('kaiser', 'ksr', 'gaussian', 'gauss', 'gss', 'general_cosine',
                'general_hamming') and not args:
        raise ValueError("The '%s' window needs one or more parameters -- pass a tuple." % name)
    return _WINDOWS[name](Nx, *(args + (sym,)))


class _WindowsModule:
    pass


windows = _WindowsModule()
for _n in ('hann', 'hamming', 'blackman', 'blackmanharris', 'nuttall', 'flattop', 'boxcar',
           'triang', 'bartlett', 'kaiser', 'gaussian', 'tukey', 'cosine', 'general_cosine',
           'general_hamming', 'get_window'):
    setattr(windows, _n, globals()[_n])
import sys as _sys
_sys.modules['scipy.signal.windows'] = windows


# ===================================================== spectral estimation

def detrend(data, axis=-1, type='linear', bp=0, overwrite_data=False):
    if type not in ('linear', 'l', 'constant', 'c'):
        raise ValueError("Trend type must be 'linear' or 'constant'.")
    if not (isinstance(bp, (int, float)) and bp == 0):
        raise NotImplementedError('detrend: bp= is not supported')
    x = asfloat(data)
    xr, back = rows(x, axis)
    nd = len(x.shape)
    outs = []
    for r in range(xr.shape[0]):
        outs.append(_detrend1(xr[r].tolist(), type))
    if nd == 1:
        return np.array(outs[0], dtype=x.dtype)
    Y = np.array(outs, dtype=x.dtype)
    ax = axis + nd if axis < 0 else axis
    return Y.transpose() if ax == 0 else Y


def _detrend1(v, type):
    N = len(v)
    if type in ('constant', 'c'):
        m = sum(v) / N
        return [e - m for e in v]
    t = [(i + 1.0) / N for i in range(N)]
    st = sum(t)
    stt = sum([e * e for e in t])
    sy = sum(v)
    sty = sum([a * b for a, b in zip(t, v)])
    det = N * stt - st * st
    slope = (N * sty - st * sy) / det
    icpt = (sy - slope * st) / N
    return [e - (slope * ti + icpt) for e, ti in zip(v, t)]


def _spectral(x, fs, window, nperseg, noverlap, nfft, detrend_type, return_onesided, scaling,
              average, axis):
    x = asfloat(x)
    if len(x.shape) != 1:
        raise NotImplementedError('welch/periodogram: only 1-D x is supported')
    if axis not in (-1, 0):
        raise ValueError('axis out of range')
    xs = x.tolist()
    n = len(xs)
    if isinstance(window, (str, tuple)):
        if nperseg is None:
            nperseg = 256
        if nperseg > n:
            nperseg = n
        win = get_window(window, nperseg).tolist()
    else:
        win = _rlist(window)
        if nperseg is not None and nperseg != len(win):
            raise ValueError('value specified for nperseg is different from length of window')
        nperseg = len(win)
    if nfft is None:
        nfft = nperseg
    elif nfft < nperseg:
        raise ValueError('nfft must be greater than or equal to nperseg.')
    if noverlap is None:
        noverlap = nperseg // 2
    elif noverlap >= nperseg:
        raise ValueError('noverlap must be less than nperseg.')
    if scaling == 'density':
        scale = 1.0 / (fs * sum([w * w for w in win]))
    elif scaling == 'spectrum':
        scale = 1.0 / sum(win) ** 2
    else:
        raise ValueError('Unknown scaling: %r' % scaling)
    cplx = x.dtype == np.complex
    onesided = return_onesided and not cplx
    step = nperseg - noverlap
    nseg = (n - noverlap) // step
    specs = []
    for s in range(nseg):
        seg = xs[s * step: s * step + nperseg]
        if detrend_type:
            seg = _detrend1(seg, detrend_type) if isinstance(detrend_type, str) else \
                _rlist(detrend_type(np.array(seg)))
        seg = [a * b for a, b in zip(seg, win)] + [0.0] * (nfft - nperseg)
        X = np.fft.fft(np.array(seg, dtype=np.complex if cplx else np.float))
        Xl = [complex(v) for v in X.tolist()]
        if onesided:
            Xl = Xl[:nfft // 2 + 1]
        P = [abs(v) ** 2 * scale for v in Xl]
        if onesided:
            last = len(P) - 1 if nfft % 2 == 0 else len(P)
            for i in range(1, last):
                P[i] *= 2
        specs.append(P)
    if onesided:
        freqs = [i * fs / nfft for i in range(nfft // 2 + 1)]
    else:
        freqs = [(i if i < (nfft + 1) // 2 else i - nfft) * fs / nfft for i in range(nfft)]
    if not specs:
        return np.array(freqs), np.zeros(len(freqs))
    if average == 'mean':
        Pxx = [sum([sp[i] for sp in specs]) / len(specs) for i in range(len(freqs))]
    elif average == 'median':
        m = len(specs)
        bias = sum([(-1.0) ** (k + 1) / k for k in range(1, m + 1)]) if m % 2 else \
            sum([(-1.0) ** (k + 1) / k for k in range(1, m)])
        bias = 1.0 if m == 1 else (sum([1.0 / (2 * k + 1) - 1.0 / (2 * k) for k in range(1, (m - 1) // 2 + 1)]) + 1.0)
        Pxx = []
        for i in range(len(freqs)):
            v = sorted([sp[i] for sp in specs])
            med = v[m // 2] if m % 2 else 0.5 * (v[m // 2 - 1] + v[m // 2])
            Pxx.append(med / bias)
    else:
        raise ValueError('average must be "median" or "mean", got %s' % (average,))
    return np.array(freqs), np.array(Pxx)


def welch(x, fs=1.0, window='hann', nperseg=None, noverlap=None, nfft=None, detrend='constant',
          return_onesided=True, scaling='density', axis=-1, average='mean'):
    return _spectral(x, fs, window, nperseg, noverlap, nfft, detrend, return_onesided, scaling,
                     average, axis)


def periodogram(x, fs=1.0, window='boxcar', nfft=None, detrend='constant', return_onesided=True,
                scaling='density', axis=-1):
    x = asfloat(x)
    n = x.shape[-1]
    if window is None:
        window = 'boxcar'
    if nfft is None:
        nfft = n
    if nfft < n:
        x = x[:nfft]
        n = nfft
    return _spectral(x, fs, window, n, 0, nfft, detrend, return_onesided, scaling, 'mean', axis)


def hilbert(x, N=None, axis=-1):
    x = asfloat(x)
    if x.dtype == np.complex:
        raise ValueError('x must be real.')
    if len(x.shape) != 1:
        raise NotImplementedError('hilbert: only 1-D x is supported')
    xs = x.tolist()
    if N is None:
        N = len(xs)
    if N <= 0:
        raise ValueError('N must be positive.')
    xs = (xs + [0.0] * N)[:N]
    Xf = np.fft.fft(np.array(xs))
    h = [0.0] * N
    if N % 2 == 0:
        h[0] = h[N // 2] = 1.0
        for i in range(1, N // 2):
            h[i] = 2.0
    else:
        h[0] = 1.0
        for i in range(1, (N + 1) // 2):
            h[i] = 2.0
    return np.fft.ifft(Xf * np.array(h))


# ============================================================== find_peaks

def _local_maxima_1d(x):
    m = len(x)
    mid, left, right = [], [], []
    i = 1
    i_max = m - 1
    while i < i_max:
        if x[i - 1] < x[i]:
            i_ahead = i + 1
            while i_ahead < i_max and x[i_ahead] == x[i]:
                i_ahead += 1
            if x[i_ahead] < x[i]:
                left.append(i)
                right.append(i_ahead - 1)
                mid.append((i + i_ahead - 1) // 2)
                i = i_ahead
        i += 1
    return mid, left, right


def _cond(interval, x, peaks):
    if isinstance(interval, (tuple, list)) and len(interval) == 2 and not is_array(interval[0]) \
            and not isinstance(interval[0], (list, tuple)) or (isinstance(interval, tuple)):
        imin, imax = interval if len(interval) == 2 else (interval, None)
    else:
        imin, imax = interval, None

    def per_peak(v):
        if v is None:
            return None
        if is_array(v) or isinstance(v, list):
            vl = _rlist(v)
            if len(vl) == len(x):
                return [vl[p] for p in peaks]
            raise ValueError('array size of lower interval border must match x')
        return [float(v)] * len(peaks)
    return per_peak(imin), per_peak(imax)


def _keep(vals, lo, hi):
    return [(lo is None or lo[i] <= vals[i]) and (hi is None or vals[i] <= hi[i])
            for i in range(len(vals))]


def _filter(peaks, props, keep):
    peaks = [p for p, k in zip(peaks, keep) if k]
    for key in list(props.keys()):
        props[key] = [v for v, k in zip(props[key], keep) if k]
    return peaks


def _wlen(wlen):
    if wlen is None:
        return -1
    if 1 < wlen:
        return int(math.ceil(wlen))
    raise ValueError('`wlen` must be larger than 1, was %r' % wlen)


def _prominences(x, peaks, wlen):
    proms, lbs, rbs = [], [], []
    n = len(x)
    for peak in peaks:
        i_min, i_max = 0, n - 1
        if wlen >= 2:
            i_min = max(peak - wlen // 2, i_min)
            i_max = min(peak + wlen // 2, i_max)
        i = lb = peak
        left_min = x[peak]
        while i_min <= i and x[i] <= x[peak]:
            if x[i] < left_min:
                left_min = x[i]
                lb = i
            i -= 1
        i = rb = peak
        right_min = x[peak]
        while i <= i_max and x[i] <= x[peak]:
            if x[i] < right_min:
                right_min = x[i]
                rb = i
            i += 1
        proms.append(x[peak] - max(left_min, right_min))
        lbs.append(lb)
        rbs.append(rb)
    return proms, lbs, rbs


def _widths(x, peaks, rel_height, proms, lbs, rbs):
    wh, lips, rips, ws = [], [], [], []
    for p, peak in enumerate(peaks):
        i_min, i_max = lbs[p], rbs[p]
        height = x[peak] - proms[p] * rel_height
        i = peak
        while i_min < i and height < x[i]:
            i -= 1
        left_ip = float(i)
        if x[i] < height:
            left_ip += (height - x[i]) / (x[i + 1] - x[i])
        i = peak
        while i < i_max and height < x[i]:
            i += 1
        right_ip = float(i)
        if x[i] < height:
            right_ip -= (height - x[i]) / (x[i - 1] - x[i])
        wh.append(height)
        lips.append(left_ip)
        rips.append(right_ip)
        ws.append(right_ip - left_ip)
    return ws, wh, lips, rips


def peak_prominences(x, peaks, wlen=None):
    x = _rlist(x)
    peaks = [int(p) for p in _rlist(peaks)]
    for p in peaks:
        if not 0 <= p < len(x):
            raise ValueError('peak %d is not a valid index for `x`' % p)
    pr, lb, rb = _prominences(x, peaks, _wlen(wlen))
    return np.array(pr), np.array(lb, dtype=np.int32), np.array(rb, dtype=np.int32)


def peak_widths(x, peaks, rel_height=0.5, prominence_data=None, wlen=None):
    x = _rlist(x)
    peaks = [int(p) for p in _rlist(peaks)]
    if rel_height < 0:
        raise ValueError('`rel_height` must be greater or equal to 0.0')
    if prominence_data is None:
        pr, lb, rb = _prominences(x, peaks, _wlen(wlen))
    else:
        pr, lb, rb = [_rlist(v) for v in prominence_data]
        lb = [int(v) for v in lb]
        rb = [int(v) for v in rb]
    ws, wh, li, ri = _widths(x, peaks, rel_height, pr, lb, rb)
    return np.array(ws), np.array(wh), np.array(li), np.array(ri)


def find_peaks(x, height=None, threshold=None, distance=None, prominence=None, width=None,
               wlen=None, rel_height=0.5, plateau_size=None):
    x = _rlist(x)
    if distance is not None and distance < 1:
        raise ValueError('`distance` must be greater or equal to 1')
    peaks, left_edges, right_edges = _local_maxima_1d(x)
    props = {}
    if plateau_size is not None:
        sizes = [r - l + 1 for l, r in zip(left_edges, right_edges)]
        lo, hi = _cond(plateau_size, x, peaks)
        props['plateau_sizes'] = sizes
        props['left_edges'] = left_edges
        props['right_edges'] = right_edges
        peaks = _filter(peaks, props, _keep(sizes, lo, hi))
    if height is not None:
        heights = [x[p] for p in peaks]
        lo, hi = _cond(height, x, peaks)
        props['peak_heights'] = heights
        peaks = _filter(peaks, props, _keep(heights, lo, hi))
    if threshold is not None:
        lo, hi = _cond(threshold, x, peaks)
        lt = [x[p] - x[p - 1] for p in peaks]
        rt = [x[p] - x[p + 1] for p in peaks]
        keep = [True] * len(peaks)
        for i in range(len(peaks)):
            if lo is not None and not lo[i] <= min(lt[i], rt[i]):
                keep[i] = False
            if hi is not None and not max(lt[i], rt[i]) <= hi[i]:
                keep[i] = False
        props['left_thresholds'] = lt
        props['right_thresholds'] = rt
        peaks = _filter(peaks, props, keep)
    if distance is not None:
        d = int(math.ceil(distance))
        n = len(peaks)
        keep = [True] * n
        pri = [x[p] for p in peaks]
        order = sorted(range(n), key=lambda i: pri[i])
        for i in range(n - 1, -1, -1):
            j = order[i]
            if not keep[j]:
                continue
            k = j - 1
            while 0 <= k and peaks[j] - peaks[k] < d:
                keep[k] = False
                k -= 1
            k = j + 1
            while k < n and peaks[k] - peaks[j] < d:
                keep[k] = False
                k += 1
        peaks = _filter(peaks, props, keep)
    if prominence is not None or width is not None:
        wl = _wlen(wlen)
        pr, lb, rb = _prominences(x, peaks, wl)
        props['prominences'] = pr
        props['left_bases'] = lb
        props['right_bases'] = rb
    if prominence is not None:
        lo, hi = _cond(prominence, x, peaks)
        peaks = _filter(peaks, props, _keep(props['prominences'], lo, hi))
    if width is not None:
        ws, wh, li, ri = _widths(x, peaks, rel_height, props['prominences'], props['left_bases'],
                                 props['right_bases'])
        props['widths'] = ws
        props['width_heights'] = wh
        props['left_ips'] = li
        props['right_ips'] = ri
        lo, hi = _cond(width, x, peaks)
        peaks = _filter(peaks, props, _keep(ws, lo, hi))
    ints = ('left_edges', 'right_edges', 'plateau_sizes', 'left_bases', 'right_bases')
    out = {}
    for k, v in props.items():
        out[k] = np.array(v, dtype=np.int32) if k in ints else np.array(v)
    return np.array(peaks, dtype=np.int32), out


# ================================================================ savgol

def savgol_coeffs(window_length, polyorder, deriv=0, delta=1.0, pos=None, use='conv'):
    if polyorder >= window_length:
        raise ValueError('polyorder must be less than window_length.')
    halflen, rem = divmod(window_length, 2)
    if pos is None:
        pos = halflen if rem else halflen - 0.5
    if not 0 <= pos < window_length:
        raise ValueError('pos must be nonnegative and less than window_length.')
    if use not in ('conv', 'dot'):
        raise ValueError("`use` must be 'conv' or 'dot'")
    if deriv > polyorder:
        return np.zeros(window_length)
    xs = [-pos + i for i in range(window_length)]
    if use == 'conv':
        xs = xs[::-1]
    A = np.array([[v ** k for v in xs] for k in range(polyorder + 1)])
    y = np.zeros(polyorder + 1)
    y[deriv] = math.factorial(deriv) / (delta ** deriv)
    coeffs = np.linalg.lstsq(A, y, rcond=None)[0]
    return coeffs


def _convolve1d(x, w, mode, cval):
    # scipy.ndimage.convolve1d with origin 0: y[i] = sum_j w[j] x[i + c - j],
    # c = len(w) // 2 (an even length shifts the centre as ndimage does)
    n = len(x)
    L = len(w)
    c = L // 2
    if L % 2 == 0:
        c = L // 2 - 1 + 1

    def at(k):
        if 0 <= k < n:
            return x[k]
        if mode == 'constant':
            return cval
        if mode == 'nearest':
            return x[0] if k < 0 else x[-1]
        if mode == 'wrap':
            return x[k % n]
        if mode == 'mirror':
            if n == 1:
                return x[0]
            period = 2 * n - 2
            k = k % period
            return x[k] if k < n else x[period - k]
        raise ValueError(mode)
    return [sum([w[j] * at(i + c - j) for j in range(L)]) for i in range(n)]


def savgol_filter(x, window_length, polyorder, deriv=0, delta=1.0, axis=-1, mode='interp',
                  cval=0.0):
    if mode not in ('mirror', 'constant', 'nearest', 'interp', 'wrap'):
        raise ValueError("mode must be 'mirror', 'constant', 'nearest' 'wrap' or 'interp'.")
    x = asfloat(x)
    xr, back = rows(x, axis)
    nd = len(x.shape)
    coeffs = savgol_coeffs(window_length, polyorder, deriv=deriv, delta=delta).tolist()
    outs = []
    for r in range(xr.shape[0]):
        xs = xr[r].tolist()
        if mode == 'interp':
            if window_length > len(xs):
                raise ValueError("If mode is 'interp', window_length must be less than or equal "
                                 "to the size of x.")
            y = _convolve1d(xs, coeffs, 'constant', 0.0)
            halflen = window_length // 2
            n = len(xs)
            for ws, we, i0_, i1_ in ((0, window_length, 0, halflen),
                                     (n - window_length, n, n - halflen, n)):
                pc = np.polyfit(np.array([float(v) for v in range(we - ws)]),
                                np.array(xs[ws:we]), polyorder).tolist()
                for _ in range(deriv):
                    m = len(pc) - 1
                    pc = [pc[q] * (m - q) for q in range(m)] if m > 0 else [0.0]
                for i in range(i0_, i1_):
                    t = float(i - ws)
                    v = 0.0
                    for cf in pc:
                        v = v * t + cf
                    y[i] = v / (delta ** deriv)
        else:
            y = _convolve1d(xs, coeffs, mode, cval)
        outs.append(y)
    if nd == 1:
        return np.array(outs[0])
    Y = np.array(outs)
    ax = axis + nd if axis < 0 else axis
    return Y.transpose() if ax == 0 else Y


# ================================================================= resample

def resample(x, num, t=None, axis=-1, window=None, domain='time'):
    if domain != 'time':
        raise NotImplementedError("resample: domain='freq' is not supported")
    if window is not None:
        raise NotImplementedError('resample: window= is not supported')
    x = asfloat(x)
    if len(x.shape) != 1:
        raise NotImplementedError('resample: only 1-D x is supported')
    Nx = x.shape[0]
    num = int(num)
    real = x.dtype != np.complex
    if real:
        X = [complex(v) for v in np.fft.rfft(x).tolist()]
        N = min(num, Nx)
        nyq = N // 2 + 1
        Y = [0j] * (num // 2 + 1)
        Y[:nyq] = X[:nyq]
        if N % 2 == 0:
            if num < Nx:
                Y[N // 2] *= 2.0
            elif Nx < num:
                Y[N // 2] *= 0.5
        y = np.fft.irfft(np.array(Y, dtype=np.complex), num) * (float(num) / float(Nx))
    else:
        X = [complex(v) for v in np.fft.fft(x).tolist()]
        N = min(num, Nx)
        nyq = N // 2 + 1
        Y = [0j] * num
        Y[:nyq] = X[:nyq]
        if N > 2:
            Y[num - (N - nyq):] = X[Nx - (N - nyq):] if N - nyq > 0 else []
        if N % 2 == 0:
            if num < Nx:
                Y[N // 2] = Y[N // 2] + X[Nx - N // 2] if Nx - N // 2 < Nx else Y[N // 2]
            elif Nx < num:
                Y[N // 2] *= 0.5
                Y[num - N // 2] = Y[N // 2]
        y = np.fft.ifft(np.array(Y, dtype=np.complex)) * (float(num) / float(Nx))
    if t is None:
        return y
    tl = _rlist(t)
    new_t = [i * (tl[1] - tl[0]) * Nx / float(num) + tl[0] for i in range(num)]
    return y, np.array(new_t)
