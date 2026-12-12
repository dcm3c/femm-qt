# Run every regression suite. Portable: no absolute paths, so this works from
# a checkout anywhere and on any platform.
#
#     bash _verify_all.sh
#
# Two path forms are in play on Windows and they are not interchangeable. This
# script runs under Git Bash, which speaks /c/..., while the femm binaries are
# native Windows programs that need C:/... -- `pwd -W` is what converts, and it
# simply fails on macOS and Linux, where `pwd` is already right. Getting this
# wrong is silent: the binary starts and then cannot find the script it was
# handed.
cd "$(dirname "$0")" || exit 1


# The CPython that runs the Python rows is also the REFERENCE several of them
# compare against (its complex arithmetic, numpy and scipy): since 27 Nov 2026
# that is CPython >= 3.14 (C11 Annex G mixed real/complex arithmetic, which the
# engine follows), numpy 2.5 and scipy >= 1.18. FEMM_SUITE_PYTHON names it
# when the python3 on PATH is older; rows whose reference is too old SKIP and
# say which version they need.
if [ -n "$FEMM_SUITE_PYTHON" ]; then
    python3() { "$FEMM_SUITE_PYTHON" "$@"; }
fi
# Built-in defaults only: the user's preferences file (libfemm/femm_prefs.h)
# must not change what the suites compute. Inherited by every engine the
# rows start. PrefsFileTest.py clears it for its own children.
export FEMM_NO_PREFS=1
T=$(pwd -W 2>/dev/null || pwd)                  # this directory, as femm sees it

# The build tree, likewise in both forms. FEMM_BUILD overrides for an
# out-of-source build.
BUILD=${FEMM_BUILD:-../build}
if [ ! -d "$BUILD/bin" ]; then
    echo "no build at $BUILD/bin -- build first, or set FEMM_BUILD"
    exit 1
fi
BIN=$(cd "$BUILD/bin" && (pwd -W 2>/dev/null || pwd))

X=""
[ -x "$BUILD/bin/femm_headless.exe" ] && X=".exe"
B="$BIN/femm_headless$X"
FKN="$BIN/fkn$X"

# macOS ships everything inside femm_gui.app, and the bundle is what a user
# runs -- so the suite exercises the copies in Contents/MacOS/, not the loose
# build outputs in bin/. They are the same binaries, but not the same exeDir(),
# and exeDir() is where the solvers, bin/python, the PyBridge worker and the
# material libraries are all resolved from. Testing bin/ tests a layout nobody
# ships.
#
# The .app directory is NOT evidence the bundle is usable: gui/CMakeLists.txt
# sets MACOSX_BUNDLE, so CMake creates it at link time and a bare `ninja` leaves
# it holding only femm_gui. macos_build.sh is what copies the solvers and
# femm_headless in. So test for one of those, and say so out loud when it is
# missing rather than quietly falling back to the copies that do not ship.
APPBIN="$BIN/femm_gui.app/Contents/MacOS"
if [ -d "$BUILD/bin/femm_gui.app" ]; then
    GUI="$APPBIN/femm_gui"
    if [ -x "$BUILD/bin/femm_gui.app/Contents/MacOS/femm_headless" ]; then
        B="$APPBIN/femm_headless"
        FKN="$APPBIN/fkn"
        # femm_gui is linked straight into the bundle by CMake (MACOSX_BUNDLE),
        # so it is always current after a build. Everything else in there was
        # COPIED by macos_build.sh. If femm_gui is the newer of the two, someone
        # ran `ninja` without reassembling and the suite is about to test stale
        # binaries -- which it cannot otherwise tell, since they exist and run.
        if [ "$BUILD/bin/femm_gui.app/Contents/MacOS/femm_gui" -nt \
             "$BUILD/bin/femm_gui.app/Contents/MacOS/femm_headless" ]; then
            echo "STALE: femm_gui is newer than the copies inside femm_gui.app."
            echo "       Run ./macos_build.sh; ninja alone does not"
            echo "       reassemble the bundle, and these rows would test the"
            echo "       previous build."
            exit 1
        fi
    else
        echo "NOTE: femm_gui.app holds no femm_headless -- run ./macos_build.sh"
        echo "      to assemble it. Falling back to bin/, which is NOT the"
        echo "      layout that ships."
    fi
else
    GUI="$BIN/femm_gui$X"
fi

