// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors
//
// preferences_dialog.cpp — see preferences_dialog.h.

#include "preferences_dialog.h"
#include "pre_prefs_dialog.h"
#include "prefs_dialog.h"
#include "scalar_prefs_dialog.h"
#include "script_prefs_dialog.h"
#include "view_colors.h"
#include "results_widget.h"
#include "results_doc.h"
#include <QApplication>
#include "femm_prefs.h"

#include <QColorDialog>
#include <QComboBox>
#include <QFontDialog>
#include <QDialogButtonBox>
#include <QDoubleSpinBox>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QLabel>
#include <QMessageBox>
#include <QPushButton>
#include <QListWidget>
#include <QStackedWidget>
#include <QVBoxLayout>

PreferencesDialog::PreferencesDialog(int initialTab, QWidget *parent) : QDialog(parent)
{
    setWindowTitle(tr("Preferences"));
    for (int i = 0; i < CI_COUNT; i++) m_colorsAtOpen.push_back(viewColors().c[i]);

    auto *layout = new QVBoxLayout(this);
    // Ten pages do not fit across as tabs; a list down the left shows them all.
    m_list = new QListWidget;
    m_pages = new QStackedWidget;
    connect(m_list, &QListWidget::currentRowChanged, m_pages, &QStackedWidget::setCurrentIndex);

    // ---- General: the colours, one set for every view ----
    auto *general = new QWidget;
    auto *gLayout = new QVBoxLayout(general);
    auto *colorBox = new QGroupBox(tr("Colors"));
    auto *cLayout = new QHBoxLayout(colorBox);
    m_colorList = new QComboBox;
    for (int i = 0; i < CI_COUNT; i++) m_colorList->addItem(colorName(i));
    auto *modifyBtn = new QPushButton(tr("Modify..."));
    auto *resetBtn = new QPushButton(tr("Reset All"));
    cLayout->addWidget(m_colorList, 1);
    cLayout->addWidget(modifyBtn);
    cLayout->addWidget(resetBtn);
    gLayout->addWidget(colorBox);
    auto *colorNote = new QLabel(tr("These colours are used by every preprocessor and postprocessor view."));
    colorNote->setWordWrap(true);
    gLayout->addWidget(colorNote);

    // The display font: the text drawn in the views (block labels and names,
    // the density-plot legends, the BC and assignment legend). Applied on OK.
    m_fontFamily = viewColors().font.family;
    m_fontSize = viewColors().font.size;
    m_fontBold = viewColors().font.bold;
    auto *fontBox = new QGroupBox(tr("Display font"));
    auto *fLayout = new QVBoxLayout(fontBox);
    auto *fRow = new QHBoxLayout;
    m_fontLabel = new QLabel;
    auto *fontBtn = new QPushButton(tr("Change..."));
    auto *fontDefBtn = new QPushButton(tr("Default"));
    // The size on its own, keeping the family: macOS's default font
    // (.AppleSystemUIFont) is hidden from every font list, so through the
    // font dialog alone a bigger default font meant a different typeface.
    auto *fontSize = new QDoubleSpinBox;
    fontSize->setRange(4, 72);
    fontSize->setDecimals(1);
    fontSize->setSingleStep(1);
    fontSize->setSuffix(tr(" pt"));
    fontSize->setToolTip(tr("Size of the display font"));
    fRow->addWidget(m_fontLabel, 1);
    fRow->addWidget(new QLabel(tr("Size:")));
    fRow->addWidget(fontSize);
    fRow->addWidget(fontBtn);
    fRow->addWidget(fontDefBtn);
    fLayout->addLayout(fRow);
    auto *fontNote = new QLabel(tr("For the text in the views: block labels and names, the density plot "
                                   "legend and the boundary condition legend. The other legend text "
                                   "keeps its size relative to the block labels. Applied when this "
                                   "dialog is closed with OK."));
    fontNote->setWordWrap(true);
    fLayout->addWidget(fontNote);
    gLayout->addWidget(fontBox);
    auto showFont = [this, fontSize]() {
        ViewFont vf;
        vf.family = m_fontFamily;
        vf.size = m_fontSize;
        vf.bold = m_fontBold;
        m_fontLabel->setText(vf.describe());
        const QSignalBlocker block(fontSize);
        fontSize->setValue(m_fontSize);
    };
    showFont();
    connect(fontSize, &QDoubleSpinBox::valueChanged, this, [this, showFont](double v) {
        m_fontSize = v;
        showFont();
    });
    connect(fontBtn, &QPushButton::clicked, this, [this, showFont]() {
        ViewFont vf;
        vf.family = m_fontFamily;
        vf.size = m_fontSize;
        vf.bold = m_fontBold;
        bool ok = false;
        // Qt's own dialog, not the platform's: on macOS 27 the native Fonts panel
        // shows no OK or Cancel (Qt's buttons no longer appear on it), and
        // closing it is a cancel, so a font could not be chosen at all.
        const QFont chosen = QFontDialog::getFont(&ok, vf.make(QApplication::font(), 8), this,
                                                  tr("Display font"),
                                                  QFontDialog::DontUseNativeDialog);
        if (!ok) return;
        m_fontFamily = chosen.family() == QApplication::font().family() ? QString() : chosen.family();
        m_fontSize = std::clamp(chosen.pointSizeF() > 0 ? chosen.pointSizeF() : 8.0, 4.0, 72.0);
        m_fontBold = chosen.bold();
        showFont();
    });
    connect(fontDefBtn, &QPushButton::clicked, this, [this, showFont]() {
        m_fontFamily.clear();
        m_fontSize = 8;
        m_fontBold = false;
        showFont();
    });

    auto *where = new QLabel(tr("All preferences are kept in one file, read by femm_gui and "
                                "femm_headless alike:\n%1")
        .arg(QString::fromStdString(femmprefs::filePath())));
    where->setWordWrap(true);
    where->setTextInteractionFlags(Qt::TextSelectableByMouse);
    gLayout->addWidget(where);
    gLayout->addStretch(1);
    connect(modifyBtn, &QPushButton::clicked, this, [this]() {
        const int idx = m_colorList->currentIndex();
        if (idx < 0 || idx >= CI_COUNT) return;
        const QColor chosen = QColorDialog::getColor(viewColors().c[idx], this,
            tr("Choose color for: %1").arg(colorName(idx)));
        if (chosen.isValid()) viewColors().c[idx] = chosen;
    });
    connect(resetBtn, &QPushButton::clicked, this, [this]() {
        if (QMessageBox::question(this, tr("Reset Colors"),
                tr("Reset all colors to their defaults?"),
                QMessageBox::Ok | QMessageBox::Cancel) == QMessageBox::Ok)
            viewColors().resetDefaults();
    });
    addPage(general, tr("General"));

    // ---- one preprocessor and one postprocessor page per physics ----
    const QString names[4] = {tr("Magnetics"), tr("Electrostatics"), tr("Heat Flow"), tr("Current Flow")};
    for (int k = 0; k < 4; k++) {
        m_pre[k] = new PrePrefsPage(k);
        addPage(m_pre[k], tr("%1 Preprocessor").arg(names[k]));
    }
    m_magPost = new MagPostPrefsPage;
    addPage(m_magPost, tr("%1 Postprocessor").arg(names[0]));
    for (int k = 1; k < 4; k++) {
        m_scalarPost[k - 1] = new ScalarPostPrefsPage(k);
        addPage(m_scalarPost[k - 1], tr("%1 Postprocessor").arg(names[k]));
    }

    // ---- scripting ----
    m_script = new ScriptPrefsPage;
    addPage(m_script, tr("Scripting"));

    m_list->setCurrentRow((initialTab >= 0 && initialTab < m_list->count()) ? initialTab : 0);
    m_list->setFixedWidth(m_list->sizeHintForColumn(0) + 2 * m_list->frameWidth() + 8);
    auto *row = new QHBoxLayout;
    row->addWidget(m_list);
    row->addWidget(m_pages, 1);
    layout->addLayout(row, 1);

    auto *buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    connect(buttons, &QDialogButtonBox::accepted, this, &PreferencesDialog::accept);
    connect(buttons, &QDialogButtonBox::rejected, this, &PreferencesDialog::reject);
    layout->addWidget(buttons);
}

