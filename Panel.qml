import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Panel {
  id: root
  moduleName: "bsantos.mesh"
  ipcTarget: "bsantos.mesh"
  manageIpc: false

  property var snapshot: ({ agent: false, network: {}, kvm: "checking", kde: "checking", peers: [] })
  property string notice: ""

  // A cached component can read a newer manifest. Report the code loaded by Qt.
  readonly property string pluginVersion: "1.6.0"

  function request(action, target) {
    if (worker.running) return
    if (action !== "status") notice = ""
    if ((action === "lan" || action === "tailscale" || action === "prepare") && sharing) {
      notice = "stopFirst"
      return
    }
    if (action === "tailscale" && snapshot.hasTailscale === false) {
      action = "prepare"
      target = "tailscale"
    }
    if (action === "prepare" && (target === "lan" || target === "tailscale")) {
      const installer = scriptPath.replace(/mesh\.py$/, "install.sh")
      Quickshell.execDetached(["bash", installer, "--auto", target])
      return
    }
    if (action === "edge" && alignment.layout === "aligned")
      alignment = Object.assign({}, alignment, {layout: "pending"})
    worker.command = action === "status" && target === "welcome"
      ? ["bash", scriptPath.replace(/mesh\.py$/, "install.sh"), "--startup"]
      : ["python3", "-B", scriptPath, action, target || ""]
    worker.running = true
  }

  Component.onCompleted: Qt.callLater(function() {
    root.request("status", root.bar && ipc.enabled && !root.opened ? "welcome" : "")
  })
  Connections {
    target: mesh
    function onKvmActiveChanged() { Qt.callLater(root.request, "status") }
  }
  Timer {
    interval: 5500
    running: root.opened && root.notice !== ""
    onTriggered: root.notice = ""
  }
  readonly property bool checkForUpdates: snapshot.catalogCheckout === true
                                          && setting("checkForUpdates", false) === true
  property bool updateAvailable: false
  Timer {
    interval: 15 * 60 * 1000
    repeat: true
    triggeredOnStart: true
    running: root.bar !== null && ipc.enabled && root.checkForUpdates
    onTriggered: {
      if (!root.sharing && !mesh.busy && !catalogCheck.running) catalogCheck.running = true
    }
  }
  Process {
    id: catalogCheck
    command: ["python3", "-B", root.scriptPath, "checkCatalog"]
    environment: ({ GIT_TERMINAL_PROMPT: "0" })
    stdout: StdioCollector { id: catalogResult }
    onExited: function(code) {
      const available = code === 0 && catalogResult.text.trim() === '"available"'
      const widgets = bar && typeof bar.moduleWidgets === "function" ? bar.moduleWidgets(moduleName) : [root]
      for (const widget of widgets) widget.updateAvailable = available
    }
  }
  Commons.Translations { id: catalog; directory: Qt.resolvedUrl("i18n") }

  Process {
    id: worker
    environment: ({ MESH_UI_VERSION: root.pluginVersion })
    stdout: StdioCollector { id: output }
    onExited: function(code) {
      if (code !== 0) {
        root.notice = "failed"
        return
      }
      try {
        const result = JSON.parse(output.text)
        if (result === "refresh") Qt.callLater(root.request, "status")
        else if (result && typeof result.accent === "string" && !result.network) {
          const widgets = bar && typeof bar.moduleWidgets === "function" ? bar.moduleWidgets(moduleName) : [root]
          for (const widget of widgets)
            widget.snapshot = Object.assign({}, widget.snapshot, {accent: result.accent})
        }
        else if (typeof result === "object" && result) {
          if (root.recipientId && !result.peers.some(peer => peer.id === root.recipientId)) root.recipientId = ""
          if (root.snapshot.network?.ip !== result.network?.ip) root.alignment = ({})
          root.snapshot = result
          if (result.welcome === true && result.kvm !== "external")
            Qt.callLater(root.request, "prepare", "lan")
          if (result.resume === true) Qt.callLater(root.request, "start")
          root.measure()
          Qt.callLater(root.syncLayout)
        }
        else if (result !== "cancel") {
          root.notice = result
          if (result === "layoutError" || result === "syncInviteSent") Qt.callLater(root.request, "status")
        }
      } catch (error) {
        root.notice = "failed"
      }
    }
  }


  property var alignment: ({})

  // Coalesce events arriving during an edit. No timer runs while idle.
  property bool syncQueued: false
  function syncLayout() {
    if (!ipc.enabled || !snapshot.network?.ip) return
    syncQueued = true
    if (worker.running || reconciler.running) return
    syncQueued = false
    reconciler.running = true
  }
  Timer {
    id: settle
    interval: 150
    onTriggered: root.syncLayout()
  }
  Process {
    id: fileEvents
    readonly property string directory: root.alignment.releasePath?.replace(/\/release\.json$/, "") || ""
    command: ["inotifywait", "-m", "-r", "-q", "-e", "moved_to,close_write,delete",
              "--format", "%w%f", "--", directory]
    running: directory !== "" && ipc.enabled
    stdout: SplitParser {
      onRead: function(path) {
        if (path === root.alignment.peerPath || path === root.alignment.releasePath) settle.restart()
      }
    }
  }
  Connections {
    target: worker
    function onExited() { if (root.syncQueued) Qt.callLater(root.syncLayout) }
  }
  Connections {
    target: reconciler
    function onExited() { if (root.syncQueued) Qt.callLater(root.syncLayout) }
  }
  Process {
    id: reconciler
    environment: ({ MESH_UI_VERSION: root.pluginVersion })
    command: ["python3", "-B", root.scriptPath, "reconcile"]
    stdout: StdioCollector { id: synced }
    onExited: function(code) {
      if (worker.running) { root.syncQueued = true; return }
      try {
        const result = JSON.parse(synced.text)
        if (code !== 0 || !result.layout) throw Error()
        const widgets = bar && typeof bar.moduleWidgets === "function" ? bar.moduleWidgets(moduleName) : [root]
        for (const widget of widgets) {
          if (result.ip !== widget.snapshot.network?.ip) continue
          widget.alignment = result
          if (result.edge && result.edge !== widget.snapshot.network.edge)
            widget.snapshot = Object.assign({}, widget.snapshot, { network: Object.assign({}, widget.snapshot.network, {edge: result.edge}) })
        }
      } catch (error) { root.alignment = ({layout: "layoutError"}) }
    }
  }

  property var quality: ({})
  readonly property bool useAgent: snapshot.agent === true && (snapshot.network?.legacy === true || !snapshot.network?.ip)
  readonly property bool sharing: useAgent ? mesh.kvmActive : snapshot.kvm === "active"
  readonly property string scriptPath: decodeURIComponent(Qt.resolvedUrl("mesh.py").toString().replace(/^(file|qs):\/\//, ""))

  function switchInput() {
    if (worker.running || snapshot.kvm === "checking") return
    if (useAgent) mesh.toggleKvm()
    else if (snapshot.kvm === "external") notice = "externalActive"
    else if (snapshot.kvm !== "active" && snapshot.kvm !== "inactive") notice = "kvm." + snapshot.kvm
    else request(sharing ? "stop" : "start")
  }

  function measure(wake = false) {
    if (!snapshot.network?.ip || probe.running || !ipc.enabled) return
    if (!opened && !wake) return
    probe.command = ["python3", "-B", scriptPath, snapshot.reconnect ? "watch" : "probe"]
    probe.running = true
  }
  // logind sends this once on resume. No periodic network probes.
  Process {
    command: ["dbus-monitor", "--system", "type='signal',sender='org.freedesktop.login1',interface='org.freedesktop.login1.Manager',member='PrepareForSleep'"]
    running: !!root.snapshot.network?.ip && root.snapshot.reconnect === true && ipc.enabled
    stdout: SplitParser {
      onRead: line => { if (line.trim() === "boolean false") afterWake.restart() }
    }
  }
  Timer {
    id: afterWake
    interval: 2500
    onTriggered: {
      root.measure(true)
      root.syncLayout()
    }
  }
  Process {
    id: probe
    stdout: StdioCollector { id: probeOut }
    onExited: function(code) {
      try {
        const result = JSON.parse(probeOut.text)
        if (result.ip === root.snapshot.network?.ip) root.broadcastQuality(result)
      } catch (error) { root.quality = ({}) }
    }
  }
  function broadcastQuality(result) {
    const widgets = bar && typeof bar.moduleWidgets === "function" ? bar.moduleWidgets(moduleName) : [root]
    for (const widget of widgets) widget.quality = result
  }

  readonly property Item panelFlick: panel.loadedContent ? panel.loadedContent.panelFlick : null
  readonly property Item actionColumn: panel.loadedContent ? panel.loadedContent.actionColumn : null
  readonly property Item deviceColumn: panel.loadedContent ? panel.loadedContent.deviceColumn : null
  readonly property Item depsRow: panel.loadedContent ? panel.loadedContent.depsRow : null
  readonly property Item companionRow: panel.loadedContent ? panel.loadedContent.companionRow : null

  property string focusSection: "header"
  property int actionIndex: 0
  property int deviceIndex: 0
  property int deviceActionIndex: -1
  property bool cursorActive: false
  property bool showQr: false

  readonly property color foreground: bar ? bar.foreground : Commons.Color.foreground
  readonly property color urgent: bar ? bar.urgent : Commons.Color.urgent
  readonly property color accent: snapshot.accent || Commons.Color.accent
  readonly property color tint: snapshot.accent
      ? Qt.tint(accent, Qt.alpha(foreground, Math.abs(accent.hslLightness - foreground.hslLightness) > 0.62 ? 0.42 : 0))
      : Commons.Color.accent
  readonly property color dim: Qt.alpha(foreground, 0.64)
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  readonly property bool needsDeps: useAgent && (!mesh.kvmInstalled || !mesh.kdeInstalled)
  readonly property bool headerHasCursor: cursorActive && focusSection === "header"
  readonly property color hoverFill: bar ? Style.hoverFillFor(bar.foreground, root.tint) : "transparent"
  readonly property color selectedFill: bar ? Style.selectedFillFor(bar.foreground, root.tint) : "transparent"

  property string recipientId: ""
  readonly property var recipient: snapshot.peers.find(item => item.id === recipientId) || snapshot.peers[0] || null
  readonly property bool syncActive: useAgent ? mesh.clipSyncActive : recipient?.auto === true
  readonly property var deviceList: useAgent ? mesh.devices : snapshot.peers.map(item => ({
    id: item.id, name: item.name, online: true, isSelf: false, battery: -1, via: "KDE Connect"
  }))
  readonly property var quickActions: useAgent ? [
    { id: "shot", icon: "󰄀", title: catalog.t("shot"), subtitle: "Android", key: "X" },
    { id: "push", icon: "󰅇", title: catalog.t("clipboard"), subtitle: catalog.t("everyone"), key: "C" },
    { id: "pull", icon: "󰆏", title: catalog.t("pull"), subtitle: catalog.t("otherScreen"), key: "V" },
    { id: "url", icon: "󰖟", title: catalog.t("sendLink"), subtitle: catalog.t("everyone"), key: "U" },
    { id: "sync", icon: "󰑓", title: catalog.t("syncText"), subtitle: catalog.t(syncActive ? "on" : "off"), key: "S" }
  ] : recipient ? [
    { id: "clipboard", icon: "󰅇", title: catalog.t("clipboard"), subtitle: recipient.name },
    { id: "file", icon: "󰈔", title: catalog.t("file"), subtitle: recipient.name },
    { id: "link", icon: "󰖟", title: catalog.t("sendLink"), subtitle: recipient.name },
    { id: "sync", icon: "󰑓", title: catalog.t("syncText"), subtitle: catalog.t(syncActive ? "on" : "off") }
  ] : []

  function deviceActionCount(dev) {
    if (!dev || dev.isSelf) return 0
    return !useAgent || dev.role === "android" ? 3 : 4
  }

  function runDeviceAction(dev, actionIdx) {
    if (!dev) return
    if (!useAgent) {
      recipientId = dev.id
      if (actionIdx >= 0) request(["clipboard", "file", "ping"][actionIdx], dev.id)
      return
    }
    if (dev.isSelf || actionIdx === -1) {
      if (dev.isSelf) mesh.copyCompanionUrl()
      else if (dev.role === "android") mesh.deviceAction(dev.id, "ping")
      else mesh.pushClipboard(dev.id)
      return
    }
    if (actionIdx === 0) mesh.pushClipboard(dev.id)
    else if (actionIdx === 1) mesh.sendFilePicker(dev.id)
    else if (actionIdx === 2) mesh.deviceAction(dev.id, "ping")
    else if (actionIdx === 3 && dev.role !== "android") mesh.deviceAction(dev.id, "lock")
  }

  function ensureCursor() {
    if (!useAgent && focusSection === "companion") focusSection = "header"
    if (actionIndex < 0) actionIndex = 0
    if (actionIndex >= quickActions.length) actionIndex = quickActions.length - 1
    if (deviceIndex < 0) deviceIndex = 0
    if (root.deviceList.length > 0 && deviceIndex >= root.deviceList.length) deviceIndex = root.deviceList.length - 1
    if (focusSection === "deps" && !needsDeps) focusSection = "actions"
    if (focusSection === "devices") {
      if (root.deviceList.length === 0) {
        focusSection = "actions"
        deviceActionIndex = -1
      } else {
        var dev = root.deviceList[deviceIndex]
        var maxActions = deviceActionCount(dev)
        if (deviceActionIndex >= maxActions) deviceActionIndex = maxActions - 1
        if (deviceActionIndex < -1) deviceActionIndex = -1
      }
    } else {
      deviceActionIndex = -1
    }
  }

  function moveCursor(dx, dy) {
    if (panel.loadedContent?.controls.expanded) return
    if (!useAgent && !recipient) return
    cursorActive = true
    ensureCursor()

    if (dx !== 0 && focusSection === "devices") {
      var dev = root.deviceList[deviceIndex]
      var maxActions = deviceActionCount(dev)
      if (maxActions > 0) {
        if (dx > 0) {
          if (deviceActionIndex < maxActions - 1) deviceActionIndex++
        } else if (dx < 0) {
          if (deviceActionIndex > -1) deviceActionIndex--
        }
      }
      return
    }

    if (dx && focusSection === "actions") {
      if ((dx > 0 && actionIndex % 2 === 0 && actionIndex + 1 < quickActions.length)
          || (dx < 0 && actionIndex % 2 === 1)) actionIndex += dx
      return
    }
    if (dy === 0) return
    deviceActionIndex = -1

    if (focusSection === "header") {
      if (dy > 0) focusSection = needsDeps ? "deps" : "actions"
    } else if (focusSection === "deps") {
      if (dy < 0) focusSection = "header"
      else { focusSection = "actions"; actionIndex = 0 }
    } else if (focusSection === "actions") {
      if (dy < 0) {
        if (actionIndex >= 2) actionIndex -= 2
        else focusSection = needsDeps ? "deps" : "header"
      } else {
        if (actionIndex + 2 < quickActions.length) actionIndex += 2
        else if (actionIndex === 3 && quickActions.length === 5) actionIndex = 4
        else if (root.deviceList.length > 0) { focusSection = "devices"; deviceIndex = 0 }
        else if (useAgent) focusSection = "companion"
      }
    } else if (focusSection === "devices") {
      if (dy < 0) {
        if (deviceIndex > 0) deviceIndex--
        else { focusSection = "actions"; actionIndex = quickActions.length - 1 }
      } else {
        if (deviceIndex < root.deviceList.length - 1) deviceIndex++
        else if (useAgent) focusSection = "companion"
      }
    } else if (focusSection === "companion") {
      if (dy < 0) {
        if (root.deviceList.length > 0) { focusSection = "devices"; deviceIndex = root.deviceList.length - 1 }
        else { focusSection = "actions"; actionIndex = quickActions.length - 1 }
      }
    }

    ensureCursor()
    scrollCursorIntoView()
  }

  function activateCursor() {
    if (panel.loadedContent?.controls.expanded) return
    if (!useAgent && !recipient) return
    ensureCursor()
    if (focusSection === "header") {
      root.switchInput()
    } else if (focusSection === "deps") {
      mesh.installDeps()
    } else if (focusSection === "actions") {
      runQuickAction(quickActions[actionIndex].id)
    } else if (focusSection === "devices") {
      var dev = root.deviceList[deviceIndex]
      if (dev) runDeviceAction(dev, deviceActionIndex)
    } else if (focusSection === "companion") {
      mesh.copyCompanionUrl()
    }
  }

  function runQuickAction(id) {
    if (!useAgent) {
      if (recipient) request(id === "sync" ? (syncActive ? "autoOff" : "autoOn") : id, recipient.id)
      return
    }
    if (id === "shot") mesh.screenshotTo("android", false)
    else if (id === "push") mesh.pushClipboard("all")
    else if (id === "pull") mesh.pullClipboard("peer")
    else if (id === "url") mesh.sendClipboardUrl("all")
    else if (id === "sync") mesh.toggleClipSync()
  }

  function scrollItemIntoView(item) {
    if (!panelFlick || !item) return
    Qt.callLater(function() {
      if (!item || !panelFlick) return
      var margin = Style.space(6)
      var point = item.mapToItem(panelFlick.contentItem, 0, 0)
      var top = point.y
      var bottom = top + item.height
      var viewTop = panelFlick.contentY
      var viewBottom = viewTop + panelFlick.height
      var maxY = Math.max(0, panelFlick.contentHeight - panelFlick.height)
      if (top < viewTop + margin) panelFlick.contentY = Math.max(0, top - margin)
      else if (bottom > viewBottom - margin) panelFlick.contentY = Math.min(maxY, bottom + margin - panelFlick.height)
    })
  }

  function scrollCursorIntoView() {
    if (focusSection === "header" && panelFlick) panelFlick.contentY = 0
    else if (focusSection === "deps") scrollItemIntoView(depsRow)
    else if (focusSection === "actions" && actionColumn && actionIndex >= 0 && actionIndex < actionColumn.children.length)
      scrollItemIntoView(actionColumn.children[actionIndex])
    else if (focusSection === "devices" && deviceColumn && deviceIndex >= 0 && deviceIndex < deviceColumn.children.length)
      scrollItemIntoView(deviceColumn.children[deviceIndex])
    else if (focusSection === "companion") scrollItemIntoView(companionRow)
  }

  function roleIcon(role) {
    if (role === "laptop") return "󰌢"
    if (role === "android") return "󰄜"
    return "󰇅"
  }

  function deviceMeta(dev) {
    if (!dev) return ""
    var parts = []
    if (dev.ip) parts.push(dev.ip)
    if (dev.ip && dev.ip === quality.ip && typeof quality.ms === "number")
      parts.push(Commons.I18n.formatNumber(quality.ms, 1) + " ms")
    else if (dev.via) parts.push(dev.via)
    if (dev.battery >= 0) parts.push(String(dev.battery) + "%")
    if (dev.media) parts.push(String(dev.media))
    if (!dev.online && dev.lastSeen) parts.push(String(dev.lastSeen))
    return parts.join(" · ")
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  onOpenedChanged: {
    if (opened) {
      cursorActive = false
      deviceActionIndex = -1
      if (panelFlick) panelFlick.contentY = 0
      request("status")
      mesh.refresh()
      Qt.callLater(function() { if (panel.loadedContent) panel.loadedContent.forceActiveFocus() })
    } else {
      showQr = false
    }
  }

  Service {
    id: mesh
    available: root.useAgent
  }

  ShellIpc {
    id: ipc
    target: root.ipcTarget
    function open(): void { root.open() }
    function close(): void { root.close() }
    function show(): void { root.open() }
    function hide(): void { root.close() }
    function toggle(): void { root.toggle() }
    function refresh(): string { root.request("status"); mesh.refresh(); return "ok" }
    function status(): string { return root.useAgent ? mesh.statusText : root.snapshot.kvm }
    function version(): string { return root.pluginVersion }
    function uiVersion(): string { return root.pluginVersion }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰒍"
    active: root.sharing
    activeColor: root.tint
    useActiveColor: true
    dimmed: !root.sharing && !mesh.onlinePeers && !root.snapshot.peers.length
    tooltipText: "Omarchy Mesh"
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.RightButton) root.switchInput()
      else if (buttonCode === Qt.MiddleButton && root.useAgent) mesh.pushClipboard("all")
      else root.toggle()
    }

    Rectangle {
      visible: root.sharing || root.syncActive || mesh.onlinePeers > 0
      width: 5
      height: 5
      radius: 2.5
      anchors.right: parent.right
      anchors.top: parent.top
      anchors.rightMargin: 4
      anchors.topMargin: 5
      color: (root.sharing || root.syncActive) ? root.tint : root.foreground
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: panel.loadedContent
    contentWidth: panel.fittedContentWidth(Style.space(400))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Style.space(680))

    content: PanelKeyCatcher {
      id: keyCatcher
      property alias controls: controls
      property alias panelFlick: panelFlick
      property alias actionColumn: actionColumn
      property alias deviceColumn: deviceColumn
      property alias depsRow: depsRow
      property alias companionRow: companionRow
      implicitHeight: column.implicitHeight
      anchors.fill: parent

      onMoveRequested: function(dx, dy) {
        if (!root.cursorActive) { root.cursorActive = true; return }
        root.moveCursor(dx, dy)
      }
      onActivateRequested: if (root.cursorActive) root.activateCursor()
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onTextKey: function(t) {
        if (!root.useAgent) {
          if (t.toLowerCase() === "t") root.switchInput()
          if (t.toLowerCase() === "r") root.request("status")
          if (t.toLowerCase() === "s") root.runQuickAction("sync")
          if (t.toLowerCase() === "c") root.runQuickAction("clipboard")
          if (t.toLowerCase() === "u") root.runQuickAction("link")
          return
        }
        if (t === "t" || t === "T" || t === "K") root.switchInput()
        else if (t === "c" || t === "C") mesh.pushClipboard("all")
        else if (t === "v" || t === "V") mesh.pullClipboard("peer")
        else if (t === "u" || t === "U") mesh.sendClipboardUrl("all")
        else if (t === "s" || t === "S") mesh.toggleClipSync()
        else if (t === "x" || t === "X") mesh.screenshotTo("android", false)
        else if (t === "p" || t === "P") mesh.deviceAction("android", "ping")
        else if (t === "r" || t === "R") mesh.refresh()
      }

      Flickable {
        id: panelFlick
        anchors.fill: parent
        contentWidth: width
        contentHeight: column.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.VerticalFlick
        interactive: contentHeight > height
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
          id: column
          width: panelFlick.width - (panelFlick.contentHeight > panelFlick.height ? Style.space(12) : 0)
          spacing: Style.space(12)

          RowLayout {
            id: header
            width: parent.width
            spacing: Style.space(10)

            Rectangle {
              implicitWidth: Style.space(38)
              implicitHeight: implicitWidth
              radius: Style.space(11)
              color: Qt.alpha(root.tint, 0.15)
              Text {
                anchors.centerIn: parent
                text: "󰒍"
                color: root.tint
                font.family: root.fontFamily
                font.pixelSize: Style.space(21)
              }
            }
            ColumnLayout {
              Layout.fillWidth: true
              spacing: Style.space(3)
              RowLayout {
                spacing: Style.space(7)
                Text {
                  text: "Omarchy Mesh"
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.subtitle
                  font.bold: true
                  color: root.foreground
                }
                Text {
                  textFormat: Text.PlainText
                  text: root.pluginVersion ? "v" + root.pluginVersion : ""
                  color: Qt.alpha(root.foreground, 0.58)
                  font.family: root.fontFamily
                  font.pixelSize: Style.space(10)
                  Layout.alignment: Qt.AlignVCenter
                }
              }
              Text {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                text: root.sharing ? "KVM · " + catalog.t(root.snapshot.network?.edge || mesh.kvmEdge)
                                   : catalog.t(root.useAgent || root.snapshot.kvm === "inactive" ? "idle" : "kvm." + root.snapshot.kvm)
                elide: Text.ElideRight
                color: root.sharing ? root.tint : Qt.alpha(root.foreground, 0.68)
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
              }
            }
            ToggleSwitch {
              accent: root.tint
              checked: root.sharing
              busy: mesh.busy || worker.running
              hasCursor: root.headerHasCursor
              foreground: root.foreground
              onHovered: function(on) {
                if (on) { root.cursorActive = true; root.focusSection = "header" }
              }
              onToggled: root.switchInput()
            }
          }

          MeshPanel {
            id: controls
            tint: root.tint
            width: parent.width
            snapshot: root.snapshot
            alignment: root.alignment
            showUpdate: root.checkForUpdates && root.updateAvailable && !root.sharing
            onReviewUpdate: Quickshell.execDetached(["omarchy-launch-terminal", "-e", "omarchy", "plugin", "update", "bsantos.mesh"])
            quality: root.quality
            busy: worker.running
            notice: root.notice
            strings: catalog
            legacy: root.useAgent
            selectedId: root.recipientId
            onSelectPeer: deviceId => root.recipientId = deviceId
            onRequested: (action, target) => {
              if (action === "status") mesh.refresh()
              root.request(action, target)
            }
          }

          Column {
            width: parent.width
            spacing: Style.space(12)
            visible: !controls.expanded && (root.useAgent || !!root.recipient)
            Text {
              textFormat: Text.PlainText
              visible: mesh.actionStatus !== "" || mesh.lastError !== ""
              width: parent.width
              text: mesh.lastError !== "" ? mesh.lastError : mesh.actionStatus
              color: mesh.lastError !== "" ? root.urgent : root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.WordWrap
            }

            CursorSurface {
              id: depsRow
              visible: root.useAgent && root.needsDeps
              width: parent.width
              implicitHeight: depsLayout.implicitHeight + Style.spacing.rowPaddingX
              hasCursor: root.cursorActive && root.focusSection === "deps"
              foreground: root.foreground
              fill: root.hoverFill
              bordered: true

              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onEntered: { root.cursorActive = true; root.focusSection = "deps" }
                onClicked: mesh.installDeps()
              }

              RowLayout {
                id: depsLayout
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.margins: Style.space(10)
                spacing: Style.space(8)

                Text {
                  textFormat: Text.PlainText
                  text: "󰉉"
                  color: root.urgent
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.icon
                }

                ColumnLayout {
                  Layout.fillWidth: true
                  spacing: Style.space(1)

                  Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: "Instalar pacotes de integração"
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.body
                    elide: Text.ElideRight
                  }

                  Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: "Faltando: "
                      + (!mesh.kvmInstalled ? "lan-mouse " : "")
                      + (!mesh.kdeInstalled ? "kdeconnect" : "")
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    elide: Text.ElideRight
                  }
                }
              }
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(8)

              PanelSectionHeader {
                text: catalog.t("actions")
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              GridLayout {
                id: actionColumn
                columns: 2
                uniformCellWidths: true
                width: parent.width
                rowSpacing: Style.space(6)
                columnSpacing: Style.space(6)

                Repeater {
                  model: root.quickActions
                  CursorSurface {
                    id: actionRow
                    required property var modelData
                    required property int index

                    Layout.columnSpan: root.useAgent && modelData.id === "sync" ? 2 : 1
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    implicitHeight: actionInner.implicitHeight + Style.space(16)
                    color: hasCursor ? Qt.alpha(root.tint, 0.21) : current ? currentFill : Qt.alpha(root.foreground, 0.055)
                    radius: Style.space(10)
                    hasCursor: root.cursorActive && root.focusSection === "actions" && root.actionIndex === index
                    current: (modelData.id === "sync" && root.syncActive)
                    foreground: root.foreground
                    fill: root.hoverFill
                    currentFill: Qt.alpha(root.tint, 0.12)

                    MouseArea {
                      anchors.fill: parent
                      hoverEnabled: true
                      cursorShape: Qt.PointingHandCursor
                      onEntered: {
                        root.cursorActive = true
                        root.focusSection = "actions"
                        root.actionIndex = actionRow.index
                      }
                      onClicked: root.runQuickAction(actionRow.modelData.id)
                    }

                    RowLayout {
                      id: actionInner
                      anchors.left: parent.left
                      anchors.right: parent.right
                      anchors.verticalCenter: parent.verticalCenter
                      anchors.leftMargin: Style.space(10)
                      anchors.rightMargin: Style.space(10)
                      spacing: Style.space(10)

                      Text {
                        textFormat: Text.PlainText
                        text: actionRow.modelData.icon
                        color: root.tint
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.icon
                        Layout.alignment: Qt.AlignVCenter
                      }

                      ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Style.space(1)

                        Text {
                          textFormat: Text.PlainText
                          Layout.fillWidth: true
                          text: actionRow.modelData.title
                          color: root.foreground
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.body
                          elide: Text.ElideRight
                        }

                        Text {
                          textFormat: Text.PlainText
                          Layout.fillWidth: true
                          text: actionRow.modelData.subtitle
                          color: root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.caption
                          elide: Text.ElideRight
                        }
                      }
                      Rectangle {
                        visible: !!actionRow.modelData.key
                        implicitWidth: Style.space(18)
                        implicitHeight: implicitWidth
                        radius: Style.space(5)
                        color: Qt.alpha(root.foreground, 0.09)
                        Text {
                          anchors.centerIn: parent
                          text: actionRow.modelData.key || ""
                          color: root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.caption
                        }
                      }
                    }
                  }
                }
              }
            }

            PanelSeparator { foreground: root.foreground }

            Column {
              width: parent.width
              spacing: Style.space(8)

              PanelSectionHeader {
                text: catalog.t("devices")
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Column {
                id: deviceColumn
                width: parent.width
                spacing: Style.space(6)

                Repeater {
                  model: root.deviceList
                  CursorSurface {
                    id: devRow
                    required property var modelData
                    required property int index

                    width: deviceColumn.width
                    implicitHeight: devInner.implicitHeight + Style.spacing.rowPaddingX
                    hasCursor: root.cursorActive && root.focusSection === "devices" && root.deviceIndex === index && root.deviceActionIndex === -1
                    current: modelData.online === true && !modelData.isSelf
                    radius: Style.space(10)
                    color: hasCursor ? Qt.alpha(root.tint, 0.19) : Qt.alpha(root.foreground, 0.045)
                    foreground: root.foreground
                    fill: root.hoverFill
                    currentFill: Qt.alpha(root.tint, 0.12)

                    MouseArea {
                      anchors.fill: parent
                      hoverEnabled: true
                      cursorShape: Qt.PointingHandCursor
                      onEntered: {
                        root.cursorActive = true
                        root.focusSection = "devices"
                        root.deviceIndex = devRow.index
                        root.deviceActionIndex = -1
                      }
                      onClicked: root.runDeviceAction(devRow.modelData, -1)
                    }

                    RowLayout {
                      id: devInner
                      anchors.left: parent.left
                      anchors.right: parent.right
                      anchors.verticalCenter: parent.verticalCenter
                      anchors.leftMargin: Style.space(10)
                      anchors.rightMargin: Style.space(8)
                      spacing: Style.space(8)

                      Text {
                        textFormat: Text.PlainText
                        text: root.roleIcon(devRow.modelData.role)
                        color: devRow.modelData.online ? root.tint : root.dim
                        font.family: root.fontFamily
                        font.pixelSize: Style.font.icon
                        Layout.alignment: Qt.AlignVCenter
                      }

                      ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Style.space(1)

                        Text {
                          textFormat: Text.PlainText
                          Layout.fillWidth: true
                          text: String(devRow.modelData.name || devRow.modelData.id) + (devRow.modelData.isSelf ? " (Este)" : "")
                          color: devRow.modelData.online ? root.foreground : root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.body
                          elide: Text.ElideRight
                        }

                        Text {
                          textFormat: Text.PlainText
                          Layout.fillWidth: true
                          text: root.deviceMeta(devRow.modelData)
                          color: root.dim
                          font.family: root.fontFamily
                          font.pixelSize: Style.font.caption
                          elide: Text.ElideRight
                        }
                      }

                      PanelActionButton {
                        visible: !devRow.modelData.isSelf
                        hasCursor: root.cursorActive && root.focusSection === "devices" && root.deviceIndex === devRow.index && root.deviceActionIndex === 0
                        bordered: hasCursor
                        opacity: (root.cursorActive && root.focusSection === "devices" && root.deviceIndex === devRow.index && root.deviceActionIndex >= 0 && !hasCursor) ? 0.6 : 1.0
                        iconText: "󰅇"
                        tooltipText: "Enviar clipboard"
                        foreground: root.foreground
                        fontFamily: root.fontFamily
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.runDeviceAction(devRow.modelData, 0)
                      }

                      PanelActionButton {
                        visible: !devRow.modelData.isSelf
                        hasCursor: root.cursorActive && root.focusSection === "devices" && root.deviceIndex === devRow.index && root.deviceActionIndex === 1
                        bordered: hasCursor
                        opacity: (root.cursorActive && root.focusSection === "devices" && root.deviceIndex === devRow.index && root.deviceActionIndex >= 0 && !hasCursor) ? 0.6 : 1.0
                        iconText: "󰁯"
                        tooltipText: "Enviar arquivo"
                        foreground: root.foreground
                        fontFamily: root.fontFamily
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.runDeviceAction(devRow.modelData, 1)
                      }

                      PanelActionButton {
                        visible: !devRow.modelData.isSelf
                        hasCursor: root.cursorActive && root.focusSection === "devices" && root.deviceIndex === devRow.index && root.deviceActionIndex === 2
                        bordered: hasCursor
                        opacity: (root.cursorActive && root.focusSection === "devices" && root.deviceIndex === devRow.index && root.deviceActionIndex >= 0 && !hasCursor) ? 0.6 : 1.0
                        iconText: "󰂞"
                        tooltipText: "Ping / Notificar"
                        foreground: root.foreground
                        fontFamily: root.fontFamily
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: root.runDeviceAction(devRow.modelData, 2)
                      }

                      PanelActionButton {
                        visible: root.useAgent && !devRow.modelData.isSelf && devRow.modelData.role !== "android"
                        hasCursor: root.cursorActive && root.focusSection === "devices" && root.deviceIndex === devRow.index && root.deviceActionIndex === 3
                        bordered: hasCursor
                        opacity: (root.cursorActive && root.focusSection === "devices" && root.deviceIndex === devRow.index && root.deviceActionIndex >= 0 && !hasCursor) ? 0.6 : 1.0
                        iconText: "󰌾"
                        tooltipText: "Bloquear tela"
                        foreground: root.foreground
                        hoverColor: root.urgent
                        fontFamily: root.fontFamily
                        Layout.alignment: Qt.AlignVCenter
                        onClicked: mesh.deviceAction(devRow.modelData.id, "lock")
                      }
                    }
                  }
                }
              }
            }

            PanelSeparator { visible: root.useAgent; foreground: root.foreground }

            CursorSurface {
              id: companionRow
              visible: root.useAgent
              width: parent.width
              implicitHeight: compLayout.implicitHeight + Style.spacing.rowPaddingX
              hasCursor: root.cursorActive && root.focusSection === "companion"
              foreground: root.foreground
              fill: root.hoverFill

              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onEntered: { root.cursorActive = true; root.focusSection = "companion" }
                onClicked: mesh.copyCompanionUrl()
              }

              RowLayout {
                id: compLayout
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: Style.space(10)
                anchors.rightMargin: Style.space(10)
                spacing: Style.space(8)

                Text {
                  textFormat: Text.PlainText
                  text: "󰄜"
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.icon
                }

                ColumnLayout {
                  Layout.fillWidth: true
                  spacing: Style.space(1)

                  Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: "Web Companion (Android)"
                    color: root.foreground
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    elide: Text.ElideRight
                  }

                  Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: mesh.webCompanionUrl + " (clique para copiar)"
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.caption
                    elide: Text.ElideRight
                  }
                }

                PanelActionButton {
                  iconText: "󰐲"
                  tooltipText: root.showQr ? "Ocultar QR Code" : "Mostrar QR Code p/ Android"
                  foreground: root.foreground
                  hoverColor: root.accent
                  fontFamily: root.fontFamily
                  Layout.alignment: Qt.AlignVCenter
                  onClicked: root.showQr = !root.showQr
                }
              }
            }

            Rectangle {
              visible: root.showQr
              width: parent.width
              implicitHeight: qrCol.implicitHeight + Style.space(16)
              radius: Style.cornerRadius
              color: "#ffffff"
              Column {
                id: qrCol
                anchors.centerIn: parent
                spacing: Style.space(6)
                Image {
                  width: Style.space(160)
                  height: Style.space(160)
                  source: root.showQr ? ("http://127.0.0.1:9876/api/qr.png?t=" + Date.now()) : ""
                  fillMode: Image.PreserveAspectFit
                  cache: false
                  anchors.horizontalCenter: parent.horizontalCenter
                }
                Text {
                  textFormat: Text.PlainText
                  text: "Aponte a câmera do Android"
                  color: "#11151d"
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  anchors.horizontalCenter: parent.horizontalCenter
                }
              }
            }
          }
        }
      }
    }
  }
}
