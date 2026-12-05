// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker
//
// femm_port_hooks.c - port-level symbols referenced from inside the
// micropython_embed core (vm.c, gc.c). This file lives OUTSIDE the generated
// micropython_embed/ tree (regen-micropython must not wipe it) and is
// compiled into the micropython_embed library so every embedder — libfemm,
// fkn, the test harnesses — links it without extra wiring.
#include <stddef.h>
#include <stdint.h>

#ifdef _WIN32
#include <windows.h>
#endif

#include "py/mpconfig.h"
#include "py/mphal.h"
#include "py/runtime.h"

// VM-loop callback (see MICROPY_VM_HOOK_LOOP in mpconfigport.h). The GUI
// console sets this to a rate-limited Qt event pump (py_state.cpp
// set_py_vm_hook); NULL when headless, so the hook is just a null check.
void (*femm_vm_hook_fn)(void) = NULL;

// ---------------------------------------------------------------------------
// Fallback collector only (-DFEMM_GC_BDWGC=OFF). The default build replaces
// py/gc.c with micropython/femm_gc.c on top of bdwgc, which has no heap
// segments and no atomic-allocation gap to fill; both symbols below then come
// from femm_gc.c or are not referenced at all.
// ---------------------------------------------------------------------------
#if MICROPY_GC_SPLIT_HEAP_AUTO
// Cap on each additional heap segment gc_try_add_heap() may malloc. Growth
// doubles the total heap per split, so this bounds the step size, not the
// total: the total is bounded only by what the system malloc will grant,
// matching desktop interpreter semantics (CPython behaves the same way).
size_t gc_get_max_new_split(void) {
    return 64u * 1024 * 1024;
}
#endif

#ifdef FEMM_GC_MICROPYTHON
#include "py/gc.h"
#include "femm_gc.h"
// ulab allocates ndarray payloads through gc_alloc_atomic() so that bulk
// numeric data is never scanned for pointers. py/gc.c has no pointer-free
// allocation, so here it is an ordinary zero-filled one: correct, just as
// slow to collect as it was before bdwgc.
void *gc_alloc_atomic(size_t n_bytes) {
    return gc_alloc(n_bytes, 0);
}
#endif

// ---------------------------------------------------------------------------
// Clock and delay, for the `time` module (MICROPY_PY_TIME). extmod/modtime.c
// calls these; no port file in the embed package provides them.
// ---------------------------------------------------------------------------
#if MICROPY_PY_TIME

#include <time.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#include <sys/time.h>
#include <unistd.h>
#endif

// Nanoseconds since the 1970 epoch. Also backs time.time(), via femm_modtime.c.
uint64_t femm_hal_time_ns(void) {
    #ifdef _WIN32
    // GetSystemTimePreciseAsFileTime: 100 ns ticks since 1601-01-01.
    FILETIME ft;
    ULARGE_INTEGER t;
    GetSystemTimePreciseAsFileTime(&ft);
    t.LowPart = ft.dwLowDateTime;
    t.HighPart = ft.dwHighDateTime;
    return (t.QuadPart - 116444736000000000ULL) * 100ULL;
    #else
    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
    #endif
}
uint64_t mp_hal_time_ns(void) {
    return femm_hal_time_ns();
}

// The local timezone's name, standard (isdst 0) or daylight (isdst 1), as
// UTF-8 into buf; for time.strftime's %Z (femm_modtime.c). Returns the length.
//
// On Windows the names come from the system in its own language ("Eastern
// Standard Time", "Mitteleuropaeische Zeit" with an umlaut), and the CRT's
// _tzname holds them in the ANSI code page, which is not UTF-8: an umlaut
// from there would be an invalid string. So they are taken as wide strings
// from the system and converted. Only when TZ is set does the CRT use names
// of its own, and those are the ASCII abbreviations TZ gives.
//
// Elsewhere the C library's tzname[] is in the locale's encoding, and in
// practice is an ASCII abbreviation ("EST"). A name that is not ASCII is
// returned empty rather than handed on as something that might not be UTF-8.
size_t femm_tz_name(int isdst, char *buf, size_t n) {
    if (n == 0) return 0;
    buf[0] = 0;
    isdst = isdst ? 1 : 0;
    #ifdef _WIN32
    const char *tz = getenv("TZ");
    if (tz == NULL || tz[0] == 0) {
        TIME_ZONE_INFORMATION tzi;
        if (GetTimeZoneInformation(&tzi) != TIME_ZONE_ID_INVALID) {
            const WCHAR *w = isdst ? tzi.DaylightName : tzi.StandardName;
            int k = WideCharToMultiByte(CP_UTF8, 0, w, -1, buf, (int)n, NULL, NULL);
            if (k > 0) return strlen(buf);
        }
        buf[0] = 0;
        return 0;
    }
    _tzset();
    const char *s = _tzname[isdst];
    #else
    tzset();
    const char *s = tzname[isdst];
    #endif
    size_t k = 0;
    if (s != NULL) {
        for (; s[k] && k + 1 < n; k++) {
            if ((unsigned char)s[k] >= 0x80) { k = 0; break; }
            buf[k] = s[k];
        }
    }
    buf[k] = 0;
    return k;
}

