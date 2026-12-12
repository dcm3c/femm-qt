# SPDX-License-Identifier: MIT
# Copyright (C) 2026 David Meeker and contributors
#
# scipy.fft for femm-qt's built-in Python: scipy's names and signatures over
# the transforms the built-in numpy already has (numpy.fft: ulab's kernels and
# the proxy's own), so that scipy code that says `from scipy.fft import fft,
# fftfreq` runs, and gives scipy's answer. The Fourier transforms are
# numpy.fft's; the cosine and sine transforms (dct, dst, their inverses and
# the same over several axes) are worked out here, each from one FFT.
#
# What scipy.fft has that this does not: the n-dimensional Fourier transforms
# (fftn, rfftn, ...), fht, next_fast_len and the back-end switches. Asking
# for one is an AttributeError, as for any missing name.
#
# scipy's keywords, as scipy treats them:
#   norm         "backward" (the default), "ortho" or "forward", for every
#                transform, applied here (numpy.fft in this interpreter takes
#                it for some transforms only);
#   overwrite_x  a permission, not a request: accepted, nothing is overwritten;
#   workers      a hint: accepted and checked as scipy checks it, one worker runs;
#   plan         refused if given, as scipy itself refuses it.

import math
import numpy as np
from scipy._lib import is_array, is_complex

__all__ = ['fft', 'ifft', 'rfft', 'irfft', 'hfft', 'ihfft',
           'fft2', 'ifft2', 'rfft2', 'irfft2',
           'fftfreq', 'rfftfreq', 'fftshift', 'ifftshift',
           'dct', 'idct', 'dst', 'idst', 'dctn', 'idctn', 'dstn', 'idstn']


def _arr(x, axis=None):
    x = x if is_array(x) else np.array(x)
    if axis is not None:
        x.shape[axis]            # scipy's own error for an axis the array has not: IndexError
    return x


def _hints(workers, plan):
    if plan is not None:
        raise NotImplementedError('Passing a precomputed plan is not yet supported by scipy.fft functions')
    if workers is not None:
        if isinstance(workers, bool) or not isinstance(workers, int):
            raise TypeError("'%s' object cannot be interpreted as an integer" % type(workers).__name__)
        if workers == 0:
            raise ValueError('workers must not be zero')


def _norm(norm):
    # 0: backward (none on the forward transform, 1/n on the inverse),
    # 1: ortho (1/sqrt(n) on both), 2: forward (1/n on the forward, none on the inverse)
    if norm is None or norm == 'backward':
        return 0
    if norm == 'ortho':
        return 1
    if norm == 'forward':
        return 2
    raise ValueError('Invalid norm value %s, should be "backward", "ortho" or "forward"' % (norm,))


def _scaled(r, mode, n, inverse):
    # r as numpy.fft gives it with no norm: unscaled forward, 1/n inverse
    if mode == 0:
        return r
    if mode == 1:
        return r * math.sqrt(n) if inverse else r / math.sqrt(n)
    return r * n if inverse else r / n


def _len(x, n, axis):
    if n is not None:
        return n
    return x.shape[axis]


def fft(x, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, *, plan=None):
    _hints(workers, plan)
    mode = _norm(norm)
    x = _arr(x, axis)
    r = np.fft.fft(x, n, axis)
    return _scaled(r, mode, r.shape[axis], False)


def ifft(x, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, *, plan=None):
    _hints(workers, plan)
    mode = _norm(norm)
    x = _arr(x, axis)
    r = np.fft.ifft(x, n, axis)
    return _scaled(r, mode, r.shape[axis], True)


def rfft(x, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, *, plan=None):
    _hints(workers, plan)
    mode = _norm(norm)
    x = _arr(x, axis)
    r = np.fft.rfft(x, n, axis)
    return _scaled(r, mode, _len(x, n, axis), False)


def irfft(x, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, *, plan=None):
    _hints(workers, plan)
    mode = _norm(norm)
    x = _arr(x, axis)
    r = np.fft.irfft(x, n, axis)
    return _scaled(r, mode, r.shape[axis], True)


def hfft(x, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, *, plan=None):
    # the transform of a signal with Hermitian symmetry: scaled as a forward one
    _hints(workers, plan)
    mode = _norm(norm)
    x = _arr(x, axis)
    r = np.fft.hfft(x, n, axis)
    return _scaled(r, mode, r.shape[axis], False)


