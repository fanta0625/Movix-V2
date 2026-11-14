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
    property var libraryDropTarget: ({})
    // One placed-transition candidate while a functional-library drag is over
    // a legal (or explicitly refused) cut. It is presentation input only: the
    // adapter owns the exact Program range, the leaf only draws it.
    property var transitionDropCandidate: ({})
    property var selectionMarquee: ({})
    Rectangle {
        objectName: "timelineSelectionMarquee"
        visible: root.selectionMarquee.width !== undefined
        x: root.selectionMarquee.x || 0
        y: root.selectionMarquee.y || 0
        width: root.selectionMarquee.width || 0
        height: root.selectionMarquee.height || 0
        color: "transparent"
        border.width: 1
        border.color: root.themeColor("playhead")
        z: 10001
    }
    Item {
        parent: bodyViewport
        x: root.timelineGutterWidth
        width: Math.max(0, parent.width - x)
        height: parent.height
        clip: true
        z: 10000

        // A library effect drag outlines the Clip that would actually receive
        // it. A refused target (locked Track) keeps the same outline in the
        // error token so it never reads as an acceptable drop.
        Rectangle {
            objectName: "timelineLibraryDropTarget"
            visible: root.libraryDropTarget.width !== undefined
            x: (root.libraryDropTarget.x || 0) - parent.x
            y: (root.libraryDropTarget.y || 0) - bodyViewport.y
            width: root.libraryDropTarget.width || 0
            height: root.libraryDropTarget.height || 0
            color: "transparent"
            border.width: 2
            border.color: root.libraryDropTarget.rejected === true
                ? root.themeColor("error")
                : root.themeColor("playhead")

            // A faint tint marks the whole receiving Clip; only the fill is
            // translucent, so the outline stays a full-strength cue.
            Rectangle {
                anchors.fill: parent
                color: root.libraryDropTarget.rejected === true
                    ? root.themeColor("error")
                    : root.themeColor("text_primary")
                opacity: root.libraryDropTarget.rejected === true ? 0.12 : 0.08
            }
        }

        // The transition candidate shows the exact coverage, the cut marker and
        // the In/Out direction with the duration, so the drop result is already
        // readable before the release.
        Item {
            objectName: "timelineTransitionDropCandidate"
            visible: root.transitionDropCandidate.width !== undefined
            x: (root.transitionDropCandidate.x || 0) - parent.x
            y: (root.transitionDropCandidate.y || 0) - bodyViewport.y
            width: root.transitionDropCandidate.width || 0
            height: root.transitionDropCandidate.height || 0
            readonly property bool accepted:
                root.transitionDropCandidate.accepted === true

            // Same light seam wash as a committed transition: the candidate
            // prefigures the block instead of looking like another object. The
            // accepted/refused border and the cut line stay the only
            // difference between preview and result.
            Rectangle {
                anchors.fill: parent
                radius: 3
                color: root.themeColor("text_primary")
                opacity: parent.accepted ? 0.18 : 0.12
                border.width: 2
                border.color: parent.accepted
                    ? root.themeColor("playhead")
                    : root.themeColor("error")
            }

            OverlayHatch {
                anchors.fill: parent
                visible: parent.accepted
                stripeToken: "timeline_background"
                stripeOpacity: 0.26
            }

            TransitionSeamMarker {
                objectName: "timelineTransitionDropSeamMarker"
                visible: parent.accepted && parent.width >= 14
                anchors.centerIn: parent
                markerColor: root.themeColor("text_primary")
                outlineColor: "#B3000000"
                outlineWidth: 2
                markerHeight: parent.width >= 90 ? 16
                    : parent.width >= 44 ? 12
                    : parent.width >= 18 ? 8 : 6
            }

            Rectangle {
                objectName: "timelineTransitionDropCut"
                visible: (root.transitionDropCandidate.cutX || -1) >= 0
                    && parent.width > 6
                x: Math.max(
                    0,
                    Math.min(
                        parent.width - 3,
                        (root.transitionDropCandidate.cutX || 0)
                            - (root.transitionDropCandidate.x || 0)
                            - 1
                    )
                )
                y: 0
                width: 3
                height: parent.height
                color: parent.accepted
                    ? root.themeColor("playhead")
                    : root.themeColor("error")
            }

            Rectangle {
                objectName: "timelineTransitionDropLabelChip"
                x: 3
                y: 3
                width: Math.min(
                    Math.max(1, parent.width - 6),
                    transitionDropLabel.implicitWidth + 12
                )
                height: Math.min(Math.max(1, parent.height - 6), 16)
                radius: 2
                color: root.themeColor("timeline_background")
                opacity: 0.85

                Text {
                    id: transitionDropLabel
                    objectName: "timelineTransitionDropLabel"
                    anchors.fill: parent
                    anchors.leftMargin: 6
                    anchors.rightMargin: 6
                    verticalAlignment: Text.AlignVCenter
                    text: (root.transitionDropCandidate.label || "") + "  "
                        + (root.transitionDropCandidate.edge === "start"
                            ? qsTr("In") : qsTr("Out"))
                    color: parent.parent.accepted
                        ? root.themeColor("text_primary")
                        : root.themeColor("error")
                    font.pixelSize: 9
                    elide: Text.ElideRight
                }
            }
        }
    }
    property var dragPlacementPreview: []
    property bool snapEnabled: false
    property bool snapInverted: false
    property bool magneticEnabled: false
    property var magneticDisabledTracks: ({})
    property var snapFeedback: ({})
    property string markerSelectionId: ""
    property var markerDrag: ({})
    // The structural projection (ruler/tracks/markers/dragOverlay) changes
    // only on edit or zoom. Its volatile parts are published as separate
    // properties so an advancing playhead or a smooth pan updates a small
    // value instead of re-sending the whole structural map, which would
    // re-convert and re-evaluate every tick/track on the QML side.
    property var projection: ({
        contentWidth: 0,
        contentHeight: 0,
        gutterWidth: 128,
        ruler: { geometry: { x: 0, y: 0, width: 0, height: 0 }, label: "", themeToken: "timeline_ruler", layerZ: 0 },
        tracks: [],
        markers: [],
        dragOverlay: []
    })
    property var projectionTicks: []
    // Caption Track cues are a closed, already-projected collection: every
    // rectangle carries its own content-space geometry, label, lock state and
    // selection flag. QML never computes time, derives a cue range or owns cue
    // text; it only draws these values.
    property var captionCues: []
    property var captionCuePointer: ({})
    property var captionCueDrag: ({})
    property var projectionPlayhead: ({
        line: { x: 0, y: 0, width: 0, height: 0 },
        handle: { x: 0, y: 0, width: 0, height: 0 },
        label: "",
        themeToken: "playhead",
        layerZ: 0
    })
    // Presentation-only scrub position while a ruler/playhead drag is live.
    // It follows the exact pointer target without ever owning the accepted
    // Program position: the projection playhead stays the owner's value until
    // an accepted seek/playback update, and this feedback is cleared on
    // release, cancel, revoke, tab switch or renderer teardown.
    property var scrubPlayhead: ({})
    property var projectionViewport: ({
        width: 640,
        height: 360,
        scrollX: 0,
        scrollY: 0,
        scaleX: 1,
        dpr: 1,
        framingInsetX: 0,
        visibleScene: { x: 0, y: 0, width: 640, height: 360 }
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
    // Presentation-only content-space offset for the Clips a magnetic insert
    // displaces; the real card moves to its final position instead of a
    // second translucent overlay being drawn. Cleared on cancel/reject/stale.
    property var cardMovePreview: ({})
    property var cardFilmstrip: ({})
    property var cardWaveform: ({})
    property var cardResources: ({})
    property var selectionVisual: []
    // One Clip volume-line gesture: which Element line is hovered or dragged,
    // the exact candidate fader position and the dB readout. Presentation only.
    property var audioLevelPointer: ({})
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
    property var mediaDragVisual: ({})

    component DragFeedbackCard: Rectangle {
        property bool valid: true
        property string fillToken: "text_primary"
        radius: 2
        color: root.themeColor(valid ? fillToken : "error")
        opacity: 0.34
        border.width: 1
        border.color: root.themeColor(valid ? "text_primary" : "error")
    }

    // One shared 45-degree hatch used by a placed transition and by the
    // library drag candidate. Both read the same theme tokens, so a candidate
    // and the committed block never look like two different things.
    component OverlayHatch: Item {
        id: hatch
        // A fine, dense diagonal texture: the covered frames stay readable
        // through the wash while the block still reads as "not a Clip".
        property real step: 5
        property real stripeOpacity: 0.22
        // Over a light seam wash the texture reads as darker diagonal lines,
        // exactly like the reference block; a dark wash keeps light stripes.
        property string stripeToken: "text_secondary"
        clip: true
        readonly property int stripeCount: Math.max(
            0,
            Math.min(80, Math.ceil((width + height) / step))
        )

        Repeater {
            objectName: "timelineOverlayHatchStripes"
            model: hatch.stripeCount
            delegate: Rectangle {
                required property int index
                width: 1
                height: Math.max(2, hatch.height * 2)
                x: index * hatch.step - hatch.height * 0.5
                y: -hatch.height * 0.5
                rotation: 45
                transformOrigin: Item.Center
                color: root.themeColor(hatch.stripeToken)
                opacity: hatch.stripeOpacity
            }
        }
    }

    // The placed-transition glyph: two inward arrow heads around a thin centre
    // divider, the "seam" symbol the reference editor draws. The outline and
    // the fill are painted by the same item, so the white fill always wins over
    // its own outline and the glyph stays readable on bright and dark frames.
    component TransitionSeamMarker: Item {
        id: seamMarker
        property color markerColor: "white"
        property color outlineColor: "transparent"
        property real markerHeight: 14
        property real outlineWidth: 2
        property real dividerGap: 1.5
        property real dividerWidth: 1
        readonly property real armLength: markerHeight / 2
        readonly property real lineWidth: Math.max(2.2, markerHeight / 4)
        readonly property real centreY: markerHeight / 2
        implicitWidth: armLength * 2 + dividerGap + dividerWidth
        implicitHeight: markerHeight

        // --- outline pass, drawn first and slightly larger in every direction
        Repeater {
            model: [
                { x: seamMarker.width / 2 - seamMarker.dividerGap
                        - seamMarker.armLength,
                  origin: Item.Right, rotation: 45 },
                { x: seamMarker.width / 2 - seamMarker.dividerGap
                        - seamMarker.armLength,
                  origin: Item.Right, rotation: -45 },
                { x: seamMarker.width / 2 + seamMarker.dividerGap,
                  origin: Item.Left, rotation: 45 },
                { x: seamMarker.width / 2 + seamMarker.dividerGap,
                  origin: Item.Left, rotation: -45 }
            ]
            delegate: Rectangle {
                required property var modelData
                objectName: "timelineTransitionSeamOutlineArm"
                x: modelData.x
                y: seamMarker.centreY - (seamMarker.lineWidth / 2
                    + seamMarker.outlineWidth / 2)
                width: seamMarker.armLength + seamMarker.outlineWidth
                height: seamMarker.lineWidth + seamMarker.outlineWidth
                radius: (seamMarker.lineWidth + seamMarker.outlineWidth) / 2
                color: seamMarker.outlineColor
                transformOrigin: modelData.origin
                rotation: modelData.rotation
            }
        }
        Rectangle {
            objectName: "timelineTransitionSeamDividerOutline"
            x: (seamMarker.width - seamMarker.dividerWidth) / 2
                - seamMarker.outlineWidth / 2
            y: seamMarker.centreY - seamMarker.markerHeight * 0.39
                - seamMarker.outlineWidth / 2
            width: seamMarker.dividerWidth + seamMarker.outlineWidth
            height: seamMarker.markerHeight * 0.78 + seamMarker.outlineWidth
            color: seamMarker.outlineColor
        }

        // --- fill pass
        Repeater {
            model: [
                { x: seamMarker.width / 2 - seamMarker.dividerGap
                        - seamMarker.armLength,
                  origin: Item.Right, rotation: 45 },
                { x: seamMarker.width / 2 - seamMarker.dividerGap
                        - seamMarker.armLength,
                  origin: Item.Right, rotation: -45 },
                { x: seamMarker.width / 2 + seamMarker.dividerGap,
                  origin: Item.Left, rotation: 45 },
                { x: seamMarker.width / 2 + seamMarker.dividerGap,
                  origin: Item.Left, rotation: -45 }
            ]
            delegate: Rectangle {
                required property var modelData
                objectName: "timelineTransitionSeamArm"
                x: modelData.x
                y: seamMarker.centreY - seamMarker.lineWidth / 2
                width: seamMarker.armLength
                height: seamMarker.lineWidth
                radius: seamMarker.lineWidth / 2
                color: seamMarker.markerColor
                transformOrigin: modelData.origin
                rotation: modelData.rotation
            }
        }
        Rectangle {
            objectName: "timelineTransitionSeamDivider"
            x: (seamMarker.width - seamMarker.dividerWidth) / 2
            y: seamMarker.centreY - seamMarker.markerHeight * 0.39
            width: seamMarker.dividerWidth
            height: seamMarker.markerHeight * 0.78
            color: seamMarker.markerColor
        }
    }

    property int renderedCardCount: cardsModel ? cardsModel.cardCount : 0
    property int renderedTrackCount: projection.tracks.length
    property int renderedTickCount: projectionTicks.length
    property string renderedSelectionKeys: selectionKeySummary()
    property string renderedDragSummary: dragSummary()
    property string renderedResourceTokenSummary: resourceTokenSummary()
    property string renderedResourceStatusSummary: resourceStatusSummary()
    property string renderedFilmstripSummary: filmstripSummary()
    property int renderedFilmstripSampleCount: filmstripSampleCount()
    property string renderedWaveformModeSummary: waveformModeSummary()
    property int renderedWaveformSampleCount: waveformSampleCount()
    property real renderedViewportScale: projectionViewport.scaleX
    property real renderedViewportScrollX: projectionViewport.scrollX
    property real renderedViewportScrollY: projectionViewport.scrollY
    property real renderedViewportDpr: projectionViewport.dpr
    property real renderedViewportFramingInsetX: projectionViewport.framingInsetX
    property real renderedTimelineGutterWidth: timelineGutterWidth
    property real renderedVisibleSceneX: projectionViewport.visibleScene.x
    property real renderedPlayheadX: projectionPlayhead.line.x
    property bool renderedScrubPlayheadActive: scrubPlayhead
        && scrubPlayhead.sceneX !== undefined
    property real renderedScrubPlayheadSceneX: renderedScrubPlayheadActive
        ? scrubPlayhead.sceneX
        : 0
    property string renderedPointerSummary: pointerSummary()
    property string renderedCaptionCueSummary: captionCueSummary()
    property int renderedCaptionCueCount: root.captionCues.length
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
    // Same rule as ``trackActionRows``: the rows are snapshotted when the menu
    // opens. Binding the Repeater to ``currentMarkerActions()`` made closing
    // the menu destroy the clicked row delegate while that delegate's own
    // ``onClicked`` handler was still running the modal Rename prompt, which
    // Qt treats as fatal.
    property var markerActionRows: []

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
        if (track.trackKind === "media") {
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
        if (track.trackKind === "media") {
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
        root.markerActionRows = currentMarkerActions()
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

    // The track header never draws an icon itself: it resolves one theme color
    // and asks the Qt-side `movix-timeline-icon` provider for the shared linear
    // workspace glyph. The single drawing owner stays `_workspace_icons`.
    function workspaceIconSource(kind, token) {
        var color = String(root.themeColor(token))
        if (color.charAt(0) !== "#" || color.length < 7) {
            return ""
        }
        color = color.substring(1)
        if (color.length === 8) {
            color = color.substring(0, 6)
        }
        return "image://movix-timeline-icon/" + kind + "_" + color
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

    function magneticSourceHidden(visualKey) {
        if (Object.keys(root.cardMovePreview).length === 0) {
            return false
        }
        if (!selectionHas(visualKey, "selected")) {
            return false
        }
        for (var i = 0; i < root.projection.dragOverlay.length; i++) {
            if (root.projection.dragOverlay[i].mode === "move") {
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

    // One rejection rectangle addresses either a Clip card or a Caption Track
    // cue; both publish only an opaque visual key.
    function rejectionGeometry() {
        var key = root.rejectionVisual.visualKey
        var geometry = root.cardGeometry[key]
        if (geometry !== undefined) {
            return geometry
        }
        for (var i = 0; i < root.captionCues.length; i++) {
            if (root.captionCues[i].cueKey === key) {
                return root.captionCueGeometry(key, root.captionCues[i])
            }
        }
        return { x: 0, y: 0, width: 1, height: 1 }
    }

    function captionCuePointerFor(cueKey) {        return root.captionCuePointer.visualKey === cueKey
            ? root.captionCuePointer
            : null
    }

    function captionCueGeometry(cueKey, fallback) {
        var drag = root.captionCueDrag
        if (drag.visualKey === cueKey) {
            return drag
        }
        return fallback
    }

    function captionCueSummary() {
        var values = []
        for (var i = 0; i < root.captionCues.length; i++) {
            var cue = root.captionCues[i]
            values.push(
                cue.cueKey
                    + ":" + (cue.selected ? "selected" : "idle")
                    + ":" + (cue.locked ? "locked" : "editable")
                    + ":" + cue.x
                    + ":" + cue.width
            )
        }
        return values.join("|")
    }

    function dragSummary() {        var values = []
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
            var twoSided = samples.layout !== undefined
                && samples.layout === "full"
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
        width: root.projectionViewport.width
        height: root.projectionViewport.height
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
                    + root.projectionViewport.framingInsetX
                    - root.projectionViewport.scrollX
                y: 0
                width: Math.max(
                    0,
                    root.projection.ruler.geometry.width
                        - root.timelineGutterWidth
                )
                    * root.projectionViewport.scaleX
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
                        * root.projectionViewport.scaleX
                    height: root.projection.ruler.geometry.height
                    color: root.themeColor(root.projection.ruler.themeToken)
                    z: root.projection.ruler.layerZ
                }

                Repeater {
                    objectName: "timelineRulerTicks"
                    model: root.projectionTicks
                    delegate: Item {
                        required property var modelData
                        required property int index
                        x: modelData.geometry.x
                            * root.projectionViewport.scaleX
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
                        x: contentX * root.projectionViewport.scaleX - width / 2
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
                            / root.projectionViewport.scaleX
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
                visible: !root.renderedScrubPlayheadActive
                x: {
                    var exactX = root.timelineGutterWidth
                        + root.projectionViewport.framingInsetX
                        - root.projectionViewport.scrollX
                        + (
                            root.projectionPlayhead.handle.x
                            + root.projectionPlayhead.handle.width / 2
                        ) * root.projectionViewport.scaleX
                        - width / 2
                    return Math.max(
                        0,
                        Math.min(parent.width - width, exactX)
                    )
                }
                y: root.projectionPlayhead.handle.y
                width: Math.max(1, root.projectionPlayhead.handle.width)
                height: root.projectionPlayhead.handle.height
                radius: 2
                color: root.themeColor(root.projectionPlayhead.themeToken)
                z: root.projectionPlayhead.layerZ + 3
            }

            Rectangle {
                objectName: "timelinePlayheadRulerStem"
                visible: !root.renderedScrubPlayheadActive
                x: {
                    var exactX = root.timelineGutterWidth
                        + root.projectionViewport.framingInsetX
                        - root.projectionViewport.scrollX
                        + root.projectionPlayhead.line.x * root.projectionViewport.scaleX
                    return exactX
                }
                y: root.projectionPlayhead.handle.height
                width: Math.max(1, root.projectionPlayhead.line.width)
                height: Math.max(
                    0,
                    root.projection.ruler.geometry.height - root.projectionPlayhead.handle.height
                )
                color: root.themeColor(root.projectionPlayhead.themeToken)
                z: root.projectionPlayhead.layerZ + 3
            }

            Rectangle {
                objectName: "timelineScrubPlayheadHandle"
                visible: root.renderedScrubPlayheadActive
                x: {
                    var exactX = root.timelineGutterWidth
                        + root.projectionViewport.framingInsetX
                        - root.projectionViewport.scrollX
                        + root.scrubPlayhead.sceneX
                            * root.projectionViewport.scaleX
                        - width / 2
                    return Math.max(
                        0,
                        Math.min(parent.width - width, exactX)
                    )
                }
                y: root.projectionPlayhead.handle.y
                width: Math.max(1, root.projectionPlayhead.handle.width)
                height: root.projectionPlayhead.handle.height
                radius: 2
                color: root.themeColor(root.scrubPlayhead.themeToken)
                z: root.projectionPlayhead.layerZ + 4
            }

            Rectangle {
                objectName: "timelineScrubPlayheadRulerStem"
                visible: root.renderedScrubPlayheadActive
                x: root.timelineGutterWidth
                    + root.projectionViewport.framingInsetX
                    - root.projectionViewport.scrollX
                    + root.scrubPlayhead.sceneX
                        * root.projectionViewport.scaleX
                y: root.projectionPlayhead.handle.height
                width: Math.max(1, root.projectionPlayhead.line.width)
                height: Math.max(
                    0,
                    root.projection.ruler.geometry.height
                        - root.projectionPlayhead.handle.height
                )
                color: root.themeColor(root.scrubPlayhead.themeToken)
                z: root.projectionPlayhead.layerZ + 4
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
                    + root.projectionViewport.framingInsetX
                    - root.projectionViewport.scrollX
                y: -root.projectionViewport.scrollY
                width: Math.max(
                    1,
                    root.projection.ruler.geometry.width
                        - root.timelineGutterWidth
                ) * root.projectionViewport.scaleX
                height: Math.max(
                    0,
                    root.projection.contentHeight
                        - root.projection.ruler.geometry.height
                )
                z: 10

            // ``TE-REQ-156``: the reserved band above the video band. It owns
            // real scene space (every lane starts below it), so the entry never
            // depends on leftover canvas, scrolls with the Track stack and is
            // reachable at any zoom. It is not a Track: dropping a
            // video-bearing Asset here creates one new topmost video Track.
            Rectangle {
                id: newTrackBand
                objectName: "timelineNewTrackBand"
                readonly property var zone: root.projection.newTrackZone || ({})
                readonly property bool bandPresent:
                    (zone.height || 0) > 0
                readonly property bool dragOver:
                    root.mediaDragVisual.videoBandTop === true
                readonly property bool dragAccepted:
                    dragOver && root.mediaDragVisual.valid === true
                visible: newTrackBand.bandPresent
                x: 0
                y: (zone.y || 0) - root.projection.ruler.geometry.height
                width: Math.max(
                    1,
                    (root.projection.contentWidth || 0)
                        * root.projectionViewport.scaleX
                )
                height: newTrackBand.bandPresent ? zone.height : 0
                color: newTrackBand.dragOver
                    ? root.themeColor(
                        newTrackBand.dragAccepted ? "playhead" : "error"
                    )
                    : root.themeColor("timeline_background")
                opacity: newTrackBand.dragOver ? 0.16 : 0.6
                z: 1

                // The band is a quiet slot in normal state; the hairline
                // separators keep it readable as its own row without looking
                // like a Track with content.
                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: 1
                    color: root.themeColor("divider")
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: root.themeColor("divider")
                }
            }

            Repeater {
                objectName: "timelineTrackLanes"
                model: root.projection.tracks
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    objectName: "timelineTrackLane-" + modelData.visualKey
                    x: modelData.geometry.x * root.projectionViewport.scaleX
                    y: modelData.geometry.y
                        - root.projection.ruler.geometry.height
                    width: Math.max(
                        1,
                        modelData.geometry.width
                            - root.timelineGutterWidth
                    ) * root.projectionViewport.scaleX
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
                    property real cardScale: root.projectionViewport.scaleX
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
                    // A card that owns any Audio Element reserves the upper
                    // filmstrip band and the fixed lower band for every Audio
                    // Element; a card without audio (video-only, or video plus
                    // subtitles) uses the whole card for the filmstrip.
                    readonly property real filmstripRegionHeight:
                        card.visual.role === "video"
                            && card.visual.hasAudio === true
                            ? Math.round(card.height * 0.65)
                            : card.height
                    property string pointerEdge: pointerState === null
                        ? ""
                        : (pointerState.edge || "")
                    readonly property var movePreview:
                        root.cardMovePreview[cardKey] || null
                    readonly property bool magneticSourceHidden:
                        root.magneticSourceHidden(cardKey)
                    x: (geometry.x
                        + (movePreview ? movePreview.x : 0)) * cardScale
                    y: geometry.y + (movePreview ? movePreview.y : 0)
                        - root.projection.ruler.geometry.height
                    opacity: card.magneticSourceHidden ? 0 : 1
                    // A magnetic give-way moves the real card to its final
                    // position with a short OutCubic settle. The dragged ghost
                    // still follows the pointer directly, so it never lags.
                    Behavior on x {
                        enabled: card.movePreview !== null
                        NumberAnimation {
                            duration: 160
                            easing.type: Easing.OutCubic
                        }
                    }
                    Behavior on y {
                        enabled: card.movePreview !== null
                        NumberAnimation {
                            duration: 160
                            easing.type: Easing.OutCubic
                        }
                    }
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
                        opacity: card.magneticSourceHidden ? 0 : 1
                    }
                    Rectangle {
                        id: filmstripLayer
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: card.filmstripRegionHeight
                        clip: true
                        visible: card.filmstripSamples !== null
                            && card.filmstripSamples.sampleCount > 0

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
                                        || sampleState === "preview"
                                    source: visible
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
                                        && sampleState !== "preview"
                                    color: "transparent"
                                    opacity: sampleState === "failed" ? 0.9 : 0.3
                                    border.width: 1
                                    border.color: sampleState === "failed"
                                        ? root.themeColor("error")
                                        : root.themeColor("border")
                                }

                                Rectangle {
                                    objectName: "timelineFilmstripPreviewMarker"
                                    anchors.right: parent.right
                                    anchors.bottom: parent.bottom
                                    width: 6
                                    height: 6
                                    radius: 3
                                    visible: sampleState === "preview"
                                    color: root.themeColor("accent")
                                }
                            }
                        }
                    }

                    // One card can own several Audio Elements. Each Element is
                    // its own stable lane drawn inside the card's fixed
                    // waveform region: an audio-only card uses the whole card,
                    // a card that owns a Video Element uses the fixed lower
                    // band below the filmstrip. Lanes stay part of the single
                    // card and never become separate hit/selection owners. The
                    // same stored min/max serves either the two-sided
                    // (audio-only) or single-sided (video card) rule, so
                    // Detach/Undo never re-decodes media.
                    Item {
                        id: waveformLayer
                        objectName: "timelineWaveformLayer"
                        anchors.fill: parent
                        clip: true
                        visible: card.waveformSamples !== null
                            && card.waveformSamples.sampleCount > 0
                        readonly property int laneCount: card.waveformSamples === null
                            ? 1
                            : Math.max(1, card.waveformSamples.laneCount)
                        readonly property bool fullLayout: card.waveformSamples !== null
                            && card.waveformSamples.layout === "full"
                        readonly property bool compactMode: card.waveformSamples !== null
                            && card.waveformSamples.mode === "compact"
                        readonly property real waveRegionY: fullLayout
                            ? 0
                            : card.filmstripRegionHeight
                        readonly property real waveRegionHeight: fullLayout
                            ? card.height
                            : Math.max(1, card.height - card.filmstripRegionHeight)
                        readonly property real laneHeight: waveRegionHeight
                            / Math.max(1, laneCount)
                        // Lane-0 compatibility aliases for the single-lane
                        // diagnostic/projection tests; multi-lane consumers use
                        // the per-sample lane geometry below.
                        readonly property bool twoSided: fullLayout
                        readonly property real baselineY: fullLayout
                            ? waveRegionY + laneHeight / 2
                            : waveRegionY + laneHeight - 2
                        // Keep each lane's silence baseline inside the 1-2px
                        // card border overlay (z 50) so a genuine zero peak
                        // stays visible instead of being clipped or overdrawn.

                        Repeater {
                            objectName: "timelineWaveformBaselines"
                            model: waveformLayer.laneCount
                            delegate: Rectangle {
                                required property int index
                                objectName: "timelineWaveformBaseline"
                                x: 0
                                width: waveformLayer.width
                                height: 1
                                y: waveformLayer.waveRegionY
                                    + (index + 1) * waveformLayer.laneHeight
                                        - (waveformLayer.fullLayout ? 1 : 2)
                                color: root.themeColor("waveform")
                                opacity: 0.5
                            }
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
                                required property int sampleLaneIndex
                                required property int sampleLaneCount
                                required property int index
                                objectName: "timelineWaveformSample"
                                readonly property real laneTop:
                                    waveformLayer.waveRegionY
                                        + sampleLaneIndex * waveformLayer.laneHeight
                                readonly property real laneBottom: laneTop
                                    + waveformLayer.laneHeight
                                readonly property real baselineY:
                                    waveformLayer.fullLayout
                                        ? laneTop + waveformLayer.laneHeight / 2
                                        : laneBottom - 1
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
                                readonly property real halfHeight: Math.max(
                                    1, waveformLayer.laneHeight / 2
                                )
                                readonly property real singleSidedMaxHeight:
                                    Math.max(1, waveformLayer.laneHeight - 2)
                                property real peakHeight: Math.max(
                                    1,
                                    peakAmplitude * singleSidedMaxHeight
                                )
                                property real twoSidedHeight: Math.max(
                                    1,
                                    (highAmplitude - lowAmplitude) * halfHeight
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
                                    : (waveformLayer.fullLayout
                                        ? twoSidedHeight
                                        : peakHeight)
                                y: sampleState !== "ready"
                                    ? baselineY - 1
                                    : (waveformLayer.fullLayout
                                        ? baselineY
                                            - highAmplitude * halfHeight
                                        : baselineY - peakHeight)
                                color: sampleState === "failed"
                                    ? root.themeColor("error")
                                    : (sampleState === "ready"
                                        ? root.themeColor("waveform")
                                        : root.themeColor("text_secondary"))
                                opacity: sampleState === "ready"
                                    ? (waveformLayer.fullLayout ? 0.9 : 0.85)
                                    : (sampleState === "failed" ? 0.7 : 0.6)
                            }
                        }

                        Text {
                            objectName: "timelineWaveformLaneCount"
                            visible: waveformLayer.compactMode
                            x: Math.max(4, waveformLayer.width - width - 4)
                            y: Math.max(
                                waveformLayer.waveRegionY,
                                waveformLayer.waveRegionY
                                    + waveformLayer.waveRegionHeight
                                    - height - 1
                            )
                            text: qsTr("%1 audio").arg(waveformLayer.laneCount)
                            color: root.themeColor("text_primary")
                            font.pixelSize: 9
                            elide: Text.ElideRight
                        }
                    }

                    // Clip volume lines: one per Audio Element lane. Each line
                    // presents exactly that Element's persisted level on a
                    // fader taper; the Track level stays its own mixer control.
                    // The leaf only draws the accepted value or the in-flight
                    // candidate published by the adapter's drag gesture.
                    Repeater {
                        objectName: "timelineCardVolumeLines"
                        model: card.visual.audioLevels || []
                        delegate: Item {
                            id: volumeLine
                            required property var modelData
                            required property int index
                            readonly property var levelPointer:
                                root.audioLevelPointer
                            readonly property bool active:
                                levelPointer.elementKey !== undefined
                                && levelPointer.elementKey
                                    === modelData.elementKey
                            readonly property real position:
                                active && levelPointer.position !== undefined
                                    ? levelPointer.position
                                    : modelData.position
                            objectName: "timelineCardVolumeLine-"
                                + modelData.elementKey
                            x: 0
                            y: modelData.laneTop + modelData.laneHeight
                                * (1.0 - position)
                            width: card.width
                            height: 2
                            z: 40

                            // A one-pixel dark shadow keeps the line readable
                            // over bright filmstrip pixels, like the wave it
                            // sits on.
                            Rectangle {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.topMargin: 1
                                height: 1
                                color: root.themeColor("timeline_background")
                                opacity: 0.65
                            }

                            Rectangle {
                                objectName: "timelineCardVolumeLineStroke"
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                height: active ? 2 : 1
                                color: root.themeColor(
                                    modelData.muted
                                        ? "text_disabled"
                                        : "text_primary"
                                )
                                opacity: active ? 1.0 : 0.9
                            }

                            Rectangle {
                                objectName: "timelineCardVolumeHandle"
                                visible: active
                                x: Math.max(
                                    0,
                                    Math.min(
                                        card.width - 7,
                                        (levelPointer.pointerX || 0) - 3
                                    )
                                )
                                y: -3
                                width: 7
                                height: 7
                                radius: 3.5
                                color: root.themeColor("text_primary")
                                border.width: 1
                                border.color:
                                    root.themeColor("timeline_background")
                            }

                            Rectangle {
                                objectName: "timelineCardVolumeTip"
                                visible: active
                                    && levelPointer.pressed === true
                                x: Math.max(
                                    2,
                                    Math.min(
                                        Math.max(
                                            2,
                                            card.width
                                                - volumeTipLabel.implicitWidth
                                                - 14
                                        ),
                                        (levelPointer.pointerX || 0) + 10
                                    )
                                )
                                y: -22
                                width: volumeTipLabel.implicitWidth + 12
                                height: 18
                                radius: 2
                                color: root.themeColor("elevated_surface")
                                border.width: 1
                                border.color: root.themeColor("border")
                                z: 80

                                Text {
                                    id: volumeTipLabel
                                    objectName: "timelineCardVolumeTipLabel"
                                    anchors.centerIn: parent
                                    text: levelPointer.tipText || ""
                                    color: root.themeColor("text_primary")
                                    font.pixelSize: 10
                                }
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
                            ? root.themeColor("accent_violet")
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

            // Caption Track cues: one rectangle per projected cue, inside that
            // track's lane. Geometry, label, selection and lock all come from
            // the accepted envelope; the only presentation-only input is the
            // in-flight drag rectangle the adapter publishes while the pointer
            // is down, which is dropped on cancel so the cue snaps back to the
            // accepted geometry.
            Repeater {
                objectName: "timelineCaptionCues"
                model: root.captionCues
                delegate: Rectangle {
                    id: captionCue
                    required property var modelData
                    required property int index
                    readonly property var pointer: root.captionCuePointerFor(
                        modelData.cueKey
                    )
                    readonly property var geometry: root.captionCueGeometry(
                        modelData.cueKey, modelData
                    )
                    readonly property bool selected: modelData.selected === true
                    readonly property bool locked: modelData.locked === true
                    readonly property string pointerEdge: pointer === null
                        ? ""
                        : (pointer.edge || "")
                    readonly property bool pointerPressed: pointer !== null
                        && pointer.pressed === true
                    readonly property bool hovered: pointer !== null
                        && pointer.pressed !== true
                    // A placed transition is a Timeline-owned seam object, not
                    // a second media Clip: it hatches the covered Clip body,
                    // keeps the Clip name readable above it and shows its own
                    // name in a chip instead of pretending to be a Clip.
                    readonly property bool isTransition:
                        modelData.kind === "transition"
                    // A Clip-owned effect bar reports the effect's own active
                    // range, so it stays translucent over real frames while its
                    // label keeps a text outline instead of hiding the picture.
                    readonly property bool isEffect:
                        modelData.kind === "clip_effect"
                    objectName: "timelineCaptionCue-" + modelData.cueKey
                    x: captionCue.geometry.x
                        * root.projectionViewport.scaleX
                    y: captionCue.geometry.y
                        - root.projection.ruler.geometry.height
                    width: Math.max(
                        1,
                        captionCue.geometry.width
                            * root.projectionViewport.scaleX
                    )
                    height: Math.max(1, captionCue.geometry.height)
                    z: modelData.layerZ
                    // The reference block reads as one family for every
                    // transition kind: a light wash, a fine diagonal texture, a
                    // white seam glyph and a white rounded outline that becomes
                    // solid and 2 px when the block is pointed at or selected.
                    readonly property color transitionBorder:
                        captionCue.selected || captionCue.hovered
                            ? root.themeColor("text_primary")
                            : root.themeColor("text_secondary")
                    // Marker, label and duration chip are pure functions of the
                    // drawn size, so zooming from a 1-frame seam to a readable
                    // block re-derives them without a new projection.
                    readonly property bool transitionWide: width >= 30
                    readonly property bool transitionNarrow: width >= 7
                    readonly property bool transitionDurationFits:
                        width >= 110 && height >= 24
                    // The glyph grows with the block: the reference symbol is
                    // clearly larger than a 1 s seam at the default density.
                    readonly property real transitionGlyphHeight:
                        width >= 90 ? 16
                        : width >= 44 ? 12
                        : width >= 18 ? 8
                        : Math.max(4, width * 0.62)
                    readonly property bool transitionEmphasis:
                        hovered || selected
                    readonly property bool transitionDurationVisible:
                        captionCue.isTransition
                        && captionCue.transitionEmphasis
                        && captionCue.transitionDurationFits


                    Rectangle {
                        id: captionCueBody
                        anchors.fill: parent
                        radius: captionCue.isTransition ? 4 : 2
                        // A placed transition is a light seam wash: the covered
                        // frames stay recognizable underneath instead of a dark
                        // scrim, and the hatch plus border carry the identity.
                        // Other overlays stay opaque chips.
                        color: captionCue.isTransition
                            ? root.themeColor("text_primary")
                            : root.themeColor(modelData.themeToken)
                        opacity: captionCue.locked
                            ? 0.55
                            : (captionCue.isTransition
                                ? (captionCue.transitionEmphasis ? 0.20 : 0.14)
                                : (captionCue.isEffect ? 0.62 : 0.85))
                    }

                    OverlayHatch {
                        objectName: "timelineTransitionHatch"
                        anchors.fill: parent
                        visible: captionCue.isTransition
                        stripeToken: "timeline_background"
                        stripeOpacity: captionCue.transitionEmphasis ? 0.30 : 0.24
                    }

                    // The border is its own item so hover/selection never fade
                    // together with the seam wash behind it.
                    Rectangle {
                        objectName: "timelineCaptionCueBorder-"
                            + modelData.cueKey
                        anchors.fill: parent
                        radius: captionCueBody.radius
                        color: "transparent"
                        border.width: captionCue.isTransition
                            ? (captionCue.transitionEmphasis ? 2 : 1)
                            : (captionCue.selected ? 2 : 1)
                        border.color: captionCue.isTransition
                            ? captionCue.transitionBorder
                            : (captionCue.selected
                                ? root.themeColor("accent_violet")
                                : root.themeColor("border"))
                    }

                    // The outline is part of the glyph itself, so the white
                    // symbol stays readable over both bright and dark frames.
                    TransitionSeamMarker {
                        objectName: "timelineTransitionSeamMarker"
                        visible: captionCue.isTransition
                            && captionCue.transitionNarrow
                        anchors.centerIn: parent
                        markerColor: root.themeColor("text_primary")
                        // A glyph on a sliver narrower than the symbol itself
                        // must not spill outside the honest block width, so the
                        // outline is dropped there and the fill is capped.
                        outlineColor: "#B3000000"
                        outlineWidth: captionCue.width >= 18 ? 1.6 : 0
                        markerHeight: captionCue.transitionGlyphHeight
                    }

                    // The exact persisted duration is the only in-block text, so
                    // it can never collide with the centred glyph. A placed
                    // transition never repeats its name inside the block: the
                    // Editor names it in the Inspector and the glyph is its
                    // Timeline identity.
                    Text {
                        id: transitionDurationLabel
                        objectName: "timelineTransitionDurationLabel"
                        visible: captionCue.transitionDurationVisible
                        anchors.right: parent.right
                        anchors.rightMargin: 4
                        y: 2
                        text: modelData.durationLabel || ""
                        color: root.themeColor("text_primary")
                        font.pixelSize: 9
                        font.bold: true
                        style: Text.Outline
                        styleColor: "#CC000000"
                        z: 4
                    }

                    Text {
                        objectName: "timelineCaptionCueLabel-"
                            + modelData.cueKey
                        // A placed transition owns its name through the chip
                        // above, so the general label never paints it twice.
                        visible: !captionCue.isTransition
                        x: 4
                        y: 0
                        width: Math.max(1, captionCue.width - 8)
                        height: captionCue.height
                        verticalAlignment: Text.AlignVCenter
                        text: root.localizedProjectionLabel(
                            modelData.label || ""
                        )
                        color: root.themeColor("text_primary")
                        font.pixelSize: 10
                        // An effect bar stays translucent so real frames show
                        // through, which needs the same outline as the chip.
                        style: captionCue.isEffect ? Text.Outline : Text.Normal
                        styleColor: "#CC000000"
                        elide: Text.ElideRight
                    }

                    // The visible grips appear while a gesture is pressed and,
                    // for a placed transition, on hover/selection. The adapter
                    // reaches out by this bar's half width so every visible grip
                    // pixel is that border's trim target; the reach never widens
                    // the drawn rectangle and never resolves to a body move.
                    // A placed transition keeps both ends visible on
                    // hover/selection so the duration is discoverable.
                    Rectangle {
                        objectName: "timelineCaptionCueGripStart"
                        visible: captionCue.pointerPressed
                            || (captionCue.isTransition
                                && (captionCue.hovered || captionCue.selected))
                        x: -2
                        y: 2
                        width: 4
                        height: Math.max(1, captionCue.height - 4)
                        radius: 1
                        color: captionCue.pointerEdge === "trim_start"
                            ? root.themeColor("accent_violet")
                            : root.themeColor("text_primary")
                    }

                    Rectangle {
                        objectName: "timelineCaptionCueGripEnd"
                        visible: captionCue.pointerPressed
                            || (captionCue.isTransition
                                && (captionCue.hovered || captionCue.selected))
                        x: captionCue.width - 2
                        y: 2
                        width: 4
                        height: Math.max(1, captionCue.height - 4)
                        radius: 1
                        color: captionCue.pointerEdge === "trim_end"
                            ? root.themeColor("accent_violet")
                            : root.themeColor("text_primary")
                    }
                }
            }

            Repeater {
                objectName: "timelineMoveOverlays"
                model: root.projection.dragOverlay
                delegate: Item {
                    id: moveGhost
                    required property var modelData
                    x: modelData.geometry.x * root.projectionViewport.scaleX
                    y: modelData.geometry.y
                        - root.projection.ruler.geometry.height
                    width: Math.max(1, modelData.geometry.width * root.projectionViewport.scaleX)
                    height: Math.max(1, modelData.geometry.height)
                    z: modelData.layerZ
                    // The dragged ghost follows the pointer directly so it
                    // never lags the cursor. A magnetic give-way is drawn by
                    // moving the real displaced card (``cardMovePreview``),
                    // not by a second translucent overlay here.
                    DragFeedbackCard {
                        anchors.fill: parent
                        fillToken: "text_primary"
                        color: moveGhost.modelData.mode === "move"
                            ? root.themeColor(fillToken)
                            : root.dragOverlayColor(moveGhost.modelData.mode)
                        border.width: moveGhost.modelData.mode === "move" ? 1 : 2
                        border.color: moveGhost.modelData.mode === "move"
                            ? root.themeColor("text_primary")
                            : root.dragOverlayColor(moveGhost.modelData.mode)
                    }
                }
            }

            Repeater {
                objectName: "timelineDragPlacementPreviews"
                model: root.dragPlacementPreview
                delegate: Rectangle {
                    required property var modelData
                    objectName: "timelineDragPlacement-" + modelData.visualKey
                    x: modelData.x * root.projectionViewport.scaleX
                    y: modelData.y - root.projection.ruler.geometry.height
                    width: Math.max(
                        1, modelData.width * root.projectionViewport.scaleX
                    )
                    height: Math.max(1, modelData.height)
                    z: 26
                    color: "transparent"
                    border.width: 2
                    border.color: root.themeColor("playhead")
                    Text {
                        objectName: "timelineDragNewTrackHint"
                        visible: parent.modelData.newTrack
                        anchors.left: parent.left
                        anchors.bottom: parent.top
                        color: root.themeColor("text_primary")
                        text: parent.modelData.emptyTimeline === true
                            ? qsTr("New track") : qsTr("New media track")
                    }
                    Text {
                        anchors.left: parent.left
                        anchors.top: parent.bottom
                        text: parent.modelData.timeLabel || ""
                        color: root.themeColor("text_secondary")
                        font.pixelSize: 9
                    }
                }
            }

            Rectangle {
                objectName: "timelineBladeRazor"
                visible: root.bladeVisual.active === true
                x: (root.bladeVisual.active === true
                    ? root.bladeVisual.x
                    : 0) * root.projectionViewport.scaleX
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

            DragFeedbackCard {
                id: placementGhost
                objectName: "timelinePlacementGhost"
                readonly property bool ghostActive:
                    root.mediaDragVisual.active === true
                readonly property bool ghostValid:
                    root.mediaDragVisual.valid === true
                readonly property bool ghostLinked:
                    root.mediaDragVisual.linked === true
                readonly property string ghostThemeToken:
                    root.mediaDragVisual.themeToken || ""
                visible: placementGhost.ghostActive
                x: (placementGhost.ghostActive === true
                    ? root.mediaDragVisual.x
                    : 0) * root.projectionViewport.scaleX
                y: (placementGhost.ghostActive === true
                    ? root.mediaDragVisual.y
                    : 0) - root.projection.ruler.geometry.height
                width: Math.max(
                    1,
                    (placementGhost.ghostActive === true
                        ? root.mediaDragVisual.width
                        : 1) * root.projectionViewport.scaleX
                )
                height: Math.max(
                    1,
                    placementGhost.ghostActive === true
                        ? root.mediaDragVisual.height
                        : 1
                )
                clip: true
                valid: ghostValid
                fillToken: ghostThemeToken || "video_clip"
                z: 9500

                Text {
                    objectName: "timelinePlacementGhostLabel"
                    x: 8
                    y: 5
                    width: Math.max(1, parent.width - 16)
                    text: root.localizedProjectionLabel(
                        root.mediaDragVisual.label || ""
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
            }


            Rectangle {
                visible: root.rejectionVisual.visualKey !== undefined
                    && root.rejectionVisual.visualKey !== ""
                    && root.rejectionVisual.visualKey !== null
                x: root.rejectionGeometry().x
                    * root.projectionViewport.scaleX
                y: root.rejectionGeometry().y
                    - root.projection.ruler.geometry.height
                width: Math.max(
                    1,
                    root.rejectionGeometry().width
                        * root.projectionViewport.scaleX
                )
                height: Math.max(1, root.rejectionGeometry().height)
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
                    visible: !root.renderedScrubPlayheadActive
                    x: root.projectionViewport.framingInsetX
                        - root.projectionViewport.scrollX
                        + root.projectionPlayhead.line.x * root.projectionViewport.scaleX
                    y: 0
                    width: Math.max(1, root.projectionPlayhead.line.width)
                    height: parent.height
                    color: root.themeColor(root.projectionPlayhead.themeToken)
                    z: root.projectionPlayhead.layerZ
                }

                Rectangle {
                    objectName: "timelineScrubPlayheadLine"
                    visible: root.renderedScrubPlayheadActive
                    x: root.projectionViewport.framingInsetX
                        - root.projectionViewport.scrollX
                        + root.scrubPlayhead.sceneX
                            * root.projectionViewport.scaleX
                    y: 0
                    width: Math.max(1, root.projectionPlayhead.line.width)
                    height: parent.height
                    color: root.themeColor(root.scrubPlayhead.themeToken)
                    z: root.projectionPlayhead.layerZ + 1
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
                    y: -root.projectionViewport.scrollY
                    width: parent.width
                    height: Math.max(
                        0,
                        root.projection.contentHeight
                            - root.projection.ruler.geometry.height
                    )

                    // The band's own head makes the entry discoverable as a
                    // labelled row (TE-REQ-156) and stays inside the fixed
                    // gutter, so it never scrolls out horizontally.
                    Rectangle {
                        id: newTrackBandHeader
                        objectName: "timelineNewTrackHeader"
                        readonly property var zone:
                            root.projection.newTrackZone || ({})
                        visible: (zone.height || 0) > 0
                        x: 0
                        y: (zone.y || 0)
                            - root.projection.ruler.geometry.height
                        width: root.timelineGutterWidth
                        height: newTrackBandHeader.visible ? zone.height : 0
                        color: root.themeColor("timeline_background")
                        border.width: 1
                        border.color: root.themeColor("divider")

                        Text {
                            objectName: "timelineNewTrackHeaderLabel"
                            x: 8
                            y: 0
                            width: Math.max(1, parent.width - 16)
                            height: parent.height
                            text: qsTr("New media track")
                            color: root.themeColor("text_secondary")
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            verticalAlignment: Text.AlignVCenter
                            Accessible.name: qsTr("New media track")
                            Accessible.role: Accessible.StaticText
                        }
                    }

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
                                width: Math.max(1, parent.width - 44)
                                height: 20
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

                            Image {
                                objectName: "timelineTrackMuteIndicator-"
                                    + modelData.visualKey
                                visible: modelData.muted === true
                                x: 8
                                y: 24
                                width: 13
                                height: 13
                                source: root.workspaceIconSource("mute", "error")
                                fillMode: Image.PreserveAspectFit
                                smooth: true
                                Accessible.name: qsTr("Audio track muted")
                                Accessible.role: Accessible.StaticText
                            }

                            Image {
                                objectName: "timelineTrackSoloIndicator-"
                                    + modelData.visualKey
                                visible: modelData.soloed === true
                                x: 24
                                y: 24
                                width: 13
                                height: 13
                                source: root.workspaceIconSource("solo", "success")
                                fillMode: Image.PreserveAspectFit
                                smooth: true
                                Accessible.name: qsTr("Audio track soloed")
                                Accessible.role: Accessible.StaticText
                            }

                            Text {
                                objectName: "timelineTrackSoloFilteredIndicator-"
                                    + modelData.visualKey
                                visible: modelData.audioSoloFiltered === true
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
                                // Every MEDIA Track has its own session-only
                                // magnetic switch; Subtitle Tracks do not show
                                // it. QML only reads the opaque projection and
                                // never scans Core.
                                visible: trackHeader.modelData.trackKind === "media"
                                property bool magneticActive:
                                    root.magneticDisabledTracks[
                                        trackHeader.modelData.visualKey
                                    ] !== true
                                property string accessibleName:
                                    magneticActive
                                    ? qsTr("Disable magnetic track")
                                    : qsTr("Enable magnetic track")
                                property string tooltipText:
                                    magneticActive
                                    ? qsTr("Magnetic track: On. Dropped clips insert and push later content.")
                                    : qsTr("Magnetic track: Off. Dropped clips keep exact times and collide.")
                                x: parent.width - 82
                                y: parent.height - 26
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

                                Image {
                                    anchors.centerIn: parent
                                    width: 15
                                    height: 15
                                    source: root.workspaceIconSource(
                                        "magnet",
                                        trackMagneticButton.magneticActive
                                            ? "accent_violet"
                                            : "text_secondary"
                                    )
                                    opacity: trackMagneticButton.magneticActive
                                        ? 1 : 0.6
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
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
                                x: parent.width - 56
                                y: parent.height - 26
                                width: 22
                                height: 22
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

                                Image {
                                    anchors.centerIn: parent
                                    width: 15
                                    height: 15
                                    source: root.workspaceIconSource(
                                        "sync_lock",
                                        trackHeader.modelData.syncLocked
                                            ? "success"
                                            : "text_secondary"
                                    )
                                    opacity: trackHeader.modelData.syncLocked
                                        ? 1 : 0.6
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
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
                                x: parent.width - 30
                                y: parent.height - 26
                                width: 22
                                height: 22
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

                                Image {
                                    anchors.centerIn: parent
                                    width: 15
                                    height: 15
                                    source: root.workspaceIconSource(
                                        trackHeader.modelData.locked
                                            ? "lock"
                                            : "unlock",
                                        trackHeader.modelData.locked
                                            ? "accent_violet"
                                            : "text_secondary"
                                    )
                                    opacity: trackHeader.modelData.locked
                                        ? 1 : 0.6
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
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

                                Image {
                                    anchors.centerIn: parent
                                    width: 15
                                    height: 15
                                    source: root.workspaceIconSource(
                                        "track_menu",
                                        "text_primary"
                                    )
                                    fillMode: Image.PreserveAspectFit
                                    smooth: true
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
                + root.projectionViewport.framingInsetX
                - root.projectionViewport.scrollX
                + (root.snapFeedback.x || 0)
                    * root.projectionViewport.scaleX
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
            root.markerActionRows.length * 29 + 2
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
            contentHeight: root.markerActionRows.length * 29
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
                    model: root.markerActionRows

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