// A monotonic microsecond counter for ticks_ms/ticks_us. Monotonic, not
// wall-clock: ticks_diff over a leap second or an NTP correction should still
// be a duration.
static uint64_t femm_monotonic_us(void) {
    #ifdef _WIN32
    static LARGE_INTEGER freq;
    LARGE_INTEGER now;
    if (freq.QuadPart == 0) QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&now);
    return (uint64_t)((now.QuadPart * 1000000ULL) / (uint64_t)freq.QuadPart);
    #else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000ULL + (uint64_t)ts.tv_nsec / 1000ULL;
    #endif
}

mp_uint_t mp_hal_ticks_ms(void) { return (mp_uint_t)(femm_monotonic_us() / 1000ULL); }
mp_uint_t mp_hal_ticks_us(void) { return (mp_uint_t)femm_monotonic_us(); }
mp_uint_t mp_hal_ticks_cpu(void) { return (mp_uint_t)femm_monotonic_us(); }

// time.sleep() must not freeze the GUI. femm_vm_hook_fn is the same rate-limited
// Qt event pump the VM loop uses, so sleeping keeps the window alive, repaints,
// and lets the Stop control through -- mp_handle_pending then raises
// KeyboardInterrupt out of the sleep, as Ctrl-C does in CPython. Headless leaves
// the hook null and this is a plain wait.
void mp_hal_delay_us(mp_uint_t us) {
    uint64_t deadline = femm_monotonic_us() + (uint64_t)us;
    for (;;) {
        uint64_t now = femm_monotonic_us();
        if (now >= deadline) return;
        uint64_t remaining = deadline - now;
        if (femm_vm_hook_fn) femm_vm_hook_fn();
        mp_handle_pending(true);
        #ifdef _WIN32
        Sleep(remaining > 5000 ? 5 : 0);      // 5 ms slices; spin for the tail
        #else
        usleep(remaining > 5000 ? 5000 : 0);
        #endif
    }
}

void mp_hal_delay_ms(mp_uint_t ms) {
    mp_hal_delay_us(ms * 1000);
}

// Seed for the random module (MICROPY_PY_RANDOM_SEED_INIT_FUNC), so
// random.random() differs run to run as it does in CPython. Not cryptographic;
// nothing here needs it to be.
unsigned long femm_random_seed(void) {
    return (unsigned long)(femm_hal_time_ns() ^ (femm_hal_time_ns() >> 32));
}

#endif // MICROPY_PY_TIME

// File names that are not UTF-8 (POSIX). A POSIX file name is bytes, and one
// that is not valid UTF-8 -- a Latin-1 name from an old archive -- cannot be
// a str as it stands. CPython's answer, which this copies, is surrogateescape:
// each byte that does not decode becomes the lone surrogate U+DC00+byte
// ("caf\udce9" for the bytes caf\xe9), and a path handed back to the system
// has those surrogates turned back into the bytes. The interpreter keeps a
// lone surrogate in a str as its three UTF-8-style bytes (ED B2/B3 xx), which
// is what these two functions read and write.
//
// femm_fs_escape: raw name bytes -> escaped UTF-8. out must hold 3*n bytes.
// femm_fs_unescape: escaped UTF-8 -> raw bytes. out must hold n bytes.
// Both return the length written. Used by libfemm/py_os.cpp and by the POSIX
// open below; on Windows names are UTF-16 and neither is needed.
static size_t femm_utf8_valid_len(const unsigned char *p, size_t n) {
    // the length of the valid UTF-8 sequence at p, or 0 if there is none
    unsigned char c = p[0];
    size_t len;
    unsigned char lo = 0x80, hi = 0xBF;     // the second byte's range
    if (c < 0x80) {
        return 1;
    } else if (c >= 0xC2 && c <= 0xDF) {
        len = 2;
    } else if (c >= 0xE0 && c <= 0xEF) {
        len = 3;
        if (c == 0xE0) {
            lo = 0xA0;
        } else if (c == 0xED) {
            hi = 0x9F;                      // not a surrogate: those are escaped
        }
    } else if (c >= 0xF0 && c <= 0xF4) {
        len = 4;
        if (c == 0xF0) {
            lo = 0x90;
        } else if (c == 0xF4) {
            hi = 0x8F;
        }
    } else {
        return 0;
    }
    if (n < len || p[1] < lo || p[1] > hi) {
        return 0;
    }
    for (size_t k = 2; k < len; k++) {
        if ((p[k] & 0xC0) != 0x80) {
            return 0;
        }
    }
    return len;
}

size_t femm_fs_escape(const char *in, size_t n, char *out) {
    const unsigned char *p = (const unsigned char *)in;
    size_t o = 0, i = 0;
    while (i < n) {
        size_t len = femm_utf8_valid_len(p + i, n - i);
        if (len) {
            for (size_t k = 0; k < len; k++) {
                out[o++] = (char)p[i + k];
            }
            i += len;
        } else {
            unsigned cp = 0xDC00u + p[i++];
            out[o++] = (char)(0xE0 | (cp >> 12));
            out[o++] = (char)(0x80 | ((cp >> 6) & 0x3F));
            out[o++] = (char)(0x80 | (cp & 0x3F));
        }
    }
    return o;
}