if [ ! -x "$B" ]; then
    echo "no femm_headless at $B -- build first"
    exit 1
fi

# The status-line filter is ANCHORED (^) on purpose. femm_headless writes its
# status to stderr and script output to stdout, and these rows merge the two
# with 2>&1 -- so if a status line were ever to land mid-line, an unanchored
# pattern would delete the whole joined line, taking a line of real output with
# it and leaving the line COUNT intact. That is not hypothetical: it happened
# on Ubuntu, and it turned a perfect run into "torque = 47595" via
#     torque = 0.38579Script complete, exiting.   <- deleted, prefix and all
#     47595 0                                     <- kept, looks like a number
# The cause is fixed (setvbuf in ipc/headless_main.cpp), but anchoring is what
# makes a recurrence LOUD -- the joined line survives the filter and the row
# fails on structure instead of quietly reporting a wrong value.

# Scratch files go beside the goldens, not in /tmp: a couple of the comparers
# read them back by relative name.
TMP=${TMPDIR:-/tmp}

# --- Did a row fail, and say so loudly if it did ------------------------
#
# This exists because a macOS pass was read as GREEN while FQReference was
# failing, and neither the row nor the script's exit status contradicted it.
# Two separate defects, both of which had been here from the start:
#
#   * every bare row printed `... | tail -1`, and a comparator does not have to
#     put its verdict last. FQReferenceCompare.py prints "REFERENCE CHECK
#     FAILED: N suite(s) exceed the budget" and then lists the offenders, so
#     tail -1 kept the TWELFTH violation -- a plausible number, visually
#     indistinguishable from a pass.
#   * the script ended with `echo "ALL DONE"`, so its exit status was echo's:
#     zero however many rows had failed. No caller could tell.
#
# 50b7a36 fixed exactly the first of these for inproc() and did not carry it to
# the other two row shapes. This carries it to all of them.
#
# Two signals, because neither covers everything: the comparator's exit status
# (only 30 of the 65 scripts here call sys.exit, but FQReferenceCompare is one)
# and a scan for failure markers. The markers are deliberately CASE-SENSITIVE --
# RunScriptSize's passing verdict contains the words "used to fail" -- and were
# checked against a full green run, where they match nothing.
#
# One row is EXPECTED to fail, on one platform, and has been since long before
# any of this. Saying so here is not a way of hiding it: it is reported, with
# the reason, on every run. What it must not do is colour the exit status --
# otherwise macOS ends every single run red, and a permanent red is worth
# exactly nothing. Training a reader to skip past a failing row is how the
# misreading that prompted all of this happened in the first place.
#
# An expected failure that starts PASSING is also reported, because that means
# the platform's arithmetic has changed and somebody should want to know.
expected_fail(){ # label
  [ "$(uname -s 2>/dev/null)" = "Darwin" ] && [ "$1" = "FQReference" ]
}
#
# The reason is one line because it goes in a headline; the long version --
# clang contracts on arm64, FMA changes the MESH rather than the last digits,
# and every budget in the comparator assumes both runs meshed identically -- is
# in FQReferenceCompare.py from line 60, along with the 2026-08-19 decision that
# FMA stays on. Do not turn it off to make this green.
expected_why(){ # label
  echo "expected on macOS: FMA changes the mesh -- FQReferenceCompare.py:60"
}

FAILED_ROWS=""
ROW_BAD=0

# Decide, and record. Printing is left to the caller, because a failing row
# wants a different headline from a passing one.
row_verdict(){ # label rc output
  ROW_BAD=0
  [ "$2" -ne 0 ] && ROW_BAD=1
  case "$3" in
    *FAIL*|*"Script error"*|*SHORT:*|*PROBEFAIL*) ROW_BAD=1 ;;
  esac
  printf '%s\n' "$3" | grep -qE '[1-9][0-9]* flagged' && ROW_BAD=1
  if expected_fail "$1"; then
      # 2 means "failed, and that is the documented outcome here"; 3 means the
      # documented outcome stopped happening. Neither touches FAILED_ROWS.
      [ "$ROW_BAD" -eq 1 ] && ROW_BAD=2 || ROW_BAD=3
  elif [ "$ROW_BAD" -eq 1 ]; then
      FAILED_ROWS="$FAILED_ROWS $1"
  fi
  return 0
}

