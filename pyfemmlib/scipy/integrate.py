# SPDX-License-Identifier: BSD-3-Clause AND MIT
# Adapted from SciPy 1.18.1 (scipy/integrate/_quadpack_py.py, _quadrature.py),
# Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy Developers; see
# LICENSE.txt in this directory. The adaptive quadrature is QUADPACK's (R.
# Piessens, E. de Doncker-Kapenga, C. Ueberhuber, D. Kahaner, 1983; public
# domain), the routines scipy's quad calls -- dqagse, dqagie, dqk21, dqk15i,
# dqpsrt, dqelg -- translated statement for statement. femm-qt's changes:
# Copyright (C) 2026 David Meeker and contributors, MIT.

import math
import numpy as np
from scipy._lib import OptimizeResult, warn, is_array, asfloat, rows, scalar

_EPMACH = 2.220446049250313e-16
_UFLOW = 2.2250738585072014e-308
_OFLOW = 1.7976931348623157e+308
_INF = float('inf')


class IntegrationWarning(Exception):       # scipy: UserWarning, which MicroPython lacks
    pass


# ---------------------------------------------------------------- QUADPACK

_XGK21 = (0.995657163025808080735527280689003, 0.973906528517171720077964012084452,
          0.930157491355708226001207180059508, 0.865063366688984510732096688423493,
          0.780817726586416897063717578345042, 0.679409568299024406234327365114874,
          0.562757134668604683339000099272694, 0.433395394129247190799265943165784,
          0.294392862701460198131126603103866, 0.148874338981631210884826001129720,
          0.000000000000000000000000000000000)
_WGK21 = (0.011694638867371874278064396062192, 0.032558162307964727478818972459390,
          0.054755896574351996031381300244580, 0.075039674810919952767043140916190,
          0.093125454583697605535065465083366, 0.109387158802297641899210590325805,
          0.123491976262065851077813486011540, 0.134709217311473325928054001771707,
          0.142775938577060080797094273138717, 0.147739104901338491374841515972068,
          0.149445554002916905664936468389821)
_WG10 = (0.066671344308688137593568809893332, 0.149451349150580593145776339657697,
         0.219086362515982043995534934228163, 0.269266719309996355091226921569469,
         0.295524224714752870173892994651338)

_XGK15 = (0.991455371120812639206854697526329, 0.949107912342758524526189684047851,
          0.864864423359769072789712788640926, 0.741531185599394439863864773280788,
          0.586087235467691130294144845693013, 0.405845151377397166906606412076961,
          0.207784955007898467600689403773245, 0.000000000000000000000000000000000)
_WGK15 = (0.022935322010529224963732008058970, 0.063092092629978553290700663189204,
          0.104790010322250183839876322541518, 0.140653259715525918745189590510238,
          0.169004726639267902826583426598550, 0.190350578064785409913256402421014,
          0.204432940075298892414161999234649, 0.209482141084727828012999174891714)
_WG7 = (0.0, 0.129484966168869693270611432679082, 0.0, 0.279705391489276667901467771423780,
        0.0, 0.381830050505118944950369775488975, 0.0, 0.417959183673469387755102040816327)


def _err(resk, resg, hlgth, resabs, resasc):
    abserr = abs((resk - resg) * hlgth)
    if resasc != 0.0 and abserr != 0.0:
        abserr = resasc * min(1.0, (200.0 * abserr / resasc) ** 1.5)
    if resabs > _UFLOW / (50.0 * _EPMACH):
        abserr = max((_EPMACH * 50.0) * resabs, abserr)
    return abserr