size_t femm_fs_unescape(const char *in, size_t n, char *out) {
    const unsigned char *p = (const unsigned char *)in;
    size_t o = 0, i = 0;
    while (i < n) {
        if (p[i] == 0xED && i + 2 < n && (p[i + 1] == 0xB2 || p[i + 1] == 0xB3) &&
            (p[i + 2] & 0xC0) == 0x80) {
            unsigned cp = 0xD000u | ((unsigned)(p[i + 1] & 0x3F) << 6) | (p[i + 2] & 0x3F);
            if (cp >= 0xDC80u && cp <= 0xDCFFu) {
                out[o++] = (char)(cp - 0xDC00u);
                i += 3;
                continue;
            }
        }
        out[o++] = (char)p[i++];
    }
    return o;
}

#ifndef _WIN32
// open() for the POSIX VFS (patch 23): the name's escaped bytes turned back
// into the system's, and a directory refused at open, as CPython refuses it.
// POSIX lets a directory be opened read-only; CPython then checks with fstat
// and raises IsADirectoryError, so a script finds out at open() and not at
// read().
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
int femm_open_posix(const char *path, int flags) {
    size_t n = strlen(path);
    char small[1024];
    char *raw = n < sizeof(small) ? small : (char *)malloc(n + 1);
    if (raw == NULL) {
        errno = ENOMEM;
        return -1;
    }
    raw[femm_fs_unescape(path, n, raw)] = '\0';
    int fd = open(raw, flags, 0644);
    if (raw != small) {
        free(raw);
    }
    if (fd >= 0) {
        struct stat st;
        if (fstat(fd, &st) == 0 && S_ISDIR(st.st_mode)) {
            close(fd);
            errno = EISDIR;
            return -1;
        }
    }
    return fd;
}
#endif

#ifdef _WIN32
// UTF-8 file open for the POSIX VFS (patch 05). MicroPython strings are UTF-8,
// but the CRT's narrow open() decodes a path as ANSI, so a script opening
// "C:/temp/Pruefung/x.txt" with an umlaut would reach a DIFFERENT file from the
// one mi_saveas() writes -- libfemm widens to UTF-16 at the OS boundary
// (common/utf8_io.h) and this is the same boundary. Same conversion, expressed
// in C because it is called from the vendored extmod tree.
//
// Lives here rather than in the patch so the patch stays a two-line diff, and
// here rather than in utf8_io.cpp because that is C++ and this is linked into
// the micropython_embed library.
#include <io.h>
#include <fcntl.h>
#include <errno.h>   // EACCES, for femm_wopen_utf8's retry
#include <sys/stat.h>

static int femm_widen_path(const char *utf8Path, wchar_t *wbuf, int wbufLen) {
    // 0 on failure (invalid UTF-8, or longer than the buffer), in which case the
    // caller falls back to the narrow call rather than failing outright -- an
    // ASCII path then behaves exactly as it did before.
    return MultiByteToWideChar(CP_UTF8, 0, utf8Path, -1, wbuf, wbufLen);
}

int femm_wopen_utf8(const char *utf8Path, int flags, int binary) {
    wchar_t wbuf[1024];
    // State the translation mode instead of inheriting the CRT's global
    // default, which is text for every mode. Text mode on a BINARY file
    // rewrites \n as \r\n both ways: f.write(b"\n\n\n") reached disk as six
    // bytes, and on read a full buffer came back short, which
    // mp_reader_vfs_readbyte takes for EOF -- truncating any script-written
    // module past ~48 bytes into a SyntaxError on import.
    //
    // A text file keeps the translation, because that is what CPython does on
    // Windows (its text mode writes os.linesep and reads it back as \n), and a
    // script here is far more likely to be written by someone with CPython
    // habits than by someone relying on a bare-metal MicroPython port's lack
    // of translation.
    flags |= binary ? _O_BINARY : _O_TEXT;
    if (!femm_widen_path(utf8Path, wbuf, 1024))
        return _open(utf8Path, flags, 0644);
    // A file OneDrive is syncing or a scanner is reading is briefly refused
    // (EACCES, a sharing violation): retried as femm_fopen (common/utf8_io.cpp)
    // retries it -- up to 10 times at 20..200 ms, ~1.1 s at worst, never on
    // success and never for another error. So a script's open() of a results
    // file it appends to every step of a long run is not ended by one scan.
    int fd = _wopen(wbuf, flags, 0644);
    for (int attempt = 0; fd < 0 && errno == EACCES && attempt < 10; ++attempt) {
        Sleep(20 * (attempt + 1));
        fd = _wopen(wbuf, flags, 0644);
    }
    return fd;
}

