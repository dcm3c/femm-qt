// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

// mainwindow.cpp — FEMM Qt main window
// Switches between preprocessor and postprocessor menus/toolbars
// based on the active MDI tab type.
#include "mainwindow.h"
#include "femm_resource.h"
#include "build_info.h"
#include "py_console.h"
#include "preferences_dialog.h"
#include "scalar_prefs_dialog.h"
#include "femm_prefs.h"
#include "coord_display.h"
#include "editor_widget.h"
#include "results_widget.h"
#include "scalar_results_widget.h"
#include "vector_choice.h"
#include "elec_results_doc.h"
#include "heat_results_doc.h"
#include "heat_document.h"
#include "curr_document.h"
#include "heat_matlib_dialog.h"
#include "curr_matlib_dialog.h"
#include "heat_handler.h"
#include "curr_results_doc.h"
#include "py_mag_postproc.h"
#include "py_elec_editor.h"
#include "py_elec_postproc.h"
#include "py_heat_editor.h"
#include "py_heat_postproc.h"
#include "py_curr_editor.h"
#include "py_curr_postproc.h"
#include "prop_list_dialog.h"
#include "matlib_dialog.h"
#include "elec_matlib_dialog.h"
#include "problem_dialog.h"
#include "mag_document.h"
#include "elec_document.h"
#include "results_doc.h"
#include "postproc_select.h"
#include "py_state.h"
#include "py_mag_editor.h"
#include "tcp_server.h"
#include "output_dialog.h"
#include "copy_move_dialog.h"
#include "solver_progress_dialog.h"
#include "complex.h"

#include <QMenuBar>
#include <QSocketNotifier>
#include <QToolBar>
#include <QStatusBar>
#include <QLabel>
#include <QMessageBox>
#include <QApplication>
#include <QKeyEvent>
#include <QClipboard>
#include <QPixmap>
#include <QFileDialog>
#include <QInputDialog>
#include <QMdiSubWindow>
#include <QPushButton>
#include <QHBoxLayout>
#include <QVBoxLayout>
#include <QFormLayout>
#include <QGroupBox>
#include <QTimer>
#include <QMimeData>
#include <QDragEnterEvent>
#include <QDropEvent>
#include <QFileOpenEvent>
#include <QUrl>
#include <QComboBox>
#include <QDialogButtonBox>
#include <QDialog>
#include <QScrollArea>
#include <QScreen>
#include <QSettings>
#include <QDesktopServices>

#include "py_line_edit.h"
#include "dxf_io.h"

static bool femmOpenable(const QString &path);

static QIcon icon(const char *name)
{
    return QIcon(QString(":/icons/%1.png").arg(name));
}

MainWindow::MainWindow(TcpServer *server, QWidget *parent)
    : QMainWindow(parent)
    , m_server(server)
{
    setWindowTitle("femm");
    resize(1024, 768);

    m_mdiArea = new QMdiArea(this);
    // Closing a tab returns to the most-recently-used one (e.g. close doc2.ans
    // -> back to doc2.fem), not Qt's default creation-order fallback.
    m_mdiArea->setActivationOrder(QMdiArea::ActivationHistoryOrder);
    m_mdiArea->setViewMode(QMdiArea::TabbedView);
    m_mdiArea->setTabsClosable(true);
    m_mdiArea->setTabPosition(QTabWidget::South);
    m_mdiArea->setDocumentMode(true);
    setCentralWidget(m_mdiArea);

    // Style checked toolbar buttons
    setStyleSheet(
        "QToolBar QToolButton:checked {"
        "  background-color: #d0d0d0;"
        "  border: 1px inset #808080;"
        "}"
    );

    createCommonMenus();
    createPreprocessorUI();
    createPostprocessorUI();
    createLeftToolbars();
    createStatusBar();

    // Python console: constructed eagerly (hidden) so the interpreter's
    // VM-loop hook is installed even if the user never opens the console.
    // That hook pumps the Qt event loop during a running script (keeping the
    // UI alive) and is what lets Esc interrupt. showPyConsole() just reveals it.
    m_pyConsole = new PyConsole(this);
    addDockWidget(Qt::BottomDockWidgetArea, m_pyConsole);
    m_pyConsole->hide();
    connect(m_pyConsole, &PyConsole::scriptRunningChanged, this, [this](bool running) {
        if (running)
            statusBar()->showMessage(tr("Script running - press Esc to stop"));
        else
            statusBar()->clearMessage();
    });
    // Esc interrupts a running script, application-wide (see eventFilter()).
    qApp->installEventFilter(this);
    // Files dropped anywhere on the window open as File>Open would. Child
    // widgets that do not take drops themselves pass the drag up to here.
    setAcceptDrops(true);

    // Window control buttons on the right side of the menu bar
    {
        auto *spacer = new QWidget;
        spacer->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
        menuBar()->setCornerWidget(spacer, Qt::TopLeftCorner);

        m_winButtons = new QWidget;
        auto *winBtns = m_winButtons;
        auto *lay = new QHBoxLayout(winBtns);
        lay->setContentsMargins(0, 0, 4, 0);
        lay->setSpacing(2);
        auto mkBtn = [](const QString &text) {
            auto *b = new QPushButton(text);
            b->setFixedSize(26, 20);
            b->setFlat(true);
            b->setFont(QFont(b->font().family(), 10));
            return b;
        };
        auto *minBtn = mkBtn(QStringLiteral("\u2014"));   // —
        auto *maxBtn = mkBtn(QStringLiteral("\u25a1"));   // □
        auto *closeBtn = mkBtn(QStringLiteral("\u2715")); // ✕
        lay->addWidget(minBtn);
        lay->addWidget(maxBtn);
        lay->addWidget(closeBtn);
        menuBar()->setCornerWidget(winBtns, Qt::TopRightCorner);

        connect(minBtn, &QPushButton::clicked, [this]() {
            auto *sub = m_mdiArea->activeSubWindow();
            if (sub) sub->showMinimized();
        });
        connect(maxBtn, &QPushButton::clicked, [this]() {
            auto *sub = m_mdiArea->activeSubWindow();
            if (!sub) return;
            if (sub->isMaximized()) sub->showNormal();
            else sub->showMaximized();
        });
        connect(closeBtn, &QPushButton::clicked, [this]() {
            auto *sub = m_mdiArea->activeSubWindow();
            if (sub) sub->close();
        });
    }

    // Start with empty UI (no document open yet)
    showEmptyUI();

    // Switch UI when active tab changes
    connect(m_mdiArea, &QMdiArea::subWindowActivated,
            this, &MainWindow::onSubWindowActivated);

    // Drive the IPC server from socket-readable events instead of polling
    // on a 10ms QTimer. QSocketNotifier integrates with Qt's event loop and
    // wakes the GUI thread the moment data arrives on the socket — zero
    // polling latency. We need two notifiers: one on the listen socket
    // (fires when a new client connection is pending) and one on the
    // client socket (fires when a command arrives). The client notifier
    // is created lazily after acceptClient() succeeds, since we don't
    // have a client socket FD until then.
    if (m_server && m_server->isListening()) {
        m_listenNotifier = new QSocketNotifier(
            (qintptr)m_server->listenSocket(), QSocketNotifier::Read, this);
        connect(m_listenNotifier, &QSocketNotifier::activated,
                this, &MainWindow::onListenSocketReady);
    }

    // Throttle ticker for MDI subwindow repaints during action-command
    // bursts (e.g. a script drawing a motor with thousands of
    // mi_addnode/mi_addsegment calls). 100ms = ~10 FPS visual progress
    // during long bursts. Self-stopping when nothing is dirty.
    m_repaintTicker = new QTimer(this);
    m_repaintTicker->setInterval(100);
    connect(m_repaintTicker, &QTimer::timeout,
            this, &MainWindow::onRepaintTick);
}

MainWindow::~MainWindow() {}

void MainWindow::onListenSocketReady()
{
    if (!m_server || !m_server->isListening()) return;
    // processEvents() will accept the pending connection and set up the
    // client socket. After it returns, check whether a client is now
    // connected and (if so) attach a notifier to its socket so subsequent
    // command bytes wake us up immediately.
    m_server->processEvents();
    if (m_server->clientSocket() != INVALID_SOCK && !m_clientNotifier) {
        m_clientNotifier = new QSocketNotifier(
            (qintptr)m_server->clientSocket(), QSocketNotifier::Read, this);
        connect(m_clientNotifier, &QSocketNotifier::activated,
                this, &MainWindow::onClientSocketReady);
    }
}

void MainWindow::onClientSocketReady()
{
    if (!m_server || !m_server->isListening()) return;
    // processEvents() will recv() any complete commands and run them.
    // If the client disconnected during processing, tear down the
    // notifier so we don't get spurious activations on the closed FD.
    m_server->processEvents();
    if (m_server->clientSocket() == INVALID_SOCK && m_clientNotifier) {
        m_clientNotifier->setEnabled(false);
        m_clientNotifier->deleteLater();
        m_clientNotifier = nullptr;
    }
}

// ================================================================
// Throttled MDI repaint after action commands
// ================================================================
//
// Each action command (mi_addnode etc.) calls scheduleDelayedRepaint via
// the IPC post-command callback. The first command after a quiet period
// gets an immediate repaint (so one-shot interactive commands feel
// snappy), and starts a 100ms ticker. Subsequent commands within the
// same burst just set a dirty flag, and the ticker fires every 100ms
// to do a coalesced repaint that catches all dirtying since the last
// tick. When a tick finds the flag clean (no commands since the last
// tick), the ticker stops itself — zero idle CPU.
//
// For a motor-drawing script that fires ~2500 actions in ~0.5s, this
// reduces repaint frequency from "one per command" (~hundreds of paints)
// to "one immediate + ~5 throttled + 1 final" (~7 paints). Combined with
// the previous Sleep/QTimer fixes, this should bring GUI motor draw time
// from ~3.35s down close to the headless 0.49s baseline.

void MainWindow::scheduleDelayedRepaint()
{
    if (!m_repaintTicker->isActive()) {
        // First command after a quiet period — repaint immediately for
        // instant feedback, and start the ticker so subsequent commands
        // in the burst are throttled.
        doRepaintNow();
        m_repaintTicker->start();
    } else {
        // Within an active throttle window — just mark dirty. The next
        // ticker tick will catch it.
        m_repaintDirty = true;
    }
}

void MainWindow::onRepaintTick()
{
    if (m_repaintDirty) {
        doRepaintNow();
        m_repaintDirty = false;
    } else {
        // No commands since the last tick — burst is over, stop the
        // ticker so we don't burn CPU on empty 100ms wakeups.
        m_repaintTicker->stop();
    }
}

void MainWindow::doRepaintNow()
{
    QMdiArea *mdi = findChild<QMdiArea*>();
    if (!mdi) return;
    for (auto *sub : mdi->subWindowList()) {
        if (sub->widget()) sub->widget()->update();
    }
}

// ================================================================
// Tab management
// ================================================================

EditorWidget *MainWindow::addEditorTab(DocumentBase *doc, const QString &title)
{
    auto *editor = new EditorWidget(doc);
    connect(editor, &EditorWidget::coordinatesChanged, this, &MainWindow::updateCoordinates);
    connect(editor, &EditorWidget::statusMessage, this, &MainWindow::updateStatus);
    connect(editor, &EditorWidget::editActionChanged, this, &MainWindow::onEditActionChanged);

    // This physics' preprocessor display preferences. (The defaults a new
    // document starts from are applied where documents are made, by
    // newdocument() in libfemm, so headless gets them too.)
    {
        const std::string sec = femmprefs::preSection(doc->physicsType() < 0 ? 0 : doc->physicsType());
        editor->setShowGrid(femmprefs::getBool(sec, "ShowGrid", true));
        editor->setSnapToGrid(femmprefs::getBool(sec, "SnapToGrid", false));
        editor->setShowNames(femmprefs::getBool(sec, "ShowNames", true));
        editor->setShowBCs(femmprefs::getBool(sec, "ShowBCs", false));
    }


    // Auto-set grid size based on model extent (matching original FEMM)
    double xmin, ymin, xmax, ymax;
    if (doc->getBoundingBox(xmin, ymin, xmax, ymax)) {
        double w = std::max(xmax - xmin, ymax - ymin);
        if (w > 0)
            editor->setGridSize(pow(10.0, floor(log10(w) - 0.5)));
    }

    auto *sub = m_mdiArea->addSubWindow(editor);
    sub->setWindowTitle(title);
    // Set per-physics document icon on the tab
    {
        const char *icoNames[] = {"mi.ico", "ei.ico", "hi.ico", "ci.ico"};
        int pt = doc->physicsType();
        if (pt >= 0 && pt < 4)
            sub->setWindowIcon(QIcon(QString(":/icons/") + icoNames[pt]));
    }
    sub->showMaximized();

    // Sync menu/toolbar grid checkmarks to match loaded preferences.
    syncPreprocessorMenus(editor);

    editor->zoomFit();
    return editor;
}

// OF warns when a solved problem has regions claimed by more than one block
// label, and opens the view in block-label mode with names showing so the
// flagged regions are visible (FemmviewDoc.cpp / belaviewDoc.cpp + the
// FirstDraw handling in FemmviewView.cpp / belaviewView.cpp).
// Deferred by one event-loop turn. At the call site the view's paint events
// have only been POSTED, not processed, so showing the dialog inline could put
// it over a blank or half-drawn window. Returning to the event loop first
// flushes those paints, so the warning lands over the drawn view with the
// flagged regions already visible. The parent doubles as the context object,
// so the lambda is dropped if the window goes away first.
// Help > About. Not QMessageBox::about: on macOS that is drawn as a native
// alert, and the platform keeps alerts narrow, so a text this long wraps into
// a column taller than the screen and the bottom of it is simply not there.
// A plain dialog chooses its own width, wraps the text as prose, and scrolls
// if the screen is still too short. Sized from the screen it will appear on,
// so it fits a laptop as well as a big display.
static void showAbout(QWidget *parent, const QString &title, const QString &text)
{
    QDialog dlg(parent);
    dlg.setWindowTitle(title);

    auto *label = new QLabel(text);
    label->setWordWrap(true);
    label->setTextInteractionFlags(Qt::TextSelectableByMouse);
    label->setContentsMargins(12, 8, 12, 8);
    label->setAlignment(Qt::AlignLeft | Qt::AlignTop);

    auto *scroll = new QScrollArea;
    scroll->setWidget(label);
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);

    auto *buttons = new QDialogButtonBox(QDialogButtonBox::Ok);
    QObject::connect(buttons, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);

    auto *top = new QHBoxLayout;
    if (parent && !parent->windowIcon().isNull()) {
        auto *iconLabel = new QLabel;
        iconLabel->setPixmap(parent->windowIcon().pixmap(64, 64));
        iconLabel->setAlignment(Qt::AlignTop);
        iconLabel->setContentsMargins(12, 8, 0, 8);
        top->addWidget(iconLabel, 0, Qt::AlignTop);
    }
    top->addWidget(scroll, 1);

    auto *layout = new QVBoxLayout(&dlg);
    layout->addLayout(top, 1);
    layout->addWidget(buttons);

    const QScreen *screen = parent ? parent->screen() : nullptr;
    const QRect avail = screen ? screen->availableGeometry() : QRect(0, 0, 1280, 800);
    dlg.resize(qMin(720, avail.width() - 80), qMin(600, avail.height() - 120));
    dlg.exec();
}

static void warnMultiplyDefinedLabels(QWidget *parent)
{
    QTimer::singleShot(0, parent, [parent]() {
        QMessageBox::warning(parent, QObject::tr("Multiply Defined Regions"),
            QObject::tr("Some regions in the problem have been defined\n"
                        "by more than one block label.  These potentially\n"
                        "problematic regions will appear as selected in\n"
                        "the initial view."));
    });
}

