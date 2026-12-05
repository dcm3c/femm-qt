// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

// scalar_prefs_dialog.cpp — see scalar_prefs_dialog.h.
// Ported from femm42src/femm/bv_Pref.cpp

#include "scalar_prefs_dialog.h"
#include "py_line_edit.h"
#include "femm_prefs.h"

#include <QCheckBox>
#include <QComboBox>
#include <QFormLayout>
#include <QGroupBox>
#include <QVBoxLayout>
#include <QtGlobal>

int ScalarPostPrefsPage::defaultDensityPlot(int physicsType)
{
    // current flow |V|, heat flow T, electrostatics V
    return (physicsType == 3) ? 1 : (physicsType == 2) ? 1 : 3;
}

ScalarPostPrefsPage::ScalarPostPrefsPage(int physicsType, QWidget *parent)
    : QWidget(parent), m_physics(physicsType)
{
    auto *mainLayout = new QVBoxLayout(this);

    // Display options
    auto *displayBox = new QGroupBox(tr("Display"));
    auto *dLayout = new QFormLayout(displayBox);

    m_smooth = new QCheckBox(tr("Smooth data"));
    m_legend = new QCheckBox(tr("Show legend"));
    m_grey = new QCheckBox(tr("Greyscale"));
    m_grid = new QCheckBox(tr("Show grid"));
    m_snap = new QCheckBox(tr("Snap to grid"));
    m_mesh = new QCheckBox(tr("Show mesh"));
    m_pts = new QCheckBox(tr("Show points"));
    m_names = new QCheckBox(tr("Show block names"));
    m_showContours = new QCheckBox((physicsType == 2) ? tr("Show temperature contours") : tr("Show potential contours"));
    m_showMask = new QCheckBox(tr("Show stress tensor mask"));

    dLayout->addRow(m_smooth);
    dLayout->addRow(m_legend);
    dLayout->addRow(m_grey);
    dLayout->addRow(m_grid);
    dLayout->addRow(m_snap);
    dLayout->addRow(m_mesh);
    dLayout->addRow(m_pts);
    dLayout->addRow(m_names);
    dLayout->addRow(m_showContours);
    // Heat flow has no stress-tensor integrals, so no mask to show: the box
    // exists (load/save use it) but is not offered.
    if (physicsType != 2) dLayout->addRow(m_showMask);
    else m_showMask->hide();
    mainLayout->addWidget(displayBox);

    // Numeric
    auto *numBox = new QGroupBox(tr("Numeric"));
    auto *nLayout = new QFormLayout(numBox);
    m_numContours = new PyLineEdit;
    nLayout->addRow(tr("Number of contours:"), m_numContours);
    m_plotPoints = new PyLineEdit;
    nLayout->addRow(tr("Plot points:"), m_plotPoints);
    mainLayout->addWidget(numBox);

    // Default modes
    auto *modeBox = new QGroupBox(tr("Default Modes"));
    auto *mLayout = new QFormLayout(modeBox);

    m_densityType = new QComboBox;
    m_densityType->addItem(tr("Off"));
    if (physicsType == 3) {
        m_densityType->addItem(tr("|V|"));
        m_densityType->addItem(tr("Re(V)"));
        m_densityType->addItem(tr("Im(V)"));
        m_densityType->addItem(tr("|J|"));
        m_densityType->addItem(tr("Re(J)"));
        m_densityType->addItem(tr("Im(J)"));
        m_densityType->addItem(tr("|E|"));
        m_densityType->addItem(tr("Re(E)"));
        m_densityType->addItem(tr("Im(E)"));
        m_densityType->addItem(tr("|Jc|"));
        m_densityType->addItem(tr("Re(Jc)"));
        m_densityType->addItem(tr("Im(Jc)"));
        m_densityType->addItem(tr("|Jd|"));
    } else if (physicsType == 2) {
        m_densityType->addItem(tr("T (temperature)"));
        m_densityType->addItem(tr("|F| (heat flux)"));
        m_densityType->addItem(tr("|G| (gradient)"));
    } else {
        m_densityType->addItem(tr("|D|"));
        m_densityType->addItem(tr("|E|"));
        m_densityType->addItem(tr("V (voltage)"));
        m_densityType->addItem(tr("Energy density"));
    }
    mLayout->addRow(tr("Density plot:"), m_densityType);

    m_editActionType = new QComboBox;
    m_editActionType->addItem(tr("Point values"));
    m_editActionType->addItem(tr("Contour"));
    m_editActionType->addItem(tr("Area"));
    mLayout->addRow(tr("Edit action:"), m_editActionType);
    m_vectorType = new QComboBox;
    m_vectorType->addItem(tr("Off"));
    if (physicsType == 2) {
        m_vectorType->addItem(tr("Heat Flux (F)"));
        m_vectorType->addItem(tr("Temperature Gradient (G)"));
    } else if (physicsType == 3) {
        // The Vector Plot dialog's own two: the widget draws J or E at the
        // phase on its slider, which covers FEMM 4.2's separate Re and Im.
        m_vectorType->addItem(tr("Current Density (J)"));
        m_vectorType->addItem(tr("Electric Field (E)"));
    } else {
        m_vectorType->addItem(tr("D (displacement)"));
        m_vectorType->addItem(tr("E (electric field)"));
    }
    mLayout->addRow(tr("Vector plot:"), m_vectorType);
    mainLayout->addWidget(modeBox);
    mainLayout->addStretch(1);

    load();
}