// The errno that goes with a Windows error code, for OSError (patch 23):
// OSError(errno, strerror, filename, winerror) takes its errno from winerror,
// as CPython's does, and the errno decides the subclass (FileNotFoundError
// and the rest). The table is the one the C runtime uses for the same job.
int femm_winerror_to_errno(int winerror) {
    if (winerror >= 10000 && winerror < 12000) {
        return winerror;            // a Winsock code stands for itself
    }
    if (winerror >= 188 && winerror <= 202) {
        return ENOEXEC;             // ERROR_INVALID_STARTING_CODESEG .. INFLOOP_IN_RELOC_CHAIN
    }
    if (winerror >= 19 && winerror <= 36) {
        return EACCES;              // ERROR_WRITE_PROTECT .. SHARING_BUFFER_EXCEEDED
    }
    switch (winerror) {
        case 2:    // ERROR_FILE_NOT_FOUND
        case 3:    // ERROR_PATH_NOT_FOUND
        case 15:   // ERROR_INVALID_DRIVE
        case 18:   // ERROR_NO_MORE_FILES
        case 53:   // ERROR_BAD_NETPATH
        case 67:   // ERROR_BAD_NET_NAME
        case 161:  // ERROR_BAD_PATHNAME
        case 206:  // ERROR_FILENAME_EXCED_RANGE
            return ENOENT;
        case 4:    // ERROR_TOO_MANY_OPEN_FILES
            return EMFILE;
        case 5:    // ERROR_ACCESS_DENIED
        case 16:   // ERROR_CURRENT_DIRECTORY
        case 65:   // ERROR_NETWORK_ACCESS_DENIED
        case 82:   // ERROR_CANNOT_MAKE
        case 83:   // ERROR_FAIL_I24
        case 108:  // ERROR_DRIVE_LOCKED
        case 132:  // ERROR_SEEK_ON_DEVICE
        case 158:  // ERROR_NOT_LOCKED
        case 167:  // ERROR_LOCK_FAILED
            return EACCES;
        case 6:    // ERROR_INVALID_HANDLE
        case 114:  // ERROR_INVALID_TARGET_HANDLE
        case 130:  // ERROR_DIRECT_ACCESS_HANDLE
            return EBADF;
        case 7:    // ERROR_ARENA_TRASHED
        case 8:    // ERROR_NOT_ENOUGH_MEMORY
        case 9:    // ERROR_INVALID_BLOCK
        case 1816: // ERROR_NOT_ENOUGH_QUOTA
            return ENOMEM;
        case 10:   // ERROR_BAD_ENVIRONMENT
            return E2BIG;
        case 11:   // ERROR_BAD_FORMAT
            return ENOEXEC;
        case 17:   // ERROR_NOT_SAME_DEVICE
            return EXDEV;
        case 80:   // ERROR_FILE_EXISTS
        case 183:  // ERROR_ALREADY_EXISTS
            return EEXIST;
        case 89:   // ERROR_NO_PROC_SLOTS
        case 164:  // ERROR_MAX_THRDS_REACHED
        case 215:  // ERROR_NESTING_NOT_ALLOWED
            return EAGAIN;
        case 128:  // ERROR_WAIT_NO_CHILDREN
        case 129:  // ERROR_CHILD_NOT_COMPLETE
            return ECHILD;
        case 109:  // ERROR_BROKEN_PIPE
        case 232:  // ERROR_NO_DATA
            return EPIPE;
        case 112:  // ERROR_DISK_FULL
            return ENOSPC;
        case 145:  // ERROR_DIR_NOT_EMPTY
            return ENOTEMPTY;
        case 267:  // ERROR_DIRECTORY
            return ENOTDIR;
        default:
            return EINVAL;
    }
}

// Existence test for the import machinery: 0 absent, 1 regular file,
// 2 directory. A kind rather than a struct stat, because the caller
// (mp_vfs_posix_import_stat) wants only this and the two platforms disagree
// about which stat struct they use.
int femm_wstat_utf8_kind(const char *utf8Path) {
    wchar_t wbuf[1024];
    struct _stat64 st;
    int rc;
    if (femm_widen_path(utf8Path, wbuf, 1024))
        rc = _wstat64(wbuf, &st);
    else
        rc = _stat64(utf8Path, &st);
    if (rc != 0) return 0;
    if (st.st_mode & _S_IFDIR) return 2;
    if (st.st_mode & _S_IFREG) return 1;
    return 0;
}
#endif

#ifndef _WIN32
// The import machinery's existence test on POSIX (patch 25): the name's
// escaped bytes turned back into the system's first, as femm_open_posix does,
// so a module in a directory whose name is not UTF-8 is found.
int femm_stat_kind_posix(const char *path) {
    size_t n = strlen(path);
    char *raw = malloc(n + 1);
    if (raw == NULL) {
        return 0;
    }
    raw[femm_fs_unescape(path, n, raw)] = '\0';
    struct stat st;
    int rc = stat(raw, &st);
    free(raw);
    if (rc != 0) {
        return 0;
    }
    if (S_ISDIR(st.st_mode)) {
        return 2;
    }
    if (S_ISREG(st.st_mode)) {
        return 1;
    }
    return 0;
}
#endif