def ihfft(x, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, *, plan=None):
    _hints(workers, plan)
    mode = _norm(norm)
    x = _arr(x, axis)
    r = np.fft.ihfft(x, n, axis)
    return _scaled(r, mode, _len(x, n, axis), True)


def _two(x, s, axes, what):
    x = _arr(x)
    if len(x.shape) != 2 or tuple(axes) not in ((-2, -1), (0, 1)):
        raise NotImplementedError("%s: a 2-D array over its two axes is what is built in" % what)
    return x


def fft2(x, s=None, axes=(-2, -1), norm=None, overwrite_x=False, workers=None, *, plan=None):
    _hints(workers, plan)
    mode = _norm(norm)
    x = _two(x, s, axes, 'fft2')
    r = np.fft.fft2(x) if s is None else np.fft.fft2(x, s=s)
    return _scaled(r, mode, r.shape[0] * r.shape[1], False)


def ifft2(x, s=None, axes=(-2, -1), norm=None, overwrite_x=False, workers=None, *, plan=None):
    _hints(workers, plan)
    mode = _norm(norm)
    x = _two(x, s, axes, 'ifft2')
    r = np.fft.ifft2(x) if s is None else np.fft.ifft2(x, s=s)
    return _scaled(r, mode, r.shape[0] * r.shape[1], True)


def rfft2(x, s=None, axes=(-2, -1), norm=None, overwrite_x=False, workers=None, *, plan=None):
    _hints(workers, plan)
    mode = _norm(norm)
    x = _two(x, s, axes, 'rfft2')
    r = np.fft.rfft2(x) if s is None else np.fft.rfft2(x, s=s)
    n = x.shape[0] * x.shape[1] if s is None else s[0] * s[1]
    return _scaled(r, mode, n, False)


def irfft2(x, s=None, axes=(-2, -1), norm=None, overwrite_x=False, workers=None, *, plan=None):
    _hints(workers, plan)
    mode = _norm(norm)
    x = _two(x, s, axes, 'irfft2')
    r = np.fft.irfft2(x) if s is None else np.fft.irfft2(x, s=s)
    return _scaled(r, mode, r.shape[0] * r.shape[1], True)


def _plain(xp, device, what):
    if xp is not None or device is not None:
        raise NotImplementedError("%s: xp= and device= choose an array library; there is one here" % what)


def fftfreq(n, d=1.0, *, xp=None, device=None):
    _plain(xp, device, 'fftfreq')
    return np.fft.fftfreq(n, d)


def rfftfreq(n, d=1.0, *, xp=None, device=None):
    _plain(xp, device, 'rfftfreq')
    return np.fft.rfftfreq(n, d)


def _axes(x, axes):
    if axes is not None:
        for a in (axes if isinstance(axes, (tuple, list)) else (axes,)):
            x.shape[a]
    return x


def fftshift(x, axes=None):
    x = _axes(_arr(x), axes)
    return np.fft.fftshift(x) if axes is None else np.fft.fftshift(x, axes=axes)


def ifftshift(x, axes=None):
    x = _axes(_arr(x), axes)
    return np.fft.ifftshift(x) if axes is None else np.fft.ifftshift(x, axes=axes)


# ---- dct, dst and their inverses ---------------------------------------------
#
# The four types of each, by one FFT of twice the length (types 2, 3 and 4)
# or of the sequence extended by its mirror image (type 1). scipy's
# definitions, unnormalised (norm="backward"), for a real x of length N:
#
#   dct 1   y[k] = x[0] + (-1)^k x[N-1] + 2 sum_{n=1}^{N-2} x[n] cos(pi k n/(N-1))
#   dct 2   y[k] = 2 sum x[n] cos(pi k (2n+1)/(2N))
#   dct 3   y[k] = x[0] + 2 sum_{n=1}^{N-1} x[n] cos(pi n (2k+1)/(2N))
#   dct 4   y[k] = 2 sum x[n] cos(pi (2k+1)(2n+1)/(4N))
#   dst 1   y[k] = 2 sum x[n] sin(pi (k+1)(n+1)/(N+1))
#   dst 2   y[k] = 2 sum x[n] sin(pi (k+1)(2n+1)/(2N))
#   dst 3   y[k] = (-1)^k x[N-1] + 2 sum_{n=0}^{N-2} x[n] sin(pi (2k+1)(n+1)/(2N))
#   dst 4   y[k] = 2 sum x[n] sin(pi (2k+1)(2n+1)/(4N))
#
# A complex x is transformed part by part, as scipy does. The inverse of a
# type is the type that undoes it (2 and 3 each other's, 1 and 4 their own)
# with the scaling moved to the other side.

