// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// script_prefs_dialog.h - the Scripting page of the Preferences dialog
// (preferences_dialog.h): which CPython the matplotlib bridge should use.
//
// The values live in libfemm/femm_prefs.h's file, section "scripting", so
// femm_headless picks the same interpreter as the GUI (applySaved() is called
// by both programs at startup).
#ifndef SCRIPT_PREFS_DIALOG_H
#define SCRIPT_PREFS_DIALOG_H

#include <QWidget>

class QComboBox;
class QLabel;
class QLineEdit;

class ScriptPrefsPage : public QWidget {
    Q_OBJECT
public:
    explicit ScriptPrefsPage(QWidget *parent = nullptr);

    void load();   // widgets <- preferences store
    void save();   // preferences store <- widgets, and applied to the bridge

    // Read the stored preferences and apply them to the bridge. Called once at
    // startup, before any script runs.
    static void applySaved();

private slots:
    void onBrowse();
    void onDetect();

private:
    void refreshStatus();

    QLineEdit *m_interpreter;
    QComboBox *m_backend;
    QLabel *m_status;
};

#endif  // SCRIPT_PREFS_DIALOG_H
