import QtQuick

// Full-screen keyboard driven by the remote: arrows move, OK types the key,
// BACK deletes one letter (and leaves when there is nothing left to delete).
// A real USB keyboard also types straight into it.
Rectangle {
    id: root
    property var theme
    property string title: ""
    property string text: ""
    property bool password: false
    property bool masked: false
    property int maxLength: 63
    property string layout: "lower"         // lower, upper, symbols
    property int row: 1
    property int col: 0
    signal accepted(string text)
    signal canceled()

    color: theme.bg

    function open(t, initial, isPassword, maxLen) {
        title = t; text = initial || ""; password = isPassword; masked = false
        maxLength = maxLen || 63; layout = "lower"; row = 1; col = 0
        visible = true
    }

    readonly property var charRows: {
        if (layout === "symbols") return [
            "1234567890".split(""),
            ["!", "@", "#", "$", "%", "^", "&", "*", "(", ")", "="],
            ["~", "`", "[", "]", "{", "}", "<", ">", "/", "\\", "|"],
            ["+", "-", "_", ":", ";", "\"", "'", ",", ".", "?"]
        ]
        var r = [
            ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-"],
            ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "@"],
            ["a", "s", "d", "f", "g", "h", "j", "k", "l", "'", "_"],
            ["z", "x", "c", "v", "b", "n", "m", ",", ".", "!", "?"]
        ]
        if (layout === "upper")
            r = r.map(function(row) { return row.map(function(c) { return c.toUpperCase() }) })
        return r
    }

    // Every key: { k: what it does, label, span (in columns), start (column) }
    readonly property var rows: {
        var out = []
        for (var i = 0; i < charRows.length; i++)
            out.push(charRows[i].map(function(c) { return { k: "char", label: c, span: 1 } }))
        out.push([
            { k: "shift", label: layout === "upper" ? "abc" : "ABC", span: 2 },
            { k: "sym", label: layout === "symbols" ? "abc" : "#+=", span: 2 },
            { k: "space", label: "Space", span: 3 },
            { k: "del", label: "⌫  Delete", span: 2 },
            { k: "done", label: "Done  ✓", span: 2 }
        ])
        var last = []
        if (password) last.push({ k: "mask", label: masked ? "Show password" : "Hide password", span: 4 })
        last.push({ k: "clear", label: "Clear all", span: password ? 3 : 5 })
        last.push({ k: "cancel", label: "Cancel", span: password ? 4 : 6 })
        out.push(last)
        for (var r = 0; r < out.length; r++) {
            var s = 0
            for (var j = 0; j < out[r].length; j++) { out[r][j].start = s; s += out[r][j].span }
        }
        return out
    }

    function keyAt(r, c) { return rows[r][Math.min(c, rows[r].length - 1)] }

    function moveRow(d) {
        var nr = Math.max(0, Math.min(rows.length - 1, row + d))
        if (nr === row) return
        var cur = keyAt(row, col)
        var center = cur.start + cur.span / 2
        var best = 0, bestDist = 1e9
        for (var j = 0; j < rows[nr].length; j++) {
            var k = rows[nr][j]
            var dist = (center >= k.start && center < k.start + k.span) ? -1 : Math.abs(k.start + k.span / 2 - center)
            if (dist < bestDist) { bestDist = dist; best = j }
        }
        row = nr; col = best
    }

    function type(ch) { if (text.length < maxLength) text += ch }

    function press(key) {
        if (key.k === "char") type(key.label)
        else if (key.k === "space") type(" ")
        else if (key.k === "del") text = text.slice(0, -1)
        else if (key.k === "clear") text = ""
        else if (key.k === "shift") layout = layout === "upper" ? "lower" : "upper"
        else if (key.k === "sym") layout = layout === "symbols" ? "lower" : "symbols"
        else if (key.k === "mask") masked = !masked
        else if (key.k === "done") { visible = false; accepted(text) }
        else if (key.k === "cancel") { visible = false; canceled() }
        col = Math.min(col, rows[row].length - 1)
    }

    // a: remote action; typed: the character from a real keyboard, if any
    function handle(a, typed) {
        var printable = typed && typed.length === 1 && typed.charCodeAt(0) >= 32 && typed.charCodeAt(0) < 127
        if (printable && (a === "" || typed === " ")) { type(typed); return }
        if (a === "up") moveRow(-1)
        else if (a === "down") moveRow(1)
        else if (a === "left") col = Math.max(0, col - 1)
        else if (a === "right") col = Math.min(rows[row].length - 1, col + 1)
        else if (a === "ok") press(keyAt(row, col))
        else if (a === "back") {
            if (text.length > 0) text = text.slice(0, -1)
            else { visible = false; canceled() }
        }
    }

    readonly property real cell: 128 * theme.u
    readonly property real gap: 12 * theme.u

    Text { textFormat: Text.PlainText;
        id: heading
        anchors { top: parent.top; horizontalCenter: parent.horizontalCenter; topMargin: 40 * theme.u }
        text: root.title; color: theme.text
        font.pixelSize: 60 * theme.u; font.bold: true; font.family: theme.font
    }

    Rectangle {
        id: field
        anchors { top: heading.bottom; horizontalCenter: parent.horizontalCenter; topMargin: 26 * theme.u }
        width: 11 * root.cell + 10 * root.gap; height: 110 * theme.u
        radius: 18 * theme.u; color: "white"
        Text { textFormat: Text.PlainText;
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                      leftMargin: 34 * theme.u; rightMargin: 34 * theme.u }
            elide: Text.ElideLeft
            text: (root.masked ? root.text.replace(/./g, "•") : root.text) + "▏"
            color: "black"; font.pixelSize: 64 * theme.u; font.family: theme.font
        }
    }
    Text { textFormat: Text.PlainText;
        anchors { top: field.bottom; right: field.right; topMargin: 8 * theme.u }
        text: root.text.length + (root.text.length === 1 ? " character" : " characters")
        color: theme.dim; font.pixelSize: 32 * theme.u; font.family: theme.font
    }

    Column {
        id: keys
        anchors { top: field.bottom; horizontalCenter: parent.horizontalCenter; topMargin: 54 * theme.u }
        spacing: root.gap
        Repeater {
            model: root.rows.length
            Item {
                id: rowItem
                readonly property int r: index
                width: 11 * root.cell + 10 * root.gap; height: 90 * theme.u
                Repeater {
                    model: root.rows[rowItem.r]
                    Rectangle {
                        readonly property bool sel: rowItem.r === root.row && index === root.col
                        readonly property bool special: modelData.k !== "char"
                        x: modelData.start * (root.cell + root.gap)
                        width: modelData.span * root.cell + (modelData.span - 1) * root.gap
                        height: parent.height
                        radius: 16 * theme.u
                        color: sel ? theme.highlight : (modelData.k === "done" ? "#2f6b3f" : (special ? "#2b4566" : theme.tile))
                        border.color: sel ? "white" : "transparent"; border.width: 6 * theme.u
                        Text { textFormat: Text.PlainText;
                            anchors.centerIn: parent
                            text: modelData.label
                            color: parent.sel ? theme.highlightText : theme.text
                            font.pixelSize: (parent.special ? 40 : 56) * theme.u
                            font.bold: parent.special; font.family: theme.font
                        }
                    }
                }
            }
        }
    }

    Text { textFormat: Text.PlainText;
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 30 * theme.u }
        text: "◀ ▲ ▼ ▶  to move        OK  to type        BACK  to delete"
        color: theme.dim; font.pixelSize: 38 * theme.u; font.family: theme.font
    }
}
