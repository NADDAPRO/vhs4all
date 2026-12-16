import QtQuick

// Three giant tiles. Left/Right move, OK picks.
Item {
    id: root
    property var theme
    property int current: 0
    signal chosen(string what)

    readonly property var tiles: [
        { key: "movies", label: "Home\nMovies", icon: "🎞" },
        { key: "photos", label: "Photos", icon: "🖼" },
        { key: "tv",     label: "Back to\nTV",  icon: "📺" }
    ]

    function handle(a) {
        if (a === "left") current = Math.max(0, current - 1)
        else if (a === "right") current = Math.min(tiles.length - 1, current + 1)
        else if (a === "ok") chosen(tiles[current].key)
        else if (a === "back") current = 0
    }

    Text { textFormat: Text.PlainText;
        id: clock
        anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 110 * theme.u }
        color: theme.dim; font.pixelSize: 66 * theme.u; font.family: theme.font
        function refresh() { text = Qt.formatDateTime(new Date(), "dddd, MMMM d   ·   h:mm AP") }
        Component.onCompleted: refresh()
        Timer { interval: 10000; running: true; repeat: true; onTriggered: clock.refresh() }
    }

    // Status strip: small, centred along the top, for phone help ("what does the top line say?").
    Row {
        anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 26 * theme.u }
        spacing: 40 * theme.u
        Repeater {
            model: backend.homeStatus
            Row {
                spacing: 12 * theme.u
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 20 * theme.u; height: width; radius: width / 2
                    color: modelData.state === "ok" ? theme.good : (modelData.state === "bad" ? theme.bad : theme.dim)
                }
                Text { textFormat: Text.PlainText;
                    text: modelData.label + "  " + modelData.text
                    color: modelData.state === "bad" ? theme.bad : theme.dim
                    font.pixelSize: 30 * theme.u; font.family: theme.font
                    font.bold: modelData.state === "bad"
                }
            }
        }
    }

    Row {
        anchors.centerIn: parent
        spacing: 70 * theme.u
        Repeater {
            model: root.tiles
            Rectangle {
                readonly property bool sel: index === root.current
                width: 440 * theme.u; height: 490 * theme.u
                radius: 40 * theme.u
                color: sel ? theme.highlight : theme.tile
                border.color: sel ? "white" : "transparent"
                border.width: 14 * theme.u
                scale: sel ? 1.08 : 1.0
                Behavior on scale { NumberAnimation { duration: 120 } }
                Column {
                    anchors.centerIn: parent
                    spacing: 30 * theme.u
                    Text { textFormat: Text.PlainText;
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: modelData.icon; font.pixelSize: 140 * theme.u; font.family: theme.emoji
                    }
                    Text { textFormat: Text.PlainText;
                        anchors.horizontalCenter: parent.horizontalCenter
                        horizontalAlignment: Text.AlignHCenter
                        text: modelData.label
                        color: parent.parent.sel ? theme.highlightText : theme.text
                        font.pixelSize: 76 * theme.u; font.bold: true; font.family: theme.font
                        lineHeight: 0.95
                    }
                }
            }
        }
    }

    Text { textFormat: Text.PlainText;
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 60 * theme.u }
        text: "◀ ▶  to choose        OK  to open"
        color: theme.dim; font.pixelSize: 40 * theme.u; font.family: theme.font
    }
}