void MainWindow::openResultsFile(const QString &ansPath, void *scriptDoc)
{
    QString tabName = QFileInfo(ansPath).fileName();
    bool isScalar = ansPath.endsWith(".res", Qt::CaseInsensitive) ||
                    ansPath.endsWith(".anh", Qt::CaseInsensitive) ||
                    ansPath.endsWith(".anc", Qt::CaseInsensitive);

    // Check if a results tab for this file is already open — reload instead of duplicating
    for (auto *sub : m_mdiArea->subWindowList()) {
        if (isScalar) {
            auto *sw = qobject_cast<ScalarResultsWidget *>(sub->widget());
            if (sw) {
                // Check file path via the doc view
                std::string fp;
                if (sw->document()) fp = sw->document()->filePath;
                else if (sw->heatDocument()) fp = sw->heatDocument()->filePath;
                else if (sw->currDocument()) fp = sw->currDocument()->filePath;
                if (!fp.empty() && QFileInfo(QString::fromStdString(fp)).fileName() == tabName) {
                    if (scriptDoc) {
                        // Swap to fresh doc from script
                        if (sw->physicsType() == 1)
                            sw->setDocument(static_cast<ElecResultsDoc*>(scriptDoc));
                        else if (sw->physicsType() == 2)
                            sw->setHeatDocument(static_cast<HeatResultsDoc*>(scriptDoc));
                        else if (sw->physicsType() == 3)
                            sw->setCurrDocument(static_cast<CurrResultsDoc*>(scriptDoc));
                    } else {
                        if (sw->document()) sw->document()->OpenDocument(ansPath.toStdString());
                        else if (sw->heatDocument()) sw->heatDocument()->OpenDocument(ansPath.toStdString());
                        else if (sw->currDocument()) sw->currDocument()->OpenDocument(ansPath.toStdString());
                    }
                    m_mdiArea->setActiveSubWindow(sub);
                    sw->zoomFit();
                    sw->update();
                    return;
                }
            }
        } else {
            auto *rw = qobject_cast<ResultsWidget *>(sub->widget());
            if (rw && rw->document() &&
                QFileInfo(QString::fromStdString(rw->document()->filePath)).fileName() == tabName) {
                if (scriptDoc) {
                    // Swap to the fresh doc from Python (old doc was already deleted)
                    rw->setDocument(static_cast<ResultsDoc*>(scriptDoc));
                } else {
                    rw->document()->OpenDocument(ansPath.toStdString());
                }
                m_mdiArea->setActiveSubWindow(sub);
                rw->zoomFit();
                rw->update();
                return;
            }
        }
    }


    if (isScalar) {
        bool isHeat = ansPath.endsWith(".anh", Qt::CaseInsensitive);
        bool isCurr = ansPath.endsWith(".anc", Qt::CaseInsensitive);
        ScalarResultsWidget *sw = nullptr;
        size_t nodeCount = 0, elemCount = 0;
        bool bMultiLabel = false;

        if (isHeat) {
            // Heat flow postprocessor
            HeatResultsDoc *doc;
            if (scriptDoc) {
                doc = static_cast<HeatResultsDoc*>(scriptDoc);
            } else {
                doc = new HeatResultsDoc();
                if (!doc->OpenDocument(ansPath.toStdString())) {
                    QMessageBox::warning(this, "Error", QString("Failed to open %1").arg(ansPath));
                    delete doc;
                    return;
                }
            }
            sw = new ScalarResultsWidget(doc);
            nodeCount = doc->meshnode.size();
            elemCount = doc->meshelem.size();
            bMultiLabel = ppMarkMultiplyDefinedLabels(doc);

            // Apply heat postprocessor preferences
            int hdt = femmprefs::getInt(femmprefs::postSection(2), "DensityPlot", 1);
            if (hdt < 0 || hdt > 3) hdt = 1;
            sw->m_densityPlotType = hdt;
            sw->setShowDensity(sw->m_densityPlotType > 0);
            sw->setShowContours(femmprefs::getBool(femmprefs::postSection(2), "ShowContours", true));
            sw->setShowMesh(femmprefs::getBool(femmprefs::postSection(2), "ShowMesh", false));
            sw->setNumContours(femmprefs::getInt(femmprefs::postSection(2), "NumContours", 19));
            sw->m_showLegend = femmprefs::getBool(femmprefs::postSection(2), "ShowLegend", true);
            sw->m_greyScale = femmprefs::getBool(femmprefs::postSection(2), "Greyscale", false);
            sw->m_showPoints = femmprefs::getBool(femmprefs::postSection(2), "ShowPoints", true);
            sw->m_showNames = femmprefs::getBool(femmprefs::postSection(2), "ShowNames", false);
            sw->m_showMask = femmprefs::getBool(femmprefs::postSection(2), "ShowMask", false);
            sw->setShowGrid(femmprefs::getBool(femmprefs::postSection(2), "ShowGrid", false));
            sw->setSnapToGrid(femmprefs::getBool(femmprefs::postSection(2), "SnapToGrid", false));

            // Auto-set grid size
            if (!doc->meshnode.empty()) {
                double xmin = doc->meshnode[0].x, xmax = xmin;
                double ymin = doc->meshnode[0].y, ymax = ymin;
                for (auto &nd : doc->meshnode) {
                    if (nd.x < xmin) xmin = nd.x;
                    if (nd.x > xmax) xmax = nd.x;
                    if (nd.y < ymin) ymin = nd.y;
                    if (nd.y > ymax) ymax = nd.y;
                }
                double w = std::max(xmax - xmin, ymax - ymin);
                if (w > 0) sw->setGridSize(pow(10.0, floor(log10(w) - 0.5)));
            }
        } else if (isCurr) {
            // Current flow postprocessor
            CurrResultsDoc *doc;
            if (scriptDoc) {
                doc = static_cast<CurrResultsDoc*>(scriptDoc);
            } else {
                doc = new CurrResultsDoc();
                if (!doc->OpenDocument(ansPath.toStdString())) {
                    QMessageBox::warning(this, "Error", QString("Failed to open %1").arg(ansPath));
                    delete doc;
                    return;
                }
                register_curr_postproc_py(doc);
            }
            sw = new ScalarResultsWidget(doc);
            nodeCount = doc->meshnode.size();
            elemCount = doc->meshelem.size();
            bMultiLabel = ppMarkMultiplyDefinedLabels(doc);

            // 0=off, 1..13 = |V| .. |Jd|, ScalarPrefsDialog's list and the
            // widget's own numbering. Not heat's 0..3: copying that clamp
            // here turned every choice past Im(V) back into |V|.
            int cdt = femmprefs::getInt(femmprefs::postSection(3), "DensityPlot", 1);
            if (cdt < 0 || cdt > 13) cdt = 1;
            sw->m_densityPlotType = cdt;
            sw->setShowDensity(sw->m_densityPlotType > 0);
            sw->setShowContours(femmprefs::getBool(femmprefs::postSection(3), "ShowContours", true));
            sw->setShowMesh(femmprefs::getBool(femmprefs::postSection(3), "ShowMesh", false));
            sw->setNumContours(femmprefs::getInt(femmprefs::postSection(3), "NumContours", 19));
            sw->m_showLegend = femmprefs::getBool(femmprefs::postSection(3), "ShowLegend", true);
            sw->m_greyScale = femmprefs::getBool(femmprefs::postSection(3), "Greyscale", false);
            sw->m_showPoints = femmprefs::getBool(femmprefs::postSection(3), "ShowPoints", true);
            sw->m_showNames = femmprefs::getBool(femmprefs::postSection(3), "ShowNames", false);
            sw->m_showMask = femmprefs::getBool(femmprefs::postSection(3), "ShowMask", false);
            sw->setShowGrid(femmprefs::getBool(femmprefs::postSection(3), "ShowGrid", false));
            sw->setSnapToGrid(femmprefs::getBool(femmprefs::postSection(3), "SnapToGrid", false));

            // Auto-set grid size
            if (!doc->meshnode.empty()) {
                double xmin = doc->meshnode[0].x, xmax = xmin;
                double ymin = doc->meshnode[0].y, ymax = ymin;
                for (auto &nd : doc->meshnode) {
                    if (nd.x < xmin) xmin = nd.x;
                    if (nd.x > xmax) xmax = nd.x;
                    if (nd.y < ymin) ymin = nd.y;
                    if (nd.y > ymax) ymax = nd.y;
                }
                double w = std::max(xmax - xmin, ymax - ymin);
                if (w > 0) sw->setGridSize(pow(10.0, floor(log10(w) - 0.5)));
            }
        } else {
            // Electrostatics postprocessor
            ElecResultsDoc *doc;
            if (scriptDoc) {
                doc = static_cast<ElecResultsDoc*>(scriptDoc);
            } else {
                doc = new ElecResultsDoc();
                if (!doc->OpenDocument(ansPath.toStdString())) {
                    QMessageBox::warning(this, "Error", QString("Failed to open %1").arg(ansPath));
                    delete doc;
                    return;
                }
            }
            sw = new ScalarResultsWidget(doc);
            nodeCount = doc->meshnode.size();
            elemCount = doc->meshelem.size();
            bMultiLabel = ppMarkMultiplyDefinedLabels(doc);


            // Auto-set grid size
            if (!doc->meshnode.empty()) {
                double xmin = doc->meshnode[0].x, xmax = xmin;
                double ymin = doc->meshnode[0].y, ymax = ymin;
                for (auto &nd : doc->meshnode) {
                    if (nd.x < xmin) xmin = nd.x;
                    if (nd.x > xmax) xmax = nd.x;
                    if (nd.y < ymin) ymin = nd.y;
                    if (nd.y > ymax) ymax = nd.y;
                }
                double w = std::max(xmax - xmin, ymax - ymin);
                if (w > 0) sw->setGridSize(pow(10.0, floor(log10(w) - 0.5)));
            }
        }

        {
            int sMode = femmprefs::getInt(femmprefs::postSection(sw->physicsType()), "EditAction", 0);
            sw->setMode(sMode);
            if (sMode == 1) m_ppActContour->setChecked(true);
            else if (sMode == 2) m_ppActArea->setChecked(true);
            else m_ppActPoint->setChecked(true);
        }
        connect(sw, &ScalarResultsWidget::coordinatesChanged, this, &MainWindow::updateCoordinates);
        connect(sw, &ScalarResultsWidget::statusMessage, this, &MainWindow::updateStatus);
        connect(sw, &ScalarResultsWidget::outputReady, [this](const QString &text) {
            outputDialog()->setOutput(text);
        });

        if (!isHeat && !isCurr) {
            // Apply electrostatics preferences (heat/current prefs already applied above)
            sw->setShowDensity(femmprefs::getInt(femmprefs::postSection(1), "DensityPlot", 3) > 0);
            sw->m_densityPlotType = femmprefs::getInt(femmprefs::postSection(1), "DensityPlot", 3);
            sw->setShowContours(femmprefs::getBool(femmprefs::postSection(1), "ShowContours", true));
            sw->setShowMesh(femmprefs::getBool(femmprefs::postSection(1), "ShowMesh", false));
            sw->setNumContours(femmprefs::getInt(femmprefs::postSection(1), "NumContours", 19));
            sw->m_showLegend = femmprefs::getBool(femmprefs::postSection(1), "ShowLegend", true);
            sw->m_greyScale = femmprefs::getBool(femmprefs::postSection(1), "Greyscale", false);
            sw->m_showPoints = femmprefs::getBool(femmprefs::postSection(1), "ShowPoints", true);
            sw->m_showNames = femmprefs::getBool(femmprefs::postSection(1), "ShowNames", false);
            sw->m_showMask = femmprefs::getBool(femmprefs::postSection(1), "ShowMask", false);
            sw->setShowGrid(femmprefs::getBool(femmprefs::postSection(1), "ShowGrid", false));
            sw->setSnapToGrid(femmprefs::getBool(femmprefs::postSection(1), "SnapToGrid", false));
        }

        // Default vector plot. After every physics' density preference, since
        // a vector plot turns density off as the Vector Plot dialog does (the
        // legend shows one or the other). Copying the setting straight into
        // m_vectorType never set m_showVectors, so vectors never came on, and
        // was off by one: the setting counts Off as 0.
        {
            int vt = femmprefs::getInt(femmprefs::postSection(sw->physicsType()), "VectorPlot", 0);
            if (vt > 0) {
                sw->m_showVectors = true;
                sw->m_vectorType = vectorFieldOf(vt);
                sw->setShowDensity(false);
            }
        }

        // Multiply-defined regions override the stored view preferences, so the
        // labels just flagged are actually visible. Set before the menu sync.
        if (bMultiLabel) {
            sw->setMode(2);
            sw->m_showNames = true;
        }

        auto *sub = m_mdiArea->addSubWindow(sw);
        sub->setWindowTitle(tabName);
        sub->setWindowIcon(QIcon(QString(":/icons/") + (isHeat ? "ho.ico" : isCurr ? "co.ico" : "eo.ico")));
        sub->showMaximized();

        // Sync toolbar button states to match loaded preferences.
        syncPostprocessorMenus(sw);
        sw->zoomFit();

        updateStatus(QString("Loaded %1: %2 nodes, %3 elements")
            .arg(tabName)
            .arg(nodeCount).arg(elemCount));
        if (bMultiLabel) warnMultiplyDefinedLabels(this);
        addToRecentFiles(ansPath);
    } else {
        // Vector potential postprocessor (magnetics)
        ResultsDoc *doc;
        if (scriptDoc) {
            // Use the shared doc from script — already loaded
            doc = static_cast<ResultsDoc*>(scriptDoc);
        } else {
            // User opened .ans directly — create our own
            doc = new ResultsDoc();
            if (!doc->OpenDocument(ansPath.toStdString())) {
                QMessageBox::warning(this, "Error", QString("Failed to open %1").arg(ansPath));
                delete doc;
                return;
            }
        }
        auto *rw = new ResultsWidget(doc);
        bool bMultiLabel = ppMarkMultiplyDefinedLabels(doc);
        int ppMode = femmprefs::getInt(femmprefs::postSection(0), "EditAction", 0);
        if (bMultiLabel) ppMode = 2;   // block-label mode, so the flagged labels show
        rw->setMode(ppMode);
        if (ppMode == 1) m_ppActContour->setChecked(true);
        else if (ppMode == 2) m_ppActArea->setChecked(true);
        else m_ppActPoint->setChecked(true);
        connect(rw, &ResultsWidget::coordinatesChanged, this, &MainWindow::updateCoordinates);
        connect(rw, &ResultsWidget::statusMessage, this, &MainWindow::updateStatus);
        connect(rw, &ResultsWidget::outputReady, [this](const QString &text) {
            outputDialog()->setOutput(text);
        });

        int ppDensType = femmprefs::getInt(femmprefs::postSection(0), "DensityPlot", 1);
        rw->m_densityPlotType = ppDensType;
        rw->setShowDensity(ppDensType > 0);
        rw->setShowContours(femmprefs::getBool(femmprefs::postSection(0), "ShowRealContours", true));
        rw->m_showAr = femmprefs::getBool(femmprefs::postSection(0), "ShowRealContours", true);
        rw->m_showAi = femmprefs::getBool(femmprefs::postSection(0), "ShowImagContours", false);
        rw->setShowMesh(femmprefs::getBool(femmprefs::postSection(0), "ShowMesh", false));
        rw->setNumContours(femmprefs::getInt(femmprefs::postSection(0), "NumContours", 19));
        rw->m_showLegend = femmprefs::getBool(femmprefs::postSection(0), "ShowLegend", true);
        rw->m_greyScale = femmprefs::getBool(femmprefs::postSection(0), "Greyscale", false);
        rw->m_showPoints = femmprefs::getBool(femmprefs::postSection(0), "ShowPoints", true);
        rw->m_showNames = femmprefs::getBool(femmprefs::postSection(0), "ShowNames", false);
        if (bMultiLabel) rw->m_showNames = true;
        rw->m_showMask = femmprefs::getBool(femmprefs::postSection(0), "ShowMask", false);
        // Default vector plot: see the scalar postprocessors above.
        if (int vt = femmprefs::getInt(femmprefs::postSection(0), "VectorPlot", 0); vt > 0) {
            rw->m_showVectors = true;
            rw->m_vectorType = vectorFieldOf(vt);
            rw->setShowDensity(false);
        }
        rw->setShowGrid(femmprefs::getBool(femmprefs::postSection(0), "ShowGrid", false));
        rw->setSnapToGrid(femmprefs::getBool(femmprefs::postSection(0), "SnapToGrid", false));

        if (!doc->meshnode.empty()) {
            double xmin = doc->meshnode[0].x, xmax = xmin;
            double ymin = doc->meshnode[0].y, ymax = ymin;
            for (auto &nd : doc->meshnode) {
                if (nd.x < xmin) xmin = nd.x;
                if (nd.x > xmax) xmax = nd.x;
                if (nd.y < ymin) ymin = nd.y;
                if (nd.y > ymax) ymax = nd.y;
            }
            double w = std::max(xmax - xmin, ymax - ymin);
            if (w > 0) rw->setGridSize(pow(10.0, floor(log10(w) - 0.5)));
        }

        auto *sub = m_mdiArea->addSubWindow(rw);
        sub->setWindowTitle(tabName);
        sub->setWindowIcon(QIcon(":/icons/mo.ico"));
        sub->showMaximized();

        // Sync toolbar button states to match loaded preferences.
        syncPostprocessorMenus(rw);
        rw->zoomFit();

        updateStatus(QString("Loaded %1: %2 nodes, %3 elements")
            .arg(tabName)
            .arg(doc->meshnode.size()).arg(doc->meshelem.size()));
        if (bMultiLabel) warnMultiplyDefinedLabels(this);
        addToRecentFiles(ansPath);
    }
}

