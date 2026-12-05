// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// py_os.cpp - the native half of the `os` module. See py_os.h for why this is
// femm-qt's own rather than MicroPython's.
//
// The module registered here is `_femm_os`: the operating-system calls and
// nothing else, positional arguments only. pylib/os.py is the module a script
// imports. It gives these calls CPython's signatures (keywords, os.PathLike,
// bytes), and holds everything CPython itself writes in Python: os.path,
// makedirs, walk, environ and the rest.
//
// Conventions:
//   * paths arrive as UTF-8 and are widened at the OS boundary; results come
//     back as UTF-8 -- never fs::path(std::string), whose implicit conversion
//     decodes as ANSI on Windows;
//   * fixpath() runs on every incoming path, so a script that says
//     "c:\temp\x.fem" reaches os.remove and mi_saveas as the same file;
//   * a path the OS hands back (getcwd, the full path name) is in the
//     platform's own spelling: backslashes on Windows, as CPython has it. A
//     FEMM command takes either;
//   * a failure is an OSError that carries what CPython's carries: errno,
//     the system's message, the path as the script wrote it, and on Windows
//     the Windows error code. On Windows each call is the Win32 call CPython
//     itself makes, so the codes -- and so the exception classes -- agree.
#include "py_os.h"

#include "py_bind.h"
#include "script_callbacks.h"   // fixpath
#include "utf8_io.h"

extern "C" {
#include "py/objmodule.h"
#include "py/runtime.h"
}

#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <optional>
#include <string>
#include <thread>
#include <tuple>
#include <vector>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <shellapi.h>
#include <process.h>
#include <io.h>
#include <fcntl.h>
#include <tlhelp32.h>
extern "C" int femm_winerror_to_errno(int winerror);   // micropython/femm_port_hooks.c
// RtlGenRandom, which is how it is exported (advapi32)
extern "C" BOOLEAN NTAPI SystemFunction036(PVOID buffer, ULONG length);
#else
#include <dirent.h>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/utsname.h>
#include <termios.h>     // TIOCGWINSZ, on the BSDs
#include <pwd.h>
#include <unistd.h>
extern char **environ;
#endif

// micropython/femm_port_hooks.c: a POSIX name's bytes to and from a str, with
// a byte that is not UTF-8 carried as a lone surrogate (surrogateescape).
extern "C" size_t femm_fs_escape(const char *in, size_t n, char *out);
extern "C" size_t femm_fs_unescape(const char *in, size_t n, char *out);

