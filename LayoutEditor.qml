import QtQuick
import qs.Commons
import qs.Commons as Commons

Item {
  id: editor
  required property string edge
  required property var strings
  property color tint: Commons.Color.accent
  property bool locked: false
  signal moved(string nextEdge)
  implicitHeight: Style.space(178)
  readonly property real tileWidth: Math.min(Style.space(110), width / 3.4)
  readonly property real tileHeight: Style.space(56)
  readonly property real dx: tileWidth + Style.space(10)
  readonly property real dy: tileHeight + Style.space(18)
  readonly property string previewEdge: dragEdge || edge
  property string dragEdge: ""

  Rectangle {
    anchors.fill: parent
    radius: Style.space(12)
    color: Qt.alpha(Commons.Color.popups.text, 0.045)
    border.color: Qt.alpha(Commons.Color.popups.text, 0.09)
    Canvas {
      anchors.fill: parent
      anchors.margins: Style.space(8)
      property color dots: Qt.alpha(Commons.Color.popups.text, 0.14)
      onDotsChanged: requestPaint()
      onPaint: {
        const ctx = getContext("2d")
        ctx.clearRect(0, 0, width, height)
        ctx.fillStyle = dots
        const step = Style.space(14)
        for (let x = width / 2 % step; x < width; x += step)
          for (let y = height / 2 % step; y < height; y += step) ctx.fillRect(x, y, 1.5, 1.5)
      }
    }
  }

  Repeater {
    id: screens
    model: [false, true]
    delegate: Rectangle {
      id: tile
      required property int index
      required property bool modelData
      readonly property bool remote: modelData
      readonly property bool moving: mouse.drag.active
      property real startX
      property real startY
      width: editor.tileWidth
      height: editor.tileHeight
      z: moving ? 2 : 1
      radius: Style.space(7)
      color: Qt.tint(Commons.Color.popups.background, Qt.alpha(remote ? editor.tint : Commons.Color.popups.text, remote ? 0.16 : 0.09))
      border.color: remote || moving ? editor.tint : Qt.alpha(Commons.Color.popups.text, 0.55)
      border.width: moving ? 2 : 1
      scale: moving ? 1.04 : 1
      Behavior on scale { NumberAnimation { duration: Style.duration(120); easing.type: Easing.OutCubic } }
      Rectangle {
        anchors.top: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        width: Style.space(5)
        height: Style.space(6)
        color: tile.border.color
        Rectangle {
          anchors.top: parent.bottom
          anchors.horizontalCenter: parent.horizontalCenter
          width: Style.space(28)
          height: Style.space(2)
          color: parent.color
        }
      }
      function place() {
        if (moving) return
        const direction = remote ? 1 : -1
        const horizontal = editor.edge === "left" ? -1 : editor.edge === "right" ? 1 : 0
        const vertical = editor.edge === "top" ? -1 : editor.edge === "bottom" ? 1 : 0
        x = (editor.width - width + direction * horizontal * editor.dx) / 2
        y = (editor.height - height + direction * vertical * editor.dy) / 2
      }
      Component.onCompleted: Qt.callLater(place)
      Connections {
        target: editor
        function onEdgeChanged() { Qt.callLater(tile.place) }
        function onWidthChanged() { Qt.callLater(tile.place) }
        function onDxChanged() { Qt.callLater(tile.place) }
        function onDyChanged() { Qt.callLater(tile.place) }
        function onHeightChanged() { Qt.callLater(tile.place) }
      }
      Text {
        anchors.centerIn: parent
        textFormat: Text.PlainText
        text: editor.strings.t(tile.remote ? "otherScreen" : "thisScreen")
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        color: tile.remote ? editor.tint : Commons.Color.popups.text
        font.bold: true
      }
      MouseArea {
        id: mouse
        anchors.fill: parent
        enabled: !editor.locked
        preventStealing: true
        cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
        drag.target: tile
        drag.minimumX: 0
        drag.maximumX: editor.width - tile.width
        drag.minimumY: 0
        drag.maximumY: editor.height - tile.height
        onPressed: { tile.startX = tile.x; tile.startY = tile.y }
        onPositionChanged: {
          if (!drag.active) return
          const sign = tile.remote ? 1 : -1
          const other = screens.itemAt(1 - tile.index)
          const xDelta = sign * (tile.x - other.x) / editor.dx
          const yDelta = sign * (tile.y - other.y) / editor.dy
          if (Math.max(Math.abs(tile.x - tile.startX), Math.abs(tile.y - tile.startY)) < Style.space(8)) editor.dragEdge = ""
          else if (Math.abs(xDelta) > Math.abs(yDelta)) editor.dragEdge = xDelta < 0 ? "left" : "right"
          else editor.dragEdge = yDelta < 0 ? "top" : "bottom"
        }
        onReleased: {
          if (editor.dragEdge && editor.dragEdge !== editor.edge) editor.moved(editor.dragEdge)
          editor.dragEdge = ""
          Qt.callLater(tile.place)
        }
        onCanceled: { editor.dragEdge = ""; Qt.callLater(tile.place) }
      }
    }
  }
}