EditorWidget *MainWindow::activeEditorWidget() const { return activeEditor(); }

EditorWidget *MainWindow::activeEditor() const
{
    auto *sub = m_mdiArea->activeSubWindow();
    if (!sub) sub = m_mdiArea->currentSubWindow();
    return sub ? qobject_cast<EditorWidget *>(sub->widget()) : nullptr;
}

ResultsWidget *MainWindow::activeResults() const
{
    auto *sub = m_mdiArea->activeSubWindow();
    if (!sub) sub = m_mdiArea->currentSubWindow();
    return sub ? qobject_cast<ResultsWidget *>(sub->widget()) : nullptr;
}

ScalarResultsWidget *MainWindow::activeScalarResults() const
{
    auto *sub = m_mdiArea->activeSubWindow();
    if (!sub) sub = m_mdiArea->currentSubWindow();
    return sub ? qobject_cast<ScalarResultsWidget *>(sub->widget()) : nullptr;
}

// Smoothing is the results document's own flag -- the one mo_smooth and its
// per-physics siblings set -- so toggling it needs no recomputation, only a
// repaint. The scalar widget holds one of three document types and exactly one
// of them is non-null.
void MainWindow::setPostprocessorSmoothing(bool on)
{
    if (auto *r = activeResults()) {
        if (auto *d = r->document()) d->Smooth = on;
        r->update();
        return;
    }
    if (auto *s = activeScalarResults()) {
        if (auto *d = s->document())      d->Smooth = on;
        if (auto *d = s->heatDocument())  d->Smooth = on;
        if (auto *d = s->currDocument())  d->Smooth = on;
        s->update();
    }
}

bool MainWindow::postprocessorSmoothing() const
{
    if (auto *r = activeResults())
        return r->document() ? r->document()->Smooth : true;
    if (auto *s = activeScalarResults()) {
        if (auto *d = s->document())      return d->Smooth;
        if (auto *d = s->heatDocument())  return d->Smooth;
        if (auto *d = s->currDocument())  return d->Smooth;
    }
    return true;
}

// ================================================================
// UI switching
// ================================================================

void MainWindow::onSubWindowActivated(QMdiSubWindow *sub)
{
    if (!sub) {
        // Qt emits subWindowActivated(nullptr) when focus moves to a
        // toolbar or menu — not just when all tabs are closed.  Only
        // tear down the UI and clear script pointers when there are truly
        // no subwindows left.
        if (m_mdiArea->subWindowList().isEmpty()) {
            if (m_uiState != -1) showEmptyUI();
            register_mag_editor_py(nullptr);
            register_elec_editor_py(nullptr);
            register_heat_editor_py(nullptr);
            register_curr_editor_py(nullptr);
            register_mag_postproc_py(nullptr);
            register_elec_postproc_py(nullptr);
            register_heat_postproc_py(nullptr);
            register_curr_postproc_py(nullptr);
        }
        return;
    }
    bool isPost = (qobject_cast<ResultsWidget *>(sub->widget()) != nullptr)
              || (qobject_cast<ScalarResultsWidget *>(sub->widget()) != nullptr);
    if (isPost && m_uiState != 1)
        showPostprocessorUI();
    else if (!isPost && m_uiState != 0)
        showPreprocessorUI();

    // Update the Python bindings' document pointer to match the newly-active
    // tab. Without this, documents opened manually via the GUI can't be
    // queried from scripting bindings (mathfemm, octavefemm, pyfemm, etc.)
    // because the Python layer's s_doc / s_rdoc would still point at whatever
    // was last opened via a script command. The register_*_py() functions
    // set the static document pointer AND (harmlessly) re-register the
    // same Python function pointers, so calling them on every tab switch is
    // safe and cheap.
    if (auto *ew = qobject_cast<EditorWidget*>(sub->widget())) {
        auto *doc = ew->document();
        if (auto *d = dynamic_cast<MagDocument*>(doc))
            register_mag_editor_py(d);
        else if (auto *d = dynamic_cast<ElecDocument*>(doc))
            register_elec_editor_py(d);
        else if (auto *d = dynamic_cast<HeatDocument*>(doc))
            register_heat_editor_py(d);
        else if (auto *d = dynamic_cast<CurrDocument*>(doc))
            register_curr_editor_py(d);
        if (m_actExteriorRegion)
            m_actExteriorRegion->setEnabled(doc && doc->ProblemType == 1);
        if (m_actCircuits)
            m_actCircuits->setText(doc && doc->physicsType() == 0
                                       ? tr("&Circuits...") : tr("&Conductors..."));
        // Refresh Grid-menu / toolbar checkmarks for the newly-active tab.
        syncPreprocessorMenus(ew);
    }
    else if (auto *rw = qobject_cast<ResultsWidget*>(sub->widget())) {
        if (rw->document())
            register_mag_postproc_py(rw->document());
        // Refresh View-menu checkmarks for the newly-active tab.
        syncPostprocessorMenus(rw);
    }
    else if (auto *sw = qobject_cast<ScalarResultsWidget*>(sub->widget())) {
        if (sw->document())
            register_elec_postproc_py(sw->document());
        else if (sw->heatDocument())
            register_heat_postproc_py(sw->heatDocument());
        else if (sw->currDocument())
            register_curr_postproc_py(sw->currDocument());
        // Refresh View-menu checkmarks for the newly-active tab.
        syncPostprocessorMenus(sw);
    }
}

void MainWindow::showEmptyUI()
{
    m_uiState = -1;
    // Hide document-specific UI but keep File toolbar (New/Open)
    m_preTopBar1->show();
    m_preTopBar2->hide();
    m_ppTopBar->hide();
    m_leftNav->hide();
    m_preMenuProblem->menuAction()->setVisible(false);
    m_preMenuView->menuAction()->setVisible(false);
    m_preMenuGrid->menuAction()->setVisible(false);
    m_preMenuOperation->menuAction()->setVisible(false);
    m_preMenuProperties->menuAction()->setVisible(false);
    m_preMenuMesh->menuAction()->setVisible(false);
    m_preMenuAnalysis->menuAction()->setVisible(false);
    m_ppMenuView->menuAction()->setVisible(false);
    m_ppMenuOperation->menuAction()->setVisible(false);
    // Edit stays, holding only Preferences: FEMM 4.2 offered it with nothing
    // open, and the preferences are the program's, not a document's.
    showEditMenuEntries(false);
    if (m_windowMenu) m_windowMenu->menuAction()->setVisible(false);
    if (m_winButtons) m_winButtons->hide();
    m_actSave->setVisible(false);
    m_actSaveAs->setVisible(false);
    m_dxfSep->setVisible(false);
    m_importDxf->setVisible(false);
    m_exportDxf->setVisible(false);
}

void MainWindow::showEditMenuEntries(bool documentOpen)
{
    if (!m_editMenu) return;
    m_editMenu->menuAction()->setVisible(true);
    for (QAction *a : m_editMenu->actions())
        a->setVisible(documentOpen || a == m_actPreferences);
}

void MainWindow::showPreprocessorUI()
{
    m_uiState = 0;
    m_actSave->setVisible(true);
    m_actSaveAs->setVisible(true);
    m_preTopBar1->show();
    m_preTopBar2->show();
    m_leftNav->show();
    showEditMenuEntries(true);
    if (m_actUndo) m_actUndo->setVisible(true);
    if (m_actRedo) m_actRedo->setVisible(true);
    if (m_actDeleteSelected) m_actDeleteSelected->setVisible(true);
    if (m_windowMenu) m_windowMenu->menuAction()->setVisible(true);
    m_preMenuProblem->menuAction()->setVisible(true);
    m_preMenuView->menuAction()->setVisible(true);
    m_preMenuGrid->menuAction()->setVisible(true);
    m_preMenuOperation->menuAction()->setVisible(true);
    m_preMenuProperties->menuAction()->setVisible(true);
    m_preMenuMesh->menuAction()->setVisible(true);
    m_preMenuAnalysis->menuAction()->setVisible(true);
    m_ppTopBar->hide();
    m_ppMenuView->menuAction()->setVisible(false);
    m_ppMenuOperation->menuAction()->setVisible(false);
    if (m_winButtons) m_winButtons->show();
    m_dxfSep->setVisible(true);
    m_importDxf->setVisible(true);
    m_exportDxf->setVisible(true);
}

void MainWindow::showPostprocessorUI()
{
    m_uiState = 1;
    m_actSave->setVisible(false);
    m_actSaveAs->setVisible(false);
    m_preTopBar1->show();  // New/Open buttons visible in postprocessor too (matching OF)
    m_preTopBar2->hide();
    m_leftNav->show();
    showEditMenuEntries(true);
    if (m_actUndo) m_actUndo->setVisible(false);
    if (m_actRedo) m_actRedo->setVisible(false);
    if (m_actDeleteSelected) m_actDeleteSelected->setVisible(false);
    if (m_windowMenu) m_windowMenu->menuAction()->setVisible(true);
    m_preMenuProblem->menuAction()->setVisible(false);
    m_preMenuView->menuAction()->setVisible(false);
    m_preMenuGrid->menuAction()->setVisible(false);
    m_preMenuOperation->menuAction()->setVisible(false);
    m_preMenuProperties->menuAction()->setVisible(false);
    m_preMenuMesh->menuAction()->setVisible(false);
    m_preMenuAnalysis->menuAction()->setVisible(false);
    m_ppTopBar->show();
    m_ppMenuView->menuAction()->setVisible(true);
    m_ppMenuOperation->menuAction()->setVisible(true);
    if (m_winButtons) m_winButtons->show();
    m_dxfSep->setVisible(false);
    m_importDxf->setVisible(false);
    m_exportDxf->setVisible(false);
}

void MainWindow::syncPostprocessorMenus(QWidget *active)
{
    bool density, contours, mesh, grid, snap, points, names;
    int mode = 0;
    if (auto *rw = qobject_cast<ResultsWidget *>(active)) {
        density  = rw->showDensity();
        contours = rw->showContours();
        mesh     = rw->showMesh();
        grid     = rw->showGrid();
        snap     = rw->snapToGrid();
        points   = rw->m_showPoints;
        names    = rw->m_showNames;
        mode     = rw->mode();
    } else if (auto *sw = qobject_cast<ScalarResultsWidget *>(active)) {
        density  = sw->showDensity();
        contours = sw->showContours();
        mesh     = sw->showMesh();
        grid     = sw->showGrid();
        snap     = sw->snapToGrid();
        points   = sw->m_showPoints;
        names    = sw->m_showNames;
        mode     = sw->mode();
    } else {
        return;  // not a postprocessor widget
    }

    // Block signals so setChecked() doesn't re-trigger the toggle handlers
    // and re-apply state back onto the (already-correct) widget.
    QAction *acts[] = { m_ppActDensity, m_ppActContours, m_ppActMesh,
                        m_ppMeshTB, m_showGridTB, m_snapGridTB,
                        m_ppActPoints, m_ppActNames, m_ppActSmooth };
    for (QAction *a : acts) a->blockSignals(true);
    m_ppActDensity->setChecked(density);
    m_ppActContours->setChecked(contours);
    m_ppActMesh->setChecked(mesh);
    m_ppMeshTB->setChecked(mesh);
    m_showGridTB->setChecked(grid);
    m_snapGridTB->setChecked(snap);
    m_ppActPoints->setChecked(points);
    m_ppActNames->setChecked(names);
    m_ppActSmooth->setChecked(postprocessorSmoothing());
    for (QAction *a : acts) a->blockSignals(false);

    // Re-sync the postprocessor mode (Point/Contour/Area) toolbar/menu to this
    // window — same fix as the preprocessor mode: it was only checked reactively
    // on a mode-button click, so switching windows left it stale. m_ppModeGroup
    // is exclusive; its actions are ordered 0=Point, 1=Contour, 2=Area to match
    // ResultsWidget::mode(), and they use triggered (not toggled), so setChecked
    // emits nothing.
    auto modeActs = m_ppModeGroup->actions();
    if (mode >= 0 && mode < modeActs.size())
        modeActs[mode]->setChecked(true);

    // "Circuit" only in magnetics; the scalar physics call the same thing a
    // conductor, which is what their dialog title and the rest of their UI say.
    const bool isMag = (qobject_cast<ResultsWidget *>(active) != nullptr);
    if (m_ppActCircProps)
        m_ppActCircProps->setText(isMag ? tr("Circuit &Properties...")
                                        : tr("Conductor &Properties..."));
    if (m_ppCircPropsTB) {
        m_ppCircPropsTB->setText(isMag ? tr("Circuit Props") : tr("Conductor Props"));
        m_ppCircPropsTB->setToolTip(isMag ? tr("View circuit properties")
                                          : tr("View conductor properties"));
    }
}

void MainWindow::syncPreprocessorMenus(EditorWidget *editor)
{
    if (!editor) return;
    bool grid = editor->showGrid();
    bool snap = editor->snapToGrid();
    bool names = editor->showNames();
    bool bcs = editor->showBCs();

    QAction *acts[] = { m_showGridMenu, m_showGridTB,
                        m_snapGridMenu, m_snapGridTB,
                        m_showNamesMenu, m_showBCsMenu };
    for (QAction *a : acts) if (a) a->blockSignals(true);
    m_showGridMenu->setChecked(grid);
    m_showGridTB->setChecked(grid);
    m_snapGridMenu->setChecked(snap);
    m_snapGridTB->setChecked(snap);
    if (m_showNamesMenu) m_showNamesMenu->setChecked(names);
    if (m_showBCsMenu) m_showBCsMenu->setChecked(bcs);
    for (QAction *a : acts) if (a) a->blockSignals(false);

    // Re-sync the edit-mode (Node/Segment/Arc/Block/Group) toolbar buttons and
    // Operation-menu checkmarks to this editor's mode. Each window keeps its own
    // mode, so switching windows must reflect the newly-active one. (The mode
    // actions otherwise only update via editActionChanged, which fires when the
    // mode changes, not on a window switch.) m_modeGroup is exclusive, so
    // checking one unchecks the rest; they use triggered (not toggled), so
    // setChecked emits nothing.
    QAction *modeAct = nullptr;
    switch (editor->editAction()) {
        case 0: modeAct = m_actNode;    break;
        case 1: modeAct = m_actSegment; break;
        case 2: modeAct = m_actBlock;   break;
        case 3: modeAct = m_actArc;     break;
        case 4: modeAct = m_actGroup;   break;
    }
    if (modeAct) modeAct->setChecked(true);
}

