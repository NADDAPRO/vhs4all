import QtQuick

Rectangle {
    property var theme
    property string big: ""
    property string small: ""
    color: theme.bg
    Column {
        anchors.centerIn: parent; spacing: 60 * theme.u
        width: parent.width * 0.85
        Text { textFormat: Text.PlainText;
            width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
            text: big; color: theme.text
            font.pixelSize: 100 * theme.u; font.bold: true; font.family: theme.font
        }
        Text { textFormat: Text.PlainText;
            width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
            text: small; color: theme.dim
            font.pixelSize: 60 * theme.u; font.family: theme.font
        }
    }
}
