import QtQuick
import Quickshell
import Quickshell.Io

Item {
  id: root

  property bool available: false
  onAvailableChanged: if (available) refresh()
  readonly property string homeDir: Quickshell.env("HOME")
  readonly property string meshBin: homeDir + "/.local/bin/omarchy-mesh"

  property string selfId: "pc"
  property string selfIp: ""
  property bool tailscaleActive: false
  property bool kvmActive: false
  property bool kvmInstalled: false
  property string kvmEdge: "right"
  property bool clipSyncActive: false
  property bool kdeInstalled: false
  property bool daemonActive: false
  property int onlinePeers: 0
  property string statusText: "Checking..."
  property string webCompanionUrl: "http://127.0.0.1:9876"
  property var devices: []
  property string actionStatus: ""
  property string lastError: ""
  onLastErrorChanged: {
    if (lastError !== "") errorTimer.restart()
    else errorTimer.stop()
  }

  readonly property bool busy: actionProcess.running

  property string _statusOut: ""
  property string _statusErr: ""
  property string _actionOut: ""
  property string _actionErr: ""
  property string _pendingStatus: ""

  function refresh() {
    if (!available || statusProcess.running) return
    _statusOut = ""
    _statusErr = ""
    statusProcess.command = [meshBin, "status", "--json"]
    statusProcess.running = true
  }

  function applyStatus(raw) {
    try {
      var parsed = JSON.parse(raw)
      if (!parsed || typeof parsed !== "object") {
        lastError = "Resposta inválida do omarchy-mesh"
        return
      }
      selfId = String(parsed.self || "pc")
      selfIp = String(parsed.selfIp || "")
      tailscaleActive = parsed.tailscaleActive === true
      kvmActive = parsed.kvmActive === true
      kvmInstalled = parsed.kvmInstalled === true
      kvmEdge = String(parsed.kvmEdge || "right")
      clipSyncActive = parsed.clipSyncActive === true
      kdeInstalled = parsed.kdeInstalled === true
      daemonActive = parsed.daemonActive === true
      onlinePeers = Number(parsed.onlinePeers || 0)
      statusText = String(parsed.statusText || "Pronto")
      webCompanionUrl = String(parsed.webCompanionUrl || "http://127.0.0.1:9876")
      devices = parsed.devices instanceof Array ? parsed.devices : []
      lastError = ""
    } catch (e) {
      lastError = "Falha ao ler status do mesh"
    }
  }

  function runMesh(args, pendingText) {
    if (actionProcess.running) return
    _actionOut = ""
    _actionErr = ""
    _pendingStatus = pendingText || ""
    actionStatus = _pendingStatus
    lastError = ""
    actionProcess.command = [meshBin].concat(args)
    actionProcess.running = true
  }

  function toggleKvm() {
    runMesh(["kvm", "toggle"], kvmActive ? "Desligando KVM..." : "Ativando KVM...")
  }

  function toggleClipSync() {
    runMesh(["clip", "sync", "toggle"], "Alternando AutoSync...")
  }

  function pushClipboard(target) {
    var t = target || "all"
    runMesh(["clip", "push", t], "Enviando clipboard...")
  }

  function pullClipboard(target) {
    var t = target || "peer"
    runMesh(["clip", "pull", t], "Puxando clipboard...")
  }

  function sendClipboardUrl(target) {
    var t = target || "all"
    runMesh(["send", "--clipboard", t], "Enviando link...")
  }

  function sendFilePicker(target) {
    var t = target || "all"
    Quickshell.execDetached([meshBin, "send", "--pick", t])
    setActionNotice("Abrindo seletor de arquivo...")
  }

  function screenshotTo(target, region) {
    var args = ["screenshot", target || "android"]
    if (region) args.push("--region")
    Quickshell.execDetached([meshBin].concat(args))
    setActionNotice("Capturando tela...")
  }

  function deviceAction(target, act) {
    runMesh(["action", target, act], "Executando " + act + "...")
  }

  function copyCompanionUrl() {
    if (!webCompanionUrl) return
    Quickshell.execDetached(["wl-copy", "--", webCompanionUrl])
    setActionNotice("URL copiada: " + webCompanionUrl)
  }

  function installDeps() {
    var pkgs = "omarchy pkg add kdeconnect lan-mouse playerctl"
    Quickshell.execDetached([
      "omarchy-launch-floating-terminal-with-presentation",
      pkgs
    ])
    setActionNotice("Instalador aberto no terminal...")
  }

  function setActionNotice(msg) {
    actionStatus = String(msg || "")
    noticeTimer.restart()
  }

  function elide(s) {
    var t = String(s || "").replace(/\s+/g, " ").trim()
    return t.length > 110 ? t.substring(0, 107) + "..." : t
  }

  Timer {
    id: noticeTimer
    interval: 2600
    repeat: false
    onTriggered: root.actionStatus = ""
  }

  Timer {
    id: errorTimer
    interval: 4000
    repeat: false
    onTriggered: root.lastError = ""
  }

  Process {
    id: statusProcess
    running: false
    command: []
    stdout: StdioCollector { id: statusStdout; waitForEnd: true; onStreamFinished: root._statusOut = text }
    stderr: StdioCollector { id: statusStderr; waitForEnd: true; onStreamFinished: root._statusErr = text }
    onExited: function(exitCode) {
      var out = String(statusStdout.text || root._statusOut || "")
      var err = String(statusStderr.text || root._statusErr || "")
      if (exitCode === 0 && out !== "") {
        root.applyStatus(out)
      } else if (err !== "") {
        root.lastError = root.elide(err)
      }
    }
  }

  Process {
    id: actionProcess
    running: false
    command: []
    stdout: StdioCollector { id: actionStdout; waitForEnd: true; onStreamFinished: root._actionOut = text }
    stderr: StdioCollector { id: actionStderr; waitForEnd: true; onStreamFinished: root._actionErr = text }
    onExited: function(exitCode) {
      var out = String(actionStdout.text || root._actionOut || "")
      var err = String(actionStderr.text || root._actionErr || "")
      if (exitCode !== 0) {
        root.lastError = root.elide(err || out || "Comando falhou")
        root.actionStatus = ""
      } else {
        if (out.indexOf("kvm=true") !== -1) root.kvmActive = true
        else if (out.indexOf("kvm=false") !== -1) root.kvmActive = false


        if (out.indexOf("clipSync=true") !== -1) root.clipSyncActive = true
        else if (out.indexOf("clipSync=false") !== -1) root.clipSyncActive = false

        root.lastError = ""
        root.setActionNotice("Concluído")
      }
      root.refresh()
    }
  }
}