// ================================================================
// Preprocessor slots
// ================================================================

void MainWindow::onNew()
{
    QStringList types;
    types << tr("Magnetics Problem")
          << tr("Electrostatics Problem")
          << tr("Heat Flow Problem")
          << tr("Current Flow Problem");
    bool ok;
    QString choice = QInputDialog::getItem(this, tr("New Document"),
        tr("Select problem type:"), types, 0, false, &ok);
    if (!ok) return;
    int doctype = types.indexOf(choice);
    char cmd[64];
    snprintf(cmd, sizeof(cmd), "newdocument(%d)", doctype);
    char errmsg[256] = {};
    exec_python(cmd, errmsg, sizeof(errmsg));
}

void MainWindow::onOpen()
{
    QSettings settings;
    QString lastDir = settings.value("lastDirectory", QString()).toString();
    QString path = QFileDialog::getOpenFileName(this, "Open FEMM File", lastDir,
        "FEMM Files (*.fem *.fee *.feh *.fec);;Solution Files (*.ans *.res *.anh *.anc);;All Files (*)");
    if (path.isEmpty()) return;
    settings.setValue("lastDirectory", QFileInfo(path).absolutePath());
    openPath(path);
}

void MainWindow::openPath(const QString &path)
{
    if (path.endsWith(".ans", Qt::CaseInsensitive) || path.endsWith(".res", Qt::CaseInsensitive) ||
        path.endsWith(".anh", Qt::CaseInsensitive) || path.endsWith(".anc", Qt::CaseInsensitive)) {
        openResultsFile(path);
    } else {
        QString scriptPath = path;
        scriptPath.replace('\\', '/');
        std::string cmd = "open(\"" + scriptPath.toStdString() + "\")";
        char errmsg[1024] = {};
        if (exec_python(cmd.c_str(), errmsg, sizeof(errmsg)) != 0)
            QMessageBox::warning(this, "Error", QString("Failed to open %1:\n%2").arg(path, errmsg));
    }
    addToRecentFiles(path);
}

// The files a drop or a Finder open may hand us: the four problem documents
// and their solutions. Not .py -- running a script because it was dropped on
// the window, or double-clicked in Finder, is not something to do implicitly.
static bool femmOpenable(const QString &path)
{
    static const char *ext[] = {"fem", "fee", "feh", "fec", "ans", "res", "anh", "anc"};
    const QString suffix = QFileInfo(path).suffix().toLower();
    for (const char *e : ext)
        if (suffix == QLatin1String(e)) return true;
    return false;
}

static QStringList femmDroppedFiles(const QMimeData *mime)
{
    QStringList out;
    if (!mime || !mime->hasUrls()) return out;
    for (const QUrl &u : mime->urls())
        if (u.isLocalFile() && femmOpenable(u.toLocalFile()))
            out << u.toLocalFile();
    return out;
}

void MainWindow::dragEnterEvent(QDragEnterEvent *event)
{
    if (!py_is_running() && !femmDroppedFiles(event->mimeData()).isEmpty())
        event->acceptProposedAction();
    else
        event->ignore();
}

void MainWindow::dropEvent(QDropEvent *event)
{
    const QStringList files = femmDroppedFiles(event->mimeData());
    if (files.isEmpty() || py_is_running()) { event->ignore(); return; }
    event->acceptProposedAction();
    // Not inside the drop handler: opening runs the interpreter and can raise
    // a modal error box, and on macOS the source (Finder) waits for the drop
    // to complete before it will let go of the drag session.
    QTimer::singleShot(0, this, [this, files]() {
        for (const QString &f : files) openPath(f);
    });
}

void MainWindow::onSave()
{
    auto *editor = activeEditor();
    if (!editor || !editor->document()) return;
    auto *doc = editor->document();
    if (doc->filePath.empty()) { onSaveAs(); return; }
    if (!doc->SaveDocument(doc->filePath))
        QMessageBox::warning(this, tr("Save Failed"),
            tr("Could not save to %1").arg(QString::fromStdString(doc->filePath)));
    auto *sub = m_mdiArea->activeSubWindow();
    if (sub) sub->setWindowTitle(QFileInfo(QString::fromStdString(doc->filePath)).fileName());
}

void MainWindow::onSaveAs()
{
    auto *editor = activeEditor();
    if (!editor || !editor->document()) return;
    QSettings settings;
    QString lastDir = settings.value("lastDirectory", QString()).toString();
    // Use appropriate file filter based on document type
    QString filter = "FEMM Files (*.fem);;All Files (*)";
    if (editor->document()->physicsType() == 1)
        filter = "Electrostatics Files (*.fee);;All Files (*)";
    else if (editor->document()->physicsType() == 2)
        filter = "Heat Flow Files (*.feh);;All Files (*)";
    else if (editor->document()->physicsType() == 3)
        filter = "Current Flow Files (*.fec);;All Files (*)";
    // Pre-populate with current filename if the document has been saved before
    QString suggested = lastDir;
    if (!editor->document()->filePath.empty())
        suggested = QString::fromStdString(editor->document()->filePath);
    QString path = QFileDialog::getSaveFileName(this, "Save FEMM File", suggested, filter);
    if (path.isEmpty()) return;
    // Normalize the extension to lowercase (matching open() and the script
    // saveas) so the stored path stays canonical and solver/results naming is
    // consistent across platforms.
    {
        int dot = path.lastIndexOf('.');
        int slash = qMax(path.lastIndexOf('/'), path.lastIndexOf('\\'));
        if (dot > slash) path = path.left(dot + 1) + path.mid(dot + 1).toLower();
    }
    settings.setValue("lastDirectory", QFileInfo(path).absolutePath());
    auto *doc = editor->document();
    doc->filePath = path.toStdString();
    if (!doc->SaveDocument(doc->filePath)) {
        QMessageBox::warning(this, tr("Save Failed"),
            tr("Could not save to %1").arg(path));
        return;
    }
    // Find the subwindow containing this editor (don't rely on activeSubWindow
    // which may be stale after the file dialog)
    for (auto *sub : m_mdiArea->subWindowList())
        if (sub->widget() == editor) { sub->setWindowTitle(QFileInfo(path).fileName()); break; }
    addToRecentFiles(path);
}

void MainWindow::addToRecentFiles(const QString &path)
{
    QSettings settings;
    QStringList recent = settings.value("recentFiles").toStringList();
    recent.removeAll(path);
    recent.prepend(path);
    while (recent.size() > MaxRecentFiles) recent.removeLast();
    settings.setValue("recentFiles", recent);
    updateRecentFilesMenu();
}

void MainWindow::removeFromRecentFiles(const QString &path)
{
    QSettings settings;
    QStringList recent = settings.value("recentFiles").toStringList();
    recent.removeAll(path);
    settings.setValue("recentFiles", recent);
    updateRecentFilesMenu();
}

void MainWindow::updateRecentFilesMenu()
{
    if (!m_recentFilesMenu) return;
    m_recentFilesMenu->clear();
    QSettings settings;
    QStringList recent = settings.value("recentFiles").toStringList();
    if (recent.isEmpty()) {
        m_recentFilesMenu->addAction(tr("(none)"))->setEnabled(false);
        return;
    }
    for (int i = 0; i < recent.size(); i++) {
        QString display = QString("&%1  %2").arg(i + 1).arg(QFileInfo(recent[i]).fileName());
        QString fullPath = recent[i];
        m_recentFilesMenu->addAction(display, [this, fullPath]() {
            if (fullPath.endsWith(".ans", Qt::CaseInsensitive) ||
                fullPath.endsWith(".res", Qt::CaseInsensitive) ||
                fullPath.endsWith(".anh", Qt::CaseInsensitive) ||
                fullPath.endsWith(".anc", Qt::CaseInsensitive)) {
                // openResultsFile records the path itself when it succeeds.
                // A file that has gone is dropped from the list, as the input
                // branch below does; re-adding unconditionally promoted the
                // dead entry to the top instead.
                if (!QFileInfo::exists(fullPath)) {
                    QMessageBox::warning(this, tr("Open Failed"),
                        tr("Could not open %1").arg(fullPath));
                    removeFromRecentFiles(fullPath);
                } else {
                    openResultsFile(fullPath);
                }
            } else {
                QString scriptPath = fullPath;
                scriptPath.replace('\\', '/');
                std::string cmd = "open(\"" + scriptPath.toStdString() + "\")";
                char errmsg[1024] = {};
                if (exec_python(cmd.c_str(), errmsg, sizeof(errmsg)) != 0) {
                    QMessageBox::warning(this, tr("Open Failed"),
                        tr("Could not open %1").arg(fullPath));
                    removeFromRecentFiles(fullPath);
                } else {
                    addToRecentFiles(fullPath);
                }
            }
        });
    }
}

void MainWindow::onNodeMode() { auto *e = activeEditor(); if (e) e->setEditAction(0); }
void MainWindow::onSegmentMode() { auto *e = activeEditor(); if (e) e->setEditAction(1); }
void MainWindow::onArcMode() { auto *e = activeEditor(); if (e) e->setEditAction(3); }
void MainWindow::onBlockMode() { auto *e = activeEditor(); if (e) e->setEditAction(2); }
void MainWindow::onGroupMode() { auto *e = activeEditor(); if (e) e->setEditAction(4); }

void MainWindow::onEditActionChanged(int action)
{
    switch (action) {
    case 0: m_actNode->setChecked(true); break;
    case 1: m_actSegment->setChecked(true); break;
    case 2: m_actBlock->setChecked(true); break;
    case 3: m_actArc->setChecked(true); break;
    case 4: m_actGroup->setChecked(true); break;
    }
}

void MainWindow::onZoomIn() { auto *e = activeEditor(); if (e) e->zoomIn(); }
void MainWindow::onZoomOut() { auto *e = activeEditor(); if (e) e->zoomOut(); }
void MainWindow::onZoomFit() { auto *e = activeEditor(); if (e) e->zoomFit(); }
void MainWindow::onZoomWindow() { auto *e = activeEditor(); if (e) e->zoomWindow(); }

void MainWindow::onCreateMesh()
{
    auto *e = activeEditor();
    if (!e || !e->document()) return;
    if (e->document()->filePath.empty()) { onSaveAs(); if (e->document()->filePath.empty()) return; }
    updateStatus("Creating mesh...");
    char errmsg[1024] = {};
    const char *meshCmd = "mi_createmesh()";
    if (e->document()->physicsType() == 1) meshCmd = "ei_createmesh()";
    else if (e->document()->physicsType() == 2) meshCmd = "hi_createmesh()";
    else if (e->document()->physicsType() == 3) meshCmd = "ci_createmesh()";
    if (exec_python(meshCmd, errmsg, sizeof(errmsg)) != 0) {
        updateStatus(QString("Mesh error: %1").arg(errmsg));
    }
    else {
        // Mesh data was passed directly via callback — no file I/O needed
        QString msg = QString("Created mesh with %1 nodes").arg(e->meshNodeCount());
        if (e->greyMeshLineCount() > 0)
            msg += " (grey lines = regions with no block label)";
        updateStatus(msg);
    }
}

void MainWindow::onAnalyze()
{
    auto *e = activeEditor();
    if (!e || !e->document()) return;
    if (e->document()->filePath.empty()) { onSaveAs(); if (e->document()->filePath.empty()) return; }
    updateStatus("Running analysis...");
    char errmsg[1024] = {};
    const char *solveCmd = "mi_analyse(0)";
    if (e->document()->physicsType() == 1) solveCmd = "ei_analyse(0)";
    else if (e->document()->physicsType() == 2) solveCmd = "hi_analyse(0)";
    else if (e->document()->physicsType() == 3) solveCmd = "ci_analyse(0)";
    if (exec_python(solveCmd, errmsg, sizeof(errmsg)) != 0) {
        // A pre-mesh validation failure (e.g. a block label with no material)
        // returns before the solver runs, so there's no progress dialog to carry
        // the message -- surface it in a pop-up rather than an easily-missed
        // status line. Once the solver has run, though, its progress dialog has
        // already shown the failure along with the solver's own diagnostic, which
        // says more than the exit code this message would repeat.
        updateStatus(tr("Analysis failed"));
        if (!SolverProgressDialog::takeFailureReported())
            QMessageBox::warning(this, tr("Analysis Failed"), QString::fromUtf8(errmsg));
    } else {
        updateStatus("Analysis complete");
    }
}

void MainWindow::onViewResults()
{
    auto *e = activeEditor();
    QString ansPath;
    if (e && e->document() && !e->document()->filePath.empty()) {
        std::string p = e->document()->filePath;
        // Derive results file path from problem file. Match the extension
        // case-insensitively (e.g. .FEM, .Fee) so an uppercase-named file still
        // resolves to its solution; each type maps to its own results suffix.
        std::string ext = (p.size() > 4) ? p.substr(p.size() - 4) : "";
        for (auto &ch : ext) ch = (char)tolower((unsigned char)ch);
        std::string base = (p.size() > 4) ? p.substr(0, p.size() - 4) : p;
        if (ext == ".fem")      p = base + ".ans";
        else if (ext == ".fee") p = base + ".res";
        else if (ext == ".feh") p = base + ".anh";
        else if (ext == ".fec") p = base + ".anc";
        ansPath = QString::fromStdString(p);
    }
    if (ansPath.isEmpty()) {
        QSettings settings;
        QString lastDir = settings.value("lastDirectory", QString()).toString();
        ansPath = QFileDialog::getOpenFileName(this, "Open Results File", lastDir,
            "Solution Files (*.ans *.res *.anh *.anc);;All Files (*)");
        if (ansPath.isEmpty()) return;
        settings.setValue("lastDirectory", QFileInfo(ansPath).absolutePath());
    }
    openResultsFile(ansPath);
}

// ================================================================
// Postprocessor slots
// ================================================================

void MainWindow::setPreprocessorEditMode(int mode)
{
    auto *e = activeEditor();
    if (e) e->setEditAction(mode);

    QAction *act = nullptr;
    switch (mode) {
        case 0: act = m_actNode; break;
        case 1: act = m_actSegment; break;
        case 2: act = m_actBlock; break;
        case 3: act = m_actArc; break;
        case 4: act = m_actGroup; break;
    }
    if (act) act->setChecked(true);
}

void MainWindow::setPostprocessorEditMode(int mode)
{
    auto *r = activeResults();
    auto *s = activeScalarResults();
    if (r) r->setMode(mode);
    else if (s) s->setMode(mode);

    auto acts = m_ppModeGroup->actions();
    if (mode >= 0 && mode < acts.size())
        acts[mode]->setChecked(true);
}

void MainWindow::onPPPointMode()
{
    auto *r = activeResults(); if (r) { r->setMode(0); }
    else { auto *s = activeScalarResults(); if (s) s->setMode(0); }
    m_ppActPoint->setChecked(true);
    updateStatus("Point values mode: click to query field values");
}

void MainWindow::onPPContourMode()
{
    auto *r = activeResults(); if (r) { r->setMode(1); }
    else { auto *s = activeScalarResults(); if (s) s->setMode(1); }
    m_ppActContour->setChecked(true);
    updateStatus("Contour mode: click to add contour points, right-click to finish");
}

void MainWindow::onPPAreaMode()
{
    auto *r = activeResults(); if (r) { r->setMode(2); }
    else { auto *s = activeScalarResults(); if (s) s->setMode(2); }
    m_ppActArea->setChecked(true);
    updateStatus("Area mode: click to select/deselect blocks for integration");
}

void MainWindow::onPPToggleDensity()
{
    auto *r = activeResults();
    if (r) { r->setShowDensity(m_ppActDensity->isChecked()); }
    else { auto *s = activeScalarResults(); if (s) s->setShowDensity(m_ppActDensity->isChecked()); }
}

