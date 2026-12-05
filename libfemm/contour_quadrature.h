// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// contour_quadrature.h - integrate along a postprocessor contour element by
// element, exactly for the field the solution holds.
//
// WHY. The line integrals used to sample a fixed number of points on each
// segment of the contour (FEMM 4.2: 400) and sum by the midpoint rule. Any
// fixed count is wrong somewhere: a one-degree chord of an arc is about one
// element long and 400 samples on it is hundreds per element, while a single
// 0.5 m segment across a 1.5 mm conducting strip got one or two samples in the
// strip and read 6% low (a femm group report, November 2026). A sample that
// fell off the mesh also cost a search of the whole mesh, which made a contour
// in a hole take minutes.
//
// HOW. Each segment is walked through the mesh and split where it crosses an
// element edge, so every piece lies in one element; the piece's ends may be
// the segment's own ends, inside an element. Within an element the solution
// is a polynomial: the flux density or field is constant (smoothing off) or
// linear (smoothing on), so B.n, H.t, D.n, F.n, J.n are of degree <= 1 along a
// piece, the Maxwell stress tensor (B^2) of degree 2, and torque, or force
// with the axisymmetric 2*pi*r weight, of degree 3. Three-point Gauss-Legendre
// quadrature is exact to degree 5, so every integral is the exact integral of
// the computed field, with margin. The cost is three evaluations per element
// crossed. Stretches of the contour off the mesh (in a hole, outside the
// model) contribute nothing, and cost one pass over the elements to find where
// the contour comes back, not one per sample.
//
// THE SIDE RULE is unchanged: with offsetLeft, the integration line is moved
// 1e-6 drawing units to the left of the contour, so a contour along an
// interface is integrated on its left side, and one along the outer boundary
// drawn with the model on its right is entirely off the mesh (zero).
#pragma once

#include "complex.h"

#include <algorithm>
#include <vector>

namespace femmcq {

// Three-point Gauss-Legendre on [-1, 1]: exact for polynomials of degree <= 5.
inline constexpr double kGx[3] = {-0.77459666924148337704, 0.0, 0.77459666924148337704};
inline constexpr double kGw[3] = {5.0 / 9.0, 8.0 / 9.0, 5.0 / 9.0};

// The parameter interval [ta, tb] of the line A + u*D that lies in the
// triangle (x[i], y[i]), with the same small tolerance at the edges as the
// point-location test (so a line along a shared edge belongs to both).
inline bool clipLine(const double x[3], const double y[3], CComplex A, CComplex D,
                     double &ta, double &tb)
{
    const double area2 = (x[1] - x[0]) * (y[2] - y[0]) - (y[1] - y[0]) * (x[2] - x[0]);
    if (area2 == 0) return false;
    const double s = (area2 > 0) ? 1.0 : -1.0;
    ta = -1e300;
    tb = 1e300;
    for (int i = 0; i < 3; i++) {
        const int k = (i + 1) % 3;
        const double ex = x[k] - x[i], ey = y[k] - y[i];
        // inside means s * cross(edge, point - vertex) >= -tol; linear in u
        const double g0 = s * (ex * (A.im - y[i]) - ey * (A.re - x[i]));
        const double g1 = s * (ex * D.im - ey * D.re);
        const double tol = 1.0e-12 * (ex * ex + ey * ey);
        if (g1 == 0) {
            if (g0 < -tol) return false;
        } else if (g1 > 0) {
            ta = std::max(ta, (-tol - g0) / g1);
        } else {
            tb = std::min(tb, (-tol - g0) / g1);
        }
    }
    return tb > ta;
}

// Calls fn(pt, t, n, w, elm) at every quadrature point of the contour: pt is
// the point (moved to the left with offsetLeft), t the unit tangent, n = I*t
// the left normal, w the weight as a length in drawing units (the pieces'
// weights add up to the length of contour on the mesh), elm the element the
// point lies in. Nodes need .x and .y, elements .p[3]; NumList/ConList are
// each node's element list, as the results documents keep them.
template <class NodeV, class ElemV, class Fn>
void forEachQuadraturePoint(const NodeV &nodes, const ElemV &elems,
                            const std::vector<int> &NumList,
                            const std::vector<std::vector<int>> &ConList,
                            const std::vector<CComplex> &contour, bool offsetLeft, Fn &&fn)
{
    const int ne = (int)elems.size();
    if (ne == 0) return;
    auto clipElem = [&](int e, CComplex A, CComplex D, double &ta, double &tb) {
        double x[3], y[3];
        for (int j = 0; j < 3; j++) {
            x[j] = nodes[elems[e].p[j]].x;
            y[j] = nodes[elems[e].p[j]].y;
        }
        return clipLine(x, y, A, D, ta, tb);
    };

    int hint = -1;   // the last element used: the next one shares a node with it
    for (size_t s = 1; s < contour.size(); s++) {
        const CComplex P0 = contour[s - 1], D = contour[s] - contour[s - 1];
        const double L = abs(D);
        if (!(L > 0)) continue;
        const CComplex t = D / L;
        const CComplex n(-t.im, t.re);
        const CComplex A = offsetLeft ? P0 + n * 1.e-06 : P0;
        const double eps = 1e-12;   // in units of the segment's parameter

        double u = 0;
        for (int guard = 0; u < 1 - eps && guard < 4 * ne + 16; guard++) {
            // The element that carries the line furthest beyond u. Looking at
            // the elements around the previous one first; if none of them
            // contains u (the walk's first step, or after a gap), all of them.
            int best = -1;
            double bestTb = u + eps;
            auto consider = [&](int e) {
                double ta, tb;
                if (clipElem(e, A, D, ta, tb) && ta <= u + eps && tb > bestTb) {
                    best = e;
                    bestTb = tb;
                }
            };
            if (hint >= 0) {
                consider(hint);
                for (int j = 0; j < 3; j++) {
                    const int nd = elems[hint].p[j];
                    for (int m = 0; m < NumList[nd]; m++) consider(ConList[nd][m]);
                }
            }
            if (best < 0) {
                // One pass over all elements: the one containing u if any, and
                // otherwise (u is off the mesh) where the line next enters it.
                double next = 1e300;
                int ent = -1;
                for (int e = 0; e < ne; e++) {
                    double ta, tb;
                    if (!clipElem(e, A, D, ta, tb)) continue;
                    if (ta <= u + eps) {
                        if (tb > bestTb) { best = e; bestTb = tb; }
                    } else if (tb > ta + eps && ta < next) {
                        next = ta;
                        ent = e;
                    }
                }
                if (best < 0) {
                    if (ent < 0 || next >= 1 - eps) break;
                    u = next;
                    hint = ent;
                    continue;
                }
            }

            // The piece [u, ue] lies in element best; ue < 1 when the segment
            // goes on into the next element, = 1 when it ends inside this one.
            const double ue = std::min(bestTb, 1.0);
            const double h = ue - u;
            for (int k = 0; k < 3; k++) {
                const double uk = u + 0.5 * h * (1.0 + kGx[k]);
                fn(A + uk * D, t, n, 0.5 * h * L * kGw[k], best);
            }
            u = ue;
            hint = best;
        }
    }
}

} // namespace femmcq
