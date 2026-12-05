# xsf, as vendored into femm-qt

xsf is the C++ library scipy.special is built on: header-only, holding scipy's
translations of Cephes (S. L. Moshier), the Faddeeva package (S. G. Johnson,
MIT), AMOS (D. E. Amos) and Zhang & Jin's specfun. femm-qt compiles it into
`libfemm/py_special.cpp`, which gives the scripting layer's `scipy.special`
(`pyfemmlib/scipy/special.py`) the same functions scipy calls -- so the same
numbers, not a rewrite. The solvers do not use it.

## Version

Updated 27 Nov 2026 from the commit scipy 1.17.1 pins (`0d0a593fd31073af10062d0093144e13ae34f8f3`) to scipy 1.18.1's:
16 of the 67 headers changed, among them Cephes `j0`/`j1`, whose large-argument
form no longer subtracts pi/4 from x first (`j0(1e10)` was off by 1.1e-6 in
scipy 1.17.1 and here), AMOS, Faddeeva and `erf`.

| | |
|---|---|
| From | scipy/xsf at commit `f7b85f505a94fd398024478d2e747b01dd2d7a6d`, the `subprojects/xsf` submodule of scipy `v1.18.1` |
| URL | https://github.com/scipy/xsf/tree/f7b85f505a94fd398024478d2e747b01dd2d7a6d |
| Fetched | 27 Nov 2026, as `https://codeload.github.com/scipy/xsf/tar.gz/f7b85f505a94fd398024478d2e747b01dd2d7a6d` (sha256 `7349fbd781be41fd750220cf6696bc0dc20fc3310d85a5a16a7f04674c58d0ff`) |

Added 27 Nov 2026, from the same commit and tarball: `sph_bessel.h` (the
spherical Bessel functions), `hyp2f1.h` and `cephes/hyp2f1.h` (for
`eval_legendre` at a non-integer degree or complex argument, as scipy computes
it), and what they include that was not here, `cephes/poch.h` and `tools.h`.

## Nothing here is modified

Every file is byte-identical to the tarball's. Only the headers
`libfemm/py_special.cpp` includes, directly or through others (`g++ -MM`), were
copied: 72 of xsf's headers, at their paths under `include/`. To add a function
whose header is not here, copy that header and what it includes from the same
commit, and add its sha256 below.