void MainWindow::onPPToggleContours()
{
    auto *r = activeResults();
    if (r) { r->setShowContours(m_ppActContours->isChecked()); }
    else { auto *s = activeScalarResults(); if (s) s->setShowContours(m_ppActContours->isChecked()); }
}

void MainWindow::onPPToggleMesh()
{
    auto *r = activeResults();
    if (r) { r->setShowMesh(m_ppActMesh->isChecked()); }
    else { auto *s = activeScalarResults(); if (s) s->setShowMesh(m_ppActMesh->isChecked()); }
}

// ================================================================
// Status bar
// ================================================================

int *MainWindow::activeCoords() const
{
    if (auto *e = activeEditor())        { if (e->document()) return &e->document()->Coords; }
    if (auto *r = activeResults())       { if (r->document()) return &r->document()->Coords; }
    if (auto *s = activeScalarResults()) {
        if (s->document())     return &s->document()->Coords;
        if (s->heatDocument()) return &s->heatDocument()->Coords;
        if (s->currDocument()) return &s->currDocument()->Coords;
    }
    return nullptr;
}

void MainWindow::updateCoordinates(double x, double y)
{
    // Check editor and results for problem type
    int pt = 0;
    auto *e = activeEditor();
    auto *r = activeResults();
    auto *s = activeScalarResults();
    if (e && e->document()) pt = e->document()->ProblemType;
    if (r && r->document()) pt = r->document()->ProblemType;
    if (s && s->document()) pt = s->document()->ProblemType;

    const int *coords = activeCoords();
    m_coordLabel->setText(coorddisp::statusText(coords ? *coords : 0, pt, x, y));
}

void MainWindow::showGridPropertiesDialog()
{
    auto *e = activeEditor();
    auto *r = activeResults();
    auto *s = activeScalarResults();
    if (!e && !r && !s) return;
    const double curSize = e ? e->gridSize() : (r ? r->gridSize() : s->gridSize());
    int *coords = activeCoords();

    QDialog gdlg(this);
    gdlg.setWindowTitle(tr("Grid Properties"));
    auto *form = new QFormLayout;
    auto *gEdit = new PyLineEdit;
    gEdit->setText(QString::number(curSize));
    form->addRow(tr("Grid Size"), gEdit);

    // Coordinates is document state, so it only appears when a document is in
    // focus. Grid size is view state and is always editable.
    QComboBox *cbox = nullptr;
    if (coords) {
        cbox = new QComboBox;
        cbox->addItem(tr("Cartesian"));
        cbox->addItem(tr("Polar"));
        cbox->setCurrentIndex(*coords == 1 ? 1 : 0);
        form->addRow(tr("Coordinates"), cbox);
    }

    auto *gbtns = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    connect(gbtns, &QDialogButtonBox::accepted, &gdlg, &QDialog::accept);
    connect(gbtns, &QDialogButtonBox::rejected, &gdlg, &QDialog::reject);
    auto *glay = new QVBoxLayout(&gdlg);
    glay->addLayout(form);
    glay->addWidget(gbtns);

    if (gdlg.exec() != QDialog::Accepted) return;
    const double size = gEdit->evaluateAsDouble(curSize);
    if (e) e->setGridSize(size); else if (r) r->setGridSize(size); else s->setGridSize(size);
    QSettings().setValue("editor/gridSize", size);
    if (coords && cbox) *coords = cbox->currentIndex();
}

void MainWindow::updateStatus(const QString &msg)
{
    m_statusLabel->setText(msg);
}


// ================================================================
// Common menus (File, Edit, Window, Help — always visible)
// ================================================================

void MainWindow::createCommonMenus()
{
    QMenu *file = menuBar()->addMenu(tr("&File"));
    file->addAction(tr("&New"), QKeySequence::New, this, &MainWindow::onNew);
    file->addAction(tr("&Open..."), QKeySequence::Open, this, &MainWindow::onOpen);
    m_actSave = file->addAction(tr("&Save"), QKeySequence::Save, this, &MainWindow::onSave);
    m_actSaveAs = file->addAction(tr("Save &As..."), QKeySequence(), this, &MainWindow::onSaveAs);
    file->addSeparator();
    m_recentFilesMenu = file->addMenu(tr("Recent &Files"));
    updateRecentFilesMenu();
    m_dxfSep = file->addSeparator();
    m_importDxf = file->addAction(tr("&Import DXF..."), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (!e || !e->document()) return;
        QSettings settings;
        QString lastDir = settings.value("lastDirectory", QString()).toString();
        QString path = QFileDialog::getOpenFileName(this, tr("Import DXF"), lastDir,
            tr("DXF Files (*.dxf);;All Files (*)"));
        if (path.isEmpty()) return;
        settings.setValue("lastDirectory", QFileInfo(path).absolutePath());
        auto *doc = e->document();
        doc->pushUndo();
        if (!ReadDXF(*doc, path.toStdString())) {
            QMessageBox::warning(this, tr("Import DXF"), tr("Failed to read DXF file."));
            e->update();
            return;
        }
        if (doc->nodelist.empty()) {
            QMessageBox::information(this, tr("Import DXF"), tr("No geometry found in file."));
            e->update();
            return;
        }
        // Compute suggested tolerance: 1e-4 of bounding box, rounded to 1 sig fig
        // (same formula as OF)
        double x0 = doc->nodelist[0].x, x1 = x0;
        double y0 = doc->nodelist[0].y, y1 = y0;
        for (auto &nd : doc->nodelist) {
            if (nd.x < x0) x0 = nd.x;
            if (nd.x > x1) x1 = nd.x;
            if (nd.y < y0) y0 = nd.y;
            if (nd.y > y1) y1 = nd.y;
        }
        double R = sqrt((x1-x0)*(x1-x0) + (y1-y0)*(y1-y0)) * 1.e-04;
        if (R > 0)
            R = floor(R / pow(10.0, floor(log10(R)))) * pow(10.0, floor(log10(R)));
        else
            R = 1.e-06;

        // Prompt for tolerance
        QDialog dlg(this);
        dlg.setWindowTitle(tr("DXF Import Tolerance"));
        auto *form = new QFormLayout;
        auto *tolEdit = new PyLineEdit;
        tolEdit->setText(QString::number(R, 'g', 15));
        form->addRow(tr("Tolerance:"), tolEdit);
        auto *buttons = new QDialogButtonBox(
            QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
        connect(buttons, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);
        connect(buttons, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);
        auto *layout = new QVBoxLayout(&dlg);
        layout->addLayout(form);
        layout->addWidget(buttons);

        if (dlg.exec() != QDialog::Accepted) {
            doc->undo();  // revert the import
            e->update();
            return;
        }
        double tol = tolEdit->evaluateAsDouble(R);
        doc->EnforcePSLG(tol);
        e->zoomFit();
    });
    m_exportDxf = file->addAction(tr("&Export DXF..."), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (!e || !e->document()) return;
        QSettings settings;
        QString lastDir = settings.value("lastDirectory", QString()).toString();
        QString path = QFileDialog::getSaveFileName(this, tr("Export DXF"), lastDir,
            tr("DXF Files (*.dxf);;All Files (*)"));
        if (path.isEmpty()) return;
        settings.setValue("lastDirectory", QFileInfo(path).absolutePath());
        if (!WriteDXF(*e->document(), path.toStdString()))
            QMessageBox::warning(this, tr("Export DXF"), tr("Failed to write DXF file."));
        else
            updateStatus(tr("Exported %1").arg(QFileInfo(path).fileName()));
    });
    file->addSeparator();
    file->addAction(tr("E&xit"), QKeySequence::Quit, qApp, &QApplication::quit);

    m_editMenu = menuBar()->addMenu(tr("&Edit"));
    QMenu *edit = m_editMenu;
    m_actUndo = edit->addAction(tr("&Undo"), QKeySequence::Undo, [this]() {
        auto *e = activeEditor();
        if (e && e->document() && e->document()->canUndo()) {
            e->document()->undo();
            e->update();
        }
    });
    m_actRedo = edit->addAction(tr("&Redo"), QKeySequence::Redo, [this]() {
        auto *e = activeEditor();
        if (e && e->document() && e->document()->canRedo()) {
            e->document()->redo();
            e->update();
        }
    });
    edit->addSeparator();
    edit->addAction(tr("&Select Region"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->selectWindow();
    });
    edit->addAction(tr("Co&py"), QKeySequence(), this, &MainWindow::onCopy);
    m_actDeleteSelected = edit->addAction(tr("&Delete Selected"), QKeySequence::Delete, [this]() {
        auto *e = activeEditor();
        if (e) e->deleteSelected();   // shared with Backspace; see keyPressEvent
    });
    edit->addAction(tr("&Move"), QKeySequence(), this, &MainWindow::onMove);
    edit->addAction(tr("Sc&ale"), QKeySequence(), this, &MainWindow::onScale);
    edit->addAction(tr("Mi&rror"), QKeySequence(), this, &MainWindow::onMirror);
    edit->addAction(tr("Create &Radius..."), QKeySequence(), this, &MainWindow::onCreateRadius);
    edit->addSeparator();
    // Deliberately no keyboard shortcut: Ctrl+C here would shadow the ordinary
    // Ctrl+C copy in every child window (notably the Output dialog's selectable
    // text), and OF bound no shortcut to this either.
    edit->addAction(tr("Copy as &Bitmap"), QKeySequence(), [this]() {
        QWidget *target = nullptr;
        auto *e = activeEditor(); if (e) target = e;
        if (!target) { auto *r = activeResults(); if (r) target = r; }
        if (!target) { auto *s = activeScalarResults(); if (s) target = s; }
        if (!target) return;
        QPixmap pix = target->grab();
        QApplication::clipboard()->setPixmap(pix);
        updateStatus(tr("View copied to clipboard"));
    });
    edit->addSeparator();
    // Every preference in one tabbed dialog, as in FEMM 4.2, with or without a
    // document open; it opens on the tab for the window in front.
    m_actPreferences = edit->addAction(tr("&Preferences..."), QKeySequence(), [this]() {
        auto *e = activeEditor();
        if (e) {
            int pt = e->document() ? e->document()->physicsType() : 0;
            PreferencesDialog dlg(PreferencesDialog::preTab(pt < 0 ? 0 : pt), this);
            dlg.exec();
            return;
        }
        auto *r = activeResults();
        if (r) { r->showPrefsDialog(this); return; }
        auto *s = activeScalarResults();
        if (s) { s->showPrefsDialog(this); return; }
        PreferencesDialog dlg(PreferencesDialog::generalTab(), this);
        dlg.exec();
    });
}

// ================================================================
// Preprocessor menus and top toolbars
// ================================================================

