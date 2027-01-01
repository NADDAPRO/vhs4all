import QtQuick

// One tape: "Keep watching" (if stopped part-way), "Start from the beginning",
// then every event on the tape with its time. Up/Down move, OK plays from there,
// Back returns to the list of tapes.
Item {
    id: root
    property var theme
    property int movieIndex: -1
    property var info: ({})
    property var rows: []
    signal back()

    function open(index) {
        movieIndex = index
        info = backend.tape(index)
        var r = []
        if (info.resume > 0)
            r.push({ kind: "resume", time: info.resumeText, title: "Keep watching",
                     detail: info.resumeChapter !== "" ? info.resumeChapter : "", date: "" })
        r.push({ kind: "start", time: "0:00", title: "Start from the beginning", detail: "", date: "" })
        var ch = info.chapters || []
        for (var i = 0; i < ch.length; i++)
            r.push({ kind: "event", time: ch[i].time, title: ch[i].title, detail: "", start: ch[i].start,
                     lastPlayed: i === info.lastPlayedChapter,
                     date: ch[i].date })
        rows = r
        list.currentIndex = 0
        list.positionViewAtBeginning()
    }

    function handle(a) {
        if (a === "up") list.currentIndex = Math.max(0, list.currentIndex - 1)
        else if (a === "down") list.currentIndex = Math.min(list.count - 1, list.currentIndex + 1)
        else if (a === "back") back()
        else if (a === "ok") {
            var row = rows[list.currentIndex]
            if (row.kind === "resume") backend.play(movieIndex, false)
            else if (row.kind === "start") backend.playAt(movieIndex, 0)
            else backend.playAt(movieIndex, row.start)
        }
    }

    Text { textFormat: Text.PlainText;
        id: header
        anchors { top: parent.top; left: parent.left; right: count.left
                  topMargin: 36 * theme.u; leftMargin: 90 * theme.u; rightMargin: 30 * theme.u }
        text: root.info.title || ""; elide: Text.ElideRight; color: theme.text
        font.pixelSize: 64 * theme.u; font.bold: true; font.family: theme.font
    }
    Text { textFormat: Text.PlainText;
        id: count
        anchors { baseline: header.baseline; right: parent.right; rightMargin: 90 * theme.u }
        visible: (root.info.chapters || []).length > 0
        text: (root.info.chapters || []).length + " events"
        color: theme.dim; font.pixelSize: 40 * theme.u; font.family: theme.font
    }

    ListView {
        id: list
        anchors { top: header.bottom; bottom: hint.top; left: parent.left; right: parent.right
                  topMargin: 26 * theme.u; bottomMargin: 16 * theme.u
                  leftMargin: 80 * theme.u; rightMargin: 80 * theme.u }
        model: root.rows
        spacing: 12 * theme.u
        clip: true
        interactive: false
        highlightMoveDuration: 120
        preferredHighlightBegin: height * 0.35
        preferredHighlightEnd: height * 0.65
        highlightRangeMode: ListView.ApplyRange
        delegate: Rectangle {
            readonly property bool sel: ListView.isCurrentItem
            readonly property bool special: modelData.kind !== "event"
            width: list.width
            height: Math.max(96 * theme.u, textCol.implicitHeight + 34 * theme.u)
            radius: 20 * theme.u
            color: sel ? theme.highlight : (special ? "#2b4566" : theme.tile)
            border.color: sel ? "white" : "transparent"; border.width: 7 * theme.u
            Text { textFormat: Text.PlainText;
                id: timeText
                // Dates mean more to the family than tape positions, so show the
                // date when the tape's log has them, otherwise the time on the tape.
                x: 30 * theme.u; width: (root.info.hasDates ? 330 : 200) * theme.u
                anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignRight
                text: modelData.kind === "resume" ? "▶" : (modelData.kind === "start" ? "↺"
                      : (root.info.hasDates && modelData.date !== "" ? modelData.date : modelData.time))
                color: sel ? theme.highlightText : theme.dim
                font.pixelSize: 44 * theme.u; font.family: theme.font
            }
            Text { textFormat: Text.PlainText;
                id: mark
                visible: modelData.lastPlayed === true
                anchors { right: parent.right; rightMargin: 36 * theme.u; verticalCenter: parent.verticalCenter }
                width: visible ? implicitWidth : 0
                text: "last played"; font.italic: true
                color: sel ? theme.highlightText : theme.text
                font.pixelSize: 42 * theme.u; font.family: theme.font
            }
            Column {
                id: textCol
                anchors { left: timeText.right; leftMargin: 40 * theme.u; right: mark.left
                          rightMargin: 30 * theme.u; verticalCenter: parent.verticalCenter }
                Text { textFormat: Text.PlainText;
                    // The highlighted event shows its whole name (up to 3 lines).
                    width: parent.width; elide: Text.ElideRight
                    wrapMode: sel ? Text.WordWrap : Text.NoWrap
                    maximumLineCount: sel ? 3 : 1
                    text: modelData.kind === "resume" ? "Keep watching from " + modelData.time : modelData.title
                    color: sel ? theme.highlightText : theme.text
                    font.pixelSize: 50 * theme.u; font.family: theme.font
                    font.bold: parent.parent.special
                }
                Text { textFormat: Text.PlainText;
                    width: parent.width; elide: Text.ElideRight; visible: text !== ""
                    text: modelData.detail
                    color: sel ? theme.highlightText : theme.dim
                    font.pixelSize: 38 * theme.u; font.family: theme.font
                }
            }
        }
    }

    Text { textFormat: Text.PlainText;
        id: hint
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 36 * theme.u }
        text: "▲ ▼  to choose        OK  to play from there        BACK  to the list"
        color: theme.dim; font.pixelSize: 38 * theme.u; font.family: theme.font
    }
}
