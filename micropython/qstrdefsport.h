// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// qstrdefsport.h -- names the FEMM patches use that no upstream source does,
// so the regen's qstr scan (which runs over the unpatched upstream tree) would
// never collect them. micropython_embed.mk passes this file as QSTR_DEFS.
//
// patches/16-objstr-ljust-rjust-center-zfill.patch (center is upstream's name
// too, but only collected when MICROPY_PY_BUILTINS_STR_CENTER is on, which it
// is not)
//
// patches/18-modmath-cpython-functions.patch: the math functions MicroPython
// lacks, their keyword arguments, and the math.integer submodule's names

// *FORMAT-OFF*
Q(ljust)
Q(rjust)
Q(center)
Q(zfill)

Q(cbrt)
Q(comb)
Q(dist)
Q(exp2)
Q(fma)
Q(fmax)
Q(fmin)
Q(fsum)
Q(gcd)
Q(hypot)
Q(integer)
Q(isnormal)
Q(isqrt)
Q(issubnormal)
Q(lcm)
Q(log1p)
Q(nextafter)
Q(perm)
Q(prod)
Q(remainder)
Q(signbit)
Q(sumprod)
Q(ulp)
Q(start)
Q(steps)
Q(math.integer)

// FEMM patch 21: the numeric methods (float.hex, fromhex, as_integer_ratio,
// is_integer, from_number; int.bit_length, bit_count, numerator, denominator)
Q(hex)
Q(fromhex)
Q(as_integer_ratio)
Q(is_integer)
Q(from_number)
Q(bit_length)
Q(bit_count)
Q(numerator)
Q(denominator)

// FEMM patch 22: round(number=, ndigits=), pow(base=, exp=, mod=), ascii()
Q(number)
Q(ndigits)
Q(base)
Q(exp)
Q(mod)
Q(ascii)

// patches/23-oserror-cpython.patch: the OSError subclasses, which upstream
// leaves commented out, and OSError's attributes
Q(BlockingIOError)
Q(ChildProcessError)
Q(ConnectionError)
Q(BrokenPipeError)
Q(ConnectionAbortedError)
Q(ConnectionRefusedError)
Q(ConnectionResetError)
Q(InterruptedError)
Q(IsADirectoryError)
Q(NotADirectoryError)
Q(PermissionError)
Q(ProcessLookupError)
Q(TimeoutError)
Q(FileExistsError)
Q(FileNotFoundError)
Q(strerror)
Q(filename)
Q(filename2)
Q(winerror)
Q(ModuleNotFoundError)

// patches/25-codecs-cpython.patch: str.encode/bytes.decode, str()/bytes() with
// encoding and errors, and UnicodeError's two subclasses with their attributes
Q(errors)
Q(reason)
Q(source)
Q(UnicodeDecodeError)
Q(UnicodeEncodeError)

// patches/26-import-nonmodule-parent.patch: a sys.modules entry that is not a
// module object may load itself on import (the numpy stand-in)
Q(__lazy_load__)
