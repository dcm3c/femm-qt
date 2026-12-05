// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

// pre_prefs_dialog.cpp — see pre_prefs_dialog.h.

#include "pre_prefs_dialog.h"
#include "py_line_edit.h"
#include "femm_prefs.h"

#include <QCheckBox>
#include <QComboBox>
#include <QFormLayout>
#include <QGroupBox>
#include <QVBoxLayout>

PrePrefsPage::PrePrefsPage(int physicsType, QWidget *parent)
    : QWidget(parent), m_physics(physicsType)
{
    auto *mainLayout = new QVBoxLayout(this);

    // Display options
    auto *displayBox = new QGroupBox(tr("Display"));
    auto *dLayout = new QFormLayout(displayBox);
    m_showGrid = new QCheckBox(tr("Show Grid"));
    m_snapGrid = new QCheckBox(tr("Snap to Grid"));
    m_showNames = new QCheckBox(tr("Show Block Names"));
    dLayout->addRow(m_showGrid);
    dLayout->addRow(m_snapGrid);
    dLayout->addRow(m_showNames);
    m_showBCs = new QCheckBox(tr("Show BCs and Assignments"));
    dLayout->addRow(m_showBCs);
    mainLayout->addWidget(displayBox);

    // Default problem settings
    auto *defaultsBox = new QGroupBox(tr("Defaults for New Documents"));
    auto *dfLayout = new QFormLayout(defaultsBox);

    m_lengthUnits = new QComboBox;
    m_lengthUnits->addItem(tr("Inches"));
    m_lengthUnits->addItem(tr("Millimeters"));
    m_lengthUnits->addItem(tr("Centimeters"));
    m_lengthUnits->addItem(tr("Meters"));
    m_lengthUnits->addItem(tr("Mils"));
    m_lengthUnits->addItem(tr("Micrometers"));
    dfLayout->addRow(tr("Length Units:"), m_lengthUnits);

    m_problemType = new QComboBox;
    m_problemType->addItem(tr("Planar"));
    m_problemType->addItem(tr("Axisymmetric"));
    dfLayout->addRow(tr("Problem Type:"), m_problemType);

    m_precision = new PyLineEdit;
    dfLayout->addRow(tr("Precision:"), m_precision);
    m_minAngle = new PyLineEdit;
    dfLayout->addRow(tr("Min Angle (deg):"), m_minAngle);
    m_depth = new PyLineEdit;
    dfLayout->addRow(tr("Depth:"), m_depth);

    // magnetics and current flow have a frequency; the other two do not
    m_frequency = new PyLineEdit;
    if (physicsType == 0 || physicsType == 3)
        dfLayout->addRow(tr("Frequency (Hz):"), m_frequency);
    else
        m_frequency->hide();

    m_smartMesh = new QCheckBox(tr("Smart Mesh"));
    dfLayout->addRow(m_smartMesh);
    mainLayout->addWidget(defaultsBox);
    mainLayout->addStretch(1);

    load();
}

void PrePrefsPage::load()
{
    using namespace femmprefs;
    const std::string s = preSection(m_physics);
    // The defaults here are the documents' own (MagDocument::NewDocument and
    // its siblings), so "not set" means the same thing in both programs.
    m_showGrid->setChecked(getBool(s, "ShowGrid", true));
    m_snapGrid->setChecked(getBool(s, "SnapToGrid", false));
    m_showNames->setChecked(getBool(s, "ShowNames", true));
    m_showBCs->setChecked(getBool(s, "ShowBCs", false));
    m_lengthUnits->setCurrentIndex(getInt(s, "LengthUnits", 1));
    m_problemType->setCurrentIndex(getInt(s, "ProblemType", 0));
    m_precision->setText(QString::number(getDouble(s, "Precision", 1e-8), 'g', 15));
    m_minAngle->setText(QString::number(getDouble(s, "MinAngle", 30), 'g', 15));
    m_depth->setText(QString::number(getDouble(s, "Depth", 1), 'g', 15));
    m_smartMesh->setChecked(getBool(s, "SmartMesh", true));
    const double defFreq = (m_physics == 3) ? 60.0 : 0.0;
    m_frequency->setText(QString::number(getDouble(s, "Frequency", defFreq), 'g', 15));
}

void PrePrefsPage::save()
{
    using namespace femmprefs;
    const std::string s = preSection(m_physics);
    setBool(s, "ShowGrid", m_showGrid->isChecked());
    setBool(s, "SnapToGrid", m_snapGrid->isChecked());
    setBool(s, "ShowNames", m_showNames->isChecked());
    setBool(s, "ShowBCs", m_showBCs->isChecked());
    setInt(s, "LengthUnits", m_lengthUnits->currentIndex());
    setInt(s, "ProblemType", m_problemType->currentIndex());
    setDouble(s, "Precision", m_precision->evaluateAsDouble(1e-8));
    setDouble(s, "MinAngle", m_minAngle->evaluateAsDouble(30));
    setDouble(s, "Depth", m_depth->evaluateAsDouble(1));
    setBool(s, "SmartMesh", m_smartMesh->isChecked());
    if (m_physics == 0 || m_physics == 3)
        setDouble(s, "Frequency", m_frequency->evaluateAsDouble(m_physics == 3 ? 60.0 : 0.0));
}
