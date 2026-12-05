// SPDX-License-Identifier: MIT
// Copyright (C) 2026 David Meeker and contributors

// editor_widget.h — FEMM geometry editor widget
// Matches the original FEMM interaction model:
//   - EditAction selects the current mode (node/segment/arc/block/group)
//   - Left click creates the entity for the current mode
//   - Right click toggles selection of the nearest entity of that type
//   - Space bar opens property dialog for selected entities
//   - Middle-button drag pans the view
#ifndef EDITOR_WIDGET_H
#define EDITOR_WIDGET_H

#include <QWidget>
#include <QColor>
#include <QPolygonF>
#include <string>

class DocumentBase;

class EditorWidget : public QWidget
{
    Q_OBJECT

public:
    explicit EditorWidget(DocumentBase *doc, QWidget *parent = nullptr);
    ~EditorWidget();

    DocumentBase *document() const { return m_doc; }

    // EditAction: 0=Node, 1=Segment, 2=Block Label, 3=Arc Segment, 4=Group
    void setEditAction(int action);
    int editAction() const { return m_editAction; }

    // Delete everything currently selected. Shared by Edit|Delete Selected
    // (bound to Delete) and by Backspace handled in keyPressEvent.
    void deleteSelected();

    // Zoom/pan
    void zoomIn();
    void zoomOut();
    void zoomFit();
    void zoomTo(double x0, double y0, double x1, double y1);
    void viewBounds(double &x0, double &y0, double &x1, double &y1) const;
    void zoomWindow();   // enter zoom-window mode
    void selectWindow(); // enter select-window mode
    void selectCircle(); // enter select-circle mode
    void panLeft();
    void panRight();
    void panUp();
    void panDown();

    // Grid
    void setShowGrid(bool on) { m_showGrid = on; update(); }
    bool showGrid() const { return m_showGrid; }
    void setSnapToGrid(bool on) { m_snapToGrid = on; }
    bool snapToGrid() const { return m_snapToGrid; }
    void setGridSize(double size) { m_gridSize = size; update(); }
    double gridSize() const { return m_gridSize; }

    // Display options
    void setShowNames(bool on) { m_showNames = on; update(); }
    bool showNames() const { return m_showNames; }
    // What the edit mode assigns drawn on the geometry, with a legend (View >
    // Show BCs and Assignments; the preference is still ShowBCs): boundary
    // conditions, conductors and point properties, or in Point mode the
    // nodes' properties only, or in Group mode the groups
    void setShowBCs(bool on) { m_showBCs = on; update(); }
    bool showBCs() const { return m_showBCs; }
    void setShowMesh(bool on) { m_showMesh = on; update(); }
    bool showMesh() const { return m_showMesh; }

    // For operations that relocate existing geometry (Move/Scale/Mirror): the
    // mesh no longer conforms, but the node/segment/arc COUNTS are unchanged,
    // so the paint-time check cannot see it. Mesh data is kept -- Show Mesh
    // turns it back on. Callers repaint themselves.
    void invalidateMeshDisplay() { m_showMesh = false; }
    void loadMeshFromData(int numNodes, const double *nx, const double *ny,
                          int numTris, const int *triNodes, const int *triRegion);
    void clearMesh();
    int meshNodeCount() const { return (int)m_meshNodes.size(); }
    int meshEdgeCount() const { return (int)m_meshLines.size() + (int)m_greyMeshLines.size(); }
    int greyMeshLineCount() const { return (int)m_greyMeshLines.size(); }

    // Open properties for selected entities (space bar)
    void openSelected();

signals:
    void coordinatesChanged(double x, double y);
    void statusMessage(const QString &msg);
    void editActionChanged(int action);

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void mouseDoubleClickEvent(QMouseEvent *event) override;
    void mouseMoveEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;
    void wheelEvent(QWheelEvent *event) override;
    void keyPressEvent(QKeyEvent *event) override;
    bool focusNextPrevChild(bool next) override { (void)next; return false; }
    void resizeEvent(QResizeEvent *event) override;

private:
    // Coordinate transforms
    QPointF toScreen(double xd, double yd) const;
    void toDrawing(int xs, int ys, double &xd, double &yd) const;
    void applySnap(double &x, double &y) const;

