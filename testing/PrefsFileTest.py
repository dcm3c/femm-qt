# PrefsFileTest.py -- the preferences that change computed numbers are read
# from one file by femm_gui and femm_headless alike, so a script gives the same
# answer in either (CPython; drives femm_headless and femm_gui).
#
# Before November 2026 the preferences lived in Qt's settings store, which
# femm_headless cannot read, and the GUI applied some of them (the line-
# integral sample count, smoothing) only to interactive commands. A script
# could therefore get one number headless and another in the GUI (found
# through a femm group report, November 2026, on a heat-flow model with a
# 1.5 mm aluminium strip).
#
# Now the settings are in userDataDir()/preferences.cfg (libfemm/femm_prefs.h),
# applied when a document is created and when a solution is loaded. (The
# sample count is gone altogether: line integrals are exact element by
# element, LineIntegralExactTest.py.) This test points both programs at a
# scratch user directory and checks, on a generated model of the same kind (a
# vertical 1.5 mm strip of k = 230 in k = 0.03 insulation, heat flowing
# vertically, a horizontal cut across it):
#
#   1. no file: the built-in default (smoothing on);
#   2. a file turning smoothing off, headless (the line integral across this
#      cut is the same either way, exactly integrated; check 6 tells them
#      apart);
#   3. the same file, the GUI running the same script: the SAME value;
#   4. FEMM_NO_PREFS=1 with that file present: the built-in default again;
#   5. new-document defaults from the file reach a script's newdocument() in
#      both programs (heat flow preprocessor: length units, depth);
#   6. smoothing off in the file reaches a loaded solution in both programs
#      (the heat flux at a point between nodes changes; T is interpolated
#      the same way either way);
#   7. both programs leave the file as it was.
#
# Usage:  python3 PrefsFileTest.py [femm_headless] [femm_gui]
# The GUI half is skipped if femm_gui is missing. Runs from testing/; writes
# and removes pft_tmp* scratch files and a pft_user scratch directory.
# Exits nonzero on any violation.

import os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
def _default_engine(name):
    b = os.path.join(HERE, "..", "build", "bin")
    loose = os.path.join(b, name + (".exe" if os.name == "nt" else ""))
    bundled = os.path.join(b, "femm_gui.app", "Contents", "MacOS", name)
    return bundled if not os.path.exists(loose) and os.path.exists(bundled) else loose

BIN = sys.argv[1] if len(sys.argv) > 1 else _default_engine("femm_headless")
GUI = sys.argv[2] if len(sys.argv) > 2 else _default_engine("femm_gui")
BASE = os.path.join(HERE, "pft_tmp").replace("\\", "/")
USER = os.path.join(HERE, "pft_user")
PORT = 48127


def prefs_dir(user):
    """Where femm_prefs.h looks, for a given fake home (user_paths.h)."""
    if os.name == "nt":
        return os.path.join(user, "FEMM")                         # %APPDATA%/FEMM
    if sys.platform == "darwin":
        return os.path.join(user, "Library", "Application Support", "FEMM")
    return os.path.join(user, "FEMM")                             # $XDG_DATA_HOME/FEMM


def env_for(user, noprefs=False):
    e = dict(os.environ)
    e.pop("FEMM_NO_PREFS", None)
    if noprefs:
        e["FEMM_NO_PREFS"] = "1"
    if os.name == "nt":
        e["APPDATA"] = user
    elif sys.platform == "darwin":
        e["HOME"] = user
    else:
        e["XDG_DATA_HOME"] = user
        e["XDG_CONFIG_HOME"] = user   # Qt's own store (Recent Files) too
    return e


# The GUI run adds its file to Recent Files, which Qt keeps in its own store:
# redirected above on Linux (XDG_CONFIG_HOME) and macOS (HOME), but on
# Windows it is the registry, which no environment variable moves. There the
# list is saved before the GUI run and put back after, so the suite does not
# leave a deleted scratch file at the top of the tester's real list (the
# Ubuntu release-5.0 pass, 27 Nov 2026, found it on Linux).
_QT_KEY = r"Software\FEMM\FEMM"