# The whole tail, not one line: the verdict is in there somewhere and the point
# of all this is that we cannot predict where.
row_detail(){ printf '%s\n' "$1" | tail -25 | sed 's/^/    | /'; }

run(){ # test compare golden fq
  $B -run "$T/$1" > "$TMP/$4.raw" 2>&1
  grep -vE "^(FEMM headless|IPC:|Executing:|Script complete)" "$TMP/$4.raw" > "$4"
  printf "%-26s " "${1%.py}:"
  out=$(python3 "$2" "$3" "$4" 2>&1); rc=$?
  row_verdict "${1%.py}" "$rc" "$out"
  case "$ROW_BAD" in
    1) echo "FAILED"; row_detail "$out" ;;
    2) echo "FAILED ($(expected_why))"; row_detail "$out" ;;
    3) echo "PASSED -- but it is documented to FAIL here; see FQReferenceCompare.py"
       printf '%s\n' "$out" | head -1 ;;
    *) printf '%s\n' "$out" | head -1 ;;
  esac
}

# A row driven by a python comparer rather than by the engine directly. Was a
# bare `python3 X.py | tail -1` at each call site; that is what discarded the
# FQReference verdict.
pyrow(){ # label command...
  _label=$1; shift
  printf "%-26s " "$_label:"
  out=$("$@" 2>&1); rc=$?
  row_verdict "$_label" "$rc" "$out"
  case "$ROW_BAD" in
    1) echo "FAILED"; row_detail "$out" ;;
    2) echo "FAILED ($(expected_why))"; row_detail "$out" ;;
    3) echo "PASSED -- but it is documented to FAIL here; see FQReferenceCompare.py"
       printf '%s\n' "$out" | tail -1 ;;
    *) printf '%s\n' "$out" | tail -1 ;;
  esac
}

# Runs inside the interpreter rather than driving it, so it needs no comparer.
inproc(){ # script label
  printf "%-26s " "$2:"
  # The engine's own exit status counts. It used to be dropped (row_verdict
  # was handed a literal 0), so a suite that SEGFAULTED printed nothing, had
  # no failure marker to find, and read as green -- which is precisely how a
  # use-after-free shows up half the time (ListdirGcTest on the unfixed
  # converter: three crashes in six runs). Captured through a file because
  # the status of a command substitution's pipeline is not otherwise ours.
  out=$($B -run "$T/$1" 2>&1; echo "$?" > "$TMP/inproc.rc")
  rc=$(cat "$TMP/inproc.rc" 2>/dev/null || echo 1)
  out=$(printf "%s\n" "$out" | grep -vE "^(FEMM headless|IPC:|Executing:|Script complete)")
  [ "$rc" -ne 0 ] && out=$(printf "%s\nengine exited with status %s\n" "$out" "$rc")
  last=$(printf "%s\n" "$out" | tail -1)
  printf "%s\n" "$last"
  # A suite that dies says WHY on the lines ABOVE its last one -- and tail -1
  # threw exactly those away. A red row on a remote machine then read only
  # "Script error: 1", which costs a round trip to the machine under test
  # before the real diagnosis can even start.
  row_verdict "$2" "$rc" "$out"
  if [ "$ROW_BAD" -eq 1 ]; then
      row_detail "$out"
  fi
}

run MOBlockIntegralTest.py   MOBlockIntegralCompare.py   OF_result.txt      fq_result.txt
run ElecBlockIntegralTest.py EOBlockIntegralCompare.py   OF_elec_result.txt fq_elec_result.txt
run HeatBlockIntegralTest.py HeatBlockIntegralCompare.py OF_heat_result.txt fq_heat_result.txt
run CurrBlockIntegralTest.py CurrBlockIntegralCompare.py OF_curr_result.txt fq_curr_result.txt
run MOLineIntegralTest.py    MOLineIntegralCompare.py    OF_line_result.txt  fq_line_result.txt
run EOLineIntegralTest.py    EOLineIntegralCompare.py    OF_eline_result.txt fq_eline_result.txt
run CILineIntegralTest.py    CILineIntegralCompare.py    OF_iline_result.txt fq_iline_result.txt
run HILineIntegralTest.py    HILineIntegralCompare.py    OF_hline_result.txt fq_hline_result.txt
run MOGapIntegralTest.py     MOGapIntegralCompare.py     OF_gap_result.txt   fq_gap_result.txt
run MOCircuitPropTest.py     MOCircuitPropCompare.py     OF_circ_result.txt  fq_circ_result.txt
run EOCondPropTest.py        CondPropCompare.py          OF_eic_result.txt   fq_eic_result.txt
run COCondPropTest.py        CondPropCompare.py          OF_cic_result.txt   fq_cic_result.txt
run HOCondPropTest.py        CondPropCompare.py          OF_hic_result.txt   fq_hic_result.txt
run MOPointValueTest.py      MOPointValueCompare.py      OF_pv_result.txt    fq_pv_result.txt
run MOBHCurveTest.py         MOBHCurveCompare.py         OF_bh_result.txt    fq_bh_result.txt
run EOPointValueTest.py      ScalarPointValueCompare.py  OF_eopv_result.txt  fq_eopv_result.txt
run COPointValueTest.py      ScalarPointValueCompare.py  OF_copv_result.txt  fq_copv_result.txt
run HOPointValueTest.py      ScalarPointValueCompare.py  OF_hopv_result.txt  fq_hopv_result.txt

