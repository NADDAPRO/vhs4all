import QtQuick

// Colours and sizes in one place. "u" scales everything to the screen:
// 1 u = 1 px on a 1080p TV.
QtObject {
    property real u: 1
    readonly property color bg: "#0d1b2a"
    readonly property color tile: "#1f3147"
    readonly property color text: "#ffffff"
    readonly property color dim: "#b8c4d2"
    readonly property color highlight: "#ffd400"      // big yellow = "you are here"
    readonly property color highlightText: "#000000"
    readonly property color good: "#3fcf74"
    readonly property color warn: "#ffb020"
    readonly property color bad: "#ff5f5f"
    readonly property color panel: "#152638"
    readonly property string font: "DejaVu Sans"
    readonly property string emoji: "Noto Color Emoji"   // apt: fonts-noto-color-emoji
}