namespace {

using femm_py::os_error;
typedef long long i64;

// stat's result, in the order pylib/os.py unpacks it.
//   mode ino dev nlink uid gid size atime_ns mtime_ns ctime_ns birthtime_ns
//   file_attributes reparse_tag
typedef std::vector<i64> StatFields;

#ifdef _WIN32

std::wstring wide(const std::string &p) { return femm_widen(fixpath(p)); }

std::string narrow(const std::wstring &w) {
    if (w.empty()) return std::string();
    int n = WideCharToMultiByte(CP_UTF8, 0, w.data(), (int)w.size(), nullptr, 0, nullptr, nullptr);
    std::string s((size_t)n, '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.data(), (int)w.size(), &s[0], n, nullptr, nullptr);
    return s;
}

// The system's text for a Windows error, as CPython words it: the message
// without its trailing period and line end.
std::string win_message(DWORD code) {
    wchar_t *buf = nullptr;
    DWORD n = FormatMessageW(FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM |
                             FORMAT_MESSAGE_IGNORE_INSERTS,
                             nullptr, code, MAKELANGID(LANG_NEUTRAL, SUBLANG_DEFAULT),
                             (LPWSTR)&buf, 0, nullptr);
    if (n == 0 || buf == nullptr) return "Windows Error 0x" + [](DWORD c) {
        char b[16]; std::snprintf(b, sizeof b, "%x", (unsigned)c); return std::string(b); }(code);
    while (n > 0 && (buf[n - 1] <= L' ' || buf[n - 1] == L'.')) --n;
    std::string s = narrow(std::wstring(buf, n));
    LocalFree(buf);
    return s;
}

[[noreturn]] void fail_win(DWORD code, const std::string *file = nullptr,
                           const std::string *file2 = nullptr) {
    throw os_error(os_error::file_tag{}, femm_winerror_to_errno((int)code), (int)code,
                   win_message(code), file, file2);
}

// A file another process holds for a moment (OneDrive, a scanner, an indexer)
// is refused with a sharing or lock violation, or with "access denied". Those
// are waited out as femm_fopen waits them out: up to 10 more tries at
// 20..200 ms, about 1.1 s at worst, and never after a success.
bool transient(DWORD code) {
    return code == ERROR_SHARING_VIOLATION || code == ERROR_LOCK_VIOLATION ||
           code == ERROR_ACCESS_DENIED;
}

template <typename Op>
DWORD retried(Op op) {
    DWORD code = op() ? ERROR_SUCCESS : GetLastError();
    for (int attempt = 0; code != ERROR_SUCCESS && transient(code) && attempt < 10; ++attempt) {
        femm_fs_backoff(attempt);
        code = op() ? ERROR_SUCCESS : GetLastError();
    }
    return code;
}

bool is_dir_w(const std::wstring &w) {
    DWORD a = GetFileAttributesW(w.c_str());
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

i64 filetime_ns(const FILETIME &ft) {
    ULARGE_INTEGER u;
    u.LowPart = ft.dwLowDateTime;
    u.HighPart = ft.dwHighDateTime;
    // 100 ns ticks since 1601 -> ns since 1970
    return ((i64)u.QuadPart - 116444736000000000LL) * 100;
}

i64 mode_from_attrs(DWORD attrs, const std::wstring &path) {
    i64 m;
    if (attrs & FILE_ATTRIBUTE_DIRECTORY) {
        m = 0040000 | 0111;
    } else {
        m = 0100000;
        size_t dot = path.find_last_of(L'.');
        if (dot != std::wstring::npos) {
            std::wstring ext = path.substr(dot);
            for (auto &c : ext) c = (wchar_t)towlower(c);
            if (ext == L".bat" || ext == L".cmd" || ext == L".exe" || ext == L".com") m |= 0111;
        }
    }
    m |= (attrs & FILE_ATTRIBUTE_READONLY) ? 0444 : 0666;
    return m;
}

StatFields do_stat(const std::string &p, bool follow) {
    const std::wstring w = wide(p);
    if (w.empty()) fail_win(ERROR_PATH_NOT_FOUND, &p);
    DWORD flags = FILE_FLAG_BACKUP_SEMANTICS | (follow ? 0 : FILE_FLAG_OPEN_REPARSE_POINT);
    HANDLE h = CreateFileW(w.c_str(), FILE_READ_ATTRIBUTES,
                           FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                           nullptr, OPEN_EXISTING, flags, nullptr);
    if (h == INVALID_HANDLE_VALUE) {
        DWORD code = GetLastError();
        // A file that cannot be opened even for its attributes (the page
        // file, a file held exclusively): its directory entry still answers.
        if (code == ERROR_ACCESS_DENIED || code == ERROR_SHARING_VIOLATION) {
            WIN32_FIND_DATAW fd;
            HANDLE f = FindFirstFileW(w.c_str(), &fd);
            if (f != INVALID_HANDLE_VALUE) {
                FindClose(f);
                i64 size = ((i64)fd.nFileSizeHigh << 32) | fd.nFileSizeLow;
                i64 c = filetime_ns(fd.ftCreationTime);
                return { mode_from_attrs(fd.dwFileAttributes, w), 0, 0, 1, 0, 0, size,
                         filetime_ns(fd.ftLastAccessTime), filetime_ns(fd.ftLastWriteTime), c, c,
                         (i64)fd.dwFileAttributes,
                         (fd.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) ? (i64)fd.dwReserved0 : 0 };
            }
        }
        fail_win(code, &p);
    }
    BY_HANDLE_FILE_INFORMATION info;
    if (!GetFileInformationByHandle(h, &info)) {
        DWORD code = GetLastError();
        CloseHandle(h);
        fail_win(code, &p);
    }
    CloseHandle(h);
    i64 size = ((i64)info.nFileSizeHigh << 32) | info.nFileSizeLow;
    i64 ino = ((i64)info.nFileIndexHigh << 32) | info.nFileIndexLow;
    i64 c = filetime_ns(info.ftCreationTime);
    return { mode_from_attrs(info.dwFileAttributes, w), ino, (i64)info.dwVolumeSerialNumber,
             (i64)info.nNumberOfLinks, 0, 0, size,
             filetime_ns(info.ftLastAccessTime), filetime_ns(info.ftLastWriteTime), c, c,
             (i64)info.dwFileAttributes, 0 };
}

std::string do_getcwd() {
    DWORD n = GetCurrentDirectoryW(0, nullptr);
    if (n == 0) fail_win(GetLastError());
    std::wstring w(n, L'\0');
    n = GetCurrentDirectoryW((DWORD)w.size(), &w[0]);
    if (n == 0) fail_win(GetLastError());
    w.resize(n);
    return narrow(w);
}

void do_chdir(const std::string &p) {
    if (!SetCurrentDirectoryW(wide(p).c_str())) fail_win(GetLastError(), &p);
}

// (name, file attributes, reparse tag, size, creation ns, access ns, write ns)
typedef std::tuple<std::string, i64, i64, i64, i64, i64, i64> DirRow;

std::vector<DirRow> do_scandir(const std::string &p) {
    std::wstring w = wide(p);
    if (w.empty()) fail_win(ERROR_PATH_NOT_FOUND, &p);
    wchar_t last = w.back();
    if (last != L'/' && last != L'\\' && last != L':') w += L'\\';
    w += L"*.*";
    std::vector<DirRow> rows;
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(w.c_str(), &fd);
    if (h == INVALID_HANDLE_VALUE) {
        DWORD code = GetLastError();
        if (code == ERROR_FILE_NOT_FOUND) return rows;   // an empty root directory
        fail_win(code, &p);
    }
    do {
        if (wcscmp(fd.cFileName, L".") == 0 || wcscmp(fd.cFileName, L"..") == 0) continue;
        rows.emplace_back(narrow(fd.cFileName), (i64)fd.dwFileAttributes,
                          (fd.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) ? (i64)fd.dwReserved0 : 0,
                          ((i64)fd.nFileSizeHigh << 32) | fd.nFileSizeLow,
                          filetime_ns(fd.ftCreationTime), filetime_ns(fd.ftLastAccessTime),
                          filetime_ns(fd.ftLastWriteTime));
    } while (FindNextFileW(h, &fd));
    DWORD code = GetLastError();
    FindClose(h);
    if (code != ERROR_NO_MORE_FILES) fail_win(code, &p);
    return rows;
}

void do_mkdir(const std::string &p, int) {
    if (!CreateDirectoryW(wide(p).c_str(), nullptr)) fail_win(GetLastError(), &p);
}

void do_rmdir(const std::string &p) {
    const std::wstring w = wide(p);
    DWORD code = retried([&] { return RemoveDirectoryW(w.c_str()) != 0; });
    if (code != ERROR_SUCCESS) fail_win(code, &p);
}

void do_remove(const std::string &p) {
    const std::wstring w = wide(p);
    // "Access denied" is also what deleting a directory says, and no wait
    // cures that.
    DWORD code = DeleteFileW(w.c_str()) ? ERROR_SUCCESS : GetLastError();
    if (code != ERROR_SUCCESS && transient(code) && !is_dir_w(w))
        code = retried([&] { return DeleteFileW(w.c_str()) != 0; });
    if (code != ERROR_SUCCESS) fail_win(code, &p);
}

void do_rename(const std::string &a, const std::string &b, bool replace) {
    const std::wstring wa = wide(a), wb = wide(b);
    DWORD flags = replace ? MOVEFILE_REPLACE_EXISTING : 0;
    DWORD code = retried([&] { return MoveFileExW(wa.c_str(), wb.c_str(), flags) != 0; });
    if (code != ERROR_SUCCESS) fail_win(code, &a, &b);
}

void do_utime(const std::string &p, double asec, long ansec, double msec, long mnsec) {
    auto to_ft = [](double sec, long nsec) {
        ULARGE_INTEGER u;
        u.QuadPart = (ULONGLONG)(((i64)sec) * 10000000LL + nsec / 100 + 116444736000000000LL);
        FILETIME ft;
        ft.dwLowDateTime = u.LowPart;
        ft.dwHighDateTime = u.HighPart;
        return ft;
    };
    HANDLE h = CreateFileW(wide(p).c_str(), FILE_WRITE_ATTRIBUTES,
                           FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                           nullptr, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, nullptr);
    if (h == INVALID_HANDLE_VALUE) fail_win(GetLastError(), &p);
    FILETIME a = to_ft(asec, ansec), m = to_ft(msec, mnsec);
    if (!SetFileTime(h, nullptr, &a, &m)) {
        DWORD code = GetLastError();
        CloseHandle(h);
        fail_win(code, &p);
    }
    CloseHandle(h);
}

bool do_access(const std::string &p, int mode) {
    DWORD a = GetFileAttributesW(wide(p).c_str());
    if (a == INVALID_FILE_ATTRIBUTES) return false;
    // W_OK on a read-only file is the one refusal; a directory is always
    // writable in this sense, as CPython has it.
    if ((mode & 2) && (a & FILE_ATTRIBUTE_READONLY) && !(a & FILE_ATTRIBUTE_DIRECTORY)) return false;
    return true;
}

// Through the C runtime, as CPython does it: a failure here is an errno,
// with the C library's message and no Windows code.
void do_truncate(const std::string &p, i64 length) {
    int fd = _wopen(wide(p).c_str(), _O_WRONLY | _O_BINARY);
    if (fd < 0) {
        int e = errno;
        throw os_error(os_error::file_tag{}, e, 0, std::strerror(e), &p);
    }
    int e = _chsize_s(fd, length);
    _close(fd);
    if (e != 0) throw os_error(os_error::file_tag{}, e, 0, std::strerror(e), &p);
}

// The path as the file system spells it, links followed (os.path.realpath).
std::string do_finalpath(const std::string &p) {
    HANDLE h = CreateFileW(wide(p).c_str(), 0,
                           FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                           nullptr, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, nullptr);
    if (h == INVALID_HANDLE_VALUE) fail_win(GetLastError(), &p);
    std::wstring out(1024, L'\0');
    DWORD n = GetFinalPathNameByHandleW(h, &out[0], (DWORD)out.size(), VOLUME_NAME_DOS);
    if (n >= out.size()) {
        out.assign(n + 1, L'\0');
        n = GetFinalPathNameByHandleW(h, &out[0], (DWORD)out.size(), VOLUME_NAME_DOS);
    }
    DWORD code = n ? ERROR_SUCCESS : GetLastError();
    CloseHandle(h);
    if (n == 0) fail_win(code, &p);
    out.resize(n);
    return narrow(out);
}

std::string do_fullpath(const std::string &p) {
    const std::wstring w = wide(p);
    DWORD n = GetFullPathNameW(w.c_str(), 0, nullptr, nullptr);
    if (n == 0) fail_win(GetLastError(), &p);
    std::wstring out(n, L'\0');
    n = GetFullPathNameW(w.c_str(), (DWORD)out.size(), &out[0], nullptr);
    if (n == 0) fail_win(GetLastError(), &p);
    out.resize(n);
    return narrow(out);
}

std::vector<std::tuple<std::string, std::string>> do_environ() {
    std::vector<std::tuple<std::string, std::string>> out;
    wchar_t *block = GetEnvironmentStringsW();
    if (!block) return out;
    for (const wchar_t *e = block; *e; e += wcslen(e) + 1) {
        // "=C:=C:\dir" entries are the shell's per-drive directories, not variables
        const wchar_t *eq = wcschr(e + 1, L'=');
        if (e[0] == L'=' || !eq) continue;
        out.emplace_back(narrow(std::wstring(e, eq)), narrow(std::wstring(eq + 1)));
    }
    FreeEnvironmentStringsW(block);
    return out;
}

void do_putenv(const std::string &k, const std::string &v) {
    // the C runtime's copy and the process block both, so getenv() in this
    // process and a child started from it agree
    if (_wputenv_s(femm_widen(k).c_str(), femm_widen(v).c_str()) != 0) {
        int e = errno;
        throw os_error(os_error::file_tag{}, e, 0, std::strerror(e));
    }
}

void do_unsetenv(const std::string &k) { do_putenv(k, ""); }

int do_system(const std::string &cmd) { return _wsystem(femm_widen(cmd).c_str()); }

void do_startfile(const std::string &p, const std::optional<std::string> &op) {
    std::wstring wop = op ? femm_widen(*op) : std::wstring();
    HINSTANCE r = ShellExecuteW(nullptr, op ? wop.c_str() : nullptr, wide(p).c_str(),
                                nullptr, nullptr, SW_SHOWNORMAL);
    if ((INT_PTR)r <= 32) fail_win((DWORD)(INT_PTR)r, &p);
}

femm_py::py_bytes do_urandom(int n) {
    femm_py::py_bytes b;
    b.data.resize((size_t)n);
    if (n > 0 && !SystemFunction036(&b.data[0], (ULONG)n)) fail_win(GetLastError());
    return b;
}

std::tuple<int, int> do_terminal_size() {
    CONSOLE_SCREEN_BUFFER_INFO csbi;
    HANDLE h = GetStdHandle(STD_OUTPUT_HANDLE);
    if (h == nullptr || h == INVALID_HANDLE_VALUE) fail_win(ERROR_INVALID_HANDLE);
    if (!GetConsoleScreenBufferInfo(h, &csbi)) fail_win(GetLastError());
    return { csbi.srWindow.Right - csbi.srWindow.Left + 1,
             csbi.srWindow.Bottom - csbi.srWindow.Top + 1 };
}

std::string do_getlogin() {
    wchar_t buf[512];
    DWORD n = 512;
    if (!GetUserNameW(buf, &n)) fail_win(GetLastError());
    return narrow(std::wstring(buf, n ? n - 1 : 0));
}

std::vector<std::string> do_listdrives() {
    std::vector<std::string> out;
    wchar_t buf[512];
    DWORD n = GetLogicalDriveStringsW(512, buf);
    if (n == 0 || n > 512) fail_win(GetLastError());
    for (const wchar_t *d = buf; *d; d += wcslen(d) + 1) out.push_back(narrow(d));
    return out;
}

int do_getpid() { return (int)GetCurrentProcessId(); }

// The parent's process id, which Windows keeps only in its process list.
int do_getppid() {
    DWORD me = GetCurrentProcessId(), parent = 0;
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snap == INVALID_HANDLE_VALUE) fail_win(GetLastError());
    PROCESSENTRY32W pe;
    pe.dwSize = sizeof(pe);
    for (BOOL ok = Process32FirstW(snap, &pe); ok; ok = Process32NextW(snap, &pe)) {
        if (pe.th32ProcessID == me) {
            parent = pe.th32ParentProcessID;
            break;
        }
    }
    CloseHandle(snap);
    return (int)parent;
}

#else   // ---------------------------------------------------------------- POSIX

// A name as the system has it -> the str a script sees: a byte that is not
// UTF-8 becomes a lone surrogate, as CPython's surrogateescape has it, so one
// Latin-1 name no longer makes a whole directory unreadable.
std::string esc(const char *raw, size_t n) {
    std::string out(3 * n, '\0');
    out.resize(femm_fs_escape(raw, n, &out[0]));
    return out;
}
std::string esc(const std::string &raw) { return esc(raw.data(), raw.size()); }

// ... and back: the str's surrogates to the bytes they stand for.
std::string unesc(const std::string &s) {
    std::string out(s.size(), '\0');
    out.resize(femm_fs_unescape(s.data(), s.size(), &out[0]));
    return out;
}

// Every path handed to the system goes through this.
std::string fixed(const std::string &p) { return unesc(fixpath(p)); }

[[noreturn]] void fail_errno(int e, const std::string *file = nullptr,
                             const std::string *file2 = nullptr) {
    throw os_error(os_error::file_tag{}, e, 0, std::strerror(e), file, file2);
}

i64 ts_ns(const struct timespec &ts) { return (i64)ts.tv_sec * 1000000000LL + ts.tv_nsec; }

StatFields do_stat(const std::string &p, bool follow) {
    struct stat st;
    const std::string f = fixed(p);
    if ((follow ? ::stat(f.c_str(), &st) : ::lstat(f.c_str(), &st)) != 0) fail_errno(errno, &p);
#ifdef __APPLE__
    i64 a = ts_ns(st.st_atimespec), m = ts_ns(st.st_mtimespec), c = ts_ns(st.st_ctimespec);
    i64 b = ts_ns(st.st_birthtimespec);
#else
    i64 a = ts_ns(st.st_atim), m = ts_ns(st.st_mtim), c = ts_ns(st.st_ctim);
    i64 b = c;
#endif
    return { (i64)st.st_mode, (i64)st.st_ino, (i64)st.st_dev, (i64)st.st_nlink,
             (i64)st.st_uid, (i64)st.st_gid, (i64)st.st_size, a, m, c, b, 0, 0 };
}

std::string do_getcwd() {
    std::vector<char> buf(1024);
    while (::getcwd(buf.data(), buf.size()) == nullptr) {
        if (errno != ERANGE) fail_errno(errno);
        buf.resize(buf.size() * 2);
    }
    return esc(std::string(buf.data()));
}

void do_chdir(const std::string &p) {
    if (::chdir(fixed(p).c_str()) != 0) fail_errno(errno, &p);
}

typedef std::tuple<std::string, i64, i64, i64, i64, i64, i64> DirRow;

// On POSIX the row carries only the name; pylib/os.py stats an entry when it
// is asked what the entry is.
std::vector<DirRow> do_scandir(const std::string &p) {
    std::vector<DirRow> rows;
    DIR *d = ::opendir(fixed(p).c_str());
    if (!d) fail_errno(errno, &p);
    errno = 0;
    while (struct dirent *e = ::readdir(d)) {
        if (std::strcmp(e->d_name, ".") == 0 || std::strcmp(e->d_name, "..") == 0) continue;
        rows.emplace_back(esc(e->d_name, std::strlen(e->d_name)), -1, 0, 0, 0, 0, 0);
    }
    int err = errno;
    ::closedir(d);
    if (err) fail_errno(err, &p);
    return rows;
}

void do_mkdir(const std::string &p, int mode) {
    if (::mkdir(fixed(p).c_str(), (mode_t)mode) != 0) fail_errno(errno, &p);
}

void do_rmdir(const std::string &p) {
    if (::rmdir(fixed(p).c_str()) != 0) fail_errno(errno, &p);
}

void do_remove(const std::string &p) {
    if (::unlink(fixed(p).c_str()) != 0) fail_errno(errno, &p);
}

// rename() replaces an existing target on POSIX, so os.rename and os.replace
// are the same call there -- as in CPython.
void do_rename(const std::string &a, const std::string &b, bool) {
    if (::rename(fixed(a).c_str(), fixed(b).c_str()) != 0) fail_errno(errno, &a, &b);
}

// utimensat, not utimes: utimes takes microseconds, and os.utime(ns=...)
// must keep the nanoseconds, as CPython's does.
void do_utime(const std::string &p, double asec, long ansec, double msec, long mnsec) {
    struct timespec ts[2];
    ts[0].tv_sec = (time_t)asec;
    ts[0].tv_nsec = ansec;
    ts[1].tv_sec = (time_t)msec;
    ts[1].tv_nsec = mnsec;
    if (::utimensat(AT_FDCWD, fixed(p).c_str(), ts, 0) != 0) fail_errno(errno, &p);
}

bool do_access(const std::string &p, int mode) { return ::access(fixed(p).c_str(), mode) == 0; }

void do_truncate(const std::string &p, i64 length) {
    if (::truncate(fixed(p).c_str(), (off_t)length) != 0) fail_errno(errno, &p);
}

std::string do_fullpath(const std::string &p) { return p; }   // posixpath does this in Python

std::vector<std::tuple<std::string, std::string>> do_environ() {
    std::vector<std::tuple<std::string, std::string>> out;
    for (char **e = environ; e && *e; ++e) {
        const char *eq = std::strchr(*e, '=');
        if (!eq) continue;
        out.emplace_back(esc(*e, (size_t)(eq - *e)), esc(eq + 1, std::strlen(eq + 1)));
    }
    return out;
}

void do_putenv(const std::string &k, const std::string &v) {
    if (::setenv(unesc(k).c_str(), unesc(v).c_str(), 1) != 0) fail_errno(errno);
}

void do_unsetenv(const std::string &k) {
    if (::unsetenv(unesc(k).c_str()) != 0) fail_errno(errno);
}

int do_system(const std::string &cmd) { return ::system(unesc(cmd).c_str()); }

femm_py::py_bytes do_urandom(int n) {
    femm_py::py_bytes b;
    b.data.resize((size_t)n);
    int fd = ::open("/dev/urandom", O_RDONLY);
    if (fd < 0) fail_errno(errno);
    size_t got = 0;
    while (got < (size_t)n) {
        ssize_t r = ::read(fd, &b.data[got], (size_t)n - got);
        if (r <= 0) { int e = errno; ::close(fd); fail_errno(e ? e : EIO); }
        got += (size_t)r;
    }
    ::close(fd);
    return b;
}

std::tuple<int, int> do_terminal_size() {
    struct winsize w;
    if (::ioctl(STDOUT_FILENO, TIOCGWINSZ, &w) != 0) fail_errno(errno);
    return { (int)w.ws_col, (int)w.ws_row };
}

std::string do_getlogin() {
    const char *n = ::getlogin();
    if (!n) fail_errno(errno ? errno : ENOENT);
    return esc(n, std::strlen(n));
}

int do_getpid() { return (int)::getpid(); }
int do_getppid() { return (int)::getppid(); }

// What a link points to. Private to os: posixpath.realpath walks links with
// it, and os.readlink itself is not offered (links are left out of os).
std::string do_readlink(const std::string &p) {
    const std::string f = fixed(p);
    std::vector<char> buf(256);
    for (;;) {
        ssize_t n = ::readlink(f.c_str(), buf.data(), buf.size());
        if (n < 0) fail_errno(errno, &p);
        if ((size_t)n < buf.size()) return esc(buf.data(), (size_t)n);
        buf.resize(buf.size() * 2);
    }
}

std::tuple<std::string, std::string, std::string, std::string, std::string> do_uname() {
    struct utsname u;
    if (::uname(&u) != 0) fail_errno(errno);
    return { esc(u.sysname, std::strlen(u.sysname)), esc(u.nodename, std::strlen(u.nodename)),
             esc(u.release, std::strlen(u.release)), esc(u.version, std::strlen(u.version)),
             esc(u.machine, std::strlen(u.machine)) };
}

// A user's home directory, for os.path.expanduser("~name"); None if there is
// no such user.
std::optional<std::string> do_home_of(const std::string &user) {
    struct passwd *pw = ::getpwnam(unesc(user).c_str());
    if (!pw || !pw->pw_dir) return std::nullopt;
    return esc(pw->pw_dir, std::strlen(pw->pw_dir));
}

#endif

}  // namespace

void femm_os_chdir(const std::string &path) { do_chdir(path); }

void register_os_py() {
    using femm_py::Module;

    // mp_obj_new_module() registers into the loaded-modules dict, so
    // `import _femm_os` finds this with no import hook.
    mp_obj_t mod = mp_obj_new_module(qstr_from_str("_femm_os"));
    Module os;
    os.globals = mp_obj_module_get_globals(mod);

    os.def("getcwd", []() { return do_getcwd(); });
    os.def("chdir", [](const std::string &p) { do_chdir(p); });
    os.def("scandir", [](const std::string &p) { return do_scandir(p); });
    os.def("stat", [](const std::string &p, bool follow) { return do_stat(p, follow); });
    os.def("mkdir", [](const std::string &p, int mode) { do_mkdir(p, mode); });
    os.def("rmdir", [](const std::string &p) { do_rmdir(p); });
    os.def("remove", [](const std::string &p) { do_remove(p); });
    os.def("rename", [](const std::string &a, const std::string &b) { do_rename(a, b, false); });
    os.def("replace", [](const std::string &a, const std::string &b) { do_rename(a, b, true); });
    os.def("utime", [](const std::string &p, double asec, long ansec, double msec, long mnsec) {
        do_utime(p, asec, ansec, msec, mnsec);
    });
    os.def("access", [](const std::string &p, int mode) { return do_access(p, mode); });
    os.def("truncate", [](const std::string &p, double length) { do_truncate(p, (i64)length); });
    os.def("fullpath", [](const std::string &p) { return do_fullpath(p); });
    os.def("environ", []() { return do_environ(); });
    os.def("putenv", [](const std::string &k, const std::string &v) { do_putenv(k, v); });
    os.def("unsetenv", [](const std::string &k) { do_unsetenv(k); });
    os.def("getpid", []() { return do_getpid(); });
    os.def("getppid", []() { return do_getppid(); });
    os.def("cpu_count", []() { return (int)std::thread::hardware_concurrency(); });
    os.def("system", [](const std::string &cmd) { return do_system(cmd); });
    os.def("urandom", [](int n) { return do_urandom(n); });
    os.def("strerror", [](int code) { return std::string(std::strerror(code)); });
    os.def("terminal_size", []() { return do_terminal_size(); });
    os.def("getlogin", []() { return do_getlogin(); });
#ifdef _WIN32
    os.def("startfile", [](const std::string &p, std::optional<std::string> op) {
        do_startfile(p, op);
    });
    os.def("listdrives", []() { return do_listdrives(); });
    os.def("finalpath", [](const std::string &p) { return do_finalpath(p); });
    const char *name = "nt";
#else
    os.def("readlink", [](const std::string &p) { return do_readlink(p); });
    os.def("uname", []() { return do_uname(); });
    os.def("home_of", [](const std::string &user) { return do_home_of(user); });
    os.def("getuid", []() { return (long long)::getuid(); });
    os.def("geteuid", []() { return (long long)::geteuid(); });
    os.def("getgid", []() { return (long long)::getgid(); });
    os.def("getegid", []() { return (long long)::getegid(); });
    // fsencode / fsdecode: the surrogateescape mapping above, for os.py
    os.def("fsencode", [](const std::string &s) { return femm_py::py_bytes{ unesc(s) }; });
    os.def("fsdecode", [](femm_py::py_bytes b) { return esc(b.data); });
    const char *name = "posix";
#endif
    mp_obj_dict_store(MP_OBJ_FROM_PTR(os.globals), MP_OBJ_NEW_QSTR(qstr_from_str("name")),
                      mp_obj_new_str(name, strlen(name)));
}