def _phase(count, step):
    # exp(1j*step*m), m = 0 .. count-1
    return np.array([complex(math.cos(step * m), math.sin(step * m)) for m in range(count)])


def _dct_real(x, type):
    N = len(x)
    if type == 1:
        if N < 2:
            raise RuntimeError('invalid length: a DCT of type 1 needs at least 2 points')    # scipy's exception
        ext = np.zeros(2 * (N - 1))
        ext[0:N] = x
        for m in range(1, N - 1):
            ext[2 * (N - 1) - m] = x[m]
        return np.real(np.fft.fft(ext))[0:N]
    pad = np.zeros(2 * N) * (1 + 0j)
    if type == 2:
        pad[0:N] = x
        return 2.0 * np.real(_phase(N, -math.pi / (2 * N)) * np.fft.fft(pad)[0:N])
    if type == 3:
        v = x * _phase(N, math.pi / (2 * N)) * 2.0
        v[0] = x[0]
        pad[0:N] = v
        return np.real(np.fft.ifft(pad))[0:N] * (2 * N)
    # type 4
    pad[0:N] = x * _phase(N, -math.pi / (2 * N))
    w = _phase(N, -math.pi / (2 * N)) * complex(math.cos(math.pi / (4 * N)), -math.sin(math.pi / (4 * N)))
    return 2.0 * np.real(w * np.fft.fft(pad)[0:N])


def _dst_real(x, type):
    N = len(x)
    if type == 1:
        ext = np.zeros(2 * (N + 1))
        ext[1:N + 1] = x
        for m in range(N):
            ext[2 * (N + 1) - 1 - m] = -x[m]
        return -np.imag(np.fft.fft(ext))[1:N + 1]
    pad = np.zeros(2 * N) * (1 + 0j)
    if type == 2:
        pad[0:N] = x
        F = np.fft.fft(pad)
        return -2.0 * np.imag(_phase(N + 1, -math.pi / (2 * N))[1:N + 1] * F[1:N + 1])
    if type == 3:
        ph = _phase(N + 1, math.pi / (2 * N))
        v = x * ph[1:N + 1] * 2.0
        v[N - 1] = x[N - 1] * ph[N]
        pad[1:N + 1] = v
        return np.imag(np.fft.ifft(pad))[0:N] * (2 * N)
    # type 4
    pad[0:N] = x * _phase(N, -math.pi / (2 * N))
    w = _phase(N, -math.pi / (2 * N)) * complex(math.cos(math.pi / (4 * N)), -math.sin(math.pi / (4 * N)))
    return -2.0 * np.imag(w * np.fft.fft(pad)[0:N])


def _logical_n(N, type, sine):
    # the length of the periodic sequence the transform is an FFT of
    if type == 1:
        return 2 * (N + 1) if sine else 2 * (N - 1)
    return 2 * N


def _r2r_line(x, type, sine, mode, ortho, inverse):
    # one line, real: scipy's transform `type` (already the inverse's type if
    # inverse), scaled for norm `mode` on the side `inverse` says
    N = len(x)
    if N < 1:
        raise ValueError('invalid number of data points (%d) specified' % N)
    core = _dst_real if sine else _dct_real
    x = x * 1.0
    r2 = math.sqrt(2.0)
    if ortho:
        # what makes the matrix orthogonal: the end terms weighed by sqrt(2)
        if not sine and type == 1:
            x[0] = x[0] * r2
            x[N - 1] = x[N - 1] * r2
        if not sine and type == 3:
            x[0] = x[0] * r2
        if sine and type == 3:
            x[N - 1] = x[N - 1] * r2
    y = core(x, type)
    if ortho:
        if not sine and type == 1:
            y[0] = y[0] / r2
            y[N - 1] = y[N - 1] / r2
        if not sine and type == 2:
            y[0] = y[0] / r2
        if sine and type == 2:
            y[N - 1] = y[N - 1] / r2
    L = _logical_n(N, type, sine)
    if mode == 1:
        return y / math.sqrt(L)
    if (mode == 2) != inverse:
        return y / L
    return y


_INV_TYPE = {1: 1, 2: 3, 3: 2, 4: 4}