void MainWindow::createPreprocessorUI()
{
    // --- Menus (inserted after Edit) ---
    // We add them to the menu bar; they'll be hidden/shown via menuAction()->setVisible()

    m_preMenuView = menuBar()->addMenu(tr("&View"));
    m_preMenuView->addAction(tr("Zoom &In"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->zoomIn();
    });
    m_preMenuView->addAction(tr("Zoom &Out"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->zoomOut();
    });
    m_preMenuView->addAction(tr("Zoom &Natural"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->zoomFit();
    });
    m_preMenuView->addAction(tr("Zoom &Window"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->zoomWindow();
    });
    m_preMenuView->addAction(tr("&Keyboard Zoom..."), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (!e) return;
        QDialog dlg(this);
        dlg.setWindowTitle(tr("Keyboard Zoom"));
        auto *form = new QFormLayout;
        auto *leftEdit = new PyLineEdit; auto *botEdit = new PyLineEdit;
        auto *rightEdit = new PyLineEdit; auto *topEdit = new PyLineEdit;
        double x0, y0, x1, y1;
        e->viewBounds(x0, y0, x1, y1);
        leftEdit->setText(QString::number(x0, 'g', 6));
        botEdit->setText(QString::number(y0, 'g', 6));
        rightEdit->setText(QString::number(x1, 'g', 6));
        topEdit->setText(QString::number(y1, 'g', 6));
        form->addRow(tr("Left:"), leftEdit);
        form->addRow(tr("Bottom:"), botEdit);
        form->addRow(tr("Right:"), rightEdit);
        form->addRow(tr("Top:"), topEdit);
        auto *btns = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
        connect(btns, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);
        connect(btns, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);
        auto *lay = new QVBoxLayout(&dlg);
        lay->addLayout(form);
        lay->addWidget(btns);
        if (dlg.exec() == QDialog::Accepted) {
            e->zoomTo(leftEdit->evaluateAsDouble(x0), botEdit->evaluateAsDouble(y0),
                      rightEdit->evaluateAsDouble(x1), topEdit->evaluateAsDouble(y1));
        }
    });
    m_preMenuView->addSeparator();
    m_preMenuView->addAction(tr("Scroll &Left"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->panLeft();
    });
    m_preMenuView->addAction(tr("Scroll &Right"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->panRight();
    });
    m_preMenuView->addAction(tr("Scroll &Up"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->panUp();
    });
    m_preMenuView->addAction(tr("Scroll &Down"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->panDown();
    });
    m_preMenuView->addSeparator();
    m_showNamesMenu = m_preMenuView->addAction(tr("Show Block &Names"));
    m_showNamesMenu->setCheckable(true);
    m_showNamesMenu->setChecked(true);
    connect(m_showNamesMenu, &QAction::toggled, [this](bool on) {
        auto *e = activeEditor(); if (e) { e->setShowNames(on); }
    });
    // Boundary conditions, conductors and point properties drawn on the
    // geometry in colour, with a legend of what is assigned where (a user
    // request, Nov 2026: a missed edge was otherwise found only by selecting
    // each edge in turn)
    m_showBCsMenu = m_preMenuView->addAction(tr("Show &BCs and Assignments"));
    m_showBCsMenu->setCheckable(true);
    m_showBCsMenu->setChecked(false);
    connect(m_showBCsMenu, &QAction::toggled, [this](bool on) {
        auto *e = activeEditor(); if (e) { e->setShowBCs(on); }
    });
    m_preMenuView->addAction(tr("Show &Orphans"), QKeySequence(), [this]() {
        auto *e = activeEditor();
        if (!e || !e->document()) return;
        auto *doc = e->document();
        doc->UnselectAll();
        bool found = false;
        // Count how many lines/arcs reference each node
        std::vector<int> refcount(doc->nodelist.size(), 0);
        for (auto &s : doc->linelist) { refcount[s.n0]++; refcount[s.n1]++; }
        for (auto &a : doc->arclist) { refcount[a.n0]++; refcount[a.n1]++; }
        // Nodes referenced by exactly one segment/arc endpoint are orphaned
        for (int i = 0; i < (int)doc->nodelist.size(); i++) {
            if (refcount[i] == 1) { doc->nodelist[i].IsSelected = true; found = true; }
        }
        if (found) {
            for (auto &s : doc->linelist)
                if (doc->nodelist[s.n0].IsSelected || doc->nodelist[s.n1].IsSelected)
                    s.IsSelected = true;
            for (auto &a : doc->arclist)
                if (doc->nodelist[a.n0].IsSelected || doc->nodelist[a.n1].IsSelected)
                    a.IsSelected = true;
        }
        e->update();
        if (found) updateStatus(tr("Orphaned nodes/segments selected"));
        else updateStatus(tr("No orphaned nodes found"));
    });

    // "Problem" holds only one entry, and between 24eb1f2 and this commit it
    // was a bare QAction on the menu bar for that reason -- one click instead
    // of a single-item menu. That is invisible on macOS: there, QMenuBar is a
    // proxy for the system menu bar, and Cocoa's accepts only submenus at the
    // top level, so the action rendered nowhere. With no toolbar button and no
    // shortcut, Problem Definition -- and with it the problem type, units,
    // precision, min angle and the magnetics FREQUENCY -- was unreachable on
    // macOS from 18 Jul 2026 until this commit.
    //
    // Only macOS was affected, and the reason is not "macOS is special": it is
    // whether the desktop supplies a GLOBAL menu bar. QMenuBar delegates to a
    // system bar only when the platform theme offers one -- always on macOS;
    // on Linux only with KDE's Global Menu widget, a GNOME appmenu extension,
    // or the old Unity. Stock Ubuntu is GNOME with no global bar, so Qt draws
    // the menu bar itself and the bare action rendered fine there (verified).
    //
    // A menu unconditionally anyway: the working Linux case is a default that
    // a user can switch off, one shape everywhere beats an #ifdef, and nothing
    // in a test can catch the regression -- the QAction is valid and enabled
    // on every platform; only a native bar declines to draw it. The menu is
    // the guard.
    m_preMenuProblem = menuBar()->addMenu(tr("&Problem"));
    m_preMenuProblem->addAction(tr("&Problem Definition..."), [this]() {
        auto *e = activeEditor();
        if (!e || !e->document()) return;
        ProblemDialog dlg(e->document(), this);
        dlg.exec();
    });

    m_preMenuGrid = menuBar()->addMenu(tr("&Grid"));
    m_showGridMenu = m_preMenuGrid->addAction(tr("&Show Grid"));
    m_showGridMenu->setCheckable(true);
    m_showGridMenu->setChecked(femmprefs::getBool(femmprefs::preSection(0), "ShowGrid", true));
    connect(m_showGridMenu, &QAction::toggled, [this](bool on) {
        auto *e = activeEditor(); if (e) e->setShowGrid(on);
        if (m_showGridTB && m_showGridTB->isChecked() != on) {
            m_showGridTB->blockSignals(true);
            m_showGridTB->setChecked(on);
            m_showGridTB->blockSignals(false);
        }
    });
    m_snapGridMenu = m_preMenuGrid->addAction(tr("S&nap to Grid"));
    m_snapGridMenu->setCheckable(true);
    m_snapGridMenu->setChecked(femmprefs::getBool(femmprefs::preSection(0), "SnapToGrid", false));
    connect(m_snapGridMenu, &QAction::toggled, [this](bool on) {
        auto *e = activeEditor(); if (e) e->setSnapToGrid(on);
        if (m_snapGridTB && m_snapGridTB->isChecked() != on) {
            m_snapGridTB->blockSignals(true);
            m_snapGridTB->setChecked(on);
            m_snapGridTB->blockSignals(false);
        }
    });
    // Mnemonic is Z, not S: "&Show Grid" already claims S in this menu, and a
    // duplicate accelerator only cycles the highlight instead of activating.
    m_preMenuGrid->addAction(tr("Set Grid Si&ze..."), QKeySequence(),
                             [this]() { showGridPropertiesDialog(); });

    m_preMenuOperation = menuBar()->addMenu(tr("&Operation"));
    // Mode items added after toolbar creation (need m_actNode etc.)

    m_preMenuProperties = menuBar()->addMenu(tr("P&roperties"));
    m_preMenuProperties->addAction(tr("&Materials..."), QKeySequence(), [this]() {
        auto *e = activeEditor();
        if (!e || !e->document()) return;
        PropertyListDialog dlg(e->document(), 2, this);
        dlg.exec();
        e->update();
    });
    m_preMenuProperties->addAction(tr("&Boundary Conditions..."), QKeySequence(), [this]() {
        auto *e = activeEditor();
        if (!e || !e->document()) return;
        PropertyListDialog dlg(e->document(), 1, this);
        dlg.exec();
        e->update();
    });
    m_preMenuProperties->addAction(tr("&Point Properties..."), QKeySequence(), [this]() {
        auto *e = activeEditor();
        if (!e || !e->document()) return;
        PropertyListDialog dlg(e->document(), 0, this);
        dlg.exec();
        e->update();
    });
    // Magnetics calls these "Circuits"; the scalar physics (electrostatics,
    // heat flow, current flow) call them "Conductors". Same dialog; the label
    // is retargeted per active document in the tab-switch handler below.
    m_actCircuits = m_preMenuProperties->addAction(tr("&Circuits..."), QKeySequence(), [this]() {
        auto *e = activeEditor();
        if (!e || !e->document()) return;
        PropertyListDialog dlg(e->document(), 3, this);
        dlg.exec();
        e->update();
    });
    m_actExteriorRegion = m_preMenuProperties->addAction(tr("&Exterior Region..."), QKeySequence(), [this]() {
        auto *e = activeEditor();
        if (!e || !e->document()) return;
        auto *doc = e->document();

        QDialog dlg(this);
        dlg.setWindowTitle(tr("Exterior Region Properties"));
        auto *form = new QFormLayout;
        auto *Zo = new PyLineEdit; Zo->setText(QString::number(doc->extZo, 'g', 15));
        form->addRow(tr("Center of the Exterior Region"), Zo);
        auto *Ro = new PyLineEdit; Ro->setText(QString::number(doc->extRo, 'g', 15));
        form->addRow(tr("Radius of the Exterior Region"), Ro);
        auto *Ri = new PyLineEdit; Ri->setText(QString::number(doc->extRi, 'g', 15));
        form->addRow(tr("Radius of the Interior Region"), Ri);
        auto *buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
        connect(buttons, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);
        connect(buttons, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);
        auto *layout = new QVBoxLayout(&dlg);
        layout->addLayout(form);
        layout->addWidget(buttons);

        if (dlg.exec() == QDialog::Accepted) {
            doc->extZo = Zo->evaluateAsDouble(0);
            doc->extRo = Ro->evaluateAsDouble(0);
            doc->extRi = Ri->evaluateAsDouble(0);
        }
    });
    m_preMenuProperties->addSeparator();
    m_preMenuProperties->addAction(tr("Materials &Library..."), QKeySequence(), [this]() {
        auto *e = activeEditor();
        if (!e || !e->document()) return;
        if (e->document()->physicsType() == 1) {
            ElecMatLibDialog dlg(e->document(), this);
            dlg.exec();
            e->update();
            return;
        }
        if (e->document()->physicsType() == 2) {
            HeatMatLibDialog dlg(e->document(), this);
            dlg.exec();
            e->update();
            return;
        }
        if (e->document()->physicsType() == 3) {
            CurrMatLibDialog dlg(e->document(), this);
            dlg.exec();
            e->update();
            return;
        }
        MatLibDialog dlg(e->document(), this);
        dlg.exec();
        e->update();
    });

    m_preMenuMesh = menuBar()->addMenu(tr("&Mesh"));
    m_preMenuMesh->addAction(tr("&Create Mesh"), QKeySequence(), this, &MainWindow::onCreateMesh);
    m_preMenuMesh->addAction(tr("&Show Mesh"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (!e) return;
        // Pure display toggle. If nothing has been meshed this session there is
        // no mesh to show -- prompt to Create Mesh rather than reading stale
        // (and possibly deleted) .node/.ele off disk.
        if (e->meshEdgeCount() == 0) { updateStatus("No mesh to display — run Create Mesh first"); return; }
        e->setShowMesh(!e->showMesh());
    });
    m_preMenuMesh->addAction(tr("&Purge Mesh"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (!e) return;
        e->clearMesh();
        updateStatus("Mesh cleared");
    });

    m_preMenuAnalysis = menuBar()->addMenu(tr("&Analysis"));
    m_preMenuAnalysis->addAction(tr("&Analyze"), QKeySequence(), this, &MainWindow::onAnalyze);
    m_preMenuAnalysis->addAction(tr("&View Results"), QKeySequence(), this, &MainWindow::onViewResults);

    // --- Top toolbar 1: File ---
    m_preTopBar1 = addToolBar(tr("File"));
    m_preTopBar1->setIconSize(QSize(16, 15));
    m_preTopBar1->setMovable(false);
    m_preTopBar1->addAction(icon("new"), tr("New"), this, &MainWindow::onNew);
    m_preTopBar1->addAction(icon("open_file"), tr("Open"), this, &MainWindow::onOpen);

    // --- Top toolbar 2: Editor ---
    m_preTopBar2 = addToolBar(tr("Editor"));
    m_preTopBar2->setIconSize(QSize(16, 15));
    m_preTopBar2->setMovable(false);

    m_modeGroup = new QActionGroup(this);
    m_modeGroup->setExclusive(true);

    m_actNode = m_preTopBar2->addAction(icon("node"), tr("Node"));
    m_actNode->setCheckable(true); m_actNode->setChecked(true);
    m_actNode->setToolTip(tr("Node mode")); m_modeGroup->addAction(m_actNode);
    connect(m_actNode, &QAction::triggered, this, &MainWindow::onNodeMode);

    m_actSegment = m_preTopBar2->addAction(icon("segment"), tr("Segment"));
    m_actSegment->setCheckable(true); m_actSegment->setToolTip(tr("Segment mode"));
    m_modeGroup->addAction(m_actSegment);
    connect(m_actSegment, &QAction::triggered, this, &MainWindow::onSegmentMode);

    m_actArc = m_preTopBar2->addAction(icon("arc"), tr("Arc"));
    m_actArc->setCheckable(true); m_actArc->setToolTip(tr("Arc segment mode"));
    m_modeGroup->addAction(m_actArc);
    connect(m_actArc, &QAction::triggered, this, &MainWindow::onArcMode);

    m_actBlock = m_preTopBar2->addAction(icon("block"), tr("Block Label"));
    m_actBlock->setCheckable(true); m_actBlock->setToolTip(tr("Block label mode"));
    m_modeGroup->addAction(m_actBlock);
    connect(m_actBlock, &QAction::triggered, this, &MainWindow::onBlockMode);

    m_actGroup = m_preTopBar2->addAction(icon("group"), tr("Group"));
    m_actGroup->setCheckable(true); m_actGroup->setToolTip(tr("Group mode"));
    m_modeGroup->addAction(m_actGroup);
    connect(m_actGroup, &QAction::triggered, this, &MainWindow::onGroupMode);

    // Populate Operation menu now that toolbar mode actions exist
    auto addModeMenuItem = [&](const QString &text, QAction *tbAction) {
        auto *act = m_preMenuOperation->addAction(text);
        act->setCheckable(true);
        m_modeGroup->addAction(act);
        connect(act, &QAction::triggered, [tbAction]() { tbAction->trigger(); });
        connect(tbAction, &QAction::toggled, [act](bool on) {
            act->blockSignals(true);
            act->setChecked(on);
            act->blockSignals(false);
        });
    };
    addModeMenuItem(tr("&Node"), m_actNode);
    addModeMenuItem(tr("&Segment"), m_actSegment);
    addModeMenuItem(tr("&Arc Segment"), m_actArc);
    addModeMenuItem(tr("&Block"), m_actBlock);
    addModeMenuItem(tr("&Group"), m_actGroup);
    m_preMenuOperation->addSeparator();
    m_preMenuOperation->addAction(tr("&Open Selected"), QKeySequence(), [this]() {
        auto *e = activeEditor(); if (e) e->openSelected();
    });

    m_preTopBar2->addSeparator();
    m_preTopBar2->addAction(icon("properties"), tr("Properties"), [this]() {
        auto *e = activeEditor(); if (e) e->openSelected();
    })->setToolTip(tr("Open properties (Space)"));

    m_preTopBar2->addSeparator();
    m_preTopBar2->addAction(icon("mesh"), tr("Mesh"), this, &MainWindow::onCreateMesh);
    m_preTopBar2->addAction(icon("analyze"), tr("Analyze"), this, &MainWindow::onAnalyze);
    m_preTopBar2->addAction(icon("results"), tr("Results"), this, &MainWindow::onViewResults);

    m_preTopBar2->addSeparator();
    m_preTopBar2->addAction(icon("undo"), tr("Undo"), [this]() {
        auto *e = activeEditor();
        if (e && e->document() && e->document()->canUndo()) {
            e->document()->undo();
            e->update();
        }
    });

    m_preTopBar2->addSeparator();
    m_preTopBar2->addAction(icon("rectselect"), tr("Select Window"), [this]() {
        auto *e = activeEditor();
        if (e) e->selectWindow();
    });
    m_preTopBar2->addAction(icon("circselect"), tr("Select Circle"), [this]() {
        auto *e = activeEditor();
        if (e) e->selectCircle();
    });

    m_preTopBar2->addSeparator();
    m_preTopBar2->addAction(icon("move"), tr("Move"), this, &MainWindow::onMove);
    m_preTopBar2->addAction(icon("copy"), tr("Copy"), this, &MainWindow::onCopy);
    m_preTopBar2->addAction(icon("scale"), tr("Scale"), this, &MainWindow::onScale);
    m_preTopBar2->addAction(icon("mirror"), tr("Mirror"), this, &MainWindow::onMirror);
    m_preTopBar2->addAction(icon("createradius"), tr("Create Radius"),
        this, &MainWindow::onCreateRadius);
    m_preTopBar2->addAction(icon("delete"), tr("Delete"),
        this, &MainWindow::onDeleteSelected);
    m_preTopBar2->addSeparator();
    m_preTopBar2->addAction(icon("openboundary"), tr("Open Boundary"), [this]() {
        auto *e = activeEditor(); if (!e || !e->document()) return;
        auto *doc = e->document();

        // Compute defaults matching original FEMM
        double x0 = 1e16, x1 = -1e16, y0 = 1e16, y1 = -1e16;
        for (auto &nd : doc->nodelist) {
            if (nd.x < x0) x0 = nd.x;
            if (nd.x > x1) x1 = nd.x;
            if (nd.y < y0) y0 = nd.y;
            if (nd.y > y1) y1 = nd.y;
        }
        if (doc->nodelist.empty()) { x0 = x1 = y0 = y1 = 0; }

        double defR, defX, defY;
        if (doc->ProblemType == 0) {
            defR = 0.75 * sqrt((x1-x0)*(x1-x0) + (y1-y0)*(y1-y0));
            defX = (x0 + x1) / 2.0;
            defY = (y0 + y1) / 2.0;
        } else {
            defX = 0;
            defY = (y0 + y1) / 2.0;
            defR = 1.5 * sqrt(x1*x1 + (y1-y0)*(y1-y0)/4.0);
        }

        // Build dialog
        QDialog dlg(this);
        dlg.setWindowTitle(tr("Open Boundary (IABC)"));
        auto *form = new QFormLayout;
        auto *layers = new PyLineEdit;
        layers->setText("7");
        auto *radius = new PyLineEdit;
        radius->setText(QString::number(defR, 'g', 15));
        auto *cx = new PyLineEdit;
        cx->setText(QString::number(defX, 'g', 15));
        auto *cy = new PyLineEdit;
        cy->setText(QString::number(defY, 'g', 15));
        auto *edgeType = new QComboBox;
        edgeType->addItem(tr("Dirichlet"));
        edgeType->addItem(tr("Neumann"));
        edgeType->setCurrentIndex(doc->physicsType() == 0 ? 0 : 1);
        form->addRow(tr("Number of Layers (1-12):"), layers);
        form->addRow(tr("Radius:"), radius);
        form->addRow(tr("Center, Horizontal:"), cx);
        form->addRow(tr("Center, Vertical:"), cy);
        form->addRow(tr("Outer Edge Type:"), edgeType);
        auto *buttons = new QDialogButtonBox(
            QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
        connect(buttons, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);
        connect(buttons, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);
        auto *layout = new QVBoxLayout(&dlg);
        layout->addLayout(form);
        layout->addWidget(buttons);

        if (dlg.exec() != QDialog::Accepted) return;

        int nLayers = (int)layers->evaluateAsDouble(7);
        if (nLayers < 1) nLayers = 1;
        if (nLayers > 12) nLayers = 12;
        double r = radius->evaluateAsDouble(defR);
        double xc = cx->evaluateAsDouble(defX);
        double yc = cy->evaluateAsDouble(defY);
        int bc = edgeType->currentIndex();

        doc->pushUndo();
        const char *prefix = "mi";
        if (doc->physicsType() == 1) prefix = "ei";
        else if (doc->physicsType() == 2) prefix = "hi";
        else if (doc->physicsType() == 3) prefix = "ci";
        char cmd[256];
        snprintf(cmd, sizeof(cmd), "%s_makeABC(%d,%.17g,%.17g,%.17g,%d)",
                 prefix, nLayers, r, xc, yc, bc);
        char errmsg[512] = {0};
        if (exec_python(cmd, errmsg, sizeof(errmsg)) != 0)
            QMessageBox::warning(this, "IABC Error", QString("makeABC failed:\n%1").arg(errmsg));
        e->update();
    });
}