// ---- codecs (patch 25) ------------------------------------------------------
//
// str.encode, bytes.decode, str(b, encoding, errors) and bytes(s, encoding,
// errors) as CPython has them, for the codecs a FEMM script meets: utf-8,
// ascii, latin-1 and cp1252 (Windows' western code page). The error handlers
// are CPython's: strict, ignore, replace, backslashreplace, surrogateescape,
// surrogatepass (utf-8), xmlcharrefreplace (encoding). A failure raises
// UnicodeDecodeError or UnicodeEncodeError with CPython's arguments
// (encoding, object, start, end, reason). Upstream ignored both arguments:
// every encoding was utf-8, and every error raised a bare UnicodeError.
//
// A str here is UTF-8, with a lone surrogate (which a str may hold, as in
// CPython) stored as its three-byte form -- the form surrogatepass writes.

#include <stdio.h>
#include <string.h>
#include "py/objstr.h"

enum { FEMM_UTF8, FEMM_ASCII, FEMM_LATIN1, FEMM_CP1252 };
enum { FEMM_STRICT, FEMM_IGNORE, FEMM_REPLACE, FEMM_SURESC, FEMM_SURPASS, FEMM_BSREPLACE,
       FEMM_XMLREF, FEMM_NAMEREPLACE, FEMM_UNKNOWN_HANDLER };

// cp1252's 0x80-0x9F; 0 where the code page defines nothing
static const uint16_t femm_cp1252[32] = {
    0x20AC, 0, 0x201A, 0x0192, 0x201E, 0x2026, 0x2020, 0x2021,
    0x02C6, 0x2030, 0x0160, 0x2039, 0x0152, 0, 0x017D, 0,
    0, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2013, 0x2014,
    0x02DC, 0x2122, 0x0161, 0x203A, 0x0153, 0, 0x017E, 0x0178,
};

static const char *femm_codec_names[] = { "utf-8", "ascii", "latin-1", "charmap" };

static const char *femm_text_arg(mp_obj_t o, const char *fn, const char *what, const char *dflt) {
    if (o == MP_OBJ_NULL) {
        return dflt;
    }
    if (!mp_obj_is_str(o)) {
        mp_raise_msg_varg(&mp_type_TypeError, MP_ERROR_TEXT("%s() argument '%s' must be str, not %s"),
            fn, what, mp_obj_get_type_str(o));
    }
    return mp_obj_str_get_str(o);
}

static int femm_codec_id(const char *name) {
    // CPython's lookup: case and the "-"/" "/"_" spelling do not matter
    char n[32];
    size_t k = 0;
    for (const char *p = name; *p && k < sizeof(n) - 1; p++) {
        char c = *p;
        if (c >= 'A' && c <= 'Z') {
            c = (char)(c - 'A' + 'a');
        } else if (c == '-' || c == ' ') {
            c = '_';
        }
        n[k++] = c;
    }
    n[k] = '\0';
    if (strlen(name) >= sizeof(n) - 1) {
        n[0] = '\0';
    }
    static const struct { const char *name; int id; } table[] = {
        {"utf_8", FEMM_UTF8}, {"utf8", FEMM_UTF8}, {"u8", FEMM_UTF8}, {"utf", FEMM_UTF8},
        {"utf8_ucs2", FEMM_UTF8}, {"utf8_ucs4", FEMM_UTF8}, {"cp65001", FEMM_UTF8},
        {"ascii", FEMM_ASCII}, {"us_ascii", FEMM_ASCII}, {"646", FEMM_ASCII}, {"us", FEMM_ASCII},
        {"iso646_us", FEMM_ASCII}, {"ansi_x3.4_1968", FEMM_ASCII}, {"cp367", FEMM_ASCII},
        {"latin_1", FEMM_LATIN1}, {"latin1", FEMM_LATIN1}, {"latin", FEMM_LATIN1}, {"l1", FEMM_LATIN1},
        {"iso8859_1", FEMM_LATIN1}, {"iso_8859_1", FEMM_LATIN1}, {"8859", FEMM_LATIN1},
        {"cp819", FEMM_LATIN1}, {"iso_ir_100", FEMM_LATIN1}, {"iso8859", FEMM_LATIN1},
        {"cp1252", FEMM_CP1252}, {"windows_1252", FEMM_CP1252}, {"1252", FEMM_CP1252},
    };
    for (size_t i = 0; i < sizeof(table) / sizeof(table[0]); i++) {
        if (strcmp(n, table[i].name) == 0) {
            return table[i].id;
        }
    }
    mp_raise_msg_varg(&mp_type_LookupError, MP_ERROR_TEXT("unknown encoding: %s"), name);
}

static int femm_handler_id(const char *e) {
    static const char *names[] = { "strict", "ignore", "replace", "surrogateescape", "surrogatepass",
                                   "backslashreplace", "xmlcharrefreplace", "namereplace" };
    for (int i = 0; i < 8; i++) {
        if (strcmp(e, names[i]) == 0) {
            return i;
        }
    }
    return FEMM_UNKNOWN_HANDLER;
}

