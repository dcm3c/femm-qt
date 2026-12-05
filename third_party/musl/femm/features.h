/*
 * features.h -- the one thing musl's exp_data.h and pow_data.h take from
 * musl's src/include/features.h: the `hidden` attribute on their tables.
 *
 * FEMM's stand-in (MIT); the definition is musl 1.2.5's (Copyright (c)
 * 2005-2020 Rich Felker, et al.; MIT, see ../COPYRIGHT). Where the C
 * library has a <features.h> of its own (glibc), it is included first, so a
 * system header asking for <features.h> from these files still gets it.
 * Windows has no ELF visibility, so there `hidden` is empty.
 */
#ifndef FEMM_MUSL_FEATURES_H
#define FEMM_MUSL_FEATURES_H

#if defined(__has_include_next)
#if __has_include_next(<features.h>)
#include_next <features.h>
#endif
#endif

#ifndef hidden
#if defined(_WIN32) || defined(__CYGWIN__)
#define hidden
#else
#define hidden __attribute__((__visibility__("hidden")))
#endif
#endif

#endif