def save_recent():
    if os.name != "nt":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _QT_KEY) as k:
            return winreg.QueryValueEx(k, "recentFiles")       # (value, type)
    except OSError:
        return ()                                               # absent


def restore_recent(saved):
    if saved is None:
        return
    import winreg
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _QT_KEY) as k:
            if saved == ():
                try:
                    winreg.DeleteValue(k, "recentFiles")
                except OSError:
                    pass
            else:
                winreg.SetValueEx(k, "recentFiles", 0, saved[1], saved[0])
    except OSError:
        pass


# Build, solve, and measure. Results go to a file so the GUI half (whose print
# does not reach a pipe) reports the same way.
SCRIPT = r'''
import io
def out(*v):
    f = io.open("%(base)s_%(tag)s.txt", "a")
    f.write(" ".join(str(x) for x in v) + "\n")
    f.close()

W, H, X0, T = 0.5, 0.05, 0.2003, 0.0015
newdocument(2)
hi_probdef("meters", "planar", 1e-8, 1, 30)
hi_addmaterial("ins", 0.03, 0.03, 0)
hi_addmaterial("alu", 230, 230, 0)
hi_addboundprop("hot", 0, 20, 0, 0, 0, 0)
hi_addboundprop("cold", 0, 0, 0, 0, 0, 0)
for (x, y) in ((0, 0), (X0, 0), (X0 + T, 0), (W, 0), (W, H), (X0 + T, H), (X0, H), (0, H)):
    hi_addnode(x, y)
for (a, b) in (((0, 0), (X0, 0)), ((X0, 0), (X0 + T, 0)), ((X0 + T, 0), (W, 0)), ((W, 0), (W, H)),
               ((W, H), (X0 + T, H)), ((X0 + T, H), (X0, H)), ((X0, H), (0, H)), ((0, H), (0, 0)),
               ((X0, 0), (X0, H)), ((X0 + T, 0), (X0 + T, H))):
    hi_addsegment(a[0], a[1], b[0], b[1])
for (x, name) in ((0.1, "cold"), (X0 + T / 2, "cold"), (0.35, "cold")):
    hi_selectsegment(x, 0)
    hi_setsegmentprop(name, 0, 1, 0, 0, "<None>")
    hi_clearselected()
    hi_selectsegment(x, H)
    hi_setsegmentprop("hot", 0, 1, 0, 0, "<None>")
    hi_clearselected()
for (x, m, sz) in ((0.1, "ins", 0.004), (X0 + T / 2, "alu", 0.0005), (0.35, "ins", 0.004)):
    hi_addblocklabel(x, H / 2)
    hi_selectlabel(x, H / 2)
    hi_setblockprop(m, 0, sz, 0)
    hi_clearselected()
hi_saveas("%(base)s_%(tag)s.feh")
hi_analyze(1)
hi_loadsolution()
ho_clearcontour()
ho_addcontour(1e-6, H / 2)
ho_addcontour(W - 1e-6, H / 2)
out("FN", ho_lineintegral(1)[0])
out("PV", ho_getpointvalues(X0 + T / 2 + 0.00031, H * 0.37)[2])   # F_y: smoothing changes the flux, not T
ho_close()
hi_close()

# a fresh document with nothing set: its defaults are the preferences'
newdocument(2)
hi_saveas("%(base)s_%(tag)s_new.feh")
hi_close()
out("DONE", 1)
%(quit)s
'''


def read_new_defaults(path):
    units = depth = None
    for ln in open(path):
        k = ln.split("=")[0].strip().lower()
        if k == "[lengthunits]":
            units = ln.split("=")[1].strip()
        if k == "[depth]":
            depth = float(ln.split("=")[1])
    return units, depth