static void femm_add_cp(vstr_t *v, uint32_t cp) {
    // UTF-8 (a surrogate in its three-byte form)
    if (cp < 0x80) {
        vstr_add_byte(v, (byte)cp);
    } else if (cp < 0x800) {
        vstr_add_byte(v, (byte)(0xC0 | (cp >> 6)));
        vstr_add_byte(v, (byte)(0x80 | (cp & 0x3F)));
    } else if (cp < 0x10000) {
        vstr_add_byte(v, (byte)(0xE0 | (cp >> 12)));
        vstr_add_byte(v, (byte)(0x80 | ((cp >> 6) & 0x3F)));
        vstr_add_byte(v, (byte)(0x80 | (cp & 0x3F)));
    } else {
        vstr_add_byte(v, (byte)(0xF0 | (cp >> 18)));
        vstr_add_byte(v, (byte)(0x80 | ((cp >> 12) & 0x3F)));
        vstr_add_byte(v, (byte)(0x80 | ((cp >> 6) & 0x3F)));
        vstr_add_byte(v, (byte)(0x80 | (cp & 0x3F)));
    }
}

static void femm_add_escape(vstr_t *v, uint32_t cp) {
    // backslashreplace's spelling: \xNN, \uNNNN, \UNNNNNNNN
    char buf[12];
    if (cp < 0x100) {
        snprintf(buf, sizeof(buf), "\\x%02x", (unsigned)cp);
    } else if (cp < 0x10000) {
        snprintf(buf, sizeof(buf), "\\u%04x", (unsigned)cp);
    } else {
        snprintf(buf, sizeof(buf), "\\U%08x", (unsigned)cp);
    }
    vstr_add_str(v, buf);
}

static MP_NORETURN void femm_raise_unicode(const mp_obj_type_t *type, int codec, mp_obj_t obj,
    size_t start, size_t end, const char *reason) {
    mp_obj_t args[5] = {
        mp_obj_new_str(femm_codec_names[codec], strlen(femm_codec_names[codec])),
        obj,
        MP_OBJ_NEW_SMALL_INT(start),
        MP_OBJ_NEW_SMALL_INT(end),
        mp_obj_new_str(reason, strlen(reason)),
    };
    nlr_raise(mp_obj_new_exception_args(type, 5, args));
}

// Where the invalid UTF-8 at p (n bytes left) ends, and why: the longest
// start of a valid sequence, as CPython reports it.
static size_t femm_utf8_bad(const byte *p, size_t n, const char **reason) {
    byte c = p[0];
    size_t len;
    byte lo = 0x80, hi = 0xBF;
    if (c >= 0xC2 && c <= 0xDF) {
        len = 2;
    } else if (c >= 0xE0 && c <= 0xEF) {
        len = 3;
        if (c == 0xE0) {
            lo = 0xA0;
        } else if (c == 0xED) {
            hi = 0x9F;
        }
    } else if (c >= 0xF0 && c <= 0xF4) {
        len = 4;
        if (c == 0xF0) {
            lo = 0x90;
        } else if (c == 0xF4) {
            hi = 0x8F;
        }
    } else {
        *reason = "invalid start byte";
        return 1;
    }
    for (size_t k = 1; k < len; k++) {
        if (k >= n) {
            *reason = "unexpected end of data";
            return n;
        }
        byte a = k == 1 ? lo : 0x80, b = k == 1 ? hi : 0xBF;
        if (p[k] < a || p[k] > b) {
            *reason = "invalid continuation byte";
            return k;
        }
    }
    *reason = "invalid start byte";             // not reached for invalid input
    return 1;
}