// ================================================================
// Postprocessor menus and toolbar
// ================================================================

void MainWindow::createPostprocessorUI()
{
    // --- Menus ---
    m_ppMenuView = menuBar()->addMenu(tr("&View"));
    m_ppActDensity = m_ppMenuView->addAction(tr("&Density Plot"));
    m_ppActDensity->setCheckable(true); m_ppActDensity->setChecked(true);
    connect(m_ppActDensity, &QAction::toggled, this, &MainWindow::onPPToggleDensity);

    m_ppActContours = m_ppMenuView->addAction(tr("&Contour Plot"));
    m_ppActContours->setCheckable(true); m_ppActContours->setChecked(true);
    connect(m_ppActContours, &QAction::toggled, this, &MainWindow::onPPToggleContours);

    // Same handler the toolbar button uses. These three menu items used to
    // report the feature as unimplemented while the toolbar did it perfectly
    // well, so a user who reached for the menu was told the wrong thing.
    m_ppMenuView->addAction(tr("&Vector Plot..."), QKeySequence(), [this]() {
        auto *s = activeScalarResults(); if (s) { s->showVectorPlotDialog(this); return; }
        auto *r = activeResults();
        if (r) {
            r->showVectorPlotDialog(this);
            if (r->m_showVectors) m_ppActDensity->setChecked(false);
        }
    });

    m_ppMenuView->addSeparator();
    m_ppActMesh = m_ppMenuView->addAction(tr("Show &Mesh"));
    m_ppActMesh->setCheckable(true); m_ppActMesh->setChecked(false);
    connect(m_ppActMesh, &QAction::toggled, this, &MainWindow::onPPToggleMesh);

    m_ppMenuView->addSeparator();
    // Labelled per physics in syncPostprocessorMenus: magnetics has circuits,
    // the scalar physics have conductors, and the dialog this opens is titled
    // accordingly. The preprocessor already made the same distinction.
    m_ppActCircProps = m_ppMenuView->addAction(tr("Circuit &Properties..."), QKeySequence(), [this]() {
        auto *r = activeResults(); if (r) { r->showCircuitDialog(this); return; }
        auto *s = activeScalarResults(); if (s) { s->showCircuitDialog(this); return; }
    });
    m_ppMenuView->addAction(tr("&Problem Info"), QKeySequence(), [this]() {
        auto *r = activeResults(); if (r) { r->showProblemInfo(this); return; }
        auto *s = activeScalarResults(); if (s) { s->showProblemInfo(this); return; }
    });
    m_ppMenuView->addAction(tr("Plot &B-H Curves..."), QKeySequence(), [this]() {
        auto *r = activeResults(); if (r) r->showBHCurves(this);
    });
    m_ppMenuView->addSeparator();
    m_ppActNames = m_ppMenuView->addAction(tr("Show Block &Names"));
    m_ppActNames->setCheckable(true);
    connect(m_ppActNames, &QAction::toggled, [this](bool on) {
        auto *r = activeResults(); if (r) { r->m_showNames = on; r->update(); }
        else { auto *s = activeScalarResults(); if (s) { s->m_showNames = on; s->update(); } }
    });
    m_ppActPoints = m_ppMenuView->addAction(tr("Show &Points"));
    m_ppActPoints->setCheckable(true);
    m_ppActPoints->setChecked(true);
    connect(m_ppActPoints, &QAction::toggled, [this](bool on) {
        auto *r = activeResults(); if (r) { r->m_showPoints = on; r->update(); }
        else { auto *s = activeScalarResults(); if (s) { s->m_showPoints = on; s->update(); } }
    });

    // Smoothing is a per-solution property, not just a start-up default: it
    // lives on the results document (the same flag mo_smooth sets), so it can
    // be toggled for the window in front of you without disturbing the
    // preference that seeds new ones.
    m_ppActSmooth = m_ppMenuView->addAction(tr("S&moothing"));
    m_ppActSmooth->setCheckable(true);
    m_ppActSmooth->setChecked(true);
    connect(m_ppActSmooth, &QAction::toggled, [this](bool on) {
        setPostprocessorSmoothing(on);
    });

    m_ppMenuOperation = menuBar()->addMenu(tr("O&peration"));
    m_ppMenuOperation->addAction(tr("&Point Values"), QKeySequence(), this, &MainWindow::onPPPointMode);
    m_ppMenuOperation->addAction(tr("&Contours"), QKeySequence(), this, &MainWindow::onPPContourMode);
    m_ppMenuOperation->addAction(tr("&Areas"), QKeySequence(), this, &MainWindow::onPPAreaMode);
    m_ppMenuOperation->addSeparator();
    m_ppMenuOperation->addAction(tr("Plot &X-Y..."), QKeySequence(), [this]() {
        auto *s = activeScalarResults(); if (s) { s->showXYPlotDialog(this); return; }
        auto *r = activeResults(); if (r) { r->showXYPlotDialog(this); return; }
    });
    m_ppMenuOperation->addAction(tr("&Integrate..."), QKeySequence(), [this]() {
        auto *s = activeScalarResults(); if (s) { s->showIntegrateDialog(this, outputDialog()); return; }
        auto *r = activeResults(); if (r) { r->showIntegrateDialog(this, outputDialog()); return; }
    });

    // Window and Help are added separately and always visible
    // (they're created at the end of createCommonMenus or here)

    // --- Top toolbar ---
    m_ppTopBar = addToolBar(tr("Postprocessor"));
    m_ppTopBar->setIconSize(QSize(16, 15));
    m_ppTopBar->setMovable(false);

    m_ppModeGroup = new QActionGroup(this);
    m_ppModeGroup->setExclusive(true);

    m_ppActPoint = m_ppTopBar->addAction(icon("pp_point"), tr("Point Values"));
    m_ppActPoint->setCheckable(true); m_ppActPoint->setChecked(true);
    m_ppActPoint->setToolTip(tr("Point values mode — click to query fields"));
    m_ppModeGroup->addAction(m_ppActPoint);
    connect(m_ppActPoint, &QAction::triggered, this, &MainWindow::onPPPointMode);

    m_ppActContour = m_ppTopBar->addAction(icon("pp_contour"), tr("Contour"));
    m_ppActContour->setCheckable(true);
    m_ppActContour->setToolTip(tr("Contour mode — define path for line integrals"));
    m_ppModeGroup->addAction(m_ppActContour);
    connect(m_ppActContour, &QAction::triggered, this, &MainWindow::onPPContourMode);

    m_ppActArea = m_ppTopBar->addAction(icon("pp_area"), tr("Area"));
    m_ppActArea->setCheckable(true);
    m_ppActArea->setToolTip(tr("Area mode — select blocks for integration"));
    m_ppModeGroup->addAction(m_ppActArea);
    connect(m_ppActArea, &QAction::triggered, this, &MainWindow::onPPAreaMode);

    m_ppTopBar->addSeparator();
    m_ppTopBar->addAction(icon("pp_plot"), tr("Plot X-Y"), [this]() {
        auto *s = activeScalarResults(); if (s) { s->showXYPlotDialog(this); return; }
        auto *r = activeResults(); if (r) { r->showXYPlotDialog(this); return; }
    })->setToolTip(tr("Plot field values along contour"));
    m_ppTopBar->addAction(icon("pp_integrate"), tr("Integrate"), [this]() {
        auto *s = activeScalarResults(); if (s) { s->showIntegrateDialog(this, outputDialog()); return; }
        auto *r = activeResults(); if (r) { r->showIntegrateDialog(this, outputDialog()); return; }
    })->setToolTip(tr("Line or block integral"));
    m_ppCircPropsTB = m_ppTopBar->addAction(icon("pp_circprops"), tr("Circuit Props"), [this]() {
        auto *s = activeScalarResults(); if (s) { s->showCircuitDialog(this); return; }
        auto *r = activeResults(); if (r) { r->showCircuitDialog(this); return; }
    });

    m_ppTopBar->addSeparator();
    m_ppMeshTB = m_ppTopBar->addAction(icon("pp_showmesh"), tr("Show Mesh"));
    m_ppMeshTB->setCheckable(true);
    m_ppMeshTB->setToolTip(tr("Toggle mesh display"));
    connect(m_ppMeshTB, &QAction::toggled, [this](bool on) {
        auto *r = activeResults(); if (r) r->setShowMesh(on);
        else { auto *s = activeScalarResults(); if (s) s->setShowMesh(on); }
        m_ppActMesh->setChecked(on);
    });

    m_ppTopBar->addAction(icon("pp_cplot"), tr("Contour Plot..."), [this]() {
        auto *s = activeScalarResults(); if (s) { s->showContourPlotDialog(this); m_ppActContours->setChecked(s->showContours()); return; }
        auto *r = activeResults(); if (r) { r->showContourPlotDialog(this); m_ppActContours->setChecked(r->showContours()); return; }
    })->setToolTip(tr("Configure contour plot"));
    m_ppTopBar->addAction(icon("pp_dplot"), tr("Density Plot..."), [this]() {
        auto *s = activeScalarResults(); if (s) { s->showDensityPlotDialog(this); m_ppActDensity->setChecked(s->showDensity()); return; }
        auto *r = activeResults(); if (r) { r->showDensityPlotDialog(this); m_ppActDensity->setChecked(r->showDensity()); return; }
    })->setToolTip(tr("Configure density plot"));
    m_ppTopBar->addAction(icon("pp_vplot"), tr("Vector Plot..."), [this]() {
        auto *s = activeScalarResults(); if (s) { s->showVectorPlotDialog(this); return; }
        auto *r = activeResults();
        if (r) {
            r->showVectorPlotDialog(this);
            if (r->m_showVectors) m_ppActDensity->setChecked(false);
        }
    })->setToolTip(tr("Configure vector plot"));
}

// ================================================================
// Left toolbars (always visible — Script + Navigation)
// ================================================================

