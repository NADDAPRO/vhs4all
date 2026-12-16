import QtQuick

// The list used on every Settings page. Rows are
//   { title, detail, right, mark, status, header, signal, secure }
// header rows are section titles and are skipped by Up/Down.
// status: "ok" / "warn" / "bad" draws a coloured dot; signal (0-100) draws Wi-Fi bars.
ListView {
    id: list
    property var theme
    property bool active: false          // the remote is on this list (not on the menu)
    property real rowHeight: 112
    property bool compact: false         // status page: label and value on one line

    clip: true
    interactive: false
    spacing: (compact ? 6 : 12) * theme.u
    highlightMoveDuration: 120
    preferredHighlightBegin: height * 0.3
    preferredHighlightEnd: height * 0.7
    highlightRangeMode: ListView.ApplyRange

    function isHeader(i) { return model && model[i] && model[i].header === true }
    function first() {
        var i = 0
        while (i < count - 1 && isHeader(i)) i++
        currentIndex = i
        positionViewAtBeginning()
    }
    function move(d) {
        var i = currentIndex + d
        while (i >= 0 && i < count && isHeader(i)) i += d
        if (i >= 0 && i < count) currentIndex = i
        else if (d < 0) positionViewAtBeginning()
    }
    function colorFor(s) { return s === "ok" ? theme.good : (s === "warn" ? theme.warn : (s === "bad" ? theme.bad : "transparent")) }

    delegate: Item {
        id: rowItem
        readonly property bool header: modelData.header === true
        readonly property bool sel: ListView.isCurrentItem && list.active && !header
        readonly property bool here: ListView.isCurrentItem && !list.active && !header
        readonly property int sig: modelData.signal !== undefined ? modelData.signal : -1
        width: list.width
        height: header ? (list.compact ? 68 : 70) * theme.u
                       : Math.max((list.compact ? 60 : list.rowHeight) * theme.u, body.implicitHeight + 30 * theme.u)

        Text { textFormat: Text.PlainText;
            visible: rowItem.header
            anchors { left: parent.left; bottom: parent.bottom; leftMargin: 10 * theme.u; bottomMargin: 8 * theme.u }
            text: modelData.title || ""; color: theme.highlight
            font.pixelSize: 40 * theme.u; font.bold: true; font.family: theme.font
        }

        Rectangle {
            visible: !rowItem.header
            anchors.fill: parent
            radius: 18 * theme.u
            color: rowItem.sel ? theme.highlight : (list.compact ? "transparent" : theme.tile)
            border.color: rowItem.sel ? "white" : (rowItem.here ? theme.dim : "transparent")
            border.width: (rowItem.sel ? 7 : 3) * theme.u

            Rectangle {
                id: dot
                visible: (modelData.status || "") !== ""
                x: 26 * theme.u; anchors.verticalCenter: parent.verticalCenter
                width: 30 * theme.u; height: width; radius: width / 2
                color: list.colorFor(modelData.status || "")
                border.color: rowItem.sel ? "black" : "transparent"; border.width: 2 * theme.u
            }

            Item {
                id: body
                anchors { left: parent.left; right: rightBox.left; verticalCenter: parent.verticalCenter
                          leftMargin: (dot.visible || list.compact ? 76 : 34) * theme.u; rightMargin: 20 * theme.u }
                implicitHeight: list.compact ? Math.max(label.implicitHeight, valueText.implicitHeight)
                                             : label.implicitHeight + (detail.visible ? detail.implicitHeight + 6 * theme.u : 0)
                height: implicitHeight
                Text { textFormat: Text.PlainText;
                    id: label
                    width: list.compact ? parent.width * 0.40 : parent.width
                    elide: Text.ElideRight
                    text: (modelData.mark ? modelData.mark + "  " : "") + (modelData.title || "")
                    color: rowItem.sel ? theme.highlightText : (list.compact ? theme.dim : theme.text)
                    font.pixelSize: (list.compact ? 38 : 50) * theme.u
                    font.bold: !list.compact; font.family: theme.font
                }
                Text { textFormat: Text.PlainText;
                    id: valueText
                    visible: list.compact
                    x: parent.width * 0.42; width: parent.width * 0.58
                    wrapMode: Text.WordWrap
                    text: modelData.detail || ""
                    color: rowItem.sel ? theme.highlightText : theme.text
                    font.pixelSize: 38 * theme.u; font.family: theme.font
                }
                Text { textFormat: Text.PlainText;
                    id: detail
                    visible: !list.compact && (modelData.detail || "") !== ""
                    anchors.top: label.bottom; anchors.topMargin: 6 * theme.u
                    width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                    text: modelData.detail || ""
                    color: rowItem.sel ? theme.highlightText : theme.dim
                    font.pixelSize: 36 * theme.u; font.family: theme.font
                }
            }

            Row {
                id: rightBox
                anchors { right: parent.right; rightMargin: 30 * theme.u; verticalCenter: parent.verticalCenter }
                spacing: 24 * theme.u
                Text { textFormat: Text.PlainText;
                    visible: (modelData.right || "") !== ""
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.right || ""
                    color: rowItem.sel ? theme.highlightText : theme.dim
                    font.pixelSize: 38 * theme.u; font.family: theme.font
                }
                Text { textFormat: Text.PlainText;      // padlock
                    visible: modelData.secure === true
                    anchors.verticalCenter: parent.verticalCenter
                    text: "🔒"; font.pixelSize: 36 * theme.u; font.family: theme.emoji
                }
                Row {       // Wi-Fi signal bars
                    visible: rowItem.sig >= 0
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6 * theme.u
                    Repeater {
                        model: 4
                        Rectangle {
                            anchors.bottom: parent.bottom
                            width: 12 * theme.u; height: (14 + index * 12) * theme.u; radius: 2 * theme.u
                            color: rowItem.sig >= [1, 30, 55, 75][index]
                                   ? (rowItem.sel ? "black" : "white") : (rowItem.sel ? "#40000000" : "#40ffffff")
                        }
                    }
                    height: 50 * theme.u
                }
            }
        }
    }
}
