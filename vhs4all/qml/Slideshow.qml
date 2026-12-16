import QtQuick

// Full-screen photos with a slow crossfade.
// OK = pause/continue, Left/Right = previous/next, Back = home.
Rectangle {
    id: root
    property var theme
    property bool running: false
    property bool paused: false
    property int index: 0
    property bool showA: true
    property real progress: 0          // 0..1 through this photo's time
    signal back()
    color: "black"

    readonly property var photos: backend.photos

    function show(i) {
        if (photos.length === 0) return
        index = (i + photos.length) % photos.length
        var next = showA ? imgB : imgA
        next.source = photos[index]
        showA = !showA
        progress = 0
        if (root.running && root.photos.length > 1) clock.restart()
    }

    function handle(a) {
        if (a === "back") back()
        else if (a === "ok") paused = !paused
        else if (a === "right") show(index + 1)
        else if (a === "left") show(index - 1)
    }

    onRunningChanged: {
        paused = false
        if (running) { imgA.source = ""; imgB.source = ""; showA = false; show(0) }
        else { clock.stop(); imgA.source = ""; imgB.source = "" }   // free memory
    }

    Image {
        id: imgA; anchors.fill: parent
        fillMode: Image.PreserveAspectFit; asynchronous: true; autoTransform: true
        sourceSize.width: 1920; sourceSize.height: 1080
        opacity: root.showA ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 1200 } }
    }
    Image {
        id: imgB; anchors.fill: parent
        fillMode: Image.PreserveAspectFit; asynchronous: true; autoTransform: true
        sourceSize.width: 1920; sourceSize.height: 1080
        opacity: root.showA ? 0 : 1
        Behavior on opacity { NumberAnimation { duration: 1200 } }
    }

    // The photo's time runs as an animation of "progress", which also drives the
    // little bar; pausing freezes both, and continuing picks up where it left off.
    NumberAnimation {
        id: clock
        target: root; property: "progress"; from: 0; to: 1
        duration: backend.slideSeconds * 1000
        paused: running && root.paused
        onFinished: if (root.running) root.show(root.index + 1)
    }

    // A polite progress bar: short, thin, faint, bottom right, out of the way.
    Rectangle {
        visible: root.running && root.photos.length > 1
        anchors { right: parent.right; bottom: parent.bottom; rightMargin: 60 * theme.u; bottomMargin: 44 * theme.u }
        width: 220 * theme.u; height: 6 * theme.u; radius: height / 2
        color: "#26ffffff"
        Rectangle {
            width: parent.width * root.progress; height: parent.height; radius: parent.radius
            color: "#66ffffff"
        }
    }

    Text { textFormat: Text.PlainText;
        anchors.centerIn: parent
        visible: root.photos.length === 0
        text: "No photos on the drive yet.\n\nPress BACK to go home."
        horizontalAlignment: Text.AlignHCenter
        color: "white"; font.pixelSize: 72 * theme.u; font.family: theme.font
    }

    Rectangle {
        visible: root.paused
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 80 * theme.u }
        width: pausedText.implicitWidth + 100 * theme.u; height: pausedText.implicitHeight + 50 * theme.u
        radius: 24 * theme.u; color: "#cc000000"
        Text { textFormat: Text.PlainText;
            id: pausedText; anchors.centerIn: parent
            text: "Paused   ·   OK to continue"
            color: "white"; font.pixelSize: 60 * theme.u; font.family: theme.font
        }
    }
}