void PreferencesDialog::addPage(QWidget *page, const QString &name)
{
    m_list->addItem(name);
    m_pages->addWidget(page);
}

void PreferencesDialog::accept()
{
    // Another program may have written the file since this one read it; start
    // from what is there now, so only what this dialog shows is replaced.
    femmprefs::reload();
    for (auto *p : m_pre) p->save();
    m_magPost->save();
    for (auto *p : m_scalarPost) p->save();
    viewColors().font.family = m_fontFamily;      // the display font takes effect now
    viewColors().font.size = m_fontSize;
    viewColors().font.bold = m_fontBold;
    viewColors().save();
    m_script->save();
    if (!femmprefs::save() && !femmprefs::disabled())
        QMessageBox::warning(this, tr("Preferences"),
            tr("The preferences could not be written to\n%1")
                .arg(QString::fromStdString(femmprefs::filePath())));

    // As in FEMM 4.2 (femm.cpp re-scans every open document on OK), the shift
    // of H in permanent magnets applies at once to the magnetics solutions
    // already open: it is read each time H is computed, so their next point
    // value or integral uses it. Smoothing and the display settings are not
    // pushed; like FEMM 4.2, they reach windows opened after the change. Nor
    // are the density-plot bounds recomputed, which would discard ranges the
    // user has set.
    const bool shiftH = femmprefs::getBool(femmprefs::postSection(0), "ShiftH", femmprefs::kShiftH);
    for (QWidget *w : QApplication::allWidgets()) {
        if (auto *r = qobject_cast<ResultsWidget *>(w)) {
            if (r->document()) r->document()->ShiftH = shiftH;
            r->update();
        }
    }
    // Every view repaints, so the display font (and any colour) shows at once
    // in the preprocessor and in all four postprocessors' windows.
    for (QWidget *w : QApplication::allWidgets()) w->update();
    QDialog::accept();
}

void PreferencesDialog::reject()
{
    for (int i = 0; i < CI_COUNT && i < (int)m_colorsAtOpen.size(); i++)
        viewColors().c[i] = m_colorsAtOpen[i];
    ScriptPrefsPage::applySaved();   // undo a Re-detect with unsaved settings
    QDialog::reject();
}
