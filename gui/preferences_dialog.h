// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// preferences_dialog.h — Edit > Preferences: every preference in one dialog,
// as FEMM 4.2 had, available with or without a document open.
//
// Pages, listed down the left (ten tabs did not fit across): General (the
// colours, one set for every view), a preprocessor and a postprocessor page
// for each of the four physics, and Scripting. Each page is one section of the shared preferences file (libfemm/femm_prefs.h), which
// femm_headless reads too, so a preference that changes computed numbers has
// the same effect in a script whether it runs in the GUI or headless. OK
// writes the file; Cancel leaves it, and the colours and the Python bridge,
// as they were.
#ifndef PREFERENCES_DIALOG_H
#define PREFERENCES_DIALOG_H

#include <QDialog>
#include <QColor>
#include <array>
#include <vector>

class QComboBox;
class QListWidget;
class QStackedWidget;
class PrePrefsPage;
class MagPostPrefsPage;
class ScalarPostPrefsPage;
class ScriptPrefsPage;

class PreferencesDialog : public QDialog {
    Q_OBJECT
public:
    // Page to open on: the general tab, or one physics' pre- or postprocessor.
    static int generalTab() { return 0; }
    static int preTab(int physics) { return 1 + physics; }
    static int postTab(int physics) { return 5 + physics; }
    static int scriptingTab() { return 9; }

    explicit PreferencesDialog(int initialTab = 0, QWidget *parent = nullptr);

    void accept() override;
    void reject() override;

private:
    QListWidget *m_list;      // one entry per page, all visible at once
    QStackedWidget *m_pages;
    void addPage(QWidget *page, const QString &name);
    QComboBox *m_colorList;
    std::vector<QColor> m_colorsAtOpen;   // for Cancel: colour edits apply at once
    // The display font (ViewFont): shown here, chosen with Change..., and
    // applied to the open views only when the dialog is closed with OK.
    class QLabel *m_fontLabel = nullptr;
    QString m_fontFamily;
    double m_fontSize = 8;
    bool m_fontBold = false;
    PrePrefsPage *m_pre[4];
    MagPostPrefsPage *m_magPost;
    ScalarPostPrefsPage *m_scalarPost[3];
    ScriptPrefsPage *m_script;
};

#endif // PREFERENCES_DIALOG_H
