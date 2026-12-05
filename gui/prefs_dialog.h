// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

// prefs_dialog.h — the magnetics postprocessor page of the Preferences dialog
// (preferences_dialog.h). Ported from femm42src/femm/viewpref.cpp. The values
// live in libfemm/femm_prefs.h's file, section "magnetics postprocessor",
// where femm_headless reads the ones that change computed numbers too
// (smoothing, shift of H in magnets).
#ifndef PREFS_DIALOG_H
#define PREFS_DIALOG_H

#include <QWidget>

class QCheckBox;
class QComboBox;
class PyLineEdit;

class MagPostPrefsPage : public QWidget {
    Q_OBJECT
public:
    explicit MagPostPrefsPage(QWidget *parent = nullptr);

    void load();   // widgets <- preferences store
    void save();   // preferences store <- widgets (the caller writes the file)

private:
    QCheckBox *m_smooth, *m_legend, *m_grey;
    QCheckBox *m_grid, *m_snap, *m_mesh, *m_pts, *m_names;
    QCheckBox *m_showAr, *m_showAi, *m_showMask;
    QCheckBox *m_shiftH;
    PyLineEdit *m_numContours, *m_plotPoints;
    QComboBox *m_densityType, *m_editActionType, *m_vectorType;
};

#endif // PREFS_DIALOG_H
