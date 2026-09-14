import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components" as Components

Item {
    id: root

    property var theme
    readonly property string interfaceLanguage: i18n ? i18n.language : "en"
    function trText(source) {
        return interfaceLanguage === "fa" && i18n ? i18n.tr(source) : source
    }
    readonly property color decisionTint: {
        if (!vista)
            return theme ? theme.readyColor : "#65829A"
        var code = String(vista.statusCode || "").toUpperCase()
        if (["TRACKING", "SEARCH", "PASS", "FAIL", "BASEPLATE_WARNING", "BASEPLATE_MISSING"].indexOf(code) >= 0)
            return Qt.color(vista.decisionColor)
        return theme.stateColor(code)
    }
    readonly property color stationTint: vista ? Qt.color(vista.stationPhaseColor) : (theme ? theme.readyColor : "#65829A")
    readonly property color dockTint: vista && vista.stationPhase === "HOLDING" ? root.decisionTint : root.stationTint
    readonly property bool stationClearing: vista && vista.stationPhase === "CLEARING"
    readonly property real clearingProgress: {
        if (!stationClearing || !vista || vista.clearStationSeconds <= 0)
            return stationClearing ? 1.0 : 0.0
        return Math.max(0.0, Math.min(1.0, 1.0 - vista.stationCountdownSeconds / vista.clearStationSeconds))
    }
    function stationPhaseLabel(phase) {
        if (phase === "CLEARING") return root.trText("CLEARING STATION")
        if (phase === "HOLDING") return root.trText("RESULT SAVED")
        if (phase === "PLC_ACK") return root.trText("WAITING FOR PLC ACK")
        if (phase === "INSPECTING") return root.trText("INSPECTING")
        return root.trText("READY FOR NEXT GLASS")
    }
    readonly property bool savedResultActive: vista && ["HOLDING", "CLEARING", "PLC_ACK"].indexOf(vista.stationPhase) >= 0
    function statusCodeLabel(code) {
        var normalized = String(code || "").toUpperCase()
        if (normalized === "BASEPLATE_MISSING") return root.trText("NO BASEPLATE")
        if (normalized === "BASEPLATE_WARNING") return root.trText("CHECKING BASEPLATE")
        if (normalized === "TRACKING") return root.trText("TRACKING")
        if (normalized === "SETUP_REQUIRED") return root.trText("SETUP REQUIRED")
        if (normalized === "CAMERA_CONNECTING") return root.trText("CONNECTING CAMERA")
        return root.trText(normalized || "READY")
    }
    function decisionSummary() {
        var code = String(vista.statusCode || "").toUpperCase()
        var confidence = (i18n ? i18n.formatDigits(String(vista.confidencePercent)) : String(vista.confidencePercent)) + (i18n && i18n.language === "fa" ? "٪" : "%")
        if (code === "PASS" || code === "FAIL") {
            var qualifier = String(vista.statusText).indexOf("confirmed") >= 0 ? root.trText("CONFIRMED") : root.trText("CANDIDATE")
            return root.trText(code) + " " + qualifier + " · " + confidence + " " + root.trText("DECISION CONFIDENCE")
        }
        if (code === "BASEPLATE_MISSING") return root.trText("FITTED NOTCH CONFIRMED · BASEPLATE ABSENT")
        if (code === "BASEPLATE_WARNING") return root.trText("CHECKING BASEPLATE")
        if (code === "TRACKING") return root.trText("VERIFYING BASEPLATE POSITION")
        if (code === "SEARCH") return root.trText("SEARCHING FOR FITTED NOTCH")
        return root.trText(vista.statusText)
    }
    function baseplateSummary() {
        var evidence = String(vista.baseplateText || "")
        if (evidence === "Baseplate detected") return root.trText("BASEPLATE DETECTED")
        if (evidence.indexOf("baseplate absent") >= 0) return root.trText("FITTED NOTCH CONFIRMED · BASEPLATE ABSENT")
        if (evidence.indexOf("Waiting for fitted") >= 0) return root.trText("WAITING FOR FITTED NOTCH")
        if (evidence.indexOf("recipe setup") >= 0) return root.trText("WAITING FOR RECIPE SETUP")
        return root.trText(evidence)
    }
    function cycleSummary() {
        if (vista.stationPhase === "CLEARING") return root.trText("CLEARING STATION")
        if (vista.stationPhase === "HOLDING") return root.trText("RESULT SAVED") + " · " + root.trText("HOLDING CURRENT GLASS")
        if (vista.stationPhase === "PLC_ACK") return root.trText("WAITING FOR PLC ACK")
        if (vista.stationPhase === "INSPECTING") return root.trText("INSPECTING CURRENT GLASS")
        return root.trText("READY FOR NEXT GLASS")
    }
    function stationDockHeadline() {
        if (!vista) return root.trText("READY FOR NEXT GLASS")
        if (vista.stationPhase === "CLEARING") {
            var remaining = i18n ? i18n.formatDigits(vista.stationCountdownSeconds.toFixed(1)) : vista.stationCountdownSeconds.toFixed(1)
            return root.trText("CLEARING STATION") + " · " + root.trText("RE-ARMING IN") + " " + remaining + " " + root.trText("seconds")
        }
        if (vista.stationPhase === "HOLDING")
            return root.trText("RESULT SAVED") + " · " + root.trText("REMOVE CURRENT GLASS TO BEGIN RE-ARM")
        if (vista.stationPhase === "PLC_ACK") return root.trText("WAITING FOR PLC ACK")
        if (vista.stationPhase === "INSPECTING") return root.trText("INSPECTION ACTIVE") + " · " + root.trText("INSPECTING CURRENT GLASS")
        return vista.cameraReady ? root.trText("READY FOR NEXT GLASS") : root.trText(vista.cameraMessage)
    }
    function savedResultDetail() {
        if (!vista || !vista.lastSaved.length)
            return root.trText("Start and Stop stay available while this page is scrolled.")
        var parts = String(vista.lastSaved).split("·")
        var timestamp = parts.length ? parts[0].trim() : ""
        var verdict = vista.lastSavedResult ? root.trText(vista.lastSavedResult) : ""
        return timestamp.length ? timestamp + " · " + verdict : verdict
    }

    Flickable {
        id: scroll
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: actionDock.top
        clip: true
        contentWidth: width
        contentHeight: content.implicitHeight + theme.pageMargin * 2
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { }

        ColumnLayout {
            id: content
            x: theme.pageMargin
            y: theme.pageMargin
            width: Math.max(720, scroll.width - theme.pageMargin * 2)
            spacing: theme.space4

            Rectangle {
                id: statusRibbon
                Layout.fillWidth: true
                Layout.preferredHeight: theme.statusRibbonHeight
                radius: theme.radiusLarge
                color: theme.surfaceRaised
                border.width: 1
                border.color: Qt.rgba(root.decisionTint.r, root.decisionTint.g, root.decisionTint.b, 0.78)
                clip: true

                Behavior on color { ColorAnimation { duration: theme.animationStandard } }
                Behavior on border.color { ColorAnimation { duration: theme.animationStandard } }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: 4
                    color: root.decisionTint
                    Behavior on color { ColorAnimation { duration: theme.animationStandard } }
                }

                Rectangle {
                    id: baseplateAlarmPulse
                    anchors.fill: parent
                    radius: parent.radius
                    color: root.decisionTint
                    visible: vista && vista.statusCode === "BASEPLATE_MISSING"
                    opacity: 0.04
                    SequentialAnimation on opacity {
                        running: baseplateAlarmPulse.visible && vista && !vista.reduceAlarmFlashing
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.16; duration: 560 }
                        NumberAnimation { to: 0.04; duration: 560 }
                    }
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.margins: theme.space3
                    anchors.topMargin: theme.space4
                    spacing: theme.space3

                    Rectangle {
                        Layout.preferredWidth: 300
                        Layout.fillHeight: true
                        radius: theme.radiusMedium
                        color: Qt.rgba(root.decisionTint.r, root.decisionTint.g, root.decisionTint.b, 0.09)
                        border.width: 1
                        border.color: Qt.rgba(root.decisionTint.r, root.decisionTint.g, root.decisionTint.b, 0.32)

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: theme.space3
                            spacing: 3

                            RowLayout {
                                Layout.alignment: Qt.AlignHCenter
                                spacing: theme.space2
                                Rectangle {
                                    width: 8
                                    height: 8
                                    radius: 4
                                    color: root.decisionTint
                                }
                                Text {
                                    text: root.trText("LIVE INSPECTION STATUS")
                                    color: theme.textSecondary
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: theme.labelFontSize
                                    font.weight: Font.DemiBold
                                    font.letterSpacing: theme.rightToLeft ? 0 : 1.1
                                }
                            }
                            Text {
                                text: root.statusCodeLabel(vista.statusCode)
                                color: root.decisionTint
                                font.family: theme.displayFontFamily
                                font.pixelSize: Math.round(theme.heroStatusFontSize * 0.78)
                                font.weight: Font.Bold
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        radius: theme.radiusMedium
                        color: theme.surface
                        border.width: 1
                        border.color: theme.border

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: theme.space3
                            spacing: 3
                            Text {
                                text: root.trText("CURRENT DECISION")
                                color: theme.textMuted
                                font.family: theme.displayFontFamily
                                font.pixelSize: theme.labelFontSize
                                font.weight: Font.DemiBold
                                font.letterSpacing: theme.rightToLeft ? 0 : 1.0
                                Layout.fillWidth: true
                                horizontalAlignment: Text.AlignHCenter
                            }
                            Text {
                                text: root.decisionSummary()
                                color: theme.textPrimary
                                font.family: theme.displayFontFamily
                                font.pixelSize: theme.sectionFontSize
                                font.weight: Font.DemiBold
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                maximumLineCount: 2
                                elide: Text.ElideRight
                                verticalAlignment: Text.AlignVCenter
                                horizontalAlignment: Text.AlignHCenter
                            }
                        }
                    }

                    Rectangle {
                        Layout.preferredWidth: 190
                        Layout.fillHeight: true
                        radius: theme.radiusMedium
                        color: theme.surface
                        border.width: 1
                        border.color: theme.border

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: theme.space3
                            spacing: 3
                            Text {
                                text: root.trText("CONFIDENCE")
                                Layout.fillWidth: true
                                color: theme.textMuted
                                font.family: theme.displayFontFamily
                                font.pixelSize: theme.labelFontSize
                                font.weight: Font.DemiBold
                                font.letterSpacing: theme.rightToLeft ? 0 : 1.0
                                horizontalAlignment: Text.AlignHCenter
                            }
                            Text {
                                text: (i18n ? i18n.formatDigits(String(vista.confidencePercent)) : String(vista.confidencePercent)) + (i18n && i18n.language === "fa" ? "٪" : "%")
                                color: root.decisionTint
                                font.family: theme.numericFontFamily
                                font.pixelSize: 30
                                font.weight: Font.Bold
                                Layout.fillWidth: true
                                horizontalAlignment: Text.AlignHCenter
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 6
                                radius: 3
                                color: theme.inputSurface
                                Rectangle {
                                    height: parent.height
                                    width: parent.width * Math.max(0, Math.min(100, vista.confidencePercent)) / 100
                                    x: theme.rightToLeft ? parent.width - width : 0
                                    radius: 3
                                    color: root.decisionTint
                                }
                            }
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(
                    650,
                    scroll.height - theme.pageMargin * 2 - theme.statusRibbonHeight - theme.space4
                )
                spacing: theme.space4

                Rectangle {
                    id: feedPanel
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: "#05080C"
                    radius: theme.radiusLarge
                    border.width: 1
                    border.color: theme.borderStrong
                    clip: true

                    Image {
                        id: cameraFeed
                        anchors.fill: parent
                        anchors.margins: 1
                        source: "image://inspection/live?version=" + vista.imageVersion
                        cache: false
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                        asynchronous: false
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.margins: theme.space3
                        height: 30
                        width: feedTag.implicitWidth + theme.space4
                        radius: theme.radiusSmall
                        color: Qt.rgba(theme.appBackground.r, theme.appBackground.g, theme.appBackground.b, 0.82)
                        border.width: 1
                        border.color: theme.border
                        Text {
                            id: feedTag
                            anchors.centerIn: parent
                            text: vista.running ? root.trText("LIVE CAMERA") + " · " + vista.currentRecipe
                                               : (vista.cameraConnecting ? root.trText("CONNECTING CAMERA") + " · " + vista.currentRecipe
                                                                         : (vista.cameraReady ? root.trText("LIVE PREVIEW") + " · " + vista.currentRecipe
                                                                                              : (vista.cameraWarming ? root.trText("WARMING CAMERA") : root.trText("CAMERA STANDBY"))))
                            color: vista.running || vista.cameraConnecting || vista.cameraReady || vista.cameraWarming ? theme.textPrimary : theme.textMuted
                            font.family: theme.displayFontFamily
                            font.pixelSize: 11
                            font.letterSpacing: 0.8
                        }
                    }

                    Rectangle {
                        visible: !vista.running && !vista.cameraReady
                        anchors.centerIn: parent
                        width: 340
                        height: 148
                        radius: theme.radiusMedium
                        color: Qt.rgba(theme.surface.r, theme.surface.g, theme.surface.b, 0.94)
                        border.width: 1
                        border.color: theme.borderStrong
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: theme.panelPadding
                            spacing: theme.space2
                            Text {
                                text: vista.cameraConnecting || vista.cameraWarming ? root.trText("Warming camera")
                                                            : (vista.statusCode === "CAMERA_FAULT" ? root.trText("Camera connection required") : root.trText("Inspection is on standby"))
                                color: theme.textPrimary
                                font.family: theme.displayFontFamily
                                font.pixelSize: theme.sectionFontSize
                                Layout.alignment: Qt.AlignHCenter
                            }
                            Text {
                                text: root.trText(vista.cameraMessage)
                                color: theme.textSecondary
                                font.family: theme.fontFamily
                                font.pixelSize: theme.bodyFontSize
                                wrapMode: Text.WordWrap
                                horizontalAlignment: Text.AlignHCenter
                                Layout.fillWidth: true
                            }
                        }

                        SequentialAnimation on opacity {
                            running: vista.cameraConnecting || vista.cameraWarming
                            loops: Animation.Infinite
                            NumberAnimation { to: 0.56; duration: 560 }
                            NumberAnimation { to: 1.0; duration: 560 }
                        }
                    }
                }

                Rectangle {
                    id: decisionPanel
                    Layout.preferredWidth: 340
                    Layout.fillHeight: true
                    color: theme.surface
                    radius: theme.radiusLarge
                    border.width: 1
                    border.color: theme.border

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: theme.panelPadding
                        spacing: theme.space4

                        Text {
                            text: root.trText("INSPECTION CONTROL")
                            color: theme.textPrimary
                            font.family: theme.displayFontFamily
                            font.pixelSize: theme.sectionFontSize
                        }
                        Text {
                            text: vista.currentRecipe.length ? vista.currentRecipe : root.trText("No recipe loaded")
                            color: theme.textSecondary
                            font.family: theme.numericFontFamily
                            font.pixelSize: theme.labelFontSize
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 80
                            color: Qt.rgba(root.decisionTint.r, root.decisionTint.g, root.decisionTint.b, 0.10)
                            radius: theme.radiusMedium
                            border.width: 1
                            border.color: root.decisionTint
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: theme.space3
                                spacing: 2
                                Text {
                                    text: root.trText("BASEPLATE EVIDENCE")
                                    color: theme.textMuted
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: 10
                                    font.letterSpacing: 1.0
                                }
                                Text {
                                    text: root.baseplateSummary()
                                    color: theme.textPrimary
                                    font.family: theme.fontFamily
                                    font.pixelSize: theme.bodyFontSize
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }
                            }
                        }

                        GridLayout {
                            Layout.fillWidth: true
                            columns: 3
                            columnSpacing: theme.space2
                            rowSpacing: theme.space2
                            Repeater {
                                model: vista.inspectionMetrics.length > 0 ? vista.inspectionMetrics.slice(0, 3) : [
                                    { "label": "X OFFSET", "value": vista.deltaX, "limit": "", "passed": false },
                                    { "label": "Y OFFSET", "value": vista.deltaY, "limit": "", "passed": false },
                                    { "label": "ANGLE", "value": vista.angle, "limit": "", "passed": false }
                                ]
                                delegate: Rectangle {
                                    id: metricCard
                                    required property var modelData
                                    readonly property bool hasDecision: vista.inspectionMetrics.length > 0
                                    readonly property color metricColor: hasDecision ? (modelData.passed ? theme.passColor : theme.failColor) : theme.border
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 108
                                    radius: theme.radiusSmall
                                    color: theme.inputSurface
                                    border.width: 1
                                    border.color: metricColor
                                    ColumnLayout {
                                        anchors.centerIn: parent
                                        width: parent.width - theme.space4
                                        spacing: 3
                                        Text {
                                            text: root.trText(modelData.label || "MEASUREMENT")
                                            Layout.fillWidth: true
                                            color: theme.textMuted
                                            font.family: theme.displayFontFamily
                                            font.pixelSize: 10
                                            font.weight: Font.DemiBold
                                            font.letterSpacing: theme.rightToLeft ? 0 : 0.6
                                            horizontalAlignment: Text.AlignHCenter
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                        Text {
                                            text: modelData.value
                                            color: metricCard.hasDecision ? metricCard.metricColor : theme.textPrimary
                                            font.family: theme.numericFontFamily
                                            font.pixelSize: 17
                                            font.bold: true
                                            elide: Text.ElideRight
                                            Layout.fillWidth: true
                                            horizontalAlignment: Text.AlignHCenter
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                        Text {
                                            text: modelData.limit ? root.trText("LIMIT") + " · " + modelData.limit : root.trText("Waiting for detection")
                                            Layout.fillWidth: true
                                            color: theme.textSecondary
                                            font.family: theme.fontFamily
                                            font.pixelSize: 10
                                            horizontalAlignment: Text.AlignHCenter
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                    }
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: theme.space1
                            RowLayout {
                                Layout.fillWidth: true
                                Text {
                                    text: root.trText("LIVE DECISION FIELD")
                                    color: theme.textSecondary
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: theme.labelFontSize
                                    font.letterSpacing: 0.7
                                }
                                Item { Layout.fillWidth: true }
                                Text {
                                    text: (i18n ? i18n.formatDigits(String(vista.confidencePercent)) : String(vista.confidencePercent)) + "%"
                                    color: root.decisionTint
                                    font.family: theme.numericFontFamily
                                    font.pixelSize: theme.labelFontSize
                                    font.bold: true
                                }
                            }
                            Components.DecisionField {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 286
                                theme: root.theme
                                localization: i18n
                                decision: vista.decisionField
                            }
                        }

                        Item { Layout.fillHeight: true }
                    }
                }
            }

        }
    }

    // The station controls remain reachable even when an operator is reading
    // long diagnostic content in the scrollable workspace above.
    Rectangle {
        id: actionDock
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: Math.max(96, theme.controlHeight + theme.space8)
        color: Qt.rgba(root.dockTint.r, root.dockTint.g, root.dockTint.b, 0.12)
        border.width: 1
        border.color: root.dockTint
        z: 20

        Rectangle {
            id: savedDockPulse
            anchors.fill: parent
            color: root.decisionTint
            visible: vista && vista.stationPhase === "HOLDING" && !vista.reduceAlarmFlashing
            opacity: 0.04
            SequentialAnimation on opacity {
                running: savedDockPulse.visible
                loops: Animation.Infinite
                NumberAnimation { to: 0.18; duration: 560; easing.type: Easing.OutQuad }
                NumberAnimation { to: 0.04; duration: 560; easing.type: Easing.InQuad }
            }
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: theme.pageMargin
            anchors.rightMargin: theme.pageMargin
            anchors.topMargin: theme.space3
            anchors.bottomMargin: theme.space3
            spacing: theme.space4

            Rectangle {
                Layout.preferredWidth: 10
                Layout.preferredHeight: 10
                radius: 5
                color: root.dockTint
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 4
                Text {
                    Layout.fillWidth: true
                    text: root.stationDockHeadline()
                    color: root.stationClearing ? theme.warningColor : theme.textPrimary
                    font.family: theme.displayFontFamily
                    font.pixelSize: root.stationClearing ? theme.sectionFontSize : theme.bodyFontSize
                    font.bold: root.stationClearing
                    elide: Text.ElideRight
                    horizontalAlignment: root.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                }
                Text {
                    Layout.fillWidth: true
                    text: root.savedResultDetail()
                    color: theme.textSecondary
                    font.family: theme.fontFamily
                    font.pixelSize: theme.labelFontSize
                    elide: Text.ElideRight
                    horizontalAlignment: root.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.stationClearing ? 10 : 0
                    visible: root.stationClearing
                    radius: 5
                    color: theme.inputSurface
                    border.width: 1
                    border.color: Qt.rgba(root.stationTint.r, root.stationTint.g, root.stationTint.b, 0.55)
                    clip: true
                    LayoutMirroring.enabled: false
                    Rectangle {
                        height: parent.height
                        width: parent.width * root.clearingProgress
                        radius: parent.radius
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0.0; color: theme.warningColor }
                            GradientStop { position: 1.0; color: theme.passColor }
                        }
                        Behavior on width { NumberAnimation { duration: 120; easing.type: Easing.OutQuad } }
                    }
                }
            }

            Components.VistaButton {
                Layout.preferredWidth: 210
                Layout.fillHeight: true
                theme: root.theme
                text: vista.running ? root.trText("RUNNING") : (vista.cameraConnecting ? root.trText("CONNECTING") : root.trText("START INSPECTION"))
                accentColor: theme.passColor
                enabled: !vista.running && !vista.cameraConnecting && !vista.manualTestBusy && vista.currentRecipe.length > 0
                onClicked: vista.startInspection()
            }
            Components.VistaButton {
                Layout.preferredWidth: 150
                Layout.fillHeight: true
                theme: root.theme
                text: root.trText("STOP")
                accentColor: theme.failColor
                enabled: vista.running || vista.cameraConnecting
                onClicked: vista.stopInspection()
            }
        }
    }
}