void MainWindow::createLeftToolbars()
{
    m_leftScript = new QToolBar(tr("Script"), this);
    m_leftScript->setOrientation(Qt::Vertical);
    m_leftScript->setMovable(false);
    m_leftScript->setIconSize(QSize(16, 15));
    addToolBar(Qt::LeftToolBarArea, m_leftScript);
    m_leftScript->addAction(icon("lua_script"), tr("Python Script"), [this]() {
        QSettings settings;
        QString lastDir = settings.value("lastDirectory", QString()).toString();
        QString path = QFileDialog::getOpenFileName(this, "Open Python Script", lastDir,
            "Python Scripts (*.py);;All Files (*)");
        if (path.isEmpty()) return;
        settings.setValue("lastDirectory", QFileInfo(path).absolutePath());
        QString scriptPath = path; scriptPath.replace('\\', '/');
        QString scriptDir = QFileInfo(path).absolutePath();
        scriptDir.replace('\\', '/');
        std::string chdirCmd = "setcurrentdirectory(\"" + scriptDir.toStdString() + "\")";
        char errmsg[1024] = {};
        exec_python(chdirCmd.c_str(), errmsg, sizeof(errmsg));
        updateStatus(QString("Running %1...").arg(QFileInfo(path).fileName()));
        if (exec_python_file(scriptPath.toStdString().c_str(), errmsg, sizeof(errmsg)) != 0) {
            if (strstr(errmsg, "KeyboardInterrupt")) {
                updateStatus("Script interrupted");   // user pressed Esc
                QMessageBox::information(this, tr("Script Interrupted"),
                                         tr("Script interrupted."));
            } else {
                updateStatus("Script failed");        // clear "Running..." before the dialog
                QMessageBox::warning(this, tr("Script Error"), QString::fromUtf8(errmsg));
            }
        } else {
            updateStatus("Script completed");
        }
    });
    m_leftScript->addAction(icon("lua_console"), tr("Python Console"), [this]() {
        showPyConsole();
    });

    m_leftNav = new QToolBar(tr("Navigation"), this);
    m_leftNav->setOrientation(Qt::Vertical);
    m_leftNav->setMovable(false);
    m_leftNav->setIconSize(QSize(16, 15));
    addToolBar(Qt::LeftToolBarArea, m_leftNav);

    // These work for both preprocessor and postprocessor (magnetics + scalar)
    m_leftNav->addAction(icon("zoomin"), tr("Zoom In"), [this]() {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->zoomIn(); else if (r) r->zoomIn(); else if (s) s->zoomIn();
    });
    m_leftNav->addAction(icon("zoomout"), tr("Zoom Out"), [this]() {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->zoomOut(); else if (r) r->zoomOut(); else if (s) s->zoomOut();
    });
    m_leftNav->addAction(icon("zoomnatural"), tr("Zoom Fit"), [this]() {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->zoomFit(); else if (r) r->zoomFit(); else if (s) s->zoomFit();
    });
    m_leftNav->addAction(icon("zoomwindow"), tr("Zoom Window"), [this]() {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->zoomWindow(); else if (r) r->zoomWindow(); else if (s) s->zoomWindow();
    });
    m_leftNav->addSeparator();
    m_leftNav->addAction(icon("panup"), tr("Pan Up"), [this]() {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->panUp(); else if (r) r->panUp(); else if (s) s->panUp();
    });
    m_leftNav->addAction(icon("pandown"), tr("Pan Down"), [this]() {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->panDown(); else if (r) r->panDown(); else if (s) s->panDown();
    });
    m_leftNav->addAction(icon("panleft"), tr("Pan Left"), [this]() {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->panLeft(); else if (r) r->panLeft(); else if (s) s->panLeft();
    });
    m_leftNav->addAction(icon("panright"), tr("Pan Right"), [this]() {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->panRight(); else if (r) r->panRight(); else if (s) s->panRight();
    });
    m_leftNav->addSeparator();
    m_showGridTB = m_leftNav->addAction(icon("showgrid"), tr("Show Grid"));
    m_showGridTB->setCheckable(true);
    m_showGridTB->setChecked(femmprefs::getBool(femmprefs::preSection(0), "ShowGrid", true));
    connect(m_showGridTB, &QAction::toggled, [this](bool on) {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->setShowGrid(on); else if (r) r->setShowGrid(on); else if (s) s->setShowGrid(on);
        if (m_showGridMenu && m_showGridMenu->isChecked() != on) {
            m_showGridMenu->blockSignals(true);
            m_showGridMenu->setChecked(on);
            m_showGridMenu->blockSignals(false);
        }
    });
    m_snapGridTB = m_leftNav->addAction(icon("snapgrid"), tr("Snap Grid"));
    m_snapGridTB->setCheckable(true);
    m_snapGridTB->setChecked(femmprefs::getBool(femmprefs::preSection(0), "SnapToGrid", false));
    connect(m_snapGridTB, &QAction::toggled, [this](bool on) {
        auto *e = activeEditor(); auto *r = activeResults(); auto *s = activeScalarResults();
        if (e) e->setSnapToGrid(on); else if (r) r->setSnapToGrid(on); else if (s) s->setSnapToGrid(on);
        if (m_snapGridMenu && m_snapGridMenu->isChecked() != on) {
            m_snapGridMenu->blockSignals(true);
            m_snapGridMenu->setChecked(on);
            m_snapGridMenu->blockSignals(false);
        }
    });
    m_leftNav->addAction(icon("gridsize"), tr("Grid Size"),
                         [this]() { showGridPropertiesDialog(); });

    // Add Window and Help menus
    m_windowMenu = menuBar()->addMenu(tr("&Window"));
    QMenu *window = m_windowMenu;
    window->addAction(tr("&Cascade"), QKeySequence(), [this]() { m_mdiArea->cascadeSubWindows(); });
    window->addAction(tr("&Tile"), QKeySequence(), [this]() { m_mdiArea->tileSubWindows(); });
    window->addSeparator();
    // Dynamically populate with open windows when menu is shown
    connect(window, &QMenu::aboutToShow, [this, window]() {
        // Remove old dynamic entries (after the separator)
        auto actions = window->actions();
        for (int i = 3; i < actions.size(); i++)  // skip Cascade, Tile, separator
            window->removeAction(actions[i]);
        // Add current subwindows
        auto subs = m_mdiArea->subWindowList();
        for (int i = 0; i < subs.size(); i++) {
            QString title = subs[i]->windowTitle();
            QAction *a = window->addAction(QString("%1. %2").arg(i + 1).arg(title));
            a->setCheckable(true);
            a->setChecked(subs[i] == m_mdiArea->activeSubWindow());
            connect(a, &QAction::triggered, [this, sub = subs[i]]() {
                m_mdiArea->setActiveSubWindow(sub);
                sub->showMaximized();
            });
        }
    });

    QMenu *help = menuBar()->addMenu(tr("&Help"));
    help->addAction(tr("&Manual"), QKeySequence(Qt::Key_F1), [this]() {
        // Beside the executable on Windows and Linux, where the installer and
        // the build scripts put it; Contents/Resources/ in a macOS bundle,
        // because a document in Contents/MacOS/ is sealed as nested code by
        // codesign; and ../share/femm for a split (FHS) install. femmResource
        // knows all three, and is the same search python/, the PyBridge worker
        // and the material-library originals use.
        const QString pdfPath =
            QString::fromStdString(femmResource("manual.pdf"));
        if (QFile::exists(pdfPath))
            QDesktopServices::openUrl(QUrl::fromLocalFile(pdfPath));
        else
            QMessageBox::warning(this, tr("Manual Not Found"),
                tr("Could not find manual.pdf in the application directory."));
    });
    help->addSeparator();
    help->addAction(tr("&About"), QKeySequence(), [this]() {
        // The build number is what tells one build of a version from another
        // in a bug report -- the job FEMM 4.2's About box gave __DATE__. See
        // common/build_info.h; the title stays the bare version so the window
        // caption does not move about from build to build.
        showAbout(this, QString("femm %1").arg(femm_version()),
            QString("Finite Element Method Magnetics, Version %1 (build %2)\n")
                .arg(femm_version(), femm_build()) +
            "Copyright © 2026 David Meeker and contributors\n\n"
            "The femm-qt application (this GUI, the libfemm engine, the IPC "
            "server, the tangle mesher, and the language bindings) is released "
            "under the MIT License.\n\n"
            "The finite element field solvers (fkn, belasolv, hsolv, csolv) are "
            "released under the GNU General Public License, version 3 or later. "
            "This software is provided WITHOUT ANY WARRANTY, to the extent "
            "permitted by law. See the bundled LICENSE and COPYING files for the "
            "full terms.\n\n"
            "This program uses the Qt framework under the GNU Lesser General "
            "Public License v3. See Help > About Qt for details.\n\n"
            "This program embeds MicroPython 1.28.0 (Copyright © 2013-2026 "
            "Damien P. George and contributors) and ulab (Copyright © 2019 "
            "Zoltán Vörös and contributors), both under the MIT License. See "
            "micropython/LICENSE.micropython and "
            "micropython/ulab/LICENSE for details.\n\n"
            "MicroPython's memory is managed by the Boehm-Demers-Weiser "
            "garbage collector (Copyright © 1988-2025 Hans-J. Boehm, Alan J. "
            "Demers, Xerox Corporation, Silicon Graphics, Hewlett-Packard and "
            "Ivan Maidanski), under an X11-style license. See "
            "LICENSE-bdwgc.txt for details.\n\n"
            "The pure-Python standard-library modules are from micropython-lib "
            "(Copyright © 2013-2026 micropython-lib contributors), under the "
            "MIT License. See LICENSE-micropython-lib.txt for details.\n\n"
            "The dense linear algebra of numpy.linalg in scripts is LAPACK "
            "(Copyright © 1992-2013 The University of Tennessee and The "
            "University of Tennessee Research Foundation, The University of "
            "California Berkeley and The University of Colorado Denver), under "
            "a modified BSD license, as translated to C by NumPy (Copyright © "
            "2005-2025 NumPy Developers), under the BSD 3-clause license. See "
            "LICENSE-LAPACK.txt and LICENSE-numpy.txt for details.\n\n"
            "Its complex elementary functions (sin, cos, tan, sinh, cosh, tanh, "
            "their inverses, and log) are derived from CPython's cmath module "
            "(Copyright © 2001-2024 Python Software Foundation; All Rights "
            "Reserved), under the Python Software Foundation License Version 2. "
            "See LICENSE-Python.txt for details.\n\n"
            "Its least-squares fitting (leastsq, curve_fit) is transcribed "
            "from MINPACK (Copyright © 1999 University of Chicago), under the "
            "Minpack license. This product includes software developed by the "
            "University of Chicago, as Operator of Argonne National "
            "Laboratory. See LICENSE-MINPACK.txt for details.\n\n"
            "Parts of scipy for scripts are adapted from SciPy (Copyright © "
            "2001-2002 Enthought, Inc. 2003, SciPy Developers), and its "
            "special functions are xsf (Copyright © 2024, SciPy), with the "
            "Cephes library (Copyright © 1984, 1995, 2000 Stephen L. Moshier) "
            "and the Faddeeva package (Copyright © 2012 Massachusetts "
            "Institute of Technology), under the BSD 3-clause and MIT "
            "licenses. See LICENSE-SciPy.txt, LICENSE-xsf.txt and "
            "LICENSE-xsf-bundled.txt for details.\n\n"
            "Its sine, cosine, tangent and inverse hyperbolic cosine are "
            "openlibm's, from FreeBSD's msun "
            "and FDLIBM (Copyright © 1993 Sun Microsystems, Inc.; Copyright © "
            "2002-2003 David Schultz and Mike Barcroft; Copyright © 2011-14 The "
            "Julia Project), under the FDLIBM notice, the BSD 2-clause, ISC and "
            "MIT licenses. See LICENSE-openlibm.txt for details.\n\n"
            "Its power function is musl's, from Arm's optimized-routines "
            "(Copyright © 2005-2020 Rich Felker, et al.; Copyright © 2018 Arm "
            "Limited), under the MIT license. See LICENSE-musl.txt for "
            "details.\n\n"
            "Its scripts turn floats into text and back with CPython's dtoa.c "
            "by David M. Gay (Copyright © 1991, 2000, 2001 Lucent "
            "Technologies), under Gay's notice and the Python Software "
            "Foundation License. See LICENSE-dtoa.txt for details.\n\n"
            "The bundled Lua 4 client uses Lua (Copyright © 1994-2026 Lua.org, "
            "PUC-Rio) and LuaSocket (Copyright © 2004-2007 Diego Nehab). See "
            "Lua-COPYRIGHT.txt and LuaSocket-COPYRIGHT.txt for details.");
    });
    help->addAction(tr("About &Qt"), QKeySequence(), []() {
        QApplication::aboutQt();
    });
}

void MainWindow::createStatusBar()
{
    m_coordLabel = new QLabel("(x=0, y=0)");
    m_coordLabel->setMinimumWidth(250);
    statusBar()->addWidget(m_coordLabel);
    m_statusLabel = new QLabel("Ready");
    statusBar()->addWidget(m_statusLabel, 1);
    if (m_server && m_server->isListening()) {
        QLabel *ipcLabel = new QLabel(QString("IPC: localhost:%1").arg(m_server->port()));
        statusBar()->addPermanentWidget(ipcLabel);
    }
}

void MainWindow::onCreateRadius()
{
    auto *e = activeEditor(); if (!e || !e->document()) return;
    auto *doc = e->document();
    int nodeIdx = -1;
    for (int i = 0; i < (int)doc->nodelist.size(); i++) {
        if (doc->nodelist[i].IsSelected && doc->CanCreateRadius(i)) {
            nodeIdx = i; break;
        }
    }
    if (nodeIdx < 0) {
        QMessageBox::information(this, tr("Create Radius"),
            tr("Select a node at the junction of exactly two lines/arcs."));
        return;
    }
    QDialog rdlg(this);
    rdlg.setWindowTitle(tr("Create Radius"));
    auto *rlay = new QHBoxLayout(&rdlg);
    rlay->addWidget(new QLabel(tr("Radius:")));
    auto *rEdit = new PyLineEdit; rEdit->setText("1"); rlay->addWidget(rEdit);
    auto *rbtns = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    connect(rbtns, &QDialogButtonBox::accepted, &rdlg, &QDialog::accept);
    connect(rbtns, &QDialogButtonBox::rejected, &rdlg, &QDialog::reject);
    rlay->addWidget(rbtns);
    if (rdlg.exec() != QDialog::Accepted) return;
    double r = rEdit->evaluateAsDouble();
    if (r <= 0) return;
    doc->pushUndo();
    if (!doc->CreateRadius(nodeIdx, r))
        QMessageBox::warning(this, tr("Create Radius"),
            tr("Could not make a radius of the prescribed dimension."));
    e->update();
}

void MainWindow::onMove()
{
    auto *e = activeEditor(); if (!e || !e->document()) return;
    CopyMoveDialog dlg(true, this);
    if (dlg.exec() != QDialog::Accepted) return;
    e->document()->pushUndo();
    if (dlg.isTranslate())
        e->document()->TranslateMove(dlg.dx(), dlg.dy(), e->editAction());
    else
        e->document()->RotateMove(CComplex(dlg.aboutX(), dlg.aboutY()),
                                  dlg.angle(), e->editAction());
    e->invalidateMeshDisplay();
    e->update();
}

void MainWindow::onCopy()
{
    auto *e = activeEditor(); if (!e || !e->document()) return;
    CopyMoveDialog dlg(false, this);
    if (dlg.exec() != QDialog::Accepted) return;
    e->document()->pushUndo();
    if (dlg.isTranslate())
        e->document()->TranslateCopy(dlg.dx(), dlg.dy(), dlg.copies(), e->editAction());
    else
        e->document()->RotateCopy(CComplex(dlg.aboutX(), dlg.aboutY()),
                                  dlg.angle(), dlg.copies(), e->editAction());
    e->update();
}

void MainWindow::onScale()
{
    auto *e = activeEditor(); if (!e || !e->document()) return;

    // Default the base point to the center of the bounding box of the SELECTED
    // geometry, so scaling grows/shrinks about what is being scaled rather than
    // about the origin. Matches OF (cdrawView.cpp OnEditScale).
    double cx = 0, cy = 0;
    double xmin, ymin, xmax, ymax;
    if (e->document()->getBoundingBox(xmin, ymin, xmax, ymax, true)) {
        cx = (xmin + xmax) / 2.0;
        cy = (ymin + ymax) / 2.0;
    }

    QDialog dlg(this);
    dlg.setWindowTitle(tr("Scale"));
    auto *lay = new QGridLayout(&dlg);
    lay->addWidget(new QLabel(tr("Base point, x:")), 0, 0);
    auto *bx = new PyLineEdit; bx->setText(QString::number(cx, 'g', 10)); lay->addWidget(bx, 0, 1);
    lay->addWidget(new QLabel(tr("Base point, y:")), 1, 0);
    auto *by = new PyLineEdit; by->setText(QString::number(cy, 'g', 10)); lay->addWidget(by, 1, 1);
    lay->addWidget(new QLabel(tr("Scale factor:")), 2, 0);
    auto *sf = new PyLineEdit; sf->setText("1"); lay->addWidget(sf, 2, 1);
    auto *btns = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    connect(btns, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);
    connect(btns, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);
    lay->addWidget(btns, 3, 0, 1, 2);

    if (dlg.exec() != QDialog::Accepted) return;
    e->document()->pushUndo();
    e->document()->ScaleMove(bx->evaluateAsDouble(), by->evaluateAsDouble(),
                             sf->evaluateAsDouble(1.0), e->editAction());
    e->invalidateMeshDisplay();
    e->update();
}

void MainWindow::onMirror()
{
    auto *e = activeEditor(); if (!e || !e->document()) return;

    QDialog dlg(this);
    dlg.setWindowTitle(tr("Mirror"));

    // Two points, each as a labelled group holding side-by-side x and y edits
    // (matching OF's IDD_MIRRORDLG).
    auto *ax = new PyLineEdit; ax->setText("0");
    auto *ay = new PyLineEdit; ay->setText("0");
    auto *bxe = new PyLineEdit; bxe->setText("0");
    auto *bye = new PyLineEdit; bye->setText("0");

    auto makePointGroup = [](const QString &title, PyLineEdit *xEdit, PyLineEdit *yEdit) {
        auto *box = new QGroupBox(title);
        auto *row = new QHBoxLayout(box);
        row->addWidget(xEdit);
        row->addWidget(yEdit);
        return box;
    };

    auto *btns = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    connect(btns, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);
    connect(btns, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);

    auto *lay = new QVBoxLayout(&dlg);
    lay->addWidget(makePointGroup(tr("First point on line of symmetry"), ax, ay));
    lay->addWidget(makePointGroup(tr("Second point on line of symmetry"), bxe, bye));
    lay->addWidget(btns);

    if (dlg.exec() != QDialog::Accepted) return;
    e->document()->pushUndo();
    e->document()->MirrorSelected(ax->evaluateAsDouble(), ay->evaluateAsDouble(),
                                  bxe->evaluateAsDouble(), bye->evaluateAsDouble(),
                                  e->editAction());
    e->invalidateMeshDisplay();
    e->update();
}

void MainWindow::onDeleteSelected()
{
    // Toolbar Delete button. Same implementation as Edit|Delete Selected and
    // as Backspace in the drawing, so the three cannot drift apart.
    auto *e = activeEditor();
    if (e) e->deleteSelected();
}

void MainWindow::showPyConsole()
{
    // Constructed eagerly in the ctor; just reveal it.
    m_pyConsole->show();
    m_pyConsole->raise();
}

void MainWindow::hidePyConsole()
{
    if (m_pyConsole) m_pyConsole->hide();
}

void MainWindow::clearPyConsole()
{
    if (m_pyConsole) m_pyConsole->clearOutput();
}

bool MainWindow::eventFilter(QObject *obj, QEvent *event)
{
    // macOS never puts a document on the command line. Double-clicking a .fem
    // in Finder, or dropping one on the Dock icon, arrives as a QFileOpenEvent
    // on the application instead -- at launch as well as while running -- and
    // the Info.plist already registers us as the editor for all four problem
    // types, so without this Finder starts FEMM and the file is dropped on the
    // floor. Deferred for the same reason as dropEvent. Other platforms never
    // send it.
    if (event->type() == QEvent::FileOpen && obj == qApp) {
        const QString f = static_cast<QFileOpenEvent *>(event)->file();
        if (!f.isEmpty() && femmOpenable(f)) {
            QTimer::singleShot(0, this, [this, f]() {
                if (!py_is_running()) openPath(f);
            });
            return true;
        }
    }
    // While a script is running, Esc interrupts it (application-wide). The GUI
    // is otherwise blocked in the interpreter; PyConsole's VM-loop event pump
    // dispatches this keypress, which raises KeyboardInterrupt at the next VM
    // branch. Esc carries no modifier, so it doesn't shadow Ctrl+C/Copy, and
    // this only fires while a script is actually running.
    if (event->type() == QEvent::KeyPress && py_is_running()) {
        auto *ke = static_cast<QKeyEvent *>(event);
        if (ke->key() == Qt::Key_Escape) {
            py_request_interrupt();
            return true;
        }
    }
    return QMainWindow::eventFilter(obj, event);
}

OutputDialog *MainWindow::outputDialog()
{
    if (!m_outputDlg)
        m_outputDlg = new OutputDialog(this);
    return m_outputDlg;
}
