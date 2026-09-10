import QtQuick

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
    property var projection: ({
        contentWidth: 0,
        contentHeight: 0,
        gutterWidth: 128,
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
    property real timelineGutterWidth: projection.gutterWidth || 128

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
    property real renderedTimelineGutterWidth: timelineGutterWidth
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
    property string trackActionMenuKey: ""
    property bool trackActionCanMoveUp: false
    property bool trackActionCanMoveDown: false
    property real trackActionMenuY: 0

    signal trackHeaderActionRequested(string visualKey, string action)

    function openTrackActionMenu(visualKey, canMoveUp, canMoveDown, menuY) {
        trackActionMenuKey = visualKey
        trackActionCanMoveUp = canMoveUp
        trackActionCanMoveDown = canMoveDown
        trackActionMenuY = Math.max(
            4,
            Math.min(height - trackActionMenu.height - 4, menuY)
        )
    }

    function closeTrackActionMenu() {
        trackActionMenuKey = ""
    }

    function triggerTrackAction(action) {
        var visualKey = trackActionMenuKey
        closeTrackActionMenu()
        trackHeaderActionRequested(visualKey, action)
    }

    function themeColor(token) {
        return root.themeTokens[token] || root.themeTokens.text_secondary || "transparent"
    }

    function localizedProjectionLabel(value) {
        if (typeof value !== "string" || value.length === 0) {
            return value
        }
        if (value.charCodeAt(0) !== 31) {
            return value
        }

        var source = value.substring(1)
        if (source.length > 0 && source.charCodeAt(0) === 31) {
            return source
        }
        if (source === "Timeline") {
            return qsTr("Timeline")
        }
        if (source === "Checking media") {
            return qsTr("Checking media")
        }
        if (source === "Media status unavailable") {
            return qsTr("Media status unavailable")
        }

        var trackPrefix = "Video track "
        if (source.indexOf(trackPrefix) === 0) {
            return qsTr("Video track %1").arg(source.substring(trackPrefix.length))
        }
        trackPrefix = "Audio track "
        if (source.indexOf(trackPrefix) === 0) {
            return qsTr("Audio track %1").arg(source.substring(trackPrefix.length))
        }
        trackPrefix = "Subtitle track "
        if (source.indexOf(trackPrefix) === 0) {
            return qsTr("Subtitle track %1").arg(source.substring(trackPrefix.length))
        }

        var clipPrefix = "Video clip "
        if (source.indexOf(clipPrefix) === 0) {
            return qsTr("Video clip %1").arg(source.substring(clipPrefix.length))
        }
        clipPrefix = "Audio clip "
        if (source.indexOf(clipPrefix) === 0) {
            return qsTr("Audio clip %1").arg(source.substring(clipPrefix.length))
        }
        clipPrefix = "Text clip "
        if (source.indexOf(clipPrefix) === 0) {
            return qsTr("Text clip %1").arg(source.substring(clipPrefix.length))
        }
        return source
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
                values.push(
                    resources[j].visualKey
                    + ":"
                    + root.localizedProjectionLabel(resources[j].statusText)
                )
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
                ? qsTr("Timeline renderer degraded")
                : qsTr("Timeline renderer unavailable")
            color: root.themeColor("text_on_accent")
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
            id: rulerLayer
            objectName: "timelineRulerLayer"
            width: parent.width
            height: root.projection.ruler.geometry.height
            clip: true
            z: root.projection.ruler.layerZ + 1

            Rectangle {
                anchors.fill: parent
                color: root.themeColor(root.projection.ruler.themeToken)
            }

            Rectangle {
                id: rulerHeader
                objectName: "timelineRulerHeader"
                x: 0
                y: 0
                width: root.timelineGutterWidth
                height: parent.height
                color: root.themeColor("panel")
            }

            Text {
                id: rulerHeaderLabel
                objectName: "timelineRulerHeaderLabel"
                x: 8
                y: 5
                width: Math.max(1, root.timelineGutterWidth - 16)
                height: Math.max(1, parent.height - 10)
                text: root.localizedProjectionLabel(root.projection.ruler.label)
                color: root.themeColor("text_secondary")
                font.pixelSize: 12
                elide: Text.ElideRight
                verticalAlignment: Text.AlignVCenter
            }

            Item {
                id: rulerContent
                objectName: "timelineRulerContent"
                x: root.timelineGutterWidth
                    + root.projection.viewport.framingInsetX
                    - root.projection.viewport.scrollX
                y: 0
                width: Math.max(
                    0,
                    root.projection.ruler.geometry.width
                        - root.timelineGutterWidth
                )
                    * root.projection.viewport.scaleX
                height: root.projection.ruler.geometry.height
                clip: true

                Rectangle {
                    x: 0
                    y: 0
                    width: Math.max(
                        0,
                        root.projection.ruler.geometry.width
                            - root.timelineGutterWidth
                    )
                        * root.projection.viewport.scaleX
                    height: root.projection.ruler.geometry.height
                    color: root.themeColor(root.projection.ruler.themeToken)
                    z: root.projection.ruler.layerZ
                }

                Repeater {
                    objectName: "timelineRulerTicks"
                    model: root.projection.ticks
                    delegate: Item {
                        required property var modelData
                        required property int index
                        x: modelData.geometry.x
                            * root.projection.viewport.scaleX
                        y: 0
                        width: 1
                        height: parent.height

                        Rectangle {
                            anchors.bottom: parent.bottom
                            width: 1
                            height: modelData.isMajor === true ? 12 : 6
                            color: root.themeColor(modelData.themeToken)
                            opacity: modelData.isMajor === true ? 0.9 : 0.52
                        }

                        Text {
                            visible: modelData.isMajor === true
                                && modelData.label !== ""
                            x: -Math.max(28, implicitWidth / 2 + 4)
                            y: 1
                            width: Math.max(56, implicitWidth + 8)
                            height: Math.max(1, parent.height - 13)
                            text: root.localizedProjectionLabel(modelData.label)
                            color: root.themeColor("text_secondary")
                            font.pixelSize: 10
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignTop
                            elide: Text.ElideRight
                        }
                    }
                }

            }

            Rectangle {
                objectName: "timelinePlayheadHandle"
                x: {
                    var exactX = root.timelineGutterWidth
                        + root.projection.viewport.framingInsetX
                        - root.projection.viewport.scrollX
                        + (
                            root.projection.playhead.handle.x
                            + root.projection.playhead.handle.width / 2
                        ) * root.projection.viewport.scaleX
                        - width / 2
                    return Math.max(
                        0,
                        Math.min(parent.width - width, exactX)
                    )
                }
                y: root.projection.playhead.handle.y
                width: Math.max(1, root.projection.playhead.handle.width)
                height: root.projection.playhead.handle.height
                radius: 2
                color: root.themeColor(root.projection.playhead.themeToken)
                z: root.projection.playhead.layerZ + 3
            }

            Rectangle {
                objectName: "timelineRulerGutterDivider"
                x: root.timelineGutterWidth
                y: 0
                width: 1
                height: parent.height
                color: root.themeColor("divider")
                z: root.projection.ruler.layerZ + 2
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
                x: root.timelineGutterWidth
                    + root.projection.viewport.framingInsetX
                    - root.projection.viewport.scrollX
                y: -root.projection.viewport.scrollY
                width: Math.max(
                    1,
                    root.projection.ruler.geometry.width
                        - root.timelineGutterWidth
                ) * root.projection.viewport.scaleX
                height: Math.max(
                    0,
                    root.projection.contentHeight
                        - root.projection.ruler.geometry.height
                )
                z: 10

            Repeater {
                objectName: "timelineTrackLanes"
                model: root.projection.tracks
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    objectName: "timelineTrackLane-" + modelData.visualKey
                    x: modelData.geometry.x * root.projection.viewport.scaleX
                    y: modelData.geometry.y
                        - root.projection.ruler.geometry.height
                    width: Math.max(
                        1,
                        modelData.geometry.width
                            - root.timelineGutterWidth
                    ) * root.projection.viewport.scaleX
                    height: modelData.geometry.height
                    color: root.themeColor(modelData.themeToken)
                    border.width: 0
                    z: modelData.layerZ

                    Rectangle {
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: 1
                        color: root.themeColor("divider")
                    }
                }
            }

            Repeater {
                objectName: "timelineCards"
                model: root.projection.cards
                delegate: Rectangle {
                    id: card
                    required property var modelData
                    required property int index
                    objectName: "timelineCard-" + modelData.visualKey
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
                        text: root.localizedProjectionLabel(modelData.label)
                        color: root.themeColor("text_primary")
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }

                    Text {
                        x: 8
                        y: 21
                        text: modelData.linked ? qsTr("LINKED") : ""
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

            Item {
                id: trackHeaderViewport
                objectName: "timelineTrackHeaderViewport"
                x: 0
                y: 0
                width: root.timelineGutterWidth
                height: parent.height
                clip: true
                z: 80

                Item {
                    id: trackHeaderScene
                    objectName: "timelineTrackHeaderScene"
                    x: 0
                    y: -root.projection.viewport.scrollY
                    width: parent.width
                    height: Math.max(
                        0,
                        root.projection.contentHeight
                            - root.projection.ruler.geometry.height
                    )

                    Repeater {
                        objectName: "timelineTrackHeaders"
                        model: root.projection.tracks
                        delegate: Rectangle {
                            id: trackHeader
                            required property var modelData
                            required property int index
                            objectName: "timelineTrackHeader-"
                                + modelData.visualKey
                            x: 0
                            y: modelData.geometry.y
                                - root.projection.ruler.geometry.height
                            width: root.timelineGutterWidth
                            height: modelData.geometry.height
                            color: root.themeColor(modelData.themeToken)
                            border.width: 1
                            border.color: root.themeColor("divider")

                            Text {
                                objectName: "timelineTrackHeaderLabel-"
                                    + modelData.visualKey
                                x: 8
                                y: 7
                                width: Math.max(
                                    1,
                                    parent.width - 44
                                )
                                height: 22
                                text: root.localizedProjectionLabel(
                                    modelData.label
                                )
                                color: root.themeColor("text_primary")
                                font.pixelSize: 11
                                elide: Text.ElideRight
                                verticalAlignment: Text.AlignVCenter
                            }

                            Text {
                                objectName: "timelineTrackHeaderKind-"
                                    + modelData.visualKey
                                x: 8
                                y: parent.height - 24
                                width: Math.max(
                                    1,
                                    parent.width - 44
                                )
                                height: 18
                                text: String(modelData.trackKind || "")
                                    .toUpperCase()
                                    + " "
                                    + String(modelData.trackIndex + 1)
                                color: root.themeColor("text_secondary")
                                font.pixelSize: 9
                                elide: Text.ElideRight
                                verticalAlignment: Text.AlignVCenter
                            }

                            Item {
                                id: trackActionsButton
                                objectName: "timelineTrackActions-"
                                    + trackHeader.modelData.visualKey
                                x: parent.width - width - 4
                                y: 4
                                width: 28
                                height: 28
                                Accessible.name: qsTr("Track actions")
                                Accessible.role: Accessible.Button

                                Rectangle {
                                    anchors.fill: parent
                                    radius: 2
                                    color: trackActionsMouse.pressed
                                        ? root.themeColor("pressed_overlay")
                                        : trackActionsMouse.containsMouse
                                        ? root.themeColor("hover_overlay")
                                        : "transparent"
                                }

                                Text {
                                    anchors.fill: parent
                                    text: "\u22ee"
                                    color: root.themeColor("text_primary")
                                    font.pixelSize: 18
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }

                                MouseArea {
                                    id: trackActionsMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        var point = trackHeader.mapToItem(
                                            root,
                                            0,
                                            trackHeader.height
                                        )
                                        root.openTrackActionMenu(
                                            trackHeader.modelData.visualKey,
                                            trackHeader.modelData.canMoveUp,
                                            trackHeader.modelData.canMoveDown,
                                            point.y
                                        )
                                    }
                                }

                                Rectangle {
                                    visible: trackActionsMouse.containsMouse
                                        && root.trackActionMenuKey === ""
                                    anchors.right: parent.right
                                    anchors.top: parent.bottom
                                    width: Math.max(
                                        88,
                                        trackActionsTooltip.implicitWidth + 12
                                    )
                                    height: 22
                                    radius: 2
                                    color: root.themeColor("elevated_surface")
                                    border.width: 1
                                    border.color: root.themeColor("border")
                                    z: 300

                                    Text {
                                        id: trackActionsTooltip
                                        anchors.centerIn: parent
                                        text: qsTr("Track actions")
                                        color: root.themeColor("text_primary")
                                        font.pixelSize: 10
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Rectangle {
                objectName: "timelineBodyGutterDivider"
                x: root.timelineGutterWidth
                y: 0
                width: 1
                height: parent.height
                color: root.themeColor("divider")
                z: 81
            }
        }

        Item {
            id: snapGuide
            objectName: "timelineSnapGuide"
            visible: root.snapFeedback.active === true
            x: root.timelineGutterWidth
                + root.projection.viewport.framingInsetX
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

    MouseArea {
        anchors.fill: parent
        visible: root.trackActionMenuKey !== ""
        z: 1090
        onClicked: root.closeTrackActionMenu()
    }

    Rectangle {
        id: trackActionMenu
        objectName: "timelineTrackActionsMenu"
        visible: root.trackActionMenuKey !== ""
        x: 4
        y: root.trackActionMenuY
        width: 168
        height: 176
        color: root.themeColor("elevated_surface")
        border.width: 1
        border.color: root.themeColor("border")
        radius: 2
        z: 1100

        Item {
            anchors.fill: parent
            anchors.margins: 1

            Repeater {
                objectName: "timelineTrackActionRows"
                model: [
                    {
                        label: qsTr("Rename Track..."),
                        action: "rename",
                        enabled: true
                    },
                    {
                        label: qsTr("Move Track Up"),
                        action: "move_up",
                        enabled: root.trackActionCanMoveUp
                    },
                    {
                        label: qsTr("Move Track Down"),
                        action: "move_down",
                        enabled: root.trackActionCanMoveDown
                    },
                    {
                        label: qsTr("Add Video Track"),
                        action: "add_video_track",
                        enabled: true
                    },
                    {
                        label: qsTr("Add Audio Track"),
                        action: "add_audio_track",
                        enabled: true
                    },
                    {
                        label: qsTr("Delete Track"),
                        action: "delete_track",
                        enabled: true
                    }
                ]

                delegate: Rectangle {
                    id: actionRow
                    required property var modelData
                    required property int index
                    objectName: "timelineTrackAction-"
                        + actionRow.modelData.action
                    width: trackActionMenu.width - 2
                    height: 29
                    y: index * height
                    color: actionMouse.containsMouse
                        && actionRow.modelData.enabled
                        ? root.themeColor("hover_overlay")
                        : "transparent"

                    Text {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        text: actionRow.modelData.label
                        color: actionRow.modelData.enabled
                            ? root.themeColor("text_primary")
                            : root.themeColor("text_secondary")
                        opacity: actionRow.modelData.enabled ? 1 : 0.5
                        font.pixelSize: 11
                        elide: Text.ElideRight
                        verticalAlignment: Text.AlignVCenter
                    }

                    MouseArea {
                        id: actionMouse
                        anchors.fill: parent
                        enabled: actionRow.modelData.enabled
                        hoverEnabled: true
                        cursorShape: enabled
                            ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: root.triggerTrackAction(
                            actionRow.modelData.action
                        )
                    }
                }
            }
        }
    }
}