def _qk21(f, a, b):
    centr = 0.5 * (a + b)
    hlgth = 0.5 * (b - a)
    dhlgth = abs(hlgth)
    fv1 = [0.0] * 10
    fv2 = [0.0] * 10
    resg = 0.0
    fc = f(centr)
    resk = _WGK21[10] * fc
    resabs = abs(resk)
    for j in range(5):
        jtw = 2 * j + 1
        absc = hlgth * _XGK21[jtw]
        fval1 = f(centr - absc)
        fval2 = f(centr + absc)
        fv1[jtw] = fval1
        fv2[jtw] = fval2
        fsum = fval1 + fval2
        resg += _WG10[j] * fsum
        resk += _WGK21[jtw] * fsum
        resabs += _WGK21[jtw] * (abs(fval1) + abs(fval2))
    for j in range(5):
        jtwm1 = 2 * j
        absc = hlgth * _XGK21[jtwm1]
        fval1 = f(centr - absc)
        fval2 = f(centr + absc)
        fv1[jtwm1] = fval1
        fv2[jtwm1] = fval2
        fsum = fval1 + fval2
        resk += _WGK21[jtwm1] * fsum
        resabs += _WGK21[jtwm1] * (abs(fval1) + abs(fval2))
    reskh = resk * 0.5
    resasc = _WGK21[10] * abs(fc - reskh)
    for j in range(10):
        resasc += _WGK21[j] * (abs(fv1[j] - reskh) + abs(fv2[j] - reskh))
    result = resk * hlgth
    resabs *= dhlgth
    resasc *= dhlgth
    return result, _err(resk, resg, hlgth, resabs, resasc), resabs, resasc


def _qk15i(f, boun, inf, a, b):
    dinf = min(1, inf)
    centr = 0.5 * (a + b)
    hlgth = 0.5 * (b - a)
    tabsc1 = boun + dinf * (1.0 - centr) / centr
    fval1 = f(tabsc1)
    if inf == 2:
        fval1 += f(-tabsc1)
    fc = (fval1 / centr) / centr
    resg = _WG7[7] * fc
    resk = _WGK15[7] * fc
    resabs = abs(resk)
    fv1 = [0.0] * 7
    fv2 = [0.0] * 7
    for j in range(7):
        absc = hlgth * _XGK15[j]
        absc1 = centr - absc
        absc2 = centr + absc
        tabsc1 = boun + dinf * (1.0 - absc1) / absc1
        tabsc2 = boun + dinf * (1.0 - absc2) / absc2
        fval1 = f(tabsc1)
        fval2 = f(tabsc2)
        if inf == 2:
            fval1 += f(-tabsc1)
            fval2 += f(-tabsc2)
        fval1 = (fval1 / absc1) / absc1
        fval2 = (fval2 / absc2) / absc2
        fv1[j] = fval1
        fv2[j] = fval2
        fsum = fval1 + fval2
        resg += _WG7[j] * fsum
        resk += _WGK15[j] * fsum
        resabs += _WGK15[j] * (abs(fval1) + abs(fval2))
    reskh = resk * 0.5
    resasc = _WGK15[7] * abs(fc - reskh)
    for j in range(7):
        resasc += _WGK15[j] * (abs(fv1[j] - reskh) + abs(fv2[j] - reskh))
    result = resk * hlgth
    resasc *= hlgth
    resabs *= hlgth
    return result, _err(resk, resg, hlgth, resabs, resasc), resabs, resasc


