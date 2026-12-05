// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

// scalar_prefs_dialog.h — the electrostatics, heat flow and current flow
// postprocessor pages of the Preferences dialog (preferences_dialog.h). The
// values live in libfemm/femm_prefs.h's file, section
// "<physics> postprocessor", where femm_headless reads the ones that change
// computed numbers too (smoothing).
#ifndef SCALAR_PREFS_DIALOG_H
#define SCALAR_PREFS_DIALOG_H

#include <QWidget>

class QCheckBox;
class QComboBox;
class PyLineEdit;

class ScalarPostPrefsPage : public QWidget {
    Q_OBJECT
public:
    // physicsType 1 electrostatics, 2 heat flow, 3 current flow
    explicit ScalarPostPrefsPage(int physicsType, QWidget *parent = nullptr);

    void load();   // widgets <- preferences store
    void save();   // preferences store <- widgets (the caller writes the file)

    // The density plot a fresh solution of this physics opens with when no
    // preference is stored.
    static int defaultDensityPlot(int physicsType);

private:
    int m_physics;
    QCheckBox *m_smooth, *m_legend, *m_grey;
    QCheckBox *m_grid, *m_snap, *m_mesh, *m_pts, *m_names;
    QCheckBox *m_showContours, *m_showMask;
    PyLineEdit *m_numContours, *m_plotPoints;
    QComboBox *m_densityType, *m_editActionType, *m_vectorType;
};

#endif // SCALAR_PREFS_DIALOG_H
