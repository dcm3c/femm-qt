// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker

// fullmatrix.h — small dense complex matrix with a Gaussian-elimination solver.
// Moved here from solvers/common and relicensed MIT so the MIT femm_common
// library can use it.

#ifndef FEMM_FULLMATRIX_H
#define FEMM_FULLMATRIX_H

#include "complex.h"

class CFullMatrix{

	public:

		// data members
		CComplex **M;			// Matrix on LHS
		CComplex *b;			// vector on RHS
		int n;				// dimension of the matrix

		// member functions
		CFullMatrix();
		CFullMatrix(int d);
		~CFullMatrix();
		void Wipe();
		int Create(int d);
		int GaussSolve();

	private:

};

// (The scripting layer's dense linear algebra, femm_linalg, is in
// libfemm/dense_linalg.h since 26 Nov 2026: LAPACK, which the solvers do not link.)

#endif // FEMM_FULLMATRIX_H