def _qpsrt(limit, last, maxerr, elist, iord, nrmax):
    # dqpsrt with 1-based indices: iord[1..], elist[1..]. Returns
    # (maxerr, ermax, nrmax).
    if last <= 2:
        iord[1] = 1
        iord[2] = 2
    else:
        errmax = elist[maxerr]
        if nrmax != 1:
            ido = nrmax - 1
            for i in range(ido):
                isucc = iord[nrmax - 1]
                if errmax <= elist[isucc]:
                    break
                iord[nrmax] = isucc
                nrmax -= 1
        jupbn = last
        if last > (limit // 2 + 2):
            jupbn = limit + 3 - last
        errmin = elist[last]
        jbnd = jupbn - 1
        ibeg = nrmax + 1
        inserted = False
        i = ibeg
        while i <= jbnd:
            isucc = iord[i]
            if errmax >= elist[isucc]:
                # insert errmin by traversing the list bottom-up
                iord[i - 1] = maxerr
                k = jbnd
                placed = False
                for j in range(i, jbnd + 1):
                    isucc = iord[k]
                    if errmin < elist[isucc]:
                        iord[k + 1] = last
                        placed = True
                        break
                    iord[k + 1] = isucc
                    k -= 1
                if not placed:
                    iord[i] = last
                inserted = True
                break
            iord[i - 1] = isucc
            i += 1
        if not inserted:
            iord[jbnd] = maxerr
            iord[jupbn] = last
    maxerr = iord[nrmax]
    return maxerr, elist[maxerr], nrmax


def _qelg(n, epstab, res3la, nres):
    # dqelg, 1-based epstab[1..52] and res3la[1..3]. Returns
    # (n, result, abserr, nres).
    nres += 1
    abserr = _OFLOW
    result = epstab[n]
    if n < 3:
        return n, result, max(abserr, 5.0 * _EPMACH * abs(result)), nres
    limexp = 50
    epstab[n + 2] = epstab[n]
    newelm = (n - 1) // 2
    epstab[n] = _OFLOW
    num = n
    k1 = n
    converged = False
    for i in range(1, newelm + 1):
        k2 = k1 - 1
        k3 = k1 - 2
        res = epstab[k1 + 2]
        e0 = epstab[k3]
        e1 = epstab[k2]
        e2 = res
        e1abs = abs(e1)
        delta2 = e2 - e1
        err2 = abs(delta2)
        tol2 = max(abs(e2), e1abs) * _EPMACH
        delta3 = e1 - e0
        err3 = abs(delta3)
        tol3 = max(e1abs, abs(e0)) * _EPMACH
        if not (err2 > tol2 or err3 > tol3):
            result = res
            abserr = err2 + err3
            converged = True
            break
        e3 = epstab[k1]
        epstab[k1] = e1
        delta1 = e1 - e3
        err1 = abs(delta1)
        tol1 = max(e1abs, abs(e3)) * _EPMACH
        if err1 <= tol1 or err2 <= tol2 or err3 <= tol3:
            n = i + i - 1
            break
        ss = 1.0 / delta1 + 1.0 / delta2 - 1.0 / delta3
        epsinf = abs(ss * e1)
        if not (epsinf > 1e-4):
            n = i + i - 1
            break
        res = e1 + 1.0 / ss
        epstab[k1] = res
        k1 -= 2
        error = err2 + abs(res - e2) + err3
        if error > abserr:
            continue
        abserr = error
        result = res
    if not converged:
        if n == limexp:
            n = 2 * (limexp // 2) - 1
        ib = 1
        if (num // 2) * 2 == num:
            ib = 2
        ie = newelm + 1
        for i in range(ie):
            ib2 = ib + 2
            epstab[ib] = epstab[ib2]
            ib = ib2
        if num != n:
            indx = num - n + 1
            for i in range(1, n + 1):
                epstab[i] = epstab[indx]
                indx += 1
        if nres < 4:
            res3la[nres] = result
            abserr = _OFLOW
        else:
            abserr = abs(result - res3la[3]) + abs(result - res3la[2]) + abs(result - res3la[1])
            res3la[1] = res3la[2]
            res3la[2] = res3la[3]
            res3la[3] = result
    return n, result, max(abserr, 5.0 * _EPMACH * abs(result)), nres


def _qags(rule, a, b, epsabs, epsrel, limit, infinite):
    # dqagse (rule = _qk21 over [a, b]) and dqagie (rule = _qk15i over
    # [0, 1]) share every statement but the rule and two constants.
    alist = [0.0] * (limit + 1)
    blist = [0.0] * (limit + 1)
    rlist = [0.0] * (limit + 1)
    elist = [0.0] * (limit + 1)
    iord = [0] * (limit + 1)
    alist[1] = a
    blist[1] = b
    ier = 0
    last = 0
    result = 0.0
    abserr = 0.0
    info = lambda last: (alist, blist, rlist, elist, iord, last)
    if epsabs <= 0.0 and epsrel < max(50.0 * _EPMACH, 0.5e-28) or limit < 1:
        return result, abserr, 6, info(0)
    ierro = 0
    result, abserr, defabs, resabs = rule(a, b)
    dres = abs(result)
    errbnd = max(epsabs, epsrel * dres)
    last = 1
    rlist[1] = result
    elist[1] = abserr
    iord[1] = 1
    if abserr <= 100.0 * _EPMACH * defabs and abserr > errbnd:
        ier = 2
    if limit == 1:
        ier = 1
    if ier != 0 or (abserr <= errbnd and abserr != resabs) or abserr == 0.0:
        return result, abserr, ier, info(last)
    rlist2 = [0.0] * 53
    res3la = [0.0] * 4
    rlist2[1] = result
    errmax = abserr
    maxerr = 1
    area = result
    errsum = abserr
    abserr = _OFLOW
    nrmax = 1
    nres = 0
    numrl2 = 2
    ktmin = 0
    extrap = False
    noext = False
    iroff1 = iroff2 = iroff3 = 0
    ksgn = -1
    small = erlarg = ertest = correc = 0.0
    if dres >= (1.0 - 50.0 * _EPMACH) * defabs:
        ksgn = 1
    goto = None                  # where the loop leaves to: 100 or 115
    for last in range(2, limit + 1):
        a1 = alist[maxerr]
        b1 = 0.5 * (alist[maxerr] + blist[maxerr])
        a2 = b1
        b2 = blist[maxerr]
        erlast = errmax
        area1, error1, resabs, defab1 = rule(a1, b1)
        area2, error2, resabs, defab2 = rule(a2, b2)
        area12 = area1 + area2
        erro12 = error1 + error2
        errsum = errsum + erro12 - errmax
        area = area + area12 - rlist[maxerr]
        if not (defab1 == error1 or defab2 == error2):
            if not (abs(rlist[maxerr] - area12) > 1e-5 * abs(area12) or erro12 < 0.99 * errmax):
                if extrap:
                    iroff2 += 1
                else:
                    iroff1 += 1
            if last > 10 and erro12 > errmax:
                iroff3 += 1
        rlist[maxerr] = area1
        rlist[last] = area2
        errbnd = max(epsabs, epsrel * abs(area))
        if iroff1 + iroff2 >= 10 or iroff3 >= 20:
            ier = 2
        if iroff2 >= 5:
            ierro = 3
        if last == limit:
            ier = 1
        if max(abs(a1), abs(b2)) <= (1.0 + 100.0 * _EPMACH) * (abs(a2) + 1000.0 * _UFLOW):
            ier = 4
        if error2 > error1:
            alist[maxerr] = a2
            alist[last] = a1
            blist[last] = b1
            rlist[maxerr] = area2
            rlist[last] = area1
            elist[maxerr] = error2
            elist[last] = error1
        else:
            alist[last] = a2
            blist[maxerr] = b1
            blist[last] = b2
            elist[maxerr] = error1
            elist[last] = error2
        maxerr, errmax, nrmax = _qpsrt(limit, last, maxerr, elist, iord, nrmax)
        if errsum <= errbnd:
            goto = 115
            break
        if ier != 0:
            goto = 100
            break
        if last == 2:
            small = 0.375 if infinite else abs(b - a) * 0.375
            erlarg = errsum
            ertest = errbnd
            rlist2[2] = area
            continue
        if noext:
            continue
        erlarg -= erlast
        if abs(b1 - a1) > small:
            erlarg += erro12
        if not extrap:
            if abs(blist[maxerr] - alist[maxerr]) > small:
                continue
            extrap = True
            nrmax = 2
        if not (ierro == 3 or erlarg <= ertest):
            id_ = nrmax
            jupbnd = last
            if last > (2 + limit // 2):
                jupbnd = limit + 3 - last
            big = False
            for k in range(id_, jupbnd + 1):
                maxerr = iord[nrmax]
                errmax = elist[maxerr]
                if abs(blist[maxerr] - alist[maxerr]) > small:
                    big = True
                    break
                nrmax += 1
            if big:
                continue
        numrl2 += 1
        rlist2[numrl2] = area
        numrl2, reseps, abseps, nres = _qelg(numrl2, rlist2, res3la, nres)
        ktmin += 1
        if ktmin > 5 and abserr < 1e-3 * errsum:
            ier = 5
        if abseps < abserr:
            ktmin = 0
            abserr = abseps
            result = reseps
            correc = erlarg
            ertest = max(epsabs, epsrel * abs(reseps))
            if abserr <= ertest:
                goto = 100
                break
        if numrl2 == 1:
            noext = True
        if ier == 5:
            goto = 100
            break
        maxerr = iord[1]
        errmax = elist[maxerr]
        nrmax = 1
        extrap = False
        small *= 0.5
        erlarg = errsum
    else:
        goto = 100
    # set the final result and error estimate (labels 100-130)
    sum_ = False
    if goto == 115 or abserr == _OFLOW:
        sum_ = True
    else:
        test = True
        if ier + ierro != 0:
            if ierro == 3:
                abserr += correc
            if ier == 0:
                ier = 3
            if result != 0.0 and area != 0.0:
                if abserr / abs(result) > errsum / abs(area):
                    sum_ = True
                    test = False
            elif abserr > errsum:
                sum_ = True
                test = False
            elif area == 0.0:
                test = False
        if test and not sum_:
            if not (ksgn == -1 and max(abs(result), abs(area)) <= defabs * 0.01):
                if 0.01 > (result / area) or (result / area) > 100.0 or errsum > abs(area):
                    ier = 6
    if sum_:
        result = 0.0
        for k in range(1, last + 1):
            result += rlist[k]
        abserr = errsum
    if ier > 2:
        ier -= 1
    return result, abserr, ier, info(last)


def _infodict(info, limit, neval):
    alist, blist, rlist, elist, iord, last = info
    nan = float('nan')
    d = {'neval': neval, 'last': last}
    d['alist'] = np.array([alist[k] if k <= last else nan for k in range(1, limit + 1)])
    d['blist'] = np.array([blist[k] if k <= last else nan for k in range(1, limit + 1)])
    d['rlist'] = np.array([rlist[k] if k <= last else 0.0 for k in range(1, limit + 1)])
    d['elist'] = np.array([elist[k] if k <= last else 0.0 for k in range(1, limit + 1)])
    # scipy's QUADPACK is C, and its iord counts from 0
    d['iord'] = np.array([iord[k] - 1 if k <= last else 0 for k in range(1, limit + 1)],
                         dtype=np.int32)
    return d


_MSGS = {
    80: 'A Python error occurred possibly while calling the function.',
    2: 'The occurrence of roundoff error is detected, which prevents \n  the requested tolerance from being achieved.  The error may be \n  underestimated.',
    3: 'Extremely bad integrand behavior occurs at some points of the\n  integration interval.',
    4: 'The algorithm does not converge.  Roundoff error is detected\n  in the extrapolation table.  It is assumed that the requested tolerance\n  cannot be achieved, and that the returned result (if full_output = 1) is \n  the best which can be obtained.',
    5: 'The integral is probably divergent, or slowly convergent.',
    6: 'The input is invalid.',
    7: 'Abnormal termination of the routine.  The estimates for result\n  and error are less reliable.  It is assumed that the requested accuracy\n  has not been achieved.'}


def _limit_msg(limit):
    return ('The maximum number of subdivisions (%d) has been achieved.\n  If increasing the limit yields no improvement it is advised to analyze \n  the integrand in order to determine the difficulties.  If the position of a \n  local difficulty can be determined (singularity, discontinuity) one will \n  probably gain from splitting up the interval and calling the integrator \n  on the subranges.  Perhaps a special-purpose integrator should be used.' % limit)


def _quad(func, a, b, args, full_output, epsabs, epsrel, limit, points):
    calls = [0]

    def f(x):
        calls[0] += 1
        v = func(x, *args)
        if is_array(v) or isinstance(v, (list, tuple)):
            if np.size(v) != 1:
                raise TypeError('only length-1 arrays can be converted to Python scalars')
            v = scalar(np.asarray(v).flatten())
        if isinstance(v, complex):
            raise TypeError("float() argument must be a string or a real number, not 'complex'")
        return float(v)

    if b != _INF and a != -_INF:
        if points is None:
            r, e, ier, info = _qags(lambda u, v: _qk21(f, u, v), a, b, epsabs, epsrel,
                                    limit, False)
            neval = 42 * info[5] - 21 if info[5] else 0
        else:
            # scipy calls dqagpe here; the integral is summed over the pieces
            # between the break points, each by dqagse.
            pts = sorted(set([float(p) for p in points]))
            pts = [p for p in pts if a < p < b]
            if len(pts) + 2 > limit:
                return (0.0, 0.0, 6) if not full_output else (0.0, 0.0, {}, 6)
            edges = [a] + pts + [b]
            r = e = 0.0
            ier = 0
            last = 0
            for u, v in zip(edges[:-1], edges[1:]):
                ri, ei, ieri, infoi = _qags(lambda s, t: _qk21(f, s, t), u, v, epsabs,
                                            epsrel, limit, False)
                r += ri
                e += ei
                ier = max(ier, ieri)
                last += infoi[5]
            info = None
            neval = calls[0]
    else:
        if points is not None:
            raise ValueError('Infinity inputs cannot be used with break points.')
        if b == _INF and a != -_INF:
            inf, bound = 1, a
        elif b == _INF and a == -_INF:
            inf, bound = 2, 0.0
        else:
            inf, bound = -1, b
        r, e, ier, info = _qags(lambda u, v: _qk15i(f, bound, inf, u, v), 0.0, 1.0,
                                epsabs, epsrel, limit, True)
        neval = (30 * info[5] - 15) * (2 if inf == 2 else 1) if info[5] else 0
    if full_output:
        d = _infodict(info, limit, neval) if info is not None else {'neval': neval}
        return r, e, d, ier
    return r, e, ier


def quad(func, a, b, args=(), full_output=0, epsabs=1.49e-08, epsrel=1.49e-08, limit=50,
         points=None, weight=None, wvar=None, wopts=None, maxp1=50, limlst=50,
         complex_func=False):
    if not isinstance(args, tuple):
        args = (args,)
    if weight is not None:
        raise NotImplementedError("quad: weight= is not supported")
    a = float(a)
    b = float(b)
    if a == b:
        if full_output == 0:
            return (0.0, 0.0)
        nan = float('nan')
        infodict = {'neval': 0, 'last': 0, 'alist': np.full((limit,), nan),
                    'blist': np.full((limit,), nan), 'rlist': np.zeros(limit),
                    'elist': np.zeros(limit), 'iord': np.zeros(limit, dtype=np.int32)}
        if complex_func:
            return (0j, 0j, {'real': infodict, 'imag': infodict})
        return (0.0, 0.0, infodict)
    flip, a, b = (b < a, min(a, b), max(a, b))
    if complex_func:
        def refunc(x, *args):
            return complex(func(x, *args)).real

        def imfunc(x, *args):
            return complex(func(x, *args)).imag
        re = quad(refunc, a, b, args, full_output, epsabs, epsrel, limit, points)
        im = quad(imfunc, a, b, args, full_output, epsabs, epsrel, limit, points)
        integral = re[0] + 1j * im[0]
        err = re[1] + 1j * im[1]
        if flip:
            integral = -integral
        if full_output:
            return integral, err, {'real': re[2:], 'imag': im[2:]}
        return integral, err
    retval = _quad(func, a, b, args, full_output, epsabs, epsrel, limit, points)
    if flip:
        retval = (-retval[0],) + retval[1:]
    ier = retval[-1]
    if ier == 0:
        return retval[:-1]
    msg = _limit_msg(limit) if ier == 1 else _MSGS.get(ier, 'Unknown error.')
    if ier in (1, 2, 3, 4, 5, 7):
        if full_output:
            return retval[:-1] + (msg,)
        warn(msg, 'IntegrationWarning')
        return retval[:-1]
    if epsabs <= 0 and epsrel < max(50 * _EPMACH, 5e-29):
        msg = "If 'epsabs'<=0, 'epsrel' must be greater than both 5e-29 and 50*(machine epsilon)."
    elif points is None:
        msg = "Invalid 'limit' argument. There must be at least one subinterval"
    else:
        msg = 'Number of break points (%d) must be less than subinterval limit (%d)' % (
            len(points), limit)
    raise ValueError(msg)


# --------------------------------------------------------- sampled data

def _samples(y, x, axis, what):
    y = asfloat(y)
    yr, back = rows(y, axis)
    N = yr.shape[1]
    xr = None
    if x is not None:
        x = asfloat(x)
        if len(x.shape) == 1:
            if x.shape[0] != N:
                raise ValueError('If given, length of x along axis must be the same as y.')
            xr = x
        elif len(x.shape) != len(y.shape):
            raise ValueError('If given, shape of x must be 1-D or the same as y.')
        else:
            xr, _ = rows(x, axis)
            if xr.shape[1] != N:
                raise ValueError('If given, length of x along axis must be the same as y.')
    return yr, xr, N, back


def _h(xr, nrows):
    # The spacings as a 2-D array, one row per row of y.
    if len(xr.shape) == 1:
        d = np.diff(xr)
        return np.array([d.tolist()] * nrows) if nrows > 1 else d.reshape((1, d.shape[0]))
    return np.diff(xr, axis=1)


def _basic_simpson(y, start, stop, h, dx):
    if h is None:
        result = np.sum(y[:, start:stop:2] + 4.0 * y[:, start + 1:stop + 1:2] +
                        y[:, start + 2:stop + 2:2], axis=1)
        return result * (dx / 3.0)
    h0 = h[:, start:stop:2]
    h1 = h[:, start + 1:stop + 1:2]
    hsum = h0 + h1
    hprod = h0 * h1
    h0divh1 = np.where(h1 != 0, h0 / np.where(h1 != 0, h1, 1.0), 0.0)
    inv = np.where(h0divh1 != 0, 1.0 / np.where(h0divh1 != 0, h0divh1, 1.0), 0.0)
    q = np.where(hprod != 0, hsum / np.where(hprod != 0, hprod, 1.0), 0.0)
    tmp = hsum / 6.0 * (y[:, start:stop:2] * (2.0 - inv) +
                        y[:, start + 1:stop + 1:2] * (hsum * q) +
                        y[:, start + 2:stop + 2:2] * (2.0 - h0divh1))
    return np.sum(tmp, axis=1)


def simpson(y, x=None, *, dx=1.0, axis=-1):
    if callable(y):
        raise TypeError("simpson integrates samples: simpson(y, x=None, dx=1.0, axis=-1); "
                        "for a function use quad")
    yr, xr, N, back = _samples(y, x, axis, 'simpson')
    nrows = yr.shape[0]
    h = _h(xr, nrows) if xr is not None else None
    if N % 2 == 0:
        if N == 2:
            last_dx = h[:, 0] if h is not None else dx
            result = 0.5 * last_dx * (yr[:, 1] + yr[:, 0])
        else:
            result = _basic_simpson(yr, 0, N - 3, h, dx)
            if h is not None:
                h0 = h[:, N - 3]
                h1 = h[:, N - 2]
            else:
                h0 = np.full((nrows,), float(dx))
                h1 = h0
            den = 6 * (h1 + h0)
            alpha = np.where(den != 0, (2 * h1 ** 2 + 3 * h0 * h1) / np.where(den != 0, den, 1.0), 0.0)
            den = 6 * h0
            beta = np.where(den != 0, (h1 ** 2 + 3.0 * h0 * h1) / np.where(den != 0, den, 1.0), 0.0)
            den = 6 * h0 * (h0 + h1)
            eta = np.where(den != 0, (1 * h1 ** 3) / np.where(den != 0, den, 1.0), 0.0)
            result = result + alpha * yr[:, N - 1] + beta * yr[:, N - 2] - eta * yr[:, N - 3]
    else:
        result = _basic_simpson(yr, 0, N - 2, h, dx)
    return scalar_or(back(result))


def scalar_or(r):
    if is_array(r) and len(r.shape) == 0:
        return scalar(r)
    return r


def trapezoid(y, x=None, dx=1.0, axis=-1):
    yr, xr, N, back = _samples(y, x, axis, 'trapezoid')
    if N < 2:
        return back(np.zeros(yr.shape[0]))
    d = _h(xr, yr.shape[0]) if xr is not None else dx
    return back(np.sum(d * (yr[:, 1:] + yr[:, :-1]) / 2.0, axis=1))


def cumulative_trapezoid(y, x=None, dx=1.0, axis=-1, initial=None):
    y = asfloat(y)
    nd = len(y.shape)
    yr, xr, N, back = _samples(y, x, axis, 'cumulative_trapezoid')
    if N == 0:
        raise ValueError('At least one point is required along `axis`.')
    d = _h(xr, yr.shape[0]) if xr is not None else dx
    res = np.cumsum(d * (yr[:, 1:] + yr[:, :-1]) / 2.0, axis=1) if N > 1 else \
        np.zeros((yr.shape[0], 0))
    if initial is not None:
        if initial != 0:
            raise ValueError('`initial` must be `None` or `0`.')
        res = np.concatenate((np.zeros((yr.shape[0], 1)), res), axis=1)
    if nd == 1:
        return res[0]
    ax = axis + nd if axis < 0 else axis
    return res.transpose() if ax == 0 else res


# ------------------------------------------------------------- tanh-sinh

def tanhsinh(f, a, b, *, args=(), log=False, maxlevel=None, minlevel=2, atol=None,
             rtol=None, preserve_shape=False, callback=None):
    # The built-in (ulab) double-exponential rule, returned as scipy's result
    # object. scipy's algorithm differs in detail; the integral agrees to the
    # tolerance.
    from ulab import scipy as _u
    if log:
        raise NotImplementedError("tanhsinh: log=True is not supported")
    if callback is not None:
        raise NotImplementedError("tanhsinh: callback= is not supported")
    if not isinstance(args, tuple):
        args = (args,)
    if is_array(a) or is_array(b) or isinstance(a, (list, tuple)) or isinstance(b, (list, tuple)):
        raise NotImplementedError("tanhsinh: array limits are not supported")
    a = float(a)
    b = float(b)
    eps = 2.220446049250313e-16
    tol = (eps ** 0.75) if rtol is None else float(rtol)
    levels = 10 if maxlevel is None else int(maxlevel)
    calls = [0]

    def g(x):
        calls[0] += 1
        return float(f(x, *args))
    if a == b:
        return OptimizeResult(success=True, status=0, integral=0.0, error=0.0, nfev=0,
                              maxlevel=0)
    sign = 1.0
    if b < a:
        a, b, sign = b, a, -1.0
    integral, error = _u.integrate.tanhsinh(g, a, b, levels=levels, eps=tol)
    bound = max(0.0 if atol is None else float(atol), tol * abs(integral))
    ok = error <= bound or error <= 1e-300
    return OptimizeResult(success=bool(ok), status=0 if ok else -2, integral=sign * integral,
                          error=error, nfev=calls[0], maxlevel=levels)


# ---------------------------------------------------- more of integrate

def romb(y, dx=1.0, axis=-1, show=False):
    yr, back = rows(asfloat(y), axis)
    Ninterv = yr.shape[1] - 1
    n = 1
    k = 0
    while n < Ninterv:
        n <<= 1
        k += 1
    if n != Ninterv:
        raise ValueError('Number of samples must be one plus a non-negative power of 2.')
    out = []
    for r in range(yr.shape[0]):
        yl = yr[r].tolist()
        R = {}
        h = Ninterv * float(dx)
        R[0, 0] = (yl[0] + yl[-1]) / 2.0 * h
        start = stop = step = Ninterv
        for i in range(1, k + 1):
            start >>= 1
            sl = yl[start:stop:step]
            step >>= 1
            R[i, 0] = 0.5 * (R[i - 1, 0] + h * sum(sl))
            for j in range(1, i + 1):
                prev = R[i, j - 1]
                R[i, j] = prev + (prev - R[i - 1, j - 1]) / ((1 << 2 * j) - 1)
            h /= 2.0
        out.append(R[k, k])
    return back(np.array(out))


def fixed_quad(func, a, b, args=(), n=5):
    from scipy.special import roots_legendre
    x, w = roots_legendre(n)
    if math.isinf(a) or math.isinf(b):
        raise ValueError('Gaussian quadrature is only available for finite limits.')
    y = (b - a) * (x + 1) / 2.0 + a
    return ((b - a) / 2.0 * float(np.sum(w * asfloat(func(y, *args)))), None)


def dblquad(func, a, b, gfun, hfun, args=(), epsabs=1.49e-08, epsrel=1.49e-08):
    # scipy's nquad order: the inner integral over y, func(y, x)
    def inner(x):
        lo = gfun(x) if callable(gfun) else gfun
        hi = hfun(x) if callable(hfun) else hfun
        return quad(func, lo, hi, args=(x,) + tuple(args), epsabs=epsabs, epsrel=epsrel)[0]
    return quad(inner, a, b, epsabs=epsabs, epsrel=epsrel)


def tplquad(func, a, b, gfun, hfun, qfun, rfun, args=(), epsabs=1.49e-08, epsrel=1.49e-08):
    def middle(x):
        lo = gfun(x) if callable(gfun) else gfun
        hi = hfun(x) if callable(hfun) else hfun

        def inner(y):
            zlo = qfun(x, y) if callable(qfun) else qfun
            zhi = rfun(x, y) if callable(rfun) else rfun
            return quad(func, zlo, zhi, args=(y, x) + tuple(args), epsabs=epsabs,
                        epsrel=epsrel)[0]
        return quad(inner, lo, hi, epsabs=epsabs, epsrel=epsrel)[0]
    return quad(middle, a, b, epsabs=epsabs, epsrel=epsrel)


from scipy._ivp import solve_ivp, odeint, OdeSolution, OdeResult
