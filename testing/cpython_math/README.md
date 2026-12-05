# CPython's math and cmath tests, as vendored for CPythonMathTest.py

`CPythonMathTest.py` runs CPython's own `test_math` and `test_cmath` under
the reference Python with every `math` and `cmath` function wrapped, so that
each distinct call those tests make is recorded with CPython's answer. It then
replays the calls in the engine and compares. About 940,000 distinct calls are
recorded. The row replays all of those that raise and up to 2,000 others per
function (a fixed sample), so the special values and error cases are covered
in full.

## What is CPython's and what is ours

From CPython **v3.15.0** (`https://github.com/python/cpython/tree/v3.15.0`,
fetched 29 Nov 2026), unmodified, at their paths under `Lib/`:

| file | sha256 |
|---|---|
| `test/test_math.py` | `a5cb156cd7313e97d5a4757c249dc95de2b2805fbfe0585729e29c0e789a4af0` |
| `test/test_cmath.py` | `f473fa8d18d47c9b0c42b3c0efb3f56f8eae878583ee76b6d5af543fd253ea37` |
| `test/mathdata/math_testcases.txt` | `bb3a7ccb8adc60317861bf79402f9a5ee0f1e35f81010f694effb86d78e5d985` |
| `test/mathdata/cmath_testcases.txt` | `6a41e9bf349e4de95f44133eb3fd4804d2c373436fc48a26f94df39f26aeca04` |
| `test/mathdata/ieee754.txt` | `73c725be019c2c1a745963d3f374414f36fce512b3ecc20a7c3d60ac03bbb854` |
| `test/support/testcase.py` | `69683bb4a66f7abfb91c5726b0e6c2434a2e1bd2d7ddda5b88b602b1577be12c` |

These are under the Python Software Foundation License
(`common/LICENSE.python`, shipped as LICENSE-Python.txt).

femm-qt's own files (MIT) are the stand-ins for the parts of CPython's
`test` package these modules import and that a Python installed without its
test suite lacks:

- `test/__init__.py` (empty);
- `test/support/__init__.py`: `verbose`, `requires_IEEE_754` and the other
  decorators and flags `test_math` and `test_cmath` use. Resource-hungry
  tests are skipped, as CPython skips them by default.
- `test/test_iter.py`: the one class, `BasicIterClass`, that `test_math`
  takes from CPython's `test_iter`.

Under the reference Python, unwrapped, the two modules pass (122 tests, 5
skipped for resources).