def _resized(x, n, axis):
    # x cut or zero-padded to n along axis (1-D or 2-D)
    if n is None or n == x.shape[axis]:
        return x
    if n < 1:
        raise ValueError('invalid number of data points (%d) specified' % n)
    cplx = is_complex(x)
    if len(x.shape) == 1:
        out = np.zeros(n) * (1 + 0j) if cplx else np.zeros(n)
        m = min(n, x.shape[0])
        out[0:m] = x[0:m]
        return out
    rows, cols = x.shape
    shp = (n, cols) if axis in (0, -2) else (rows, n)
    out = np.zeros(shp) * (1 + 0j) if cplx else np.zeros(shp)
    if axis in (0, -2):
        m = min(n, rows)
        out[0:m, :] = x[0:m, :]
    else:
        m = min(n, cols)
        out[:, 0:m] = x[:, 0:m]
    return out


def _r2r(x, type, n, axis, norm, orthogonalize, sine, inverse, workers):
    _hints(workers, None)
    if type not in (1, 2, 3, 4):
        raise ValueError('Invalid type %s, should be 1, 2, 3 or 4' % (type,))
    mode = _norm(norm)
    ortho = (mode == 1) if orthogonalize is None else bool(orthogonalize)
    x = _arr(x, axis)
    x = _resized(x, n, axis)
    t = _INV_TYPE[type] if inverse else type

    def line(v):
        if is_complex(v):
            return _r2r_line(np.real(v), t, sine, mode, ortho, inverse) \
                + 1j * _r2r_line(np.imag(v), t, sine, mode, ortho, inverse)
        return _r2r_line(v, t, sine, mode, ortho, inverse)

    if len(x.shape) == 1:
        return line(x)
    rows, cols = x.shape
    out = np.zeros(x.shape) * (1 + 0j) if is_complex(x) else np.zeros(x.shape)
    if axis in (0, -2):
        for j in range(cols):
            out[:, j] = line(x[:, j])
    else:
        for i in range(rows):
            out[i, :] = line(x[i, :])
    return out


def dct(x, type=2, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, orthogonalize=None):
    return _r2r(x, type, n, axis, norm, orthogonalize, False, False, workers)


def idct(x, type=2, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, orthogonalize=None):
    return _r2r(x, type, n, axis, norm, orthogonalize, False, True, workers)


def dst(x, type=2, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, orthogonalize=None):
    return _r2r(x, type, n, axis, norm, orthogonalize, True, False, workers)


def idst(x, type=2, n=None, axis=-1, norm=None, overwrite_x=False, workers=None, orthogonalize=None):
    return _r2r(x, type, n, axis, norm, orthogonalize, True, True, workers)


def _r2rn(x, type, s, axes, norm, orthogonalize, sine, inverse, workers):
    # over several axes: one axis after another
    x = _arr(x)
    nd = len(x.shape)
    if axes is None:
        if s is None:
            axes = tuple(range(nd))
        else:
            ns = 1 if isinstance(s, int) else len(s)
            if ns > nd:
                raise ValueError('shape requires more axes than are present')
            axes = tuple(range(nd - ns, nd))
    elif isinstance(axes, int):
        axes = (axes,)
    axes = tuple(axes)
    if s is None:
        s = (None,) * len(axes)
    elif isinstance(s, int):
        s = (s,)
    s = tuple(s)
    if len(s) != len(axes):
        raise ValueError('when given, axes and shape arguments have to be of the same length')
    for a in axes:
        if not -nd <= a < nd:
            raise ValueError('axes exceeds dimensionality of input')
    for a, n in zip(axes, s):
        x = _r2r(x, type, n, a, norm, orthogonalize, sine, inverse, workers)
    return x


def dctn(x, type=2, s=None, axes=None, norm=None, overwrite_x=False, workers=None, *, orthogonalize=None):
    return _r2rn(x, type, s, axes, norm, orthogonalize, False, False, workers)


def idctn(x, type=2, s=None, axes=None, norm=None, overwrite_x=False, workers=None, orthogonalize=None):
    return _r2rn(x, type, s, axes, norm, orthogonalize, False, True, workers)


def dstn(x, type=2, s=None, axes=None, norm=None, overwrite_x=False, workers=None, orthogonalize=None):
    return _r2rn(x, type, s, axes, norm, orthogonalize, True, False, workers)


def idstn(x, type=2, s=None, axes=None, norm=None, overwrite_x=False, workers=None, orthogonalize=None):
    return _r2rn(x, type, s, axes, norm, orthogonalize, True, True, workers)