pyrow FluxConstraint python3 FluxConstraintTest.py "$B"
pyrow HeadlessVerbose python3 HeadlessVerboseTest.py "$B"
# *_addarc clears the selection, as FEMM 4.2's does: a script that sets each
# new label in a loop without clearing keeps each label's own properties.
pyrow AddArcSelection python3 AddArcSelectionTest.py "$B"
# An engine copied away from its solvers names the solver it cannot find
# (was "error code 32512" on macOS/Linux, "-1" on Windows).
pyrow SolverMissing python3 SolverMissingTest.py "$B"
# Floats to text and back in scripts print and read exactly as CPython does
# (MicroPython patch 10: the digits come from the C library on every platform).
pyrow FloatText python3 FloatTextTest.py "$B"
# Scripts' numpy against CPython numpy: integer-array, mask and None indexing
# and assignment (ulab), the array methods, unique, searchsorted, round,
# concatenate, logical_* (proxy). SKIPs without numpy.
pyrow NumpyAdditions python3 NumpyAdditionsTest.py "$B"
# The numpy/scipy proxy runs in a namespace of its own (29 Nov 2026): numpy
# and scipy calls answer the same with every one of the proxy's top-level
# names (read from py_init_script.cpp) bound by the script, and none of them
# is a script's global. Before, a script's own _dtname broke numpy.
pyrow ProxyNamespace python3 ProxyNamespaceTest.py "$B"
# Every binary operator over every pair of ulab's dtypes (and Python scalars),
# by value against CPython numpy: a kernel naming an operand's C type wrongly
# is wrong for one pair only. SKIPs without numpy.
pyrow DtypeMatrix python3 DtypeMatrixTest.py "$B"
# scipy as scripts see it (pyfemmlib/scipy, xsf in libfemm/py_special.cpp):
# 1020 calls across optimize, integrate, interpolate, linalg, signal, special
# and constants, by value against CPython scipy; KNOWN lists what is refused
# or differs on purpose. SKIPs without numpy and scipy.
pyrow Scipy python3 ScipyTest.py "$B"
# scipy.fft: scipy's names over numpy.fft, case by case against CPython's.
pyrow ScipyFft python3 ScipyFftTest.py "$B"
# dct/dst: against CPython's scipy, FFTW's and MATLAB's results, scipy's own tests.
pyrow ScipyDct python3 ScipyDctTest.py "$B"
# Scripts' scipy.special against scipy's own reference data (Boost.Math, GSL,
# scipy's local sets; scipy/special/tests/test_data.py, read from the reference
# Python's scipy), with scipy's tolerances: values independent of xsf, which
# the Scipy row shares with CPython's scipy. SKIPs without scipy.
pyrow SpecialData python3 SpecialDataTest.py "$B"
# Scripts' root finders on scipy's own hard problems (Alefeld-Potra-Shi,
# Chandrupatla, complex; scipy/optimize/_tstutils.py read from the reference
# Python's scipy), run and judged as scipy's test_zeros runs them; fails only
# where CPython's scipy solves a problem the engine does not.
pyrow RootProblems python3 RootProblemsTest.py "$B"
# Scripts' curve_fit on NIST's 27 certified nonlinear regression problems
# (testing/nist_strd/), from both starting points, scored in certified digits;
# fails only where CPython's scipy reaches 4 digits and the engine does not.
pyrow FitReference python3 FitReferenceTest.py "$B"
# String methods and str() of subclasses against CPython: ljust, rjust,
# center, zfill (MicroPython patch 16), partition, splitlines, __name__
# (mpconfigport.h), str() of a dict/list subclass with __repr__ (patch 17).
pyrow StrMethods python3 StrMethodsTest.py "$B"
# The math functions MicroPython lacks (patch 18: hypot, dist, fsum, prod,
# sumprod, fma, nextafter, ulp, the integer functions, math.integer, ...)
# against CPython: exact where defined exactly, 1 ulp for cbrt/exp2/log1p.
pyrow MathFunctions python3 MathFunctionsTest.py "$B"
# CPython's own test_math and test_cmath (testing/cpython_math, v3.15.0):
# every call they make recorded under the reference Python and replayed in
# the engine (all that raise, up to 2000 more per function): CPython's
# exception classes (patch 21's overflow/domain rules, cmath raising as
# CPython's), its ints and bools exactly, floats within 5 ulp.
pyrow CPythonMath python3 CPythonMathTest.py "$B"
# float.hex/fromhex/as_integer_ratio/is_integer/from_number, int's
# bit_length/bit_count/numerator/denominator, bool's int attributes
# (patch 21), answer for answer with the reference Python.
pyrow NumericMethods python3 NumericMethodsTest.py "$B"
# CPython's own test_builtin, test_float, test_format and test_strtod: their
# calls of the builtins, %-formatting, format specs and float() of text,
# recorded (cpython_builtins/) and replayed against the reference Python
# (patch 22): values to the bit, exception classes, 14 known cases named.
pyrow CPythonBuiltins python3 CPythonBuiltinsTest.py "$B"
# json against the calls CPython's own test_json makes (JSON_checker's documents among them).
pyrow CPythonJson python3 CPythonJsonTest.py "$B"
# time against the calls CPython's own test_strptime and test_time make.
pyrow CPythonTime python3 CPythonTimeTest.py "$B"
# glob against CPython on a fixture: separators, **, root_dir, include_hidden, bytes.
pyrow Glob python3 GlobTest.py "$B"
# str.encode/bytes.decode against CPython: four codecs, every error handler (patch 25).
pyrow Codecs python3 CodecsTest.py "$B"
# print() and the console's echo as CPython's (they were femm's: %.14g, no
# parentheses on a complex, a tab, true/false), and the count/index getters
# returning ints in all four physics (they returned floats, from Lua).
pyrow CPythonPrint python3 CPythonPrintTest.py "$B"
# + - * / mixing real and complex, arrays and scalars, against CPython's own
# scalar arithmetic element by element (signed zeros, infinities, nans): the
# engine follows CPython 3.14+, not numpy's promotion (ulab item 46).
pyrow MixedComplex python3 MixedComplexTest.py "$B"
# Complex numbers as text: repr/str exactly CPython's (patch 20), print() and
# numpy arrays in femm's and ulab's layouts with CPython's signs of zero.
pyrow ComplexText python3 ComplexTextTest.py "$B"
# A previous solution that cannot be loaded is exit code 3 in fkn and hsolv
# alike (fkn said 2), as the manual's table of solver exit codes has it.
pyrow PrevSolutionExit python3 PrevSolutionExitTest.py "$B"
# A floating conductor (a given total charge, current, heat flow) beside a
# fixed one, meshed coarser than the gap between them (a femm group report,
# 27 Nov 2026): electrostatics, current flow, heat.
pyrow FloatingConductor python3 FloatingConductorTest.py "$B"
# sin, cos and tan are openlibm's (third_party/openlibm, linked into every
# executable): the same bits on every platform for 19 hard arguments (1e22,
# 1e300, next to multiples of pi/2), in math, numpy and cmath alike.
pyrow TrigLibm python3 TrigLibmTest.py "$B"
# A Litz coil in a parallel circuit (no solid block, so the voltage comes from
# the field) reports the voltage it reports in a one-turn series circuit, and
# Re(V I*)/2 equals its losses; FEMM 4.2 dropped the j in j w lambda.
pyrow ParallelWound python3 ParallelWoundTest.py "$B"
# numpy.linalg on hard matrices (to n = 50, non-normal, nearly defective, graded,
# scaled 1e+-150, rank-deficient, rectangular) and np.roots, against CPython
# numpy: LAPACK from numpy's lapack_lite (libfemm/dense_linalg.cpp). SKIPs
# without numpy.
pyrow ComplexLinalg python3 ComplexLinalgTest.py "$B"
# An anti-periodic sliding band in a harmonic solve must equal the static
# solution when nothing conducts, rotor aligned or turned (a FEMM 4.2 fault).
pyrow AgeHarmonic python3 AgeHarmonicTest.py "$B"
pyrow Transient python3 TransientTest.py "$FKN" "$B"
# Mesher (tangle 0.4.19) regressions, each a silent wrong answer before it:
# heat-flow boundary types read with the wrong numbering; a merged
# near-duplicate point shifting every sliding-band reference; a node shared
# by two periodic transformations losing one pairing.
pyrow HeatBoundaryType python3 HeatBoundaryTypeTest.py "$B"
pyrow AgeNearDuplicate python3 AgeNearDuplicateTest.py "$FKN"
pyrow KelvinCorner python3 KelvinCornerTest.py "$B"
# Nonlinear on-edge laminations: bulk block vs the drawn stack. Before the
# Nov 2026 fix the solver read the curve with the wrong component scaled by
# the fill factor (stack saturated at the iron's Bs) and dropped the air path.
pyrow LamFill python3 LamFillTest.py "$B"
pyrow CreateMeshReturn python3 CreateMeshReturnTest.py "$B"
pyrow BoundaryRefusal python3 BoundaryRefusalTest.py "$B"
# Two well-formed periodic models the mesher used to refuse: arcs of a pair whose
# angles differ in the last digit, and a Kelvin region touching the main boundary.
pyrow PeriodicPair python3 PeriodicPairTest.py "$B"
pyrow NoTrailingNewline python3 NoTrailingNewlineTest.py "$B"
pyrow IncrementalLorentz python3 IncrementalLorentzTest.py "$B"
# A solid conductor's block integral of current is its circuit's current, axisymmetric too.
pyrow AxiCurrentBalance python3 AxiCurrentBalanceTest.py "$B"
inproc ACBHCurveTest.py ACBHCurve
pyrow FQReference python3 FQReferenceCompare.py
# Runs inside the interpreter rather than driving it, so it needs no comparer.
inproc OsModuleTest.py OsModule
# os and the OSError family as CPython has them (pylib/os.py over _femm_os,
# micropython patch 23): the behaviour, then every pure os.path function on
# Windows and POSIX paths against CPython 3.15's recorded answers.
inproc OsCPythonTest.py OsCPython
inproc OsPathTest.py OsPath
# json as CPython has it (pylib/json): every option, the text written, and
# the message and position of each document refused, against CPython 3.15.
inproc JsonTest.py Json
# posixpath.realpath follows links as CPython's does, on a simulated tree (so it
# runs everywhere): every strict mode, str and bytes.
inproc RealpathTest.py Realpath
# time as CPython has it (pylib/time.py): recorded answers that do not depend on
# the time zone, and local time checked against itself; the clocks.
inproc TimeTest.py Time
# re: CPython's answers on ASCII and non-ASCII text, and what the engine cannot
# do refused at compile time (pylib/re over re1.5 with patch 24).
inproc ReTest.py Re
inproc StdlibModuleTest.py StdlibModules
inproc UlabInt32Test.py UlabInt32
inproc GcTest.py GcTest
inproc ListdirGcTest.py ListdirGc
inproc DateTimeTest.py DateTime
# time.strftime with each platform's rules forced on, against glibc's, macOS's and
# FreeBSD's recorded CPython answers (a Linux-only NameError passed Windows, 4 Dec 2026).
inproc StrftimePlatformsTest.py StrftimePlatforms
# time.strftime's %Z and %z against this machine's own CPython: the zone's name
# and offset come from the platform, so the reference has to as well.
pyrow TimeZone python3 TimeZoneTest.py "$B"
# The complex trigonometric and hyperbolic functions and their inverses
# (common/complex_cmath.cpp, lua/common/ too) against this machine's CPython cmath.
pyrow ComplexFunctions python3 ComplexFunctionsTest.py "$B"
inproc CsvTest.py Csv
inproc PylibTest.py Pylib
pyrow RunScriptSize python3 RunScriptSizeTest.py "$B"
pyrow RedirectedOutput python3 RedirectedOutputTest.py "$B"
pyrow ScriptArgv python3 ScriptArgvTest.py "$B"
pyrow XYExportCsv python3 XYExportCsvTest.py "$B"
pyrow OpenResults python3 OpenResultsTest.py "$B"
inproc ProxyDunderTest.py ProxyDunders
inproc PointLocationTest.py PointLocation
inproc MagDirTransformTest.py MagDirTransform
inproc NodePropsTransformTest.py NodePropsTransform
inproc PointFillFactorTest.py PointFillFactor
inproc CurrentFlowContrastTest.py CurrentFlowContrast
inproc DxfImportTest.py DxfImport
inproc CreateRadiusTest.py     CreateRadius
inproc FftTest.py Fft
inproc NumpyProxyTest.py NumpyProxy
inproc NumpyComplexTest.py NumpyComplex
inproc BulkGetterTest.py BulkGetters
inproc MaterialLibTest.py MaterialLib
inproc MaterialLibHistoryTest.py MaterialLibHistory
inproc SaveBeforeRunTest.py SaveBeforeRun
inproc CreateMeshTest.py CreateMesh
# A vertex the mesher's constraint corridor wraps around is kept (a femm group
# report, 30 Nov 2026: error 4 on thin rectangles side by side).
inproc CorridorSpurTest.py CorridorSpur
# Refinement stays linear on a stack of thin full-width layers drawn in metres
# (a report on the mesher's tracker, 2 Dec 2026; tangle 0.4.27 / 0.6.14).
inproc LayerStackTest.py LayerStack
# "[LengthUnits] = in" is inches, as it was (by accident) in FEMM 4.2.
inproc LengthUnitsInTest.py LengthUnitsIn
# Documentation drift, both manuals against the shipped wrappers and against
# the engine. Driven from outside because it asks the ENGINE which commands
# exist -- which manual should document a wrapper is not decidable from its
# name, and guessing put ~30 commands in the wrong bucket.
pyrow DocDrift python3 DocDriftTest.py "$B"
# E.t / G.t with an end off the mesh (it counts as 0, not as the other end), in
# three physics; and a v3.2 magnetics file's missing depth is 1 m.
pyrow OffMeshEnd python3 OffMeshEndTest.py "$B"
# numpy.savetxt: no digit chopped, exponents whole, complex values whole.
pyrow NumpySavetxt python3 NumpySavetxtTest.py "$B"
# One preferences file, read alike by femm_headless and femm_gui.
pyrow PrefsFile python3 PrefsFileTest.py "$B" "$GUI"
# Line integrals exact element by element: contour ends inside elements, split
# cuts, closed arcs, a thin strip, off-mesh stretches.
pyrow LineIntegralExact python3 LineIntegralExactTest.py "$B"
# numpy loads on first use and not before; every dotted import of it works
# (three were a crash); names hash to two bytes. Each case in its own engine.
pyrow ImportForms python3 ImportFormsTest.py "$B"
# The Lua binding: FEMM 4.2 compatibility, and the launcher nothing else tests.
# It had no coverage at all until 2026-09-11, and the first look found the
# launcher missing from the macOS distribution, all three examples broken, and
# 56 unwrapped 4.2 commands.
pyrow LuaFemm python3 LuaFemmTest.py "$B"
# The matplotlib bridge. All three SKIP cleanly when no usable CPython is
# installed -- it is an optional capability, not a build requirement.
inproc PyBridgeHostTest.py PyBridgeHost
inproc PyBridgeClientTest.py PyBridgeClient
inproc PyBridgeBenchTest.py PyBridgeBench
pyrow PyBridgeInterrupt python3 PyBridgeInterruptTest.py "$B"
pyrow PyBridgeDiscovery python3 PyBridgeDiscoveryTest.py "$B"
pyrow PyBridgeNested python3 PyBridgeNestedTest.py "$GUI"
# Needs the GUI, and needs it started the way Explorer starts it -- with no
# console behind it. Every other row here inherits this shell's descriptors,
# so this is the only one that can see output escaping the sink.
pyrow ConsolelessPrint python3 ConsolelessPrintTest.py "$GUI"
if [ -n "$FAILED_ROWS" ]; then
    echo
    echo "FAILED:$FAILED_ROWS"
    exit 1
fi
echo "ALL DONE"
