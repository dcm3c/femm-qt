// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// py_time.cpp - the clocks behind time.monotonic, perf_counter, process_time
// and thread_time: the native module _femm_time, which pylib/time.py uses.
//
// The interpreter's own time module (MicroPython's, as `utime`) has the wall
// clock and ticks_us, and ticks_us wraps round like a microcontroller's
// counter, so it cannot be a monotonic clock in seconds. These are the calls
// CPython itself makes, so the resolution and behaviour are the same.
#include "py_time.h"

#include "py_bind.h"

extern "C" {
#include "py/objmodule.h"
#include "py/runtime.h"
}

#include <cerrno>
#include <cstring>
#include <optional>
#include <string>
#include <tuple>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <time.h>
#ifdef __APPLE__
#include <mach/mach_time.h>
#endif
#endif

namespace {

typedef long long i64;

#ifdef _WIN32

// QueryPerformanceCounter, in nanoseconds: what CPython uses for both
// monotonic and perf_counter on Windows.
i64 qpc_ns() {
    static LARGE_INTEGER freq = {};
    if (freq.QuadPart == 0) QueryPerformanceFrequency(&freq);
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    // split so that the product cannot overflow
    i64 f = freq.QuadPart, n = c.QuadPart;
    return (n / f) * 1000000000LL + (n % f) * 1000000000LL / f;
}

i64 filetime_100ns(const FILETIME &ft) {
    ULARGE_INTEGER u;
    u.LowPart = ft.dwLowDateTime;
    u.HighPart = ft.dwHighDateTime;
    return (i64)u.QuadPart;
}

i64 process_ns() {
    FILETIME c, e, k, u;
    if (!GetProcessTimes(GetCurrentProcess(), &c, &e, &k, &u)) return 0;
    return (filetime_100ns(k) + filetime_100ns(u)) * 100;
}

i64 thread_ns() {
    FILETIME c, e, k, u;
    if (!GetThreadTimes(GetCurrentThread(), &c, &e, &k, &u)) return 0;
    return (filetime_100ns(k) + filetime_100ns(u)) * 100;
}

#else

i64 clock_ns(clockid_t id) {
    struct timespec ts;
    if (clock_gettime(id, &ts) != 0) return 0;
    return (i64)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

#ifdef __APPLE__
// mach_absolute_time, as CPython uses on macOS for monotonic and perf_counter:
// ticks of the timebase (125/3 ns on Apple silicon), in nanoseconds
const mach_timebase_info_data_t &timebase() {
    static mach_timebase_info_data_t tb = {0, 0};
    if (tb.denom == 0) mach_timebase_info(&tb);
    return tb;
}
i64 qpc_ns() {
    const mach_timebase_info_data_t &tb = timebase();
    i64 t = (i64)mach_absolute_time();
    // split so that the product cannot overflow
    return (t / tb.denom) * tb.numer + (t % tb.denom) * tb.numer / tb.denom;
}
// In CPython's order (_PyTimeFraction_Resolution: numer / denom / 1e9), so the
// value is CPython's to the bit: 4.166666666666666e-08 on Apple silicon, where
// 1e-9 * numer / denom gives 4.1666666666666676e-08.
double qpc_resolution() { return (double)timebase().numer / timebase().denom / 1e9; }
#else
i64 qpc_ns() { return clock_ns(CLOCK_MONOTONIC); }
#endif
i64 process_ns() { return clock_ns(CLOCK_PROCESS_CPUTIME_ID); }
i64 thread_ns() { return clock_ns(CLOCK_THREAD_CPUTIME_ID); }

// localtime, gmtime and mktime straight from the C library, as CPython calls
// them on POSIX -- so the answers are the platform's own: the zone's history
// (local mean time in 1874, wartime double summer time), the name and offset
// in force at that instant (tm_zone, tm_gmtoff), the error where the year
// does not fit a C int (EOVERFLOW in glibc, EINVAL on macOS), and mktime's
// refusals (macOS: any year before 1900). Windows does not come here: its C
// library stops at 1970 and 3000, and pylib/time.py works round that.
//
// year month day hour minute second weekday(Monday 0) yearday(from 1) isdst
// zone gmtoff: struct_time's eleven, in its order.
typedef std::tuple<i64, i64, i64, i64, i64, i64, i64, i64, i64, std::string, i64> TmFields;

TmFields broken_out(i64 t, bool utc) {
    time_t tt = (time_t)t;
    struct tm lt;
    std::memset(&lt, 0, sizeof(lt));
    errno = 0;
    if ((utc ? gmtime_r(&tt, &lt) : localtime_r(&tt, &lt)) == nullptr) {
        int e = errno ? errno : EINVAL;       // as CPython: EINVAL if the library set none
        throw femm_py::os_error(femm_py::os_error::file_tag{}, e, 0, std::strerror(e));
    }
    return TmFields((i64)lt.tm_year + 1900, lt.tm_mon + 1, lt.tm_mday, lt.tm_hour, lt.tm_min,
                    lt.tm_sec, (lt.tm_wday + 6) % 7, lt.tm_yday + 1, lt.tm_isdst,
                    std::string(lt.tm_zone ? lt.tm_zone : ""), (i64)lt.tm_gmtoff);
}

// mktime of a local time, fields out of range carried as the C library
// carries them, the daylight flag as given (-1: the library decides).
// Nothing where the library cannot place it. -1 is a valid answer (the second
// before 1970), so failure is told as CPython tells it: tm_wday set to -1
// beforehand and still -1 afterwards.
std::optional<i64> mktime_local(int year, int mon, int mday, int hour, int min, int sec, int isdst) {
    struct tm lt;
    std::memset(&lt, 0, sizeof(lt));
    lt.tm_year = year - 1900;
    lt.tm_mon = mon - 1;
    lt.tm_mday = mday;
    lt.tm_hour = hour;
    lt.tm_min = min;
    lt.tm_sec = sec;
    lt.tm_isdst = isdst;
    lt.tm_wday = -1;
    time_t t = mktime(&lt);
    if (t == (time_t)-1 && lt.tm_wday == -1) return std::nullopt;
    return (i64)t;
}

#endif

}  // namespace

void register_time_py() {
    using femm_py::Module;
    mp_obj_t mod = mp_obj_new_module(qstr_from_str("_femm_time"));
    Module t;
    t.globals = mp_obj_module_get_globals(mod);
    t.def("monotonic_ns", []() { return qpc_ns(); });
    t.def("perf_counter_ns", []() { return qpc_ns(); });
    t.def("process_time_ns", []() { return process_ns(); });
    t.def("thread_time_ns", []() { return thread_ns(); });
#ifdef __APPLE__
    t.def("monotonic_resolution", []() { return qpc_resolution(); });
#endif
#ifndef _WIN32
    t.def("localtime", [](i64 secs) { return broken_out(secs, false); });
    t.def("gmtime", [](i64 secs) { return broken_out(secs, true); });
    t.def("mktime", [](int y, int mo, int d, int hh, int mi, int ss, int isdst) {
        return mktime_local(y, mo, d, hh, mi, ss, isdst);
    });
#endif
}