def run(prog, tag, user, noprefs=False, gui=False):
    for f in os.listdir(HERE):
        if f.startswith("pft_tmp_%s" % tag):
            os.remove(os.path.join(HERE, f))
    path = BASE + "_%s.py" % tag
    with open(path, "w") as f:
        f.write(SCRIPT % {"base": BASE, "tag": tag, "quit": "quit()" if gui else ""})
    args = [prog, "-port", str(PORT), "-run", path] if gui else [prog, "--port", str(PORT), "-run", path]
    try:
        subprocess.run(args, env=env_for(user, noprefs), capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        return None
    res = {}
    try:
        for ln in open(BASE + "_%s.txt" % tag):
            w = ln.split()
            res[w[0]] = w[1:]
    except OSError:
        return None
    if "DONE" not in res:
        return None
    units, depth = read_new_defaults(BASE + "_%s_new.feh" % tag)
    return {"fn": float(res["FN"][0]), "pv": float(res["PV"][0]), "units": units, "depth": depth}


def main():
    fails = []
    shutil.rmtree(USER, ignore_errors=True)
    os.makedirs(prefs_dir(USER))
    cfg = os.path.join(prefs_dir(USER), "preferences.cfg")

    base = run(BIN, "a", USER)                                   # 1. no file
    if base is None:
        print("STOPPED: the headless run did not finish")
        sys.exit(1)

    text = ("; written by PrefsFileTest.py\n"
            "[heat flow postprocessor]\n<Smooth> = 0\n\n"
            "[heat flow preprocessor]\n<LengthUnits> = 0\n<Depth> = 2.5\n")
    with open(cfg, "w") as f:
        f.write(text)
    head = run(BIN, "b", USER)                                   # 2. smoothing off, headless
    nopr = run(BIN, "c", USER, noprefs=True)                     # 4. ignored
    gui = None
    if os.path.exists(GUI):
        saved = save_recent()
        try:
            gui = run(GUI, "d", USER, gui=True)                  # 3. smoothing off, GUI
        finally:
            restore_recent(saved)
        if gui is None:
            fails.append("the GUI run of the script did not finish")

    print("  no file: F.n %.5f W/m   file turns smoothing off: %.5f   ignored (FEMM_NO_PREFS): %.5f   GUI with file: %s"
          % (base["fn"], head["fn"] if head else float("nan"), nopr["fn"] if nopr else float("nan"),
             "%.5f" % gui["fn"] if gui else "skipped"))

    if head is None or nopr is None:
        fails.append("a headless run did not finish")
    else:
        if abs(nopr["fn"] - base["fn"]) > 1e-9 * abs(base["fn"]):
            fails.append("with FEMM_NO_PREFS the line integral was %g, not the built-in default's %g" % (nopr["fn"], base["fn"]))
        if head["pv"] == base["pv"]:
            fails.append("smoothing off in the file did not change a point value (%g)" % head["pv"])
        if (head["units"], head["depth"]) != ("inches", 2.5):
            fails.append("new document headless: units %s, depth %s; the file says inches and 2.5" % (head["units"], head["depth"]))
        if (base["units"], base["depth"]) != ("millimeters", 1.0):
            fails.append("new document with no file: units %s, depth %s; the built-in defaults are millimeters and 1"
                         % (base["units"], base["depth"]))
        if (nopr["units"], nopr["depth"]) != (base["units"], base["depth"]):
            fails.append("new document with FEMM_NO_PREFS: %s %s, not the built-in %s %s"
                         % (nopr["units"], nopr["depth"], base["units"], base["depth"]))
    if gui is not None and head is not None:
        for k in ("fn", "pv", "units", "depth"):
            if gui[k] != head[k]:
                fails.append("GUI and headless disagree on %s with the same preferences file: %r against %r"
                             % (k, gui[k], head[k]))
    with open(cfg) as f:
        if f.read() != text:
            fails.append("running a script changed the preferences file")

    for f in os.listdir(HERE):
        if f.startswith("pft_tmp"):
            try:
                os.remove(os.path.join(HERE, f))
            except OSError:
                pass
    shutil.rmtree(USER, ignore_errors=True)
    if fails:
        for f in fails:
            print("  VIOLATION: " + f)
        print("PREFERENCES FILE CHECK FAILED: %d case(s)" % len(fails))
        sys.exit(1)
    print("preferences file: read alike by headless%s; smoothing off %.4f, on %.4f W/m; FEMM_NO_PREFS honoured"
          % (" and the GUI" if gui else "", head["fn"], base["fn"]))


if __name__ == "__main__":
    main()
