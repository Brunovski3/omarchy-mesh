import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Column {
  id: panel
  required property var snapshot
  required property var strings
  property bool legacy: false
  property bool expanded: (!!snapshot.setup || !network.ip) && !legacy
  onGuideChanged: if (guide) expanded = true
  property bool sharingStep: false
  property string setupMode: "lan"
  readonly property bool guide: !legacy && (snapshot.setup === true || !network.ip)
  readonly property int step: !network.ip ? 1 : sharingStep ? 3 : 2
  property color tint: Commons.Color.accent
  readonly property color ink: Commons.Color.popups.text
  readonly property color signalColor: !measured ? Qt.alpha(ink, 0.5) : grade === "good" ? tint : grade === "fair" ? Commons.Color.warning : Commons.Color.urgent
  property bool kdeExpanded: false
  property var alignment: ({})
  property bool showUpdate: false
  signal reviewUpdate()
  readonly property bool syncNotice: ["syncFolderMissing", "syncInviteSent", "syncSetupUnavailable", "syncNoPeer", "syncAlreadyShared", "syncHelp", "syncPeerAdded", "syncIdCopied", "invalidSyncId", "syncNoInvite"].includes(notice)
  readonly property string syncStatus: typeof alignment.syncEnabled !== "boolean" ? "meshSyncChecking"
      : !alignment.syncEnabled ? "meshSyncOff" : alignment.layout === "unlinked" ? "meshSyncPaused" : "meshSyncOn"
  readonly property var arrows: ({left:"←", right:"→", top:"↑", bottom:"↓"})
  readonly property var reverse: ({left:"right", right:"left", top:"bottom", bottom:"top"})
  property var quality: ({})
  readonly property bool measured: quality.ip === network.ip && typeof quality.ms === "number"
  readonly property string grade: !measured ? "unknown" : quality.ms < 30 ? "good" : quality.ms < 100 ? "fair" : "slow"
  property string notice: ""
  property bool busy: false
  signal selectPeer(string deviceId)
  readonly property int current: Math.max(0, snapshot.peers.findIndex(item => item.id === selectedId))
  readonly property var peer: snapshot.peers[current] || null
  signal requested(string action, string target)
  readonly property var network: snapshot.network || ({})
  property string selectedId: ""
  spacing: Style.space(10)

  component Label: Text {
    textFormat: Text.PlainText
    color: Commons.Color.popups.text
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    elide: Text.ElideRight
  }

  component Action: Button {
    required property string action
    text: panel.strings.t(action)
    radius: Style.space(8)
    bordered: true
    enabled: !panel.busy
    opacity: enabled ? 1 : 0.5
    Layout.fillWidth: true
    onClicked: panel.requested(action, panel.peer ? panel.peer.id : "")
  }

  RowLayout {
    width: parent.width
    spacing: Style.space(8)
    Row {
      spacing: Style.space(2)
      Layout.alignment: Qt.AlignVCenter
      Repeater {
        model: 4
        Rectangle {
          required property int index
          width: Style.space(3)
          height: Style.space(5 + 3 * index)
          anchors.bottom: parent.bottom
          radius: width / 2
          color: panel.signalColor
          opacity: index < (panel.grade === "good" ? 4 : panel.grade === "fair" ? 3 : panel.measured ? 1 : 0) ? 1 : 0.3
        }
      }
    }
    Label {
      Layout.fillWidth: true
      text: panel.measured ? panel.strings.t(panel.grade).arg(Commons.I18n.formatNumber(panel.quality.ms, 1))
                           : panel.strings.t(panel.network.ip ? "unknown" : "chooseNetwork")
      color: panel.signalColor
      font.pixelSize: Style.font.caption
      wrapMode: Text.Wrap
    }
    Label {
      visible: !!panel.network.mode
      text: panel.network.mode ? panel.strings.t(panel.network.mode) : ""
      color: Qt.alpha(panel.ink, 0.65)
      font.pixelSize: Style.font.caption
    }
    Button {
      iconText: "󰑐"
      tooltipText: panel.strings.t("status")
      enabled: !panel.busy
      onClicked: panel.requested("status", "")
    }
  }

  Rectangle {
    width: parent.width
    visible: !!panel.network.ip && !!panel.alignment.layout && panel.alignment.layout !== "unlinked"
    height: Style.space(32)
    radius: Style.space(9)
    readonly property color statusColor: panel.alignment.layout === "aligned" ? panel.tint : panel.alignment.layout === "pending" ? Commons.Color.warning : Commons.Color.urgent
    color: Qt.alpha(statusColor, 0.09)
    RowLayout {
      anchors.fill: parent
      anchors.leftMargin: Style.space(11)
      anchors.rightMargin: Style.space(11)
      spacing: Style.space(8)
      Rectangle {
        implicitWidth: Style.space(7)
        implicitHeight: implicitWidth
        radius: width / 2
        color: parent.parent.statusColor
      }
      Label {
        Layout.fillWidth: true
        text: panel.alignment.layout ? panel.strings.t(panel.alignment.layout) : ""
        color: parent.parent.statusColor
        font.pixelSize: Style.font.caption
      }
      Label {
        text: panel.alignment.peerVersion ? panel.strings.t("peerVersion").arg(panel.alignment.peerVersion)
            : panel.alignment.peerVersionUnknown ? panel.strings.t("peerVersionUnknown") : ""
        font.pixelSize: Style.font.caption
        color: Qt.alpha(panel.ink, 0.72)
      }
    }
  }
  Label {
    width: parent.width
    visible: panel.alignment.peerBehind === true
    text: panel.strings.t("peerBehind")
    font.pixelSize: Style.font.caption
    color: Qt.alpha(panel.ink, 0.72)
    wrapMode: Text.Wrap
  }
  Label {
    width: parent.width
    visible: !!panel.alignment.updateIssue
    text: visible ? panel.strings.t(panel.alignment.updateIssue) : ""
    wrapMode: Text.Wrap
    font.pixelSize: Style.font.caption
    color: Qt.alpha(panel.ink, 0.75)
  }
  Button {
    width: parent.width
    visible: panel.showUpdate
    text: panel.strings.t("reviewUpdate")
    bordered: true
    enabled: !panel.busy
    onClicked: panel.reviewUpdate()
  }
  Button {
    width: parent.width
    visible: !!panel.alignment.signer
    text: panel.strings.t("verifyKey")
    bordered: true
    enabled: !panel.busy
    onClicked: panel.requested("trust", panel.alignment.signer)
  }
  Button {
    width: parent.width
    visible: !!panel.alignment.update
    text: panel.strings.t("upgrade").arg(panel.alignment.update || "")
    radius: Style.space(8)
    bordered: true
    enabled: !panel.busy
    onClicked: panel.requested("upgrade", panel.alignment.update)
  }

  Rectangle {
    width: parent.width
    height: Style.space(36)
    color: Qt.alpha(panel.ink, 0.07)
    radius: Style.space(10)
    Row {
      anchors.fill: parent
      anchors.margins: Style.space(3)
      Repeater {
        model: ["overview", "screens"]
        Rectangle {
          required property int index
          required property string modelData
          readonly property bool chosen: panel.expanded === (index === 1)
          width: parent.width / 2
          height: parent.height
          radius: Style.space(8)
          color: chosen ? Qt.alpha(panel.tint, 0.19) : tabs.containsMouse ? Qt.alpha(panel.ink, 0.06) : "transparent"
          Label {
            anchors.centerIn: parent
            text: panel.strings.t(parent.modelData)
            color: parent.chosen ? panel.tint : panel.ink
            font.bold: parent.chosen
          }
          MouseArea {
            id: tabs
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: panel.expanded = parent.index === 1
          }
        }
      }
    }
  }

  RowLayout {
    width: parent.width
    visible: panel.expanded
    spacing: Style.space(6)
    Label {
      Layout.fillWidth: true
      text: panel.strings.t("accent")
      font.pixelSize: Style.font.caption
      color: Qt.alpha(panel.ink, 0.8)
    }
    Repeater {
      model: ["#70d6c4", "#81b4ff", "#bb9af7", "#ff84ad", "#f5b76c", "#a4da75"]
      Rectangle {
        required property string modelData
        implicitWidth: Style.space(23)
        implicitHeight: implicitWidth
        radius: width / 2
        color: "transparent"
        border.color: panel.snapshot.accent === modelData ? panel.ink : pick.containsMouse ? panel.tint : "transparent"
        Rectangle {
          anchors.centerIn: parent
          width: parent.width - Style.space(7)
          height: width
          radius: width / 2
          color: parent.modelData
        }
        MouseArea {
          id: pick
          anchors.fill: parent
          hoverEnabled: true
          enabled: !panel.busy
          cursorShape: Qt.PointingHandCursor
          onClicked: panel.requested("accent", parent.modelData)
        }
      }
    }
    Button {
      iconText: "󰏘"
      tooltipText: panel.strings.t("custom")
      enabled: !panel.busy
      onClicked: panel.requested("accent", "custom")
    }
    Button {
      text: panel.strings.t("theme")
      selected: !panel.snapshot.accent
      radius: Style.space(8)
      enabled: !panel.busy
      onClicked: panel.requested("accent", "theme")
    }
  }

  Rectangle {
    width: parent.width
    visible: panel.expanded && panel.guide
    implicitHeight: guideContent.height + Style.space(28)
    radius: Style.space(12)
    color: Qt.alpha(panel.tint, 0.08)
    Column {
      id: guideContent
      anchors.centerIn: parent
      width: parent.width - Style.space(28)
      spacing: Style.space(11)
      Row {
        width: parent.width
        spacing: Style.space(5)
        Repeater {
          model: 3
          Rectangle {
            required property int index
            width: (guideContent.width - Style.space(10)) / 3
            height: Style.space(3)
            radius: height / 2
            color: index < panel.step ? panel.tint : Qt.alpha(panel.ink, 0.13)
          }
        }
      }
      Label {
        width: parent.width
        text: panel.step + " / 3   " + panel.strings.t("setupTitle" + panel.step)
        font.bold: true
        color: panel.tint
      }
      Label {
        width: parent.width
        wrapMode: Text.Wrap
        text: panel.strings.t("setupHelp" + panel.step)
      }
      RowLayout {
        width: parent.width
        visible: panel.step === 1
        Repeater {
          model: ["lan", "tailscale"]
          Button {
            required property string modelData
            Layout.fillWidth: true
            Layout.preferredWidth: 1
            text: panel.strings.t(modelData)
            selected: panel.setupMode === modelData
            bordered: true
            radius: Style.space(8)
            onClicked: panel.setupMode = modelData
          }
        }
      }
      Label {
        visible: panel.step === 1
        width: parent.width
        font.pixelSize: Style.font.caption
        color: panel.tint
        wrapMode: Text.Wrap
        text: panel.strings.t(panel.setupMode === "lan" ? "lanHelp" : "tailscaleHelp")
      }
      Button {
        visible: panel.step === 1
        width: parent.width
        text: panel.strings.t("prepare")
        enabled: !panel.busy
        bordered: true
        radius: Style.space(8)
        onClicked: panel.requested("prepare", panel.setupMode)
      }
      Label {
        visible: panel.step === 2
        width: parent.width
        text: panel.strings.t("otherScreen") + "  ·  " + (panel.network.ip || "")
        color: panel.tint
        font.pixelSize: Style.font.caption
      }
      RowLayout {
        width: parent.width
        visible: panel.step === 2
        Button {
          Layout.fillWidth: true
          text: panel.strings.t("pairMesh")
          bordered: true
          enabled: !panel.busy
          onClicked: panel.requested("prepare", panel.network.mode)
        }
        Button {
          Layout.fillWidth: true
          text: panel.strings.t("nextStep")
          bordered: true
          onClicked: panel.sharingStep = true
        }
      }
      RowLayout {
        width: parent.width
        visible: panel.step === 3
        Button {
          text: panel.strings.t("back")
          onClicked: panel.sharingStep = false
        }
        Action { action: "pair"; visible: panel.snapshot.kde !== "missing" }
        Action { action: "finishSetup"; selected: true }
      }
      Label {
        width: parent.width
        visible: !!panel.notice || (panel.step === 2 && panel.snapshot.kvm === "missing") || (panel.step === 3 && panel.snapshot.kde === "missing")
        text: panel.strings.t(panel.notice || (panel.step === 3 ? "kde.missing" : "kvm.missing"))
        wrapMode: Text.Wrap
        color: panel.tint
        font.pixelSize: Style.font.caption
      }
    }
  }

  Column {
    width: parent.width
    spacing: Style.space(10)
    visible: panel.expanded && !!panel.network.ip
    RowLayout {
      width: parent.width
      visible: !!panel.network.ip
      Label {
        Layout.fillWidth: true
        text: panel.strings.t("thisScreen") + "  " + panel.arrows[layout.previewEdge] + " " + panel.strings.t(layout.previewEdge)
        font.pixelSize: Style.font.caption
        color: Qt.alpha(panel.ink, 0.7)
      }
      Label {
        text: panel.strings.t("otherScreen") + "  " + panel.arrows[panel.reverse[layout.previewEdge]] + " " + panel.strings.t(panel.reverse[layout.previewEdge])
        color: panel.tint
        font.bold: true
      }
    }
    LayoutEditor {
      id: layout
      width: parent.width
      visible: !!panel.network.ip
      edge: panel.network.edge || "right"
      strings: panel.strings
      tint: panel.tint
      locked: panel.busy
      onMoved: nextEdge => panel.requested("edge", nextEdge)
    }
    RowLayout {
      width: parent.width
      visible: !!panel.network.ip
      spacing: Style.space(5)
      Repeater {
        model: ["left", "top", "bottom", "right"]
        Button {
          required property string modelData
          required property int index
          Layout.fillWidth: true
          Layout.preferredWidth: 1
          text: ["←", "↑", "↓", "→"][index]
          radius: Style.space(8)
          background: Qt.alpha(panel.ink, 0.05)
          accent: panel.tint
          selected: layout.previewEdge === modelData
          tooltipText: panel.strings.t(modelData)
          enabled: !panel.busy
          onClicked: panel.requested("edge", modelData)
        }
      }
    }
    Label {
      width: parent.width
      wrapMode: Text.Wrap
      font.pixelSize: Style.font.caption
      text: panel.strings.t(panel.notice && !panel.syncNotice && !panel.guide ? panel.notice : "dragHint")
      color: panel.notice ? panel.tint : Qt.alpha(panel.ink, 0.68)
    }
    Label {
      width: parent.width
      visible: !!panel.network.ip
      text: panel.strings.t("otherScreen") + "  ·  " + (panel.network.ip || "")
      font.pixelSize: Style.font.caption
      color: Qt.alpha(panel.ink, 0.65)
    }
    RowLayout {
      width: parent.width
      Action { action: "lan"; selected: panel.network.mode === action }
      Action { action: "tailscale"; selected: panel.network.mode === action }
    }
    RowLayout {
      width: parent.width
      visible: panel.snapshot.agent === true && !panel.legacy
      Action { action: "agentProfile" }
    }
    RowLayout {
      width: parent.width
      visible: !!panel.network.ip
      Action {
        action: "reconnect"
        selected: panel.snapshot.reconnect === true
        text: panel.strings.t(selected ? "reconnectOn" : "reconnectOff")
      }
      Action { action: "configure"; visible: !panel.legacy && !panel.guide && panel.snapshot.kvm !== "missing" }
    }
    RowLayout {
      width: parent.width
      visible: !panel.guide
      Button {
        visible: !panel.legacy
        Layout.fillWidth: true
        text: panel.strings.t("restartSetup")
        bordered: true
        onClicked: {
          panel.sharingStep = false
          panel.requested("restartSetup", "")
        }
      }
      Action { action: "showKey"; visible: !!panel.alignment.releasePath }
    }
    Label {
      width: parent.width
      visible: !!panel.alignment.releasePath
      text: panel.strings.t("postQuantumUpdates")
      wrapMode: Text.Wrap
      font.pixelSize: Style.font.caption
      color: Qt.alpha(panel.ink, 0.75)
    }
    Column {
      width: parent.width
      spacing: Style.space(6)
      RowLayout {
        width: parent.width
        Label {
          Layout.fillWidth: true
          text: panel.strings.t("meshSync")
          font.bold: true
        }
        Rectangle {
          implicitWidth: statusLabel.implicitWidth + Style.space(16)
          implicitHeight: statusLabel.implicitHeight + Style.space(8)
          radius: Style.space(7)
          readonly property color indicator: panel.syncStatus === "meshSyncOn" ? panel.tint
              : panel.syncStatus === "meshSyncPaused" ? Commons.Color.warning : Qt.alpha(panel.ink, 0.75)
          color: Qt.alpha(indicator, 0.12)
          Label {
            id: statusLabel
            anchors.centerIn: parent
            text: panel.strings.t(panel.syncStatus)
            color: parent.indicator
            font.pixelSize: Style.font.caption
            font.bold: true
          }
        }
      }
      Label {
        width: parent.width
        wrapMode: Text.Wrap
        font.pixelSize: Style.font.caption
        color: Qt.alpha(panel.ink, 0.72)
        visible: panel.syncStatus !== "meshSyncChecking"
        text: panel.strings.t(panel.syncNotice ? panel.notice
            : panel.syncStatus === "meshSyncPaused" ? "syncFolderMissing"
            : panel.alignment.syncEnabled ? "syncOnHelp"
            : panel.alignment.syncFolderReady ? "syncConfirmHelp" : "syncShareHelp")
      }
      RowLayout {
        width: parent.width
        visible: panel.syncStatus !== "meshSyncChecking"
        Action { action: "shareSync"; visible: !panel.alignment.syncFolderReady && !panel.alignment.syncEnabled }
        Action { action: "acceptSync"; visible: !panel.alignment.syncFolderReady && !panel.alignment.syncEnabled }
        Action {
          action: panel.alignment.syncEnabled ? "disableSync" : "enableSync"
          visible: panel.alignment.syncFolderReady === true || panel.alignment.syncEnabled === true
        }
      }
      Label {
        width: parent.width
        visible: panel.alignment.syncFolderReady === true || panel.alignment.syncEnabled === true
        text: panel.strings.t("syncTransferHelp")
        wrapMode: Text.Wrap
        font.pixelSize: Style.font.caption
        color: Qt.alpha(panel.ink, 0.8)
      }
      RowLayout {
        width: parent.width
        visible: panel.alignment.syncFolderReady === true || panel.alignment.syncEnabled === true
        Action { action: "openSyncManager" }
      }
      RowLayout {
        width: parent.width
        visible: panel.syncStatus !== "meshSyncChecking" && !panel.alignment.syncFolderReady
        Action { action: "copySyncId" }
        Action { action: "pairSyncPeer" }
      }
    }
  }

  Label {
    width: parent.width
    visible: panel.quality.retrying === true || panel.quality.failed === true
    text: panel.strings.t(panel.quality.retrying ? "retrying" : "failed")
  }
  Button {
    width: parent.width
    visible: panel.legacy && panel.expanded && panel.snapshot.kde !== "missing"
    text: "KDE Connect   " + (panel.kdeExpanded ? "−" : "+")
    bordered: true
    onClicked: panel.kdeExpanded = !panel.kdeExpanded
  }
  Column {
    width: parent.width
    spacing: Style.space(8)
    visible: panel.legacy ? panel.expanded && panel.kdeExpanded : !panel.expanded
    RowLayout {
      width: parent.width
      Label { Layout.fillWidth: true; text: "KDE Connect"; font.bold: true }
      Action { action: "pair"; visible: panel.snapshot.kde !== "missing"; Layout.fillWidth: false }
    }
    RowLayout {
      width: parent.width
      visible: !!panel.network.ip && panel.snapshot.kde === "ready"
      Action { action: "addAddress" }
    }
    Label {
      width: parent.width
      visible: !panel.peer
      text: panel.strings.t("kde." + panel.snapshot.kde)
      wrapMode: Text.Wrap
    }
    RowLayout {
      width: parent.width
      visible: !!panel.peer
      Label {
        Layout.fillWidth: true
        text: panel.peer ? panel.peer.name : ""
        color: panel.tint
        font.bold: true
      }
      Button {
        visible: panel.snapshot.peers.length > 1
        text: panel.strings.t("next")
        enabled: !panel.busy
        onClicked: {
          panel.selectPeer(panel.snapshot.peers[(panel.current + 1) % panel.snapshot.peers.length].id)
        }
      }
    }
    GridLayout {
      width: parent.width
      visible: panel.legacy && !!panel.peer
      columns: 2
      uniformCellWidths: true
      Action { action: "clipboard" }
      Action { action: "file" }
      Action { action: "link" }
      Action { action: "ping" }
    }
    RowLayout {
      width: parent.width
      visible: panel.legacy && panel.peer !== null && typeof panel.peer.auto === "boolean"
      Action {
        action: panel.peer?.auto ? "autoOff" : "autoOn"
        selected: panel.peer?.auto === true
      }
    }
  }
  Label {
    width: parent.width
    visible: panel.busy || (!panel.expanded && panel.notice !== "")
    text: panel.busy ? panel.strings.t("working") : (panel.notice ? panel.strings.t(panel.notice) : "")
    wrapMode: Text.Wrap
  }
}
