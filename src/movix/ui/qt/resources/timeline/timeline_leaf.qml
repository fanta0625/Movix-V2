import QtQuick 2.15

Item {
    id: root
    objectName: "timelineQuickLeaf"
    implicitWidth: 640
    implicitHeight: 360

    property string rendererState: "loading"
    property string rendererCapability: "unknown"
    property var themeTokens: ({})
    property var rejectionVisual: ({})
    property bool snapEnabled: false
    property var snapFeedback: ({})
    signal snapToggleRequested()
    property var projection: ({
        contentWidth: 0,
        contentHeight: 0,
        ruler: { geometry: { x: 0, y: 0, width: 0, height: 0 }, label: "", themeToken: "timeline_ruler", layerZ: 0 },
        tracks: [],
        ticks: [],
        cards: [],
        playhead: {
            line: { x: 0, y: 0, width: 0, height: 0 },
            handle: { x: 0, y: 0, width: 0, height: 0 },
            label: "",
            themeToken: "playhead",
            layerZ: 0
        },
        selection: [],
        dragOverlay: [],
        viewport: {
            width: 640,
            height: 360,
            scrollX: 0,
            scrollY: 0,
            scaleX: 1,
            dpr: 1,
            framingInsetX: 0,
            visibleScene: { x: 0, y: 0, width: 640, height: 360 }
        }
    })

    property var pointerVisual: []
    property int renderedCardCount: projection.cards.length
    property int renderedTrackCount: projection.tracks.length
    property int renderedTickCount: projection.ticks.length
    property string renderedSelectionKeys: selectionKeySummary()
    property string renderedDragSummary: dragSummary()
    property string renderedResourceTokenSummary: resourceTokenSummary()
    property string renderedResourceStatusSummary: resourceStatusSummary()
    property real renderedViewportScale: projection.viewport.scaleX
    property real renderedViewportScrollX: projection.viewport.scrollX
    property real renderedViewportScrollY: projection.viewport.scrollY
    property real renderedViewportDpr: projection.viewport.dpr
    property real renderedViewportFramingInsetX: projection.viewport.framingInsetX
    property real renderedVisibleSceneX: projection.viewport.visibleScene.x
    property real renderedPlayheadX: projection.playhead.line.x
    property string renderedPointerSummary: pointerSummary()
    property string renderedSnapFeedback: snapFeedback.active === true
        ? snapFeedback.kind + ":" + snapFeedback.time
        : ""
    property real renderedRulerY: rulerLayer.y
    property real renderedRulerScrollX: rulerContent.x
    property real renderedBodyY: bodyViewport.y
    property real renderedBodyHeight: bodyViewport.height
    property real renderedBodyScrollY: sceneLayer.y

    function themeColor(token) {
        return root.themeTokens[token] || root.themeTokens.text_secondary || "transparent"
    }

    function rejectionHas(visualKey) {
        return rejectionVisual.visualKey === visualKey
    }

    function selectionHas(visualKey, token) {
        for (var i = 0; i < projection.selection.length; i++) {
            var selected = projection.selection[i]
            if (selected.visualKey === visualKey && selected.tokens.indexOf(token) >= 0) {
                return true
            }
        }
        return false
    }

    function pointerFor(visualKey) {
        for (var i = 0; i < pointerVisual.length; i++) {
            if (pointerVisual[i].visualKey === visualKey) {
                return pointerVisual[i]
            }
        }
        return null
    }

    function pointerSummary() {
        var values = []
        for (var i = 0; i < pointerVisual.length; i++) {
            var pointer = pointerVisual[i]
            var edge = pointer.edge || "body"
            var state = pointer.pressed ? "pressed" : "hover"
            values.push(pointer.visualKey + ":" + edge + ":" + state)
        }
        return values.join("|")
    }

    function selectionKeySummary() {
        var values = []
        for (var i = 0; i < projection.selection.length; i++) {
            var selected = projection.selection[i]
            values.push(selected.visualKey + ":" + selected.tokens.join("+"))
        }
        return values.join("|")
    }

    function dragSummary() {
        var values = []
        for (var i = 0; i < projection.dragOverlay.length; i++) {
            var drag = projection.dragOverlay[i]
            values.push(drag.visualKey + ":" + drag.mode + ":" + drag.state)
        }
        return values.join("|")
    }

    function resourceTokenSummary() {
        var values = []
        for (var i = 0; i < projection.cards.length; i++) {
            var resources = projection.cards[i].resourceVisuals
            for (var j = 0; j < resources.length; j++) {
                values.push(resources[j].visualKey + ":" + resources[j].role + ":" + resources[j].token)
            }
        }
        return values.join("|")
    }

    function resourceStatusSummary() {
        var values = []
        for (var i = 0; i < projection.cards.length; i++) {
            var resources = projection.cards[i].resourceVisuals
            for (var j = 0; j < resources.length; j++) {
                values.push(resources[j].visualKey + ":" + resources[j].statusText)
            }
        }
        return values.join("|")
    }

    Rectangle {
        anchors.fill: parent
        color: root.themeColor("timeline_background")
    }

    Rectangle {
        id: rendererStateBanner
        visible: root.rendererState === "renderer_unavailable"
            || root.rendererState === "renderer_failed"
            || root.rendererState === "degraded"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 28
        color: root.rendererState === "degraded"
            ? root.themeColor("warning")
            : root.themeColor("error")
        z: 1000

        Text {
            anchors.fill: parent
            anchors.leftMargin: 8
            verticalAlignment: Text.AlignVCenter
            text: root.rendererState === "degraded"
                ? "Timeline renderer degraded"
                : "Timeline renderer unavailable"
            color: root.themeColor("text_on_accent")
            font.pixelSize: 11
            elide: Text.ElideRight
        }
    }

    Rectangle {
        id: snapToggle
        objectName: "timelineSnapToggle"
        width: 46
        height: 20
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: 6
        radius: 2
        color: root.snapEnabled
            ? root.themeColor("accent_violet")
            : root.themeColor("elevated_surface")
        border.width: 1
        border.color: root.snapEnabled
            ? root.themeColor("accent_violet")
            : root.themeColor("border")
        z: 1100

        Text {
            anchors.fill: parent
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            text: "Snap"
            color: root.snapEnabled
                ? root.themeColor("text_on_accent")
                : root.themeColor("text_secondary")
            font.pixelSize: 10
        }

        MouseArea {
            anchors.fill: parent
            onClicked: root.snapToggleRequested()
        }
    }

    Item {
        id: viewportBounds
        objectName: "timelineViewportVisual"
        width: root.projection.viewport.width
        height: root.projection.viewport.height
        clip: true

        Item {
            id: rulerLayer
            objectName: "timelineRulerLayer"
            width: parent.width
            height: root.projection.ruler.geometry.height
            clip: true
            z: root.projection.ruler.layerZ + 1

            Item {
                id: rulerContent
                objectName: "timelineRulerContent"
                x: root.projection.viewport.framingInsetX
                    - root.projection.viewport.scrollX
                y: 0
                width: root.projection.ruler.geometry.width
                    * root.projection.viewport.scaleX
                height: root.projection.ruler.geometry.height

                Rectangle {
                    x: root.projection.ruler.geometry.x
                        * root.projection.viewport.scaleX
                    y: root.projection.ruler.geometry.y
                    width: root.projection.ruler.geometry.width
                        * root.projection.viewport.scaleX
                    height: root.projection.ruler.geometry.height
                    color: root.themeColor(root.projection.ruler.themeToken)
                    z: root.projection.ruler.layerZ
                }

                Text {
                    x: 8
                    y: 5
                    text: root.projection.ruler.label
                    color: root.themeColor("text_secondary")
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }

                Rectangle {
                    objectName: "timelinePlayheadHandle"
                    x: (
                        root.projection.playhead.handle.x
                        + root.projection.playhead.handle.width / 2
                    ) * root.projection.viewport.scaleX
                        - root.projection.playhead.handle.width / 2
                    y: root.projection.playhead.handle.y
                    width: Math.max(1, root.projection.playhead.handle.width)
                    height: root.projection.playhead.handle.height
                    radius: 2
                    color: root.themeColor(root.projection.playhead.themeToken)
                    z: root.projection.playhead.layerZ
                }
            }
        }

        Item {
            id: bodyViewport
            objectName: "timelineBodyViewport"
            y: root.projection.ruler.geometry.height
            width: parent.width
            height: Math.max(
                0,
                parent.height - root.projection.ruler.geometry.height
            )
            clip: true

            Item {
                id: sceneLayer
                objectName: "timelineLayer"
                x: root.projection.viewport.framingInsetX
                    - root.projection.viewport.scrollX
                y: -root.projection.viewport.scrollY
                width: Math.max(
                    root.projection.contentWidth,
                    root.projection.ruler.geometry.width
                ) * root.projection.viewport.scaleX
                height: Math.max(
                    0,
                    root.projection.contentHeight
                        - root.projection.ruler.geometry.height
                )

            Repeater {
                model: root.projection.tracks
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    x: modelData.geometry.x * root.projection.viewport.scaleX
                    y: modelData.geometry.y
                        - root.projection.ruler.geometry.height
                    width: modelData.geometry.width * root.projection.viewport.scaleX
                    height: modelData.geometry.height
                    color: root.themeColor(modelData.themeToken)
                    border.width: 1
                    border.color: root.themeColor("divider")
                    z: modelData.layerZ

                    Text {
                        x: 8
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.label
                        color: root.themeColor("text_secondary")
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                }
            }

            Repeater {
                model: root.projection.ticks
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    x: modelData.geometry.x * root.projection.viewport.scaleX
                    y: modelData.geometry.y
                        - root.projection.ruler.geometry.height
                    width: 1
                    height: modelData.geometry.height
                    color: root.themeColor(modelData.themeToken)
                    opacity: 0.55
                    z: modelData.layerZ
                }
            }

            Repeater {
                model: root.projection.cards
                delegate: Rectangle {
                    id: card
                    required property var modelData
                    required property int index
                    property real cardScale: root.projection.viewport.scaleX
                    property var pointerState: root.pointerFor(modelData.visualKey)
                    property bool pointerHighlighted: pointerState !== null
                        && pointerState.highlighted === true
                    property bool pointerPressed: pointerState !== null
                        && pointerState.pressed === true
                    property bool pointerDragging: pointerState !== null
                        && pointerState.dragging === true
                    property bool rejected: root.rejectionHas(modelData.visualKey)
                    property string pointerEdge: pointerState === null
                        ? ""
                        : (pointerState.edge || "")
                    x: modelData.geometry.x * cardScale
                    y: modelData.geometry.y
                        - root.projection.ruler.geometry.height
                    width: Math.max(1, modelData.geometry.width * cardScale)
                    height: Math.max(1, modelData.geometry.height)
                    radius: 2
                    clip: false
                    color: root.themeColor(modelData.themeToken)
                    border.width: card.rejected
                        || card.pointerHighlighted
                        || root.selectionHas(modelData.visualKey, "selected")
                        ? 2 : 1
                    border.color: card.rejected
                        ? root.themeColor("error")
                        : card.pointerHighlighted
                        ? root.themeColor("text_primary")
                        : root.selectionHas(modelData.visualKey, "primary")
                        ? root.themeColor("text_primary")
                        : root.selectionHas(modelData.visualKey, "selected")
                        ? root.themeColor("warning")
                        : root.themeColor("border")
                    opacity: 0.94
                    z: modelData.layerZ

                    Text {
                        x: 8
                        y: 5
                        width: Math.max(1, parent.width - 16)
                        text: modelData.label
                        color: root.themeColor("text_primary")
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }

                    Text {
                        x: 8
                        y: 21
                        text: modelData.linked ? "LINKED" : ""
                        color: root.themeColor("warning")
                        font.pixelSize: 9
                    }

                    Repeater {
                        model: modelData.resourceVisuals
                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            property real rowHeight: Math.max(
                                10,
                                (card.height - 4) / Math.max(1, card.modelData.resourceVisuals.length)
                            )
                            x: 4
                            y: card.height - 2 - rowHeight * (card.modelData.resourceVisuals.length - index)
                            width: Math.max(1, card.width - 8)
                            height: rowHeight
                            color: root.themeColor(modelData.themeToken)
                            opacity: modelData.placeholderStyle === "none" ? 0.72 : 0.5

                            Text {
                                anchors.fill: parent
                                anchors.leftMargin: 4
                                verticalAlignment: Text.AlignVCenter
                                text: modelData.role + "  " + modelData.token
                                color: root.themeColor("text_primary")
                                font.pixelSize: 9
                                elide: Text.ElideRight
                            }
                        }
                    }

                    Item {
                        id: pointerGrips
                        anchors.fill: parent
                        visible: card.pointerHighlighted
                            && (!card.pointerDragging || card.pointerEdge !== "")
                        z: 100

                        Rectangle {
                            property real gripWidth: card.pointerPressed ? 5 : 4
                            property real gripHeight: card.pointerPressed ? 33 : 30
                            visible: card.pointerEdge === ""
                                || card.pointerEdge === "trim_start"
                            x: -gripWidth / 2
                            y: (card.height - gripHeight) / 2
                            width: gripWidth
                            height: gripHeight
                            radius: 1
                            color: card.pointerEdge === "trim_start"
                                ? root.themeColor("accent_violet")
                                : root.themeColor("text_primary")
                        }

                        Rectangle {
                            property real gripWidth: card.pointerPressed ? 5 : 4
                            property real gripHeight: card.pointerPressed ? 33 : 30
                            visible: card.pointerEdge === ""
                                || card.pointerEdge === "trim_end"
                            x: card.width - gripWidth / 2
                            y: (card.height - gripHeight) / 2
                            width: gripWidth
                            height: gripHeight
                            radius: 1
                            color: card.pointerEdge === "trim_end"
                                ? root.themeColor("accent_violet")
                                : root.themeColor("text_primary")
                        }
                    }
                }
            }

            Repeater {
                model: root.projection.dragOverlay
                delegate: Rectangle {
                    required property var modelData
                    x: modelData.geometry.x * root.projection.viewport.scaleX
                    y: modelData.geometry.y
                        - root.projection.ruler.geometry.height
                    width: Math.max(1, modelData.geometry.width * root.projection.viewport.scaleX)
                    height: Math.max(1, modelData.geometry.height)
                    color: modelData.mode === "move"
                        ? root.themeColor("warning")
                        : root.themeColor("error")
                    opacity: 0.34
                    border.width: 2
                    border.color: modelData.mode === "move"
                        ? root.themeColor("playhead")
                        : root.themeColor("error")
                    z: modelData.layerZ
                }
            }

            Rectangle {
                objectName: "timelinePlayheadLine"
                x: root.projection.playhead.line.x * root.projection.viewport.scaleX
                y: root.projection.playhead.line.y
                    - root.projection.ruler.geometry.height
                width: Math.max(1, root.projection.playhead.line.width)
                height: root.projection.playhead.line.height
                color: root.themeColor(root.projection.playhead.themeToken)
                z: root.projection.playhead.layerZ
            }

            Rectangle {
                visible: root.rejectionVisual.visualKey !== undefined
                    && root.rejectionVisual.visualKey !== ""
                    && root.rejectionVisual.visualKey !== null
                x: {
                    for (var i = 0; i < root.projection.cards.length; i++) {
                        if (root.projection.cards[i].visualKey === root.rejectionVisual.visualKey)
                            return root.projection.cards[i].geometry.x * root.projection.viewport.scaleX
                    }
                    return 0
                }
                y: {
                    for (var j = 0; j < root.projection.cards.length; j++) {
                        if (root.projection.cards[j].visualKey === root.rejectionVisual.visualKey)
                            return root.projection.cards[j].geometry.y
                                - root.projection.ruler.geometry.height
                    }
                    return 0
                }
                width: {
                    for (var k = 0; k < root.projection.cards.length; k++) {
                        if (root.projection.cards[k].visualKey === root.rejectionVisual.visualKey)
                            return Math.max(1, root.projection.cards[k].geometry.width * root.projection.viewport.scaleX)
                    }
                    return 1
                }
                height: {
                    for (var m = 0; m < root.projection.cards.length; m++) {
                        if (root.projection.cards[m].visualKey === root.rejectionVisual.visualKey)
                            return Math.max(1, root.projection.cards[m].geometry.height)
                    }
                    return 1
                }
                color: "transparent"
                border.width: 2
                border.color: root.themeColor("error")
                z: 100

                Text {
                    anchors.fill: parent
                    anchors.margins: 4
                    text: root.rejectionVisual.code || ""
                    color: root.themeColor("error")
                    font.pixelSize: 9
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignBottom
                }
            }

            }
        }

        Item {
            id: snapGuide
            objectName: "timelineSnapGuide"
            visible: root.snapFeedback.active === true
            x: root.projection.viewport.framingInsetX
                - root.projection.viewport.scrollX
                + (root.snapFeedback.x || 0)
                    * root.projection.viewport.scaleX
            width: 1
            height: parent.height
            z: 900

            Rectangle {
                anchors.fill: parent
                color: root.themeColor("accent_violet")
            }

            Rectangle {
                x: Math.max(
                    5 - width,
                    Math.min(
                        5,
                        viewportBounds.width - snapGuide.x - width
                    )
                )
                y: root.projection.ruler.geometry.height + 5
                width: Math.min(150, Math.max(
                    72,
                    snapGuideLabel.implicitWidth + 10
                ))
                height: 18
                color: root.themeColor("elevated_surface")
                border.width: 1
                border.color: root.themeColor("accent_violet")

                Text {
                    id: snapGuideLabel
                    anchors.fill: parent
                    anchors.leftMargin: 5
                    anchors.rightMargin: 5
                    verticalAlignment: Text.AlignVCenter
                    text: (root.snapFeedback.label || "")
                        + " " + (root.snapFeedback.time || "")
                    color: root.themeColor("text_primary")
                    font.pixelSize: 10
                    elide: Text.ElideRight
                }
            }
        }
    }
}
