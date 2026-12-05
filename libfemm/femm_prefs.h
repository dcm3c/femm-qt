// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// femm_prefs.h - the user's preferences, in one plain text file that both
// femm_gui and femm_headless read.
//
// WHY A FILE OF OUR OWN. Some preferences change computed numbers: smoothing,
// the shift of H in magnets, and the defaults a new document starts from.
// Kept in Qt's settings store they were invisible to femm_headless, which has
// no Qt, so one script could give different answers in the GUI and headless.
// (Found November 2026 through the line-integral sample count, which the GUI
// applied only to its interactive Line Integral command; that count no longer
// exists, the integrals being exact now, contour_quadrature.h.) Here both
// programs read the same values, through the same code, at the same two
// moments: when a document is created (newdocument) and when a solution is
// loaded (each results document's OpenDocument).
//
// THE FILE is userDataDir() + "preferences.cfg" (user_paths.h): %APPDATA%/FEMM
// on Windows, ~/Library/Application Support/FEMM on macOS, ~/.local/share/FEMM
// elsewhere. One section per page of the Preferences dialog, one setting per
// line, in FEMM 4.2's .cfg style:
//
//     [heat flow postprocessor]
//     <Smooth> = 0
//     <ShowMesh> = 1
//
// Lines starting with ';' are comments. Unknown sections and keys are kept and
// written back unchanged. A missing file, section or key means the built-in
// default, which is the same value whether the GUI or headless asks.
//
// FEMM_NO_PREFS. With this environment variable set to anything but "" or
// "0", the file is neither read nor written: everything is the built-in
// default. The regression suites set it, so their results do not depend on
// what someone last chose in a dialog. It is inherited by the engines the
// bindings start, so one setting covers a whole test run.
//
// Header-only for the same reason as user_paths.h: libfemm objects are also
// linked by micropython/build_test.sh from a curated list.
#pragma once

#include "user_paths.h"
#include "utf8_io.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <utility>
#include <vector>

namespace femmprefs {

// Section names, one per tab of the Preferences dialog. Physics index as
// DocumentBase::physicsType(): 0 magnetics, 1 electrostatics, 2 heat flow,
// 3 current flow.
inline const char *physicsName(int physics)
{
    switch (physics) {
    case 1: return "electrostatics";
    case 2: return "heat flow";
    case 3: return "current flow";
    default: return "magnetics";
    }
}
inline std::string preSection(int physics) { return std::string(physicsName(physics)) + " preprocessor"; }
inline std::string postSection(int physics) { return std::string(physicsName(physics)) + " postprocessor"; }
inline const char *kGeneral = "general";
inline const char *kScripting = "scripting";

inline bool disabled()
{
    const char *v = std::getenv("FEMM_NO_PREFS");
    return v && *v && std::strcmp(v, "0") != 0;
}

inline std::string filePath()
{
    const std::string dir = userDataDir();
    return dir.empty() ? std::string() : dir + "preferences.cfg";
}

// The whole file, in order: sections in the order first seen, keys in the
// order first seen within each. Order is kept so a hand-edited file keeps its
// shape when the dialog writes it back.
struct Store {
    std::vector<std::pair<std::string, std::vector<std::pair<std::string, std::string>>>> sections;
    bool loaded = false;