void ScalarPostPrefsPage::load()
{
    using namespace femmprefs;
    const std::string s = postSection(m_physics);
    m_smooth->setChecked(getBool(s, "Smooth", kSmooth));
    m_legend->setChecked(getBool(s, "ShowLegend", true));
    m_grey->setChecked(getBool(s, "Greyscale", false));
    m_grid->setChecked(getBool(s, "ShowGrid", false));
    m_snap->setChecked(getBool(s, "SnapToGrid", false));
    m_mesh->setChecked(getBool(s, "ShowMesh", false));
    m_pts->setChecked(getBool(s, "ShowPoints", true));
    m_names->setChecked(getBool(s, "ShowNames", false));
    m_showContours->setChecked(getBool(s, "ShowContours", true));
    m_showMask->setChecked(getBool(s, "ShowMask", false));
    m_numContours->setText(QString::number(getInt(s, "NumContours", 19)));
    m_plotPoints->setText(QString::number(getInt(s, "PlotPoints", 1500)));
    m_densityType->setCurrentIndex(getInt(s, "DensityPlot", defaultDensityPlot(m_physics)));
    m_editActionType->setCurrentIndex(getInt(s, "EditAction", 0));
    const int vt = getInt(s, "VectorPlot", 0);
    m_vectorType->setCurrentIndex((vt >= 0 && vt < m_vectorType->count()) ? vt : 0);
}

void ScalarPostPrefsPage::save()
{
    using namespace femmprefs;
    const std::string s = postSection(m_physics);
    setBool(s, "Smooth", m_smooth->isChecked());
    setBool(s, "ShowLegend", m_legend->isChecked());
    setBool(s, "Greyscale", m_grey->isChecked());
    setBool(s, "ShowGrid", m_grid->isChecked());
    setBool(s, "SnapToGrid", m_snap->isChecked());
    setBool(s, "ShowMesh", m_mesh->isChecked());
    setBool(s, "ShowPoints", m_pts->isChecked());
    setBool(s, "ShowNames", m_names->isChecked());
    setBool(s, "ShowContours", m_showContours->isChecked());
    setBool(s, "ShowMask", m_showMask->isChecked());
    setInt(s, "NumContours", qBound(4, (int)m_numContours->evaluateAsDouble(19), 999));
    setInt(s, "PlotPoints", qBound(10, (int)m_plotPoints->evaluateAsDouble(1500), 100000));
    setInt(s, "DensityPlot", m_densityType->currentIndex());
    setInt(s, "EditAction", m_editActionType->currentIndex());
    setInt(s, "VectorPlot", m_vectorType->currentIndex());
}
