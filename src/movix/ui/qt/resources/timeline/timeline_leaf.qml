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
    property var moveNewTrackVisual: ({})
    property bool snapEnabled: false
    property bool snapInverted: false
    property bool magneticEnabled: false
    property var snapFeedback: ({})
    property string markerSelectionId: ""
    property var markerDrag: ({})
    property var projection: ({
        contentWidth: 0,
        contentHeight: 0,
        gutterWidth: 128,
        ruler: { geometry: { x: 0, y: 0, width: 0, height: 0 }, label: "", themeToken: "timeline_ruler", layerZ: 0 },
        tracks: [],
        ticks: [],
        playhead: {
            line: { x: 0, y: 0, width: 0, height: 0 },
            handle: { x: 0, y: 0, width: 0, height: 0 },
            label: "",
            themeToken: "playhead",
            layerZ: 0
        },
        markers: [],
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
    // Cards are a stable private list model; per-card visuals, geometry,
    // filmstrip sample models, resource state and selection are separate
    // keyed maps whose unchanged values keep their identity. Card insert or
    // removal is a row change, and each card's samples live in their own
    // incremental model, so a delivery, selection or geometry change never
    // resets or recreates an unaffected card/sample delegate.
    property var cardsModel: null
    property var cardVisuals: ({})
    property var cardGeometry: ({})
    property var cardFilmstrip: ({})
    property var cardWaveform: ({})
    property var cardResources: ({})
    property var selectionVisual: []
    // Per-key delegate creation serials; used to prove that unrelated
    // publishes never recreate existing card or sample delegates.
    property var cardDelegateSerials: ({})
    property var filmstripDelegateSerials: ({})
    property var sampleDelegateSerials: ({})
    property var renderedCardDelegateSerials: cardDelegateSerials
    property var renderedFilmstripDelegateSerials: filmstripDelegateSerials
    property var renderedSampleDelegateSerials: sampleDelegateSerials
    property real timelineGutterWidth: projection.gutterWidth || 128

    property var pointerVisual: []
    property var bladeVisual: ({})
    property var placementVisual: ({})
    property int renderedCardCount: cardsModel ? cardsModel.cardCount : 0
    property int renderedTrackCount: projection.tracks.length
    property int renderedTickCount: projection.ticks.length
    property string renderedSelectionKeys: selectionKeySummary()
    property string renderedDragSummary: dragSummary()
    property string renderedResourceTokenSummary: resourceTokenSummary()
    property string renderedResourceStatusSummary: resourceStatusSummary()
    property string renderedFilmstripSummary: filmstripSummary()
    property int renderedFilmstripSampleCount: filmstripSampleCount()
    property string renderedWaveformModeSummary: waveformModeSummary()
    property int renderedWaveformSampleCount: waveformSampleCount()
    property real renderedViewportScale: projection.viewport.scaleX
    property real renderedViewportScrollX: projection.viewport.scrollX
    property real renderedViewportScrollY: projection.viewport.scrollY
    property real renderedViewportDpr: projection.viewport.dpr
    property real renderedViewportFramingInsetX: projection.viewport.framingInsetX
    property real renderedTimelineGutterWidth: timelineGutterWidth
    property real renderedVisibleSceneX: projection.viewport.visibleScene.x
    property real renderedPlayheadX: projection.playhead.line.x
    property string renderedPointerSummary: pointerSummary()
    property string renderedMarkerSummary: markerSummary()
    property int renderedMarkerCount: projection.markers.length
    property string renderedMarkerSelectionId: markerSelectionId
    property bool renderedMarkerDragActive: markerDrag.active === true
    property string renderedSnapFeedback: snapFeedback.active === true
        ? snapFeedback.kind + ":" + snapFeedback.time
        : ""
    property string renderedSnapEdge: snapFeedback.active === true
        ? (snapFeedback.edge || "")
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
    // Rows are snapshotted when the menu opens. Re-evaluating them while a
    // menu action runs would let Qt destroy the clicked delegate during that
    // delegate's own signal handler (for example while the modal Rename
    // prompt spins an event loop), which Qt rejects.
    property var trackActionRows: []
    property real trackActionMenuHeight: 176
    property string markerActionMenuKey: ""
    property real markerActionMenuX: 4
    property real markerActionMenuY: 0
    property string activeMarkerId: ""
    property real activeMarkerTime: 0

    signal trackHeaderActionRequested(string visualKey, string action)
    signal markerActionRequested(string markerId, string action, real time)

    function snapEdgeLabel(edge) {
        if (edge === "trim_start") return qsTr("Trim start")
        if (edge === "trim_end") return qsTr("Trim end")
        if (edge === "move_start") return qsTr("Move start")
        if (edge === "move_end") return qsTr("Move end")
        if (edge === "marker") return qsTr("Marker")
        return ""
    }

    function dragOverlayColor(mode) {
        if (mode === "move") return root.themeColor("warning")
        if (mode === "slip" || mode === "slide")
            return root.themeColor("accent_violet")
        return root.themeColor("error")
    }

    function currentTrackActions(track) {
        if (!track) return []
        var rows = [
            { label: qsTr("Rename Track..."), action: "rename", enabled: true },
            { label: qsTr("Move Track Up"), action: "move_up", enabled: track.canMoveUp },
            { label: qsTr("Move Track Down"), action: "move_down", enabled: track.canMoveDown },
            { label: qsTr("Add Video Track"), action: "add_video_track", enabled: true },
            { label: qsTr("Add Audio Track"), action: "add_audio_track", enabled: true },
            { label: qsTr("Delete Track"), action: "delete_track", enabled: true }
        ]
        if (track.trackKind === "video") {
            if (track.isMainTrack === true) {
                rows.push({
                    label: qsTr("Clear Main Track"),
                    action: "clear_main_track",
                    enabled: true
                })
            } else {
                rows.push({
                    label: qsTr("Set as Main Track"),
                    action: "set_main_track",
                    enabled: true
                })
            }
        }
        if (track.trackKind === "audio") {
            rows.push({
                label: track.muted
                    ? qsTr("Unmute Track")
                    : qsTr("Mute Track"),
                action: "toggle_mute",
                enabled: true
            })
            rows.push({
                label: track.soloed
                    ? qsTr("Unsolo Track")
                    : qsTr("Solo Track"),
                action: "toggle_solo",
                enabled: true
            })
        }
        if (track.companionAudioTracks) {
            for (var i = 0; i < track.companionAudioTracks.length; i++) {
                var cat = track.companionAudioTracks[i]
                rows.push({
                    label: cat.muted
                        ? (qsTr("Unmute audio track") + " (" + cat.name + ")")
                        : (qsTr("Mute audio track") + " (" + cat.name + ")"),
                    action: "toggle_audio_mute:" + cat.visualKey,
                    enabled: true
                })
                rows.push({
                    label: cat.soloed
                        ? (qsTr("Unsolo audio track") + " (" + cat.name + ")")
                        : (qsTr("Solo audio track") + " (" + cat.name + ")"),
                    action: "toggle_audio_solo:" + cat.visualKey,
                    enabled: true
                })
                if (cat.soloFiltered === true) {
                    rows.push({
                        label: qsTr("Filtered by another track solo")
                            + " (" + cat.name + ")",
                        action: "companion_filtered:" + cat.visualKey,
                        enabled: false
                    })
                }
                rows.push({
                    label: cat.locked
                        ? (qsTr("Unlock audio track") + " (" + cat.name + ")")
                        : (qsTr("Lock audio track") + " (" + cat.name + ")"),
                    action: "toggle_audio_lock:" + cat.visualKey,
                    enabled: true
                })
                rows.push({
                    label: cat.syncLocked
                        ? (qsTr("Disable audio track sync lock") + " (" + cat.name + ")")
                        : (qsTr("Enable audio track sync lock") + " (" + cat.name + ")"),
                    action: "toggle_audio_sync_lock:" + cat.visualKey,
                    enabled: true
                })
            }
        }
        return rows
    }

    function openTrackActionMenu(model, menuY) {
        trackActionMenuKey = model.visualKey
        trackActionCanMoveUp = model.canMoveUp
        trackActionCanMoveDown = model.canMoveDown
        trackActionRows = currentTrackActions(model)
        trackActionMenuHeight = Math.min(
            height - 8,
            trackActionRows.length * 29 + 2
        )
        trackActionMenuY = Math.max(
            4,
            Math.min(height - trackActionMenuHeight - 4, menuY)
        )
    }

    function closeTrackActionMenu() {
        trackActionMenuKey = ""
    }

    function clampMenuScroll(offset, contentHeight, height) {
        var maximum = Math.max(0, contentHeight - height)
        return Math.max(0, Math.min(maximum, offset))
    }

    function scrollMenuBy(flickable, angleDelta, pixelDelta) {
        var step = pixelDelta
        if (step === 0)
            step = angleDelta / 2
        flickable.contentY = clampMenuScroll(
            flickable.contentY - step,
            flickable.contentHeight,
            flickable.height
        )
    }

    function triggerTrackAction(action) {
        var visualKey = trackActionMenuKey
        closeTrackActionMenu()
        trackHeaderActionRequested(visualKey, action)
    }

    function requestTrackHeaderAction(visualKey, action) {
        trackHeaderActionRequested(visualKey, action)
    }

    function markerColorRows() {
        return [
            { label: qsTr("Default"), action: "color_default" },
            { label: qsTr("Red"), action: "color_red" },
            { label: qsTr("Amber"), action: "color_amber" },
            { label: qsTr("Green"), action: "color_green" },
            { label: qsTr("Blue"), action: "color_blue" },
            { label: qsTr("Violet"), action: "color_violet" },
            { label: qsTr("Magenta"), action: "color_magenta" }
        ]
    }

    function currentMarkerActions() {
        var rows = []
        if (root.activeMarkerId !== "") {
            rows.push({ label: qsTr("Rename Marker..."), action: "rename", enabled: true })
            var colors = markerColorRows()
            for (var i = 0; i < colors.length; i++) {
                rows.push({
                    label: qsTr("Color: ") + colors[i].label,
                    action: colors[i].action,
                    enabled: true
                })
            }
            rows.push({ label: qsTr("Delete Marker"), action: "delete", enabled: true })
        } else {
            rows.push({ label: qsTr("Add Marker Here"), action: "add_here", enabled: true })
        }
        return rows
    }

    function openMarkerActionMenu(markerId, markerTime, menuX, menuY) {
        root.activeMarkerId = markerId
        root.activeMarkerTime = markerTime
        root.markerActionMenuKey = markerId === "" ? "__ruler__" : markerId
        markerActionMenuX = Math.max(4, Math.min(width - 180, menuX))
        markerActionMenuY = Math.max(4, Math.min(height - 220, menuY))
    }

    function closeMarkerActionMenu() {
        root.markerActionMenuKey = ""
        root.activeMarkerId = ""
        root.activeMarkerTime = 0
    }

    function triggerMarkerAction(action) {
        var markerId = root.activeMarkerId
        var markerTime = root.activeMarkerTime
        closeMarkerActionMenu()
        markerActionRequested(markerId, action, markerTime)
    }

    property string activeTooltipText: ""
    property real activeTooltipX: 0
    property real activeTooltipY: 0

    function showTooltip(item, text) {
        if (!text) {
            activeTooltipText = ""
            return
        }
        var p = item.mapToItem(root, 0, item.height)
        activeTooltipText = text
        activeTooltipX = Math.max(4, p.x)
        activeTooltipY = Math.max(4, Math.min(height - 26, p.y + 2))
    }

    function hideTooltip() {
        activeTooltipText = ""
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
        for (var i = 0; i < root.selectionVisual.length; i++) {
            var selected = root.selectionVisual[i]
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
        for (var i = 0; i < root.selectionVisual.length; i++) {
            var selected = root.selectionVisual[i]
            values.push(selected.visualKey + ":" + selected.tokens.join("+"))
        }
        return values.join("|")
    }

    function markerSummary() {
        var values = []
        for (var i = 0; i < projection.markers.length; i++) {
            var marker = projection.markers[i]
            values.push(
                marker.markerId
                    + ":" + marker.label
                    + ":" + marker.time
                    + ":" + marker.colorToken
            )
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
        var keys = root.cardKeys()
        for (var i = 0; i < keys.length; i++) {
            var resources = root.cardResources[keys[i]] || []
            for (var j = 0; j < resources.length; j++) {
                values.push(resources[j].visualKey + ":" + resources[j].role + ":" + resources[j].token)
            }
        }
        return values.join("|")
    }

    function resourceStatusSummary() {
        var values = []
        var keys = root.cardKeys()
        for (var i = 0; i < keys.length; i++) {
            var resources = root.cardResources[keys[i]] || []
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

    function filmstripSummary() {
        var values = []
        var keys = root.cardKeys()
        for (var i = 0; i < keys.length; i++) {
            var cardKey = keys[i]
            var samples = root.cardFilmstrip[cardKey]
            if (!samples) continue
            var count = samples.sampleCount
            var serial = samples.contentSerial
            for (var j = 0; j < count; j++) {
                values.push(cardKey + ":" + samples.rowSummary(j))
            }
        }
        return values.join("|")
    }

    function filmstripSampleCount() {
        var total = 0
        var keys = root.cardKeys()
        for (var i = 0; i < keys.length; i++) {
            var samples = root.cardFilmstrip[keys[i]]
            if (samples) total += samples.sampleCount
        }
        return total
    }

    // Private projection diagnostic: the mode shows whether the card draws the
    // linked single-sided peak or the independent Audio Clip two-sided
    // envelope, and how many of its visible cells are honestly ready.
    function waveformModeSummary() {
        var values = []
        var keys = root.cardKeys()
        for (var i = 0; i < keys.length; i++) {
            var cardKey = keys[i]
            var samples = root.cardWaveform[cardKey]
            if (!samples) continue
            if (samples.sampleCount <= 0) continue
            var visual = root.cardVisuals[cardKey] || ({})
            var twoSided = visual.primaryRole === "audio"
                && visual.linked !== true
            var ready = 0
            var pending = 0
            var failed = 0
            for (var j = 0; j < samples.sampleCount; j++) {
                var summary = samples.rowSummary(j)
                if (summary.indexOf("ready") === 0) ready += 1
                else if (summary.indexOf("failed") === 0) failed += 1
                else pending += 1
            }
            values.push(
                cardKey + ":" + (twoSided ? "double" : "single")
                + ":" + ready + ":" + pending + ":" + failed
            )
        }
        return values.join("|")
    }

    function waveformSampleCount() {
        var total = 0
        var keys = root.cardKeys()
        for (var i = 0; i < keys.length; i++) {
            var samples = root.cardWaveform[keys[i]]
            if (samples) total += samples.sampleCount
        }
        return total
    }

    function cardKeys() {
        if (!root.cardsModel) return []
        var total = root.cardsModel.cardCount
        return root.cardsModel.keys()
    }

    function _bumpDelegateSerial(serials, key) {
        var next = {}
        for (var existing in serials) {
            next[existing] = serials[existing]
        }
        next[key] = (serials[key] || 0) + 1
        return next
    }

    function noteCardDelegate(key) {
        root.cardDelegateSerials = root._bumpDelegateSerial(
            root.cardDelegateSerials, key
        )
    }

    function noteFilmstripDelegate(cardKey, sampleKey) {
        root.filmstripDelegateSerials = root._bumpDelegateSerial(
            root.filmstripDelegateSerials, cardKey
        )
        root.sampleDelegateSerials = root._bumpDelegateSerial(
            root.sampleDelegateSerials, sampleKey
        )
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

                Repeater {
                    objectName: "timelineMarkers"
                    model: root.projection.markers
                    delegate: Item {
                        id: markerPin
                        required property var modelData
                        required property int index
                        objectName: "timelineMarker-" + modelData.markerId
                        property bool markerSelected:
                            root.markerSelectionId === modelData.markerId
                        property bool markerDragging:
                            root.markerDrag.active === true
                            && root.markerDrag.markerId === modelData.markerId
                        property real contentX: markerDragging
                            ? root.markerDrag.x
                            : modelData.x
                        x: contentX * root.projection.viewport.scaleX - width / 2
                        y: 0
                        width: 12
                        height: parent.height
                        z: modelData.layerZ

                        Rectangle {
                            objectName: "timelineMarkerLine-" + modelData.markerId
                            x: parent.width / 2 - width / 2
                            y: 0
                            width: markerSelected || markerDragging ? 2 : 1
                            height: parent.height
                            color: root.themeColor(modelData.colorToken)
                        }

                        Rectangle {
                            objectName: "timelineMarkerFlag-" + modelData.markerId
                            x: parent.width / 2 - width / 2
                            y: 0
                            width: markerSelected || markerDragging ? 14 : 12
                            height: 12
                            radius: 2
                            color: root.themeColor(modelData.colorToken)
                            border.width: markerSelected ? 2 : 0
                            border.color: root.themeColor("text_primary")
                        }

                        Text {
                            objectName: "timelineMarkerLabel-" + modelData.markerId
                            x: parent.width / 2 + 3
                            y: 1
                            width: Math.max(1, 96)
                            height: 14
                            text: root.localizedProjectionLabel(modelData.label)
                            color: root.themeColor("text_primary")
                            font.pixelSize: 9
                            elide: Text.ElideRight
                            verticalAlignment: Text.AlignTop
                        }

                        MouseArea {
                            anchors.fill: parent
                            acceptedButtons: Qt.RightButton
                            onClicked: {
                                var point = markerPin.mapToItem(root, 0, 0)
                                root.openMarkerActionMenu(
                                    modelData.markerId,
                                    modelData.x,
                                    point.x - 80,
                                    root.projection.ruler.geometry.height
                                )
                            }
                        }
                    }
                }

                MouseArea {
                    objectName: "timelineRulerMarkerMenuArea"
                    anchors.fill: parent
                    acceptedButtons: Qt.RightButton
                    onClicked: function(mouse) {
                        var contentX = mouse.x
                            / root.projection.viewport.scaleX
                        root.openMarkerActionMenu(
                            "",
                            contentX,
                            root.timelineGutterWidth + mouse.x - 80,
                            root.projection.ruler.geometry.height
                        )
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
                objectName: "timelinePlayheadRulerStem"
                x: {
                    var exactX = root.timelineGutterWidth
                        + root.projection.viewport.framingInsetX
                        - root.projection.viewport.scrollX
                        + root.projection.playhead.line.x * root.projection.viewport.scaleX
                    return exactX
                }
                y: root.projection.playhead.handle.height
                width: Math.max(1, root.projection.playhead.line.width)
                height: Math.max(
                    0,
                    root.projection.ruler.geometry.height - root.projection.playhead.handle.height
                )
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
                model: root.cardsModel
                delegate: Rectangle {
                    id: card
                    required property string cardKey
                    required property int index
                    readonly property var visual: root.cardVisuals[cardKey] || ({})
                    readonly property var geometry: root.cardGeometry[cardKey] || ({
                        x: 0, y: 0, width: 0, height: 0
                    })
                    readonly property var filmstripSamples:
                        root.cardFilmstrip[cardKey] || null
                    readonly property var waveformSamples:
                        root.cardWaveform[cardKey] || null
                    readonly property var resourceSamples:
                        root.cardResources[cardKey] || []
                    objectName: "timelineCard-" + cardKey
                    property real cardScale: root.projection.viewport.scaleX
                    property var pointerState: root.pointerFor(cardKey)
                    property bool pointerHighlighted: pointerState !== null
                        && pointerState.highlighted === true
                    property bool pointerPressed: pointerState !== null
                        && pointerState.pressed === true
                    property bool pointerDragging: pointerState !== null
                        && pointerState.dragging === true
                    property bool rejected: root.rejectionHas(cardKey)
                    property bool selected: root.selectionHas(cardKey, "selected")
                    property bool primarySelected: root.selectionHas(cardKey, "primary")
                    property bool filmstripReady: filmstripSamples !== null
                        && filmstripSamples.hasReady === true
                    property string pointerEdge: pointerState === null
                        ? ""
                        : (pointerState.edge || "")
                    x: geometry.x * cardScale
                    y: geometry.y
                        - root.projection.ruler.geometry.height
                    width: Math.max(1, geometry.width * cardScale)
                    height: Math.max(1, geometry.height)
                    radius: 2
                    clip: false
                    color: "transparent"
                    // The visible border lives in an overlay above the filmstrip
                    // so selection/hover/rejection stay readable over real
                    // frames without tinting the picture.
                    border.width: 0
                    z: visual.layerZ
                    Component.onCompleted: root.noteCardDelegate(cardKey)

                    // The card-kind colour is only the honest place holder
                    // behind real pixels; it is a separate layer so it can
                    // stay translucent without lowering real frame opacity.
                    Rectangle {
                        id: cardBackground
                        anchors.fill: parent
                        color: root.themeColor(card.visual.themeToken)
                        opacity: 0.94
                        radius: 2
                    }

                    Item {
                        id: filmstripLayer
                        anchors.fill: parent
                        clip: true
                        visible: card.filmstripSamples !== null
                            && card.filmstripSamples.count() > 0

                        Repeater {
                            objectName: "timelineFilmstripSamples"
                            model: card.filmstripSamples
                            delegate: Item {
                                required property string sampleKey
                                required property string sampleToken
                                required property string sampleState
                                required property real sampleX
                                required property real sampleWidth
                                required property url sampleSource
                                required property int index
                                x: sampleX * card.cardScale
                                width: Math.max(1, sampleWidth * card.cardScale)
                                height: parent.height
                                Component.onCompleted:
                                    root.noteFilmstripDelegate(
                                        card.cardKey, sampleKey
                                    )

                                Image {
                                    objectName: "timelineFilmstripImage"
                                    anchors.fill: parent
                                    visible: sampleState === "ready"
                                    source: sampleState === "ready"
                                        ? sampleSource
                                        : ""
                                    fillMode: Image.PreserveAspectCrop
                                    cache: false
                                    asynchronous: false
                                    smooth: true
                                }

                                Rectangle {
                                    objectName: "timelineFilmstripPlaceholder"
                                    anchors.fill: parent
                                    visible: sampleState !== "ready"
                                    color: "transparent"
                                    opacity: sampleState === "failed" ? 0.9 : 0.3
                                    border.width: 1
                                    border.color: sampleState === "failed"
                                        ? root.themeColor("error")
                                        : root.themeColor("border")
                                }
                            }
                        }
                    }

                    // Real peaks only: a linked A/V card draws the
                    // single-sided peak upward from the card's lower ~40%
                    // baseline (filmstrip stays the full-card background),
                    // ensuring >=20px peak height on standard 64px tracks,
                    // while an independent Audio Clip draws the true two-sided
                    // min/max envelope around the card midline. Both consume
                    // the same stored min/max, so unlink/Undo never re-decodes
                    // media. The baseline (linked silence line) sits inside the
                    // clipped card and border overlay so a genuine zero peak
                    // stays visible.
                    Item {
                        id: waveformLayer
                        objectName: "timelineWaveformLayer"
                        anchors.fill: parent
                        clip: true
                        visible: card.waveformSamples !== null
                            && card.waveformSamples.count() > 0
                        readonly property bool twoSided:
                            card.visual.primaryRole === "audio"
                            && card.visual.linked !== true
                        readonly property real waveRegionHeight: twoSided
                            ? card.height
                            : (card.height <= 6
                                ? Math.max(1, card.height - 2)
                                : Math.max(
                                    4,
                                    Math.min(
                                        card.height - 5,
                                        card.height >= 56
                                            ? Math.max(20, Math.round(card.height * 0.40))
                                            : Math.round(card.height * 0.40)
                                    )
                                ))
                        // Keep the linked silence baseline inside the 1-2px card
                        // border overlay (z 50) so a genuine zero peak stays
                        // visible instead of being clipped or overdrawn.
                        readonly property real baselineY: twoSided
                            ? waveRegionY + waveRegionHeight / 2
                            : Math.max(1, card.height - 3)
                        readonly property real waveRegionY: twoSided
                            ? 0
                            : Math.max(0, baselineY - waveRegionHeight)

                        Rectangle {
                            objectName: "timelineWaveformMidline"
                            visible: waveformLayer.twoSided
                            x: 0
                            y: waveformLayer.baselineY
                            width: parent.width
                            height: 1
                            color: root.themeColor("waveform")
                            opacity: 0.5
                        }

                        Rectangle {
                            objectName: "timelineWaveformBaseline"
                            visible: !waveformLayer.twoSided
                            x: 0
                            y: waveformLayer.baselineY
                            width: parent.width
                            height: 1
                            color: root.themeColor("waveform")
                            opacity: 0.5
                        }

                        Repeater {
                            objectName: "timelineWaveformSamples"
                            model: card.waveformSamples
                            delegate: Rectangle {
                                required property string sampleKey
                                required property string sampleState
                                required property real sampleX
                                required property real sampleWidth
                                required property real sampleMin
                                required property real sampleMax
                                required property int index
                                objectName: "timelineWaveformSample"
                                property real peakAmplitude: Math.min(
                                    1.0,
                                    Math.max(
                                        Math.abs(sampleMin),
                                        Math.abs(sampleMax)
                                    )
                                )
                                property real lowAmplitude: Math.max(
                                    -1.0, Math.min(1.0, sampleMin)
                                )
                                property real highAmplitude: Math.max(
                                    -1.0, Math.min(1.0, sampleMax)
                                )
                                property real peakHeight: Math.max(
                                    1,
                                    peakAmplitude
                                        * waveformLayer.waveRegionHeight
                                )
                                property real twoSidedHeight: Math.max(
                                    1,
                                    (highAmplitude - lowAmplitude)
                                        * waveformLayer.waveRegionHeight / 2
                                )
                                x: sampleX * card.cardScale
                                // Ready cells overlap by one pixel so adjacent
                                // cells read as one continuous filled envelope;
                                // a non-ready cell is drawn as a short dotted
                                // marker instead, never as a silent flat line.
                                width: sampleState === "ready"
                                    ? Math.max(1, sampleWidth * card.cardScale + 1)
                                    : Math.max(2, sampleWidth * card.cardScale - 2)
                                height: sampleState !== "ready"
                                    ? 2
                                    : (waveformLayer.twoSided
                                        ? twoSidedHeight
                                        : peakHeight)
                                y: sampleState !== "ready"
                                    ? waveformLayer.baselineY - 1
                                    : (waveformLayer.twoSided
                                        ? waveformLayer.baselineY
                                            - highAmplitude
                                            * waveformLayer.waveRegionHeight / 2
                                        : waveformLayer.baselineY - peakHeight)
                                color: sampleState === "failed"
                                    ? root.themeColor("error")
                                    : (sampleState === "ready"
                                        ? root.themeColor("waveform")
                                        : root.themeColor("text_secondary"))
                                opacity: sampleState === "ready"
                                    ? (waveformLayer.twoSided ? 0.9 : 0.85)
                                    : (sampleState === "failed" ? 0.7 : 0.6)
                            }
                        }
                    }

                    Text {
                        x: 8
                        y: 5
                        width: Math.max(1, parent.width - 16)
                        text: root.localizedProjectionLabel(card.visual.label || "")
                        color: root.themeColor("text_primary")
                        style: card.filmstripReady ? Text.Outline : Text.Normal
                        styleColor: "#CC000000"
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }

                    Text {
                        x: 8
                        y: 21
                        text: card.visual.linked ? qsTr("LINKED") : ""
                        color: root.themeColor("warning")
                        style: card.filmstripReady ? Text.Outline : Text.Normal
                        styleColor: "#CC000000"
                        font.pixelSize: 9
                    }

                    Text {
                        objectName: "timelineCardMuted-" + card.cardKey
                        visible: card.visual.muted === true
                        x: 8
                        y: 34
                        text: qsTr("MUTED")
                        color: root.themeColor("error")
                        style: card.filmstripReady ? Text.Outline : Text.Normal
                        styleColor: "#CC000000"
                        font.pixelSize: 9
                        font.bold: true
                    }

                    Repeater {
                        model: card.resourceSamples
                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            // The per-Clip resource state is always a compact
                            // bottom chip. It must never grow into a whole-card
                            // tinted overlay when a sample is still pending, so
                            // missing pixels stay an honest background
                            // placeholder and never a coloured mask.
                            property real chipWidth: Math.max(
                                1,
                                Math.min(96, card.width - 8)
                            )
                            x: 4
                            y: card.height - 14
                                - 14 * (card.resourceSamples.length - 1 - index)
                            width: chipWidth
                            height: 12
                            radius: 2
                            color: root.themeColor(modelData.themeToken)
                            opacity: modelData.placeholderStyle === "none"
                                ? 0.88
                                : 0.72

                            Text {
                                anchors.fill: parent
                                anchors.leftMargin: 4
                                verticalAlignment: Text.AlignVCenter
                                text: modelData.role + "  " + modelData.token
                                color: root.themeColor("text_primary")
                                font.pixelSize: 8
                                elide: Text.ElideRight
                            }
                        }
                    }

                    Rectangle {
                        objectName: "timelineCardBorder-" + card.cardKey
                        anchors.fill: parent
                        color: "transparent"
                        radius: 2
                        z: 50
                        border.width: card.rejected
                            || card.pointerHighlighted
                            || card.selected
                            ? 2 : 1
                        border.color: card.rejected
                            ? root.themeColor("error")
                            : card.pointerHighlighted
                            ? root.themeColor("text_primary")
                            : card.primarySelected
                            ? root.themeColor("text_primary")
                            : card.selected
                            ? root.themeColor("warning")
                            : root.themeColor("border")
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
                objectName: "timelineMoveOverlays"
                model: root.projection.dragOverlay
                delegate: Item {
                    id: moveGhost
                    required property var modelData
                    x: modelData.geometry.x * root.projection.viewport.scaleX
                    y: modelData.geometry.y
                        - root.projection.ruler.geometry.height
                    width: Math.max(1, modelData.geometry.width * root.projection.viewport.scaleX)
                    height: Math.max(1, modelData.geometry.height)
                    z: modelData.layerZ
                    Rectangle {
                        anchors.fill: parent
                        color: root.dragOverlayColor(moveGhost.modelData.mode)
                        opacity: 0.34
                        border.width: 2
                        border.color: moveGhost.modelData.mode === "move"
                            ? root.themeColor("playhead")
                            : root.dragOverlayColor(moveGhost.modelData.mode)
                    }
                    Text {
                        objectName: "timelineMoveNewTrackHint"
                        visible: root.moveNewTrackVisual.visualKey
                            === moveGhost.modelData.visualKey
                        anchors.left: parent.left
                        anchors.bottom: parent.top
                        color: root.themeColor("text_primary")
                        text: root.moveNewTrackVisual.trackKind === "audio"
                            ? qsTr("New audio track")
                            : qsTr("New video track")
                    }
                }
            }

            Rectangle {
                objectName: "timelineBladeRazor"
                visible: root.bladeVisual.active === true
                x: (root.bladeVisual.active === true
                    ? root.bladeVisual.x
                    : 0) * root.projection.viewport.scaleX
                y: (root.bladeVisual.active === true
                    ? root.bladeVisual.y
                    : 0) - root.projection.ruler.geometry.height
                width: 1
                height: Math.max(
                    1,
                    root.bladeVisual.active === true
                        ? root.bladeVisual.height
                        : 1
                )
                color: root.themeColor("playhead")
                z: 9000
            }

            Rectangle {
                id: placementGhost
                objectName: "timelinePlacementGhost"
                readonly property bool ghostActive:
                    root.placementVisual.active === true
                readonly property bool ghostValid:
                    root.placementVisual.valid === true
                readonly property bool ghostLinked:
                    root.placementVisual.linked === true
                readonly property string ghostThemeToken:
                    root.placementVisual.themeToken || ""
                readonly property bool ghostNewTrack:
                    root.placementVisual.newTrack === true
                readonly property string ghostNewTrackLabel:
                    root.placementVisual.emptyTimeline === true
                    ? qsTr("New track")
                    : (root.placementVisual.trackKind === "audio"
                        ? qsTr("New audio track")
                        : qsTr("New video track"))
                visible: placementGhost.ghostActive
                x: (placementGhost.ghostActive === true
                    ? root.placementVisual.x
                    : 0) * root.projection.viewport.scaleX
                y: (placementGhost.ghostActive === true
                    ? root.placementVisual.y
                    : 0) - root.projection.ruler.geometry.height
                width: Math.max(
                    1,
                    (placementGhost.ghostActive === true
                        ? root.placementVisual.width
                        : 1) * root.projection.viewport.scaleX
                )
                height: Math.max(
                    1,
                    placementGhost.ghostActive === true
                        ? root.placementVisual.height
                        : 1
                )
                radius: 2
                clip: true
                // Same card theme tokens and radius as the committed Clip so
                // the placement reads as the Clip that will be created. The
                // token and linked flag are the app placement projection.
                color: placementGhost.ghostValid
                    ? root.themeColor(
                        placementGhost.ghostThemeToken || "video_clip"
                    )
                    : root.themeColor("error")
                opacity: placementGhost.ghostValid ? 0.78 : 0.5
                border.width: 2
                border.color: placementGhost.ghostValid
                    ? root.themeColor("accent_violet")
                    : root.themeColor("error")
                z: 9500

                Text {
                    objectName: "timelinePlacementGhostLabel"
                    x: 8
                    y: 5
                    width: Math.max(1, parent.width - 16)
                    text: root.localizedProjectionLabel(
                        root.placementVisual.label || ""
                    )
                    color: root.themeColor("text_primary")
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }

                Text {
                    objectName: "timelinePlacementGhostLinked"
                    visible: placementGhost.ghostLinked
                    x: 8
                    y: 21
                    text: qsTr("LINKED")
                    color: root.themeColor("warning")
                    font.pixelSize: 9
                }

                Text {
                    objectName: "timelinePlacementGhostNewTrack"
                    // A Track-creating drop has no real lane under the pointer,
                    // so the preview must say which Track the confirmed drop
                    // will create instead of looking like an existing one.
                    visible: placementGhost.ghostNewTrack
                    x: 8
                    y: placementGhost.ghostLinked ? 47 : 34
                    text: placementGhost.ghostNewTrackLabel
                    color: root.themeColor("accent_violet")
                    font.pixelSize: 9
                }

                Text {
                    objectName: "timelinePlacementGhostNewCompanion"
                    // The Video lane is a real existing Track, but a release
                    // also creates the Audio companion Track, so the preview
                    // must say so instead of promising only the Video clip.
                    visible: root.placementVisual.companionNewTrack === true
                    x: 8
                    y: placementGhost.ghostLinked ? 47 : 34
                    text: qsTr("New audio track")
                    color: root.themeColor("accent_violet")
                    font.pixelSize: 9
                }

                Text {
                    objectName: "timelinePlacementGhostTime"
                    x: 8
                    y: placementGhost.ghostLinked ? 34 : 21
                    width: Math.max(1, parent.width - 16)
                    text: root.placementVisual.timeLabel || ""
                    color: root.themeColor("text_secondary")
                    font.pixelSize: 9
                    elide: Text.ElideRight
                }
            }


            Rectangle {
                visible: root.rejectionVisual.visualKey !== undefined
                    && root.rejectionVisual.visualKey !== ""
                    && root.rejectionVisual.visualKey !== null
                x: {
                    var geometry = root.cardGeometry[root.rejectionVisual.visualKey]
                    return geometry === undefined
                        ? 0
                        : geometry.x * root.projection.viewport.scaleX
                }
                y: {
                    var geometry = root.cardGeometry[root.rejectionVisual.visualKey]
                    return geometry === undefined
                        ? 0
                        : geometry.y - root.projection.ruler.geometry.height
                }
                width: {
                    var geometry = root.cardGeometry[root.rejectionVisual.visualKey]
                    return geometry === undefined
                        ? 1
                        : Math.max(1, geometry.width * root.projection.viewport.scaleX)
                }
                height: {
                    var geometry = root.cardGeometry[root.rejectionVisual.visualKey]
                    return geometry === undefined
                        ? 1
                        : Math.max(1, geometry.height)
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
                id: playheadBodyOverlay
                objectName: "timelinePlayheadBodyOverlay"
                x: root.timelineGutterWidth
                y: 0
                width: Math.max(0, parent.width - root.timelineGutterWidth)
                height: parent.height
                clip: true
                z: 60

                Rectangle {
                    objectName: "timelinePlayheadLine"
                    x: root.projection.viewport.framingInsetX
                        - root.projection.viewport.scrollX
                        + root.projection.playhead.line.x * root.projection.viewport.scaleX
                    y: 0
                    width: Math.max(1, root.projection.playhead.line.width)
                    height: parent.height
                    color: root.themeColor(root.projection.playhead.themeToken)
                    z: root.projection.playhead.layerZ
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
                                y: modelData.hasCompanionAudio ? 6 : 7
                                width: modelData.hasCompanionAudio
                                    ? 38
                                    : Math.max(1, parent.width - 44)
                                height: modelData.trackKind === "audio"
                                    && !modelData.hasCompanionAudio
                                    ? 18
                                    : 20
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
                                visible: !modelData.hasCompanionAudio
                                x: 8
                                y: parent.height - 24
                                width: Math.max(
                                    1,
                                    parent.width - 100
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

                            Text {
                                objectName: "timelineTrackMuteIndicator-"
                                    + modelData.visualKey
                                visible: modelData.trackKind === "audio"
                                    && modelData.muted === true
                                x: 8
                                y: 25
                                width: 12
                                height: 11
                                text: qsTr("M")
                                color: root.themeColor("error")
                                font.pixelSize: 11
                                font.bold: true
                                verticalAlignment: Text.AlignVCenter
                                Accessible.name: qsTr("Audio track muted")
                                Accessible.role: Accessible.StaticText
                            }

                            Text {
                                objectName: "timelineTrackSoloIndicator-"
                                    + modelData.visualKey
                                visible: modelData.trackKind === "audio"
                                    && modelData.soloed === true
                                x: 22
                                y: 25
                                width: 12
                                height: 11
                                text: qsTr("S")
                                color: root.themeColor("success")
                                font.pixelSize: 11
                                font.bold: true
                                verticalAlignment: Text.AlignVCenter
                                Accessible.name: qsTr("Audio track soloed")
                                Accessible.role: Accessible.StaticText
                            }

                            Text {
                                objectName: "timelineTrackSoloFilteredIndicator-"
                                    + modelData.visualKey
                                visible: modelData.trackKind === "audio"
                                    && modelData.audioSoloFiltered === true
                                x: 38
                                y: 25
                                width: Math.max(1, parent.width - 74)
                                height: 11
                                text: qsTr("filtered")
                                color: root.themeColor("text_secondary")
                                font.pixelSize: 9
                                elide: Text.ElideRight
                                verticalAlignment: Text.AlignVCenter
                                Accessible.name: qsTr("Filtered by another track solo")
                                Accessible.role: Accessible.StaticText
                            }

                            Text {
                                objectName: "timelineTrackAudioMuteIndicator-"
                                    + modelData.visualKey
                                visible: modelData.hasCompanionAudio === true
                                    && modelData.companionAudioMuted === true
                                x: 25
                                y: 35
                                width: 10
                                height: 20
                                text: qsTr("M")
                                color: root.themeColor("error")
                                font.pixelSize: 10
                                font.bold: true
                                verticalAlignment: Text.AlignVCenter
                                Accessible.name: qsTr("Companion audio track muted")
                                Accessible.role: Accessible.StaticText
                            }

                            Text {
                                objectName: "timelineTrackAudioSoloIndicator-"
                                    + modelData.visualKey
                                visible: modelData.hasCompanionAudio === true
                                    && modelData.companionAudioSoloed === true
                                x: 36
                                y: 35
                                width: 10
                                height: 20
                                text: qsTr("S")
                                color: root.themeColor("success")
                                font.pixelSize: 10
                                font.bold: true
                                verticalAlignment: Text.AlignVCenter
                                Accessible.name: qsTr("Companion audio track soloed")
                                Accessible.role: Accessible.StaticText
                            }

                            Text {
                                objectName: "timelineTrackMainBadge-"
                                    + modelData.visualKey
                                property bool mainTrack:
                                    trackHeader.modelData.isMainTrack === true
                                visible: mainTrack
                                x: 8
                                y: 25
                                width: 32
                                height: 13
                                text: qsTr("MAIN")
                                color: root.themeColor("accent_violet")
                                font.pixelSize: 9
                                font.bold: true
                                verticalAlignment: Text.AlignVCenter
                                Accessible.name: qsTr("Main video track")
                                Accessible.role: Accessible.StaticText
                            }

                            Rectangle {
                                id: trackMagneticButton
                                objectName: "timelineTrackMagnetic-"
                                    + trackHeader.modelData.visualKey
                                visible: trackHeader.modelData.isMainTrack === true
                                property bool magneticActive: root.magneticEnabled
                                property string accessibleName:
                                    magneticActive
                                    ? qsTr("Disable magnetic main track")
                                    : qsTr("Enable magnetic main track")
                                property string tooltipText:
                                    magneticActive
                                    ? qsTr("Magnetic main track: On. Edited main-track content re-arranges automatically.")
                                    : qsTr("Magnetic main track: Off. Main-track edits keep exact times and gaps.")
                                x: 44
                                y: 24
                                width: 20
                                height: 20
                                radius: 2
                                color: trackMagneticMouse.containsMouse
                                    ? root.themeColor("hover_overlay")
                                    : "transparent"
                                border.width: magneticActive ? 0 : 1
                                border.color: root.themeColor("text_secondary")
                                Accessible.name: trackMagneticButton.accessibleName
                                Accessible.role: Accessible.Button
                                Accessible.checked: magneticActive

                                Text {
                                    anchors.fill: parent
                                    text: "\uD83E\uDDF2"
                                    color: trackMagneticButton.magneticActive
                                        ? root.themeColor("accent_violet")
                                        : root.themeColor("text_secondary")
                                    opacity: trackMagneticButton.magneticActive
                                        ? 1 : 0.6
                                    font.pixelSize: 12
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }

                                MouseArea {
                                    id: trackMagneticMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: root.showTooltip(
                                        parent,
                                        parent.tooltipText
                                    )
                                    onExited: root.hideTooltip()
                                    onClicked: root.requestTrackHeaderAction(
                                        trackHeader.modelData.visualKey,
                                        "toggle_magnetic"
                                    )
                                }
                            }

                            Rectangle {
                                id: trackSyncLockButton
                                objectName: "timelineTrackSyncLock-"
                                    + trackHeader.modelData.visualKey
                                property bool syncLockActive:
                                    trackHeader.modelData.syncLocked === true
                                property string accessibleName:
                                    syncLockActive
                                    ? qsTr("Disable track sync lock")
                                    : qsTr("Enable track sync lock")
                                property string tooltipText:
                                    syncLockActive
                                    ? qsTr("Sync Lock: Enabled (Insert/ripple not yet supported)")
                                    : qsTr("Sync Lock: Disabled (Insert/ripple not yet supported)")
                                x: modelData.hasCompanionAudio ? 48 : parent.width - 56
                                y: modelData.hasCompanionAudio ? 6 : parent.height - 26
                                width: modelData.hasCompanionAudio ? 20 : 22
                                height: modelData.hasCompanionAudio ? 20 : 22
                                radius: 2
                                color: trackSyncLockMouse.containsMouse
                                    ? root.themeColor("hover_overlay")
                                    : "transparent"
                                border.width: trackHeader.modelData.syncLocked
                                    ? 0 : 1
                                border.color: root.themeColor("text_secondary")
                                Accessible.name: trackSyncLockButton.accessibleName
                                Accessible.role: Accessible.Button
                                Accessible.checked: trackHeader.modelData.syncLocked === true

                                Text {
                                    anchors.fill: parent
                                    text: "\u21BB"
                                    color: trackHeader.modelData.syncLocked
                                        ? root.themeColor("success")
                                        : root.themeColor("text_secondary")
                                    opacity: trackHeader.modelData.syncLocked
                                        ? 1 : 0.6
                                    font.pixelSize: modelData.hasCompanionAudio ? 13 : 14
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }

                                MouseArea {
                                    id: trackSyncLockMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: root.showTooltip(parent, parent.tooltipText)
                                    onExited: root.hideTooltip()
                                    onClicked: root.requestTrackHeaderAction(
                                        trackHeader.modelData.visualKey,
                                        "toggle_sync_lock"
                                    )
                                }
                            }

                            Rectangle {
                                id: trackLockButton
                                objectName: "timelineTrackLock-"
                                    + trackHeader.modelData.visualKey
                                property bool lockActive:
                                    trackHeader.modelData.locked === true
                                property string accessibleName:
                                    lockActive
                                    ? qsTr("Unlock track")
                                    : qsTr("Lock track")
                                property string tooltipText:
                                    lockActive
                                    ? qsTr("Track Lock: Locked")
                                    : qsTr("Track Lock: Unlocked")
                                x: modelData.hasCompanionAudio ? 72 : parent.width - 30
                                y: modelData.hasCompanionAudio ? 6 : parent.height - 26
                                width: modelData.hasCompanionAudio ? 20 : 22
                                height: modelData.hasCompanionAudio ? 20 : 22
                                radius: 2
                                color: trackLockMouse.containsMouse
                                    ? root.themeColor("hover_overlay")
                                    : "transparent"
                                border.width: trackHeader.modelData.locked
                                    ? 1 : 0
                                border.color: root.themeColor("text_secondary")
                                Accessible.name: trackLockButton.accessibleName
                                Accessible.role: Accessible.Button
                                Accessible.checked: trackHeader.modelData.locked === true

                                Text {
                                    anchors.fill: parent
                                    text: trackHeader.modelData.locked
                                        ? "\uD83D\uDD12"
                                        : "\uD83D\uDD13"
                                    color: trackHeader.modelData.locked
                                        ? root.themeColor("accent_violet")
                                        : root.themeColor("text_secondary")
                                    opacity: trackHeader.modelData.locked
                                        ? 1 : 0.6
                                    font.pixelSize: modelData.hasCompanionAudio ? 11 : 12
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }

                                MouseArea {
                                    id: trackLockMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: root.showTooltip(parent, parent.tooltipText)
                                    onExited: root.hideTooltip()
                                    onClicked: root.requestTrackHeaderAction(
                                        trackHeader.modelData.visualKey,
                                        "toggle_lock"
                                    )
                                }
                            }

                            Text {
                                id: trackAudioLabel
                                objectName: "timelineTrackAudioHeaderLabel-"
                                    + modelData.visualKey
                                visible: modelData.hasCompanionAudio === true
                                x: 8
                                y: 35
                                width: 16
                                height: 20
                                text: modelData.companionAudioLabel || ""
                                color: root.themeColor("text_secondary")
                                font.pixelSize: 10
                                elide: Text.ElideRight
                                verticalAlignment: Text.AlignVCenter
                            }

                            Rectangle {
                                id: trackAudioSyncLockButton
                                objectName: "timelineTrackAudioSyncLock-"
                                    + trackHeader.modelData.visualKey
                                visible: trackHeader.modelData.hasCompanionAudio === true
                                property bool syncLockActive:
                                    trackHeader.modelData.companionAudioSyncLocked === true
                                property string accessibleName:
                                    syncLockActive
                                    ? qsTr("Disable audio track sync lock")
                                    : qsTr("Enable audio track sync lock")
                                property string tooltipText:
                                    syncLockActive
                                    ? qsTr("Audio Sync Lock: Enabled (Insert/ripple not yet supported)")
                                    : qsTr("Audio Sync Lock: Disabled (Insert/ripple not yet supported)")
                                x: 48
                                y: 35
                                width: 20
                                height: 20
                                radius: 2
                                color: trackAudioSyncLockMouse.containsMouse
                                    ? root.themeColor("hover_overlay")
                                    : "transparent"
                                border.width: trackHeader.modelData.companionAudioSyncLocked
                                    ? 0 : 1
                                border.color: root.themeColor("text_secondary")
                                Accessible.name: trackAudioSyncLockButton.accessibleName
                                Accessible.role: Accessible.Button
                                Accessible.checked: trackHeader.modelData.companionAudioSyncLocked === true

                                Text {
                                    anchors.fill: parent
                                    text: "\u21BB"
                                    color: trackHeader.modelData.companionAudioSyncLocked
                                        ? root.themeColor("success")
                                        : root.themeColor("text_secondary")
                                    opacity: trackHeader.modelData.companionAudioSyncLocked
                                        ? 1 : 0.6
                                    font.pixelSize: 13
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }

                                MouseArea {
                                    id: trackAudioSyncLockMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: root.showTooltip(parent, parent.tooltipText)
                                    onExited: root.hideTooltip()
                                    onClicked: root.requestTrackHeaderAction(
                                        trackHeader.modelData.visualKey,
                                        "toggle_audio_sync_lock"
                                    )
                                }
                            }

                            Rectangle {
                                id: trackAudioLockButton
                                objectName: "timelineTrackAudioLock-"
                                    + trackHeader.modelData.visualKey
                                visible: trackHeader.modelData.hasCompanionAudio === true
                                property bool lockActive:
                                    trackHeader.modelData.companionAudioLocked === true
                                property string accessibleName:
                                    lockActive
                                    ? qsTr("Unlock audio track")
                                    : qsTr("Lock audio track")
                                property string tooltipText:
                                    lockActive
                                    ? qsTr("Audio Track Lock: Locked")
                                    : qsTr("Audio Track Lock: Unlocked")
                                x: 72
                                y: 35
                                width: 20
                                height: 20
                                radius: 2
                                color: trackAudioLockMouse.containsMouse
                                    ? root.themeColor("hover_overlay")
                                    : "transparent"
                                border.width: trackHeader.modelData.companionAudioLocked
                                    ? 1 : 0
                                border.color: root.themeColor("text_secondary")
                                Accessible.name: trackAudioLockButton.accessibleName
                                Accessible.role: Accessible.Button
                                Accessible.checked: trackHeader.modelData.companionAudioLocked === true

                                Text {
                                    anchors.fill: parent
                                    text: trackHeader.modelData.companionAudioLocked
                                        ? "\uD83D\uDD12"
                                        : "\uD83D\uDD13"
                                    color: trackHeader.modelData.companionAudioLocked
                                        ? root.themeColor("accent_violet")
                                        : root.themeColor("text_secondary")
                                    opacity: trackHeader.modelData.companionAudioLocked
                                        ? 1 : 0.6
                                    font.pixelSize: 11
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }

                                MouseArea {
                                    id: trackAudioLockMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: root.showTooltip(parent, parent.tooltipText)
                                    onExited: root.hideTooltip()
                                    onClicked: root.requestTrackHeaderAction(
                                        trackHeader.modelData.visualKey,
                                        "toggle_audio_lock"
                                    )
                                }
                            }

                            Rectangle {
                                id: trackAudioSummaryButton
                                objectName: "timelineTrackAudioSummary-"
                                    + trackHeader.modelData.visualKey
                                visible: trackHeader.modelData.hasCompanionAudio === true
                                    && (trackHeader.modelData.companionAudioTracks || []).length > 1
                                property int extraCount: Math.max(
                                    0,
                                    (trackHeader.modelData.companionAudioTracks || []).length - 1
                                )
                                property string tooltipText: qsTr("More companion audio tracks (%1 total). Open track menu to manage all.").arg(
                                    (trackHeader.modelData.companionAudioTracks || []).length
                                )
                                x: 96
                                y: 35
                                width: 26
                                height: 20
                                radius: 2
                                color: trackAudioSummaryMouse.containsMouse
                                    ? root.themeColor("hover_overlay")
                                    : "transparent"
                                border.width: 1
                                border.color: root.themeColor("text_secondary")
                                Accessible.name: qsTr("More companion audio tracks")
                                Accessible.role: Accessible.Button

                                Text {
                                    anchors.fill: parent
                                    text: "+" + trackAudioSummaryButton.extraCount
                                    color: root.themeColor("text_secondary")
                                    font.pixelSize: 10
                                    font.bold: true
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }

                                MouseArea {
                                    id: trackAudioSummaryMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onEntered: root.showTooltip(parent, parent.tooltipText)
                                    onExited: root.hideTooltip()
                                    onClicked: {
                                        var point = trackHeader.mapToItem(
                                            root,
                                            0,
                                            trackHeader.height
                                        )
                                        root.openTrackActionMenu(
                                            trackHeader.modelData,
                                            point.y
                                        )
                                    }
                                }
                            }

                            Item {
                                id: trackActionsButton
                                objectName: "timelineTrackActions-"
                                    + trackHeader.modelData.visualKey
                                x: parent.width - width - 4
                                y: modelData.hasCompanionAudio ? 6 : 4
                                width: modelData.hasCompanionAudio ? 24 : 28
                                height: modelData.hasCompanionAudio ? 24 : 28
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
                                    onEntered: root.showTooltip(parent, qsTr("Track actions"))
                                    onExited: root.hideTooltip()
                                    onClicked: {
                                        root.hideTooltip()
                                        var point = trackHeader.mapToItem(
                                            root,
                                            0,
                                            trackHeader.height
                                        )
                                        root.openTrackActionMenu(
                                            trackHeader.modelData,
                                            point.y
                                        )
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
                        + (root.snapFeedback.edge
                            ? " · " + root.snapEdgeLabel(root.snapFeedback.edge)
                            : "")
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
        width: 176
        height: root.trackActionMenuHeight
        color: root.themeColor("elevated_surface")
        border.width: 1
        border.color: root.themeColor("border")
        radius: 2
        z: 1100

        Flickable {
            id: trackActionFlickable
            objectName: "timelineTrackActionFlickable"
            anchors.fill: parent
            anchors.margins: 1
            contentWidth: width
            contentHeight: root.trackActionRows.length * 29
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            WheelHandler {
                onWheel: function(event) {
                    root.scrollMenuBy(
                        trackActionFlickable,
                        event.angleDelta.y,
                        event.pixelDelta.y
                    )
                }
            }

            Item {
                width: parent.width
                height: trackActionFlickable.contentHeight

                Repeater {
                    objectName: "timelineTrackActionRows"
                    model: root.trackActionRows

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

    MouseArea {
        objectName: "timelineMarkerMenuDismissArea"
        anchors.fill: parent
        visible: root.markerActionMenuKey !== ""
        z: 1091
        onClicked: root.closeMarkerActionMenu()
    }

    Rectangle {
        id: markerActionMenu
        objectName: "timelineMarkerActionsMenu"
        visible: root.markerActionMenuKey !== ""
        x: root.markerActionMenuX
        y: root.markerActionMenuY
        width: 176
        height: Math.min(
            root.height - 8,
            root.currentMarkerActions().length * 29 + 2
        )
        color: root.themeColor("elevated_surface")
        border.width: 1
        border.color: root.themeColor("border")
        radius: 2
        z: 1100

        Flickable {
            id: markerActionFlickable
            objectName: "timelineMarkerActionFlickable"
            anchors.fill: parent
            anchors.margins: 1
            contentWidth: width
            contentHeight: root.currentMarkerActions().length * 29
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            WheelHandler {
                onWheel: function(event) {
                    root.scrollMenuBy(
                        markerActionFlickable,
                        event.angleDelta.y,
                        event.pixelDelta.y
                    )
                }
            }

            Item {
                width: parent.width
                height: parent.parent.contentHeight

                Repeater {
                    objectName: "timelineMarkerActionRows"
                    model: root.currentMarkerActions()

                    delegate: Rectangle {
                        id: markerActionRow
                        required property var modelData
                        required property int index
                        objectName: "timelineMarkerAction-"
                            + markerActionRow.modelData.action
                        width: markerActionMenu.width - 2
                        height: 29
                        y: index * height
                        color: markerActionMouse.containsMouse
                            && markerActionRow.modelData.enabled
                            ? root.themeColor("hover_overlay")
                            : "transparent"

                        Text {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            text: markerActionRow.modelData.label
                            color: markerActionRow.modelData.enabled
                                ? root.themeColor("text_primary")
                                : root.themeColor("text_secondary")
                            opacity: markerActionRow.modelData.enabled ? 1 : 0.5
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            verticalAlignment: Text.AlignVCenter
                        }

                        MouseArea {
                            id: markerActionMouse
                            anchors.fill: parent
                            enabled: markerActionRow.modelData.enabled
                            hoverEnabled: true
                            cursorShape: enabled
                                ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: root.triggerMarkerAction(
                                markerActionRow.modelData.action
                            )
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        id: activeTooltip
        objectName: "timelineActiveTooltip"
        visible: root.activeTooltipText !== "" && root.trackActionMenuKey === ""
        x: root.activeTooltipX
        y: root.activeTooltipY
        width: activeTooltipLabel.implicitWidth + 12
        height: 22
        radius: 2
        color: root.themeColor("elevated_surface")
        border.width: 1
        border.color: root.themeColor("border")
        z: 1200

        Text {
            id: activeTooltipLabel
            objectName: "timelineActiveTooltipText"
            anchors.centerIn: parent
            text: root.activeTooltipText
            color: root.themeColor("text_primary")
            font.pixelSize: 10
        }
    }
}
