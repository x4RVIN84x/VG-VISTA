import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components" as Components

Item {
    id: page

    property var theme
    readonly property string interfaceLanguage: i18n ? i18n.language : "en"
    function trText(source) {
        return interfaceLanguage === "fa" && i18n ? i18n.tr(source) : source
    }
    property string selectedView: vista ? vista.manualTestViewMode : "OVERLAY"
    readonly property bool busy: vista ? vista.manualTestBusy : false
    readonly property bool available: vista ? vista.manualTestAvailable : false
    readonly property string resultCode: vista ? vista.manualTestResultCode : "READY"
    readonly property string resultStatus: vista ? vista.manualTestStatus : "Ready for a one-shot diagnostic capture"
    readonly property var metrics: vista ? vista.manualTestMetrics : []
    readonly property color resultTint: stateColor(resultCode)

    function stateColor(code) {
        var normalized = String(code || "").toUpperCase()
        if (normalized === "PASS")
            return theme ? theme.passColor : "#2BCB7F"
        if (normalized === "BASEPLATE_MISSING" || normalized === "NO_BASEPLATE")
            return "#80461B"
        if (normalized === "FAIL" || normalized === "FAULT" || normalized === "CAMERA_FAULT")
            return theme ? theme.failColor : "#D84B5B"
        if (normalized === "CAPTURING" || normalized === "SEARCH" || normalized === "BLOCKED" || normalized === "SETUP_REQUIRED")
            return theme ? theme.warningColor : "#E7A52B"
        return theme ? theme.accent : "#20A7F5"
    }

    function resultLabel(code) {
        var normalized = String(code || "READY").toUpperCase()
        if (normalized === "BASEPLATE_MISSING" || normalized === "NO_BASEPLATE")
            return trText("NO BASEPLATE")
        if (normalized === "CAPTURING")
            return trText("CAPTURING")
        if (normalized === "SEARCH")
            return trText("NO MEASUREMENT")
        if (normalized === "CAMERA_FAULT")
            return trText("CAMERA FAULT")
        if (normalized === "SETUP_REQUIRED")
            return trText("RECIPE REQUIRED")
        return trText(normalized.replace(/_/g, " "))
    }

    component ViewModeButton: Button {
        id: viewControl
        required property string mode
        checkable: true
        checked: page.selectedView === mode
        implicitHeight: theme ? theme.compactControlHeight : 36
        implicitWidth: 92
        hoverEnabled: true
        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
        font.pixelSize: theme ? theme.labelFontSize : 12

        contentItem: Text {
            text: viewControl.text
            color: viewControl.checked ? "#041019" : (theme ? theme.textSecondary : "#B3C1CC")
            font: viewControl.font
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: theme ? theme.radiusSmall : 6
            color: viewControl.checked ? (theme ? theme.accent : "#20A7F5") : (viewControl.hovered ? (theme ? theme.surfaceRaised : "#18232E") : (theme ? theme.inputSurface : "#0C131A"))
            border.width: 1
            border.color: viewControl.checked ? (theme ? theme.accent : "#20A7F5") : (theme ? theme.border : "#2A3A49")
            Behavior on color { ColorAnimation { duration: theme ? theme.animationFast : 100 } }
        }
        onClicked: page.selectedView = mode
    }

    Flickable {
        id: scrollView
        anchors.fill: parent
        contentWidth: width
        contentHeight: manualContent.implicitHeight + (theme ? theme.pageMargin * 2 : 48)
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: 10
        }

        ColumnLayout {
            id: manualContent
            x: theme ? theme.pageMargin : 24
            y: theme ? theme.pageMargin : 24
            width: scrollView.width - (theme ? theme.pageMargin * 2 : 48)
            spacing: theme ? theme.space5 : 20

            RowLayout {
                Layout.fillWidth: true
                spacing: theme ? theme.space4 : 16

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Text {
                        text: page.trText("Manual diagnostic test")
                        color: theme ? theme.textPrimary : "white"
                        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                        font.pixelSize: theme ? theme.pageTitleFontSize : 28
                    }
                    Text {
                        text: page.trText("Capture and inspect one frame without changing the production cycle or creating a report")
                        color: theme ? theme.textSecondary : "#B3C1CC"
                        font.family: theme ? theme.fontFamily : "Segoe UI"
                        font.pixelSize: theme ? theme.bodyFontSize : 14
                    }
                }

                Rectangle {
                    implicitWidth: 210
                    implicitHeight: 36
                    radius: theme ? theme.radiusSmall : 6
                    color: Qt.rgba(0.91, 0.65, 0.17, 0.12)
                    border.width: 1
                    border.color: theme ? theme.warningColor : "#E7A52B"
                    Text {
                        anchors.centerIn: parent
                        text: page.trText("DIAGNOSTIC ONLY · NO REPORT")
                        color: theme ? theme.warningColor : "#E7A52B"
                        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                        font.pixelSize: theme ? theme.labelFontSize : 12
                        font.letterSpacing: 0.7
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 64
                radius: theme ? theme.radiusMedium : 10
                color: Qt.rgba(0.91, 0.65, 0.17, 0.08)
                border.width: 1
                border.color: theme ? theme.warningColor : "#E7A52B"

                RowLayout {
                    anchors.fill: parent
                    anchors.margins: theme ? theme.compactPanelPadding : 12
                    spacing: theme ? theme.space3 : 12
                    Rectangle {
                        Layout.preferredWidth: 30
                        Layout.preferredHeight: 30
                        radius: 15
                        color: Qt.rgba(0.91, 0.65, 0.17, 0.18)
                        Text {
                            anchors.centerIn: parent
                            text: "i"
                            color: theme ? theme.warningColor : "#E7A52B"
                            font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                            font.pixelSize: 18
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: page.trText("Manual Test temporarily owns the camera for one frame. Stop Auto Mode first; the result remains a technician diagnostic and is never entered into Reports.")
                        color: theme ? theme.textSecondary : "#B3C1CC"
                        font.family: theme ? theme.fontFamily : "Segoe UI"
                        font.pixelSize: theme ? theme.bodyFontSize : 14
                        wrapMode: Text.WordWrap
                    }
                    Text {
                        text: available ? page.trText("CAMERA AVAILABLE") : (busy ? page.trText("CAPTURE IN PROGRESS") : page.trText("AUTO MODE OWNS CAMERA"))
                        color: available ? (theme ? theme.passColor : "#2BCB7F") : (theme ? theme.warningColor : "#E7A52B")
                        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                        font.pixelSize: theme ? theme.labelFontSize : 12
                        font.letterSpacing: 0.7
                    }
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: width >= 1120 ? 2 : 1
                columnSpacing: theme ? theme.space4 : 16
                rowSpacing: theme ? theme.space4 : 16

                Rectangle {
                    id: imagePanel
                    Layout.fillWidth: true
                    Layout.preferredHeight: width >= 1120 ? 570 : 460
                    color: "#05080C"
                    radius: theme ? theme.radiusLarge : 14
                    border.width: 1
                    border.color: theme ? theme.borderStrong : "#3B4F63"
                    clip: true

                    Image {
                        id: diagnosticImage
                        anchors.fill: parent
                        anchors.margins: 1
                        source: "image://inspection/live?version=" + (vista ? vista.imageVersion : 0)
                        cache: false
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                        asynchronous: false
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.margins: theme ? theme.space3 : 12
                        height: 30
                        width: feedTag.implicitWidth + (theme ? theme.space4 : 16)
                        radius: theme ? theme.radiusSmall : 6
                        color: Qt.rgba(0.03, 0.05, 0.08, 0.84)
                        border.width: 1
                        border.color: theme ? theme.border : "#2A3A49"
                        Text {
                            id: feedTag
                            anchors.centerIn: parent
                            text: busy ? page.trText("CAPTURING DIAGNOSTIC FRAME") : page.trText("DIAGNOSTIC VIEW") + " · " + page.trText(selectedView)
                            color: busy ? (theme ? theme.warningColor : "#E7A52B") : (theme ? theme.textPrimary : "white")
                            font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                            font.pixelSize: 11
                            font.letterSpacing: 0.8
                        }
                    }

                    Rectangle {
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        anchors.margins: theme ? theme.space3 : 12
                        height: 30
                        width: viewTag.implicitWidth + (theme ? theme.space4 : 16)
                        radius: theme ? theme.radiusSmall : 6
                        color: Qt.rgba(0.03, 0.05, 0.08, 0.84)
                        border.width: 1
                        border.color: resultTint
                        Text {
                            id: viewTag
                            anchors.centerIn: parent
                            text: resultLabel(resultCode)
                            color: resultTint
                            font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                            font.pixelSize: 11
                            font.letterSpacing: 0.8
                        }
                    }

                    Rectangle {
                        visible: metrics.length === 0 && !busy
                        anchors.centerIn: parent
                        width: Math.min(parent.width - 48, 390)
                        height: 156
                        radius: theme ? theme.radiusMedium : 10
                        color: Qt.rgba(0.07, 0.11, 0.15, 0.95)
                        border.width: 1
                        border.color: theme ? theme.borderStrong : "#3B4F63"
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: theme ? theme.panelPadding : 20
                            spacing: theme ? theme.space2 : 8
                            Text {
                                text: available ? page.trText("Ready for a diagnostic capture") : page.trText("Diagnostic camera unavailable")
                                color: theme ? theme.textPrimary : "white"
                                font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                                font.pixelSize: theme ? theme.sectionFontSize : 18
                                Layout.alignment: Qt.AlignHCenter
                            }
                            Text {
                                text: available ? page.trText("Choose a view and capture one frame. The frame will be measured with the loaded recipe but will not create a production record.") : page.trText("Stop Auto Mode and wait for its camera session to close before starting a one-shot diagnostic test.")
                                color: theme ? theme.textSecondary : "#B3C1CC"
                                font.family: theme ? theme.fontFamily : "Segoe UI"
                                font.pixelSize: theme ? theme.bodyFontSize : 14
                                horizontalAlignment: Text.AlignHCenter
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }
                        }
                    }

                    Rectangle {
                        visible: busy
                        anchors.fill: parent
                        color: Qt.rgba(0.03, 0.05, 0.08, 0.48)
                        ColumnLayout {
                            anchors.centerIn: parent
                            spacing: theme ? theme.space3 : 12
                            BusyIndicator {
                                running: parent.parent.visible
                                Layout.alignment: Qt.AlignHCenter
                            }
                            Text {
                                text: page.trText("Capturing and measuring frame")
                                color: theme ? theme.textPrimary : "white"
                                font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                                font.pixelSize: theme ? theme.sectionFontSize : 18
                                Layout.alignment: Qt.AlignHCenter
                            }
                        }
                    }
                }

                Components.SectionCard {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: page.theme
                    title: page.trText("Diagnostic control")
                    subtitle: page.trText("The selected display does not change Auto Mode settings or the loaded recipe.")

                    Text {
                        text: page.trText("DISPLAY OUTPUT")
                        color: theme ? theme.textMuted : "#778896"
                        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                        font.pixelSize: theme ? theme.labelFontSize : 12
                        font.letterSpacing: 0.8
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: theme ? theme.space2 : 8
                        ViewModeButton { mode: "RAW"; text: page.trText("RAW"); Layout.fillWidth: true }
                        ViewModeButton { mode: "PROC"; text: page.trText("PROCESSED"); Layout.fillWidth: true }
                        ViewModeButton { mode: "OVERLAY"; text: page.trText("OVERLAY"); Layout.fillWidth: true }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 82
                        radius: theme ? theme.radiusMedium : 10
                        color: Qt.rgba(resultTint.r, resultTint.g, resultTint.b, 0.10)
                        border.width: 1
                        border.color: resultTint
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: theme ? theme.compactPanelPadding : 12
                            spacing: theme ? theme.space3 : 12
                            Rectangle {
                                Layout.preferredWidth: 12
                                Layout.preferredHeight: 12
                                radius: 6
                                color: resultTint
                                SequentialAnimation on opacity {
                                    running: busy
                                    loops: Animation.Infinite
                                    NumberAnimation { to: 0.35; duration: 460 }
                                    NumberAnimation { to: 1.0; duration: 460 }
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    text: resultLabel(resultCode)
                                    color: resultTint
                                    font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                                    font.pixelSize: theme ? theme.controlFontSize : 15
                                    font.letterSpacing: 0.6
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: page.trText(resultStatus)
                                    color: theme ? theme.textSecondary : "#B3C1CC"
                                    font.family: theme ? theme.fontFamily : "Segoe UI"
                                    font.pixelSize: theme ? theme.bodyFontSize : 14
                                    wrapMode: Text.WordWrap
                                    maximumLineCount: 2
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }

                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: theme ? theme.space4 : 16
                        rowSpacing: theme ? theme.space2 : 8
                        Text {
                            text: page.trText("ACTIVE RECIPE")
                            color: theme ? theme.textMuted : "#778896"
                            font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                            font.pixelSize: theme ? theme.labelFontSize : 12
                        }
                        Text {
                            Layout.fillWidth: true
                            text: vista && vista.currentRecipe.length > 0 ? vista.currentRecipe : page.trText("No valid recipe loaded")
                            color: theme ? theme.accentHover : "#54BDF7"
                            font.family: theme ? theme.numericFontFamily : "Inter"
                            font.pixelSize: theme ? theme.labelFontSize : 12
                            elide: Text.ElideRight
                        }
                        Text {
                            text: page.trText("CAPTURE MODE")
                            color: theme ? theme.textMuted : "#778896"
                            font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                            font.pixelSize: theme ? theme.labelFontSize : 12
                        }
                        Text {
                            Layout.fillWidth: true
                            text: selectedView === "PROC" ? page.trText("Processed diagnostic frame") : (selectedView === "RAW" ? page.trText("Unmodified camera frame") : page.trText("Measurement overlay"))
                            color: theme ? theme.textSecondary : "#B3C1CC"
                            font.family: theme ? theme.fontFamily : "Segoe UI"
                            font.pixelSize: theme ? theme.labelFontSize : 12
                            wrapMode: Text.WordWrap
                        }
                    }

                    Item { Layout.fillHeight: true; Layout.minimumHeight: 8 }

                    Components.VistaButton {
                        Layout.fillWidth: true
                        implicitHeight: theme ? theme.controlHeight + 8 : 52
                        theme: page.theme
                        text: busy ? page.trText("CAPTURING DIAGNOSTIC FRAME…") : page.trText("CAPTURE & RUN DIAGNOSTIC")
                        accentColor: busy ? (theme ? theme.warningColor : "#E7A52B") : (theme ? theme.accent : "#20A7F5")
                        enabled: available && !busy
                        onClicked: vista.runManualTest(page.selectedView)
                    }
                    Text {
                        Layout.fillWidth: true
                        text: available ? page.trText("One frame is captured, measured, and displayed here. Reports and Auto Mode cycle state are left untouched.") : page.trText("This action becomes available when Auto Mode is stopped, its camera is released, and a valid recipe is loaded.")
                        color: theme ? theme.textMuted : "#778896"
                        font.family: theme ? theme.fontFamily : "Segoe UI"
                        font.pixelSize: theme ? theme.labelFontSize : 12
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                    }
                }
            }

            Components.SectionCard {
                Layout.fillWidth: true
                theme: page.theme
                title: page.trText("Diagnostic measurements")
                subtitle: metrics.length > 0 ? page.trText("Measurement values from the captured frame. They are not production records.") : page.trText("Capture a frame to review the recipe measurements and pass/fail details.")

                Rectangle {
                    Layout.fillWidth: true
                    visible: metrics.length === 0
                    implicitHeight: 68
                    radius: theme ? theme.radiusSmall : 6
                    color: theme ? theme.surfaceRaised : "#18232E"
                    border.width: 1
                    border.color: theme ? theme.border : "#2A3A49"
                    Text {
                        anchors.centerIn: parent
                        text: busy ? page.trText("Waiting for the diagnostic frame…") : page.trText("No diagnostic measurements yet")
                        color: theme ? theme.textMuted : "#778896"
                        font.family: theme ? theme.fontFamily : "Segoe UI"
                        font.pixelSize: theme ? theme.bodyFontSize : 14
                    }
                }

                GridLayout {
                    visible: metrics.length > 0
                    Layout.fillWidth: true
                    columns: 4
                    columnSpacing: theme ? theme.space3 : 12
                    rowSpacing: 0

                    Repeater {
                        model: [page.trText("MEASUREMENT"), page.trText("VALUE"), page.trText("ACCEPTANCE LIMIT"), page.trText("RESULT")]
                        delegate: Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: 34
                            color: theme ? theme.surfaceRaised : "#18232E"
                            border.width: 1
                            border.color: theme ? theme.border : "#2A3A49"
                            Text {
                                anchors.centerIn: parent
                                text: modelData
                                color: theme ? theme.textMuted : "#778896"
                                font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                                font.pixelSize: theme ? theme.labelFontSize : 12
                                font.letterSpacing: 0.6
                            }
                        }
                    }

                    Repeater {
                        model: metrics
                        delegate: Item {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.columnSpan: 4
                            implicitHeight: 50
                            Rectangle {
                                anchors.fill: parent
                                radius: theme ? theme.radiusSmall : 6
                                color: modelData.passed ? Qt.rgba(0.17, 0.80, 0.50, 0.055) : Qt.rgba(0.85, 0.29, 0.36, 0.055)
                                border.width: 1
                                border.color: modelData.passed ? Qt.rgba(0.17, 0.80, 0.50, 0.35) : Qt.rgba(0.85, 0.29, 0.36, 0.35)
                            }
                            GridLayout {
                                anchors.fill: parent
                                anchors.leftMargin: theme ? theme.compactPanelPadding : 12
                                anchors.rightMargin: theme ? theme.compactPanelPadding : 12
                                columns: 4
                                columnSpacing: theme ? theme.space3 : 12
                                Text {
                                    Layout.fillWidth: true
                                    text: page.trText(modelData.label || "MEASUREMENT")
                                    color: theme ? theme.textPrimary : "white"
                                    font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                                    font.pixelSize: theme ? theme.bodyFontSize : 14
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: (modelData.signedValue && modelData.signedValue.length > 0 ? modelData.signedValue + " · " : "") + (modelData.value || "—")
                                    color: theme ? theme.accentHover : "#54BDF7"
                                    font.family: theme ? theme.numericFontFamily : "Inter"
                                    font.pixelSize: theme ? theme.bodyFontSize : 14
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.limit || "—"
                                    color: theme ? theme.textSecondary : "#B3C1CC"
                                    font.family: theme ? theme.numericFontFamily : "Inter"
                                    font.pixelSize: theme ? theme.bodyFontSize : 14
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: page.trText(modelData.passed ? "PASS" : "FAIL")
                                    color: modelData.passed ? (theme ? theme.passColor : "#2BCB7F") : (theme ? theme.failColor : "#D84B5B")
                                    font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                                    font.pixelSize: theme ? theme.bodyFontSize : 14
                                    horizontalAlignment: Text.AlignRight
                                }
                            }
                        }
                    }
                }
            }

            Components.SectionCard {
                Layout.fillWidth: true
                theme: page.theme
                title: page.trText("Technician workflow boundary")
                subtitle: page.trText("Designed for troubleshooting, setup verification, and calibration review—not conveyor release decisions.")

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme ? theme.space4 : 16
                    Repeater {
                        model: [
                            { "step": "01", "title": "Stop production", "detail": "Release the Auto Mode camera before entering diagnostics." },
                            { "step": "02", "title": "Capture one frame", "detail": "Choose RAW, PROCESSED, or OVERLAY and run the selected recipe once." },
                            { "step": "03", "title": "Review, then return", "detail": "Use the measurement readout to investigate; no production result is recorded." }
                        ]
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: theme ? theme.space3 : 12
                            Text {
                                text: modelData.step
                                color: theme ? theme.accent : "#20A7F5"
                                font.family: theme ? theme.numericFontFamily : "Inter"
                                font.pixelSize: theme ? theme.sectionFontSize : 18
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    text: modelData.title
                                    color: theme ? theme.textPrimary : "white"
                                    font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                                    font.pixelSize: theme ? theme.bodyFontSize : 14
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.detail
                                    color: theme ? theme.textSecondary : "#B3C1CC"
                                    font.family: theme ? theme.fontFamily : "Segoe UI"
                                    font.pixelSize: theme ? theme.labelFontSize : 12
                                    wrapMode: Text.WordWrap
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
