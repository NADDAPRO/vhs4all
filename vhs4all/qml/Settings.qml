import QtQuick

// Hidden settings for family or staff (reached with the secret button sequence
// on the Home screen). Left: the pages. Right: the page.
// Remote only: arrows, OK, BACK. BACK always goes one step out; from the menu it
// leaves Settings. Leaves by itself after 5 minutes without a button press.
Rectangle {
    id: root
    property var theme
    signal closed()
    color: theme.bg

    property int section: 0              // index into pages
    property bool inPage: false          // the remote is on the page, not the menu
    property string overlay: ""          // "", "keyboard", "busy", "result", "confirm", "learn"
    property string confirmKind: ""      // "app" or "device" while overlay === "confirm"
    property string confirmText: ""
    property string busyText: ""
    property string resultText: ""
    property bool resultOk: true
    property string kbPurpose: ""        // "wifi-password", "wifi-name", "media-path"
    property string kbSsid: ""
    property bool kbHidden: false

    readonly property var pages: [
        { key: "status", title: "Status", icon: "ℹ️" },
        { key: "wifi",   title: "Wi-Fi", icon: "📶" },
        { key: "drive",  title: "Movie drive", icon: "💾" },
        { key: "tv",     title: "Back to TV", icon: "📺" },
        { key: "remote", title: "Remote", icon: "🎮" },
        { key: "slides", title: "Slideshow", icon: "🖼" },
        { key: "restart", title: "Restart", icon: "🔄" },
        { key: "leave",  title: "Leave settings", icon: "🏠" }
    ]
    readonly property string page: pages[section].key

    function open() {
        section = 0; inPage = false; overlay = ""
        backend.refreshDiagnostics(); backend.wifiScan(); backend.refreshMedia()
        idle.restart()
    }

    function leave() {
        if (backend.remoteLearning || backend.remoteWakeLearning) backend.remoteCancel()  // never leave buttons under test on
        overlay = ""; closed()
    }

    // A message stays up at least 1.5 s: the remote button that finished a step (often
    // seen twice, as a raw button and as a key) must not also close the message about it.
    property double resultAt: 0
    function showResult(ok, text) { resultOk = ok; resultText = text; overlay = "result"; resultAt = Date.now() }

    function enterPage() {
        if (page === "leave") { leave(); return }
        inPage = true
        if (page === "status") statusList.first()
        else if (page === "wifi") wifiList.first()
        else if (page === "drive") driveList.first()
        else if (page === "tv") tvList.first()
        else if (page === "slides") slidesList.pick(backend.slideSeconds)
        else if (page === "restart") restartList.first()
        else if (page === "remote") remoteList.first()
    }

    // --- Wi-Fi ---------------------------------------------------------------
    readonly property var wifiRows: {
        var out = []
        var nets = backend.wifiNetworks
        for (var i = 0; i < nets.length; i++)
            out.push({ kind: "net", ssid: nets[i].ssid, title: nets[i].ssid, secure: nets[i].secure,
                       signal: nets[i].signal, mark: nets[i].in_use ? "✓" : "",
                       right: nets[i].wpa3_only ? "WPA3 only" : "",
                       detail: nets[i].in_use ? "Connected now. OK to change its password." : "" })
        out.push({ kind: "other", title: "Other network…", detail: "Type the name of a hidden network" })
        out.push({ kind: "rescan", title: "Look for networks again", detail: "" })
        return out
    }

    function wifiOk() {
        var r = wifiRows[wifiList.currentIndex]
        if (!r) return
        if (r.kind === "rescan") backend.wifiScan()
        else if (r.kind === "other") {
            kbPurpose = "wifi-name"; kbHidden = true
            kb.open("Name of the Wi-Fi network", "", false, 32); overlay = "keyboard"
        } else if (r.secure) {
            kbPurpose = "wifi-password"; kbSsid = r.ssid; kbHidden = false
            kb.open("Password for " + r.ssid, "", true, 63); overlay = "keyboard"
        } else connect(r.ssid, "", false)
    }

    function connect(ssid, pw, hidden) {
        busyText = "Connecting to " + ssid + "…\nThis can take up to a minute."
        overlay = "busy"
        backend.wifiConnect(ssid, pw, hidden)
    }

    // --- Movie drive ---------------------------------------------------------
    function driveOk() {
        var r = backend.mediaChoices[driveList.currentIndex]
        if (!r) return
        if (r.kind === "type") {
            kbPurpose = "media-path"
            kb.open("Folder with the Movies and Photos folders", backend.mediaRoot, false, 200)
            overlay = "keyboard"
        } else {
            var res = backend.chooseMedia(r.path)
            showResult(res.ok, res.message)
        }
    }

    // --- Restart -----------------------------------------------------------------
    readonly property var restartRows: [
        { kind: "app", title: "Restart Home Movies",
          detail: "If the screen or sound acts up. Back in about 10 seconds." },
        { kind: "device", title: "Restart the whole device",
          detail: "If restarting Home Movies didn't help. Back in about a minute." },
        { kind: "off", title: "Turn off the device",
          detail: "Before unplugging it. To start again: unplug and plug back in (or press its button)." }
    ]

    function restartOk() {
        var r = restartRows[restartList.currentIndex]
        if (!r) return
        confirmKind = r.kind
        confirmText = r.kind === "app" ? "Restart Home Movies?"
                    : (r.kind === "off" ? "Turn off the device?\nIt stays off until it is unplugged and plugged back in."
                                        : "Restart the whole device?")
        overlay = "confirm"
    }

    // --- Remote buttons ------------------------------------------------------------
    // Teach: the box asks for UP, DOWN, LEFT, RIGHT, OK, BACK in turn. Then a test with
    // only the new buttons; if nobody passes it, the old buttons come back by themselves.
    readonly property var remoteRows: [
        { kind: "teach", title: "Teach the buttons of a remote",
          detail: "Press each button when asked. Nothing changes unless the test after it is passed." },
        { kind: "wake", title: "Teach the “Go to Home Movies” button",
          detail: "Now: " + backend.remoteWake + ". Pick a button nothing else uses: on any TV input it switches the TV here." },
        { kind: "standard", title: "Use the standard buttons", mark: backend.remoteInfo.standard ? "✓" : "",
          detail: "The TV remote's arrows, OK and Back, as when new. Keeps the “Go to Home Movies” button. The keyboard always works." }
    ]

    function remoteOk() {
        var r = remoteRows[remoteList.currentIndex]
        if (!r) return
        if (r.kind === "teach") {
            if (backend.remoteInfo.receivers.length === 0) {
                showResult(false, "No remote can be heard right now.\nPlug in the IR receiver, or check the HDMI cable.")
                return
            }
            backend.remoteTeach()
            overlay = "learn"
        } else if (r.kind === "wake") {
            if (backend.remoteInfo.receivers.length === 0) {
                showResult(false, "No remote can be heard right now.\nPlug in the IR receiver.")
                return
            }
            backend.remoteTeachWake()
            overlay = "learnwake"
        } else {
            var res = backend.remoteReset()
            showResult(res.ok, res.message)
        }
    }

    function remoteDone(phase) {
        if (phase === "kept")
            showResult(true, "The new buttons are saved.\nThe keyboard works as always.")
        else if (phase === "reverted")
            showResult(false, "The test wasn't finished, so the old buttons are back.\nNothing was changed.")
        else if (phase === "failed")
            showResult(false, "Those buttons could not be switched on.\nNothing was changed.")
        else if (phase === "relayed")
            showResult(false, "This remote already reaches Home Movies through the TV, so it works without teaching.\n"
                              + "Teaching it would make every press count twice. Nothing was changed.")
        else
            showResult(false, "No button was pressed for a while.\nNothing was changed.")
    }

    // --- Slideshow -------------------------------------------------------------------
    readonly property var slideRows: {
        var rows = []
        var secs = [5, 8, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60]
        for (var i = 0; i < secs.length; i++)
            rows.push({ seconds: secs[i], detail: "",
                        title: secs[i] + " seconds" + (secs[i] === backend.slideDefault ? " (default)" : ""),
                        mark: secs[i] === backend.slideSeconds ? "✓" : "" })
        return rows
    }

    // --- Back to TV ------------------------------------------------------------------
    function tvOk() {
        var r = backend.tvPorts[tvList.currentIndex]
        if (!r) return
        if (r.kind === "rescan") { backend.refreshTvPorts(); return }
        // Saved at once; no forced test (it would switch the TV away from Settings).
        var res = backend.chooseTvPort(r.port)
        showResult(res.ok, res.message)
    }

    function confirmed() {
        if (confirmKind === "app") {
            busyText = "Restarting Home Movies…"; overlay = "busy"
            backend.restartApp()
        } else {
            var res = confirmKind === "off" ? backend.powerOff() : backend.restartDevice()
            if (res.ok) { busyText = res.message; overlay = "busy" }
            else showResult(false, res.message)
        }
    }

    // --- Keys --------------------------------------------------------------------
    function handle(a, typed) {
        idle.restart()
        if (overlay === "result") { if (Date.now() - resultAt > 1500) overlay = ""; return }
        if (overlay === "busy") return
        if (overlay === "confirm") { if (a === "ok") confirmed(); else if (a !== "") overlay = ""; return }
        if (overlay === "keyboard") { kb.handle(a, typed); return }
        if (overlay === "learn" || overlay === "learnwake") return   // the remote's raw buttons go to the backend instead
        if (a === "") return
        if (!inPage) {
            if (a === "up") section = Math.max(0, section - 1)
            else if (a === "down") section = Math.min(pages.length - 1, section + 1)
            else if (a === "ok" || a === "right") enterPage()
            else if (a === "back") leave()
            return
        }
        if (a === "back" || a === "left") { inPage = false; return }
        var list = page === "status" ? statusList : (page === "wifi" ? wifiList
                 : (page === "drive" ? driveList : (page === "tv" ? tvList
                 : (page === "slides" ? slidesList : (page === "remote" ? remoteList : restartList)))))
        if (a === "up") list.move(-1)
        else if (a === "down") list.move(1)
        else if (a === "ok") {
            if (page === "status") backend.refreshDiagnostics()
            else if (page === "wifi") wifiOk()
            else if (page === "drive") driveOk()
            else if (page === "tv") tvOk()
            else if (page === "slides") {
                backend.setSlideSeconds(slideRows[slidesList.currentIndex].seconds)
                showResult(true, "Each photo now shows for " + backend.slideSeconds + " seconds.")
            }
            else if (page === "restart") restartOk()
            else if (page === "remote") remoteOk()
        }
    }

    Timer { id: idle; interval: 5 * 60 * 1000; running: root.visible; onTriggered: root.leave() }

    Connections {
        target: backend
        function onWifiResult(ok, text) { root.showResult(ok, text) }
        function onRemoteWakeDone(ok, text) { if (root.overlay === "learnwake") root.showResult(ok, text) }
        function onRemoteChanged() {
            if (root.overlay === "learnwake") idle.restart()
            if (root.overlay !== "learn") return
            idle.restart()
            if (!backend.remoteLearning) root.remoteDone(backend.remoteLearn.phase)
        }
    }

    // --- Layout --------------------------------------------------------------------
    Text { textFormat: Text.PlainText;
        id: header
        anchors { top: parent.top; left: parent.left; topMargin: 36 * theme.u; leftMargin: 90 * theme.u }
        text: "Settings"; color: theme.text
        font.pixelSize: 64 * theme.u; font.bold: true; font.family: theme.font
    }
    Text { textFormat: Text.PlainText;
        anchors { baseline: header.baseline; right: parent.right; rightMargin: 90 * theme.u }
        text: "For family and staff   ·   VHS4all " + backend.appVersion
        color: theme.dim; font.pixelSize: 36 * theme.u; font.family: theme.font
    }

    // The menu shows 6 pages at a time; small arrows say there are more above or below.
    readonly property int menuRows: 6
    Text { textFormat: Text.PlainText;
        anchors { bottom: menu.top; horizontalCenter: menu.horizontalCenter; bottomMargin: 2 * theme.u }
        text: "▲"; color: theme.dim; font.pixelSize: 34 * theme.u; font.family: theme.font
        visible: !menu.atYBeginning
    }
    ListView {
        id: menu
        anchors { top: header.bottom; left: parent.left; topMargin: 64 * theme.u; leftMargin: 90 * theme.u }
        width: 540 * theme.u
        spacing: 14 * theme.u
        readonly property real rowH: 110 * theme.u
        height: root.menuRows * rowH + (root.menuRows - 1) * spacing
        clip: true; interactive: false
        model: root.pages
        currentIndex: root.section
        onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
        highlightMoveDuration: 0
        delegate:
            Rectangle {
                readonly property bool cur: index === root.section
                readonly property bool sel: cur && !root.inPage
                width: menu.width; height: menu.rowH; radius: 24 * theme.u
                color: sel ? theme.highlight : (cur ? "#2b4566" : theme.tile)
                border.color: sel ? "white" : "transparent"; border.width: 8 * theme.u
                Rectangle {   // "this page is open" bar while the remote is on the page
                    visible: parent.cur && root.inPage
                    width: 12 * theme.u; height: parent.height - 30 * theme.u; radius: 6 * theme.u
                    anchors { left: parent.left; leftMargin: 10 * theme.u; verticalCenter: parent.verticalCenter }
                    color: theme.highlight
                }
                Row {
                    anchors { left: parent.left; leftMargin: 36 * theme.u; verticalCenter: parent.verticalCenter }
                    spacing: 26 * theme.u
                    Text { textFormat: Text.PlainText; text: modelData.icon; font.pixelSize: 54 * theme.u; font.family: theme.emoji
                           anchors.verticalCenter: parent.verticalCenter }
                    Text { textFormat: Text.PlainText;
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.title
                        color: parent.parent.sel ? theme.highlightText : theme.text
                        font.pixelSize: 48 * theme.u; font.bold: true; font.family: theme.font
                    }
                }
            }
    }
    Text { textFormat: Text.PlainText;
        anchors { top: menu.bottom; horizontalCenter: menu.horizontalCenter; topMargin: 2 * theme.u }
        text: "▼"; color: theme.dim; font.pixelSize: 34 * theme.u; font.family: theme.font
        visible: !menu.atYEnd
    }

    Rectangle {
        id: pageBox
        anchors { top: header.bottom; bottom: hint.top; left: menu.right; right: parent.right
                  topMargin: 40 * theme.u; bottomMargin: 26 * theme.u; leftMargin: 50 * theme.u; rightMargin: 90 * theme.u }
        radius: 28 * theme.u; color: theme.panel
        border.color: root.inPage ? "#3d5a80" : "transparent"; border.width: 4 * theme.u

        // Status -----------------------------------------------------------------
        Item {
            anchors.fill: parent; anchors.margins: 30 * theme.u
            visible: root.page === "status"
            Rectangle {
                id: banner
                width: parent.width; height: 100 * theme.u; radius: 18 * theme.u
                color: backend.diagnosticsBusy && backend.diagnostics.length === 0 ? theme.tile
                       : (backend.diagnosticsStatus === "ok" ? "#1f5135" : (backend.diagnosticsStatus === "warn" ? "#5c4512" : "#5c1f1f"))
                Text { textFormat: Text.PlainText;
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                              leftMargin: 30 * theme.u; rightMargin: 30 * theme.u }
                    elide: Text.ElideRight
                    text: backend.diagnosticsBusy ? "Checking…" : backend.diagnosticsSummary
                    color: "white"; font.pixelSize: 46 * theme.u; font.bold: true; font.family: theme.font
                }
            }
            SettingsList {
                id: statusList; theme: root.theme; compact: true
                anchors { top: banner.bottom; bottom: parent.bottom; left: parent.left; right: parent.right
                          topMargin: 10 * theme.u }
                active: root.inPage && root.page === "status"
                model: {
                    var out = [], sec = ""
                    var facts = backend.diagnostics
                    for (var i = 0; i < facts.length; i++) {
                        if (facts[i].section !== sec) { sec = facts[i].section; out.push({ header: true, title: sec }) }
                        out.push({ title: facts[i].label, detail: facts[i].value, status: facts[i].status })
                    }
                    return out
                }
            }
        }

        // Wi-Fi ----------------------------------------------------------------------
        Item {
            anchors.fill: parent; anchors.margins: 30 * theme.u
            visible: root.page === "wifi"
            Text { textFormat: Text.PlainText;
                id: wifiNow
                width: parent.width; wrapMode: Text.WordWrap
                text: {
                    var s = backend.wifiStatus
                    return s.connected ? "Connected to  " + s.ssid
                         : (s.note ? s.note : (s.available === undefined ? "" : "Not connected to Wi-Fi"))
                }
                color: backend.wifiStatus.connected ? theme.text : theme.warn
                font.pixelSize: 44 * theme.u; font.bold: true; font.family: theme.font
            }
            Text { textFormat: Text.PlainText;
                id: wifiMockNote
                anchors.top: wifiNow.bottom; anchors.topMargin: 8 * theme.u
                width: parent.width; wrapMode: Text.WordWrap
                visible: backend.wifiMock
                text: "Test mode: these are pretend networks. Any password of 8 or more characters works."
                color: theme.dim; font.pixelSize: 34 * theme.u; font.family: theme.font
            }
            SettingsList {
                id: wifiList; theme: root.theme
                anchors { top: backend.wifiMock ? wifiMockNote.bottom : wifiNow.bottom; bottom: parent.bottom; left: parent.left; right: parent.right
                          topMargin: 24 * theme.u }
                active: root.inPage && root.page === "wifi"
                model: root.wifiRows
            }
            Rectangle {
                visible: backend.wifiBusy === "scan"
                anchors { right: parent.right; top: parent.top }
                width: scanText.implicitWidth + 50 * theme.u; height: 70 * theme.u; radius: 35 * theme.u
                color: theme.tile
                Text { textFormat: Text.PlainText; id: scanText; anchors.centerIn: parent; text: "Looking for networks…"
                       color: theme.text; font.pixelSize: 34 * theme.u; font.family: theme.font }
            }
        }

        // Movie drive ------------------------------------------------------------------
        Item {
            anchors.fill: parent; anchors.margins: 30 * theme.u
            visible: root.page === "drive"
            Text { textFormat: Text.PlainText;
                id: driveNow
                width: parent.width; wrapMode: Text.WordWrap
                text: "Movies and photos come from  " + backend.mediaRoot
                      + (backend.driveOk ? "" : "\n(no Movies or Photos folder there right now)")
                color: backend.driveOk ? theme.text : theme.warn
                font.pixelSize: 44 * theme.u; font.bold: true; font.family: theme.font
            }
            SettingsList {
                id: driveList; theme: root.theme
                anchors { top: driveNow.bottom; bottom: parent.bottom; left: parent.left; right: parent.right
                          topMargin: 24 * theme.u }
                active: root.inPage && root.page === "drive"
                model: backend.mediaChoices.map(function(r) {
                    return { title: r.title, detail: r.detail, mark: r.current ? "✓" : "", kind: r.kind, path: r.path }
                })
            }
        }

        // Back to TV -----------------------------------------------------------------------
        Item {
            anchors.fill: parent; anchors.margins: 30 * theme.u
            visible: root.page === "tv"
            Text { textFormat: Text.PlainText;
                id: tvNow
                width: parent.width; wrapMode: Text.WordWrap
                text: "“Back to TV” switches the TV to  HDMI " + backend.tvPort
                      + (backend.tvBusy ? "\nLooking for devices on the TV's inputs…" : "")
                color: theme.text; font.pixelSize: 44 * theme.u; font.bold: true; font.family: theme.font
            }
            SettingsList {
                id: tvList; theme: root.theme
                anchors { top: tvNow.bottom; bottom: parent.bottom; left: parent.left; right: parent.right
                          topMargin: 24 * theme.u }
                active: root.inPage && root.page === "tv"
                model: backend.tvPorts.map(function(r) {
                    return { title: r.title, detail: r.detail, mark: r.current ? "✓" : "",
                             right: r.own ? "this box" : "" }
                })
            }
        }

        // Remote buttons ------------------------------------------------------------------
        Item {
            anchors.fill: parent; anchors.margins: 30 * theme.u
            visible: root.page === "remote"
            Text { textFormat: Text.PlainText;
                id: remoteNow
                width: parent.width; wrapMode: Text.WordWrap
                text: backend.remoteInfo.standard ? "Using the standard buttons" : "Using buttons taught on this box"
                color: theme.text; font.pixelSize: 44 * theme.u; font.bold: true; font.family: theme.font
            }
            Text { textFormat: Text.PlainText;
                id: remoteHeard
                anchors.top: remoteNow.bottom; anchors.topMargin: 8 * theme.u
                width: parent.width; wrapMode: Text.WordWrap
                text: (backend.remoteInfo.receivers.length
                      ? "Remotes it can hear:  " + backend.remoteInfo.receivers.join(",  ")
                      : "No remote receiver found (IR receiver unplugged? HDMI-CEC off?)")
                      + (backend.tvShowing ? "\nThe TV is showing:  " + backend.tvShowing : "")
                color: backend.remoteInfo.receivers.length ? theme.dim : theme.warn
                font.pixelSize: 34 * theme.u; font.family: theme.font
            }
            SettingsList {
                id: remoteList; theme: root.theme
                anchors { top: remoteHeard.bottom; bottom: parent.bottom; left: parent.left; right: parent.right
                          topMargin: 24 * theme.u }
                active: root.inPage && root.page === "remote"
                model: root.remoteRows
            }
        }

        // Slideshow ----------------------------------------------------------------------
        Item {
            anchors.fill: parent; anchors.margins: 30 * theme.u
            visible: root.page === "slides"
            Text { textFormat: Text.PlainText;
                id: slidesNow
                width: parent.width; wrapMode: Text.WordWrap
                text: "Each photo shows for  " + backend.slideSeconds + " seconds"
                color: theme.text; font.pixelSize: 44 * theme.u; font.bold: true; font.family: theme.font
            }
            SettingsList {
                id: slidesList; theme: root.theme
                anchors { top: slidesNow.bottom; bottom: parent.bottom; left: parent.left; right: parent.right
                          topMargin: 24 * theme.u }
                active: root.inPage && root.page === "slides"
                model: root.slideRows
                function pick(sec) {   // start on the current choice (or the nearest one)
                    var best = 0
                    for (var i = 1; i < root.slideRows.length; i++)
                        if (Math.abs(root.slideRows[i].seconds - sec) < Math.abs(root.slideRows[best].seconds - sec)) best = i
                    first(); move(best)
                }
            }
        }

        // Restart ------------------------------------------------------------------------
        Item {
            anchors.fill: parent; anchors.margins: 30 * theme.u
            visible: root.page === "restart"
            SettingsList {
                id: restartList; theme: root.theme
                anchors.fill: parent
                active: root.inPage && root.page === "restart"
                model: root.restartRows
            }
        }

        // Leave ----------------------------------------------------------------------------
        Column {
            anchors.centerIn: parent; width: parent.width * 0.8
            visible: root.page === "leave"
            spacing: 30 * theme.u
            Text { textFormat: Text.PlainText;
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: "Press OK to go back to Home Movies."
                color: theme.text; font.pixelSize: 56 * theme.u; font.bold: true; font.family: theme.font
            }
            Text { textFormat: Text.PlainText;
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: "Settings also close by themselves after 5 minutes without a button press."
                color: theme.dim; font.pixelSize: 40 * theme.u; font.family: theme.font
            }
        }
    }

    Text { textFormat: Text.PlainText;
        id: hint
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 36 * theme.u }
        text: !root.inPage ? "▲ ▼  to choose        OK  to open        BACK  to leave settings"
              : (root.page === "status" ? "▲ ▼  to scroll        OK  to check again        BACK  to the menu"
                 : "▲ ▼  to choose        OK  to pick        BACK  to the menu")
        color: theme.dim; font.pixelSize: 38 * theme.u; font.family: theme.font
    }

    // --- Overlays ------------------------------------------------------------------------
    OnScreenKeyboard {
        id: kb; theme: root.theme
        anchors.fill: parent
        visible: false
        onVisibleChanged: if (!visible && root.overlay === "keyboard") root.overlay = ""
        onCanceled: root.overlay = ""
        onAccepted: (text) => {
            root.overlay = ""
            if (root.kbPurpose === "wifi-name") {
                if (text.trim() === "") return
                root.kbSsid = text
                root.kbPurpose = "wifi-password"
                kb.open("Password for " + text + "  (leave empty if none)", "", true, 63)
                root.overlay = "keyboard"
            } else if (root.kbPurpose === "wifi-password") {
                root.connect(root.kbSsid, text, root.kbHidden)
            } else if (root.kbPurpose === "media-path") {
                var res = backend.chooseMedia(text)
                root.showResult(res.ok, res.message)
            }
        }
    }

    Rectangle {
        anchors.fill: parent; color: "#d0000000"
        visible: root.overlay === "busy" || root.overlay === "result" || root.overlay === "confirm"
        Rectangle {
            anchors.centerIn: parent
            width: parent.width * 0.7; height: msgText.implicitHeight + 200 * theme.u
            radius: 30 * theme.u
            color: root.overlay === "busy" || root.overlay === "confirm" ? theme.tile : (root.resultOk ? "#1f5135" : "#7a1f1f")
            border.color: "white"; border.width: 6 * theme.u
            Text { textFormat: Text.PlainText;
                id: msgText
                anchors { centerIn: parent; verticalCenterOffset: -20 * theme.u }
                width: parent.width - 120 * theme.u
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: root.overlay === "busy" ? root.busyText
                      : root.overlay === "confirm" ? root.confirmText
                      : root.resultText
                color: "white"; font.pixelSize: 56 * theme.u; font.family: theme.font
            }
            Text { textFormat: Text.PlainText;
                anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 30 * theme.u }
                text: root.overlay === "busy" ? "Please wait"
                      : root.overlay === "confirm"
                        ? (root.confirmKind === "off" ? "OK  to turn off        BACK  to cancel" : "OK  to restart        BACK  to cancel")
                      : "Press any button"
                color: theme.dim; font.pixelSize: 36 * theme.u; font.family: theme.font
            }
        }
    }

    // Teaching / testing remote buttons: everything comes from the backend (raw remote
    // buttons); ordinary key presses are ignored meanwhile (see handle()).
    Rectangle {
        id: learnBox
        anchors.fill: parent; color: theme.bg
        visible: root.overlay === "learn"
        readonly property var st: backend.remoteLearn
        readonly property bool testing: st.phase === "test"
        Column {
            anchors.centerIn: parent; width: parent.width * 0.8
            spacing: 40 * theme.u
            Text { textFormat: Text.PlainText;
                width: parent.width; horizontalAlignment: Text.AlignHCenter
                text: learnBox.testing ? "Test the new buttons" : "Teach the remote's buttons"
                color: theme.dim; font.pixelSize: 48 * theme.u; font.family: theme.font
            }
            Text { textFormat: Text.PlainText;
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: "Press  " + (learnBox.st.label || "")
                color: theme.text; font.pixelSize: 110 * theme.u; font.bold: true; font.family: theme.font
            }
            Row {          // one dot per button: done / now / to come
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 26 * theme.u
                Repeater {
                    model: learnBox.st.total || 0
                    Rectangle {
                        width: 40 * theme.u; height: width; radius: width / 2
                        color: index < learnBox.st.step ? theme.good : (index === learnBox.st.step ? theme.highlight : theme.tile)
                    }
                }
            }
            Text { textFormat: Text.PlainText;
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                visible: text !== ""
                text: learnBox.st.note || ""
                color: theme.warn; font.pixelSize: 50 * theme.u; font.bold: true; font.family: theme.font
            }
            Text { textFormat: Text.PlainText;
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: learnBox.testing
                      ? "Use the NEW buttons for this test.\nIf it isn't finished, the old buttons come back by themselves in " + learnBox.st.seconds + " seconds."
                      : "Taught so far:  " + ((learnBox.st.taught || []).join("  ") || "none")
                        + "\nStops by itself in " + learnBox.st.seconds + " seconds if no button comes; nothing changes."
                color: learnBox.testing ? theme.text : theme.dim
                font.pixelSize: 40 * theme.u; font.family: theme.font
            }
        }
    }

    Rectangle {
        anchors.fill: parent; color: theme.bg
        visible: root.overlay === "learnwake"
        Column {
            anchors.centerIn: parent; width: parent.width * 0.8
            spacing: 40 * theme.u
            Text { textFormat: Text.PlainText;
                width: parent.width; horizontalAlignment: Text.AlignHCenter
                text: "Teach the “Go to Home Movies” button"
                color: theme.dim; font.pixelSize: 48 * theme.u; font.family: theme.font
            }
            Text { textFormat: Text.PlainText;
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: "Press the button that should bring up Home Movies"
                color: theme.text; font.pixelSize: 80 * theme.u; font.bold: true; font.family: theme.font
            }
            Text { textFormat: Text.PlainText;
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: "Pick one nothing else uses (a colour button, Info, a number nobody needs):\n"
                      + "on any TV input it will switch the TV here.\n"
                      + "Stops by itself in " + backend.remoteWakeSeconds + " seconds if no button comes; nothing changes."
                color: theme.dim; font.pixelSize: 40 * theme.u; font.family: theme.font
            }
        }
    }
}
