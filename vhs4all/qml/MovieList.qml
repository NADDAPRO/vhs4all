import QtQuick

// One big row per tape. Up/Down move, OK opens the tape (or plays it straight
// away if it has no events list and wasn't stopped part-way), Back goes home.
Item {
    id: root
    property var theme
    signal back()
    signal openTape(int index)
    property int keepIndex: 0         // survives library refreshes (e.g. after a movie ends)

    function reset() { keepIndex = 0; backend.rescan() }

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
        if (a === "up") keepIndex = list.currentIndex = Math.max(0, list.currentIndex - 1)
        else if (a === "down") keepIndex = list.currentIndex = Math.min(n - 1, list.currentIndex + 1)
        else if (a === "back") back()
        else if (a === "ok" && n > 0) {
            var m = backend.movies[list.currentIndex]
            if (m.hasResume || m.chapterCount > 0) openTape(list.currentIndex)
            else backend.play(list.currentIndex, true)
        }
    }

    Text { textFormat: Text.PlainText;
        id: header
        anchors { top: parent.top; left: parent.left; topMargin: 36 * theme.u; leftMargin: 90 * theme.u }
        text: "Home Movies"; color: theme.text
        font.pixelSize: 64 * theme.u; font.bold: true; font.family: theme.font
    }

    ListView {
        id: list
        anchors { top: header.bottom; bottom: hint.top; left: parent.left; right: parent.right
                  topMargin: 30 * theme.u; bottomMargin: 20 * theme.u
                  leftMargin: 80 * theme.u; rightMargin: 80 * theme.u }
        model: backend.movies
        spacing: 18 * theme.u
        clip: true
        interactive: false
        highlightMoveDuration: 150
        preferredHighlightBegin: height * 0.3
        preferredHighlightEnd: height * 0.7
        highlightRangeMode: ListView.ApplyRange
        delegate: Rectangle {
            readonly property bool sel: ListView.isCurrentItem
            width: list.width; height: 172 * theme.u
            radius: 26 * theme.u
            color: sel ? theme.highlight : theme.tile
            border.color: sel ? "white" : "transparent"; border.width: 8 * theme.u
            Rectangle {
                id: thumbBox
                x: 20 * theme.u; anchors.verticalCenter: parent.verticalCenter
                width: 256 * theme.u; height: 144 * theme.u; radius: 12 * theme.u
                color: "#000"; clip: true
                Image {
                    anchors.fill: parent; source: modelData.thumb
                    fillMode: Image.PreserveAspectCrop; asynchronous: true
                    sourceSize.width: 480
                }
                Text { textFormat: Text.PlainText;
                    anchors.centerIn: parent; visible: modelData.thumb === ""
                    text: "🎞"; font.pixelSize: 76 * theme.u; font.family: theme.emoji
                }
            }
            Text { textFormat: Text.PlainText;
                id: mark
                visible: modelData.lastPlayed
                anchors { right: parent.right; rightMargin: 36 * theme.u; verticalCenter: parent.verticalCenter }
                width: visible ? implicitWidth : 0
                text: "last played"; font.italic: true
                color: sel ? theme.highlightText : theme.text
                font.pixelSize: 42 * theme.u; font.family: theme.font
            }
            Column {
                anchors { left: thumbBox.right; leftMargin: 40 * theme.u; right: mark.left
                          rightMargin: 30 * theme.u; verticalCenter: parent.verticalCenter }
                spacing: 10 * theme.u
                Text { textFormat: Text.PlainText;
                    width: parent.width; elide: Text.ElideRight
                    text: modelData.title
                    color: sel ? theme.highlightText : theme.text
                    font.pixelSize: 58 * theme.u; font.bold: true; font.family: theme.font
                }
                Text { textFormat: Text.PlainText;
                    width: parent.width; visible: text !== ""
                    text: modelData.subtitle
                    color: sel ? theme.highlightText : theme.dim
                    font.pixelSize: 38 * theme.u; font.family: theme.font
                }
            }
        }
    }

    Text { textFormat: Text.PlainText;
        anchors.centerIn: parent
        visible: list.count === 0
        text: "No movies on the drive yet."
        color: theme.text; font.pixelSize: 72 * theme.u; font.family: theme.font
    }

    Text { textFormat: Text.PlainText;
        id: hint
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 40 * theme.u }
        text: "▲ ▼  to choose        OK  to open        BACK  to go home"
        color: theme.dim; font.pixelSize: 38 * theme.u; font.family: theme.font
    }
}