mp_obj_t femm_codec_decode(mp_obj_t obj, const byte *data, size_t len, mp_obj_t enc_in, mp_obj_t err_in) {
    const char *enc = femm_text_arg(enc_in, "decode", "encoding", "utf-8");
    const char *err = femm_text_arg(err_in, "decode", "errors", "strict");
    int codec = femm_codec_id(enc);
    int handler = -1;                          // looked up at the first error, as CPython does
    vstr_t v;
    vstr_init(&v, len + 1);
    size_t i = 0;
    while (i < len) {
        byte c = data[i];
        size_t end;
        const char *reason;
        if (c < 0x80) {
            vstr_add_byte(&v, c);
            i++;
            continue;
        }
        if (codec == FEMM_UTF8) {
            size_t ok = femm_utf8_valid_len(data + i, len - i);
            if (ok) {
                vstr_add_strn(&v, (const char *)data + i, ok);
                i += ok;
                continue;
            }
            end = i + femm_utf8_bad(data + i, len - i, &reason);
        } else if (codec == FEMM_LATIN1) {
            femm_add_cp(&v, c);
            i++;
            continue;
        } else if (codec == FEMM_CP1252) {
            uint32_t cp = c < 0xA0 ? femm_cp1252[c - 0x80] : c;
            if (cp) {
                femm_add_cp(&v, cp);
                i++;
                continue;
            }
            end = i + 1;
            reason = "character maps to <undefined>";
        } else {
            end = i + 1;
            reason = "ordinal not in range(128)";
        }
        // an error over data[i:end]
        if (handler < 0) {
            handler = femm_handler_id(err);
        }
        switch (handler) {
            case FEMM_IGNORE:
                i = end;
                continue;
            case FEMM_REPLACE:
                femm_add_cp(&v, 0xFFFD);
                i = end;
                continue;
            case FEMM_BSREPLACE:
                for (; i < end; i++) {
                    femm_add_escape(&v, data[i]);
                }
                continue;
            case FEMM_SURESC: {
                bool all_high = true;
                for (size_t k = i; k < end; k++) {
                    all_high = all_high && data[k] >= 0x80;
                }
                if (all_high) {
                    for (; i < end; i++) {
                        femm_add_cp(&v, 0xDC00u + data[i]);
                    }
                    continue;
                }
                break;
            }
            case FEMM_SURPASS:
                if (codec == FEMM_UTF8 && i + 2 < len + 0 && data[i] == 0xED && data[i + 1] >= 0xA0
                    && data[i + 1] <= 0xBF && (data[i + 2] & 0xC0) == 0x80) {
                    vstr_add_strn(&v, (const char *)data + i, 3);
                    i += 3;
                    continue;
                }
                break;
            case FEMM_XMLREF:
            case FEMM_NAMEREPLACE:
                mp_raise_TypeError(MP_ERROR_TEXT("don't know how to handle UnicodeDecodeError in error callback"));
            case FEMM_UNKNOWN_HANDLER:
                mp_raise_msg_varg(&mp_type_LookupError, MP_ERROR_TEXT("unknown error handler name '%s'"), err);
            default:
                break;
        }
        if (!mp_obj_is_type(obj, &mp_type_bytes)) {
            obj = mp_obj_new_bytes(data, len);
        }
        femm_raise_unicode(&mp_type_UnicodeDecodeError, codec, obj, i, end, reason);
    }
    return mp_obj_new_str_from_utf8_vstr(&v);
}

// the code point of the UTF-8 (or three-byte surrogate) sequence at p
static uint32_t femm_cp_at(const byte *p, size_t *step) {
    byte c = p[0];
    if (c < 0x80) {
        *step = 1;
        return c;
    } else if (c < 0xE0) {
        *step = 2;
        return ((uint32_t)(c & 0x1F) << 6) | (p[1] & 0x3F);
    } else if (c < 0xF0) {
        *step = 3;
        return ((uint32_t)(c & 0x0F) << 12) | ((uint32_t)(p[1] & 0x3F) << 6) | (p[2] & 0x3F);
    }
    *step = 4;
    return ((uint32_t)(c & 0x07) << 18) | ((uint32_t)(p[1] & 0x3F) << 12)
           | ((uint32_t)(p[2] & 0x3F) << 6) | (p[3] & 0x3F);
}

static int femm_encodable(int codec, uint32_t cp, byte *out) {
    switch (codec) {
        case FEMM_UTF8:
            return !(cp >= 0xD800 && cp <= 0xDFFF);
        case FEMM_ASCII:
            *out = (byte)cp;
            return cp < 0x80;
        case FEMM_LATIN1:
            *out = (byte)cp;
            return cp < 0x100;
        default:
            if (cp < 0x80 || (cp >= 0xA0 && cp < 0x100)) {
                *out = (byte)cp;
                return 1;
            }
            for (int k = 0; k < 32; k++) {
                if (femm_cp1252[k] && femm_cp1252[k] == cp) {
                    *out = (byte)(0x80 + k);
                    return 1;
                }
            }
            return 0;
    }
}

