// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

// pre_prefs_dialog.h — one physics' preprocessor page of the Preferences
// dialog (preferences_dialog.h). Each physics has its own, as in FEMM 4.2.
// The values live in libfemm/femm_prefs.h's file, section
// "<physics> preprocessor", where femm_headless reads the new-document
// defaults too.
#ifndef PRE_PREFS_DIALOG_H
#define PRE_PREFS_DIALOG_H

#include <QWidget>

class QCheckBox;
class QComboBox;
class PyLineEdit;

class PrePrefsPage : public QWidget {
    Q_OBJECT
public:
    explicit PrePrefsPage(int physicsType, QWidget *parent = nullptr);

    void load();   // widgets <- preferences store
    void save();   // preferences store <- widgets (the caller writes the file)

private:
    int m_physics;
    QCheckBox *m_showGrid, *m_snapGrid, *m_showNames, *m_showBCs, *m_smartMesh;
    PyLineEdit *m_precision, *m_minAngle, *m_depth, *m_frequency;
    QComboBox *m_lengthUnits, *m_problemType;
};

#endif // PRE_PREFS_DIALOG_H
