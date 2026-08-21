import QtQuick 2.15

Item {
    id: root
    objectName: "syntheticTimelineProjection"
    property var projection: ({
        targetLabel: "GENERATION 0",
        modeLabel: "PRIVATE SPIKE",
        header: { x: 0, y: 0, width: 0, height: 0 },
        title: { x: 0, y: 0 },
        targetLabelPosition: { x: 0, y: 0 },
        verticalGuides: [],
        horizontalGuides: [],
        items: [],
        hover: { visible: false, x: 0, y: 0, width: 0, height: 0 },
        drag: { visible: false, x: 0, y: 0, width: 0, height: 0 }
    })
    Rectangle {
        anchors.fill: parent
        color: "#121820"
    }

    Rectangle {
        x: root.projection.header.x
        y: root.projection.header.y
        width: root.projection.header.width
        height: root.projection.header.height
        color: "#1b2530"
    }

    Text {
        x: root.projection.title.x
        y: root.projection.title.y
        text: root.projection.modeLabel
        color: "#cbd5e1"
        font.pixelSize: 14
    }

    Text {
        x: root.projection.targetLabelPosition.x
        y: root.projection.targetLabelPosition.y
        text: root.projection.targetLabel
        color: "#8f9baa"
        font.pixelSize: 10
    }

    Repeater {
        model: root.projection.verticalGuides
        delegate: Rectangle {
            x: modelData.x
            y: modelData.y
            width: modelData.width
            height: modelData.height
            color: modelData.color
            opacity: 0.8
        }
    }

    Repeater {
        model: root.projection.horizontalGuides
        delegate: Rectangle {
            x: modelData.x
            y: modelData.y
            width: modelData.width
            height: modelData.height
            color: modelData.color
        }
    }

    Repeater {
        model: root.projection.items
        delegate: Rectangle {
            x: modelData.x
            y: modelData.y
            width: modelData.width
            height: modelData.height
            radius: 2
            color: modelData.color
            border.width: 1
            border.color: modelData.focused ? "#f5f7fa" : "#0a0e12"
            opacity: 0.92

            Text {
                anchors.centerIn: parent
                text: modelData.identity + " / " + modelData.label
                color: "#f4f6f8"
                font.pixelSize: 11
            }
        }
    }

    Rectangle {
        visible: root.projection.hover.visible
        x: root.projection.hover.x
        y: root.projection.hover.y
        width: root.projection.hover.width
        height: root.projection.hover.height
        color: "#e5c07b"
        opacity: 0.8
    }

    Rectangle {
        visible: root.projection.drag.visible
        x: root.projection.drag.x
        y: root.projection.drag.y
        width: root.projection.drag.width
        height: root.projection.drag.height
        color: "#e06c75"
    }
}