mp_obj_t femm_codec_encode(mp_obj_t obj, const byte *data, size_t len, mp_obj_t enc_in, mp_obj_t err_in) {
    const char *enc = femm_text_arg(enc_in, "encode", "encoding", "utf-8");
    const char *err = femm_text_arg(err_in, "encode", "errors", "strict");
    int codec = femm_codec_id(enc);
    int handler = -1;
    vstr_t v;
    vstr_init(&v, len + 1);
    size_t i = 0, pos = 0;                     // byte offset, character position
    while (i < len) {
        size_t step;
        uint32_t cp = femm_cp_at(data + i, &step);
        byte b = 0;
        if (femm_encodable(codec, cp, &b)) {
            if (codec == FEMM_UTF8) {
                vstr_add_strn(&v, (const char *)data + i, step);
            } else {
                vstr_add_byte(&v, b);
            }
            i += step;
            pos++;
            continue;
        }
        // the run of characters that cannot be encoded: one error, as CPython
        size_t ri = i, rpos = pos;
        while (ri < len) {
            size_t s2;
            uint32_t c2 = femm_cp_at(data + ri, &s2);
            byte b2;
            if (femm_encodable(codec, c2, &b2)) {
                break;
            }
            ri += s2;
            rpos++;
        }
        if (handler < 0) {
            handler = femm_handler_id(err);
        }
        bool done = true;
        size_t k = i;
        switch (handler) {
            case FEMM_IGNORE:
                break;
            case FEMM_REPLACE:
                for (; k < ri; ) {
                    size_t s2;
                    femm_cp_at(data + k, &s2);
                    vstr_add_byte(&v, '?');
                    k += s2;
                }
                break;
            case FEMM_BSREPLACE:
            case FEMM_XMLREF:
                for (; k < ri; ) {
                    size_t s2;
                    uint32_t c2 = femm_cp_at(data + k, &s2);
                    if (handler == FEMM_BSREPLACE) {
                        femm_add_escape(&v, c2);
                    } else {
                        char buf[16];
                        snprintf(buf, sizeof(buf), "&#%u;", (unsigned)c2);
                        vstr_add_str(&v, buf);
                    }
                    k += s2;
                }
                break;
            case FEMM_SURESC: {
                // every character must be U+DC80..U+DCFF; none is written otherwise
                size_t mark = v.len;
                for (; k < ri; ) {
                    size_t s2;
                    uint32_t c2 = femm_cp_at(data + k, &s2);
                    if (c2 < 0xDC80 || c2 > 0xDCFF) {
                        done = false;
                        break;
                    }
                    vstr_add_byte(&v, (byte)(c2 - 0xDC00));
                    k += s2;
                }
                if (!done) {
                    v.len = mark;
                }
                break;
            }
            case FEMM_SURPASS:
                if (codec == FEMM_UTF8) {
                    vstr_add_strn(&v, (const char *)data + i, ri - i);
                } else {
                    done = false;
                }
                break;
            case FEMM_NAMEREPLACE:
                mp_raise_msg(&mp_type_NotImplementedError,
                    MP_ERROR_TEXT("namereplace: this interpreter has no Unicode character names"));
            case FEMM_UNKNOWN_HANDLER:
                mp_raise_msg_varg(&mp_type_LookupError, MP_ERROR_TEXT("unknown error handler name '%s'"), err);
            default:
                done = false;
                break;
        }
        if (!done) {
            const char *reason = codec == FEMM_UTF8 ? "surrogates not allowed"
                : codec == FEMM_ASCII ? "ordinal not in range(128)"
                : codec == FEMM_LATIN1 ? "ordinal not in range(256)"
                : "character maps to <undefined>";
            femm_raise_unicode(&mp_type_UnicodeEncodeError, codec, obj, pos, rpos, reason);
        }
        i = ri;
        pos = rpos;
    }
    return mp_obj_new_bytes_from_vstr(&v);
}

// str() of a UnicodeDecodeError or UnicodeEncodeError made with CPython's five
// arguments: "'utf-8' codec can't decode byte 0xe9 in position 3: invalid
// continuation byte". false (print as any other exception) otherwise.
bool femm_unicode_exc_print(const mp_print_t *print, const mp_obj_type_t *type, size_t n, const mp_obj_t *it) {
    bool dec = type == &mp_type_UnicodeDecodeError;
    if (n != 5 || !mp_obj_is_str(it[0]) || !mp_obj_is_small_int(it[2]) || !mp_obj_is_small_int(it[3])) {
        return false;
    }
    mp_int_t start = MP_OBJ_SMALL_INT_VALUE(it[2]), end = MP_OBJ_SMALL_INT_VALUE(it[3]);
    const char *enc = mp_obj_str_get_str(it[0]);
    if (end == start + 1) {
        if (dec) {
            mp_buffer_info_t bi;
            if (!mp_get_buffer(it[1], &bi, MP_BUFFER_READ) || start < 0 || (size_t)start >= bi.len) {
                return false;
            }
            mp_printf(print, "'%s' codec can't decode byte 0x%02x in position " INT_FMT ": ",
                enc, ((const byte *)bi.buf)[start], start);
        } else {
            if (!mp_obj_is_str(it[1])) {
                return false;
            }
            size_t slen;
            const byte *s = (const byte *)mp_obj_str_get_data(it[1], &slen);
            size_t i = 0, step = 1;
            for (mp_int_t c = 0; c < start && i < slen; c++) {
                femm_cp_at(s + i, &step);
                i += step;
            }
            if (start < 0 || i >= slen) {
                return false;
            }
            uint32_t cp = femm_cp_at(s + i, &step);
            mp_printf(print, "'%s' codec can't encode character '", enc);
            if (cp < 0x100) {
                mp_printf(print, "\\x%02x", (unsigned)cp);
            } else if (cp < 0x10000) {
                mp_printf(print, "\\u%04x", (unsigned)cp);
            } else {
                mp_printf(print, "\\U%08x", (unsigned)cp);
            }
            mp_printf(print, "' in position " INT_FMT ": ", start);
        }
    } else {
        mp_printf(print, "'%s' codec can't %s %s in position " INT_FMT "-" INT_FMT ": ", enc,
            dec ? "decode" : "encode", dec ? "bytes" : "characters", start, end - 1);
    }
    mp_obj_print_helper(print, it[4], PRINT_STR);
    return true;
}
