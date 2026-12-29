import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Window 2.15
import "components" as Components
import "pages" as Pages

ApplicationWindow {
    id: window

    width: 1600
    height: 960
    minimumWidth: 1120
    minimumHeight: 720
    // An operator station starts borderless and fullscreen.  A technician can
    // opt into a normal, decorated window only with VG_VISTA_WINDOWED=1.
    property bool developerWindowed: startup.windowed
    visible: false
    Component.onCompleted: {
        if (developerWindowed)
            show()
        else
            showFullScreen()
    }
    title: vista.productName + " · " + vista.productSubtitle
    color: theme.appBackground
    LayoutMirroring.enabled: theme.rightToLeft
    LayoutMirroring.childrenInherit: true

    Components.VistaTheme {
        id: theme
    }

    function saveDiagnosticFrame() {
        if (!vista)
            return
        vista.saveDiagnosticFrame()
        diagnosticNotice.open()
        diagnosticNoticeTimer.restart()
    }

    Shortcut {
        sequence: "Ctrl+Shift+D"
        context: Qt.ApplicationShortcut
        enabled: splash.complete
        onActivated: window.saveDiagnosticFrame()
    }

    Popup {
        id: diagnosticNotice
        x: (window.width - width) / 2
        y: theme.topBarHeight + theme.space3
        width: Math.min(window.width - 48, 900)
        padding: theme.space4
        z: 110
        background: Rectangle {
            color: theme.surfaceRaised
            radius: theme.radiusMedium
            border.color: theme.borderStrong
        }
        contentItem: Text {
            text: vista ? vista.diagnosticMessage : ""
            color: theme.textPrimary
            font.family: theme.fontFamily
            font.pixelSize: theme.bodyFontSize
            wrapMode: Text.WrapAnywhere
        }
    }

    Timer {
        id: diagnosticNoticeTimer
        interval: 7000
        onTriggered: diagnosticNotice.close()
    }

    property int currentPage: 0
    onCurrentPageChanged: {
        // Calibration is an exclusive operating mode, but the handoff is
        // automatic: stop inspection logic while retaining the warm shared
        // camera so the operator never has to press STOP first.
        if (currentPage === 1 && vista)
            vista.enterCalibrationMode()
        else if (vista)
            vista.leaveCalibrationMode()
        // Reports are derived from the durable store and the live recipe list.
        // Refresh on entry so language, recipe creation/removal, and new
        // inspection records cannot leave the page showing a stale model.
        if (currentPage === 2 && vista)
            vista.refreshReports()
    }
    // Reading this property makes the static labels re-evaluate when the
    // persisted language preference changes at runtime.
    readonly property string interfaceLanguage: i18n ? i18n.language : "en"
    function trText(source) {
        return interfaceLanguage === "fa" && i18n ? i18n.tr(source) : source
    }
    readonly property var navigationDefinitions: ({
        "auto": { "key": "auto", "label": window.trText("Auto Inspection"), "glyph": "▶", "iconColor": "#2BCB7F", "page": 0 },
        "calibration": { "key": "calibration", "label": window.trText("Calibration"), "glyph": "⌖", "iconColor": "#20A7F5", "page": 1 },
        "reports": { "key": "reports", "label": window.trText("Reports"), "glyph": "▥", "iconColor": "#A78BFA", "page": 2 },
        "manual": { "key": "manual", "label": window.trText("Manual Test"), "glyph": "✦", "iconColor": "#F0A11A", "page": 3 },
        "options": { "key": "options", "label": window.trText("Options"), "glyph": "⚙", "iconColor": "#7F9BB1", "page": 4 }
    })
    readonly property var navigationItems: {
        var order = vista ? vista.navigationOrder : ["auto", "calibration", "reports", "manual", "options"]
        var items = []
        for (var index = 0; index < order.length; ++index) {
            var item = navigationDefinitions[order[index]]
            if (item)
                items.push(item)
        }
        return items
    }

    Rectangle {
        anchors.fill: parent
        color: theme.appBackground
        opacity: splash.complete ? 1 : 0
        visible: opacity > 0.01

        Behavior on opacity {
            NumberAnimation { duration: theme.animationStandard; easing.type: Easing.OutCubic }
        }
    }

    ColumnLayout {
        id: operatorWorkspace
        anchors.fill: parent
        spacing: 0
        enabled: splash.complete
        opacity: splash.complete ? 1 : 0
        visible: opacity > 0.01

        Behavior on opacity {
            NumberAnimation { duration: theme.animationStandard; easing.type: Easing.OutCubic }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: theme.topBarHeight
            color: theme.surface
            border.width: 1
            border.color: theme.border

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: theme.space6
                anchors.rightMargin: theme.space6
                spacing: theme.space4

                Image {
                    source: "assets/venus-glass-logo.png"
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    Layout.preferredWidth: 42
                    Layout.preferredHeight: 42
                }

                ColumnLayout {
                    spacing: 1
                    Layout.preferredWidth: 240

                    Text {
                        text: vista.productName
                        color: theme.textPrimary
                        font.family: theme.displayFontFamily
                        font.pixelSize: 21
                        font.letterSpacing: 1.2
                    }
                    Text {
                        text: vista.productSubtitle.toUpperCase()
                        color: theme.textMuted
                        font.family: theme.displayFontFamily
                        font.pixelSize: 10
                        font.letterSpacing: 1.5
                    }
                }

                Item { Layout.fillWidth: true }

                Button {
                    visible: window.currentPage === 1
                    text: window.trText("SAVE FRAME")
                    implicitHeight: theme.compactControlHeight
                    font.family: theme.fontFamily
                    ToolTip.visible: hovered
                    ToolTip.text: "Save raw diagnostic image · Ctrl+Shift+D"
                    onClicked: window.saveDiagnosticFrame()
                }

                ColumnLayout {
                    spacing: 3
                    Layout.preferredWidth: 300

                    Text {
                        text: window.trText("ACTIVE RECIPE")
                        color: theme.textMuted
                        font.family: theme.displayFontFamily
                        font.pixelSize: theme.labelFontSize
                        font.letterSpacing: 1.0
                        Layout.fillWidth: true
                        horizontalAlignment: theme.rightToLeft ? Text.AlignRight : Text.AlignLeft
                    }
                    ComboBox {
                        id: recipeSelector
                        Layout.fillWidth: true
                        implicitHeight: theme.compactControlHeight
                        model: vista.recipes
                        currentIndex: Math.max(0, vista.recipes.indexOf(vista.currentRecipe))
                        enabled: !vista.running && !vista.cameraConnecting && !vista.manualTestBusy && vista.recipes.length > 0
                        font.family: theme.fontFamily
                        font.pixelSize: theme.bodyFontSize

                        onActivated: vista.selectRecipe(currentText)

                        contentItem: Text {
                            leftPadding: theme.space3
                            rightPadding: theme.space8
                            text: window.trText(recipeSelector.displayText)
                            color: recipeSelector.enabled ? theme.textPrimary : theme.textMuted
                            font: recipeSelector.font
                            verticalAlignment: Text.AlignVCenter
                            horizontalAlignment: theme.rightToLeft ? Text.AlignRight : Text.AlignLeft
                            elide: Text.ElideRight
                        }
                        background: Rectangle {
                            color: theme.inputSurface
                            radius: theme.radiusSmall
                            border.width: 1
                            border.color: recipeSelector.activeFocus ? theme.focusRing : theme.border
                        }
                        indicator: Text {
                            x: recipeSelector.width - width - theme.space3
                            y: recipeSelector.topPadding + (recipeSelector.availableHeight - height) / 2
                            text: "⌄"
                            color: theme.textSecondary
                            font.pixelSize: 16
                        }
                        popup: Popup {
                            y: recipeSelector.height + 4
                            width: recipeSelector.width
                            implicitHeight: Math.min(contentItem.implicitHeight + 12, 260)
                            padding: 6
                            contentItem: ListView {
                                clip: true
                                implicitHeight: contentHeight
                                model: recipeSelector.popup.visible ? recipeSelector.delegateModel : null
                                currentIndex: recipeSelector.highlightedIndex
                                ScrollIndicator.vertical: ScrollIndicator { }
                            }
                            background: Rectangle {
                                color: theme.surfaceRaised
                                radius: theme.radiusSmall
                                border.color: theme.borderStrong
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.preferredWidth: 174
                    Layout.preferredHeight: theme.controlHeight
                    radius: theme.radiusMedium
                    color: Qt.rgba(theme.stateColor(vista.statusCode).r, theme.stateColor(vista.statusCode).g, theme.stateColor(vista.statusCode).b, 0.16)
                    border.width: 1
                    border.color: theme.stateColor(vista.statusCode)

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: theme.space3
                        spacing: theme.space2
                        Rectangle {
                            Layout.preferredWidth: 9
                            Layout.preferredHeight: 9
                            radius: 5
                            color: theme.stateColor(vista.statusCode)
                        }
                        Text {
                            Layout.fillWidth: true
                            text: window.trText(String(vista.statusCode).replace(/_/g, " "))
                            color: theme.textPrimary
                            font.family: theme.displayFontFamily
                            font.pixelSize: theme.labelFontSize
                            font.letterSpacing: 0.7
                            elide: Text.ElideRight
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Rectangle {
                Layout.fillHeight: true
                Layout.preferredWidth: theme.navRailWidth
                color: theme.workspaceBackground
                border.width: 1
                border.color: theme.border

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: theme.space3
                    spacing: theme.space2

                    Text {
                        text: window.trText("WORKSPACE")
                        color: theme.textMuted
                        font.family: theme.displayFontFamily
                        font.pixelSize: theme.labelFontSize
                        font.letterSpacing: 1.3
                        Layout.leftMargin: theme.space3
                        Layout.topMargin: theme.space2
                    }

                    Repeater {
                        model: window.navigationItems
                        delegate: Components.NavItem {
                            required property var modelData
                            Layout.fillWidth: true
                            theme: theme
                            text: modelData.label
                            glyph: modelData.glyph
                            iconColor: modelData.iconColor
                            selected: window.currentPage === modelData.page
                            onClicked: window.currentPage = modelData.page
                        }
                    }

                    Item { Layout.fillHeight: true }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 84
                        color: theme.surface
                        radius: theme.radiusMedium
                        border.width: 1
                        border.color: theme.border

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: theme.space3
                            spacing: 4
                            Text {
                                Layout.fillWidth: true
                                text: window.trText("SYSTEM STATUS")
                                color: theme.textMuted
                                font.family: theme.displayFontFamily
                                font.pixelSize: 10
                                font.letterSpacing: 1.0
                                horizontalAlignment: theme.rightToLeft ? Text.AlignRight : Text.AlignLeft
                            }
                            Text {
                                text: window.trText(vista.plcSummary)
                                color: theme.textSecondary
                                font.family: theme.fontFamily
                                font.pixelSize: 11
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                                maximumLineCount: 3
                                elide: Text.ElideRight
                                horizontalAlignment: theme.rightToLeft ? Text.AlignRight : Text.AlignLeft
                            }
                        }
                    }

                    Text {
                        Layout.leftMargin: theme.space3
                        Layout.bottomMargin: theme.space2
                        text: "VG VISTA  " + vista.productVersion
                        color: theme.textMuted
                        font.family: theme.numericFontFamily
                        font.pixelSize: 10
                    }
                }
            }

            StackLayout {
                id: pageStack
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: window.currentPage

                Pages.AutoPage { theme: theme }
                Pages.CalibrationPage { theme: theme }
                Pages.ReportsPage { theme: theme }
                Pages.ManualTestPage { theme: theme }
                Pages.OptionsPage { theme: theme }
            }
        }
    }

    Components.VistaSplash {
        id: splash
        z: 100
        theme: theme
        startupState: startup
        vista: vista
    }
}
