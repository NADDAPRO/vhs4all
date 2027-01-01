import QtQuick
import QtQuick.Window

Window {
    id: win
    // Fullscreen: fill the screen even with no window manager (cage, or a bare X server).
    width: startFullscreen ? Screen.width : 1280
    height: startFullscreen ? Screen.height : 720
    visible: true
    visibility: startFullscreen ? Window.FullScreen : Window.Windowed
    color: theme.bg
    title: "VHS4all"

    Theme { id: theme; u: Math.min(win.width / 1920, win.height / 1080) * uiScale }

    // Which screen is showing: home, movies, tape, photos, settings
    property string screen: "home"
    property int movieIndex: 0
    property string notice: ""

    function go(name) { screen = name; backend.setScreen(name); keyCatcher.forceActiveFocus() }

    // Secret sequence (config [settings] unlock_code) on the Home screen, or on the
    // "plug in the drive" screen, opens Settings. Must be pressed within 10 seconds.
    property var recent: []
    function checkUnlock(a) {
        var now = Date.now()
        var code = backend.unlockCode
        recent.push({ a: a, t: now })
        if (recent.length > code.length) recent.shift()
        if (recent.length < code.length || now - recent[0].t > 10000) return false
        for (var i = 0; i < code.length; i++) if (recent[i].a !== code[i]) return false
        recent = []
        return true
    }

    // Every remote button arrives here as a key, and is turned into one of six
    // actions. The TV remote (HDMI-CEC), an IR receiver and the keyboard all arrive as keys
    // (the kernel keymaps in deploy/rc_keymaps, plus any buttons taught in Settings > Remote).
    function actionFor(key) {
        switch (key) {
        case Qt.Key_Up: return "up"
        case Qt.Key_Down: return "down"
        case Qt.Key_Left: return "left"
        case Qt.Key_Right: return "right"
        case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Space: case Qt.Key_Select:
        case Qt.Key_MediaPlay: case Qt.Key_MediaTogglePlayPause: return "ok"
        case Qt.Key_Escape: case Qt.Key_Backspace: case Qt.Key_Back:
        case Qt.Key_MediaStop: case Qt.Key_Home: return "back"
        }
        return ""
    }

    // One press = one action, however slowly or shakily it is made. Times come from
    // backend.msec(), not the clock: the clock jumps when the box gets online.
    property var lastPress: ({ ok: -1e9, back: -1e9 })
    property real lastRepeat: -1e9
    property real quietUntil: -1e9          // right after Back to TV: nothing counts
    function accept(a, held) {
        var now = backend.msec()
        if (now < quietUntil) return false
        if (a === "ok" || a === "back") {
            var since = now - lastPress[a]
            lastPress[a] = now
            if (held) return false
            // A second press this soon is a wobble. Not in Settings: typing "ll" is two quick OKs.
            return screen === "settings" || since >= 500
        }
        if (held) {                         // a held arrow moves on, but slowly enough to stop
            if (now - lastRepeat < 300) return false
            lastRepeat = now
        }
        return true
    }

    Item {
        id: keyCatcher
        objectName: "keyCatcher"
        anchors.fill: parent
        focus: true
        Keys.onPressed: (event) => {
            event.accepted = true
            idle.restart()
            var a = win.actionFor(event.key)
            if (!win.accept(a, event.isAutoRepeat)) return
            if (backend.playing) { backend.forwardKey(a); return }   // mpv has the screen
            backend.wake()          // after "Back to TV": make sure the TV shows us again; the key still counts
            if (win.notice !== "") { win.notice = ""; return }
            if (screen === "settings") {
                // Teaching remote buttons: the backend reads the remote itself; key presses
                // are ignored (in the dev VM a keyboard key stands in for a remote button).
                if (backend.remoteLearning || backend.remoteWakeLearning) { if (backend.remoteInfo.mock) backend.remoteTestPress(event.nativeScanCode || event.key); return }
                settings.handle(a, event.text); return
            }
            if (a === "") return
            if ((screen === "home" || !backend.driveOk) && win.checkUnlock(a)) {
                settings.open(); win.go("settings"); return
            }
            if (screen === "home") home.handle(a)
            else if (screen === "movies") movies.handle(a)
            else if (screen === "tape") tape.handle(a)
            else if (screen === "photos") photos.handle(a)
        }
        // The 500 ms count from letting go, not from pressing down.
        Keys.onReleased: (event) => {
            var a = win.actionFor(event.key)
            if (a === "ok" || a === "back") win.lastPress[a] = backend.msec()
        }
    }

    Timer { id: idle; interval: 30 * 60 * 1000; onTriggered: if (screen === "movies" || screen === "tape") win.go("home") }

    Home {
        id: home; objectName: "home"; anchors.fill: parent; theme: theme
        visible: screen === "home" && backend.driveOk
        onChosen: (what) => {
            if (what === "movies") { movies.reset(); win.go("movies") }
            else if (what === "photos") { win.go("photos") }
            // No "Watching TV" screen: whoever comes back to this input finds Home,
            // on the first tile, so a stray OK can't send the TV away again.
            else if (what === "tv") {
                home.current = 0
                backend.backToTv()
                // The tail of a long press, or a second one, must not call the TV back.
                win.quietUntil = backend.msec() + 3000
            }
        }
    }

    MovieList {
        id: movies; anchors.fill: parent; theme: theme
        visible: screen === "movies" && backend.driveOk
        onBack: win.go("home")
        onOpenTape: (index) => { tape.open(index); win.go("tape") }
    }

    TapeScreen {
        id: tape; anchors.fill: parent; theme: theme
        visible: screen === "tape" && backend.driveOk
        onBack: win.go("movies")
    }

    Slideshow {
        id: photos; anchors.fill: parent; theme: theme
        running: screen === "photos" && backend.driveOk
        visible: running
        onBack: win.go("home")
    }


    MessageScreen {
        anchors.fill: parent; theme: theme
        visible: !backend.driveOk && screen !== "settings"
        big: "Please plug in the movie drive"
        small: "The movies will appear by themselves\na few seconds after it is plugged in."
    }

    Settings {
        id: settings; anchors.fill: parent; theme: theme
        visible: screen === "settings"
        onClosed: win.go("home")
    }

    // While mpv starts, cover the menu so nothing flickers.
    Rectangle { anchors.fill: parent; color: "black"; visible: backend.playing }

    // Friendly notice (errors). Any button or 6 seconds dismisses it.
    Rectangle {
        visible: win.notice !== ""
        anchors.centerIn: parent
        width: parent.width * 0.75; height: noticeText.implicitHeight + 120 * theme.u
        radius: 30 * theme.u; color: "#7a1f1f"; border.color: "white"; border.width: 6 * theme.u
        Text { textFormat: Text.PlainText;
            id: noticeText
            anchors.centerIn: parent; width: parent.width - 120 * theme.u
            text: win.notice; color: "white"; wrapMode: Text.WordWrap
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: 64 * theme.u; font.family: theme.font
        }
        Timer { running: parent.visible; interval: 6000; onTriggered: win.notice = "" }
    }

    Connections {
        target: backend
        function onMessage(text) { win.notice = text }
        function onPlayingChanged() {
            if (!backend.playing) {
                // The Back that ended the movie may still be held, or pressed twice.
                win.lastPress = { ok: backend.msec(), back: backend.msec() }
                // Back from a movie: land on the list of tapes, with that tape highlighted.
                if (screen === "tape") win.go("movies")
                win.raise(); win.requestActivate(); keyCatcher.forceActiveFocus()
            }
        }
        function onDriveOkChanged() { if (!backend.driveOk && screen !== "settings") win.go("home") }
    }

    Component.onCompleted: keyCatcher.forceActiveFocus()
}