    std::vector<std::pair<std::string, std::string>> *find(const std::string &section)
    {
        for (auto &s : sections)
            if (s.first == section) return &s.second;
        return nullptr;
    }
    const std::string *value(const std::string &section, const std::string &key)
    {
        auto *s = find(section);
        if (!s) return nullptr;
        for (auto &kv : *s)
            if (kv.first == key) return &kv.second;
        return nullptr;
    }
    void set(const std::string &section, const std::string &key, const std::string &val)
    {
        auto *s = find(section);
        if (!s) {
            sections.push_back({section, {}});
            s = &sections.back().second;
        }
        for (auto &kv : *s)
            if (kv.first == key) { kv.second = val; return; }
        s->push_back({key, val});
    }
};

inline std::string trim(const std::string &s)
{
    size_t a = 0, b = s.size();
    while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n')) a++;
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n')) b--;
    return s.substr(a, b - a);
}

inline void parse(Store &st, FILE *fp)
{
    std::string section;
    char buf[4096];
    while (std::fgets(buf, sizeof(buf), fp)) {
        std::string line = trim(buf);
        if (line.empty() || line[0] == ';') continue;
        if (line[0] == '[') {
            const size_t e = line.find(']');
            if (e != std::string::npos) section = trim(line.substr(1, e - 1));
            continue;
        }
        if (line[0] != '<') continue;
        const size_t e = line.find('>');
        const size_t eq = line.find('=', e == std::string::npos ? 0 : e);
        if (e == std::string::npos || eq == std::string::npos) continue;
        st.set(section, trim(line.substr(1, e - 1)), trim(line.substr(eq + 1)));
    }
}

// The process's one copy, read from disk on first use.
inline Store &store()
{
    static Store st;
    if (!st.loaded) {
        st.loaded = true;
        if (!disabled()) {
            const std::string p = filePath();
            if (!p.empty()) {
                if (FILE *fp = femm_fopen(p, "r")) {
                    parse(st, fp);
                    std::fclose(fp);
                }
            }
        }
    }
    return st;
}

// Re-read the file, for a program that has been running while another one
// saved it.
inline void reload()
{
    Store &st = store();
    st.sections.clear();
    st.loaded = false;
    store();
}

inline std::string getString(const std::string &section, const std::string &key, const std::string &def)
{
    const std::string *v = store().value(section, key);
    return v ? *v : def;
}
inline double getDouble(const std::string &section, const std::string &key, double def)
{
    const std::string *v = store().value(section, key);
    if (!v || v->empty()) return def;
    char *end = nullptr;
    const double d = std::strtod(v->c_str(), &end);
    return (end && end != v->c_str()) ? d : def;
}
inline int getInt(const std::string &section, const std::string &key, int def)
{
    return (int)getDouble(section, key, (double)def);
}
inline bool getBool(const std::string &section, const std::string &key, bool def)
{
    const std::string *v = store().value(section, key);
    if (!v || v->empty()) return def;
    if (*v == "true" || *v == "yes" || *v == "on") return true;
    if (*v == "false" || *v == "no" || *v == "off") return false;
    return getDouble(section, key, def ? 1.0 : 0.0) != 0.0;
}

inline void setString(const std::string &section, const std::string &key, const std::string &val)
{
    store().set(section, key, val);
}
inline void setDouble(const std::string &section, const std::string &key, double val)
{
    char b[64];
    std::snprintf(b, sizeof(b), "%.15g", val);
    store().set(section, key, b);
}
inline void setInt(const std::string &section, const std::string &key, int val)
{
    store().set(section, key, std::to_string(val));
}
inline void setBool(const std::string &section, const std::string &key, bool val)
{
    store().set(section, key, val ? "1" : "0");
}

// Write the whole store. The file is written beside its final name and then
// put in place in one step, so a crash or a second program reading at the
// same moment never sees half a file. Returns false (and leaves any existing
// file alone) when it cannot write; with FEMM_NO_PREFS it writes nothing.
inline bool save()
{
    if (disabled()) return false;
    const std::string p = filePath();
    if (p.empty()) return false;
    std::error_code ec;
    std::filesystem::create_directories(femm_path(userDataDir()), ec);
    const std::string tmp = p + ".new";
    FILE *fp = femm_fopen(tmp, "w");
    if (!fp) return false;
    std::fprintf(fp, "; femm-qt preferences, read by femm_gui and femm_headless alike.\n"
                     "; Written by Edit > Preferences; may be edited by hand.\n");
    for (const auto &s : store().sections) {
        if (s.second.empty()) continue;
        std::fprintf(fp, "\n[%s]\n", s.first.c_str());
        for (const auto &kv : s.second)
            std::fprintf(fp, "<%s> = %s\n", kv.first.c_str(), kv.second.c_str());
    }
    const bool ok = (std::fflush(fp) == 0);
    std::fclose(fp);
    if (!ok) { std::filesystem::remove(femm_path(tmp), ec); return false; }
    // retried while OneDrive or a scanner holds the file (femm_fs_retry)
    femm_fs_retry([&](std::error_code &e) { std::filesystem::rename(femm_path(tmp), femm_path(p), e); }, ec);
    if (ec) { std::filesystem::remove(femm_path(tmp), ec); return false; }
    return true;
}

// ---- The built-in defaults of the settings that change computed numbers ----
// One place, so the GUI's dialog and the documents agree on what "not set"
// means.
inline constexpr bool kSmooth = true;
inline constexpr bool kShiftH = true;

// ---- Applying them -------------------------------------------------------
// A solution's settings, called at the end of each results document's
// OpenDocument. Templated so this header needs none of the document classes.
template <class ResultsDocT>
void applyToSolution(ResultsDocT &doc, int physics)
{
    const std::string s = postSection(physics);
    doc.Smooth = getBool(s, "Smooth", kSmooth);
}

// A new document's starting problem definition, called by newdocument(): the
// one place every new document is made, whether the GUI's File > New or a
// script asked for it. A key that is absent leaves the document's own default.
template <class DocT>
void applyToNewDocument(DocT &doc, int physics)
{
    const std::string s = preSection(physics);
    doc.LengthUnits = getInt(s, "LengthUnits", doc.LengthUnits);
    doc.ProblemType = getInt(s, "ProblemType", doc.ProblemType);
    doc.Precision = getDouble(s, "Precision", doc.Precision);
    doc.MinAngle = getDouble(s, "MinAngle", doc.MinAngle);
    doc.Depth = getDouble(s, "Depth", doc.Depth);
    doc.SmartMesh = getBool(s, "SmartMesh", doc.SmartMesh != 0) ? 1 : 0;
}

} // namespace femmprefs
