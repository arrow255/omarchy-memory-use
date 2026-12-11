import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Floors.js" as Floors

// Memory hogs: the programs holding the most RAM and GPU memory, each with
// Close and Kill. The row order is frozen when the card opens, so nothing
// moves under the mouse; numbers update in place, and Refresh re-sorts.
// Settings open in the same card, which keeps its size.
BarWidget {
  id: root
  moduleName: "io.github.arrow255.memory-use"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  readonly property string helper: decodeURIComponent(String(Qt.resolvedUrl("memhogs")).replace(/^file:\/\//, ""))
  // What this machine has, in MiB, from the helper: the floors' ceilings.
  property real ramTotalMb: 0
  property real vramTotalMb: 0
  // Whole-machine use, in bytes, for the section headers.
  property real ramUsed: 0
  property real vramUsed: 0
  function maxMb(name) {
    var total = name === "vramMinMb" && vramTotalMb > 0 ? vramTotalMb : ramTotalMb
    return total > 0 ? total : 1024 * 1024 * 1024
  }

  // Settings: shell.json, with what was just changed here winning until it
  // comes back from there.
  property var pending: ({})
  function pref(name, fallback) {
    return pending[name] !== undefined ? pending[name] : root.setting(name, fallback)
  }
  function floor(name) {
    var value = Number(pref(name, 300))
    if (value === 0 || pref(name, 300) === false) return 0  // off
    return isFinite(value) ? Math.max(Floors.MIN_MB, Math.min(Floors.ladder(maxMb(name)).slice(-1)[0], Math.round(value))) : 300
  }
  readonly property bool confirmClose: pref("confirmClose", false) === true
  readonly property bool confirmKill: pref("confirmKill", true) !== false
  readonly property int ramMinMb: floor("ramMinMb")
  readonly property int vramMinMb: floor("vramMinMb")

  property bool popupOpen: false
  property bool showSettings: false
  property bool loaded: false
  property bool gpu: false
  property var apps: ({})          // key -> program, from the latest read
  property var ramOrder: []        // frozen row order, keys
  property var vramOrder: []
  property bool reorderNext: true
  property string busyKey: ""      // the program an action is running on
  property string message: ""

  function close() { popupOpen = false }

  onPopupOpenChanged: {
    if (popupOpen) { message = ""; showSettings = false; reorder() }
  }

  function reorder() {
    reorderNext = true
    read()
  }

  function read() {
    if (listProc.running) return
    // An off list asks for nothing: a floor no program reaches.
    var off = "1073741824"
    listProc.command = ["python3", "-I", helper, "list",
                        "--ram-min", ramMinMb > 0 ? String(ramMinMb) : off,
                        "--vram-min", vramMinMb > 0 ? String(vramMinMb) : off]
    listProc.running = true
  }

  function applyList(text) {
    var data
    try { data = JSON.parse(text) } catch (e) { data = null }
    if (!data || typeof data !== "object" || !data.apps || !Array.isArray(data.ram) || !Array.isArray(data.vram)) {
      message = strings.t("error.failed")
      return
    }
    apps = data.apps
    gpu = data.gpu === true
    if (Number(data.ramTotal) > 0) ramTotalMb = Number(data.ramTotal) / (1024 * 1024)
    if (Number(data.vramTotal) > 0) vramTotalMb = Number(data.vramTotal) / (1024 * 1024)
    ramUsed = Number(data.ramUsed) || 0
    vramUsed = Number(data.vramUsed) || 0
    if (reorderNext) {
      ramOrder = data.ram.filter(function(k) { return !!data.apps[k] })
      vramOrder = data.vram.filter(function(k) { return !!data.apps[k] })
      reorderNext = false
    }
    loaded = true
  }

  function act(action, key) {
    var app = apps[key]
    if (!app || actionProc.running) return
    busyKey = key
    message = ""
    actionProc.appName = app.name
    actionProc.command = ["python3", "-I", helper, action, String(app.pid), String(app.start)]
    actionProc.running = true
  }

  function applyAction(text) {
    var result
    try { result = JSON.parse(text) } catch (e) { result = null }
    if (!result || result.ok !== true) {
      var code = result && typeof result.error === "string" ? result.error : "failed"
      var known = ["gone", "protected", "denied", "bad-args"].indexOf(code) >= 0
      message = known ? strings.t("error." + code).arg(actionProc.appName) : strings.t("error.failed")
    }
    busyKey = ""
    read()
  }

  function save(name, value) {
    var next = Object.assign({}, pending)
    next[name] = value
    pending = next
    saveProc.queue.push([name, value])
    saveNext()
    if (name === "ramMinMb" || name === "vramMinMb") Qt.callLater(reorder)
  }

  function saveNext() {
    if (saveProc.running || saveProc.queue.length === 0) return
    var item = saveProc.queue.shift()
    saveProc.command = ["omarchy", "bar", "set", "io.github.arrow255.memory-use", item[0], JSON.stringify(item[1]), "--json"]
    saveProc.running = true
  }

  // A floor moves at once on screen; it's saved, and the lists re-read,
  // once the person stops changing it.
  function stepFloor(name, direction, modifiers, repeating) {
    var f = Floors.factor((modifiers & Qt.ShiftModifier) !== 0, (modifiers & Qt.ControlModifier) !== 0)
    var current = name === "ramMinMb" ? ramMinMb : vramMinMb
    var next = Floors.step(current, direction, f, maxMb(name), repeating === true)
    if (next === current) return false
    var held = Object.assign({}, pending)
    held[name] = next
    pending = held
    floorSave.names[name] = true
    floorSave.restart()
    return true
  }

  Timer {
    id: floorSave
    property var names: ({})
    interval: 600
    onTriggered: {
      var names = Object.keys(floorSave.names)
      floorSave.names = {}
      for (var i = 0; i < names.length; i++) root.save(names[i], root.pending[names[i]])
    }
  }

  function floorText(mb) {
    if (mb <= 0) return strings.t("off")
    var parts = Floors.unitOf(mb)
    return strings.t(parts[1]).arg(Commons.I18n.formatNumber(parts[0], Floors.decimals(parts[0])))
  }

  function amount(bytes) {
    var mb = bytes / (1024 * 1024)
    if (mb >= 1024 * 1000) return strings.t("tb").arg(Commons.I18n.formatNumber(mb / (1024 * 1024), 1))
    if (mb >= 1000) return strings.t("gb").arg(Commons.I18n.formatNumber(mb / 1024, 1))
    return strings.t("mb").arg(Commons.I18n.formatNumber(Math.round(mb), 0))
  }

  // "12.4 / 31 GB": both in the total's unit; empty when the total is unknown.
  function usage(used, total) {
    if (!(total > 0)) return ""
    var unit = total >= Math.pow(1024, 4) ? "tb" : total >= Math.pow(1024, 3) ? "gb" : "mb"
    var div = unit === "tb" ? Math.pow(1024, 4) : unit === "gb" ? Math.pow(1024, 3) : Math.pow(1024, 2)
    var t = total / div
    var td = t >= 10 || unit === "mb" ? 0 : 1
    var ud = unit === "mb" ? 0 : 1
    return strings.t(unit).arg(Commons.I18n.formatNumber(used / div, ud) + " / " + Commons.I18n.formatNumber(t, td))
  }

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Process {
    id: listProc
    stdout: StdioCollector { id: listOut; onStreamFinished: root.applyList(listOut.text) }
  }

  Process {
    id: actionProc
    property string appName: ""
    stdout: StdioCollector { id: actionOut; onStreamFinished: root.applyAction(actionOut.text) }
  }

  Process {
    id: saveProc
    property var queue: []
    onExited: root.saveNext()
  }

  // Numbers stay live while the card is open, and nothing runs while it's shut.
  Timer {
    interval: 2000
    repeat: true
    running: root.popupOpen
    onTriggered: root.read()
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰍛"
    onPressed: function(mouseButton) { root.popupOpen = !root.popupOpen }
  }

  readonly property color fg: root.bar ? root.bar.foreground : Commons.Color.popups.text

  component Label: Text {
    textFormat: Text.PlainText
    color: root.fg
    font.family: root.bar ? root.bar.fontFamily : Style.font.family
    font.pixelSize: Style.font.body
    elide: Text.ElideRight
  }

  component SmallButton: Button {
    width: Style.space(64)
    foreground: root.fg
    bordered: true
    horizontalPadding: Style.spacing.controlPaddingX
    verticalPadding: Style.space(2)
    opacity: enabled ? 1 : 0.4
  }

  component Section: Column {
    id: section
    property string title: ""
    property string field: "ram"
    property var order: []
    property string emptyText: ""
    property string usage: ""
    width: parent ? parent.width : 0
    spacing: Style.space(5)

    Item {
      width: parent.width
      height: titleLabel.implicitHeight + Style.space(3)

      Label {
        id: titleLabel
        text: section.title
        font.pixelSize: Style.font.caption
        font.bold: true
        opacity: 0.6
      }

      Label {
        anchors.right: parent.right
        anchors.verticalCenter: titleLabel.verticalCenter
        text: section.usage
        font.pixelSize: Style.font.caption
        opacity: 0.45
      }
    }

    Label {
      visible: root.loaded && section.order.length === 0
      text: section.emptyText
      opacity: 0.6
      width: parent.width
    }

    Repeater {
      model: section.order
      delegate: Item {
        id: row
        required property string modelData
        readonly property var app: root.apps[modelData] || null
        readonly property bool gone: app === null
        // "close" or "kill" while asking to be sure, in place of the buttons.
        property string confirming: ""
        width: section.width
        height: Math.max(nameLabel.implicitHeight, leftButton.implicitHeight)
        opacity: gone ? 0.35 : 1
        Behavior on opacity { NumberAnimation { duration: Style.duration(180); easing.type: Easing.OutCubic } }

        // The name and the number last seen, kept when the program closes.
        property string shownName: ""
        property string shownAmount: ""
        function remember() { if (app) { shownName = app.name; shownAmount = root.amount(app[section.field]) } }
        onAppChanged: remember()
        Component.onCompleted: remember()
        onGoneChanged: if (gone) confirming = ""

        function press(action) {
          var ask = action === "kill" ? root.confirmKill : root.confirmClose
          if (ask && confirming !== action) { confirming = action; return }
          confirming = ""
          root.act(action, modelData)
        }

        Timer {
          running: row.confirming !== ""
          interval: 4000
          onTriggered: row.confirming = ""
        }

        Label {
          id: nameLabel
          anchors.left: parent.left
          anchors.right: amountLabel.left
          anchors.rightMargin: Style.space(8)
          anchors.verticalCenter: parent.verticalCenter
          text: row.shownName
        }

        Label {
          id: amountLabel
          anchors.right: leftButton.left
          anchors.rightMargin: Style.space(8)
          anchors.verticalCenter: parent.verticalCenter
          width: Style.space(70)
          horizontalAlignment: Text.AlignRight
          text: row.gone ? strings.t("closed") : row.shownAmount
          opacity: 0.8
          font.features: { "tnum": 1 }
        }

        // Close, or the confirming action ("Close?" / "Kill?").
        SmallButton {
          id: leftButton
          anchors.right: rightButton.left
          anchors.rightMargin: Style.space(4)
          anchors.verticalCenter: parent.verticalCenter
          text: row.confirming === "" ? strings.t("close") : strings.t(row.confirming + "Sure")
          foreground: row.confirming === "kill" ? Commons.Color.urgent : root.fg
          enabled: !row.gone && root.busyKey === ""
          onClicked: row.press(row.confirming === "" ? "close" : row.confirming)
        }

        // Kill, or Cancel while confirming.
        SmallButton {
          id: rightButton
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          text: row.confirming === "" ? strings.t("kill") : strings.t("cancel")
          foreground: row.confirming === "" ? Commons.Color.urgent : root.fg
          enabled: !row.gone && root.busyKey === ""
          onClicked: { if (row.confirming === "") row.press("kill"); else row.confirming = "" }
        }
      }
    }
  }

  component SwitchRow: Item {
    id: switchRow
    property string label: ""
    property bool checked: false
    signal toggled()
    width: parent ? parent.width : 0
    height: Math.max(switchLabel.implicitHeight, toggle.implicitHeight)

    Label {
      id: switchLabel
      anchors.left: parent.left
      anchors.right: toggle.left
      anchors.verticalCenter: parent.verticalCenter
      text: switchRow.label
    }

    ToggleSwitch {
      id: toggle
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      checked: switchRow.checked
      foreground: root.fg
      onToggled: switchRow.toggled()
    }
  }

  // − and +: a click steps once (Shift ×2, Ctrl ×10, both ×100), and held
  // down it keeps stepping, faster the longer it's held.
  component StepButton: Item {
    id: stepButton
    property string glyph: ""
    property int direction: 1
    property string key: ""
    property int modifiers: 0
    readonly property bool canStep: direction < 0
      ? (key === "ramMinMb" ? root.ramMinMb : root.vramMinMb) > 0
      : (key === "ramMinMb" ? root.ramMinMb : root.vramMinMb) < Floors.ladder(root.maxMb(key)).slice(-1)[0]
    implicitWidth: Style.space(30)
    implicitHeight: Style.space(26)
    opacity: canStep ? 1 : 0.35

    Rectangle {
      anchors.fill: parent
      radius: Style.cornerRadius > 0 ? Style.space(6) : 0
      color: root.fg
      opacity: press.pressed ? 0.18 : press.containsMouse && stepButton.canStep ? 0.09 : 0
    }

    Text {
      anchors.centerIn: parent
      textFormat: Text.PlainText
      text: stepButton.glyph
      color: root.fg
      font.family: root.bar ? root.bar.fontFamily : Style.font.family
      font.pixelSize: Style.font.body
    }

    Timer {
      id: repeat
      repeat: true
      onTriggered: {
        if (!root.stepFloor(stepButton.key, stepButton.direction, stepButton.modifiers, true)) { stop(); return }
        interval = Math.max(45, Math.round(interval * 0.82))
      }
    }

    MouseArea {
      id: press
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: stepButton.canStep ? Qt.PointingHandCursor : Qt.ArrowCursor
      onPressed: function(mouse) {
        stepButton.modifiers = mouse.modifiers
        if (!root.stepFloor(stepButton.key, stepButton.direction, mouse.modifiers)) return
        repeat.interval = 380
        repeat.start()
      }
      onPositionChanged: function(mouse) { stepButton.modifiers = mouse.modifiers }
      onReleased: repeat.stop()
      onCanceled: repeat.stop()
    }
  }

  component FloorRow: Item {
    id: floorRow
    property string label: ""
    property string key: ""
    property int value: 0
    width: parent ? parent.width : 0
    height: Math.max(floorLabel.implicitHeight, plus.implicitHeight)

    // The wheel steps too, with the same modifiers.
    WheelHandler {
      acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
      onWheel: function(event) {
        if (event.angleDelta.y !== 0) root.stepFloor(floorRow.key, event.angleDelta.y > 0 ? 1 : -1, event.modifiers)
      }
    }

    Label {
      id: floorLabel
      anchors.left: parent.left
      anchors.right: minus.left
      anchors.verticalCenter: parent.verticalCenter
      text: floorRow.label
    }

    StepButton {
      id: minus
      anchors.right: floorValue.left
      anchors.verticalCenter: parent.verticalCenter
      glyph: "󰍴"
      direction: -1
      key: floorRow.key
    }

    Label {
      id: floorValue
      anchors.right: plus.left
      anchors.verticalCenter: parent.verticalCenter
      width: Style.space(96)
      horizontalAlignment: Text.AlignHCenter
      text: root.floorText(floorRow.value)
      font.features: { "tnum": 1 }
    }

    StepButton {
      id: plus
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      glyph: "󰐕"
      direction: 1
      key: floorRow.key
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(400))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(12)

      Item {
        width: parent.width
        height: Math.max(titleLabel.implicitHeight, refreshButton.implicitHeight)

        Label {
          id: titleLabel
          anchors.left: parent.left
          anchors.right: refreshButton.left
          anchors.verticalCenter: parent.verticalCenter
          text: strings.t("title")
          font.pixelSize: Style.font.subtitle
          font.bold: true
        }

        Button {
          id: refreshButton
          anchors.right: settingsButton.left
          anchors.verticalCenter: parent.verticalCenter
          iconText: "󰑐"
          foreground: root.fg
          horizontalPadding: Style.spacing.controlPaddingX
          verticalPadding: Style.spacing.controlPaddingY
          // Hidden, not removed, in settings: the header keeps its shape.
          enabled: !root.showSettings
          opacity: root.showSettings ? 0 : 1
          onClicked: { root.message = ""; root.reorder() }
        }

        Button {
          id: settingsButton
          anchors.right: parent.right
          anchors.verticalCenter: parent.verticalCenter
          iconText: root.showSettings ? "󰅖" : "󰒓"
          foreground: root.fg
          horizontalPadding: Style.spacing.controlPaddingX
          verticalPadding: Style.spacing.controlPaddingY
          onClicked: root.showSettings = !root.showSettings
        }
      }

      // The lists and the settings share one space as tall as the taller of
      // them, so opening settings never resizes the card.
      Item {
        width: parent.width
        height: Math.max(lists.implicitHeight, settingsView.implicitHeight)

        Column {
          id: lists
          width: parent.width
          spacing: Style.space(18)
          visible: !root.showSettings

          Label {
            visible: !root.loaded
            text: strings.t("loading")
            opacity: 0.6
          }

          Section {
            visible: root.loaded && root.ramMinMb > 0
            title: strings.t("ram")
            field: "ram"
            usage: root.usage(root.ramUsed, root.ramTotalMb * 1024 * 1024)
            order: root.ramOrder
            emptyText: strings.t("none").arg(root.amount(root.ramMinMb * 1024 * 1024))
          }

          // No list at all where no GPU reports memory per program (an
          // integrated GPU, or none): there'd be nothing to show in it.
          Section {
            visible: root.loaded && root.vramMinMb > 0 && root.gpu
            title: strings.t("vram")
            field: "vram"
            usage: root.usage(root.vramUsed, root.vramTotalMb * 1024 * 1024)
            order: root.vramOrder
            emptyText: strings.t("none").arg(root.amount(root.vramMinMb * 1024 * 1024))
          }

          Label {
            visible: root.message !== ""
            width: parent.width
            wrapMode: Text.Wrap
            text: root.message
            color: Commons.Color.urgent
          }
        }

        Column {
          id: settingsView
          width: parent.width
          spacing: Style.space(8)
          visible: root.showSettings

          SwitchRow {
            label: strings.t("confirmClose")
            checked: root.confirmClose
            onToggled: root.save("confirmClose", !root.confirmClose)
          }

          SwitchRow {
            label: strings.t("confirmKill")
            checked: root.confirmKill
            onToggled: root.save("confirmKill", !root.confirmKill)
          }

          // "Show if": a quiet lead-in like the lists' RAM and GPU headers.
          Item { width: 1; height: Style.space(4) }

          Label {
            text: strings.t("showIf")
            font.pixelSize: Style.font.caption
            font.bold: true
            opacity: 0.6
          }

          FloorRow {
            label: strings.t("ram")
            key: "ramMinMb"
            value: root.ramMinMb
          }

          FloorRow {
            visible: root.gpu
            label: strings.t("vram")
            key: "vramMinMb"
            value: root.vramMinMb
          }
        }
      }
    }
  }
}
