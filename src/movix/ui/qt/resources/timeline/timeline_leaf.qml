import QtQuick 2.15

Item {
    id: root
    objectName: "timelineQuickLeaf"
    implicitWidth: 640
    implicitHeight: 360

    property string rendererState: "loading"
    property string rendererCapability: "unknown"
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
    property real renderedViewportScale: projection.viewport.scaleX
    property real renderedViewportScrollX: projection.viewport.scrollX
    property real renderedViewportScrollY: projection.viewport.scrollY
    property real renderedViewportDpr: projection.viewport.dpr
    property real renderedVisibleSceneX: projection.viewport.visibleScene.x
    property real renderedPlayheadX: projection.playhead.line.x
    property string renderedPointerSummary: pointerSummary()

    function themeColor(token) {
        switch (token) {
        case "timeline_ruler": return "#1b2530"
        case "surface": return "#18232c"
        case "elevated_surface": return "#202d38"
        case "timeline_grid": return "#50606d"
        case "video_clip": return "#3f759e"
        case "audio_clip": return "#4f8a72"
        case "accent": return "#8c6fb4"
        case "playhead": return "#f4c95d"
        default: return "#2b3844"
        }
    }

    function resourceColor(token) {
        switch (token) {
        case "pending": return "#8f9baa"
        case "match": return "#64b587"
        case "unverified": return "#d9ae62"
        case "changed": return "#d98963"
        case "missing": return "#9a7bb7"
        case "offline": return "#b06c76"
        case "unsupported": return "#b06c76"
        case "observation_failed": return "#d06b70"
        case "unbound": return "#b083c2"
        case "binding_mismatch": return "#c879a6"
        default: return "#8f9baa"
        }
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

    Rectangle {
        anchors.fill: parent
        color: "#121820"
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
        color: root.rendererState === "degraded" ? "#66552b" : "#642f3a"
        z: 1000

        Text {
            anchors.fill: parent
            anchors.leftMargin: 8
            verticalAlignment: Text.AlignVCenter
            text: root.rendererState === "degraded"
                ? "Timeline renderer degraded"
                : "Timeline renderer unavailable"
            color: "#f4f6f8"
            font.pixelSize: 11
            elide: Text.ElideRight
        }
    }

    Item {
        id: viewportBounds
        objectName: "timelineViewportVisual"
        width: root.projection.viewport.width
        height: root.projection.viewport.height
        clip: true

        Item {
            id: sceneLayer
            objectName: "timelineSceneLayer"
            x: -root.projection.viewport.scrollX
            y: -root.projection.viewport.scrollY
            width: root.projection.contentWidth * root.projection.viewport.scaleX
            height: root.projection.contentHeight

            Rectangle {
                x: root.projection.ruler.geometry.x * root.projection.viewport.scaleX
                y: root.projection.ruler.geometry.y
                width: root.projection.ruler.geometry.width * root.projection.viewport.scaleX
                height: root.projection.ruler.geometry.height
                color: root.themeColor(root.projection.ruler.themeToken)
                z: root.projection.ruler.layerZ
            }

            Text {
                x: 8
                y: 5
                text: root.projection.ruler.label
                color: "#cbd5e1"
                font.pixelSize: 12
                elide: Text.ElideRight
            }

            Repeater {
                model: root.projection.tracks
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    x: modelData.geometry.x * root.projection.viewport.scaleX
                    y: modelData.geometry.y
                    width: modelData.geometry.width * root.projection.viewport.scaleX
                    height: modelData.geometry.height
                    color: root.themeColor(modelData.themeToken)
                    border.width: 1
                    border.color: "#293641"
                    z: modelData.layerZ

                    Text {
                        x: 8
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.label
                        color: "#b7c2cc"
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
                    property string pointerEdge: pointerState === null
                        ? ""
                        : (pointerState.edge || "")
                    x: modelData.geometry.x * cardScale
                    y: modelData.geometry.y
                    width: Math.max(1, modelData.geometry.width * cardScale)
                    height: Math.max(1, modelData.geometry.height)
                    radius: 2
                    clip: false
                    color: root.themeColor(modelData.themeToken)
                    border.width: card.pointerHighlighted
                        || root.selectionHas(modelData.visualKey, "selected")
                        ? 2 : 1
                    border.color: card.pointerHighlighted
                        ? "#f5f7fa"
                        : root.selectionHas(modelData.visualKey, "primary")
                        ? "#f5f7fa"
                        : root.selectionHas(modelData.visualKey, "selected")
                        ? "#d9ae62"
                        : "#0a0e12"
                    opacity: 0.94
                    z: modelData.layerZ

                    Text {
                        x: 8
                        y: 5
                        width: Math.max(1, parent.width - 16)
                        text: modelData.label
                        color: "#f4f6f8"
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }

                    Text {
                        x: 8
                        y: 21
                        text: modelData.linked ? "LINKED" : ""
                        color: "#d9ae62"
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
                            color: root.resourceColor(modelData.token)
                            opacity: modelData.placeholderStyle === "none" ? 0.72 : 0.5

                            Text {
                                anchors.fill: parent
                                anchors.leftMargin: 4
                                verticalAlignment: Text.AlignVCenter
                                text: modelData.role + "  " + modelData.token
                                color: "#10161c"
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
                                ? "#b98cf0" : "#f4f6f8"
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
                                ? "#b98cf0" : "#f4f6f8"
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
                    width: Math.max(1, modelData.geometry.width * root.projection.viewport.scaleX)
                    height: Math.max(1, modelData.geometry.height)
                    color: modelData.mode === "move" ? "#d9ae62" : "#d98963"
                    opacity: 0.34
                    border.width: 2
                    border.color: modelData.mode === "move" ? "#f4c95d" : "#ed8b8b"
                    z: modelData.layerZ
                }
            }

            Rectangle {
                x: root.projection.playhead.line.x * root.projection.viewport.scaleX
                y: root.projection.playhead.line.y
                width: Math.max(1, root.projection.playhead.line.width * root.projection.viewport.scaleX)
                height: root.projection.playhead.line.height
                color: root.themeColor(root.projection.playhead.themeToken)
                z: root.projection.playhead.layerZ
            }

            Rectangle {
                x: root.projection.playhead.handle.x * root.projection.viewport.scaleX
                y: root.projection.playhead.handle.y
                width: Math.max(1, root.projection.playhead.handle.width * root.projection.viewport.scaleX)
                height: root.projection.playhead.handle.height
                radius: 2
                color: root.themeColor(root.projection.playhead.themeToken)
                z: root.projection.playhead.layerZ
            }
        }
    }
}
