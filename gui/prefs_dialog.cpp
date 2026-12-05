// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

// prefs_dialog.cpp — see prefs_dialog.h.

#include "prefs_dialog.h"
#include "py_line_edit.h"
#include "femm_prefs.h"

#include <QCheckBox>
#include <QComboBox>
#include <QFormLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QVBoxLayout>
#include <QtGlobal>

MagPostPrefsPage::MagPostPrefsPage(QWidget *parent) : QWidget(parent)
{
    auto *mainLayout = new QVBoxLayout(this);

    // --- Display options ---
    auto *displayBox = new QGroupBox(tr("Display"));
    auto *dLayout = new QVBoxLayout(displayBox);
    auto *dRow1 = new QHBoxLayout;
    auto *dRow2 = new QHBoxLayout;
    m_smooth = new QCheckBox(tr("Smoothing"));
    m_legend = new QCheckBox(tr("Show Legend"));
    m_grey = new QCheckBox(tr("Greyscale"));
    m_shiftH = new QCheckBox(tr("Shift H (PM)"));
    dRow1->addWidget(m_smooth); dRow1->addWidget(m_legend);
    dRow1->addWidget(m_grey); dRow1->addWidget(m_shiftH);
    m_grid = new QCheckBox(tr("Grid"));
    m_snap = new QCheckBox(tr("Snap"));
    m_mesh = new QCheckBox(tr("Mesh"));
    m_pts = new QCheckBox(tr("Points"));
    m_names = new QCheckBox(tr("Names"));
    dRow2->addWidget(m_grid); dRow2->addWidget(m_snap);
    dRow2->addWidget(m_mesh);
    dRow2->addWidget(m_pts); dRow2->addWidget(m_names);
    dLayout->addLayout(dRow1);
    dLayout->addLayout(dRow2);

    auto *dRow3 = new QHBoxLayout;
    m_showAr = new QCheckBox(tr("Real A Contours"));
    m_showAi = new QCheckBox(tr("Imag A Contours"));
    m_showMask = new QCheckBox(tr("Show Mask"));
    dRow3->addWidget(m_showAr); dRow3->addWidget(m_showAi);
    dRow3->addWidget(m_showMask);
    dLayout->addLayout(dRow3);
    mainLayout->addWidget(displayBox);

    // --- Numeric settings ---
    auto *numBox = new QGroupBox(tr("Numeric"));
    auto *numForm = new QFormLayout(numBox);
    m_numContours = new PyLineEdit;
    numForm->addRow(tr("Number of contours:"), m_numContours);
    m_plotPoints = new PyLineEdit;
    numForm->addRow(tr("Plot points:"), m_plotPoints);
    mainLayout->addWidget(numBox);

    // --- Mode selectors ---
    auto *modeBox = new QGroupBox(tr("Default Modes"));
    auto *modeForm = new QFormLayout(modeBox);
    m_densityType = new QComboBox;
    m_densityType->addItem(tr("No density plot"));
    m_densityType->addItem(tr("|B| (magnitude)"));
    m_densityType->addItem(tr("|H| (magnitude)"));
    m_densityType->addItem(tr("|J| (current density)"));
    m_densityType->addItem(tr("log |B|"));
    modeForm->addRow(tr("Density plot:"), m_densityType);
    m_editActionType = new QComboBox;
    m_editActionType->addItem(tr("Point values"));
    m_editActionType->addItem(tr("Contour"));
    m_editActionType->addItem(tr("Area"));
    modeForm->addRow(tr("Edit action:"), m_editActionType);
    m_vectorType = new QComboBox;
    m_vectorType->addItem(tr("Off"));
    m_vectorType->addItem(tr("Flux Density (B)"));
    m_vectorType->addItem(tr("Field Intensity (H)"));
    modeForm->addRow(tr("Vector plot:"), m_vectorType);
    mainLayout->addWidget(modeBox);
    mainLayout->addStretch(1);

    load();
}

void MagPostPrefsPage::load()
{
    using namespace femmprefs;
    const std::string s = postSection(0);
    m_smooth->setChecked(getBool(s, "Smooth", kSmooth));
    m_legend->setChecked(getBool(s, "ShowLegend", true));
    m_grey->setChecked(getBool(s, "Greyscale", false));
    m_grid->setChecked(getBool(s, "ShowGrid", false));
    m_snap->setChecked(getBool(s, "SnapToGrid", false));
    m_mesh->setChecked(getBool(s, "ShowMesh", false));
    m_pts->setChecked(getBool(s, "ShowPoints", true));
    m_names->setChecked(getBool(s, "ShowNames", false));
    m_showAr->setChecked(getBool(s, "ShowRealContours", true));
    m_showAi->setChecked(getBool(s, "ShowImagContours", false));
    m_showMask->setChecked(getBool(s, "ShowMask", false));
    m_shiftH->setChecked(getBool(s, "ShiftH", kShiftH));
    m_numContours->setText(QString::number(getInt(s, "NumContours", 19)));
    m_plotPoints->setText(QString::number(getInt(s, "PlotPoints", 1500)));
    m_densityType->setCurrentIndex(getInt(s, "DensityPlot", 1));
    m_editActionType->setCurrentIndex(getInt(s, "EditAction", 0));
    m_vectorType->setCurrentIndex(getInt(s, "VectorPlot", 0));
}

void MagPostPrefsPage::save()
{
    using namespace femmprefs;
    const std::string s = postSection(0);
    setBool(s, "Smooth", m_smooth->isChecked());
    setBool(s, "ShowLegend", m_legend->isChecked());
    setBool(s, "Greyscale", m_grey->isChecked());
    setBool(s, "ShowGrid", m_grid->isChecked());
    setBool(s, "SnapToGrid", m_snap->isChecked());
    setBool(s, "ShowMesh", m_mesh->isChecked());
    setBool(s, "ShowPoints", m_pts->isChecked());
    setBool(s, "ShowNames", m_names->isChecked());
    setBool(s, "ShowRealContours", m_showAr->isChecked());
    setBool(s, "ShowImagContours", m_showAi->isChecked());
    setBool(s, "ShowMask", m_showMask->isChecked());
    setBool(s, "ShiftH", m_shiftH->isChecked());
    setInt(s, "NumContours", qBound(4, (int)m_numContours->evaluateAsDouble(19), 999));
    setInt(s, "PlotPoints", qBound(10, (int)m_plotPoints->evaluateAsDouble(1500), 100000));
    setInt(s, "DensityPlot", m_densityType->currentIndex());
    setInt(s, "EditAction", m_editActionType->currentIndex());
    setInt(s, "VectorPlot", m_vectorType->currentIndex());
}
