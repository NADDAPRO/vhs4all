import QtQuick

// One big row per tape. Up/Down move, OK plays, Back goes home.
// A movie that was stopped part-way asks "Keep watching" or "Start over".
Item {
    id: root
    property var theme
    signal back()
    property bool asking: false
    property int choice: 0            // 0 = keep watching, 1 = start over
    property int keepIndex: 0         // survives library refreshes (e.g. after a movie ends)

    function reset() { keepIndex = 0; asking = false; backend.rescan() }

    Connections {
        target: backend
        function onMoviesChanged() {
            Qt.callLater(function() {
                list.currentIndex = Math.max(0, Math.min(root.keepIndex, list.count - 1))
                list.positionViewAtIndex(list.currentIndex, ListView.Contain)
            })
        }
    }

    function handle(a) {
        var n = list.count
        if (asking) {
            if (a === "left" || a === "up") choice = 0
            else if (a === "right" || a === "down") choice = 1
            else if (a === "back") asking = false
            else if (a === "ok") { asking = false; backend.play(list.currentIndex, choice === 1) }
            return
        }
        if (a === "up") keepIndex = list.currentIndex = Math.max(0, list.currentIndex - 1)
        else if (a === "down") keepIndex = list.currentIndex = Math.min(n - 1, list.currentIndex + 1)
        else if (a === "back") back()
        else if (a === "ok" && n > 0) {
            var m = backend.movies[list.currentIndex]
            if (m.hasResume) { choice = 0; asking = true }
            else backend.play(list.currentIndex, true)
        }
    }

    Text {
        id: header
        anchors { top: parent.top; left: parent.left; topMargin: 40 * theme.u; leftMargin: 90 * theme.u }
        text: "Home Movies"; color: theme.text
        font.pixelSize: 80 * theme.u; font.bold: true; font.family: theme.font
    }

    ListView {
        id: list
        anchors { top: header.bottom; bottom: hint.top; left: parent.left; right: parent.right
                  topMargin: 30 * theme.u; bottomMargin: 20 * theme.u
                  leftMargin: 80 * theme.u; rightMargin: 80 * theme.u }
        model: backend.movies
        spacing: 24 * theme.u
        clip: true
        interactive: false
        highlightMoveDuration: 150
        preferredHighlightBegin: height * 0.3
        preferredHighlightEnd: height * 0.7
        highlightRangeMode: ListView.ApplyRange
        delegate: Rectangle {
            readonly property bool sel: ListView.isCurrentItem
            width: list.width; height: 230 * theme.u
            radius: 26 * theme.u
            color: sel ? theme.highlight : theme.tile
            border.color: sel ? "white" : "transparent"; border.width: 10 * theme.u
            Rectangle {
                id: thumbBox
                x: 20 * theme.u; anchors.verticalCenter: parent.verticalCenter
                width: 336 * theme.u; height: 189 * theme.u; radius: 12 * theme.u
                color: "#000"; clip: true
                Image {
                    anchors.fill: parent; source: modelData.thumb
                    fillMode: Image.PreserveAspectCrop; asynchronous: true
                    sourceSize.width: 480
                }
                Text {
                    anchors.centerIn: parent; visible: modelData.thumb === ""
                    text: "🎞"; font.pixelSize: 100 * theme.u; font.family: theme.emoji
                }
            }
            Column {
                anchors { left: thumbBox.right; leftMargin: 40 * theme.u; right: parent.right
                          rightMargin: 30 * theme.u; verticalCenter: parent.verticalCenter }
                spacing: 10 * theme.u
                Text {
                    width: parent.width; elide: Text.ElideRight
                    text: modelData.title
                    color: sel ? theme.highlightText : theme.text
                    font.pixelSize: 72 * theme.u; font.bold: true; font.family: theme.font
                }
                Text {
                    width: parent.width; visible: text !== ""
                    text: modelData.subtitle
                    color: sel ? theme.highlightText : theme.dim
                    font.pixelSize: 48 * theme.u; font.family: theme.font
                }
            }
        }
    }

    Text {
        anchors.centerIn: parent
        visible: list.count === 0
        text: "No movies on the drive yet."
        color: theme.text; font.pixelSize: 72 * theme.u; font.family: theme.font
    }

    Text {
        id: hint
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 40 * theme.u }
        text: "▲ ▼  to choose        OK  to play        BACK  to go home"
        color: theme.dim; font.pixelSize: 48 * theme.u; font.family: theme.font
    }

    // "Keep watching?" question
    Rectangle {
        anchors.fill: parent; visible: root.asking; color: "#e6000000"
        Column {
            anchors.centerIn: parent; spacing: 70 * theme.u
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                horizontalAlignment: Text.AlignHCenter
                text: list.count > 0 && root.asking
                      ? backend.movies[list.currentIndex].title + "\n\nYou stopped at " + backend.movies[list.currentIndex].resumeText
                      : ""
                color: theme.text; font.pixelSize: 72 * theme.u; font.family: theme.font
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 80 * theme.u
                Repeater {
                    model: ["Keep watching", "Start over"]
                    Rectangle {
                        readonly property bool sel: index === root.choice
                        width: 780 * theme.u; height: 220 * theme.u; radius: 30 * theme.u
                        color: sel ? theme.highlight : theme.tile
                        border.color: sel ? "white" : "transparent"; border.width: 12 * theme.u
                        scale: sel ? 1.06 : 1.0
                        Text {
                            anchors.centerIn: parent; text: modelData
                            color: parent.sel ? theme.highlightText : theme.text
                            font.pixelSize: 76 * theme.u; font.bold: true; font.family: theme.font
                        }
                    }
                }
            }
        }
    }
}