    // Drawing helpers
    void drawGrid(QPainter &p);
    void drawNodes(QPainter &p);
    void drawSegments(QPainter &p);
    void drawArcSegments(QPainter &p);
    void drawBlockLabels(QPainter &p);
    // Show BCs and Assignments: index of a name in the document's list of
    // boundaries, conductors or point properties (-1 for none); the colour and
    // line style of index i; and the legend
    int boundaryIndex(const std::string &name) const;
    int conductorIndex(const std::string &name) const;
    int pointPropIndex(const std::string &name) const;
    bool conductorsOnEdges() const;
    QColor bcColor(int i) const;
    Qt::PenStyle bcStyle(int i) const;
    void drawEdge(QPainter &p, const QPolygonF &line, bool selected,
                  const std::string &boundary, const std::string &conductor, int group);
    void drawBCLegend(QPainter &p);
    // Show BCs and Assignments shows what the current edit mode assigns:
    // groups in Group mode, point properties (and conductors) in Point mode,
    // boundary conditions otherwise
    enum AssignView { AV_BCs, AV_Points, AV_Groups };
    AssignView assignView() const;
    // a group's colour index (-1 for group 0, which keeps the default colours)
    static int groupIndex(int group) { return group == 0 ? -1 : group - 1; }
    void drawMesh(QPainter &p);

    DocumentBase *m_doc;

    // View transform
    double m_ox = 0.0, m_oy = 0.0;
    double m_mag = 100.0;

    // Edit state
    int m_editAction = 0;   // 0=Node, 1=Seg, 2=Block, 3=Arc, 4=Group
    int m_firstPoint = -1;  // first node for segment/arc creation

    // Persistent arc dialog values (carry over between draws)
    double m_arcAngle = 90.0;
    double m_arcMaxSeg = 10.0;
    int m_arcBdryIdx = 0;   // 0 = "<None>"

    // Grid
    bool m_showGrid = true;
    bool m_snapToGrid = false;
    double m_gridSize = 1.0;

    // Display
    bool m_showNames = true;
    bool m_showBCs = false;
    bool m_showMesh = false;

    // Mesh display (loaded from tangle output)
    struct MeshNode { double x, y; };
    struct MeshEdge { int n0, n1; };
    std::vector<MeshNode> m_meshNodes;
    std::vector<MeshEdge> m_meshLines;     // edges in defined regions (yellow)
    std::vector<MeshEdge> m_greyMeshLines; // edges in undefined regions (grey)

    // Geometry the displayed mesh was built against. If a node, segment or arc
    // is added or deleted the mesh no longer conforms, so it stops being shown
    // (OF does the same). Block labels are deliberately not counted: they do
    // not change the triangulation's shape.
    void hideMeshIfGeometryChanged();
    size_t m_meshGeomNodes = 0, m_meshGeomLines = 0, m_meshGeomArcs = 0;

    // Pan state (middle-button drag)
    bool m_panning = false;
    QPoint m_panStart;
    double m_panOxStart = 0.0, m_panOyStart = 0.0;

    // Zoom window / select window / select circle mode
    int m_zoomWndFlag = 0;     // 0=inactive, 1=waiting, 2=dragging
    int m_selectWndFlag = 0;
    int m_selectCircFlag = 0;
    double m_wndX0 = 0, m_wndY0 = 0;  // start corner/center in drawing coords
    QPoint m_rubberStart;              // start in screen coords

    // Current mouse position in drawing coords
    double m_mx = 0, m_my = 0;

    // Colors (matching original FEMM)
    static constexpr QColor nodeColor() { return QColor(0, 0, 0); }
    static constexpr QColor lineColor() { return QColor(0, 0, 255); }
    static constexpr QColor blockColor() { return QColor(0, 128, 0); }
    static constexpr QColor selColor() { return QColor(255, 0, 0); }
    static constexpr QColor gridColor() { return QColor(220, 220, 220); }
    static constexpr QColor nameColor() { return QColor(255, 128, 0); }
};

#endif // EDITOR_WIDGET_H