`LICENSE` is xsf's (BSD-3-Clause, SciPy). `LICENSES_bundled.txt` is xsf's list
of the bundled libraries with their own licences; three of its four are here:
Cephes (`cephes/*`, BSD-3-Clause by the author's permission), Faddeeva
(`faddeeva.h`, MIT) and qd (`cephes/dd_real.h`, BSD-3-Clause-LBNL); its fourth,
mdspan, is not among the files copied. Two more carry their terms in their own
headers rather than in that list, and xsf ships them under its BSD licence as
scipy does: `amos/amos.h`, a translation of D. E. Amos's TOMS algorithm 644
(Sandia, with the US Government disclaimer the header reproduces), and
`specfun/specfun.h`, a translation of Zhang & Jin's *Computation of Special
Functions* code ("Copyrighted but permission granted to use code in
programs"). `LICENSE` and `LICENSES_bundled.txt` both ship with femm-qt.

xsf reports errors through `set_error`, which without `SP_SPECFUN_ERROR`
defined is an inline no-op (`error.h`): the value scipy returns is returned and
nothing is printed, as with scipy's default `special.errstate`.

Compiled with warnings off (`py_special.cpp` only): the code is not ours to
tidy.

## sha256 of each file as fetched

| file | sha256 |
|---|---|
| `LICENSES_bundled.txt` | `e28d89b1e6c248e98d1f02c946f52556e76e8757bec371cf5a67bffe7aa43cac` |
| `LICENSE` | `632f86f8bd24a264ac49c002f39866f407a38e8cbd8a6568df7596cc7fbe0048` |
| `include/xsf/amos.h` | `576892289022b4cb061d23c11e624ece40e141b0a7a6ccb0755f474bc0176f09` |
| `include/xsf/amos/amos.h` | `c6ba2740b2f95cf4160f070bc48999338e71a9f6b9a4d0a9f90a5c01b1d9e74b` |
| `include/xsf/bessel.h` | `916f7cfa56baa14a5a603330f4109767896721a60a74fc48d89b0cc8bbabd04e` |
| `include/xsf/beta.h` | `0444051e496d175932f25ac602bb807a652b4abb49bead7ca9a043134b6d5839` |
| `include/xsf/binom.h` | `24efec81d1fe8fa24a269bd51bad00a1fa058637fe36c9172ba8d3cb8e0f601e` |
| `include/xsf/cephes/airy.h` | `79331f16b5204e30849f497c222b8ac01483147779ad932b713b6d34ad00922b` |
| `include/xsf/cephes/besselpoly.h` | `f0c741eed6a6b1279b5bdae91d2d1389596afd87642533f5bc34eb531fa2ea2a` |
| `include/xsf/cephes/beta.h` | `fd3f56e9a9b115da48381e0e314a9aa883b589189f21cc60498dc5217e39b76c` |
| `include/xsf/cephes/cbrt.h` | `f56aa972cc370eb7613c4991eccfdb161989d08ca34dcc9bc4238bdfda4d907c` |
| `include/xsf/cephes/chbevl.h` | `1ba1c984555b84a9175c137f6556e8ad15860463ba3cd000439fb3a4e6285c10` |
| `include/xsf/cephes/const.h` | `a5a3ff41463b505e2e0daf99b6d101a802bc2889abea9fd32d651527c94cd381` |
| `include/xsf/cephes/dd_real.h` | `0d3ad3a0ab1c251696d44c106a8da5055b0792eba82fc3516ac94ae80c6e6eb0` |
| `include/xsf/cephes/ellie.h` | `9dc28f96f2769da088a2e2dac281ac881970a7b855345306c242c7abd2a58de8` |
| `include/xsf/cephes/ellik.h` | `4527b07326c7d6a5f23a5aabc1eb8a7b41b0049b4d974d9a95bff519e7baf4be` |
| `include/xsf/cephes/ellpe.h` | `5d3092b12330f2ad4266fd7db407734ad8ef651699d8e34424d6dc712a938809` |
| `include/xsf/cephes/ellpj.h` | `7b9aeb734c214a698a61b790002ae6003600f8746d30e0d0972ea05cfce7d0d9` |
| `include/xsf/cephes/ellpk.h` | `8c8dd6b311660c032ca2fad5c9592dff5be83ac6112f665eb208ee30a2e54e9a` |
| `include/xsf/cephes/erfinv.h` | `008a20464d30c66b2ff6b7c3c681498609a5a6a63c75b51761c5787620e2db5b` |
| `include/xsf/cephes/expn.h` | `cefde0f4f2f5a00ecdb77340460e1ee664615c1fed41d2ff966516f349909ae5` |
| `include/xsf/cephes/fresnl.h` | `6eeeb85d0ac367712fd97a14deb13571951e69bf8550e66ea3a73a424bbb8e87` |
| `include/xsf/cephes/gamma.h` | `7c907882429c92987820ee5a925391766a6136b2972dc2e83b0218e5e683b7a5` |
| `include/xsf/cephes/hyp2f1.h` | `07efcc349edf550956a53ebe880631ad995628da4bec1435f2910ca85619840c` |
| `include/xsf/cephes/i0.h` | `0ab8aa066423ec74fe8ccfb735d2539f2c5f77b060e4e084c12ea21c511c1443` |
| `include/xsf/cephes/i1.h` | `a17ce1b204fa57432d48155af9c064050c051f7d5e78febe6310b232bd68ca2a` |
| `include/xsf/cephes/igam.h` | `9b851d6577e2a337e55b1f0b7fce7075b630a91601412e044b28e30d86d6d717` |
| `include/xsf/cephes/igam_asymp_coeff.h` | `062bdbf77aa3eb617aafe84008fcb5a6c6796c5f70f2df08cd429682d87cc679` |
| `include/xsf/cephes/igami.h` | `07f3d6f00dacd6dace45b9d50f3282b6a773b25cd66f30ecafdbca59ecb7a6a6` |
| `include/xsf/cephes/j0.h` | `772b8e3ade1f3c009fc9c71c3ad56d04367ad51cc4640b89105bf4d57d8cf919` |
| `include/xsf/cephes/j1.h` | `adec5950149f5f7e8b46cbb9c177a1b1f46371e9905a97fe530309225c817aff` |
| `include/xsf/cephes/jv.h` | `d7bccd1b9bb9238459971d478b47b48ef1aaaf0f044a61edf7d4780a3376214e` |
| `include/xsf/cephes/k0.h` | `ddc62a9f2d039ddcb1343411589bad7f10dfdc5cf2e9ee2257273bdf50b7beec` |
| `include/xsf/cephes/k1.h` | `97579c87fd7c01bc4638d86909fa7da67513288c9513dd3d0c2b1cad5b1b9267` |
| `include/xsf/cephes/kn.h` | `488525ede3e214b55b5ee4dfd800b4561a0990e3c74d5431918d14e52086617f` |
| `include/xsf/cephes/lanczos.h` | `472cb2e0a74a6500091e6ebef722f431ff0c5329ea92d2f3b561581ae4f6e0fd` |
| `include/xsf/cephes/ndtr.h` | `57ed63e25be03abaa1b8040219814a1fd66a04ef526f3a5b65b63accd5493610` |
| `include/xsf/cephes/ndtri.h` | `b667522a2cd1e3a50f9f4bad4fba9039661a0eb9285cd91c8b2670ef4206654d` |
| `include/xsf/cephes/poch.h` | `8e6264c6f2049d372e6963e79831fa970e643ee13701918dd6aef398e6802f5b` |
| `include/xsf/cephes/polevl.h` | `eff5938ec806f56284c593b445253c7b473f8faaaf9d6bc33d811aeb72ead099` |
| `include/xsf/cephes/psi.h` | `08439618e57b257e8f7fee923c6acdb74e8fb9bf84179865ecb5fd3c03a7e52b` |
| `include/xsf/cephes/rgamma.h` | `97e4fb12aba91dc280d45f5f2ea27f3664cac6529a5412d7ac48246d618200e9` |
| `include/xsf/cephes/scipy_iv.h` | `01d106d19a1fbb2e567a18bfce819b89091ea94becadd313e496caa42ff57b9d` |
| `include/xsf/cephes/shichi.h` | `0159d0fb2de1deb7a21ee151dd09bca5ac2471d670b7d8c16350e1e40914fd5b` |
| `include/xsf/cephes/sici.h` | `73348baefd95d845a7034ca9f2855247baab3d571dfabeaae77bd4d3152767c5` |
| `include/xsf/cephes/sindg.h` | `b084c0909aa1dd5d478380109b440baf0b3c29c8953320de2bc6142c5e25c873` |
| `include/xsf/cephes/struve.h` | `8c77a36a3b46030fcc48e23b969e5f6fd40f01f0d620a3cfeccd75ad97459ec1` |
| `include/xsf/cephes/tandg.h` | `846dbda7bbed9f0a006ebe52796dcf85de3ee1ed5f735d6376fe28c2286f9d9b` |
| `include/xsf/cephes/trig.h` | `b98ecaf3abb7f2393366bbf1adba6e5daad8bf5a67f0beb8c90ffab0aee450d0` |
| `include/xsf/cephes/unity.h` | `be7348ea3ea4a6790f909b9cfb88088823873e33dacfc4ee0a1cfb6aa5333ca1` |
| `include/xsf/cephes/yn.h` | `db2f34035cab18a5c6c465758b8ae6be4889bddf72fda2856dfa9298d4e8e00d` |
| `include/xsf/cephes/yv.h` | `e6f2064204e3234a87e272589b32b76157b7a3a815b232f15a6099c0b113ccdf` |
| `include/xsf/cephes/zeta.h` | `b36d620f1ee39601ec389764b3a697b369fe6742b403b0bd67694b76946d0142` |
| `include/xsf/config.h` | `e51ba374120f36127cc3384d467acb7e6bfe8ab0e9771d4b70861b9b8c4955f7` |
| `include/xsf/digamma.h` | `56a243503b45c2487a45805fa1b25539abba7cf3c88250e143ccc8ddcc613082` |
| `include/xsf/ellip.h` | `ea9a49b0d4a23d9172c58fb3ef4f13be3bddb0f51be6431d3b4973c8dacee1ff` |
| `include/xsf/erf.h` | `ea328c05f46429fde44cdcb1acfa41715532552de7bf7a69272347d86ab22c41` |
| `include/xsf/error.h` | `511f62199173b937aa02536ca9328844af55683f9cef408064baaeca802e0df0` |
| `include/xsf/evalpoly.h` | `242cfa28c340e230ca7a721f8b46762a156954e6f56f3cc196d133ee84ce5e5c` |
| `include/xsf/expint.h` | `2ef659c2d5687af5d7b5873b865da8c5dbb9c29b922cf5147b5d700317d0c698` |
| `include/xsf/faddeeva.h` | `52e4b225cc0137cb1ea70cc3cdb084d5c9e1a6006b7903054cb4e2d75a48c9e9` |
| `include/xsf/fresnel.h` | `d9fedf8d7cffe2390257d64e41e6be3d13e0b116594215a14a8dccecae559b8d` |
| `include/xsf/gamma.h` | `f43e2f197c2c554da1054ec1199fa64be6104c1f39bf1a091d9245424f534a20` |
| `include/xsf/hyp2f1.h` | `43a74fcb0b94eea1dd90b58bb66226484e98a75d8ab5515c77e54531a822aac0` |
| `include/xsf/kelvin.h` | `f320e7113d556757e45a37e71b9f430830786b05152a12a906821f05e8947d1b` |
| `include/xsf/loggamma.h` | `42cf8385b335a7158a903cab2493f96cb5d691dfb9d53b6e8d83c9cc433689d1` |
| `include/xsf/sici.h` | `33b70ae3bb97755646f4f3b7c0afdf659635c851f457559f5d2c7840a5d2f34c` |
| `include/xsf/specfun.h` | `fb6dc6ff861568ad47580a929a1105c8fcf597ce44e6a8bd2bee5050a7a47d84` |
| `include/xsf/specfun/specfun.h` | `9e8e184bd9667de755a4f3e6d1796a382b841477c5939d38c942c52232c39d0b` |
| `include/xsf/sph_bessel.h` | `01beed5b2e26e1bf5c5a303ec74fc0d23f1f1a3db5430aea2943badaeab48d92` |
| `include/xsf/struve.h` | `67ae3e53184671edf741ff058f20186dd01af08e2effe2489eb28e04190d99e3` |
| `include/xsf/tools.h` | `932ec130a64862c384231772cbbb3948471a69d3109f61300e36ac606242481c` |
| `include/xsf/trig.h` | `2b1de5c2c898fdcfded10761a437880a2891bad43730495e9c03f1241a2aa22b` |
| `include/xsf/zlog1.h` | `b6eeab756e2139692b12dd342935f7056ab9903d193ee8822114fb1bf335a591` |
